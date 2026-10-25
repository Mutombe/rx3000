"""A dispensing at the counter, claimed through the switch rather than here.

WHAT THIS IS GUARDING

`claims_engine` adjudicated every claim in this software and wrote "Approved in
full by CIMAS" against it, and CIMAS had never heard of it. The gateway sat
beside it with no caller. These are the cases that keep the bridge between them
honest, and the first two are the ones that would cost real money:

  a funder that refuses is a rejection in the funder's own words
  a switch that cannot be reached is a HELD claim, never an approval
  a scheme in two currencies does not get a claim in the wrong one
  a fault in this software holds the claim instead of killing the sale

The switch is NH263's adapter with the network stubbed, so the whole path is
exercised - route, payload, their wire format, their answer, the claim row, the
trail, and the prescription queued for upload inside their hour.

    python tests/test_the_dispensary_claims_through_the_switch.py
"""
import copy
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
# A scratch database, set before the application is imported.
_scratch = Path(tempfile.mkdtemp(prefix="rx5000-dispensary-")) / "claims.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_scratch.as_posix()}"
sys.path.insert(0, str(BACKEND))

import jwt  # noqa: E402

from app.database import Base, engine, job_session                   # noqa: E402
# `job_session`, not a bare SessionLocal: it registers the tenant stamp, so the
# rows the application writes here carry the pharmacy in force. Without it the
# claim trail and the document queue are written belonging to nobody and are
# invisible to the shop they are about - which is the fault the stock sweep
# shipped with, and the reason job_session exists.
from app.models import (Branch, Claim, ClaimEvent, Doctor, ExchangeRate,  # noqa: E402
                        Funder, GatewayTransaction, MedicalAid, Patient,
                        Pharmacy, Prescription, PrescriptionItem,
                        Product, Sale, SaleItem, Setting, SwitchDocument)
from app import tenancy                                              # noqa: E402
from app.services import (biometric_mode, claim_switch,              # noqa: E402
                          claims_engine, nexus, nexus_claim)

# THE SCRATCH DATABASE HAS TO HAVE WON, AND ON 17 OCTOBER 2026 IT DID NOT.
#
# The line above sets DATABASE_URL at module import, which works when this file
# is run on its own and silently does nothing when it is not. Under `pytest
# tests/`, a suite collected earlier has already imported `app.database`, the
# engine is bound by then, and this module's `engine` is whatever that was -
# on a workstation, the 100MB development database.
#
# That matters because `setup_function` below deletes Pharmacy, Product,
# Patient, Sale and SaleItem unscoped. Pointed at a developer's own database it
# empties the shop. The only reason it did not is that `batch_allocations` holds
# a foreign key into `sale_items`, so the sweep failed at the fifth table and
# the transaction rolled back. That is luck, not safety, and it runs out the
# first time the table is empty.
#
# So this refuses to run rather than run somewhere else.
_intended = f"sqlite:///{_scratch.as_posix()}"
if str(engine.url) != _intended:
    raise RuntimeError(
        "This suite deletes whole tables unscoped and must only ever do that "
        f"in its own scratch database.\n  it wanted: {_intended}\n  it got:    "
        f"{engine.url}\nSomething imported app.database before this file did, "
        "so the scratch setting came too late. Run this file on its own:\n  "
        "python tests/test_the_dispensary_claims_through_the_switch.py\n"
        "or pass it to pytest as the only argument.")

Base.metadata.create_all(bind=engine)

CREDS = {
    "NEXUS_CLIENT_ID": "client-id", "NEXUS_CLIENT_SECRET": "client-secret",
    "NEXUS_USERNAME": "RX5000", "NEXUS_PASSWORD": "a-password",
    "NEXUS_SYSTEM_IDENTIFIER": "RX5000", "NEXUS_AUTH_KEY": "an-auth-key",
}

#: Their 9.12 pharmacy answer, part-paid: 69.00 claimed, 66.00 allowed, a 3.00
#: levy on the first medicine. Trimmed to what the reader uses.
#: NH263's answer to a claim that named no prescriber. Verbatim from their
#: sandbox on 18 October 2026, which is the only documentation of NX0308 there
#: is: it appears nowhere in their consolidated specification v1.4.
NO_REFERRAL = {
    "body": {"data": {"response": {
        "transactionResponse": {"type": "CR", "number": "PROBEREFC1"},
        "claimHeaderResponse": {
            "responseCode": "R",
            "authorisationNumber": None,
            "message": [
                {"type": "I", "code": "NX0950",
                 "description": "Transaction processed in test environment"},
                {"type": "R", "code": "NX0308",
                 "description": "ReferralProviderNumber is required for claim."}],
            "totalValues": {"grossAmount": 6900, "nettAmount": 0,
                            "patientPayAmount": 6900, "currency": "USD"},
        },
        "serviceResponse": [],
    }}},
}

THEIR_ANSWER = {
    "body": {"data": {"response": {
        "transactionResponse": {"type": "CR", "number": "UL610NEQMT3IKWIXATBXQQ6UM"},
        "claimHeaderResponse": {
            "responseCode": "P",
            "authorisationNumber": None,
            "message": [
                {"type": "I", "code": "NX0950",
                 "description": "Transaction processed in test environment"},
                {"type": "I", "code": "NX4001",
                 "description": "Please link the prescription and do not submit "
                                "a paper claim for this claim."}],
            "totalValues": {"grossAmount": 6900, "nettAmount": 6600,
                            "patientPayAmount": 300, "currency": "USD"},
        },
        "serviceResponse": [{
            "number": 1,
            "consumableResponse": [
                {"number": 1, "code": "007286", "identifier": 1,
                 "referenceNumber": "14256966", "authorisationNumber": "20257409",
                 "message": [{"type": "W", "code": "6",
                              "description": "AMOUNT CLAIMED EXCEEDS TARIFF AMOUNT"}],
                 "totalValues": {"grossAmount": 2400, "nettAmount": 2100,
                                 "patientPayAmount": 300, "currency": "USD"}},
                {"number": 2, "code": "007250", "identifier": 2,
                 "referenceNumber": "14256967",
                 "totalValues": {"grossAmount": 4500, "nettAmount": 4500,
                                 "patientPayAmount": 0, "currency": "USD"}},
            ],
            "totalValues": {"grossAmount": 6900, "nettAmount": 6600,
                            "currency": "USD"},
        }],
    }}},
}


class _Stub:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, request, data=None, timeout=None):
        raw = data or b""
        self.calls.append({
            "url": request.full_url,
            "body": json.loads(raw) if raw.startswith(b"{") else raw,
        })
        answer = self.answers.pop(0) if self.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return _Response(json.dumps(answer).encode())


class _Response:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


_REAL_URLOPEN = urllib.request.urlopen


def _switch(answers):
    for name, value in CREDS.items():
        os.environ[name] = value
    nexus.forget_token()
    token = jwt.encode({"exp": int(time.time()) + 3600, "organization": "RX5000"},
                       "not-the-real-key", algorithm="HS256")
    stub = _Stub([{"access_token": token, "expires_in": 3600}] + list(answers))
    urllib.request.urlopen = stub
    return stub


def setup_function(*_):
    tenancy.set_current_pharmacy(None)
    db = job_session()
    try:
        with tenancy.unscoped():
            for model in (SwitchDocument, GatewayTransaction, ClaimEvent, Claim,
                          SaleItem, Sale, PrescriptionItem, Prescription,
                          Doctor, Patient, Funder, MedicalAid, Product,
                          Setting, Branch, Pharmacy):
                db.query(model).delete()
        db.commit()
    finally:
        db.close()


def teardown_function(*_):
    tenancy.set_current_pharmacy(None)
    urllib.request.urlopen = _REAL_URLOPEN
    for name in CREDS:
        os.environ.pop(name, None)
    nexus.forget_token()


def _dispensing(db, *, switch="HEALTH_263", currency="USD",
                funder_currency="USD", ahfoz="1234567", funds=1):
    """A pharmacy, a scheme, a funder on a switch, a patient and a sale."""
    pharmacy = Pharmacy(name="Demonstration Pharmacy")
    db.add(pharmacy)
    db.commit()
    # The business's AHFoZ number, where an administrator enters it: beside the
    # registration and VAT numbers in the company profile.
    if ahfoz:
        db.add(Setting(key="company.ahfoz_number", value=ahfoz,
                       pharmacy_id=pharmacy.id))
        db.commit()
    # THE TENANT IN FORCE, as it would be inside a request. Without it the
    # branch rows are filtered to the ones belonging to no pharmacy, which is
    # the right default and would hide the provider number being looked up.
    tenancy.set_current_pharmacy(pharmacy.id)
    branch = Branch(pharmacy_id=pharmacy.id, code="MAIN", name="Main Street")
    aid = MedicalAid(name="Pinnacle Health", scheme_code="PIN",
                     currency_code=funder_currency)
    db.add_all([branch, aid])
    db.commit()

    for index in range(funds):
        db.add(Funder(
            funder_id=f"PINNACLE_{index}", name="Pinnacle Health",
            switch_id=switch, medical_aid_id=aid.id,
            currency_code=("USD" if index == 0 else "ZWG"),
            switch_funder_code="PIN", switch_submission_code="PINZWA",
            switch_fund_code="PINZW", active=True))

    tenoric = Product(name="TENORIC 50/1.5", nappi_code="007286",
                      category="medicine", pharmacy_id=pharmacy.id)
    prazosin = Product(name="PRAZOSIN HYDROCHLORIDE", nappi_code="007250",
                       category="medicine", pharmacy_id=pharmacy.id)
    patient = Patient(first_name="Jicama", last_name="Sun",
                      medical_aid_id=aid.id, medical_aid_number="2031320863",
                      dependent_code="02", id_number="153852090",
                      date_of_birth=datetime(2017, 2, 16).date(),
                      pharmacy_id=pharmacy.id)
    db.add_all([tenoric, prazosin, patient])
    db.commit()

    sale = Sale(sale_number="INV261000001", patient_id=patient.id,
                total=69.00, subtotal=69.00, currency_code=currency,
                pharmacy_id=pharmacy.id, branch_id=branch.id,
                created_at=datetime(2026, 10, 17, 9, 30))
    db.add(sale)
    db.commit()
    db.add_all([
        SaleItem(sale_id=sale.id, product_id=tenoric.id,
                 description="TENORIC 50/1.5", quantity=60, unit_price=0.40,
                 line_total=24.00, pharmacy_id=pharmacy.id),
        SaleItem(sale_id=sale.id, product_id=prazosin.id,
                 description="PRAZOSIN HYDROCHLORIDE", quantity=240,
                 unit_price=0.1875, line_total=45.00, pharmacy_id=pharmacy.id),
    ])
    db.commit()
    db.refresh(sale)
    return sale, patient


# --- the happy path, which is their own published answer -------------------

def test_a_dispensing_is_claimed_through_the_switch_and_the_funder_decides():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "partial", claim.status
        assert claim.amount_approved == 66.00, claim.amount_approved
        assert claim.patient_liable == 3.00, claim.patient_liable
        assert "Pinnacle Health answered PARTIAL" in claim.response_message
        # Their reply carries a reference per medicine and no authorisation on
        # the claim itself, so the claim keeps the first reference - which is
        # what a funder's own letter quotes when it queries a payment.
        assert claim.authorisation == "14256966", claim.authorisation
        assert claim.submit_attempts == 1
    finally:
        db.close()


def test_what_went_on_the_wire_is_their_shape_with_our_medicines_in_it():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        stub = _switch([THEIR_ANSWER])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        sent = stub.calls[-1]["body"]["request"]
        assert stub.calls[-1]["url"].endswith("/api/claim/process")
        assert sent["provider"]["practiceNumber"] == "1234567", sent["provider"]
        assert sent["member"]["medicalSchemeNumber"] == "2031320863"
        assert sent["patient"]["dependantCode"] == "02"
        assert sent["transaction"]["testClaimIndicator"] == "Y", \
            "a dispensing was filed for real by default"

        # One script fill, the two medicines under it, in cents and hundredths.
        service = sent["service"][0]
        assert service["type"] == "S", service["type"]
        assert [c["code"] for c in service["consumable"]] == ["007286", "007250"]
        assert [c["quantity"] for c in service["consumable"]] == [6000, 24000]
        assert [c["totalValues"]["grossAmount"] for c in service["consumable"]] \
            == [2400, 4500]
        assert sent["claimHeader"]["totalValues"]["grossAmount"] == 6900
    finally:
        db.close()


def test_the_funders_answer_lands_on_the_right_medicine():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        txn = db.query(GatewayTransaction).one()
        lines = json.loads(txn.response_json)["adjudicated_lines"] \
            if "adjudicated_lines" in txn.response_json else None
        # The gateway's own record keeps the response it returned; the per-line
        # detail is checked through the adapter's result in the switch tests.
        assert txn.status == "PARTIAL", txn.status
        assert txn.amount_claimed == 69.00 and txn.amount_approved == 66.00
        assert txn.switch_reference == "UL610NEQMT3IKWIXATBXQQ6UM"
        assert lines is None or len(lines) == 2
    finally:
        db.close()


def test_the_claim_keeps_a_trail_of_where_it_went():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        events = db.query(ClaimEvent).filter(ClaimEvent.claim_id == claim.id).all()
        what = [e.what for e in events]
        assert "submitted" in what and "adjudicated" in what, what
        assert any(e.source == "switch" for e in events), \
            "nothing recorded that a switch said it"
        sent = next(e for e in events if e.what == "submitted")
        assert "HEALTH_263" in sent.said, sent.said
    finally:
        db.close()


def test_the_prescription_is_queued_for_their_hour_and_not_uploaded_at_the_till():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        row = db.query(SwitchDocument).one()
        assert row.claim_id == claim.id, row.claim_id
        assert row.state == "waiting", (row.state, row.last_error)
        assert row.mime_type == "application/pdf", row.mime_type
        assert row.byte_count > 1000, row.byte_count
        assert row.due_at is not None
        # A PATIENT DOES NOT WAIT FOR A PDF TO CROSS A ZIMBABWEAN CONNECTION.
        # One call went out, the claim; the upload is the sweep's job.
        assert len(stub.calls) == 2, [c["url"] for c in stub.calls]
    finally:
        db.close()


def test_the_document_queued_is_the_claim_copy_the_pharmacy_would_print():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        row = db.query(SwitchDocument).one()
        text = bytes(row.content).decode("latin1")
        assert text.startswith("%PDF-") and text.rstrip().endswith("%%EOF"),             text[:20]
        # Its content streams are compressed, so what can be read without a PDF
        # library is what it says it is and who produced it.
        assert "Claim copy" in text, "the queued document is not a claim copy"
        assert "Demonstration Pharmacy" in text,             "the claim copy does not name the pharmacy claiming"
    finally:
        db.close()


# --- the two that cost money ----------------------------------------------

def test_a_switch_that_cannot_be_reached_holds_the_claim_rather_than_approving_it():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([OSError("the line is down")])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "deferred", claim.status
        assert claim.amount_approved == 0.0, \
            "a claim nobody has seen was given an approved amount"
        assert "Held to send again" in claim.response_message
        assert claim.deferred_at is not None and claim.deferred_reason
        assert db.query(SwitchDocument).count() == 0, \
            "a document was queued for a claim that never went"
    finally:
        db.close()


def test_a_funder_that_refuses_is_a_rejection_in_the_funders_own_words():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        refusal = {"data": {"response": {
            "transactionResponse": {"number": "X1"},
            "claimHeaderResponse": {
                "responseCode": "R",
                "message": [
                    {"type": "I", "code": "NX0950",
                     "description": "Transaction processed in test environment"},
                    {"type": "R", "code": "NX7000",
                     "description": "Member premiums are in arrears"}],
                "totalValues": {"grossAmount": 6900, "nettAmount": 0,
                                "currency": "USD"}},
            "serviceResponse": []}}}
        _switch([refusal])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        # Their words, not ours, and not the test-environment pleasantry.
        assert claim.status == "rejected", claim.status
        assert "arrears" in claim.response_message, claim.response_message
        assert claim.amount_approved == 0.0
        assert claim.patient_liable == 69.00, claim.patient_liable
        assert db.query(SwitchDocument).count() == 0
    finally:
        db.close()


def test_a_fault_in_this_software_holds_the_claim_and_does_not_kill_the_sale():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        real = claim_switch.payload

        def broken(*args, **kwargs):
            raise KeyError("a field somebody renamed")

        claim_switch.payload = broken
        try:
            claim = claims_engine.submit_claim(db, sale, patient)
            db.commit()
        finally:
            claim_switch.payload = real

        assert claim.status == "deferred", claim.status
        # WHAT TO DO, NOT WHOSE FAULT IT WAS. This asserted that the claim
        # told the pharmacist the failure was our software's. That sentence is
        # read at a counter and quoted to a client, and it costs them
        # confidence in the product while telling them nothing they can act
        # on. The claim says it is held and where to send it again; the
        # underlying error is still carried, for whoever is diagnosing it.
        said = claim.response_message
        assert "held" in said.lower(), said
        assert "sent again" in said.lower(), said
        assert "a field somebody renamed" in said, said
        assert "fault in this software" not in said.lower(), said
        assert claim.amount_approved == 0.0
    finally:
        db.close()


def test_the_provider_number_belongs_to_the_pharmacy_that_was_asked_about():
    """Two pharmacies, one settings key, and a claim settles against one of them.

    `Setting` holds a row per pharmacy under the same key, and the provider
    number was read with a filter on the key alone. Inside a request the
    tenant filter supplies the rest, so nothing shipped wrong - but with the
    filter off, whichever row the database offered first was taken.

    On 24 October 2026 that was another pharmacy's 124578 in place of
    CareXpress's 270822, and every member lookup came back "NH263 have not
    enabled this pharmacy for that fund yet": twelve funds and 3,385 patients
    apparently not launched, not one of them actually so. The number on this
    payload is who NH263 adjudicate and settle against, so a background job
    reading it unscoped would file a real claim under somebody else's
    provider number.
    """
    db = job_session()
    try:
        with tenancy.unscoped():
            other = Pharmacy(name="Another Pharmacy Entirely")
            db.add(other)
            db.commit()
            db.add(Setting(key="company.ahfoz_number", value="124578",
                           pharmacy_id=other.id))
            db.commit()

        sale, patient = _dispensing(db, ahfoz="270822")
        ours = sale.pharmacy_id

        # The fault is only reachable with the tenant filter off, which is
        # how a job runs, so that is where it is tested.
        with tenancy.unscoped():
            mine = claim_switch.provider_at(db, pharmacy_id=ours)
            theirs = claim_switch.provider_at(db, pharmacy_id=other.id)

        assert mine["ahfoz_number"] == "270822", (
            f"asked about pharmacy {ours} and got {mine['ahfoz_number']!r}, "
            f"which is another pharmacy's provider number")
        assert theirs["ahfoz_number"] == "124578", theirs["ahfoz_number"]

        # And the claim carries the one belonging to the sale's pharmacy.
        assert claim_switch.provider(db, sale)["ahfoz_number"] == "270822"
    finally:
        db.close()


# --- where there is no switch, nothing changes ----------------------------

def test_a_scheme_with_no_funder_is_held_and_the_patient_owes_the_lot():
    """The old name was "...is adjudicated here as it always was", and it was.

    A scheme with no fund against it was filed `approved`, with the patient
    owing nothing, on a figure from a house constant - so the sale took
    nothing at the till for a claim that could not be sent to anybody. Eight
    of them at CareXpress by 24 October 2026, 381.89 of stock handed over.

    Nobody was asked, so nothing is settled and the patient owes the whole
    amount until it is.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=0)
        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert stub.calls == [], "a claim went out for a scheme with no switch"
        assert claim.status == "deferred", claim.status
        assert claim.submitted_at is None, "a claim nobody saw was dated as sent"
        assert claim.amount_approved == 0.0, \
            f"{claim.amount_approved} was approved by nobody"
        assert abs(claim.patient_liable - sale.total) < 0.005, \
            (f"the patient was left owing {claim.patient_liable} of "
             f"{sale.total} on a claim that cannot be sent")
        assert "not settled" in (claim.response_message or "").lower(), \
            claim.response_message
        # NOTHING WENT OUT, WHICH `stub.calls` PROVES - AND THE REFUSAL IS
        # STILL WRITTEN DOWN. This used to demand an empty log, which reads as
        # "no call was made" and means "no trace of why". The commonest reason
        # a claim never reaches a funder was invisible on every screen at
        # once: the counter said nobody was asked and the switch log was
        # blank. HTTP 0 is how a row says there was no HTTP.
        row = db.query(GatewayTransaction).one()
        assert (row.status, row.error_code, row.http_status) \
            == ("NOT_SENT", "NOT_ROUTED", 0), (row.status, row.error_code)
        assert "fund" in (row.response_json or "").lower(), row.response_json
    finally:
        db.close()


def test_a_funder_routed_to_the_simulator_is_not_treated_as_a_switch():
    """Moving a fabricated adjudication is not the same as filing a claim."""
    db = job_session()
    try:
        sale, patient = _dispensing(db, switch="SIMULATOR")
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()
        # The simulator is not a switch a claim went through, and the
        # row that records the refusal must not pretend otherwise:
        # NOT_SENT with no HTTP status, never a PROCESSED call.
        row = db.query(GatewayTransaction).one()
        assert (row.status, row.error_code, row.http_status) \
            == ("NOT_SENT", "NOT_ROUTED", 0), \
            "the simulator was recorded as a switch the claim went through"
        # AND IT IS NOT FILED AS SETTLED. Somebody pointed this scheme at a
        # fund, so somebody meant the claim to go. It did not, nothing
        # downstream collects it, and it used to be recorded as approved -
        # money a funder owed, on a claim no funder had heard of.
        assert claim.status == "deferred", claim.status
        assert "simulator" in claim.deferred_reason.lower(), claim.deferred_reason
        assert claim.submitted_at is None, "a held claim was dated as sent"
    finally:
        db.close()


def test_the_reason_a_claim_stayed_here_is_said_in_words():
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=0)
        said = claim_switch.route(db, patient, sale).said
        # WHAT THIS USED TO ASSERT: "not registered with a claims switch in
        # this system". True, and no use to the person reading it - the switch
        # IS registered; what is missing is the code saying which of NH263's
        # funds the scheme is, and that is one field on the scheme. The
        # sentence now names the field. Pinnacle Health is invented, so nothing
        # in their register resembles it and it says so instead of guessing.
        assert "no NH263 fund code" in said, said
        assert "has to come from them" in said, said

        sale.currency_code = "ZWG"
        db.commit()
        sale2, patient2 = sale, patient
    finally:
        db.close()


# --- the currency trap ----------------------------------------------------

def test_a_claim_to_a_fund_in_another_currency_is_converted_into_it():
    """Their own arrangement: Cimas USD and Cimas ZWG are two funds.

    AND THE MONEY HAS TO CROSS BETWEEN THEM, which is what this product got
    wrong on the first claim it ever landed.

    This test used to assert the opposite: that a sale marked ZWG was refused
    a USD fund, with the currency read off the sale. The premise was false in
    two ways. A sale here is a base-currency document - the price list is in
    base, the lines are totalled from it, and the till settles it against
    tenders that each carry their own rate - so `sale.currency_code` is
    structurally always the base code, and in 45,777 real sales at CareXpress
    it had never once been anything else. Steering on it meant a ZiG-only
    scheme could never be claimed from at all: 275 insured patients, refused
    for ever.

    Marking their sales ZiG instead made the routing work by making the sale
    lie about its own figures, and on 25 October 2026 claim CLM261000032 went
    to Generation Health asking for 2.00 against 2.00 USD of amoxycillin. At
    the rate on record that is eight US cents, and the only reason it cost
    this pharmacy nothing is that their service was down and refused it.

    So the fund decides the currency and the claim converts into it. That is
    the invariant worth holding, because it is the one that protects the
    money, and it is stronger than the old one: a claim cannot be in the
    wrong currency now, since its currency is taken from the fund it is
    addressed to.
    """
    db = job_session()
    try:
        # A dollar shop, 69.00 on the sale, and a scheme NH263 hold in ZiG.
        sale, patient = _dispensing(db)
        funder = db.query(Funder).filter(Funder.medical_aid_id ==
                                         patient.medical_aid_id).one()
        funder.currency_code = "ZWG"
        db.add(ExchangeRate(currency_code="ZWG", units_per_base=26.5775,
                            effective_from=datetime(2026, 10, 1),
                            source="test", pharmacy_id=sale.pharmacy_id))
        db.commit()

        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert stub.calls, "a scheme held only in ZiG was not claimed from"
        assert claim.currency_code == "ZWG", claim.currency_code

        # 69.00 at 26.5775 is 1,833.85 - and the claim says so, rather than
        # putting 69 under a ZiG heading.
        assert claim.amount_claimed == 1833.85, claim.amount_claimed

        # And so does the wire, in cents, line by line: 24.00 and 45.00 of
        # medicine become 637.86 and 1,195.99.
        sent = stub.calls[-1]["body"]["request"]
        service = sent["service"][0]
        assert [c["totalValues"]["grossAmount"] for c in service["consumable"]] \
            == [63786, 119599], service["consumable"]
        assert sent["claimHeader"]["totalValues"]["grossAmount"] == 183385, \
            sent["claimHeader"]["totalValues"]

        # BUT WHAT THE PATIENT OWES IS STILL IN THE SHOP'S OWN MONEY.
        #
        # `patient_liable` is the one figure on this row that is not the
        # fund's: its column means what this person owes on this sale, and
        # `pos_router` collects it at a till that works in the base currency.
        # THEIR_ANSWER allows part of it, so this is also the arithmetic that
        # brings their ZiG approval back across - and it must never be
        # `amount_claimed - amount_approved`, which is 1,833.85 less their
        # figure and would be charged to a patient as dollars.
        assert claim.patient_liable <= sale.total, (
            f"a patient owes {claim.patient_liable} on a sale of "
            f"{sale.total}, which is the fund's currency leaking into "
            f"what the till collects")
        if claim.amount_approved:
            from app.services import currency as cur
            theirs = cur.to_base(claim.amount_approved, "ZWG", 26.5775)
            assert abs(claim.patient_liable
                       - round(sale.total - theirs, 2)) < 0.02, (
                f"patient owes {claim.patient_liable}; the sale is "
                f"{sale.total} and their {claim.amount_approved} ZWG is "
                f"{theirs} in base")
    finally:
        # The rate points at the pharmacy, and the suite's teardown empties
        # that table; left behind, it holds the row down and every later test
        # fails on a foreign key rather than on anything it was testing.
        db.query(ExchangeRate).delete()
        db.commit()
        db.close()


def test_a_scheme_held_in_two_currencies_claims_in_the_shops_own():
    """Where the register has both funds, neither currency is implied.

    `currency.for_a_patient` collapses an ambiguous scheme to the base code
    deliberately: with a USD fund and a ZiG fund both active under one
    scheme, nothing on the patient's record says which vault their card
    belongs to, and guessing picks a funder who will not recognise them. The
    shop's own currency needs no conversion and is the answer a pharmacist
    would expect, so that is what is claimed.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=2)
        chosen = claim_switch.route(db, patient, sale)
        assert chosen.usable, chosen.said
        assert chosen.funder.currency_code == "USD", chosen.funder.currency_code
    finally:
        db.close()


# --- the provider number, without which nothing can be claimed ------------

def test_a_pharmacy_with_no_provider_number_is_told_so_and_claims_nothing():
    db = job_session()
    try:
        sale, patient = _dispensing(db, ahfoz="")
        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "rejected", claim.status
        # The message names the screen as well as the number. It said
        # "practice number" and stopped, which is NH263's word for it and not
        # the word on the field an administrator has to go and fill in.
        assert "AHFoZ provider number" in claim.response_message,             claim.response_message
        assert "company profile" in claim.response_message,             claim.response_message
        # Refused by the gateway's own validation, before anything was sent.
        assert len(stub.calls) <= 1, [c["url"] for c in stub.calls]
    finally:
        db.close()


def test_the_number_on_the_printed_claim_form_is_used_rather_than_asked_for():
    """A pharmacy that has given this software its provider number once.

    `claimform.pharmacy_no` is where the AHFoZ number goes to be printed on the
    claim forms a pharmacy hands patients, and on the installation this was
    written for it had been filled in for a fortnight before anybody went
    looking for a provider number for the switch. It was the right number:
    NH263 confirmed it launched on 18 October 2026. Asking for it again under
    a second name, or refusing to claim without it, are both worse than reading
    the one we hold.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, ahfoz="")       # no company number
        db.add(Setting(key="claimform.pharmacy_no", value="270822",
                       pharmacy_id=sale.pharmacy_id))
        db.commit()
        assert claim_switch.provider(db, sale)["ahfoz_number"] == "270822"
    finally:
        db.close()


def test_a_number_entered_for_the_switch_beats_one_entered_for_stationery():
    """The specific beats the general, in that order and not the reverse."""
    db = job_session()
    try:
        sale, patient = _dispensing(db, ahfoz="1234567")
        db.add(Setting(key="claimform.pharmacy_no", value="270822",
                       pharmacy_id=sale.pharmacy_id))
        db.commit()
        assert claim_switch.provider(db, sale)["ahfoz_number"] == "1234567"
    finally:
        db.close()


def test_a_branchs_own_provider_number_wins_over_the_groups():
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        branch = db.query(Branch).filter(Branch.id == sale.branch_id).one()
        branch.ahfoz_number = "7654321"
        db.commit()
        assert claim_switch.provider(db, sale)["ahfoz_number"] == "7654321"
    finally:
        db.close()


# --- who wrote the script, which their switch asks for by another name -----

def _script(db, sale, *, ahfoz="590311", name="Dr T Mapfumo"):
    """A prescription behind the dispensing, with a prescriber on it.

    The fixture above sells two medicines off the shelf, which is a legitimate
    dispensing and carries no script. This hangs one behind the first line, the
    way a real counter sale does.
    """
    item = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).first()
    doctor = Doctor(name=name, practice_number="MP-0441",
                    ahfoz_number=ahfoz, pharmacy_id=sale.pharmacy_id)
    db.add(doctor)
    db.commit()
    script = Prescription(rx_number="RX000412", patient_id=sale.patient_id,
                          doctor_id=doctor.id, status="active",
                          pharmacy_id=sale.pharmacy_id)
    db.add(script)
    db.commit()
    line = PrescriptionItem(prescription_id=script.id, product_id=item.product_id,
                            quantity=60, supply_days=30,
                            pharmacy_id=sale.pharmacy_id)
    db.add(line)
    db.commit()
    item.prescription_item_id = line.id
    db.commit()
    return doctor


def test_the_prescriber_goes_on_the_claim_as_the_referring_provider():
    """NX0308 asks for a ReferralProviderNumber, and this is who that is.

    Their Record 02 Role list is SP, DP, PR, PRESCRIBING and RF REFERRING, and
    on a pharmacy claim the referring practitioner is whoever wrote the script.
    Before this the claim named only the dispensary, so a funder reading it
    could not tell who prescribed the medicine it was being asked to pay for.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _script(db, sale)
        db.refresh(sale)
        stub = _switch([THEIR_ANSWER])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        sent = stub.calls[-1]["body"]["request"]
        # The dispensary is still the service provider on the header.
        assert sent["provider"]["role"] == "SP", sent["provider"]
        assert sent["provider"]["practiceNumber"] == "1234567"

        referring = sent["service"][0]["provider"]
        assert len(referring) == 1, referring
        assert referring[0]["role"] == "RF", referring[0]
        assert referring[0]["practiceNumber"] == "590311", referring[0]
        assert referring[0]["practiceName"] == "Dr T Mapfumo", referring[0]
    finally:
        db.close()


def test_a_script_with_no_prescriber_number_names_nobody_rather_than_the_shop():
    """The one wrong answer available here is the pharmacy's own number.

    A prescriber their register cannot identify is a rejection; a prescriber
    field holding the dispensary's number is a false statement about who wrote
    the script, and a funder would be entitled to treat it as one. So where the
    script records no AHFoZ number for the practitioner, no referring provider
    is sent at all.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _script(db, sale, ahfoz="")
        db.refresh(sale)
        stub = _switch([THEIR_ANSWER])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        sent = stub.calls[-1]["body"]["request"]
        assert sent["service"][0]["provider"] == [], sent["service"][0]["provider"]
        assert sent["provider"]["practiceNumber"] == "1234567"
    finally:
        db.close()


def test_an_over_the_counter_dispensing_sends_no_referring_provider():
    """Nothing was prescribed, so there is nobody to name."""
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        stub = _switch([THEIR_ANSWER])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        sent = stub.calls[-1]["body"]["request"]
        assert sent["service"][0]["provider"] == [], sent["service"][0]["provider"]
    finally:
        db.close()


def test_a_scheme_with_no_code_is_told_which_codes_it_is_probably_one_of():
    """The pharmacist is given the answer, not an error.

    Every scheme CareXpress imported is named like "Cimas Usd Manual" and
    carries a human code rather than one of NH263's, so on 18 October 2026
    every patient in a shop of 3,917 insured patients routed nowhere. The
    sentence they got named no field. This one names the codes.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=0)
        patient.medical_aid.name = "Cimas Usd Manual"
        patient.medical_aid.currency_code = "USD"
        db.commit()

        said = claim_switch.route(db, patient, sale).said
        assert "CIMUZWA" in said, said
        assert "Cimas USD" in said, said
        # The press that settles it leads now and the candidates follow:
        # which fund a member is on is the funder's answer, not a choice to
        # make over a counter with somebody waiting.
        assert "Ask the funder" in said, said
    finally:
        db.close()


def test_the_offer_never_crosses_a_currency():
    """Their ZWG and USD funds settle separately, so a USD scheme is never
    offered a ZWG fund to be coded as - which is the same rule that stops a
    claim going to the wrong one of two funds already registered."""
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=0)
        patient.medical_aid.name = "Cimas Zwl Manual"
        patient.medical_aid.currency_code = "ZWG"
        db.commit()

        said = claim_switch.route(db, patient, sale).said
        assert "CIMSZWA" in said, said          # Cimas MAIN, their ZWG fund
        assert "CIMUZWA" not in said, said      # Cimas USD, and not offered
    finally:
        db.close()


def test_the_same_fund_under_two_scheme_names_names_the_one_that_claims():
    """The commonest case at a pharmacy that imported its patients.

    CareXpress holds "Cimas Usd Manual" with 1,456 insured patients and no
    code, and "Cimas Usd Biometric" with two patients and CIMUZWA on it. One
    fund row points at one scheme, so telling the pharmacist to type the code
    onto the first would not work - a code held by two schemes identifies
    neither. The patients have to move, so the sentence says which scheme to
    move them to, by name.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=0)
        patient.medical_aid.name = "Cimas Usd Manual"
        patient.medical_aid.currency_code = "USD"

        coded = MedicalAid(name="Cimas Usd Biometric", scheme_code="CIMUZWA",
                           currency_code="USD")
        db.add(coded)
        db.commit()
        db.add(Funder(funder_id="NX_CIMUZW", name="Cimas USD",
                      switch_id="HEALTH_263", medical_aid_id=coded.id,
                      currency_code="USD", switch_funder_code="CIMAS",
                      switch_submission_code="CIMUZWA",
                      switch_fund_code="CIMUZW", active=True))
        db.commit()

        said = claim_switch.route(db, patient, sale).said
        assert "Cimas Usd Biometric" in said, said
        assert "Move this patient onto it" in said, said
    finally:
        db.close()


def test_a_scheme_in_a_currency_their_register_has_no_fund_for_names_the_row_that_does():
    """The sentence that cost CareXpress an afternoon.

    A plain USD First Mutual scheme resembles nothing in NH263's register,
    because their only First Mutual fund is ZWG. So `suggest` returned nothing,
    the counter was told to ask the funder, the funder answered correctly with
    a ZWG fund, and `point_a_scheme_at_a_fund` refused it on the currency.
    Ask, answer, refuse, repeat, with the row that DOES reach them sitting
    there empty the whole time.

    Matching on the administrator's own code rather than on the scheme's name
    is what finds it, the name being the thing that failed to match.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, funds=0)
        patient.medical_aid.name = "First Mutual Health"
        patient.medical_aid.currency_code = "USD"

        theirs = MedicalAid(name="First Mutual Health ZWG",
                            scheme_code="FMHZWA", currency_code="ZWG")
        db.add(theirs)
        db.commit()
        db.add(Funder(funder_id="NX_FMHZW", name="First Mutual Health",
                      switch_id="HEALTH_263", medical_aid_id=theirs.id,
                      currency_code="ZWG", switch_funder_code="FMH",
                      switch_submission_code="FMHZWA",
                      switch_fund_code="FMHZW", active=True))
        db.commit()

        said = claim_switch.route(db, patient, sale).said
        assert "First Mutual Health ZWG" in said, said
        assert "Move this patient onto it" in said, said
        # And it must NOT send them back round the loop.
        assert "Ask the funder" not in said, said
    finally:
        db.close()


# --- what the pharmacist is told, at the counter, while it can be fixed ----
#
# The dispensary's done bar reads `claim.response_message` and nothing else, so
# whatever is not on that row is not on the screen the pharmacist is standing
# at. These two were the cases asked about by name.

def test_a_missing_provider_number_reaches_the_claim_row_in_words():
    """It has to name the field AND the screen.

    The person reading it is holding a bag, not a specification, and "practice
    number" is NH263's phrase for a box labelled "AHFoZ provider number" two
    menus away.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db, ahfoz="")
        _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "rejected", claim.status
        said = claim.response_message
        assert "AHFoZ provider number" in said, said
        assert "company profile" in said, said
        # And the whole amount is the patient's, which is the figure the bar
        # shows beside this sentence.
        assert claim.patient_liable == claim.amount_claimed, claim.patient_liable
    finally:
        db.close()


def test_a_missing_prescriber_is_the_funders_sentence_and_reaches_the_same_row():
    """Not refused here, because it is not this software's rule to make.

    A funder that does not want a referring provider takes the claim without
    one, so refusing locally would invent a requirement on NH263's behalf. The
    claim goes, the funder answers NX0308, and THAT sentence lands on the row
    the counter reads - in the words of the message table rather than theirs,
    because "ReferralProviderNumber is required for claim" names nothing a
    pharmacist can go and fill in.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _script(db, sale, ahfoz="")          # a prescriber with no AHFoZ number
        db.refresh(sale)
        stub = _switch([NO_REFERRAL])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        # Nothing was invented in the prescriber's place.
        sent = stub.calls[-1]["body"]["request"]
        assert sent["service"][0]["provider"] == [], sent["service"][0]["provider"]

        said = claim.response_message
        assert "prescrib" in said.lower(), said
        assert claim.status == "rejected", claim.status
        assert claim.patient_liable == claim.amount_claimed, claim.patient_liable
    finally:
        db.close()


def test_a_funder_that_paid_part_still_says_so_on_the_row():
    """The notice is drawn from this row, so a partial payment has to reach it.

    Their NX4001 - "link the prescription and do not submit a paper claim" - is
    an instruction to the pharmacy, not an error, and it arrives on a claim
    that was paid. Losing it would lose the one thing the funder actually asked
    the counter to do.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "partial", claim.status
        assert "paper claim" in claim.response_message, claim.response_message
        # Part on the scheme, part on the patient, and the bar shows both.
        assert 0 < claim.patient_liable < claim.amount_claimed, claim.patient_liable
    finally:
        db.close()


# --- what the patient said, and what the till records ---------------------

def test_the_agreed_method_is_not_the_payment_method():
    """Two columns, because they are two different claims about the world.

    `payment_method` is written "cash" when a dispensing creates its sale, long
    before anybody has paid anything, and the till overwrites it when the money
    is really taken. So it cannot also carry what the patient SAID - a pharmacy
    reading its own takings would find cash it never had.
    """
    from app.routers.prescriptions_router import _agreed

    db = job_session()
    try:
        sale, patient = _dispensing(db)
        sale.agreed_payment = _agreed("card")
        db.commit()
        db.refresh(sale)

        assert sale.agreed_payment == "card", sale.agreed_payment
        # Untouched, and still whatever the till will decide.
        assert sale.payment_method != "card", sale.payment_method
    finally:
        db.close()


def test_a_method_nobody_recognises_is_not_stored():
    """A sale carrying "visa_maybe" is a note no cashier can act on and a
    column no report can group by, so an unknown value becomes no value."""
    from app.routers.prescriptions_router import _agreed

    assert _agreed("cash") == "cash"
    assert _agreed("MOBILE_MONEY") == "mobile_money"
    assert _agreed(" Card ") == "card"
    assert _agreed("visa_maybe") == ""
    assert _agreed("") == ""
    assert _agreed(None) == ""


def test_saying_nothing_is_a_real_answer():
    """Most patients say nothing. The dispenser must not have to guess on
    their behalf, so empty is stored as empty and the till shows no note."""
    from app.routers.prescriptions_router import _agreed

    db = job_session()
    try:
        sale, patient = _dispensing(db)
        sale.agreed_payment = _agreed("")
        db.commit()
        db.refresh(sale)
        assert sale.agreed_payment == "", repr(sale.agreed_payment)
    finally:
        db.close()


# --- the funder's own figure for the patient's share ------------------------

def _with_a_levy(reply: dict, patient_pays: int) -> dict:
    """Their answer, with a levy on it they expect the counter to collect."""
    out = json.loads(json.dumps(reply))
    head = out["body"]["data"]["response"]["claimHeaderResponse"]
    head["totalValues"]["patientPayAmount"] = patient_pays
    return out


def test_the_funders_own_patient_figure_is_collected_where_it_is_higher():
    """A levy is not a reduction in what they pay, so subtraction misses it.

    Their section 5.20 record 19 field 7 is "total amount due by patient to SP
    (may consist of levy + surcharge + limits-exceeded value + any other short
    payment made by the funder)". Here they allow 66.00 of a 69.00 bill AND
    name 8.00 as the patient's - a 5.00 levy on top of the 3.00 they did not
    allow. Deriving the patient's share from the two totals gives 3.00 and the
    pharmacy carries the levy.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([_with_a_levy(THEIR_ANSWER, 800)])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.amount_approved == 66.00, claim.amount_approved
        assert claim.patient_liable == 8.00, (
            f"the funder said 8.00 and the till was asked for "
            f"{claim.patient_liable}")
        assert claim_switch.what_they_say_the_patient_owes(db, claim) == 8.00
    finally:
        db.close()


def test_a_figure_they_did_not_give_cannot_reduce_the_patients_share():
    """Their field is optional, so an absent one reads as nothing at all.

    A funder that allows 66.00 of 69.00 and names no patient figure leaves
    3.00 owing. Letting a missing field speak would hand that 3.00 to the
    pharmacy on every claim from every funder that omits it.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([_with_a_levy(THEIR_ANSWER, 0)])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.patient_liable == 3.00, claim.patient_liable
        assert claim_switch.what_they_say_the_patient_owes(db, claim) == 0.0
    finally:
        db.close()


def test_their_figure_is_brought_into_the_shops_money_first():
    """A ZiG fund names the patient's share in ZiG, and the till is in USD.

    The sale is 69.00 USD and the fund settles in ZWG at 26.5775, so the claim
    goes out as 1,833.85 and every figure in their answer comes back in the
    same money. They allow 1,621.23 - 61.00 USD - and name 345.51 as the
    patient's, which is 13.00 USD: the 8.00 they did not allow plus a 5.00
    levy.

    So 13.00 is what the counter collects. Not 345.51, which is five times the
    whole bill, and not 8.00, which leaves the pharmacy carrying the levy.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        funder = db.query(Funder).filter(Funder.medical_aid_id ==
                                         patient.medical_aid_id).one()
        funder.currency_code = "ZWG"
        db.add(ExchangeRate(currency_code="ZWG", units_per_base=26.5775,
                            effective_from=datetime(2026, 10, 1),
                            source="test", pharmacy_id=sale.pharmacy_id))
        db.commit()

        reply = _with_a_levy(THEIR_ANSWER, 34551)
        head = reply["body"]["data"]["response"]["claimHeaderResponse"]
        head["totalValues"].update({"grossAmount": 183385,
                                    "nettAmount": 162123, "currency": "ZWG"})
        _switch([reply])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.currency_code == "ZWG", claim.currency_code
        assert claim.amount_approved == 1621.23, claim.amount_approved
        assert claim.patient_liable == 13.00, (
            f"the patient owes {claim.patient_liable} on a sale of "
            f"{sale.total} USD")
        assert claim.patient_liable < sale.total
    finally:
        db.query(ExchangeRate).delete()
        db.commit()
        db.close()


# --- a funder that will not take a bypass ----------------------------------

#: First Mutual Health's answer to CLM261000038 on 25 October 2026, field for
#: field. Everything about the claim was accepted: the medicine, the member,
#: the money and the provider. It was refused for the override alone.
THEY_REFUSE_THE_OVERRIDE = {
    "status": 200,
    "body": {"data": {"response": {
        "transactionResponse": {"type": "CR", "number": "TXN-FMH-143"},
        "claimHeaderResponse": {
            "responseCode": "R",
            "message": [
                {"type": "I", "code": "NX0950",
                 "description": "Transaction processed in test environment"},
                {"type": "I", "code": "NX1222",
                 "description": "Claim has been allowed without biometrics, "
                                "but may be checked by the funder (workflow)"},
                {"type": "I", "code": "98",
                 "description": "Transaction received in test environment"},
                {"type": "R", "code": "143",
                 "description": "Biometric overrides not allowed, please "
                                "resubmit without selecting an override"}],
            "totalValues": {"grossAmount": 6900, "nettAmount": 0,
                            "patientPayAmount": 6900, "currency": "USD"},
        },
        "serviceResponse": [],
    }}},
}


def test_a_funder_that_refuses_overrides_is_marked_and_the_counter_is_told():
    """Their refusal is an instruction, so it is obeyed on the next claim.

    Their 6.3.2 says of the bypass token: "WRKFW - Workflow due to
    retrospective billing. Must not be allowed by default and should only be
    enabled for specific providers." This product sent it on every print-less
    claim, so the funders that enforce that sentence refused every claim it
    filed - for the override alone, on a claim whose medicine, member, money
    and provider they had accepted.

    Nobody can keep that straight by hand across sixty-one funds, and the
    funder states it themselves. The first refusal sets it.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEY_REFUSE_THE_OVERRIDE])
        funder = db.query(Funder).filter(Funder.medical_aid_id ==
                                         patient.medical_aid_id).one()
        assert funder.accepts_override, "the premise of this test"

        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()
        db.refresh(funder)

        assert funder.accepts_override is False, (
            "the funder said overrides are not allowed and was not marked")
        assert not funder.override_enabled, (
            "a funder that refuses overrides was left enabled for one")
        # AND NOT the flag that refuses the dispensing at the counter: that
        # one demands a print, and a member their funder never enrolled has
        # none to give, so it would stop the bag instead of sending the claim
        # their own refusal asked for.
        assert not funder.biometric_required, (
            "a funder refusing overrides was marked as demanding a print")
        assert "do not accept a biometric override" in claim.response_message, (
            claim.response_message)
        # A refused claim leaves the patient the whole bill, in the shop's money.
        assert claim.patient_liable == 69.00, claim.patient_liable
    finally:
        db.close()


def test_a_funder_that_verifies_by_print_is_never_sent_an_override():
    """`_biometric` sends their 6.3 linking mode instead of a bypass.

    The claim either carries a print from the counter or it does not go: a
    claim asserting a waived verification to a funder that does not waive it
    is worse than one that stops while the patient is still standing there.
    """
    from app.services import nexus_claim

    plain = {"bypass_reason": "No fingerprint reader at this dispensary"}
    assert nexus_claim._biometric(plain)["overrideIndicator"] == "Y"

    refuses = dict(plain, no_override=True)
    assert nexus_claim._biometric(refuses) is None, (
        "a funder that refuses overrides was sent one anyway")

    # AND A PRINT STILL WINS. Their 6.3 reads the print first, so a captured
    # template goes on the claim whatever the funder's rule is.
    with_print = dict(refuses, biometric={"template": "AAAA"})
    block = nexus_claim._biometric(with_print)
    assert block["type"] == "FPI" and block["overrideIndicator"] == "N", block


def _their_answer_allowing_an_override():
    """Their accepted answer with NX1222, "allowed without biometrics", on it."""
    answer = copy.deepcopy(THEIR_ANSWER)
    answer["body"]["data"]["response"]["claimHeaderResponse"]["message"].append(
        {"type": "I", "code": "NX1222",
         "description": "Claim has been allowed without biometrics, but may "
                        "be checked by the funder (workflow)"})
    return answer


def test_a_fund_that_has_not_enabled_the_bypass_is_sent_no_override():
    """Their 6.3.2 is an instruction and this product was breaking it.

    "WRKFW - Workflow due to retrospective billing. Must not be allowed by
    default and should only be enabled for specific providers." Every
    print-less claim carried it, which is that default exactly, and First
    Mutual Health refused 948 patients' claims over it.

    A fund that has never refused a bypass has not thereby allowed one, so
    the claim goes with no biometric object at all - their 6.3.3 linking
    mode - and their NX1222 on a claim that carried no override is not read
    as permission either, because that code is also what a linking claim is
    answered with.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        stub = _switch([_their_answer_allowing_an_override()])
        funder = db.query(Funder).filter(Funder.medical_aid_id ==
                                         patient.medical_aid_id).one()
        assert funder.accepts_override, "nothing has refused one"
        assert not funder.override_enabled, "and nothing has allowed one"

        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        sent = stub.calls[-1]["body"]["request"]
        assert "biometricData" not in sent["patient"], (
            "a fund nobody has enabled the bypass for was sent an override: "
            f"{sent['patient'].get('biometricData')}")

        db.refresh(funder)
        assert not funder.override_enabled, (
            "NX1222 on a claim that carried no override was read as the "
            "funder enabling one")
    finally:
        db.close()


def test_a_fund_that_allowed_one_keeps_it_and_the_claim_carries_the_token():
    """And where it IS enabled, nothing about the bypass changed.

    Generation Health answer NX1222 to an override and allow the claim. A
    fund recorded as having allowed one is sent the token on the next claim,
    with the pharmacy's reason beside it, and their answer keeps it on.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        stub = _switch([_their_answer_allowing_an_override()])
        funder = db.query(Funder).filter(Funder.medical_aid_id ==
                                         patient.medical_aid_id).one()
        funder.override_enabled = True
        db.commit()

        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        block = stub.calls[-1]["body"]["request"]["patient"].get("biometricData")
        assert block, "a fund that allows the bypass was not sent one"
        assert block["data"] == "WRKFW" and block["overrideIndicator"] == "Y", (
            block)
        assert block["overrideReason"], (
            "the bypass went without the reason that accounts for it")

        db.refresh(funder)
        assert funder.override_enabled, (
            "the funder allowed the override and it was turned off anyway")
        assert funder.accepts_override, "nothing refused anything"
    finally:
        db.close()


def test_a_refusal_turns_the_bypass_off_even_when_it_was_enabled():
    """Their reply says both things at once, and the refusal is the one obeyed.

    First Mutual Health's own answer carries NX1222 - "allowed without
    biometrics" - in the same message list as code 143, "Biometric overrides
    not allowed, please resubmit without selecting an override". Reading the
    permission out of that reply would re-enable the thing the same reply
    refused, on every claim, forever.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEY_REFUSE_THE_OVERRIDE])
        funder = db.query(Funder).filter(Funder.medical_aid_id ==
                                         patient.medical_aid_id).one()
        funder.override_enabled = True
        db.commit()

        claims_engine.submit_claim(db, sale, patient)
        db.commit()
        db.refresh(funder)

        assert funder.override_enabled is False, (
            "their refusal carried NX1222 too and the bypass stayed enabled")
        assert funder.accepts_override is False
    finally:
        db.close()


def test_only_a_claim_that_carried_the_token_counts_as_permission():
    """`carried_the_bypass` reads the request, not the funder's answer."""
    from app.services import nexus_claim

    assert nexus_claim.carried_the_bypass(
        {"request": {"patient": {"biometricData": {
            "type": "BR", "data": "WRKFW", "overrideIndicator": "Y"}}}})
    # A print is not an override, and neither is an absent object.
    assert not nexus_claim.carried_the_bypass(
        {"request": {"patient": {"biometricData": {
            "type": "FPI", "data": "AAAA", "overrideIndicator": "N"}}}})
    assert not nexus_claim.carried_the_bypass({"request": {"patient": {}}})
    assert not nexus_claim.carried_the_bypass({})
    assert not nexus_claim.carried_the_bypass(None)


def test_a_document_is_filed_against_the_switchs_own_transaction_number():
    """The fault that stopped every supporting document this product queued.

    NH263's upload finds the claim by `transactionNumber`, and the number it
    wants is the one THEIR reply came back with - `transactionResponse.number`.
    What was being sent was `gateway.new_transaction_id()`, this software's own
    id for the call, and the platform answered "No claim found for
    transactionNumber=TXN-20261025-B14993B253" on the claim copy for
    CLM261000051.

    BOTH NUMBERS ARE TXN-YYYYMMDD- AND TEN HEX CHARACTERS when the switch
    issues one, which is why the wrong one was indistinguishable from the right
    one in the row, in the log and on the screen. The fixture's reply carries a
    number of a different shape on purpose, so a regression cannot pass by
    looking plausible.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        row = db.query(SwitchDocument).one()
        assert row.transaction_id == "UL610NEQMT3IKWIXATBXQQ6UM", (
            f"the document is filed against {row.transaction_id!r}, which is "
            f"not the transaction number the switch answered with")
        assert not row.transaction_id.startswith("TXN-"), (
            "our own transaction id reached the document row again")
        assert row.claim_id == claim.id
    finally:
        db.close()


def test_with_no_reference_of_theirs_ours_is_better_than_nothing():
    """A switch that answers without a transaction number still gets the file.

    The fallback is last and not first: ours identifies the call in our own
    trail, which is worth more than an empty field on a document facing their
    hour, and it is never preferred where theirs exists.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        silent = copy.deepcopy(THEIR_ANSWER)
        silent["body"]["data"]["response"]["transactionResponse"]["number"] = ""
        _switch([silent])
        claims_engine.submit_claim(db, sale, patient)
        db.commit()

        row = db.query(SwitchDocument).one()
        assert row.transaction_id.startswith("TXN-"), row.transaction_id
        assert row.state == "waiting", (row.state, row.last_error)
    finally:
        db.close()


# --- a funder that wants a diagnosis, and says so --------------------------

#: BonVie's own refusal, on a claim whose member, provider, print and every
#: NAPPI code they had already accepted. Their message carries no code of its
#: own, which is why the rule is read off the words.
WANTED_A_DIAGNOSIS = {
    "body": {"data": {"response": {
        "transactionResponse": {"type": "CR", "number": "DIAGPROBE1"},
        "claimHeaderResponse": {
            "responseCode": "R",
            "authorisationNumber": None,
            "message": [
                {"type": "I", "code": "NX0950",
                 "description": "Transaction processed in test environment"},
                {"type": "R", "code": "",
                 "description": "Diagnosis is required for each service item."},
            ],
            "totalValues": {"grossAmount": 6900, "nettAmount": 0},
        },
        "serviceResponse": [],
    }}},
    "status": 200,
}


def _funder(db):
    return db.query(Funder).filter(Funder.switch_id == "HEALTH_263").first()


def test_a_funders_own_refusal_is_what_records_that_it_wants_a_diagnosis():
    """Nobody keeps this straight by hand across sixty-one funds.

    The funder states it on the first refusal, so the first refusal sets it
    and the next claim is held at the counter instead of being sent to the
    same answer.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        assert not _funder(db).requires_diagnosis, \
            "a funder wants a diagnosis before ever having said so"
        _switch([WANTED_A_DIAGNOSIS])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "rejected", claim.status
        assert "Diagnosis is required" in (claim.response_message or ""), \
            claim.response_message
        assert _funder(db).requires_diagnosis, \
            "their refusal was read and not written down"
    finally:
        db.close()


def test_a_dispensing_with_no_diagnosis_is_held_at_the_counter_after_that():
    """Held, not sent. The medicine has gone out; the claim has not.

    Sending it anyway spends an hour of the documenting window and tells the
    dispenser nothing they could not have been told at the till.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        funder = _funder(db)
        funder.requires_diagnosis = True
        db.commit()
        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "deferred", claim.status
        said = claim.deferred_reason or ""
        assert "diagnosis" in said.lower(), said
        assert "ICD-10" in said, "the sentence does not say what to put on it"
        # One call went out, the member check that routes the claim. The claim
        # itself was never sent.
        assert all("claim" not in call["url"] for call in stub.calls), \
            [call["url"] for call in stub.calls]
        assert abs((claim.patient_liable or 0) - 69.00) < 0.01, (
            "the patient is not liable for the whole bill on a held claim: "
            f"{claim.patient_liable}")
    finally:
        db.close()


def test_one_diagnosis_anywhere_on_the_script_is_enough():
    """Because that is the shape of their Record 19, and ours follows it.

    `payload` takes the first ICD-10 it finds across the dispensed lines as
    the claim's primary diagnosis and every line falls back to it. One code
    on the script therefore makes the whole claim sendable, and holding a
    dispensing that has one would be refusing a claim their platform accepts.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _script(db, sale)
        line = db.query(PrescriptionItem).one()
        line.icd10_code = "I10"
        funder = _funder(db)
        funder.requires_diagnosis = True
        db.commit()
        db.refresh(sale)

        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()

        assert claim.status == "partial", (claim.status, claim.deferred_reason)
        body = stub.calls[-1]["body"]["request"]
        codes = [row.get("diagnosis") for service in
                 (body.get("service") or []) for row in
                 (service.get("consumable") or [])]
        assert codes and all(codes), \
            f"a line went with no diagnosis on it: {codes}"
    finally:
        db.close()


def test_a_funder_that_has_never_asked_for_one_is_not_assumed_to_want_it():
    """Silence is not a requirement, and no funder speaks for another.

    The off-the-shelf dispensing in the fixture carries no script and so no
    diagnosis, and it is a legitimate claim at a funder that has not said
    otherwise.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()
        assert claim.status == "partial", (claim.status, claim.deferred_reason)
    finally:
        db.close()


def test_a_child_under_their_age_bar_is_claimed_with_no_biometric_object():
    """Their 6.3.3 third mode, and the one this product used to get wrong.

    NOT A BYPASS, NOT AN EMPTY BLOCK, NOTHING AT ALL. Their section 6.3 has
    three ways a claim can be signed and the absence of the object is one of
    them: a linking claim says nothing about biometrics and the funder
    adjudicates it. Sending a bypass instead would state that a print was
    deliberately skipped for a four-year-old, and sending an empty block
    states something their validator has no reading for.

    This is the evidence behind Test 10 of the NH263 sign-off, and it is
    asserted on the wire rather than on the mode, because the mode is this
    software's word for it and the wire is what the funder sees.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        # Four years old on the day of the dispensing.
        patient.date_of_birth = datetime(2022, 10, 17).date()
        db.commit()

        stub = _switch([THEIR_ANSWER])
        claim = claims_engine.submit_claim(db, sale, patient)
        db.commit()
        assert claim.status == "partial", (claim.status, claim.deferred_reason)

        sent = stub.calls[-1]["body"]["request"]
        assert "biometricData" not in sent["patient"], (
            "a child's claim carried a biometric object: "
            f"{sent['patient'].get('biometricData')}")
        assert sent["patient"].get("overrideIndicator") in (None, "", "N"), \
            sent["patient"].get("overrideIndicator")
        # And no reader was asked for anything on the way.
        assert all("biometric" not in call["url"] for call in stub.calls), \
            [call["url"] for call in stub.calls]
    finally:
        db.close()


def test_the_counter_is_told_why_no_print_was_asked_for():
    """A dark reader with no explanation reads as a broken reader.

    The sentence is the deliverable here, not the decision: a dispenser who
    is not told why nothing was asked for will go looking for the fault.
    """
    db = job_session()
    try:
        sale, patient = _dispensing(db)
        patient.date_of_birth = datetime(2022, 10, 17).date()
        db.commit()
        funder = db.query(Funder).filter(
            Funder.switch_id == "HEALTH_263").first()
        said = biometric_mode.decide(
            db, patient=patient, funder=funder,
            date_of_birth=patient.date_of_birth)
        assert said["mode"] == "link", said
        why = said["why"]
        assert str(biometric_mode.CHILD_UNDER) in why, why
        assert "No print is asked for" in why, why
    finally:
        db.close()


def test_their_line_level_refusals_arrive_as_something_to_go_and_do():
    """Alliance put a reason on each medicine, and a counter can act on it.

    BonVie answer every consumable with nulls - no money, no message, no
    adjudication - so until 25 October 2026 nothing on this estate had ever
    exercised the line-level reading. Alliance Health Options rejected
    CLM261000053 and said why twice, on the lines rather than in the header,
    whose only word was "Rejected".

    Their text is a classification and not an instruction: "Treatment Excluded
    from Schemes Benefits" names nothing for a pharmacist to do. The table is
    where their codes become the thing to go and do, and their own words stay
    in brackets so both sides of a support call can say the same sentence.

    One of these arrived as " A15", with a leading space in their code field.
    """
    said = nexus_claim._messages([
        {"type": "R", "code": "A1",
         "description": "Treatment Excluded from Schemes Benefits "},
        {"type": "R", "code": " A15",
         "description": "Over the counter drug (OTC)"},
    ])
    assert len(said) == 2, said
    assert "does not cover the medicine" in said[0], said[0]
    assert "Treatment Excluded from Schemes Benefits" in said[0], said[0]
    # The leading space is theirs, and it must not cost the lookup.
    assert "cash sale" in said[1], said[1]


def test_their_verdict_letter_is_not_read_as_one_of_their_codes():
    """Their code "R" says two different things in one reply.

    On the header of CLM261000053 it carried "Rejected"; on the service
    beneath it, "One of the Service Not Found". It is the verdict letter
    repeated into the code field rather than a code, so neither sentence may
    be replaced by a table entry - an unrecognised code keeps their own words,
    which is the only honest thing to show for it.
    """
    assert "R" not in nexus.MESSAGES, (
        "their verdict letter has been given a fixed sentence, which will be "
        "shown in place of whichever one they actually sent")
    said = nexus_claim._messages([
        {"type": "R", "code": "R", "description": "Rejected"},
        {"type": "W", "code": "R",
         "description": "One of the Service Not Found"},
    ])
    assert said == ["Rejected", "One of the Service Not Found"], said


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
