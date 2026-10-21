"""What gets printed follows the money, and a scrollbar has to earn itself.

Three things were reported from the counter about the Pay & dispense modal,
and all three are the same complaint: the dialog said things that were not so.

  1. The claim copy was ticked for anybody holding a card, because it read
     `split.covered` - which is true of a membership number on file, not of a
     claim being raised today. A member paying cash was promised a printed
     copy of a claim nobody was sending. It reads `claiming` now, and the
     tile's sticky override is dropped when the payment answer moves, so going
     Medical aid -> Cash -> Medical aid lands back on ticked.

  2. The payment row sat inside a sunk panel: a border and three sides of
     padding drawn around one row of buttons.

  3. Every form panel in the dialog carried `overflow-y: auto`, so the dialog
     could show several scrollbars at once - including one on that row of
     buttons, which cannot be made shorter by scrolling it. The column scrolls
     now and nothing inside it does, which means the scheme's panel shows a
     scrollbar when more than one medicine is lined up and none when one is.

Run:  python qa/the-pay-and-dispense-modal-is-clean.py [--plant]
"""
from __future__ import annotations

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCREEN = os.path.join(ROOT, "frontend", "src", "pages", "Dispense.tsx")
STYLES = os.path.join(ROOT, "frontend", "src", "styles.css")


def read(path: str) -> str:
    return io.open(path, encoding="utf-8").read()


def rule(css: str, selector: str) -> str:
    """The declarations of one top-level rule, by its exact selector line."""
    found = re.search(
        r"^" + re.escape(selector) + r"\s*\{([^}]*)\}", css, re.M)
    return found.group(1) if found else ""


def faults() -> list[str]:
    said: list[str] = []
    screen = read(SCREEN)
    css = read(STYLES)

    # ---- 1. the claim copy follows the claim -----------------------------
    claim_line = re.search(
        r'if \(kind === "claim"\) return ([^;]+);', screen)
    if not claim_line:
        said.append("printDefault no longer decides the claim copy at all, so "
                    "nothing here knows what the tile starts as.")
    else:
        decides = claim_line.group(1).strip()
        if decides != "claiming":
            said.append(
                "The claim tile starts from `%s` rather than `claiming`. "
                "`split.covered` is true for every patient with a membership "
                "number, so a member paying cash is promised a copy of a "
                "claim that is not being raised." % decides)

    drops = re.search(
        r"setPrintPick\(\(picked\) => \{\s*"
        r'if \(!\("claim" in picked\)\) return picked;\s*'
        r"const \{ claim: _dropped, \.\.\.rest \} = picked;\s*"
        r"return rest;\s*\}\);\s*\}, \[([^\]]*)\]\);", screen)
    if not drops:
        said.append("Nothing drops the claim tile's override, so a tile "
                    "pressed once stays pressed after the payment answer "
                    "changes and the default underneath it is never read "
                    "again.")
    elif drops.group(1).strip() != "agreedPay":
        said.append(
            "The claim override is dropped on [%s] rather than on the payment "
            "answer, which is the only thing that decides whether there is a "
            "claim to copy." % drops.group(1).strip())

    # ---- 2. the row is the control, not a panel holding one --------------
    row = re.search(r'<div className="([^"]*fin-agreed-seg[^"]*)"', screen)
    if not row:
        said.append("The payment row has lost its `fin-agreed-seg` class, so "
                    "none of the layout rules below reach it.")
    else:
        classes = row.group(1).split()
        if "seg" not in classes:
            said.append("The payment row is no longer a `seg`, so it is not "
                        "the same segmented control as the claim row above.")
        if "fin-agreed" not in classes:
            said.append("The payment row has lost `fin-agreed`, which is what "
                        "puts air between it and the panel that follows it.")
        if "fin-panel" in classes or "is-form" in classes:
            said.append("The payment row is a `fin-panel is-form` again: a "
                        "border and three sides of padding drawn around one "
                        "row of buttons.")

    before_row = screen[: row.start() if row else 0]
    holder = re.search(r'<div className="fin-panel is-form fin-agreed"', before_row)
    if holder:
        said.append("The sunk panel around the payment row is back.")

    # ---- 3. one scrollbar, at the column, only when it is needed --------
    column = rule(css, ".disp-finish > .fin-grid > *")
    if "overflow-y: auto" not in column:
        said.append("The dialog's grid columns do not scroll, so work that "
                    "exceeds a 42rem dialog has nowhere to go and is simply "
                    "cut off at the bottom.")
    if "min-height: 0" not in column:
        said.append("A scrolling column without `min-height: 0` cannot be "
                    "shorter than its content, so it overflows the dialog "
                    "instead of scrolling inside it.")

    panel = rule(css, ".disp-finish .fin-panel.is-form")
    if "overflow-y: auto" in panel or "overflow: auto" in panel:
        said.append("Form panels scroll inside themselves again, so the "
                    "dialog can show a scrollbar per panel - and the payment "
                    "row grows one it can do nothing with.")
    if "flex: 0 0 auto" not in panel:
        said.append("Form panels may shrink below their content (%s), which "
                    "is how a panel with one medicine in it ends up scrolling."
                    % (panel.strip() or "no declarations"))

    seg = rule(css, ".disp-finish .fin-agreed-seg")
    if "flex: 0 0 auto" not in seg:
        said.append("The payment row may be squeezed by whatever else is in "
                    "the column; its height is already the right one.")

    # The row is a flex child of a column, so full width is the default - but
    # only while nothing hands it a width of its own.
    own_width = re.search(
        r"^\.fin-agreed-seg\s*\{([^}]*)\}", css, re.M)
    if own_width and re.search(r"\b(width|max-width)\s*:", own_width.group(1)):
        said.append("The payment row is given a width of its own, so it no "
                    "longer fills the room the panel around it used to take.")

    return said


def report(said: list[str]) -> int:
    if said:
        print("the pay & dispense modal says something that is not so:\n")
        for one in said:
            print(" -", one)
        return 1
    print("the claim copy follows the claim, the payment row is the control")
    print("itself, and one column scrolls where three panels used to")
    return 0


def plant() -> int:
    """Put each fault back, one at a time, and insist it is seen."""
    screen, css = read(SCREEN), read(STYLES)
    cases = [
        (SCREEN, screen,
         'if (kind === "claim") return claiming;',
         'if (kind === "claim") return !!split?.covered || payHow === "aid";',
         "split.covered"),
        (SCREEN, screen,
         "  }, [agreedPay]);",
         "  }, []);",
         "the override is never dropped"),
        (STYLES, css,
         "  flex: 0 0 auto; min-height: 0; max-height: none; overflow: visible;",
         "  flex: 0 1 auto; min-height: 0; max-height: none; overflow-y: auto;",
         "a scrollbar per panel"),
    ]
    ok = True
    for path, whole, good, bad, name in cases:
        if good not in whole:
            print("CANNOT PLANT %s: the line it replaces is not there" % name)
            ok = False
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            whole.replace(good, bad, 1))
        try:
            caught = faults()
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(whole)
        print("%-28s %s" % (name, "seen" if caught else "MISSED"))
        if caught:
            print("    ", caught[0])
        ok = ok and bool(caught)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
