"""The employment diary, and the dedupe that decides whether anybody reads it.

THE FAILURE THIS GUARDS IS NOT A MISSING NOTICE. IT IS SIX OF THEM.

A certificate expiring on the 31st of December is one fact. Pushed without a
dedupe key it becomes a notice every night from the 1st of November - sixty
identical lines in the bell by the time it matters, and the effect is not that
somebody is warned sixty times. The effect is that the bell becomes noise and
the one notice that mattered is swiped past with the rest. A reminder that
arrives nightly is not a reminder; it is why nobody looks at the bell.

So `dedupe_key` is not a tidiness measure, it is the feature, and it is
exactly the kind of thing that works on the day it is written and quietly
stops working when somebody puts today's date in the key.

CHECKED HERE:

  1.  A lapsed certificate and an expiring one are reported, with the LAPSED
      one urgent - they are different situations and the difference cannot be
      left for somebody to work out from a date.
  2.  A certificate expiring in a year is not reported at all.
  3.  Running the diary twice produces the same number of notices, not
      double. This is the one that breaks.
  4.  Withheld PAYE is chased after the period ends, on the tenth of the
      following month, and the notice says the money has already been
      deducted from the staff.
  5.  An unanswered leave request is reported, and one that was answered is
      not.
  6.  Nothing is addressed to a named person - a payroll is done by whoever
      is in on Friday, and naming one user means the notice stops when that
      person is on leave, which is exactly when it matters.

TWO PLANTS:

  --plant nightly   the dedupe key carries today's date, so every fact
                    arrives again every night. Looks perfect for one day.
  --plant quiet     a lapsed certificate reported at ordinary urgency,
                    alongside one expiring in seven weeks.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "backend"))

os.environ["DATABASE_URL"] = ("sqlite:///" + os.path.join(
    tempfile.gettempdir(), "hr-diary-guard.db"))

from sqlalchemy import create_engine                       # noqa: E402
from sqlalchemy.orm import sessionmaker                    # noqa: E402

from app.database import Base                              # noqa: E402
from app.models import (Employee, LeaveRequest, LeaveType,    # noqa: E402
                        Notification, PayrollRun)
from app.services import hr_diary                          # noqa: E402

TODAY = date(2026, 11, 28)


def _world(db):
    """Four people and two leave requests, arranged so each check has a
    subject AND a control that must stay silent."""
    lapsed = Employee(
        employee_number="EMP00001", first_name="Grace", last_name="Mutasa",
        job_title="Pharmacist", status="active",
        registration_body="PCZ", registration_number="P1234",
        # A FORTNIGHT AGO. She may not dispense this morning.
        registration_expires_on=TODAY - timedelta(days=14))
    soon = Employee(
        employee_number="EMP00002", first_name="Tendai", last_name="Chikwava",
        job_title="Dispensary assistant", status="active",
        registration_body="AHPCZ", registration_number="A9981",
        registration_expires_on=TODAY + timedelta(days=40))
    # THE CONTROL: a year out. Must not appear, or the list is everybody.
    far = Employee(
        employee_number="EMP00003", first_name="Rudo", last_name="Nyoni",
        job_title="Pharmacist", status="active",
        registration_body="PCZ", registration_number="P5567",
        registration_expires_on=TODAY + timedelta(days=365))
    # THE OTHER CONTROL: lapsed, but she has left. Reporting her is noise
    # about somebody who is not in the building.
    gone = Employee(
        employee_number="EMP00004", first_name="Blessing", last_name="Moyo",
        job_title="Pharmacist", status="resigned",
        left_on=TODAY - timedelta(days=90),
        registration_body="PCZ", registration_number="P7788",
        registration_expires_on=TODAY - timedelta(days=30))
    db.add_all([lapsed, soon, far, gone])
    db.flush()

    annual = LeaveType(name="Annual leave", code="ANN", days_per_year=30.0,
                       paid=True, accrues_monthly=True, active=True)
    db.add(annual)
    db.flush()

    # Unanswered, starting in four days.
    db.add(LeaveRequest(employee_id=soon.id, leave_type_id=annual.id,
                        from_date=TODAY + timedelta(days=4),
                        to_date=TODAY + timedelta(days=8), days=5.0,
                        status="requested"))
    # THE CONTROL: already answered. Must stay silent.
    db.add(LeaveRequest(employee_id=far.id, leave_type_id=annual.id,
                        from_date=TODAY + timedelta(days=20),
                        to_date=TODAY + timedelta(days=22), days=3.0,
                        status="approved"))

    # A PAID RUN FOR OCTOBER, whose PAYE was due on 10 November - eighteen
    # days ago. The money has already left the staff's pay.
    db.add(PayrollRun(
        reference="PAY2610001", period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31), pay_date=date(2026, 10, 28),
        currency_code="USD", frequency="monthly", status="paid",
        employees=4, gross=3000.0, paye=420.0, aids_levy=12.60,
        nssa_employee=94.50, nssa_employer=94.50, net=2472.40))
    db.commit()
    return {"lapsed": lapsed.id, "soon": soon.id, "far": far.id,
            "gone": gone.id}


def run(db, ids) -> list[str]:
    faults: list[str] = []
    diary = hr_diary.everything(db, today=TODAY)

    # ---- 1 & 2: certificates --------------------------------------------
    certs = {c["employee_id"]: c for c in diary["certificates"]}
    if ids["lapsed"] not in certs:
        faults.append(
            "A pharmacist whose practising certificate expired a fortnight "
            "ago is not in the diary. She may not dispense, and it is the "
            "pharmacy the regulator acts against, not her.")
    elif not certs[ids["lapsed"]]["lapsed"]:
        faults.append(
            "A certificate that expired a fortnight ago is not marked as "
            "lapsed. Expiring is a diary note; lapsed is somebody who must "
            "not be behind the counter this morning.")
    elif certs[ids["lapsed"]]["urgency"] != "urgent":
        faults.append(
            f"A LAPSED certificate is reported at "
            f"'{certs[ids['lapsed']]['urgency']}' urgency, the same as one "
            f"expiring in six weeks. If everything is ordinary then nothing "
            f"is, and the one that matters is swiped past with the rest.")

    if ids["soon"] not in certs:
        faults.append(
            "A certificate expiring in 40 days is not in the diary. "
            "Renewing goes through a professional body and takes time, so "
            "the warning has to come while it can still be done calmly.")
    if ids["far"] in certs:
        faults.append(
            "A certificate expiring in a year is in the diary. If the "
            "horizon is that wide the list is simply everybody, and a list "
            "of everybody is not a diary.")
    if ids["gone"] in certs:
        faults.append(
            "Somebody who left three months ago is being chased about her "
            "certificate. She is not in the building and cannot dispense "
            "whatever it says.")

    # ---- 4: the money already deducted ----------------------------------
    remit = [p for p in diary["payroll"] if p["kind"] == "remittance"]
    if not remit:
        faults.append(
            "October's PAYE was due on 10 November and has not been chased. "
            "That money was withheld from the staff's pay weeks ago - "
            "nobody is short except the pharmacy, which owes the penalty.")
    else:
        row = remit[0]
        if row["days"] >= 0:
            faults.append(
                f"October's remittance is reported as due in {row['days']} "
                f"day(s). The tenth of November has passed; a deadline "
                f"reported as still ahead is worse than not reported.")
        if "deducted" not in row["says"]:
            faults.append(
                "The remittance notice does not say the money has already "
                "been deducted from the staff. That is the fact that makes "
                "it urgent rather than a bill.")

    # ---- 5: leave --------------------------------------------------------
    waiting = diary["leave"]
    if len(waiting) != 1:
        faults.append(
            f"{len(waiting)} leave request(s) reported as waiting and there "
            f"is exactly one unanswered. An answered request reported as "
            f"waiting sends somebody to approve it twice.")

    # ---- 3: THE ONE THAT BREAKS -----------------------------------------
    first = hr_diary.tell_everyone(db, today=TODAY)
    after_one = db.query(Notification).count()
    second = hr_diary.tell_everyone(db, today=TODAY)
    after_two = db.query(Notification).count()

    if first == 0:
        faults.append(
            "The diary sent nothing at all, with a lapsed certificate and "
            "an overdue ZIMRA remittance on file.")
    if after_two != after_one:
        faults.append(
            f"Running the diary twice left {after_two} notices where one run "
            f"left {after_one}. Every fact here is standing - a certificate "
            f"expiring on one date is one fact - so a second run must update "
            f"in place. Sixty identical lines by the time it matters does "
            f"not warn anybody sixty times; it teaches them not to read the "
            f"bell.")
    if second != first:
        faults.append(
            f"The second run reports {second} notice(s) against {first}. "
            f"The same facts were on file both times.")

    # ---- 6: nothing addressed to one person ------------------------------
    named = (db.query(Notification)
             .filter(Notification.kind.like("hr.%"))
             .filter(Notification.to_user_id.isnot(None)).count())
    if named:
        faults.append(
            f"{named} HR notice(s) are addressed to a named user. A "
            f"pharmacy's payroll is done by whoever is in on Friday, and "
            f"naming one person means the notice stops when that person is "
            f"on leave - which is exactly when it matters. These go to "
            f"whoever holds the capability.")

    # ---- every notice must open something that can act -------------------
    homeless = (db.query(Notification)
                .filter(Notification.kind.like("hr.%"))
                .filter(Notification.entity_type.is_(None)).count())
    if homeless:
        faults.append(
            f"{homeless} HR notice(s) carry no record. A notice that cannot "
            f"open the thing it is about lands on a list where it has to be "
            f"found again, and then it may as well not have fired.")
    return faults


def main() -> int:
    plant = ""
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        plant = (sys.argv[at + 1] if len(sys.argv) > at + 1
                 and not sys.argv[at + 1].startswith("-") else "nightly")

    path = os.path.join(tempfile.gettempdir(), "hr-diary-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    ids = _world(db)

    if plant == "nightly":
        # TODAY'S DATE IN THE KEY. Perfect on the day it is written, and six
        # weeks later the bell is sixty copies of one fact.
        original = hr_diary.notifications.tell

        def dated(session, **kw):
            key = kw.get("dedupe_key") or ""
            kw["dedupe_key"] = f"{key}.{date.today().isoformat()}.{id(kw)}"
            return original(session, **kw)
        hr_diary.notifications.tell = dated
    elif plant == "quiet":
        # A lapsed certificate at ordinary urgency, level with one expiring
        # in six weeks. If everything is ordinary then nothing is.
        original_certs = hr_diary.certificates

        def flat(session, *, today=None):
            rows = original_certs(session, today=today)
            for row in rows:
                row["urgency"] = "ordinary"
            return rows
        hr_diary.certificates = flat
    elif plant:
        print(f"FAIL  unknown plant '{plant}'. Known: nightly, quiet.")
        return 1

    faults = run(db, ids)
    db.close()

    if plant:
        if faults:
            print(f"ok  planted '{plant}' fault caught "
                  f"({len(faults)} complaint(s)): "
                  + faults[0].split(". ")[0][:92])
            return 0
        print(f"FAIL  the '{plant}' fault went unreported")
        return 1

    if not faults:
        print("ok  lapsed is urgent, a year away is silent, withheld tax is "
              "chased, and a second run updates in place")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s)\n")
    for fault in faults:
        print("  " + fault)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
