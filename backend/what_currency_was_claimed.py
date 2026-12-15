"""Did a claim go out in the money its fund actually settles in?  READ ONLY."""
import io, os, pathlib, sys


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in io.open(env, encoding="utf-8", newline=""):
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()
import sqlalchemy as sa  # noqa: E402
from app.database import engine  # noqa: E402

with engine.connect() as cx:
    q = lambda s, **kw: cx.execute(sa.text(s), kw).fetchall()  # noqa: E731

    print("=" * 74)
    print("1. IS A FUND CODE ENOUGH TO NAME ONE FUND?")
    print("=" * 74)
    dupes = q("""
        select switch_fund_code, count(*) as rows,
               count(distinct currency_code) as currencies,
               string_agg(distinct currency_code, '/') as monies,
               string_agg(distinct name, ' | ') as funds
        from funders
        where coalesce(switch_fund_code,'') <> ''
        group by 1 having count(*) > 1
        order by count(distinct currency_code) desc, count(*) desc""")
    total = q("select count(*) n from funders where coalesce(switch_fund_code,'') <> ''")[0].n
    clash = [r for r in dupes if r.currencies > 1]
    print(f"funder rows carrying a fund code : {total}")
    print(f"fund codes held by >1 row        : {len(dupes)}")
    print(f"  ...of those, rows DISAGREE on the money: {len(clash)}")
    for r in clash[:12]:
        print(f"    {r.switch_fund_code:<12} {r.monies:<12} {(r.funds or '')[:70]}")

    print()
    print("=" * 74)
    print("2. WHAT THE CLAIMS ACTUALLY WENT OUT IN")
    print("=" * 74)
    rows = q("""
        select f.name as fund, f.switch_fund_code as code,
               f.currency_code as fund_money,
               c.currency_code as claim_money,
               count(*) as claims, sum(c.amount_claimed) as claimed
        from claims c
        join patients p on p.id = c.patient_id
        join funders f on f.switch_fund_code = p.funder_fund_code
                      and f.medical_aid_id = p.medical_aid_id
        where c.claim_number is not null
          and coalesce(p.funder_fund_code,'') <> ''
        group by 1,2,3,4 order by count(*) desc""")
    same = sum(r.claims for r in rows if (r.fund_money or "") == (r.claim_money or ""))
    diff = [r for r in rows if (r.fund_money or "") != (r.claim_money or "")]
    print(f"claims whose patient carries a discovered fund : {sum(r.claims for r in rows):,}")
    print(f"  the claim went out in the fund's money       : {same:,}")
    print(f"  THE CLAIM WENT OUT IN ANOTHER MONEY          : {sum(r.claims for r in diff):,}")
    for r in sorted(diff, key=lambda r: -float(r.claimed or 0))[:14]:
        print(f"    {(r.fund or '')[:36]:<37} {(r.code or '-'):<9} "
              f"fund {(r.fund_money or '?'):<5} claim {(r.claim_money or '?'):<5} "
              f"{r.claims:>5} x {float(r.claimed or 0):>12,.2f}")
