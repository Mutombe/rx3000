# -*- coding: utf-8 -*-
"""Labels wait when the money falls through, and are never simply cancelled.

"if the claim fails/refused, why do you print labels... we dont want to waste
paper" - and, in the same breath, "please dont take this as an excuse to make
labels not work when the dispensary is successful."

Those are two requirements and only one of them is about paper. The dangerous
reading is the cheap one: skip the print on a refusal and move on. That saves
the roll and hands somebody a box with no sticker on it, which is worse than
any amount of wasted paper and is illegal besides.

So the rule this guard holds is a THREE-part one:

  1. a dispensing whose claim fell through does not print by itself
  2. it is HELD, and the screen says so with the press that prints it
  3. a dispensing that went through prints exactly as it always did -
     including a deferred or submitted claim, where the funder is holding
     the claim for a human but the money is still coming and the bag still
     goes out

Part 3 is the one worth a guard of its own. `claimFellThrough` naming any
status beyond rejected, reversed and an unpaid partial would quietly stop the
labels for claims that are perfectly alive.

    python -E qa/a-refused-claim-does-not-spend-the-roll.py
    python -E qa/a-refused-claim-does-not-spend-the-roll.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
DISPENSE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A refused claim does not spend the roll, and does not lose the labels")
    text = DISPENSE.read_text(encoding="utf-8", errors="replace")

    # ---- 1. the predicate exists and is narrow -------------------------
    got = re.search(r"function claimFellThrough\([^)]*\)[^{]*\{(.*?)\n\}",
                    text, re.S)
    if not got:
        report(False, "claimFellThrough has gone; nothing decides this")
        return
    body = got.group(1)
    report('"rejected"' in body and '"reversed"' in body,
           "a rejected or reversed claim counts as fallen through")
    report('"partial"' in body and "amount_approved" in body,
           "a partial that paid nothing counts as fallen through")
    # THE ONES THAT MUST NOT BE IN IT.
    alive = [s for s in ("deferred", "submitted", "approved")
             if f'"{s}"' in body]
    report(not alive,
           "a claim the funder is still working on does NOT stop the labels"
           + (f" - but {', '.join(alive)} is named in it" if alive else ""))

    # ---- 2. the print is actually conditional --------------------------
    report(re.search(r"if\s*\(\s*prints\.label\s*&&\s*!fellThrough\s*\)", text)
           is not None,
           "the label print is held when the claim fell through")

    # ---- 3. and the held labels are offered, not dropped ---------------
    report("setHeldLabelRx" in text,
           "which script's labels are waiting is remembered")
    report(re.search(r"heldLabelRx === doneRxId", text) is not None,
           "the screen offers the held labels on the script they belong to")
    offer = re.search(r"heldLabelRx === doneRxId.*?</button>", text, re.S)
    report(offer is not None and "printRxLabels" in offer.group(0),
           "and pressing that offer actually prints them")

    # ---- 4. nothing else quietly became conditional --------------------
    # The receipt, the barcode and the claim copy are a different question and
    # were not asked about. A sweep that caught them too would be a change
    # nobody requested, made invisibly.
    for other in ("prints.receipt", "prints.barcode", "prints.delivery"):
        line = re.search(rf"if\s*\(\s*{re.escape(other)}[^)]*\)", text)
        report(line is not None and "fellThrough" not in line.group(0),
               f"{other} is untouched by this rule")


PLANTS = [
    (DISPENSE,
     "if (prints.label && !fellThrough) await printRxLabels(rx.id);",
     "if (prints.label) await printRxLabels(rx.id);",
     "the labels print on a refusal again"),
    (DISPENSE,
     "if (prints.label && !fellThrough) await printRxLabels(rx.id);",
     "if (prints.label && false) await printRxLabels(rx.id);",
     "the labels are cancelled rather than held"),
    (DISPENSE,
     '  if (claim.status === "rejected" || claim.status === "reversed") return true;',
     '  if (claim.status === "rejected" || claim.status === "deferred") return true;',
     "a claim the funder is still holding stops the labels"),
    (DISPENSE,
     "                      <button type=\"button\" className=\"linkish is-watch\"",
     "                      <button type=\"button\" className=\"linkish is-gone\"",
     "(control) a cosmetic change must NOT fail this guard"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        control = says.startswith("(control)")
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
        want = not control
        ok = caught is want
        print(f"  {'ok   ' if ok else 'WRONG'}  "
              f"{'bites' if caught else 'passes'}: {says}")
        if not ok:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard answers correctly")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
