# -*- coding: utf-8 -*-
"""Two mis-keyed quantities at the Chinamano till, corrected in place.

WHAT THESE ARE, AND WHY NOT A RETURN

Neither customer is owed anything. The quantity was wrong when the bill was
keyed, the customer took and paid for the right goods, and only the record is
wrong. `services/returns.py` is the right tool when goods come BACK - it
records a refund, which is a later event and leaves the original bill standing
as history. Used here it would invent a refund that never happened and claim
money left the drawer.

So the bill is corrected to what actually occurred, and the goods that never
left the shop go back into stock - to the batch they were drawn from, so they
keep their expiry date.

  INV261100382  Rutendo Chiwunze   4 ovulation kits keyed, 3 sold
                total 57.00 -> 48.00, change 43.00 -> 52.00, 1 kit back

  INV261100375  Milana Kurotwi     ONE sale settled TWICE, 0.9s apart
                a duplicate "kids small car" line, a second stock movement
                and a second tender pair. The sale's own totals
                (18.26 + 2.74 = 21.00) are already right for one car; the
                lines added to 26.00 and the stock was short by one car.
                Duplicate line and duplicate tender pair removed,
                change 40.00 -> 19.00, 1 car back.

THE SECOND ONE IS A BUG, NOT A MISTAKE. Two settles of the same sale were
accepted 0.9 seconds apart and each one appended lines, moved stock and wrote
tenders. `Sale.client_ref` exists and was NULL on both, which is where an
idempotency key belongs. Reported separately; this script only repairs the
damage.

SAFE TO CORRECT THE TAKINGS: shift 88 is open and `counted_at` is NULL, so
nobody has counted this drawer yet and no cash-up is being rewritten behind
anybody's back.

    python -E backend/scripts/correct_chinamano_billing.py
    python -E backend/scripts/correct_chinamano_billing.py --write --record r.json
    python -E backend/scripts/correct_chinamano_billing.py --undo r.json
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

#: The live pharmacy. Chinamano is branch 6 of Care Xpress, pharmacy 5.
PHARMACY = 5
#: Nyaradzo Sandalamu, who took both payments and is correcting them.
ACTING_USER = 63


def _connect() -> None:
    """DATABASE_URL before the app is imported, never after."""
    if os.environ.get("DATABASE_URL"):
        return
    env = (BACKEND / ".env").read_text(encoding="utf-8")
    found = re.search(r"^SEED_TARGET_URL=(.+)$", env, re.M)
    if not found:
        raise SystemExit("SEED_TARGET_URL is not in backend/.env")
    os.environ["DATABASE_URL"] = re.sub(
        r"^postgresql(\+\w+)?://", "postgresql+psycopg2://",
        found.group(1).strip())


def vat_of(line_total: float, rate: float) -> float:
    """The VAT inside a VAT-INCLUSIVE line, rounded as the till rounds it.

    PER LINE, NOT ON THE TOTAL. Checked against both sales as they stand:
    6.00 + 15.00 + 36.00 at 15% gives 0.78 + 1.96 + 4.70 = 7.44, which is the
    stored `vat_amount` exactly, where rounding the 57.00 in one go gives
    7.43. Kurotwi's 16.00 + 5.00 gives 2.09 + 0.65 = 2.74, also exact. So the
    till rounds each line and sums, and this has to do the same or every
    corrected sale would be a cent out and look like a different fault.
    """
    return round(line_total * rate / (1.0 + rate), 2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true",
                        help="apply the corrections")
    parser.add_argument("--record", default="",
                        help="where to write the before-state, for --undo")
    parser.add_argument("--undo", default="",
                        help="put back exactly what a --record names")
    args = parser.parse_args()

    if args.write and not args.record:
        raise SystemExit("--write needs --record: a correction to money "
                         "records that cannot be put back is not one to make.")

    _connect()
    from app import branch_scope, tenancy
    from app.database import job_session
    from app.models import BatchAllocation, Sale, SaleItem, SaleTender
    from app.services import returns

    if args.undo:
        return undo(Path(args.undo), job_session, tenancy, branch_scope,
                    Sale, SaleItem, SaleTender)

    before: dict = {"at": datetime.utcnow().isoformat(), "sales": {}}

    with tenancy.unscoped(), branch_scope.every_branch():
        with job_session() as db:
            tenancy.set_current_pharmacy(PHARMACY)

            # ---------------------------------------------------------------
            # 1. Rutendo: one kit too many on the bill.
            # ---------------------------------------------------------------
            sale = (db.query(Sale)
                    .filter(Sale.sale_number == "INV261100382").first())
            if sale is None:
                raise SystemExit("INV261100382 is not there.")
            kit = next((i for i in sale.items
                        if "OVULATION" in (i.description or "").upper()), None)
            if kit is None:
                raise SystemExit("INV261100382 has no ovulation kit line.")
            if int(kit.quantity or 0) != 4:
                print(f"  SKIP Rutendo: the kit line is already "
                      f"{kit.quantity}, not 4. Nothing done.")
                rutendo = None
            else:
                her_tenders = (db.query(SaleTender)
                               .filter(SaleTender.sale_id == sale.id)
                               .order_by(SaleTender.id).all())
                rutendo = plan_rutendo(sale, kit, vat_of, her_tenders)
                before["sales"]["INV261100382"] = rutendo["before"]
                show("INV261100382  Rutendo Chiwunze", rutendo)

            # ---------------------------------------------------------------
            # 2. Kurotwi: the same sale settled twice.
            # ---------------------------------------------------------------
            twice = (db.query(Sale)
                     .filter(Sale.sale_number == "INV261100375").first())
            if twice is None:
                raise SystemExit("INV261100375 is not there.")
            cars = [i for i in twice.items
                    if "kids small car" in (i.description or "").lower()]
            tenders = (db.query(SaleTender)
                       .filter(SaleTender.sale_id == twice.id)
                       .order_by(SaleTender.id).all())
            if len(cars) != 2 or len(tenders) != 4:
                print(f"  SKIP Kurotwi: expected 2 car lines and 4 tenders, "
                      f"found {len(cars)} and {len(tenders)}. Nothing done.")
                kurotwi = None
            else:
                kurotwi = plan_kurotwi(twice, cars, tenders, vat_of)
                before["sales"]["INV261100375"] = kurotwi["before"]
                show("INV261100375  Milana Kurotwi", kurotwi)

            if not args.write:
                print("\nNothing written. Add --write --record <file> to "
                      "apply it.")
                return 0

            # ---------------- the writes ----------------------------------
            if rutendo:
                apply_rutendo(db, sale, kit, rutendo, returns, ACTING_USER,
                              her_tenders)
            if kurotwi:
                apply_kurotwi(db, twice, cars, tenders, kurotwi, returns,
                              BatchAllocation, ACTING_USER)

            # COMMIT, EXPLICITLY.
            #
            # `job_session()` returns a plain Session, not a context manager
            # of its own. `Session.__exit__` closes; it does not commit. So
            # `with job_session() as db:` around writes discards every one of
            # them on the way out - while each step prints that it succeeded.
            # This script said "done: INV261100382 is now 48.0" and changed
            # nothing at all, and only reading the rows back afterwards showed
            # it. Anything that writes through `job_session` has to say so
            # here.
            db.commit()

            Path(args.record).write_text(
                json.dumps(before, indent=2, default=str), encoding="utf-8")
            print(f"\nWritten and committed. Before-state in {args.record}")
    return 0


def plan_rutendo(sale, kit, vat_of, tenders) -> dict:
    """4 kits -> 3. The customer tendered 100 and should have had 52 back."""
    unit = float(kit.unit_price or 0.0)
    new_line = round(unit * 3, 2)
    lines = [(i.id, float(i.line_total or 0.0) if i.id != kit.id else new_line,
              float(i.vat_rate or 0.0)) for i in sale.items]
    total = round(sum(l[1] for l in lines), 2)
    vat = round(sum(vat_of(l[1], l[2]) for l in lines), 2)
    return {
        "before": {
            "total": sale.total, "subtotal": sale.subtotal,
            "vat_amount": sale.vat_amount, "change_due": sale.change_due,
            "items": {str(kit.id): {"quantity": kit.quantity,
                                    "line_total": kit.line_total}},
            "tenders": {str(t.id): {"amount": t.amount,
                                    "amount_in_base": t.amount_in_base}
                        for t in tenders if t.is_change},
            "deleted_items": [], "deleted_tenders": [],
        },
        "kit_id": kit.id, "new_kit_quantity": 3, "new_kit_line": new_line,
        "total": total, "vat": vat, "subtotal": round(total - vat, 2),
        "change": round(float(sale.amount_tendered or 0.0) - total, 2),
        "stock_back": 1,
        "says": [
            f"kit line {kit.quantity} -> 3, {kit.line_total} -> {new_line}",
            f"total {sale.total} -> {total}",
            f"VAT {sale.vat_amount} -> {vat}, "
            f"subtotal {sale.subtotal} -> {round(total - vat, 2)}",
            f"change {sale.change_due} -> "
            f"{round(float(sale.amount_tendered or 0.0) - total, 2)}",
            "1 ovulation kit back to its batch (stock is at 0, goes to 1)",
        ],
    }


def plan_kurotwi(sale, cars, tenders, vat_of) -> dict:
    """The second settle, removed. The totals are already right."""
    drop_item = max(cars, key=lambda i: i.id)
    # The duplicate pair is the LATER pair: tenders arrive two at a time, a
    # payment and its change, so the two highest ids are the second settle.
    drop_tenders = tenders[2:]
    keep = [i for i in sale.items if i.id != drop_item.id]
    total = round(sum(float(i.line_total or 0.0) for i in keep), 2)
    vat = round(sum(vat_of(float(i.line_total or 0.0),
                           float(i.vat_rate or 0.0)) for i in keep), 2)
    return {
        "before": {
            "total": sale.total, "subtotal": sale.subtotal,
            "vat_amount": sale.vat_amount, "change_due": sale.change_due,
            "items": {},
            "deleted_items": [{"id": i.id, "sale_id": i.sale_id,
                               "product_id": i.product_id,
                               "description": i.description,
                               "quantity": i.quantity,
                               "unit_price": i.unit_price,
                               "vat_rate": i.vat_rate,
                               "line_total": i.line_total}
                              for i in [drop_item]],
            "deleted_tenders": [{"id": t.id, "sale_id": t.sale_id,
                                 "method": t.method, "amount": t.amount,
                                 "currency_code": t.currency_code,
                                 "amount_in_base": t.amount_in_base,
                                 "is_change": t.is_change,
                                 "shift_id": t.shift_id}
                                for t in drop_tenders],
            "tenders": {},
        },
        "drop_item": drop_item.id,
        "drop_tenders": [t.id for t in drop_tenders],
        "total": total, "vat": vat, "subtotal": round(total - vat, 2),
        "change": round(float(sale.amount_tendered or 0.0) - total, 2),
        "stock_back": 1,
        "says": [
            f"duplicate line {drop_item.id} ({drop_item.description}, "
            f"{drop_item.line_total}) removed",
            f"duplicate tender pair removed: "
            + ", ".join(f"{t.amount}" for t in drop_tenders),
            f"total stays {sale.total} (it was already right); lines now "
            f"add to {total}",
            f"change {sale.change_due} -> "
            f"{round(float(sale.amount_tendered or 0.0) - total, 2)}",
            "1 kids small car back to its batch",
        ],
    }


def show(title: str, plan: dict) -> None:
    print(f"\n{title}")
    for line in plan["says"]:
        print(f"    {line}")


def apply_rutendo(db, sale, kit, plan, returns, user_id, tenders) -> None:
    reference = f"CORRECTION {sale.sale_number}"
    # The kit that never left the shop goes back to its own batch FIRST,
    # while the line still has its allocations to put it back into.
    returns._restore(db, kit.product, kit, plan["stock_back"], user_id,
                     reference)
    kit.quantity = plan["new_kit_quantity"]
    kit.line_total = plan["new_kit_line"]
    sale.total = plan["total"]
    sale.vat_amount = plan["vat"]
    sale.subtotal = plan["subtotal"]
    sale.change_due = plan["change"]
    # THE CHANGE ROW IN THE DRAWER TOO.
    #
    # `amount_tendered` and `change_due` on the sale are what the receipt
    # said; the SaleTender rows are what the drawer is reckoned from, and
    # `takings-live-in-two-places` is the fault that comes of correcting one
    # and not the other. She handed over 100 and should have had 52 back, so
    # the change row goes from -43.00 to -52.00 and the shift's cash is 9.00
    # lighter - which is the whole point of the correction.
    change = next((t for t in tenders if t.is_change), None)
    if change is not None:
        change.amount = -abs(plan["change"])
        if getattr(change, "amount_in_base", None) is not None:
            change.amount_in_base = -abs(plan["change"])
    print(f"  done: {sale.sale_number} is now {sale.total}")


def apply_kurotwi(db, sale, cars, tenders, plan, returns, BatchAllocation,
                  user_id) -> None:
    reference = f"CORRECTION {sale.sale_number}"
    drop = next(i for i in cars if i.id == plan["drop_item"])
    returns._restore(db, drop.product, drop, plan["stock_back"], user_id,
                     reference)
    # Any allocation `_restore` did not consume would be orphaned by the
    # delete below, so it goes explicitly.
    for left in (db.query(BatchAllocation)
                 .filter(BatchAllocation.sale_item_id == drop.id).all()):
        db.delete(left)
    for tender in tenders:
        if tender.id in plan["drop_tenders"]:
            db.delete(tender)
    db.delete(drop)
    sale.change_due = plan["change"]
    print(f"  done: {sale.sale_number} keeps {sale.total}, lines now "
          f"{plan['total']}")


def undo(path, job_session, tenancy, branch_scope, Sale, SaleItem,
         SaleTender) -> int:
    record = json.loads(path.read_text(encoding="utf-8"))
    with tenancy.unscoped(), branch_scope.every_branch():
        with job_session() as db:
            tenancy.set_current_pharmacy(PHARMACY)
            for number, was in record["sales"].items():
                sale = (db.query(Sale)
                        .filter(Sale.sale_number == number).first())
                if sale is None:
                    print(f"  {number}: gone, cannot be put back")
                    continue
                for field in ("total", "subtotal", "vat_amount", "change_due"):
                    setattr(sale, field, was[field])
                for tender_id, fields in (was.get("tenders") or {}).items():
                    row = db.get(SaleTender, int(tender_id))
                    if row is not None:
                        for field, value in fields.items():
                            setattr(row, field, value)
                for item_id, fields in (was.get("items") or {}).items():
                    item = db.get(SaleItem, int(item_id))
                    if item is not None:
                        for field, value in fields.items():
                            setattr(item, field, value)
                for row in was.get("deleted_items") or []:
                    db.add(SaleItem(**row))
                for row in was.get("deleted_tenders") or []:
                    db.add(SaleTender(**row))
                print(f"  {number}: put back")
            db.commit()
            print("\nNOTE: the stock movements are NOT undone. Putting a unit "
                  "back is a fact about the shelf; reversing it needs a "
                  "stock adjustment somebody signs for.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
