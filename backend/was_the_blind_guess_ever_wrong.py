"""Has a fund-blind administrator ever been claimed in the wrong money here?

Read only.

THE REASON FOR ASKING. First Mutual Health cannot tell their 13 funds apart
on a member enquiry, so for 1,429 patients at this pharmacy the fund is
taken from the scheme row rather than established. Every one of those rows
agrees with its linked fund's money - measured, 0 disagreements in 60 rows -
so the guess SHOULD be right. This checks whether it has been: what money
each paid claim was denominated in, against the money the patient's own
scheme row says, and against the money the fund it went to settles in.

A claim denominated in a fund's money is converted into it. A USD 2.00
script sent as ZWG is sent as 70.00, so getting this wrong is not a label
error, it is thirty-five times the money.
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
BLIND = {"FMH", "GHMA"}
BLIND_FUNDS = [c for c, who in WHOSE.items() if who in BLIND]

db = SessionLocal()
with unscoped():
    print("=" * 78)
    print("EVERY CLAIM FILED TO A FUND-BLIND ADMINISTRATOR AT CAREXPRESS")
    print("=" * 78)
    rows = db.execute(sa.text("""
        select c.id, c.claim_number, c.status, c.currency_code as sent_in,
               c.amount_claimed, c.amount_approved,
               a.name as scheme, upper(coalesce(a.currency_code,'')) as label,
               p.funder_fund_code as patient_fund,
               array_agg(distinct upper(f.switch_fund_code))
                 filter (where coalesce(f.switch_fund_code,'') <> '') as linked,
               c.created_at::date as d
          from claims c
          join medical_aids a on a.id = c.medical_aid_id
          join patients p on p.id = c.patient_id
          left join funders f on f.medical_aid_id = a.id and f.active
         where c.pharmacy_id = 5
           and exists (select 1 from funders g
                        where g.medical_aid_id = a.id
                          and upper(coalesce(g.switch_fund_code,'')) = any(:codes))
         group by c.id, c.claim_number, c.status, c.currency_code,
                  c.amount_claimed, c.amount_approved, a.name, a.currency_code,
                  p.funder_fund_code, c.created_at
         order by c.created_at desc"""), {"codes": BLIND_FUNDS}).all()

    print(f"   claims                               : {len(rows)}")
    wrong_money, label_blank, fine = [], [], []
    for r in rows:
        decides = (r.patient_fund or "").upper() or (
            (r.linked or [None])[0] or "").upper()
        settles = MONEY.get(decides, "")
        if not r.label:
            label_blank.append(r)
        elif settles and r.sent_in and settles != r.sent_in:
            wrong_money.append((r, decides, settles))
        elif r.label and r.sent_in and r.label != r.sent_in:
            wrong_money.append((r, decides, settles or "?"))
        else:
            fine.append(r)
    print(f"   sent in the money the scheme says    : {len(fine)}")
    print(f"   sent in a money that CONTRADICTS it  : {len(wrong_money)}")
    print(f"   scheme row has no currency label     : {len(label_blank)}")

    if wrong_money:
        print()
        print("=" * 78)
        print("THE CONTRADICTIONS")
        print("=" * 78)
        for r, decides, settles in wrong_money:
            print(f"   {r.claim_number}  {r.d}  {r.scheme:<28} labelled "
                  f"{r.label:<4} -> fund {decides or '(none)':<8} settles "
                  f"{settles:<4} sent as {r.sent_in} "
                  f"{r.amount_claimed:<9} {r.status}")

    if label_blank:
        print()
        print("=" * 78)
        print("AND THE CLAIMS WHOSE SCHEME ROW NAMES NO MONEY AT ALL")
        print("=" * 78)
        for r in label_blank[:12]:
            decides = (r.patient_fund or "").upper() or (
                (r.linked or [None])[0] or "").upper()
            print(f"   {r.claim_number}  {r.d}  {r.scheme:<28} labelled "
                  f"(blank) -> fund {decides or '(none)':<8} settles "
                  f"{MONEY.get(decides,'?'):<4} sent as {r.sent_in} "
                  f"{r.amount_claimed:<9} {r.status}")
db.close()
