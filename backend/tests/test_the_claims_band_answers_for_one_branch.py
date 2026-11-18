"""The medical-aid figures belong to the branch on screen.

WHAT WAS WRONG.

`days_between` builds a day from six components and passes `branch_id` to five
of them. `_claims_by_day` took no branch at all. So a branch-filtered day
showed that branch's takings, scripts, customers and transactions beside the
WHOLE GROUP's claims: the allowance, the answered and refused counts, and the
shortfall - which sits in the same band, under a heading about patients, and
reads as the patients of the branch on screen.

WHY NOBODY SAW IT. No day in the data has two branches claiming, at any
pharmacy. Measured on production, 19 November 2026: 0 such days at pharmacies
1, 5, 7, 8 and 9. So the filtered and unfiltered readings have always been
identical, and the figures on screen have in fact been right - by luck, and
only until two branches claim on one day.

Asked from the counter, about Care Xpress Chinamano: "are you sure, the amount
of medical aids successfully claimed are correct here, are you retrieving
correct data". They were correct. The query was not.

WHAT IS PROVED HERE. Two branches claim on the same day, which production has
never yet done:

  * each branch's band reports its OWN claims, allowance and shortfall
  * a branch that raised nothing says nothing, rather than repeating a
    sibling's figures under its own name
  * the branches add up to the pharmacy, per currency
  * and the unfiltered view still answers for the whole pharmacy
"""
import os
import pathlib
import sys
import tempfile
from datetime import date, datetime

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

_DB = pathlib.Path(tempfile.gettempdir()) / "rx5000_claims_branch_test.db"
if _DB.exists():
    _DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_DB.as_posix()}"

from app import models, tenancy                              # noqa: E402
from app.database import Base, SessionLocal, engine           # noqa: E402
from app.services import dispensary_performance as perf       # noqa: E402
from app.tenancy import set_current_pharmacy                  # noqa: E402

Base.metadata.create_all(bind=engine)
set_current_pharmacy(1)

DAY = date(2026, 11, 18)
WHEN = datetime(2026, 11, 18, 10, 30)
AVONDALE, BORROWDALE, QUIET = 1, 2, 3


def _world():
    """Two branches claiming on one day, and a third that did nothing."""
    db = SessionLocal()
    tenancy.stamp(db)
    if db.get(models.Pharmacy, 1):
        return db

    db.add(models.Pharmacy(id=1, name="Two Branch Pharmacy"))
    db.commit()
    for bid, code, name in ((AVONDALE, "AVO", "Avondale"),
                            (BORROWDALE, "BOR", "Borrowdale"),
                            (QUIET, "QUI", "Quiet Street")):
        db.add(models.Branch(id=bid, code=code, name=name, pharmacy_id=1))
        db.commit()
    db.add(models.User(id=1, username="admin", password_hash="x",
                       full_name="The Administrator", role="admin",
                       pharmacy_id=1))
    db.commit()
    # A claim is NOT NULL on both of these, which is right: a claim with no
    # patient and no fund is not a claim.
    db.add(models.MedicalAid(id=1, name="A Society", scheme_code="AS"))
    db.commit()
    db.add(models.Patient(id=1, first_name="A", last_name="Patient",
                          pharmacy_id=1, medical_aid_id=1))
    db.commit()

    #: (branch, status, currency, claimed, approved, levy, patient_liable)
    work = [
        # Avondale: two answered in USD, one refused.
        (AVONDALE, "approved", "USD", 100.0, 100.0, 0.0, 0.0),
        (AVONDALE, "partial", "USD", 80.0, 50.0, 5.0, 30.0),
        (AVONDALE, "rejected", "USD", 40.0, 0.0, 0.0, 40.0),
        # Borrowdale: one answered in USD, one answered on a ZWG fund, one
        # refused. The ZWG one is why the allowance is kept per currency.
        (BORROWDALE, "approved", "USD", 25.0, 25.0, 0.0, 0.0),
        (BORROWDALE, "partial", "ZWG", 9000.0, 7000.0, 0.0, 12.5),
        (BORROWDALE, "rejected", "USD", 60.0, 0.0, 0.0, 60.0),
    ]
    for n, (branch, status, cur, claimed, approved, levy, liable) in enumerate(
            work, start=1):
        sale = models.Sale(id=n, sale_number=f"S{n:04d}", branch_id=branch,
                           pharmacy_id=1, total=claimed, status="paid",
                           created_at=WHEN, cashier_id=1)
        db.add(sale)
        db.commit()
        db.add(models.Claim(sale_id=n, claim_number=f"C{n:04d}",
                            patient_id=1, medical_aid_id=1,
                            pharmacy_id=1, status=status, currency_code=cur,
                            amount_claimed=claimed, amount_approved=approved,
                            levy=levy, patient_liable=liable,
                            created_at=WHEN))
        db.commit()
    return db


def _band(db, branch=None):
    return perf.the_day(db, DAY, DAY, branch_id=branch)


def test_each_branch_reports_its_own_claims():
    db = _world()
    try:
        avo = _band(db, AVONDALE)
        bor = _band(db, BORROWDALE)

        assert avo["aid_answered"] == 2, avo["aid_answered"]
        assert avo["aid_refused"] == 1, avo["aid_refused"]
        assert avo["aid_allowed"] == {"USD": 150.0}, avo["aid_allowed"]
        # 30 from the part-paid claim plus the whole 40 of the refused one.
        assert avo["shortfall"] == 70.0, avo["shortfall"]

        assert bor["aid_answered"] == 2, bor["aid_answered"]
        assert bor["aid_refused"] == 1, bor["aid_refused"]
        assert bor["aid_allowed"] == {"USD": 25.0, "ZWG": 7000.0}, (
            bor["aid_allowed"])
        assert bor["shortfall"] == 72.5, bor["shortfall"]
    finally:
        db.close()


def test_a_branch_that_raised_nothing_says_nothing():
    """The fault, stated as the thing it looked like on screen."""
    db = _world()
    try:
        quiet = _band(db, QUIET)
        assert quiet["aid_answered"] == 0, (
            f"Quiet Street raised no claim and its band reports "
            f"{quiet['aid_answered']} answered. That is another branch's work "
            f"under this branch's name.")
        assert quiet["aid_refused"] == 0, quiet["aid_refused"]
        assert quiet["aid_allowed"] == {}, quiet["aid_allowed"]
        assert quiet["shortfall"] == 0.0, (
            f"Quiet Street's shortfall reads {quiet['shortfall']}, which is "
            f"another branch's patients owing money under this heading.")
    finally:
        db.close()


def test_the_branches_add_up_to_the_pharmacy():
    db = _world()
    try:
        whole = _band(db)
        parts = [_band(db, b) for b in (AVONDALE, BORROWDALE, QUIET)]

        assert whole["aid_answered"] == sum(p["aid_answered"] for p in parts)
        assert whole["aid_refused"] == sum(p["aid_refused"] for p in parts)
        assert round(whole["shortfall"], 2) == round(
            sum(p["shortfall"] for p in parts), 2)
        # PER CURRENCY, because one sum across currencies is not a figure.
        for cur, value in whole["aid_allowed"].items():
            summed = round(sum(p["aid_allowed"].get(cur, 0.0)
                               for p in parts), 2)
            assert summed == round(value, 2), (cur, summed, value)
    finally:
        db.close()


def test_the_unfiltered_view_is_still_the_whole_pharmacy():
    db = _world()
    try:
        whole = _band(db)
        assert whole["aid_answered"] == 4, whole["aid_answered"]
        assert whole["aid_refused"] == 2, whole["aid_refused"]
        assert whole["aid_allowed"] == {"USD": 175.0, "ZWG": 7000.0}, (
            whole["aid_allowed"])
    finally:
        db.close()


def test_a_zwg_allowance_is_never_added_to_a_usd_one():
    """The sibling rule this shares a query with, and must not break."""
    db = _world()
    try:
        bor = _band(db, BORROWDALE)
        assert isinstance(bor["aid_allowed"], dict), bor["aid_allowed"]
        assert 7025.0 not in bor["aid_allowed"].values(), (
            "7000 ZWG and 25 USD have been added into one number, which is a "
            "figure of nothing - see `the-fund-code-decides-the-currency`")
    finally:
        db.close()


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"FAIL  {name}\n        {exc}")
    print("all passed" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)
