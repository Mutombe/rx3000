"""The supporting-document upload, against NH263's own section 7 and 9.13.

A claim whose prescription does not reach them within the hour is reversed
automatically and silently, so the cases here are about the two ways that
happens: a form they will not read, and an answer we read as success when it
was not.

Their published example request and response are used as the fixtures. Where
their documents contradict each other the test asserts the resolution and says
which contradiction it is, so a future correction from NH263 changes a test
rather than being discovered at a counter.

Nothing here touches the network: the endpoint is stubbed and the body it was
sent is taken apart.

Runs under pytest, or on its own with `python tests/test_nexus_documents.py`.
"""
import importlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jwt  # noqa: E402

from app.services import nexus, nexus_documents  # noqa: E402

CREDS = {
    "NEXUS_CLIENT_ID": "client-id",
    "NEXUS_CLIENT_SECRET": "client-secret",
    "NEXUS_USERNAME": "RX5000",
    "NEXUS_PASSWORD": "a-password",
    "NEXUS_SYSTEM_IDENTIFIER": "RX5000",
    "NEXUS_AUTH_KEY": "an-auth-key",
}

#: A PDF as far as anything that sniffs it is concerned.
PDF = b"%PDF-1.7\nthe prescription\n%%EOF\n"
#: And a JPEG.
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40

#: Their section 9.13 response, verbatim apart from the whitespace. The claim
#: number, storage key and sha256 are theirs.
THEIR_ANSWER = {
    "headers": {},
    "body": {
        "data": {
            "claimNumber": "7696",
            "outcomes": [{
                "originalFileName": "Benjamin.pdf",
                "storageKey": "claims/7696/PROVIDER-NUMBER_FUNDER-CODE _7696_"
                              "2015548568_00_1787071763618_01.pdf",
                "sha256": "7a1c0382734788266e5b1cba948cd460fec6667728e6e4d9dde"
                          "94e09cbdb5ef6",
                "success": True,
                "messages": [
                    {"type": "I", "code": "3200",
                     "description": "Specified CLAIM found: reference=07EA0812"},
                    {"type": "I", "code": "3565",
                     "description": "Virus scan completed: no malware or viruses "
                                    "were detected in the uploaded document"},
                    {"type": "I", "code": "apid",
                     "description": "Number associated with the request in "
                                    "transaction handling, 07EA0812"},
                    {"type": "I", "code": "3110",
                     "description": "The document has been successfully uploaded, "
                                    "stored, and linked"},
                ],
            }],
        },
        "messages": [],
    },
    "statusCodeValue": 200,
    "statusCode": "OK",
}


# --- the stubbed endpoint ---------------------------------------------------

class _Stub:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, request, data=None, timeout=None):
        self.calls.append({
            "url": request.full_url,
            "headers": {k.lower(): v for k, v in request.header_items()},
            "raw": data or b"",
            "timeout": timeout,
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


def _setup(answers):
    """Credentials, a token already in hand, and a stubbed endpoint."""
    for name, value in CREDS.items():
        os.environ[name] = value
    nexus.forget_token()
    token = jwt.encode({"exp": int(time.time()) + 3600,
                        "organization": "Demo Pharmacy Group (DPG77)"},
                       "not-the-real-key", algorithm="HS256")
    # The token call comes first, then the upload.
    stub = _Stub([{"access_token": token, "expires_in": 3600}] + list(answers))
    urllib.request.urlopen = stub
    return stub


def teardown_function(*_):
    urllib.request.urlopen = _REAL_URLOPEN
    for name in CREDS:
        os.environ.pop(name, None)
    os.environ.pop("NEXUS_DOCUMENT_TYPE_PRESCRIPTION", None)
    nexus.forget_token()


def _body(name="claim-copy.pdf", document_type=nexus_documents.SUPPORTING):
    return nexus_documents.payload(
        claim_number="7696", funder_code="CIMAS01", provider_number="1234567",
        member_number="2015548568", suffix="00",
        transaction_number="TXN-20261017-ABCDE12345",
        system_identifier="RX5000",
        documents=[nexus_documents.descriptor(
            name, "application/pdf", document_type,
            transaction_id="TXN-20261017-ABCDE12345")])


def _upload(files=None, answers=(THEIR_ANSWER,), name="claim-copy.pdf"):
    stub = _setup(answers)
    reply = nexus_documents.send("7696", _body(name),
                                 files or [(name, "application/pdf", PDF)])
    return stub, reply


def _parts(call):
    """Take the multipart body apart into (headers, bytes) per part."""
    content_type = call["headers"]["content-type"]
    assert content_type.startswith("multipart/form-data; boundary="), content_type
    boundary = content_type.split("boundary=", 1)[1]
    # THE BOUNDARY IN THE HEADER IS THE BOUNDARY IN THE BODY. A mismatch is a
    # body their parser sees as one unreadable blob, which is a 400 that reads
    # as a rejected document.
    chunks = call["raw"].split(f"--{boundary}".encode())
    assert chunks[-1].strip() == b"--", "the body does not close its boundary"
    out = []
    for chunk in chunks[1:-1]:
        head, _, payload = chunk.lstrip(b"\r\n").partition(b"\r\n\r\n")
        out.append((head.decode(), payload[:-2] if payload.endswith(b"\r\n")
                    else payload))
    return out


# --- the form itself -------------------------------------------------------

def test_the_metadata_goes_as_json_and_the_file_as_a_file():
    stub, _ = _upload()
    parts = _parts(stub.calls[-1])
    assert len(parts) == 2, f"{len(parts)} parts, expected the payload and one file"

    head, raw = parts[0]
    assert 'name="payload"' in head, head
    assert "filename" not in head, "the metadata was sent as an attachment"
    assert "application/json" in head, head
    sent = json.loads(raw)
    assert sent["claimNumber"] == "7696"

    head, raw = parts[1]
    assert 'name="files"' in head, head
    assert 'filename="claim-copy.pdf"' in head, head
    assert "application/pdf" in head, head
    assert raw == PDF, "the file that arrived is not the file that was sent"


def test_the_upload_carries_the_token_and_not_a_json_content_type():
    stub, _ = _upload()
    headers = stub.calls[-1]["headers"]
    assert headers["authorization"].startswith("Bearer "), headers
    assert headers["x-nexus-org"] == "DPG77", headers
    # The JSON content type that every other call sends would make their
    # parser read the whole form as one document.
    assert "multipart/form-data" in headers["content-type"], headers


def test_the_claim_number_is_in_the_address():
    stub, _ = _upload()
    assert stub.calls[-1]["url"].endswith("/api/claim/7696/documents"), \
        stub.calls[-1]["url"]


def test_the_address_is_the_one_their_platform_answers_on():
    """Their sections 7.1 and 8.1 give an address that does not exist.

    `/api/v1/claim/{claimNumber}/documents` answers NX0002, "Resource not
    found", and every supporting document this pharmacy attached stayed in the
    queue because of it. Their platform takes the upload without the `v1` - the
    shape every other call already has - and says so itself, refusing an empty
    body there with "Supported types are: [multipart/form-data]".

    So this guards the shape rather than the string: no `v1`, and the same
    prefix as the claim it belongs to.
    """
    from app.services.gateway import Health263Switch

    path = nexus_documents.DOCUMENT_PATH.format(claim="7696")
    assert "/v1/" not in path, path
    assert path.startswith("/api/claim/"), path
    assert path.startswith(Health263Switch.CLAIM_PATH.rsplit("/", 1)[0]), (
        path, Health263Switch.CLAIM_PATH)


def test_a_filename_cannot_rewrite_the_envelope():
    """A quote or a newline in a scan's name would end the header early."""
    hostile = 'script".pdf\r\nContent-Disposition: form-data; name="payload'
    stub, _ = _upload(files=[(hostile, "application/pdf", PDF)], name=hostile)
    parts = _parts(stub.calls[-1])
    assert len(parts) == 2, f"the filename split the body into {len(parts)} parts"
    # Whatever is left of the name stays inside the quotes it was put in, so
    # the header it tried to forge is part of a filename and not a header of
    # its own: two header lines, one of them the disposition.
    head, raw = parts[1]
    lines = head.split("\r\n")
    assert len(lines) == 2, lines
    assert sum(1 for line in lines if line.startswith("Content-Disposition")) == 1, \
        "the filename forged a second Content-Disposition header"
    assert raw == PDF, "the file itself was altered"
    assert json.loads(parts[0][1])["claimNumber"] == "7696", "the metadata part moved"


def test_a_long_filename_is_cut_to_the_sixty_they_allow():
    long_name = "a-very-long-scan-name-" + "x" * 90 + ".pdf"
    stub, _ = _upload(files=[(long_name, "application/pdf", PDF)], name=long_name)
    head, _ = _parts(stub.calls[-1])[1]
    sent = head.split('filename="', 1)[1].split('"', 1)[0]
    assert len(sent) == 60, f"{len(sent)} characters went as the filename"


def test_two_documents_arrive_in_the_order_of_their_descriptors():
    stub = _setup([THEIR_ANSWER])
    body = nexus_documents.payload(
        claim_number="7696", funder_code="CIMAS01", provider_number="1234567",
        member_number="2015548568", suffix="01",
        transaction_number="TXN-1", system_identifier="RX5000",
        documents=[
            nexus_documents.descriptor("script.pdf", "application/pdf",
                                       nexus_documents.PRESCRIPTION,
                                       transaction_id="TXN-1"),
            nexus_documents.descriptor("photo.jpg", "image/jpeg",
                                       nexus_documents.SUPPORTING,
                                       transaction_id="TXN-1"),
        ])
    nexus_documents.send("7696", body, [("script.pdf", "application/pdf", PDF),
                                        ("photo.jpg", "image/jpeg", JPEG)])
    parts = _parts(stub.calls[-1])
    assert len(parts) == 3, f"{len(parts)} parts, expected the payload and two files"
    assert parts[1][1] == PDF and parts[2][1] == JPEG, "the files came out swapped"
    names = [json.loads(parts[0][1])["documents"][i]["originalFileName"]
             for i in (0, 1)]
    assert names == ["script.pdf", "photo.jpg"], names


# --- their section 7.2, and where it disagrees with their samples ----------

def test_the_suffix_goes_in_both_the_spellings_they_use():
    """Section 7.2 says dependantSuffix; both samples say memberSuffix."""
    body = _body()
    assert body["memberSuffix"] == "00" and body["dependantSuffix"] == "00", body


def test_a_missing_suffix_is_the_principal_member():
    body = nexus_documents.payload(
        claim_number="1", funder_code="F", provider_number="P",
        member_number="M", suffix="", transaction_number="T",
        system_identifier="RX5000",
        documents=[nexus_documents.descriptor("a.pdf", "application/pdf",
                                              nexus_documents.SUPPORTING,
                                              transaction_id="T")])
    assert body["memberSuffix"] == "00", body


def test_a_document_with_no_claim_number_is_refused_in_words():
    try:
        nexus_documents.payload(
            claim_number="", funder_code="F", provider_number="P",
            member_number="M", suffix="00", transaction_number="T",
            system_identifier="RX5000", documents=[{}])
    except nexus_documents.Unsendable as exc:
        assert "claim number" in str(exc), exc
        return
    raise AssertionError("a document was accepted with nothing to file it against")


def test_an_upload_with_no_documents_is_refused():
    try:
        nexus_documents.payload(
            claim_number="7696", funder_code="F", provider_number="P",
            member_number="M", suffix="00", transaction_number="T",
            system_identifier="RX5000", documents=[])
    except nexus_documents.Unsendable as exc:
        assert "document" in str(exc), exc
        return
    raise AssertionError("an empty upload was accepted")


def test_what_this_software_renders_has_no_door_of_its_own():
    """It used to be called a supporting document. Their platform will not take one.

    A claim copy is not a digitisation of a prescription and this suite said
    so, because their specification has a value for each. Sent the one for
    the first, the platform answered "Invalid documentType: SUPPORTING
    (expected PRESCRIPTION or LAB_REPORT)", so the distinction their document
    draws does not exist at the far end and there are two doors, not seven.

    The claim copy goes through the prescription door, which is the honest
    reading of their enumeration for a pharmacy: the document behind a
    dispensing is the prescription. Worth asking them whether a rendered
    prescription copy satisfies that type or whether they want a scan of the
    original.
    """
    assert nexus_documents.SUPPORTING in nexus_documents.TYPES,         nexus_documents.SUPPORTING
    assert "SUPPORTING" in nexus_documents.SPECIFIED,         "their own word for it has been forgotten rather than recorded"
    assert "SUPPORTING" not in nexus_documents.TYPES


def test_the_type_can_still_be_corrected_without_a_release():
    """The platform disagrees with the specification, so either may move.

    The value is what the platform answered to, not what the document says,
    and a deployment talking to a platform that has caught up with its own
    specification can set it back without waiting for a release.
    """
    os.environ["NEXUS_DOCUMENT_TYPE_PRESCRIPTION"] = "ORIGPAPPRS"
    reloaded = importlib.reload(nexus_documents)
    try:
        assert reloaded.PRESCRIPTION == "ORIGPAPPRS", reloaded.PRESCRIPTION
        assert reloaded.TYPES[0] == "ORIGPAPPRS", reloaded.TYPES
    finally:
        os.environ.pop("NEXUS_DOCUMENT_TYPE_PRESCRIPTION", None)
        importlib.reload(nexus_documents)
    assert nexus_documents.PRESCRIPTION == "PRESCRIPTION",         nexus_documents.PRESCRIPTION


def test_a_descriptor_says_a_machine_sent_it():
    entry = nexus_documents.descriptor("a.pdf", "application/pdf",
                                       nexus_documents.SUPPORTING,
                                       transaction_id="TXN-9")
    assert entry["createdBy"] == "RX5000", entry
    assert entry["correlationId"] == "TXN-9", entry
    assert entry["createdAtIso"].endswith("Z"), entry


def test_their_timestamps_carry_milliseconds_and_a_z():
    when = datetime(2026, 7, 18, 16, 47, 1, 983000, tzinfo=timezone.utc)
    assert nexus_documents.iso(when) == "2026-07-18T16:47:01.983Z", \
        nexus_documents.iso(when)


def test_a_naive_timestamp_is_read_as_utc_rather_than_refused():
    assert nexus_documents.iso(datetime(2026, 7, 18, 16, 47, 1)) \
        == "2026-07-18T16:47:01.000Z"


# --- what cannot be sent, said before the hour starts ----------------------

def test_an_empty_file_is_refused_in_words():
    try:
        nexus_documents.check("script.pdf", b"")
    except nexus_documents.Unsendable as exc:
        assert "empty" in str(exc), exc
        return
    raise AssertionError("an empty attachment was accepted")


def test_a_file_too_large_says_how_large_it_is():
    try:
        nexus_documents.check("scan.pdf", b"%PDF-" + b"0" * nexus_documents.SIZE_LIMIT)
    except nexus_documents.Unsendable as exc:
        assert "MB" in str(exc), exc
        return
    raise AssertionError("an oversized attachment was accepted")


def test_neither_a_pdf_nor_a_jpeg_is_refused_before_it_is_sent():
    try:
        nexus_documents.check("script.docx", b"PK\x03\x04 a word file")
    except nexus_documents.Unsendable as exc:
        assert "PDF" in str(exc) and "JPEG" in str(exc), exc
        return
    raise AssertionError("a format NH263 do not accept was accepted")


def test_the_format_is_what_the_bytes_are_not_what_the_name_says():
    """A photograph saved as .pdf is still a JPEG, and goes as one."""
    name, mime = nexus_documents.check("script.pdf", JPEG)
    assert mime == "image/jpeg", mime
    assert name == "script.pdf", name


def test_a_pdf_is_recognised_as_one():
    assert nexus_documents.mime_of(PDF) == "application/pdf"
    assert nexus_documents.mime_of(b"nothing in particular") == ""


# --- reading their answer --------------------------------------------------

def test_their_own_example_answer_is_read_as_stored():
    _, reply = _upload()
    answer = nexus_documents.read(reply)
    assert answer["ok"], answer
    assert answer["claim_number"] == "7696", answer
    outcome = answer["outcomes"][0]
    assert outcome["storage_key"].startswith("claims/7696/"), outcome
    assert outcome["sha256"].startswith("7a1c0382"), outcome
    assert "Virus scan completed" in answer["said"], answer["said"]


def test_a_bare_answer_is_read_as_well_as_one_in_two_envelopes():
    bare = {"claimNumber": "7696", "outcomes": [
        {"originalFileName": "a.pdf", "success": True, "sha256": "abc"}]}
    assert nexus_documents.read(bare)["ok"], "a bare answer was not understood"


def test_an_answer_with_no_outcomes_is_not_success():
    answer = nexus_documents.read({"body": {"data": {"claimNumber": "7696",
                                                     "outcomes": []}}})
    assert not answer["ok"], "an answer that said nothing was read as stored"
    assert "without saying" in answer["said"], answer["said"]


def test_one_failed_file_fails_the_upload():
    answer = nexus_documents.read({"claimNumber": "1", "outcomes": [
        {"originalFileName": "a.pdf", "success": True},
        {"originalFileName": "b.pdf", "success": False,
         "messages": [{"description": "Document type not recognised"}]},
    ]})
    assert not answer["ok"], "a rejected document was read as stored"
    assert "not recognised" in answer["said"], answer["said"]


def test_nonsense_instead_of_an_answer_is_not_success():
    for rubbish in (None, "", [], {"statusCode": "OK"}):
        assert not nexus_documents.read(rubbish)["ok"], rubbish


def test_the_sha256_they_report_can_be_checked_against_what_was_sent():
    """The only available proof that the bytes that arrived are the bytes that left."""
    ours = nexus_documents.digest(PDF)
    answer = nexus_documents.read({"claimNumber": "1", "outcomes": [
        {"originalFileName": "a.pdf", "success": True, "sha256": ours.upper()}]})
    assert answer["outcomes"][0]["sha256"] == ours, "their digest was not normalised"
    assert nexus_documents.digest(PDF) != nexus_documents.digest(PDF + b"x"), \
        "the digest does not change when the document does"


# --- the deadline ----------------------------------------------------------

def test_the_window_is_the_hour_their_section_seven_gives():
    assert nexus_documents.WINDOW.total_seconds() == 3600
    assert 0 < nexus_documents.MARGIN.total_seconds() < 3600, \
        "there is no room left to notice a missed upload"


def test_a_refused_upload_comes_back_as_a_nexus_error():
    stub = _setup([urllib.error.HTTPError(
        "https://nexus.peek.health263.co.zw/api/claim/7696/documents", 400,
        "no", {}, io.BytesIO(json.dumps(
            {"messages": [{"description": "CLAIM not found"}]}).encode()))])
    try:
        nexus_documents.send("7696", _body(), [("a.pdf", "application/pdf", PDF)])
    except nexus.NexusError as exc:
        assert "CLAIM not found" in exc.detail, exc.detail
        assert exc.code == "VALIDATION_FAILED", exc.code
        assert len(stub.calls) == 2, "the upload was retried on a rejection"
        return
    raise AssertionError("a refused upload looked like a stored document")


def test_the_document_type_is_one_of_the_two_their_platform_takes():
    """Their specification lists seven values and their platform takes two.

    Sent SUPPORTING, which is the first value in v1.4's own enumeration, the
    rehearsal platform answered on 25 October 2026:

        Invalid documentType: SUPPORTING (expected PRESCRIPTION or LAB_REPORT)

    Neither accepted value appears anywhere in their document. This is the
    same shape of gap as the upload address - section 7.1 publishes
    /api/v1/claim/{claimNumber}/documents, which answers NX0002, while the
    platform serves /api/claim/{claimNumber}/documents.
    """
    assert nexus_documents.TYPES == ("PRESCRIPTION", "LAB_REPORT"), \
        nexus_documents.TYPES
    for word in nexus_documents.SPECIFIED:
        if word in nexus_documents.TYPES:
            continue
        assert nexus_documents.type_for(word) in nexus_documents.TYPES, (
            f"{word}, out of their own specification, is still sent as "
            f"itself and their platform refuses the upload over it")


def test_a_pharmacys_own_rendering_is_filed_as_the_prescription():
    """There is no door for a claim copy, so it goes through the one there is.

    A pharmacy files a prescription behind a dispensing. With only
    PRESCRIPTION and LAB_REPORT open, anything this software renders about the
    dispensing is filed as a prescription rather than left to expire
    unfiled - and a laboratory report, where somebody says that is what it is,
    is still a laboratory report.
    """
    assert nexus_documents.type_for("") == "PRESCRIPTION"
    assert nexus_documents.type_for("LAB_REPORT") == "LAB_REPORT"
    assert nexus_documents.type_for("lab_report") == "LAB_REPORT", \
        "their value is not recognised in the case a caller happened to use"
    body = _body(document_type=nexus_documents.SUPPORTING)
    sent = body["documents"][0]["documentType"]
    assert sent in nexus_documents.TYPES, sent


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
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
