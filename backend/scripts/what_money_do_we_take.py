"""Which currencies a pharmacy takes, and whether a till can convert them.

WHY THIS EXISTS. Reported from the counter:

  "IF SOMEONE IS PAYING WITH ZIG BANK CARD, WHY IS IT PRINTING A RECIENT THAT
   SAYS [USD] ... when the till operator selects the card and the ZIG
   currency, why is showing a warning an not the amount in ZIG [I mean dont
   you already have the conversion rate ?]"

The warning is `SettleSale`'s: "There is no exchange rate on file for X, so
this cannot be converted", and it blocks. It fires on exactly one condition -
`rates[code]` being absent - so the question "do we already have the rate" has
a yes/no answer in one table, and nothing could read it.

THREE THINGS HAVE TO LINE UP and a counter sees only the last one:

  the currency is ON FILE and active, so the till offers it at all;
  it has a RATE, so an amount in it can become an amount in base;
  and the CODE matches - ZWG, ZWL and ZiG are the same money to a person and
  three different keys to a dictionary. `rates` is keyed by the currency's
  own code, so a rate filed under one spelling and a currency offered under
  another is indistinguishable, from the till, from having no rate at all.

READ ONLY, like `why.py` and `who_is.py` beside it, and unscoped for the same
reason: these tables carry `TenantMixin` and a script has no pharmacy, so the
scoped answer is "there are none" against a table that has them.

Usage:
    python -E backend/scripts/what_money_do_we_take.py --live
    python -E backend/scripts/what_money_do_we_take.py --live --pharmacy 5
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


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
    ap.add_argument("--pharmacy", type=int, default=0)
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app import tenancy                                # noqa: E402
    from app.config import settings                        # noqa: E402
    from app.database import SessionLocal                  # noqa: E402
    from app.models import ExchangeRate, Pharmacy          # noqa: E402
    from app.services import currency                      # noqa: E402

    print(f"reading {where}")
    print()
    db = SessionLocal()
    try:
        with tenancy.unscoped():
            shops = {p.id: p.name for p in db.query(Pharmacy).all()}
        j = settings.jurisdiction
        base = j.base_currency.code
        print(f"base currency: {base}")
        print("trading currencies: "
              + ", ".join(c.code for c in j.currencies))
        print()

        wanted = [args.pharmacy] if args.pharmacy else sorted(shops)
        for shop_id in wanted:
            # SCOPED, because `ExchangeRate` carries `TenantMixin` and the
            # till reads it as the pharmacy it is in. Unscoped, every shop
            # would appear to share one rate, which is the one answer that
            # would look right and be wrong.
            tenancy.set_current_pharmacy(shop_id)
            table = currency.rate_table(db)
            print(f"pharmacy {shop_id} - {shops.get(shop_id, '?')}")
            for c in j.currencies:
                code = c.code
                if code == base:
                    print(f"  {code:<6} the base currency")
                    continue
                rate = table.get(code, 0.0)
                if not rate:
                    print(f"  {code:<6} NO RATE - the till offers it and then "
                          f"refuses it: 'cannot be converted'")
                else:
                    print(f"  {code:<6} {rate:g} per {base}")
            with tenancy.unscoped():
                rows = (db.query(ExchangeRate)
                        .filter(ExchangeRate.pharmacy_id == shop_id)
                        .order_by(ExchangeRate.effective_from.desc())
                        .limit(6).all())
            if rows:
                print("  last rates filed:")
                for r in rows:
                    print(f"    {r.currency_code:<6} {r.units_per_base:g} "
                          f"from {r.effective_from:%d %b %Y %H:%M} "
                          f"({r.source or 'manual'})")
            else:
                print("  no exchange rate has ever been filed here")
            print()
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
