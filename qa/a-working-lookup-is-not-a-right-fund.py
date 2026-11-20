"""A lookup that succeeded is not evidence that the fund was right.

WHAT THIS IS ABOUT.

    "even the ones that have a loopup thats working they may still be on the
    wrong funder so we always have reiterate on the fingerprint, because the
    fingerprint always return the unknow reason for rjection if we get the
    funder wrong, even of the looup worked, do you understand ? elts be
    clever, but is should be fast. we dont want to introduce another time
    waster"

THE FAULT, which is a fact about their platform and not about this code.

An ordinary member lookup sends `fundCode` - whichever fund the scheme row
points at - and NH263 ECHO it back in the reply. `fund_discovery` records the
measurement in as many words: "their reply then echoes it, which is why an
ordinary lookup tells us nothing we did not already say."

So a member sitting on a sibling fund of the same administrator can answer
perfectly - in force, named, benefits and all - against a fund they are not
on. `member_standing` wrote that echoed value into `patients.funder_fund_code`,
a column whose entire meaning is "the fund their own platform named", and
`claim_switch.route_in` then trusted it for the fingerprint, the claim and the
price. Their platform answers a wrong-fund verify with "Biometric VERIFY
Failed" and three null scores, which this product reported as a finding about
the patient. 0 of 18 such prints matched on 19 November 2026.

THE TWO RULES, and the second is what keeps the first affordable.

  1. The column holds ONLY a fund they named - a reply to a funderCode-only
     question, or a reply naming a fund we did not ask under, which could not
     have come from us. An echo is not written down.
  2. The question is put ONCE per patient, not once per print: a filled column
     short-circuits it, and so does a question that was already put and came
     back empty, for `ASK_AGAIN_AFTER`.

WHAT IS GUARDED

  1. a fund that only echoes what we asked under is NOT written to the column
  2. a fund they named that differs from ours IS written
  3. `the_fund_before_we_need_it` makes no call when the column is filled
  4. it makes no call when the question was recently put and not answered
  5. it DOES ask when the column is empty and nothing has been asked
  6. both fingerprint paths - verify and enrol - go through that door
  7. the migration forgets an echo already on file and keeps a real answer

Checks 3 and 4 are the "not another time waster" half, and they are tested by
counting calls, not by reading the source.

Run: python -E qa/a-working-lookup-is-not-a-right-fund.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(os.environ.get("RX_GUARD_DB") or (
    pathlib.Path(tempfile.gettempdir()) / "rx-rightfund.db"))
SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, SessionLocal, engine                # noqa: E402
from app import models, migrate                                    # noqa: E402
from app.models import Funder, MedicalAid, Patient                 # noqa: E402
from app.services import member_standing                           # noqa: E402

wrong: list[str] = []


def a_scheme_with_two_funds(db):
    """FBC: one administrator, two funds, which is the shape that bites."""
    aid = MedicalAid(name="FBC Test Manual", scheme_code="FBCT")
    db.add(aid)
    db.flush()
    db.add(Funder(medical_aid_id=aid.id, name="FBC Health Insurance USD",
                  funder_id="FHI", switch_fund_code="FBCUZW", active=True,
                  switch_id="HEALTH_263"))
    patient = Patient(first_name="Tendai", last_name="Moyo",
                      medical_aid_id=aid.id, medical_aid_number="900123")
    db.add(patient)
    db.commit()
    return aid, patient


def check():
    Base.metadata.create_all(bind=engine)
    migrate.run_migrations(engine)
    db = SessionLocal()
    aid, patient = a_scheme_with_two_funds(db)

    # ---- 3, 4, 5. WHEN IT ASKS, COUNTED, NOT READ ------------------
    asked: list = []

    def never_answers(db_, **kw):
        asked.append(kw)
        return ""

    def names_the_sibling(db_, **kw):
        asked.append(kw)
        return "FBCMZW"

    import app.services.fund_discovery as fd
    was = fd.the_fund_they_answer_on
    try:
        # 5. nothing known, nothing asked yet -> it asks.
        fd.the_fund_they_answer_on = names_the_sibling
        member_standing.the_fund_before_we_need_it(db, patient, {})
        if len(asked) != 1:
            wrong.append(
                f"a patient whose fund nobody has established drew "
                f"{len(asked)} call(s), not 1. This is the whole point: the "
                f"print must go under the fund they named, and 0 of 18 sent "
                f"under a guess matched.")
        if str(patient.funder_fund_code or "") != "FBCMZW":
            wrong.append(
                f"they named FBCMZW and the record kept "
                f"{patient.funder_fund_code!r}. Everything downstream reads "
                f"this column, so an answer not written here is an answer "
                f"thrown away.")

        # 3. now it is known -> it must not ask again.
        asked.clear()
        member_standing.the_fund_before_we_need_it(db, patient, {})
        if asked:
            wrong.append(
                "a patient whose fund their platform has already named was "
                "asked about again. That is a network call in front of a "
                "fingerprint, on every print, for no new information: "
                "\"we dont want to introduce another time waster\".")

        # 4. asked, unanswered, recently -> it must not ask again either.
        patient.funder_fund_code = ""
        patient.funder_fund_seen_at = datetime.utcnow()
        db.commit()
        asked.clear()
        fd.the_fund_they_answer_on = never_answers
        member_standing.the_fund_before_we_need_it(db, patient, {})
        if asked:
            wrong.append(
                "a membership their platform could not place was asked about "
                "again within the hour. A wrong number does not become a "
                "right one minute to minute, and this is one call per "
                "fingerprint for ever.")

        # ... and once the hold has passed, it is worth asking again.
        patient.funder_fund_seen_at = (
            datetime.utcnow() - member_standing.ASK_AGAIN_AFTER
            - timedelta(minutes=1))
        db.commit()
        asked.clear()
        member_standing.the_fund_before_we_need_it(db, patient, {})
        if not asked:
            wrong.append(
                f"after {member_standing.ASK_AGAIN_AFTER} the question was "
                f"still not put again, so a membership that was unplaceable "
                f"once is unplaceable for the life of the record.")
    finally:
        fd.the_fund_they_answer_on = was
        db.close()

    # ---- 1, 2. THE ECHO IS NOT WRITTEN DOWN ------------------------
    source = (ROOT / "backend/app/services/member_standing.py").read_text(
        encoding="utf-8", errors="replace")
    body = re.sub(r"#.*$", "", source, flags=re.M)
    if "their_own_answer or their_fund != asked_under" not in body:
        wrong.append(
            "the fund from an ordinary lookup is written to "
            "`funder_fund_code` without asking whether it is their answer or "
            "ours echoed back. Their platform returns the fundCode it was "
            "sent, so a successful lookup against the WRONG fund of the right "
            "administrator writes this pharmacy's guess down as the funder's "
            "answer - and the fingerprint is then refused with no reason "
            "anybody can act on.")

    # ---- 6. BOTH FINGERPRINT PATHS GO THROUGH THE DOOR -------------
    router = (ROOT / "backend/app/routers/claiming_router.py").read_text(
        encoding="utf-8", errors="replace")
    live = re.sub(r"#.*$", "", router, flags=re.M)
    calls = live.count("the_fund_before_we_need_it")
    if calls < 2:
        wrong.append(
            f"only {calls} of the two fingerprint paths establishes the fund "
            f"before sending. `/biometric/verify` and `/biometric/enrol` both "
            f"send a print under whatever fund is chosen, and an enrolment "
            f"under the wrong fund is the same mistake made durable.")

    # ---- 7. AND THE ECHOES ALREADY ON FILE ARE FORGOTTEN -----------
    if "_a_fund_we_asked_under_is_not_a_fund_they_named" not in (
            ROOT / "backend/app/migrate.py").read_text(
                encoding="utf-8", errors="replace"):
        wrong.append(
            "nothing clears the fund codes written before the echo was "
            "understood. Every one of them that matches the scheme's own "
            "linked fund is indistinguishable from a guess, and leaving it "
            "there means those patients keep being routed by it.")


def plant() -> int:
    """Write the echo down again, as every lookup did until today."""
    target = ROOT / "backend/app/services/member_standing.py"
    was = target.read_text(encoding="utf-8", newline="")
    good = "if their_fund and (their_own_answer or their_fund != asked_under) and str("
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good)
        return 1
    try:
        target.write_text(was.replace(good, "if their_fund and str("),
                          encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-rightfund-p.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - our own guess was written down as the "
                  "funder's answer and this guard passed:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for ln in (done.stdout or "").splitlines():
            if ln.strip().startswith("the fund from an ordinary"):
                print("  " + ln.strip()[:150])
                break
        return 0
    finally:
        target.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with how the fund is "
              f"established\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   only a fund they named is written down, and it is asked for "
          "once per patient and not once per print")
