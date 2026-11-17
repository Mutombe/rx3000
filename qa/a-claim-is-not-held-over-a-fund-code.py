# -*- coding: utf-8 -*-
"""A fund code is not the dispensary's problem, and no claim waits on one.

WHAT WENT WRONG, IN THE PHARMACY'S OWN WORDS

A patient on "First Mutual Health" was dispensed four chronic medicines. The
dispensary held the claim and printed this at the counter, with the bag packed
and the patient standing there:

    Nothing has been sent yet. First Mutual Health has no NH263 fund code, so
    this was worked out here. First Mutual Health ZWG does reach First Mutual
    Health, as First Mutual Health. Move this patient onto it and claims go.

Every clause of that is true and the whole thing is wrong.

  - The system had ALREADY FOUND the fund that reaches the administrator. It
    looked it up by the administrator's code, named it, and then asked a
    person to go and act on what it already knew.
  - The instruction could not be carried out. One fund answers for one scheme,
    so the fund cannot be moved onto the row the patients are on; and "move
    this patient" means editing a patient record at a till over a code that
    has nothing to do with that patient.
  - A real-time scheme is excluded from batching, so "worked out here" is not
    a claim that goes later. It is a claim that never goes.
  - And it is a paragraph about NH263 register administration, delivered to
    somebody whose job at that moment is handing over medicine.

WHAT DECIDES WHAT. The ADMINISTRATOR answers a lookup - that is what the
scheme's name identifies, and `fund_discovery._administrator` is how it is
known. The FUND CODE decides the verdict and the currency the funder settles
in; an NH263 claim carries no currency field of its own. So a USD sale on a
scheme whose only registered fund is ZWG is not a claim in the wrong currency.
It is a claim whose fund converts.

SO: the claim goes, through the sibling's fund, and nothing is said at the
counter. This guard holds that, and holds the three ways it could go wrong.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-fundcode.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy               # noqa: E402
from app.database import Base, SessionLocal, engine         # noqa: E402
from app.services import claim_switch, gateway              # noqa: E402

Base.metadata.create_all(engine)

#: The administrator whose code both First Mutual scheme rows resolve to.
#: Asserted rather than assumed: if their register ever renames it, this guard
#: should say so in one line instead of failing somewhere obscure.
ADMIN_CODE = "FMH"

#: A switch this build really has an adapter for. `kin_funder` refuses a fund
#: whose switch has no adapter, and refuses the simulator, so the fixture has
#: to carry a real one or the guard would pass for the wrong reason.
REAL_SWITCH = next((s for s in gateway.ADAPTERS
                    if s and s.upper() != "SIMULATOR"), "")

_NTH = 0


def build(*, kin_currency="ZWG", kin_switch=None, kin_active=True,
          kin_admin=ADMIN_CODE):
    """Two First Mutual rows: the one with the patients, and the one with the
    fund. Exactly the shape the pharmacy is actually carrying.
    """
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        # EACH CASE GETS THE DATABASE TO ITSELF.
        #
        # `kin_funder` looks for a fund on ANY other scheme, which is the whole
        # point of it, so a fund left behind by the previous case answers for
        # this one: the negative cases all passed on the first case's fund and
        # the guard reported three faults that were its own fixture. Four
        # builds share one scratch file, so the rows go before each.
        for table in (models.Funder, models.Patient, models.MedicalAid):
            db.query(table).delete(synchronize_session=False)
        db.flush()

        shop = models.Pharmacy(name=f"Guard Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        branch = models.Branch(name="Main", code=f"MAIN{n}",
                              pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        branch_scope.stamp(db)

        # THE ROW THE PATIENTS ARE ON, with no fund of its own.
        carried = models.MedicalAid(name="First Mutual Health",
                                    scheme_code=f"FMH{n}",
                                    currency_code="USD", active=True)
        # THE ROW THAT REACHES THEM, carrying nobody.
        coded = models.MedicalAid(name="First Mutual Health ZWG",
                                  scheme_code=f"FMHZWG{n}",
                                  currency_code=kin_currency, active=True)
        db.add_all([carried, coded])
        db.flush()

        db.add(models.Funder(
            # `funder_id` is the pharmacy's own key for the fund and is NOT
            # NULL; the switch's codes are the two beside it.
            funder_id=f"FMHZWG{n}",
            medical_aid_id=coded.id, name="First Mutual Health",
            switch_id=(REAL_SWITCH if kin_switch is None else kin_switch),
            switch_funder_code=kin_admin,
            switch_fund_code=f"FMH-ZWG-{n}",
            currency_code=kin_currency, active=kin_active))

        patient = models.Patient(first_name="Margaret", last_name="Chibonore",
                                 medical_aid_id=carried.id,
                                 medical_aid_number="13852471",
                                 dependent_code="00", pharmacy_id=shop.id)
        db.add(patient)
        db.commit()
        return db, carried, coded, patient


def faults() -> list[str]:
    bad: list[str] = []

    if not REAL_SWITCH:
        return ["No non-simulator switch adapter is registered, so this guard "
                "cannot build a fund that could carry a claim."]

    # 0. The premise: the scheme's name resolves to an administrator at all.
    db, carried, _coded, patient = build()
    try:
        from app.services import fund_discovery
        try:
            code, _who = fund_discovery._administrator(carried)
        except Exception as e:                                 # noqa: BLE001
            return [f"'First Mutual Health' no longer resolves to an "
                    f"administrator in NH263's register ({e}), so a claim for "
                    f"it cannot be routed by administrator at all."]
        if (code or "").upper() != ADMIN_CODE:
            bad.append(f"'First Mutual Health' resolves to administrator "
                       f"{code!r}, not {ADMIN_CODE!r}. Update this guard, and "
                       f"check nothing else assumed the old code.")

        # 1. THE CLAIM GOES.
        route = claim_switch.route_in(db, patient, "USD")
        if not route.usable:
            bad.append(
                "A USD sale for a patient on a First Mutual row with no fund "
                "of its own still does not route, although the ZWG row "
                "reaches the same administrator. That is the fault: the claim "
                f"is held at the counter. It said: {route.said[:160]!r}")
        else:
            if (route.funder.switch_funder_code or "").upper() != ADMIN_CODE:
                bad.append("The claim routed to a fund that does not belong "
                           "to this scheme's administrator, which would put "
                           "it in front of the wrong society.")
            # 2. AND SAYS NOTHING. A lookup the administrator answers carries
            #    no prose; a sentence here is a sentence at a counter.
            if route.said.strip():
                bad.append(
                    "The claim routes and the counter is still told about it: "
                    f"{route.said[:160]!r}. A claim that goes has nothing to "
                    "explain, and this one used to explain fund codes to a "
                    "dispenser mid-handover.")

        # 3. THE SIDEBAR AGREES WITH THE COUNTER.
        count = claim_switch.count_that_cannot_claim(db)
        if count:
            bad.append(
                f"The 'cannot claim' badge counts {count} scheme(s) while the "
                "counter would send every one of them. A badge that "
                "disagrees with the counter is a number nobody can act on.")
    finally:
        db.close()

    # 4. A FUND THAT REACHES NOBODY IS STILL NOT TAKEN. Three ways, because
    #    taking any of them turns a held claim into one that looks filed.
    for label, kw in (
            ("the sibling fund is switched off", {"kin_active": False}),
            ("the sibling fund is on the simulator",
             {"kin_switch": "SIMULATOR"}),
            ("the sibling fund belongs to another administrator",
             {"kin_admin": "XXX"})):
        db, _c, _o, patient = build(**kw)
        try:
            route = claim_switch.route_in(db, patient, "USD")
            if route.usable:
                bad.append(
                    f"A claim was routed although {label}. That files a claim "
                    "with somebody who will never answer it, which is worse "
                    "than holding it, because it stops looking held.")
            elif not route.said.strip():
                bad.append(
                    f"A claim was held because {label}, and nothing was said. "
                    "A claim that stops here has to say so - that is the one "
                    "case where the counter does need a sentence.")
        finally:
            db.close()

    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok: a claim routes through its administrator and says nothing; "
              "a fund that reaches nobody is still refused, out loud")
        return 0
    print(f"{len(bad)} fault(s):")
    for one in bad:
        print(f"  - {one}")
    return 1


def plant() -> int:
    """Put the hold back and confirm this guard notices.

    Re-run in a SUBPROCESS: this process has imported `claim_switch`, and
    rewriting an already-imported module tests nothing - the plant would
    always pass. See the `a-plant-needs-a-fresh-process` note.
    """
    target = ROOT / "backend" / "app" / "services" / "claim_switch.py"
    original = target.read_bytes()
    planted = False
    try:
        text = original.decode("utf-8")
        broken = text.replace(
            "        kin = kin_funder(db, patient.medical_aid)",
            "        kin = None", 1)
        if broken == text:
            print("plant: could not find the kin lookup in route_in")
            return 1
        target.write_bytes(broken.encode("utf-8"))
        planted = True
        again = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                               capture_output=True, text=True)
        if again.returncode == 0:
            print("PLANT NOT CAUGHT: route_in no longer looks for the fund "
                  "that reaches the administrator, and the guard passed.")
            return 1
        print("plant caught:")
        for line in again.stdout.strip().splitlines():
            print(f"  {line}")
        return 0
    finally:
        if planted:
            target.write_bytes(original)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
