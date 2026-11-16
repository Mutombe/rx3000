"""What patients asked for, what it was worth, and how long they waited.

TWO LINES OF FUNGI'S LIST, AND THEY ARE THE SAME TABLE

    Patient request missed opportunity value tracker
    KPI - follow up turn around time to delivery for patient request

A patient opens the app, sees a repeat is due and says they would like it.
That is a `RepeatRequest`: a person, a line of a script, a want (collect or
deliver) and a clock starting. Everything either of those two lines asks for
is in that row and in what happened after it.

WHAT "MISSED OPPORTUNITY" HONESTLY MEANS

A request that never became a supply. There are three ways that happens and
they are not the same thing, so they are counted separately and never summed
into one accusing number:

    declined    the pharmacy said no, and said why. Often correct - the
                repeats are used up, the script has expired - and the reason
                is carried here so the total can be read rather than reacted
                to.
    cancelled   the patient changed their mind. Not a failure of the
                pharmacy at all, and the commonest reason a tracker like
                this is dismissed as wrong is that it blames the shop for
                these.
    stale       nobody answered, or it was marked ready and never left. This
                is the one worth acting on, and it is the one that was
                invisible: an unanswered request makes no noise.

The VALUE of a missed request is what the line would have sold for, worked
out the way the till would have worked it out: the price override on the
line where there is one, the product's selling price where there is not,
times the quantity. It is not revenue that was lost in an accounting sense -
some of it would have been dispensed anyway at the counter a week later - and
this says so rather than pretending to a precision it does not have.

WHAT "TURN AROUND TIME TO DELIVERY" HONESTLY MEANS

Two clocks, and a pharmacy that measures only the first will congratulate
itself:

    answered    asked -> the pharmacy said yes or no. This is the pharmacy's
                own responsiveness, and the only part of it they control
                entirely.
    in hand     asked -> the medicine was actually handed over. The
                dispensing is what proves that, and for a delivery the
                waybill's own delivered_at is preferred where there is one,
                because a dispensing is when the bag was packed and the
                patient cares when it arrived.

Both are reported as a MEDIAN as well as a mean. One request that sat over a
long weekend drags a mean of nine requests past two days and makes a
responsive month look like a bad one; the median says what the ordinary
patient experienced, which is the thing a KPI is for.

Requests still open have NO turnaround yet and are excluded from both, and
the count of them is reported beside the figures - because a month that answered
four of its twelve requests in an hour each has not got a one hour
turnaround.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (Dispensing, Patient, PrescriptionItem, Product,
                      RepeatRequest, Waybill)

#: After this long with nobody answering, a request is not pending, it is
#: forgotten. Three days rather than one: a pharmacy is shut on Sunday and a
#: tracker that calls Saturday's request stale on Monday morning is a tracker
#: that cries wolf.
STALE_AFTER_DAYS = 3


def _money(value) -> float:
    return round(float(value or 0.0), 2)


def _line_value(item: PrescriptionItem, product: Product | None) -> float:
    """What this line would have sold for, the way the till works it out."""
    each = item.unit_price_override
    if each is None:
        each = (product.sep_price if product else 0.0) or 0.0
    return _money(float(each) * max(1, int(item.quantity or 1)))


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return round(ordered[middle], 2)
    return round((ordered[middle - 1] + ordered[middle]) / 2, 2)


def performance(db: Session, *, days: int = 30,
                branch_id: int | None = None) -> dict:
    """Every request asked in the window, what became of it, and how long it took."""
    days = max(1, min(365, int(days or 30)))
    since = datetime.utcnow() - timedelta(days=days)
    now = datetime.utcnow()

    rows = (db.query(RepeatRequest, PrescriptionItem, Product, Patient)
            .join(PrescriptionItem,
                  PrescriptionItem.id == RepeatRequest.prescription_item_id)
            .outerjoin(Product, Product.id == PrescriptionItem.product_id)
            .outerjoin(Patient, Patient.id == RepeatRequest.patient_id)
            .filter(RepeatRequest.asked_at >= since)
            .order_by(RepeatRequest.asked_at.desc())
            .all())

    if not rows:
        return _nothing(days)

    item_ids = [item.id for _, item, _, _ in rows]
    # WHEN EACH LINE ACTUALLY WENT OUT. One query for all of them: asking per
    # request is the shape that makes a tracker take four seconds on a month with
    # three hundred requests in it.
    handed: dict[int, datetime] = {}
    for item_id, when in (db.query(Dispensing.prescription_item_id,
                                   func.min(Dispensing.dispensed_at))
                          .filter(Dispensing.prescription_item_id.in_(item_ids),
                                  Dispensing.dispensed_at >= since)
                          .group_by(Dispensing.prescription_item_id).all()):
        if item_id and when:
            handed[int(item_id)] = when

    # And when a DELIVERY reached the door, which is a different moment and
    # the one a patient means by "how long did it take".
    patient_ids = [p.id for _, _, _, p in rows if p]
    delivered: dict[int, datetime] = {}
    if patient_ids:
        for pid, when in (db.query(Waybill.patient_id,
                                   func.max(Waybill.delivered_at))
                          .filter(Waybill.patient_id.in_(patient_ids),
                                  Waybill.status == "delivered",
                                  Waybill.delivered_at.isnot(None),
                                  Waybill.delivered_at >= since)
                          .group_by(Waybill.patient_id).all()):
            if pid and when:
                delivered[int(pid)] = when

    supplied: list[dict] = []
    missed: list[dict] = []
    open_now: list[dict] = []
    answer_hours: list[float] = []
    hand_hours: list[float] = []
    deliver_hours: list[float] = []
    collect_hours: list[float] = []

    for request, item, product, patient in rows:
        value = _line_value(item, product)
        went = handed.get(item.id)
        if went is not None and went < request.asked_at:
            went = None
        arrived = delivered.get(patient.id) if patient else None
        if arrived is not None and arrived < request.asked_at:
            arrived = None
        # A delivery's end is the door, where the door is recorded.
        ended = (arrived if (request.want == "deliver" and arrived) else went)

        said = {
            "id": request.id,
            "asked_at": request.asked_at.isoformat() if request.asked_at else None,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else "A patient no longer on file"),
            "patient_id": patient.id if patient else None,
            "medicine": product.name if product else "A medicine no longer on file",
            "quantity": int(item.quantity or 0),
            "want": request.want,
            "status": request.status,
            "value": value,
            "reason": request.reason or "",
        }

        if request.answered_at and request.asked_at:
            answer_hours.append(
                (request.answered_at - request.asked_at).total_seconds() / 3600.0)
        if ended and request.asked_at:
            waited = (ended - request.asked_at).total_seconds() / 3600.0
            hand_hours.append(waited)
            (deliver_hours if request.want == "deliver"
             else collect_hours).append(waited)
            said["waited_hours"] = round(waited, 1)

        if ended or request.status == "collected":
            supplied.append(said)
            continue
        if request.status in ("declined", "cancelled"):
            said["missed"] = request.status
            missed.append(said)
            continue
        # Still open. Stale once nobody has moved it for long enough.
        age = (now - request.asked_at).total_seconds() / 86400.0 \
            if request.asked_at else 0.0
        said["waiting_days"] = round(age, 1)
        if age > STALE_AFTER_DAYS:
            said["missed"] = "stale"
            missed.append(said)
        else:
            open_now.append(said)

    by_kind = {"declined": 0.0, "cancelled": 0.0, "stale": 0.0}
    counts = {"declined": 0, "cancelled": 0, "stale": 0}
    for row in missed:
        by_kind[row["missed"]] = _money(by_kind[row["missed"]] + row["value"])
        counts[row["missed"]] += 1

    asked = len(rows)
    missed_value = _money(sum(row["value"] for row in missed))
    supplied_value = _money(sum(row["value"] for row in supplied))

    return {
        "days": days,
        "asked": asked,
        "supplied": len(supplied),
        "missed": len(missed),
        "still_open": len(open_now),
        "missed_value": missed_value,
        "supplied_value": supplied_value,
        "value_asked_for": _money(missed_value + supplied_value
                                  + sum(r["value"] for r in open_now)),
        # The three ways a request ends without a supply, kept apart. See the
        # note at the top: one number here would read as an accusation.
        "why_missed": [
            {"kind": "stale", "count": counts["stale"],
             "value": by_kind["stale"],
             "said": "Nobody answered, or it was marked ready and never left. "
                     "The only one of the three that is nobody's decision."},
            {"kind": "declined", "count": counts["declined"],
             "value": by_kind["declined"],
             "said": "The pharmacy said no, and why. Often right: the repeats "
                     "are used up or the script has expired."},
            {"kind": "cancelled", "count": counts["cancelled"],
             "value": by_kind["cancelled"],
             "said": "The patient changed their mind. Not the shop's to fix."},
        ],
        "turnaround": {
            "answered_median_hours": _median(answer_hours),
            "answered_mean_hours": (round(sum(answer_hours) / len(answer_hours), 1)
                                    if answer_hours else None),
            "answered_of": len(answer_hours),
            "in_hand_median_hours": _median(hand_hours),
            "in_hand_mean_hours": (round(sum(hand_hours) / len(hand_hours), 1)
                                   if hand_hours else None),
            "in_hand_of": len(hand_hours),
            "delivered_median_hours": _median(deliver_hours),
            "delivered_of": len(deliver_hours),
            "collected_median_hours": _median(collect_hours),
            "collected_of": len(collect_hours),
            # Said out loud, because a median over four of twelve requests is
            # a median over four requests.
            "said": _turnaround_said(len(hand_hours), asked),
        },
        "rows": missed + open_now,
        "worst": sorted(missed, key=lambda r: -r["value"])[:10],
        "stale_after_days": STALE_AFTER_DAYS,
    }


def _turnaround_said(measured: int, asked: int) -> str:
    if not asked:
        return "Nobody asked for anything in this window."
    if not measured:
        return ("Nothing asked for in this window has reached a patient yet, "
                "so there is no waiting time to report. The requests "
                "themselves are counted above.")
    if measured < asked:
        return ("Measured over the %d request%s that have actually reached a "
                "patient, out of %d asked for."
                % (measured, "" if measured == 1 else "s", asked))
    return "Measured over every request asked for in this window."


def _nothing(days: int) -> dict:
    return {
        "days": days, "asked": 0, "supplied": 0, "missed": 0, "still_open": 0,
        "missed_value": 0.0, "supplied_value": 0.0, "value_asked_for": 0.0,
        "why_missed": [], "rows": [], "worst": [],
        "stale_after_days": STALE_AFTER_DAYS,
        "turnaround": {
            "answered_median_hours": None, "answered_mean_hours": None,
            "answered_of": 0, "in_hand_median_hours": None,
            "in_hand_mean_hours": None, "in_hand_of": 0,
            "delivered_median_hours": None, "delivered_of": 0,
            "collected_median_hours": None, "collected_of": 0,
            "said": "Nobody asked for anything in this window.",
        },
        "said": ("No patient asked for a repeat through the app in the last "
                 "%d days. That is a fact about the app rather than about the "
                 "repeat book: what fell due and was never collected is on the "
                 "repeat tracker." % days),
    }


def export_rows(db: Session, *, days: int = 30) -> list[dict]:
    """One row per request that did not become a supply, worth most first."""
    said = performance(db, days=days)
    out = []
    for row in sorted(said["rows"], key=lambda r: -r["value"]):
        out.append({
            "asked_on": (row["asked_at"] or "")[:10],
            "patient": row["patient"],
            "medicine": row["medicine"],
            "quantity": row["quantity"],
            "wanted": "Delivered" if row["want"] == "deliver" else "To collect",
            "outcome": {
                "stale": "Nobody answered",
                "declined": "The pharmacy said no",
                "cancelled": "The patient cancelled",
            }.get(row.get("missed") or "", "Still open"),
            "reason": row.get("reason") or "",
            "waiting_days": row.get("waiting_days"),
            "value": row["value"],
        })
    return out


def turnaround_rows(db: Session, *, days: int = 30) -> list[dict]:
    """The KPI as a table: one row per measure, with what it was measured over."""
    said = performance(db, days=days)
    t = said["turnaround"]
    rows = [
        {"measure": "Answered", "median_hours": t["answered_median_hours"],
         "mean_hours": t["answered_mean_hours"], "measured_over": t["answered_of"],
         "what": "Asked, to the pharmacy saying yes or no."},
        {"measure": "In the patient's hands", "median_hours": t["in_hand_median_hours"],
         "mean_hours": t["in_hand_mean_hours"], "measured_over": t["in_hand_of"],
         "what": "Asked, to the medicine being handed over."},
        {"measure": "Delivered", "median_hours": t["delivered_median_hours"],
         "mean_hours": None, "measured_over": t["delivered_of"],
         "what": "The ones that went out with a driver, to the door."},
        {"measure": "Collected", "median_hours": t["collected_median_hours"],
         "mean_hours": None, "measured_over": t["collected_of"],
         "what": "The ones the patient came in for."},
    ]
    for row in rows:
        # NEVER A DASH, AND NEVER A BLANK EITHER. A measure with nothing
        # behind it says so IN THE CELL somebody is reading, because a blank
        # numeric cell in a spreadsheet reads as nought to every pair of eyes
        # and to every SUM written under it.
        if not row["measured_over"]:
            row["median_hours"] = "Nothing to measure"
            row["mean_hours"] = "Nothing to measure"
            row["what"] += " No request in this window reached this point."
        elif row["mean_hours"] is None:
            row["mean_hours"] = "Only the usual wait is kept for this one"
    return rows


def missed_today(db: Session) -> dict:
    """The one-line version, for the dashboard."""
    said = performance(db, days=30)
    return {"count": said["missed"], "value": said["missed_value"],
            "still_open": said["still_open"]}
