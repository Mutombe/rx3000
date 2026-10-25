"""The same dispensing is not put to the funder twice.

WHAT THIS IS GUARDING

CLM261000044 asked BonVie for three medicines worth ZWG 10,008.02 on 25
October 2026 and came back "Claim has been rejected, suspected for duplicate
request", twice over, with every penny of it handed to the patient. Nothing in
it duplicated anything else in it: three distinct NAPPI codes, 020079, 021001
and 020296, so the two amoxycillins on it were never the problem.

What it repeated was AMOXYCILLIN 250MG x30, dispensed that same day, which
BonVie had ALREADY APPROVED under CLM261000040 twenty-three minutes earlier.
They match on the dispensing - member, medicine, quantity, service date - and
not on our claim number, which was new both times and did not save it. So
MIRENA at ZWG 9,966.56 went down with the repeat, having duplicated nothing.

These are the cases that keep `claim_switch.already_paid_for` honest, and the
ones that matter most are the four where it must NOT fire: a refusal is the
ordinary reason a claim is corrected and sent again, a reversal gives the
dispensing back, yesterday is not today, and a pharmacy with no switch has not
asked anybody twice. A guard that holds a claim nobody is holding costs the
pharmacy the whole claim just as surely as the duplicate did.

Nothing here reaches a network: `urlopen` is replaced with one that refuses, so
a claim that slips past the check fails visibly instead of quietly going out.

    python tests/test_a_dispensing_is_not_claimed_twice.py
"""
import os
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
# A scratch database, set before the application is imported.
_scratch = Path(tempfile.mkdtemp(prefix="rx5000-twice-")) / "twice.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_scratch.as_posix()}"
sys.path.insert(0, str(BACKEND))

from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (Branch, Claim, ClaimEvent, Funder,           # noqa: E402
                        GatewayTransaction, MedicalAid, Patient, Pharmacy,
                        Product, Sale, SaleItem, Setting, SwitchDocument)
from app import tenancy                                              # noqa: E402
from app.services import claim_switch, claims_engine                 # noqa: E402

# THE SCRATCH DATABASE HAS TO HAVE WON. `setup_function` deletes whole tables
# unscoped, so pointed at a developer's own database it would empty the shop.
# The line above only takes effect if nothing imported `app.database` first,
# which is exactly what happens under `pytest tests/`.
_intended = f"sqlite:///{_scratch.as_posix()}"
if str(engine.url) != _intended:
    raise RuntimeError(
        "This suite deletes whole tables unscoped and must only ever do that "
        f"in its own scratch database.\n  it wanted: {_intended}\n  it got:    "
        f"{engine.url}\nSomething imported app.database before this file did. "
        "Run this file on its own:\n  python "
        "tests/test_a_dispensing_is_not_claimed_twice.py")

Base.metadata.create_all(bind=engine)

_REAL_URLOPEN = urllib.request.urlopen

#: Noon on the day of the BonVie claims, which is the day everything here is on.
TODAY = datetime(2026, 10, 25, 12, 0)


class _Refused(Exception):
    """Nothing in this suite is allowed to reach a counterparty."""


def _never(*_args, **_kwargs):
    raise _Refused("a claim left the building, and none should have")


def setup_function(*_):
    tenancy.set_current_pharmacy(None)
    urllib.request.urlopen = _never
    db = job_session()
    try:
        with tenancy.unscoped():
            for model in (SwitchDocument, GatewayTransaction, ClaimEvent,
                          Claim, SaleItem, Sale, Patient, Funder, MedicalAid,
                          Product, Setting, Branch, Pharmacy):
                db.query(model).delete()
        db.commit()
    finally:
        db.close()


def teardown_function(*_):
    tenancy.set_current_pharmacy(None)
    urllib.request.urlopen = _REAL_URLOPEN


class Shop:
    """The rows a claim needs behind it, kept together for the tests."""

    def __init__(self, pharmacy, branch, aid, patient, amoxil, mirena):
        self.pharmacy = pharmacy
        self.branch = branch
        self.aid = aid
        self.patient = patient
        self.amoxil = amoxil
        self.mirena = mirena


def _shop(db, *, switch="HEALTH_263") -> Shop:
    """A pharmacy, BonVie, a fund on a switch, Shingairai, and two medicines.

    THE FUND IS HELD IN THE SHOP'S OWN CURRENCY, which the real one is not -
    BonVie settled Shingairai's claim in ZWG. It is dollars here so that every
    case below turns on the duplicate: a fund in the other currency is refused
    by `route` before the duplicate is ever reached, and each of these tests
    would then pass without testing anything.
    """
    pharmacy = Pharmacy(name="Demonstration Pharmacy")
    db.add(pharmacy)
    db.commit()
    db.add(Setting(key="company.ahfoz_number", value="270822",
                   pharmacy_id=pharmacy.id))
    db.commit()
    tenancy.set_current_pharmacy(pharmacy.id)

    branch = Branch(pharmacy_id=pharmacy.id, code="MAIN", name="Main Street")
    aid = MedicalAid(name="BonVie Medical Aid", scheme_code="BON",
                     currency_code="USD")
    db.add_all([branch, aid])
    db.commit()
    db.add(Funder(funder_id="BONVIE", name="BonVie Medical Aid",
                  switch_id=switch, medical_aid_id=aid.id,
                  currency_code="USD", switch_funder_code="BON",
                  switch_submission_code="BONZWG", switch_fund_code="BONZW",
                  active=True))
    amoxil = Product(name="AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES",
                     nappi_code="020079", category="medicine",
                     pharmacy_id=pharmacy.id)
    mirena = Product(name="MIRENA", nappi_code="021001", category="medicine",
                     pharmacy_id=pharmacy.id)
    patient = Patient(first_name="Shingairai", last_name="Mapombwa",
                      medical_aid_id=aid.id, medical_aid_number="13532331",
                      dependent_code="00", id_number="631234567",
                      date_of_birth=datetime(1984, 3, 9).date(),
                      pharmacy_id=pharmacy.id)
    db.add_all([amoxil, mirena, patient])
    db.commit()
    return Shop(pharmacy, branch, aid, patient, amoxil, mirena)


def _sale(db, shop, lines, *, number, when=TODAY, total=None):
    """A dispensing: `lines` is (product, quantity, line total)."""
    money = total if total is not None else sum(line[2] for line in lines)
    sale = Sale(sale_number=number, patient_id=shop.patient.id,
                total=money, subtotal=money, currency_code="USD",
                pharmacy_id=shop.pharmacy.id, branch_id=shop.branch.id,
                created_at=when)
    db.add(sale)
    db.commit()
    for product, quantity, line_total in lines:
        db.add(SaleItem(sale_id=sale.id, product_id=product.id,
                        description=product.name, quantity=quantity,
                        unit_price=round(line_total / max(quantity, 1), 4),
                        line_total=line_total,
                        pharmacy_id=shop.pharmacy.id))
    db.commit()
    db.refresh(sale)
    return sale


def _claimed(db, shop, sale, *, number, status="approved", reversed_at=None):
    """A claim the funder has already been given, in whatever state."""
    claim = Claim(claim_number=number, sale_id=sale.id,
                  patient_id=shop.patient.id, medical_aid_id=shop.aid.id,
                  amount_claimed=sale.total, amount_approved=sale.total,
                  currency_code="USD", status=status, reversed_at=reversed_at,
                  submitted_at=sale.created_at, created_at=sale.created_at)
    db.add(claim)
    db.commit()
    return claim


def _again(db, shop, *, number="INV261000059", when=TODAY):
    """The dispensing BonVie refused: amoxycillin x30 and MIRENA."""
    return _sale(db, shop, [(shop.amoxil, 30, 38.27),
                            (shop.mirena, 1, 9966.56)],
                 number=number, when=when)


# --- the claim that was refused, and is now not sent -----------------------

def test_a_medicine_the_funder_has_already_approved_is_not_sent_again():
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040")

        said = claim_switch.already_paid_for(db, _again(db, shop), shop.patient)

        assert said, "the repeat was not seen at all"
        assert "CLM261000040" in said, said
        assert "AMOXYCILLIN" in said, said
        # And it says what to do about it, because the person reading it is at
        # a counter with a patient in front of them.
        assert "leave it off" in said, said
    finally:
        db.close()


def test_the_claim_is_held_and_nothing_leaves_the_building():
    """The whole point: no call, and the claim on the deferred screen."""
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040")
        sale = _again(db, shop)

        claim = claims_engine.submit_claim(db, sale, shop.patient)
        db.commit()

        # `urlopen` refuses in this suite, so had it been sent the reason would
        # be a switch that could not be reached rather than the duplicate.
        assert claim.status == "deferred", claim.status
        assert "CLM261000040" in (claim.deferred_reason or ""), \
            claim.deferred_reason
        assert claim.submitted_at is None, claim.submitted_at
        assert db.query(GatewayTransaction).count() == 0
        # The patient owes it for now, because no funder has agreed to anything.
        assert claim.patient_liable == sale.total, claim.patient_liable
    finally:
        db.close()


def test_the_reason_fits_the_column_it_is_kept_in():
    """`deferred_reason` is 200 characters and the screen reads it."""
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040")

        said = claim_switch.already_paid_for(db, _again(db, shop), shop.patient)

        assert len(said) <= 200, f"{len(said)}: {said}"
        # Nothing chopped: it ends in a full stop rather than mid-word.
        assert said.endswith("."), said
        # And the medicine was shortened at a word, not through its bracket:
        # "AMOXYCILLIN 250MG 1000S (CAP" reads like a fault in the name.
        assert "(CAP " not in said, said
        assert "AMOXYCILLIN 250MG 1000S for this patient" in said, said
    finally:
        db.close()


def test_leaving_the_repeated_medicine_off_sends_the_rest():
    """MIRENA duplicated nothing, and it has to be claimable on its own.

    This is the escape hatch, and without it the sentence above would be
    advice into a dead end: the capture screen's own drop, narrowing what is
    sent, has to clear the hold.
    """
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040")
        sale = _again(db, shop)

        just_mirena = [item for item in sale.items
                       if item.product_id == shop.mirena.id]
        assert len(just_mirena) == 1, just_mirena

        assert claim_switch.already_paid_for(
            db, sale, shop.patient, lines=just_mirena) == ""
    finally:
        db.close()


# --- and the four cases where it must not fire ----------------------------

def test_a_claim_the_funder_refused_does_not_block_a_corrected_one():
    """Being refused once is the ordinary reason a claim is sent again.

    A rejection read as a payment would make every corrected claim unsendable,
    which is a worse fault than the one this guard is for.
    """
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000043")
        _claimed(db, shop, first, number="CLM261000043", status="rejected")

        assert claim_switch.already_paid_for(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


def test_a_claim_that_was_reversed_gives_the_dispensing_back():
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040",
                 reversed_at=TODAY + timedelta(minutes=5))

        assert claim_switch.already_paid_for(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


def test_yesterdays_claim_is_not_todays_dispensing():
    """A repeat prescription dispensed monthly is not a duplicate."""
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000001",
                      when=TODAY - timedelta(days=1))
        _claimed(db, shop, first, number="CLM261000001")

        assert claim_switch.already_paid_for(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


def test_a_pharmacy_with_no_switch_has_not_asked_anybody_twice():
    """The module's own rule: nothing changes for a shop that claims here.

    A dispensary adjudicating its own claims has put nothing to a funder, so
    there is no duplicate to refuse and no claim to hold.
    """
    db = job_session()
    try:
        shop = _shop(db, switch="SIMULATED")
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040")

        assert claim_switch.already_paid_for(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


# --- and the things that are not the same dispensing ----------------------

def test_a_different_quantity_is_a_different_dispensing():
    """Seven days of a course is not the thirty they already hold."""
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 21, 26.79)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040")

        assert claim_switch.already_paid_for(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


def test_another_patients_claim_is_not_this_patients_repeat():
    db = job_session()
    try:
        shop = _shop(db)
        other = Patient(first_name="Rungano", last_name="Chirwa",
                        medical_aid_id=shop.aid.id,
                        medical_aid_number="13532999", dependent_code="00",
                        pharmacy_id=shop.pharmacy.id)
        db.add(other)
        db.commit()
        theirs = Sale(sale_number="INV261000041", patient_id=other.id,
                      total=38.27, subtotal=38.27, currency_code="USD",
                      pharmacy_id=shop.pharmacy.id, branch_id=shop.branch.id,
                      created_at=TODAY)
        db.add(theirs)
        db.commit()
        db.add(SaleItem(sale_id=theirs.id, product_id=shop.amoxil.id,
                        description=shop.amoxil.name, quantity=30,
                        unit_price=1.28, line_total=38.27,
                        pharmacy_id=shop.pharmacy.id))
        db.commit()
        db.refresh(theirs)
        db.add(Claim(claim_number="CLM261000041", sale_id=theirs.id,
                     patient_id=other.id, medical_aid_id=shop.aid.id,
                     amount_claimed=38.27, currency_code="USD",
                     status="approved", created_at=TODAY))
        db.commit()

        assert claim_switch.already_paid_for(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


def test_a_claim_the_funder_is_still_deciding_counts_as_theirs():
    """A pended claim is money that has not arrived, not money refused.

    Sending the same dispensing again while they are deciding is the duplicate
    they refuse, so `submitted` is one of the states that holds it.
    """
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040", status="submitted")

        said = claim_switch.already_paid_for(db, _again(db, shop), shop.patient)
        assert "CLM261000040" in said, said
    finally:
        db.close()


def test_the_repeat_counts_the_other_medicines_without_losing_the_first():
    """Two repeated lines, and the sentence still names one and counts the rest."""
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27),
                                 (shop.mirena, 1, 9966.56)],
                      number="INV261000043")
        _claimed(db, shop, first, number="CLM261000043")

        said = claim_switch.already_paid_for(db, _again(db, shop), shop.patient)

        assert "CLM261000043" in said, said
        assert "One more medicine" in said, said
    finally:
        db.close()


# --- what a funder has merely SEEN, which is said and not acted on --------

def test_a_line_the_funder_refused_today_is_said_and_not_held():
    """The other half: BonVie remembers a dispensing it refused.

    Six refusals on 25 October 2026 - a line left off, a claim number they had
    never seen, and a reversal they confirmed - because what they remember is
    the dispensing. It must not hold the claim, because correcting a refused
    claim is how a pharmacy gets paid, and it must be said.
    """
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000043")
        _claimed(db, shop, first, number="CLM261000043", status="rejected")
        sale = _again(db, shop)

        # Not held.
        assert claim_switch.already_paid_for(db, sale, shop.patient) == ""
        # And said.
        said = claim_switch.seen_before(db, sale, shop.patient)
        assert "CLM261000043" in said, said
        assert "AMOXYCILLIN" in said, said
        assert "duplicate" in said, said
    finally:
        db.close()


def test_a_reversal_gives_the_money_back_and_not_the_dispensing():
    """BonVie confirmed "Successfully reversed" and refused it anyway.

    So a reversed claim stops blocking a claim - the funder is not holding it
    and may pay it - and still counts as one they have seen.
    """
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040", status="reversed",
                 reversed_at=TODAY + timedelta(minutes=5))
        sale = _again(db, shop)

        assert claim_switch.already_paid_for(db, sale, shop.patient) == ""
        assert "CLM261000040" in claim_switch.seen_before(db, sale,
                                                          shop.patient)
    finally:
        db.close()


def test_the_same_sale_sent_twice_is_the_case_it_is_for():
    """`already_paid_for` ignores this sale's own claims; this must not.

    The commonest resend of all is this very dispensing going again, and a
    note that stayed quiet about it would miss the only case that cost
    anything.
    """
    db = job_session()
    try:
        shop = _shop(db)
        sale = _again(db, shop)
        mine = _claimed(db, shop, sale, number="CLM261000044",
                        status="rejected")

        # Its own claim is not read as somebody else's, which would have the
        # panel tell a pharmacist about the claim they are looking at.
        assert claim_switch.seen_before(db, sale, shop.patient,
                                        not_claim=mine.id) == ""
        # And read from the claim about to be raised, it is said.
        said = claim_switch.seen_before(db, sale, shop.patient)
        assert "CLM261000044" in said, said
    finally:
        db.close()


def test_a_funder_holding_the_claim_is_not_described_as_having_let_it_go():
    """One fact at a time: `already_paid_for` owns the held case."""
    db = job_session()
    try:
        shop = _shop(db)
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000040")
        _claimed(db, shop, first, number="CLM261000040", status="approved")
        sale = _again(db, shop)

        assert claim_switch.seen_before(db, sale, shop.patient) == ""
        assert "CLM261000040" in claim_switch.already_paid_for(
            db, sale, shop.patient)
    finally:
        db.close()


def test_nothing_is_said_where_the_scheme_has_no_switch():
    db = job_session()
    try:
        shop = _shop(db, switch="SIMULATED")
        first = _sale(db, shop, [(shop.amoxil, 30, 38.27)],
                      number="INV261000043")
        _claimed(db, shop, first, number="CLM261000043", status="rejected")

        assert claim_switch.seen_before(
            db, _again(db, shop), shop.patient) == ""
    finally:
        db.close()


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        setup_function()
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {name}  {e or 'assertion failed'}")
        except Exception as e:                         # noqa: BLE001
            failures += 1
            print(f"ERROR {name}  {type(e).__name__}: {e}")
        finally:
            teardown_function()
    print(f"\n{failures} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)
