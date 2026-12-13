# -*- coding: utf-8 -*-
"""An invoice that belongs to no one shop still belongs to no one shop
after the server restarts.

WHY THIS GUARD EXISTS

`branches.ensure_backfilled` runs on every boot and gives every pre-branch row
a home. It finds the tables to fill by asking the models themselves:

    for mapper in Base.registry.mappers:
        if not hasattr(model, "branch_id"): continue
        ...update({model.branch_id: default_branch(db).id})

That sweep is deliberate and right for stock: a batch belonging to no branch is
stock that has vanished from the system while sitting on a shelf. It is exactly
wrong for a supplier invoice, where NULL is an ANSWER - the wholesaler's
monthly statement, the insurance premium, the accountant's fee, and every
invoice recorded before the column existed all belong to the group.

Adding `branch_id` to `SupplierInvoice` therefore enrolled every group-wide
bill in a sweep that would stamp it Central Avenue's on the first start after
the column shipped. Silently, at boot, with nothing on any screen looking
wrong and no way back to what was true - the original figures are overwritten,
not copied. `a-new-branch-column-enrols-the-boot-backfill` is the memory of
this trap; this is the guard that makes it stop being one.

WHY IT RUNS THE REAL BACKFILL

A guard that asserted `__branch_optional__ is True` would pass on a backfill
that never reads the attribute - which is the only failure that can actually
happen, since the attribute is a note to a function that has to choose to
honour it. `a-guard-on-a-proxy-is-not-a-guard`. So this boots the sweep.

WHAT IT PROVES

  * a supplier invoice with no branch still has none after the backfill;
  * an invoice that DOES name a shop is not moved;
  * and the sweep still works - a stock batch with no branch is filled, so a
    guard that passed by breaking the backfill altogether cannot go green.

Run: python qa/a-group-bill-survives-the-boot-backfill.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-group-bill-survives-the-backfill.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                              # noqa: E402
from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (Branch, Pharmacy, Product, StockBatch,       # noqa: E402
                        Supplier, SupplierInvoice)
from app.services import branches                                    # noqa: E402


def a_group_with_bills():
    """Two shops, a wholesaler, and three bills: one each and one the group's."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress (guard)")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)

    central = Branch(pharmacy_id=shop.id, code="CEN", name="Central Avenue",
                     is_default=True, active=True)
    chinamano = Branch(pharmacy_id=shop.id, code="CHI", name="Chinamano",
                       is_default=False, active=True)
    db.add_all([central, chinamano])
    db.commit()

    wholesaler = Supplier(pharmacy_id=shop.id, name="A wholesaler")
    product = Product(pharmacy_id=shop.id, name="A medicine", stock_code="GUARD-1")
    db.add_all([wholesaler, product])
    db.commit()

    bills = {}
    for tag, branch_id in (("theirs", chinamano.id), ("group", None)):
        bill = SupplierInvoice(
            pharmacy_id=shop.id, supplier_id=wholesaler.id,
            invoice_number=f"INV-{tag}", invoice_date=date.today(),
            total=100.0, status="unmatched", branch_id=branch_id)
        db.add(bill)
        bills[tag] = bill

    # The control: a batch with no branch. If the sweep stops working
    # altogether, this is what notices.
    homeless_stock = StockBatch(pharmacy_id=shop.id, product_id=product.id,
                                batch_number="GUARD-B1", quantity_remaining=5,
                                branch_id=None)
    db.add(homeless_stock)
    db.commit()
    return db, bills, homeless_stock, chinamano.id


def faults() -> list[str]:
    bad: list[str] = []
    db, bills, stock, chinamano_id = a_group_with_bills()

    with tenancy.unscoped():
        branches.ensure_backfilled(db)

    for bill in bills.values():
        db.refresh(bill)
    db.refresh(stock)

    # 1. THE HEADLINE. A bill belonging to the group still does.
    if bills["group"].branch_id is not None:
        bad.append(
            f"a supplier invoice with no branch was stamped with branch "
            f"{bills['group'].branch_id} by the boot backfill. Every "
            f"group-wide bill - the wholesaler's statement, the insurance "
            f"premium, every invoice recorded before the column existed - is "
            f"now one shop's, and the figures it was keyed from are gone.")

    # 2. A bill that names a shop is not moved to another one.
    if bills["theirs"].branch_id != chinamano_id:
        bad.append(
            f"an invoice billed to Chinamano (branch {chinamano_id}) came back "
            f"as branch {bills['theirs'].branch_id} after the backfill")

    # 3. THE SWEEP STILL SWEEPS. Without this, deleting the backfill passes.
    if stock.branch_id is None:
        bad.append(
            "a stock batch with no branch was left with none, so the backfill "
            "is not running at all - this guard would pass on a product that "
            "had lost the feature entirely")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  a group-wide bill survives the boot backfill, a branch's bill "
          "stays where it was, and homeless stock is still given a home")
    return 0


def plant() -> int:
    """Take away the opt-out, which is how the column would have shipped."""
    target = ROOT / "backend" / "app" / "services" / "branches.py"
    src = target.read_text(encoding="utf-8")
    anchor = '        if getattr(model, "__branch_optional__", False):\n            continue\n'
    if anchor not in src:
        print("FAIL  could not plant: ensure_backfilled no longer honours "
              "__branch_optional__, so plant mode is testing nothing")
        return 1
    target.write_text(src.replace(anchor, "", 1), encoding="utf-8")
    try:
        # IN A FRESH PROCESS: this one has imported `branches` already, and a
        # rewritten module that is never re-read tests nothing at all.
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the boot backfill branded a "
              "group-wide invoice with the default branch")
        for line in said.splitlines():
            if line.strip().startswith("-"):
                print("     ", line.strip()[:150])
        return 0
    print("FAIL  planted fault NOT caught - this guard does not check what it "
          "claims. It said:\n" + said[:800])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
