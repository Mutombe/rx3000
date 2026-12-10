"""The dates in employing people that have consequences if they pass.

WHY THIS IS NOT A CALENDAR.

Everything here is already in the database. The contract has an end date, the
practising certificate has an expiry, the payroll has a pay date, and nobody
is looking at any of them - because looking means somebody deciding, on a
Tuesday, to go and check a list. That is the failure: not missing
information, but information that only exists if asked for.

So each of these is pushed, once, to whoever can act on it, with a dedupe key
so it updates in place instead of arriving again every night.

THE ONE THAT MATTERS MOST IS NOT THE PAYROLL.

A pharmacist whose practising certificate has lapsed may not dispense, and it
is the PHARMACY the regulator acts against, not the pharmacist. Certificates
run to the calendar year here, so every one of them expires on the same day -
which means the risk is not one person forgetting, it is the whole dispensary
lapsing at once over a public holiday. That is the first thing in this file
and the one with the longest warning.

A NOTICE MUST OPEN A PAGE THAT CAN ACT. Every notification below carries the
record it is about, so pressing it lands on the screen where the thing can be
done rather than on a list where it has to be found again.
"""
from __future__ import annotations

import logging

import calendar
from datetime import date, timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import notifications
from ..models import Employee, LeaveRequest, PayrollRun

#: How much notice each thing needs, and the numbers are not arbitrary.
#:
#: A practising certificate is renewed through a professional body with its
#: own processing time, so sixty days is the point at which somebody can
#: still act calmly. A contract needs a month because that is the usual
#: notice period and the decision to renew has to be made before notice
#: would have had to be given. Probation is thirty days because confirming
#: late means somebody has been permanent for a fortnight without being told.
CERTIFICATE_DAYS = 60
CONTRACT_DAYS = 30
PROBATION_DAYS = 30

#: ZIMRA want PAYE for a month by the tenth of the next one. The reminder
#: comes earlier than that, because a return cannot be filed until the
#: payroll it reports has actually been run.
REMITTANCE_DAY = 10


log = logging.getLogger("rx5000.hr_diary")

def _plural(n: int, one: str, many: str | None = None) -> str:
    return one if n == 1 else (many or one + "s")


def certificates(db: Session, *, today: date | None = None) -> list[dict]:
    """Practising certificates that have lapsed or are about to.

    LAPSED AND EXPIRING ARE DIFFERENT URGENCIES and are reported as such. An
    expiring certificate is a diary note; a lapsed one is a person who must
    not dispense this morning, and the difference cannot be left for somebody
    to work out from a date.
    """
    today = today or date.today()
    horizon = today + timedelta(days=CERTIFICATE_DAYS)
    rows = (db.query(Employee)
            .filter(Employee.status == "active")
            .filter(Employee.registration_expires_on.isnot(None))
            .filter(Employee.registration_expires_on <= horizon)
            .order_by(Employee.registration_expires_on.asc()).all())
    out = []
    for person in rows:
        when = person.registration_expires_on
        days = (when - today).days
        lapsed = days < 0
        out.append({
            "employee_id": person.id,
            "name": person.name,
            "job_title": person.job_title or "",
            "body": person.registration_body or "their professional body",
            "number": person.registration_number or "",
            "expires_on": when.isoformat(),
            "days": days,
            "lapsed": lapsed,
            "urgency": "urgent" if lapsed or days <= 14 else "ordinary",
            "says": (
                f"{person.name}'s {person.registration_body or 'practising'} "
                f"certificate EXPIRED {abs(days)} "
                f"{_plural(abs(days), 'day')} ago, on {when.isoformat()}. "
                f"They may not dispense until it is renewed, and it is the "
                f"pharmacy the regulator acts against, not them."
                if lapsed else
                f"{person.name}'s {person.registration_body or 'practising'} "
                f"certificate expires in {days} {_plural(days, 'day')}, on "
                f"{when.isoformat()}. Renewing goes through "
                f"{person.registration_body or 'the professional body'} and "
                f"takes time, so this is the point at which it can still be "
                f"done calmly."),
        })
    return out


def contracts(db: Session, *, today: date | None = None) -> list[dict]:
    """Fixed-term contracts running out, and probations ending.

    A CONTRACT THAT LAPSES WITHOUT A DECISION IS A DECISION. In Zimbabwean
    labour law somebody who keeps working after a fixed term expires is not
    in limbo, and a pharmacy that let the date pass has usually chosen
    something it did not mean to choose.
    """
    today = today or date.today()
    out = []

    ending = (db.query(Employee)
              .filter(Employee.status.in_(("active", "on_leave")))
              .filter(Employee.contract_ends_on.isnot(None))
              .filter(Employee.contract_ends_on
                      <= today + timedelta(days=CONTRACT_DAYS))
              .order_by(Employee.contract_ends_on.asc()).all())
    for person in ending:
        days = (person.contract_ends_on - today).days
        out.append({
            "kind": "contract",
            "employee_id": person.id, "name": person.name,
            "on": person.contract_ends_on.isoformat(), "days": days,
            "urgency": "urgent" if days <= 7 else "ordinary",
            "says": (
                f"{person.name}'s contract ran out {abs(days)} "
                f"{_plural(abs(days), 'day')} ago, on "
                f"{person.contract_ends_on.isoformat()}, and they are still "
                f"recorded as working. Letting the date pass is itself a "
                f"decision, and usually not the one anybody meant to take."
                if days < 0 else
                f"{person.name}'s contract ends in {days} "
                f"{_plural(days, 'day')}, on "
                f"{person.contract_ends_on.isoformat()}. Renewing or not "
                f"has to be decided before notice would have had to be "
                f"given."),
        })

    probation = (db.query(Employee)
                 .filter(Employee.status == "active")
                 .filter(Employee.probation_ends_on.isnot(None))
                 .filter(Employee.probation_ends_on
                         <= today + timedelta(days=PROBATION_DAYS))
                 .order_by(Employee.probation_ends_on.asc()).all())
    for person in probation:
        days = (person.probation_ends_on - today).days
        out.append({
            "kind": "probation",
            "employee_id": person.id, "name": person.name,
            "on": person.probation_ends_on.isoformat(), "days": days,
            "urgency": "ordinary",
            "says": (
                f"{person.name} finished probation {abs(days)} "
                f"{_plural(abs(days), 'day')} ago and has not been "
                f"confirmed. They have been permanent in practice for a "
                f"fortnight without being told so."
                if days < 0 else
                f"{person.name} comes off probation in {days} "
                f"{_plural(days, 'day')}, on "
                f"{person.probation_ends_on.isoformat()}."),
        })
    return out


def payroll_due(db: Session, *, today: date | None = None) -> list[dict]:
    """Payroll not yet run, and tax not yet remitted.

    TWO DIFFERENT DEADLINES AND THEY ARE OFTEN CONFUSED. Paying people is a
    date the staff know; remitting what was withheld from them is a date only
    ZIMRA knows, it falls after pay day, and the money has already left the
    account by then unless somebody set it aside. A payroll that reminds
    about the first and not the second is how a pharmacy ends up owing
    penalties on money it has already deducted.
    """
    today = today or date.today()
    out = []

    # ---- last month's payroll, if nobody has run it ----------------------
    first_of_this = today.replace(day=1)
    last_month_end = first_of_this - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)
    ran = (db.query(PayrollRun)
           .filter(PayrollRun.period_end >= last_month_start)
           .filter(PayrollRun.period_end <= last_month_end)
           .filter(PayrollRun.status != "cancelled")
           .count())
    if not ran:
        out.append({
            "kind": "not_run",
            "period": last_month_end.strftime("%B %Y"),
            "urgency": "urgent",
            "says": (
                f"No payroll has been run for "
                f"{last_month_end.strftime('%B %Y')}. Nothing has been "
                f"computed, so nothing has been paid and nothing can be "
                f"remitted - and the ZIMRA return for that month is due by "
                f"the {REMITTANCE_DAY}th of this one."),
        })

    # ---- what has been withheld and not yet handed over ------------------
    owing = (db.query(PayrollRun)
             .filter(PayrollRun.status.in_(("approved", "paid")))
             .filter(PayrollRun.period_end >= today - timedelta(days=120))
             .order_by(PayrollRun.period_end.asc()).all())
    for run in owing:
        # Due by the tenth of the month AFTER the period ends.
        after = run.period_end + timedelta(days=1)
        due = date(after.year, after.month,
                   min(REMITTANCE_DAY,
                       calendar.monthrange(after.year, after.month)[1]))
        days = (due - today).days
        if days > 14:
            continue
        taxes = round((run.paye or 0) + (run.aids_levy or 0), 2)
        social = round((run.nssa_employee or 0) + (run.nssa_employer or 0), 2)
        if taxes <= 0.01 and social <= 0.01:
            continue
        out.append({
            "kind": "remittance",
            "run_id": run.id, "reference": run.reference,
            "due_on": due.isoformat(), "days": days,
            "paye": taxes, "nssa": social,
            "currency": run.currency_code,
            "urgency": "urgent" if days <= 3 else "ordinary",
            "says": (
                f"{run.reference}: {run.currency_code} {taxes:,.2f} of PAYE "
                f"and AIDS levy and {run.currency_code} {social:,.2f} of "
                f"NSSA were withheld for "
                f"{run.period_end.strftime('%B %Y')} and were due on "
                f"{due.isoformat()}, {abs(days)} "
                f"{_plural(abs(days), 'day')} ago. This money was already "
                f"deducted from the staff's pay - nobody is short except the "
                f"pharmacy, which owes the penalty on top."
                if days < 0 else
                f"{run.reference}: {run.currency_code} {taxes:,.2f} of PAYE "
                f"and AIDS levy and {run.currency_code} {social:,.2f} of "
                f"NSSA are due to be remitted by {due.isoformat()}, in "
                f"{days} {_plural(days, 'day')}. This money has already been "
                f"deducted from the staff."),
        })
    return out


def leave_waiting(db: Session, *, today: date | None = None) -> list[dict]:
    """Leave somebody asked for and nobody answered.

    REPORTED BY HOW SOON IT STARTS, not by when it was asked. A request for
    next March can wait; one for Monday cannot, and a request that is
    answered after the day it was for has been refused in practice without
    anybody saying so.
    """
    today = today or date.today()
    rows = (db.query(LeaveRequest)
            .filter(LeaveRequest.status == "requested")
            .order_by(LeaveRequest.from_date.asc()).all())
    out = []
    for ask in rows:
        days = (ask.from_date - today).days
        person = db.get(Employee, ask.employee_id)
        out.append({
            "request_id": ask.id,
            "employee_id": ask.employee_id,
            "name": person.name if person else "somebody no longer on file",
            "from_date": ask.from_date.isoformat(),
            "days_of_leave": ask.days,
            "days": days,
            "urgency": "urgent" if days <= 3 else "ordinary",
            "says": (
                f"{(person.name if person else 'A request')} asked for leave "
                f"starting {ask.from_date.isoformat()}, which has already "
                f"begun, and nobody has answered. An unanswered request is a "
                f"refusal nobody took responsibility for."
                if days < 0 else
                f"{(person.name if person else 'A request')} asked for "
                f"{ask.days:g} {_plural(int(ask.days or 1), 'day')} of leave "
                f"from {ask.from_date.isoformat()}, in {days} "
                f"{_plural(days, 'day')}. Still waiting on a decision."),
        })
    return out


def everything(db: Session, *, today: date | None = None) -> dict:
    """The whole diary, for the screen."""
    today = today or date.today()
    certs = certificates(db, today=today)
    terms = contracts(db, today=today)
    money = payroll_due(db, today=today)
    leave = leave_waiting(db, today=today)
    urgent = sum(1 for group in (certs, terms, money, leave)
                 for row in group if row.get("urgency") == "urgent")
    return {
        "today": today.isoformat(),
        "certificates": certs,
        "contracts": terms,
        "payroll": money,
        "leave": leave,
        "urgent": urgent,
        "total": len(certs) + len(terms) + len(money) + len(leave),
        "nothing": "" if (certs or terms or money or leave) else (
            "Nothing in the employment diary needs attention: no "
            "certificate is near expiry, no contract or probation is "
            "running out, the payroll is up to date and no leave request is "
            "waiting. Dates are read off the staff records themselves, so "
            "this is only as complete as those are."),
    }


def tell_everyone(db: Session, *, today: date | None = None) -> int:
    """Push the diary to whoever can act on it.

    ADDRESSED BY CAPABILITY, NOT TO A PERSON. A pharmacy's payroll is done by
    whoever is in on Friday; naming one user means the notice stops when that
    person is on leave, which is exactly when it matters.

    DEDUPED, so a standing fact updates in place rather than arriving again
    every night until nobody reads the bell at all.
    """
    today = today or date.today()
    sent = 0

    # EVERY KEY THIS RUN FOUND STILL TRUE, so the ones it did not can be
    # cleared below. A closure rather than four `.add()` lines beside four
    # `tell` calls: the key is built in the `tell` argument and the two must
    # not be allowed to say different things, which is what happens when
    # somebody edits one of a pair.
    standing: set[str] = set()

    def keep(key: str) -> str:
        standing.add(key)
        return key

    for row in certificates(db, today=today):
        notifications.tell(
            db, kind="hr.certificate", capability="hr.manage",
            title=(f"{row['name']}: practising certificate "
                   + ("has lapsed" if row["lapsed"] else "expires soon")),
            body=row["says"], urgency=row["urgency"],
            entity_type="employee", entity_id=row["employee_id"],
            dedupe_key=keep(f"hr.cert.{row['employee_id']}."
                            f"{row['expires_on']}"))
        sent += 1

    for row in contracts(db, today=today):
        notifications.tell(
            db, kind=f"hr.{row['kind']}", capability="hr.manage",
            title=f"{row['name']}: {row['kind']} ends {row['on']}",
            body=row["says"], urgency=row["urgency"],
            entity_type="employee", entity_id=row["employee_id"],
            dedupe_key=keep(f"hr.{row['kind']}.{row['employee_id']}."
                            f"{row['on']}"))
        sent += 1

    for row in payroll_due(db, today=today):
        notifications.tell(
            db, kind="hr.payroll", capability="hr.payroll",
            title=("Payroll not run for " + row["period"]
                   if row["kind"] == "not_run"
                   else f"{row['reference']}: PAYE and NSSA due "
                        f"{row['due_on']}"),
            body=row["says"], urgency=row["urgency"],
            entity_type="payroll_run", entity_id=row.get("run_id"),
            dedupe_key=keep(f"hr.payroll.notrun.{row['period']}"
                            if row["kind"] == "not_run"
                            else f"hr.payroll.remit.{row['run_id']}"))
        sent += 1

    for row in leave_waiting(db, today=today):
        notifications.tell(
            db, kind="hr.leave", capability="hr.manage",
            title=f"{row['name']}: leave from {row['from_date']} unanswered",
            body=row["says"], urgency=row["urgency"],
            entity_type="leave_request", entity_id=row["request_id"],
            dedupe_key=keep(f"hr.leave.{row['request_id']}"))
        sent += 1

    # AND WHAT STOPPED BEING TRUE STOPS BEING TOLD.
    #
    # The diary recomputes the whole of what it knows on every run, so any
    # `hr.` key it did not write this time is a fact that has been dealt
    # with: the certificate was renewed, the leave was answered, the payroll
    # was run. Before this they stayed on the bell until somebody opened the
    # list, and even then only for that person.
    #
    # AFTER the four loops and before the commit, so a run that raised part
    # way through clears nothing - see `notifications.only_these_stand`. A
    # diary that cleared "payroll not run" because the query that finds it
    # failed is the one mistake here that matters.
    cleared = notifications.only_these_stand(
        db, prefix="hr.", keys=standing,
        said="This has been dealt with.")
    db.commit()
    if cleared:
        log.info("HR diary: %s notification(s) no longer true", cleared)
    return sent
