"""A line with no code is marked. A short code is not.

WHAT THIS GUARDED, AND WHY THE RULE IT GUARDED IS GONE

This suite was written around one observation: Alliance Health, 18 October
2026, the four-digit code 1182, answered `A21 Drug/Tariff code/ICD not found`,
and approved once a real NAPPI went in its place. From that, `nappi_shaped`
required six to nine digits and every shorter code was marked on the line, in
the billing list, and in the count of lines the funder cannot identify.

The inference was wrong, and the production estate says so. Every claim this
pharmacy has filed through NH263, read on 19 November 2026:

    4 digits     26 sent     18 in an APPROVED claim   (69%)
    5 digits     25 sent     14 in an APPROVED claim   (56%)
    6 digits    186 sent     83 in an APPROVED claim   (45%)

Four fully-approved claims - FMH Gold, Alliance Health, Cimas USD, Cellmed
Zesa - carried four-digit codes. `A21` does not appear in the log at all, nor
does 1182: that was the rehearsal estate, before the 12 November cutover.
Meanwhile 5,875 of this catalogue's 8,000-odd coded products are four digits,
so the rule marked most of the shop. Reported from the counter:

    "4 digit codes are okay just as much as the 6 digit codes, there is no
    need to shame them"

1182 was refused for being the WRONG code for that medicine, not for being a
short one, and length cannot tell those apart. A mark that is wrong about most
of the lines it appears on teaches a dispenser to look past the one that is
right - which is the cost this file's own comments were already written to
avoid.

WHAT THIS SUITE GUARDS NOW: a line with NO code is still marked, because that
line really is rejected and it is the only thing left that is true. And a code
that has been paid is never called unpayable.

HOW FAR THE EVIDENCE GOES, said plainly: their reply carries no per-line
outcome, so a short code inside a PARTIAL claim cannot be cleared one way or
the other. The fully-approved claims are what this rests on.

See `qa/a-short-code-is-not-a-wrong-code.py`.

    python -m pytest tests/test_a_line_with_no_code_is_the_one_to_mark.py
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

def test_the_codes_that_were_actually_approved_are_usable():
    # Sent to NH263 and adjudicated: 007286 and 003064 in their own samples,
    # and 2160, 2193 and 11346 on claims the production estate approved.
    for code in ("007286", "003064", "2160", "2193", "11346"):
        assert scheme_codes.nappi_shaped(code), code


def test_a_code_this_pharmacy_has_been_paid_on_is_never_called_unusable():
    """The rule that marked 2160 marked a code that was PAID.

    This is the whole correction. 1182 was refused for being the wrong code
    for that medicine; 2160 is four digits too and sits on an approved claim.
    Length cannot tell the two apart, so it must not try.
    """
    assert scheme_codes.nappi_shaped("2160")
    assert scheme_codes.nappi_shaped("1182")


def test_nothing_is_not_a_code():
    """The one thing still worth marking. A line with nothing on it cannot be
    identified by any funder, and that is said on the line, in the billing
    list and in the count."""
    assert not scheme_codes.nappi_shaped("")
    assert not scheme_codes.nappi_shaped(None)
    assert not scheme_codes.nappi_shaped("   ")


# --- what the dispensary screen is told ------------------------------------

def test_a_short_catalogue_number_standing_in_says_nothing_about_itself():
    """The screen is silent about a code that may well be paid.

    It used to read "1182 is the pharmacy's catalogue number, not a NAPPI - a
    funder cannot identify the medicine from it and will reject the line",
    which was a claim about the funder that the funder's own log does not
    support.
    """
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "1182")
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert known["origin"] == scheme_codes.GENERAL
        assert known["code"] == "1182", known
        assert known.get("doubtful") is False, known
        assert known["said"] == "", known
    finally:
        db.close()


def test_a_six_digit_nappi_standing_in_says_nothing_either():
    """The ordinary case was always silent and still is - what changed is
    that the short case is silent too."""
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "ABACAVIR 300MG", "003064")
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert known["origin"] == scheme_codes.GENERAL
        assert known.get("doubtful") is False, known
        assert known["said"] == "", known
    finally:
        db.close()


def test_only_a_line_with_no_code_is_counted_as_unidentifiable():
    """`missing_for` drives the badge on the billing step.

    It used to count short codes too, so a basket of ordinary catalogue codes
    reported most of itself as about to be rejected - and the one line that
    genuinely had nothing was lost among them.
    """
    db, pharmacy, aid = _shop()
    try:
        blank = _product(db, pharmacy, "NOTHING AT ALL", "")
        short = _product(db, pharmacy, "SHORT CODE", "1182")
        long_ = _product(db, pharmacy, "A SIX DIGIT ONE", "007286")

        counted = scheme_codes.missing_for(
            db, aid.id, [blank.id, short.id, long_.id])
        assert counted == [blank.id], counted
    finally:
        db.close()


def test_a_short_code_typed_at_the_counter_is_taken_at_its_word():
    """ONE RULE, WHOEVER SUPPLIED IT - and the rule is now that a code is a
    code. A dispenser reading four digits off a box is answering the question
    the field asked, and arguing with them about the length was arguing from
    two samples."""
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "")
        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code="1182", pharmacy_id=pharmacy.id)
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert known["origin"] == scheme_codes.SCHEME
        assert known["code"] == "1182"
        assert known.get("doubtful") is False, known
        assert known["said"] == "", known
    finally:
        db.close()


def test_the_code_is_stored_and_sent_exactly_as_typed():
    """Unchanged by any of this, and the reason nothing was ever blocked: a
    pharmacy may know something this software does not."""
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "")
        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code="1182", pharmacy_id=pharmacy.id)
        known = scheme_codes.for_products(db, aid.id, [product.id])[product.id]
        assert known["code"] == "1182"
    finally:
        db.close()


def test_correcting_a_code_still_teaches_the_catalogue():
    """The mark lifting is no longer the point, because there is no mark. The
    correction reaching every future script still is."""
    db, pharmacy, aid = _shop()
    try:
        product = _product(db, pharmacy, "TENORIC 50/1.5", "1182")
        before = scheme_codes.for_products(db, aid.id, [product.id])[product.id]
        assert before["origin"] == scheme_codes.GENERAL

        scheme_codes.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code="007286", pharmacy_id=pharmacy.id)
        after = scheme_codes.for_products(db, aid.id, [product.id])[product.id]

        assert after["origin"] == scheme_codes.SCHEME
        assert after["code"] == "007286"
    finally:
        db.close()


def test_every_answer_carries_the_same_keys():
    """So no caller needs a guard. `doubtful` and `said` are still on every
    row - the screens have stopped reading `doubtful`, and removing a key an
    older build still asks for is a different change from removing the rule
    behind it."""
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
            assert row["doubtful"] is False, row
    finally:
        db.close()


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
