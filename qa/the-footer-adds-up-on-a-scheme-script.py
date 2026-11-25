# -*- coding: utf-8 -*-
"""The strip under the script totals the rows above it, scheme or no scheme.

"[Gross, Margin, Cost] seem to be only correct when the patient has no medical
aid, the moment we put medical aid the numbers start to be wrong."

MEASURED, on First Mutual Health, three real lines:

    rows on the console   3,468.00
    footer Gross          5,202.00
    Margin                2,928.00 against the 1,194.00 the rows imply

Neither figure was wrong arithmetic. The console's Amount cell renders the
shelf price times the quantity and knows nothing about a scheme; the footer's
Gross is what the script will be BILLED at, which on a scheme is the medicine
plus the professional fee. The 1,734.00 that explains the gap was on no
screen, and the only safe reading of a total that disagrees with its own rows
is that the total is broken.

So this guard holds three things:

  1. the fee is returned, and is on the strip, so the two can be reconciled
  2. Gross is what the two payers hand over - `claimable + patient_portion` -
     and not `priced.gross`, which omits an MMAP excess the patient really
     pays and includes a scheme discount nobody pays
  3. `patient_pays` is the patient's own money, not "everything the scheme
     did not take"

2 and 3 are worth nought on today's data - no product carries a reference
price and every scheme's discount is zero, so both formulas agree to the cent
on all 79 schemes. They are guarded because the day somebody loads an MMAP
price the old sum understates the script by the whole shortfall and nothing on
any screen says so.

    python -E qa/the-footer-adds-up-on-a-scheme-script.py
    python -E qa/the-footer-adds-up-on-a-scheme-script.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"
STRIP = ROOT / "frontend" / "src" / "components" / "ScriptTotals.tsx"
SHEET = ROOT / "frontend" / "src" / "styles.css"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("The footer adds up against the rows above it")
    back = ROUTER.read_text(encoding="utf-8", errors="replace")
    front = STRIP.read_text(encoding="utf-8", errors="replace")

    got = re.search(r'@router\.post\("/script-totals"\)(.*?)\n@router',
                    back, re.S)
    if not got:
        report(False, "script_totals has moved; this guard cannot see it")
        return
    body = got.group(1)

    # ---- 1. the fee is carried and shown -------------------------------
    report('"fee": 0.0' in body, "the totals carry a fee")
    report('totals["fee"] += priced.dispensing_fee' in body,
           "and it is the sum of the lines' own dispensing fees")
    report("t.fee" in front, "the strip reads it")
    # SPECIFIC TO THE FOOTER CELL, not merely "the string appears somewhere".
    # The first version of this looked for `t.fee > 0.005` anywhere in the
    # file and so was satisfied by the bar variant's copy of the same test:
    # hiding the footer's fee left the guard green, which a plant caught and
    # reading would not have.
    # ANCHORED ON THE LABEL, AND THE CLASS IS BACK - it was dropped from here
    # on a wrong reading that cost a week.
    #
    # The first version of this check watched for `st-foot-cell st-foot-fee`.
    # `st-foot-fee` had no rule anywhere, qa/dead-classes.py reported it as a
    # class that styles nothing, and so the class was removed from the
    # component and this check re-anchored on the word "Fee" instead - on the
    # reasoning that watching what a person reads should not depend on a class
    # existing.
    #
    # The class was not decoration. In the dispensary console the strip is a
    # grid of the table's own columns and `st-foot-fee` is what PLACES the
    # cell; without it the grid auto-placed the fee onto a second row and the
    # whole strip became a list down the page. dead-classes was right that
    # nothing styled it, and the fix was to style it, not to delete it.
    #
    # So the label is still what is watched for - it is what a person reads -
    # and the name is watched for beside it. That the name has a column is
    # qa/a-cell-on-the-totals-strip-has-a-column-of-its-own.py, which reads
    # every cell out of the component so the next one cannot repeat it.
    cell = re.search(r"\{\s*t\s*&&\s*t\.fee\s*>\s*0\.005\s*&&\s*\("
                     r"\s*<span className=\"st-foot-cell st-foot-fee\">"
                     r"\s*<span>Fee</span>",
                     front)
    report(cell is not None,
           "the FOOTER cell is the one shown where there is a fee, not a "
           "row of zeroes")
    report(re.search(r"\{t && t\.fee > 0\.005 && \(\s*<div><span>Fee</span>",
                     front) is not None,
           "and the bar variant shows it on the same condition")

    # ---- 2. Gross is what the two payers pay ---------------------------
    report("priced.claimable + priced.patient_portion" in body,
           "Gross is claimable + the patient's portion")
    report('totals["gross"] += billed' in body,
           "and the total is built from that, not from priced.gross")
    # The old sum must be gone from the total, or both exist and one wins.
    report('totals["gross"] += priced.gross' not in body,
           "the old scheme-side gross is no longer totalled")

    # ---- 3. the patient's money is the patient's -----------------------
    report('totals["gross"] - totals["claim"]' not in body,
           "'patient pays' is not gross minus the claim, which is also the "
           "scheme's discount")
    report('row["levy"] for row in lines' in body,
           "it is the sum of each line's own patient share")

    # ---- 4. VAT follows the billed figure ------------------------------
    report(re.search(r"vat = round\(billed - billed /", body) is not None,
           "VAT is taken on what is billed")

    # ---- 5. and the per-line margin agrees with the line ---------------
    report(re.search(r"100 \* \(billed - cost\) / billed", body) is not None,
           "a line's margin is against what that line is billed at")

    # ---- 6. the strip is one row, and the figures are what keeps it ----
    #
    # READ OFF THE STYLESHEET, NOT OFF A RENDERED PAGE, and that is the limit
    # of what it proves: the rules are declared. It cannot see a parent that
    # constrains the strip, or a figure so wide that nothing could fit.
    #
    # Asked for after it wrapped in front of somebody: "PLEASE MAKE SURE THAT
    # EVEN IF IT WERE TRUE ALL THINGS SHOULD BE DISPLAYED IN ONE ROW, THEY CAN
    # FIT". With a below-cost warning on the left and four figures on the
    # right, a tight window put each nowrap cell on a line of its own, and a
    # sticky total read as a list down the page rather than as a total.
    sheet = SHEET.read_text(encoding="utf-8", errors="replace")

    def rule(selector: str) -> str:
        """The declarations of the BASE rule for a class, by exact selector.

        Anchored to the start of a line, which is the whole point: every one
        of these classes is also written inside a longer, more specific
        selector - `.disp-dense .disp-grid .st-foot > .st-foot-cell` - and an
        unanchored search finds that one first. The first version of this did,
        and reported the console's grid rules as though they were these.
        """
        found = re.search(r"^" + re.escape(selector) + r"\s*\{([^}]*)\}",
                          sheet, re.M)
        return found.group(1) if found else ""

    strip_rule = rule(".st-foot ")
    report("flex-wrap: nowrap" in strip_rule,
           "the strip does not wrap, so the figures stay on one row")
    report("flex-wrap: wrap" not in strip_rule,
           "and the wrap it used to carry is gone, not merely overridden")
    report("flex: 0 0 auto" in rule(".st-foot-cell "),
           "a figure never shrinks - half a number is worse than no number")
    warn_rule = rule(".st-foot-warn ")
    report("min-width: 0" in warn_rule and "text-overflow: ellipsis" in warn_rule,
           "the warning is what gives way, clipped rather than wrapping")
    report("title={data.warning}" in front,
           "and its whole sentence is still readable, on hover")

    # ---- 7. below cost NAMES the medicine ------------------------------
    #
    # "This script sells at 471.37 below cost" is a fact nobody can act on: a
    # dispenser has four lines in front of them and no way to tell which is the
    # problem, or whether to believe the arithmetic at all. The question it
    # actually raises is nearly always about the catalogue - a cost entered per
    # pack against a price entered per unit, or a cost that moved after the
    # price was set - and named, that is answerable at a glance and fixable in
    # Products.
    report("_below_cost(lines, profit)" in body,
           "the warning is worked out per line, not from the total alone")
    found = re.search(r"def _below_cost\(.*?\n\n\n", back, re.S)
    named = found.group(0) if found else ""
    report('row["description"]' in named,
           "and it names the medicine responsible")
    report("below cost." in named and "across the script." in named,
           "one offender is named alone; several are named with the rest "
           "counted")
    report("This script sells at" in named,
           "and the unnamed sentence is kept for the script that comes out "
           "below cost while every line of it is above - which a scheme "
           "discount does, and where naming a medicine would be wrong")


PLANTS = [
    (ROUTER,
     'totals["gross"] += billed',
     'totals["gross"] += priced.gross',
     "Gross goes back to the figure that drops the MMAP excess"),
    (ROUTER,
     '    totals["patient_pays"] = round(sum(row["levy"] for row in lines), 2)',
     '    totals["patient_pays"] = round(totals["gross"] - totals["claim"], 2)',
     "the patient is billed for the scheme's own discount again"),
    (ROUTER,
     '        totals["fee"] += priced.dispensing_fee',
     '        totals["fee"] += 0.0',
     "the fee stops being totalled, so the strip cannot be reconciled"),
    (STRIP,
     '        {t && t.fee > 0.005 && (\n          <span className="st-foot-cell st-foot-fee">\n            <span>Fee</span>',
     '        {t && false && (\n          <span className="st-foot-cell st-foot-fee">\n            <span>Fee</span>',
     "the fee is hidden again and the footer stops explaining itself"),
    (SHEET,
     "  display: flex; flex-wrap: nowrap; align-items: stretch; "
     "justify-content: flex-end;",
     "  display: flex; flex-wrap: wrap; align-items: stretch; "
     "justify-content: flex-end;",
     "the strip wraps again and a total reads as a list down the page"),
    (SHEET,
     "  /* `0 0 auto`: a figure is never squeezed and never truncated. */\n"
     "  flex: 0 0 auto;",
     "  /* `0 0 auto`: a figure is never squeezed and never truncated. */\n"
     "  flex: 1 1 auto;",
     "a figure is allowed to shrink, so a total can be shown half"),
    (ROUTER,
     '        "warning": _below_cost(lines, profit),',
     '        "warning": ("" if profit >= 0 else\n'
     '                    f"This script sells at {abs(profit):.2f} below cost."),',
     "the warning stops naming the medicine, so nobody can find it"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the source has moved, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
