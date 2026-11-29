"""Are the automatic feeds actually feeding? Read only.

WHY THIS EXISTS.

Four screens in this product are fed by something other than a person typing:
Patient Adherence, Repeats, To follows and Will call. Three of the four are
fed by a scheduled job, and a scheduled job that produces nothing looks
exactly like a quiet week. There is no error, no empty state that says
"nothing ran", and nobody notices for months.

That has already happened here twice, both recorded in `scheduler.py`: the
repeat reminder saw 0 of 591 due repeats and the birthday job 0 of 5, every
morning, because a job has no request behind it and therefore no tenant, and
the tenant filter narrows an unset tenant to rows with NO pharmacy rather
than to all of them.

So this asks the database the one question the screens cannot: is the input
there, and did anything come out.

READ ONLY by construction - it selects and prints, there is no write path in
this file - and UNSCOPED, because a script has no pharmacy and the rows it is
counting are tenant rows. It reports per pharmacy for the same reason.

Usage:
    python -E backend/scripts/pipelines.py --live
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from datetime import date, datetime, timedelta


def _point_at_the_right_database(live: bool) -> str:
    if not live:
        return os.environ.get("DATABASE_URL", "(DATABASE_URL as it stands)")
    env = pathlib.Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"no {env} to read SEED_TARGET_URL from")
    target = ""
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            target = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not target:
        raise SystemExit("SEED_TARGET_URL is not set in backend/.env")
    os.environ["DATABASE_URL"] = target
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    where = _point_at_the_right_database(args.live)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app import tenancy                                    # noqa: E402
    from app.database import SessionLocal                      # noqa: E402
    from app.models import (Dispensing, Message,               # noqa: E402
                            OwedItem, Patient, Pharmacy,
                            PrescriptionItem)

    print(f"reading {where}\n")
    db = SessionLocal()
    today = date.today()
    horizon = today + timedelta(days=3)
    try:
        # THE PHARMACY IS SET OUTSIDE `unscoped()`, NOT INSIDE IT.
        #
        # First version set it inside, and every pharmacy printed identical
        # numbers: `unscoped()` turns the tenant filter OFF, so setting a
        # pharmacy within it changes nothing and every count was the whole
        # database. It reads as "all shops are the same", which is a far more
        # plausible wrong answer than an obviously broken one. `each_pharmacy`
        # in scheduler.py gets this right and is the shape to copy: read the
        # list unscoped, then work each one scoped.
        with tenancy.unscoped():
            shops = [(p.id, p.name) for p in db.query(Pharmacy).all()]
        for shop_id, shop_name in shops:
                tenancy.set_current_pharmacy(shop_id)
                db.expire_all()

                # ---- the INPUT each job looks for -----------------------
                due = (db.query(PrescriptionItem)
                       .filter(PrescriptionItem.next_repeat_date.isnot(None),
                               PrescriptionItem.next_repeat_date <= horizon,
                               PrescriptionItem.repeats_used
                               < PrescriptionItem.repeats_allowed)
                       .count())
                # WHY "0 due" CAN MEAN TWO VERY DIFFERENT THINGS, and the
                # screen shows the same emptiness for both. Either nobody is
                # due this week, or no script in the shop has a repeat date
                # on it at all - in which case the feed can never produce
                # anything and the screen will stay empty forever.
                items = db.query(PrescriptionItem).count()
                repeatable = (db.query(PrescriptionItem)
                              .filter(PrescriptionItem.repeats_allowed > 0)
                              .count())
                dated = (db.query(PrescriptionItem)
                         .filter(PrescriptionItem.next_repeat_date.isnot(None))
                         .count())
                # AND WHICH OF THE TWO WAYS A DATED LINE FAILS TO BE DUE:
                # its repeats are used up (finished, correctly invisible) or
                # the date is still ahead (it will arrive). A third case is
                # the one that matters - dated, repeats left, date in the
                # PAST - because that patient is overdue and nothing is
                # telling anybody.
                spent = (db.query(PrescriptionItem)
                         .filter(PrescriptionItem.next_repeat_date.isnot(None),
                                 PrescriptionItem.repeats_used
                                 >= PrescriptionItem.repeats_allowed)
                         .count())
                overdue = (db.query(PrescriptionItem)
                           .filter(PrescriptionItem.next_repeat_date.isnot(None),
                                   PrescriptionItem.next_repeat_date < today,
                                   PrescriptionItem.repeats_used
                                   < PrescriptionItem.repeats_allowed)
                           .count())
                # IMPORTED HISTORY IS NOT A MISSED REPEAT. A quarter of a
                # million script lines came off the old system's export and
                # were never going to carry a repeat date; counting them
                # against the feed makes a working capture look broken.
                # What matters is the lines RX5000 itself wrote.
                from app.models import Prescription
                since = today - timedelta(days=90)
                mine = (db.query(PrescriptionItem)
                        .join(Prescription,
                              PrescriptionItem.prescription_id
                              == Prescription.id)
                        .filter(Prescription.created_at >= since))
                mine_n = mine.count()
                mine_rep = mine.filter(
                    PrescriptionItem.repeats_allowed > 0).count()
                with_dob = (db.query(Patient)
                            .filter(Patient.date_of_birth.isnot(None))
                            .count())

                # ---- and the OUTPUT it is supposed to produce ------------
                msgs = db.query(Message).count()
                repeats_queued = (db.query(Message)
                                  .filter(Message.message_type == "repeat")
                                  .count())
                birthdays_queued = (db.query(Message)
                                    .filter(Message.message_type
                                            == "birthday").count())
                newest = (db.query(Message)
                          .order_by(Message.id.desc()).first())

                # ---- the two fed by the counter, not by a job -----------
                shelf = (db.query(Dispensing)
                         .filter(Dispensing.collected_at.is_(None),
                                 Dispensing.reversed_at.is_(None))
                         .count())
                owed = (db.query(OwedItem)
                        .filter(OwedItem.status == "outstanding").count())

                print(f"--- {shop_name} (#{shop_id})")
                print(f"    repeats due within 3 days ....... {due:,}")
                print(f"    script lines .................... {items:,}  "
                      f"(with repeats allowed {repeatable:,}, carrying a "
                      f"repeat date {dated:,})")
                print(f"       of the dated: {spent:,} have used every "
                      f"repeat, {overdue:,} are PAST their date with repeats "
                      f"left")
                print(f"    lines RX5000 wrote in 90 days ... {mine_n:,}  "
                      f"(with repeats {mine_rep:,})")
                print(f"    patients with a date of birth ... {with_dob:,}")
                print(f"    messages queued, all time ....... {msgs:,}  "
                      f"(repeat {repeats_queued:,}, birthday "
                      f"{birthdays_queued:,})")
                if newest is not None:
                    when = getattr(newest, "scheduled_for", None) \
                        or getattr(newest, "created_at", None)
                    print(f"    newest message .................. "
                          f"{when} [{newest.message_type}]")
                print(f"    will call, uncollected .......... {shelf:,}")
                print(f"    to follow, outstanding .......... {owed:,}")

                # ---- AND WHETHER ANY OF IT GOES ANYWHERE ---------------
                #
                # Counting what a feed PRODUCES is half the question. A
                # message queued and never sent, a bag that is never marked
                # collected, an owed line nobody settles - each of those
                # leaves a growing number on a screen that looks like
                # business rather than like a broken step.
                from sqlalchemy import func
                by_status = dict(db.query(Message.status,
                                          func.count(Message.id))
                                 .group_by(Message.status).all())
                if by_status:
                    print("      messages by status: "
                          + ", ".join(f"{k or '(none)'} {v:,}"
                                      for k, v in sorted(by_status.items())))
                    unsent = sum(v for k, v in by_status.items()
                                 if (k or "") in ("pending", "queued", ""))
                    if unsent:
                        print(f"      ^^ {unsent:,} message(s) queued and "
                              f"never delivered. The sender runs every five "
                              f"minutes, so these are not waiting - they are "
                              f"stuck.")

                collected = (db.query(Dispensing)
                             .filter(Dispensing.collected_at.isnot(None))
                             .count())
                dispensings = db.query(Dispensing).count()
                print(f"      collected ever: {collected:,} of "
                      f"{dispensings:,} dispensings")
                if dispensings and not collected:
                    print(f"      ^^ NOTHING has ever been marked collected "
                          f"here, so the will-call shelf only ever grows. "
                          f"The page is a list of every dispensing, not of "
                          f"what is waiting.")

                stale = (db.query(Dispensing)
                         .filter(Dispensing.collected_at.is_(None),
                                 Dispensing.reversed_at.is_(None),
                                 Dispensing.dispensed_at
                                 < datetime.utcnow() - timedelta(days=90))
                         .count())
                if stale:
                    print(f"      {stale:,} bag(s) have been on the shelf "
                          f"over 90 days")

                # WHAT THE HISTORY SAYS, as against what was recorded.
                # The whole case for reading the habit instead of asking for
                # the intention is in the gap between these two numbers.
                from app.services import repeat_habit
                habit = repeat_habit.summary(db)
                print(f"      inferred from history: {habit['lines']:,} "
                      f"overdue collection(s) across {habit['patients']:,} "
                      f"patient(s), worst {habit['worst_days_late']:,} days "
                      f"late")

                owed_states = dict(db.query(OwedItem.status,
                                            func.count(OwedItem.id))
                                   .group_by(OwedItem.status).all())
                if owed_states:
                    print("      to follow by state: "
                          + ", ".join(f"{k or '(none)'} {v:,}"
                                      for k, v in sorted(owed_states.items())))

                # THE ONE CONCLUSION WORTH DRAWING, drawn here rather than
                # left to whoever reads the numbers: input with no output is
                # the exact signature of the tenancy fault this job has had
                # twice, and it is invisible from every screen.
                if repeatable and not dated:
                    print(f"    ^^ {repeatable:,} lines allow repeats and NOT "
                          f"ONE carries a next-repeat date, so nothing can "
                          f"ever become due. The feed has no input at all.")
                if due and not repeats_queued:
                    print(f"    ^^ {due:,} repeats are due and NOT ONE "
                          f"reminder has ever been queued here.")
                if with_dob and not birthdays_queued:
                    print(f"    ^^ {with_dob:,} patients have a birthday on "
                          f"file and no birthday message has ever been "
                          f"queued.")
                print()
        return 0
    finally:
        tenancy.set_current_pharmacy(None)
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
