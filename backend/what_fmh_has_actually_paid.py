"""For the administrators whose enquiry is fund-blind: what has PAID?

Read only.

THE PROBLEM. First Mutual Health answer ACTIVE on all 13 of their funds for
one membership, and every one of the 63 fields in those 13 replies is
identical - measured on their production service, 15 December 2026. Their
eligibility endpoint cannot tell their funds apart, so no member enquiry
will ever name the fund. Generation Health are the same across 7.

THE QUESTION THIS ASKS. A CLAIM is fund-specific - it settles against one
fund in one money - so the funder's own adjudication is the one answer that
does discriminate. This looks at what has already been claimed and paid
through this pharmacy, to see whether the paid history names the fund and
how much of the population it would cover.
"""
from __future__ import annotations
import io, json, os, pathlib, sys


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

BLIND = {"FMH": 13, "GHMA": 7}
db = SessionLocal()

with unscoped():
    for admin, count in BLIND.items():
        funds = {(f[4] or "").upper(): (f[0], f[1]) for f in nexus_funders.FUNDS
                 if (f[2] or "").upper() == admin}
        print("=" * 78)
        print(f"{admin}: {len(funds)} funds, "
              f"{sum(1 for v in funds.values() if v[1] == 'USD')} of them USD")
        print("=" * 78)

        # HOW BIG IS THE POPULATION THIS AFFECTS?
        rows = db.execute(sa.text("""
            select a.id, a.name, a.currency_code, count(p.id) as patients
              from medical_aids a
              left join patients p on p.medical_aid_id = a.id
                                  and p.pharmacy_id = 5
             where exists (select 1 from funders f
                            where f.medical_aid_id = a.id
                              and upper(coalesce(f.switch_fund_code,'')) = any(:codes))
             group by a.id, a.name, a.currency_code
             order by patients desc"""),
            {"codes": list(funds)}).all()
        total = sum(r.patients for r in rows)
        print(f"   scheme rows linked to one of their funds : {len(rows)}")
        print(f"   patients on those rows at CareXpress     : {total}")
        for r in rows[:8]:
            print(f"      {r.name:<34} {r.currency_code:<4} {r.patients:>5}")

        # AND HOW MANY OF THEM HAVE A PAID CLAIM BEHIND THEM?
        paid = db.execute(sa.text("""
            select count(distinct c.patient_id) as people,
                   count(*) as claims
              from claims c
              join medical_aids a on a.id = c.medical_aid_id
             where c.pharmacy_id = 5
               and c.status in ('approved','partial')
               and exists (select 1 from funders f
                            where f.medical_aid_id = a.id
                              and upper(coalesce(f.switch_fund_code,'')) = any(:codes))"""),
            {"codes": list(funds)}).first()
        print()
        print(f"   memberships with a PAID claim            : {paid.people}"
              f"  ({paid.claims} claims)")
        if total:
            print(f"   so the paid history would cover          : "
                  f"{100.0 * paid.people / total:.1f}% of them")

        # WHICH FUND DID THOSE PAID CLAIMS GO TO? The claim row does not say -
        # it records the scheme, not the fund - so it is read off the gateway
        # transaction, whose funder_id is NX_<fund code>.
        print()
        print("   funds their paid claims actually went to:")
        for r in db.execute(sa.text("""
            select g.funder_id, count(*) as n,
                   count(*) filter (where g.status = 'PROCESSED') as ok
              from gateway_transactions g
             where g.kind = 'claim'
               and replace(upper(g.funder_id), 'NX_', '') = any(:codes)
             group by g.funder_id order by n desc limit 15"""),
            {"codes": list(funds)}):
            code = r.funder_id.replace("NX_", "").upper()
            name, money = funds.get(code, ("?", "?"))
            print(f"      {code:<9} {money:<4} {name:<28} {r.n:>4} sent, "
                  f"{r.ok} processed")
        print()
db.close()
