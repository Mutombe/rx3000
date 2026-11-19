"""PP10 takes repeats. N does not. Neither is a placeholder.

WHAT THIS IS ABOUT. Zimbabwe's schedule 5 is PP10 - prescription preparation,
Tenth Schedule - and it shipped with `max_repeats=0` and a note on the same
row reading "CONFIRM the register format and repeat limits with MCAZ". That
note is honest about not knowing; the zero beside it is not, because the
dispensary console reads this policy to decide whether the Repeats cell can be
typed in at all. An open question in a document is an answer on a screen.

Reported from the counter, 19 November 2026:

    "why are narcotics [pp10] not allowing repeats in the dispensary console,
    it has to happen, please. FIX THAT ONCE AND FOR ALL"

PP10 now carries five repeats within six months - the ceiling the equivalent
controlled tier carries in the South African table beside it. The script still
decides how many; this is the most that may be typed.

WHAT IS NOT CHANGED. Schedule 6, code N, the narcotic / dangerous drug tier
under international narcotics board oversight, keeps `max_repeats=0`. The
report named PP10 and that is what moved.

WHAT THIS GUARDS. Not the number five - a regulator may say three, and that is
a one-line change. It guards that a tier the counter dispenses every day can
take a repeat at all, that the tier that must not take one still cannot, and
that no `max_repeats` anywhere is a placeholder sitting under a note that
admits it is unconfirmed.
"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import jurisdictions                                # noqa: E402
from app import schedule_policy                              # noqa: E402


def run() -> list[str]:
    wrong: list[str] = []
    zw = jurisdictions.ZIMBABWE.schedules

    # ---- 1. PP10 TAKES A REPEAT ------------------------------------------
    pp10 = zw.get(5)
    if pp10 is None or pp10.code != "PP10":
        wrong.append(
            "Zimbabwe schedule 5 is not PP10 any more, so this guard is "
            "pointed at the wrong row and nothing below means anything.")
        return wrong
    if pp10.max_repeats == 0:
        wrong.append(
            "PP10 permits no repeats, so the dispensary console refuses one "
            "on every PP10 script in the shop. This is a tier dispensed "
            "daily, and the figure was a placeholder under a note asking "
            "somebody to confirm it.")
    if pp10.max_repeats > 0 and pp10.max_repeat_months <= 0:
        wrong.append(
            f"PP10 permits {pp10.max_repeats} repeat(s) and no window to take "
            f"them in. A repeat with no months is a repeat that cannot be "
            f"dispensed, which is the refusal again wearing a different "
            f"field.")

    # ---- 2. THROUGH THE ROUTE THE CONSOLE READS --------------------------
    #
    # `effective_max_repeats` is what the console and the prescription router
    # both call, so this is the question as it is actually asked.
    asked = schedule_policy.effective_max_repeats(5, 3)
    if asked < 1:
        wrong.append(
            f"asking for three repeats on a PP10 line comes back as {asked}, "
            f"so a dispenser types a number and watches it go to nothing.")

    # ---- 3. THE TIER THAT MUST NOT, STILL DOES NOT -----------------------
    narcotic = zw.get(6)
    if narcotic is None or narcotic.code != "N":
        wrong.append("Zimbabwe schedule 6 is not N any more.")
    elif narcotic.max_repeats != 0:
        wrong.append(
            f"the narcotic tier (N) now permits {narcotic.max_repeats} "
            f"repeat(s). That is the tier under international narcotics board "
            f"oversight, a fresh prescription is required each time, and "
            f"loosening it was not what was asked for.")
    elif schedule_policy.effective_max_repeats(6, 3) != 0:
        wrong.append(
            "the policy says N takes no repeats and the route the console "
            "reads says otherwise.")

    # ---- 4. A SHRINKING LIST OF FIGURES NOBODY HAS CONFIRMED -------------
    #
    # The shape of the original fault, kept visible: a number nobody had
    # confirmed, sitting in a field that decides what a screen allows, under
    # a note that admits it is unconfirmed. PP10 was one of these and the
    # counter found it the hard way.
    #
    # The others are listed rather than changed, because what they should say
    # is a question for MCAZ and not for whoever is editing this file. The
    # list is a number, not an intention: it MUST NOT GROW, and a new
    # schedule shipped on an unconfirmed repeat figure has to be added here
    # on purpose - which is the moment somebody asks whether it should be.
    WAITING_ON_MCAZ = {
        # `max_repeats` is -1, so repeats follow the prescription and nothing
        # is refused. The unconfirmed figure is the SIX-MONTH window, which
        # the console does enforce.
        ("ZW", 3), ("ZW", 4),
        # Refuses every repeat, and its note asks for confirmation of the
        # whole row. Left alone deliberately: this is the narcotic tier under
        # international narcotics board oversight, and loosening it needs the
        # regulator's word rather than a counter's.
        ("ZW", 6),
    }
    open_rows = set()
    for country in (jurisdictions.ZIMBABWE, jurisdictions.SOUTH_AFRICA):
        for number, policy in country.schedules.items():
            note = (policy.notes or "").upper()
            if "CONFIRM" in note and ("REPEAT" in note or policy.max_repeats == 0):
                open_rows.add((country.code, number))
    arrived = open_rows - WAITING_ON_MCAZ
    for code, number in sorted(arrived):
        wrong.append(
            f"{code} schedule {number} enforces a repeat limit its own note "
            f"says nobody has confirmed. That is exactly how PP10 came to "
            f"refuse every repeat in the shop: an open question in a "
            f"document is an answer on a screen. Settle it, or put the row "
            f"on this guard's list on purpose.")
    settled = WAITING_ON_MCAZ - open_rows
    for code, number in sorted(settled):
        wrong.append(
            f"{code} schedule {number} no longer rests on an unconfirmed "
            f"figure. Take it off this guard's list, so the number still "
            f"waiting stays true.")
    return wrong


def plant() -> int:
    """PP10 goes back to refusing every repeat."""
    src = ROOT / "backend/app/jurisdictions.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = ('              script=True, pharmacist=True, register=True, '
            'max_repeats=5, months=6,\n'
            '              verify_id=True, sight_script=True, '
            'verify_prescriber=True, counsel=True,\n'
            '              notes="Tight statutory record-keeping.')
    needle = good.replace("\n", "\r\n") if "\r\n" in was else good
    if was.count(needle) != 1:
        print("PLANT CANNOT BE SET - the row it edits has moved:")
        print("  PP10's max_repeats=5, months=6")
        return 1
    broken = was.replace(needle, needle.replace("max_repeats=5, months=6",
                                                "max_repeats=0, months=0"), 1)
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        # A fresh process, because this one has already imported the module
        # and rewriting a file it holds proves nothing.
        #
        # AND IT MUST NOT WRITE BYTECODE. The child imports the PLANTED
        # module, Python caches it, the `finally` below puts the real source
        # back - and the cache outlives it, because the restored file has the
        # same size and a timestamp inside the same second. The next honest
        # run then reads the planted code out of __pycache__ and reports the
        # bug as real. That happened, and it cost a confused twenty minutes:
        # this guard failed immediately after passing, with the correct
        # source on disk.
        done = subprocess.run([sys.executable, "-E", "-B",
                               str(pathlib.Path(__file__))],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - PP10 refusing every repeat passed, or "
                  "the re-check never ran:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with which schedules "
              f"may be repeated\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   PP10 takes repeats, N does not, and 3 schedule(s) remain "
          "whose repeat figure nobody has confirmed - a number that may "
          "shrink and must not grow")
