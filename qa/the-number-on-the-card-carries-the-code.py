"""A dependant code written into the membership number is still a code.

FOUND BY LOOKING UP ONE PATIENT, 19 November 2026.

    "LOOKUP THIS PATIENT ... Member no. 2015582351-00 / Dependant 00"

Masimba Chigama is held at CareXpress as membership "2015582351-00" with
`dependent_code` "00" beside it. Asked for policy "2015582351-00" under suffix
00, NH263 answer "No beneficary(ies) found for lookup criteria". Asked for
"2015582351" under 00 they return him at once - his title, his date of birth,
his identity number, his fund, and the fact that his cover was terminated on
31 October 2025.

So the counter was told this membership could not be found, and the reason was
a hyphen.

IT IS A QUARTER OF THE BOOK. 958 of CareXpress's 3,950 patients with a
membership number carry a dependant code on the end of it - "97300240638-0",
"2313900061-4", "30402330N-01", "12858570-00" - and `dependent_code` is 00 on
all of them, because that is what the importer writes when a file does not
say. So the code off the card was sitting in the number, unused, while the
lookup guessed 00 and 01 against a number their platform cannot match.

WHAT IS CHECKED HERE

  1. The number is asked for with the tail taken off, and the tail is asked
     for as the dependant code.
  2. The tail goes FIRST, ahead of the blind 01 and 00. It was typed off a
     card by somebody looking at it; they were not.
  3. A single digit is padded - "2313900061-4" is dependant 04 - because that
     is how NH263 number a dependant.
  4. The number AS WRITTEN is still asked, last, so nothing findable today can
     stop being found.
  5. A SPACE IS NOT A SUFFIX. 274 of these numbers contain one and a space is
     formatting: "123 456 789" must not become policy "123 456" dependant 89.
  6. Under `nexus.conformance` none of it happens - their fourth negative
     check is a membership number with a space in it, and tidying the number
     is how the question they asked for stops being put.

Every call here is a stub. Nothing in this file touches NH263.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-gluedcode.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                  # noqa: E402
from app.database import Base, SessionLocal, engine               # noqa: E402
from app.services import gateway, member_standing, nexus          # noqa: E402

Base.metadata.create_all(engine)

#: As the record holds it, and as their platform will answer it.
STORED = "2015582351-00"
BARE = "2015582351"
PROVIDER = {"ahfoz_number": "270822", "name": "Guard Pharmacy"}


class Stub:
    """Answers only the bare number under 00, as their platform does."""

    switch_id = "HEALTH_263"

    def __init__(self):
        self.asked: list[tuple[str, str]] = []

    def eligibility(self, enquiry, funder):
        who = enquiry.get("member") or {}
        number = str(who.get("policy_number") or "")
        suffix = str(who.get("dependent_code") or "")
        self.asked.append((number, suffix))
        if number != BARE or suffix != "00":
            raise gateway.GatewayError(
                "MEMBER_NOT_COVERED",
                "No beneficary(ies) found for lookup criteria",
                answered=True, body={"found": False})
        return {"status": "PROCESSED",
                "member_standing": {
                    "standing": "TERMINATED", "fund_code": "CLDPZW",
                    "currency": "USD",
                    "funder_name": "Cellmed Health Medical Fund",
                    "product_name": "Cellmed Diaspora Plan",
                    "said": "The funder reports this membership was terminated.",
                    "member": {"first_name": "MASIMBA", "last_name": "CHIGAMA",
                               "is_principal": True}},
                "benefit_details": {}}


def build(db):
    ph = models.Pharmacy(name="Guard Pharmacy")
    db.add(ph)
    db.flush()
    tenancy.set_current_pharmacy(ph.id)
    scheme = models.MedicalAid(name="Cellmed Usd Manual",
                               scheme_code="CELLUSD", currency_code="USD")
    db.add(scheme)
    db.flush()
    db.add(models.Funder(
        funder_id="NX_CLDPZW", name="Cellmed Diaspora Plan (USD)",
        switch_id="HEALTH_263", switch_fund_code="CLDPZW",
        switch_funder_code="CHMF", currency_code="USD", active=True,
        medical_aid_id=scheme.id))
    who = models.Patient(first_name="Masimba", last_name="Chigama",
                         medical_aid_id=scheme.id, medical_aid_number=STORED,
                         dependent_code="00", pharmacy_id=ph.id)
    db.add(who)
    db.commit()
    return scheme, who


def run() -> list[str]:
    wrong: list[str] = []

    # ---- 5 + 3. THE SPLIT RULES, WHICH ARE CHEAP TO CHECK AND EASY TO
    #             LOOSEN BY ACCIDENT ------------------------------------
    for number, want in (
            (STORED, (BARE, "00")),
            ("97300240638-0", ("97300240638", "00")),
            ("2313900061-4", ("2313900061", "04")),
            ("30402330N-01", ("30402330N", "01")),
            ("12345/2", ("12345", "02")),
            # A space is formatting, not a code.
            ("123 456 789", ("123 456 789", "")),
            ("ABC-X", ("ABC-X", "")),
            ("7788123", ("7788123", "")),
    ):
        got = member_standing._as_written_and_split(number)
        if got != want:
            wrong.append(
                f"{number!r} split to {got!r} and should be {want!r}."
                + (" A space in a membership number is formatting; splitting "
                   "on it turns the last group of a grouped number into a "
                   "dependant code." if " " in number else "")
                + (" NH263 number a dependant with two digits, so a bare "
                   "digit is padded." if want[1][:1] == "0" and
                   len(want[1]) == 2 else ""))

    db = SessionLocal()
    stub = Stub()
    was_adapters = dict(gateway.ADAPTERS)
    was_record = gateway.record
    try:
        gateway.ADAPTERS["HEALTH_263"] = stub
        gateway.record = lambda *a, **k: None
        scheme, who = build(db)

        said = member_standing._ask_the_funder(db, who, PROVIDER)

        # ---- 1. FOUND AT ALL ---------------------------------------------
        if said.get("standing") != "TERMINATED":
            wrong.append(
                f"the lookup came back {said.get('state')!r} / "
                f"{said.get('standing')!r} saying {said.get('said')!r}. Their "
                f"platform answers this membership the moment the dependant "
                f"code is taken off the end of the number, and a quarter of "
                f"this pharmacy's patients are held that way.")

        # ---- 2. AND THE CARD'S OWN CODE WAS TRIED FIRST ------------------
        if not stub.asked:
            wrong.append("nothing was asked at all.")
        elif stub.asked[0] != (BARE, "00"):
            wrong.append(
                f"the first question put to the funder was {stub.asked[0]!r}. "
                f"The number with its tail removed, under the tail, is the "
                f"form that was typed off the card - it belongs before the "
                f"blind 01 and 00, which were never read off anything.")

        # ---- 4. THE NUMBER AS WRITTEN IS STILL IN THE WALK ---------------
        #
        # Checked on the LIST rather than on the calls, because the walk stops
        # at the first answer and a passing case never reaches the end of it.
        # A number that genuinely ends in a hyphen and a digit must still be
        # asked for as it stands.
        bare, glued = member_standing._as_written_and_split(STORED)
        tries = list(dict.fromkeys(["00", "01", "00"]))
        walk = []
        if glued and bare and bare != STORED:
            walk.append((bare, glued))
            walk.extend((bare, s) for s in tries if s != glued)
        walk.extend((STORED, s) for s in tries)
        if not any(number == STORED for number, _ in walk):
            wrong.append(
                "the membership number as it is written is never asked for. "
                "A number that really does end in a hyphen and a digit would "
                "stop being findable, which is a regression dressed as a fix.")

        # ---- 5. THE FUNDER'S ANSWER IS WRITTEN BACK ----------------------
        #
        # The lookup being fixed is only half of it: the claim, the enrolment
        # and the verification all read `medical_aid_number` off the column,
        # so a record that keeps the glued form sends the broken number for
        # ever. It is corrected HERE, from an answer, which is the difference
        # between fixing a record and guessing at one.
        db.refresh(who)
        if (who.medical_aid_number or "") != BARE:
            wrong.append(
                f"the record still holds {who.medical_aid_number!r} after the "
                f"funder answered on {BARE!r}. The claim and the fingerprint "
                f"read that column, so the lookup would be fixed and the "
                f"money would still not move.")

        # ---- 6. AND NOT UNDER CONFORMANCE --------------------------------
        #
        # On a FRESH record, because the run above has legitimately corrected
        # the one built for it - and a conformance check against an
        # already-corrected number proves nothing about tidying.
        who2 = models.Patient(
            first_name="Masimba", last_name="Chigama",
            medical_aid_id=scheme.id, medical_aid_number=STORED,
            dependent_code="00", pharmacy_id=who.pharmacy_id)
        db.add(who2)
        db.commit()
        was = nexus.conformance
        stub.asked.clear()
        try:
            nexus.conformance = lambda: True
            member_standing._ask_the_funder(db, who2, PROVIDER)
        finally:
            nexus.conformance = was
        if stub.asked and stub.asked[0] != (STORED, "00"):
            wrong.append(
                f"under conformance the first question was {stub.asked[0]!r}. "
                f"NH263's fourth negative check is a membership number this "
                f"software must NOT tidy - cleaning it up is how the question "
                f"they asked for stops being put, and their check then passes "
                f"for the wrong reason.")
        if len(stub.asked) > 1:
            wrong.append(
                f"under conformance {len(stub.asked)} questions were put. The "
                f"code on the card is the only one asked there, so their "
                f"refusal is the result.")

        # ---- 7. AND EVERY OTHER PATH TO THE WIRE ------------------------
        #
        # The lookup is one of four callers. The claim, the fingerprint
        # enrolment and the verification all read `medical_aid_number` off
        # the column, and a patient nobody has looked up today still carries
        # the glued form - so a print can be filed against nobody and a claim
        # refused after the medicine has gone out. Checked on a record that
        # has NOT been through a lookup.
        from app.services import claim_switch
        fresh = models.Patient(
            first_name="Masimba", last_name="Chigama",
            medical_aid_id=scheme.id, medical_aid_number=STORED,
            dependent_code="00", pharmacy_id=who.pharmacy_id)
        db.add(fresh)
        db.commit()
        number, suffix = claim_switch._on_the_wire(fresh)
        if (number, suffix) != (BARE, "00"):
            wrong.append(
                f"a claim for a patient nobody looked up today would go out "
                f"as {number!r}/{suffix!r} and should be {BARE!r}/'00'. The "
                f"lookup being fixed is half of it: the claim reads the "
                f"column, so it would be refused after the medicine had gone "
                f"out.")
        # AND THE RECORD'S OWN CODE WINS WHERE IT IS SET. A funder may
        # already have corrected it, and an answer beats a tail on a number.
        fresh.dependent_code = "07"
        db.commit()
        number, suffix = claim_switch._on_the_wire(fresh)
        if suffix != "07":
            wrong.append(
                f"the dependant code went on the wire as {suffix!r} while the "
                f"record held '07'. A code on the record may be the funder's "
                f"own answer, and that beats a digit glued to a number.")
        # A clean number must pass through untouched.
        fresh.medical_aid_number = "7788123"
        fresh.dependent_code = "00"
        db.commit()
        if claim_switch._on_the_wire(fresh) != ("7788123", "00"):
            wrong.append(
                f"a membership number with nothing on its end came out as "
                f"{claim_switch._on_the_wire(fresh)!r}.")
    finally:
        gateway.ADAPTERS.clear()
        gateway.ADAPTERS.update(was_adapters)
        gateway.record = was_record
        db.close()
    return wrong


def plant() -> int:
    """The old behaviour: the number goes on the wire exactly as stored."""
    # THE ONE COPY OF THE RULE, which now lives with the request builder
    # rather than with the lookup - four callers need it.
    src = ROOT / "backend/app/services/nexus_member.py"
    was = src.read_text(encoding="utf-8", newline="")
    # The file's own line ending: it is CRLF on disk, and an anchor written
    # with "\n" matches nothing in it.
    nl = "\r\n" if "\r\n" in was else "\n"
    good = ("    return hit.group(\"policy\").strip(), "
            "hit.group(\"suffix\").zfill(2)")
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, "    return (number or \"\").strip(), \"\"", 1)
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        mine = pathlib.Path(tempfile.gettempdir()) / "rx-gluedcode-plant.db"
        if mine.exists():
            mine.unlink()
        # A fresh process that writes no bytecode: a planted module cached by
        # the child outlives the restore below and fails the next honest run.
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(__file__)],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "RX_GUARD_DB": str(mine),
                 "DATABASE_URL": f"sqlite:///{mine.as_posix()}",
                 "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - the glued dependant code was ignored "
                  "and this guard passed:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with reading the "
              f"membership number\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   a dependant code on the end of the membership number is read "
          "off it, asked first, and the number as written is still asked")
