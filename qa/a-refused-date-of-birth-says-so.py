"""A date the importer refuses says so, and the preview prints the sentence.

WHAT THIS IS FOR.

`patients_router._a_date` answers TWO things: the date, and a sentence
naming what was refused and why. The patient import preview unpacks
both:

    born, why_not = _a_date(_pick(row, "date_of_birth"))

That contract is load-bearing, and it has already been broken once. A
SECOND function called `_a_date`, eleven lines long, was defined at the
foot of the same module, returning a bare date. Python rebinds a
repeated top-level def in silence: the long reader ceased to exist, the
short one answered, and the unpack above raised

    TypeError: cannot unpack non-iterable datetime.date object

on every row of every import - the whole endpoint, not one row of it.
`no-name-is-defined-twice-in-a-module` now catches that particular
shape. This one guards the contract itself, because the other way to
break it is to shorten the reader on purpose: a tidy-up that drops the
sentence looks like an improvement and silently takes the preview with
it.

AND WHAT THE SENTENCE IS FOR. A date of birth read six months out is
worse than a blank one - a blank is asked about and a wrong one is
trusted. So 03/04/1990 is refused, and the preview, whose entire job is
to say what WOULD happen, must print the reason beside the row.
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
MODULE = ROOT / "backend" / "app" / "routers" / "patients_router.py"

sys.path.insert(0, str(ROOT / "backend"))
# A database it never touches, but importing the router builds the
# engine. Its own file, per `a-guard-gets-its-own-database`: an
# in-memory URL picks SingletonThreadPool, which refuses the app's
# own max_overflow and the import dies before the date reader.
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-date-guard.sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"


def ok(said: str) -> None:
    print(f"  OK   {said}")


def no(said: str) -> None:
    print(f"   X   {said}")


def checks() -> list:
    from app.routers.patients_router import _a_date

    wrong = []

    def is_it(said, want_date, want_why, note):
        try:
            got, why = _a_date(said)
        except TypeError as exc:
            no(f"{note}: the reader does not answer two things ({exc})")
            wrong.append(note)
            return
        if got != want_date:
            no(f"{note}: read {got!r}, wanted {want_date!r}")
            wrong.append(note)
            return
        if want_why and not why:
            no(f"{note}: refused the date and said nothing")
            wrong.append(note)
            return
        if not want_why and why:
            no(f"{note}: read the date and complained anyway ({why[:40]})")
            wrong.append(note)
            return
        ok(f"{note}")

    # Unambiguous shapes are read, and read RIGHT - the day and the month
    # the right way round, which is the whole of why the ambiguous one is
    # refused.
    is_it("1985-12-25", date(1985, 12, 25), False, "an ISO date is read")
    is_it("25/12/1985", date(1985, 12, 25), False,
          "25/12/1985 is read as Christmas, not refused for caution")
    is_it("01 Jan 1990", date(1990, 1, 1), False, "a written month is read")
    is_it(datetime(1985, 12, 25, 9), date(1985, 12, 25), False,
          "a spreadsheet's real date is taken as it stands")
    is_it("", None, False, "an empty cell is a blank, not a complaint")

    # The refusals, each of which must carry its sentence.
    is_it("03/04/1990", None, True,
          "an either-way date is refused IN WORDS")
    is_it("25/12/85", None, True, "a two-figure year is refused IN WORDS")
    is_it("rubbish", None, True, "unreadable is refused IN WORDS")
    is_it("31/02/1990", None, True,
          "a date that does not exist is refused IN WORDS")

    # THE ADVICE MUST NOT TAKE THE SIDE THE CHECK REFUSES TO TAKE.
    #
    # The first version built its example by putting the two figures back
    # in the order they arrived - so for 03/04/1990 it named the fourth of
    # March, the m/d reading, chosen silently by the one function whose
    # whole purpose is to refuse to choose. Somebody following that advice
    # writes down a date six months out and believes it was checked.
    #
    # So: the sentence must not contain the arriving figures in the
    # arriving order, which is the only shape that reads as a verdict.
    for said in ("03/04/1990", "05/06/1990", "02/11/1974"):
        a, b, year = said.split("/")
        echoed = f"{year}-{a}-{b}"
        why = _a_date(said)[1]
        if echoed in why:
            no(f"the refusal of {said} names {echoed}, a day it cannot know")
            wrong.append(f"advice {said}")
        elif not why.strip():
            no(f"the refusal of {said} says nothing at all")
            wrong.append(f"advice {said}")
        else:
            ok(f"the refusal of {said} teaches the shape without choosing "
               f"the day")

    # The preview reads it, and prints it. Checked in the source, because
    # the endpoint wants a file upload and a database to run.
    src = MODULE.read_text(encoding="utf-8")
    if re.search(r"born,\s*why_not\s*=\s*_a_date\(", src):
        ok("the import preview takes both the date and the sentence")
    else:
        no("the import preview no longer unpacks the sentence")
        wrong.append("preview unpack")
    if 'said.append(why_not)' in src and '"no_date": bool(why_not)' in src:
        ok("and puts the sentence on the row and counts it")
    else:
        no("the sentence is read and then dropped before the preview")
        wrong.append("preview print")

    return wrong


PLANTS = {
    # The tidy-up. A reader that answers one thing reads every good date
    # correctly and takes the entire import endpoint down with it.
    "justthedate": (
        "def _a_date(said: str) -> tuple[object, str]:",
        "def _a_date(said):\n"
        "    if isinstance(said, datetime):\n"
        "        return said.date()\n"
        "    try:\n"
        "        return datetime.strptime(str(said or ''), '%Y-%m-%d').date()\n"
        "    except ValueError:\n"
        "        return None\n"
        "\n"
        "def _unused(said: str) -> tuple[object, str]:"),
    # The over-refusal that was already fixed once: 25/12 can only be read
    # one way, and refusing it drops the date of birth on most of a
    # Zimbabwean list.
    "refuseeverything": (
        "        elif first > 12 and second <= 12:",
        "        elif False:"),
    # The advice that picks a day. Somebody follows it and writes down a
    # date six months out, believing the software checked it.
    "adviseaday": (
        'f"everywhere: {year}-04-03 is the third of April.")',
        'f"everywhere: written {year}-{first:02d}-{second:02d} it reads "\n'
        '                      f"straight in.")'),
}


def plant(which: str) -> int:
    was, now = PLANTS[which]
    src = MODULE.read_text(encoding="utf-8", newline="")
    if src.count(was) != 1:
        print(f"PLANT {which}: cannot find its line once ({src.count(was)})")
        return 1
    MODULE.write_text(src.replace(was, now.replace("\n", "\r\n")),
                      encoding="utf-8", newline="")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=str(ROOT))
    finally:
        MODULE.write_text(src, encoding="utf-8", newline="")
    print(run.stdout.strip()[-1400:])
    if run.returncode == 0:
        print(f"\nPLANT {which} NOT CAUGHT - the guard passed broken source")
        return 1
    print(f"\nplant {which} caught")
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which == "all":
            return 1 if any(plant(w) for w in PLANTS) else 0
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL a refused date does not say so ({len(wrong)} wrong)")
        return 1
    print("\nok   a date the importer cannot read is refused in words, "
          "and the preview prints them")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
