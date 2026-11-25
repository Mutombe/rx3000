# -*- coding: utf-8 -*-
"""After a dispensing, the rounding dialog opens on any figure that is not a
whole unit — and the server always has something to offer when it does.

WHAT WAS REPORTED

"the modal for rounding is not showing up after dispensary" — and then, which
is the whole diagnosis: "its only showing up sometimes".

WHY SOMETIMES

The caller in `Dispense.tsx` asked whether the figure was already a multiple
of TEN CENTS and skipped the dialog if it was:

    Math.round(owed * 100) % 10 !== 0

So 7.40, 2.10 and 15.50 never opened it. Only an odd figure like 7.43 did.
Those skipped ones are most shortfalls.

Ten cents is the wrong unit here, and the setting's own note says so: "there
are no coins in circulation here, so somebody has to decide between 7.40 and
7.00". A figure being a round ten cents means nothing to a drawer that holds
no coins. The limit is sized for the same fact — "a dollar covers rounding
down to the whole dollar, which is the common one".

So the question is whether the figure is a WHOLE UNIT. It now is.

THE SECOND HALF, WHICH IS WHY THIS GUARD IS WORTH A FILE

The dialog does not decide what may be offered — `RoundToTill` asks
/api/pos/rounding and renders what comes back. The test in the caller only
decides whether to ask at all, and the fault was that it had become a second,
stricter copy of the server's rule. Two copies of one rule drift, and the
drift is invisible: a dialog that does not open looks like a dialog that had
nothing to say.

So this guard holds the two together. For every figure from 0.01 to 60.00 at
the default limit it asserts that whenever the caller WOULD open the dialog,
`rounding.choices()` has at least one figure to put in it. A dialog that opens
empty is the opposite failure and just as bad.

    python -E qa/the-rounding-dialog-opens-on-a-figure-no-drawer-can-make.py
    python -E qa/the-rounding-dialog-opens-on-a-figure-no-drawer-can-make.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
DISPENSE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def opens_at(cents: int, modulus: int) -> bool:
    """What the caller's own test says, in cents."""
    return cents % modulus != 0


def sweep() -> None:
    print("The rounding dialog opens on a figure no drawer can make")
    from app.services.rounding import DEFAULT_LIMIT, STEPS, choices

    front = DISPENSE.read_text(encoding="utf-8", errors="replace")

    # ---- 1. the caller asks about whole units --------------------------
    gate = re.search(r"if \(roundLimit > 0 && owed > 0\.005\s*\n\s*"
                     r"&& Math\.round\(owed \* 100\) % (\d+) !== 0 && made\?\.id\)",
                     front)
    report(gate is not None, "the dispensing's rounding gate can be read")
    modulus = int(gate.group(1)) if gate else 0
    report(modulus == 100,
           f"it asks whether the figure is a whole unit, not a round ten "
           f"cents (modulus {modulus})")

    # ---- 2. the common shortfalls open it ------------------------------
    #
    # Named one by one because these are the ones that were reported, and a
    # count would not say which.
    for amount in (7.40, 2.10, 15.50, 0.50):
        report(opens_at(round(amount * 100), modulus or 10),
               f"a shortfall of {amount:.2f} opens it")
    report(not opens_at(700, modulus or 10),
           "and a whole 7.00, which a drawer can make, does not")

    # ---- 3. it never opens with nothing to offer -----------------------
    #
    # The caller's rule and the server's `choices()` are two halves of one
    # decision, in two languages. This is the join.
    empty = [c for c in range(1, 6001)
             if opens_at(c, modulus or 10) and not choices(c / 100, DEFAULT_LIMIT)]
    report(not empty,
           "across every figure from 0.01 to 60.00 at the default limit, the "
           "dialog never opens with nothing to put in it"
           + (f" ({len(empty)} do, first {empty[0] / 100:.2f})" if empty else ""))

    # ---- 4. and the offers are real ------------------------------------
    offered = [o["figure"] for o in choices(7.40, DEFAULT_LIMIT)]
    report(7.00 in offered,
           f"7.40 can be rounded to 7.00, the case the setting is written "
           f"about (offers {', '.join(f'{f:.2f}' for f in offered)})")
    # A WHOLE UNIT IS ON THE LIST, which is the thing this ever meant. It
    # used to assert that a whole unit was the LARGEST step, and that was a
    # proxy that stopped being true the day a five-unit step was added for
    # the note people actually carry. What the caller's `% 100` gate needs is
    # that the unit it asks about is a step the server can offer - a coarser
    # step above it offers more, never less, and check 3 above is the real
    # join: it proves the dialog never opens with nothing to put in it.
    # ---- 5. up and down are bounded separately -------------------------
    #
    # THEY ARE NOT THE SAME RISK. Rounding DOWN is the pharmacy giving money
    # away: nobody in the transaction objects and nothing on the screen is
    # wrong afterwards, which is exactly why a tight bound is the only thing
    # that finds it. Rounding UP asks the patient for more, in front of the
    # patient, who can say no - and the counter needs room for it when a
    # shelf price has moved. Asked for: "the guys are supposed to round her
    # $25 to 31... we need a good rounding up gap please".
    from app.services.rounding import DEFAULT_UP
    report(DEFAULT_UP > DEFAULT_LIMIT,
           f"the counter may round up further ({DEFAULT_UP:.2f}) than down "
           f"({DEFAULT_LIMIT:.2f}), because only one of those directions can "
           f"be done without the patient noticing")
    # 25.00 to 31.00 is the case from the counter: a six-unit move up.
    far_up = choices(25.00, DEFAULT_LIMIT, DEFAULT_UP)
    report(all(row["move"] >= -DEFAULT_LIMIT - 0.005 for row in far_up),
           "and nothing offered on a 25.00 bill goes further down than the "
           "downward limit, whatever the upward one is")
    report(abs(31.00 - 25.00) <= DEFAULT_UP + 0.005,
           f"31.00 is reachable from 25.00 by hand, which it was not when "
           f"one limit governed both directions")
    # The money-giveaway direction must not have widened with it.
    wide = [row for row in choices(7.37, DEFAULT_LIMIT, DEFAULT_UP)
            if row["move"] < -DEFAULT_LIMIT - 0.005]
    report(not wide,
           "a wider upward gap did not widen the downward one: nothing "
           "below the limit is offered on 7.37"
           + (f" ({wide[0]['figure']:.2f} is)" if wide else ""))

    report(1.00 in STEPS,
           "a whole unit is among the steps, which is why it is the unit "
           "the caller asks about")


PLANTS = [
    (DISPENSE,
     "&& Math.round(owed * 100) % 100 !== 0 && made?.id) {",
     "&& Math.round(owed * 100) % 10 !== 0 && made?.id) {",
     "the gate goes back to ten cents and the common shortfalls stop asking"),
    (DISPENSE,
     "if (roundLimit > 0 && owed > 0.005",
     "if (roundLimit > 0 && owed > 99999.005",
     "the dialog is switched off for every figure a counter ever sees"),
    (ROOT / "backend" / "app" / "services" / "rounding.py",
     "DEFAULT_UP = 10.00",
     "DEFAULT_UP = 1.00",
     "the upward gap collapses back onto the downward one, so a counter "
     "cannot round 25.00 up to 31.00 when a shelf price has moved"),
    (ROOT / "backend" / "app" / "services" / "rounding.py",
     "            if abs(figure - amount) > (up if way == \"up\" else cap) + 0.005:",
     "            if abs(figure - amount) > max(up, cap) + 0.005:",
     "the wider upward gap is applied DOWNWARDS too, so the till offers to "
     "give away ten units where the pharmacy allows one"),
    (ROOT / "backend" / "app" / "services" / "rounding.py",
     "STEPS = (5.00, 1.00, 0.50, 0.10)",
     "STEPS = (0.10,)",
     "the server stops offering whole units, so the dialog opens on figures "
     "it has nothing to say about"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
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
