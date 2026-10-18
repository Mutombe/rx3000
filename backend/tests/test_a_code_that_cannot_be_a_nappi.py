"""A code that looks answered and is not.

WHAT THIS IS GUARDING

A claim line with no NAPPI is marked on every screen and a dispenser fixes it.
A line carrying the pharmacy's own catalogue number in the NAPPI field is not
marked, reads as answered, and comes back from the funder weeks later as
`A21 Drug/Tariff code/ICD not found` - observed from Alliance Health on 18
October 2026 against the four-digit code 1182, and again as an approval once a
real NAPPI was sent in its place.

It is not a rare case. At one pharmacy on this installation 6,078 of 7,833
coded products carry a four-digit catalogue code and 57 medicines carry a
numeric code of NAPPI length, so almost every claim line would have been
rejected for a field that appeared filled in.

So the rule is shape, it is the same rule whoever supplied the code, and it
blocks nothing: the value is stored and sent, and the screen says what the
funder will do with it.

    python -m pytest tests/test_a_code_that_cannot_be_a_nappi.py
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
# A scratch database, set before the application is imported.
_scratch = Path(tempfile.mkdtemp(prefix="rx5000-nappi-")) / "codes.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_scratch.as_posix()}"
sys.path.insert(0, str(BACKEND))

from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (MedicalAid, Pharmacy, Product,              # noqa: E402
                        SchemeProductCode)
from app import tenancy                                              # noqa: E402
from app.services import scheme_codes                                # noqa: E402

# The scratch database has to have won. Under `pytest tests/` a suite collected
# earlier has already bound the engine, and this one writes products and
# scheme codes - which on a workstation would be the real catalogue.
_intended = f"sqlite:///{_scratch.as_posix()}"
if str(engine.url) != _intended:
    raise RuntimeError(
        "This suite writes products and scheme codes and must only do that in "
        f"its own scratch database.\n  it wanted: {_intended}\n  it got:    "
        f"{engine.url}\nRun it on its own, or as pytest's only argument. The "
        "same guard, and the fault behind it, is explained at length in "
        "tests/test_the_dispensary_claims_through_the_switch.py.")

Base.metadata.create_all(bind=engine)


def _shop():
    db = job_session()
    tenancy.set_current_pharmacy(None)
    with tenancy.unscoped():
        # SchemeProductCode first, and not only for the foreign key: sqlite
        # hands out the id of a deleted row again, so a code left behind from
        # the previous test lands on the (scheme, medicine) pair this one
        # creates and the pharmacy's own NAPPI is never reached. Passed alone
        # and failed in the suite, which is the signature of exactly that.
        for model in (SchemeProductCode, Product, MedicalAid, Pharmacy):
            db.query(model).delete()
    db.commit()
    pharmacy = Pharmacy(name="Code Test Pharmacy")
    db.add(pharmacy)
    db.commit()
    tenancy.set_current_pharmacy(pharmacy.id)
    aid = MedicalAid(name="Alliance Usd", scheme_code="ALHUZWA",
                     currency_code="USD")
    db.add(aid)
    db.commit()
    return db, pharmacy, aid


def _product(db, pharmacy, name, code):
    product = Product(name=name, nappi_code=code, category="medicine",
                      pharmacy_id=pharmacy.id)
    db.add(product)
    db.commit()
    return product


# --- the shape rule itself -------------------------------------------------

def test_the_codes_that_were_actually_approved_are_nappi_shaped():
    # Both of these were sent to NH263 and adjudicated: 007286 in their own
    # pharmacy sample, 003064 in the claim Alliance Health approved in full.
    assert scheme_codes.nappi_shaped("007286")
    assert scheme_codes.nappi_shaped("003064")


def test_the_code_that_was_rejected_is_not():
    # 1182, from the pharmacy's catalogue, answered A21.
    assert not scheme_codes.nappi_shaped("1182")


def test_a_catalogue_code_with_letters_in_it_is_not_one():
    assert not scheme_codes.nappi_shaped("CA0365")


def test_nothing_is_not_one():
    assert not scheme_codes.nappi_shaped("")
    assert not scheme_codes.nappi_shaped(None)
    assert not scheme_codes.nappi_shaped("   ")


def test_the_rule_is_generous_at_both_ends():
    """Six to nine digits, because a NAPPI is written all of those ways.

    Strictness has a cost paid in the wrong direction: a rule that marked
    correct codes would teach dispensers to click past the mark, and then the
    mark stops working on the lines that need it.
    """
    assert scheme_codes.nappi_shaped("123456")
    assert scheme_codes.nappi_shaped("123456789")
    assert not scheme_codes.nappi_shaped("12345")
    assert not scheme_codes.nappi_shaped("1234567890")


# --- what the dispensary screen is told ------------------------------------

def test_a_catalogue_number_standing_in_is_reported_as_unclaimable():
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "1182")
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert known["origin"] == scheme_codes.GENERAL
        assert known["code"] == "1182", known
        assert known["doubtful"] is True, known
        # In words, because a dispenser reads the sentence and not the flag.
        assert "not a NAPPI" in known["said"], known["said"]
        assert "on the box" in known["said"], known["said"]
    finally:
        db.close()


def test_a_real_nappi_standing_in_is_not_doubted():
    """The ordinary case stays silent. This is the whole reason the rule is
    shape and not origin: most pharmacies' NAPPI field holds a NAPPI."""
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "ABACAVIR 300MG", "003064")
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert known["origin"] == scheme_codes.GENERAL
        assert known["doubtful"] is False, known
        assert known["said"] == "", known
    finally:
        db.close()


def test_a_line_that_cannot_be_claimed_is_counted_whichever_way_it_fails():
    """`missing_for` drives the badge on the billing step, which counted
    blanks only - so a basket of catalogue codes reported nothing wrong and
    was then rejected line by line."""
    db, pharmacy, aid = _shop()
    try:
        blank = _product(db, pharmacy, "NOTHING AT ALL", "")
        wrong = _product(db, pharmacy, "CATALOGUE CODE", "1182")
        right = _product(db, pharmacy, "A REAL NAPPI", "007286")

        short = scheme_codes.missing_for(db, aid.id, [blank.id, wrong.id, right.id])
        assert sorted(short) == sorted([blank.id, wrong.id]), short
        assert right.id not in short
    finally:
        db.close()


def test_a_short_code_typed_at_the_counter_is_doubted_too():
    """ONE RULE, WHOEVER SUPPLIED IT.

    Trusting a code because a human asserted it would put the mark on the
    catalogue's mistakes and not on the ones made at the counter, and the
    funder does not care which of the two it was.
    """
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "")
        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code="1182", pharmacy_id=pharmacy.id)
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert known["origin"] == scheme_codes.SCHEME
        assert known["code"] == "1182"
        assert known["doubtful"] is True, known
        assert "cannot be a NAPPI" in known["said"], known["said"]
    finally:
        db.close()


def test_nothing_is_blocked_by_the_doubt():
    """The code is still stored and still sent.

    A pharmacy may know something this rule does not - a funder's own short
    code, a register that changed. What the doubt buys is a sentence on the
    screen, not a refusal to dispense or to claim.
    """
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "")
        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code="1182", pharmacy_id=pharmacy.id)
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]
        # Stored, readable, and what a claim line would carry.
        assert known["code"] == "1182"
    finally:
        db.close()


def test_correcting_it_teaches_the_catalogue_and_the_doubt_lifts():
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "1182")
        before = scheme_codes.for_products(db, aid.id, [product.id])[product.id]
        assert before["doubtful"] is True

        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code="007286", pharmacy_id=pharmacy.id)
        after = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert after["origin"] == scheme_codes.SCHEME
        assert after["code"] == "007286"
        assert after["doubtful"] is False, after
        assert after["said"] == ""
    finally:
        db.close()


def test_every_answer_carries_the_same_keys():
    """So no caller needs a guard. The screen reads `doubtful` and `said` on
    every row, including the ones where there is nothing to doubt."""
    db, pharmacy, aid = _shop()
    try:
        blank = _product(db, pharmacy, "NOTHING", "")
        general = _product(db, pharmacy, "GENERAL", "003064")
        typed = _product(db, pharmacy, "TYPED", "")
        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=typed.id,
                              code="007286", pharmacy_id=pharmacy.id)

        known = scheme_codes.for_products(
            db, aid.id, [blank.id, general.id, typed.id])
        for row in known.values():
            assert set(row) >= {"product_id", "code", "origin", "source",
                                "set_by", "updated_at", "doubtful", "said"}, row
    finally:
        db.close()


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
