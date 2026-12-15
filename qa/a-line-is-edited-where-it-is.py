"""A script's line carries its own edit, its own bin, and its own figures.

WHY THIS GUARD EXISTS

The alter dialog had four fields - quantity, days, directions, and a button
to the price dialog - laid out under the list of lines, belonging to whichever
line happened to be selected. On a script with one line that reads fine. On a
script with four it reads as a guess: the fields are nowhere near the row they
are about, the row itself says nothing it can be edited at all, and the only
thing connecting them is a highlight.

So the row carries the two things that can be done to it, and the figures
those things change:

    METFORMIN 850mg              x1  $4.50 each  30d    [edit] [bin]

and the pencil opens one dialog holding everything about that one medicine.

THE THREE THINGS THAT MUST STAY TRUE

1.  THE ROW'S BUTTONS ARE NOT INSIDE THE ROW'S BUTTON. The row is a radio -
    it chooses which line is being corrected - and a button nested inside a
    button is not something a browser will give you: the row swallows both
    presses and neither act ever fires. They are siblings.

2.  REMOVAL IS TOLD WHICH LINE. The bin selects the line and asks in the same
    press, and React has not applied the selection by the time the handler
    runs - so reading the selection back would take off whichever line was
    chosen BEFORE. It is passed, never inferred. This is the shape of fault
    that deletes the wrong medicine off a real script.

3.  THE EDITOR IS ABOUT THE MEDICINE THE LINE WILL HOLD. Where a swap has
    been chosen that is the incoming medicine, not the one on its way off:
    "they should always edit the selected/current medicine". Pricing the
    outgoing one is a fault this product has already shipped once.

AND THE PRICE HERE IS A FIELD. `SetThePrice` is the right screen for DECIDING
a price - cost, margin, what the catalogue asks, whether the figure is below
what the medicine cost to buy. This is a CORRECTION: the figure that is on the
line is in a box and somebody types what it should say. A reason appears only
once the figure actually moves, because only the price costs an authorisation.

    python -E qa/a-line-is-edited-where-it-is.py
    python -E qa/a-line-is-edited-where-it-is.py --plant
"""
import io
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALTER = ROOT / "frontend" / "src" / "components" / "AlterScript.tsx"
EDIT = ROOT / "frontend" / "src" / "components" / "LineEdit.tsx"


def _read(path: pathlib.Path) -> str:
    return io.open(path, encoding="utf-8", newline="").read()


def faults() -> list[str]:
    said: list[str] = []
    alter = _read(ALTER)
    edit = _read(EDIT)

    # 1. THE ROW, AND ITS TWO ACTS BESIDE IT RATHER THAN INSIDE IT.
    if "alt-line-row" not in alter:
        said.append(
            "The line rows no longer carry their own edit and bin, so the "
            "fields that change a line are back under the list belonging to "
            "whichever row happens to be selected.")
    # The acts must close the radio button FIRST. If `alt-line-act` turns up
    # before the row's `</button>` they are nested inside it, and a button
    # inside a button fires neither.
    pick = alter.find('className={`alt-line${')
    shut = alter.find("</button>", pick) if pick >= 0 else -1
    act = alter.find("alt-line-act", pick) if pick >= 0 else -1
    if pick >= 0 and act >= 0 and shut >= 0 and act < shut:
        said.append(
            "The row's edit and bin are nested INSIDE the row's own button. A "
            "button inside a button is not a thing a browser will give you: "
            "the row swallows both presses and neither act ever fires.")

    # 2. REMOVAL IS PASSED ITS LINE.
    if "async function removeLine(which?: number)" not in alter:
        said.append(
            "Removal reads the selected line back instead of being told which "
            "one. The bin selects and asks in one press, and React has not "
            "applied the selection yet - so it takes off whichever line was "
            "chosen before, off a real script.")

    # 3. THE EDITOR IS ABOUT THE MEDICINE THE LINE WILL HOLD.
    if "priceNow={swapTo ? catalogueEach(swapTo) : priceNow(line)}" not in alter:
        said.append(
            "The row's editor no longer prices the medicine coming IN where a "
            "swap has been chosen, so a dispenser correcting A to B types a "
            "figure reasoned about A - which is cleared by the swap seconds "
            "later.")
    # ...and a price held from it must reach the line with or without a swap.
    if "pendingPrice.productId === (swapTo?.id ?? line?.product_id)" not in alter:
        said.append(
            "A price agreed in the row's editor is only applied when a swap "
            "was also made. Agreed, recorded against the dispenser's name, "
            "and silently dropped on every ordinary correction.")
    if "await priceInFlight.current" not in alter:
        said.append(
            "The correction no longer waits for a price still being agreed. "
            "The editor closes on the press and the code is asked for behind "
            "it, so Correct it can land first and the authorisation is "
            "applied to nothing.")

    # 4. THE FIELDS ARE IN THE EDITOR, AND NOT ALSO UNDER THE LIST.
    if re.search(r"<label>Quantity</label>", alter):
        said.append(
            "The line's figures are back under the list as well as in the "
            "row's editor. Two places to change one number, and only one of "
            "them is beside the row it is about.")
    for want, what in (("le-qty", "quantity"), ("le-days", "supply days"),
                       ("le-sig", "directions"), ("le-price", "the price")):
        if want not in edit:
            said.append(f"The row's editor no longer holds {what}, so that "
                        f"correction has nowhere to be made.")

    # 5. THE PRICE IS A FIELD HERE, NOT THE DECIDING DIALOG.
    # THE IMPORT, not the word. The editor's own comments explain why the
    # deciding dialog is NOT used here, and a guard looking for the name was
    # satisfied by the explanation - it failed on correct source the first
    # time it ran.
    if re.search(r"^import .*SetThePrice", edit, re.M):
        said.append(
            "The row's editor opens the price DIALOG. Asked for directly: "
            "'in here it should just be one field thats filled with the set "
            "price'. The margins and the cost belong to deciding a price, not "
            "to correcting one.")
    if "priceMoved && priceReason.trim().length < 3" not in edit:
        said.append(
            "The editor no longer asks why a price is changing, or asks it "
            "when nothing has changed. A price costs an authorisation and "
            "leaves a record naming who agreed it; nothing else here does.")

    # 6. THE SAME ERRAND, ON THE COUNTER'S OWN TABLE.
    if "correcting=1" not in alter:
        said.append(
            "The dialog's way through to the console no longer says it is a "
            "correction, so the console opens as an ordinary dispensing and "
            "meets the dispenser with the refusals that stop a second issue.")
    return said


PLANTS = [
    (ALTER, "async function removeLine(which?: number)",
     "async function removeLine(_which?: number)",
     "removal guessing which line again",
     "instead of being told which"),
    (ALTER, "pendingPrice.productId === (swapTo?.id ?? line?.product_id)",
     "pendingPrice.productId === (swapTo?.id ?? 0)",
     "a held price dropped without a swap",
     "silently dropped on every ordinary correction"),
    (ALTER, "await priceInFlight.current",
     "void priceInFlight.current",
     "the correction racing the price",
     "no longer waits for a price"),
    (ALTER, "correcting=1",
     "correcting=0",
     "the console opened as an ordinary dispensing",
     "no longer says it is a correction"),
    (EDIT, "priceMoved && priceReason.trim().length < 3",
     "false && priceReason.trim().length < 3",
     "a price moved with no reason given",
     "no longer asks why a price is changing"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = io.open(path, encoding="utf-8", newline="").read()
        if original.count(find) != 1:
            print(f"{label:<46} COULD NOT PLANT")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(find, hurt_with))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**__import__("os").environ,
                     "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<46} {'seen' if seen else 'MISSED'}")
            bad += 0 if seen else 1
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(original)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    found = faults()
    for line in found:
        print(" - " + line)
    if not found:
        print("ok  a line carries its own edit and bin, and the editor is "
              "about the medicine that line will hold")
    raise SystemExit(1 if found else 0)
