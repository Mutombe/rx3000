"""For a scheme row with no fund of its own: where does the claim actually go?

Read only. No patient names, no membership numbers.

WHY. `currency.for_a_patient` asks three things - the fund the funder named,
the scheme's own linked funds, and NH263's register where every fund an
administrator runs is in one money. `claim_switch.route_in` asks a FOURTH:
`kin_funder`, the administrator's single reachable fund sitting on a sibling
scheme row. So a claim can be ROUTED to a fund the money half of this never
looked at, which is the 9 December fault from a third cause.

This measures it: per unlinked scheme row, the fund the route would reach and
the money it settles in, beside the money the dispensing would be priced in.
"""
from __future__ import annotations
import io, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402
from app.models import MedicalAid, Patient                       # noqa: E402
from app.services import claim_switch, currency                  # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()

rows = db.execute(sa.text("""
    select a.id,
           (select count(*) from patients p
             where p.medical_aid_id = a.id and p.pharmacy_id = 5) as pts
      from medical_aids a
     where not exists (select 1 from funders f
                        where f.medical_aid_id = a.id and f.active
                          and coalesce(f.currency_code,'') <> '')
     order by a.name""")).all()

print("=" * 92)
print("AN UNLINKED SCHEME ROW: THE FUND THE ROUTE REACHES vs THE MONEY WE PRICE IN")
print("=" * 92)
print(f"  {'scheme':<34} {'pts':>4}  {'route reaches':<22} {'their':<5} "
      f"{'priced':<6} verdict")
moved = rows_moved = held = 0
for r in rows:
    aid = db.get(MedicalAid, r.id)
    if aid is None:
        continue
    # A patient on that row, so route_in and for_a_patient see what they see.
    p = (db.query(Patient).filter(Patient.medical_aid_id == r.id)
         .order_by(Patient.id).first())
    if p is None:
        p = Patient(medical_aid_id=r.id, medical_aid=aid)        # not added
    route = claim_switch.route_in(db, p, currency.base_code())
    priced = currency.for_a_patient(db, p)
    fund = route.funder
    reach = (fund.funder_id if fund is not None else "(nothing - held)")
    theirs = ((fund.currency_code or "").upper() if fund is not None else "")
    if fund is None:
        held += r.pts
        verdict = "no claim goes"
    elif theirs and theirs != priced:
        moved += r.pts
        rows_moved += 1
        verdict = f"WRONG MONEY: sent to a {theirs} vault priced in {priced}"
    else:
        verdict = "agrees"
    print(f"  {aid.name[:34]:<34} {r.pts:>4}  {reach[:22]:<22} {theirs or '-':<5} "
          f"{priced:<6} {verdict}")

print()
print(f"  unlinked rows                      : {len(rows)}")
print(f"  rows routed to a fund of other money: {rows_moved}")
print(f"  patients on those rows             : {moved}")
print(f"  patients whose claim cannot route  : {held}")
db.close()
