"""A fingerprint, its verdict and a bypass decision belong to ONE claim
event, and none of them may still be on the console for the next one.

WHAT THIS IS ABOUT.

NH263's section 4 asks for a verification "for every claim event". Four
pieces of state on the dispensing console answered that question - the
template in hand (`print`), the funder's verdict on it (`printCheck`), the
decision to go without one (`noPrint`), and a recapture waiting on the reader
(`recaptureWants`) - and not one of them was cleared by finishing a script.

Reported from the counter, in two halves:

  "[{medical_aid matched this print}] ... ITS ALSO SHOWING IF WE DISPENSE
   WITH THE SAME PATIENT WE SCANNED WITHIN 2HRS ... its a stale message that
   only should appear of the success of that very claim in that very
   instance."

and the workaround that proves the mechanism:

  "it only work the in the following try when i go back to the dispensary
   console, remove the patient, search them and again and go back to the
   [pay and dispense] modal"

- because blanking the three card fields was the ONLY action in the product
that fired the one effect that cleared any of this.

The message is the visible half. The serious half is that the TEMPLATE was
still in hand, so a second dispensing for the same patient travelled carrying
the first claim's fingerprint, under a row that looked satisfied and so was
never asked for a new one; and that `noPrint` stayed true, so a claim one
dispenser deliberately sent on the funder's bypass put the NEXT claim on that
bypass too, with nobody told.

WHAT IS GUARDED, by reading the console's own source:

1. `newScript` clears the claim event. A new script is a new claim event.
2. The finish path clears it too, where everything else about the script is
   cleared - because by the time the server answers, the dispenser may
   already be on the next patient.
3. The finish path also SNAPSHOTS it, and puts it back when the attempt is
   refused. A refusal is not a claim event, and a retry that threw the print
   away would go on the funder's bypass with nobody asked.
4. The card-change effect clears the print itself, not only the verdict: a
   print matched against one membership number must not ride another.
5. Nothing clears only `printCheck` and leaves `print` standing, which is the
   exact shape of the original bug.

THE PLANT: put `setPrintCheck(null)` back in place of the clear, which is
what "fix the stale message" looks like when the message is treated as the
bug. The message goes; the template still rides the next claim.

    python -E qa/a-print-does-not-outlive-its-claim.py [--plant]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

CLEARS = "theClaimEventIsOver"

PLANT_FROM = """  useEffect(() => { theClaimEventIsOver(); },
            // eslint-disable-next-line react-hooks/exhaustive-deps
            [aidScheme, aidMember, aidDep, patient?.id]);"""
PLANT_TO = """  useEffect(() => { setPrintCheck(null); },
            // eslint-disable-next-line react-hooks/exhaustive-deps
            [aidScheme, aidMember, aidDep, patient?.id]);"""


def _body_of(text: str, name: str) -> str:
    """The source of one function in the component, brace-matched.

    Read rather than regexed past the first line: the question this guard
    asks is what a function DOES, and a check that only looked at its
    signature would pass on an empty one.
    """
    start = text.index(f"function {name}(")
    opened = text.index("{", start)
    depth = 0
    for i in range(opened, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[opened:i + 1]
    raise AssertionError(f"{name} does not close")


def main() -> int:
    text = SOURCE.read_text(encoding="utf-8")
    bad: list[str] = []

    # ---- 1. the clear exists and drops all four --------------------------
    if f"function {CLEARS}(" not in text:
        print(f"  there is no {CLEARS}(), so nothing ends a claim event.")
        print("\nFAILED: 1 problem(s).")
        return 1

    clearing = _body_of(text, CLEARS)
    for setter, what in (
            ("setPrint(null)", "the template in hand"),
            ("setPrintCheck(null)", "the funder's verdict"),
            ("setNoPrint(false)", "the decision to go without a print"),
            ("setRecaptureWants(false)", "a recapture waiting on the reader")):
        if setter not in clearing:
            bad.append(f"{CLEARS} does not drop {what} ({setter}), so it "
                       "survives into the next claim event.")

    # ---- 2. every place a claim event ends calls it ----------------------
    for where in ("newScript",):
        if CLEARS not in _body_of(text, where):
            bad.append(f"{where} does not end the claim event, so a print "
                       "taken for one script is still in hand for the next.")

    # ---- 3. the finish path clears AND restores --------------------------
    #
    # The optimistic clear and the `done:` restore are inside one long
    # function, so this reads the file around the snapshot rather than a
    # brace-matched body: what matters is that all three facts are named in
    # the snapshot and put back, and that the clear is called between them.
    snapshot = re.search(r"const before = \{(.+?)\n    \};", text, re.S)
    if not snapshot:
        bad.append("the finish path's `before` snapshot could not be found, "
                   "so this guard cannot tell whether the print is kept.")
    else:
        kept = snapshot.group(1)
        for field in ("print", "printCheck", "noPrint"):
            if not re.search(rf"\b{field}\b", kept):
                bad.append(
                    f"the finish snapshot does not keep `{field}`, so a "
                    "dispensing that is REFUSED loses it and the retry goes "
                    "on the funder's bypass with nobody asked.")
        after = text[snapshot.end():]
        # The `done:` CALLBACK, not the word: the clear's own comment says
        # "put back by `done:` below", and matching that would end the window
        # one line before the call it is looking for.
        callback = re.search(r"\n\s+done: \(", after)
        if CLEARS not in after[:callback.start() if callback else len(after)]:
            bad.append("the finish path does not end the claim event when it "
                       "sends, so the print is still on the console while "
                       "the dispenser starts the next patient.")
        for setter in ("setPrint(before.print)",
                       "setPrintCheck(before.printCheck)",
                       "setNoPrint(before.noPrint)"):
            if setter not in text:
                bad.append(f"a refused dispensing does not restore the "
                           f"print ({setter}).")

    # ---- 4. nothing clears the verdict alone -----------------------------
    #
    # THE ORIGINAL BUG'S EXACT SHAPE. `setPrintCheck(null)` on its own reads
    # as a fix for the stale message and leaves the template riding the next
    # claim. It is legitimate in exactly two places - the two bypass controls,
    # which set `setPrint(null)` on the line above it - so those are the only
    # ones allowed.
    for hit in re.finditer(r"setPrintCheck\(null\)", text):
        window = text[max(0, hit.start() - 220):hit.start()]
        if "setPrint(null)" in window or f"function {CLEARS}(" in window:
            continue
        line = text[:hit.start()].count("\n") + 1
        bad.append(
            f"line {line}: setPrintCheck(null) with no setPrint(null) beside "
            "it. That clears the message and leaves the template, which is "
            "the bug this guard exists for.")

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  a print, its verdict and a bypass decision end with the claim.")
    print("  a refused attempt keeps them, because it was not a claim event.")
    print("\nok")
    return 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        original = SOURCE.read_text(encoding="utf-8")
        if PLANT_FROM not in original:
            print("the plant's anchor is no longer in the source; "
                  "the guard cannot prove itself.")
            raise SystemExit(2)
        try:
            SOURCE.write_text(original.replace(PLANT_FROM, PLANT_TO, 1),
                              encoding="utf-8")
            code = main()
        finally:
            SOURCE.write_text(original, encoding="utf-8")
        if code == 0:
            print("\nTHE PLANT PASSED, so the guard proves nothing.")
            raise SystemExit(1)
        print("\nthe plant was caught, as it must be.")
        raise SystemExit(0)
    raise SystemExit(main())
