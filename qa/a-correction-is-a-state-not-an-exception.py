"""Correcting a script is a state the counter is in, with rules of its own.

WHY THIS GUARD EXISTS

Reported from the counter, pressing Dispense on a script opened through Alter:

    COTRIMOXAZOLE: no repeats remaining (0/0). A fresh prescription is
    required.

`is_repeat` is true for any line with a dispensing behind it, which is every
script anybody could want to correct, and on a one-off script 0 of 0 can never
improve. So the rule that exists to stop a script going out a SECOND time
refused every correction there is, and refused it with a sentence telling the
dispenser to go and get new paper.

It was one of three refusals standing in the same place, all answering a
question nobody had asked:

1.  THE REPEATS RULE, above. A correction is the same issue put right, not a
    second issue, so `altering` on the dispense call turns that one question
    off and nothing else: the schedule, the hold, the stock and the claim are
    asked exactly as before.

2.  THE MEDICINE ON A DISPENSED LINE COULD NOT CHANGE AT ALL. The refusal was
    right that the register would stop matching the shelf and wrong that the
    answer was to refuse: told to "reverse the dispensing or capture a new
    script", a counter that has already handed over the right medicine
    against the wrong line does neither and keeps a record that is untrue.
    The stock moves both ways instead, as recorded movements.

3.  AND THE PRICE DID NOT FOLLOW THE MEDICINE. A swap carried the figure
    agreed for the OLD product onto the new one as an authorisation of its
    own, so a different medicine was billed at a number nobody had agreed for
    it - and then refused by the server with "That price authorisation was
    given for a different medicine."

WHAT THE STATE OWES THE PERSON IN IT. A console that silently stops applying
a rule is worse than one that applies it: the dispenser cannot tell which
screen they are on. So the console says it is correcting from the moment the
script lands on it, in the status slot - which had to be fixed before it could,
because `min-width: 0` in a `nowrap` bar meant that slot was being crushed to
nought and every sentence it has ever held was drawn invisible.

    python -E qa/a-correction-is-a-state-not-an-exception.py
    python -E qa/a-correction-is-a-state-not-an-exception.py --plant
"""
import io
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
STYLES = ROOT / "frontend" / "src" / "styles.css"
SCHEMAS = ROOT / "backend" / "app" / "schemas.py"
DISPENSE = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
ALTER = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"


def _read(path: pathlib.Path) -> str:
    return io.open(path, encoding="utf-8", newline="").read()


def faults() -> list[str]:
    said: list[str] = []

    # 1. THE CALL CAN SAY IT IS A CORRECTION, AND THE RULE LISTENS.
    if "altering: bool = False" not in _read(SCHEMAS):
        said.append(
            "DispenseRequest no longer carries `altering`, so a correction "
            "cannot tell the server it is one and is judged as a second issue "
            "of the script.")
    dispense = _read(DISPENSE)
    if "not body.altering" not in dispense:
        said.append(
            "The repeats rule no longer asks whether this is a correction, so "
            "'no repeats remaining' is said again to a dispenser correcting a "
            "script - which every script worth correcting will trip, and a "
            "one-off script can never get past.")
    # ...and it must still be a rule for everybody else.
    if "no repeats remaining" not in dispense:
        said.append(
            "The repeats rule is gone entirely. Letting a correction past is "
            "not the same as removing the check: an ordinary dispensing must "
            "still be refused once the prescriber's repeats are used up.")

    # 2. THE SHELF IS CORRECTED RATHER THAN THE CHANGE REFUSED.
    alter = _read(ALTER)
    # The PUT-BACK half specifically, and by a string that appears once: the
    # pair of moves share a reason code, so looking for the code found two
    # places and the plant had nothing it could break by itself.
    if 'db, item.product, gone, "adjustment"' not in alter:
        said.append(
            "Altering the medicine on a dispensed line no longer moves stock, "
            "so the medicine recorded as leaving the shelf stays off it and "
            "the one that actually left stays on. The register and the shelf "
            "part company silently.")
    if "the medicine on this line cannot be " in alter:
        said.append(
            "The blanket refusal to change the medicine on a dispensed line "
            "is back. It tells a counter that has already handed the medicine "
            "over to reverse the dispensing or capture new paper, and the "
            "script keeps saying something untrue because they will do "
            "neither.")
    if "SaleItem.prescription_item_id == item.id" not in alter:
        said.append(
            "A correction no longer reaches the sale line, so the receipt and "
            "the claim built from it still name the medicine the patient "
            "never received.")

    # 3. A FUNDER HOLDING SOMETHING UNTRUE IS TOLD, AND CAN BE PUT RIGHT.
    # THE WIRING, not the name. Renaming the definition alone left the name
    # at its use site, so a guard looking for the word was satisfied by the
    # wreckage.
    if "_claim_to_amend(db, item) if _TOLD_THE_FUNDER" not in alter:
        said.append(
            "An alteration no longer works out whether a funder is holding a "
            "claim it has made untrue, so nobody is offered the amendment and "
            "the funder's record keeps naming the wrong medicine.")
    if "amend-claim" not in alter:
        said.append(
            "The amendment endpoint is gone. Without it the only way to "
            "correct a filed claim is to reverse it and send another, which "
            "leaves two documents at the funder for one dispensing.")

    console = _read(CONSOLE)
    # 4. THE CONSOLE KNOWS, AND SAYS, THAT IT IS CORRECTING.
    if "setCorrectingRx" not in console:
        said.append(
            "Opening a script through Alter no longer puts the console into "
            "a correcting state, so the dispensing is sent as an ordinary one "
            "and the counter meets the refusals again.")
    if "{ altering: true }" not in console:
        said.append(
            "The console no longer sends `altering` with the dispensing, so "
            "the server cannot tell a correction from a second issue however "
            "the screen was opened.")
    if "Correcting {fromRx?.number" not in console:
        said.append(
            "The console no longer says it is correcting. A screen that "
            "quietly stops applying a rule is worse than one that applies it: "
            "the dispenser cannot tell which screen they are on, and the only "
            "thing that ever told them was a refusal.")

    # 5. THE PRICE FOLLOWS THE MEDICINE.
    if "authoriseThePastedPrices(\n        [{ product: p, each: wasPriced" in console \
            or "each: wasPriced" in console:
        said.append(
            "A swap carries the price agreed for the OUTGOING medicine onto "
            "the incoming one again, which bills a different product at a "
            "figure nobody agreed for it - and the server refuses it with "
            "'That price authorisation was given for a different medicine.'")

    # 6. AND THE SLOT THOSE SENTENCES LIVE IN CANNOT BE CRUSHED AWAY.
    styles = _read(STYLES)
    if "flex: 1 1 auto; min-width: 14rem;" not in styles:
        said.append(
            "`.disp-status` can be squeezed to nothing again. Every other "
            "child of that bar is `flex: 0 0 auto`, so this slot pays for all "
            "of the shortfall and shrinks to zero rather than overflowing - "
            "measured at width 0 on an ordinary window, with no clipped word "
            "and no scrollbar to give it away. Every sentence it holds is "
            "drawn and invisible.")
    return said


#: Each plant is a real way one of these comes back.
PLANTS = [
    (DISPENSE, "not body.altering",
     "not False",
     "the repeats rule refusing corrections again",
     "no repeats remaining' is said again"),
    (ALTER, 'db, item.product, gone, "adjustment"',
     'db, swap_to, 0, "adjustment"',
     "a corrected medicine leaving the shelf wrong",
     "no longer moves stock"),
    (ALTER, "_claim_to_amend(db, item) if _TOLD_THE_FUNDER",
     "None if _TOLD_NOBODY",
     "the funder left holding the wrong medicine",
     "no longer works out whether a funder"),
    (CONSOLE, "{ altering: true }",
     "{ altering: false }",
     "the console not saying it is correcting",
     "no longer sends `altering`"),
    (STYLES, "flex: 1 1 auto; min-width: 14rem;",
     "flex: 1 1 auto; min-width: 0;",
     "the status slot crushed to nothing again",
     "can be squeezed to nothing again"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = io.open(path, encoding="utf-8", newline="").read()
        if original.count(find) != 1:
            print(f"{label:<48} COULD NOT PLANT")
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
            print(f"{label:<48} {'seen' if seen else 'MISSED'}")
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
        print("ok  a correction is a state with its own rules, it says so, "
              "and the shelf and the funder follow it")
    raise SystemExit(1 if found else 0)
