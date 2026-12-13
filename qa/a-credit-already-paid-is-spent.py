# -*- coding: utf-8 -*-
"""Money an account already paid settles its next bill, and no drawer moves.

WHY THIS GUARD EXISTS

"Money already paid is spent on the next bill, and no drawer moves" added one
line to the on-account path in `pos_router`:

    account_collect.apply_credit(db, account.id)

and put it UNDER a `return` that phase 1 had already written. The whole of that
change was therefore unreachable. Nothing failed, nothing was logged and no
test went red, because dead code does not complain - it simply never runs. An
account that handed over 200 against 160 owed kept 40 sitting on it, the next
50 bill showed 50 owed, and the pharmacy chased a customer for money it was
already holding. Found on 13 December 2026 by reading the handler while
looking for something else.

WHY IT CALLS THE HANDLER INSTEAD OF READING THE FILE

Grepping for the line would have passed on the broken code: the line was there,
correctly spelled, in the right function. Only the ORDER was wrong, and order
is not something a text search can see. The lesson is
`a-guard-on-a-proxy-is-not-a-guard`: a rule tested by looking at its source
froze the opposite bug once already. So this builds a shop, puts credit on an
account, rings a sale on it through `pos_router._settle` itself, and asks the
account what it owes afterwards.

WHAT IT PROVES

  * credit sitting on an account is spent on a bill put on that account, so
    the balance afterwards is the bill MINUS what was already paid;
  * the sale is left unpaid and stamped to the account, because nobody paid
    at the till - a sale that settled itself would write the debt off in the
    act of creating it;
  * and credit is never spent beyond itself: an account with less credit than
    the bill is left owing the difference, not a negative figure.

Run: python qa/a-credit-already-paid-is-spent.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-credit-already-paid-is-spent.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                          # noqa: E402
from app.database import Base, engine, job_session               # noqa: E402
from app.models import CreditAccount, Pharmacy, Sale, User       # noqa: E402
from app.services import account_collect                         # noqa: E402


def a_shop_with_an_account_in_credit(paid: float, tag: str = "a"):
    """A shop, a till user, and an account that has handed over `paid`."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name=f"Borrowdale Pharmacy {tag}")
        db.add(shop)
        db.commit()                     # job_session does not commit for us
        tenancy.set_current_pharmacy(shop.id)
        # Unique per shop: `users.username` and `credit_accounts.
        # account_number` are unique across the whole database, so a
        # second fixture reusing either collides rather than tests.
        user = User(pharmacy_id=shop.id, username=f"tillie-{tag}",
                    password_hash="x", role="cashier", full_name="Tillie M")
        acct = CreditAccount(pharmacy_id=shop.id, name="Mavis Chikafu",
                             account_number=f"ACC-{tag}", credit_limit=0.0,
                             active=True)
        db.add_all([user, acct])
        db.commit()
        # THE MONEY ARRIVES THE ORDINARY WAY, not by poking a column. A
        # payment with no bill to clear is exactly what leaves credit behind,
        # and `take` is the only thing that writes the unallocated figure
        # `apply_credit` later looks for.
        account_collect.take(db, account=acct, amount=paid,
                             currency_code="USD", method="cash",
                             notes="Paid in advance.", taken_by_id=user.id)
        db.commit()
        return db, shop.id, user, acct.id


def still_owing(db, account_id: int) -> float:
    """What this account's open bills still want, asked of the service."""
    return round(sum(owed for _s, owed
                     in account_collect.open_bills(db, account_id)), 2)


def a_bill_put_on_the_account(db, shop_id, user, acct_id, number, total):
    """Ring a sale up on the account through the handler itself."""
    from app.routers import pos_router
    sale = Sale(pharmacy_id=shop_id, sale_number=number, total=total,
                account_id=acct_id, status="pending")
    db.add(sale)
    db.commit()
    # THE HANDLER, NOT A COPY OF IT. The fault this guards was an ORDER of
    # two statements inside this function; anything that re-implements the
    # path would re-implement it in the right order and prove nothing.
    pos_router._settle_payment(db, sale, "account", 0.0, 0, user)
    db.commit()
    db.refresh(sale)
    return sale


def faults() -> list[str]:
    bad: list[str] = []

    # ------------------------------------------------------------------
    # 1. CREDIT IS SPENT. 60 already paid, a 100 bill, 40 left to want.
    # ------------------------------------------------------------------
    db, shop_id, user, acct_id = a_shop_with_an_account_in_credit(60.0)
    sale = a_bill_put_on_the_account(db, shop_id, user, acct_id, "INV-1", 100.0)
    after = still_owing(db, acct_id)
    if abs(after - 40.0) > 0.005:
        bad.append(f"an account holding 60 in credit, billed 100, should be "
                   f"asked for 40 and is being asked for {after}. The money "
                   f"it had already handed over was not spent on the bill.")

    # 2. NOBODY PAID AT THE TILL. A sale that settles itself writes the debt
    #    off in the act of creating it.
    if (sale.status or "") == "paid":
        bad.append("the sale was marked paid, so the debt was written off in "
                   "the act of creating it")
    if sale.account_id != acct_id:
        bad.append("the sale was not stamped to the account it was billed to")
    if not sale.transferred_at:
        bad.append("the sale was not stamped as transferred to the account, "
                   "which is what the aged analysis reads")

    # 3. CREDIT IS NEVER SPENT BEYOND ITSELF.
    db2, shop2, user2, acct2 = a_shop_with_an_account_in_credit(10.0, "b")
    a_bill_put_on_the_account(db2, shop2, user2, acct2, "INV-2", 100.0)
    left = still_owing(db2, acct2)
    if abs(left - 90.0) > 0.005:
        bad.append(f"an account holding 10 in credit, billed 100, should be "
                   f"asked for 90 and is being asked for {left}")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  credit already paid is spent on the next bill, the sale stays "
          "unpaid, and no credit is spent beyond itself")
    return 0


def plant() -> int:
    """Put the `return` back above the call, which is how it shipped."""
    target = ROOT / "backend" / "app" / "routers" / "pos_router.py"
    src = target.read_text(encoding="utf-8")
    anchor = "        account_collect.apply_credit(db, account.id)\n        return"
    if anchor not in src:
        print("FAIL  could not plant: the on-account path no longer ends with "
              "apply_credit then return, so plant mode is testing nothing")
        return 1
    broken = src.replace(
        anchor, "        return\n        account_collect.apply_credit(db, account.id)", 1)
    # IN A FRESH PROCESS. This one has imported `pos_router` already, and a
    # rewritten module that is never re-read tests nothing at all.
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: credit sitting on the account was "
              "not spent on the bill put on it")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1800:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
