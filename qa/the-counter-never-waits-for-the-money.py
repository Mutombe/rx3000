"""The till clears the basket on the keystroke, and opens in two requests.

    python -E qa/the-counter-never-waits-for-the-money.py
    python -E qa/the-counter-never-waits-for-the-money.py --plant

WHY THIS EXISTS

A till is a queue, and the two places it can stop being one are both in
`pages/POS.tsx`:

  WHEN THE MONEY IS TAKEN. The basket clears on the keystroke and the sale
  goes into the tray - named while it runs, saying what happened when it
  lands, the receipt printing by itself, and on a refusal handing the basket
  back exactly as it was. `completeSale` must therefore not await the posting:
  one `await` in front of it puts the cashier back in front of a spinner for
  as long as a hosted database in another city takes to write a sale, its
  lines, its tenders and its stock movements. At a counter with four people in
  it that is the whole cost of the software.

  WHEN THE SCREEN OPENS. The till asked for eleven things on arrival, each
  costing its own TLS leg, its own six middleware layers, its own signed-in
  user read and its own transaction. Seven of them are now two combined reads:
  `/api/pos/opening` for what this till IS, `/api/pos/counter` for what is on
  it - and the second of those runs again every twenty seconds, per till, all
  day, so going back to four requests there is a regression that grows with
  the number of tills in the shop.

Neither property shows up in a screenshot and neither can fail a type check,
so both are read off the source. The alternative is finding out from a
pharmacy.
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
POS = ROOT / "frontend" / "src" / "pages" / "POS.tsx"

#: The reads that are now part of a combined one. The till must not ask for
#: any of these on its own: each is a round trip's worth of asking for a
#: fraction of a round trip's worth of answer.
FOLDED_IN = [
    ('"/api/currency"', "the pharmacy's currencies", "/api/pos/opening"),
    ('"/api/settings/stock.adjust_threshold"', "the adjustment ceiling",
     "/api/pos/opening"),
    ('"/api/pos/sales/waiting"', "the shape of the whole waiting list",
     "/api/pos/counter"),
    ('"/api/deliveries/out-sales"', "which bags a driver is out with",
     "/api/pos/counter"),
    ('"/api/pos/sales?status=paid&limit=1"', "whatever was settled last",
     "/api/pos/counter"),
]


def body_of(source: str, name: str) -> str:
    """The text of one top-level `function name(` in a .tsx file.

    Braces counted rather than parsed: there is no TypeScript parser here, and
    the alternative - a regex to the next `function` - stops at the first
    nested one and has silently measured half a body before.
    """
    start = source.index(f"function {name}(")
    i = source.index("{", start)
    depth, j = 0, i
    while j < len(source):
        if source[j] == "{":
            depth += 1
        elif source[j] == "}":
            depth -= 1
            if depth == 0:
                return source[i:j + 1]
        j += 1
    raise AssertionError(f"{name} has no closing brace")


def faults() -> list[str]:
    bad: list[str] = []
    src = POS.read_text(encoding="utf-8")

    # ----- the keystroke -------------------------------------------------
    take = body_of(src, "completeSale")
    if re.search(r"\basync\s+function\s+completeSale\s*\(", src):
        bad.append("completeSale is async, so the keystroke can be made to "
                   "wait on the network")
    if re.search(r"\bawait\b", take):
        bad.append("completeSale awaits something. The basket has to clear on "
                   "the keystroke; whatever is awaited belongs in the tray's "
                   "`run`")
    cleared = take.find("clearTheCounter()")
    trayed = take.find("doing.run(")
    if cleared < 0:
        bad.append("completeSale never calls clearTheCounter(), so the basket "
                   "is not released on the keystroke")
    if trayed < 0:
        bad.append("completeSale does not hand the sale to `doing.run`, so "
                   "nothing is in the tray and the screen is waiting")
    if cleared >= 0 and trayed >= 0 and cleared > trayed:
        bad.append("completeSale clears the counter AFTER handing the sale to "
                   "the tray, so the basket is still on screen while the "
                   "money is being taken")
    # A refusal has to hand the basket back, or the fast path is a way to lose
    # what somebody just scanned.
    if trayed >= 0 and "undo:" not in take[trayed:]:
        bad.append("the tray is given no `undo`, so a refused sale loses the "
                   "basket, the customer and the tender")
    if trayed >= 0 and "setCart(before.cart)" not in take[trayed:]:
        bad.append("the tray's `undo` does not put the basket back")

    # ----- the opening ---------------------------------------------------
    for needle, what, instead in FOLDED_IN:
        if needle in src:
            bad.append(f"the till still asks for {what} on its own "
                       f"({needle}); it rides on {instead}")
    for combined in ('"/api/pos/opening"', '"/api/pos/counter"'):
        if combined not in src:
            bad.append(f"the till does not use {combined}, so it is back to "
                       "a request a part")

    # ----- and each part keeps the fallback it had on its own -----------
    #
    # Four requests meant three could answer while one did not, and each had
    # its own documented fallback. One request can throw all of that away: a
    # fault in the driver list emptying the list of bags awaiting payment
    # reads, on a till, as "nobody owes anything" - and the sale sits
    # unsettled all day. The server names the parts it could not read in
    # `unavailable`; the screen has to READ that name rather than treat an
    # empty answer as an answer.
    counter = body_of(src, "loadPending")
    for part in ("pending", "last_paid", "waiting", "out_with"):
        if f'lost.includes("{part}")' not in counter:
            bad.append(f"loadPending does not check whether `{part}` could be "
                       "read, so a part the server refused is drawn as though "
                       "it were empty")
    for part in ("currency", "drawer", "adjust_threshold"):
        if f'lost.includes("{part}")' not in src:
            bad.append(f"the opening read does not check whether `{part}` "
                       "could be read")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print("FAIL the counter waits")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   the basket clears on the keystroke and the sale goes to the "
          "tray,\n     and the till opens on two combined reads rather than "
          "nine")
    return 0


PLANTS = {
    # THE ONE THAT MATTERS: the cashier back in front of a spinner.
    "the keystroke waiting for the sale to be written": (
        "    clearTheCounter();\n    doing.run({",
        "    clearTheCounter();\n    await ringItUp(before);\n    doing.run({"),
    "the basket still on screen while the money is taken": (
        "    clearTheCounter();\n    doing.run({",
        "    doing.run({"),
    "a refused sale losing the basket": (
        "      undo: () => {\n        setCart(before.cart);",
        "      undoNot: () => {\n        void before;"),
    "the currencies asked for on their own again": (
        'api.get<TillOpening>("/api/pos/opening")',
        'api.get<TillOpening>("/api/currency")'),
    # An empty answer taken for an answer: the one that makes a till say
    # nobody owes anything while fourteen bags wait.
    "a refused list drawn as an empty one": (
        'if (lost.includes("pending")) {',
        "if (false) {"),
    "a figure that could not be read printed as nought": (
        'setWaiting(lost.includes("waiting") ? null : all.waiting);',
        "setWaiting(all.waiting);"),
    "the counter read split back into four": (
        'api.get<OnTheCounter>("/api/pos/counter"',
        'api.get<OnTheCounter>("/api/pos/sales/waiting"'),
}


def plant() -> int:
    missed = []
    for name, (old, new) in PLANTS.items():
        original = POS.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            POS.write_text(text.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            POS.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
