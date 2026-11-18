"""The till can price what it sells and record which money it took.

    python qa/a-till-settles-what-it-took.py
    python qa/a-till-settles-what-it-took.py --plant

WHAT THIS IS ABOUT

Two complaints from the counter, both of which turned out to be the till being
allowed less than the dispensary beside it.

A PRICE THE PERSON TAKING THE MONEY MAY NOT SET.

`script.price_set` listed admin, pharmacist and manager as approvers and its
own comment ended "A cashier is still not on the list" - on the reasoning that
a cashier under pressure from a customer should not decide a discount alone.
The reasoning is sound and the outcome was not. At a single-till shop the
cashier IS the person in the room, so the rule produced no second signature
there; it produced a queue, a telephone call to somebody out of the building,
and the price being settled off-system. "A price nobody can be named against
is a price nobody set" is what that action exists to prevent, and refusing the
only person present was causing it.

What is kept instead of the role bar: every override writes a `PriceOverride`
naming who asked, who approved, both prices, the reason and the script; a sale
line may quote no price except from that row; the code is still asked for, so
the row is signed; and anything over a hundred times the shelf price is
refused as a misplaced decimal point.

A CARD THE TILL COULD ONLY RECORD IN ONE CURRENCY.

In the fast path - one payment, not the split panel - cash got an amount
tendered, mobile money got a currency control of its own, and a card got the
slip fields and nothing else. `payment_method: "card"` carries no currency, so
a card swiped in ZWG at a USD-based till was recorded in USD, and the merchant
statement could not be reconciled against the day's takings. The split panel
has always been able to say which money; the fast path, which is what a busy
till actually uses, could not.

WHAT IS CHECKED

  * the cashier is an approver of `script.price_set`, and the action still
    exists under that name - it is what both `POS.tsx` and `Dispense.tsx` ask
    for by name.
  * the typo bar survives. It is the only numeric limit on a hand-set price
    and it is now the only thing standing between a slip of the keyboard and
    a patient billed two thousand dollars.
  * the till's card panel offers a currency, and
  * what it offers reaches the sale. A control that sets state nothing sends
    is worse than no control: the cashier answers the question and the answer
    is dropped.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STEPUP = ROOT / "backend" / "app" / "services" / "stepup.py"
TILL = ROOT / "frontend" / "src" / "pages" / "POS.tsx"
ROUTE = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"


def faults() -> list[str]:
    bad: list[str] = []
    for f in (STEPUP, TILL, ROUTE):
        if not f.exists():
            return [f"`{f.name}` is gone, so nothing here can be judged."]
    stepup = STEPUP.read_text(encoding="utf-8", errors="replace")
    till = TILL.read_text(encoding="utf-8", errors="replace")
    route = ROUTE.read_text(encoding="utf-8", errors="replace")

    # ---- the price ------------------------------------------------------
    block = re.search(r'key="script\.price_set"[\s\S]{0,4000}?'
                      r'approvers=\((?P<who>[^)]*)\)', stepup)
    if not block:
        bad.append(
            "`script.price_set` has no registered approvers any more. Both "
            "the till and the dispensary ask for that action by name, so "
            "either the key was renamed and those two screens now ask for "
            "something nobody registered, or the action is gone.")
    elif "cashier" not in block.group("who"):
        bad.append(
            "A cashier may not approve `script.price_set`, so the person "
            "taking the money cannot change a price at their own till. At a "
            "single-till shop that is nobody present, and the outcome is not "
            "a second signature - it is the price being settled off-system "
            "with no record at all, which is what this action exists to stop.")

    if "hundred times the shelf price" not in route:
        bad.append(
            "The hundred-times-the-shelf-price bar is gone from "
            "`set_a_price`. With the role bar relaxed it is the only numeric "
            "check left between a misplaced decimal point and a patient "
            "billed a thousand times the price of a packet.")

    # ---- the currency ---------------------------------------------------
    if "currency" not in till[till.find("const EMPTY_CARD"):
                              till.find("const EMPTY_CARD") + 400]:
        bad.append(
            "The till's card slip holds no currency, so a card swiped in "
            "another currency is recorded in the base one and the merchant "
            "statement cannot be reconciled against the takings.")

    sent = re.search(r'method: "card", currency_code: [\s\S]{0,200}?amount',
                     till)
    if not sent:
        bad.append(
            "Nothing sends the card's currency to the server. "
            "`payment_method` carries no currency of its own, so a figure "
            "sent without a tender line is a figure recorded in base - and a "
            "control whose answer is dropped is worse than no control.")
    elif "cardTenders" not in till or "...(cardTenders ?" not in till:
        bad.append(
            "A card tender line is built and never put on the request body. "
            "The cashier answers which money it was and the sale is written "
            "without it.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   the till may set a price and may say which money it took")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Put the cashier back off the approvers list, and prove this notices."""
    was = STEPUP.read_bytes()
    # WITHIN ONE LINE, because this file is CRLF and a pattern spanning a
    # newline silently matches nothing - the plant then reports "could not
    # find" and a guard that cannot plant has not been proved.
    broken = was.replace(b'"manager", "cashier")', b'"manager")', 1)
    if broken == was:
        print("PLANT could not find the price_set approvers to narrow.")
        return 1
    try:
        STEPUP.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        STEPUP.write_bytes(was)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
