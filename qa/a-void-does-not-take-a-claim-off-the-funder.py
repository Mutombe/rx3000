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

Run:  python qa/a-void-does-not-take-a-claim-off-the-funder.py [--plant]
"""
from __future__ import annotations

import io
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
