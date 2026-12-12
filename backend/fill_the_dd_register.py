"""Every movement of a dangerous drug gets its line in the register.

    python -E fill_the_dd_register.py            # dry run
    python -E fill_the_dd_register.py --write
    python -E fill_the_dd_register.py --undo <file.json>

WHY THERE IS A GAP AT ALL

`record_register_entry` is called from fourteen places and writes a line
whenever a product's schedule is 5 or above. It is called correctly. But a
drug only reaches it if its schedule already said so AT THE MOMENT THE
STOCK MOVED - and most of these were raised to schedule 6 today, after the
movements happened. So the history is real, it is in `stock_movements`,
and the register simply never saw it: 58 dangerous drugs, 51 movements
behind them, 2 register lines.

THE LEDGER IS THE SOURCE, NOT THE SALES

`stock_movements` records every unit that moved, with its type, reference,
user, branch, date and the balance it left behind. That is the same trail
the paper book keeps, already written down. Rebuilding it from sales would
miss receipts, adjustments and returns, which are three of the four things
the book is for - the register is not a list of what was sold.

WHAT EACH COLUMN OF THE PAPER BOOK IS FILLED FROM

  Date                      the movement's own timestamp
  Patient or supplier       the patient, through the prescription the
                            movement names; a supplier movement carries its
                            name in the reference instead
  Reference                 the prescription or invoice number as recorded
  Amount received           the movement where it ADDED stock
  Amount supplied           the movement where it took stock away
  Stock on hand             the balance the movement left behind
  Signature                 the user who made it

A received line is kept as its own entry type rather than a negative
supply, because the book has two columns and they are not the same column.

IDEMPOTENT. A movement already carrying a register line is skipped, matched
on product, timestamp and quantity, so running this twice does not write
the register twice.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", default="")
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
from app.helpers import REGISTER_SCHEDULE_MIN                   # noqa: E402

#: One word per kind of movement, and the one CareXpress already writes.
#: The seeded pharmacies say "dispensed"; this estate says "dispense", and
#: a second spelling in a legal record is how a filter silently loses half
#: of it.
AS_ENTRY = {"sale": "dispense", "receive": "receive",
            "adjustment": "adjustment", "return": "return",
            "transfer_in": "receive", "transfer_out": "adjustment",
            "compound": "compound", "write-off": "adjustment"}

def name_the_people(db, rows) -> int:
    """Put the patient and prescriber on a line that names its script.

    THE BOOK ASKS FOR A NAME. Its second column is "Name, Address of
    patient or supplier and remarks", and a register of dangerous drugs
    whose patient column is blank is not a register - it is a list of
    quantities. `stock_movements` often carries no prescription_id, but it
    carries the Rx NUMBER in its reference, and that resolves to the
    script, the patient and the prescriber who signed for it.
    """
    want = {}
    for e in rows:
        ref = (e.reference or "").strip().upper()
        if e.patient_id or not ref.startswith("RX"):
            continue
        want.setdefault(ref.split()[0], []).append(e)
    if not want:
        return 0
    found = (db.query(m.Prescription)
             .filter(m.Prescription.rx_number.in_(list(want))).all())
    named = 0
    for rx in found:
        for e in want.get((rx.rx_number or "").upper(), []):
            e.patient_id = rx.patient_id
            e.doctor_id = getattr(rx, "doctor_id", None)
            named += 1
    return named


if args.undo:
    done = json.loads(pathlib.Path(args.undo).read_text(encoding="utf-8"))
    db = SessionLocal()
    with unscoped():
        gone = 0
        for rid in done["written"]:
            row = db.get(m.RegisterEntry, rid)
            if row is not None:
                db.delete(row)
                gone += 1
        db.commit()
    print(f"removed {gone} register line(s)")
    db.close()
    raise SystemExit(0)

db = SessionLocal()
with unscoped():
    drugs = (db.query(m.Product)
             .filter(m.Product.pharmacy_id == args.pharmacy,
                     m.Product.schedule >= REGISTER_SCHEDULE_MIN).all())
    byid = {p.id: p for p in drugs}
    ids = list(byid)
    moves = (db.query(m.StockMovement)
             .filter(m.StockMovement.product_id.in_(ids))
             .order_by(m.StockMovement.created_at).all())
    existing = (db.query(m.RegisterEntry)
                .filter(m.RegisterEntry.product_id.in_(ids)).all())
    # MATCHED LOOSELY ON PURPOSE. A register line written by
    # `record_register_entry` takes its created_at from the moment of the
    # WRITE, not from the movement, so the two timestamps are near but
    # never equal - an exact key matched none of the 140 lines already
    # there and would have written the register a second time. The product
    # and the quantity are the same by necessity; the time only has to be
    # close.
    NEAR = dt.timedelta(minutes=5)
    seen = [(e.product_id, e.quantity_delta, e.created_at) for e in existing]

    def already_there(v) -> bool:
        for pid, delta, when in seen:
            if pid != v.product_id or delta != (v.quantity_delta or 0):
                continue
            if when is None or v.created_at is None:
                return True
            if abs(when - v.created_at) <= NEAR:
                return True
        return False

    scripts = {}
    want = [v.prescription_id for v in moves if getattr(v, "prescription_id", None)]
    if want:
        for rx in db.query(m.Prescription).filter(m.Prescription.id.in_(want)).all():
            scripts[rx.id] = rx

    todo = []
    for v in moves:
        if already_there(v):
            continue
        rx = scripts.get(getattr(v, "prescription_id", None))
        todo.append((v, rx))

print(f"\ndangerous drugs and PP10 lines at pharmacy {args.pharmacy}: {len(drugs)}")
print(f"movements behind them      : {len(moves):,}")
print(f"already in the register    : {len(existing):,}")
print(f"{'would write' if not args.write else 'writing':<26} : {len(todo):,}")
kinds = collections.Counter(AS_ENTRY.get(v.movement_type, v.movement_type)
                            for v, _ in todo)
for k, n in kinds.most_common():
    print(f"    {k:<14} {n:>5}")
print(f"\n  {'date':<17} {'drug':<30} {'in':>6} {'out':>6} {'left':>7}  reference")
for v, rx in todo[:16]:
    p = byid[v.product_id]
    d = v.quantity_delta or 0
    when = f"{v.created_at:%d %b %Y %H:%M}" if v.created_at else "no date"
    print(f"  {when:<17} {p.name[:29]:<30} {(d if d > 0 else 0):>6} "
          f"{(-d if d < 0 else 0):>6} {v.balance_after or 0:>7}  "
          f"{(v.reference or v.notes or '')[:26]}")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
written = []
with unscoped():
    for v, rx in todo:
        p = byid[v.product_id]
        row = m.RegisterEntry(
            product_id=p.id,
            schedule=p.schedule or REGISTER_SCHEDULE_MIN,
            entry_type=AS_ENTRY.get(v.movement_type, v.movement_type),
            quantity_delta=v.quantity_delta or 0,
            balance_after=v.balance_after or 0,
            patient_id=getattr(rx, "patient_id", None) if rx else None,
            doctor_id=getattr(rx, "doctor_id", None) if rx else None,
            user_id=v.user_id,
            reference=(v.reference or v.notes or "")[:60],
            created_at=v.created_at,
            branch_id=v.branch_id,
        )
        if hasattr(row, "pharmacy_id"):
            row.pharmacy_id = args.pharmacy
        db.add(row)
        db.flush()
        written.append(row.id)
    # Every line in the register, not only the ones just written: the lines
    # already there were written by the live path and are just as blank.
    everything = (db.query(m.RegisterEntry)
                  .filter(m.RegisterEntry.product_id.in_(ids)).all())
    named = name_the_people(db, everything)
    print(f"named the patient on {named} line(s) from the script in the "
          f"reference")
    db.commit()
out = pathlib.Path(__file__).with_name(f"dd-register-filled-{stamp}.json")
out.write_text(json.dumps({"when": stamp, "written": written}), encoding="utf-8")
print(f"\nwrote {len(written)} register line(s); undo with")
print(f"  python -E fill_the_dd_register.py --undo \"{out}\"")
db.close()
