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
ENGINE = os.path.join(ROOT, "backend", "app", "services", "claims_engine.py")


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
                            "levyAmount": 1500, "discountAmount": 630,
                            "dispensingFeeAmount": 250,
                            "patientPayAmount": 48471,
                            "currency": "USD"},
        }],
        "totalValues": {"grossAmount": 63000, "nettAmount": 14529,
                        "currency": "USD"},
    }],
    "message": [{"type": "I", "code": "APID",
                 "description": "07EA0A15-0A16-2151-5F10-7E69C5BDD666"}],
}}}

SENT = {
    # THE KEY THE REAL PAYLOAD USES, which is not the one this said. It read
    # `practice_number`, a key `claim_switch.provider_at` has never produced,
    # and the capture read the same invented key - so the two agreed with each
    # other and neither agreed with a claim. On a real capture the Practice
    # line was empty. The check below keeps this fixture tied to the shape the
    # dispensary actually builds.
    "provider_details": {"ahfoz_number": "270822",
                         "group_practice_number": "", "practice_type": "Pharmacy"},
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
    from app.services import claim_switch, nexus_claim

    # THE FIXTURE MUST SPEAK THE SHAPE THE DISPENSARY REALLY BUILDS. This is
    # the failure that hid the missing practice number: a fixture inventing a
    # key, and the code under test reading the same invented key, so the pair
    # agreed with each other and with no claim ever sent. Read off the one
    # function that builds the block rather than written out again here.
    import inspect

    builds = inspect.getsource(claim_switch.provider_at)
    for key in SENT["provider_details"]:
        if f'"{key}"' not in builds:
            said.append(f"this check sends the provider as {key!r} and "
                        f"claim_switch.provider_at does not build that key, "
                        f"so it is guarding a shape no claim has.")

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
        # ---- EVERY FIGURE THEY PUT ON THE LINE, not two of twelve --------
        #
        # Their Total Values record is the same twelve fields on a header, a
        # service and a consumable, and a short paid line says WHY in them: a
        # levy, a discount, a fee, an amount above their own price. Two were
        # being kept, so the screen could show that a line was cut and never
        # what cut it - and the pharmacist's next move was the funder's own
        # portal, which is the thing this capture exists to replace.
        values = {v.get("name"): v.get("amount") for v in (line.get("values") or [])}
        for name, want in (("Levy", 15.00), ("Discount", 6.30),
                           ("Dispensing fee", 2.50)):
            if abs(float(values.get(name) or 0) - want) > 0.005:
                said.append(
                    "The %s on the line is %r and the funder answered %.2f. "
                    "It is what took the money off this line, and without it "
                    "the screen can only say the line was short paid."
                    % (name.lower(), values.get(name), want))
        if abs(float(line.get("their_gross") or 0) - 630.00) > 0.005:
            said.append("The funder's own gross for the line is %r rather "
                        "than 630.00, so a line cut to their tariff before "
                        "adjudication reads as one paid in full."
                        % line.get("their_gross"))

    # ---- 3b. AND A CLAIM NOBODY ANSWERED DRAWS NO FUNDER'S COLUMN ------
    #
    # A claim settled in this pharmacy has no per-medicine split and cannot
    # have one: the levy is charged on the claim, not on each line. The screen
    # used to rule the two columns anyway and print "not said" on every row of
    # them, which reads as a fault rather than as a claim nobody was asked
    # about - and the sentence above it could only say "settled here", naming
    # no reason and no field to fix. Both halves are checked here: the columns
    # are conditional on `from_the_funder`, and the reason comes off the trail
    # where `claims_engine` writes `route`'s own sentence.
    screen = read(SCREEN)
    for want, why in (
        # THE CONDITION HAS A NAME NOW AND IT ASKS MORE, NOT LESS. It was
        # `capture.from_the_funder` written out at each column. BonVie
        # adjudicate the service and send nought against every medicine under
        # it, which is a funder who answered and still priced nothing per
        # line, so six rows of ZWG0.00 were ruled beneath a claim they had
        # paid. `perLine` is that test AND `money_per_line !== false`. Checked
        # by its name rather than by the whole expression, so the next thing
        # that has to be true of these columns can be added to one definition
        # instead of to a literal in a guard.
        ('const perLine = capture.from_the_funder',
         "the two funder columns no longer hang off one named condition, so "
         "they can disagree about when a funder has priced the medicines"),
        ('{perLine && <th className="num">Scheme pays</th>}',
         "the Scheme pays column is drawn whether or not a funder answered"),
        ('{perLine && <th className="num">Patient pays</th>}',
         "the Patient pays column is drawn whether or not a funder answered"),
        # THE PARAGRAPH THAT EXPLAINED THE MISSING COLUMNS IS GONE, ON
        # PURPOSE, AND THIS CHECKED FOR IT.
        #
        # It was four lines of this software's reasoning about its own table —
        # "the funder did not price the medicines, so these columns are not
        # ruled" — printed on a screen whose job is to show what a funder
        # said. A table does not rule columns it has no figures for, and the
        # figures it does have are at the top under their own labels. Nothing
        # was hidden by taking it away: there was never a number there.
        #
        # What still has to be true is the sentence this guard was really
        # about: a claim no funder answered says WHY, naming the field that
        # would change it, and that is `_why_it_stayed` below.
        ("!capture.from_the_funder && capture.nothing_from_the_funder",
         "the screen no longer carries the account of a claim with nothing on "
         "it, so a claim nobody was asked and one a funder refused read "
         "alike"),
        ("cap-line-values",
         "the funder's per-line levy, discount and fees are kept and never "
         "shown"),
    ):
        if want not in screen:
            said.append(f"On the capture screen, {why}.")

    # THE REASON IS ON THE `deferred` EVENT NOW. A claim nobody was asked used
    # to split two ways - held where the route would not carry it, filed as
    # settled where no fund was coded at all - and `submit_claim` ended that:
    # one situation, no funder has answered, all of them held. So nothing has
    # written a `settled_here` event since, and this checked for one. What has
    # to be true is unchanged: the sentence `claim_switch.route` worked out,
    # naming the one field that would change the answer, is written onto the
    # trail at the moment the claim is not sent, and the capture screen reads
    # it back.
    engine = read(ENGINE)
    if 'said=said)' not in engine or 'stayed = claim_switch.route(' not in engine:
        said.append("A claim answered in this pharmacy records no reason for "
                    "not having gone to a funder, so the screen is back to "
                    "'settled here' and the pharmacist is back to guessing "
                    "which field is empty.")
    capture = read(os.path.join(ROOT, "backend", "app", "services",
                                "claim_capture.py"))
    if 'claim_trail.said(db, claim.id, "deferred")' not in capture:
        said.append("The capture screen reads the reason off `settled_here` "
                    "alone, which nothing has written since claims nobody was "
                    "asked started being held. It finds nothing and says "
                    "'answered in this pharmacy' with no reason attached.")
    if 'said="Sent to the funder."' in engine:
        said.append("A locally answered claim still writes 'Sent to the "
                    "funder' on its own trail, which is the one thing that "
                    "did not happen to it.")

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
