"""Take the live-claim probe's rows back out of production.

WRITES. Removes only rows whose number begins LIVE, and the claims hanging
off them. The stock was already put back by the product's own reversal, so
this touches no inventory.

One transaction per statement on purpose: a single transaction aborts on the
first statement that names a table this database does not have, and every
delete after it then fails for a reason that has nothing to do with it.

    python -E clear_the_probe_rows.py             # count only
    python -E clear_the_probe_rows.py --write     # remove them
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
from app.tenancy import unscoped                                 # noqa: E402

WRITE = "--write" in sys.argv
db = SessionLocal()

SALES = ("select id from sales where sale_number like 'LIVE%'")
SCRIPTS = ("select id from prescriptions where rx_number like 'LIVE%'")

STEPS = [
    ("claim_events", f"delete from claim_events where claim_id in "
                     f"(select id from claims where sale_id in ({SALES}))"),
    # EVERY TABLE THAT POINTS AT A CLAIM OR A SALE, read off the database's
    # own foreign keys rather than guessed. A guessed list left a sale and a
    # claim undeletable: the reversal had drawn a ledger posting, an
    # authorisation use and a switch document behind them, and a delete that
    # names only the obvious children fails on the ones it never heard of.
    ("claim_document_links", f"delete from claim_document_links where claim_id "
                             f"in (select id from claims where sale_id in ({SALES}))"),
    ("switch_documents", f"delete from switch_documents where claim_id in "
                         f"(select id from claims where sale_id in ({SALES}))"),
    ("authorisation_uses", f"delete from authorisation_uses where claim_id in "
                           f"(select id from claims where sale_id in ({SALES}))"),
    ("remittance_lines", f"delete from remittance_lines where claim_id in "
                         f"(select id from claims where sale_id in ({SALES}))"),
    ("claims", f"delete from claims where sale_id in ({SALES})"),
    ("stock_movements", "delete from stock_movements where reference like 'LIVE%' "
                        "or reference like 'REVERSAL LIVE%'"),
    ("stock_register", "delete from stock_register_entries where reference "
                       "like 'REVERSAL LIVE%' or reference like 'LIVE%'"),
    ("dispensings", f"delete from dispensings where sale_id in ({SALES})"),
    ("sale_items", f"delete from sale_items where sale_id in ({SALES})"),
    ("sale_tenders", f"delete from sale_tenders where sale_id in ({SALES})"),
    ("account_allocations", f"delete from account_payment_allocations where "
                            f"sale_id in ({SALES})"),
    ("dispense_attempts", f"update dispense_attempts set settled_sale_id = null "
                          f"where settled_sale_id in ({SALES})"),
    ("fiscal_receipts", f"delete from fiscal_receipts where sale_id in ({SALES})"),
    ("otc_sales", f"delete from otc_sales where sale_id in ({SALES})"),
    ("owed_items", f"delete from owed_items where sale_id in ({SALES})"),
    ("reprints", f"delete from reprints where sale_id in ({SALES})"),
    ("waybills", f"delete from waybills where sale_id in ({SALES})"),
    ("laybys", f"update laybys set sale_id = null where sale_id in ({SALES})"),
    ("ledger_entries", "delete from ledger_entries where reference like 'LIVE%' "
                       "or reference like 'REVERSAL LIVE%'"),
    ("sales", "delete from sales where sale_number like 'LIVE%'"),
    ("prescription_items", f"delete from prescription_items where "
                           f"prescription_id in ({SCRIPTS})"),
    ("prescriptions", "delete from prescriptions where rx_number like 'LIVE%'"),
]

with unscoped():
    print("=" * 74)
    print("WHAT IS THERE")
    print("=" * 74)
    for label, q in (("LIVE sales", SALES), ("LIVE scripts", SCRIPTS)):
        print(f"   {label:<14} {len(db.execute(sa.text(q)).all())}")
    print(f"   their claims   "
          f"{len(db.execute(sa.text(f'select id from claims where sale_id in ({SALES})')).all())}")

    if not WRITE:
        print()
        print("COUNT ONLY. Re-run with --write to remove them.")
        db.close(); raise SystemExit(0)

    print()
    print("=" * 74)
    print("REMOVING")
    print("=" * 74)
    for label, statement in STEPS:
        try:
            n = db.execute(sa.text(statement)).rowcount
            db.commit()
            print(f"   {label:<20} removed {n}")
        except Exception as exc:
            db.rollback()
            print(f"   {label:<20} skipped: {str(exc).splitlines()[0][:70]}")

    print()
    print("=" * 74)
    print("WHAT IS LEFT")
    print("=" * 74)
    print(f"   LIVE sales       {len(db.execute(sa.text(SALES)).all())}")
    print(f"   LIVE scripts     {len(db.execute(sa.text(SCRIPTS)).all())}")
    print(f"   untenanted claims "
          f"{db.execute(sa.text('select count(*) from claims where pharmacy_id is null')).scalar_one()}")
    print(f"   albendazole shelf "
          f"{db.execute(sa.text('select quantity_on_hand from products where id=461')).scalar_one()}")
db.close()
