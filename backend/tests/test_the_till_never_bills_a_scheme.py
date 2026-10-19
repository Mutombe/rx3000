"""A claim is raised where the medicine is dispensed, and nowhere else.

WHAT THIS IS GUARDING

Two rules that were enforced by the markup and not by the server.

THE TILL CANNOT CLAIM. Both till screens have passed `allowAid={false}` for a
while, so no medical aid button is drawn - and `_settle_payment` went on
accepting one, from a single `payment_method` and from a line inside a split,
and would raise a real claim against a real funder for it. A rule that lives
only in the markup holds until somebody posts the request themselves, replays
an offline queue, or reads the API and does the obvious thing.

THE SCHEME'S SHARE IS NOT A TENDER. The amount due at the till was the sale's
whole total, so the only way to close the arithmetic on an adjudicated sale was
for the till to post the covered amount as a payment method called "medical
aid" - as though a cashier had been handed money by a funder standing at the
counter. It balanced the books by writing down something that did not happen,
and it is why a till appeared able to pay with a claim at all.

What the till collects is what the scheme left. That is the whole of it.

    python -m pytest tests/test_the_till_never_bills_a_scheme.py
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
_scratch = Path(tempfile.mkdtemp(prefix="rx5000-till-")) / "till.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_scratch.as_posix()}"
sys.path.insert(0, str(BACKEND))

import pytest                                                        # noqa: E402

from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (Claim, MedicalAid, Patient, Pharmacy,        # noqa: E402
                        Product, Sale, SaleItem, User)
from app import auth, tenancy                                        # noqa: E402
from app.routers import pos_router                                   # noqa: E402

_intended = f"sqlite:///{_scratch.as_posix()}"
if str(engine.url) != _intended:
    raise RuntimeError(
        "This suite writes sales and claims and must only do that in its own "
        f"scratch database.\n  it wanted: {_intended}\n  it got:    {engine.url}\n"
        "Run it on its own, or as pytest's only argument.")

Base.metadata.create_all(bind=engine)


def _counter(total=100.0, approved=0.0, status="approved"):
    """A sale on the till's list, adjudicated or not.

    `approved` is what the scheme took, so the patient is liable for the rest -
    which is the shape a dispensing arrives in.
    """
    db = job_session()
    tenancy.set_current_pharmacy(None)
    with tenancy.unscoped():
        for model in (Claim, SaleItem, Sale, Patient, MedicalAid, Product,
                      User, Pharmacy):
            db.query(model).delete()
    db.commit()

    pharmacy = Pharmacy(name="Till Test")
    db.add(pharmacy)
    db.commit()
    tenancy.set_current_pharmacy(pharmacy.id)

    user = User(username="cashier", full_name="Cashier", role="admin",
                password_hash=auth.hash_password("x"), active=True,
                pharmacy_id=pharmacy.id)
    aid = MedicalAid(name="Pinnacle Health", scheme_code="PIN",
                     currency_code="USD")
    db.add_all([user, aid])
    db.commit()

    patient = Patient(first_name="Jicama", last_name="Sun",
                      medical_aid_id=aid.id, medical_aid_number="2031320863",
                      pharmacy_id=pharmacy.id)
    db.add(patient)
    db.commit()

    sale = Sale(sale_number="INV261000008", patient_id=patient.id,
                total=total, subtotal=total, currency_code="USD",
                status="pending", pharmacy_id=pharmacy.id)
    db.add(sale)
    db.commit()

    if approved:
        db.add(Claim(claim_number="CLM1", sale_id=sale.id,
                     patient_id=patient.id, medical_aid_id=aid.id,
                     amount_claimed=total, amount_approved=approved,
                     patient_liable=round(total - approved, 2),
                     status=status, currency_code="USD",
                     pharmacy_id=pharmacy.id))
        db.commit()
    db.refresh(sale)
    return db, sale, user


class Tender:
    def __init__(self, method, amount, currency_code="USD"):
        self.method = method
        self.amount = amount
        self.currency_code = currency_code
        self.reference = ""
        self.wallet = ""
        self.phone = ""
        self.scheme = ""


class Body:
    """What the till posts. Only the fields `_settle_payment` reads."""

    def __init__(self, tenders=None):
        self.tenders = tenders or []
        self.part_payment = False
        self.claim_later = False
        self.claim_later_reason = ""


# --- the till cannot claim ------------------------------------------------

def test_a_medical_aid_method_is_refused_at_the_till():
    db, sale, user = _counter()
    try:
        with pytest.raises(Exception) as caught:
            pos_router._settle_payment(db, sale, "medical_aid", 0.0, 0, user,
                                       Body())
        said = str(getattr(caught.value, "detail", caught.value))
        assert "cannot be raised at the till" in said, said
        # And it names where it IS raised, because the person reading this has
        # a customer in front of them and needs the next step, not the rule.
        assert "dispensary" in said.lower(), said
    finally:
        db.close()


def test_a_medical_aid_line_inside_a_split_is_refused_too():
    """The split path was the one that used to bill a funder silently."""
    db, sale, user = _counter()
    try:
        with pytest.raises(Exception) as caught:
            pos_router._settle_payment(
                db, sale, "split", 0.0, 0, user,
                Body([Tender("cash", 40.0), Tender("medical_aid", 60.0)]))
        assert "cannot be raised at the till" in str(
            getattr(caught.value, "detail", caught.value))
    finally:
        db.close()


def test_nothing_is_stamped_on_a_sale_whose_tender_was_refused():
    """Refused before the sale is touched, so a rejected tender leaves it
    exactly as it was rather than half settled."""
    db, sale, user = _counter()
    try:
        with pytest.raises(Exception):
            pos_router._settle_payment(db, sale, "medical_aid", 0.0, 0, user,
                                       Body())
        db.refresh(sale)
        assert sale.status == "pending", sale.status
        assert sale.settled_at is None, sale.settled_at
        assert sale.settled_by_id is None, sale.settled_by_id
    finally:
        db.close()


# --- and asks only for what the scheme left -------------------------------

def test_the_till_collects_the_shortfall_and_the_sale_is_settled():
    """$100 dispensed, $93 on the scheme, $7 at the till - and that is paid.

    Before this the sale still wanted its whole $100, so $7 of cash left it
    part-paid and the only way to close it was a fictional tender for the
    scheme's $93.
    """
    db, sale, user = _counter(total=100.0, approved=93.0)
    try:
        pos_router._settle_payment(db, sale, "cash", 7.0, 0, user, Body())
        db.commit()
        db.refresh(sale)
        assert sale.status == "paid", sale.status
        assert sale.change_due in (0, 0.0), sale.change_due
    finally:
        db.close()


def test_a_refused_claim_leaves_the_whole_sale_at_the_till():
    """The scheme took nothing, so the patient owes all of it - the same rule
    the till's own screen uses for the figure it displays."""
    db, sale, user = _counter(total=100.0, approved=93.0, status="rejected")
    try:
        assert pos_router._scheme_share(db, sale) == 0.0
        # Seven dollars against a hundred is refused outright rather than
        # quietly recorded as a part payment: letting it through would settle
        # a sale for seven per cent of itself on the strength of a claim the
        # funder had already turned down.
        with pytest.raises(Exception) as caught:
            pos_router._settle_payment(db, sale, "cash", 7.0, 0, user,
                                       Body([Tender("cash", 7.0)]))
        said = str(getattr(caught.value, "detail", caught.value))
        assert "short by 93" in said, said
        db.refresh(sale)
        assert sale.status != "paid", sale.status
    finally:
        db.close()


def test_a_held_claim_covers_nothing():
    """It has not been sent, so no funder has promised anything. Treating it
    as cover would hand over medicine against money nobody has agreed to."""
    db, sale, user = _counter(total=100.0, approved=93.0, status="deferred")
    try:
        assert pos_router._scheme_share(db, sale) == 0.0
    finally:
        db.close()


def test_an_ordinary_cash_sale_is_unchanged():
    """No claim, so nothing comes off and the till asks for the total."""
    db, sale, user = _counter(total=20.0)
    try:
        assert pos_router._scheme_share(db, sale) == 0.0
        pos_router._settle_payment(db, sale, "cash", 20.0, 0, user, Body())
        db.commit()
        db.refresh(sale)
        assert sale.status == "paid", sale.status
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
