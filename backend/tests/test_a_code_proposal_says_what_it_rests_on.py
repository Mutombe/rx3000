"""A proposal must not claim the strength agreed when there was no strength.

The tier a pharmacist reads is the whole basis for trusting the code, and the
top tier is the one a backfill is allowed to write without asking anybody. So
`name and strength` has to mean what this module's docstring says it means -
"the molecule words and every dose figure agree" - and not be reachable by a
label that carries no dose figure at all. "COUGH DROPS" reached it, matching
book rows that were equally silent about strength.
"""
from app.services import code_proposals


def test_a_label_with_a_strength_reaches_the_top_text_tier():
    by_both = {("paracetamol", "500mg"): {"002010"}}
    by_name = {"paracetamol": {"002010"}}
    guess = code_proposals.for_one("PARACETAMOL 500MG TABS 20S",
                                   by_both, by_name)
    assert guess["confidence"] == code_proposals.NAME_AND_STRENGTH
    assert guess["codes"] == ["002010"]


def test_a_label_with_no_strength_is_a_name_match_and_says_so():
    # "DROPS" is a dosage form and is stripped, so this label's whole claim on
    # the book is the word "cough" - which is how a cough syrup's code reached
    # a bag of lozenges wearing the top tier's name.
    by_both = {("cough", ""): {"005133"}}
    by_name = {"cough": {"005133"}}
    guess = code_proposals.for_one("COUGH DROPS", by_both, by_name)
    assert guess["confidence"] == code_proposals.NAME_ONLY
    assert guess["codes"] == ["005133"]


def test_a_label_with_no_strength_against_several_codes_is_several():
    by_both = {("needles", ""): {"607805"}}
    by_name = {"needles": {"607805", "607540"}}
    guess = code_proposals.for_one("NEEDLES", by_both, by_name)
    assert guess["confidence"] == code_proposals.SEVERAL


def test_the_two_routes_still_agree_without_a_strength():
    # CONFIRMED does not depend on the strength: it rests on the pharmacy's own
    # number padding to a code the name reached. That must keep working for a
    # label with no dose figure, which is most consumables.
    by_both = {("needles", ""): {"607805"}}
    by_name = {"needles": {"607805", "607540"}}
    guess = code_proposals.for_one("NEEDLES", by_both, by_name, has="607805")
    assert guess["confidence"] == code_proposals.CONFIRMED
    assert guess["codes"] == ["607805"]
