"""For the fund-blind administrators, is the scheme's own fund link sound?

Read only.

WHY IT MATTERS NOW. First Mutual Health's eligibility endpoint answers
identically on all 13 of their funds - 63 fields, 63 identical, measured on
their production service - and Generation Health's on all 7. There is no
benefits or balance endpoint at NH263 to ask instead: the whole of their API
is member lookup, claim process, claim documents and biometric. So for 1,429
First Mutual patients at this pharmacy the fund CANNOT be established by
asking, and the scheme row's own fund link is the only evidence there is.

Which makes one question decisive: does the fund each scheme row links agree
with the money that row is labelled in? A row labelled USD linking a ZiG
fund denominates a USD 2.00 script as ZWG 70.00 - a thirty-five-fold
overclaim on a guess - and that is the complaint this work started from.

This checks every scheme row with patients behind it, not only the blind
administrators, because the same question is worth asking of all of them.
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

#: The register, by fund code: what money each fund settles in.
MONEY = {(f[4] or "").upper(): (f[1] or "").upper()
         for f in nexus_funders.FUNDS if (f[4] or "").strip()}
WHOSE = {(f[4] or "").upper(): (f[2] or "").upper()
         for f in nexus_funders.FUNDS if (f[4] or "").strip()}
#: Administrators whose member lookup cannot tell their own funds apart.
BLIND = {"FMH", "GHMA"}

db = SessionLocal()
with unscoped():
    rows = db.execute(sa.text("""
        select a.id, a.name, upper(coalesce(a.currency_code,'')) as label,
               count(distinct p.id) as patients,
               array_agg(distinct upper(f.switch_fund_code))
                 filter (where coalesce(f.switch_fund_code,'') <> '') as funds
          from medical_aids a
          left join patients p on p.medical_aid_id = a.id and p.pharmacy_id = 5
          left join funders f on f.medical_aid_id = a.id and f.active
         group by a.id, a.name, a.currency_code
        having count(distinct p.id) > 0
         order by count(distinct p.id) desc""")).all()

    agree, disagree, unlinked, several = [], [], [], []
    for r in rows:
        codes = [c for c in (r.funds or []) if c in MONEY]
        monies = {MONEY[c] for c in codes}
        if not codes:
            unlinked.append(r)
        elif len(monies) > 1:
            several.append((r, codes, monies))
        elif r.label and monies and r.label not in monies:
            disagree.append((r, codes, monies.pop()))
        else:
            agree.append(r)

    print("=" * 78)
    print("EVERY SCHEME ROW WITH PATIENTS AT CAREXPRESS")
    print("=" * 78)
    print(f"   rows                                 : {len(rows)}")
    print(f"   patients on them                     : "
          f"{sum(r.patients for r in rows)}")
    print(f"   label and linked fund AGREE          : {len(agree)} rows, "
          f"{sum(r.patients for r in agree)} patients")
    print(f"   label and linked fund DISAGREE       : {len(disagree)} rows, "
          f"{sum(r.patients for r, _c, _m in disagree)} patients")
    print(f"   row links funds of BOTH monies       : {len(several)} rows, "
          f"{sum(r.patients for r, _c, _m in several)} patients")
    print(f"   row links NO fund at all             : {len(unlinked)} rows, "
          f"{sum(r.patients for r in unlinked)} patients")

    if disagree:
        print()
        print("=" * 78)
        print("THE DISAGREEMENTS, WORST FIRST")
        print("=" * 78)
        for r, codes, money in sorted(disagree, key=lambda x: -x[0].patients):
            blind = " FUND-BLIND" if WHOSE.get(codes[0]) in BLIND else ""
            print(f"   {r.name:<34} labelled {r.label:<4} links "
                  f"{','.join(codes):<22} which settles {money}"
                  f"  {r.patients:>5} patients{blind}")

    if several:
        print()
        print("=" * 78)
        print("ROWS LINKING FUNDS IN TWO DIFFERENT MONIES")
        print("=" * 78)
        for r, codes, monies in sorted(several, key=lambda x: -x[0].patients):
            print(f"   {r.name:<34} labelled {r.label:<4} links "
                  f"{','.join(sorted(codes))} ({'/'.join(sorted(monies))})"
                  f"  {r.patients:>5} patients")

    print()
    print("=" * 78)
    print("AND HOW MUCH OF IT SITS ON A FUND-BLIND ADMINISTRATOR")
    print("=" * 78)
    for r in rows:
        codes = [c for c in (r.funds or []) if c in MONEY]
        if codes and WHOSE.get(codes[0]) in BLIND and r.patients:
            print(f"   {r.name:<34} labelled {r.label:<4} links "
                  f"{','.join(sorted(set(codes))):<10} "
                  f"({'/'.join(sorted({MONEY[c] for c in codes}))})"
                  f" {r.patients:>5} patients")
db.close()
