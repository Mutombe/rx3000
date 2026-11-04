"""The calls behind one dispensing: what a funder was asked and what they said.

THE EVIDENCE WAS KEPT IN A PLACE ONLY AN ADMINISTRATOR LOOKS. Every call this
software makes to a switch is written into `gateway_transactions` with the
request and the answer word for word, and the only screen that read them was
the switch log on the Admin tab. So the question a pharmacist actually asks -
"this one did not go through, what happened?" - was asked on the dispensing
and answered on a different screen, by a different person, if at all.

This gathers the calls that belong to one handover so the dispensing itself
can show them. It is a read over an audit table and nothing here writes.

HOW A CALL IS TIED TO A DISPENSING, which is the whole difficulty. A claim
call carries the claim number in its request, so that link is exact and is
labelled as such. A fingerprint verify happens BEFORE any claim exists - it is
a question about a member, asked while they stand at the counter - so there is
nothing in it to join on but the membership number and the clock. Those rows
are matched on the number and a window around the sale, and reported as having
been matched that way: a call that merely happened at the same minute as this
dispensing must not be presented as part of it, because the next person to
read the screen will act on what it says.
"""
import json
from datetime import timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

#: How far either side of the sale a fingerprint call is taken to belong to it.
#: A verify is pressed seconds before the sale is settled; twenty minutes is
#: slack for a counter queue, and not so wide that yesterday's visit is caught.
WINDOW = timedelta(minutes=20)

#: What the row's answer is called, in the order worth trying - all of them
#: shapes a switch's error body comes back in.
#:
#: `said` USED TO LEAD THIS LIST AND IS NOT ON IT. That key is this software's
#: own sentence about the call, which the successful-answer path stores
#: alongside the switch's reply, so a claim the funder refused printed "A call
#: was refused: " followed by the very sentence already shown on the line
#: above it - the claim's message quoted back as though it were the wire's.
#: What this row is for is the switch's own words, and where the body holds
#: nothing but ours, the row says a call was refused and leaves the words to
#: the claim.
SAID_KEYS = ("message", "error", "detail", "statusMessage", "reason")


def _said(raw: str) -> str:
    """One sentence out of a stored body, or nothing rather than a guess."""
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        body = json.loads(text)
    except ValueError:
        # Truncated at eight thousand characters where it was written, or never
        # JSON. The characters are better than silence.
        return text[:200]
    if isinstance(body, dict):
        # THEIR MESSAGES, WHERE THE BODY IS A CAPTURE RESULT. A refused claim
        # stores the funder's whole answer, whose messages carry their type -
        # and the one that decided it is the refusal, not whichever arrived
        # first. The rest are on the claim.
        rows = body.get("messages")
        if isinstance(rows, list):
            said = [str(r.get("said") or r.get("theirs") or "").strip()
                    for r in rows if isinstance(r, dict)
                    and str(r.get("kind") or "") == "refused"]
            if any(said):
                return next(s for s in said if s)[:400]
        for key in SAID_KEYS:
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:400]
            if isinstance(value, dict):
                for inner in SAID_KEYS:
                    deep = value.get(inner)
                    if isinstance(deep, str) and deep.strip():
                        return deep.strip()[:400]
    return ""


def _row(call, linked_by: str) -> dict:
    """One call, as a screen reads it. The bodies stay where they are.

    The request and the answer in full are eight thousand characters each and
    are fetched one at a time from `/api/gateway/transactions/{id}` when
    somebody opens one. Carrying both for every call on a list would be half a
    megabyte nobody reads.
    """
    return {
        "transaction_id": call.transaction_id,
        "kind": call.kind or "",
        "status": call.status or "",
        "error_code": call.error_code or "",
        "http_status": call.http_status,
        "at": call.created_at,
        "duration_ms": call.duration_ms,
        "said": _said(call.response_json),
        # Whether the switch was told this was a test. A rehearsal and a claim
        # are the same row otherwise, and the difference is whether any money
        # was ever going to follow.
        "filed_as_test": bool(getattr(call, "filed_as_test", True)),
        # WHETHER THIS IS THIS DISPENSING'S CALL OR ONLY ONE NEARBY.
        # "claim" is exact: the claim number is in the request. "member and
        # time" is a fingerprint matched on the membership number and the
        # clock, which is the best there is and is not the same thing.
        "linked_by": linked_by,
    }


def for_sale(db: Session, sale, patient=None) -> list[dict]:
    """Every call that belongs to this sale, newest first.

    Empty where the sale was never claimed, which is most of them - a cash
    handover asks nobody anything, and the screen says so in words rather
    than drawing an empty table.
    """
    from ..models import Claim, GatewayTransaction

    if sale is None:
        return []

    found: dict[str, dict] = {}

    # ---- the claim's own calls, linked by the claim number ---------------
    claims = db.query(Claim).filter(Claim.sale_id == sale.id).all()
    numbers = [c.claim_number for c in claims if (c.claim_number or "").strip()]
    pointers = [c.capture_transaction_id for c in claims
                if (c.capture_transaction_id or "").strip()]
    if numbers or pointers:
        tests = [GatewayTransaction.request_json.contains(n) for n in numbers]
        if pointers:
            tests.append(GatewayTransaction.transaction_id.in_(pointers))
        for call in (db.query(GatewayTransaction).filter(or_(*tests))
                     .order_by(GatewayTransaction.created_at.desc())
                     .limit(50).all()):
            found[call.transaction_id] = _row(call, "claim")

    # ---- the fingerprint, linked by the member and the clock -------------
    #
    # BOTH HALVES OF THEIR SECTION 4, not just the second one. "ENROL once
    # per beneficiary, then for every claim event call VERIFY" - and this
    # matched only the verify, so the enrolment that happened at this counter
    # ninety seconds earlier, and which is the whole reason the verify had
    # anything to match against, did not appear on the dispensing it belongs
    # to. A member is enrolled once in their life and it is nearly always
    # during the dispensing that first needed it, so that row is the one most
    # worth having and was the one certain to be missing.
    member = str(getattr(patient, "medical_aid_number", "") or "").strip()
    when = sale.created_at or getattr(sale, "sale_date", None)
    if member and when is not None:
        for call in (db.query(GatewayTransaction)
                     .filter(GatewayTransaction.kind.in_(("biometric", "enrolment")),
                             GatewayTransaction.created_at >= when - WINDOW,
                             GatewayTransaction.created_at <= when + WINDOW,
                             GatewayTransaction.request_json.contains(member))
                     .order_by(GatewayTransaction.created_at.desc())
                     .limit(20).all()):
            found.setdefault(call.transaction_id, _row(call, "member and time"))

    return sorted(found.values(),
                  key=lambda r: (r["at"] is not None, r["at"]), reverse=True)


def counts_for_claims(db: Session, claim_ids: list[int]) -> dict[int, dict]:
    """How many calls each claim has and whether any of them failed.

    For a list, where a count and a worst case are what a row has space for
    and the detail is one press away. One query over the claim numbers rather
    than one per row, because this feeds a page of two hundred.
    """
    from ..models import Claim, GatewayTransaction

    if not claim_ids:
        return {}

    claims = db.query(Claim.id, Claim.claim_number).filter(
        Claim.id.in_(claim_ids)).all()
    by_number = {(number or "").strip(): cid for cid, number in claims
                 if (number or "").strip()}
    if not by_number:
        return {}

    out: dict[int, dict] = {}
    calls = (db.query(GatewayTransaction)
             .filter(or_(*[GatewayTransaction.request_json.contains(n)
                           for n in by_number]))
             .order_by(GatewayTransaction.created_at.desc()).limit(2000).all())
    for call in calls:
        for number, cid in by_number.items():
            if number not in (call.request_json or ""):
                continue
            seen = out.setdefault(cid, {"calls": 0, "worst": "", "said": ""})
            seen["calls"] += 1
            # THE ONE WORTH LOOKING AT IS THE ONE THAT DID NOT WORK, so a
            # failure holds the row even where a later retry succeeded: the
            # retry is visible in the count and the fault is what somebody is
            # looking for.
            if call.status in ("NOT_SENT", "FAILED", "REJECTED") and not seen["worst"]:
                seen["worst"] = call.status
                seen["said"] = _said(call.response_json)
            elif not seen["worst"] and not seen["said"]:
                seen["said"] = _said(call.response_json)
            break
    return out
