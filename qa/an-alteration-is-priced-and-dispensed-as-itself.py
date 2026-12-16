"""A swapped medicine is the one priced, and a swapped table still dispenses.

WHY THIS GUARD EXISTS

Three faults were reported together, and all three came from the same thing:
a swap that has been decided but not yet written was treated as though it had
not been decided at all.

1.  THE PRICE WENT ON THE WRONG MEDICINE. `AlterScript` opened the price
    dialog against `line.product` - the medicine being swapped OUT. A
    dispenser replacing A with B and agreeing a price agreed it for A, which
    is cleared by the swap seconds later, and B went out at the catalogue
    price. The dialog even showed A's name and A's shelf price, so the figure
    typed was reasoned about the wrong medicine.

2.  AND IT COULD NOT BE PUT RIGHT BY SENDING B INSTEAD, because the line does
    not hold B yet and `_hand_set_price` refuses "an authorisation for a
    different medicine". That check is what stops one code becoming a standing
    discount and must not be loosened. So the authorisation is taken against
    B and APPLIED AFTER THE SWAP, by `save`.

3.  THE CONSOLE REFUSED TO DISPENSE AN ALTERED TABLE. `Dispense` matches the
    screen to the script by product id - right for everything else, and wrong
    for exactly this: a row whose medicine has been changed has nothing in
    common with its own line. The whole dispensing failed with "none of the
    lines on screen are on that script any more", about a script open in front
    of the dispenser, mid-correction. It now corrects the script through
    `/alter` - which records who and why - and dispenses under the same
    number.

WHAT THIS CHECKS. Source shape, not behaviour: the browser checks are the
harness's job. These are the four places where the fault would come back
silently, and each would pass a typecheck.

    python -E qa/an-alteration-is-priced-and-dispensed-as-itself.py
    python -E qa/an-alteration-is-priced-and-dispensed-as-itself.py --plant
"""

from __future__ import annotations

import io
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALTER = ROOT / "frontend" / "src" / "components" / "AlterScript.tsx"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"


def _read(path: pathlib.Path) -> str:
    return io.open(path, encoding="utf-8", errors="replace").read()


def faults() -> list[str]:
    said: list[str] = []

    alter = _read(ALTER)
    # The dialog must be opened against the medicine coming in.
    # The semicolon matters: the JSX site writes `line.product!`, and without
    # it this check is satisfied by that one while `setThePrice` - the half
    # that decides which medicine the authorisation names - has been changed
    # back. A guard a plant can walk past is not a guard.
    if "const target = swapTo ?? line.product;" not in alter:
        said.append(
            "AlterScript no longer opens the price dialog against the medicine "
            "being swapped in. A price agreed while a swap is pending is "
            "agreed for the medicine on its way OFF the script, and is cleared "
            "by the swap - so the replacement goes out at the shelf price.")
    # And the authorisation must be taken for it.
    if "product_id: targetId" not in alter:
        said.append(
            "AlterScript takes the price authorisation for the line's current "
            "product rather than the one being swapped in, so the agreed "
            "figure names a medicine that is about to leave the script.")
    # And held until the swap makes it applicable.
    if "setPendingPrice(" not in alter or "pendingPrice.id" not in alter:
        said.append(
            "AlterScript no longer holds an authorised price across the swap. "
            "Posted before the swap the server refuses it as being for a "
            "different medicine - correctly - so the price has to be applied "
            "after `/alter`, or it is a code spent for nothing.")

    # And it must close on the press, not when the server answers.
    if "shut: () => { setPricing(false)" not in alter:
        said.append(
            "The price dialog in AlterScript no longer closes on the press. "
            "Awaiting the authorisation holds a trap over the screen on a slow "
            "link, and any refusal leaves it open for ever - which is what "
            "'it is not closing the modal' was, once the double-press was "
            "dealt with. See a-press-is-the-decision.")

    console = _read(CONSOLE)
    # The table must record its own alteration...
    if "alteredFrom" not in console:
        said.append(
            "Dispense.tsx no longer records what the script's line held before "
            "a row's medicine was swapped, so nothing on the screen can say "
            "the table is being altered and Finish is left to discover it.")
    # ...and the dispensing must correct the script instead of refusing it.
    #
    # THIS USED TO READ `const altered = items.filter(`, AND THAT IS NOW THE
    # WRONG THING TO ASK FOR. That walk looked at ONE difference - a swapped
    # medicine - and sent each one through `/alter`. Everything else a
    # dispenser changed, and every medicine they ADDED, was held on the screen
    # and never sent: measured on production on 16 December 2026, 250 claims
    # reversed since 14 November and `script_changes` holding 40 rows, nought
    # of them a quantity, a direction, a diagnosis or a supply day.
    #
    # It is one `/revise` call now, carrying the table as it stands, under one
    # step-up - `require_step_up` issues a single-use grant, so a loop asked
    # for a PIN per line with a patient waiting. The property this guard is
    # about is unchanged and is checked here: a swap made on the table reaches
    # the script before anything is dispensed.
    if "const changed = items.filter((r) => !same(r))" not in console:
        said.append(
            "Dispense.tsx no longer corrects a locally swapped line before "
            "dispensing. Matching screen to script by product then finds "
            "nothing in common and refuses the whole dispensing with 'none of "
            "the lines on screen are on that script any more'.")
    if "was.product_id === r.product.id" not in console:
        said.append(
            "Dispense.tsx's difference test no longer compares the medicine, "
            "so a row swapped at the counter is not corrected and the join "
            "below finds nothing in common.")
    if "/revise`" not in console:
        said.append(
            "Dispense.tsx no longer posts the corrected table anywhere, so a "
            "swap made on the screen never reaches the script.")

    # AND AN ADDITION IS NOT A DEAD END ANY MORE.
    #
    # This used to require the words "added to a script that is already
    # finished" - a refusal that was true of the endpoints that existed and
    # false about what the counter needed. `/revise` adds the line. What must
    # never come back is the refusal, so the guard now checks for its absence.
    if "added to a script that is already finished" in console:
        said.append(
            "Dispense.tsx refuses a medicine added to the table again, "
            "telling the dispenser to take it off and capture a fresh script. "
            "`/revise` can add a line to a captured script, so that refusal "
            "throws the work away for nothing.")
    return said


#: Each plant is a real way the fault comes back, with the file it lives in and
#: the words this guard must still say when it does.
PLANTS = [
    (ALTER, "const target = swapTo ?? line.product;",
     "const target = line.product;",
     "the dialog priced the outgoing medicine again",
     "swapped in"),
    (ALTER, "product_id: targetId",
     "product_id: line.product_id",
     "the authorisation taken for the outgoing medicine",
     "about to leave the script"),
    (ALTER, "shut: () => { setPricing(false)",
     "shut: () => { void 0; (() => setPricing(false)",
     "the dialog waiting on the server again",
     "closes on the press"),
    (CONSOLE, "const changed = items.filter((r) => !same(r))",
     "const changed = [].filter((r: any) => !same(r))",
     "the correction walk emptied out",
     "no longer corrects a locally swapped line"),
    (CONSOLE, "        return was.product_id === r.product.id",
     "        return true === true",
     "the difference test stopped looking at the medicine",
     "no longer compares the medicine"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = io.open(path, encoding="utf-8", newline="").read()
        # EVERY COPY, NOT EXACTLY ONE.
        #
        # This demanded a single occurrence, and `AlterScript.tsx` has TWO
        # price paths that each carry `const target = swapTo ?? line.product`
        # and `product_id: targetId` - the dialog's and the save's. So two of
        # this guard's five plants printed COULD NOT PLANT and had not run
        # since the second path was added: the guard was reporting protection
        # it was not providing, which is worse than a failure because nobody
        # looks at it.
        #
        # Planting every copy is also the stronger test. The fault coming
        # back in either path has to be caught, and `replace` below has
        # always replaced them all.
        if find not in original:
            print(f"{label:<52} COULD NOT PLANT")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(find, hurt_with))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                # The guard reads source rather than importing it, so there is
                # no module to cache - but the house rule stands, and a stale
                # .pyc of this file would outlive the restore.
                env={**__import__("os").environ,
                     "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<52} {'seen' if seen else 'MISSED'}")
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
        print("ok  a swapped medicine is the one priced, and a swapped table "
              "corrects its script rather than being refused")
    raise SystemExit(1 if found else 0)
