"""Is every claim figure in the money it says it is?

THE SUSPICION, from the dispensary: "the numbers are big - there may be ZiG
figures displaying as USD". Worth taking seriously: this estate has had the
fault before, when 39 patients were routed to a fund in one currency and
denominated in another.

WHAT IS ASKED HERE, of production, read-only:

 1. what currency every claim carries, and how many carry none
 2. whether the claim agrees with the SALE it came from
 3. whether the claim agrees with the FUND it was sent to - the fund decides
    the money (`the-fund-code-decides-the-currency`), so a claim denominated
    against a fund of the other currency is money in the wrong column
 4. whether a remittance pays claims of its own currency - the recovery
    figure divides paid by claimed, and a ZWG remittance matched to a USD
    claim makes both columns wrong at once
 5. what the Overview cards would actually read, per currency

    python -E probe_claim_currency_truth.py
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

db = SessionLocal()
q = lambda s, **k: db.execute(sa.text(s), k).mappings().all()
P = 5   # CareXpress

print("=" * 76)
print("1. WHAT CURRENCY EVERY CLAIM SAYS IT IS")
print("=" * 76)
for r in q("""
    select coalesce(nullif(upper(c.currency_code),''),'(none on the claim)') cur,
           count(*) n, round(sum(coalesce(c.amount_claimed,0))::numeric,2) claimed
      from claims c where c.pharmacy_id = :p
     group by 1 order by 2 desc""", p=P):
    print(f"  {r['cur']:<22} {r['n']:>6} claims   claimed {r['claimed']:>16,.2f}")

print()
print("=" * 76)
print("2. DOES THE CLAIM AGREE WITH THE SALE IT CAME FROM?")
print("=" * 76)
for r in q("""
    select coalesce(nullif(upper(c.currency_code),''),'(none)') claim_cur,
           coalesce(nullif(upper(s.currency_code),''),'(none)') sale_cur,
           count(*) n, round(sum(coalesce(c.amount_claimed,0))::numeric,2) money
      from claims c join sales s on s.id = c.sale_id
     where c.pharmacy_id = :p
     group by 1,2 order by 3 desc""", p=P):
    flag = "" if r["claim_cur"] == r["sale_cur"] else "   <-- DISAGREE"
    print(f"  claim {r['claim_cur']:<8} sale {r['sale_cur']:<8} {r['n']:>6}"
          f"  {r['money']:>14,.2f}{flag}")

print()
print("=" * 76)
print("3. DOES THE CLAIM AGREE WITH THE FUND IT WAS SENT TO?")
print("   (the fund decides the money - a mismatch is money in the wrong column)")
print("=" * 76)
rows = q("""
    select coalesce(nullif(upper(c.currency_code),''),'(none)') claim_cur,
           coalesce(nullif(upper(f.currency_code),''),'(no fund currency)') fund_cur,
           count(*) n, round(sum(coalesce(c.amount_claimed,0))::numeric,2) money
      from claims c
      join medical_aids a on a.id = c.medical_aid_id
      left join funders f on f.medical_aid_id = a.id
     where c.pharmacy_id = :p
     group by 1,2 order by 3 desc""", p=P)
bad = 0
for r in rows:
    same = (r["claim_cur"] == r["fund_cur"]
            or r["fund_cur"] == "(no fund currency)")
    if not same:
        bad += r["n"]
    print(f"  claim {r['claim_cur']:<8} fund {r['fund_cur']:<18} {r['n']:>6}"
          f"  {r['money']:>14,.2f}{'' if same else '   <-- DISAGREE'}")
print(f"\n  {bad} claims are denominated against a fund of the other currency.")

print()
print("=" * 76)
print("4. DOES A REMITTANCE PAY CLAIMS OF ITS OWN CURRENCY?")
print("   (recovery divides paid by claimed - a cross-currency match breaks both)")
print("=" * 76)
for r in q("""
    select coalesce(nullif(upper(r.currency_code),''),'(none)') remit_cur,
           coalesce(nullif(upper(c.currency_code),''),'(none)') claim_cur,
           count(*) n, round(sum(coalesce(l.amount_paid,0))::numeric,2) paid
      from remittance_lines l
      join remittances r on r.id = l.remittance_id
      join claims c on c.id = l.claim_id
     where c.pharmacy_id = :p
     group by 1,2 order by 3 desc""", p=P):
    flag = "" if r["remit_cur"] == r["claim_cur"] else "   <-- CROSS-CURRENCY"
    print(f"  remittance {r['remit_cur']:<8} pays claim {r['claim_cur']:<8}"
          f" {r['n']:>6}  {r['paid']:>14,.2f}{flag}")

print()
print("=" * 76)
print("5. WHAT THE OVERVIEW WOULD READ, PER CURRENCY")
print("=" * 76)
for r in q("""
    with claimed as (
      select coalesce(nullif(upper(c.currency_code),''),
                      nullif(upper(s.currency_code),''),'(none)') cur,
             count(*) scripts, sum(coalesce(c.amount_claimed,0)) claimed
        from claims c join sales s on s.id = c.sale_id
       where c.pharmacy_id = :p group by 1),
    paid as (
      select coalesce(nullif(upper(r.currency_code),''),'(none)') cur,
             sum(coalesce(l.amount_paid,0)) paid
        from remittance_lines l
        join remittances r on r.id = l.remittance_id
        join claims c on c.id = l.claim_id
       where c.pharmacy_id = :p group by 1)
    select coalesce(claimed.cur, paid.cur) cur,
           coalesce(claimed.scripts,0) scripts,
           round(coalesce(claimed.claimed,0)::numeric,2) claimed,
           round(coalesce(paid.paid,0)::numeric,2) paid
      from claimed full outer join paid on paid.cur = claimed.cur
     order by 3 desc""", p=P):
    out = float(r["claimed"]) - float(r["paid"])
    pct = (float(r["paid"]) / float(r["claimed"]) * 100) if r["claimed"] else 0
    print(f"  {r['cur']:<10} {r['scripts']:>6} scripts   claimed {r['claimed']:>14,.2f}"
          f"   paid {r['paid']:>13,.2f}   outstanding {out:>14,.2f}  ({pct:.1f}%)")
