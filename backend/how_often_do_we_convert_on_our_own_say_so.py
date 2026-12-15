"""How often is a claim multiplied by the rate on a fund nobody confirmed?

Read only.

THE RULE BEING MEASURED. A claim settles in the money of the fund it reaches,
so a USD 45.00 script addressed to a ZiG fund leaves as ZWG 1,575.00. That is
right when the fund is right. When the fund came from the pharmacy's own
scheme row rather than from the funder naming it, the 35 is our assumption,
not their answer - and the error is not a label, it is thirty-five times the
money.

So: for every insured patient at this pharmacy, would a claim today be
CONVERTED, and was the fund it is converted to one the funder actually named?

Nothing is hard-coded about which administrators cannot name a fund. The
question is simply whether this patient's fund was established by asking. An
administrator with one fund needs no asking and is not at risk; an
administrator whose platform cannot discriminate never answers, and its
patients fall out of this measurement by themselves.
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
from app import nexus_funders                                    # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.tenancy import unscoped                                 # noqa: E402

MONEY = {(f[4] or "").upper(): (f[1] or "").upper()
         for f in nexus_funders.FUNDS if (f[4] or "").strip()}
WHOSE = {(f[4] or "").upper(): (f[2] or "").upper()
         for f in nexus_funders.FUNDS if (f[4] or "").strip()}
FAMILY: dict[str, int] = {}
for f in nexus_funders.FUNDS:
    FAMILY[(f[2] or "").upper()] = FAMILY.get((f[2] or "").upper(), 0) + 1
BASE = "USD"

db = SessionLocal()
with unscoped():
    rows = db.execute(sa.text("""
        select p.id, a.name as scheme, upper(coalesce(a.currency_code,'')) as label,
               upper(coalesce(p.funder_fund_code,'')) as named,
               (select upper(f.switch_fund_code) from funders f
                 where f.medical_aid_id = a.id and f.active
                   and coalesce(f.switch_fund_code,'') <> ''
                 order by f.id limit 1) as linked
          from patients p join medical_aids a on a.id = p.medical_aid_id
         where p.pharmacy_id = 5 and coalesce(p.medical_aid_number,'') <> ''
    """)).all()

    converted_named = converted_unnamed = par = nofund = 0
    by_scheme: dict[tuple, int] = {}
    for r in rows:
        fund = r.named or (r.linked or "")
        if not fund:
            nofund += 1
            continue
        money = MONEY.get(fund, "")
        if not money or money == BASE:
            par += 1
            continue
        if r.named:
            converted_named += 1
        else:
            converted_unnamed += 1
            key = (r.scheme, r.label, fund, money,
                   WHOSE.get(fund, "?"), FAMILY.get(WHOSE.get(fund, "?"), 0))
            by_scheme[key] = by_scheme.get(key, 0) + 1

    total = len(rows)
    print("=" * 78)
    print("EVERY INSURED PATIENT AT CAREXPRESS, AND WHAT A CLAIM WOULD DO")
    print("=" * 78)
    print(f"   insured patients                        : {total}")
    print(f"   claim settles at par (no conversion)     : {par}")
    print(f"   no fund to go on at all                  : {nofund}")
    print(f"   CONVERTED, on a fund the funder NAMED    : {converted_named}")
    print(f"   CONVERTED, on a fund WE inferred         : {converted_unnamed}"
          f"   <-- the ones at risk")
    print()
    print("=" * 78)
    print("WHERE THOSE SIT, WORST FIRST")
    print("=" * 78)
    for (scheme, label, fund, money, admin, funds), n in sorted(
            by_scheme.items(), key=lambda kv: -kv[1])[:14]:
        print(f"   {scheme:<30} label {label:<4} -> {fund} ({money}) "
              f"{admin} runs {funds:>2} fund(s)   {n:>5} patients")
db.close()
