"""Nothing rounds a shortfall before the claim has been adjudicated.

WHAT WENT WRONG. The dispensary raised its rounding dialog inside the submit
path, BEFORE the claim was sent. The figure it offered was this screen's own
estimate of the patient's share, from the scheme's levy and co-payment rules.
A pharmacist chose a round number for a shortfall that did not exist yet, told
the patient, and was informed afterwards - by `rounding_said` - that the
funder had left a figure too far from it for the rounding to stand.

A shortfall is what is left AFTER the funder answers. So:

  paid in full   no shortfall, no dialog
  already round  7.40 wants nothing done to it, no dialog
  a shortfall    the dialog, on the SERVER's figure, from the claim result

The guard reads the page rather than running it, because the condition is a
position in a function: the test that matters is which side of the dispense
the dialog is raised on, and that is a textual fact.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"


def faults() -> list[str]:
    bad: list[str] = []
    src = PAGE.read_text(encoding="utf-8", errors="replace")

    # The estimate must not be what is rounded. `dueNow` is the pre-claim
    # figure; it may not reach the dialog.
    if re.search(r"setRound\w*\(\s*Math\.round\(dueNow", src):
        bad.append("The rounding dialog is opened on `dueNow`, which is this "
                   "screen's estimate before the claim has been sent. Round "
                   "the funder's own figure, from the claim result.")

    # The answer must not travel with the dispense any more: that is the shape
    # that forced the question to be asked early.
    if re.search(r"round_to:\s*\w", src):
        bad.append("The dispense payload still carries `round_to`, so the "
                   "figure has to be chosen before the claim goes out - which "
                   "is the fault itself, not a detail of it.")

    # It must be raised from the claim result, and only on a real shortfall.
    if "setRoundFor(" not in src:
        bad.append("Nothing raises the rounding dialog from the claim result.")
    else:
        # The call has to sit after the server's figure is known. `owed` is
        # that figure; the guard checks they are in the same branch.
        where = src.index("setRoundFor({")
        window = src[max(0, where - 1400):where]
        if "owed" not in window:
            bad.append("The rounding dialog is raised somewhere that does not "
                       "have the server's `owed` figure in hand, so it cannot "
                       "be rounding the funder's answer.")
        if "roundLimit > 0" not in window:
            bad.append("The dialog is raised without checking the pharmacy "
                       "has set a limit, so it appears where no rounding is "
                       "permitted at all.")
        # WHOLE UNITS, NOT TEN CENTS. This asked for `% 10` when it was
        # written, and that was the wrong unit: it skipped the dialog on 7.40,
        # 2.10 and 15.50, which are most shortfalls, and the counter reported
        # it as "only showing up sometimes". There are no coins in circulation
        # where this runs - the setting's own note says somebody has to decide
        # between 7.40 and 7.00 - so a round ten cents is not a figure a
        # drawer can make. A whole unit is. See
        # qa/the-rounding-dialog-opens-on-a-figure-no-drawer-can-make.py,
        # which also holds this against the server's own `choices()`.
        if "% 100 !== 0" not in window:
            bad.append("The dialog is raised on a figure that is already a "
                       "whole unit, which a drawer can make - a keystroke a "
                       "day for nothing. Or it is back to asking about ten "
                       "cents, which no drawer here can make anyway.")

    # AND THE ANSWER HAS TO REACH THE ROUTE THAT APPLIES IT.
    #
    # It was posted to `/api/sales/{id}/rounding`, which no router serves - the
    # route is under the till's own prefix. So the dialog was asked at the
    # right moment, on the right figure, and the answer 404d: `sale.rounding`
    # stayed at zero and the till asked for the exact cents the claim left,
    # which is the figure this whole dialog exists to replace. Checked here
    # because this guard is about the rounding arriving, and asking it
    # correctly of nobody is the same outcome as not asking.
    if "/api/pos/sales/${saleId}/rounding" not in src:
        bad.append("The rounding is not posted to "
                   "`/api/pos/sales/{id}/rounding`. That is the only route "
                   "that writes it to the sale; anything else 404s and the "
                   "till asks for the unrounded figure.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   the shortfall is rounded after the funder answers, "
              "and only when there is one")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Ask before the claim again, and prove this notices."""
    # IN BYTES. Read as text and written back, every CRLF in the page lands as
    # LF and the plant leaves a ten-thousand-line diff behind as its souvenir.
    was = PAGE.read_bytes()
    ANCHOR = b"if (roundLimit > 0 && owed > 0.005"
    if was.count(ANCHOR) != 1:
        print(f"PLANT CANNOT BE SET - the anchor appears {was.count(ANCHOR)} "
              f"times in {PAGE.name}, so nothing would be broken and a pass "
              f"here would mean nothing")
        return 1
    try:
        PAGE.write_bytes(
            # RE-ANCHORED, and the old anchor was a lesson. It read
            # `if (roundLimit > 0 && Math.round(owed * 100) % 10 !== 0` - one
            # string spanning what is now two lines with `owed > 0.005`
            # between them. `.replace` of a string that is not there changes
            # nothing and raises nothing, so the plant planted no fault, the
            # guard failed for an unrelated reason, and this printed "plant
            # caught". A plant that cannot find its anchor must be loud.
            was.replace(b"if (roundLimit > 0 && owed > 0.005",
                        b"if (owed > 0.005", 1))
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        PAGE.write_bytes(was)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
