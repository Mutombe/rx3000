"""No report prints a dash where a fact is missing. It says what is missing.

WHY A DASH IS THE WRONG MARK

A dash in a cell is read as four different things by four different people: not
applicable, nothing, nought, and withheld. On a printed report handed to a
medical aid or an inspector it reads as the last one, which is the only reading
that can cost the pharmacy something.

The front end already knew this. `ReportRunner`'s `ABSENT` map turns an empty
money cell into "not recorded" and an empty rate into "not measured", and the
comment above it says why: an unrecorded amount and an unmeasured rate are not
the same fact and should not read the same.

THE FAULT THIS WAS WRITTEN AFTER

That map only fires on a blank. Thirty-four places in the report catalogue sent
the literal string "-" instead — `names.get(user_id, "-")`, and so on through
suppliers, schemes, patients, drivers and cashiers. The cell was never blank,
the map never fired, and the dash printed anyway. The server was putting back
the exact mark the front end had been written to remove.

One of them was not even a lookup: the price-override report hardcoded
`"approved_by": "-"` on every till line, where the honest words are "no
override on record" — which is not a dash's worth of nothing, it is the reason
that line is on the report at all.

WHAT THIS CHECKS

Both ends of it, because either alone can be got round.

  * The catalogue's source, for a dash used as a default or a value. This
    catches a new one the day it is written, whether or not any data in any
    tenant happens to exercise that branch.
  * Every report actually run, for a cell that is a dash or an en or em dash,
    which is the same mark typed differently.

Run: python qa/a-report-never-prints-a-dash.py [--plant]
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.database import SessionLocal                          # noqa: E402
from app import tenancy                                        # noqa: E402
from app.services.reports import engine                        # noqa: E402
import app.services.reports.definitions                        # noqa: E402,F401

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = os.path.join(HERE, "..", "backend", "app", "services", "reports",
                         "definitions.py")

#: Every mark that reads as a dash in a cell. The plain hyphen is the one that
#: was found; the other two are what somebody reaches for when they are told
#: not to use the first.
DASHES = {"-", "--", "–", "—", "−"}

#: A dash standing in for a value in the source. `, "-")` is a dict `.get`
#: default and `: "-"` is a literal; both were present.
IN_SOURCE = re.compile(r'(?:,\s*|:\s*)"(?:-|--|–|—|−)"')


def main() -> int:
    plant = "--plant" in sys.argv

    faults = []

    # ---- the source ---------------------------------------------------
    with open(CATALOGUE, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.lstrip().startswith("#"):
                continue
            if IN_SOURCE.search(line):
                faults.append(
                    f"definitions.py:{number} uses a dash where a fact is "
                    f"missing: {line.strip()[:72]}. Say what is absent in "
                    f"words, because the reader cannot tell a dash meaning "
                    f"'none' from one meaning 'withheld'")

    # ---- and what the reports actually print --------------------------
    db = SessionLocal()
    checked = 0
    cells = 0
    with tenancy.unscoped():
        for key in sorted(engine.REGISTRY):
            report = engine.REGISTRY[key]
            given = {}
            for param in report.params:
                if param.kind == "date":
                    given[param.key] = (
                        "2030-12-31"
                        if param.key.endswith("_to")
                        or param.key in ("upto", "as_at", "asof", "to", "date")
                        else "2000-01-01")
            try:
                _r, _p, rows = engine._all_rows(db, key, given)
            except Exception as exc:
                # Truncated: a refused statement quotes itself back, and one
                # IN clause of fifty thousand placeholders is twenty thousand
                # characters of question marks that bury every other fault
                # reported alongside it.
                said = " ".join(str(exc).split())[:180]
                faults.append(f"{key} would not run over a wide period: "
                              f"{type(exc).__name__}: {said}")
                continue
            checked += 1
            if plant and key == "stock_write_offs" and rows:
                # THE FAULT AS IT WAS: a lookup that misses, defaulted to a
                # dash rather than to what the absence means.
                rows = [dict(r) for r in rows]
                rows[0]["user"] = "-"
            shown = {c.key for c in report.columns}
            for row in rows:
                for name, value in row.items():
                    if name not in shown:
                        continue          # not printed, so not a printed dash
                    cells += 1
                    if isinstance(value, str) and value.strip() in DASHES:
                        faults.append(
                            f"{key} prints '{value.strip()}' in its "
                            f"'{name}' column. On a report that leaves the "
                            f"building that reads as a redaction")
                        break

    if plant:
        if faults:
            print("ok  planted fault caught: a report cell holding a dash "
                  "where the absence should have been named")
            return 0
        print("FAIL  a dash in a printed cell went unreported")
        return 1

    if not faults:
        print(f"ok  no dashes in the catalogue's source and none in "
              f"{cells:,} printed cell(s) across {checked} report(s); every "
              f"absence is named in words")
        return 0

    # One line per report rather than per row: a lookup that misses tends to
    # miss thousands of times and the first one says everything.
    print(f"\nFAIL  {len(faults)} place(s) where a report says nothing with a "
          f"dash\n")
    for line in faults[:40]:
        print("  " + line)
    if len(faults) > 40:
        print(f"  ... and {len(faults) - 40} more")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
