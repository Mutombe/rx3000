"""The funder answered, and a pharmacist can still read it tomorrow.

A claim is sent in the second between the medicine being bagged and the
patient walking to the till. What came back used to be a status, a figure and
a four second toast; the rest of the answer - the transaction number, the line
that was cut, the warning about the tariff, the message asking for the
prescription to be linked - arrived in the same reply and was dropped.

This guard holds the three halves of putting that right:

  THE ANSWER IS KEPT. `nexus_claim.capture` reads their reply into the shape
  the screen draws, and `claim_switch._answered` writes it onto the claim
  before anything is summarised out of it.

  NOTHING IS A DASH. A claim that never reached a funder, one settled here,
  one raised before any of this existed: the result says which, in a sentence.

  A REVERSAL TELLS THE FUNDER FIRST. The stock does not move, the sale is not
  withdrawn and the script is not reopened until the funder has agreed - a
  pharmacy whose stock went back while the funder still holds the claim is in
  a worse state than one that was told it could not be done.

Run:  python qa/the-capture-result-outlives-the-counter.py [--plant]
"""
from __future__ import annotations

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "backend"))

CAPTURE = os.path.join(ROOT, "backend", "app", "services", "claim_capture.py")
SWITCH = os.path.join(ROOT, "backend", "app", "services", "claim_switch.py")
SCREEN = os.path.join(ROOT, "frontend", "src", "components", "ClaimCapture.tsx")


def read(path: str) -> str:
    return io.open(path, encoding="utf-8").read()


# Their own sample, with the two messages off the photographed result screen:
# a biometric that matched another beneficiary, and the one that tells a
# pharmacy to link the prescription and not to send paper.
REPLY = {"data": {"response": {
    "transactionResponse": {"number": "APWEB-1792578128425-435",
                            "dateTime": "20261021122208"},
    "claimHeaderResponse": {
        "responseCode": "P",
        "claimNumber": "30204 MUSANHU P",
        "authorisationNumber": "20257409",
        "message": [
            {"type": "I", "code": "131",
             "description": "Biometric did not match supplied beneficiary, but "
                            "another beneficiary on the membership was a match"},
            {"type": "I", "code": "NX4001",
             "description": "Please link the prescription and do not submit a "
                            "paper claim to FMH Gold USD for this claim."},
        ],
        "totalValues": {"grossAmount": 63000, "nettAmount": 14529,
                        "levyAmount": 0, "patientPayAmount": 48471,
                        "currency": "USD"},
    },
    "serviceResponse": [{
        "number": 1, "identifier": 1,
        "consumableResponse": [{
            "number": 1, "code": "C00097", "identifier": 1,
            "referenceNumber": "14256966",
            "message": [{"type": "W", "code": "6",
                         "description": "AMOUNT CLAIMED EXCEEDS TARIFF AMOUNT"}],
            "totalValues": {"grossAmount": 63000, "nettAmount": 14529,
                            "levyAmount": 0, "patientPayAmount": 48471,
                            "currency": "USD"},
        }],
        "totalValues": {"grossAmount": 63000, "nettAmount": 14529,
                        "currency": "USD"},
    }],
    "message": [{"type": "I", "code": "APID",
                 "description": "07EA0A15-0A16-2151-5F10-7E69C5BDD666"}],
}}}

SENT = {
    "provider_details": {"practice_number": "270822"},
    "patient_details": {"policy_number": "13639574", "dependent_code": "01"},
    "claim_number": "30204 MUSANHU P",
    "biometric": {"template": "AAAA"},
    "claim_lines": [{
        "line_number": 1, "nappi_code": "C00097",
        "description": "Albumin human 20%", "quantity": 1.0,
        "total_price": 630.00, "icd10_code": "Z76.9",
    }],
}


def faults() -> list[str]:
    said: list[str] = []
    from app.services import nexus_claim

    answer = nexus_claim.read(REPLY, SENT)
    got = answer.get("capture") or {}

    if not got:
        return ["The funder's answer is read and thrown away again: "
                "`nexus_claim.read` returns no capture at all."]

    # ---- 1. everything on their own result screen -----------------------
    expected = {
        "provider_number": "270822",
        "claim_number": "30204 MUSANHU P",
        "member_number": "13639574",
        "suffix": "01",
        "transaction_number": "APWEB-1792578128425-435",
        "response_code": "P",
        "biometric": "signed",
    }
    for field, want in expected.items():
        if got.get(field) != want:
            said.append(
                "The capture lost %s: the funder answered %r and it reads %r. "
                "It is on their own result screen and a pharmacist quotes it "
                "on the telephone." % (field, want, got.get(field)))

    totals = got.get("totals") or {}
    for field, want in (("gross", 630.00), ("nett", 145.29),
                        ("patient_pays", 484.71)):
        if abs(float(totals.get(field) or 0) - want) > 0.005:
            said.append("The %s on the capture is %r, and the funder said %.2f. "
                        "Their integers are hundredths."
                        % (field, totals.get(field), want))
    if (totals.get("currency") or "") != "USD":
        said.append("The capture does not carry the currency the funder "
                    "answered in, so every figure on the screen is a bare "
                    "number that could be either of two currencies.")

    # ---- 2. their messages, with their codes ---------------------------
    messages = got.get("messages") or []
    codes = [m.get("code") for m in messages]
    for code in ("131", "NX4001", "APID"):
        if code not in codes:
            said.append(
                "Message %s is missing from the capture. The funder sent "
                "three and the screen shows %d." % (code, len(messages)))
    link = next((m for m in messages if m.get("code") == "NX4001"), None)
    if link and "link" not in (link.get("said") or "").lower():
        said.append("The message telling the pharmacy to link the "
                    "prescription has lost its words.")

    # ---- 3. the line, and what was cut off it --------------------------
    lines = got.get("lines") or []
    if len(lines) != 1:
        said.append("One line was sent and the capture holds %d." % len(lines))
    else:
        line = lines[0]
        if line.get("description") != "Albumin human 20%":
            said.append(
                "The line on the capture is named %r. The funder answers "
                "about a consumable code; what the pharmacist has to go and "
                "look at is the medicine, and only what we sent knows that."
                % line.get("description"))
        if "TARIFF" not in (line.get("said") or "").upper():
            said.append("The warning on the line - the amount claimed "
                        "exceeding their tariff - is not on the capture, so "
                        "the screen cannot say why the line was cut.")
        if abs(float(line.get("nett") or 0) - 145.29) > 0.005:
            said.append("The line's allowed amount is %r rather than 145.29."
                        % line.get("nett"))

    # ---- 4. it is written onto the claim before it is summarised -------
    switch = read(SWITCH)
    answered = switch.split("def _answered(", 1)
    if len(answered) < 2:
        said.append("`claim_switch._answered` is gone, so nothing writes the "
                    "funder's answer onto the claim.")
    else:
        body = answered[1].split("\ndef ", 1)[0]
        # The assignment, not the word: the comment above it names the
        # column too, and matching that proved the ordering was fine when it
        # was not.
        wrote = "claim.capture_json ="
        if wrote not in body:
            said.append("The funder's answer is not written to "
                        "`claim.capture_json`, so it lives only as long as "
                        "the toast that reports it.")
        elif body.index(wrote) > body.index("claim.status = STATUS"):
            said.append("The capture is written after the answer has been "
                        "flattened into a status, which is the order that "
                        "lost it in the first place.")

    # ---- 5. a reversal tells the funder before it moves anything -------
    capture = read(CAPTURE)
    reverse = capture.split("def reverse(", 1)
    if len(reverse) < 2:
        said.append("There is no way to reverse a capture.")
    else:
        body = reverse[1].split("\ndef ", 1)[0]
        order = [body.find("_tell_the_funder"), body.find("return_sale_stock"),
                 body.find("_undo_dispensings"), body.find('sale.status = "void"')]
        if -1 in order:
            said.append("A reversal no longer does all four of: tell the "
                        "funder, return the stock, undo the dispensings, "
                        "withdraw the sale.")
        elif order != sorted(order):
            said.append(
                "A reversal moves the pharmacy's own records before the "
                "funder has agreed. A pharmacy whose stock went back while "
                "the funder still holds the claim is worse off than one that "
                "was told it could not be done.")
        for guard in ("already been paid", "filed with ZIMRA",
                      "already been collected"):
            if guard not in capture:
                said.append("A reversal no longer refuses the case of a sale "
                            "%r, so it would put back stock that is not on "
                            "the shelf." % guard)

    # ---- 6. nothing on the screen is a dash ----------------------------
    screen = read(SCREEN)
    if "nothing_from_the_funder" not in screen:
        said.append("The screen no longer says why there is no funder's "
                    "answer, so a claim settled here and one that was "
                    "refused look the same: empty.")
    if re.search(r'>\s*[-–—]\s*<', screen):
        said.append("Something on the capture result is drawn as a dash. "
                    "What is missing is said in words.")

    return said


def report(said: list[str]) -> int:
    if said:
        print("the capture result does not survive the counter:\n")
        for one in said:
            print(" -", one)
        return 1
    print("their whole answer is read, kept on the claim, and shown in words")
    print("a reversal tells the funder before it moves anything here")
    return 0


def plant() -> int:
    """Break each half in turn and insist the guard sees it."""
    import copy

    global REPLY
    ok = True

    # The funder's warning on the line, dropped.
    kept = copy.deepcopy(REPLY)
    (kept["data"]["response"]["serviceResponse"][0]
     ["consumableResponse"][0])["message"] = []
    whole, REPLY = REPLY, kept
    try:
        caught = [s for s in faults() if "tariff" in s.lower()]
    finally:
        REPLY = whole
    print("%-34s %s" % ("the line's warning dropped",
                        "seen" if caught else "MISSED"))
    ok = ok and bool(caught)

    # The capture written after the status, which is the order that lost it.
    switch = read(SWITCH)
    good = "    claim.capture_json = json.dumps(capture) if capture else \"\""
    if good not in switch:
        print("CANNOT PLANT the ordering: the line it moves is not there")
        return 1
    moved = switch.replace(good + "\n", "", 1).replace(
        "    claim_trail.record(db, claim.id, \"submitted\"",
        good + "\n    claim_trail.record(db, claim.id, \"submitted\"", 1)
    io.open(SWITCH, "w", encoding="utf-8", newline="").write(moved)
    try:
        caught = [s for s in faults() if "flattened" in s]
    finally:
        io.open(SWITCH, "w", encoding="utf-8", newline="").write(switch)
    print("%-34s %s" % ("the capture written too late",
                        "seen" if caught else "MISSED"))
    ok = ok and bool(caught)

    # A reversal that moves the stock before the funder has agreed.
    capture = read(CAPTURE)
    before = """    answer = _tell_the_funder(db, claim, sale, why, user)"""
    if before not in capture:
        print("CANNOT PLANT the reversal order")
        return 1
    swapped = capture.replace(
        before,
        "    answer = \"\"", 1).replace(
        "    claims_engine.reverse_claim(db, claim)",
        "    answer = _tell_the_funder(db, claim, sale, why, user)\n"
        "    claims_engine.reverse_claim(db, claim)", 1)
    io.open(CAPTURE, "w", encoding="utf-8", newline="").write(swapped)
    try:
        caught = [s for s in faults() if "before the funder has agreed" in s]
    finally:
        io.open(CAPTURE, "w", encoding="utf-8", newline="").write(capture)
    print("%-34s %s" % ("stock back before the funder",
                        "seen" if caught else "MISSED"))
    ok = ok and bool(caught)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
