"""What a sale was actually billed and tendered in, currency by currency.

READ ONLY. It selects and prints. There is no flag that writes.

WHY THIS EXISTS. "RIGHT NOW THE KUSANGAYA TSISI's charge was supposed to be in
ZIG, but the system fucked it up" - and there was no way to see, from this
side, what currency a given sale was taken in. The till's own screen shows the
base figure, `SaleTender` holds the face amount and the rate used, and the two
can disagree in several different ways:

  * the tender was recorded in base when the customer paid in ZiG - the
    operator chose the wrong currency on the row, and the money is right but
    the record is not;
  * the tender was recorded in ZiG at a rate that is not today's - `rate_used`
    is stamped per tender precisely so this is visible;
  * the sale was billed in base and the card machine took ZiG, which is not a
    disagreement at all and is what the fund code decides.

This prints all three facts side by side so the answer is read rather than
guessed.

UNSCOPED, for the reason `why.py` records: `Sale` carries `TenantMixin` and a
script has no current pharmacy.

Usage:
    python -E backend/scripts/what_was_billed.py --live --who kusangaya
    python -E backend/scripts/what_was_billed.py --live --sale 1234
    python -E backend/scripts/what_was_billed.py --live --today
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from datetime import datetime, timedelta


def _point_at_the_right_database(live: bool) -> str:
    """Set DATABASE_URL *before* the app is imported, and say which one."""
    if not live:
        return os.environ.get("DATABASE_URL", "(DATABASE_URL as it stands)")
    env = pathlib.Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"no {env} to read SEED_TARGET_URL from")
    target = ""
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            target = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not target:
        raise SystemExit("SEED_TARGET_URL is not set in backend/.env")
    os.environ["DATABASE_URL"] = target
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--who", default="", help="match the patient's name")
    ap.add_argument("--sale", type=int, default=0)
    ap.add_argument("--today", action="store_true")
    ap.add_argument("--days", type=int, default=2)
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from sqlalchemy import func, or_                         # noqa: E402
    from app import tenancy                                  # noqa: E402
    from app.config import settings                          # noqa: E402
    from app.database import SessionLocal                    # noqa: E402
    from app.models import (Patient, Sale, SaleTender,       # noqa: E402
                            Pharmacy)

    base = settings.jurisdiction.base_currency.code
    print(f"reading {where}")
    print(f"base currency: {base}")
    print()

    db = SessionLocal()
    try:
        with tenancy.unscoped():
            shops = {p.id: p.name for p in db.query(Pharmacy).all()}
            q = db.query(Sale)
            if args.sale:
                q = q.filter(Sale.id == args.sale)
            else:
                since = datetime.utcnow() - timedelta(days=args.days)
                q = q.filter(Sale.created_at >= since)
                if args.who:
                    needle = f"%{args.who.lower()}%"
                    # `first_name` / `last_name`, which is what the model
                    # carries. There is no `full_name` column - the name is
                    # two fields, and a search on one of them finds half the
                    # people.
                    ids = [p.id for p in db.query(Patient).filter(
                        or_(func.lower(Patient.first_name).like(needle),
                            func.lower(Patient.last_name).like(needle))).all()]
                    if not ids:
                        print(f"No patient matches '{args.who}'.")
                        return 0
                    q = q.filter(Sale.patient_id.in_(ids))
            rows = q.order_by(Sale.created_at.desc()).limit(25).all()
            if not rows:
                print("No sale matches that.")
                return 0

            for s in rows:
                who = db.get(Patient, s.patient_id) if s.patient_id else None
                print(f"sale #{s.id}  {shops.get(s.pharmacy_id, '?')}  "
                      f"{s.created_at:%d %b %Y %H:%M}")
                name = (f"{who.first_name} {who.last_name}".strip()
                        if who else "")
                print(f"  patient      {name or 'nobody named on the sale'}")
                print(f"  status       {s.status}")
                # THE SALE'S OWN FIGURES, which are always in base: there is
                # no currency column on a sale, by design. A sale is a base
                # figure and a tender is money in a currency.
                for field in ("total", "amount_tendered", "change_given",
                              "claimable_total", "patient_due"):
                    if hasattr(s, field) and getattr(s, field) not in (None,):
                        print(f"  {field:<12} {getattr(s, field)} {base}")
                tenders = (db.query(SaleTender)
                           .filter(SaleTender.sale_id == s.id)
                           .order_by(SaleTender.id).all())
                if not tenders:
                    print("  tenders      none recorded")
                for t in tenders:
                    took = float(t.amount or 0)
                    rate = float(getattr(t, "rate_used", 0) or 0)
                    in_base = round(took / rate, 2) if rate else None
                    mark = "" if t.currency_code == base else "  <- not base"
                    print(f"  tender       {t.method:<13} "
                          f"{t.currency_code:<5} {took:>10.2f} "
                          f"@ {rate:g} = "
                          + (f"{in_base:.2f} {base}" if in_base is not None
                             else "no rate stamped")
                          + f"{mark}")
                    for extra in ("instrument", "reference", "is_change"):
                        if getattr(t, extra, None):
                            print(f"                 {extra}: "
                                  f"{getattr(t, extra)}")
                print()
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
