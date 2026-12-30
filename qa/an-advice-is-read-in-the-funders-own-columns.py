"""A remittance advice is read in whatever columns the funder prints.

WHAT WENT WRONG, AND IT WAS MONEY.

`advice_pdf` assumed six money columns - claimed, accepted, previously paid,
pay to you, pay to member, tax. A CIMAS statement prints SEVEN: there is a
SHORTFALL column between accepted and previously paid. Every figure after the
second was therefore read one place to the left.

On a real advice paying 3,827.25 that meant:

    Pay To You  1,219.20  ->  read into `paid_to_member`
    Shortfall       75.80  ->  read into `previously_paid`
    `amount_paid`            ->  0.00, on every line

So the system believed the funder had sent nothing. Nothing settled, every
claim stayed outstanding, and the shortfall a pharmacy chases was recorded as
money already received.

AND THE CHECK THAT SHOULD HAVE CAUGHT IT WAS INERT. `adds_up` compares what
was read against the funder's own stated total, and returns True when there
is no stated total to compare against. Neither wording it looked for appears
on a CIMAS statement, so `stated_total` was None and the guard the import
route's docstring promises - "refused where it does not add up" - never fired
on this layout at all.

THE FIX IS TO READ THE HEADINGS. The layout is taken off the document's own
column headings rather than assumed, so a funder that prints a column this
has never seen still parses, and one that prints them in another order is
read in that order.

THE FIXTURE HERE IS INVENTED. The advice this was found on carries three
patients' names and their membership numbers. The LAYOUT is what matters and
the layout is reproduced exactly; the people are not real.

    python -E qa/an-advice-is-read-in-the-funders-own-columns.py [--plant]
"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend/app/services/advice_pdf.py"
sys.path.insert(0, str(ROOT / "backend"))

fails: list[str] = []

#: A seven-column advice, in the shape a CIMAS statement arrives in. Invented
#: people, real layout - including the Shortfall column that caused this.
SEVEN = """
A MEDICAL AID SOCIETY
270822 A PHARMACY
Ref: 99000001
Claims Remittance Advice
Provider
Date of payment run
14101866 / 1017381
08/12/2026
Treatment
Date
Invoice
Number
Claim
Number
Code
Code Description
Qty
Claimed
Amount
Accepted
Amount
Shortfall
Amount
Previously
Paid
Pay To
You
Pay To
Member
Tax
Amount
Reason
Treatment Details: Member : MX SAMPLE ONE (10000001) Patient : MX SAMPLE ONE
28/11/2026 33015 10894236 7291 30 1,295.00 1,219.20 75.80 0.00 1,219.20 0.00 0.00 6
28/11/2026 33015 10894236 7278 30 350.00 350.00 0.00 0.00 350.00 0.00 0.00
Treatment Details: Member : MX SAMPLE TWO (10000002) Patient : MX SAMPLE TWO
23/11/2026 40893 10863999 20205 9 2,248.05 2,248.05 0.00 0.00 2,248.05 0.00 0.00
Statement Totals
3,893.05
3,817.25
75.80
0.00
3,817.25
0.00
0.00
Provider Balances
Opening Balance
0.00
   Claims Processed
3,817.25
   Payment (Ref. 2015103) of 3817.25 paid into account ******1879 on 10/12/2026
-3,817.25
Reasons explained
Reason
Description
6 Amount claimed exceeds tariff amount
"""

#: The older six-column shape, which must keep reading exactly as it did.
SIX = """
B MEDICAL AID
Ref: 99000002
Treatment Date Invoice Claimed Amount Accepted Amount Previously Paid
Pay To You Pay To Member Tax Amount Reason
Treatment Details: Member : MX SAMPLE THREE (10000003) Patient : MX SAMPLE THREE
01/12/2026 55001 100.00 90.00 0.00 90.00 0.00 0.00
Claims Processed, Due to you 90.00
"""


def main() -> int:
    from app.services import advice_pdf                            # noqa: E402

    # ---- the seven-column advice -------------------------------------
    cols = advice_pdf.money_columns(SEVEN)
    if "shortfall" not in cols:
        fails.append(f"the Shortfall column was not read off the headings; "
                     f"columns came back as {cols}")
    a = advice_pdf.read(SEVEN)
    if len(a.lines) != 3:
        fails.append(f"{len(a.lines)} line(s) read of 3")
        return _say()

    first = a.lines[0]
    if first["amount_paid"] != 1219.20:
        fails.append(
            f"the first line was paid {first['amount_paid']} and the advice "
            f"says 1,219.20 under Pay To You. 0.00 means the columns were "
            f"read one place to the left and the funder looks to have sent "
            f"nothing")
    if first["shortfall"] != 75.80:
        fails.append(f"the shortfall read {first['shortfall']} and should be "
                     f"75.80 - it is the figure a pharmacy chases")
    if first["previously_paid"] != 0.00:
        fails.append(f"previously paid read {first['previously_paid']}; the "
                     f"shortfall is landing in it")
    if first["paid_to_member"] != 0.00:
        fails.append(f"paid to member read {first['paid_to_member']}; the "
                     f"money paid to the PHARMACY is landing in it")

    if abs(a.parsed_total - 3817.25) > 0.01:
        fails.append(f"the advice totals {a.parsed_total} and pays 3,817.25")

    # ---- and the check can actually fire ------------------------------
    if a.stated_total is None:
        fails.append("no stated total was found, so `adds_up` has nothing to "
                     "compare against and returns True for any misreading - "
                     "which is how this went unnoticed")
    elif abs(a.stated_total - 3817.25) > 0.01:
        fails.append(f"the stated total read {a.stated_total} of 3,817.25")
    if not a.adds_up:
        fails.append("a correctly read advice was reported as not adding up")

    # IT MUST ALSO SAY NO. A guard that only ever agrees is not a guard.
    broken = SEVEN.replace("2,248.05 2,248.05 0.00 0.00 2,248.05",
                           "2,248.05 2,248.05 0.00 0.00 1,000.00")
    if advice_pdf.read(broken).adds_up:
        fails.append("an advice whose lines do not reach its own total was "
                     "reported as adding up")

    # ---- the six-column shape still reads ----------------------------
    b = advice_pdf.read(SIX)
    if not b.lines:
        fails.append("the older six-column advice stopped parsing entirely")
    elif b.lines[0]["amount_paid"] != 90.00:
        fails.append(f"a six-column advice now pays "
                     f"{b.lines[0]['amount_paid']} of 90.00 - reading the "
                     f"headings has broken the shape that worked")
    return _say()


def _say() -> int:
    if fails:
        print("an advice is not read in the funder's own columns:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok the columns are read off the advice's own headings, a seven-"
          "column")
    print("   statement pays what it says, and the total is checked rather "
          "than assumed")
    return 0


def plant() -> int:
    """Assume six columns again."""
    was = SERVICE.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace("    columns = money_columns(text)",
                          "    columns = DEFAULT_COLUMNS", 1)
    if broken == text:
        print("plant could not be set", file=sys.stderr)
        return 1
    try:
        SERVICE.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        SERVICE.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: six columns were assumed again and the "
              "guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
