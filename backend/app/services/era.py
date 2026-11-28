"""Electronic remittance advice: what the funder actually paid, against what was claimed.

A remittance advice is the funder's statement of a payment: one deposit covering
many claims, each with its own adjustment. The work is not parsing it — it is the
three-way gap it exposes:

    claimed   what the pharmacy asked for
    allowed   what the funder agreed was payable
    paid      what actually moved

**Approved is not paid, and paid is not claimed.** A claim approved at 100 can be
remitted at 85 because of a levy, a tariff correction, or one line struck out.
That 15 is the pharmacy's exposure and it has exactly two lawful destinations:
billed to the patient, or written off. A pharmacy without this module discovers
the gap by noticing the bank balance is wrong, months later, with no line-level
explanation and no hope of recovering it.

Matching is deliberately layered, strongest evidence first. A wrong match is
worse than no match, it marks a claim paid that was not, so the weak
amount-and-date heuristic only runs when the identifiers have all failed, and
what matched by which rule is recorded either way.
"""
import csv
import io
import logging
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .nexus_member import membership_stem
from ..models import Claim, GatewayTransaction, Patient, Remittance, RemittanceLine

#: A payment arriving in a currency the claim is not held in is withheld from
#: that claim's settled figure rather than folded in. It is rare, it is never
#: harmless, and the only place it can be noticed is a log.
log = logging.getLogger("rx5000.era")

# The standard adjustment vocabulary. Funders each phrase these differently;
# normalising them here is what makes "why are we short this month" answerable.
REASONS = {
    "PAID":             "Paid in full.",
    "LEVY":             "Reduced by the member's co-payment or levy.",
    "TARIFF":           "Repriced to the funder's tariff.",
    "BENEFIT_EXHAUSTED": "The member's benefit was exhausted.",
    "NOT_COVERED":      "The item is not on the member's formulary.",
    "NO_AUTH":          "No valid pre-authorisation was held.",
    "DUPLICATE":        "Treated as a duplicate of an earlier claim.",
    "STALE":            "Submitted outside the funder's claiming window.",
    "MEMBER_INVALID":   "The member was not active on the service date.",
    "SUSPENDED":        "Held by the funder pending a query, not rejected, "
                        "and not paid.",
    "PENDING_DOCS":     "Held pending documents the funder has asked for.",
    "UNDER_REVIEW":     "Held for clinical or forensic review.",
    "UNKNOWN":          "No reason was supplied by the funder.",
}

#: Reason codes that mean the funder is HOLDING the claim rather than refusing
#: it, however the money reads.
#:
#: This distinction is the one the whole module was missing. A rejected claim
#: is a decision — it is billed to the patient or written off, and either way
#: it is finished. A suspended claim is a claim still in play: it will be paid
#: when a query is answered, and a pharmacy that files it with the rejections
#: writes off money the funder was always going to pay.
#:
#: The wording differs by funder, so several spellings map onto one state.
SUSPENDED_CODES = {
    "SUSPENDED", "SUSPEND", "SUSPENSE", "HELD", "ON_HOLD", "HOLD",
    "PENDING", "PENDING_DOCS", "PENDING_DOCUMENTS", "AWAITING_DOCS",
    "UNDER_REVIEW", "REVIEW", "QUERY", "QUERIED", "INVESTIGATION",
}


def _suspended(code: str) -> bool:
    """Is the funder holding this, rather than refusing it?"""
    squashed = (code or "").upper().replace(" ", "_").replace("-", "_")
    return squashed in SUSPENDED_CODES

# A payment within this of the claim is treated as paid in full — funders round.
TOLERANCE = 0.01

#: How far a service date may drift and still be the same event. A funder's
#: statement is built from their records and ours from ours; across a month end
#: the two disagree by a day or two, and refusing to look is how an obvious
#: match stays unmatched for a quarter.
NEAR_DAYS = 3


class RemittanceError(ValueError):
    """Raised when an advice cannot be imported."""


def _as_date(value) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _as_float(value) -> float:
    text = str(value or "0").strip().replace(",", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def parse_csv(text: str) -> list[dict]:
    """Read an advice supplied as a spreadsheet export.

    Funders that have no switch integration send a CSV, so this is the path that
    actually gets used for most of them. Headers are matched case- and
    space-insensitively because no two funders spell them the same way.
    """
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise RemittanceError("The file has no header row.")

    def pick(row: dict, *names, default=""):
        for name in names:
            for key, value in row.items():
                if key and key.strip().lower().replace(" ", "_") == name:
                    return value
        return default

    lines = []
    for index, row in enumerate(reader, start=1):
        if not any((v or "").strip() for v in row.values()):
            continue
        claimed = _as_float(pick(row, "amount_claimed", "claimed", "gross"))
        allowed = _as_float(pick(row, "amount_allowed", "allowed", "approved"))
        paid = _as_float(pick(row, "amount_paid", "paid", "settled"))
        lines.append({
            "line_number": index,
            "claim_reference": str(pick(row, "claim_reference", "claim_no",
                                        "claim_number", "reference")).strip(),
            "policy_number": str(pick(row, "policy_number", "membership_no",
                                      "member_number")).strip(),
            "member_name": str(pick(row, "member_name", "member", "patient")).strip(),
            "service_date": _as_date(pick(row, "service_date", "date_of_service", "date")),
            "amount_claimed": claimed,
            "amount_allowed": allowed or paid,
            "amount_paid": paid,
            "reason_code": str(pick(row, "reason_code", "code")).strip().upper(),
            "reason": str(pick(row, "reason", "message", "narrative")).strip(),
        })
    if not lines:
        raise RemittanceError("The file contained no remittance lines.")
    return lines


def classify(line: dict) -> tuple[str, str]:
    """Decide what a line means, and normalise the funder's wording.

    The status is derived from the money, not from the funder's reason text —
    a funder that says "PAID" and remits half has short-paid, whatever the code
    says, and that is the case worth catching.
    """
    claimed = line.get("amount_claimed") or 0.0
    paid = line.get("amount_paid") or 0.0
    code = (line.get("reason_code") or "").upper()

    # Held is not refused, and the money cannot tell them apart.
    #
    # A suspended line pays nothing this cycle and looks exactly like a
    # rejection to anything reading the figures, which is why the funder's own
    # code has to be read here, and only here. Filing a held claim with the
    # rejections means billing a patient for something the scheme was always
    # going to pay, or writing it off; both lose the money and one of them
    # loses the patient too.
    if _suspended(code):
        squashed = code.replace(" ", "_").replace("-", "_")
        return "suspended", (squashed if squashed in REASONS else "SUSPENDED")

    if paid <= 0:
        status = "rejected"
        code = code if code in REASONS and code != "PAID" else (code or "UNKNOWN")
    elif paid + TOLERANCE < claimed:
        status = "short_paid"
        code = code if code in REASONS and code != "PAID" else (code or "UNKNOWN")
    elif paid > claimed + TOLERANCE:
        # Rare, and always worth flagging: an overpayment is usually a duplicate
        # remittance and the funder will claw it back.
        status = "overpaid"
        code = code or "DUPLICATE"
    else:
        status = "matched"
        code = code or "PAID"
    return status, code


def _on_this_membership(query, policy: str):
    """Narrow to claims whose member number could be this one.

    Widened in SQL only - anything starting with the stem - because the
    dependant code is a variable tail and the database cannot strip it. The
    real comparison is `_same_membership`, in Python, with the splitter.
    """
    stem = membership_stem(policy)
    if not stem:
        # No stem means nothing to narrow on, and an unnarrowed query here
        # would return the whole book. Match nothing instead.
        return query.filter(Patient.id.is_(None))
    return query.filter(
        func.replace(func.lower(Patient.medical_aid_number), " ", "")
        .like(f"{stem}%"))


def _same_membership(db: Session, claim: Claim, policy: str) -> bool:
    """Do these two numbers name one membership, dependant code aside?"""
    patient = db.get(Patient, claim.patient_id)
    if patient is None:
        return False
    return (membership_stem(patient.medical_aid_number or "")
            == membership_stem(policy))


def _match_line(db: Session, line: dict) -> tuple[Claim | None, str, str]:
    """Find the claim a remittance line refers to. Strongest evidence first."""
    reference = (line.get("claim_reference") or "").strip()

    if reference:
        # 1. Our own claim number — unambiguous.
        claim = db.query(Claim).filter(Claim.claim_number == reference).first()
        if claim:
            return claim, "claim_number", ""

        # 2. The switch's or funder's reference, recorded when we submitted.
        txn = (db.query(GatewayTransaction)
               .filter((GatewayTransaction.switch_reference == reference)
                       | (GatewayTransaction.funder_reference == reference)
                       | (GatewayTransaction.transaction_id == reference))
               .first())
        if txn:
            return None, "gateway_reference", txn.transaction_id

    # 3. Last resort: the same member, the same money.
    #
    #    THE MEMBER HALF OF THAT WAS NEVER CHECKED. `policy` was read, used to
    #    decide whether to try at all, and then never compared to anything —
    #    so this matched on AMOUNT ALONE and called it "amount_and_member". Two
    #    patients on the same scheme with the same item on the same day is not
    #    a rare event in a pharmacy, and the comment above it already said what
    #    that costs: a loose match here marks the wrong claim settled, which
    #    takes real money off a real patient's balance.
    policy = (line.get("policy_number") or "").strip()
    claimed = line.get("amount_claimed") or 0.0
    if policy and claimed:
        # THE DEPENDANT CODE IS NOT PART OF THE MEMBERSHIP, and either side
        # may carry it: we hold "2015582351-04" and the advice says
        # "2015582351", or the reverse. Compared as written, a quarter of this
        # book cannot match - 958 of 3,950 numbers end in a dependant code.
        #
        # So the SQL widens to the stem and Python settles it with the real
        # splitter, which is the same one the funder lookup uses. Widening is
        # safe here only because every rung below declines the moment two
        # claims fit; it finds the one the funder meant, it does not choose.
        candidates = _on_this_membership(
            db.query(Claim)
              .join(Patient, Claim.patient_id == Patient.id)
              .filter(Claim.status.in_(("submitted", "approved", "partial"))),
            policy).order_by(Claim.created_at.desc()).limit(500).all()
        candidates = [c for c in candidates if _same_membership(db, c, policy)]
        near = [c for c in candidates if abs((c.amount_claimed or 0) - claimed) <= TOLERANCE]
        if len(near) == 1:
            return near[0], "amount_and_member", ""

    # 4. The patient's surname and the day it was dispensed.
    #
    #    Added after reading a real reconciliation workbook, where this is the
    #    strategy that settles more lines than any other — 373 of 728 on one
    #    CIMAS run. It works because an advice that has lost our claim number
    #    and mangled the membership number still carries WHO and WHEN, and a
    #    pharmacy does not serve two people of the same surname on the same day
    #    often enough for that to be ambiguous.
    #
    #    Where it IS ambiguous, it declines rather than guessing: two
    #    candidates means a person has to look, and a wrong match here takes
    #    money off the wrong patient's balance.
    surname = (line.get("member_name") or "").strip()
    served = line.get("service_date")
    if surname and served:
        served = _as_date(served)
    if surname and served:
        # The advice writes "MUDYANDARUVA S" or "MRS PRISILLA MUNYEZA"; the
        # surname is whichever word of theirs we also hold.
        words = {w.lower() for w in surname.replace(",", " ").split() if len(w) > 2}
        same_day = (db.query(Claim)
                    .join(Patient, Claim.patient_id == Patient.id)
                    .filter(Claim.status.in_(("submitted", "approved", "partial")))
                    .filter(func.date(Claim.created_at) == served)
                    .limit(200).all())
        hits = [c for c in same_day
                if (db.get(Patient, c.patient_id).last_name or "").lower() in words]
        if len(hits) == 1:
            return hits[0], "patient_name_and_date", ""

    # ---- HALF THE DATA IS STILL DATA -----------------------------------
    #
    # Everything above wants its evidence exact: our number, their reference,
    # the member AND the amount, the surname AND the very day. Real advices
    # are not exact. This one quotes "25459-mugayi" where our claim number is
    # 25459, and "baclo" where the invoice went missing in their export
    # altogether. Service dates drift a day or two across a month end because
    # their statement is built from their records and ours from ours.
    #
    # Giving up on all of that and calling it unmatched is not caution, it is
    # work handed to a person who will do exactly what follows by eye. Each
    # step below is weaker than the one above, each is RECORDED BY NAME so the
    # correction queue can sort the weak ones to the top, and every one of
    # them declines the moment two claims fit — because the cost of a wrong
    # match is somebody else's claim marked settled.

    # 5. Their reference with ours buried in it: "25459-mugayi" is 25459.
    if reference:
        bare = "".join(ch for ch in reference if ch.isalnum()).lower()
        digits = "".join(ch for ch in reference if ch.isdigit())
        if len(digits) >= 4:
            near = (db.query(Claim)
                    .filter(~Claim.status.in_(("reversed", "rejected")))
                    .filter(Claim.claim_number.ilike(f"%{digits}%"))
                    .limit(20).all())
            exact = [c for c in near
                     if "".join(ch for ch in (c.claim_number or "")
                                if ch.isalnum()).lower() in bare
                     or digits in (c.claim_number or "")]
            if len(exact) == 1:
                return exact[0], "reference_within", ""

    # 6. The member, and a date near enough. No amount: a levy changed after
    #    submission moves the figure and the claim is still the same claim.
    served = _as_date(line.get("service_date"))
    if policy and served:
        window = [served + timedelta(days=d) for d in range(-NEAR_DAYS, NEAR_DAYS + 1)]
        near = _on_this_membership(
            db.query(Claim)
              .join(Patient, Claim.patient_id == Patient.id)
              .filter(~Claim.status.in_(("reversed", "rejected")))
              .filter(func.date(Claim.created_at)
                      .in_([d.isoformat() for d in window])),
            policy).limit(20).all()
        near = [c for c in near if _same_membership(db, c, policy)]
        if len(near) == 1:
            return near[0], "member_and_near_date", ""

    # 7. The surname, and a date near enough. The weakest thing here that is
    #    still worth doing, and the one most likely to be reviewed.
    if surname and served:
        words = {w.lower() for w in surname.replace(",", " ").split() if len(w) > 2}
        window = [served + timedelta(days=d) for d in range(-NEAR_DAYS, NEAR_DAYS + 1)]
        near = (db.query(Claim)
                .join(Patient, Claim.patient_id == Patient.id)
                .filter(~Claim.status.in_(("reversed", "rejected")))
                .filter(func.date(Claim.created_at).in_([d.isoformat() for d in window]))
                .limit(200).all())
        hits = [c for c in near
                if (db.get(Patient, c.patient_id).last_name or "").lower() in words]
        if len(hits) == 1:
            return hits[0], "name_and_near_date", ""

    return None, "", ""


def import_advice(db: Session, *, funder_id: str, remittance_number: str,
                  payment_reference: str = "", payment_date=None,
                  currency_code: str = "USD", lines: list[dict],
                  source: str = "upload", notes: str = "") -> Remittance:
    """Import an advice, match every line, and record what could not be matched.

    Importing is idempotent by remittance number: funders resend statements, and
    importing the same payment twice would double-count the money.
    """
    remittance_number = (remittance_number or "").strip()
    if not remittance_number:
        raise RemittanceError("A remittance number is required.")
    if not lines:
        raise RemittanceError("A remittance advice needs at least one line.")

    existing = (db.query(Remittance)
                .filter(Remittance.remittance_number == remittance_number).first())
    if existing:
        raise RemittanceError(
            f"Remittance {remittance_number} has already been imported "
            f"({len(existing.lines)} lines, {existing.total_paid:.2f} "
            f"{existing.currency_code}).")

    advice = Remittance(
        remittance_number=remittance_number,
        funder_id=(funder_id or "").strip().upper(),
        payment_reference=payment_reference,
        payment_date=_as_date(payment_date),
        currency_code=(currency_code or "USD").upper(),
        source=source,
        notes=notes,
    )
    db.add(advice)
    db.flush()

    total_claimed = total_paid = 0.0
    for index, raw in enumerate(lines, start=1):
        claimed = _as_float(raw.get("amount_claimed"))
        allowed = _as_float(raw.get("amount_allowed")) or _as_float(raw.get("amount_paid"))
        paid = _as_float(raw.get("amount_paid"))
        line = {**raw, "amount_claimed": claimed, "amount_allowed": allowed,
                "amount_paid": paid}

        status, code = classify(line)
        claim, rule, txn_id = _match_line(db, line)
        if claim is None and not txn_id:
            status = "unmatched"

        db.add(RemittanceLine(
            remittance_id=advice.id,
            line_number=raw.get("line_number") or index,
            claim_reference=(raw.get("claim_reference") or "").strip(),
            policy_number=(raw.get("policy_number") or "").strip(),
            member_name=(raw.get("member_name") or "").strip(),
            service_date=_as_date(raw.get("service_date")),
            amount_claimed=claimed, amount_allowed=allowed, amount_paid=paid,
            reason_code=code,
            reason=(raw.get("reason") or REASONS.get(code, "")),
            status=status,
            variance=round(claimed - paid, 2),
            claim_id=claim.id if claim else None,
            # The strategy goes in its own column. It used to be written into
            # the gateway transaction id, which means the switch's reference.
            matched_by=rule if claim is not None else "",
            gateway_transaction_id=txn_id or "",
        ))

        # Settle the claim itself so the two records cannot drift apart.
        #
        # ONLY WHERE THE TWO ARE THE SAME MONEY, which is not a theoretical
        # worry. NH263 register the same scheme once per currency, a claim is
        # raised in the currency of the fund it was addressed to, and a funder
        # settling a ZiG fund pays in ZiG. Adding a dollar payment to a ZiG
        # claim's settled figure would understate what is still owed by the
        # rate - about twenty-six times on today's - and `claim_receivables`
        # would then report the shortfall as collected.
        #
        # The line is still recorded above either way: it is evidence, and a
        # payment arriving in an unexpected currency is exactly the thing
        # somebody needs to see rather than have quietly folded in. What is
        # withheld is the settlement, and `variance` on the line above still
        # shows the gap.
        theirs = (advice.currency_code or "").strip().upper()
        ours = (claim.currency_code or "").strip().upper() if claim else ""
        same_money = (not theirs) or (not ours) or theirs == ours
        if claim is not None and paid > 0 and same_money:
            claim.settled_amount = round((claim.settled_amount or 0.0) + paid, 2)
            claim.settled_at = datetime.utcnow()
        elif claim is not None and paid > 0:
            log.warning(
                "remittance %s pays %.2f %s against claim %s held in %s; the "
                "line is recorded and the claim is not settled from it",
                remittance_number, paid, theirs, claim.claim_number, ours)

        total_claimed += claimed
        total_paid += paid

    advice.total_claimed = round(total_claimed, 2)
    advice.total_paid = round(total_paid, 2)
    db.commit()
    db.refresh(advice)
    return advice


def reconcile(db: Session, advice: Remittance) -> dict:
    """What this payment means for the pharmacy, in the terms it has to act on."""
    lines = advice.lines
    buckets: dict[str, list] = {}
    for line in lines:
        buckets.setdefault(line.status, []).append(line)

    # Suspended is deliberately NOT in the shortfall.
    #
    # A shortfall is money the funder has decided not to pay: it goes to the
    # patient or to a write-off, and both are decisions the pharmacy makes.
    # Suspended money is money the funder has not decided about yet — it is
    # still in play, and the action is to answer their query, not to bill
    # anybody. Adding it to the shortfall would have a pharmacy chasing
    # patients for amounts the scheme was always going to pay.
    shortfall = round(sum(l.variance for l in lines
                          if l.status in ("short_paid", "rejected")), 2)
    outstanding = round(sum(l.variance for l in lines
                            if l.status in ("short_paid", "rejected")
                            and not l.written_off and not l.patient_billed), 2)
    held = [l for l in lines if l.status == "suspended"]
    held_value = round(sum(l.amount_claimed or 0.0 for l in held), 2)

    by_reason: dict[str, dict] = {}
    for line in lines:
        if line.status in ("matched", "overpaid"):
            continue
        entry = by_reason.setdefault(line.reason_code or "UNKNOWN",
                                     {"reason_code": line.reason_code or "UNKNOWN",
                                      "reason": REASONS.get(line.reason_code or "UNKNOWN", ""),
                                      "lines": 0, "amount": 0.0})
        entry["lines"] += 1
        entry["amount"] = round(entry["amount"] + line.variance, 2)

    return {
        # Carried so a listing can link to the detail page — a row nobody can
        # open is a row nobody can act on.
        "id": advice.id,
        "remittance_number": advice.remittance_number,
        "funder_id": advice.funder_id,
        "payment_date": advice.payment_date,
        "payment_reference": advice.payment_reference,
        "currency_code": advice.currency_code,
        "status": advice.status,
        "line_count": len(lines),
        "total_claimed": advice.total_claimed,
        "total_paid": advice.total_paid,
        "shortfall": shortfall,
        # Neither paid nor refused: the funder is holding it. Its own figure,
        # because its own action follows — answer the query, do not bill.
        "held": len(held),
        "held_value": held_value,
        "held_says": (
            f"{len(held)} claim(s) worth {held_value:,.2f} are held by the "
            f"funder pending a query. They are not rejections, they pay when "
            f"the query is answered, and filing them with the write-offs gives "
            f"away money the scheme was always going to pay."
            if held else ""),
        "outstanding": outstanding,
        "counts": {status: len(rows) for status, rows in sorted(buckets.items())},
        "unmatched": len(buckets.get("unmatched", [])),
        # Ranked because the top one or two reasons are usually the whole story,
        # and are what the pharmacy takes back to the funder.
        "by_reason": sorted(by_reason.values(), key=lambda r: -abs(r["amount"])),
    }


def resolve_line(db: Session, line: RemittanceLine, action: str,
                 note: str = "") -> RemittanceLine:
    """Send a shortfall where it has to go: the patient, or the write-off account."""
    if action == "bill_patient":
        line.patient_billed, line.written_off = True, False
    elif action == "write_off":
        line.written_off, line.patient_billed = True, False
    elif action == "reopen":
        line.written_off = line.patient_billed = False
    else:
        raise RemittanceError(
            f"'{action}' is not a resolution. Use bill_patient, write_off or reopen.")
    if note:
        # Into our own field. Appending to `reason` overwrote the funder's
        # stated reason with our working notes, and did it again on every
        # resolution — the seeded data carries lines where the scheme's reason is
        # followed by the same word eight times.
        line.resolution_note = note.strip()[:300]
    db.commit()
    return line


def outstanding_query(db: Session, funder_id: str = ""):
    """The open-shortfall query itself, so the list, the page and the totals all
    ask the same question. They used to each build their own filter, which is how
    a list and its total drift apart."""
    query = (db.query(RemittanceLine)
             .filter(RemittanceLine.status.in_(("short_paid", "rejected")),
                     RemittanceLine.written_off.is_(False),
                     RemittanceLine.patient_billed.is_(False)))
    if funder_id:
        query = (query.join(Remittance)
                 .filter(Remittance.funder_id == funder_id.strip().upper()))
    # Each line's serialiser reads `line.remittance` for the advice number and
    # funder, which lazily cost one query per line. Joined here because it is a
    # many-to-one: one join beats a second round trip.
    return (query.options(joinedload(RemittanceLine.remittance))
            .order_by(RemittanceLine.variance.desc()))


def outstanding_lines(db: Session, funder_id: str = "", limit: int = 200) -> list[RemittanceLine]:
    """The worst `limit` shortfalls. Callers that page use `outstanding_query`."""
    return outstanding_query(db, funder_id).limit(limit).all()


def outstanding_totals(db: Session, funder_id: str = "") -> tuple[int, float]:
    """How many shortfalls are open and what they come to — over all of them.

    Separate from `outstanding_lines` because that one is capped, and the caller
    needs the true figures alongside the visible ones. Summed here rather than
    over the returned rows: adding up a capped list reported 200 lines worth
    $70,000 when 1,317 lines worth $98,096 were open, and a pharmacy reading that
    screen would have understated what it is owed by twenty-eight thousand
    dollars.
    """
    query = (db.query(func.count(RemittanceLine.id),
                      func.coalesce(func.sum(RemittanceLine.variance), 0.0))
             .filter(RemittanceLine.status.in_(("short_paid", "rejected")),
                     RemittanceLine.written_off.is_(False),
                     RemittanceLine.patient_billed.is_(False)))
    if funder_id:
        query = (query.join(Remittance)
                 .filter(Remittance.funder_id == funder_id.strip().upper()))
    count, total = query.one()
    return int(count or 0), round(float(total or 0), 2)
