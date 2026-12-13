"""What Chinamano owes each creditor, carried into the books.

    python -E chinamano_creditor_balances.py            # dry run
    python -E chinamano_creditor_balances.py --write
    python -E chinamano_creditor_balances.py --undo

WHY AN INVOICE AND NOT A NEW TABLE

The Creditors screen and `payables.ageing` are built from UNPAID
`SupplierInvoice` rows - not from a balance field, and not from the general
ledger. So a creditor with a balance and no invoice is a creditor the
pharmacy cannot see, which is exactly what happened: 36 suppliers were
loaded with their account numbers and the screen stayed empty.

One invoice per NON-EMPTY BUCKET, because the bucket is the fact. A single
invoice for the whole balance would age all of it at one date and report a
supplier as 120 days late on money that is current, or current on money
four months old.

DATED TO THE BOTTOM OF ITS BUCKET

`payables.ageing` bands on days past the due date. A carried balance has no
real invoice date, so each one is dated to the YOUNGEST day that still falls
in the bucket the old system put it in - the same rule the debtors' carried
balances use, and for the same reason: claiming a debt is older than it can
be shown to be is the one error worth avoiding when the figure is used to
chase somebody.

THE GENERAL LEDGER IS NOT TOUCHED

`post_invoice` debits STOCK, which is right for goods arriving and wrong for
an opening balance - the stock is already on the shelf and already counted,
and posting it again would book it twice. A migrated balance belongs against
retained earnings, and putting 54,000 into a live equity account is a
decision for the pharmacy and not for an import. Each row is marked posted
so nothing posts it the wrong way by accident, and the mark says why.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", action="store_true")
parser.add_argument("--include-unreconciled", action="store_true",
                    help="also carry the two accounts whose own Bal/BF does "
                         "not agree with their buckets")
args = parser.parse_args()


def _target() -> str:
    for line in pathlib.Path(__file__).with_name(".env").read_text(
            encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

MARK = "OPENING-CHINAMANO"

#: bucket -> how many days past due, at the YOUNGEST edge of the band.
#: payables.AGE_BANDS: <=0 not yet due, <=30, <=60, <=90, else over 90.
EDGE = {"current": 0, "d30": 1, "d60": 31, "d90": 61, "d120": 91}

#: account number -> the five figures, as the old system shows them.
BALANCES = {
    "AI":          (582.90, 1128.05, 0.0, 18.21, 0.0),
    "998":         (0.0, 837.00, 0.0, 0.0, 0.0),
    "CAR201":      (0.0, 0.0, 0.0, 0.0, 100.02),
    "02":          (0.0, 0.0, 0.0, 0.0, 11.43),
    "0733878712":  (0.0, 0.0, 0.0, 0.0, 96.08),
    "4695":        (1275.47, 2736.75, 110.40, 199.61, 698.49),
    "FI01":        (0.0, 0.0, 0.0, 0.0, 440.00),
    "7890":        (0.0, 0.0, 55.00, 0.0, 0.0),
    "KGP32":       (0.0, 0.0, 0.0, 0.0, 778.07),
    "03":          (0.0, 0.0, 0.0, 45.00, 645.00),
    "2003":        (0.0, 2.00, 0.0, 0.0, 0.0),
    "SEC75-1":     (18582.72, 0.0, 0.0, 0.0, 0.0),
    "MP01CA15":    (0.0, 3912.30, 2347.38, 1564.92, 5477.22),
    "NEOMED":      (144.00, 0.0, 0.0, 0.0, 0.0),
    "FCA_C0119":   (70.97, 0.0, 1151.50, 228.00, 297.03),
    "f6c9":        (221.00, 0.0, 0.0, 0.0, 0.0),
    "01":          (3200.00, 1550.00, 0.0, 715.48, 519.84),
    "PPC":         (0.0, 0.0, 0.0, 0.0, 684.30),
    "115623":      (0.0, 0.0, 8.96, 0.0, 0.0),
    "grfdtgfhjj":  (0.0, 0.0, 0.0, 0.0, 1085.10),
    "SH":          (0.0, 0.0, 0.0, 0.0, 65.00),
    "89":          (0.0, 0.0, 0.0, 0.0, 282.50),
    "sp01":        (0.0, 0.0, 0.0, 0.0, 55.00),
    "fca vcaroi":  (0.0, 0.0, 180.00, 0.0, 0.0),
    "TRIN":        (5.00, 0.0, 0.0, 30.00, 210.00),
    "CSCE04":      (0.0, 0.0, 0.0, 0.0, 1017.32),
    "0097722620":  (290.08, 0.0, 0.0, 0.0, 0.0),
    "wmt":         (0.0, 0.0, 0.0, 0.0, 450.00),
}

#: Read off the two blurriest photographs, and the only two whose own Bal/BF
#: does not equal their 30+60+90+120 - by 3,057.98 and 8,663.89. That rule
#: holds on all 30 others, active accounts included, so a digit in these is
#: misread rather than the rule being wrong. Held back: a wrong 639,339.35 in
#: a live creditors ledger is worse than a gap somebody can see.
HELD = {
    "Care 57": (116018.48, 68937.80, 66608.13, 97113.58, 280251.26),
    "Care 35": (1885.52, 579.07, 4107.43, -3142.12, 6968.77),
}

if args.include_unreconciled:
    BALANCES.update(HELD)

BUCKETS = ("current", "d30", "d60", "d90", "d120")
SAYS = {"current": "not yet due", "d30": "1 to 30 days",
        "d60": "31 to 60 days", "d90": "61 to 90 days",
        "d120": "over 90 days"}

db = SessionLocal()
today = dt.date.today()

with unscoped():
    sup = {s.account_number: s for s in db.query(m.Supplier)
           .filter(m.Supplier.pharmacy_id == args.pharmacy).all()
           if (s.account_number or "").strip()}
    mine = (db.query(m.SupplierInvoice)
            .filter(m.SupplierInvoice.pharmacy_id == args.pharmacy,
                    m.SupplierInvoice.invoice_number.like(MARK + "%")).all())

if args.undo:
    print(f"{len(mine)} opening invoice(s) to remove.")
    if not args.write:
        print("DRY RUN. Add --write to remove them.")
    else:
        with unscoped():
            for row in mine:
                db.delete(row)
            db.commit()
        print("removed.")
    db.close()
    raise SystemExit(0)

if mine:
    print(f"{len(mine)} opening invoice(s) are already here. "
          f"Run with --undo first to replace them.")
    db.close()
    raise SystemExit(1)

plan, missing, total = [], [], 0.0
for code, figures in BALANCES.items():
    s = sup.get(code)
    if s is None:
        missing.append(code)
        continue
    for bucket, amount in zip(BUCKETS, figures):
        if abs(amount) < 0.005:
            continue
        due = today - dt.timedelta(days=EDGE[bucket])
        plan.append((s, bucket, round(amount, 2), due))
        total += amount

print(f"\n{len(BALANCES)} creditors carry a balance")
print(f"  {len(plan)} opening invoices, {total:,.2f} in total")
if missing:
    print(f"  NOT FOUND as suppliers: {', '.join(missing)}")
if not args.include_unreconciled:
    held = sum(sum(v) for v in HELD.values())
    print(f"\n  HELD BACK: {', '.join(HELD)} - {held:,.2f}")
    print("  Their own Bal/BF disagrees with their buckets, so a figure is")
    print("  misread. --include-unreconciled carries them anyway.")

by_bucket = {b: 0.0 for b in BUCKETS}
for _, bucket, amount, _ in plan:
    by_bucket[bucket] += amount
print("\n  how it ages:")
for b in BUCKETS:
    if by_bucket[b]:
        print(f"     {SAYS[b]:<16} {by_bucket[b]:>12,.2f}")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
made = []
with unscoped():
    for s, bucket, amount, due in plan:
        inv = m.SupplierInvoice(
            pharmacy_id=args.pharmacy,
            supplier_id=s.id,
            invoice_number=f"{MARK}-{s.account_number}-{bucket}",
            invoice_date=due, due_date=due,
            total=amount, vat_total=0.0,
            status="approved",
            # Marked posted so `post_invoice` refuses it: that routine debits
            # STOCK, which would book goods already on the shelf a second
            # time. What this balance is really against is retained earnings,
            # and that is the pharmacy's decision to make.
            posted_reference=MARK,
            notes=("Carried over from the Chinamano creditors ledger: the "
                   f"{SAYS[bucket]} column. Not posted to the general "
                   "ledger."))
        db.add(inv)
        db.flush()
        made.append({"id": inv.id, "supplier": s.name,
                     "number": inv.invoice_number, "total": amount})
    db.commit()

out = pathlib.Path(__file__).with_name(f"creditor-balances-{stamp}.json")
out.write_text(json.dumps(made, indent=1), encoding="utf-8")
print(f"\nwrote {len(made)} opening invoices, {total:,.2f}")
print(f"record {out}")
db.close()
