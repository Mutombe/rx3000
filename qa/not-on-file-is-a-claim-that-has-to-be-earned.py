"""A card already in the book must never be offered as a new patient.

WHAT THIS IS ABOUT. The dispensary search is being given the ability to ask
a medical aid about a membership number it cannot find locally, and to
create the patient from their answer:

    "If we don't have the patient with that medical aid number, then it's
     going to do a lookup of that patient directly from NH263 ... once we
     select the patient, we now have them in our database as well."

That is a good feature with one quiet way to ruin a book. 958 of this
pharmacy's 3,950 membership numbers are stored with the dependant code glued
to the end - "2015582351-00". Somebody typing "2015582351-01" off a card
gets no exact match, is told the patient is not on file, and creates a
SECOND record for a patient who is already there under a different card
string. The history splits, the repeats split, the debtor balance splits,
and nobody finds out until a refill is refused for somebody who has one.

So the only thing under test here is the sentence "not on file". It has to
be earned against every form the same card can be written in.

ERRING WIDE IS THE SAFE DIRECTION, and the tests say so explicitly: showing
a counter one extra name costs a glance, and missing one splits a patient in
two. `membership_stem` is a widening and its own note forbids using it to
decide two records ARE one person - this uses it only to decide whether to
SHOW somebody before offering to create.

NO DATABASE AND NO FUNDER: the matching rule is a pure function, and the
query is exercised against a stub session.
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

CARD = HERE.parent / "backend" / "app" / "services" / "patient_on_a_card.py"


class _Row:
    def __init__(self, pid, number, scheme=1):
        self.id = pid
        self.medical_aid_number = number
        self.medical_aid_id = scheme
        self.first_name = "A"
        self.last_name = "Person"
        self.dependent_code = "00"


class _Query:
    """Enough of a SQLAlchemy query for the service to walk a list."""

    def __init__(self, rows):
        self._rows = rows

    def filter(self, *_a, **_k):
        return self

    def all(self):
        return self._rows


class _Session:
    def __init__(self, rows):
        self._rows = rows

    def query(self, *_a, **_k):
        return _Query(self._rows)


#: The forms one card is written in, taken from shapes that are really in
#: this book rather than invented.
SAME_CARD = [
    ("2015582351", "the bare number"),
    ("2015582351-00", "the dependant code glued on with a dash"),
    ("2015582351-04", "a different dependant, same membership"),
    ("2015 582 351", "typed with spaces"),
    ("2015582351-0", "a one-digit code, which cards also carry"),
]
OTHER_CARDS = [
    ("2015582352", "one digit different"),
    ("201558235", "a digit short"),
    ("20155823510", "a digit long"),
    ("", "nothing at all"),
]


def the_same_card_in_any_form_is_found(mod) -> list[str]:
    wrong = []
    held = [_Row(1, "2015582351-00")]
    for typed, why in SAME_CARD:
        found = mod.already_on_this_card(_Session(held), typed)
        if not found:
            wrong.append(
                f"{typed!r} ({why}) found nobody, though patient #1 is on "
                f"file as '2015582351-00'. A counter would be told this card "
                f"is not on file and would create a second record.")
    return wrong


def a_different_card_is_not_claimed(mod) -> list[str]:
    wrong = []
    # PATIENT #2'S NUMBER IS BLANK SPACE, which books do hold - somebody
    # typing a space to get past a required field. It is not "" so it
    # survives the column filter, and it reduces to nothing, which is also
    # what an empty query reduces to. Without the guard on an empty stem
    # the two match, and then EVERY search with no usable number reports a
    # duplicate and no patient can ever be added.
    #
    # Two earlier versions of this plant proved nothing: "-" and "N/A"
    # stem to themselves, not to nothing, so removing the guard changed no
    # behaviour. The plant has to reach the branch, and only whitespace
    # does.
    held = [_Row(1, "2015582351-00"), _Row(2, "   ")]
    for typed, why in OTHER_CARDS:
        found = mod.already_on_this_card(_Session(held), typed)
        if found:
            wrong.append(f"{typed!r} ({why}) matched patient #1. Erring wide "
                         f"is right, but not this wide: a real new patient "
                         f"would be refused as a duplicate.")
    return wrong


def the_stored_form_is_widened_too(mod) -> list[str]:
    """Both sides get the stem, not only what was typed."""
    wrong = []
    for stored, why in SAME_CARD:
        if not stored:
            continue
        found = mod.already_on_this_card(_Session([_Row(7, stored)]),
                                         "2015582351")
        if not found:
            wrong.append(f"a patient stored as {stored!r} ({why}) was not "
                         f"found by the bare number. The rule is being "
                         f"applied to the query only.")
    return wrong


def a_card_is_a_household_and_a_patient_is_one_of_them(mod) -> list[str]:
    """The search shows everybody on the card; adding compares the suffix.

    One membership here is held by a father at 00, a daughter at 01 and a
    son at 02. Both halves matter and they pull opposite ways:

      * SEARCHING must show all of them, or a counter who finds the father
        can never reach the daughter standing in front of them.
      * ADDING must compare the dependant code, or adding the daughter
        finds the father and hands him back - which is the split-patient
        fault this module exists to prevent, arriving backwards.
    """
    household = [_Row(1, "14305110"), _Row(2, "14305110"), _Row(3, "14305110")]
    household[0].dependent_code = "00"
    household[1].dependent_code = "01"
    household[2].dependent_code = "02"
    wrong = []
    everyone = mod.already_on_this_card(_Session(household), "14305110")
    if len(everyone) != 3:
        wrong.append(f"searching the card found {len(everyone)} of the 3 on "
                     f"it. A counter who finds one relative could not reach "
                     f"the person actually collecting.")
    just_her = mod.already_on_this_card(_Session(household), "14305110",
                                        dependent_code="01")
    if [p.id for p in just_her] != [2]:
        wrong.append(f"asking about dependant 01 returned "
                     f"{[p.id for p in just_her]} rather than [2]. Adding "
                     f"one member of a household would hand back another.")
    nobody = mod.already_on_this_card(_Session(household), "14305110",
                                      dependent_code="04")
    if nobody:
        wrong.append(f"dependant 04 is nobody on this card, and "
                     f"{[p.id for p in nobody]} came back. A new dependant "
                     f"could never be added.")
    # "1" and "01" are one code; the book holds both spellings.
    padded = mod.already_on_this_card(_Session(household), "14305110",
                                      dependent_code="1")
    if [p.id for p in padded] != [2]:
        wrong.append(f"'1' and '01' were treated as different codes "
                     f"({[p.id for p in padded]}), so the same dependant is "
                     f"added twice depending on how it was typed.")
    return wrong


def nobody_yet_agrees_with_the_list(mod) -> list[str]:
    held = [_Row(1, "2015582351-00")]
    wrong = []
    if mod.is_nobody_yet(_Session(held), "2015582351-01"):
        wrong.append("`is_nobody_yet` says nobody holds a card that patient "
                     "#1 holds. That sentence is the one the whole feature "
                     "rests on.")
    if not mod.is_nobody_yet(_Session(held), "9999999999"):
        wrong.append("`is_nobody_yet` says somebody holds a card nobody "
                     "holds, so no patient could ever be added this way.")
    return wrong


def an_unreadable_number_is_not_a_crash(mod) -> list[str]:
    """A counter must never be stopped by a number the splitter dislikes."""
    wrong = []
    for odd in ("///", "N/A", "-", "  ", "ABC-DEF"):
        try:
            mod.already_on_this_card(_Session([_Row(1, "2015582351")]), odd)
        except Exception as blew_up:                           # noqa: BLE001
            wrong.append(f"{odd!r} raised {blew_up!r} instead of finding "
                         f"nobody.")
    return wrong


def main() -> int:
    from app.services import patient_on_a_card as mod
    checks = [the_same_card_in_any_form_is_found,
              a_different_card_is_not_claimed,
              a_card_is_a_household_and_a_patient_is_one_of_them,
              the_stored_form_is_widened_too,
              nobody_yet_agrees_with_the_list,
              an_unreadable_number_is_not_a_crash]
    bad = 0
    for check in checks:
        wrong = check(mod)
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
    print("\n  a card already in the book is found however either side")
    print("  wrote it down, a genuinely new card is not claimed as a")
    print("  duplicate, and an unreadable number stops nobody.")
    print("\nok")
    return 0


PLANTS = {
    "1": (CARD,
          "    on_the_card = [p for p in rows.all()\n"
          "                   if _stem(getattr(p, \"medical_aid_number\", \"\")) == want]",
          "    on_the_card = [p for p in rows.all()\n"
          "                   if str(getattr(p, \"medical_aid_number\", \"\")) == number]",
          "compare the raw strings, which is the bug this exists to stop"),
    # A PLANT HAS TO BREAK BEHAVIOUR, NOT SYNTAX. The first version of
    # this reordered two lines into a SyntaxError, so the subprocess exited
    # non-zero and the plant counted as "caught" while proving nothing
    # about the rule. This one is valid Python that always returns the
    # whole household, which is the actual fault.
    "4": (CARD,
          "    if code is None:\n        return on_the_card\n",
          "    return on_the_card\n",
          "ignore the dependant code, so adding one of a household hands "
          "back another"),
    "2": (CARD,
          '        return (nexus_member.membership_stem(number) or "").strip().lower()',
          '        return str(number or "").strip().lower()',
          "stem nothing, so a glued dependant code hides a patient"),
    "3": (CARD,
          "    want = _stem(number)\n    if not want:\n        return []",
          "    want = _stem(number)",
          "let an empty number match everybody, which blocks every new "
          "patient as a duplicate"),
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
