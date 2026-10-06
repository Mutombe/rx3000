"""What a funder will refuse, said before the claim is sent rather than after.

WHY THIS IS WORTH MORE THAN CHASING

A rejected claim costs twice. The money does not arrive, and somebody spends an
afternoon finding out why, resubmitting, and waiting another cycle — by which
time the scheme's window may have closed and the money is simply gone. The
recovery screen is for money already at risk; this is for money that has not
been put at risk yet.

Nearly every rejection in this pharmacy's history is one of a small number of
things, and all of them are knowable before the claim leaves: no member number,
no diagnosis code, no authorisation where one was needed, past the scheme's
cut-off, nothing actually claimable on the script.

TWO SEVERITIES, AND THE DIFFERENCE MATTERS

  STOP   this will be refused. Sending it wastes a cycle and, where the
         scheme's window is short, loses the money outright.
  WARN   this has been refused before, on this scheme, for this reason.

A WARN is not a weaker STOP. It is the engine saying "I am reading your own
history, not a rule book" — and a pharmacist is entitled to overrule it,
because they know things the history does not. A STOP is arithmetic: a claim
with no member number cannot be matched to a member by anybody.

WHAT IT DELIBERATELY DOES NOT DO

Refuse to send. Every check here can be wrong about a particular claim — a
scheme changes its rules, a member number arrives by telephone, an
authorisation is granted verbally and typed in later. A checker that blocks is
a checker people learn to route around, and the route around it is worse than
the rejection. It reports; the pharmacist decides.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import icd10
from ..models import (Authorisation, Claim, MedicalAid, Patient, Prescription,
                      Remittance, RemittanceLine, Sale)

STOP = "stop"
WARN = "warn"


@dataclass
class Finding:
    """One thing wrong with one claim, and what to do about it."""
    rule: str
    severity: str
    said: str
    fix: str

    def as_dict(self) -> dict:
        return {"rule": self.rule, "severity": self.severity,
                "said": self.said, "fix": self.fix}


def _patient_of(db: Session, claim: Claim) -> Patient | None:
    return db.get(Patient, claim.patient_id) if claim.patient_id else None


def _scheme_of(db: Session, claim: Claim) -> MedicalAid | None:
    return (db.get(MedicalAid, claim.medical_aid_id)
            if claim.medical_aid_id else None)


def _member_number(patient: Patient | None) -> str:
    return (getattr(patient, "medical_aid_number", "") or "").strip()


def check(db: Session, claim: Claim, primed=None) -> list[Finding]:
    """Everything that would stop this claim, in the order it would stop it."""
    found: list[Finding] = []
    patient = _patient_of(db, claim)
    scheme = _scheme_of(db, claim)
    sale = db.get(Sale, claim.sale_id) if claim.sale_id else None

    # ---- the member -----------------------------------------------------
    if not _member_number(patient):
        found.append(Finding(
            "member_number", STOP,
            "No membership number on the patient.",
            "A funder matches a claim to a member by that number and has no "
            "other way to. Add it on the patient's record and the claim can "
            "go in the same batch."))

    # ---- the diagnosis --------------------------------------------------
    code = (claim.icd10_code or "").strip()
    if not code:
        found.append(Finding(
            "icd10_missing", STOP,
            "No diagnosis code.",
            "Most schemes here refuse a claim with no ICD-10 on it. It is on "
            "the script; put it on the claim before the batch goes."))
    else:
        where = icd10.chapter_for(icd10.normalise(code))
        if where is None:
            found.append(Finding(
                "icd10_unknown", STOP,
                f"The diagnosis code {code} is not an ICD-10 code.",
                "A code the funder's own validator does not recognise is "
                "refused on receipt. Check it against the script."))

    # ---- is there anything to claim -------------------------------------
    if (claim.amount_claimed or 0) <= 0.004:
        found.append(Finding(
            "nothing_claimed", STOP,
            "The claim is for nothing.",
            "Every line was marked cash, not dispensed, or priced at zero. "
            "There is nothing for the funder to pay, so this should not go."))

    # ---- the prescriber --------------------------------------------------
    if sale is not None:
        rx = (primed.scripts.get(claim.patient_id)
              if primed is not None and claim.patient_id in primed.scripts
              else db.query(Prescription)
              .join(Sale, Sale.id == claim.sale_id)
              .filter(Prescription.patient_id == claim.patient_id)
              .order_by(Prescription.id.desc()).first())
        if rx is not None and not rx.doctor_id:
            found.append(Finding(
                "no_prescriber", WARN,
                "No prescriber on the script behind this claim.",
                "Schemes that pay a dispensing fee check who wrote it. "
                "Naming the prescriber avoids a query that holds the batch."))

    # ---- the scheme's own window ------------------------------------------
    if scheme is not None and (scheme.claim_cutoff_day or 0) > 0:
        raised = (claim.created_at or datetime.utcnow()).date()
        cutoff = _cutoff_after(raised, int(scheme.claim_cutoff_day))
        if date.today() > cutoff:
            found.append(Finding(
                "past_cutoff", STOP,
                f"{scheme.name} closed its window for this claim on "
                f"{cutoff.isoformat()}.",
                "Sent now it is refused for lateness, and the money is gone "
                "rather than delayed. If the scheme will take it, they have "
                "to be asked first."))

    # ---- authorisation ----------------------------------------------------
    found.extend(_authorisation(db, claim, patient, scheme, primed))

    # ---- what this scheme has actually refused before ----------------------
    # Per SCHEME, not per claim: a batch is one or two funders, so asking
    # once each instead of once per claim is most of the saving here.
    if primed is not None and claim.medical_aid_id in primed.refusals:
        found.extend(primed.refusals[claim.medical_aid_id])
    else:
        found.extend(_learned(db, claim, scheme))

    # ---- already claimed ---------------------------------------------------
    # HOW MANY OTHER LIVE CLAIMS SIT ON THIS SALE.
    #
    # Counted for the whole batch at once where the caller has primed it, and
    # per claim where it has not — `check` is called on one claim as often as
    # on three hundred, and a rule that only works in a batch is a rule that
    # breaks the single case.
    if primed is not None and claim.sale_id in primed.twins:
        twin = max(0, primed.twins[claim.sale_id]
                   - (1 if claim.status not in ("reversed", "rejected") else 0))
    else:
        twin = (db.query(func.count(Claim.id))
                .filter(Claim.sale_id == claim.sale_id)
                .filter(Claim.id != claim.id)
                .filter(~Claim.status.in_(("reversed", "rejected")))
                .scalar() or 0)
    if twin:
        found.append(Finding(
            "duplicate", STOP,
            "This sale has already been claimed for.",
            "Two live claims against one sale is a double claim, which a "
            "funder treats as fraud however it arose. Reverse one."))
    return found


def _cutoff_after(raised: date, day: int) -> date:
    """The scheme's cut-off for a claim raised on `raised`.

    `claim_cutoff_day` is a day of the month: claims for a month must be in by
    that day of the NEXT month. Clamped to the length of that month, because a
    scheme with a cut-off on the 30th does not mean "never" in February.
    """
    year, month = raised.year, raised.month
    month += 1
    if month > 12:
        month, year = 1, year + 1
    last = (date(year + (month == 12), (month % 12) + 1, 1)
            - timedelta(days=1)).day
    return date(year, month, min(day, last))


def _authorisation(db: Session, claim: Claim, patient, scheme,
                   primed=None) -> list[Finding]:
    """Whether the cover this claim leans on exists, is live, and has room."""
    quoted = (claim.authorisation or "").strip()
    if not quoted:
        return []

    # THE AUTHORISATION ITSELF, looked up once for the batch where the caller
    # has primed it. This was the last query per claim: fifty claims quoting
    # fifty numbers asked fifty times for rows one query returns.
    if primed is not None and primed.auths is not None:
        auth = primed.auths.get(quoted.lower())
    else:
        auth = (db.query(Authorisation)
                .filter(func.lower(Authorisation.authorisation_number)
                        == quoted.lower())
                .first())
    if auth is None:
        return [Finding(
            "auth_unknown", WARN,
            f"Authorisation {quoted} is quoted but is not on file here.",
            "If the funder granted it by telephone, record it so the next "
            "claim against it can be checked. If it was mistyped, the claim "
            "is refused for an authorisation that does not exist.")]

    out: list[Finding] = []
    today = date.today()
    if auth.valid_to and auth.valid_to < today:
        out.append(Finding(
            "auth_expired", STOP,
            f"Authorisation {quoted} ran out on {auth.valid_to.isoformat()}.",
            "An expired authorisation is refused as though none was given. "
            "Ask the funder to extend it before this goes."))
    if auth.valid_from and auth.valid_from > today:
        out.append(Finding(
            "auth_early", STOP,
            f"Authorisation {quoted} does not start until "
            f"{auth.valid_from.isoformat()}.",
            "Dispensed before cover begins is refused. Either hold the claim "
            "or ask the funder to backdate it."))
    if auth.status and auth.status.lower() in ("declined", "cancelled", "void"):
        out.append(Finding(
            "auth_refused", STOP,
            f"Authorisation {quoted} was {auth.status}.",
            "The funder has already said no to this cover."))

    # Is there room left on it? A promise with a balance is the model's own
    # note about what an authorisation is, and a pharmacy that stores only the
    # number dispenses against one that has run out.
    if (auth.approved_amount or 0) > 0:
        # WHAT HAS ALREADY BEEN SPENT AGAINST THIS AUTHORISATION.
        #
        # Summed for every authorisation in the batch at once where the caller
        # has primed it. A batch of three hundred claims quoting fifty
        # authorisations asked fifty aggregates; it asks one.
        if primed is not None and quoted.lower() in primed.spent:
            mine = (claim.amount_claimed or 0.0) if claim.status not in (
                "reversed", "rejected") else 0.0
            spent = max(0.0, primed.spent[quoted.lower()] - mine)
        else:
            spent = (db.query(func.coalesce(func.sum(Claim.amount_claimed), 0.0))
                     .filter(func.lower(Claim.authorisation) == quoted.lower())
                     .filter(Claim.id != claim.id)
                     .filter(~Claim.status.in_(("reversed", "rejected")))
                     .scalar() or 0.0)
        left = float(auth.approved_amount) - float(spent)
        if (claim.amount_claimed or 0) > left + 0.004:
            out.append(Finding(
                "auth_spent", STOP,
                f"Authorisation {quoted} has {left:.2f} left and this claim "
                f"is for {float(claim.amount_claimed or 0):.2f}.",
                "The part above the balance is refused and becomes the "
                "patient's. Split the claim or ask for the authorisation to "
                "be raised."))
    return out


def _learned(db: Session, claim: Claim, scheme) -> list[Finding]:
    """What this scheme has actually refused before, from its own remittances.

    The one rule here that is not a rule. Every other check is something a
    funder's validator would say; this is the pharmacy's own history saying
    "the last fourteen times you sent this scheme a claim with no
    authorisation, it paid you nothing".

    It reports only reasons that have ALREADY cost this pharmacy money with
    THIS scheme, which is why it is worth reading and why it is a warning
    rather than a stop.
    """
    if scheme is None:
        return []
    since = date.today() - timedelta(days=365)
    rows = (db.query(RemittanceLine.reason,
                     func.count(RemittanceLine.id).label("lines"),
                     func.coalesce(func.sum(
                         RemittanceLine.amount_claimed
                         - RemittanceLine.amount_paid), 0.0).label("lost"))
            .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
            .join(Claim, RemittanceLine.claim_id == Claim.id)
            .filter(Claim.medical_aid_id == scheme.id)
            .filter(RemittanceLine.status.in_(("rejected", "short_paid")))
            .filter(RemittanceLine.reason != "")
            .filter(Remittance.payment_date >= since)
            .group_by(RemittanceLine.reason)
            .order_by(func.count(RemittanceLine.id).desc())
            .limit(1).all())
    out = []
    for r in rows:
        if (r.lines or 0) < 3:
            continue        # twice is chance; three times is a pattern
        out.append(Finding(
            "scheme_history", WARN,
            f"{scheme.name} has refused {r.lines} claims in the last year "
            f"for: {r.reason}",
            f"It has cost {float(r.lost or 0):.2f} so far. Worth checking "
            f"this claim does not have the same thing wrong with it before "
            f"it goes."))
    return out


@dataclass
class Primed:
    """What a whole batch needs, asked once instead of once per claim.

    Held by the caller for as long as it is checking — see `_prime` on why
    dropping it silently undoes the entire thing.
    """
    #: Strong references to the rows loaded into the session, so the identity
    #: map's weak references do not let them go.
    held: list = field(default_factory=list)
    #: sale_id -> how many live claims sit on it.
    twins: dict = field(default_factory=dict)
    #: patient_id -> their latest script.
    scripts: dict = field(default_factory=dict)
    #: medical_aid_id -> what that funder has refused before.
    refusals: dict = field(default_factory=dict)
    #: authorisation number, lowered -> what has been claimed against it.
    spent: dict = field(default_factory=dict)
    #: authorisation number, lowered -> the authorisation, where one exists.
    #: `None` means nobody primed it; an empty dict means nobody quoted one.
    auths: dict | None = None


def _prime(db: Session, claims: list[Claim]) -> Primed:
    """Load everything `check` will ask for, in three queries instead of 3n.

    `check` reads the patient, the scheme and the sale behind each claim with
    `db.get`, which is the right way to write it: one claim, one lookup, no
    machinery. Over a batch it is three queries per claim — fifty claims cost
    350 queries and six tenths of a second, on a screen whose whole job is to
    be read before a batch goes.

    `db.get` consults the session's identity map before it goes to the
    database, so loading the same rows in bulk first makes every one of those
    lookups free. Nothing in `check` changes, and nothing in `check` has to
    know this happened — which is the point, because a rule that has to
    remember how it is being called is a rule somebody will get wrong.
    """
    def fetch(model, ids):
        ids = {i for i in ids if i}
        held = []
        for chunk in range(0, len(ids), 500):
            batch = list(ids)[chunk:chunk + 500]
            if batch:
                held.extend(
                    db.query(model).filter(model.id.in_(batch)).all())
        return held

    # HELD, BECAUSE THE IDENTITY MAP IS WEAK.
    #
    # This is the whole trick and it is easy to write without. Loading the rows
    # and discarding the list leaves nothing holding a strong reference, so
    # Python collects them and the map empties before the loop reaches it —
    # the queries run, the cache looks primed, and every `db.get` goes to the
    # database anyway. Measured exactly that way first: 353 queries before and
    # 353 after, with three more added for the priming.
    #
    # The caller keeps what comes back for as long as it is checking.
    held = (fetch(Patient, (c.patient_id for c in claims))
            + fetch(MedicalAid, (c.medical_aid_id for c in claims))
            + fetch(Sale, (c.sale_id for c in claims)))

    sale_ids = {c.sale_id for c in claims if c.sale_id}
    twins = {}
    if sale_ids:
        twins = dict(
            db.query(Claim.sale_id, func.count(Claim.id))
            .filter(Claim.sale_id.in_(list(sale_ids)))
            .filter(~Claim.status.in_(("reversed", "rejected")))
            .group_by(Claim.sale_id).all())

    # The latest script per patient. Highest id wins, which is what
    # `order_by(id.desc()).first()` means one patient at a time.
    scripts = {}
    patient_ids = {c.patient_id for c in claims if c.patient_id}
    if patient_ids:
        for rx in (db.query(Prescription)
                   .filter(Prescription.patient_id.in_(list(patient_ids)))
                   .order_by(Prescription.id.asc()).all()):
            scripts[rx.patient_id] = rx          # later id overwrites earlier
        held.extend(scripts.values())

    refusals = {}
    for scheme_id in {c.medical_aid_id for c in claims if c.medical_aid_id}:
        example = next(c for c in claims if c.medical_aid_id == scheme_id)
        scheme = db.get(MedicalAid, scheme_id)
        refusals[scheme_id] = _learned(db, example, scheme)

    quoted = {(c.authorisation or "").strip().lower()
              for c in claims if (c.authorisation or "").strip()}
    spent = {}
    if quoted:
        spent = dict(
            db.query(func.lower(Claim.authorisation),
                     func.coalesce(func.sum(Claim.amount_claimed), 0.0))
            .filter(func.lower(Claim.authorisation).in_(list(quoted)))
            .filter(~Claim.status.in_(("reversed", "rejected")))
            .group_by(func.lower(Claim.authorisation)).all())

    auths = {}
    if quoted:
        for row in (db.query(Authorisation)
                    .filter(func.lower(Authorisation.authorisation_number)
                            .in_(list(quoted))).all()):
            auths[(row.authorisation_number or "").strip().lower()] = row
        held.extend(auths.values())

    return Primed(held=held, twins=twins, scripts=scripts,
                  refusals=refusals, spent=spent, auths=auths)


def check_many(db: Session, claims: list[Claim]) -> dict:
    """Every claim in a batch, and whether the batch is safe to send."""
    # Held for the length of the loop; see `_prime` on why discarding it
    # silently undoes the whole thing.
    primed = _prime(db, claims)
    checked = []
    for claim in claims:
        found = check(db, claim, primed)
        if not found:
            continue
        checked.append({
            "claim_id": claim.id,
            "claim_number": claim.claim_number,
            "amount": round(float(claim.amount_claimed or 0), 2),
            "stops": [f.as_dict() for f in found if f.severity == STOP],
            "warnings": [f.as_dict() for f in found if f.severity == WARN],
        })
    stops = sum(1 for c in checked if c["stops"])
    return {
        "checked": len(claims),
        "clear": len(claims) - len(checked),
        "with_stops": stops,
        "with_warnings": sum(1 for c in checked if c["warnings"] and not c["stops"]),
        "at_risk": round(sum(c["amount"] for c in checked if c["stops"]), 2),
        "claims": checked,
    }
