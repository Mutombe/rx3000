"""A sale, start to finish, without the mouse.

    python qa/the-till-is-worked-from-the-keyboard.py
    python qa/the-till-is-worked-from-the-keyboard.py --plant

WHAT THIS IS ABOUT

The dispensary is worked from the keyboard: type into a row and the search
starts, arrow down, Enter, and the chain carries on to the end of the script.
The till had most of the same parts and two holes in the chain, and a chain
with a hole in it is not a chain - the hand goes to the mouse at that point and
stays there.

  * The basket rows are not fields. A cashier who clicked one - to read a
    line, to see what the customer is pointing at - left the keyboard pointing
    at nothing, and the next pack over the scanner typed its barcode into the
    void. The only sign was that nothing happened.
  * `till-tendered` took no Enter. Search, pick, quantity, price, money - and
    at the last field of the last step, a reach for the mouse.

Asked for from the counter: "just like the flow of focus fields in the
dispensary, we should also have it in the till, from search, keyboard
selection, quantity editing, price overide, tendered, etc and she should be
able to press enter if done and be able to execute".

WHAT IS CHECKED, link by link

  1. a bare character typed at the till reaches the search box, and keeps the
     character that started it.
  2. that handler stands aside for fields, buttons, dialogs and modifiers -
     stealing Space from a button, or a letter from an open dialog, breaks
     more than it fixes.
  3. Enter on an empty search box with goods on the counter goes to the money.
  4. Enter on the tendered amount completes the sale.
  5. a quantity hands the keyboard back to the search box, and so does a
     price.

It reads the source rather than driving a browser, because this is the guard
that has to run in a second on every change to the till. The chain itself was
driven end to end in a real browser when it was built.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
POS = ROOT / "frontend" / "src" / "pages" / "POS.tsx"


def faults() -> list[str]:
    if not POS.exists():
        return ["`POS.tsx` is gone, so nothing here can be judged."]
    pos = POS.read_text(encoding="utf-8", errors="replace")
    bad: list[str] = []

    # 1 + 2 -- typing anywhere reaches the box, carefully.
    hand = re.search(r"function toTheBox\([\s\S]*?\n    \}", pos)
    if hand is None:
        bad.append(
            "Nothing carries a bare keystroke to the search box. A cashier "
            "who clicked a basket row is then typing into nothing, and the "
            "next pack over the scanner goes nowhere with no sign that it "
            "did.")
    else:
        body = hand.group(0)
        for needed, why in (
            ("setScan", "the character that started the typing is dropped, so "
                        "every word typed this way loses its first letter"),
            ("modal-backdrop", "it steals keys from an open dialog, which is a "
                               "conversation of its own"),
            ("ctrlKey", "it swallows Ctrl combinations that belong to the "
                        "application and the browser"),
            ("button", "it steals Space and Enter from buttons and links, "
                       "where those keys mean press"),
        ):
            if needed not in body:
                bad.append(f"The type-anywhere handler has no `{needed}`, so "
                           f"{why}.")

    # 3 -- the end of the basket.
    if not re.search(r"Enter\"\s*&&\s*!scan\.trim\(\)\s*&&\s*cart\.length",
                     pos):
        bad.append(
            "Enter on an empty search box no longer reaches the money, so the "
            "cashier who has stopped putting things in the basket has to find "
            "the payment button with the mouse.")

    # 4 -- and the last field of the last step.
    tender = re.search(r"id=\"till-tendered\"[\s\S]{0,1400}?/>", pos)
    if tender is None:
        bad.append("The tendered amount field is gone.")
    elif not re.search(r"onKeyDown[\s\S]{0,300}?Enter[\s\S]{0,300}?completeSale",
                       tender.group(0)):
        bad.append(
            "Enter on the tendered amount does nothing. That is the last "
            "field of the last step, so a flow that was entirely keyboard up "
            "to that point ends with a reach for the mouse.")

    # 5 -- the keyboard comes back.
    # 1800, not 900: the explanation of why the keyboard goes back sits
    # between the id and the onChange, and a window measured against code
    # alone cuts the comment's own subject out of the search.
    qty = re.search(r"id=\{`till-qty-\$\{l\.product\.id\}`\}[\s\S]{0,1800}?onChange",
                    pos)
    if qty is None or "scanRef.current?.focus()" not in qty.group(0):
        bad.append(
            "A quantity does not hand the keyboard back to the search box, so "
            "the line after this one has to be started with the mouse.")
    price = re.search(r"async function commitPrice\([\s\S]*?\n  \}", pos)
    if price is None or "scanRef.current?.focus()" not in price.group(0):
        bad.append(
            "A hand-set price does not hand the keyboard back, so the chain "
            "stops at the one line somebody had to stop and think about.")

    # And the row stays out of the dialog's business.
    cell = re.search(r"<td className=\"actions\">[\s\S]*?</td>", pos)
    if cell and re.search(r">\s*Part\s*</button>", cell.group(0)):
        bad.append(
            "`Part` is back on the awaiting-payment row. Taking some of it is "
            "the payment dialog's business - it is the screen where the amount "
            "is typed, and it is where the cashier finds out that forty of the "
            "sixty is all there is.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   the till is worked from the keyboard, search to money")
        return 0
    print(f"\nFAIL  {len(bad)} break(s) in the keyboard chain\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Take the Enter off the tendered field and prove this notices.

    The dangerous direction: every other link still works, so the till feels
    fine until the last keystroke of every sale.
    """
    was = POS.read_text(encoding="utf-8", newline="")
    hit = re.search(r"(id=\"till-tendered\"[\s\S]{0,1400}?)"
                    r"onKeyDown=\{\(e\) => \{[\s\S]{0,300}?completeSale\(\);"
                    r"\r?\n\s*\}\}", was)
    if hit is None:
        print("PLANT could not find the tendered field's Enter.")
        return 1
    broken = was[:hit.start()] + hit.group(1) + was[hit.end():]
    try:
        POS.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the last "
                  "keystroke doing nothing")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "tendered amount" in line:
                print("   " + line.strip()[:140])
                break
        return 0
    finally:
        POS.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
