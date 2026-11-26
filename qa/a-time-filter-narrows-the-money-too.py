"""A time of day narrows the money as well as the counts.

THE BUG THIS EXISTS FOR.

`_dispensers` works the counts and the money out in two separate queries, and
it has to: the obvious single join fans out and reported five times the real
takings. The counts come off the dispensings; the money comes off the sale
lines, attributed through a subquery that says who dispensed each prescription
item FIRST.

So a clock filter has to go in TWO places. Put it only on the counts - which
is the obvious place, because that is where the dates already are - and the
panel shows the morning's scripts beside the whole day's money. Every derived
figure in the row is then wrong in a way that looks plausible: value a script
roughly triples, and a dispenser's margin is computed from a day's takings
over a morning's scripts.

Nothing fails. No request errors. A manager reads it and concludes the
mornings are extraordinarily profitable.

WHAT IS CHECKED, against the database that is actually there:

1. The hours partition the day. Early + morning + afternoon must equal the
   whole day's scripts exactly, so the clause neither drops nor double-counts.
2. The ownership subquery narrows too - the thing the money hangs off.
3. A range that crosses midnight is a range, not an empty set.
4. An unreadable time is the whole day, not an error.

Check 2 is the headline. It is asserted on the subquery directly rather than
on the money, because a snapshot whose sale lines carry no
`prescription_item_id` reports nought either way - and a guard that passes
because both numbers are zero is the fixture fault this codebase has been
bitten by before.
"""
from __future__ import annotations

import pathlib
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

#: September 2026 is where this snapshot's dispensings are. Any month with
#: rows in it would do; the figures below are never hard-coded, only compared
#: against each other.
SINCE, UNTIL = date(2026, 9, 1), date(2026, 9, 30)


def _statements(db, **hours) -> list[str]:
    """Every statement `_dispensers` actually sends, for one set of hours.

    IT WATCHES THE REAL QUERY RATHER THAN REBUILDING IT. The first version of
    this guard composed its own copy of the ownership subquery and asserted
    on that - so removing the clock from the real one changed nothing it
    looked at, and the plant walked straight past. A guard on a
    reimplementation is a guard on nothing.
    """
    from sqlalchemy import event

    from app.database import engine
    from app.services import dispensary_performance as perf

    seen: list[str] = []

    def watch(conn, cursor, statement, params, context, many):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", watch)
    try:
        perf.dispensers_between(db, SINCE, UNTIL, **hours)
    finally:
        event.remove(engine, "before_cursor_execute", watch)
    return seen


#: What an hour comparison looks like once SQLAlchemy has compiled it. On
#: SQLite `extract` becomes STRFTIME; on Postgres it stays EXTRACT. Either
#: spelling counts - the point is that the clause reached the database.
CLOCK_SQL = ("strftime", "extract")


def faults() -> list[str]:
    from app import tenancy
    from app.database import SessionLocal
    from app.services import dispensary_performance as perf

    bad: list[str] = []
    db = SessionLocal()
    try:
        with tenancy.unscoped():
            def scripts(since="", until="") -> int:
                rows = perf.dispensers_between(db, SINCE, UNTIL,
                                               from_time=since, to_time=until)
                return sum(r["scripts"] for r in rows)

            whole = scripts()
            if not whole:
                return [f"No dispensings between {SINCE} and {UNTIL}, so this "
                        f"guard proved nothing. Point SINCE/UNTIL at a month "
                        f"with rows in it."]

            # ---- 1. the hours partition the day ----
            early = scripts("00:00", "07:59")
            morning = scripts("08:00", "11:59")
            after = scripts("12:00", "23:59")
            if early + morning + after != whole:
                bad.append(
                    f"The hours do not partition the day: "
                    f"{early} + {morning} + {after} = "
                    f"{early + morning + after}, against {whole} for the "
                    f"whole day. The clock clause is dropping rows or "
                    f"counting them twice.")

            # ---- 2. THE HEADLINE: the money's own subquery carries it ----
            #
            # Asserted on the SQL that was sent, not on the money, because
            # this snapshot has six sale lines carrying a
            # `prescription_item_id` and so reports nought either way - and a
            # guard that passes because both figures are zero is the fixture
            # fault this codebase has already been bitten by.
            sent = _statements(db, from_time="08:00", to_time="11:59")
            # The ownership subquery is the one taking `min(dispensings.id)`.
            owners = [q for q in sent if "min(" in q.lower()
                      and "dispensing" in q.lower()]
            if not owners:
                bad.append(
                    "No statement taking min(dispensings.id) was sent, so "
                    "the ownership subquery this check is about was not "
                    "found. Has _dispensers been restructured?")
            for query in owners:
                low = query.lower()
                if not any(spelling in low for spelling in CLOCK_SQL):
                    bad.append(
                        "The ownership subquery went to the database with "
                        "NO clock filter on it, though hours were asked "
                        "for. The money is attributed through that "
                        "subquery, so the panel shows a morning's scripts "
                        "beside the whole day's takings - and every figure "
                        "derived from the pair, value a script and margin "
                        "among them. Nothing errors; the mornings simply "
                        "look extraordinarily profitable.")
                    break

            # And the counts, which is the obvious half.
            counted = [q for q in sent if "count(" in q.lower()
                       and "dispensing" in q.lower()
                       and "min(" not in q.lower()]
            for query in counted:
                if not any(s in query.lower() for s in CLOCK_SQL):
                    bad.append("The counting query went to the database "
                               "with no clock filter on it.")
                    break

            # ---- 3. a shift that crosses midnight is a shift ----
            wrap = scripts("22:00", "02:00")
            late = scripts("22:00", "23:59")
            if late and not wrap:
                bad.append(
                    f"22:00 to 02:00 answered nothing, though 22:00 to 23:59 "
                    f"answered {late}. A range read the wrong way round is "
                    f"being treated as an empty set, so a night pharmacy's "
                    f"shift looks like a quiet night.")

            # ---- 4. a time nobody can read is the whole day ----
            for nonsense in ("9", "banana", "24:00", "08-30"):
                if scripts(nonsense, "") != whole:
                    bad.append(
                        f"{nonsense!r} as a time changed the answer. An "
                        f"unreadable time must mean no filter - it arrives "
                        f"from a query string, and the right answer to a "
                        f"typo is the whole day.")
    finally:
        db.close()
    return bad


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s) in the time-of-day filter.")
        return 1
    print("ok   the clock partitions the day, narrows the ownership subquery "
          "the money hangs off,\n     survives midnight, and ignores a time "
          "it cannot read")
    return 0


# ---------------------------------------------------------------- the plants
PLANTS = ("the clock left off the money's subquery",
          "a midnight-crossing range read as an empty set")

TARGET = ROOT / "backend" / "app" / "services" / "dispensary_performance.py"


def _planted() -> int:
    import os
    import subprocess

    missed = []
    for which in PLANTS:
        original = TARGET.read_text(encoding="utf-8")
        if which == "the clock left off the money's subquery":
            broken = original.replace(
                "    if clock is not None:\n"
                "        first_q = first_q.filter(clock)\n", "", 1)
        else:
            broken = original.replace(
                "    return or_(clock >= since, clock <= until)",
                "    return and_(clock >= since, clock <= until)", 1)
        if broken == original:
            print(f"  MISS  {which}: the plant changed nothing, so its "
                  f"anchor no longer matches the source.")
            missed.append(which)
            continue
        try:
            TARGET.write_text(broken, encoding="utf-8")
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the module being planted, so re-reading it here would
            # test the copy in memory; and a cached .pyc of the broken source
            # would outlive the restore and fail the next honest run.
            run = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = run.returncode != 0
            print(f"  {'caught' if caught else 'MISSED'}  {which}")
            if not caught:
                missed.append(which)
                print("        " + (run.stdout or run.stderr).strip()[:200])
        finally:
            TARGET.write_text(original, encoding="utf-8")
    return 1 if missed else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(_planted())
    raise SystemExit(report())
