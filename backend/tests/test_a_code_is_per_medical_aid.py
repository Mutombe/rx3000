"""A drug code belongs to a funder, and a shelf label says more than a book.

Two facts this installation was measured against, both of which the code book
on its own gets wrong:

  - AMOXYCILLIN 250MG CAPSULES is 020079 at BonVie, FBC, Cimas, Alliance,
    Cellmed, Generation and Maisha - and 020734 at First Mutual and Flimas. A
    single code on the medicine is right for seven funders and refused by two,
    which is how CLM261000037 came back "The following drug codes were not
    found in the system".
  - Our label is written for a dispenser: "AMLODIPINE 10MG 100S (AMLOVAR)"
    where the book says "AMLODIPINE 10MG". `match_key` compares word sets for
    equality, so the brand in the brackets missed the code entirely.

    python -E -m pytest tests/test_a_code_is_per_medical_aid.py -q
"""
import os
import pathlib
import sys
import tempfile

# A GUARD GETS ITS OWN DATABASE, and it is set before the app is imported.
_SCRATCH = pathlib.Path(tempfile.mkdtemp(prefix="rx5000-codes-")) / "codes.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH}"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.importers.drug_code_book import match_key, strengths_in  # noqa: E402
from app.services import code_proposals as cp                     # noqa: E402

#: What each funder publishes, in their own words. Real rows, taken from the
#: nine spreadsheets the funders published in October 2026.
BOOK = [
    ("020079", "AMOXYCILLIN 250mg CAPSULES", "BONVIE,FBC,CIMAS"),
    ("020734", "AMOXYCILLIN 250MG  CAPS", "FIRST MUTUAL,FLIMAS"),
    ("007127", "AMLODIPINE 10MG", "BONVIE"),
    ("007126", "AMLODIPINE 5MG", "BONVIE"),
    ("003185", "CELECOXIB 200MG", "BONVIE"),
    ("020807", "AZITHROMYCIN 500MG", "BONVIE"),
    ("099001", "COUGH DROPS", "BONVIE"),
    ("099002", "PARACETAMOL 500MG TABLETS", "BONVIE"),
    ("099003", "PARACETAMOL 500MG CAPLETS", "BONVIE"),
]


def _index(funder):
    """`subsets()`'s shape, built from the rows above without a database."""
    out = {}
    for code, said, lists in BOOK:
        if funder not in [p.strip() for p in lists.split(",")]:
            continue
        key = match_key(said)
        if not key:
            continue
        words = frozenset(key.split())
        for word in words:
            out.setdefault(word, []).append((words, strengths_in(said), code))
    return out


def _equality(funder):
    """The two equality-keyed books `for_one` has always taken."""
    by_both, by_name = {}, {}
    for code, said, lists in BOOK:
        if funder not in [p.strip() for p in lists.split(",")]:
            continue
        key = match_key(said)
        if not key:
            continue
        by_both.setdefault((key, strengths_in(said)), set()).add(code)
        by_name.setdefault(key, set()).add(code)
    return by_both, by_name


def _ask(label, funder, has=""):
    by_both, by_name = _equality(funder)
    return cp.for_one(label, by_both, by_name, has, _index(funder))


def test_the_book_saying_less_than_our_label_is_still_a_match():
    said = _ask("AMLODIPINE 10MG 100S (AMLOVAR)", "BONVIE")
    assert said["confidence"] == cp.MOLECULE_AND_STRENGTH, said
    assert said["codes"] == ["007127"], said


def test_the_brand_and_the_maker_and_the_pack_are_all_allowed():
    for label, want in (("CELECOXIB (CELOFEN) 200MG CAPSULES 100S", "003185"),
                        ("AZITHROMYCIN 500MG TABLETS 6S SKY", "020807"),
                        ("AMOXYCILLIN (AMOXEN) 250MG CAPSULES", "020079")):
        said = _ask(label, "BONVIE")
        assert said["codes"] == [want], (label, said)


def test_the_same_medicine_is_a_different_code_at_a_different_funder():
    """THE WHOLE REASON THIS IS PER FUNDER. One label, two right answers."""
    label = "AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES"
    assert _ask(label, "BONVIE")["codes"] == ["020079"]
    assert _ask(label, "FIRST MUTUAL")["codes"] == ["020734"]


def test_a_funder_who_publishes_no_code_for_it_is_told_so():
    said = _ask("CELECOXIB (CELOFEN) 200MG CAPSULES", "FIRST MUTUAL")
    assert said["confidence"] == cp.NOTHING, said
    assert said["codes"] == [], said


def test_the_dose_still_has_to_agree():
    said = _ask("AMLODIPINE 20MG 100S (AMLOVAR)", "BONVIE")
    assert said["confidence"] == cp.NOTHING, said


def test_a_label_with_no_dose_never_reaches_this_tier():
    """The COUGH DROPS trap, which is what the dose rule is here to stop."""
    said = _ask("COUGH DROPS ASSORTED MENTHOL", "BONVIE")
    assert said["confidence"] != cp.MOLECULE_AND_STRENGTH, said


def test_two_codes_at_one_dose_are_shown_and_never_picked():
    said = _ask("PARACETAMOL 500MG 24S (PANADO)", "BONVIE")
    assert said["confidence"] == cp.SEVERAL, said
    assert said["codes"] == ["099002", "099003"], said


def test_the_equality_tiers_still_answer_first():
    said = _ask("AMLODIPINE 10MG", "BONVIE")
    assert said["confidence"] == cp.NAME_AND_STRENGTH, said
    assert said["codes"] == ["007127"], said


def test_the_pharmacys_own_code_agreeing_still_wins_outright():
    said = _ask("AMLODIPINE 10MG 100S (AMLOVAR)", "BONVIE", has="7127")
    assert said["confidence"] == cp.CONFIRMED, said


def test_without_a_funder_named_nothing_changes():
    """A caller with no funder in hand gets exactly the old answer."""
    by_both, by_name = _equality("BONVIE")
    said = cp.for_one("AMLODIPINE 10MG 100S (AMLOVAR)", by_both, by_name)
    assert said["confidence"] == cp.NOTHING, said


def test_another_funders_code_on_our_record_is_not_confirmation():
    """THE TRAP THE PER-FUNDER BOOK EXISTS TO CLOSE.

    020734 is a real published code for this exact medicine - at First Mutual
    and Flimas. Read against the book whole, a pharmacy holding it would get
    `CONFIRMED` for BonVie too: two independent routes agreeing on a code
    BonVie does not publish and answers "drug codes were not found in the
    system" to. Asked about their own list, BonVie offer theirs instead.
    """
    said = _ask("AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES", "BONVIE",
                has="020734")
    assert said["confidence"] != cp.CONFIRMED, said
    assert said["codes"] == ["020079"], said

    # And at the funder who does publish it, the same record IS confirmation.
    theirs = _ask("AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES", "FIRST MUTUAL",
                  has="020734")
    assert theirs["confidence"] == cp.CONFIRMED, theirs
    assert theirs["codes"] == ["020734"], theirs
