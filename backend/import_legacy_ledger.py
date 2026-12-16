"""Import a Propharm debtors transaction report against a credit account.

    python -E import_legacy_ledger.py "<path to .xlsx>" [--write]

Reads the file, finds the account it belongs to, and says what it would do.
Nothing is written without `--write`.

MATCHED ON THE NUMBER AND THE NAME. Account numbers from that system have
been reissued - the same number names two different customers across two of
their exports - so a number alone is not an identity. Where the two
disagree this refuses rather than guesses, because writing a hospital's
ledger onto a private patient's account is not a mistake anybody would
catch from the screen.

IDEMPOTENT. Re-importing replaces that account's legacy rows rather than
adding to them, so a corrected export can simply be run again.
"""
from __future__ import annotations

import io
import os
import sys


def _target() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for line in io.open(os.path.join(here, ".env"), encoding="utf-8",
                        newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env")


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    write = "--write" in sys.argv
    pharmacy = int(next((a.split("=")[1] for a in sys.argv
                         if a.startswith("--pharmacy=")), "5"))

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    import openpyxl
    from sqlalchemy import insert, select
    from app.database import SessionLocal
    from app.models import (CreditAccount, LegacyTransaction,
                            LegacyTransactionLine)
    from app.services import legacy_ledger
    from app.tenancy import set_current_pharmacy

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book[book.sheetnames[0]]
    said = legacy_ledger.read(list(sheet.iter_rows(values_only=True)))
    txs = said["transactions"]
    if not txs:
        sys.exit("No transactions were found in that file.")

    print(f"file:        {os.path.basename(path)}")
    print(f"account no:  {said['account_number']}")
    print(f"name:        {said['name']}")
    print(f"total due:   {said['total_due']:,.2f}")
    print(f"read:        {len(txs)} transaction(s), "
          f"{sum(len(t['lines']) for t in txs)} line(s)")
    print(f"             {min(t['happened_at'] for t in txs):%d %b %Y} to "
          f"{max(t['happened_at'] for t in txs):%d %b %Y}")
    adds = round(sum(t["net"] for t in txs), 2)
    print(f"they sum to: {adds:,.2f}", end="")
    print("  (agrees with the report's own total)"
          if abs(adds - said["total_due"]) < 0.02 else
          f"  WARNING: the report says {said['total_due']:,.2f}")

    # THE TABLES APPEAR AT BOOT, and this runs outside one. `create_all`
    # creates what is missing and leaves what is there, so running this
    # before the deploy that introduces them is safe and running it after is
    # a no-op.
    from app.database import engine
    LegacyTransaction.__table__.create(bind=engine, checkfirst=True)
    LegacyTransactionLine.__table__.create(bind=engine, checkfirst=True)

    set_current_pharmacy(pharmacy)
    db = SessionLocal()
    number = (said["account_number"] or "").strip().upper()
    wanted = (said["name"] or "").strip().upper()
    found = [a for a in db.query(CreditAccount)
             if (a.account_number or "").strip().upper() == number]
    if not found:
        sys.exit(f"\nNo account here carries the number {number!r}.")
    named = [a for a in found if (a.name or "").strip().upper() == wanted]
    if len(found) > 1 and not named:
        sys.exit(f"\n{len(found)} accounts carry {number!r} and none is named "
                 f"{wanted!r}. Refusing to guess.")
    if not named:
        sys.exit(f"\n{number!r} here is named {found[0].name!r}, and the file "
                 f"says {wanted!r}. Account numbers from that system have "
                 f"been reissued. Refusing to guess.")
    account = named[0]
    print(f"\nmatches:     #{account.id} {account.name} "
          f"({account.account_number})")

    had = db.query(LegacyTransaction).filter(
        LegacyTransaction.account_id == account.id).count()
    if had:
        print(f"             {had} legacy row(s) already here; they will be "
              f"replaced.")

    if not write:
        print("\nNothing written. Pass --write to do it.")
        return 0

    gone = [t.id for t in db.query(LegacyTransaction).filter(
        LegacyTransaction.account_id == account.id)]
    if gone:
        db.query(LegacyTransactionLine).filter(
            LegacyTransactionLine.transaction_id.in_(gone)).delete(
            synchronize_session=False)
        db.query(LegacyTransaction).filter(
            LegacyTransaction.id.in_(gone)).delete(synchronize_session=False)
        db.flush()

    # A KEYED CORE INSERT, which batches. The ORM sends one statement per
    # row, and this is six and a half thousand rows.
    source = os.path.basename(path)[:120]
    heads = [{"pharmacy_id": pharmacy, "account_id": account.id,
              "kind": t["kind"][:12], "reference": t["reference"][:40],
              "happened_at": t["happened_at"], "gross": t["gross"],
              "discount": t["discount"], "net": t["net"],
              "running": t["running"], "source": source} for t in txs]
    made = db.execute(
        insert(LegacyTransaction).returning(LegacyTransaction.id),
        heads).scalars().all()
    rows = []
    for new_id, t in zip(made, txs):
        for line in t["lines"]:
            rows.append({"pharmacy_id": pharmacy, "transaction_id": new_id,
                         **line})
    if rows:
        db.execute(insert(LegacyTransactionLine), rows)
    db.commit()
    print(f"\nwrote {len(heads)} transaction(s) and {len(rows)} line(s) "
          f"against #{account.id}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
