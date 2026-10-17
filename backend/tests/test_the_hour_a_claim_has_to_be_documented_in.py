"""A claim whose prescription does not reach the switch in time, and who is told.

NH263 give a provider one hour from submitting a claim to upload the documents
behind it, and then reverse the claim automatically without telling anybody.
The queue in `claim_documents` exists so that failure cannot be silent, and
these are the cases that make it loud: an upload that works, one that keeps
failing, one that runs out of time, and a document that was never sendable.

The simulator stands in for the switch, so none of this touches a network. A
filename containing "reject" is its refusal trigger, the same way a policy
number ending 000 is its suspended member.

Runs under pytest, or on its own with
`python tests/test_the_hour_a_claim_has_to_be_documented_in.py`.
"""
import base64
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
# A SCRATCH DATABASE, SET BEFORE THE APPLICATION IS IMPORTED. Everything here
# writes rows, and a guard that writes into whatever DATABASE_URL happens to
# hold is a guard that can write into a pharmacy.
_scratch = Path(tempfile.mkdtemp(prefix="rx5000-documents-")) / "queue.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_scratch.as_posix()}"
sys.path.insert(0, str(BACKEND))

from app.database import Base, SessionLocal, engine        # noqa: E402
from app.models import (Claim, ClaimEvent, MedicalAid, Patient,  # noqa: E402
                        Sale, SwitchDocument)
from app.services import claim_documents, gateway, nexus_documents  # noqa: E402

# AND THE SCRATCH SETTING HAS TO HAVE WON. It only does when this file is the
# first thing to import app.database; under `pytest tests/` an earlier suite
# has already bound the engine and the line above does nothing at all. Since
# `setup_function` deletes whole tables, running anywhere else empties a real
# database - see the longer note in
# test_the_dispensary_claims_through_the_switch.py, where it nearly did.
_intended = f"sqlite:///{_scratch.as_posix()}"
if str(engine.url) != _intended:
    raise RuntimeError(
        "This suite deletes whole tables and must only do that in its own "
        f"scratch database.\n  it wanted: {_intended}\n  it got:    "
        f"{engine.url}\nRun it on its own:\n  python "
        "tests/test_the_hour_a_claim_has_to_be_documented_in.py")

Base.metadata.create_all(bind=engine)

PDF = b"%PDF-1.7\nthe prescription\n%%EOF\n"
SIMULATOR = gateway.ADAPTERS["SIMULATOR"]
_REAL_UPLOAD = SIMULATOR.upload_documents


def setup_function(*_):
    db = SessionLocal()
    try:
        db.query(SwitchDocument).delete()
        db.query(ClaimEvent).delete()
        db.query(Claim).delete()
        db.query(Sale).delete()
        db.query(Patient).delete()
        db.query(MedicalAid).delete()
        db.commit()
    finally:
        db.close()


def teardown_function(*_):
    SIMULATOR.upload_documents = _REAL_UPLOAD


def _owe(db, *, name="claim-copy.pdf", content=PDF, switch="SIMULATOR",
         claim_number="CS260818.1828428", submitted=None, claim_id=None):
    return claim_documents.owe(
        db, switch_id=switch, claim_number=claim_number, file_name=name,
        content=content, funder_code="CIMAS01", provider_number="1234567",
        member_number="2015548568", suffix="01",
        transaction_number="TXN-20261017-ABCDE12345",
        submitted_at=submitted, claim_id=claim_id)


# --- taking on the obligation ----------------------------------------------

def test_an_accepted_claim_owes_a_document_within_the_hour():
    db = SessionLocal()
    try:
        submitted = datetime(2026, 10, 17, 9, 0, 0)
        row = _owe(db, submitted=submitted)
        assert row.state == "waiting", row.state
        assert row.due_at == submitted + timedelta(hours=1), row.due_at
        assert row.sha256 == nexus_documents.digest(PDF), row.sha256
        assert row.byte_count == len(PDF), row.byte_count
        assert row.content == PDF, "the document itself was not kept"
    finally:
        db.close()


def test_a_switch_that_asks_for_no_documents_is_owed_nothing():
    db = SessionLocal()
    try:
        assert _owe(db, switch="MEDISWITCH") is None, \
            "an obligation was invented for a switch that has none"
        assert _owe(db, switch="NOT_A_SWITCH") is None
        assert db.query(SwitchDocument).count() == 0
    finally:
        db.close()


def test_a_format_nexus_will_not_take_is_refused_before_the_hour_starts():
    """And still recorded: the claim faces the deadline either way."""
    db = SessionLocal()
    try:
        row = _owe(db, switch="HEALTH_263", name="script.docx",
                   content=b"PK\x03\x04 a word file")
        assert row.state == "unsendable", row.state
        assert "PDF" in row.last_error and "JPEG" in row.last_error, row.last_error
        assert row.due_at is not None, "the deadline was not recorded"
    finally:
        db.close()


def test_a_claim_the_switch_never_numbered_cannot_be_documented():
    db = SessionLocal()
    try:
        row = _owe(db, claim_number="")
        assert row.state == "unsendable", row.state
        assert "number" in row.last_error, row.last_error
    finally:
        db.close()


def test_an_unsendable_document_is_never_attempted():
    db = SessionLocal()
    try:
        _owe(db, claim_number="")
        done = claim_documents.work(db)
        assert done["looked_at"] == 0, "a document that cannot be sent was tried"
    finally:
        db.close()


# --- discharging it --------------------------------------------------------

def test_the_document_reaches_the_switch_and_the_bytes_are_let_go():
    db = SessionLocal()
    try:
        row = _owe(db)
        done = claim_documents.work(db)
        assert done == {"sent": 1, "failed": 0, "out_of_time": 0, "at_risk": 0,
                        "looked_at": 1}, done
        db.refresh(row)
        assert row.state == "uploaded", row.state
        assert row.storage_key.startswith("simulated/"), row.storage_key
        assert row.their_sha256 == row.sha256, "the digests were not compared"
        # Dropped only because their digest confirmed what was sent.
        assert row.content is None, "the bytes were kept after they confirmed them"
        assert row.uploaded_at is not None
        assert row.attempts == 1, row.attempts
    finally:
        db.close()


def test_a_document_already_there_is_not_sent_twice():
    db = SessionLocal()
    try:
        _owe(db)
        claim_documents.work(db)
        again = claim_documents.work(db)
        assert again["looked_at"] == 0, "an uploaded document was looked at again"
    finally:
        db.close()


def test_a_refused_upload_stays_waiting_and_says_why():
    db = SessionLocal()
    try:
        row = _owe(db, name="reject-me.pdf")
        done = claim_documents.work(db)
        assert done["failed"] == 1 and done["sent"] == 0, done
        db.refresh(row)
        assert row.state == "waiting", "a refusal was treated as final"
        assert "filename says so" in row.last_error, row.last_error
        assert row.attempts == 1 and row.content == PDF, \
            "the document was dropped before it arrived anywhere"
    finally:
        db.close()


def test_a_fault_in_this_software_does_not_stop_the_sweep():
    """The next row is a different claim with its own hour running."""
    db = SessionLocal()
    try:
        first = _owe(db, name="one.pdf",
                     submitted=datetime.utcnow() - timedelta(minutes=50))
        second = _owe(db, name="two.pdf")

        calls = []

        def explode(claim, documents):
            calls.append(documents[0]["file_name"])
            if documents[0]["file_name"] == "one.pdf":
                raise ValueError("something nobody anticipated")
            return _REAL_UPLOAD(claim, documents)

        SIMULATOR.upload_documents = explode
        done = claim_documents.work(db)
        assert calls == ["one.pdf", "two.pdf"], calls
        assert done["sent"] == 1 and done["failed"] == 1, done
        db.refresh(first)
        db.refresh(second)
        assert first.state == "waiting" and "unexpectedly" in first.last_error
        assert second.state == "uploaded"
    finally:
        db.close()


def test_a_switch_that_stores_a_different_document_is_said_out_loud():
    db = SessionLocal()
    try:
        row = _owe(db)

        def wrong_digest(claim, documents):
            answer = _REAL_UPLOAD(claim, documents)
            answer["outcomes"][0]["sha256"] = "f" * 64
            return answer

        SIMULATOR.upload_documents = wrong_digest
        claim_documents.work(db)
        db.refresh(row)
        assert row.state == "uploaded", "the claim was left facing a reversal"
        assert "does not match" in row.said, row.said
        # Kept, because producing the original is the only way to settle this.
        assert row.content == PDF, "the original was thrown away"
    finally:
        db.close()


def test_a_switch_that_confirms_no_digest_keeps_the_original_here():
    db = SessionLocal()
    try:
        row = _owe(db)

        def no_digest(claim, documents):
            answer = _REAL_UPLOAD(claim, documents)
            answer["outcomes"][0]["sha256"] = ""
            return answer

        SIMULATOR.upload_documents = no_digest
        claim_documents.work(db)
        db.refresh(row)
        assert row.state == "uploaded"
        assert "no digest" in row.said, row.said
        assert row.content == PDF, "the original was thrown away unverified"
    finally:
        db.close()


# --- running out of time ---------------------------------------------------

def test_an_hour_gone_is_recorded_as_missed_in_words():
    db = SessionLocal()
    try:
        row = _owe(db, submitted=datetime.utcnow() - timedelta(hours=2))
        done = claim_documents.work(db)
        assert done["out_of_time"] == 1 and done["sent"] == 0, done
        db.refresh(row)
        assert row.state == "missed", row.state
        for phrase in ("hour", "elapsed", "reversed", "resubmitted"):
            assert phrase in row.last_error, (phrase, row.last_error)
        assert row.attempts == 0, "it was sent after the window had shut"
    finally:
        db.close()


def test_nothing_is_sent_once_the_window_has_shut():
    """An upload their platform will refuse is not worth a round trip."""
    db = SessionLocal()
    try:
        _owe(db, submitted=datetime.utcnow() - timedelta(hours=2))
        calls = []
        SIMULATOR.upload_documents = lambda c, d: calls.append(d) or {}
        claim_documents.work(db)
        assert calls == [], "the switch was called after the deadline"
    finally:
        db.close()


def test_a_claim_about_to_go_undocumented_is_counted_as_at_risk():
    db = SessionLocal()
    try:
        _owe(db, name="reject-me.pdf",
             submitted=datetime.utcnow() - timedelta(minutes=58))
        done = claim_documents.work(db)
        assert done["at_risk"] == 1, done
    finally:
        db.close()


def test_a_failure_with_the_hour_still_ahead_is_not_at_risk_yet():
    db = SessionLocal()
    try:
        _owe(db, name="reject-me.pdf", submitted=datetime.utcnow())
        done = claim_documents.work(db)
        assert done["failed"] == 1 and done["at_risk"] == 0, done
    finally:
        db.close()


# --- what the claim itself remembers ---------------------------------------

def _claim(db) -> Claim:
    """A claim with the rows its foreign keys insist on behind it."""
    patient = Patient(first_name="Tendai", last_name="Mukwena")
    aid = MedicalAid(name="Demonstration Medical Aid", scheme_code="DEMO")
    sale = Sale(sale_number="SALE-TEST-1")
    db.add_all([patient, aid, sale])
    db.commit()
    claim = Claim(claim_number="CLM-TEST-1", sale_id=sale.id,
                  patient_id=patient.id, medical_aid_id=aid.id,
                  amount_claimed=24.0)
    db.add(claim)
    db.commit()
    return claim


def test_the_claim_remembers_that_its_documents_arrived():
    db = SessionLocal()
    try:
        claim = _claim(db)
        _owe(db, claim_id=claim.id)
        claim_documents.work(db)
        events = db.query(ClaimEvent).filter(ClaimEvent.claim_id == claim.id).all()
        assert [e.what for e in events] == ["documents_sent"], \
            [e.what for e in events]
        assert events[0].source == "switch", events[0].source
    finally:
        db.close()


def test_the_claim_remembers_that_they_did_not():
    """The event a disputed reversal is argued from."""
    db = SessionLocal()
    try:
        claim = _claim(db)
        _owe(db, claim_id=claim.id,
             submitted=datetime.utcnow() - timedelta(hours=3))
        claim_documents.work(db)
        events = db.query(ClaimEvent).filter(ClaimEvent.claim_id == claim.id).all()
        assert [e.what for e in events] == ["documents_late"], \
            [e.what for e in events]
        assert "reversed" in events[0].said, events[0].said
    finally:
        db.close()


def test_a_claim_this_product_did_not_raise_still_has_its_hour_kept():
    """The gateway can be called for a claim with no Claim row behind it."""
    db = SessionLocal()
    try:
        row = _owe(db, claim_id=None)
        claim_documents.work(db)
        db.refresh(row)
        assert row.state == "uploaded", row.state
        assert db.query(ClaimEvent).count() == 0, \
            "an event was written against a claim that does not exist"
    finally:
        db.close()


# --- what anybody looking would see ----------------------------------------

def test_what_is_outstanding_says_how_long_is_left_in_minutes():
    db = SessionLocal()
    try:
        _owe(db, name="reject-me.pdf",
             submitted=datetime.utcnow() - timedelta(minutes=45))
        rows = claim_documents.outstanding(db)
        assert len(rows) == 1, rows
        assert 14 <= rows[0]["minutes_left"] <= 15, rows[0]["minutes_left"]
        assert rows[0]["state"] == "waiting"
    finally:
        db.close()


def test_everything_needing_a_person_is_in_one_list():
    db = SessionLocal()
    try:
        _owe(db, name="reject-me.pdf")                                  # waiting
        _owe(db, claim_number="")                                       # unsendable
        _owe(db, submitted=datetime.utcnow() - timedelta(hours=2))      # missed
        claim_documents.work(db)
        states = sorted(r["state"] for r in claim_documents.unresolved(db))
        assert states == ["missed", "unsendable", "waiting"], states
    finally:
        db.close()


def test_an_uploaded_document_is_nobody_s_problem():
    db = SessionLocal()
    try:
        _owe(db)
        claim_documents.work(db)
        assert claim_documents.unresolved(db) == [], \
            "a discharged obligation is still being reported"
    finally:
        db.close()


# --- the claim's own answer, which is where the hour is first mentioned -----

def _submitted(documents, switch="SIMULATOR"):
    """What the gateway route does with a claim once the switch has taken it."""
    from app import schemas
    from app.routers import gateway_router

    body = schemas.ClaimRequest(
        transaction_header=schemas.TransactionHeader(funder_id="DEMO_ZW"),
        provider_details=schemas.ProviderDetails(ahfoz_number="1234567"),
        patient_details=schemas.PatientDetails(policy_number="2015548568",
                                               dependent_code="01",
                                               first_name="Tendai"),
        clinical_data=schemas.ClinicalData(primary_icd10="Z76.9"),
        claim_lines=[schemas.ClaimLine(
            line_number=1, service_date="2026-10-17", tariff_code="",
            nappi_code="007286", description="TENORIC 50/1.5", quantity=60,
            unit_price=0.4, total_price=24.0)],
        totals=schemas.ClaimTotals(currency="USD", gross_amount=24.0),
        documents=documents)

    class _Funder:
        funder_id = "DEMO_ZW"
        name = "Demonstration Medical Aid"
        switch_funder_code = "NX001"
        switch_fund_code = "NX001A"
        currency_code = "USD"

    result = gateway.SwitchResult(
        reference="SIM-1", funder_reference="FND-1", status="APPROVED",
        approved=24.0, lines=[], claim_number="RX260900015")

    db = SessionLocal()
    try:
        return gateway_router._owe_the_documents(
            db, body, _Funder(), gateway.ADAPTERS[switch], result,
            "TXN-20261017-ABCDE12345")
    finally:
        db.close()


def test_a_claim_with_its_prescription_attached_says_it_arrived():
    from app import schemas

    answer = _submitted([schemas.SupportingDocument(
        file_name="prescription.pdf",
        content_base64=base64.b64encode(PDF).decode())])
    assert answer["required"] is True, answer
    assert len(answer["documents"]) == 1, answer
    assert answer["documents"][0]["state"] == "uploaded", answer["documents"][0]
    assert answer["said"] == "", answer["said"]
    assert answer["deadline"] is not None


def test_a_claim_with_no_prescription_says_what_will_happen_to_it():
    """The silence this whole piece exists to break."""
    answer = _submitted([])
    assert answer["required"] is True, answer
    assert len(answer["documents"]) == 1, answer
    assert answer["documents"][0]["state"] == "unsendable", answer["documents"][0]
    for phrase in ("No supporting document", "one hour", "will not be paid"):
        assert phrase in answer["said"], (phrase, answer["said"])


def test_something_that_is_not_a_document_at_all_is_not_a_filed_claim_lost():
    from app import schemas

    answer = _submitted([schemas.SupportingDocument(
        file_name="prescription.pdf", content_base64="this is not base64 at all")])
    assert answer["documents"][0]["state"] == "unsendable", answer["documents"][0]
    assert answer["said"], "nothing was said about a document that cannot be read"


def test_a_switch_with_no_window_says_nothing_about_documents():
    assert _submitted([], switch="MEDISWITCH") == {"required": False}


def test_the_sweep_says_so_when_there_was_nothing_to_do():
    db = SessionLocal()
    try:
        assert claim_documents.work(db)["looked_at"] == 0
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
