"""Do the funder rows in the DATABASE match NH263's published register?

READ ONLY. `nexus_funders.FUNDS` (the code's copy) was diffed against their
August 2026 spreadsheet and matched 61/61. The `funders` TABLE is a third
copy, maintained by hand, and it is the one that decides a claim's currency
when the funder has not named a fund.
"""
import io, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
import sqlalchemy as sa                                          # noqa: E402
from app import nexus_funders as nf                              # noqa: E402
from app.database import engine                                  # noqa: E402

theirs = {(f[4] or "").upper(): ((f[1] or "").upper(), f[0])
          for f in nf.FUNDS if f[4]}

with engine.connect() as cx:
    rows = cx.execute(sa.text("""
        select f.id, f.name, f.currency_code, f.switch_fund_code,
               f.switch_funder_code, f.active, a.name as scheme,
               a.currency_code as scheme_money,
               (select count(*) from patients p
                 where p.medical_aid_id = f.medical_aid_id) as patients
        from funders f left join medical_aids a on a.id = f.medical_aid_id
        where coalesce(f.switch_fund_code,'') <> ''
        order by f.switch_fund_code""")).fetchall()

print(f"funder rows in the database carrying a fund code: {len(rows)}")
unknown, wrong = [], []
for r in rows:
    code = (r.switch_fund_code or "").upper()
    if code not in theirs:
        unknown.append(r)
        continue
    if (r.currency_code or "").upper() != theirs[code][0]:
        wrong.append(r)

print()
print(f"FUND CODES NH263 DO NOT PUBLISH : {len(unknown)}")
for r in unknown:
    print(f"   {r.switch_fund_code:<9} {(r.currency_code or '?'):<4} "
          f"{(r.name or '')[:30]:<31} on {(r.scheme or '-')[:26]:<27} "
          f"{r.patients:>5} patients")

print()
print(f"CURRENCY DISAGREES WITH THEIR REGISTER : {len(wrong)}")
for r in wrong:
    code = (r.switch_fund_code or "").upper()
    print(f"   {code:<9} we say {(r.currency_code or '?'):<4} "
          f"they say {theirs[code][0]:<4} "
          f"{(r.name or '')[:26]:<27} on {(r.scheme or '-')[:24]:<25} "
          f"{r.patients:>5} patients  {'ACTIVE' if r.active else 'inactive'}")

print()
print("AND THE SCHEME ROW'S OWN LABEL against the fund it links:")
odd = [r for r in rows if r.active and r.scheme_money
       and (r.currency_code or "").upper() != (r.scheme_money or "").upper()]
print(f"   active funds whose money differs from their scheme's label: {len(odd)}")
for r in odd[:12]:
    print(f"   {r.switch_fund_code:<9} fund {(r.currency_code or '?'):<4} "
          f"scheme says {(r.scheme_money or '?'):<4} {(r.scheme or '-')[:34]:<35} "
          f"{r.patients:>5} patients")
