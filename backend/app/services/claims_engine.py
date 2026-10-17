"""Realtime medical aid claiming.

This is a simulated switch with the same request/response shape a real
integration (e.g. MediSwitch / Healthbridge) would use — swap `submit_claim`
for a real HTTP call when credentials are available.
"""
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Claim, Patient, Sale
from . import claim_trail


def _next_claim_number(db: Session) -> str:
    """The next claim number, read from what has been issued.

    This counted claims and added one, which is the fault `helpers.next_number`
    was written to end and which its docstring describes at length. Claims were
    never moved over. A claim that is reversed leaves its number behind and
    drops the count, so the next dispensing to a medical aid is handed a number
    that already exists, the per-pharmacy unique index refuses the insert, and
    a pharmacist at the counter is told "Something went wrong at our end" in
    the middle of serving somebody. Reproduced on the demonstration database:
    CLM260900374, on an ordinary script for a scheme patient.
    """
    from ..helpers import next_number
    return next_number(db, Claim, "CLM", "claim_number")


def claimable_lines(sale: Sale) -> list:
    """The lines a scheme is actually being asked to pay for.

    A script is not all-or-nothing. One line may be cash by the patient's choice
    or the scheme's rule, and another may not have been supplied at all. Sending
    those to the funder either overclaims, which is fraud, however accidental —
    or invites a rejection that holds up the whole claim. Both are avoided by
    asking the line, not the script.
    """
    out = []
    for item in sale.items:
        flags = _line_flags(item)
        if flags.get("not_dispensed") or flags.get("no_claim"):
            continue
        out.append(item)
    return out


def _line_flags(item) -> dict:
    """Read the per-line billing decisions off the script line behind a sale line.

    A POS sale has no script behind it, so the flags simply do not apply there.
    """
    link = getattr(item, "prescription_item", None)
    if link is None:
        return {}
    return {"no_claim": bool(getattr(link, "no_claim", False)),
            "not_dispensed": bool(getattr(link, "not_dispensed", False)),
            "claim_override": getattr(link, "claim_override", None)}


def defer_claim(db: Session, sale: Sale, patient: Patient, reason: str) -> Claim:
    """Hold a claim rather than lose it.

    Created against the sale exactly as a submitted claim would be, so nothing
    downstream has to know it was held; it simply has not been sent yet. The
    patient is liable for the whole amount until it is, because promising them
    otherwise commits money the funder has not agreed to.
    """
    claim = Claim(
        claim_number=_next_claim_number(db),
        sale_id=sale.id,
        patient_id=patient.id,
        medical_aid_id=patient.medical_aid_id,
        amount_claimed=sale.total,
        amount_approved=0.0,
        patient_liable=sale.total,
        # THE CURRENCY TRAVELS WITH THE AMOUNT. Taken from the sale here, at
        # the one moment it is certainly known, so no screen that adds claims
        # up has to remember the join — and the short-payments screen did
        # forget, reporting USD 15 and ZWG 2,000 as 2,015.
        currency_code=(sale.currency_code or "").upper(),
        status="deferred",
        deferred_reason=reason[:200],
        deferred_at=datetime.utcnow(),
        response_message=f"Held for later submission: {reason}",
    )
    db.add(claim)
    return claim


def submit_deferred(db: Session, claim: Claim) -> Claim:
    """Send a claim that was held. The adjudication is the ordinary one."""
    if claim.status != "deferred":
        raise ValueError(f"{claim.claim_number} is {claim.status}, not deferred.")
    sale = claim.sale
    patient = claim.patient
    claim.submit_attempts = (claim.submit_attempts or 0) + 1
    _adjudicate(claim, sale, patient)
    claim.submitted_at = datetime.utcnow()
    db.commit()
    return claim


#: What a scheme covers, as one rule used in two places.
#:
#: It was written inline inside `_adjudicate`, which meant the only way to know
#: what a patient would owe was to dispense the medicine and find out. The
#: dispensary needs the same answer *before* that — a dispenser handing over a
#: bag says "that is four dollars at the till", and cannot say it from a figure
#: that does not exist yet.
#:
#: The obvious source for that estimate was `pricing.price_basket`, which
#: already computes a patient portion. It is the wrong number and would have
#: been a bad bug: that service models the scheme's *regulated* price — a fee
#: model, a professional fee, a levy and an MMAP cap — while the sale a claim is
#: raised against is billed at shelf price. Two coherent calculations of two
#: different things. Showing one as the other is arithmetic on mismatched data,
#: and it would have been wrong by a plausible-looking margin on every scheme
#: line, which is the kind of wrong nobody catches.
#:
#: So the estimate calls this, and so does the adjudication. They cannot drift,
#: because there is nothing to drift from.
#:
#: This remains a *simulated* funder. A real scheme's own adjudication is the
#: authority and will differ; the screens say so, and the reconciliation after
#: dispensing is where the difference lands.
MEDICINE_COVER = 1.0      # schemes pay medicine lines in full
FRONT_SHOP_COVER = 0.8    # and four fifths of everything else


def asked_for(item) -> float:
    """What the scheme is being asked for on one sale line.

    The line total, unless somebody set the claim by hand and signed for it.
    The override does not change what the line COSTS — the patient covers the
    difference — so this is the only place it belongs: it moves what the funder
    is asked for and leaves the sale alone.

    Read off the script line rather than passed in, because every path that
    adjudicates a claim comes through here and one that took the line total
    directly would bill the funder a figure the screen never showed.
    """
    override = _line_flags(item).get("claim_override")
    if override is None:
        return float(item.line_total or 0.0)
    # Never more than the line is worth. The endpoint refuses it and the column
    # is a float somebody could have written directly.
    return round(min(float(override), float(item.line_total or 0.0)), 2)


def _apply_rule(lines: list[tuple]) -> tuple[float, float]:
    """(what was claimed, what a scheme would approve) for (product, amount) rows."""
    claimable_total = round(sum(amount for _, amount in lines), 2)
    medicine_total = sum(amount for product, amount in lines
                         if product and product.category == "medicine")
    other_total = round(claimable_total - medicine_total, 2)
    approved = round(medicine_total * MEDICINE_COVER
                     + other_total * FRONT_SHOP_COVER, 2)
    return claimable_total, approved


def estimate(db, patient, lines: list[tuple]) -> dict:
    """What the scheme will carry and what the patient will owe, before dispensing.

    `lines` are (product, quantity) as they stand on the script being built, and
    are priced the way the sale will be priced, because an estimate that does
    not agree with the sale three seconds later is worse than no estimate.

    Per UNIT: a script quantity is a count of tablets, and `unit_price` is what
    a pack costs despite its name. Multiplying the two told a patient their
    twenty-one capsules would come to $1,050 and then charged them $1.05 — or,
    before the sale was fixed too, actually took the $1,050.

    A line may also carry the two things a dispenser can set by hand and sign
    for, as (product, quantity, each, claim). Both are optional and both are
    None on almost every line, meaning "off the shelf, and ask the funder for
    what the line comes to".

    They are here because they were NOT, and the sentence two paragraphs above
    was therefore untrue. `_adjudicate` reads both off the sale through
    `asked_for`, so an authorised price reached the till and the claim, and
    this — the figure the dispenser reads while agreeing the money with the
    patient in front of them — went on quoting the catalogue. A script whose
    line had been authorised at $1.11 each showed a gross of $0.76 in the
    finish dialog and $2.55 on the row above it. The estimate disagreeing with
    the sale is exactly what this function exists not to do.

    A claim override never exceeds what the line comes to, the same clamp
    `asked_for` applies, because the endpoint that records one refuses a bigger
    figure and the column behind it is a float somebody could have written
    directly.
    """
    priced, claimed = [], []
    for line in lines:
        product, qty = line[0], line[1]
        each = line[2] if len(line) > 2 else None
        claim = line[3] if len(line) > 3 else None
        unit = product.per_unit() if each is None else float(each)
        amount = round(unit * max(1, int(qty or 1)), 2)
        priced.append((product, amount))
        # What the FUNDER is asked for, which the price does not decide. A hand
        # set claim moves this and leaves the line's own cost alone; the patient
        # covers the difference.
        claimed.append((product, amount if claim is None
                        else round(min(float(claim), amount), 2)))
    total = round(sum(amount for _, amount in priced), 2)

    # No membership is not a small shortfall, it is the whole bill. Said the
    # same way `_adjudicate` says it, so the estimate does not promise cover
    # that the claim will refuse three seconds later.
    if not patient or not patient.medical_aid_id or not patient.medical_aid_number:
        return {
            "total": total, "scheme_pays": 0.0, "patient_pays": total,
            "covered": False,
            "why": ("No active membership on file, so the patient pays the "
                    "whole amount." if patient and patient.medical_aid_id
                    else ""),
        }

    claimable_total, approved = _apply_rule(claimed)
    approved = min(approved, claimable_total, total)
    return {
        "total": total,
        "scheme_pays": approved,
        "patient_pays": round(total - approved, 2),
        "covered": True,
        "scheme": patient.medical_aid.name if patient.medical_aid else "",
        "why": "",
    }


def _adjudicate(claim: Claim, sale: Sale, patient: Patient) -> None:
    if not patient.medical_aid_id or not patient.medical_aid_number:
        claim.status = "rejected"
        claim.amount_approved = 0.0
        claim.patient_liable = sale.total
        claim.response_message = "Rejected: member has no active medical aid membership on file."
    else:
        # One rule, applied here and by the estimate the dispensary shows.
        lines = claimable_lines(sale)
        claimable_total, approved = _apply_rule(
            [(i.product, asked_for(i)) for i in lines])
        # Never more than the scheme was asked for: lines flagged cash or
        # not dispensed are the patient's, not the funder's.
        claim.amount_approved = min(approved, claimable_total, sale.total)
        claim.patient_liable = round(sale.total - claim.amount_approved, 2)
        if claim.patient_liable <= 0.005:
            claim.status = "approved"
            claim.patient_liable = 0.0
            claim.response_message = f"Approved in full by {patient.medical_aid.name} ({patient.medical_aid.scheme_code})."
        else:
            claim.status = "partial"
            claim.response_message = (
                f"Partially approved by {patient.medical_aid.name}: "
                f"levy of {claim.patient_liable:.2f} payable by patient."
            )


def submit_claim(db: Session, sale: Sale, patient: Patient, *, user=None) -> Claim:
    """Claim for a dispensing: through the switch where there is one.

    THE SWITCH FIRST, AND THE LOCAL RULE ONLY IF THERE IS NO SWITCH.

    Everything below the `claim_switch.send` call is what this function has
    always done, and it still runs for every pharmacy that has not got a funder
    routed to a real switch - which today is all of them. What it produces is
    an adjudication made in this software, so it is a stand-in and not an
    answer; `claim_switch` is where a real one comes from, and the register in
    `integrations.py` is where the difference is written down.
    """
    from . import claim_switch

    claim = Claim(
        claim_number=_next_claim_number(db),
        sale_id=sale.id,
        patient_id=patient.id,
        medical_aid_id=patient.medical_aid_id,
        amount_claimed=sale.total,
        currency_code=(sale.currency_code or "").upper(),
    )
    # ADDED BEFORE THE SWITCH IS ASKED, because the claim has to exist for its
    # own trail and for the supporting document queued against it to point at
    # anything. Nothing is committed here: the sale around this is unfinished.
    db.add(claim)
    db.flush()

    sent = claim_switch.send(db, sale, patient, claim, user=user)
    if sent is not None:
        # The funder answered, or refused, or could not be reached, and
        # `claim_switch` has recorded which on the claim and in its trail.
        return claim

    _adjudicate(claim, sale, patient)
    claim.submitted_at = datetime.utcnow()
    claim.submit_attempts = 1
    db.flush()

    # THE TRAIL, FROM THE FIRST EVENT. `submitted_at` holds the LAST
    # submission, so a claim corrected and resent reads as sent on the day it
    # was corrected — the date that loses a deadline argument the pharmacy
    # should win. The column stays, because every screen reads it; this is the
    # record underneath that can still answer when it first went.
    claim_trail.record(db, claim.id, "created", at=claim.created_at,
                       currency=claim.currency_code,
                       amount=claim.amount_claimed)
    claim_trail.record(db, claim.id, "submitted", at=claim.submitted_at,
                       currency=claim.currency_code,
                       amount=claim.amount_claimed,
                       said="Sent to the funder.")
    return claim


#: A claim in one of these has been put to the funder in some form, so taking
#: the sale back means taking the claim back too.
#:
#: `submitted` and `deferred` are here because they were NOT, and that was the
#: case a patient actually walks away in: they are told at the counter that the
#: scheme has left them a shortfall, they decide to try a pharmacy that will not,
#: and the sale is reversed before the funder has answered. The claim was left
#: standing, so the pharmacy had billed a scheme for medicine it had taken back,
#: and the first anybody knew of it was a remittance weeks later.
#:
#: `reversed` is excluded because it is done, and `rejected` because the funder
#: has already refused it — there is nothing to take back and saying so twice
#: would overwrite the reason they gave.
REVERSIBLE = ("submitted", "approved", "partial", "deferred")


def may_reverse(claim: Claim | None) -> bool:
    """Whether this claim still has to be taken back off the funder.

    Asked here rather than at each call site because there are two — a void and
    a credit note — and they had the same list written out separately. They also
    had the SHORTER list, which is how `submitted` came to be missed in both.
    """
    return bool(claim) and claim.status in REVERSIBLE


def reverse_claim(db: Session, claim: Claim) -> Claim:
    claim.status = "reversed"
    claim.response_message += " | Claim reversed."
    return claim
