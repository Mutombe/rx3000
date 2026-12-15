"""The money the screen shows against the money the claim will settle in.

READ ONLY. Matches `claim_switch.named_fund` exactly: ANY active funder row
carrying that fund code, lowest id first, regardless of which scheme row the
patient sits on.
"""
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

NAMED = """
    select distinct on (p.id)
           p.id, p.medical_aid_id,
           a.name as scheme, a.currency_code as label,
           f.id as fund_id, f.name as fund, f.currency_code as settles_in,
           f.medical_aid_id as fund_aid, f.switch_fund_code as code
    from patients p
    join medical_aids a on a.id = p.medical_aid_id
    join funders f on upper(f.switch_fund_code) = upper(p.funder_fund_code)
                  and f.active
    where coalesce(p.funder_fund_code,'') <> ''
    order by p.id, f.id
"""

with engine.connect() as cx:
    q = lambda s, **kw: cx.execute(sa.text(s), kw).fetchall()  # noqa: E731
    rows = q(NAMED)

    print("=" * 78)
    print("WHAT THE SCREEN SAYS vs WHAT THE CLAIM WILL SETTLE IN")
    print("=" * 78)
    held = q("select count(*) n from patients where coalesce(funder_fund_code,'') <> ''")[0].n
    print(f"patients carrying a fund the funder named : {held:,}")
    print(f"  of those, the fund code resolves        : {len(rows):,}")
    print(f"  the code names NO active funder row     : {held - len(rows):,}")
    print()
    wrong_row = [r for r in rows if r.fund_aid != r.medical_aid_id]
    money = [r for r in rows if (r.label or "") != (r.settles_in or "")]
    print(f"  fund sits on a SIBLING scheme row       : {len(wrong_row):,}")
    print(f"  ...and the MONEY differs from the label : {len(money):,}")
    print()
    if money:
        print("  every patient whose screen and claim disagree about the money:")
        seen = {}
        for r in money:
            k = (r.scheme, r.label, r.fund, r.settles_in, r.code)
            seen[k] = seen.get(k, 0) + 1
        for (scheme, label, fund, settles, code), n in sorted(
                seen.items(), key=lambda kv: -kv[1]):
            print(f"    {(scheme or '')[:30]:<31} shows {(label or '?'):<4} "
                  f"-> {(fund or '')[:28]:<29} {(code or '-'):<8} "
                  f"settles {(settles or '?'):<4} {n:>5} patients")
    else:
        print("  none: every resolved fund settles in the money its screen shows")

    print()
    print("=" * 78)
    print("AND WHERE A FUND CODE NAMES MORE THAN ONE ROW")
    print("=" * 78)
    dup = q("""
        select upper(f.switch_fund_code) as code, count(*) as rows,
               string_agg(f.name || ' [' || coalesce(f.currency_code,'?') || ']',
                          ' | ' order by f.id) as which,
               (select count(*) from patients p
                 where upper(p.funder_fund_code) = upper(f.switch_fund_code)) as patients
        from funders f
        where f.active and coalesce(f.switch_fund_code,'') <> ''
        group by 1, f.switch_fund_code having count(*) > 1
        order by 4 desc""")
    print(f"active fund codes held by more than one row : {len(dup)}")
    print("  named_fund takes the LOWEST id, so these are decided by row order:")
    for r in dup:
        print(f"    {r.code:<10} {r.patients:>4} patients  {r.which[:88]}")
