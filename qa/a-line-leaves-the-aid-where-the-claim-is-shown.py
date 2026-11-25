# -*- coding: utf-8 -*-
"""The tick that takes a line off the aid sits on the claim list itself.

WHERE IT WAS, AND WHY THAT WAS NOT FINDING IT

Part-on-the-aid shipped with the ticks behind a disclosure: the bill's "On the
aid" figure read "All 2", and the list of lines with their checkboxes appeared
only once somebody clicked that figure. Reported from the counter twice -

    "i'm not seeing the ticing boxes for non-medical aid products in the
     'Pay & Dispense' modal"
    "i thought you'd put them to the left of each of the Nappi code field"

- and the second message is the design. The modal ALREADY draws every line of
the script, each with the code the scheme will be billed on, under "What
<scheme> will be billed". That list is where somebody deciding a line should
not go to the scheme is already looking. A separate disclosure elsewhere on
the dialog is a tap, and a guess that there is anything behind it.

THE RULES THIS HOLDS

  1. the tick is on the claim list, BEFORE the code field - "to the left of
     each of the Nappi code field"
  2. every line starts ticked: `checked={!i.no_claim}`, and `no_claim` is
     false until somebody says otherwise. A dispenser should never have to
     tick four boxes to do the ordinary thing
  3. it moves the line, through `setLineOnAid`
  4. the row has a COLUMN for it. The list is a grid of fixed tracks, and a
     cell added without one takes the next cell's track and pushes the last
     onto an implicit column - the same fault that broke the totals strip
  5. an unticked line says where it goes instead, rather than only dimming
  6. a missing code on an unticked line is not counted against the claim,
     because that line is not in the claim

    python -E qa/a-line-leaves-the-aid-where-the-claim-is-shown.py
    python -E qa/a-line-leaves-the-aid-where-the-claim-is-shown.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
SHEET = ROOT / "frontend" / "src" / "styles.css"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A line leaves the aid where the claim is shown")
    page = PAGE.read_text(encoding="utf-8", errors="replace")
    sheet = SHEET.read_text(encoding="utf-8", errors="replace")

    # The claim list: from `fin-code-list` to the close of its map.
    start = page.find('className="fin-code-list"')
    end = page.find("</ul>", start)
    block = page[start:end] if start > 0 else ""
    report(bool(block), "the claim list can be read out of the modal")

    # ---- 1. the tick is there, and it is before the code field ---------
    pick = block.find("fin-code-pick")
    field = block.find("<SchemeCodeField")
    report(pick > 0, "each line carries a tick on the claim list itself, not "
                     "behind a disclosure somewhere else on the dialog")
    report(0 < pick < field,
           "and it is to the LEFT of the code field, which is where it was "
           "asked for and where the eye starts on the row")

    # ---- 2. everything starts ticked -----------------------------------
    report("checked={!i.no_claim}" in block,
           "every line starts ticked - the ordinary script is all on the aid, "
           "and nobody should tick four boxes to get it")

    # ---- 3. it moves the line ------------------------------------------
    report(re.search(r"setLineOnAid\(at, e\.target\.checked\)", block)
           is not None,
           "and unticking takes that line off the aid")
    report("aria-label=" in block[pick:field],
           "the tick says which medicine it is for, since on its own a "
           "checkbox in a column of checkboxes names nothing")

    # ---- 4. the row has a column for it --------------------------------
    row = re.search(r"\.fin-code-list li \{([^}]*)\}", sheet)
    cols = re.search(r"grid-template-columns:([^;]*);", row.group(1)) \
        if row else None
    # `minmax(0, 1fr)` is one track with a space inside it, so the space has
    # to come out of the brackets before the tracks can be counted.
    flat = re.sub(r"\(([^)]*)\)",
                  lambda m: "(" + m.group(1).replace(" ", "") + ")",
                  cols.group(1)) if cols else ""
    tracks = flat.split()
    report(len(tracks) == 4,
           f"the row is laid out in four columns, one of them the tick's "
           f"({len(tracks)} found: {' '.join(tracks) or 'none'})")

    # ---- 5. an unticked line says where it goes ------------------------
    report("at the till" in block,
           "an unticked line says it is paid at the till, rather than only "
           "going grey on a list headed what the scheme will be billed")

    # ---- 6. and its missing code is not held against the claim ---------
    short = re.search(r"const short = items\.filter\(\s*\(i\) =>([^;]*);", page)
    report(short is not None and "!i.no_claim" in short.group(1),
           "a line taken off the aid is not counted in \"lines it cannot "
           "identify\" - the scheme never sees that line")


PLANTS = [
    (PAGE,
     "checked={!i.no_claim}",
     "checked={!!i.no_claim}",
     "every line starts UNticked, so the ordinary all-on-the-aid script "
     "needs four taps and a script dispensed without them claims nothing"),
    (PAGE,
     '<label className="fin-code-pick">',
     '<label className="fin-split-pick">',
     "the tick wears the OTHER list's class - a believable slip, since both "
     "lists tick lines - and so has no column on this grid"),
    (SHEET,
     "grid-template-columns: auto 7.5rem minmax(0, 1fr) auto;",
     "grid-template-columns: 7.5rem minmax(0, 1fr) auto;",
     "the tick has no column, so it takes the code field's and the quantity "
     "is pushed onto one of its own"),
    (PAGE,
     "(i) => !i.no_claim\n                                               && unclaimable(schemeCodes[i.product.id])",
     "(i) => unclaimable(schemeCodes[i.product.id])",
     "a line taken off the aid is still counted as one the scheme cannot "
     "identify, warning about a claim it is not in"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the anchor appears "
                  f"{text.count(anchor)} times, cannot plant")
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
