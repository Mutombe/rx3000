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
    # Anchored on the Fee LABEL rather than a modifier class. The first
    # version watched for `st-foot-cell st-foot-fee`, and `st-foot-fee` had
    # no rule anywhere - a class that styles nothing, which qa/dead-classes.py
    # then reported. Dropping it would have failed this guard; watching the
    # thing a person actually reads does not depend on it existing.
    cell = re.search(r"\{\s*t\s*&&\s*t\.fee\s*>\s*0\.005\s*&&\s*\("
                     r"\s*<span className=\"st-foot-cell\">"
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
     '        {t && t.fee > 0.005 && (\n          <span className="st-foot-cell">\n            <span>Fee</span>',
     '        {t && false && (\n          <span className="st-foot-cell">\n            <span>Fee</span>',
     "the fee is hidden again and the footer stops explaining itself"),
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
