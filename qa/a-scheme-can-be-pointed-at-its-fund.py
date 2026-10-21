# -*- coding: utf-8 -*-
"""A claim reaches a funder, or the pharmacy is told which field stopped it.

WHAT WAS WRONG

`claim_switch.route` sends a claim only where a `Funder` row points at the
patient's scheme, and `nexus_funders.load` makes that link only where the
scheme's own code is already one of NH263's sixty-one. Every pharmacy that
named its schemes by hand - which is every pharmacy that imported a patient
list - therefore had no route for any of them.

And `MedicalAid.scheme_code`, the field that decides it, was read on six
screens and written on none. No form, no endpoint, no import could set it. So
the fault could be neither seen nor fixed from inside the product, and what
happened instead was that `claims_engine` adjudicated the claim here and the
console reported the result in the funder's name.

The First Mutual case is the shape of it exactly. Their register carries
"First Mutual Health" as a ZWG society; their USD funds are FMH Gold USD, FMH
MSU Student and FMH ZAOGA. A pharmacy with USD patients recorded on "First
Mutual Health" could never route one, however complete the rest of the
integration was.

WHAT THIS HOLDS

  A SCHEME CAN BE POINTED AT A FUND, and doing so routes its claims.
  THE WRONG CURRENCY IS REFUSED - the fault above, by name.
  A FUND ALREADY STANDING FOR ANOTHER SCHEME IS REFUSED, naming that scheme,
  because one fund row points at one scheme and taking it would silently
  unroute the other.
  A FUND THEIR REGISTER DOES NOT CARRY IS REFUSED.
  IT CAN BE UNDONE without a developer.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. `app.config` reads it
# once at import and `app.database` builds its engine from it.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "routing-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from fastapi import HTTPException                             # noqa: E402

from app import nexus_funders, tenancy                        # noqa: E402
from app.database import Base, engine, job_session            # noqa: E402
from app.models import (Funder, MedicalAid, Patient,          # noqa: E402
                        Pharmacy, Sale)
from app.routers.gateway_router import (                      # noqa: E402
    claims_routing, point_a_scheme_at_a_fund)
from app.services import claim_switch                         # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return ok


def refusal(fn, *args, **kwargs) -> str:
    """The sentence a refusal carries, or "" where it did not refuse."""
    try:
        fn(*args, **kwargs)
    except HTTPException as exc:
        return str(exc.detail)
    return ""


Base.metadata.create_all(bind=engine)

db = job_session()
with tenancy.unscoped():
    shop = Pharmacy(name="Guard Pharmacy")
    db.add(shop)
    db.commit()
tenancy.set_current_pharmacy(shop.id)

# Named by hand, the way a pharmacy that imported a patient list has them:
# the society's name, no code, and a currency that is the pharmacy's own.
fmh = MedicalAid(name="First Mutual Health", scheme_code="", currency_code="USD")
gold = MedicalAid(name="FMH Gold", scheme_code="", currency_code="USD")
db.add_all([fmh, gold])
db.commit()

patient = Patient(first_name="Vanessa", last_name="Guard",
                  medical_aid_id=fmh.id, medical_aid_number="14305110")
db.add(patient)
db.commit()

usd_sale = Sale(sale_number="INV-G-1", patient_id=patient.id, total=12.0,
                status="pending", currency_code="USD")
db.add(usd_sale)
db.commit()

print("A scheme can be pointed at its fund")

# --- the register has to be in the table before anything can point at it ---
loaded = nexus_funders.load(db)
check("NH263's register loads into the funders table",
      db.query(Funder).count() >= 61,
      f"only {db.query(Funder).count()} funds held after {loaded}")

# --- their register really is the shape the fault depends on --------------
by_name = {name: (currency, fund)
           for name, currency, _f, _s, fund in nexus_funders.FUNDS}
check("their 'First Mutual Health' is a ZWG fund, not a USD one",
      by_name.get("First Mutual Health", ("", ""))[0] == "ZWG",
      f"register says {by_name.get('First Mutual Health')}")
check("their only First Mutual USD funds are Gold, MSU Student and ZAOGA",
      sorted(n for n, (c, _f) in by_name.items()
             if c == "USD" and n.startswith("FMH"))
      == ["FMH Gold USD", "FMH MSU Student", "FMH ZAOGA"],
      str(sorted(n for n, (c, _f) in by_name.items()
                 if c == "USD" and n.startswith("FMH"))))

# --- before: nothing routes, and the refusal names the field --------------
way = claim_switch.route(db, patient, usd_sale)
check("a scheme with no fund code routes nothing", not way.usable)
check("and says the fund code is what is missing",
      "fund code" in way.said.lower(),
      way.said)

# --- the wrong currency is refused, by name -------------------------------
said = refusal(point_a_scheme_at_a_fund, fmh.id, fund_code="FMHZW", db=db)
check("their ZWG society is refused for a USD scheme", bool(said), said)
check("and the refusal names both currencies",
      "USD" in said and "ZWG" in said, said)

# --- a fund they do not carry is refused ----------------------------------
said = refusal(point_a_scheme_at_a_fund, fmh.id, fund_code="NOTAFUND", db=db)
check("a code not in their register is refused", bool(said), said)
check("and the refusal says the code has to come from them",
      "register" in said.lower(), said)

# --- the right fund links it, and the claim then routes -------------------
out = point_a_scheme_at_a_fund(fmh.id, fund_code="FMGUZW", db=db)
check("FMH Gold USD links to the scheme", bool(out.get("linked")), str(out))
check("the scheme takes their submission code",
      (db.get(MedicalAid, fmh.id).scheme_code or "") == "FMGUZWA",
      db.get(MedicalAid, fmh.id).scheme_code)
check("it says how many insured patients this moves",
      out.get("insured_patients") == 1, str(out.get("insured_patients")))

way = claim_switch.route(db, patient, usd_sale)
check("the USD claim now has a funder to go to", way.usable, way.said)
check("and it is the USD fund, not the ZWG one",
      way.usable and (way.funder.currency_code or "").upper() == "USD",
      way.funder.currency_code if way.usable else "no funder")

# --- one fund answers for one scheme --------------------------------------
said = refusal(point_a_scheme_at_a_fund, gold.id, fund_code="FMGUZW", db=db)
check("a fund already standing for a scheme is refused", bool(said), said)
check("and the refusal names the scheme that would lose it",
      "First Mutual Health" in said, said)

# --- and it can be undone -------------------------------------------------
out = point_a_scheme_at_a_fund(fmh.id, fund_code="", db=db)
check("the link can be taken off again", not out.get("linked"), str(out))
check("after which the claim stays here once more",
      not claim_switch.route(db, patient, usd_sale).usable)

# --- a scheme with no currency takes the fund's ----------------------------
blank = MedicalAid(name="Quest, as somebody typed it", scheme_code="",
                   currency_code="")
db.add(blank)
db.commit()
point_a_scheme_at_a_fund(blank.id, fund_code="QUESZW", db=db)
check("a scheme that never said its currency takes the fund's",
      (db.get(MedicalAid, blank.id).currency_code or "").upper() == "USD",
      db.get(MedicalAid, blank.id).currency_code)

# --- the screen can see all of it ------------------------------------------
seen = claims_routing(db=db)
check("the routing view carries every fund for the picker",
      len(seen.get("funds") or []) == len(nexus_funders.FUNDS),
      f"{len(seen.get('funds') or [])} of {len(nexus_funders.FUNDS)}")
check("it counts the insured patients behind what cannot claim",
      seen.get("insured_patients_unrouted") == 1,
      str(seen.get("insured_patients_unrouted")))
check("every row carries the scheme id the picker acts on",
      all("scheme_id" in row for row in
          (seen.get("routed") or []) + (seen.get("unrouted") or [])))

# THE SAME FUND UNDER TWO SCHEME NAMES, which is what a pharmacy has when it
# imported a patient list and was set up for NH263 afterwards: one scheme
# carries the patients and another carries the code. Pointing the fund at the
# populated one is refused, correctly - so the screen has to say "move the
# patients" rather than offer a picker that cannot work.
point_a_scheme_at_a_fund(gold.id, fund_code="FMGUZW", db=db)
stranded = MedicalAid(name="FMH Gold Usd Manual", scheme_code="",
                      currency_code="USD")
db.add(stranded)
db.commit()
db.add(Patient(first_name="Stranded", last_name="Guard",
               medical_aid_id=stranded.id, medical_aid_number="MEM-2"))
db.commit()
seen = claims_routing(db=db)
row = next((r for r in seen["unrouted"] if r["scheme"] == stranded.name), None)
check("a scheme whose fund is held by another scheme names that scheme",
      bool(row and row.get("twin")
           and row["twin"]["scheme"] == "FMH Gold"), str(row and row.get("twin")))
check("and the picker shows that fund as spoken for rather than hiding it",
      any(f["fund_code"] == "FMGUZW" and f["taken_by"] == "FMH Gold"
          for f in seen["funds"]),
      str([f for f in seen["funds"] if f["fund_code"] == "FMGUZW"]))
point_a_scheme_at_a_fund(gold.id, fund_code="", db=db)

# A LINKED SCHEME IN THE WRONG CURRENCY IS THE FAULT THAT HID. It routes on
# this screen and refuses at the counter, so the screen has to say so.
zwg = MedicalAid(name="A ZWG scheme on a USD fund", scheme_code="",
                 currency_code="")
db.add(zwg)
db.commit()
point_a_scheme_at_a_fund(zwg.id, fund_code="FMHZW", db=db)
zwg.currency_code = "USD"          # as a pharmacy correcting the wrong field
db.commit()
seen = claims_routing(db=db)
row = next((r for r in seen["routed"] if r["scheme"] == zwg.name), None)
check("a scheme linked to a fund in the other currency is flagged",
      bool(row and row.get("mismatch")), str(row))

print()
print(f"  {passed} passed, {failed} failed")
db.close()
engine.dispose()
_SCRATCH.unlink(missing_ok=True)
sys.exit(1 if failed else 0)
