"""An empty report says where its rows are, instead of asking the reader to guess.

WHY THIS IS GUARDED RATHER THAN TRUSTED

A report that comes back empty is the one moment a report cannot be checked by
reading it. Every other fault shows itself: a wrong total is a number somebody
can disagree with, a missing column is a gap on the page. An empty report looks
exactly like a correct report of a quiet week, and the person reading it has no
way to tell those apart. So it has to say which it is.

WHAT WAS FOUND BY ASKING

Ninety-six reports in the catalogue. Run on their own defaults, sixty-five
returned rows and thirty-one returned nothing — and twenty-four of those
thirty-one had rows all along, within a month or a quarter of the period they
were asked about. Every one of them was empty for the same reason: the default
period is this month to date, and their last activity was the month before.

The screen said: "Nothing matched. Try a wider date range."

That is the controlled-drugs register, with three and a half thousand entries
behind it, telling a pharmacist to go and guess. It is the claims remittance
report with three thousand four hundred. The system had the query and the
dates; it could look, and it was asking somebody else to.

WHAT THIS CHECKS

Every report, on its own defaults. Where one comes back empty and its rows are
in fact reachable by widening the period, the answer has to carry `elsewhere`
— how many, how far out, and the most recent date where the report has a date
column to take one from. A report with no bounded period, or with no rows
anywhere, is left alone: for those, empty is the whole truth and inventing
something to say would be worse than saying nothing.

It also holds the cost down. The all-time run of the largest report in this
catalogue takes five and a half seconds, which is far too long to add to a
screen that is otherwise instant, so the engine steps outward in windows and
stops at the first one that answers. This fails if any report's empty answer
takes longer than SLOWEST.

Run: python qa/an-empty-report-says-where-its-rows-are.py [--plant]
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.database import SessionLocal                          # noqa: E402
from app import tenancy                                        # noqa: E402
from app.services.reports import engine                        # noqa: E402
import app.services.reports.definitions                        # noqa: E402,F401

#: How long an empty report may take to say where its rows are. Generous
#: against the measured worst case of a tenth of a second, because this runs on
#: whatever machine happens to be free; tight enough to catch somebody
#: reaching for an all-time scan, which measured five and a half seconds.
SLOWEST = 2.5


def main() -> int:
    plant = "--plant" in sys.argv
    db = SessionLocal()

    if plant:
        # THE FAULT AS IT WAS: the engine does not look, so the screen has
        # nothing to say but "try a wider date range".
        engine._where_it_is = lambda db, report, params: None

    faults = []
    silent = []
    answered = 0
    slowest = (0.0, "")

    with tenancy.unscoped():
        for key in sorted(engine.REGISTRY):
            report = engine.REGISTRY[key]
            started = time.perf_counter()
            try:
                result = engine.run(db, key, {})
            except Exception as exc:
                faults.append(f"{key} would not run at all: "
                              f"{type(exc).__name__}: {exc}")
                continue
            took = time.perf_counter() - started
            if result["total"]:
                continue
            if took > slowest[0]:
                slowest = (took, key)
            if took > SLOWEST:
                faults.append(
                    f"{key} took {took:.1f}s to report that it is empty. An "
                    f"empty report is the cheap case and has to stay the cheap "
                    f"case, or the widening becomes an all-time scan on every "
                    f"quiet screen")

            told = result.get("elsewhere")
            if told:
                answered += 1
                if not told.get("found"):
                    faults.append(f"{key} says its rows are elsewhere and then "
                                  f"reports none there")
                if not (told.get("from") and told.get("to")):
                    faults.append(f"{key} says where its rows are without the "
                                  f"dates to go there, so the screen can offer "
                                  f"a sentence and not a way out")
                continue

            # Nothing said. That is only right if there is nothing to say.
            if engine._period_keys(report) is None:
                continue
            silent.append(key)

    # A report that stayed silent but does have rows within reach is the fault
    # this guard exists for.
    with tenancy.unscoped():
        for key in silent:
            report = engine.REGISTRY[key]
            params = engine.resolve_params(report, {})
            # Asked directly, bypassing whatever `run` did or did not do.
            reachable = engine._where_it_is(db, report, params) \
                if not plant else _look(db, report, params)
            if reachable:
                faults.append(
                    f"{key} came back empty and said nothing, while "
                    f"{reachable['found']} row(s) sit within "
                    f"{reachable['widened_by']} days of the period it was "
                    f"asked about. That is the register that reads as broken "
                    f"to the one person who needed to know it was quiet")

    if plant:
        if faults:
            print(f"ok  planted fault caught: {len(faults)} empty report(s) "
                  f"with nothing to say about rows they could have found")
            return 0
        print("FAIL  an engine that never looks went unreported")
        return 1

    if not faults:
        print(f"ok  {answered} empty report(s) say where their rows are; "
              f"{len(silent)} have none anywhere, which is the whole truth. "
              f"Slowest empty answer {slowest[0]:.2f}s ({slowest[1] or 'none'})")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s) in what an empty report says\n")
    for line in faults:
        print("  " + line)
    return 1


def _look(db, report, params):
    """The real widening, for use when the plant has replaced the engine's."""
    from datetime import date, timedelta
    pair = engine._period_keys(report)
    if not pair:
        return None
    lo_key, hi_key = pair
    lo, hi = params.get(lo_key), params.get(hi_key)
    if not isinstance(lo, date) or not isinstance(hi, date):
        return None
    for days in engine.LOOK_OUT:
        wider = dict(params)
        wider[lo_key] = lo - timedelta(days=days)
        wider[hi_key] = hi + timedelta(days=days)
        try:
            if report.paged_rows:
                found, _ = report.paged_rows(db, wider, 0, 1)
            else:
                found = len(report.rows(db, wider))
        except Exception:
            return None
        if found:
            return {"found": found, "widened_by": days}
    return None


if __name__ == "__main__":
    raise SystemExit(main())
