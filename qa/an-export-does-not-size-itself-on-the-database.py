"""An export's memory must not grow with the number of rows.

WHAT THIS GUARDS, AND WHAT IT COST TO LEARN

3 December 2026. The hosted API died repeatedly with "Ran out of memory (used
over 2GB)". The metrics graph showed a flat 400 MB all day and then a single
vertical line to the 2 GB limit - no climb, one sample. The access log named
nothing, because uvicorn logs a request when it FINISHES and this one never
did. Every till in the pharmacy read "No connection to the server" and
dispensing was closed, three times.

Two faults, both in the export path, and neither of them new:

  `_all_rows` asked a PAGED report for `total` rows in one call. Those reports
  are paged precisely because they are too big to hold - the audit log reaches
  tens of thousands of rows a week - so the export undid the only protection
  they had.

  `to_xlsx` built an ordinary `openpyxl.Workbook`, which keeps a live Python
  object per cell at roughly a kilobyte each. A quarter of a million rows by
  ten columns is two and a half million objects, wanted all at once.

So this file measures. It does not check that `write_only=True` appears in the
source - a guard that reads the code it guards proves only that somebody typed
something. It builds the same report at two sizes and compares what the process
actually allocated.

    python -E qa/an-export-does-not-size-itself-on-the-database.py
    python -E qa/an-export-does-not-size-itself-on-the-database.py --plant

THE PLANT restores the old workbook: one `Workbook()` and a cell per value. It
must fail here, and it fails on the measurement rather than on a string match.
"""
from __future__ import annotations

import gc
import io
import sys
import tracemalloc

sys.path.insert(0, "backend")

from app.services.reports.engine import Column, Report  # noqa: E402
from app.services.reports import engine  # noqa: E402

PLANT = "--plant" in sys.argv

#: Row counts to compare. Small enough to run in a few seconds, far enough
#: apart that a per-cell cost cannot hide in the noise.
FEW, MANY = 500, 20_000

#: How much the big export may exceed the small one, once the rows themselves
#: are accounted for. Streaming is not free - the zip buffer grows with the
#: file - but it must not grow by a Python object per cell.
ALLOWED_GROWTH = 6.0


def a_report() -> Report:
    """Ten columns of the kinds a real report mixes."""
    return Report(
        key="guard_export", title="Guard", module="guard",
        columns=[
            Column(key="sale_number", header="Sale", kind="code"),
            Column(key="when", header="When", kind="date"),
            Column(key="who", header="Who", kind="text"),
            Column(key="what", header="What", kind="text"),
            Column(key="qty", header="Qty", kind="number"),
            Column(key="price", header="Price", kind="money", total=True),
            Column(key="cost", header="Cost", kind="money", total=True),
            Column(key="margin", header="Margin", kind="percent"),
            Column(key="branch", header="Branch", kind="text"),
            Column(key="note", header="Note", kind="text"),
        ],
        rows=lambda db, params: [],
    )


def made_up(n: int) -> list[dict]:
    from datetime import date
    return [{
        "sale_number": f"S{i:08d}", "when": date(2026, 12, 3),
        "who": "kdeshe", "what": f"AMOXICILLIN 500MG CAPSULE {i}",
        "qty": i % 90 + 1, "price": 12.5 + i % 40, "cost": 7.25 + i % 30,
        "margin": 41.2, "branch": "Lobengula", "note": "dispensed at counter",
    } for i in range(n)]


def peak_building(report: Report, rows: list[dict]) -> int:
    """Bytes at peak while the file is built - the rows themselves excluded.

    The rows are made before the measurement starts, so what is measured is
    what BUILDING costs on top of holding them. That is the number that was
    two and a half million cell objects.
    """
    engine.REGISTRY[report.key] = report
    original = engine._all_rows
    engine._all_rows = lambda db, key, given, **kw: (report, {}, rows)
    gc.collect()
    tracemalloc.start()
    try:
        body = engine.to_xlsx(None, report.key, {})
        _peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
        engine._all_rows = original
        engine.REGISTRY.pop(report.key, None)
    assert body[:2] == b"PK", "that is not a .xlsx"
    return _peak


def plant() -> None:
    """The workbook as it was: one Python object per cell."""
    from openpyxl import Workbook

    def old_to_xlsx(db, key, given, **kw):
        report, params, rows = engine._all_rows(db, key, given, **kw)
        book = Workbook()
        sheet = book.active
        for r, row in enumerate(rows, start=5):
            for i, column in enumerate(report.columns, start=1):
                sheet.cell(row=r, column=i, value=row.get(column.key))
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    engine.to_xlsx = old_to_xlsx


def main() -> int:
    if PLANT:
        plant()
        print("PLANTED: the workbook keeps a cell object per value\n")

    report = a_report()
    # WARM FIRST. openpyxl, its styles and the zip machinery are imported and
    # cached on the first build, and that one-time cost landed in whichever
    # measurement ran first - which made a 500-row file look more expensive
    # than a 20,000-row one and the guard pass for the wrong reason.
    peak_building(report, made_up(FEW))
    small = peak_building(report, made_up(FEW))
    large = peak_building(report, made_up(MANY))

    per_row = (large - small) / (MANY - FEW)
    growth = large / max(small, 1)
    cells = (MANY - FEW) * len(report.columns)

    print(f"  {FEW:>6,} rows: {small/1e6:8.1f} MB to build")
    print(f"  {MANY:>6,} rows: {large/1e6:8.1f} MB to build")
    print(f"  {cells:,} more cells cost {(large-small)/1e6:.1f} MB "
          f"({per_row:,.0f} bytes a row)")
    print(f"  growth: {growth:.1f}x  (allowed {ALLOWED_GROWTH:.0f}x)\n")

    if growth > ALLOWED_GROWTH:
        print(f"FAIL: building the file costs {growth:.1f}x more for "
              f"{MANY//FEW}x the rows.")
        print("      The workbook is holding the sheet rather than streaming "
              "it, which is what\n      took production down on 3 December "
              "2026. Use Workbook(write_only=True).")
        return 1

    # And the ceiling, which is the other half: a paged report must be counted
    # before it is fetched, and refused in words.
    asked = []

    def paged(db, params, offset, limit):
        asked.append((offset, limit))
        return engine.EXPORT_CEILING + 1, []

    big = a_report()
    big.key = "guard_export_big"
    big.paged_rows = paged
    engine.REGISTRY[big.key] = big
    try:
        engine._all_rows(None, big.key, {})
    except ValueError as exc:
        said = str(exc)
    else:
        said = ""
    finally:
        engine.REGISTRY.pop(big.key, None)

    if not said:
        print("FAIL: a paged report past the ceiling was exported anyway.")
        return 1
    if max((limit for _o, limit in asked), default=0) > engine.EXPORT_WINDOW:
        print(f"FAIL: it asked for {max(l for _o, l in asked):,} rows in one "
              "call before refusing.")
        return 1
    if f"{engine.EXPORT_CEILING:,}" not in said or "Narrow" not in said:
        print(f"FAIL: the refusal does not say how many or what to do: {said}")
        return 1

    print(f"  past the ceiling it says so, having asked for at most "
          f"{max(l for _o, l in asked):,} rows:")
    print(f"    {said}\n")
    print("PASS: the file streams and the ceiling speaks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
