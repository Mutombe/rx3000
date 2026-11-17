"""The till asks for the cash before it bills, not after.

WHY THIS EXISTS

A cashier who left the tendered amount blank was told by the SERVER, which
means she found out after the press, with the customer in front of her, in a
sentence about amounts that reads as the sale being refused rather than a
note about a field. The screen knew the whole time.

Three things have to hold, and each of them fails quietly.

  1. THE QUESTION IS ASKED BEFORE ANYTHING IS SENT. A check placed after the
     request is a check that does nothing: the server has already answered.

  2. IT IS ASKED ABOVE THE OFFLINE BRANCH. `completeSale` returns into
     `checkoutOffline` when the line is down, so a check below that line is
     skipped in exactly the case where it matters most - the sale goes into
     the queue, a blank amount replays as nought, the server refuses the
     whole sale for being short, and that lands minutes or hours after the
     customer has walked out with the goods.

  3. THE FIELD IT MOVES THE CURSOR TO EXISTS. The warning ends by focusing
     `till-tendered`. `getElementById` on an id nothing carries returns null,
     the optional call swallows it, and the cashier reads a sentence about a
     field with no idea which one - with nothing on screen having moved. The
     pack-expiry warning beside it focuses a real id, which is why it works.

WHY THIS IS READ AND NOT RUN

The function is a closure inside a 3,000-line component over `payable`,
`tendered`, `splitMode` and `payMethod`. Rendering the whole till to assert
an ordering would test the harness more than the code. What goes wrong here
is ordering and a missing id, and both are visible in the source - so that
is what is checked, by position rather than by eye.
"""
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
TILL = HERE.parent / "frontend" / "src" / "pages" / "POS.tsx"


def _complete_sale(text: str) -> str:
    """The body of `completeSale`, to the start of the next declaration."""
    start = text.index("function completeSale()")
    rest = text[start:]
    # The next top-level declaration in the component, at two spaces.
    stop = re.search(r"\n  (?:async )?function [a-zA-Z]", rest[10:])
    return rest[: stop.start() + 10] if stop else rest


def faults() -> list[str]:
    bad = []
    text = TILL.read_text(encoding="utf-8")

    if "function tenderProblem()" not in text:
        bad.append("The till has no `tenderProblem`, so nothing asks about "
                   "the cash before the sale is billed.")
        return bad

    body = _complete_sale(text)
    asked = body.find("tenderProblem()")
    if asked < 0:
        bad.append("`tenderProblem` exists and `completeSale` never calls "
                   "it, so the cashier still finds out from the server.")
        return bad

    offline = body.find("checkoutOffline()")
    if offline >= 0 and asked > offline:
        bad.append("The cash is asked about BELOW the offline branch, so a "
                   "sale rung up with the line down skips the check "
                   "entirely. It replays as nought tendered and is refused "
                   "after the customer has gone.")

    # Whatever actually sends the sale. Both paths post, so the first post
    # in the body is the line this has to sit above.
    sends = min([n for n in (body.find("api.post"), body.find("createSale("))
                 if n >= 0] or [-1])
    if sends >= 0 and asked > sends:
        bad.append("The cash is asked about after the sale has already been "
                   "sent, which is the same as not asking: the server has "
                   "answered by then.")

    # And the cursor has to land somewhere real.
    focused = re.findall(r'getElementById\("([^"]+)"\)', body)
    for where in focused:
        if where.startswith("till-pack-"):
            continue                       # built per line, checked elsewhere
        if f'id="{where}"' not in text:
            bad.append(f"The warning moves the cursor to {where!r} and "
                       "nothing on the page carries that id, so the cashier "
                       "reads a sentence about a field and nothing moves.")

    # The sentence has to name the act, not the arithmetic. "Amount tendered
    # is less than the amount due" was the old refusal and is the thing this
    # replaces; a message that says only that teaches nothing.
    problem = text[text.index("function tenderProblem()"):][:1800]
    if "part payment" not in problem:
        bad.append("The short-cash message does not mention a part payment, "
                   "which is the thing a cashier holding twenty of "
                   "fifty-seven actually needs to be told to do.")
    return bad


def report(bad) -> int:
    if not bad:
        print("ok   the till asks for the cash before it bills, above the "
              "offline branch, and the cursor lands on a real field")
        return 0
    for line in bad:
        print("FAIL " + line)
    return 1


def plant() -> int:
    """Move the check below the offline branch, in a fresh process."""
    before = TILL.read_text(encoding="utf-8")
    check = '''    const cash = tenderProblem();
    if (cash) {
      toast.warn(cash);
      window.setTimeout(
        () => document.getElementById("till-tendered")?.focus(), 40);
      return;
    }
    if (!online) return checkoutOffline();'''
    moved = '''    if (!online) return checkoutOffline();
    const cash = tenderProblem();
    if (cash) {
      toast.warn(cash);
      window.setTimeout(
        () => document.getElementById("till-tendered")?.focus(), 40);
      return;
    }'''
    if check not in before:
        print("PLANT NOT APPLIED - the check this plants against has moved")
        return 1
    TILL.write_text(before.replace(check, moved, 1), encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(HERE.parent))
    finally:
        TILL.write_text(before, encoding="utf-8")
    if done.returncode == 0:
        print("PLANT NOT CAUGHT - the check sat below the offline branch and "
              "nothing complained")
        return 1
    first = [ln for ln in (done.stdout or "").splitlines()
             if ln.startswith("FAIL")]
    print("plant caught:")
    print("   " + (first[0] if first else (done.stdout or "").strip()[:300]))
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
