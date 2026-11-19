"""The member who approves on a handset, and why it is not an OTP.

ASKED FOR AS AN OTP:

    "i need you to check for the patients whose medical aid does not do
    fingerprint for them but OTP ... we need capabity to do the OTP in the
    PAY & DISPENSE MODAL"

THERE IS NO OTP. The whole of `NH263_Nexus_Consolidated_API_Specification_v1.4`
contains no OTP, no SMS, no one-time, no passcode and no challenge - searched
twice, 24 October and 19 November 2026. What exists is a second biometric
CHANNEL: their §4.5 `type: MOB`, `biometricStandard: WEBAUTHN/FIDO2` - a
passkey on the member's own handset, approved with that phone's own biometric -
and their §3.3 `mobileEnrolmentStatus`, Y/N/A, beside the finger's own flag.

AND A CODE OF OUR OWN WOULD BE WORTHLESS. A claim proves identity by carrying
`biometricPayload`, which NH263 match against their own vault. A code this
product generated and checked could not travel in that payload, so the claim
would still go out unsigned and be refused exactly as it is now. It would be a
login wearing a funder requirement's clothes. That is the rule this file exists
to hold: `phone` mode must never put a bypass token on a claim and call it a
verification.

WHAT IS GUARDED

  1. a member with a handset and no usable finger is `phone`
  2. ... whether the finger is NOT_ENROLLED or NO_READABLE_PRINTS
  3. a member whose FINGER is enrolled is still `sign` - the reader is on the
     counter and is one press
  4. a child is still `link`, ahead of everything
  5. a not-enrolled member is `enrol` EVEN WHERE THE BYPASS IS ALLOWED
  6. a `phone` claim carries NO WRKFW token

Point 5 is the one that cost something. `override_enabled` was turned on for
the 74 funds that record `accepts_override`, and on its own that diverted every
not-enrolled member from "enrol them" to "send it without a print" - worse in
every direction. A bypassed claim carries WRKFW, which their §6.3 calls
retrospective billing and which First Mutual Health refused outright with code
143; an enrolled member signs this claim and every later one.

Run: python -E qa/a-handset-is-not-a-code.py [--plant]
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULE = ROOT / "backend/app/services/biometric_mode.py"
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-handset.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models                                      # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import biometric_mode, nexus_claim         # noqa: E402

Base.metadata.create_all(engine)

wrong: list[str] = []


class Fund:
    """A funder row, as `decide` reads one."""

    def __init__(self, *, accepts=True, enabled=False, hours=0):
        self.name = "Alliance Health Options (USD)"
        self.funder_id = "NX_ALHU"
        self.switch_fund_code = "ALHUZW"
        self.accepts_override = accepts
        self.override_enabled = enabled
        self.linking_hours = hours
        self.biometric_required = False


class Member:
    """A patient, as `decide` reads one."""

    def __init__(self, *, born=None, remembered=""):
        self.date_of_birth = born
        self.biometric_enrolment = remembered
        self.first_name = "Takudzwa"
        self.last_name = "Mhere"


def ask(db, *, finger, mobile, fund=None, born=None):
    import datetime
    return biometric_mode.decide(
        db, funder=fund or Fund(),
        patient=Member(born=born or datetime.date(1985, 4, 2)),
        member_number="2015582351", dependent_code="00",
        enrolment={"state": finger, "mobile": mobile},
        date_of_birth=born or datetime.date(1985, 4, 2))


def check():
    import datetime
    db = SessionLocal()
    try:
        # ---- 1 & 2. the handset answers where the finger cannot ----------
        for finger in ("NOT_ENROLLED", "NO_READABLE_PRINTS"):
            got = ask(db, finger=finger, mobile="ENROLLED")
            if got["mode"] != "phone":
                wrong.append(
                    f"a member whose funder holds their HANDSET and reports "
                    f"the finger as {finger} came back mode "
                    f"{got['mode']!r}: {got['why'][:90]!r}. Their §4.5 MOB "
                    f"channel is a route that actually signs the claim; both "
                    f"of the branches this fell into end in a claim with no "
                    f"biometric on it, which is what funders refuse.")
            elif "phone" not in got["why"].lower():
                wrong.append(f"mode `phone` says {got['why'][:90]!r}, which "
                             f"does not tell the dispenser to use the "
                             f"member's phone.")

        # ---- 3. an enrolled finger is still the fast path -----------------
        got = ask(db, finger="ENROLLED", mobile="ENROLLED")
        if got["mode"] != "sign":
            wrong.append(
                f"a member with BOTH enrolled came back {got['mode']!r}. The "
                f"reader is on the counter and is one press; reaching for the "
                f"patient's phone instead is slower for everybody, and their "
                f"§4 order of operations is VERIFY per claim event.")

        # ---- 4. the child rule still comes first -------------------------
        got = ask(db, finger="NOT_ENROLLED", mobile="ENROLLED",
                  born=datetime.date.today() - datetime.timedelta(days=900))
        if got["mode"] != "link":
            wrong.append(
                f"a two-year-old came back {got['mode']!r}. Their §6.3 puts "
                f"the child exception ahead of everything, and §4.1 will not "
                f"enrol anybody under six - a handset enrolled against a "
                f"toddler is their parent's.")

        # ---- 5. ENROLLING BEATS BYPASSING, even where the bypass is on ----
        allowed = Fund(accepts=True, enabled=True)
        got = ask(db, finger="NOT_ENROLLED", mobile="NOT_ENROLLED",
                  fund=allowed)
        if got["mode"] != "enrol":
            wrong.append(
                f"a not-enrolled member on a fund that ALLOWS the bypass came "
                f"back {got['mode']!r}. The bypass is a route for somebody "
                f"who cannot enrol, never a shortcut past somebody who simply "
                f"has not: WRKFW is retrospective billing by their own §6.3, "
                f"First Mutual Health refused it with code 143, and an "
                f"enrolled print signs this claim and every later one.")
        # And a member who genuinely cannot enrol still gets the bypass.
        got = ask(db, finger="NO_READABLE_PRINTS", mobile="NOT_ENROLLED",
                  fund=allowed)
        if got["mode"] == "enrol":
            wrong.append(
                "a member with no readable fingerprints was sent to be "
                "enrolled. There is nothing to enrol - their §3.3 `A` is "
                "\"Amputee (no readable prints)\" - so this is the one case "
                "the bypass exists for.")

        # ---- 6. AND A HANDSET CLAIM CARRIES NO BYPASS TOKEN --------------
        #
        # The rule this whole file is for. We cannot produce a WEBAUTHN
        # assertion - that needs the member's handset and a challenge endpoint
        # v1.4 does not document - so a `phone` claim goes with no biometric
        # object. Sending WRKFW instead would tell the funder this was
        # retrospective billing, which is a different and untrue thing.
        got = ask(db, finger="NOT_ENROLLED", mobile="ENROLLED")
        built = nexus_claim._biometric({"bypass_reason": got["bypass_reason"],
                                        "biometric": {}})
        if built is not None:
            wrong.append(
                f"a claim in `phone` mode carried {built!r}. We cannot sign "
                f"on the member's behalf, so it must carry nothing: putting "
                f"WRKFW on it claims retrospective billing, which is untrue "
                f"and is the token their §6.3 says must not be a default.")
        if got["bypass_reason"]:
            wrong.append(
                f"`phone` mode set bypass_reason to "
                f"{got['bypass_reason']!r}, which puts a bypass token on the "
                f"claim.")
    finally:
        db.close()


def plant() -> int:
    """Let the handset be used when the finger would have done."""
    was = RULE.read_text(encoding="utf-8", newline="")
    good = 'if phone == "ENROLLED" and state in ("NOT_ENROLLED", "NO_READABLE_PRINTS"):'
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good)
        return 1
    broken = was.replace(good, 'if phone == "ENROLLED":')
    try:
        RULE.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-handset-plant.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - the handset took over from a finger "
                  "that was enrolled, and this guard passed:")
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
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with the handset path\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   a handset signs where a finger cannot, a finger is still the "
          "fast path, and nothing forges a bypass")
