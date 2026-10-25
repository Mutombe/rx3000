"""A claim line says what happened to it, in the funder's own terms.

WHY THIS SUITE EXISTS

BonVie rejected CLM261000043 whole on 25 October 2026 - three medicines, ZWG
10,008.02, every penny of it handed to the patient - and all three lines were
stored as `PAID`. Nothing had been paid. The claim header was `REJECTED`, the
funder had attached its refusal to the claim rather than to any line, and the
per-line verdict fell through to PAID because a line with no figures on it
fails both of the two tests that came before.

Their own 6.2 says a funder "may accept, partially accept, or reject", so the
line is the unit a pharmacy argues about. These tests are about a line being
able to speak for itself: whether it was answered, what was allowed on it,
whether the sentence against it is its own or the claim's, and never saying
paid without money.

Pure: no database, no network. Their shapes come from the specification's own
sample reply, section 9.9.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.services import nexus_claim                             # noqa: E402

#: What we sent: three medicines, numbered the way `nexus_claim` numbers them.
SENT = {
    "claim_lines": [
        {"line_number": 1, "nappi_code": "020079", "quantity": 30.0,
         "description": "AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES",
         "total_price": 38.27, "icd10_code": "Z76.9"},
        {"line_number": 2, "nappi_code": "021001", "quantity": 1.0,
         "description": "MIRENA", "total_price": 9966.56,
         "icd10_code": "Z76.9"},
        {"line_number": 3, "nappi_code": "020296", "quantity": 1.0,
         "description": "AMOXYCILLIN (AMOXEN) 500MG CAPSULES",
         "total_price": 3.19, "icd10_code": "Z76.9"},
    ],
}


def _reply(code: str, services: list, message: list | None = None) -> dict:
    """Their reply, shaped as section 9.9 has it."""
    return {
        "transactionResponse": {"type": "CR", "number": "00001C"},
        "claimHeaderResponse": {
            "responseCode": code,
            "message": message or [],
            "totalValues": {"grossAmount": 1000802, "nettAmount": 0,
                            "currency": "ZWG"},
        },
        "serviceResponse": services,
        "message": [],
    }


def _bare(number: int) -> dict:
    """A service line the funder echoed and said nothing about.

    This is the shape BonVie actually returned: the line comes back, and
    `totalValues` carries no figures at all.
    """
    return {"number": number, "identifier": 1048576 + number,
            "message": [], "totalValues": {}}


def _answered(number: int, gross: float, nett: float) -> dict:
    return {"number": number, "identifier": 1048576 + number, "message": [],
            "totalValues": {"grossAmount": int(round(gross * 100)),
                            "nettAmount": int(round(nett * 100)),
                            "currency": "ZWG"}}


def test_a_line_with_no_figures_on_a_rejected_claim_is_not_paid():
    """The whole of CLM261000043, which is what started this."""
    reply = _reply("R", [_bare(1), _bare(2), _bare(3)], message=[
        {"type": "R", "code": "100",
         "description": "Claim has been rejected, suspected for duplicate "
                        "request."}])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    assert read["status"] == "REJECTED", read["status"]
    assert len(read["lines"]) == 3, read["lines"]
    for line in read["lines"]:
        assert line["status"] == "REJECTED", line
        assert line["approved_amount"] == 0.0, line
        # NOT PAID, and said so for a reason that is the claim's.
        assert line["answered"] is False, line
        assert "duplicate" in line["msg"].lower(), line
        assert line["msg_is_about_the_claim"] is True, line


def test_a_line_answered_with_nought_and_nought_on_a_refusal_is_refused():
    """What BonVie actually sent, read back from CLM261000044.

    Resending Shingairai's three medicines on 25 October 2026 drew a reply
    that answered every line with `grossAmount` and `nettAmount` both nought,
    on a claim it rejected twice over for a duplicate. That is neither
    silence nor a figure: `answered` is true and nothing was settled. It read
    `NOT_SAID` beside `answered: True`, which is a contradiction, and the
    line was refused.
    """
    reply = _reply("R", [
        _answered(1, 0.0, 0.0), _answered(2, 0.0, 0.0), _answered(3, 0.0, 0.0),
    ], message=[
        {"type": "R", "code": "100",
         "description": "Claim has been rejected, suspected for duplicate "
                        "request."}])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    assert read["status"] == "REJECTED", read["status"]
    for line in read["lines"]:
        assert line["status"] == "REJECTED", line
        # They did answer it, and what they answered was nothing.
        assert line["answered"] is True, line
        # So the claim's reason stands in, and says that it is the claim's.
        assert "duplicate" in line["msg"].lower(), line
        assert line["msg_is_about_the_claim"] is True, line


def test_a_refused_line_on_a_partly_accepted_claim_is_not_given_the_wrong_words():
    """"Accepted in part" must never appear against the line thrown out.

    The claim's sentence stands in only where the CLAIM was refused. On a P,
    the claim was partly accepted and that is not the reason the one refused
    line was refused.
    """
    reply = _reply("P", [_answered(1, 38.27, 38.27), _answered(2, 9966.56, 0.0)])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    by_number = {line["line_number"]: line for line in read["lines"]}
    assert by_number[2]["status"] == "REJECTED", by_number[2]
    assert by_number[2]["msg"] == "", by_number[2]
    assert by_number[2]["msg_is_about_the_claim"] is False, by_number[2]
    assert by_number[1]["msg"] == "", by_number[1]


def test_a_funder_may_accept_one_medicine_and_refuse_another():
    """Their 6.2: accept, partially accept, or reject. Per line."""
    reply = _reply("P", [
        _answered(1, 38.27, 38.27),        # allowed in full
        _answered(2, 9966.56, 0.0),        # asked for, allowed nothing
        _answered(3, 3.19, 2.00),          # cut to their tariff
    ])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    by_number = {line["line_number"]: line for line in read["lines"]}
    assert by_number[1]["status"] == "PAID", by_number[1]
    assert by_number[2]["status"] == "REJECTED", by_number[2]
    assert by_number[3]["status"] == "PART_PAID", by_number[3]
    assert by_number[3]["approved_amount"] == 2.00, by_number[3]
    # Each of them was genuinely answered, so none borrows the claim's words.
    for line in read["lines"]:
        assert line["answered"] is True, line
        assert line["msg_is_about_the_claim"] is False, line


def test_a_pended_line_is_not_a_refused_line():
    """Their D is pended with NetAmount = 0 by definition, section 5.21.

    Nought allowed under a D is money that has not arrived yet; calling it
    rejected writes it off.
    """
    reply = _reply("D", [_answered(1, 38.27, 0.0)])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    assert read["status"] == "PENDED", read["status"]
    assert read["lines"][0]["status"] == "PENDED", read["lines"][0]


def test_a_line_answered_with_nothing_on_a_live_claim_says_so():
    """Not every silence is a refusal.

    A claim that was accepted, whose third line the funder simply did not
    mention, must not report that line as paid and must not report it as
    refused either. It has not been answered, and that is the fact.
    """
    reply = _reply("A", [_answered(1, 38.27, 38.27), _bare(2)])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    by_number = {line["line_number"]: line for line in read["lines"]}
    assert by_number[1]["status"] == "PAID", by_number[1]
    assert by_number[2]["status"] == "NOT_SAID", by_number[2]
    assert by_number[2]["answered"] is False, by_number[2]


def test_their_line_number_is_read_before_their_identifier():
    """Section 9.9 carries `number: 1` beside `identifier: 1048576`.

    Reading the identifier as the line number matches nothing that was sent.
    It fell through to position, which is right only while every line comes
    back in order - and when one does not, a funder's money lands against
    another medicine.
    """
    # Deliberately out of order, so position cannot rescue it.
    reply = _reply("P", [_answered(3, 3.19, 3.19),
                         _answered(1, 38.27, 38.27)])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)

    by_number = {line["line_number"]: line for line in read["lines"]}
    assert set(by_number) == {1, 3}, sorted(by_number)
    # And the money is against the right medicine, which is the whole point.
    capture = read["capture"]
    on = {row["line_number"]: row for row in capture["lines"]}
    assert on[3]["description"] == "AMOXYCILLIN (AMOXEN) 500MG CAPSULES", on[3]
    assert on[1]["description"] == "AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES", on[1]
    assert on[3]["nett"] == 3.19, on[3]
    assert on[1]["nett"] == 38.27, on[1]


def test_the_capture_carries_whether_each_line_was_answered():
    """The screen has to be able to tell refused from unanswered."""
    reply = _reply("R", [_bare(1)], message=[
        {"type": "R", "code": "100",
         "description": "Claim has been rejected, suspected for duplicate "
                        "request."}])
    read = nexus_claim.read({"data": {"response": reply}}, SENT)
    row = read["capture"]["lines"][0]

    assert row["answered"] is False, row
    assert row["said_is_about_the_claim"] is True, row
    assert "duplicate" in row["said"].lower(), row
    assert row["status"] == "REJECTED", row


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as exc:                   # noqa: BLE001
            failures += 1
            print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
    print()
    print("all passed" if not failures else f"{failures} failed")
    raise SystemExit(1 if failures else 0)
