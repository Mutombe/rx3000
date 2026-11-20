"""A document whose hour ran out can be offered again, and it is never a claim.

ASKED FOR, AND ASKED FOR BECAUSE IT HAD BEEN WATCHED WORKING:

    "did you put a retry button for old claims so that we can go to old claims
    and submit properly, i have seen people using NH263 TO SUBMIT OLD CLAIMS,
    I THINK ITS POSSIBLE, SOME WERE 2DAYS OLD"

There was no such button. `claim_documents.work` only ever looks at rows that
are `waiting`; the hour moves a row to `missed`; so a document that ran out of
time had nowhere left to go - while the file itself is still held here in full.
43 of them are, across 38 claims, every one refused 403 for a scope the sign-in
was never asking for.

THE RULE THIS FILE HOLDS

A retry sends the DOCUMENT and never the CLAIM. That is what makes it safe to
put in front of a dispenser: at worst the switch says there is no such claim to
attach it to. Nothing is billed twice. A retry that re-raised the claim would
be a second claim for one dispensing, on a funder that may have paid the first
- and `a-dispensing-is-single-use` is already in this product's history, where
BonVie refused a line it had seen and a reversal they confirmed did not clear
it.

AND IT MUST NOT LAUNDER THE DEADLINE. The due time stands as the record of what
happened. A retry that moved it, or that put the row back to `waiting`, would
make a row that missed its window indistinguishable from one still inside it -
which is the whole fact somebody is looking at when they decide whether to
re-raise the claim.

WHAT IS GUARDED

  1. a `missed` row is attempted again when asked
  2. ... and the due time is not moved, and the row is not made to look waiting
  3. a failed retry leaves it `missed`, not `waiting`
  4. an already-uploaded row is not sent twice
  5. the retry path never raises a claim
  6. the scheduler still ignores `missed` rows on its own

Run: python -E qa/a-document-can-be-offered-again.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULE = ROOT / "backend/app/services/claim_documents.py"
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-again.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models                                      # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import claim_documents                     # noqa: E402

Base.metadata.create_all(engine)

wrong: list[str] = []

#: What `deliver` did when it was last called, so the checks below can see
#: whether it was called at all without a switch to call.
seen: list[int] = []


def row_that_missed(db, *, state="missed"):
    """One document, out of time, with its file still held."""
    row = models.SwitchDocument(
        switch_id="NH263", claim_number="CLM261100090",
        transaction_id="TX1", funder_code="ALHUZW",
        provider_number="270822", member_number="2015582351",
        dependant_suffix="00", document_type="PRESCRIPTION",
        file_name="script.jpeg", mime_type="image/jpeg", byte_count=9,
        content=b"not a real", state=state, attempts=15,
        due_at=datetime.utcnow() - timedelta(hours=3),
        last_error="Nexus accepted the sign-in but not the permission.",
        created_at=datetime.utcnow() - timedelta(hours=4))
    db.add(row)
    db.commit()
    return row


def check():
    db = SessionLocal()
    try:
        # ---- 1 & 2. it is attempted, and the deadline is left alone ------
        row = row_that_missed(db)
        was_due = row.due_at
        seen.clear()
        real = claim_documents.deliver

        def watched(db_, r, **kw):
            seen.append(r.id)
            return False
        claim_documents.deliver = watched
        try:
            out = claim_documents.try_again(db, row.id)
        finally:
            claim_documents.deliver = real

        if not seen:
            wrong.append(
                "a `missed` document was not attempted when somebody asked "
                "for it. `work` only ever looks at rows that are waiting, so "
                "if this does not call `deliver` itself there is no path at "
                "all for a document whose hour ran out - and the file is "
                "still sitting here.")
        db.refresh(row)
        if row.due_at != was_due:
            wrong.append(
                f"the due time moved from {was_due} to {row.due_at}. It is "
                f"the record of what happened, not a countdown to restart: "
                f"moving it makes a row that missed its window look like one "
                f"still inside it, which is the fact somebody reads when "
                f"deciding whether to re-raise the claim.")

        # ---- 3. a refusal leaves it missed ------------------------------
        if row.state != "missed":
            wrong.append(
                f"a retry the switch refused left the row {row.state!r}. "
                f"`waiting` would hand it back to the scheduler as though it "
                f"were inside a live window, and it would be dropped again "
                f"the next time `work` ran - a row bouncing between two "
                f"states and never sent.")
        if out.get("sent"):
            wrong.append("a refused retry reported that it was sent.")

        # ---- 4. and an uploaded row is not sent twice -------------------
        done = row_that_missed(db, state="uploaded")
        seen.clear()
        claim_documents.deliver = watched
        try:
            out = claim_documents.try_again(db, done.id)
        finally:
            claim_documents.deliver = real
        if seen:
            wrong.append(
                "a document the funder already has was sent again. Their "
                "section 7 keeps a copy for six months; sending a second is "
                "at best noise on a claim somebody may have to argue.")
        if not out.get("sent"):
            wrong.append("an already-uploaded document reported as not sent.")

        # ---- 5. THE RETRY NEVER RAISES A CLAIM --------------------------
        #
        # The rule the whole file is for. Bounded to the function, because a
        # loose search finds the word `claim` everywhere in this module.
        source = RULE.read_text(encoding="utf-8", errors="replace")
        at = source.find("def try_again(")
        end = source.find("\ndef ", at + 10)
        body = source[at:end if end > 0 else len(source)]
        # The prose above the code says what it must not do; strip comments
        # and the docstring so the search is over what actually runs.
        code = re.sub(r"#.*$", "", body, flags=re.M)
        code = re.sub(r'"""[\s\S]*?"""', "", code, count=1)
        for forbidden in ("claim_switch", "route(", "send_claim", "nexus_claim",
                          "submit"):
            if forbidden in code:
                wrong.append(
                    f"`try_again` reaches for {forbidden!r}. It sends the "
                    f"DOCUMENT and never the claim: a retry that re-raised "
                    f"the claim would be a second claim for one dispensing, "
                    f"on a funder that may have paid the first.")

        # ---- 6. and the scheduler still leaves missed rows alone --------
        waiting = source.find("def work(")
        w_end = source.find("\ndef ", waiting + 10)
        w_body = source[waiting:w_end if w_end > 0 else len(source)]
        if 'SwitchDocument.state == "waiting"' not in w_body:
            wrong.append(
                "`work` no longer restricts itself to waiting rows. A "
                "scheduler that picks up `missed` rows would retry 43 "
                "documents against reversed claims every few minutes, "
                "unasked - the retry is a person's decision because the "
                "claim's state cannot be checked.")
    finally:
        db.close()


def plant() -> int:
    """Let a refused retry fall back to `waiting`."""
    was = RULE.read_text(encoding="utf-8", newline="")
    good = '''        row.state = "missed"
        db.commit()
    return {"sent": sent, "state": row.state,'''
    nl = "\r\n" if "\r\n" in was else "\n"
    anchor = good.replace("\n", nl)
    if was.count(anchor) != 1:
        print("PLANT CANNOT BE SET - the lines it edits have moved:")
        print("  " + good.splitlines()[0].strip())
        return 1
    broken = was.replace(anchor, ('        row.state = "waiting"' + nl
                                  + "        db.commit()" + nl
                                  + '    return {"sent": sent, '
                                    '"state": row.state,'))
    try:
        RULE.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-again-plant.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - a refused retry went back to `waiting` "
                  "and this guard passed:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for line in (done.stdout or "").splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        RULE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with offering a document "
              f"again\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   a document whose hour ran out can be offered again, it is "
          "never a claim, and the deadline still says what happened")
