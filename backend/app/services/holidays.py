"""Which days the pharmacy does not open, and what that costs a leave request.

THE QUESTION THIS ANSWERS. Somebody asks for the 20th to the 27th off. That
is eight days on a calendar, six if you drop the weekend, and five if the
25th is Christmas. Only the last number is the one that comes off their
entitlement, and until there was a holiday calendar this product could not
work it out - `LeaveRequest.days` was typed in by whoever approved it.

WHAT IS COMPUTED AND WHAT IS NOT.

Easter is computed, because it is arithmetic: the Gregorian algorithm gives
the date exactly, every year, and Good Friday and Easter Monday hang off it.
Nothing is guessed there.

Everything else that moves is *offered* and then confirmed by a person. A
holiday the government shifts to the following Monday, a day of mourning, a
re-run election - these arrive by notice, sometimes inside a week, and a
product that inferred them would be confidently wrong on exactly the days
somebody was counting on. So the seed writes real dated rows for ONE year,
says which of them it is sure about, and the pharmacy edits the list.

WHY NOT A LIBRARY. The same reason: a library knows the statute and not the
notice, and it has no opinion about the Tuesday this pharmacy closed for a
funeral. The pharmacy's own closures sit on the same calendar as the
statutory ones because for counting a day of leave they are the same fact.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import Holiday


class HolidayError(Exception):
    """Something about the calendar that the caller has to decide."""


def easter(year: int) -> _dt.date:
    """Easter Sunday, by the anonymous Gregorian algorithm.

    Arithmetic, not a lookup table, so it is right for any year the pharmacy
    is still running and there is no list to go stale.
    """
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month, day = divmod(h + el - 7 * m + 114, 31)
    return _dt.date(year, month, day + 1)


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> _dt.date:
    """The nth given weekday of a month - the second Monday of August, say."""
    first = _dt.date(year, month, 1)
    ahead = (weekday - first.weekday()) % 7
    return first + _dt.timedelta(days=ahead + 7 * (nth - 1))


@dataclass
class Proposed:
    name: str
    on_date: _dt.date
    #: Whether this date is arithmetic or a convention that a notice can move.
    certain: bool
    note: str = ""


def zimbabwe(year: int) -> list[Proposed]:
    """The Zimbabwean public holidays for one year, with the doubt marked.

    `certain` is the honest part of this function. A fixed-date holiday and
    an Easter date are arithmetic. Heroes' Day and Defence Forces Day are
    observed on the second Monday of August and the day after, and a fixed
    holiday falling on a Sunday is customarily taken on the Monday - both are
    conventions a government notice overrides, and in Zimbabwe it does. Those
    come back `certain=False` so the screen can ask somebody to check them
    against this year's notice rather than presenting them as settled.
    """
    sunday = easter(year)
    days: list[Proposed] = [
        Proposed("New Year's Day", _dt.date(year, 1, 1), True),
        Proposed("Robert Gabriel Mugabe National Youth Day",
                 _dt.date(year, 2, 21), True),
        Proposed("Good Friday", sunday - _dt.timedelta(days=2), True),
        Proposed("Easter Saturday", sunday - _dt.timedelta(days=1), True),
        Proposed("Easter Monday", sunday + _dt.timedelta(days=1), True),
        Proposed("Independence Day", _dt.date(year, 4, 18), True),
        Proposed("Workers' Day", _dt.date(year, 5, 1), True),
        Proposed("Africa Day", _dt.date(year, 5, 25), True),
        Proposed("Heroes' Day", _nth_weekday(year, 8, 0, 2), False,
                 "Observed on the second Monday of August. Check this "
                 "year's government notice - the date is sometimes moved."),
        Proposed("Defence Forces Day", _nth_weekday(year, 8, 0, 2)
                 + _dt.timedelta(days=1), False,
                 "The day after Heroes' Day. Check this year's notice."),
        Proposed("Unity Day", _dt.date(year, 12, 22), True),
        Proposed("Christmas Day", _dt.date(year, 12, 25), True),
        Proposed("Boxing Day", _dt.date(year, 12, 26), True),
    ]
    # A FIXED HOLIDAY ON A SUNDAY IS CUSTOMARILY TAKEN ON THE MONDAY, and
    # that is a custom rather than a rule, so the extra day is offered with
    # the doubt attached rather than written in as though it were settled.
    extra: list[Proposed] = []
    for day in days:
        if day.certain and day.on_date.weekday() == 6:
            extra.append(Proposed(
                f"{day.name} (observed)", day.on_date + _dt.timedelta(days=1),
                False,
                f"{day.name} falls on a Sunday. The Monday is customarily "
                f"taken instead - confirm against this year's notice."))
    return sorted(days + extra, key=lambda d: d.on_date)


def between(db: Session, start: _dt.date, end: _dt.date) -> list[Holiday]:
    """Every holiday on the calendar in a range, earliest first."""
    return (db.query(Holiday)
            .filter(Holiday.on_date >= start, Holiday.on_date <= end)
            .order_by(Holiday.on_date)
            .all())


def closed_dates(db: Session, start: _dt.date, end: _dt.date) -> set[_dt.date]:
    """The dates in a range on which the pharmacy does not open.

    Only the ones marked `closed`. A public holiday a pharmacy trades through
    is still on the calendar - it changes pay, not attendance - and counting
    it as a day off would quietly give somebody a day of leave back.
    """
    return {h.on_date for h in between(db, start, end) if h.closed}


def working_days(db: Session, start: _dt.date, end: _dt.date, *,
                 saturdays: bool = False) -> float:
    """How many working days a span actually costs, both ends included.

    Sundays never count. Saturdays count only if the caller says the pharmacy
    works them, because a dispensary in a shopping centre does and a clinic
    dispensary does not, and the difference is a day of somebody's leave.
    """
    if end < start:
        raise HolidayError(
            "The last day is before the first one. Check the dates.")
    off = closed_dates(db, start, end)
    total = 0.0
    day = start
    while day <= end:
        weekday = day.weekday()
        works = weekday < 5 or (saturdays and weekday == 5)
        if works and day not in off:
            total += 1
        day += _dt.timedelta(days=1)
    return total


def explain(db: Session, start: _dt.date, end: _dt.date, *,
            saturdays: bool = False) -> dict:
    """The count, and the sentence that says how it was reached.

    A NUMBER NOBODY CAN CHECK IS A NUMBER NOBODY TRUSTS. "Eight days off, six
    working days" is an answer; "6" is a figure an employee argues with and
    an approver cannot defend. So the span, the weekend days and each named
    holiday come back with it, and the screen prints them.
    """
    if end < start:
        raise HolidayError(
            "The last day is before the first one. Check the dates.")
    span = (end - start).days + 1
    names = [(h.on_date, h.name)
             for h in between(db, start, end) if h.closed]
    weekend = 0
    day = start
    while day <= end:
        if day.weekday() == 6 or (day.weekday() == 5 and not saturdays):
            weekend += 1
        day += _dt.timedelta(days=1)
    days = working_days(db, start, end, saturdays=saturdays)

    bits = [f"{span} day(s) from {start:%d %b} to {end:%d %b}"]
    if weekend:
        bits.append(f"less {weekend} weekend day(s)")
    if names:
        # NAMED, not counted. "Less 2 public holidays" invites the question;
        # "less Christmas Day and Boxing Day" answers it.
        bits.append("less " + " and ".join(
            f"{name} ({on:%d %b})" for on, name in names))
    return {
        "days": days,
        "span": span,
        "weekend_days": weekend,
        "holidays": [{"on_date": on.isoformat(), "name": name}
                     for on, name in names],
        "says": " ".join(bits) + f" = {days:g} working day(s).",
    }
