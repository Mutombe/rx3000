"""Money that has arrived against nothing, and the claim it probably belongs to.

WHY THIS IS THE MOST ANSWERABLE QUEUE IN THE PRODUCT

An unmatched remittance line is money the pharmacy has ALREADY been paid. It is
in the bank. What is missing is only the sentence saying which claim it settles
— and until that sentence exists, the claim still reads as unpaid, so it sits
on the chase list and somebody telephones a funder that has already paid.

Every other recovery problem is somebody else's to fix: the scheme has to pay,
the patient has to come in. This one is entirely ours, and it is arithmetic.

WHY IT IS NOT DONE AUTOMATICALLY

It mostly is. `era._match_line` matches on our claim number, then on the
switch's reference, then on member-and-amount, and those three catch the great
majority on import. What reaches this queue is what three strategies could not
settle: a funder quoting its own reference, a member number typed differently
on their side, an amount that moved because a levy changed after submission.

Those need a person, because each one is a judgement about whether two records
describe the same event. What this service does is make the judgement cheap:
find the handful of claims it could be, say what matches and what does not, and
let somebody say yes.

CONFIDENCE IS NOT A SCORE OUT OF A HUNDRED

A number like "84% confident" invites somebody to accept everything above a
threshold without reading it, which is the opposite of what this queue is for.
So a candidate carries the EVIDENCE — the member number agrees, the amount
agrees to the cent, the date is two days apart — and the person reads that.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import claim_recovery, claim_trail
from .nexus_member import membership_stem
from ..models import (Claim, MedicalAid, Patient, Remittance, RemittanceLine,
                      Sale)

# A REMITTANCE WITH NO PAYMENT DATE IS STILL A REMITTANCE.
#
# Every money screen narrowed on `payment_date >= since`, which quietly
# excludes any advice that arrived without one — and a spreadsheet schedule
# very often has none, because the scheme is telling you what it owes rather
# than announcing a payment run. Imported, it matched 400 claims and then
# appeared on nothing: not the recovery figures, not the short payments, not
# the correction queue. 293 short payments invisible, and no error anywhere.
#
# Undated is included. A date nobody wrote down is not a reason to pretend the
# money did not arrive.
def DATED_SINCE(since):
    """Within the window, or undated."""
    from sqlalchemy import or_
    return or_(Remittance.payment_date >= since,
               Remittance.payment_date.is_(None))


#: How far apart two amounts may be and still be the same claim. A levy
#: changed after submission moves a line by cents, not by pounds.
TOLERANCE = 0.05

#: How many days either side of the service date to look. A funder's service
#: date is the dispensing date, but advices are built from their own records
#: and the two drift by a day or two across a month end.
WINDOW = 7


def _tidy(value: str | None) -> str:
    """A membership number as a thing to compare, not as it was typed.

    Funders punctuate these differently from us and from each other: spaces,
    hyphens, a leading zero one side and not the other. Comparing what was
    typed is how a line that obviously belongs to somebody stays unmatched.
    """
    return "".join(ch for ch in (value or "").lower() if ch.isalnum())


def _membership(value: str | None) -> str:
    """A MEMBER number as a thing to compare - which is not the same job.

    `_tidy` is right for a scheme code or a reference: take the punctuation
    out and compare what is left. It is wrong for a membership number,
    because the punctuation is sometimes carrying a dependant code -
    "2015582351-04" tidies to "201558235104", which equals nothing the funder
    will ever write.

    The dependant code is not part of the membership and either side may
    write it, so it comes off both. The same rule, and the same splitter, as
    `era._match_line` uses - if these two disagree then the importer matches
    a line that the queue tells a person could never match.
    """
    return membership_stem(value or "")


@dataclass
class Evidence:
    """One thing that agrees, or does not, between a line and a claim."""
    what: str
    agrees: bool
    said: str


#: The facts that can point at ONE claim.
#:
#: A membership number, a patient's name, a claim reference. Each of these
#: narrows a payment to a person or a script, so one of them agreeing is a
#: reason to look.
IDENTIFYING = {"member", "name", "reference"}

#: The facts that support an identification and identify nothing alone.
#:
#: This distinction was missing, and it was the whole fault. A candidate was
#: kept if ANY fact agreed — and "date" agrees for every claim dispensed within
#: the window, "scheme" for every claim belonging to that funder, "amount" for
#: any claim that happens to be for the same money. A pharmacy dispenses
#: hundreds of claims a week to one funder, so every line acquired five
#: candidates on the strength of nothing, the queue reported 599 of 600
#: payments as "more than one claim fits", and a person asked to choose between
#: five claims that have nothing to do with the payment learns to ignore the
#: screen.
CORROBORATING = {"amount", "date", "scheme"}


@dataclass
class Candidate:
    claim: Claim
    evidence: list[Evidence] = field(default_factory=list)

    @property
    def agreeing(self) -> int:
        return sum(1 for e in self.evidence if e.agrees)

    def as_dict(self, db: Session) -> dict:
        patient = db.get(Patient, self.claim.patient_id) if self.claim.patient_id else None
        scheme = (db.get(MedicalAid, self.claim.medical_aid_id)
                  if self.claim.medical_aid_id else None)
        return {
            "claim_id": self.claim.id,
            "claim_number": self.claim.claim_number,
            "patient": (f"{patient.first_name} {patient.last_name}"
                        if patient else "not on file"),
            "patient_id": patient.id if patient else None,
            "member_number": (getattr(patient, "medical_aid_number", "") or ""),
            "scheme": scheme.name if scheme else "",
            "amount": round(float(self.claim.amount_claimed or 0), 2),
            "raised": (self.claim.created_at.date().isoformat()
                       if self.claim.created_at else None),
            "agreeing": self.agreeing,
            "evidence": [{"what": e.what, "agrees": e.agrees, "said": e.said}
                         for e in self.evidence],
        }


def candidates_for(db: Session, line: RemittanceLine, *,
                   limit: int = 5) -> list[Candidate]:
    """The few claims this payment could be settling, best evidence first."""
    if line.claim_id:
        return []

    remittance = (db.get(Remittance, line.remittance_id)
                  if line.remittance_id else None)
    policy = _membership(line.policy_number)
    reference = (line.claim_reference or "").strip()
    paid = float(line.amount_paid or 0)
    claimed = float(line.amount_claimed or 0) or paid
    served = line.service_date

    # NOTHING TO IDENTIFY A CLAIM BY MEANS THERE IS NOTHING TO LOOK FOR.
    #
    # Without a member number, a name or a reference, no claim can earn an
    # identifying fact, so every one considered would be discarded — after
    # four hundred claims had been loaded and a patient fetched for each. On
    # this pharmacy's data that was a hundred and two seconds for six hundred
    # lines, every second of it spent proving a negative that was knowable
    # from the line alone.
    if not policy and not (line.member_name or "").strip()             and not (line.claim_reference or "").strip():
        return []

    q = (db.query(Claim)
         .filter(~Claim.status.in_(("reversed", "rejected")))
         .filter(Claim.id.notin_(
             db.query(RemittanceLine.claim_id)
             .filter(RemittanceLine.claim_id.isnot(None)))))

    # Narrowed by date where the advice gives one: a pharmacy with forty
    # thousand claims cannot have every one of them considered for every line.
    if served:
        q = (q.filter(Claim.created_at >= served - timedelta(days=WINDOW * 4))
              .filter(Claim.created_at <= served + timedelta(days=WINDOW * 4)))

    found: list[Candidate] = []
    for claim in q.order_by(Claim.created_at.desc()).limit(400).all():
        patient = db.get(Patient, claim.patient_id) if claim.patient_id else None
        member = _membership(getattr(patient, "medical_aid_number", ""))
        evidence: list[Evidence] = []

        # THE REFERENCE THE FUNDER QUOTES, WHICH NOTHING HERE LOOKED AT.
        #
        # `era._match_line` has read this since the fallbacks went in, and the
        # review queue never did — so a line the importer could have matched
        # on its own showed no candidate at all when a person opened it. The
        # FBC advice quotes "25459-mugayi" where the claim is 25459: the
        # number appears whole, inside something else.
        if reference:
            theirs = _tidy(reference)
            ref_digits = "".join(ch for ch in reference if ch.isdigit())

            def carries(number: str) -> bool:
                mine = _tidy(number)
                digits = "".join(ch for ch in (number or "") if ch.isdigit())
                return bool(mine) and (
                    mine == theirs
                    or (len(mine) >= 4 and mine in theirs)
                    or (bool(digits) and digits == ref_digits)
                    or (len(digits) >= 5 and digits in ref_digits))

            # THEIR NUMBER AS WELL AS OURS, AND ON A MANUAL CLAIM IT IS THE
            # ONLY ONE THAT CAN MATCH.
            #
            # A claim the pharmacy raised on the funder's own platform was
            # numbered by that platform, and `claim.claim_number` is a CLM
            # this building issued afterwards. Their advice quotes theirs,
            # so matching on ours alone sent every manual claim to the review
            # queue by hand, every month, for ever. `authorisation` is where
            # the funder's reference already lives on both paths.
            mine = carries(claim.claim_number)
            funders = carries(getattr(claim, "authorisation", "") or "")
            same = mine or funders
            if same and funders and not mine:
                why = (f"The advice quotes {reference}, which is the funder's "
                       f"own reference for this claim.")
            elif same:
                why = (f"The advice quotes {reference}, which carries this "
                       f"claim's number.")
            else:
                why = (f"The advice quotes {reference}; this claim is "
                       f"{claim.claim_number}"
                       + (f", and the funder knows it as "
                          f"{claim.authorisation}." if claim.authorisation
                          else "."))
            evidence.append(Evidence("reference", same, why))

        if policy:
            same = bool(member) and member == policy
            evidence.append(Evidence(
                "member", same,
                "The membership number is the same."
                if same else
                f"The advice says {line.policy_number}; this claim is for "
                f"{getattr(patient, 'medical_aid_number', '') or 'no number'}."))

        if claimed:
            gap = abs(float(claim.amount_claimed or 0) - claimed)
            evidence.append(Evidence(
                "amount", gap <= TOLERANCE,
                "The amount agrees to the cent." if gap <= 0.004
                else f"The amounts differ by {gap:.2f}."))

        # THE PATIENT'S NAME, which is what a funder's advice carries when it
        # has lost everything else. On a real CIMAS run this settled more
        # lines than any other single fact.
        said = (line.member_name or "").strip()
        if said and patient is not None:
            words = {w.lower() for w in said.replace(",", " ").split() if len(w) > 2}
            surname = (patient.last_name or "").lower()
            same = bool(surname) and surname in words
            evidence.append(Evidence(
                "name", same,
                f"The advice names {said}, and this is {patient.first_name} "
                f"{patient.last_name}." if same
                else f"The advice names {said}; this claim is for "
                     f"{patient.first_name} {patient.last_name}."))

        if served and claim.created_at:
            days = abs((claim.created_at.date() - served).days)
            evidence.append(Evidence(
                "date", days <= WINDOW,
                "Dispensed the same day." if days == 0
                else f"Dispensed {days} day{'' if days == 1 else 's'} "
                     f"{'before' if claim.created_at.date() < served else 'after'} "
                     f"the service date."))

        if remittance is not None and remittance.funder_id:
            scheme = (db.get(MedicalAid, claim.medical_aid_id)
                      if claim.medical_aid_id else None)
            same = bool(scheme) and _tidy(scheme.scheme_code) == _tidy(remittance.funder_id)
            evidence.append(Evidence(
                "scheme", same,
                f"Both are {scheme.name}." if same and scheme
                else "The advice is from a different funder to this claim."))

        # A CANDIDATE NEEDS A FACT THAT POINTS AT ONE CLAIM.
        #
        # Agreeing on the date and the funder is not evidence that this payment
        # settles this claim; it is evidence that the pharmacy was open. The
        # amount is the same: two scripts for the same medicine cost the same.
        # So at least one identifying fact — the member, the name, the
        # reference — has to agree before a claim is put in front of anybody.
        if not any(e.agrees and e.what in IDENTIFYING for e in evidence):
            continue
        found.append(Candidate(claim=claim, evidence=evidence))

    # Most agreeing first; where two agree equally, the nearer amount wins.
    found.sort(key=lambda c: (
        -c.agreeing,
        abs(float(c.claim.amount_claimed or 0) - claimed),
    ))
    return found[:limit]


def crosses_schemes(db: Session, line: RemittanceLine, claim: Claim) -> str:
    """Whether this payment comes from a different funder to the claim's.

    IT HAPPENS, AND IT IS NOT A MISTAKE. A group pays for its subsidiary's
    members; a scheme settles its own ZiG arm's claims out of the USD account;
    two funders share an administrator and one pays for both. The reconciler
    treated every one of those as evidence AGAINST a match, which is right as
    a default and wrong as a rule — the money is real and the claim is real.

    So it is reported rather than refused, and attaching across schemes takes
    somebody saying so. Returns the two names, or empty when they agree.
    """
    remittance = (db.get(Remittance, line.remittance_id)
                  if line.remittance_id else None)
    scheme = (db.get(MedicalAid, claim.medical_aid_id)
              if claim.medical_aid_id else None)
    if remittance is None or scheme is None or not remittance.funder_id:
        return ""
    if _tidy(scheme.scheme_code) == _tidy(remittance.funder_id):
        return ""
    return f"{remittance.funder_id} paying a {scheme.name} claim"


def attach(db: Session, line: RemittanceLine, claim: Claim, *,
           across_schemes: bool = False) -> RemittanceLine:
    """Say that this payment settles this claim.

    The whole point of the queue, and the only write it makes. The line's
    status follows the money rather than being chosen: paid in full is matched,
    paid short is short_paid, paid nothing is rejected. A person deciding that
    themselves would get it wrong on a tired afternoon and the figure it feeds
    is the one the recovery screen reports.
    """
    if line.claim_id:
        raise ValueError("That payment is already against a claim.")
    crossing = crosses_schemes(db, line, claim)
    if crossing and not across_schemes:
        raise ValueError(
            f"This is {crossing}. That does happen — a group paying for its "
            f"subsidiary, a scheme settling its own ZiG arm — but it has to be "
            f"said out loud, because the usual reason two funders disagree is "
            f"that the payment belongs to a different claim.")
    claimed = float(line.amount_claimed or claim.amount_claimed or 0)
    paid = float(line.amount_paid or 0)

    line.claim_id = claim.id
    # By hand, and said so. A line matched by somebody who looked at the
    # evidence is a different kind of record from one matched by a rule, and a
    # month being audited needs to tell them apart.
    # Said in the record, because a cross-scheme match is the one a month-end
    # reviewer most needs to find again.
    line.matched_by = "by_hand_cross_scheme" if crossing else "by_hand"
    line.variance = round(claimed - paid, 2)
    line.status = _status_for(claimed, paid)
    db.flush()
    _resettle(db, claim)

    # THE EVENT, NOT JUST THE RESULT. `_resettle` leaves the claim's status
    # and settled_at where the money puts them, which is what every screen
    # reads. This records that it happened, when the funder says it happened,
    # and on whose say-so — so a claim settled twice, or settled from an
    # advice imported two months late, can still be told apart afterwards.
    remittance = (db.get(Remittance, line.remittance_id)
                  if line.remittance_id else None)
    when = getattr(remittance, "payment_date", None)
    claim_trail.record(
        db, claim.id,
        "paid" if paid >= claimed - TOLERANCE else
        "rejected" if paid <= 0 else "short_paid",
        at=datetime.combine(when, datetime.min.time()) if when else None,
        source="advice",
        reference=getattr(remittance, "remittance_number", "") or "",
        amount=paid,
        currency=(getattr(remittance, "currency_code", "") or "").upper(),
        said=(f"{paid:,.2f} of {claimed:,.2f} arrived"
              + (f" on advice {remittance.remittance_number}"
                 if remittance is not None and remittance.remittance_number
                 else "")))
    claim_trail.record(db, claim.id, "reconciled", source="us",
                       said="The payment was matched to this claim.")
    return line


def _status_for(claimed: float, paid: float) -> str:
    """What a line's status is, from the money rather than from a choice."""
    variance = round(claimed - paid, 2)
    if paid <= 0.004:
        return "rejected"
    if variance > 0.004:
        return "short_paid"
    if variance < -0.004:
        return "overpaid"
    return "matched"


def _resettle(db: Session, claim: Claim) -> None:
    """Rebuild a claim's settled position from the lines now against it.

    RECOMPUTED, NOT ADJUSTED. This used to add the new payment to whatever
    `amount_approved` already held, which is right exactly once and wrong every
    time afterwards: a line matched and then unmatched would leave the money
    behind, two advices paying one claim would double if either were re-saved,
    and nothing could ever be corrected without the figure drifting.

    Summing what is actually there makes attaching and detaching the same
    operation run twice, and makes both of them safe to repeat.
    """
    paid = (db.query(func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
            .filter(RemittanceLine.claim_id == claim.id)
            .filter(RemittanceLine.written_off.is_(False))
            .scalar() or 0.0)
    paid = round(float(paid), 2)
    claimed = round(float(claim.amount_claimed or 0), 2)
    claim.amount_approved = paid
    if paid <= 0.004:
        # Back to waiting. Not "rejected": nobody refused it, the payment that
        # was against it simply is not any more.
        claim.status = "submitted"
    elif paid + 0.004 >= claimed:
        claim.status = "paid"
    else:
        claim.status = "partial"
    db.flush()


def detach(db: Session, line: RemittanceLine, why: str = "") -> RemittanceLine:
    """Take a payment off the claim it was put against.

    WHY THIS HAD TO EXIST BEFORE THE AUTOMATIC MATCHING COULD BE TRUSTED

    Four strategies now attach payments on import, one of them on a patient's
    surname and a date. Every one of them can be wrong, and a wrong match is
    not a cosmetic error: it marks somebody else's claim settled, takes the
    money off the wrong balance, and removes the claim from the chase list that
    would otherwise have caught it.

    A system that can match and cannot unmatch is one where every mistake is
    permanent, so this is not a convenience — it is the other half of the
    feature.
    """
    if not line.claim_id:
        raise ValueError("That payment is not against a claim.")
    claim = db.get(Claim, line.claim_id)
    line.claim_id = None
    line.matched_by = ""
    line.status = "unmatched"
    line.variance = 0.0
    if why:
        note = (line.resolution_note or "").strip()
        line.resolution_note = (note + chr(10) + why).strip() if note else why
    db.flush()
    if claim is not None:
        _resettle(db, claim)
    return line


#: How much a match is worth trusting, weakest first. A correction queue that
#: lists the strongest matches at the top is one nobody reaches the bottom of,
#: and the bottom is where the mistakes are.
TRUST = {
    "claim_number": 4,          # our own number: unambiguous
    "gateway_reference": 3,     # the switch's, recorded when we submitted
    "by_hand": 3,               # somebody looked at the evidence
    "by_hand_cross_scheme": 1,  # and said one funder may pay another's claim
    "amount_and_member": 2,     # two facts agreeing
    "reference_within": 2,      # their reference with ours buried in it
    "member_and_near_date": 1,  # the member, and a date near enough
    "patient_name_and_date": 1, # a surname and the very day
    "name_and_near_date": 1,    # a surname and a date near enough
    "": 0,                      # matched before we recorded how
}

HOW_IT_READS = {
    "claim_number": "our claim number",
    "gateway_reference": "the switch's reference",
    "by_hand": "somebody matched it",
    "by_hand_cross_scheme": "somebody matched it across two schemes",
    "amount_and_member": "the member and the amount",
    "patient_name_and_date": "the patient's name and the date",
    "reference_within": "their reference, with ours inside it",
    "member_and_near_date": "the member, and a date within three days",
    "name_and_near_date": "the patient's name, and a date within three days",
    "": "not recorded",
}


def matched(db: Session, *, limit: int = 100, days: int = 120) -> dict:
    """Payments already against a claim, least certain first.

    THE OTHER HALF OF AUTOMATIC MATCHING. Four strategies attach payments on
    import, one of them on a surname and a date, and every one of them can be
    wrong. A wrong match is not cosmetic: it marks somebody else's claim
    settled, takes the money off the wrong balance, and removes that claim from
    the chase list that would otherwise have caught it.

    So the weakest matches come first, because the strongest need no review and
    a queue nobody reaches the bottom of is one where the mistakes live.
    """
    since = date.today() - timedelta(days=max(1, days))
    rows = (db.query(RemittanceLine, Remittance, Claim)
            .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
            .join(Claim, RemittanceLine.claim_id == Claim.id)
            .filter(RemittanceLine.claim_id.isnot(None))
            .filter(DATED_SINCE(since))
            .all())

    out = []
    for line, remittance, claim in rows:
        patient = db.get(Patient, claim.patient_id) if claim.patient_id else None
        how = line.matched_by or ""
        out.append({
            "line_id": line.id,
            "claim_id": claim.id,
            "claim_number": claim.claim_number,
            "patient": (f"{patient.first_name} {patient.last_name}"
                        if patient else "not on file"),
            "patient_id": patient.id if patient else None,
            "member_number": (getattr(patient, "medical_aid_number", "") or ""),
            "currency": (remittance.currency_code or "USD").upper(),
            "paid": round(float(line.amount_paid or 0), 2),
            "claimed": round(float(line.amount_claimed or 0), 2),
            "advice_name": line.member_name or "",
            "advice_member": line.policy_number or "",
            "remittance_number": remittance.remittance_number,
            "matched_by": how,
            "matched_how": HOW_IT_READS.get(how, how),
            "trust": TRUST.get(how, 0),
            "status": line.status,
        })
    out.sort(key=lambda r: (r["trust"], -r["paid"]))
    return {"total": len(out), "shown": min(len(out), limit),
            "lines": out[:max(1, limit)]}


def sweep(db: Session, *, days: int = 365, limit: int = 5000,
          apply: bool = False) -> dict:
    """Run the matching strategies over lines that are already sitting there.

    WHY A SWEEP IS NEEDED AT ALL

    The strategies run on IMPORT. A line that arrived before a strategy
    existed never gets a second look, so adding one improves every future
    advice and nothing already on the books. On this pharmacy's data that is
    three and a half thousand lines holding four hundred thousand dollars,
    which is most of what the recovery screen cannot see.

    IT PREVIEWS BEFORE IT WRITES, and that is not a courtesy. Attaching a
    payment changes a claim's settled figure, takes it off the chase list and
    puts the money on a patient's record. Doing that to three thousand rows on
    the strength of a rule nobody has read the output of is how a reconciliation
    becomes unrecoverable. `apply` is false by default; the caller has to look
    first and then say so.

    IT WILL NOT CROSS SCHEMES. A payment from one funder settling another's
    claim is a real thing and a deliberate one — it takes a person saying so,
    on one line, where they can see both names. A sweep doing it in bulk is
    exactly the kind of quiet damage that is found months later.
    """
    from . import era

    since = date.today() - timedelta(days=max(1, days))
    rows = (db.query(RemittanceLine, Remittance)
            .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
            .filter(RemittanceLine.claim_id.is_(None))
            .filter(RemittanceLine.written_off.is_(False))
            .filter(DATED_SINCE(since))
            .limit(max(1, limit)).all())

    by_rule: dict[str, dict] = {}
    crossed = 0
    taken: set[int] = set()
    for line, remittance in rows:
        claim, rule, _txn = era._match_line(db, {
            "claim_reference": line.claim_reference or "",
            "policy_number": line.policy_number or "",
            "member_name": line.member_name or "",
            "service_date": line.service_date,
            "amount_claimed": float(line.amount_claimed or 0),
            "amount_paid": float(line.amount_paid or 0),
        })
        if claim is None:
            continue
        # One claim cannot be settled twice by one sweep: two lines matching
        # the same claim means the evidence is not as strong as it looked.
        if claim.id in taken:
            continue
        if crosses_schemes(db, line, claim):
            crossed += 1
            continue
        at = by_rule.setdefault(rule, {"rule": rule,
                                       "how": HOW_IT_READS.get(rule, rule),
                                       "lines": 0, "amount": 0.0})
        at["lines"] += 1
        at["amount"] = round(at["amount"] + float(line.amount_paid or 0), 2)
        taken.add(claim.id)
        if apply:
            claimed = float(line.amount_claimed or claim.amount_claimed or 0)
            paid = float(line.amount_paid or 0)
            line.claim_id = claim.id
            line.matched_by = rule
            line.variance = round(claimed - paid, 2)
            line.status = _status_for(claimed, paid)
            db.flush()
            _resettle(db, claim)

    found = sorted(by_rule.values(), key=lambda r: -r["amount"])
    return {
        "considered": len(rows),
        "would_match" if not apply else "matched": sum(r["lines"] for r in found),
        "amount": round(sum(r["amount"] for r in found), 2),
        "by_rule": found,
        # Reported rather than hidden: these are real matches that a person has
        # to authorise one at a time, and knowing how many there are is how
        # somebody decides whether that afternoon is worth it.
        "across_schemes": crossed,
        "applied": apply,
    }


def queue(db: Session, *, limit: int = 100, days: int = 365,
          page: int = 1, currency: str = "") -> dict:
    """Everything waiting to be matched, worst first by what it is worth.

    PAGED ON THE SERVER, WHICH IT HAD TO BE. This took a `limit` of a hundred
    and reported a total of three and a half thousand, and the screen paged
    through the hundred it had been given — so three thousand three hundred
    and eighty one payments were unreachable, behind a control that looked like
    it worked. A truncated list with a pager over it is worse than an honest
    truncation, because nothing tells the reader the rest exists.

    ONE CURRENCY AT A TIME, BECAUSE THEY ARE DIFFERENT MONEY. A pharmacy here
    claims in USD and in ZWG and the two are never summed. Sorting a mixed
    list by amount puts every ZWG line on top of every USD one, which makes
    "worst first" meaningless — the biggest number is not the biggest debt.
    """
    since = date.today() - timedelta(days=max(1, days))
    per_page = max(1, min(limit, 250))

    def narrowed(q):
        q = (q.join(Remittance, RemittanceLine.remittance_id == Remittance.id)
             .filter(RemittanceLine.claim_id.is_(None))
             .filter(RemittanceLine.written_off.is_(False))
             .filter(DATED_SINCE(since)))
        if currency:
            q = q.filter(func.upper(func.coalesce(Remittance.currency_code, "USD"))
                         == currency.upper())
        return q

    total = narrowed(db.query(func.count(RemittanceLine.id))).scalar() or 0

    # CLAMPED TO A PAGE THAT EXISTS. Asked for page 140 of 35 — a stale link,
    # a narrowed currency, or a backlog that shrank since the screen loaded —
    # this returned nothing and said "page 140 of 35", which reads as the work
    # being finished. The last page is the honest answer.
    pages = max(1, -(-total // per_page))
    current = min(max(1, page), pages)
    offset = (current - 1) * per_page

    rows = (narrowed(db.query(RemittanceLine, Remittance))
            .order_by(RemittanceLine.amount_paid.desc())
            .offset(offset).limit(per_page).all())

    # Which currencies are actually waiting, so the switch offers the ones
    # that exist rather than a fixed pair the pharmacy may not use.
    found = [c for (c,) in
             (db.query(func.upper(func.coalesce(Remittance.currency_code, "USD")))
              .join(RemittanceLine,
                    RemittanceLine.remittance_id == Remittance.id)
              .filter(RemittanceLine.claim_id.is_(None))
              .filter(RemittanceLine.written_off.is_(False))
              .filter(DATED_SINCE(since))
              .distinct().all()) if c]
    currencies = claim_recovery.trading_currencies(found)

    out = []
    for line, remittance in rows:
        out.append({
            "line_id": line.id,
            "remittance_id": remittance.id,
            "remittance_number": remittance.remittance_number,
            "currency": (remittance.currency_code or "USD").upper(),
            "paid": round(float(line.amount_paid or 0), 2),
            "claimed": round(float(line.amount_claimed or 0), 2),
            "reference": line.claim_reference or "",
            "member_number": line.policy_number or "",
            "member_name": line.member_name or "",
            "service_date": (line.service_date.isoformat()
                             if line.service_date else None),
            "reason": line.reason or "",
        })
    return {"total": total, "shown": len(out), "lines": out,
            "page": current, "per_page": per_page, "pages": pages,
            "currencies": currencies,
            "currency": currency.upper()}


# ---------------------------------------------------------------------------
# WHY A PAYMENT IS STILL SITTING THERE
# ---------------------------------------------------------------------------
#
# The queue said "3,481 payments waiting to be matched" and the sweep said it
# could match none of them, and both were true and neither was any use. On this
# pharmacy's data every one of those lines quotes a reference the pharmacy has
# never issued — 3,417 beginning SIM-, 65 NOT-, one QA- — and not one names a
# member number or a surname on any patient here. They are payments against
# claims that were never raised in this system.
#
# That is a real situation and not only in test data: a funder pays for claims
# raised in the pharmacy's previous system, or a remittance for the Mutare shop
# is imported into the Harare one. In both the honest answer is "these cannot
# be matched here, and here is why" — which somebody can act on — rather than
# "waiting", which invites somebody to keep trying.
#
# So every unmatched line now carries a reason, and the reasons are counted.

#: Why one payment has not been attached to a claim, worst first in the sense
#: of "least likely to be worth a person's time".
NO_SUBJECT = "nothing_to_match"
AMBIGUOUS = "several_fit"
TOO_LITTLE = "not_enough_on_the_line"
WORTH_A_LOOK = "worth_a_look"

REASON_WORDS = {
    NO_SUBJECT: "No claim here was ever raised for this",
    AMBIGUOUS: "More than one claim fits",
    TOO_LITTLE: "The advice line does not say enough",
    WORTH_A_LOOK: "A claim probably fits, and nobody has confirmed it",
}


def why_not(db: Session, line: RemittanceLine) -> dict:
    """Why this payment is still unattached, in a form somebody can act on."""
    reference = (line.claim_reference or "").strip()
    policy = (line.policy_number or "").strip()
    member = (line.member_name or "").strip()
    served = line.service_date

    # Nothing on the line to work from at all.
    if not reference and not policy and not member and not served:
        return {"reason": TOO_LITTLE,
                "says": "This line carries no reference, no member and no "
                        "date, so there is nothing to look a claim up by. It "
                        "has to be read off the funder's own advice."}

    found = candidates_for(db, line, limit=5)
    if len(found) > 1:
        return {"reason": AMBIGUOUS,
                "says": f"{len(found)} claims fit this payment and the "
                        f"evidence does not separate them, so somebody has to "
                        f"choose. Matching on its own would settle the wrong "
                        f"patient's claim."}
    if len(found) == 1:
        return {"reason": WORTH_A_LOOK,
                "says": "One claim fits, on evidence that is not certain "
                        "enough to attach without somebody agreeing to it."}

    # No candidate at all. The useful distinction is whether the reference it
    # quotes is a shape this pharmacy ever issues.
    if reference:
        digits = "".join(ch for ch in reference if ch.isdigit())
        near = 0
        if len(digits) >= 4:
            near = (db.query(func.count(Claim.id))
                    .filter(Claim.claim_number.ilike(f"%{digits}%"))
                    .scalar() or 0)
        if not near:
            return {"reason": NO_SUBJECT,
                    "says": f"The advice quotes {reference}, and no claim with "
                            f"that number has ever been raised here. The "
                            f"payment belongs to claims raised somewhere else "
                            f"— another branch, or the system before this one "
                            f"— so it cannot be matched on this set of books."}

    return {"reason": NO_SUBJECT,
            "says": "Nothing on file answers to this payment: no claim "
                    "number, member number or name on the line matches "
                    "anything this pharmacy has claimed for."}


def why_the_queue_is_stuck(db: Session, *, days: int = 365,
                           limit: int = 4000) -> dict:
    """The whole waiting queue, counted by why each line is waiting.

    This is the figure that makes a backlog actionable. "3,481 waiting" tells a
    pharmacist to start clicking; "3,417 of these were never claimed here, 42
    need a decision, 22 are missing a reference" tells them which pile is
    theirs and which pile is somebody else's problem.
    """
    since = date.today() - timedelta(days=max(1, days))
    lines = (db.query(RemittanceLine)
             .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
             .filter(RemittanceLine.claim_id.is_(None))
             .filter(RemittanceLine.written_off.is_(False))
             .filter(DATED_SINCE(since))
             .order_by(RemittanceLine.amount_paid.desc())
             .limit(limit).all())

    # ONE PASS OVER WHAT THE PHARMACY HOLDS, NOT ONE QUERY PER LINE.
    #
    # Asked line by line this took two hundred and seventeen seconds for six
    # hundred lines, nearly all of it in a `LIKE '%digits%'` against the claim
    # numbers — a leading wildcard, so no index can help, run once per line.
    # The pharmacy's claim numbers, member numbers and surnames fit in memory
    # perfectly well, and the question "is this reference one we ever issued"
    # is then a set lookup.
    claim_digits: set[str] = set()
    for (number,) in db.query(Claim.claim_number).all():
        digits = "".join(ch for ch in (number or "") if ch.isdigit())
        if digits:
            claim_digits.add(digits)
    members = {m for (m,) in db.query(Patient.medical_aid_number).all()
               if (m or "").strip()}
    members = {_membership(m) for m in members}
    surnames = {(s or "").lower() for (s,) in db.query(Patient.last_name).all()
                if (s or "").strip()}

    def quickly(line: RemittanceLine) -> dict | None:
        """The answer when it can be had without looking for candidates.

        Which is most of them: a payment quoting a reference the pharmacy has
        never issued, for a member it has never had, naming nobody it knows,
        cannot match whatever the candidate search does — and running that
        search to prove it is where the two hundred seconds went.
        """
        reference = (line.claim_reference or "").strip()
        policy = _membership(line.policy_number)
        said = (line.member_name or "").strip()

        if not reference and not policy and not said and not line.service_date:
            return {"reason": TOO_LITTLE,
                    "says": "This line carries no reference, no member and no "
                            "date, so there is nothing to look a claim up by."}

        if policy and policy in members:
            return None                      # a member we hold: worth looking
        if said and any(w.lower() in surnames
                        for w in said.replace(",", " ").split() if len(w) > 2):
            return None                      # a name we hold: worth looking
        if reference:
            digits = "".join(ch for ch in reference if ch.isdigit())
            # RESEMBLANCE, NOT COINCIDENCE.
            #
            # "any digits of ours inside theirs" was the first test and it is
            # nonsense: a four digit claim number falls inside a seven digit
            # reference by chance roughly whenever it feels like it, so
            # thousands of lines were sent off to the full candidate search to
            # prove a negative. That was a hundred and thirty three seconds.
            #
            # What the real case looks like is the FBC advice quoting
            # "25459-mugayi" where the claim is 25459: the claim's number
            # appears WHOLE, not as a chance run of digits. So the test is the
            # digits being equal, or ours appearing whole and being long enough
            # that appearing whole means something.
            if digits and any(held == digits
                              or (len(held) >= 5 and held in digits)
                              for held in claim_digits):
                return None                  # a number resembling one of ours
            return {"reason": NO_SUBJECT,
                    "says": f"The advice quotes {reference}, and no claim with "
                            f"that number has ever been raised here. The "
                            f"payment belongs to claims raised somewhere else "
                            f"— another branch, or the system before this one."}
        return {"reason": NO_SUBJECT,
                "says": "Nothing on file answers to this payment: no claim "
                        "number, member number or name on the line matches "
                        "anything this pharmacy has claimed for."}

    tally: dict[str, dict] = {}
    for line in lines:
        answer = quickly(line) or why_not(db, line)
        bucket = tally.setdefault(answer["reason"], {
            "reason": answer["reason"],
            "words": REASON_WORDS.get(answer["reason"], answer["reason"]),
            "lines": 0, "amount": 0.0, "example": answer["says"]})
        bucket["lines"] += 1
        bucket["amount"] = round(bucket["amount"] + (line.amount_paid or 0.0), 2)

    # The pile somebody can actually clear comes first, not the biggest pile.
    order = {WORTH_A_LOOK: 0, AMBIGUOUS: 1, TOO_LITTLE: 2, NO_SUBJECT: 3}
    reasons = sorted(tally.values(), key=lambda b: order.get(b["reason"], 9))

    actionable = sum(b["lines"] for b in reasons
                     if b["reason"] in (WORTH_A_LOOK, AMBIGUOUS))
    return {
        "considered": len(lines),
        "reasons": reasons,
        "actionable": actionable,
        "says": (f"{actionable:,} of {len(lines):,} waiting payments are worth "
                 f"somebody's time. The rest cannot be matched on this set of "
                 f"books, and the reasons are below."
                 if len(lines) else
                 "Nothing is waiting to be matched."),
    }


def _what_we_hold(db: Session) -> dict:
    """The claim numbers, member numbers and surnames this pharmacy has.

    Three queries, held in memory, so "could this payment match anything here"
    is a set lookup rather than a search. Shared by the queue diagnosis and the
    cross-scheme list, which asked the same question two different ways.
    """
    digits = set()
    for (number,) in db.query(Claim.claim_number).all():
        only = "".join(ch for ch in (number or "") if ch.isdigit())
        if only:
            digits.add(only)
    return {
        "claim_digits": digits,
        "members": {_membership(m) for (m,) in db.query(Patient.medical_aid_number)
                    .all() if (m or "").strip()},
        "surnames": {(s or "").lower() for (s,)
                     in db.query(Patient.last_name).all() if (s or "").strip()},
    }


def _could_match(line: RemittanceLine, known: dict) -> bool:
    """Whether any claim here could answer to this payment, cheaply.

    False is certain: nothing on the line names anything the pharmacy holds, so
    the full search would find nothing and take a tenth of a second doing it.
    True only means it is worth looking.
    """
    policy = _membership(line.policy_number)
    if policy and policy in known["members"]:
        return True
    said = (line.member_name or "").strip()
    if said and any(w.lower() in known["surnames"]
                    for w in said.replace(",", " ").split() if len(w) > 2):
        return True
    reference = (line.claim_reference or "").strip()
    if reference:
        digits = "".join(ch for ch in reference if ch.isdigit())
        # Whole, and long enough that appearing whole means something — the
        # same test the queue diagnosis uses, for the same reason.
        if digits and any(held == digits or (len(held) >= 5 and held in digits)
                          for held in known["claim_digits"]):
            return True
    return False


def crossing(db: Session, *, days: int = 365, limit: int = 200) -> dict:
    """The payments one funder made against another funder's claim.

    WHY THIS LIST HAD TO EXIST. The sweep counted these and said so in a
    sentence — "fourteen more look right but are one scheme paying another's
    claim, left for a person, one at a time" — and then offered no way to see
    them. A number nobody can open is a number nobody acts on, so the money
    sat there being counted every morning.

    THEY ARE NOT MISTAKES. A group pays for its subsidiary's members; a scheme
    settles its own ZiG arm's claims out of the USD account; two funders share
    an administrator and one pays for both. The reconciler treats a different
    funder as evidence against a match, which is right as a default and wrong
    as a rule — the money is real and the claim is real. What it needs is
    somebody to look at both names and say yes.
    """
    since = date.today() - timedelta(days=max(1, days))
    waiting = (db.query(RemittanceLine, Remittance)
               .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
               .filter(RemittanceLine.claim_id.is_(None))
               .filter(RemittanceLine.written_off.is_(False))
               .filter(DATED_SINCE(since))
               .order_by(RemittanceLine.amount_paid.desc())
               .limit(max(1, limit)).all())

    # WHAT THE PHARMACY HOLDS, READ ONCE.
    #
    # `candidates_for` is the expensive call and most lines cannot possibly
    # have a candidate: they quote a reference this pharmacy never issued, for
    # a member it never had, naming nobody it knows. Running the full search to
    # prove that took thirty-six seconds for two hundred lines. The same three
    # sets the queue diagnosis uses answer it from memory.
    known = _what_we_hold(db)

    out = []
    for line, remittance in waiting:
        if not _could_match(line, known):
            continue
        found = candidates_for(db, line, limit=1)
        if not found:
            continue
        best = found[0]
        said = crosses_schemes(db, line, best.claim)
        if not said:
            continue

        patient = (db.get(Patient, best.claim.patient_id)
                   if best.claim.patient_id else None)
        theirs = (db.get(MedicalAid, best.claim.medical_aid_id)
                  if best.claim.medical_aid_id else None)
        out.append({
            "line_id": line.id,
            "claim_id": best.claim.id,
            "claim_number": best.claim.claim_number,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient is not None else "not on file"),
            "patient_id": patient.id if patient is not None else None,
            "paid": round(float(line.amount_paid or 0), 2),
            "claimed": round(float(best.claim.amount_claimed or 0), 2),
            "currency": (remittance.currency_code or "USD").upper(),
            "paid_by": remittance.funder_id or "an unnamed funder",
            "claimed_from": theirs.name if theirs is not None else "no scheme",
            "claimed_from_id": theirs.id if theirs is not None else None,
            "remittance_id": remittance.id,
            "remittance_number": remittance.remittance_number or "",
            "payment_date": (remittance.payment_date.isoformat()
                             if remittance.payment_date else None),
            "agrees": [e.said for e in best.evidence if e.agrees],
            "says": said,
        })

    books: dict[str, dict] = {}
    for row in out:
        book = books.setdefault(row["currency"],
                                {"currency": row["currency"],
                                 "lines": 0, "amount": 0.0})
        book["lines"] += 1
        book["amount"] = round(book["amount"] + row["paid"], 2)

    return {
        "considered": len(waiting),
        "total": len(out),
        "books": sorted(books.values(), key=lambda b: -b["amount"]),
        "payments": out,
        "says": (f"{len(out)} payment{'' if len(out) == 1 else 's'} "
                 f"{'looks' if len(out) == 1 else 'look'} right except that "
                 f"one funder is settling another's claim. Each needs somebody "
                 f"to look at both names and say yes."
                 if out else
                 "No payment is waiting on a cross-scheme decision."),
    }
