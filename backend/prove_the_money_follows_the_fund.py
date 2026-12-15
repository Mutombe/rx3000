"""For real patients: which fund a claim would reach, and in what money.

Runs the live lookup (which asks NH263 and records the fund they name), then
asks the two questions a claim actually turns on:

    claim_switch.route_in     which fund the claim is addressed to
    currency.for_a_claim      which money it is denominated in

Before the fix these were decided by a fund NH263 drew at random, so they
agreed with each other and were wrong together. This prints them beside the
scheme the counter sees, so a disagreement is visible.

WRITES `patients.funder_fund_code` - that is the lookup doing its job, and it
is the value the next claim will use. NO CLAIM IS SENT. No sale, no
dispensing, no stock.

    python -E prove_the_money_follows_the_fund.py --limit 8
"""
from __future__ import annotations
import argparse, io, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
for _l in io.open("C:/Users/PC/.rx5000/secrets.prd.env", encoding="utf-8",
                  newline=""):
    if "=" in _l and not _l.lstrip().startswith("#"):
        n, v = _l.split("=", 1); n, v = n.strip(), v.strip().strip('"').strip("'")
        if n.startswith("NEXUS") and v and not os.environ.get(n):
            os.environ[n] = v
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")

import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.models import Patient                                   # noqa: E402
from app.services import claim_switch, currency, member_standing  # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

PROVIDER = {"ahfoz_number": "270822"}

PICK = """
select p.id, a.name as scheme, a.currency_code as label
from patients p join medical_aids a on a.id = p.medical_aid_id
where p.pharmacy_id = 5 and coalesce(p.medical_aid_number,'') <> ''
  and a.name = any(:s)
order by a.name, p.id
"""
SCHEMES = ["CELLMED USD MANUAL", "FMH USD MANUAL", "CIMAS USD MANUAL",
           "FLIMAS (USD)", "FLIMAS MANUAL", "GENERATION HEALTH",
           "PSMAS USD MANUAL", "MAISHA HEALTH MANUAL"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=8)
    args = ap.parse_args()
    set_current_pharmacy(5)
    db = SessionLocal()
    rows = db.execute(sa.text(PICK), {"s": SCHEMES}).fetchall()
    per: dict[str, int] = {}
    pick = []
    for r in rows:
        if per.get(r.scheme, 0) >= 1:
            continue
        per[r.scheme] = 1
        pick.append(r)
        if len(pick) >= args.limit:
            break

    print(f"{'scheme the counter sees':<26} {'shows':<5} "
          f"{'fund the claim goes to':<30} {'money':<5} verdict")
    agree = 0
    for r in pick:
        who = db.get(Patient, r.id)
        try:
            member_standing.look_up(db, who, PROVIDER, fresh=True)
        except Exception as exc:                                 # noqa: BLE001
            print(f"  {r.scheme[:24]:<26} {r.label or '?':<5} "
                  f"lookup failed: {type(exc).__name__}")
            continue
        db.refresh(who)
        route = claim_switch.route_in(db, who, r.label or "USD")
        fund = getattr(route, "funder", None)
        money, _rate = currency.for_a_claim(db, who)
        name = (getattr(fund, "name", "") or getattr(route, "said", "") or "-")
        ok = (money or "") == (r.label or "")
        agree += ok
        print(f"  {r.scheme[:24]:<26} {r.label or '?':<5} {name[:28]:<30} "
              f"{money or '?':<5} "
              f"{'agrees' if ok else 'DIFFERS from the scheme label'}")
    print()
    print(f"money agrees with the scheme the counter sees: {agree} of {len(pick)}")
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
