"""A script and a basket can be finished on the keyboard alone.

WHY THIS GUARD EXISTS

The dispensary and the till are the two screens a pharmacy spends its whole
day in, and both were built so that the typing had to stop every few seconds
to reach for the mouse. The cursor arrived in the patient box on its own, and
after that every single step - picking the patient out of the matches, picking
the prescriber, picking the medicine, opening the quantity, opening Pay and
dispense - was a click. A dispenser doing forty scripts a morning moved
between the keyboard and the mouse several hundred times for no reason at all.

What makes that worth a guard rather than a comment is that each piece of the
chain breaks SILENTLY and INVISIBLY. Nothing throws, nothing logs, no test
goes red: the screen simply stops moving the cursor on, somebody reaches for
the mouse, and the whole feature quietly stops existing while continuing to
look exactly as it did on the day it shipped. Five of the seven things checked
here are a single `return` that must or must not be reached.

THE FOUR TRAPS, each of which was a real decision and each of which is easy
to undo by accident:

  the lane returns false       `useLaneList.keys` must answer FALSE on an
                               Enter with nothing under the cursor, so the
                               caller's own Enter still runs. Return true and
                               the empty-box Enter at the end of the chain
                               never fires: the script can be captured on the
                               keyboard and never finished on it.

  the chain stops at `days`    Enter must NOT walk into the money cells.
                               `commitTypedAmount` asks for an authorisation
                               code, so a chain that includes the unit price
                               prompts for a code on every line of every
                               script because somebody pressed Enter.

  the scanner keeps the box    at the till, a SCANNED row leaves the focus in
                               the scan box and only a HAND-PICKED row moves
                               it to the quantity. A scanner types into
                               whatever is focused; move the focus on a scan
                               and the next pack is typed into a number box.

  the medicine box is the hub  the last cell of a line hands the cursor back
                               to the medicine box, and an Enter on an empty
                               medicine box is what finishes the script. Both
                               halves, or holding Enter down either stops
                               dead or loops.

Run it from the repository root:

    python -E qa/a-flow-finishes-without-the-mouse.py
    python -E qa/a-flow-finishes-without-the-mouse.py --plant
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

LANE = os.path.join(ROOT, "frontend", "src", "hooks", "useLaneList.ts")
DISPENSE = os.path.join(ROOT, "frontend", "src", "pages", "Dispense.tsx")
POS = os.path.join(ROOT, "frontend", "src", "pages", "POS.tsx")
SCANNER = os.path.join(ROOT, "frontend", "src", "components", "Scanner.tsx")


def read(path: str) -> str:
    """Byte for byte, line endings and all - this repository has both."""
    return io.open(path, encoding="utf-8", newline="").read()


def text(path: str) -> str:
    """The same source with one kind of line ending, for reading it.

    `Dispense.tsx` is CRLF and `useLaneList.ts` is LF, so a check written
    against one of them silently never matches the other. Writing is a
    different matter: `plant` puts each file's own ending back.
    """
    return read(path).replace("\r\n", "\n")


def body_of(source: str, opener: str, *, until: str = "\n  function ") -> str:
    """One function out of a large file, so a check cannot match elsewhere."""
    where = source.find(opener)
    if where < 0:
        return ""
    end = source.find(until, where + len(opener))
    return source[where:end if end > 0 else len(source)]


def faults() -> list[str]:
    said: list[str] = []
    lane = text(LANE)
    disp = text(DISPENSE)
    pos = text(POS)
    scanner = text(SCANNER)

    # ---- the shared pick-list, and the one answer that matters ----------
    keys = body_of(lane, "  function keys(", until="\n  return {")
    if not keys:
        said.append(
            "`useLaneList` no longer has a `keys` handler, so nothing on "
            "either screen walks its matches from the keyboard.")
    else:
        enter = keys[keys.find('if (e.key === "Enter")'):]
        if "if (row === undefined || !able(row)) return false;" not in enter:
            said.append(
                "`useLaneList.keys` no longer answers FALSE on an Enter with "
                "nothing under the cursor. It swallows the key, so the "
                "medicine box's own Enter never runs and a script captured "
                "entirely on the keyboard still has to be finished with the "
                "mouse. Nothing about the screen looks wrong.")
        if "if (!rows.length) return false;" not in keys:
            said.append(
                "`useLaneList.keys` acts on an empty match list, so Enter at "
                "an empty box is taken by the lane instead of ending the "
                "script or the basket.")

    # ---- the dispensary: three lists, all of them on the keyboard -------
    for hook, what in (("patientList", "the patient matches"),
                       ("doctorList", "the prescriber matches"),
                       ("productList", "the medicine matches")):
        if "const %s = useLaneList(" % hook not in disp:
            said.append(
                "%s are no longer a keyboard list, so the chain cannot get "
                "past them without the mouse." % what)
        elif "%s.keys(e)" % hook not in disp:
            said.append(
                "`%s` exists but its keys are never handed a key press, so "
                "the arrows and Enter do nothing over %s." % (hook, what))
        if "%s.row(" % hook not in disp:
            said.append(
                "Nothing over %s is marked as the row under the cursor, so a "
                "person arrowing down a list cannot see where they are."
                % what)

    # ---- an Enter on an empty medicine box finishes the script ----------
    if 'if (e.key === "Enter" && !productQ.trim())' not in disp:
        said.append(
            "An Enter on an empty medicine box no longer finishes the "
            "script. That press is the end of the chain: without it, holding "
            "Enter down walks the whole capture and then stops in front of "
            "the one button it was supposed to reach.")
    if "function endOfTheLine()" not in disp:
        said.append("`endOfTheLine` is gone; nothing opens Pay and dispense.")
    elif "if (!patient || items.length === 0) return;" not in body_of(
            disp, "  function endOfTheLine() {"):
        said.append(
            "`endOfTheLine` acts on an empty script, so an Enter at an idle "
            "dispensary opens a payment screen for nothing - or does nothing "
            "visible, which reads as a broken key.")

    # ---- and the scanner's Enter is still the scanner's ------------------
    box = disp[disp.find('placeholder={laneFocus === "product"'):]
    scan_at = box.find("looksLikeCode(productQ)")
    walk_at = box.find("productList.keys(e)")
    if scan_at < 0 or walk_at < 0 or scan_at > walk_at:
        said.append(
            "The medicine box checks the match list before it checks for a "
            "barcode, so a scanner's Enter picks whatever happens to be "
            "under the cursor instead of checking the pack it just read.")

    # ---- the capture chain, and the cells it must never walk into -------
    chain = body_of(disp, "  function captureChain(")
    if not chain:
        said.append("`captureChain` is gone: Enter no longer walks a line.")
    else:
        for money in ("each", "total", "claim", "price"):
            if '"%s"' % money in chain:
                said.append(
                    "`captureChain` includes the %r cell. Enter would walk "
                    "into it, `commitTypedAmount` asks for an authorisation "
                    "code, and the counter is asked for a code on every line "
                    "of every script because somebody held Enter down."
                    % money)
        if '"qty"' not in chain or '"days"' not in chain:
            said.append(
                "`captureChain` no longer runs from the quantity to the "
                "days, which are the two cells a line is wrong without.")
        if "maxRepeatsFor(it) > 0" not in chain:
            said.append(
                "The repeats cell is in the chain whether or not the "
                "schedule allows repeats, so the cursor stops in a box that "
                "can only hold nought.")

    # ---- a new line opens on the quantity, not the directions -----------
    if ('startCellEdit({ product: p, quantity: 1, dosage_instructions: "" } '
            'as DraftItem,\n                  items.length, "qty");') not in disp:
        said.append(
            "A medicine taken from the list no longer opens on its quantity. "
            "The quantity is where the short supply happens; the directions "
            "are usually already right and are one Enter further on.")

    # ---- the end of a line is the start of the next ---------------------
    hand_back = body_of(disp, "  function enterChain(")
    if "[data-hk='product']" not in hand_back:
        said.append(
            "The last cell of a line no longer hands the cursor back to the "
            "medicine box, so the chain ends inside the line it is finishing "
            "and the next medicine needs the mouse.")

    # ---- the till ------------------------------------------------------
    if "onKeys?: (e: React.KeyboardEvent<HTMLInputElement>) => boolean;" not in scanner:
        said.append(
            "`ScanBar` no longer takes an `onKeys`, so the till's scan box "
            "cannot walk its own matches or finish its own sale.")
    elif "if (onKeys?.(e)) return;" not in scanner:
        said.append(
            "`ScanBar` accepts an `onKeys` and never calls it, so every key "
            "at the till falls through to the box's own handling.")

    if "const tillList = useLaneList(" not in pos:
        said.append(
            "The till's scripts and products are no longer one keyboard "
            "list, so a cashier cannot pick either of them without the "
            "mouse.")
    if ('if (e.key === "Enter" && !scan.trim() && cart.length > 0)') not in pos:
        said.append(
            "An Enter on an empty scan box no longer takes the money, so the "
            "basket can be filled on the keyboard and never paid for on it.")
    elif "cart.length > 0" not in pos:
        said.append(
            "The till's empty-box Enter does not check the basket, so a "
            "stray Enter at an idle till opens a payment screen.")

    # ---- and a scan never moves the focus off the scan box --------------
    add = body_of(pos, "  function addToCart(", until="\n  /* ---")
    if not add:
        add = body_of(pos, "  function addToCart(")
    if 'how === "hand"' not in add:
        said.append(
            "`addToCart` moves the focus the same way however the line "
            "arrived. A barcode scanner types into whatever is focused, so "
            "moving off the scan box on a SCAN sends the next pack's digits "
            "into a quantity box. Only a hand-picked row may move it.")
    else:
        hand = add[add.find('how === "hand"'):]
        if "till-qty-" not in hand:
            said.append(
                "A hand-picked line no longer opens its own quantity, which "
                "is the one thing a cashier picking by name wants to change.")
    if 'addToCart(p, 1, "hand")' not in pos:
        said.append(
            "The till's product rows no longer say they were picked by hand, "
            "so every pick is treated as a scan and the quantity is never "
            "opened.")

    # ---- the cursor arrives on its own ----------------------------------
    if "[data-hk='patient']" not in disp:
        said.append(
            "Nothing focuses the patient box when the dispensary opens, so "
            "the chain has no beginning.")
    if not re.search(r"document\.activeElement", disp):
        said.append(
            "The opening focus is unguarded. It will steal the cursor out of "
            "whatever the dispenser had already started typing in.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  a script and a basket can be finished without the mouse")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process.

    Nothing here is imported, so a same-process re-read would in fact work -
    but the suite's rule is one rule, and a guard that reads its own sources
    twice in one process is one refactor away from being wrong. See
    `a-plant-needs-a-fresh-process`.
    """
    ok = True

    def planted(path: str, old: str, new: str, word: str, what: str) -> bool:
        body = read(path)
        # Each file's own line ending, so one anchor serves a CRLF file and
        # an LF one.
        nl = "\r\n" if "\r\n" in body else "\n"
        old, new = (old.replace("\n", nl), new.replace("\n", nl))
        if old not in body:
            print("%-46s COULD NOT PLANT" % what)
            return False
        io.open(path, "w", encoding="utf-8", newline="").write(
            body.replace(old, new, 1))
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=ROOT)
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-46s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The one-word change that silently removes the end of the chain.
    ok = planted(
        LANE,
        "      if (row === undefined || !able(row)) return false;",
        "      if (row === undefined || !able(row)) { e.preventDefault(); return true; }",
        "swallows the key",
        "an empty lane swallowing Enter") and ok

    # The money cell, back in the chain, asking for a code every line.
    ok = planted(
        DISPENSE,
        '    const chain: CellCol[] = ["qty", "sig"];',
        '    const chain: CellCol[] = ["qty", "sig", "each"];',
        "asks for an authorisation",
        "Enter walking into the price cell") and ok

    # The chain that captures and never finishes.
    ok = planted(
        DISPENSE,
        '                    if (e.key === "Enter" && !productQ.trim()) {',
        '                    if (false) {',
        "no longer finishes the",
        "an empty medicine box that ends nothing") and ok

    # The barcode checked after the match list, which is the ordinary way
    # this breaks: somebody tidies the handler and the lane goes first.
    ok = planted(
        DISPENSE,
        '                    if (e.key === "Enter" && looksLikeCode(productQ)) {',
        '                    if (productList.keys(e)) return;\n'
        '                    if (e.key === "Enter" && looksLikeCode(productQ)) {',
        "instead of checking the pack",
        "a scanner's Enter taken by the list") and ok

    # A new line opening where the mistakes are not.
    ok = planted(
        DISPENSE,
        '                  items.length, "qty");',
        '                  items.length, "sig");',
        "no longer opens on its quantity",
        "a line opening on the directions") and ok

    # And the trap that puts a barcode into a number box.
    ok = planted(
        POS,
        '    if (how === "hand") {',
        '    if (true) {',
        "sends the next pack's digits",
        "a scan moving the focus off the box") and ok

    # A till that can be filled and not paid.
    ok = planted(
        POS,
        '                if (e.key === "Enter" && !scan.trim() && cart.length > 0) {',
        '                if (false) {',
        "never paid for on it",
        "an empty scan box that takes no money") and ok

    # And the box that never hears a key at all.
    ok = planted(
        SCANNER,
        "    if (onKeys?.(e)) return;",
        "    if (false) return;",
        "accepts an `onKeys` and never calls it",
        "a scan box that ignores its own handler") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
