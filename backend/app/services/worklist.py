"""What the dispensary has to do today, in the order it should be done.

Three questions a dispenser asks every morning, currently answered by opening
three screens and remembering:

* What is booked in and waiting?
* Which of it cannot wait?
* Who is due a repeat and has not come in?

Ordering is the whole value. A queue sorted by booking time treats a paediatric
antibiotic and a vitamin refill as equally urgent, and a queue sorted by severity
alone puts a schedule 4 booked for five o'clock ahead of one booked for nine.
Both matter, so both are used: severity first in bands, booking time within a
band. That is how a dispensary actually works: the urgent tray, then in order.

Severity here is not the drug schedule. A schedule is a legal classification and
this is a clinical urgency, and conflating them puts a controlled sleeping tablet
above a child's antibiotic.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import (Dispensing, Patient, Prescription, PrescriptionItem,
                      Product, User)
from .. import branch_scope
from .. import schedule_policy
from . import sig


def started_here():
    """Work waiting at a counter this person may stand at. None means all.

    WHY THIS HAS TO EXIST, AND WHY IT IS NOT A `branch_id` COLUMN

    `branch_scope.install` filters every query on a model in
    `branch_scoped_models`, and the dispensary worklist is made of
    `Prescription` and `PrescriptionItem`, which are in neither that list nor
    able to be: a prescription HAS no branch. There is no column. So the
    automatic filter, which is the thing that makes a missed `WHERE` harmless
    everywhere else in this codebase, could not reach this screen, and the
    whole dispensary queue was answered group-wide to everybody.

    Measured before the fix, on the two-branch tenant: a dispenser scoped to
    Bulawayo alone was served all 456 of Central's waiting lines, while the
    till's awaiting-payment list beside it correctly returned 0. Same session,
    same scope - one screen honoured it because `Sale` carries the column and
    one could not.

    THE ONLY HONEST LINK TO A PLACE IS WHO CAPTURED IT

    A waiting script has no sale yet, no dispensing yet and no branch of its
    own. What it has is `started_by_id`, the dispenser who typed it in, and
    that person was standing somewhere. The medicine is going over that
    counter, which is exactly the rule `branch_scope` already applies to a
    `Waybill`: "work handed to somebody standing in one shop."

    TWO THINGS STAY VISIBLE EVERYWHERE, DELIBERATELY

    A script with no starter at all (imported, or captured by a job), and one
    started by somebody who is not placed in a branch - head office, the
    group pharmacist, a locum nobody has assigned. Both are the NULL-is-the-
    group reading `branch_scope` already takes for a `JournalEntry`, and both
    fail safe in the direction that matters here: work stays visible to
    somebody rather than disappearing out of every queue in the group. A
    prescription nobody can see is a patient nobody serves.
    """
    reach = branch_scope.visible_branch_ids()
    if reach is None or branch_scope.is_unscoped():
        return None
    return or_(
        Prescription.started_by_id.is_(None),
        Prescription.started_by_id.in_(
            select(User.id).where(or_(User.branch_id.is_(None),
                                      User.branch_id.in_(reach)))
        ),
    )

# Conditions where a missed dose matters within hours rather than days. Held
# here as a list rather than a column because it is clinical judgement that a
# pharmacy may want to adjust, and because inventing a per-product severity
# field would leave five hundred rows for somebody to fill in.
URGENT_CATEGORIES = {
    "antibiotic", "antiretroviral", "arv", "insulin", "anticoagulant",
    "antiepileptic", "anticonvulsant", "cardiac", "oncology", "tb",
}
URGENT_WORDS = (
    "insulin", "warfarin", "amoxicillin", "co-amoxiclav", "ceftriaxone",
    "phenytoin", "carbamazepine", "sodium valproate", "efavirenz",
    "tenofovir", "lamivudine", "rifampicin", "isoniazid", "salbutamol",
    "adrenaline", "epinephrine", "glyceryl trinitrate", "digoxin",
)

# Chronic markers. A chronic patient who misses a collection is a different
# problem from a walk-in who does: the medicine is holding something in check.
CHRONIC_WORDS = (
    "diabet", "hypertens", "asthma", "epilep", "hiv", "cardiac", "heart",
    "thyroid", "arthrit", "copd", "renal", "kidney", "cholesterol",
)


def _severity(product: Product, patient: Patient | None) -> tuple[int, str]:
    """Urgency band and why, so a dispenser can see the reason not just the rank.

    Bands rather than a score. A score invites false precision — nobody can say
    an antibiotic is 7.4 urgent, and a band is what a tray physically is.
    """
    name = (product.name or "").lower()
    ingredient = (product.active_ingredient or "").lower()
    category = (product.category or "").lower()

    if any(word in name or word in ingredient for word in URGENT_WORDS):
        return 1, "time-critical medicine"
    if category in URGENT_CATEGORIES:
        return 1, "time-critical category"

    conditions = ((patient.chronic_conditions or "") if patient else "").lower()
    if conditions and any(word in conditions for word in CHRONIC_WORDS):
        return 2, "chronic patient"
    if (product.schedule or 0) >= 5:
        # Controlled, so it needs care and a register entry, but that is
        # process urgency, not clinical, so it sits below a chronic patient.
        return 3, (f"{schedule_policy.code_for(product.schedule)}, "
                   "register entry required")
    if (product.schedule or 0) >= 2:
        return 4, "prescription medicine"
    return 5, "routine"


BAND_LABELS = {
    1: "Time-critical",
    2: "Chronic",
    3: "Controlled",
    4: "Prescription",
    5: "Routine",
}


def _pending_base(db: Session):
    """The filter that defines "waiting to be dispensed".

    One expression, used by the list and by the count, so the sidebar badge and
    the worklist panel cannot answer the same question differently.
    """
    query = (db.query(PrescriptionItem)
             .join(Prescription,
                   PrescriptionItem.prescription_id == Prescription.id)
             .filter(Prescription.status.notin_(("draft", "cancelled")))
             .filter(PrescriptionItem.not_dispensed.is_(False)))
    # BRANCH, HERE RATHER THAN IN THE TWO CALLERS. The list and the badge both
    # come through this expression precisely so they cannot disagree, and a
    # queue scoped in one of them and not the other would put a number on the
    # tab that the panel below it never explains.
    mine = started_here()
    return query if mine is None else query.filter(mine)


def _handed_out():
    """How much of each prescription line has already gone out.

    One grouped aggregate, joined once. Shared by the count and the list so the
    sidebar badge and the worklist panel cannot answer the same question
    differently, which is the whole reason `_pending_base` exists too.
    """
    return (
        select(Dispensing.prescription_item_id.label("item_id"),
               func.coalesce(func.sum(Dispensing.quantity), 0).label("qty"))
        .group_by(Dispensing.prescription_item_id)
        .subquery()
    )


def pending_count(db: Session) -> int:
    """How many lines are waiting, counted in SQL.

    This was a correlated subquery — a SUM over the dispensings re-evaluated
    once for every prescription line the database considered. Correct, and it
    cost 1.1 seconds for a badge that refreshes on every navigation, because
    the work is quadratic in the size of the queue rather than linear.

    The same figure comes out of a single grouped aggregate joined once, which
    is what `pending()` uses, so the two now share the expression rather than
    describing the same rule two ways.
    """
    handed_out = _handed_out()
    already = func.coalesce(handed_out.c.qty, 0)
    return int(
        _pending_base(db)
        .outerjoin(handed_out, handed_out.c.item_id == PrescriptionItem.id)
        .filter(func.coalesce(PrescriptionItem.quantity, 0) > already)
        .with_entities(func.count())
        .order_by(None)
        .scalar() or 0
    )


def pending(db: Session, *, limit: int = 60) -> tuple[list[dict], int, list[dict]]:
    """Everything captured and not yet dispensed, worst first then oldest first.

    SIXTY, NOT TWO HUNDRED.

    The panel shows about six rows at a time and the tab reports the true
    total beside it, so two hundred was thirty screens of scrolling that
    nobody reaches — and it is fetched again after every dispense, which is
    the moment a dispenser is waiting for the screen to be ready for the next
    patient. Sixty is ten screens, which is well past the point where anybody
    stops scrolling and searches instead.

    The band counts and the totals are still taken from the whole backlog, so
    the numbers do not shrink as the queue grows.

    Returns the visible rows *and* the true count. A queue is one of the few
    places a cap is genuinely right, nobody works a list of five thousand, but
    the count must not be the cap. Reporting the limit as the total is how a
    backlog of eight hundred reads as two hundred, and it is the same mistake
    this codebase has now made in five separate places.
    """
    # How much of each line has already gone out, summed in the database.
    #
    # This used to be `sum(d.quantity for d in item.dispensings)` inside the
    # loop below: one lazy load per prescription line. Every line of every
    # script that was not a draft got loaded and then asked about individually:
    # two and a half thousand rows became two thousand six hundred and ninety
    # eight queries. On a laptop that is seven seconds. Against a hosted
    # database it is four minutes, so the screen never arrived at all — the
    # request timed out and the dispensary worklist simply did not load in
    # production while working locally, which is the shape of every bug in this
    # file's history.
    #
    # Joined rather than fetched separately so the database also does the
    # filtering: a line that has been fully dispensed never leaves the server.
    handed_out = _handed_out()
    already = func.coalesce(handed_out.c.qty, 0)

    rows = (
        db.query(PrescriptionItem, Prescription, Product, already)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .outerjoin(handed_out, handed_out.c.item_id == PrescriptionItem.id)
        .filter(Prescription.status.notin_(("draft", "cancelled")))
        .filter(PrescriptionItem.not_dispensed.is_(False))
        .filter(func.coalesce(PrescriptionItem.quantity, 0) > already)
    )
    # THE SAME BRANCH RULE, WRITTEN AGAIN, AND WHY.
    #
    # `_pending_base` says it exists so "the sidebar badge and the worklist
    # panel cannot answer the same question differently" - but this query does
    # not call it. It repeats the two filters by hand and shares only
    # `_handed_out`, so the guarantee in that docstring was already only half
    # true, and scoping `_pending_base` alone moved the badge to 134 while
    # this panel still showed all 456. Measured, not supposed.
    #
    # Left as two expressions rather than merged, because this query selects
    # four entities and that one selects one, and `with_entities` across the
    # join would be a bigger change than the leak warrants. The guard
    # `qa/a-queue-belongs-to-one-counter.py` asserts the two agree, which is
    # the protection the shared helper was supposed to provide.
    mine = started_here()
    if mine is not None:
        rows = rows.filter(mine)
    rows = rows.all()
    if not rows:
        # Zero, written out. This line read `return [], total, []` and `total`
        # is not defined here - it is a name from `due_reminders` further down
        # the file - so an empty queue raised NameError and the whole rail,
        # every tile and all five panels, came back 500. The one state nobody
        # tests is the one where there is nothing to do, and it is the state a
        # new installation opens in.
        return [], 0, []

    patients = {
        p.id: p for p in
        db.query(Patient).filter(
            Patient.id.in_({s.patient_id for _i, s, _p, _q in rows if s.patient_id})).all()
    }
    # Scripts somebody has put down on purpose. Still on the queue — they are
    # still owed — but marked, and below everything that can be worked, so the
    # next patient called is not one who cannot be served. One query for the
    # lot, not one per row.
    from ..models import PrescriptionHold
    from .holds import REASONS as HOLD_REASONS

    held = {
        h.prescription_id: h for h in
        db.query(PrescriptionHold).filter(
            PrescriptionHold.prescription_id.in_({s.id for _i, s, _p, _q in rows}),
            PrescriptionHold.cleared_at.is_(None)).all()
    }
    # Scripts that have already been tried and refused. A script somebody has
    # bounced off twice is not the same piece of work as one nobody has
    # opened, and the rail has no way of saying so - which is how the second
    # dispenser ends up repeating the first one's attempt word for word. One
    # query for the whole rail.
    from .dispense_attempts import open_for

    refused = open_for(db, {s.id for _i, s, _p, _q in rows})

    out = []
    for item, script, product, dispensed in rows:
        outstanding = (item.quantity or 0) - int(dispensed or 0)
        if outstanding <= 0:
            continue
        patient = patients.get(script.patient_id)
        band, reason = _severity(product, patient)
        booked = script.date_prescribed or (
            script.created_at.date() if script.created_at else date.today())
        out.append({
            "item_id": item.id,
            "prescription_id": script.id,
            "rx_number": script.rx_number or f"#{script.id}",
            "patient_id": script.patient_id,
            # Truncated deliberately: this is a queue, read at a glance, and a
            # long name pushes the quantity and the reason off a narrow panel.
            "patient": _clip(
                f"{patient.first_name} {patient.last_name}".strip() if patient else "no patient on file", 22),
            "product": _clip(f"{product.name} {product.strength or ''}".strip(), 26),
            "quantity": outstanding,
            "band": band,
            "band_label": BAND_LABELS[band],
            "reason": reason,
            "booked_for": booked.isoformat(),
            "waiting_days": (date.today() - booked).days,
            "schedule": product.schedule or 0,
            "chronic": bool(patient and _is_chronic(patient)),
            # WHETHER THIS ONE IS A SCHEME MEMBER, said on the rail.
            #
            # It changes what the dispensing is before it starts: a card to
            # check, a claim to raise, a shortfall to explain. The queue said
            # nothing, so the dispenser found out on the Finish dialog, after
            # the script had been built. `patients` is already loaded to print
            # the name, so this costs nothing.
            "insured": bool(patient and patient.medical_aid_id
                            and (patient.medical_aid_number or "").strip()),
            #: How many times this script has been refused and not yet gone
            #: out. Zero on almost every row, which is what makes the ones
            #: carrying a number worth reading.
            "refused": refused.get(script.id, 0),
            # Is this the first time this line goes out, or a repeat of it?
            # The queue could not say, so a dispenser had to open the script to
            # find out, and a repeat is checked differently from a new script.
            "is_repeat": (item.repeats_used or 0) > 0,
            "repeats_used": item.repeats_used or 0,
            "repeats_allowed": item.repeats_allowed or 0,
            "repeats_left": max(0, (item.repeats_allowed or 0) - (item.repeats_used or 0)),
            # What this line is worth, and what the rest of the repeat is
            # worth after it. The queue said "REPEAT 2/5" and nothing about
            # money, so a rail with two hundred names on it could not be worked
            # in the order that pays, and the whole argument for a repeat book
            # is that it is money the shop can see coming.
            #
            # Free here: the product is already loaded to print its name.
            "value": _value(product, outstanding),
            "value_remaining": _value(
                product, item.quantity or 0,
                times=max(0, (item.repeats_allowed or 0) - (item.repeats_used or 0))),
            "hold": ({
                "reason": HOLD_REASONS.get(held[script.id].reason_code, held[script.id].reason_code),
                "since": held[script.id].placed_at.isoformat() if held[script.id].placed_at else None,
            } if script.id in held else None),
        })
    # Workable before held, then severity band, then how long it has been
    # waiting. Within a band the oldest booking goes first, which is the only
    # fair reading of a queue.
    out.sort(key=lambda r: (r["hold"] is not None, r["band"], -r["waiting_days"], r["patient"]))
    return out[:limit], len(out), out


def _value(product, quantity: int, *, times: int = 1) -> float:
    """What `quantity` of this product is worth, `times` over.

    At the product's selling price, which is what the shop would take today. A
    repeat's worth is an estimate by nature — the price may move before the
    patient comes in, and presenting it to the penny would be a false
    precision. It is right enough to sort a queue by, which is what it is for.
    """
    if product is None:
        return 0.0
    # Per unit: `quantity` is a script quantity, in tablets.
    return round(product.per_unit() * (quantity or 0) * times, 2)


def band_counts(rows: list[dict]) -> dict[str, int]:
    """How many in each band. Given the whole backlog, not the visible page.

    Counted from the full list on purpose: bands taken from the page would shrink
    as the queue grew, so a worsening backlog would report fewer time-critical
    items: the opposite of the truth, on the number a dispenser acts on first.
    """
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["band_label"]] = counts.get(row["band_label"], 0) + 1
    return counts


def _is_chronic(patient: Patient) -> bool:
    conditions = (patient.chronic_conditions or "").lower()
    return bool(conditions and any(w in conditions for w in CHRONIC_WORDS))


def _clip(text: str, width: int) -> str:
    """Shorten for a panel, with an ellipsis so nothing looks complete when it is not."""
    text = (text or "").strip()
    return text if len(text) <= width else text[: width - 1].rstrip() + "…"


def chronic_patients(db: Session, *, limit: int = 50) -> list[dict]:
    """Chronic patients and where their repeat stands.

    Shown beside the queue because a chronic patient's next collection is the
    one thing a dispenser can act on before they arrive — the medicine is
    holding something in check, and a missed month is a clinical event.
    """
    today_ = date.today()
    rows = (
        db.query(Patient)
        .filter(Patient.chronic_conditions.isnot(None))
        .filter(Patient.chronic_conditions != "")
    )
    # A PATIENT IS NOT SCOPED, AND THIS LIST IS.
    #
    # `branch_scope` is deliberate that patients belong to the group and not
    # to a shop: "a patient who registered at Avondale and collects at
    # Borrowdale on her way home is one patient, not two", and scoping the
    # patient record "would hide her repeat from the pharmacist standing in
    # front of her". That reasoning is right and is not touched here.
    #
    # This is not the patient record. It is a WORK LIST - who to chase before
    # they arrive - and the work belongs to whoever has been dispensing to
    # them. So the narrowing is by that and not by the patient: a chronic
    # patient appears on the console of the shop that has their scripts, and
    # a patient looked after at two shops appears at both, which is correct
    # and is what the lookup in front of her would have shown anyway.
    mine = started_here()
    if mine is not None:
        rows = rows.filter(Patient.id.in_(
            select(Prescription.patient_id).where(mine)))
    rows = rows.all()
    people = [p for p in rows if _is_chronic(p)]
    if not people:
        return []

    due = {}
    # What each patient's repeat book is worth per cycle, gathered in the same
    # pass. A chronic list ordered by name treats a patient worth four dollars a
    # month and one worth ninety exactly alike, and a pharmacy ringing round on
    # a short-staffed morning needs to know which is which.
    #
    # The product is joined rather than fetched per line: this walks every open
    # repeat in the shop, and a query inside that loop is the difference between
    # a panel that loads and one nobody waits for.
    cycle_value: dict[int, float] = {}
    for item, script, product in (
        db.query(PrescriptionItem, Prescription, Product)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .join(Product, Product.id == PrescriptionItem.product_id)
        .filter(PrescriptionItem.next_repeat_date.isnot(None))
        .filter(PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed)
        .all()
    ):
        current = due.get(script.patient_id)
        if current is None or item.next_repeat_date < current:
            due[script.patient_id] = item.next_repeat_date
        cycle_value[script.patient_id] = round(
            cycle_value.get(script.patient_id, 0.0)
            + _value(product, item.quantity or 0), 2)

    out = []
    for patient in people:
        next_due = due.get(patient.id)
        days = (next_due - today_).days if next_due else None
        out.append({
            "patient_id": patient.id,
            "patient": _clip(f"{patient.first_name} {patient.last_name}".strip(), 22),
            "conditions": _clip(patient.chronic_conditions or "", 34),
            # What this patient's repeat book is worth to the shop each cycle.
            # A chronic list ordered by name treats a patient worth four
            # dollars a month and one worth ninety the same way.
            "value": round(cycle_value.get(patient.id, 0.0), 2),
            "next_due": next_due.isoformat() if next_due else "",
            "days_to_due": days,
            # The state a dispenser acts on, said in a word rather than left to
            # be worked out from a date.
            "state": ("overdue" if days is not None and days < 0
                      else "due" if days is not None and days <= 7
                      else "on track" if days is not None
                      else "no repeat set"),
            # Who to actually ring. For many chronic patients that is not them.
            "call": _clip(
                (patient.caregiver_name or "") if patient.contact_caregiver_first
                else f"{patient.first_name} {patient.last_name}".strip(), 22),
            "phone": ((patient.caregiver_phone or patient.phone or "")
                      if patient.contact_caregiver_first
                      else (patient.phone or patient.caregiver_phone or "")),
        })
    out.sort(key=lambda r: (r["days_to_due"] is None, r["days_to_due"] or 0))
    return out[:limit]


#: How far ahead the dispensary counts a repeat as "due".
#:
#: This used to be 7 here and 14 in the panel beside it, which put "Repeats due
#: 53" next to "Due 0" on the same screen — two lists asking an identical
#: question and answering it differently. Identical filters, different horizons.
#: One number, defined once.
REPEAT_HORIZON_DAYS = 14


def due_reminders(db: Session, *, within_days: int = REPEAT_HORIZON_DAYS,
                  limit: int = 60) -> tuple[list[dict], int]:
    """Repeats due soon or already past, with who to contact.

    CAPPED, LIKE THE QUEUE BESIDE IT.

    This returned every one, and a shop with a healthy repeat book has a lot
    of them: on the demonstration data it was 577 rows and 240 KB, which was
    77% of everything the dispensary asks for when it opens. The panel shows
    a handful at a time and the tab shows a number, so the other 550 were
    downloaded to be scrolled past — and on a Zimbabwean line that is a
    couple of seconds before a dispenser can type the first letter of a
    medicine.

    The worst are first, so the cap takes the ones nobody should reach.
    Returns the page and the true total, because the tab must still say 577.
    """
    horizon = date.today() + timedelta(days=within_days)
    # ORDERED AND LIMITED IN SQL, NOT IN PYTHON.
    #
    # This fetched every due repeat — 577 of them on the demonstration data —
    # joined three tables for each, loaded every one of their patients, built
    # 577 dictionaries, sorted them, and then returned the first sixty. The
    # other 517 were constructed to be thrown away, on a call that runs when
    # the dispensary opens AND after every dispense.
    #
    # `days` is `next_repeat_date - today`, so ordering by the date is the
    # same order, and the database can do it against an index.
    due = (
        db.query(PrescriptionItem, Prescription, Product)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(PrescriptionItem.next_repeat_date.isnot(None))
        .filter(PrescriptionItem.next_repeat_date <= horizon)
        .filter(PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed)
    )
    # The same branch rule as the queue. A repeat due at another shop is that
    # shop's patient to ring, and a reminder acted on twice is worse than one
    # acted on once - the patient is telephoned by two pharmacies about the
    # same box of tablets.
    mine = started_here()
    if mine is not None:
        due = due.filter(mine)
    # The tab reports the whole repeat book, so the total is counted rather
    # than measured off the page — one cheap aggregate, no rows built.
    total = due.count()
    rows = due.order_by(PrescriptionItem.next_repeat_date.asc()).limit(limit).all()
    if not rows:
        return [], 0
    patients = {
        p.id: p for p in
        db.query(Patient).filter(
            Patient.id.in_({s.patient_id for _i, s, _p in rows if s.patient_id})).all()
    }
    today_ = date.today()
    out = []
    for item, script, product in rows:
        patient = patients.get(script.patient_id)
        days = (item.next_repeat_date - today_).days
        out.append({
            # Enough to open the line, not just read it. Without these the row
            # was a notice: it told a dispenser something was due and gave them
            # no way to act on it, so they had to find the patient by hand.
            "item_id": item.id,
            "prescription_id": script.id,
            "product_id": product.id,
            "doctor_id": script.doctor_id,
            "quantity": item.quantity,
            "dosage_instructions": sig.shown(item.dosage_instructions),
            "schedule": product.schedule or 0,
            "patient_id": script.patient_id,
            "patient": _clip(
                f"{patient.first_name} {patient.last_name}".strip() if patient else "no patient on file", 22),
            "product": _clip(product.name, 24),
            "due": item.next_repeat_date.isoformat(),
            "days": days,
            "overdue": days < 0,
            "call": _clip(
                (patient.caregiver_name or "")
                if patient and patient.contact_caregiver_first and patient.caregiver_name
                else (f"{patient.first_name} {patient.last_name}".strip() if patient else "no patient on file"),
                22),
            "phone": ((patient.caregiver_phone or patient.phone or "")
                      if patient and patient.contact_caregiver_first
                      else ((patient.phone or patient.caregiver_phone or "") if patient else "")),
            "repeats_left": (item.repeats_allowed or 0) - (item.repeats_used or 0),
            # A call sheet without money cannot be worked in the order that
            # pays, and a short-staffed morning is exactly when that order
            # matters. `value` is this collection; `value_remaining` is what
            # walks out of the door for good if the patient goes elsewhere.
            "value": _value(product, item.quantity or 0),
            "value_remaining": _value(
                product, item.quantity or 0,
                times=max(0, (item.repeats_allowed or 0) - (item.repeats_used or 0))),
        })
    # Already in date order from the database; the sort is kept because it is
    # free on sixty rows and makes the guarantee local to this function.
    out.sort(key=lambda r: r["days"])
    return out, total
