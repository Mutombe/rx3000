"""A dispensing nobody claimed for ends on a result, not on an absence.

    python qa/a-cash-script-gets-a-result-too.py
    python qa/a-cash-script-gets-a-result-too.py --plant

WHAT HAPPENED.

A dispensing that raised a claim ended on `ClaimCapture`: the funder's
answer, the money, the lines, and every act belonging to a claim gathered in
the console's own working area. A dispensing paid for with cash, a card,
mobile money or an account ended on a ONE-LINE BAR with four small buttons
squeezed into a row that ellipsises.

    "you also told me that you'd put a results page for dispensaries done for
    any other payment that is not medical aid, i'm still not seeing it, we
    even discussed that it will have options to attach the script,
    non-dispense, claim form and other options, WHY AM I NOT SEEING IT, THE
    DEFAULT RESULT PAGE SEEMS TO BE OF THE RECENT MEDICAL AID CLAIM RESULT"

Two faults, and the second one explains the last sentence. The server raised a
claim whenever the PATIENT had a medical aid on file, whatever the dispenser
chose at Finish - so a cash script came back carrying a claim and the console
quite correctly drew the claim result. That half is guarded by
`a-refused-claim-does-not-eat-the-shelf.py`; this one guards the screen.

WHAT IS CHECKED

  1. `HandedOver` exists and the console draws it in the same area as
     `ClaimCapture`, from the same `cap-*` classes - two results for the two
     ways a dispensing is paid for must differ in what they SAY, not in how
     they are built.
  2. It is drawn only where there is no claim. A claim whose capture could not
     be read must not land on a screen that says no scheme was billed.
  3. All of the things asked for by name are offered while the result is up:
     the labels, attaching the script, the claim form, non-dispense, and taking
     the payment.

     THEY MOVED, AND THIS CHECK MOVED WITH THEM RATHER THAN BEING RELAXED.
     Four of them were small underlined buttons inside the result's own footer
     sentence. Asked for from the counter:

         "do you remember wherer you put buttons like [Reverse, Attach File]
         in the claim result page ? that where you should put these buttons
         too in the non-medial aid dispensing result page [Labels, Attach
         Script, Claim form, Non-Dispense], they should be bottom buttons like
         the claim result's bottom buttons"

     So they are `btn secondary` in the console's own bottom row now, which is
     where the claim result's Reverse and Attach script already were and where
     every commit on this screen has always been. What may not change is that
     they are OFFERED while this result is on screen - so the region searched
     is the result panel PLUS the row the console draws for this result, and
     nothing else. Finding "Attach script" in the CLAIM result's row would
     prove nothing about a cash script.
  4. Non-dispense goes through `NotDispensed`, which is the audited route that
     removes the dispensing, puts the stock back and writes a ScriptChange -
     not a flag set from the screen.
  5. The one-line bar is not drawn beside it. The same facts twice, with the
     second copy ellipsised, is what the result replaced.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
PANEL = SRC / "components" / "HandedOver.tsx"
CONSOLE = SRC / "pages" / "Dispense.tsx"
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"


def the_console_row(console: str) -> str:
    """The bottom row the console draws WHILE THE CASH RESULT IS UP.

    Sliced rather than searched whole, and that is the point of it: the claim
    result has a row of its own a few lines above with an Attach script button
    on it, so searching the file would pass whatever this screen offered.

    FROM `disp-commit-row` AND NOT FROM THE FIRST MATCHING GATE. The same
    condition appears twice - once where `HandedOver` itself is drawn, once
    where this row is - and the first version of this helper took the earlier
    one. Its region was the two result renders, which contain a `setDonePaper`
    in the panel's own `onClear`, so the check reported two of the five acts
    missing and found a third that is not a button at all. Anchoring on the row
    means the region is the row.
    """
    at = console.find("disp-commit-row")
    if at < 0:
        return ""
    gate = re.search(
        r"\) : !capture && doneSale && !doneSale\.claim\s*\r?\n"
        r"\s*&& items\.length === 0 \? \(", console[at:])
    if not gate:
        return ""
    rest = console[at + gate.end():]
    shut = re.search(r"\r?\n\s*\) : \(", rest)
    return rest[:shut.start()] if shut else rest


def faults() -> list[str]:
    bad: list[str] = []
    if not PANEL.exists():
        return ["`HandedOver.tsx` is gone, so a cash dispensing has no result "
                "screen at all."]
    panel = PANEL.read_text(encoding="utf-8", errors="replace")
    console = CONSOLE.read_text(encoding="utf-8", errors="replace")
    router = ROUTER.read_text(encoding="utf-8", errors="replace")

    # 1 -- drawn in the console's working area, as a sibling of the claim result.
    where = console.find("<HandedOver")
    if where < 0:
        bad.append(
            "The console never draws `HandedOver`, so a cash dispensing still "
            "ends on the one-line bar - which is the whole complaint.")
    if "cap-head" not in panel or "cap-clear" not in panel:
        bad.append(
            "The result no longer uses the claim result's own classes, so the "
            "two screens a dispenser sees after the two kinds of dispensing "
            "are built differently and will drift apart.")

    # 2 -- never for a dispensing that has a claim.
    gate = console[max(0, where - 1600):where] if where >= 0 else ""
    if where >= 0 and not re.search(r"!doneSale\.claim", gate):
        bad.append(
            "`HandedOver` is drawn without checking that there is no claim. A "
            "claim whose capture could not be read would then land on a "
            "screen that states no scheme was billed, which is false and is "
            "the kind of false a pharmacy argues with a funder from.")

    # 3 -- everything asked for by name, in the result or in the row the
    #      console draws for it. See the docstring: the region is deliberately
    #      narrow, because the claim result's own row is a few lines away and
    #      carries an Attach script button of its own.
    row = the_console_row(console)
    if not row:
        bad.append(
            "The console draws no bottom row of its own for this result, so "
            "either the gate has changed shape or the acts have gone back "
            "inside the panel. Either way this check can no longer tell "
            "whether a dispenser is offered them, which is worse than a "
            "failure.")
    offered = panel + row
    for needle, what in (
        ("setReprintRx", "printing the labels again"),
        ("setDonePaper", "attaching the script"),
        ("setCancelBag", "non-dispense"),
        ("printClaimForm", "the claim form"),
        ("settle=", "taking the payment"),
    ):
        if needle not in offered:
            bad.append(
                f"Neither the result nor the console's row for it offers "
                f"{what}. It was asked for by name, and the counter is the "
                f"only moment it is any use - the paper is in hand and the "
                f"patient is still standing there.")
    # AND IT IS THE RESULT'S ROW, NOT THE SCRIPT'S. The console lends its one
    # action row to whatever is in the working area. Finding the script's own
    # commits in here would mean the slice has run past the branch and into
    # the ordinary one - so the acts might be offered beside Finish, on a
    # script that has not gone out, where Not dispensed would withdraw a bag
    # that does not exist.
    for stray in ("openFinish", "saveDraft", "releaseHold"):
        if stray in row:
            bad.append(
                f"The row drawn for this result also carries `{stray}`, which "
                f"belongs to a script still being built. Either the branch has "
                f"run into the ordinary one or the two rows have been merged, "
                f"and a result is not a script.")

    # 4 -- non-dispense through the audited route.
    if "not_dispensed" in panel + console and "NotDispensed" not in console:
        bad.append(
            "The screen sets a not-dispensed flag itself instead of going "
            "through `NotDispensed`. That route removes the dispensing, puts "
            "the stock back in its own batches, takes the line off the bill "
            "and writes a ScriptChange naming who and why. A flag does none "
            "of it.")
    if "/for-sale/" not in router:
        bad.append(
            "`GET /api/dispensing/for-sale/{sale_id}` is gone, so the result "
            "has invoice lines and no dispensing ids - and non-dispense works "
            "on one dispensing at a time, so nothing on it can be cancelled.")

    # 5 -- not the same facts twice.
    bar = re.search(r"\{items\.length === 0 && doneSale && !capture([^?]*)\?", console)
    if bar and "doneSale.claim" not in bar.group(1):
        bad.append(
            "The one-line bar is drawn for every dispensing with no capture, "
            "which now includes every one that ends on `HandedOver`. That is "
            "the result and then the same facts again underneath it, with the "
            "second copy squeezed into a line that ellipsises.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a cash dispensing ends on a result of its own")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with the dispensing result\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Draw the result without checking for a claim.

    The quiet one: every cash script still looks right. Only a claim whose
    capture would not load lands on a screen telling the dispenser that no
    scheme was billed for a dispensing that billed one.
    """
    was = CONSOLE.read_text(encoding="utf-8", newline="")
    nl = "\r\n" if "\r\n" in was else "\n"
    good = ("              ) : !capture && doneSale && !doneSale.claim" + nl
            + "                  && items.length === 0 ? (")
    if good not in was:
        print("PLANT could not find the gate to break.")
        return 1
    broken = was.replace(
        good,
        "              ) : !capture && doneSale" + nl
        + "                  && items.length === 0 ? (", 1)
    try:
        CONSOLE.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - a claim can land on the cash result")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "no claim" in line:
                print("   " + line.strip()[:140])
                break
        return 0
    finally:
        CONSOLE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
