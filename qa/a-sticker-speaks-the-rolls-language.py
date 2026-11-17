"""A sticker is never sent in a language the roll does not speak.

WHAT THIS IS GUARDING, AND WHAT IT COST.

The dispensing label asks `resolvedLabelMode` before it sends anything, and
sends ZPL to a Zebra, a picture to a page printer, ESC/POS only where ESC/POS
is what the roll wants. `printLines` asked nothing: it rendered ESC/POS and
sent it RAW, always. Every sticker that was not the dispensing label - the
price quote, the delivery label, the barcode - went down that path.

On a roll driven as ZPL, ESC/POS is not a language the printer has. It takes
the job, prints nothing and says nothing; `shellPrinter.printerFor` already has
a paragraph about exactly this for receipts. Worse, an unterminated escape
sequence can leave the printer waiting for the rest of a command that is never
coming, and every job behind it queues behind the stuck one. So printing one
price quote stopped the DISPENSING label printing, and stopped the test label
in the printer settings printing, and nothing on any screen was wrong: the
spooler had accepted all of it. A pharmacy saw a success message and no paper,
and it is not a fault anybody can reason their way to from the symptom.

It shipped. This is the check that would have caught it.

WHY THESE ASSERTIONS AND NOT A PRINTER.

There is no printer in CI and the fault is not in the bytes, it is in the
DECISION about which bytes to make. So this reads the decision: that every
sticker kind is on the list that consults the roll, that `printLines` consults
it, that a receipt is deliberately NOT on that list (a receipt printer speaks
ESC/POS and there is no ambiguity), and that a drawer kick is never sent as a
picture - the pulse is ESC/POS bytes riding on the end of an ESC/POS stream
and a picture has nowhere to put it.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHELL = ROOT / "frontend" / "src" / "shellPrinter.ts"
RASTER = ROOT / "frontend" / "src" / "linesRaster.ts"

# Every kind that comes off the label roll as a sticker. A receipt is not one.
STICKERS = ("label", "price", "delivery", "barcode")


def _source(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def faults() -> list[str]:
    bad: list[str] = []

    if not SHELL.exists():
        return [f"{SHELL} is missing, so nothing can be checked."]
    shell = _source(SHELL)

    # 1. The list of sticker kinds exists and holds all four.
    found = re.search(r"const STICKER_KINDS:\s*DocKind\[\]\s*=\s*\[([^\]]*)\]", shell)
    if not found:
        bad.append(
            "shellPrinter has no STICKER_KINDS list, so printLines cannot know "
            "which kinds come off the label roll. Every sticker will be sent "
            "as ESC/POS, which a ZPL roll silently bins."
        )
    else:
        named = set(re.findall(r'"([a-z]+)"', found.group(1)))
        for kind in STICKERS:
            if kind not in named:
                bad.append(
                    f'The "{kind}" sticker is not in STICKER_KINDS, so it is '
                    f"sent as ESC/POS whatever the roll speaks. On a Zebra "
                    f"nothing comes out and nothing says so."
                )
        if "receipt" in named:
            bad.append(
                'STICKER_KINDS names "receipt". A receipt printer speaks '
                "ESC/POS and there is no ambiguity about it; drawing a receipt "
                "as a picture would also strip the drawer pulse off the end."
            )

    # 2. printLines actually consults the mode before it renders ESC/POS.
    head = shell.find("export async function printLines(")
    if head < 0:
        bad.append("shellPrinter.printLines is gone; this guard needs rewriting.")
    else:
        body = shell[head:head + 4000]
        before = body.find("const width = textWidth();")
        decision = body[:before] if before > 0 else body
        if "resolvedLabelMode" not in decision:
            bad.append(
                "printLines renders ESC/POS without asking resolvedLabelMode. "
                "That is the fault itself: the dispensing label asks and every "
                "other sticker did not."
            )
        if "STICKER_KINDS" not in decision:
            bad.append(
                "printLines does not check STICKER_KINDS before choosing a "
                "language, so the list has no effect."
            )
        if "openDrawer" not in decision:
            bad.append(
                "printLines can send a drawer kick down the picture path. The "
                "pulse is ESC/POS bytes on the end of an ESC/POS stream; as a "
                "picture the drawer never opens and the cashier is left "
                "holding the customer's cash."
            )

    # 3. The renderer exists, and lays the text out on a character grid.
    if not RASTER.exists():
        bad.append(
            "linesRaster.ts is missing, so there is nothing to draw a sticker "
            "with and printLines has only the ESC/POS route."
        )
    else:
        art = _source(RASTER)
        if "monospace" not in art:
            bad.append(
                "linesRaster does not draw in a monospace face. Every builder "
                "pads its columns with padEnd and padStart because it was "
                "written for a character printer; in a proportional face a "
                "priced quote's figures leave their columns."
            )
        if "columns" not in art:
            bad.append(
                "linesRaster does not take a column count, so the type size is "
                "guessed rather than fitted to the padding the builders did."
            )

    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok: every sticker kind follows the roll's own language")
        return 0
    print(f"{len(bad)} fault(s):")
    for one in bad:
        print(f"  - {one}")
    return 1


def plant() -> int:
    """Take the mode check out of printLines and confirm this notices.

    Re-checked in a SUBPROCESS: this one has already read the file, and a
    guard that re-reads its own stale copy passes whatever is on disk. See
    the `a-plant-needs-a-fresh-process` note.
    """
    original = SHELL.read_bytes()
    planted = 0
    try:
        text = original.decode("utf-8")
        broken = text.replace("    const mode = resolvedLabelMode(printer);",
                              "    const mode = \"raw\" as const;", 1)
        if broken == text:
            print("plant: could not find the mode check to remove")
            return 1
        SHELL.write_bytes(broken.encode("utf-8"))
        planted = 1
        again = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                               capture_output=True, text=True)
        if again.returncode == 0:
            print("PLANT NOT CAUGHT: printLines no longer asks the roll what it "
                  "speaks, and the guard passed.")
            return 1
        print("plant caught:")
        for line in again.stdout.strip().splitlines():
            print(f"  {line}")
        return 0
    finally:
        if planted:
            SHELL.write_bytes(original)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
