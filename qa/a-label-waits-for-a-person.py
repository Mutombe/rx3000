"""No roll is spent until somebody presses the button, and nobody is left
guessing that it has not been.

WHY THIS IS THE ONE TO GUARD

Asked for from the counter, twice. First: "we dont want to waste label
papers, sometimes the pharmacist has to reverse the succesful claim or
dispensary and yet if we has already printed the labels". Then, when told
that moving the button does not stop the roll: "yes hold the labels until
the pharmacist presses the button".

So Finish no longer prints anything. That is one line of code and it is the
easy half. The dangerous half is what the code it replaces says about
itself:

    "the one outcome worse than a wasted sticker is a box handed over
     without one"

A hold that is silent does exactly that. The patient is at the counter, the
bag is in their hand, and nothing on any screen is asking for the sticker
that has not come out. So this guard holds the hold AND everything that
stops it being quiet:

  1. FINISH PRINTS NO LABELS. Nothing on the path that returns a dispensing
     calls `printRxLabels`.
  2. EVERY DISPENSING HOLDS, not just a claim that fell through. The old
     exception, `claimFellThrough`, is gone rather than left standing where
     somebody can wire it back in.
  3. THE RESULT SAYS SO AND CARRIES THE BUTTON - on the claim result and on
     the cash result, both.
  4. THAT BUTTON PRINTS, it does not open a preview. While the labels are
     waiting it calls `printRxLabels`; it is the reprint dialog only
     afterwards.
  5. THE HOLD IS RELEASED BY THE PRINTER, NOT BY THE PRESS. `printRxLabels`
     clears it after the labels have gone somewhere, and returns before
     clearing it where nothing was sent - a till with no label printer must
     keep the notice that says so.
  6. AND TAKING THE RESULT AWAY SAYS IT AGAIN. All three controls that
     clear it - New script and the Clear on each result panel - warn first.
  7. The dialog where somebody decides what will print no longer promises
     "Labels always", which would be a promise the roll does not keep.

Run:  python -E qa/a-label-waits-for-a-person.py
      python -E qa/a-label-waits-for-a-person.py --plant
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"


def after_finish(src: str) -> str:
    """The block that runs once a dispensing has come back from the server.

    Sliced, because `printRxLabels` is defined and legitimately called in
    half a dozen places on this screen - the print menu, the keyboard, both
    result rows. The question is only ever whether FINISH calls it.
    """
    at = src.find("const prints = { label:")
    if at < 0:
        return ""
    shut = src.find("setWorklistNonce", at)
    return src[at:shut if shut > at else at + 6000]


def rows(src: str) -> dict[str, str]:
    """The two result rows, each sliced from the console's one action row."""
    at = src.find("disp-commit-row")
    if at < 0:
        return {}
    out: dict[str, str] = {}
    claim = re.search(r"\{typing \? null : capture && items\.length === 0 \? \(",
                      src[at:])
    if claim:
        rest = src[at + claim.end():]
        shut = re.search(r"\r?\n\s*\) : !capture && doneSale", rest)
        out["claim"] = rest[:shut.start()] if shut else rest
    cash = re.search(r"\) : !capture && doneSale && !doneSale\.claim\s*\r?\n"
                     r"\s*&& items\.length === 0 \? \(", src[at:])
    if cash:
        rest = src[at + cash.end():]
        # On the fragment's closing `</>`, not on the first `) : (` - the
        # labels button is itself a ternary now and its own `) : (` would
        # cut the slice two buttons short. See the same note in
        # `a-cash-script-gets-a-result-too`.
        shut = re.search(r"\r?\n\s*</>\r?\n\s*\) : \(", rest)
        out["cash"] = rest[:shut.start()] if shut else rest
    return out


def without_notes(src: str) -> str:
    """The source with its line and block comments dropped.

    Crude on purpose - it drops any line whose first characters are `//`,
    `/*` or `*` - which is enough for asking whether a string is still being
    rendered, and wrong for anything that needs to parse JSX.
    """
    kept = []
    for line in src.splitlines():
        bare = line.strip()
        if bare.startswith(("//", "/*", "*/", "*")):
            continue
        kept.append(line)
    return "\n".join(kept)


def faults() -> list[str]:
    bad: list[str] = []
    src = CONSOLE.read_text(encoding="utf-8", errors="replace")

    # ------------------------------------------------------------------
    # 1. FINISH PRINTS NO LABELS. The headline.
    # ------------------------------------------------------------------
    block = after_finish(src)
    if not block:
        bad.append("the block that runs when a dispensing comes back can no "
                   "longer be found, so nothing here can say whether it "
                   "prints - which reads as a pass and is not one")
    elif "printRxLabels" in block:
        bad.append("Finish still sends the labels to the roll itself. A "
                   "claim that succeeds and is then reversed by hand has "
                   "already spent them, and that is the whole of what was "
                   "asked for: hold them until the pharmacist presses the "
                   "button")

    # ------------------------------------------------------------------
    # 2. EVERY DISPENSING HOLDS.
    # ------------------------------------------------------------------
    if "setHeldLabelRx(prints.label ? rx.id : null)" not in src:
        bad.append("the hold is no longer set for every dispensing whose "
                   "labels were switched on, so some scripts print and some "
                   "wait and nothing on the screen says which")
    if re.search(r"\bfunction claimFellThrough\b", src):
        bad.append("`claimFellThrough` is back. It decided the ONE case that "
                   "used to hold its labels, and every dispensing holds them "
                   "now - a test left standing with nothing asking it is one "
                   "somebody wires into the next thing")

    # ------------------------------------------------------------------
    # 3-4. BOTH RESULTS SAY SO AND PRINT FROM THE BUTTON.
    # ------------------------------------------------------------------
    where = rows(src)
    for name in ("claim", "cash"):
        row = where.get(name, "")
        if not row:
            bad.append(f"the {name} result's bottom row cannot be found, so "
                       "nothing here can say whether the labels are offered "
                       "on it")
            continue
        if "labelsWaiting" not in row:
            bad.append(f"the {name} result's row does not ask whether the "
                       "labels are waiting, so it offers the same button "
                       "whether or not a bag is about to go out bare")
        if "printRxLabels" not in row:
            bad.append(f"the {name} result's row never prints the labels - "
                       "it only opens the reprint preview, which is a "
                       "second press between a bag and its sticker on every "
                       "script of the day")
        # And still at the far end, which is why it was moved there.
        after = "printCaptureSheet" if name == "claim" else "setCancelBag"
        if "setReprintRx" in row and after in row \
                and min(row.index("setReprintRx"),
                        row.index("printRxLabels") if "printRxLabels" in row
                        else len(row)) < row.rindex(after):
            bad.append(f"on the {name} result the labels are no longer the "
                       "last button in the row")

    if "Labels are waiting" not in src:
        bad.append("the result no longer says the labels are waiting, so the "
                   "only thing between a bag and its sticker is a button "
                   "nobody has been given a reason to press")

    # ------------------------------------------------------------------
    # 5. RELEASED BY THE PRINTER, NOT BY THE PRESS.
    # ------------------------------------------------------------------
    at = src.find("async function printRxLabels")
    sender = src[at:src.find("\n  }", at)] if at >= 0 else ""
    if not sender:
        bad.append("`printRxLabels` is gone, so this guard cannot say what "
                   "releases the hold")
    else:
        if "setHeldLabelRx" not in sender:
            bad.append("`printRxLabels` does not clear the hold, so a script "
                       "whose labels have printed goes on asking for them - "
                       "and a notice that is wrong is a notice nobody reads")
        none = sender.find('sent.how === "none"')
        clear = sender.find("setHeldLabelRx")
        if none >= 0 and clear >= 0 and clear < none:
            bad.append("the hold is cleared before `printRxLabels` has "
                       "found a printer, so on a till with nothing routed "
                       "for labels the stickers do not come out AND the "
                       "notice saying so disappears")
    for press in ("Labels are waiting - print them",):
        at = src.find(press)
        near = src[max(0, at - 500):at] if at >= 0 else ""
        if at >= 0 and "setHeldLabelRx(null)" in near:
            bad.append(f"the control that says {press!r} clears the hold "
                       "itself before printing, which is the same fault one "
                       "button further out")

    # ------------------------------------------------------------------
    # 6. TAKING THE RESULT AWAY SAYS IT AGAIN.
    # ------------------------------------------------------------------
    if "function sayIfLabelsWait" not in src:
        bad.append("nothing warns when the result is cleared with the labels "
                   "still waiting, so the next patient takes the screen and "
                   "the last one's bag has no sticker")
    else:
        said = len(re.findall(r"sayIfLabelsWait\(\)", src))
        # Its own definition, plus New script and the Clear on each result.
        if said < 4:
            bad.append(f"`sayIfLabelsWait` is called {said - 1} time(s) where "
                       "three controls take the result off the screen - New "
                       "script and the Clear on each of the two result "
                       "panels")

    # ------------------------------------------------------------------
    # 7. AND THE DIALOG DOES NOT PROMISE WHAT THE ROLL WILL NOT DO.
    # ------------------------------------------------------------------
    # WITH THE COMMENTS TAKEN OUT, because the line that replaced this one
    # explains itself by quoting it, and a guard that cannot tell a note
    # about a string from the string fails on the fix.
    if '"Labels always' in without_notes(src):
        bad.append("the Finish dialog still says labels print always. They "
                   "wait for the result now, and a line promising stickers "
                   "that do not appear is how a bag goes out bare")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  Finish spends no roll, every dispensing holds its labels, "
              "both results say so and print them from the far end of the "
              "row, the printer releases the hold rather than the press, and "
              "every way of clearing the result warns first")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about the held labels\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


#: what the fault would be, the text to replace, what to put instead.
PLANTS = [
    (
        "Finish printing the labels again, which is the whole thing that was "
        "asked to stop",
        "      setHeldLabelRx(prints.label ? rx.id : null);\n"
        "      void (async () => {",
        "      setHeldLabelRx(null);\n"
        "      void (async () => {\n"
        "        if (prints.label) await printRxLabels(rx.id);",
    ),
    (
        "the hold released by the press rather than by the printer, so a "
        "till with no label roll loses the stickers and the notice together",
        "      setHeldLabelRx((held) => (held === rxId ? null : held));",
        "",
    ),
    (
        "the result's button opening the reprint preview instead of "
        "printing, so every script costs one more press",
        "                    {doneRxId && (labelsWaiting ? (\n"
        "                      <button type=\"button\"\n"
        "                              className=\"btn secondary wants-roll\"",
        "                    {doneRxId && (false ? (\n"
        "                      <button type=\"button\"\n"
        "                              className=\"btn secondary wants-roll\"",
    ),
    (
        "clearing the result in silence, so the next patient takes the "
        "screen and the last one's bag has no sticker",
        "    sayIfLabelsWait();\n    clearScriptDraft();",
        "    clearScriptDraft();",
    ),
]


def plant() -> int:
    was = CONSOLE.read_text(encoding="utf-8", newline="")
    nl = "\r\n" if "\r\n" in was else "\n"
    worst = 0
    for called, anchor, instead in PLANTS:
        # THE FILE'S OWN LINE ENDING. The checkout is CRLF and these anchors
        # span lines, so an anchor written with "\n" matches nothing and the
        # plant reports a stale anchor for a guard that never ran.
        here, there = anchor.replace("\n", nl), instead.replace("\n", nl)
        # EVERY OCCURRENCE, NOT THE FIRST. One of these faults is a property
        # of both result rows and so its anchor is in the file twice;
        # planting it in one of them leaves the other correct and the guard
        # rightly passes. What must not happen is an anchor matching
        # nothing, which looks identical to a fault nobody could catch.
        seen = was.count(here)
        if seen == 0:
            print(f"FAIL  could not plant {called[:48]}...: the code it "
                  "replaces is no longer shaped the way this guard knows")
            worst = 1
            continue
        try:
            CONSOLE.write_text(was.replace(here, there), encoding="utf-8",
                               newline="")
            done = subprocess.run([sys.executable, "-E", str(__file__)],
                                  capture_output=True, text=True,
                                  cwd=str(ROOT))
        finally:
            CONSOLE.write_text(was, encoding="utf-8", newline="")
        if done.returncode == 0:
            print(f"FAIL  planted {called} and nothing was reported")
            worst = 1
            continue
        told = (done.stdout or "").split("FAIL")[-1].strip().splitlines()
        print(f"ok  planted fault caught - {called}:")
        print("      " + (told[-1].strip()[:150] if told else "reported"))
    return worst


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
