"""How many repeats cannot say how much, and what that reaches.

READ ONLY. Opens the hosted database, prints, writes nothing. Target from
`SEED_TARGET_URL` in backend/.env, read before `app.config` is imported.

WHY.

A repeat line loaded from a pharmacy's old system carries the medicine, the
patient and when it is next due. It does not always carry HOW MUCH: the export
had no such column, so `PrescriptionItem.quantity` is NULL on every line that
came in that way.

Three things then read that column and answer differently:

  * `/repeats/call-sheet` compared it to the shelf with no guard and threw a
    500 at the counter - which is what sent somebody looking.
  * two other endpoints wrote `(item.quantity or 0)`, so the shelf is compared
    against nothing, which is always enough, and the line reports as ready to
    supply. A crash is loud; this is the same fault silent.
  * dispensing one compares `supplied > item.quantity` with no guard at all.

So this counts them, says which of those an ordinary day actually reaches, and
is the figure any fix has to be judged against.

    python repeats_with_no_quantity.py
    python repeats_with_no_quantity.py --pharmacy 5
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from datetime import date, timedelta                          # noqa: E402

from app.database import SessionLocal                         # noqa: E402
from app.models import Prescription, PrescriptionItem         # noqa: E402
from app.tenancy import unscoped                              # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pharmacy", type=int, default=0)
    ap.add_argument("--within-days", type=int, default=14,
                    help="the call sheet's own horizon")
    ap.add_argument("--call-sheet", action="store_true",
                    help="call the endpoint itself and say what it answers")
    args = ap.parse_args()

    if args.call_sheet:
        _call_sheet(args)
        return

    today = date.today()
    horizon = today + timedelta(days=max(0, args.within_days))

    db = SessionLocal()
    try:
        with unscoped():
            def q():
                base = db.query(PrescriptionItem)
                if args.pharmacy:
                    base = (base.join(Prescription,
                                      Prescription.id
                                      == PrescriptionItem.prescription_id)
                            .filter(Prescription.pharmacy_id == args.pharmacy))
                return base

            total = q().count()
            blank = q().filter(PrescriptionItem.quantity.is_(None)).count()
            zero = q().filter(PrescriptionItem.quantity == 0).count()

            repeatable = q().filter(
                PrescriptionItem.next_repeat_date.isnot(None),
                PrescriptionItem.repeats_used
                < PrescriptionItem.repeats_allowed).count()
            repeatable_blank = q().filter(
                PrescriptionItem.next_repeat_date.isnot(None),
                PrescriptionItem.repeats_used
                < PrescriptionItem.repeats_allowed,
                PrescriptionItem.quantity.is_(None)).count()

            # What the call sheet itself would pick up today, which is the
            # difference between a fault that exists and a fault that fires.
            on_sheet = q().filter(
                PrescriptionItem.next_repeat_date.isnot(None),
                PrescriptionItem.next_repeat_date <= horizon,
                PrescriptionItem.repeats_used
                < PrescriptionItem.repeats_allowed).count()
            on_sheet_blank = q().filter(
                PrescriptionItem.next_repeat_date.isnot(None),
                PrescriptionItem.next_repeat_date <= horizon,
                PrescriptionItem.repeats_used
                < PrescriptionItem.repeats_allowed,
                PrescriptionItem.quantity.is_(None)).count()

        where = f"pharmacy {args.pharmacy}" if args.pharmacy else "every pharmacy"
        print(f"{where}, as at {today}\n")
        print(f"  script lines on file          {total:>8,}")
        print(f"    with no quantity            {blank:>8,}"
              f"   ({blank / total:.1%})" if total else "")
        print(f"    with a quantity of nought   {zero:>8,}")
        print()
        print(f"  live repeats                  {repeatable:>8,}")
        print(f"    with no quantity            {repeatable_blank:>8,}"
              + (f"   ({repeatable_blank / repeatable:.1%})"
                 if repeatable else ""))
        print()
        print(f"  on the call sheet today       {on_sheet:>8,}"
              f"   (due within {args.within_days} days)")
        print(f"    with no quantity            {on_sheet_blank:>8,}")
        print()
        if on_sheet_blank:
            print("  Every one of those is a line the call sheet cannot judge "
                  "against the shelf,")
            print("  and the line the page threw on.")
        else:
            print("  Nothing due would hit it today - which is not the same as "
                  "fixed.")
    finally:
        db.close()


def _call_sheet(args) -> None:
    """Ask the endpoint the counter opens, and read its answer.

    READ ONLY: `repeats_call_sheet` queries and returns. Called directly rather
    than over HTTP because the point is to prove the handler itself no longer
    throws on this pharmacy's own rows - not that a server is up.
    """
    from app.routers.dispensing_extras_router import repeats_call_sheet
    from app.tenancy import set_current_pharmacy

    db = SessionLocal()
    token = set_current_pharmacy(args.pharmacy or None)
    try:
        got = repeats_call_sheet(within_days=args.within_days, limit=200, db=db)
    except Exception as exc:                                   # noqa: BLE001
        print(f"  the call sheet still throws: {type(exc).__name__}: {exc}")
        raise SystemExit(1)
    finally:
        import contextvars  # noqa: F401
        db.close()

    print(f"the call sheet answered, for pharmacy {args.pharmacy or 'all'}\n")
    print(f"  due within {got['within_days']} days   {got['total_due']:>8,}")
    print(f"  overdue                 {got['overdue']:>8,}")
    print(f"  shown on the page       {got['count']:>8,}")
    print(f"  worth, due              {got['due_value']:>12,.2f}")
    print(f"  worth, overdue          {got['overdue_value']:>12,.2f}")
    print(f"  cannot be filled        {got['cannot_supply']:>8,}")
    print(f"  cannot be judged        {got['quantity_unknown']:>8,}"
          "   (the line does not say how many)")
    print(f"  worth, blocked          {got['blocked_value']:>12,.2f}")
    first = (got["items"] or [None])[0]
    if first:
        print(f"\n  first on the list: {first['product'] or 'no product'}, "
              f"due {first['due_on']}, "
              f"{'overdue' if first['overdue'] else 'not yet due'}")
        print(f"    can supply: {first['can_supply']!r}  -  "
              f"{first['supply_says']}")


if __name__ == "__main__":
    main()
