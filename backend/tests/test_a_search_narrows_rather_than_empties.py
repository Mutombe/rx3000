"""Typing more of a name finds the person, and a near miss is offered back.

WHY THIS SUITE EXISTS

Every lookup in this product compared the whole phrase against each column on
its own. `first_name ILIKE '%Sonia Dumba%'` is false and so is the same test on
`last_name`, because no column holds both halves of a name - so typing a
patient's name off the bag in front of you found nobody at all, and the next
thing on that screen is a button that registers them a second time. The same
held for "amox 500", for "Machingura A", and for a surname typed beside a
membership number.

And a near miss was silence. One letter out in a surname and the answer was
"Nobody on file matches", which is indistinguishable from the patient not
existing - with the person standing at the counter and their record in the
database.

Pure: no database and no network. The two halves tested here are the two
decisions - which rows a query keeps, and which rows are worth offering back.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.services import searching                             # noqa: E402

#: A roster, in the shape `close_to` is handed one.
PEOPLE = [
    ("Sonia", "Dumba"),
    ("Shingirai", "Dube"),
    ("Tapiwa", "Andela"),
    ("Simbarashe", "Manyaira"),
    ("Collet", "Apple"),
]

SHELF = [
    "AMOXYCILLIN 500MG CAPSULES",
    "AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES",
    "PARACETAMOL 500MG TABLETS",
    "IBUPROFEN 400MG TABLETS",
    "MIRENA",
]


def _name(row):
    return f"{row[0]} {row[1]}"


# --- which rows a query keeps ----------------------------------------------

def test_a_full_name_is_two_words_and_not_one_phrase():
    assert searching.words("Sonia Dumba") == ["Sonia", "Dumba"]
    assert searching.words("  amox   500  ") == ["amox", "500"]


def test_a_membership_number_is_not_split_on_its_punctuation():
    """A slash in a membership number and a dash in an ID number stay put.

    Split apart, one search becomes two that each match half the roster.
    """
    assert searching.words("63-1234567X42") == ["63-1234567X42"]
    assert searching.words("MEM/001/22") == ["MEM/001/22"]


def test_a_sixth_word_narrows_nothing_and_is_not_asked_for():
    typed = "one two three four five six seven"
    assert len(searching.words(typed)) == searching.MOST_WORDS


# --- which rows are worth offering back ------------------------------------

def test_one_letter_out_in_a_surname_is_offered_back():
    assert searching.close_to("Sonai Dumba", PEOPLE, _name) == [("Sonia", "Dumba")]
    assert searching.close_to("Manyeira", PEOPLE, _name) == [("Simbarashe", "Manyaira")]


def test_two_different_names_of_a_similar_shape_are_not_offered():
    """Dube and Dumba are two people, and offering one as the other is worse
    than saying nothing: a dispenser in a queue takes what is on the screen."""
    assert searching.close_to("Dube", PEOPLE, _name) == [("Shingirai", "Dube")]
    offered = searching.close_to("Dumba", PEOPLE, _name)
    assert ("Shingirai", "Dube") not in offered, offered


def test_a_short_word_is_matched_from_the_front_or_not_at_all():
    """Three letters are too few to be wrong in an interesting way."""
    assert searching.close_to("Son", PEOPLE, _name) == [("Sonia", "Dumba")]
    assert searching.close_to("Xqy", PEOPLE, _name) == []


def test_a_medicine_typed_wrong_finds_the_box_on_the_shelf():
    assert searching.close_to("amoxycilin", SHELF, lambda s: s), (
        "a doubled letter dropped from a medicine name found nothing")
    assert searching.close_to("paracetamal 500mg", SHELF, lambda s: s) == [
        "PARACETAMOL 500MG TABLETS"]
    assert searching.close_to("ibruprofen", SHELF, lambda s: s) == [
        "IBUPROFEN 400MG TABLETS"]


def test_a_word_that_is_nothing_like_anything_is_not_answered():
    assert searching.close_to("zzzzz", SHELF, lambda s: s) == []
    assert searching.close_to("", SHELF, lambda s: s) == []


def test_every_typed_word_has_to_be_answered_by_the_row():
    """A row that matches one word well and ignores the other is not it.

    "Sonia Andela" is two real people's halves and nobody on the roster, and
    offering either of them would be reading half of what was typed.
    """
    assert searching.close_to("Sonia Andela", PEOPLE, _name) == []


def test_the_best_spelling_is_offered_first():
    shelf = ["AMOXYCILLIN 250MG", "AMOXYCILLIN 500MG CAPSULES"]
    assert searching.close_to("amoxycillin 500mg", shelf, lambda s: s,
                              most=2)[0] == "AMOXYCILLIN 500MG CAPSULES"


# --- the net the database is asked for -------------------------------------

def test_the_net_keeps_the_runs_of_three_letters():
    assert searching.slices("amoxil") == ["amo", "mox", "oxi", "xil"]
    assert searching.slices("ab") == ["ab"]
    assert searching.slices("") == []


if __name__ == "__main__":
    failed = 0
    for name, test in sorted(globals().items()):
        if not name.startswith("test_") or not callable(test):
            continue
        try:
            test()
            print(f"PASS  {name}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL  {name}: {exc}")
    print("\nall passed" if not failed else f"\n{failed} failed")
    sys.exit(1 if failed else 0)
