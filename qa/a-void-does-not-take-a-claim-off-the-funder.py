"""Voiding a sale here does not say the funder gave the money back.

WHAT HAPPENED

CLM261100025, 10 November 2026. Alliance Health accepted it in part at
10:18:31 and part-paid it. At 10:41:22 a reversal was tried and their switch
refused it - the claim carries no date of birth, which is the field they match
the beneficiary on - so Alliance were never told anything. The sale was then
voided at the till.

Voiding wrote `reversed` onto the claim's status and did nothing else: no
`reversed_at`, no reason, no event on the trail. From that moment the captures
list, which falls back to the status word where there is no `reversed_at`,
said the claim had been reversed. Alliance went on holding a part-paid claim
for a sale that no longer existed, and nothing in this pharmacy said so.

And the lock: `reversal_standing` and `reverse` both refused to act on a claim
whose status was already `reversed`, so the void had quietly taken away the
only way to tell them.

WHAT THIS GUARDS

  A CLAIM THE FUNDER IS HOLDING KEEPS THEIR WORD FOR IT. `partial` is what
  Alliance said, and a void here is not an answer from Alliance.

  THE WITHDRAWAL IS RECORDED. `sale_withdrawn` on the trail, with a sentence
  saying whether anybody has been told. A status quietly rewritten is a fact
  with no time, no author and no reason.

  THE CLAIM IS STILL REVERSIBLE AFTERWARDS. The whole point: the money is
  still at the funder and somebody has to go and take it back.

  A CLAIM NOBODY WAS SENT IS STILL CANCELLED. It is the ordinary case - a
  scheme with no fund code, a claim held here - and nothing is owed to
  anybody, so the status may say so.

  AND THE REFUSAL IS READ OFF `reversed_at`. That column is written by one
  thing, a funder answering a reversal. Reading the status word instead is
  what made a void withdraw the button.

  AND A REVERSAL NAMES THE BENEFICIARY THE CLAIM NAMED. Rebuilding it from
  a second member lookup is what refused this one: the funder had already
  supplied the date of birth, on the claim being reversed.

Run:  python qa/a-void-does-not-take-a-claim-off-the-funder.py [--plant]
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ENGINE = os.path.join(ROOT, "backend", "app", "services", "claims_engine.py")
CAPTURE = os.path.join(ROOT, "backend", "app", "services", "claim_capture.py")

# A database of this guard's own, set before the app is imported. See
# `a-guard-gets-its-own-database`: a bare SessionLocal here writes unstamped
# rows into whatever the environment happens to point at.
SCRATCH = os.path.join(tempfile.gettempdir(), "rx5000-void-claim.sqlite")


def read(path: str) -> str:
    return io.open(path, encoding="utf-8").read()


class FakeClaim:
    """Enough of a claim for `reverse_claim` to decide about, and no more."""

    def __init__(self, status, submitted_at=None, transaction=""):
        self.id = 1
        self.status = status
        self.submitted_at = submitted_at
        self.capture_transaction_id = transaction
        self.response_message = ""
        self.currency_code = "USD"
        self.amount_approved = 44.0
        self.amount_claimed = 444.0
        self.reversed_at = None


class Recorder:
    """The trail, caught rather than written."""

    def __init__(self):
        self.events: list[tuple] = []

    def record(self, db, claim_id, what, **kw):
        self.events.append((what, kw.get("said", "")))
        return None


def faults() -> list[str]:
    said: list[str] = []

    os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH}"
    from backend.app.services import claim_trail, claims_engine

    if "sale_withdrawn" not in claim_trail.EVENTS:
        said.append(
            "`sale_withdrawn` is not one of the trail's events, so a sale "
            "taken back here cannot be recorded against the claim it "
            "cancelled. The vocabulary is closed and `record` drops what it "
            "does not know, silently.")

    kept = claim_trail.record
    heard = Recorder()
    claims_engine.claim_trail.record = heard.record
    try:
        # ---- the one that cost money ---------------------------------
        theirs = FakeClaim("partial", submitted_at="2026-11-10T10:18:31",
                           transaction="TXN-20261110-A47C669454")
        claims_engine.reverse_claim(None, theirs)
        if theirs.status != "partial":
            said.append(
                "Voiding a sale writes over the funder's own word for the "
                "claim: Alliance said %r and this says %r. They are holding a "
                "part-paid claim for a sale that no longer exists, and every "
                "screen here now says it was taken back."
                % ("partial", theirs.status))
        if theirs.reversed_at is not None:
            said.append(
                "Voiding a sale stamps `reversed_at`, which is the record of "
                "a FUNDER answering a reversal. Nothing was sent to one.")
        if not [e for e in heard.events if e[0] == "sale_withdrawn"]:
            said.append(
                "A sale taken back here leaves no event on the claim's "
                "trail. The status was rewritten with no time, no author and "
                "no reason, which is how CLM261100025 came to read as "
                "reversed.")
        elif not any("not been told" in e[1]
                     for e in heard.events if e[0] == "sale_withdrawn"):
            said.append(
                "The `sale_withdrawn` event on a claim the funder is holding "
                "does not say the funder has not been told. That sentence is "
                "the only thing sending anybody back to take the money off "
                "them.")

        # ---- and the ordinary one, which must still be cancelled ------
        heard.events.clear()
        nobodys = FakeClaim("deferred")
        claims_engine.reverse_claim(None, nobodys)
        if nobodys.status != "reversed":
            said.append(
                "A claim no funder was ever sent is no longer cancelled when "
                "its sale is voided. Nothing is owed to anybody on it and the "
                "claim should not be left standing against the patient.")
        if not [e for e in heard.events if e[0] == "sale_withdrawn"]:
            said.append(
                "A claim cancelled here leaves no event on its trail either.")
    finally:
        claims_engine.claim_trail.record = kept

    # ---- and who gets to say a rejected claim cannot come back -------
    #
    # Alliance reversed CLM261100024 - which they had stamped Rejected - at
    # 20:01 on 10 November 2026, answering "Successful reversal". Their 6.5
    # states no eligibility rule and their 5.21 ties Z and Y to no claim
    # state, so this is the funder's answer and never ours to predict. A
    # claim they were actually sent goes to them and they decide.
    sent_and_refused = FakeClaim("rejected", submitted_at="2026-11-10T09:19:37",
                                 transaction="TXN-20261110-A6626FA17A")
    sent_and_refused.amount_approved = 0.0
    if not claims_engine.may_reverse(sent_and_refused):
        said.append(
            "A rejected claim the funder was actually sent cannot be taken "
            "back off them here, so this software decides a question NH263 "
            "have never answered. Alliance reversed exactly such a claim and "
            "said so; v1.4 states no rule either way.")

    never_sent = FakeClaim("rejected")
    never_sent.amount_approved = 0.0
    never_sent.submitted_at = None
    never_sent.capture_transaction_id = ""
    if claims_engine.may_reverse(never_sent):
        said.append(
            "A rejected claim nobody was ever sent is offered for reversal, "
            "which would name a claim at a funder who has never had one.")

    # ---- the beneficiary a reversal names ----------------------------
    #
    # Not a void, but the other half of the same morning: the reversal that
    # was refused before it reached Alliance at all. `claim_switch.payload`
    # asks the funder for the fields this pharmacy's patient record is short
    # of, so a reversal worked the beneficiary out a second time from a
    # second lookup - and a lookup that answers nothing refuses a reversal
    # for a date of birth the funder supplied twenty-three minutes earlier.
    from backend.app.services import claim_capture

    class Filed:
        request_json = json.dumps({"patient_details": {
            "policy_number": "30401401N", "dependent_code": "01",
            "first_name": "Aliyana", "last_name": "Abdul",
            "date_of_birth": "1953-10-15", "gender": "M"}})

    class OneRow:
        def query(self, *a):
            return self

        def filter(self, *a):
            return self

        def first(self):
            return Filed()

    filed = FakeClaim("partial", transaction="TXN-20261110-A47C669454")
    today = {"policy_number": "30401401N", "dependent_code": "01",
             "first_name": "Aliyana", "last_name": "Abdul",
             "date_of_birth": "", "gender": "", "id_number": "63-052201A00"}
    named = claim_capture._the_beneficiary_as_filed(OneRow(), filed, today)
    if named.get("date_of_birth") != "1953-10-15":
        said.append(
            "A reversal does not take the beneficiary from the claim it is "
            "about. It is rebuilt from a second member lookup, so a lookup "
            "that answers nothing refuses the reversal for a date of birth "
            "the funder itself supplied on the claim - which is how "
            "CLM261100025 could not be taken back off Alliance.")
    if named.get("id_number") != "63-052201A00":
        said.append(
            "The claim as filed wipes a field today's payload has and it did "
            "not. A blank on the old request is not a correction.")

    # And that the reversal actually uses it. The function above can be
    # perfect and reach nothing, which is how it would be lost: the body
    # `claim_switch.payload` returns is the one that goes on the wire.
    told = read(CAPTURE)
    start = told.find("def _tell_the_funder")
    if start < 0:
        said.append("`_tell_the_funder` is gone from claim_capture.")
    elif "_the_beneficiary_as_filed(" not in told[start:told.find(
            "transaction = gateway.new_transaction_id()", start)]:
        said.append(
            "`_tell_the_funder` sends a reversal built from a fresh member "
            "lookup. The beneficiary on a reversal is the beneficiary on the "
            "claim it is about, and asking the funder again is what refused "
            "the only reversal Alliance were ever sent.")

    # ---- a funder saying "we did not" ---------------------------------
    #
    # Their 5.21: Z is "Successful Reversal", Y is "Unsuccessful Reversal -
    # Claim Failed to reverse from the funder systems". Y arrives as an
    # ordinary 200 with a body, so it is not a GatewayError and was not
    # looked at: the stock went back, the dispensings were deleted, the sale
    # was voided and the counter was told "reversed", while the funder went
    # on holding the claim.
    tail = told[start:told.find("def _undo_dispensings", start)] if start >= 0 else ""
    # The `if` itself, not the words: `commit=answer.status != "REVERSED"` a
    # few lines above carries the same comparison and would satisfy a looser
    # test while the refusal was gone.
    if tail and 'if answer.status != "REVERSED":' not in tail:
        said.append(
            "`_tell_the_funder` undoes the dispensing whatever the funder "
            "answered. Only a GatewayError is read as a refusal, and their "
            "Y - Unsuccessful Reversal - comes back as a 200, so a claim "
            "they refused to reverse is taken off the shelf here and the "
            "counter is told it was reversed.")

    # ---- and the button that a void must not take away ---------------
    capture = read(CAPTURE)
    for where in ("def reversal_standing", "def reverse("):
        start = capture.find(where)
        if start < 0:
            said.append("`%s` is gone from claim_capture."
                        % where.split()[-1].rstrip("("))
            continue
        body = capture[start:start + 3000]
        if '(claim.status or "") == "reversed"' in body:
            said.append(
                "`%s` refuses a claim on the WORD `reversed` rather than on "
                "`reversed_at`. A sale voided here used to write that word, "
                "so the void removed the only way to take the claim back off "
                "a funder who was still holding it."
                % where.split()[-1].rstrip("("))

    # ---- and the reversal that stopped saying it had happened --------
    #
    # `claims_engine.reverse_claim` is the LOCAL act, and it refuses on
    # purpose to touch the status of a claim a funder is holding. The real
    # reversal called it anyway, four lines after the funder had agreed, so
    # CLM261100028 stayed `approved` and read "Accepted in full" on every
    # screen after Alliance gave it back - and the trail carried "the funder
    # has not been told" directly above Alliance's own "Successful reversal".
    start = capture.find("def reverse(")
    body = (capture[start:capture.find("def _refuse_if_settled", start)]
            if start >= 0 else "")
    if body and "claims_engine.reverse_claim(" in body:
        said.append(
            "The real reversal hands the claim to `claims_engine.reverse_claim`, "
            "which is the local act and will not mark a claim the funder is "
            "holding. The funder has already agreed by that line, so the claim "
            "keeps reading approved and the trail says they were never told.")
    if body and 'claim.status = "reversed"' not in body:
        said.append(
            "A reversal the funder agreed to does not write `reversed` onto "
            "the claim, so every screen goes on quoting the funder's old "
            "answer for a claim they have given back.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  a void cancels the claim here and never speaks for a funder")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, checked in a fresh process.

    `claims_engine` is imported at the top of `faults`, so rewriting it in
    this one proves nothing - see `a-plant-needs-a-fresh-process`.
    """
    ok = True

    def planted(path: str, old: str, new: str, word: str, what: str) -> bool:
        body = read(path)
        if old not in body:
            print("%-44s COULD NOT PLANT" % what)
            return False
        io.open(path, "w", encoding="utf-8", newline="").write(
            body.replace(old, new, 1))
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=ROOT)
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-44s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The fault exactly as it shipped: the funder's word written over.
    ok = planted(
        ENGINE,
        "    theirs = is_at_the_funder(claim)",
        "    theirs = False",
        "writes over the funder's own word",
        "a void speaks for the funder") and ok

    # The withdrawal unrecorded, which is how it went unnoticed for a day.
    ok = planted(
        ENGINE,
        '    claim_trail.record(\n        db, claim.id, "sale_withdrawn"',
        '    (lambda *a, **k: None)(\n        db, claim.id, "sale_withdrawn"',
        "leaves no event",
        "the withdrawal left no trail") and ok

    # The ordinary case dropped, which leaves a cancelled claim standing.
    ok = planted(
        ENGINE,
        '    claim.status = "reversed"\n',
        "",
        "no longer cancelled",
        "a claim nobody was sent left standing") and ok

    # The reversal working the beneficiary out again, which is the fault
    # that kept Alliance holding CLM261100025.
    ok = planted(
        CAPTURE,
        '    body["patient_details"] = _the_beneficiary_as_filed(db, claim,\n',
        '    body["patient_details"] = (lambda db, claim, fresh: fresh)(db, claim,\n',
        "built from a fresh member lookup",
        "the reversal looked the member up again") and ok

    # And the fill itself gutted, which is the same fault one layer in.
    ok = planted(
        CAPTURE,
        "    return {**fresh, **{k: v for k, v in theirs.items()",
        "    return {**fresh, **{k: v for k, v in {}.items()",
        "does not take the beneficiary from the claim",
        "the filed beneficiary dropped") and ok

    # Their Y ignored, which undoes a dispensing the funder kept the claim for.
    ok = planted(
        CAPTURE,
        '    if answer.status != "REVERSED":',
        '    if False:',
        "whatever the funder answered",
        "their refusal to reverse ignored") and ok

    # The real reversal handing the claim back to the local act, which left
    # CLM261100028 reading "Accepted in full" after Alliance released it.
    ok = planted(
        CAPTURE,
        '    claim.status = "reversed"\n'
        '    claim.response_message = ((claim.response_message or "")',
        '    claims_engine.reverse_claim(db, claim)\n'
        '    _ = ((claim.response_message or "")',
        "keeps reading approved",
        "the reversal spoke through the void path") and ok

    # The money test that Alliance disproved: a rejected claim they were
    # sent, refused here before they could answer.
    ok = planted(
        ENGINE,
        "    return bool(float(claim.amount_approved or 0.0) > 0\n"
        "                or is_at_the_funder(claim))",
        "    return bool(float(claim.amount_approved or 0.0) > 0)",
        "decides a question NH263 have never answered",
        "a rejected claim refused on our own rule") and ok

    # And the lock that a void used to put on the reversal.
    ok = planted(
        CAPTURE,
        "    if claim.reversed_at:\n        return {\"may\": False,",
        "    if claim.reversed_at or (claim.status or \"\") == \"reversed\":\n"
        "        return {\"may\": False,",
        "rather than on `reversed_at`",
        "the button read off the status word") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
