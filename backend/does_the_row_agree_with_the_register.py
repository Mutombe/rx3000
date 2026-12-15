"""Every fund row we hold, against NH263's published register.

Read only. Nothing about a patient at all.

WHY. `nexus_funders.load` refreshes a row's NAME and all three of its CODES
from the register every reload, and says so at length - the register is the
authority. It does NOT refresh the CURRENCY: `if not row.currency_code` means
a row that already carries one keeps it for ever. `Funder.currency_code`
defaults to "USD" in the model, so any row created before it was linked -
`seed.py` creates eight - holds US dollars whatever fund it later became.

And `currency.for_a_patient` reads that column, not the register. So a row
whose currency the register contradicts prices every claim on that scheme in
the wrong money, silently, and no reload corrects it.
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
from app import nexus_funders                                    # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()

register = {(f[4] or "").strip().upper(): (f[1] or "").strip().upper()
            for f in nexus_funders.FUNDS if (f[4] or "").strip()}

rows = db.execute(sa.text("""
    select f.id, f.funder_id, f.name, f.currency_code as ours,
           coalesce(f.switch_fund_code,'') as fund, f.active, f.switch_id,
           f.medical_aid_id as aid,
           (select a.name from medical_aids a where a.id = f.medical_aid_id) as scheme,
           (select coalesce(a.currency_code,'') from medical_aids a
             where a.id = f.medical_aid_id) as label,
           (select count(*) from patients p
             where p.medical_aid_id = f.medical_aid_id and p.pharmacy_id = 5) as pts
      from funders f order by f.id""")).all()

print("=" * 94)
print("1. OUR ROW'S CURRENCY vs THE REGISTER'S, BY FUND CODE")
print("=" * 94)
seen = bad = nocode = 0
for r in rows:
    code = (r.fund or "").upper()
    if not code or code not in register:
        nocode += 1
        continue
    seen += 1
    ours = (r.ours or "").upper()
    if ours != register[code]:
        bad += 1
        print(f"  DISAGREE  {r.funder_id:<16} {code:<8} register "
              f"{register[code]:<4} our row {ours or '(blank)':<6} "
              f"scheme {(r.scheme or '(unlinked)')[:28]:<28} {r.pts}p")
print(f"\n  rows carrying a fund code the register publishes : {seen}")
print(f"  rows whose currency the register contradicts     : {bad}")
print(f"  rows with no register fund code                  : {nocode}")

print()
print("=" * 94)
print("2. THE LINKED SCHEME'S LABEL vs THE FUND IT LINKS")
print("=" * 94)
linked = agree = differ = blank = 0
for r in rows:
    if not r.aid or not r.active or not (r.ours or "").strip():
        continue
    linked += 1
    ours = (r.ours or "").upper()
    label = (r.label or "").strip().upper()
    label = {"ZWL": "ZWG", "ZIG": "ZWG"}.get(label, label)
    if not label:
        blank += 1
    elif label == ours:
        agree += 1
    else:
        differ += 1
        print(f"  DISAGREE  {(r.scheme or '')[:34]:<34} label {label:<4} "
              f"fund {r.funder_id} is {ours:<4}  {r.pts}p")
print(f"\n  live linked fund rows : {linked}")
print(f"  agree with the label  : {agree}")
print(f"  disagree              : {differ}")
print(f"  scheme has no label   : {blank}")
db.close()
