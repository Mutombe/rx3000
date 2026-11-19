"""A member on a sibling fund is found, without anybody being asked to look.

    "because we the user fails to select the perfect funder, here is something
    you need to understand, we are making solutions not problems ... whatever
    type of medical aid the user select the system is the one that has to
    figure out which funder it is [whichever gives a successful lookup] and
    set that one as the one, users dont have to waste their time looking, you
    are the system has to do that job for them"

WHAT WAS WRONG. `_ask_the_funder` walks every plausible DEPENDANT CODE before
it reports a membership as unfindable, and every one of those tries goes to
the SAME fund - whichever one the scheme row happens to point at. An
administrator runs many funds: four share the funder code CIMAS. So a member
on Cimas Tongaat Hulett, looked up against a row pointing at Cimas USD, drew
"no beneficiary" under 00, under 01 and under the filed code alike, and the
counter was told the card was not known - about a person whose funder knows
them perfectly well.

It then cost more than a lookup. `route_in` prefers `patient.funder_fund_code`
- the fund the funder NAMED - and that column is written from this lookup. A
lookup that never succeeded never wrote it, so the fingerprint went to the
wrong vault too, which is where "Cimas rejected the print and gave no reason"
comes from. Measured at Chinamano, 19 November 2026: of every print sent under
a fund the funder had not named, not one matched.

WHAT IS CHECKED HERE

  1. A member nobody holds on the pointed fund is still FOUND, by asking the
     administrator which of their funds holds them.
  2. It costs ONE extra call, not one per fund. Their platform resolves the
     fund itself when asked with the administrator and no fund code; probing
     a family of four a fund at a time would be four lookups to learn what one
     asks.
  3. The answer is REMEMBERED on the patient, so the next lookup, the
     fingerprint and the claim all go to the fund the funder named rather than
     repeating the discovery.
  4. It is NOT asked when the funder already answered about this membership -
     a refusal naming the beneficiaries is the right fund saying the person is
     not on it, and asking a sibling the same question wastes a counter's time
     to learn nothing.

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
    or pathlib.Path(tempfile.gettempdir()) / "rx-fundwalk.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                  # noqa: E402
from app.database import Base, SessionLocal, engine               # noqa: E402
from app.services import (claim_switch, fund_discovery, gateway,  # noqa: E402
                          member_standing)

Base.metadata.create_all(engine)

#: The scheme points HERE and the member is not on it.
POINTED_AT = "CIMUZW"
#: Their platform says the member is HERE. Same administrator, CIMAS.
REALLY_ON = "CTHUZW"

PROVIDER = {"ahfoz_number": "270822", "name": "Guard Pharmacy"}


class Stub:
    """An adapter that knows one membership, on one fund, under one suffix."""

    switch_id = "HEALTH_263"

    def __init__(self):
        self.asked: list[tuple[str, str]] = []

    def eligibility(self, enquiry, funder):
        fund = (getattr(funder, "switch_fund_code", "") or "").upper()
        suffix = str((enquiry.get("member") or {}).get("dependent_code") or "")
        self.asked.append((fund, suffix))
        if fund != REALLY_ON:
            # Their 411, the shape that has no roster in it at all: nobody to
            # name, because this fund holds nobody on that number.
            raise gateway.GatewayError(
                "MEMBER_NOT_COVERED",
                "No beneficary(ies) found for lookup criteria",
                answered=True, body={"found": False})
        return {"status": "PROCESSED",
                "member_standing": {"standing": "ACTIVE",
                                    "fund_code": REALLY_ON,
                                    "currency": "USD",
                                    "funder_name": "Cimas Tongaat Hulett",
                                    "product_name": "Tongaat Hulett",
                                    "said": "Membership in force."},
                "benefit_details": {}}


def build(db):
    ph = models.Pharmacy(name="Guard Pharmacy")
    db.add(ph)
    db.flush()
    tenancy.set_current_pharmacy(ph.id)

    scheme = models.MedicalAid(name="Cimas Usd Manual", scheme_code="CIMUSD",
                               currency_code="USD")
    db.add(scheme)
    db.flush()

    for code, name in ((POINTED_AT, "Cimas USD"),
                       (REALLY_ON, "Cimas Tongaat Hulett")):
        db.add(models.Funder(
            funder_id=f"NX_{code}", name=name, switch_id="HEALTH_263",
            switch_fund_code=code, currency_code="USD", active=True,
            # ONLY THE POINTED ONE IS ON THE SCHEME. The other is a row in the
            # register that nobody linked, which is the ordinary case.
            medical_aid_id=scheme.id if code == POINTED_AT else None))
    who = models.Patient(first_name="Tendai", last_name="Moyo",
                         medical_aid_id=scheme.id, medical_aid_number="7788123",
                         dependent_code="00", pharmacy_id=ph.id)
    db.add(who)
    db.commit()
    return scheme, who


def run() -> list[str]:
    wrong: list[str] = []
    db = SessionLocal()
    stub = Stub()
    asked_administrator: list[str] = []

    def their_answer(_db, *, funder_code, administrator, policy, suffix,
                     national="", practice=""):
        asked_administrator.append(funder_code)
        return REALLY_ON if funder_code == "CIMAS" else ""

    was_adapters = dict(gateway.ADAPTERS)
    was_discovery = fund_discovery.the_fund_they_answer_on
    was_record = gateway.record
    try:
        gateway.ADAPTERS["HEALTH_263"] = stub
        fund_discovery.the_fund_they_answer_on = their_answer
        gateway.record = lambda *a, **k: None
        scheme, who = build(db)

        said = member_standing._ask_the_funder(db, who, PROVIDER)

        # ---- 1. FOUND, WITHOUT ANYBODY BEING ASKED TO LOOK ---------------
        if said.get("state") != "ok":
            wrong.append(
                f"the lookup came back {said.get('state')!r} saying "
                f"{said.get('said')!r}. The member is on a fund of the same "
                f"administrator, which their platform will name when asked - "
                f"so this is a member the system can find and told a "
                f"dispenser it could not.")
        if (said.get("fund_code") or "").upper() != REALLY_ON:
            wrong.append(
                f"the answer came back on fund {said.get('fund_code')!r} and "
                f"the member is on {REALLY_ON}.")

        # ---- 2. ONE EXTRA CALL, NOT ONE PER FUND -------------------------
        if len(asked_administrator) != 1:
            wrong.append(
                f"the administrator was asked {len(asked_administrator)} "
                f"time(s). Their platform resolves the fund itself from the "
                f"funder code, so discovering it is one question however many "
                f"funds the family holds.")
        tried = {fund for fund, _ in stub.asked}
        if len(tried) > 2:
            wrong.append(
                f"{len(tried)} different funds were put to the switch "
                f"({', '.join(sorted(tried))}). This is meant to ask the "
                f"administrator which fund, not to walk the register a fund "
                f"at a time at a counter.")

        # ---- 3. AND IT IS REMEMBERED -------------------------------------
        db.refresh(who)
        if (getattr(who, "funder_fund_code", "") or "").upper() != REALLY_ON:
            wrong.append(
                f"the patient's `funder_fund_code` is "
                f"{getattr(who, 'funder_fund_code', '')!r} after their funder "
                f"named {REALLY_ON}. It is what `route_in` prefers and what "
                f"sends a fingerprint to the right vault, so an answer that "
                f"is not written is an answer that has to be discovered again "
                f"on every call.")
        else:
            way = claim_switch.route_in(db, who, "USD")
            if not way.usable or (way.funder.switch_fund_code or "").upper() \
                    != REALLY_ON:
                wrong.append(
                    "the claim still routes to the fund the scheme points at "
                    "rather than the one the funder named, so the print and "
                    "the claim go to a vault that does not hold this member.")

        # ---- 4. NOT ASKED WHEN THEY ALREADY ANSWERED ---------------------
        #
        # A refusal naming the policy's beneficiaries came from the right fund
        # about the right membership. Asking a sibling is a wasted call at a
        # counter, and this is the branch most likely to be loosened later.
        asked_administrator.clear()
        named = gateway.GatewayError(
            "MEMBER_NOT_COVERED", "Beneficiary is terminated.",
            answered=True,
            body={"found": True, "policy": [{"suffix": "00",
                                             "first_name": "Tendai",
                                             "last_name": "Moyo"}]})
        way = claim_switch.route_in(db, who, "USD")
        again = member_standing._another_fund_of_theirs(
            db, who, scheme, way, PROVIDER, named,
            policy="7788123", suffix="00")
        if again is not None or asked_administrator:
            wrong.append(
                "a refusal that named the beneficiaries still sent a second "
                "question to the administrator. They answered about this "
                "membership on the right fund; the person is simply not "
                "covered, and asking again learns nothing at a counter's "
                "expense.")
    finally:
        gateway.ADAPTERS.clear()
        gateway.ADAPTERS.update(was_adapters)
        fund_discovery.the_fund_they_answer_on = was_discovery
        gateway.record = was_record
        db.close()
    return wrong


def plant() -> int:
    """The old behaviour: the suffix is walked and the fund never is."""
    src = ROOT / "backend/app/services/member_standing.py"
    was = src.read_text(encoding="utf-8", newline="")
    # THE FILE'S OWN LINE ENDING, because this one is CRLF on disk and an
    # anchor written with "\n" matches nothing in it - which a plant reports
    # as "the line has moved" while the line is exactly where it always was.
    nl = "\r\n" if "\r\n" in was else "\n"
    good = ("        elsewhere = None" + nl
            + "        if time.monotonic() - started < "
              "gateway.LOOKUP_BUDGET_SECONDS:")
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, "        elsewhere = None" + nl
                         + "        if False:", 1)
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        mine = pathlib.Path(tempfile.gettempdir()) / "rx-fundwalk-plant.db"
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
            print("PLANT NOT CAUGHT - the fund was no longer walked and this "
                  "guard passed:")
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
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with finding the "
              f"fund\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   a member on a sibling fund is found in one extra call, the "
          "fund is remembered, and an answered refusal is not asked twice")
