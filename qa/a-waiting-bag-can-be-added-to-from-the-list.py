"""A feature with no way in is not a feature.

    python qa/a-waiting-bag-can-be-added-to-from-the-list.py
    python qa/a-waiting-bag-can-be-added-to-from-the-list.py --plant

WHAT THIS IS ABOUT

The till has always been able to put goods onto a bag that is already waiting
to be paid for. `addingTo`, the bar across the top of the till that names the
bag, `addToWaitingBag`, the commit button that changes to "Add to RX…" - all
of it was written, all of it worked, and the only way to reach it was a URL
with `?add=<id>` in it. Nothing on any screen set that parameter.

So a cashier with a dispensary shortfall to collect AND a bar of chocolate to
ring up had no way to say so. They searched the script, found the right bag in
the till's own search, and were offered one thing to do with it: settle it on
its own. Two sales, two slips, one customer. Reported from the counter in
exactly those words - "why did you not just put a button that does exactly
that in the awaiting payment lists".

A capability the software has and the person at the counter cannot reach is
indistinguishable from one that was never built, and it is worse than that: it
reads as the software refusing.

AND THE ROW DOES NOT ASK A QUESTION THE NEXT SCREEN ASKS AGAIN

The same row carried `Cash`, `Card` and `Mobile`, which opened the SAME dialog
with a different method pre-chosen - and that dialog offers every method as a
control of its own. Three buttons wide enough to read is what pushed `Round`
off the right-hand edge of a 1280-wide screen, where it rendered as a cut-off
"R". One `Pay` says the same thing and leaves the room.

WHAT IS CHECKED

  * the awaiting-payment row has a way to add to the bag, and it is a control
    rather than a URL somebody has to know.
  * `startAdding` goes through the URL parameter, so the one effect that
    refuses an already-settled bag stays the only way in.
  * the row does not carry a button per payment method.
  * the till's own script search offers it too, because that is where somebody
    holding a script number actually looks.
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

    # ---- there is a way in -------------------------------------------------
    if "function startAdding(" not in pos:
        bad.append(
            "`startAdding` is gone, so putting goods onto a waiting bag is "
            "reachable only by typing `?add=` into the address bar - which is "
            "the state this guard exists to end.")
    else:
        body = re.search(r"function startAdding\([\s\S]*?\n  \}", pos)
        inside = body.group(0) if body else ""
        if "setParams(" not in inside:
            bad.append(
                "`startAdding` does not go through the URL parameter. The "
                "effect that loads the bag is what refuses one that has "
                "already been settled, and a second way in is a second place "
                "for that check to be forgotten.")

    hits = len(re.findall(r"startAdding\(", pos))
    # One definition plus at least two call sites: the list and the search.
    if hits < 3:
        bad.append(
            f"`startAdding` is called from {max(0, hits - 1)} place(s). It "
            f"belongs both on the awaiting-payment row, where the bag is, and "
            f"on the till's script search, where somebody holding a script "
            f"number actually looks - that search offered only a way to "
            f"settle the bag on its own, which is what was reported.")

    # ---- and the row does not ask the dialog's question --------------------
    actions = re.search(r"<td className=\"actions\">[\s\S]*?</td>", pos)
    cell = actions.group(0) if actions else ""
    if not cell:
        bad.append("The awaiting-payment row has no actions cell at all.")
    else:
        methods = [word for word in ("Cash", "Card", "Mobile")
                   if re.search(rf">\s*{word}\s*</button>", cell)]
        if methods:
            bad.append(
                f"The row carries a button per payment method "
                f"({', '.join(methods)}). They all open the same dialog, which "
                f"offers every method itself, and three of them is what pushed "
                f"`Round` off the right-hand edge of a 1280 screen.")
        if not re.search(r">\s*Pay\s*</button>", cell):
            bad.append(
                "The row has no `Pay` button, so there is nothing to press to "
                "take the money.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a waiting bag can be added to from the list, and the row "
              "asks once")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) between the cashier and the bag\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Take the way in away again, leaving the machinery behind it.

    The dangerous direction, and the real history: everything still works and
    nothing can reach it.
    """
    was = POS.read_text(encoding="utf-8", newline="")
    broken = was.replace("onClick={() => startAdding(s)}",
                         "onClick={() => undefined}")
    if broken == was:
        print("PLANT could not find the row's Add button.")
        return 1
    try:
        POS.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with no way in")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "startAdding" in line and "place(s)" in line:
                print("   " + line.strip()[:150])
                break
        return 0
    finally:
        POS.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
