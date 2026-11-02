"""A supporting document is addressed with the funder's number, not ours.

NH263 LOCATE A CLAIM BY ITS TRANSACTION NUMBER. Their upload address already
carries the claim number - /api/claim/{claimNumber}/documents - and their
platform still answers "No claim found for transactionNumber=...", so the
number in the body is what actually finds the claim.

Two numbers answer to that name and only one of them is theirs:

  capture_json["transaction_number"]   their own echo of the claim they
                                       accepted, and what the capture result
                                       screen prints as TRANSACTION
  capture_transaction_id               the gateway row for the last call made
                                       about this claim, which is ours

They agree until something else is asked about the claim, and then they do
not. Measured on 2 November 2026: a prescription linked by hand to
CLM261100002 - accepted by NH263 minutes earlier under
TXN-20261102-C8133A85C4 - went up quoting TXN-20261102-97DEEE9CAC and was
refused with "No claim found". The screen said one number and the upload sent
another, and the queue retried the wrong one every five minutes until the hour
shut.

Two places have to agree about this, which is why it is a guard and not a
comment:

  1  the hand-linked path, which reads the claim when the paper is filed
  2  the queue, which reads it again on every attempt - so a row queued before
     the claim was answered, or queued wrongly, corrects itself rather than
     failing the same way until the window closes

RUN IT AS:  python -E qa/a-document-quotes-the-funders-own-transaction.py
from inside `backend/`.
"""
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

os.environ["DATABASE_URL"] = (
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "document-txn.sqlite"))

from app.services import claim_documents, script_documents   # noqa: E402

faults: list[str] = []


def check(ok: bool, said: str) -> None:
    print(("  ok   " if ok else "  FAULT ") + said)
    if not ok:
        faults.append(said)


#: What NH263 accepted CLM261100002 under, and what this pharmacy's own
#: gateway row for a later call about it was called.
THEIRS = "TXN-20261102-C8133A85C4"
OURS = "TXN-20261102-97DEEE9CAC"


class Claim:
    """Only the two columns either helper reads."""

    def __init__(self, capture: str, ours: str):
        self.capture_json = capture
        self.capture_transaction_id = ours
        self.id = 1


class Row:
    def __init__(self, claim_id, transaction_id):
        self.claim_id = claim_id
        self.transaction_id = transaction_id
        self.claim_number = "CLM261100002"
        self.id = 7


class Db:
    """A session that answers `get` and nothing else, which is all it is asked."""

    def __init__(self, claim):
        self.claim = claim

    def get(self, _model, _id):
        return self.claim


answered = json.dumps({"claim_number": "CLM261100002",
                       "transaction_number": THEIRS})

print("1. the paper filed by hand quotes their number")
check(script_documents._their_transaction(Claim(answered, OURS)) == THEIRS,
      f"a claim they answered is addressed with {THEIRS}, not ours")

print("2. and ours is still used where they gave no number")
check(script_documents._their_transaction(Claim("", OURS)) == OURS,
      "a claim their switch never answered keeps the gateway's reference")
check(script_documents._their_transaction(Claim("not json at all", OURS)) == OURS,
      "and so does one whose capture result cannot be read")
check(script_documents._their_transaction(
          Claim(json.dumps({"claim_number": "CLM261100002"}), OURS)) == OURS,
      "and so does one whose capture result carries no transaction number")

print("3. the queue reads it again, so a wrong row corrects itself")
check(claim_documents._the_funders_transaction(
          Db(Claim(answered, OURS)), Row(1, OURS)) == THEIRS,
      "a row queued under our number is re-pointed at theirs")
check(claim_documents._the_funders_transaction(
          Db(Claim("", OURS)), Row(1, OURS)) == "",
      "and a claim with no capture result is left alone")
check(claim_documents._the_funders_transaction(
          Db(Claim(answered, OURS)), Row(None, OURS)) == "",
      "and a document belonging to no claim row is left alone")

print("4. neither helper reaches for a number nobody has")
check(script_documents._their_transaction(Claim("", "")) == "",
      "no capture result and no gateway row is blank, not invented")

print("5. the automatic upload behind a claim already used theirs")
# `result.reference` is their echoed transactionResponse.number; the fallback
# is the gateway's. This pins the order, because the two paths drifting apart
# is what put a wrong number on the wire in the first place.
switch = Path("app/services/claim_switch.py").read_text(encoding="utf-8")
check("transaction_number=(result.reference or transaction)" in switch,
      "claim_switch sends their reference first and ours only as a fallback")

hand = Path("app/services/script_documents.py").read_text(encoding="utf-8")
check("transaction_number=_their_transaction(claim)" in hand,
      "and the hand-linked path goes through the same reasoning")
check("transaction_number=(claim.capture_transaction_id" not in hand,
      "and no longer reads the gateway's reference directly")

print("6. a refusal that cannot change stops instead of retrying")
# 2 November 2026: BonVie answered an upload against a claim they had just
# accepted with "BonVie is not configured to accept Digital Document
# transactions". Retrying that until the hour shuts tells nobody anything.


class _Row:
    state = "waiting"
    last_error = ""


class _Db:
    def commit(self):
        pass


theirs = ("Transaction received in test environment; BonVie is not configured "
          "to accept Digital Document transactions; Number associated with the "
          "request in transaction handling, 07EA0B02-101F-325C-002F-DD7BC5BDDB45")

row = _Row()
claim_documents._note(_Db(), row, theirs)
check(row.state == "unsendable",
      "a funder that takes no documents at all is not asked twice")
check(theirs in row.last_error,
      "and their own words, with the reference NH263 will ask for, are kept whole")
check(row.last_error.endswith("against the claim."),
      f"and what it means for this counter survives the 500-character column "
      f"({len(row.last_error)} used)")

waiting = _Row()
claim_documents._note(_Db(), waiting, "Nexus did not answer within 60 seconds.")
check(waiting.state == "waiting",
      "while a timeout is still worth another go")


print()
if faults:
    print(f"{len(faults)} fault(s):")
    for fault in faults:
        print(f"  - {fault}")
    raise SystemExit(1)
print("A document is addressed with the number the funder filed the claim under.")
