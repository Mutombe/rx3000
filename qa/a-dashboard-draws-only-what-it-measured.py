"""The dispensary dashboard never draws a nought it did not measure.

WHY THIS GUARD EXISTS

The screen it protects is read the way the pharmacy's own spreadsheet is read:
a day against a normal day, a month against the three before it. Every one of
those comparisons is a division, and a division quietly treats "not measured"
and "nought" as the same thing. Three of them were wrong on the first run
against real data, and all three looked completely plausible on screen:

  * July and August 2026 reported a dispensary of 0.00 a day. 7,381 sale lines
    across those two months carry no `prescription_item_id` - that is how the
    sales imported from Care Xpress's old till arrived - beside 8,250
    dispensings attached to no sale at all. Rendered as a split, those months
    read as 100% front shop and a dispensary that had collapsed.

  * The month's claims came to 393,909. 38 of them were in ZWG and came to
    388,857; 39 were in USD and came to 2,420. Added together against a month
    that took 4,384 over the counter, the figure was a hundred times the
    pharmacy's turnover and meant nothing at all.

  * Every day nobody traded reported -100% against normal, which put a column
    of red down a table beside the four days that actually happened.

None of the three is a crash, a stack trace or a failing request. Each is a
number that is simply wrong, on a screen whose entire purpose is to be
believed. That is what this checks.

Run it from the repository root:

    python -E qa/a-dashboard-draws-only-what-it-measured.py
    python -E qa/a-dashboard-draws-only-what-it-measured.py --plant
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "backend"))

PERF = os.path.join(ROOT, "backend", "app", "services", "dispensary_performance.py")
PAGE = os.path.join(ROOT, "frontend", "src", "pages", "DispensaryPerformance.tsx")
CHARTS = os.path.join(ROOT, "frontend", "src", "components", "charts.tsx")

# The app is imported for its service module, and importing it builds an
# engine from DATABASE_URL. A scratch file, set BEFORE the import, so this
# can never reach a real database - see `a-guard-gets-its-own-database`.
SCRATCH = os.path.join(tempfile.gettempdir(), "rx5000-dashboard-guard.sqlite")
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.replace("\\", "/")


def read(path: str) -> str:
    return io.open(path, encoding="utf-8", newline="").read()


def day(**over) -> dict:
    """A day with nothing in it, which the service's own blank is."""
    from app.services import dispensary_performance as perf

    row = perf._blank_day("2026-11-02")
    row.update(over)
    return row


def faults() -> list[str]:
    said: list[str] = []
    from app.services import dispensary_performance as perf

    # ---- a period that cannot be split says so ------------------------
    #
    # Sales exist, not one line carries a script link. The split is absent,
    # not nought, and three derived figures go with it.
    imported = perf._derive(day(pos=50629.52, pos_cost=26000.0,
                                sale_lines=5391, linked_lines=0, scripts=2018))
    if imported["split_known"]:
        said.append(
            "A month whose sale lines carry no dispensing link is reported as "
            "split anyway, so the imported history reads as 100% front shop "
            "and a dispensary that collapsed. 7,381 lines across July and "
            "August 2026 are exactly this.")
    for field in ("rx_gp_pct", "pos_gp_pct", "dispensary_share",
                  "value_per_script"):
        if imported[field] is not None:
            said.append(
                "`%s` is reported for a period whose lines could not be "
                "placed on either side of the dispensary. There is no such "
                "figure for that period; the screen has to say so." % field)

    # ---- and one that can, still does ---------------------------------
    real = perf._derive(day(dispensary=623.40, dispensary_cost=275.19,
                            sale_lines=20, linked_lines=20, scripts=12))
    if not real["split_known"]:
        said.append(
            "A day whose lines DO carry the link is withheld too, which would "
            "empty the screen of every figure it exists to show.")
    if real["rx_gp_pct"] is None:
        said.append("A measured dispensary margin is not reported.")

    # ---- a percentage of nothing is nothing ---------------------------
    quiet = perf._derive(day(sale_lines=0, linked_lines=0))
    if quiet["gp_pct"] is not None:
        said.append(
            "A day that sold nothing is given a margin. It has none - and "
            "drawn on a chart a nought reads as a day that sold at cost.")

    # ---- two currencies are not one number ----------------------------
    total = perf._total([
        day(claims=38, claimed={"ZWG": 388856.98}),
        day(claims=39, claimed={"USD": 2419.71}),
    ])
    claimed = total["claimed"]
    if not isinstance(claimed, dict):
        said.append(
            "What was claimed is reported as a single number across "
            "currencies. 388,857 ZWG and 2,420 USD added together is 391,277 "
            "of nothing, beside a month that took 4,384 over the counter.")
    else:
        if set(claimed) != {"ZWG", "USD"}:
            said.append("Claims are no longer kept per currency: %r" % (claimed,))
        if claimed.get("ZWG") != 388856.98 or claimed.get("USD") != 2419.71:
            said.append("A currency's claimed total is wrong: %r" % (claimed,))

    # ---- a levy nobody recorded is not a levy of nought ---------------
    if total["levies_recorded"]:
        said.append(
            "A month in which `Claim.levy` was never written reports that "
            "levies were recorded, so the screen says patients paid nothing "
            "rather than that nobody wrote it down.")

    # ---- a month's margin is not the average of its days --------------
    #
    # One busy day at a thin margin (10,000 at 30%) and one quiet day at a
    # fat one (100 at 80%). The average of the two percentages is 55%; the
    # margin the money actually made is 30.5%. The first is what a
    # spreadsheet does by hand, and it is out by twenty-five points.
    weighted = perf._total([
        day(pos=10000.0, pos_cost=7000.0, sale_lines=10, linked_lines=0),
        day(dispensary=100.0, dispensary_cost=20.0, sale_lines=2, linked_lines=2),
    ])
    if weighted["gp_pct"] is None or abs(weighted["gp_pct"] - 30.5) > 0.2:
        said.append(
            "A period's margin is not recomputed from its totals: %s against "
            "the 30.5%% the money actually made. Averaging daily percentages "
            "gives the quietest day the same weight as the busiest."
            % weighted["gp_pct"])

    # ---- a target nobody set is not a target of nought ----------------
    spec = perf.TARGET_KEYS["rx_gp_pct"]
    unset = perf._grade(spec, 41.2, 0)
    if unset["status"] != "untargeted":
        said.append(
            "A measure with no target is graded against nought, which marks "
            "every day a pass. That is worse than saying nothing, because it "
            "is a tick somebody will believe.")
    missing = perf._grade(spec, None, 70.0)
    if missing["status"] != "unknown":
        said.append(
            "A measure that was never recorded is graded, so an absence is "
            "reported as a failure.")
    # And a ceiling is passed by being UNDER it, which is the opposite of
    # every other row and the easiest thing on a scorecard to get backwards.
    ceiling = perf.TARGET_KEYS["purchases_day"]
    if perf._grade(ceiling, 500.0, 2000.0)["status"] != "ok":
        said.append("Spending less than the purchases budget is marked a miss.")
    if perf._grade(ceiling, 3549.40, 2000.0)["status"] != "over":
        said.append("Spending over the purchases budget is marked a pass.")

    # ---- the comparison a day that did not trade cannot be in ---------
    source = read(PERF)
    where = source.find("def _revenue_centre")
    body = source[where:source.find("\ndef _findings", where)] if where >= 0 else ""
    if "def against(value, known=True, traded=True)" not in body:
        said.append(
            "The revenue centre compares every row with a normal day whether "
            "or not the row traded and whether or not its split is known. A "
            "Sunday nobody opened then reads as -100% beside the days that "
            "did, which is a column of red that means nothing.")

    # ---- the findings cannot be read off an unmeasured month ----------
    where = source.find("def _findings")
    body = source[where:source.find("\ndef _moved", where)] if where >= 0 else ""
    if 'm.get("split_known")' not in body:
        said.append(
            "The written findings compare this month with the one before it "
            "whatever that month was, so a month with no dispensary split "
            "produces 'the dispensary is up 2,400%'.")

    # ---- and the screen says the absences out loud --------------------
    page = read(PAGE)
    for sentence, why in (
        ("Not split", "a period whose split is unknown"),
        ("Not measured", "a figure that was never measured"),
        ("none set", "a target nobody has set"),
    ):
        if sentence not in page:
            said.append(
                "The screen no longer has words for %s, so it will draw "
                "something rather than say so. See "
                "`never-a-dash-for-missing-data`." % why)

    # ---- and the dispensers add up to the month ----------------------
    #
    # `_dispensers` reported 9,094.58 for an October whose dispensary took
    # 1,743.47. One join did both jobs: a prescription item supplied over two
    # visits has two dispensings, so its sale line was summed twice while the
    # script counts stayed right. The table looked entirely sensible.
    where = source.find("def _dispensers")
    body = source[where:source.find("\ndef _month_bounds", where)] if where >= 0 else ""
    if body:
        counting = body.find("counts = (")
        spending = body.find("sold = (")
        if counting < 0 or spending < 0:
            said.append(
                "`_dispensers` no longer works the counts and the money out "
                "separately. Counting events and summing charges in one join "
                "multiplies the money by however many visits a script took.")
        else:
            block = body[counting:spending]
            if "func.sum(" in block:
                said.append(
                    "`_dispensers` sums money inside the query that counts "
                    "dispensings, so a script supplied over two visits is "
                    "paid for twice.")
        if 'Sale.status != "void"' not in body:
            said.append(
                "`_dispensers` credits dispensers with voided sales, so a "
                "cancelled script still counts towards somebody's figures.")

    # A gap in a rate chart is a gap, never a drop to the floor.
    charts = read(CHARTS)
    where = charts.find("export function LineChart")
    body = charts[where:] if where >= 0 else ""
    if "if (v == null)" not in body:
        said.append(
            "`LineChart` no longer breaks its line where there is nothing to "
            "measure, so a day with no front-shop sale drags the margin line "
            "to nought and draws a collapse that did not happen.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  the dashboard draws only what it measured")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, checked in a fresh process.

    `dispensary_performance` is imported inside `faults`, so rewriting it in
    this process proves nothing - see `a-plant-needs-a-fresh-process`.
    """
    ok = True

    def planted(path: str, old: str, new: str, word: str, what: str,
                every: bool = False) -> bool:
        """`every` where the words appear on more than one row of a table:
        replacing one of two leaves the other, and the check still finds the
        sentence it was looking for."""
        body = read(path)
        if old not in body:
            print("%-46s COULD NOT PLANT" % what)
            return False
        io.open(path, "w", encoding="utf-8", newline="").write(
            body.replace(old, new) if every else body.replace(old, new, 1))
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=ROOT)
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-46s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The fault exactly as it shipped the first time: imported months
    # reported as all front shop.
    ok = planted(
        PERF,
        '    row["split_known"] = bool(row["linked_lines"]) or not row["sale_lines"]',
        '    row["split_known"] = True',
        "reads as 100% front shop",
        "an unmeasurable split reported anyway") and ok

    # And the figures that hang off it.
    ok = planted(
        PERF,
        '''    if not row["split_known"]:
        row["dispensary_share"] = None''',
        '''    if False:
        row["dispensary_share"] = None''',
        "could not be placed on either side",
        "the derived figures kept regardless") and ok

    # Two currencies collapsed into one number.
    ok = planted(
        PERF,
        '    out["claimed"] = claimed',
        '    out["claimed"] = round(sum(claimed.values()), 2)',
        "single number across",
        "claims summed across currencies") and ok

    # A levy nobody wrote down, reported as a levy of nought.
    ok = planted(
        PERF,
        '    out["levies_recorded"] = any(r["levies"] for r in rows)',
        '    out["levies_recorded"] = True',
        "patients paid nothing",
        "an unrecorded levy reported as nought") and ok

    # The month's margin averaged rather than weighted.
    ok = planted(
        PERF,
        '''    row["gp_pct"] = (round((turnover - cost) / turnover * 100, 2)
                     if turnover else None)''',
        '''    row["gp_pct"] = (round((row.get("gp_pct_sum") or 0), 2)
                     if False else (55.0 if turnover else None))''',
        "not recomputed from its totals",
        "a period's margin averaged") and ok

    # A target nobody set, graded as a pass.
    ok = planted(
        PERF,
        '''    if not target:''',
        '''    if False:''',
        "graded against nought",
        "an unset target graded as a pass") and ok

    # A ceiling read the same way round as everything else.
    ok = planted(
        PERF,
        '''        row["status"] = "over" if actual > target else "ok"''',
        '''        row["status"] = "ok" if actual > target else "over"''',
        "over the purchases budget is marked a pass",
        "the purchases ceiling read backwards") and ok

    # A day that did not trade, compared anyway.
    ok = planted(
        PERF,
        "    def against(value, known=True, traded=True):",
        "    def against(value, known=True, _traded=True):",
        "whether or not the row traded",
        "a day that did not trade compared") and ok

    # The findings read off a month that was never measured.
    ok = planted(
        PERF,
        # Anchored on the two-line form, which only `_findings` has:
        # `_revenue_centre` carries the same test on one line and comes
        # first, so a looser anchor plants the fault in the wrong function.
        'if m.get("split_known")\n                   and m["per_day"]',
        'if (True)\n                   and m["per_day"]',
        "produces 'the dispensary is up",
        "findings read off an unmeasured month") and ok

    # The join that paid a dispenser twice for one line.
    ok = planted(
        PERF,
        "                 func.count(func.distinct(day)))",
        "                 func.count(func.distinct(day)),\n"
        "                 func.sum(Dispensing.quantity))",
        "sums money inside the query that counts",
        "a dispenser's money counted per visit") and ok

    # And a voided sale still credited to whoever dispensed it.
    ok = planted(
        PERF,
        '        .filter(Sale.status != "void")\n    )\n    if branch_id:\n'
        '        sold = sold.filter',
        '        .filter(Sale.id == Sale.id)\n    )\n    if branch_id:\n'
        '        sold = sold.filter',
        "credits dispensers with voided sales",
        "a voided sale credited to a dispenser") and ok

    # The line that fills its own gaps.
    ok = planted(
        CHARTS,
        "            if (v == null) { if (run.length) runs.push(run); run = []; return; }",
        "            if (false) { return; }",
        "no longer breaks its line",
        "a rate chart's gap drawn as nought") and ok

    # And the words themselves.
    ok = planted(
        PAGE,
        '<span className="muted">Not split</span>',
        '<span className="muted">0.00</span>',
        "no longer has words for a period whose split is unknown",
        "an absence drawn as a figure", every=True) and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
