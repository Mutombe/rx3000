"""Does a cash-up account for this drawer, or for everything that moved?

A cash-up is an accusation. It says a named person is over or short by a named
amount, it is kept, and "which till is repeatedly short on a Friday" is meant
to be answerable from it. All of that depends on one thing: the figure has to
be about the money that passed through THAT drawer.

Every figure on the sheet was read off the clock — sales, petty cash, voids,
each one selected by `created_at` between the shift opening and closing. That
is the right answer in a shop with one drawer, and in Care Xpress Southerton
there are six cashiers and one manager, which means two drawers open for most
of the day. With two open:

  * till 1 counts its own 300 and is told to expect 300 plus till 2's 500;
  * sixty paid out of till 2 to the window cleaner makes till 1 sixty short;
  * till 2's voids appear on till 1's sheet as the explanation for an over
    that belongs to somebody else.

Each of those hands a cashier a variance that is not theirs, and the first
thing a shop does with a variance nobody can explain is stop reading them.

There is a second half to it. A sale rung up with no drawer open carried no
drawer, so the cash went into a real till and landed on the count of whoever
else was trading. The person who forgot was never the person who came up
short. The counter now refuses to take money from a customer without a drawer
open in the operator's name, and what little arrives without one anyway — an
import, a till on an older release, a sale taken offline into a drawer since
closed — is reported on its own line instead of being charged to a neighbour.

Nothing here goes through the API. The scenario is built directly and rolled
back, so it can be run against any database without leaving a shift, a payout
or a sale behind.

    python qa/one-drawer-one-count.py
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from app.database import SessionLocal                          # noqa: E402
from app import tenancy                                        # noqa: E402
from app.models import (Patient, PettyCash, Product, Sale,      # noqa: E402
                        SaleItem, Shift, User)
from app.services import cashup, till_report               # noqa: E402

#: What each drawer takes in cash, and what it must be asked to account for.
TILL_1_TOOK = 300.0
TILL_2_TOOK = 500.0
#: Paid out of till 2, to somebody standing at till 2.
PAID_OUT_OF_TILL_2 = -60.0
#: Voided on till 2 after the cash was taken, which is what leaves a drawer over.
VOIDED_ON_TILL_2 = 45.0
#: Rung up by somebody who never opened a drawer at all.
WITH_NO_DRAWER = 75.0
FLOAT = 100.0


def main() -> int:
    tenancy.set_current_pharmacy(1)
    db = SessionLocal()
    tenancy.stamp(db)
    failures: list[str] = []

    def check(ok: bool, said: str, wrong: str = "") -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {said}")
        if not ok:
            failures.append(wrong or said)

    try:
        staff = db.query(User).limit(2).all()
        patient = db.query(Patient).first()
        product = db.query(Product).filter(Product.unit_price > 0).first()
        if len(staff) < 2 or not (patient and product):
            print("FAIL: this database has no two users, patient and priced "
                  "product to build two tills from")
            return 2
        one, two = staff[0], staff[1]
        now = datetime.utcnow()

        # Two drawers, open at the same time, in the same shop. Till 2 opened
        # later and is still open, which is the ordinary mid-afternoon state.
        till1 = Shift(user_id=one.id, opened_at=now - timedelta(hours=4),
                      opening_float=FLOAT, till_no="QA-1", pharmacy_id=1)
        till2 = Shift(user_id=two.id, opened_at=now - timedelta(hours=2),
                      opening_float=FLOAT, till_no="QA-2", pharmacy_id=1)
        db.add_all([till1, till2])
        db.flush()

        def sale(number: str, amount: float, shift: Shift | None,
                 status: str = "paid", minutes: int = 30) -> Sale:
            row = Sale(sale_number=number, patient_id=patient.id,
                       subtotal=amount, total=amount, payment_method="cash",
                       amount_tendered=amount, status=status,
                       created_at=now - timedelta(minutes=minutes),
                       shift_id=shift.id if shift else None, pharmacy_id=1)
            db.add(row)
            db.flush()
            db.add(SaleItem(sale_id=row.id, product_id=product.id,
                            description=product.name, quantity=1,
                            unit_price=amount, line_total=amount, vat_rate=0.15))
            return row

        sale("QA-DRAWER-1", TILL_1_TOOK, till1)
        sale("QA-DRAWER-2", TILL_2_TOOK, till2)
        sale("QA-DRAWER-NONE", WITH_NO_DRAWER, None)
        sale("QA-DRAWER-2-VOID", VOIDED_ON_TILL_2, till2, status="void",
             minutes=20)
        db.add(PettyCash(shift_id=till2.id, amount=PAID_OUT_OF_TILL_2,
                         currency_code="USD", category="cleaning",
                         description="window cleaner, paid at till 2",
                         user_id=two.id, created_at=now - timedelta(minutes=10),
                         pharmacy_id=1))
        db.flush()

        print("\ntwo drawers open at once, in one shop")
        print(f"  till 1 took {TILL_1_TOOK:.2f} in cash")
        print(f"  till 2 took {TILL_2_TOOK:.2f} in cash, paid "
              f"{abs(PAID_OUT_OF_TILL_2):.2f} out, and voided "
              f"{VOIDED_ON_TILL_2:.2f} after taking it")
        print(f"  and {WITH_NO_DRAWER:.2f} was rung up with no drawer open\n")

        cash1 = round(cashup.system_totals(db, till1).get("cash", 0.0), 2)
        cash2 = round(cashup.system_totals(db, till2).get("cash", 0.0), 2)
        check(cash1 == TILL_1_TOOK,
              f"till 1 is asked to account for its own {cash1:.2f}",
              f"till 1 is asked for {cash1:.2f} when it took {TILL_1_TOOK:.2f}")
        check(cash2 == TILL_2_TOOK,
              f"till 2 is asked to account for its own {cash2:.2f}",
              f"till 2 is asked for {cash2:.2f} when it took {TILL_2_TOOK:.2f}")

        petty1 = cashup.petty_cash_total(db, till1)
        petty2 = cashup.petty_cash_total(db, till2)
        check(petty1 == 0.0,
              "a payout made at till 2 does not make till 1 short",
              f"till 1 carries {petty1:.2f} of petty cash paid out of till 2")
        check(petty2 == PAID_OUT_OF_TILL_2,
              f"and till 2 carries it, at {petty2:.2f}",
              f"till 2 carries {petty2:.2f} rather than {PAID_OUT_OF_TILL_2:.2f}")

        sheet1 = cashup.reconcile(db, till1, {"cash": TILL_1_TOOK + FLOAT})
        sheet2 = cashup.reconcile(db, till2, {"cash": TILL_2_TOOK + FLOAT})
        check(sheet1["cash_variance"] == 0.0,
              "a till 1 drawer counted to the penny reads no variance",
              f"a correct count on till 1 reads {sheet1['cash_variance']:.2f}")
        check(sheet1["void_count"] == 0 and sheet2["void_count"] == 1,
              "the void raised on till 2 is on till 2's sheet and nobody "
              "else's",
              f"till 1 shows {sheet1['void_count']} void(s) and till 2 "
              f"{sheet2['void_count']}")

        # The sheet is not the only screen that totals a drawer. A supervisor
        # reads the Z report beside it, and two screens disagreeing about one
        # drawer is worse than either being wrong on its own.
        print("\nand the Z report agrees with the sheet")
        z1 = till_report.read(db, till1.id, kind="z") or {}
        z2 = till_report.read(db, till2.id, kind="z") or {}
        def sold(read: dict) -> int:
            return sum(int(b.get("sales") or 0) for b in (read.get("books") or []))

        check(sold(z1) == 1 and sold(z2) == 1,
              f"each read counts its own documents ({sold(z1)} and {sold(z2)}, "
              f"the void on its own line rather than in the takings)",
              f"the Z reads count {sold(z1)} and {sold(z2)} documents")
        check(z1.get("voided", {}).get("count") == 0
              and z2.get("voided", {}).get("count") == 1,
              "and the void is counted on till 2's read, not on till 1's",
              f"till 1's read shows {z1.get('voided')} and till 2's "
              f"{z2.get('voided')}")
        zcash = round(sum(float(b.get("cash") or 0)
                          for b in (z1.get("books") or [])), 2)
        check(zcash == TILL_1_TOOK,
              f"and till 1's Z report says the same {zcash:.2f} its sheet does",
              f"till 1's Z report says {zcash:.2f} where its sheet says "
              f"{TILL_1_TOOK:.2f}")

        print("\nand the money that was rung up on no drawer")
        loose = sheet1["no_drawer"]
        check(loose["cash"] == WITH_NO_DRAWER and loose["sales"] == 1,
              f"is reported, at {loose['cash']:.2f} over {loose['sales']} "
              f"sale(s)",
              f"the no-drawer line reads {loose['cash']:.2f} over "
              f"{loose['sales']} sale(s), not {WITH_NO_DRAWER:.2f} over 1")
        check(round(sheet1["expected_cash"], 2) == round(TILL_1_TOOK + FLOAT, 2),
              "and is kept out of what till 1 is told to hold, because no "
              "count can be measured against it",
              f"till 1 is told to hold {sheet1['expected_cash']:.2f} rather "
              f"than {TILL_1_TOOK + FLOAT:.2f}")

        print()
        if failures:
            print("a cash-up is accusing the wrong drawer:")
            for f in failures:
                print(f"  - {f}")
            return 1
        print("a cash-up accounts for its own drawer, and says what it cannot "
              "account for")
        return 0
    finally:
        # Nothing written. A guard that leaves a shift on a real database puts
        # a fictional variance in front of a manager.
        db.rollback()
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
