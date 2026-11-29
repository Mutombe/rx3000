"""A repeat nobody wrote down, read off what the patient actually does.

THE PROBLEM THIS SOLVES.

`Product.repeats_allowed` is a number a dispenser types at the counter, and
at the live pharmacy it is typed on **158 of the 20,455 script lines RX5000
wrote in ninety days** - four in every thousand. Everything downstream is
built on it: `scheduler.queue_repeat_reminders` looks for a
`next_repeat_date`, the Repeats screen reports on repeats, and Patient
Adherence sends what the scheduler queues. So three screens are fed by a
field almost nobody fills, and all three are correctly, truthfully empty.

Asking the counter to fill it harder is the obvious answer and the wrong one.
A dispenser with a patient in front of them types the medicine, the quantity
and the directions, and anything else loses to the queue - which is what the
four-in-a-thousand is measuring. The pharmacy already knows who is on a
repeat: **it has dispensed to them, over and over, at the same interval, for
years.** 265,000 dispensings are sitting in this database saying so.

So this reads the habit instead of asking for the intention.

WHAT IT IS AND IS NOT.

It is an OBSERVATION: "this person has collected this medicine five times,
roughly every 30 days, and is now 12 days past when the sixth was due." That
is a fact about the past and an inference about today, and it is offered as
one. It never writes `repeats_allowed`, never sets `next_repeat_date`, and
never queues a message to a patient. A guess that becomes a record is a
guess nobody can tell from a decision afterwards.

WHY IT DOES NOT TEXT ANYBODY. The scheduler sends what it queues, and a
message is an outward act on a real person. "We think you are due" built on
an inference, sent at 07:00 with nobody looking, is the wrong shape - a
patient who stopped the medicine on their doctor's instruction gets chased
for it. The pharmacy sees the list and decides. The one-click send is already
there, on a screen, with a person behind it.

NOT THE SAME THING AS `churn.py`, WHICH IS NEXT TO IT.

Churn compares two windows and reports who was a regular and stopped coming
at all - a retention figure, measured in patients and money, for deciding
whether the business is losing people. This is per-medicine and per-cycle,
and answers a different question on a different clock: who is late, on what,
by how many days, and should be rung this morning. Churn cannot say "due on
the 14th" because a window has no due date in it; this cannot say what a lost
patient costs. Both are wanted and neither replaces the other.

HOW REGULAR IS REGULAR.

Three collections minimum, because two give one gap and one gap is not a
pattern. The gaps must agree with each other: the spread between the
shortest and longest is compared against the median, and a set that
disagrees with itself by more than `WOBBLE` is somebody collecting ad hoc,
not somebody on a cycle. Being wrong in that direction costs a pharmacy a
phone call to somebody who did not need one, which is why the bar is set
where a real monthly collection - lumpy, moved for weekends and public
holidays - still passes.

A gap longer than `STALE_AFTER` days ends a habit rather than extending it.
Somebody who collected monthly for a year and then stopped eight months ago
is not overdue; they are a former patient, and a list that calls them overdue
is a list nobody finishes reading.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from ..models import (Dispensing, Patient, Prescription, PrescriptionItem,
                      Product)

#: Collections needed before a pattern is called one. Two give a single gap,
#: and a single gap is a coincidence.
LEAST_COLLECTIONS = 3

#: How much the gaps may disagree with each other, as a fraction of the
#: median gap, before this is ad-hoc collecting rather than a cycle. 0.5 lets
#: a 30-day habit run between roughly 22 and 45 days, which is what a real
#: monthly collection looks like once weekends, public holidays and paydays
#: have moved it about.
WOBBLE = 0.5

#: Past this many days since the last collection, a habit has ended rather
#: than fallen behind. Beyond it the person is a former patient and calling
#: them overdue buries the ones who are.
STALE_AFTER = 180

#: Only gaps inside this range can form a cycle at all. Below it the same
#: script is being split over two days; above it the medicine is seasonal or
#: the record is an import artefact.
SHORTEST_CYCLE = 7
LONGEST_CYCLE = 120

#: How late before it is worth a phone call. A day or two is the weekend.
LATE_BY = 3


@dataclass
class Habit:
    """One patient, one medicine, and the rhythm they collect it on."""
    patient_id: int
    patient_name: str
    phone: str
    product_id: int
    product_name: str
    collections: int
    every_days: int
    last_on: date
    due_on: date
    days_late: int

    @property
    def confidence(self) -> str:
        """How much weight to put on it, said in words rather than a score.

        A number between 0 and 1 invites being compared and thresholded by
        whoever reads it next, which is a precision this does not have.
        """
        if self.collections >= 6:
            return "well established"
        if self.collections >= 4:
            return "fairly regular"
        return "only three collections so far"

    def as_dict(self) -> dict:
        return {
            "patient_id": self.patient_id,
            "patient_name": self.patient_name,
            "phone": self.phone,
            "product_id": self.product_id,
            "product_name": self.product_name,
            "collections": self.collections,
            "every_days": self.every_days,
            "last_on": self.last_on.isoformat(),
            "due_on": self.due_on.isoformat(),
            "days_late": self.days_late,
            "confidence": self.confidence,
            # SAID AS A SENTENCE, because this is the one thing on the screen
            # that is inferred rather than recorded, and it has to read as an
            # observation a person can disagree with.
            "says": (f"Collected {self.collections} times, about every "
                     f"{self.every_days} days. Last on "
                     f"{self.last_on:%d %b}, so the next was due "
                     f"{self.due_on:%d %b} - {self.days_late} day"
                     f"{'s' if self.days_late != 1 else ''} ago."),
        }


def _cycle(days: list[date]) -> int | None:
    """The interval these collections sit on, or None if they do not.

    Returns the MEDIAN gap, not the mean: one 90-day gap where somebody was
    away drags a mean far enough to make the next prediction useless, and the
    median simply ignores it.
    """
    if len(days) < LEAST_COLLECTIONS:
        return None
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    gaps = [g for g in gaps if g > 0]
    if len(gaps) < LEAST_COLLECTIONS - 1:
        return None
    middle = statistics.median(gaps)
    if not (SHORTEST_CYCLE <= middle <= LONGEST_CYCLE):
        return None
    # DO THE GAPS AGREE WITH EACH OTHER. A set of 28, 31, 29 is a cycle; a
    # set of 9, 44, 80 has the same median and is not.
    if (max(gaps) - min(gaps)) > middle * WOBBLE * 2:
        return None
    return int(round(middle))


def overdue(db: Session, *, limit: int = 200,
            late_by: int = LATE_BY) -> list[dict]:
    """Everybody who looks overdue on a medicine they collect regularly.

    SCOPED, like everything else. This is called from a request (the Repeats
    screen) and from a job that has already set a pharmacy, so it does not
    touch tenancy itself - the rows it reads are the current shop's, which is
    what both callers want.
    """
    since = datetime.utcnow() - timedelta(days=STALE_AFTER + LONGEST_CYCLE)

    # ONE QUERY, NOT ONE PER PATIENT. The obvious shape - find the patients,
    # then ask for each one's history - is 2 round trips per patient against
    # a hosted database, and `a-request-costs-239ms` is what that does to a
    # screen. Everything is read in a single pass and grouped in memory.
    rows = (db.query(Dispensing.dispensed_at,
                     Prescription.patient_id,
                     PrescriptionItem.product_id)
            .join(PrescriptionItem,
                  Dispensing.prescription_item_id == PrescriptionItem.id)
            .join(Prescription,
                  PrescriptionItem.prescription_id == Prescription.id)
            .filter(Dispensing.dispensed_at.isnot(None),
                    Dispensing.dispensed_at >= since,
                    Dispensing.reversed_at.is_(None),
                    Prescription.patient_id.isnot(None))
            .all())

    seen: dict[tuple[int, int], list[date]] = {}
    for when, patient_id, product_id in rows:
        if not (when and patient_id and product_id):
            continue
        seen.setdefault((patient_id, product_id), []).append(when.date())

    today = date.today()
    found: list[Habit] = []
    for (patient_id, product_id), days in seen.items():
        days = sorted(set(days))
        every = _cycle(days)
        if every is None:
            continue
        last = days[-1]
        if (today - last).days > STALE_AFTER:
            continue                      # a habit that ended, not a late one
        due = last + timedelta(days=every)
        late = (today - due).days
        if late < late_by:
            continue
        found.append(Habit(
            patient_id=patient_id, patient_name="", phone="",
            product_id=product_id, product_name="",
            collections=len(days), every_days=every,
            last_on=last, due_on=due, days_late=late))

    # Most overdue first: the question the screen answers is "who should be
    # rung this morning", and that is the top of this list.
    found.sort(key=lambda h: h.days_late, reverse=True)
    found = found[:max(1, min(limit, 500))]

    # The names, in two queries rather than two per row.
    if found:
        people = {p.id: p for p in db.query(Patient).filter(
            Patient.id.in_({h.patient_id for h in found})).all()}
        goods = {p.id: p for p in db.query(Product).filter(
            Product.id.in_({h.product_id for h in found})).all()}
        for h in found:
            person = people.get(h.patient_id)
            item = goods.get(h.product_id)
            if person is not None:
                h.patient_name = (
                    f"{person.first_name or ''} {person.last_name or ''}"
                    .strip() or f"Patient #{h.patient_id}")
                h.phone = person.phone or ""
            else:
                h.patient_name = f"Patient #{h.patient_id}"
            h.product_name = (item.name if item is not None
                              else f"Product #{h.product_id}")

    return [h.as_dict() for h in found]


def summary(db: Session) -> dict:
    """The one line the Repeats screen puts above the list."""
    rows = overdue(db, limit=500)
    people = {r["patient_id"] for r in rows}
    return {
        "lines": len(rows),
        "patients": len(people),
        "worst_days_late": max((r["days_late"] for r in rows), default=0),
        # WHY IT IS HERE AT ALL, on the screen rather than in a commit
        # message, because the number only makes sense next to the reason.
        "says": (
            f"{len(rows)} collection{'s' if len(rows) != 1 else ''} across "
            f"{len(people)} patient{'s' if len(people) != 1 else ''} look "
            f"overdue, going on how regularly they have been collected "
            f"before. This is read from dispensing history, not from a "
            f"repeat anybody recorded, so treat it as worth a phone call "
            f"rather than as a fact."
            if rows else
            "Nobody looks overdue on a medicine they collect regularly."),
    }
