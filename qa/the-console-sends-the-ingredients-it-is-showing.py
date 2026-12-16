# -*- coding: utf-8 -*-
"""Every path that writes a script sends how its lines are billed.

WHAT WENT WRONG, AND WHY NO GUARD SAW IT

Billing a combination as its two ingredients was built end to end. The console
let a dispenser pick the parts and drew "Billed to the aid as 2 ingredients
instead of AMLOTEL" on the line. `prescriptions_router._bill_as_components`
wrote the rows. `claim_switch.lines` sent the parts' codes. A guard -
`a-combination-billed-as-its-parts-asks-for-the-same-money` - proved the split
cannot change the claim total.

And it had never once reached a funder. Measured on production, 16 December
2026: **nought `claim_components` rows in the whole database.**

`Dispense.tsx` builds the prescription-item payload in three places - the
re-open mapper, the draft save, and the one call every ordinary dispensing
makes, which captures a script and finishes it in a single step. Two of the
three carried `components`. The third did not, and the third is the one that
bills. The server reads a missing list exactly as it reads an empty one -
"bill this line as itself" - so there was no error, no warning and nothing on
any screen. A dispenser did the work, the line showed as split, and the claim
went out under the combination's own code.

The code it went out under is the other half of the story: this pharmacy's own
catalogue number 12956, which First Mutual do not publish. That claim was
refused and the member telephoned the aid, who said they had been sent a code
for a drug they could not identify. They had.

WHY A SOURCE GUARD AND NOT A BEHAVIOUR ONE

The existing guard builds `ClaimComponent` rows itself and then checks the
claim - so it agreed, correctly and uselessly, with a product that could not
create one. See `a-fixture-that-sets-the-end-state-proves-nothing`. The defect
was a field missing from one object literal, and the only thing that can see
that is something reading the source for all three.

Run: python qa/the-console-sends-the-ingredients-it-is-showing.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

#: The line that marks an object literal as a prescription-item payload. Every
#: one of the three carries it, and nothing else in the file does.
MARKER = "claim_override_id: i.claimOverrideId ?? null,"

#: What the server needs in order to know the line is billed as its parts.
NEEDED = "components:"


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _rest_of_the_object(text: str, at: int) -> str:
    """From inside an object literal, the source up to the brace that ends it."""
    depth = 1
    i = at
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[at:i]
        i += 1
    return text[at:]


def faults() -> list[str]:
    out: list[str] = []
    if not CONSOLE.exists():
        return [f"{CONSOLE} is not there"]
    text = _read(CONSOLE)

    found = []
    start = 0
    while True:
        at = text.find(MARKER, start)
        if at < 0:
            break
        found.append(at + len(MARKER))
        start = at + len(MARKER)

    # THE COUNT IS PART OF THE RULE. If somebody adds a fourth payload builder
    # this guard must see it, and if the marker line is reworded it must say so
    # rather than passing on nought payloads found.
    if len(found) < 2:
        out.append(f"only {len(found)} prescription-item payloads found in "
                   f"Dispense.tsx - the marker {MARKER!r} has been reworded, so "
                   f"this guard is reading nothing")

    for at in found:
        body = _rest_of_the_object(text, at)
        if NEEDED not in body:
            line = text[:at].count("\n") + 1
            out.append(
                f"the prescription-item payload at Dispense.tsx:{line} does not "
                f"send {NEEDED!r}. The server reads a missing list as 'bill this "
                f"line as itself', so a line the dispenser split is claimed "
                f"under the combination's own code and nothing says so.")

    # AND THE SERVER STILL HAS TO READ IT. A payload that sends the field to an
    # endpoint that ignores it is the same bug one layer down.
    # BOTH CALLERS, NOT ONE. A script is built on one path and altered on
    # another, and the two blocks that create a `PrescriptionItem` are
    # near-identical copies - which is how this bug happened one layer up.
    # Checking that the call appears AT ALL passed while one of the two had
    # been emptied, which is the half nobody runs until a pharmacy does.
    router = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
    hands_it_over = _read(router).count(
        "_bill_as_components(db, line, item.components, user)")
    if hands_it_over < 2:
        out.append(f"prescriptions_router hands item.components to "
                   f"_bill_as_components on {hands_it_over} of its two script "
                   f"paths, so on the other one the field the console sends is "
                   f"dropped on arrival")

    schema = ROOT / "backend" / "app" / "schemas.py"
    if 'components: List["ClaimComponentIn"] = []' not in _read(schema):
        out.append("PrescriptionItemIn no longer accepts components, so the "
                   "console's field is discarded by validation before any "
                   "handler sees it")

    return out


#: path, what to break, what to break it into, the name of the mistake,
#: and what the guard must say about it.
PLANTS = [
    #: THE BUG ITSELF, PUT BACK. The field is taken out of the payload the
    #: counter builds when it captures a script and finishes it in one step -
    #: which is what every ordinary dispensing does, and which is exactly the
    #: state production was in until 16 December 2026. The indentation tells
    #: the two payloads apart: twelve spaces at the counter, eight in the save.
    #: THE NEEDLE FOLLOWED THE CODE AND THIS GUARD DID NOT.
    #:
    #: The counter's payload was inlined when this was written; it shares one
    #: `tableAsLines` mapper with the new-script payload now, so the twelve
    #: spaces of indentation this plant quoted stopped existing and it printed
    #: CANNOT PLANT - proving nothing, to nobody, unless somebody ran --plant
    #: and read it. Found by `_plants-that-cannot-be-planted`, which exists
    #: because this is the third time.
    #:
    #: The tail is part of the needle: the draft-save payload below is
    #: identical for three lines and parts company on the fourth, and a
    #: planter that demands one match needs the line that tells them apart.
    (CONSOLE,
     """        components: (i.components ?? []).map((c) => ({
          product_id: c.product_id, quantity: c.quantity, amount: c.amount,
        })),
      }));""",
     "      }));",
     "the dispensing path stops sending the ingredients again",
     "does not send"),
    (CONSOLE,
     """        components: (i.components ?? []).map((c) => ({
          product_id: c.product_id, quantity: c.quantity, amount: c.amount,
        })),
      })),
    };""",
     """      })),
    };""",
     "the draft save stops carrying them, so re-opening a script loses the split",
     "does not send"),
    (CONSOLE, MARKER, "claim_override: i.claimOverrideId ?? null,",
     "the marker is reworded and the guard quietly reads nothing",
     "has been reworded"),
    (ROOT / "backend" / "app" / "routers" / "prescriptions_router.py",
     "_bill_as_components(db, line, item.components, user)",
     "_bill_as_components(db, line, [], user)",
     "the endpoint takes the field and throws it away",
     "dropped on arrival"),
    (ROOT / "backend" / "app" / "schemas.py",
     'components: List["ClaimComponentIn"] = []',
     'components_: List["ClaimComponentIn"] = []',
     "the schema stops accepting the field the console sends",
     "discarded by validation"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        # THE REPO IS LF IN GIT AND CHECKED OUT WITH NATIVE ENDINGS, so a
        # multi-line needle written here with "\n" matches nothing in a file
        # on disk with "\r\n" - and a plant that cannot be placed reads as a
        # guard that does not work.
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            # A FRESH PROCESS, because this one has already read the file and
            # a guard that re-checks its own memory proves nothing.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: every path that writes a script sends how its lines are "
              "billed, and the server still reads the field.")
    raise SystemExit(1 if problems else 0)
