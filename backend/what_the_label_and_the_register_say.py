"""Where a scheme row's own label is evidence about the money, and where not.

Read only. No patient names.

TWO QUESTIONS, both answered off the pharmacy's own register plus NH263's
published one, with no network call:

  1. WHERE A FUND IS LINKED, does the fund's currency agree with the scheme
     row's own label? Measured once at 60 rows and found to agree everywhere,
     which is the fact a guard would make permanent.
  2. WHERE NO FUND IS LINKED, what would the label say, and would it differ
     from the base currency this falls back to today?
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

RENAMED = {"ZWL": "ZWG", "ZIG": "ZWG"}


def tidy(code):
    c = (code or "").strip().upper()
    return RENAMED.get(c, c)


rows = db.execute(sa.text("""
    select a.id, a.name, a.currency_code as label, a.active,
           (select count(*) from patients p where p.medical_aid_id = a.id
              and p.pharmacy_id = 5) as pts,
           (select count(*) from claims c join patients p on p.id = c.patient_id
             where p.medical_aid_id = a.id and c.pharmacy_id = 5) as claims
      from medical_aids a
     order by a.name""")).all()

funds = {}
for f in db.execute(sa.text("""
    select medical_aid_id, funder_id, name, currency_code, active
      from funders""")).all():
    funds.setdefault(f.medical_aid_id, []).append(f)

print("=" * 78)
print("1. WHERE A FUND IS LINKED: DOES IT AGREE WITH THE ROW'S OWN LABEL?")
print("=" * 78)
linked = agree = differ = blank_label = 0
for r in rows:
    live = [f for f in funds.get(r.id, []) if f.active
            and tidy(f.currency_code)]
    if not live:
        continue
    linked += 1
    theirs = {tidy(f.currency_code) for f in live}
    ours = tidy(r.label)
    if not ours:
        blank_label += 1
        print(f"  no label   {r.name[:40]:<40} funds say {'/'.join(sorted(theirs))}"
              f"  ({r.pts} patients)")
    elif theirs == {ours}:
        agree += 1
    else:
        differ += 1
        print(f"  DISAGREE   {r.name[:40]:<40} label {ours}, funds "
              f"{'/'.join(sorted(theirs))}  ({r.pts} patients)")
print(f"\n  rows with a live linked fund : {linked}")
print(f"  label agrees with every fund : {agree}")
print(f"  label disagrees              : {differ}")
print(f"  no label to compare          : {blank_label}")

print()
print("=" * 78)
print("2. WHERE NO FUND IS LINKED: WHAT WOULD THE LABEL SAY?")
print("=" * 78)
base = "USD"
tot_pts = tot_claims = 0
would_move = 0
for r in rows:
    live = [f for f in funds.get(r.id, []) if f.active
            and tidy(f.currency_code)]
    if live:
        continue
    ours = tidy(r.label)
    # what the register says about the administrator, as for_a_patient asks it
    reg = ""
    try:
        from app.services.fund_discovery import _administrator

        class S:
            name = r.name
            currency_code = r.label
        who, _ = _administrator(S)
        monies = {(f[1] or "").upper() for f in nexus_funders.FUNDS
                  if (f[2] or "").upper() == (who or "").upper()
                  and (f[1] or "").strip()}
        reg = "/".join(sorted(monies)) if monies else ""
    except Exception as e:                                       # noqa: BLE001
        reg = "cannot ask"
    tot_pts += r.pts
    tot_claims += r.claims
    today = reg if reg and "/" not in reg and reg != "cannot ask" else base
    tomorrow = today if today != base or not ours else ours
    moves = tomorrow != today
    would_move += r.pts if moves else 0
    print(f"  {r.name[:34]:<34} label {ours or '(none)':<6} register "
          f"{reg or '(none)':<11} today {today:<4} -> {tomorrow:<4}"
          f"{'  MOVES' if moves else ''}   {r.pts}p {r.claims}c")
print(f"\n  rows with no linked fund : "
      f"{sum(1 for r in rows if not [f for f in funds.get(r.id, []) if f.active and tidy(f.currency_code)])}")
print(f"  patients on them         : {tot_pts}")
print(f"  claims filed on them     : {tot_claims}")
print(f"  patients the label moves : {would_move}")
db.close()
