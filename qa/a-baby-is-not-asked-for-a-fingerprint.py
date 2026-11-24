# -*- coding: utf-8 -*-
"""A claim for a seven-month-old goes as it is, and nobody is asked to enrol.

WHAT WAS HAPPENING

    "why are children claims getting this error, and why is there an option to
    enrol, is this what we did when were doing tests, enrolment i for patients
    with availbale medical aid but no fingerprint, and babies below 7 cant do
    fingerprints"

Alliance Health answered a claim for a child on 23 November 2026 with two
points in one reply, and rejected it:

    NX1230  Claim has been allowed without biometrics because the beneficiary
            is under 6 years old
    NX1225  Not authorised to submit biometric bypass

USD 10.00 claimed, USD 0.00 paid, the whole of it left on a patient whose
scheme covers it. Their own two sentences say what to do: send it with no
biometric object at all.

THEIR DOCUMENT CONTRADICTS ITSELF HERE AND THEIR PLATFORM SETTLES IT.

    v1.4 para 448   "Children under 6 years are not enrolled; the legal
                     guardian must override the transaction."
    v1.4 para 1562  "If the beneficiary is a child less than 7 years old, then
                     the claim can be submitted as-is and claim will be
                     allowed automatically."

The platform agrees with 1562 and refuses 448's override outright. Same as
every other time the two have disagreed.

WHY IT HAPPENED, WHICH IS ONE FACT AND NOT FOUR

The age bar was written and worked. It read the age off OUR patient record,
and a dependant captured at a counter routinely has no date of birth on file -
both failing screens say "ID not on file". NH263's own member lookup has
carried the beneficiary's date of birth all along and it was being discarded.
So the age was unknown, the claim fell through to NOT_ENROLLED, the dialog
offered to enrol a baby, and the claim went out carrying a bypass.

WHAT HAS TO BE TRUE TOGETHER

    their date reaches the decision     - and `_age_on` can read it, which it
                                          could not: it took a `date` and
                                          theirs is an ISO string, so their
                                          answer fell through `isinstance`
                                          and came back "age unknown"
    a child's claim carries no bypass   - their 6.3 link mode, which is an
                                          absent biometric object
    nobody is asked to enrol a baby     - a child is NOT_ENROLLED in their
                                          vault for ever, so the enrolment
                                          flag alone can never tell "not yet"
                                          from "never"
    an adult is still asked             - the fix must not switch enrolment
                                          off for the people it is for
    NX1225 teaches something            - or the next child's claim repeats it

    python -E qa/a-baby-is-not-asked-for-a-fingerprint.py
    python -E qa/a-baby-is-not-asked-for-a-fingerprint.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-baby-biometrics.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy                   # noqa: E402
from app.database import Base, SessionLocal, engine             # noqa: E402
from app.services import biometric_mode, claim_switch           # noqa: E402
from app.services import nexus_claim                            # noqa: E402

Base.metadata.create_all(engine)

_NTH = 0


def build():
    """One shop, one funder that takes a bypass, one baby and one adult."""
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Guard Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        funder = models.Funder(funder_id=f"ALLIANCE_{n}",
                               name="Alliance Usd Manual",
                               switch_id="HEALTH_263",
                               accepts_override=True, override_enabled=True,
                               linking_hours=0)
        # NO DATE OF BIRTH ON EITHER RECORD. That is the state the failing
        # claims were in - "ID not on file" on both screens - and a fixture
        # that filled it in would prove nothing at all.
        baby = models.Patient(first_name="Logan", last_name="Myburgh",
                              date_of_birth=None, pharmacy_id=shop.id)
        grown = models.Patient(first_name="Tendai", last_name="Moyo",
                               date_of_birth=None, pharmacy_id=shop.id)
        db.add_all([funder, baby, grown])
        db.commit()
        return {"db": db, "funder": funder, "baby": baby, "grown": grown}


def faults() -> list[str]:
    bad: list[str] = []
    state = build()
    db, funder = state["db"], state["funder"]
    born = (date.today() - timedelta(days=213)).isoformat()   # ~7 months
    grown_up = (date.today() - timedelta(days=365 * 34)).isoformat()

    with tenancy.unscoped(), branch_scope.every_branch():
        # ---- 1. their date is readable at all --------------------------
        years = biometric_mode._age_on(born)
        if years != 0:
            bad.append(f"their own date of birth {born} read back as "
                       f"{years!r} years: an ISO string is what their member "
                       "lookup returns and it has to be readable")

        # ---- 2. and it decides the mode --------------------------------
        said = biometric_mode.decide(
            db, funder=funder, patient=state["baby"], member_number="20005777",
            dependent_code="02", enrolment={"state": "NOT_ENROLLED"},
            date_of_birth=born, scheme_name="Alliance Usd Manual")
        if said["mode"] != "link":
            bad.append(f"a seven-month-old's claim is mode {said['mode']!r} "
                       "and their platform allows it with no biometrics at "
                       "all, which is their link mode")
        if not said.get("child"):
            bad.append("the decision does not say this is a child, so the "
                       "counter cannot tell 'nobody has enrolled them yet' "
                       "from 'there is nothing to enrol'")
        if said.get("bypass_reason"):
            bad.append(f"a child's claim carries the bypass reason "
                       f"{said['bypass_reason']!r}, and NX1225 is their "
                       "answer to a bypass they did not authorise")

        # THE PARAMETER IS WHAT DOES IT. Without their date, and with none on
        # the record, this is the state every failing claim was in.
        blind = biometric_mode.decide(
            db, funder=funder, patient=state["baby"], member_number="20005777",
            dependent_code="02", enrolment={"state": "NOT_ENROLLED"},
            scheme_name="Alliance Usd Manual")
        if blind["mode"] == "link" or blind.get("child"):
            bad.append("the age bar answers 'child' with no date of birth "
                       "anywhere, so it is not reading one")

        # ---- 3. an adult is still asked to enrol -----------------------
        adult = biometric_mode.decide(
            db, funder=funder, patient=state["grown"], member_number="20005777",
            dependent_code="00", enrolment={"state": "NOT_ENROLLED"},
            date_of_birth=grown_up, scheme_name="Alliance Usd Manual")
        if adult.get("child"):
            bad.append("a thirty-four-year-old is being called a child")
        if adult["mode"] == "link":
            bad.append("an adult with no print enrolled is in link mode, so "
                       "nobody will ever be asked to enrol")

        # ---- 4. the claim itself carries no biometric object -----------
        if nexus_claim._biometric({"bypass_reason": "", "biometric": {}}) \
                is not None:
            bad.append("a claim with no bypass reason still carries a "
                       "biometric object, which is not their link mode")

        # ---- 5. NX1225 teaches this funder refuses a bypass ------------
        turned = claim_switch.learn_their_override_rule(
            db, funder,
            {"messages": [
                {"code": "NX1230",
                 "said": "Claim has been allowed without biometrics because "
                         "the beneficiary is under 6 years old"},
                {"code": "NX1225",
                 "said": "Not authorised to submit biometric bypass"}]},
            carried=True)
        db.commit()
        if not turned:
            bad.append("NX1225 taught this pharmacy nothing, so the next "
                       "child's claim goes out with the same bypass and is "
                       "refused the same way")
        if getattr(funder, "accepts_override", True):
            bad.append("the funder is still recorded as accepting a bypass "
                       "after refusing one by name")

    # ---- 6. and the counter does not offer to enrol a baby -------------
    page = (ROOT / "frontend" / "src" / "pages" / "Dispense.tsx").read_text(
        encoding="utf-8", errors="replace")
    if 'signing.enrolment === "NOT_ENROLLED"\n                                   && !signing.child' not in page.replace("\r\n", "\n"):
        bad.append("the dispensing dialog offers Enrol this member without "
                   "asking whether the beneficiary is a child, and a child "
                   "is NOT_ENROLLED in their vault for ever")

    # ---- 7. their own answer is written onto the record ----------------
    standing = (ROOT / "backend" / "app" / "services"
                / "member_standing.py").read_text(encoding="utf-8",
                                                  errors="replace")
    if "date.fromisoformat(theirs)" not in standing:
        bad.append("the funder's own date of birth is not written onto the "
                   "patient, so the next claim is as blind as this one was")
    if 'date_of_birth=(said_by_them.get("member") or {})' not in standing:
        bad.append("the member lookup does not pass their date of birth into "
                   "the decision, so the reply that carried it is still "
                   "deciding without it")
    return bad


PLANTS = {
    "their ISO date stops being readable": (
        "backend/app/services/biometric_mode.py",
        "    if isinstance(born, str):",
        "    if False:",
    ),
    "the decision stops saying it is a child": (
        "backend/app/services/biometric_mode.py",
        '        return {**out, "mode": "link", "child": True,',
        '        return {**out, "mode": "link",',
    ),
    "the age bar is skipped altogether": (
        "backend/app/services/biometric_mode.py",
        "    if years is not None and years < CHILD_UNDER:",
        "    if False:",
    ),
    "NX1225 teaches nothing": (
        "backend/app/services/claim_switch.py",
        'NO_OVERRIDES = ("143", "NX1225")',
        'NO_OVERRIDES = ("143",)',
    ),
    "the counter offers to enrol a baby again": (
        "frontend/src/pages/Dispense.tsx",
        """                                  {signing.enrolment === "NOT_ENROLLED"
                                   && !signing.child && (""",
        """                                  {signing.enrolment === "NOT_ENROLLED" && (""",
    ),
    "their date of birth is never written down": (
        "backend/app/services/member_standing.py",
        "            patient.date_of_birth = date.fromisoformat(theirs)",
        "            pass  # their date of birth is dropped",
    ),
    "the lookup stops passing their date into the decision": (
        "backend/app/services/member_standing.py",
        """            date_of_birth=(said_by_them.get("member") or {})
                          .get("date_of_birth") or None,""",
        "",
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a baby is still being asked for a fingerprint")
        for line in bad:
            print(f"  - {line}")
        return 1
    print("ok   a child's claim goes as it is, carries no bypass, and nobody "
          "is asked to enrol them")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once "
                  f"({text.count(old)})")
            missed.append(name)
            continue
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
