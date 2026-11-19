"""The "going without a print" control appears where it works, and nowhere else.

    "make sure the overide option is there for patients that need it and that
    have medical aids where overides work [IN THE UI in the modal]"

TWO FAULTS, AND THEY ARE OPPOSITES.

**It was not in the modal.** `blockedBecause` has refused to finish a
fingerprint dispensing since the gate was written, with the words "Take the
print, or say it is going without one" - and the only way to say so was to open
the READER and press skip inside it. Two presses and a sensor overlay, to say
the sensor is not going to be used. `noPrint` existed, and `setNoPrint(true)`
was reachable from exactly one place: inside `FingerprintCheck`.

**And it was offered where it does not work.** That skip appeared on every
scheme that asks for a print - including the two that refuse an override
outright - titled "the claim goes on the funder's own documented bypass, which
they may check". For FMH Gold (USD) and First Mutual Health (ZWG) that is not a
check. It is code 143, "Biometric overrides not allowed, please resubmit
without selecting an override", observed on 25 October 2026 on a claim whose
medicine, member, money and provider they had all accepted - and by the time it
arrives the medicine has gone and the money is the pharmacy's to chase.

So the control is drawn from ONE fact the server works out, `can_bypass`: the
funder's own `accepts_override` AND this pharmacy's `override_enabled` for that
fund. Where it is false the row says what will happen instead, because the
honest answer at that counter is the print or a private sale, and a dispenser
told before dispensing can have that conversation.

Run: python -E qa/an-override-is-offered-only-where-it-works.py [--plant]
"""
import datetime
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULE = ROOT / "backend/app/services/biometric_mode.py"
DIALOG = ROOT / "frontend/src/pages/Dispense.tsx"
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-override-ui.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import biometric_mode                      # noqa: E402

Base.metadata.create_all(engine)

#: A line comment is where this rule's reasoning is written, so it is not where
#: the code being checked would be.
COMMENTS = re.compile(r"(^|[^:])//.*$", re.M)

wrong: list[str] = []


class Fund:
    def __init__(self, accepts, enabled):
        self.name = "Testwell Health"
        self.funder_id = "NX_TW"
        self.linking_hours = 0
        self.biometric_required = False
        self.accepts_override = accepts
        self.override_enabled = enabled


def check():
    db = SessionLocal()
    try:
        # ---- 1. THE SERVER WORKS IT OUT, AND IT IS AN *AND* --------------
        #
        # Two separate facts that have been confused before:
        # `accepts_override` is the funder's, off NH263's register;
        # `override_enabled` is this pharmacy's permission for that fund.
        # Nothing-refused is not the same fact as something-allowed.
        wanted = {(True, True): True, (True, False): False,
                  (False, True): False, (False, False): False}
        for (accepts, enabled), expect in wanted.items():
            got = biometric_mode.decide(
                db, funder=Fund(accepts, enabled), member_number="2015582351",
                dependent_code="00",
                enrolment={"state": "ENROLLED", "mobile": "NOT_ENROLLED"},
                date_of_birth=datetime.date(1985, 4, 2))
            if "can_bypass" not in got:
                wrong.append(
                    "`decide` does not report `can_bypass`, so the dialog has "
                    "to guess whether a claim without a print would be taken "
                    "- and it guessed yes for every scheme, including the two "
                    "that refuse one.")
                break
            if bool(got["can_bypass"]) is not expect:
                wrong.append(
                    f"accepts_override={accepts}, override_enabled={enabled} "
                    f"reported can_bypass={got['can_bypass']}, wanted "
                    f"{expect}. It is the AND of the funder's own answer and "
                    f"this pharmacy's permission; either alone offers a "
                    f"dispenser a bypass that comes back code 143.")

        # A mode that asks for no print has nothing to carry on without, but
        # the field still has to be present rather than absent.
        got = biometric_mode.decide(
            db, funder=Fund(True, True), member_number="1", dependent_code="00",
            enrolment={"state": "NOT_ENROLLED", "mobile": "ENROLLED"},
            date_of_birth=datetime.date(1985, 4, 2))
        if "can_bypass" not in got:
            wrong.append("`can_bypass` is missing from mode "
                         f"{got.get('mode')!r}; every mode returns the same "
                         f"shape or the dialog reads undefined and draws "
                         f"nothing.")

        # ---- 2. THE CONTROL IS IN THE DIALOG ----------------------------
        source = DIALOG.read_text(encoding="utf-8", errors="replace")
        bare = COMMENTS.sub(r"\1", source)
        if "Going without a print" not in bare:
            wrong.append(
                "the finish dialog has no \"Going without a print\" control. "
                "`blockedBecause` tells the dispenser to take the print \"or "
                "say it is going without one\", and without this the only way "
                "to say so is to open the reader and press skip inside it.")

        # ---- 3. AND IT IS GATED ON can_bypass ---------------------------
        #
        # Bounded rather than matched loosely: a regex that wanders finds the
        # word `can_bypass` somewhere else on the screen and passes while the
        # button is drawn unconditionally.
        at = bare.find("Going without a print")
        opens = bare.rfind("{!print", 0, at)
        branch = bare[opens:at] if opens >= 0 else ""
        if "can_bypass" not in branch:
            wrong.append(
                "the \"Going without a print\" control is not gated on "
                "`signing.can_bypass`, so it is offered on the two funds that "
                "refuse an override. They answer code 143 and the medicine "
                "has already gone.")

        # ---- 4. THE READER STOPS PROMISING IT TOO -----------------------
        #
        # `FingerprintCheck` draws "Carry on without a print" only when it is
        # handed an `onSkip`, so withholding that prop is how the reader stops
        # offering a bypass the funder will refuse.
        skip = re.search(r"onSkip=\{([^\n]*)", bare)
        if not skip:
            wrong.append("the reader is no longer handed an `onSkip`, so a "
                         "dispenser on a fund that accepts an override cannot "
                         "carry on from inside the reader either.")
        elif "can_bypass" not in skip.group(1):
            wrong.append(
                "the reader's `onSkip` is handed over unconditionally, so it "
                "still draws \"Carry on without a print\" on the two funds "
                "that refuse one - under a title saying they \"may check\" "
                "it, which is the sentence that cost a refused claim.")

        # ---- 5. AND THE FUNDS THAT REFUSE GET A SENTENCE ----------------
        if "refuse a claim with no" not in bare:
            wrong.append(
                "a fund that will not take a claim without a print says "
                "nothing about it. There is no control to offer there, which "
                "makes the sentence the whole of what the counter gets: the "
                "print, or a private sale the patient claims back. Said "
                "before dispensing, it is a conversation; said after, it is a "
                "debt.")
    finally:
        db.close()


def plant() -> int:
    """Read our own switch directly, past the funder's own answer.

    THE FIRST VERSION OF THIS PLANT DID NOT BITE, and that was the useful
    result. It deleted a second copy of the AND that `can_bypass` was doing
    for itself - and deleting it changed no answer, because
    `the_bypass_is_enabled_here` was already doing it. The duplicate was dead
    code, and a rule written in two places is a rule waiting to disagree with
    itself, so it went.

    So this plant does the thing that genuinely loses the funder's answer:
    reads `override_enabled` off the row instead of asking the one function
    that reads both columns.
    """
    was = RULE.read_text(encoding="utf-8", newline="")
    good = '"can_bypass": the_bypass_is_enabled_here(funder)}'
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good)
        return 1
    broken = was.replace(
        good, '"can_bypass": bool(getattr(funder, "override_enabled", False))}')
    try:
        RULE.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-override-plant.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - can_bypass stopped reading the funder's "
                  "own answer and this guard passed:")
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
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with the override "
              f"control\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   the override is offered in the dialog on the funds that take "
          "one, and the other two say so instead")
