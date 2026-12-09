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

    # 5. AND ONE FUND, OR NOTHING. THE CORRECTION THAT COST THE MOST.
    #
    # The first version of `kin_funder` took the administrator's first fund.
    # Run against their live register that sent a NORTHERN ALLIANCE member to
    # ALLIANCE HEALTH OPTIONS - a different society, same administrator - and
    # a Nyaradzo member to BonVie Platinum while the Nyaradzo fund sat unused.
    # Right administrator, wrong fund, and the fund is what decides the
    # verdict: a claim adjudicated against the wrong benefit and settled to
    # the wrong account. Held at a counter is the better failure, because
    # somebody sees it. So where the administrator publishes more than one
    # candidate, this must refuse.
    db, carried, coded, patient = build()
    try:
        from app.models import Funder, MedicalAid
        with tenancy.unscoped(), branch_scope.every_branch():
            # A SECOND fund under the same administrator, on a third scheme.
            other = models_medical_aid(db, "FMH Gold USD", "USD")
            db.add(models_funder(other.id, "FMH Gold USD", "USD"))
            db.commit()
        route = claim_switch.route_in(db, patient, "USD")
        if route.usable:
            bad.append(
                "Two funds under one administrator and a claim was still "
                "routed to one of them. FMH publishes thirteen; picking for "
                "somebody is a claim against the wrong benefit, settled to "
                "the wrong account and found on a remittance a month later.")
    finally:
        db.close()

    # 6. THE LOOKUP EXISTS, IT IS NOT IN THE BADGE'S PATH, AND THE FUND THE
    #    FUNDER NAMED IS USED WHETHER OR NOT OUR OWN TABLE COULD ROUTE.
    #
    # THE FAULT THIS CHECK WAS WRITTEN AROUND, AND THEN LOCKED IN. The first
    # version of this rule said only "route asks, route_in does not", and it
    # matched the bare name `member_fund` in each. Both halves were true and
    # the rule they encoded was wrong: `route` reaches `member_fund` only
    # when `route_in` has FAILED, and a scheme with fund rows linked never
    # fails - so every such patient kept the guess, and this guard asserted
    # that they should. At Care Xpress on 19 November 2026 that guess sent 18
    # fingerprints to the wrong fund of the right administrator, and not one
    # of them matched.
    #
    # So the rule is split into the two separate things it was conflating:
    #
    #   * `route_in` must make NO NETWORK CALL - the sidebar badge asks it on
    #     every navigation and on a timer. That is about calls, not about the
    #     word, and a comment explaining the history is not a call.
    #   * `route_in` must USE the fund the funder named, which is a column
    #     `member_standing` fills from a lookup that has already happened.
    import inspect
    if "member_fund" not in inspect.getsource(claim_switch.route):
        bad.append(
            "claim_switch.route no longer asks the funder which fund the "
            "member is on, so an unlinked scheme is back to being held at a "
            "counter over this pharmacy's own setup.")

    inner = inspect.getsource(claim_switch.route_in)
    code_only = "\n".join(line for line in inner.split("\n")
                           if not line.lstrip().startswith("#"))
    for call in ("member_fund(", "ask_the_funder(", "fund_discovery."):
        if call in code_only:
            bad.append(
                f"route_in calls {call!r}. That is the sidebar badge's own "
                f"question, asked on every navigation and on a timer, so a "
                f"counter would wait on sixteen funders to draw a number "
                f"nobody asked for.")
    # EITHER IN `route_in` OR IN THE FUNCTION IT NOW CALLS.
    #
    # The test moved into `claim_switch.named_fund` on 9 December 2026,
    # because the money needed to ask the same question and was answering it
    # for itself: a claim was ROUTED by the fund the funder named and
    # DENOMINATED off the aid's own fund rows, and 39 patients at Care Xpress
    # had those two disagree across a currency:
    # CLM261200081 asked a US dollar vault for 910.00 against a 26.00 US
    # dollar script. So what this rule requires is that `route_in` uses the
    # named fund - not which line of which function spells it out. The
    # agreement between the routing and the money has its own guard:
    # `a-claim-is-priced-in-the-money-of-the-fund-it-reaches`.
    named_here = "funder_fund_code" in code_only
    named_next = "named_fund(" in code_only and hasattr(claim_switch,
                                                        "named_fund")
    if named_next:
        helper = "\n".join(
            line for line in inspect.getsource(claim_switch.named_fund).split("\n")
            if not line.lstrip().startswith("#"))
        named_next = "funder_fund_code" in helper
    if not (named_here or named_next):
        bad.append(
            "route_in ignores the fund the funder named. It is a column, "
            "already filled from the lookup that happens when a patient is "
            "chosen, and without it a scheme linked to any fund at all keeps "
            "this pharmacy's guess - which is the fund whose currency "
            "matches and, where several match, the lowest row id. The print "
            "is then matched against the wrong vault and the claim settles "
            "into the wrong account, both silently.")

    return bad


def models_medical_aid(db, name: str, currency: str):
    """A third scheme, to make the administrator ambiguous."""
    global _NTH
    _NTH += 1
    aid = models.MedicalAid(name=name, scheme_code=f"X{_NTH}",
                            currency_code=currency, active=True)
    db.add(aid)
    db.flush()
    return aid


def models_funder(scheme_id: int, name: str, currency: str):
    return models.Funder(
        funder_id=f"KIN{scheme_id}-{currency}", name=name,
        switch_id=REAL_SWITCH, switch_funder_code=ADMIN_CODE,
        switch_fund_code=f"ALT{scheme_id}", currency_code=currency,
        medical_aid_id=scheme_id, active=True)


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
