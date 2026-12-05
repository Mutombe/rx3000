"""A misspelling in our own record must not throw the funder's answer away.

WHAT THIS IS ABOUT, in the user's own words:

  "the lookup for [a patient] is still unsuccessful even when i change the
   suffix, bro i dont think you did a good jobe, nothing has changes, its
   actually worse"

  "are you telling me that we are not going to find a solutoin for save the
   user's time in these lookup processes"

WHAT WAS ACTUALLY HAPPENING. The funder answered correctly on every one of
four enquiries - http 200, ELIGIBLE, the beneficiary named at dependant code
01, her date of birth, her national id and her phone in the reply. The screen
said the medical aid had nobody on that membership number.

The difference between those two things was two letters. Our record held the
given name with a doubled letter, and the name was typed into the surname
box; `_is_this_person` already forgave the swapped boxes and did not forgive
the spelling, so it returned False and the entire answer was discarded. The
counter then changed the dependant code by hand, which asked again, and
failed again for the same reason. A loop with no exit, and the message
blamed the funder's data for a typo in ours.

THE DANGER IN FIXING IT, which is why this guard exists. This match decides
WHICH MEMBER OF A FAMILY is standing at the counter. On the very card that
prompted the work there were three beneficiaries - the principal, his
daughter and his son. Forgive too much and a script is dispensed, and
claimed, against the wrong person's benefit. So the allowance is narrow, and
a near miss is never an answer by itself: it is accepted only where exactly
one beneficiary on the card is near and none is exact.

NO DATABASE AND NO FUNDER. Every rule here is a pure function, so this runs
anywhere and in milliseconds.
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

IDENTIFY = HERE.parent / "backend" / "app" / "services" / "member_identify.py"


def _load():
    from app.services import member_identify
    return member_identify


#: INVENTED PEOPLE IN THE SHAPE OF THE REAL FAULT. No patient's name, date
#: of birth, national id or telephone number belongs in this repository, so
#: the family below is made up - but it reproduces the case exactly: three
#: beneficiaries on one membership, our record holding the given name in the
#: surname box AND with a doubled letter, which is two edits on seven
#: letters. A principal with a middle name and a sibling sit beside her, as
#: they did on the real card.
OURS = ("MOYO", "MELLISA")              # (first-name box, surname box)
THEIRS = [
    {"suffix": "00", "first_name": "DANIEL TAFADZWA", "last_name": "MOYO"},
    {"suffix": "01", "first_name": "MELISSA", "last_name": "MOYO"},
    {"suffix": "02", "first_name": "SIMBA", "last_name": "MOYO"},
]


def a_doubled_letter_is_still_the_same_name(mi) -> list[str]:
    """The headline: the misspelling must reach her, and nobody else."""
    wrong = []
    her = mi._is_this_person(THEIRS[1], *OURS)
    if her not in (True, "near"):
        wrong.append(f"her own entry reads {her!r}, so her answer is thrown "
                     f"away - this is the reported fault, unfixed.")
    for other in (THEIRS[0], THEIRS[2]):
        got = mi._is_this_person(other, *OURS)
        if got is not False:
            wrong.append(
                f"{other['first_name']} {other['last_name']} reads {got!r} "
                f"against the typed name. A relative must never match: a "
                f"claim would be raised against the wrong beneficiary.")
    return wrong


def a_near_miss_is_not_their_word(mi) -> list[str]:
    """It must come back as `near`, never as True."""
    got = mi._is_this_person(THEIRS[1], *OURS)
    if got is True:
        return ["a misspelt name reads as an exact match, so the counter is "
                "never told the two spellings differ."]
    if got != "near":
        return [f"a misspelt name reads {got!r} rather than 'near'."]
    return []


def the_allowance_is_narrow(mi) -> list[str]:
    """Where the line sits, stated as cases rather than as a number."""
    same = [("mellisa", "melissa", "a doubled letter - the reported fault"),
            ("moyo", "moyoo", "one letter"),
            ("melissa", "melissagrace", "a middle name they carry"),
            ("tendai", "tendayi", "one letter, deliberately reachable")]
    apart = [("melissa", "simba", "a sibling"),
             ("melissa", "daniel", "the principal member"),
             ("m", "melissa", "an initial standing in for a name"),
             ("ann", "amy", "three letters, where there is no slack"),
             ("john", "jane", "four letters, two edits")]
    wrong = []
    for one, two, why in same:
        if mi._near(one, two) is not True:
            wrong.append(f"{one!r}/{two!r} should be the same name ({why}).")
    for one, two, why in apart:
        if mi._near(one, two) is not False:
            wrong.append(f"{one!r}/{two!r} must NOT match ({why}).")
    return wrong


def one_near_miss_is_a_typo_and_two_are_a_family(mi) -> list[str]:
    """The rule that makes forgiving a typo safe, tested by calling it."""
    wrong = []
    only = mi._settle_a_near_miss(["01"], [], *OURS)
    if only != "01":
        wrong.append(f"a single near miss settled as {only!r}, so the one "
                     f"case this was built for still does not work.")
    both = mi._settle_a_near_miss(["01", "02"], [], *OURS)
    if both:
        wrong.append(f"two near misses settled as {both!r}. Two of a family "
                     f"a letter apart would be picked between by a typo.")
    none = mi._settle_a_near_miss([], [], *OURS)
    if none:
        wrong.append(f"no near miss settled as {none!r}.")
    # The roster fallback, for an administrator that answers a wrong suffix
    # with the whole policy and never lets the sweep reach the rest.
    off_roster = mi._settle_a_near_miss([], THEIRS, *OURS)
    if off_roster != "01":
        wrong.append(f"their own roster settled as {off_roster!r} rather "
                     f"than 01, so a card answered in one reply is lost.")
    return wrong


def their_answer_is_kept_not_dropped(mi) -> list[str]:
    """The time-saver: what they said about the person must survive."""
    wrong = []
    for field in ("date_of_birth", "id_number", "phone", "gender",
                  "first_name", "last_name"):
        if field not in mi.THEIRS_TO_KEEP:
            wrong.append(f"{field} is not kept from the funder's answer, so "
                         f"a dispenser reads it off one screen and types it "
                         f"into another.")
    kept = mi._theirs_to_keep({
        "first_name": "MELISSA", "last_name": "MOYO",
        "date_of_birth": "1990-01-01", "id_number": "00-000000-X-00",
        "phone": "+263700000000", "gender": "F", "email": "",
        "available_balance": 412.50, "global_limit": 1000})
    if kept.get("date_of_birth") != "1990-01-01":
        wrong.append("the date of birth did not survive being kept.")
    if "email" in kept:
        wrong.append("a blank field was kept, which would write an empty "
                     "string over something somebody typed.")
    for money in ("available_balance", "global_limit"):
        if money in kept:
            wrong.append(f"{money} is carried as identity. A balance is "
                         f"stale by the next claim and belongs to "
                         f"`member_standing`.")
    return wrong


def main() -> int:
    mi = _load()
    checks = [a_doubled_letter_is_still_the_same_name,
              a_near_miss_is_not_their_word,
              the_allowance_is_narrow,
              one_near_miss_is_a_typo_and_two_are_a_family,
              their_answer_is_kept_not_dropped]
    bad = 0
    for check in checks:
        wrong = check(mi)
        name = check.__name__.replace("_", " ")
        if wrong:
            bad += len(wrong)
            print(f"FAIL  {name}")
            for line in wrong:
                print(f"        {line}")
        else:
            print(f"ok    {name}")
    if bad:
        print(f"\n{bad} problem(s).")
        return 1
    print("\n  a misspelling in our record no longer discards the funder's")
    print("  answer, a relative still never matches, one near miss is a typo")
    print("  and two are a family, and what they said about the person is")
    print("  kept rather than retyped.")
    print("\nok")
    return 0


#: Each plant is a change that looks reasonable and breaks the property.
PLANTS = {
    "1": (IDENTIFY,
          'allowed = 0 if len(longer) <= 3 else (1 if len(longer) <= 5 else 2)',
          'allowed = max(2, len(longer) // 2)',
          "a generous allowance, which reaches a sibling"),
    "2": (IDENTIFY,
          'return close[0] if len(close) == 1 else ""',
          'return close[0] if close else ""',
          "take the first near miss, so a typo picks between two of a family"),
    "3": (IDENTIFY,
          '        return "near"',
          '        return True',
          "call a near miss an exact match, so nobody is told the spellings "
          "differ"),
    # NOT A RENAMED FIELD THE GUARD DOES NOT ASSERT ON. The first version of
    # this plant changed "title" to "title2" and the guard passed, which
    # proved only that the guard was not looking there. A plant has to break
    # the property that is actually claimed.
    "4": (IDENTIFY,
          '                  "date_of_birth", "id_number", "id_type", '
          '"phone", "email",',
          '                  "id_type", "email",',
          "drop the date of birth, the id number and the phone, so they are "
          "read off one screen and retyped into another"),
    "5": (IDENTIFY,
          '        if value in (None, "", []):',
          '        if value in (None, []):',
          "keep a blank, so an empty answer writes over something typed"),
}


if __name__ == "__main__":
    if "--plant" in sys.argv:
        named = [a for a in sys.argv[sys.argv.index("--plant") + 1:]
                 if a in PLANTS]
        failed = []
        for key in (named or list(PLANTS)):
            path, frm, to, what = PLANTS[key]
            original = path.read_text(encoding="utf-8")
            if frm not in original:
                print(f"plant {key}: anchor gone from {path.name}; "
                      "the guard cannot prove itself.")
                raise SystemExit(2)
            print(f"\n--- plant {key}: {what}")
            try:
                path.write_text(original.replace(frm, to, 1), encoding="utf-8")
                # A FRESH PROCESS, OR THE PLANT TESTS NOTHING. This module is
                # already imported here, so rewriting the file would not
                # change what is running - and bytecode must not be written,
                # or the planted copy outlives the restore and the next
                # honest run fails on correct source.
                import os
                import subprocess
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                done = subprocess.run(
                    [sys.executable, "-E", str(pathlib.Path(__file__))],
                    capture_output=True, text=True, env=env)
                sys.stdout.write(done.stdout)
                code = done.returncode
            finally:
                path.write_text(original, encoding="utf-8")
            if code == 0:
                failed.append(key)
        if failed:
            print(f"\nPLANT(S) {', '.join(failed)} PASSED, "
                  "so the guard proves nothing there.")
            raise SystemExit(1)
        print("\nevery plant was caught, as they must be.")
        raise SystemExit(0)
    raise SystemExit(main())
