"""A refused dispensing gives its Rx number back, and the shelf is checked first.

TWO FAULTS, ONE WASTED COUNTER.

A script is written and then dispensed as two calls, and the number is taken
by the first. So a refusal in the second left a numbered, undispensed script
behind. The dispenser - whose intention has not changed - pressed Dispense
again with the same medicines on screen and was told the lines do not belong
to that script. They were doing paperwork about a number they never chose and
could not free, in front of a patient, for a dispensing that never happened.

And the commonest reason for that refusal was a line the shelf could not
cover, discovered by `take_stock` from INSIDE the dispense - after the
compliance record, the scanning, the initials, the counselling and the claim
decision. A shelf figure is knowable the moment a line is added.

So: the shelf is asked about before Finish, and a refusal hands the number
back. `helpers.next_number` reads the highest issued number rather than
counting rows, which is what makes handing it back safe.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
RX = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
DISP = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"


def faults() -> list[str]:
    bad: list[str] = []
    page = PAGE.read_text(encoding="utf-8", errors="replace")
    rx = RX.read_text(encoding="utf-8", errors="replace")
    disp = DISP.read_text(encoding="utf-8", errors="replace")

    # The shelf is asked about before Finish, and Finish says so.
    if "/api/dispensing/stock-check" not in page:
        bad.append("The console never asks what the shelf holds, so a line "
                   "with no stock is discovered by the server at Finish - "
                   "after the scanning, the initials and the counselling.")
    if "stock-check" not in disp:
        bad.append("There is no stock-check route for the console to ask.")
    if "shortStock.length" not in page:
        bad.append("`blockedBecause` does not look at the shelf, so Finish "
                   "is pressable on a line the branch cannot supply.")

    # The number goes back, through a route that refuses to throw away records.
    if "/unused" not in rx:
        bad.append("There is no route to give an Rx number back, so a failed "
                   "dispensing keeps it for ever.")
    else:
        where = rx.index('"/prescriptions/{rx_id}/unused"')
        body = rx[where:where + 4200]
        for must, why in (
            ("Dispensing", "medicine already gone out"),
            ("Sale", "a sale raised against it"),
            ("Claim", "a claim raised on it"),
        ):
            if must not in body:
                bad.append(f"The /unused route does not check for {why}, so "
                           f"it could delete a record rather than a scrap.")
    if "/unused" not in page:
        bad.append("The console never calls /unused, so the number is still "
                   "kept when a dispensing is refused.")
    if not re.search(r"remember\(null\)", page):
        bad.append("The console gives the number back without un-remembering "
                   "the script, so the next press dispenses a row that has "
                   "been deleted.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   the shelf is checked before Finish, and a refusal keeps "
              "no number")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Keep the number again, and prove this notices."""
    was = PAGE.read_text(encoding="utf-8", errors="replace")
    try:
        PAGE.write_text(was.replace("remember(null);", "/* kept */;", 1),
                        encoding="utf-8")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        PAGE.write_text(was, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
