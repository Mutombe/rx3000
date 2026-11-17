"""A scheme that cannot claim is found before a patient is standing there.

"NOBODY WAS EVER ASKED" IS A CONFIGURATION FAULT, NOT AN EVENT.

Every reason a claim stops in this pharmacy, bar one, is a fact about this
pharmacy's own setup and was true before anybody walked in: the scheme carries
no NH263 fund code, the fund it points at is held in another currency, the
switch has no adapter registered, the funder is pointed at the simulator. The
one honest reason is a patient with no medical aid, which is a cash sale.

All of them were found the same way - a pharmacist told at a counter, with the
medicine already bagged, that the claim had stayed here. That is the wrong
moment and the wrong person.

This guard holds three things:

  ONE DECIDER. `claim_switch.readiness` asks `route_in`, the same function the
  claim itself asks. The routing screen used to test the fund's currency
  against the scheme's by hand, which is one of four reasons, so a funder
  pointed at the simulator read as a scheme that claims and refused every
  claim at the counter. A second checker drifts, and the drift is silent.

  THE SCREEN SHOWS THE WHOLE VERDICT, and puts what would refuse today at the
  top, because a scheme that claims cleanly is not what anybody opened that
  screen to read.

  THE DISPENSARY IS TOLD BEFORE THE BAG GOES. `claim-estimate` answered what
  the scheme carries and what the patient owes for schemes whose claim could
  reach nobody. It now says so, with the sentence that names the field.

Run:  python qa/a-scheme-that-cannot-claim-is-found-first.py
"""
from __future__ import annotations

import io
import os
import pathlib
import sys

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "scheme-readiness.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, SessionLocal, engine        # noqa: E402
from app import branch_scope, models, tenancy              # noqa: E402
from app.services import claim_switch                      # noqa: E402

ROUTING = ROOT / "backend" / "app" / "routers" / "gateway_router.py"
ESTIMATE = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"


def read(path) -> str:
    return io.open(path, encoding="utf-8").read()


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


# ---------------------------------------------------------------------------
print("\n1. every way a claim fails to reach anybody, found with no patient\n")

with tenancy.unscoped(), branch_scope.every_branch():
    db = session()

    def scheme_of(name, currency="USD", patients=0):
        s = models.MedicalAid(name=name, scheme_code=name[:6].upper(),
                              currency_code=currency, active=True)
        db.add(s)
        db.flush()
        for n in range(patients):
            db.add(models.Patient(first_name="Member", last_name=f"{name}{n}",
                                  medical_aid_id=s.id,
                                  medical_aid_number=f"M{s.id}{n}"))
        db.flush()
        return s

    #: `funder_id` is unique, and a scheme may now need two funds in ONE
    #: currency - the ambiguous case. So the key counts rather than describing.
    nth = [0]

    def fund_for(scheme, *, switch="HEALTH_263", currency="USD", code="NX0001"):
        nth[0] += 1
        f = models.Funder(funder_id=f"F{scheme.id}-{switch}-{currency}-{nth[0]}",
                          name=f"{scheme.name} fund", switch_id=switch,
                          medical_aid_id=scheme.id, currency_code=currency,
                          switch_fund_code=code, active=True)
        db.add(f)
        db.flush()
        return f

    # The one that works, and the four that do not.
    good = scheme_of("Workable Health USD", patients=3)
    fund_for(good)

    no_code = scheme_of("Cimas Usd Manual", patients=40)

    # TWO VAULTS AND NEITHER IN THE SALE'S CURRENCY IS THE AMBIGUOUS CASE,
    # and it is the only one of these that is still a refusal.
    #
    # It used to be one fund, and one fund in the other currency used to be
    # refused too - which is what put a dispensary in front of a patient
    # being told that "First Mutual Health" had no fund code, about a funder
    # whose thirteen codes the register publishes in full. Their register
    # holds exactly one plainly-named First Mutual fund and it is ZWG, so a
    # pharmacy carrying its patients on a USD row matched nothing. An NH263
    # claim has no currency field - `payload` says so and does the
    # conversion - so there was no wrong currency to be paid in. See
    # `one_vault_other_money` below for what that case does now.
    wrong_money = scheme_of("First Mutual Health USD", patients=25)
    fund_for(wrong_money, currency="ZWG")
    fund_for(wrong_money, currency="ZWG")

    one_vault_other_money = scheme_of("Lone Fund Health USD", patients=11)
    fund_for(one_vault_other_money, currency="ZWG")

    pretend = scheme_of("Simulated Health", patients=7)
    fund_for(pretend, switch="SIMULATOR")

    no_adapter = scheme_of("Switchless Health", patients=2)
    fund_for(no_adapter, switch="PIGEON_POST")
    db.commit()

    check(claim_switch.readiness(db, good).usable,
          "a scheme with a fund on a real switch in the right currency claims")

    for scheme, what in ((no_code, "no NH263 fund code at all"),
                         (wrong_money, "a fund held in the other currency"),
                         (pretend, "a funder pointed at the simulator"),
                         (no_adapter, "a switch with no adapter registered")):
        verdict = claim_switch.readiness(db, scheme)
        check(not verdict.usable, f"caught before anybody walks in: {what}")
        check(bool(verdict.said.strip()),
              f"  and it says what to do about {what}")

    # THE ONE THAT MATTERED MOST, because the old screen said yes to it.
    check("simulator" in claim_switch.readiness(db, pretend).said.lower(),
          "the simulator is named as the reason, not reported as a route")
    check("currency" in claim_switch.readiness(db, wrong_money).said.lower(),
          "the currency clash is named in words")

    # AND THE SINGLE FUND IN THE OTHER CURRENCY CLAIMS, because one fund is
    # not a choice and the claim converts into it. This is the assertion that
    # stands where a counter used to be told a fund code was missing.
    check(claim_switch.readiness(db, one_vault_other_money,
                                 "USD").usable,
          "a scheme with one fund, held in the other currency, still claims")
    check("fund code" in claim_switch.readiness(db, no_code).said.lower(),
          "the missing fund code is named in words")

    print("\n2. and the count that goes looking for a person\n")
    total = claim_switch.count_that_cannot_claim(db)
    check(total == 4, f"all four faults are counted, not one ({total})")

    # A SCHEME NOBODY CARRIES A CARD FOR MUST NOT SIT IN A BADGE FOREVER,
    # which is how a badge comes to mean nothing.
    dormant = scheme_of("Nobody Is On This", patients=0)
    fund_for(dormant, switch="SIMULATOR")
    db.commit()
    check(not claim_switch.readiness(db, dormant).usable,
          "a dormant scheme is still broken when asked about directly")
    check(claim_switch.count_that_cannot_claim(db) == 4,
          "but it is not in the badge, because nobody carries its card")
    db.close()

# ---------------------------------------------------------------------------
print("\n3. one decider, and the screens ask it\n")

routing = read(ROUTING)
check("claim_switch.readiness(db, scheme)" in routing,
      "the routing screen asks the counter's own code for its verdict")
check('"ready": ready.usable' in routing and '"blocked": ready.said' in routing,
      "and returns the whole verdict, not its own reading of one reason")
check('routed.sort(key=lambda row: (row["ready"]' in routing,
      "what would refuse at a counter today sorts to the top")
check('"not_ready":' in routing and '"insured_patients_not_ready":' in routing,
      "the count is in the payload, so a badge can carry it to somebody who "
      "has not opened the screen")

estimate = read(ESTIMATE)
check("claim_switch.route_in(" in estimate,
      "the dispensary's estimate asks whether the claim can reach anybody")
check('"will_reach_funder"' in estimate and '"routing_said"' in estimate,
      "and answers before the bag is handed over")

switch_src = read(ROOT / "backend" / "app" / "services" / "claim_switch.py")
check("return route_in(" in switch_src.split("def readiness")[1][:1600],
      "readiness re-decides nothing: it calls route_in and returns it")

# ---------------------------------------------------------------------------
print()
if failures:
    print(f"{len(failures)} way(s) a claim can still surprise a counter:")
    for f in failures:
        print(f"  - {f}")
    raise SystemExit(1)
print("a claim that cannot reach anybody is known before anybody walks in")
print("and the one place that decides it is the one the counter asks")
