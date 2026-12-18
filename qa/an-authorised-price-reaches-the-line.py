"""A price somebody put a code in for is the price that is charged.

WHAT HAPPENED

A dispenser set six prices on a script for a funder rehearsal, each one through
the step-up dialog, each one recorded as a PriceOverride row with their name
against it. The sale fourteen seconds later charged the catalogue's prices. Not
one of the six reached the line.

RX261100028, 10 November 2026. Prednisolone authorised at 2.50 and sold at
0.0345. Ciprofloxacin authorised at 10.00 and sold at 0.1425. A cannula at
30.00, sold at 0.30. Voltaren at 90.00, sold at 0.90. Chlorpromazine at 10.00,
sold at 0.195. Five PriceOverride rows with no `prescription_item_id` and no
`used_at` - approvals granted, spent, and dropped on the floor.

WHY

There are two doors into the server for an authorised price and there was a gap
between them. A script the console CREATES carries the authorisation ids in its
own payload. A script that already exists takes them one at a time from
`setLinePrice`, which only posts when the line on screen knows its server id.

A dispensing that fails writes the script anyway - deliberately, so a retry does
not spend a second Rx number - and nothing then told the console which script it
had just made. Its lines still had no `item_id`, so every price set after that
failure went through the dialog, was approved, was recorded, and was left
behind. Then the retry took the "this script already exists" branch, which
fetches it and sends no prices at all.

WHAT THIS GUARDS

  THE RECONCILIATION EXISTS AND RUNS BEFORE STOCK MOVES. Every authorisation
  the screen is holding is put on the script's own lines before the dispense
  call, not after it and not only on the path that creates the script.

  A REFUSAL STOPS THE DISPENSING. The alternative is to carry on and charge the
  shelf price, which is the failure above wearing a caught exception.

  THE CREATE PATH STILL CARRIES THEM. The reconciliation is a second door, not
  a replacement for the first.

  THE SERVER STILL ALLOWS AN AUTHORISATION TO BE RE-SENT TO THE SAME SCRIPT.
  `_hand_set_price` and `_hand_set_claim` refuse an approval already spent on
  ANOTHER script and must keep allowing one spent on this one - a draft is saved
  by replacing its items, and the reconciliation re-sends on every attempt. Make
  that rule strict and every ordinary dispensing fails with "already been used".

Run:  python qa/an-authorised-price-reaches-the-line.py [--plant]
"""
from __future__ import annotations

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DISPENSE = os.path.join(ROOT, "frontend", "src", "pages", "Dispense.tsx")
ROUTER = os.path.join(ROOT, "backend", "app", "routers",
                      "prescriptions_router.py")


def read(path: str) -> str:
    return io.open(path, encoding="utf-8").read()


def before_the_dispensing(body: str) -> str:
    """`dispenseTheScript` up to the call that moves the stock.

    Sliced rather than searched whole, because a 8,700 line page mentions the
    word `carryTheOverrides` in its own documentation and a guard satisfied by
    a comment guards nothing. What matters is that the call stands between the
    script being resolved and the medicine leaving the shelf.
    """
    start = body.find("async function dispenseTheScript(")
    if start < 0:
        return ""
    end = body.find("/api/prescriptions/${rx.id}/dispense", start)
    return body[start:end] if end > start else ""


def the_reconciliation(body: str) -> str:
    """`carryTheOverrides` itself, to the end of its body."""
    start = body.find("async function carryTheOverrides(")
    if start < 0:
        return ""
    end = body.find("\n  }\n", start)
    return body[start:end] if end > start else body[start:]


def faults() -> list[str]:
    said: list[str] = []

    dispense = read(DISPENSE)
    run = before_the_dispensing(dispense)
    if not run:
        said.append(
            "`dispenseTheScript` could not be read, so nothing here can say "
            "whether an authorised price reaches the line it was approved for.")
        return said

    if "carryTheOverrides(" not in run:
        said.append(
            "Nothing puts the screen's authorised prices on the script before "
            "it is dispensed. A price set after a failed dispensing has no "
            "`item_id` to post to and the retry path sends none, so the "
            "approval is spent and the patient is charged the shelf price.")

    body = the_reconciliation(dispense)
    if not body:
        said.append(
            "`carryTheOverrides` is gone. It is the only thing that puts an "
            "approval onto a script the console did not create in this "
            "attempt.")
    else:
        if "/price" not in body:
            said.append(
                "`carryTheOverrides` does not send the hand-set PRICE. That is "
                "the figure the till charges the patient.")
        if "/claim" not in body:
            said.append(
                "`carryTheOverrides` does not send the hand-set CLAIM amount. "
                "The scheme is then asked for the cover rule's figure and the "
                "shortfall somebody agreed at the counter moves.")
        if "throw" not in body:
            said.append(
                "`carryTheOverrides` swallows a refusal. A price that could "
                "not be put on the script and a dispensing that goes ahead "
                "anyway is the original fault with an exception handler on "
                "top: the shelf price is charged and nobody is told.")
        if "productId" in body and "line.product.id" not in body:
            said.append(
                "`carryTheOverrides` matches lines by something other than the "
                "product. The script's item ids are replaced wholesale every "
                "time a draft is saved, so anything else is matching on ids "
                "that no longer exist.")

    # The first door, which this is a second door to and not a replacement for.
    for field in ("price_override_id: i.priceOverrideId",
                  "claim_override_id: i.claimOverrideId"):
        if dispense.count(field) < 2:
            said.append(
                "The script-creating path no longer sends `%s`. It is the only "
                "thing carrying an approval onto a script's lines at the "
                "moment they are written." % field.split(":")[0])

    # ---- and the server rule the whole reconciliation depends on --------
    #
    # THIS ASKED FOR A LINE OF SOURCE AND HAS BEEN MOVED TO ASK FOR THE RULE.
    #
    # It required the literal `held.prescription_id != rx_id` inside each
    # function. That text WAS the rule when this was written, and then the
    # rule had to change: refusing on "a different script" also refused an
    # approval whose line had never been dispensed, so a claim the funder
    # turned down could not be put on a new script without a supervisor
    # typing the same code again (see
    # `an-authorisation-is-spent-when-the-medicine-goes-out`). The comparison
    # moved into `_already_spent`, inverted, and this guard failed a correct
    # change - which is `a-guard-on-a-proxy-is-not-a-guard` exactly.
    #
    # What matters here is unchanged and is what is asked for: BOTH doors go
    # through one decision, and that decision still lets a script re-send an
    # approval to its own line. The behaviour itself is proved by calling the
    # function, in the guard named above; this stays static because the rest
    # of this file is.
    router = read(ROUTER)
    for guard in ("def _hand_set_price", "def _hand_set_claim"):
        start = router.find(guard)
        if start < 0:
            said.append("`%s` is gone from the prescriptions router."
                        % guard.split()[-1])
            continue
        body = router[start:router.find("\n\n\n", start)]
        if "_already_spent(" not in body:
            said.append(
                "`%s` no longer asks `_already_spent` whether the "
                "authorisation was used. The two doors must reach one "
                "decision, or a price accepted at the counter is refused in "
                "the dispensary." % guard.split()[-1])

    spent = router[router.find("def _already_spent"):]
    spent = spent[:spent.find("\n\n\n")]
    if "held.prescription_id == rx_id" not in spent:
        said.append(
            "`_already_spent` no longer lets an authorisation be re-sent to "
            "the script it is already on. A draft is saved by replacing its "
            "items and the reconciliation re-sends on every attempt, so every "
            "ordinary dispensing would now fail with \"already been used\".")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  an authorised price reaches the line it was approved for")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    ok = True

    def planted(path: str, old: str, new: str, word: str, what: str) -> bool:
        body = read(path)
        if old not in body:
            print("%-40s COULD NOT PLANT" % what)
            return False
        io.open(path, "w", encoding="utf-8", newline="").write(
            body.replace(old, new, 1))
        try:
            caught = [s for s in faults() if word in s]
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-40s %s" % (what, "seen" if caught else "MISSED"))
        return bool(caught)

    # The reconciliation taken out of the dispensing: today's fault exactly.
    ok = planted(
        DISPENSE,
        "      await carryTheOverrides(rx, items);\n",
        "",
        "shelf price", "no reconciliation before dispensing") and ok

    # A refusal swallowed, which looks like it works until somebody checks a
    # till receipt against an authorisation.
    ok = planted(
        DISPENSE,
        "    if (refused.length) {\n      throw new Said(",
        "    if (refused.length) {\n      void (",
        "swallows a refusal", "a refused authorisation ignored") and ok

    # The first door closed.
    ok = planted(
        DISPENSE,
        "            price_override_id: i.priceOverrideId ?? null,\n"
        "            claim_override_id: i.claimOverrideId ?? null,\n",
        "",
        "price_override_id", "the create path no longer carries them") and ok

    # The server rule made strict, which breaks every ordinary dispensing.
    ok = planted(
        ROUTER,
        "        if held is not None and (rx_id is None or held.prescription_id != rx_id):\n"
        "            raise HTTPException(status_code=409,\n"
        "                                detail=\"That price authorisation has already been used.\")",
        "        if held is not None:\n"
        "            raise HTTPException(status_code=409,\n"
        "                                detail=\"That price authorisation has already been used.\")",
        "already been used", "re-sending to the same script refused") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
