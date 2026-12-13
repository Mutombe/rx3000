# -*- coding: utf-8 -*-
"""Chinamano's creditors are Chinamano's; the wholesaler is still everyone's.

WHY THIS GUARD EXISTS

46 opening balances keyed off Chinamano's own age analysis were showing at
Central Avenue and Lobengula too, because a supplier invoice had no branch at
all. Asked for as "add a branch to suppliers so chinamano creditors sit under
chinamano".

THE BRANCH WENT ON THE BILL, NOT ON THE SUPPLIER, AND THAT IS THE WHOLE POINT.

One wholesaler delivers to all three shops. A supplier that BELONGED to
Chinamano would vanish from Lobengula's list the second Lobengula ordered from
them - and the ledger would then carry two half-pictures of one account. What
belongs to a place is the BILL. `payables.ageing` builds its supplier list out
of the invoices it can see, so scoping the invoice is all this takes, and
scoping the supplier would be a bug wearing the same clothes.

NULL IS THE GROUP, AND IT IS THE ORDINARY CASE

A wholesaler's monthly statement, an insurance premium, an accountant's fee,
and every invoice recorded before the column existed. The filter keeps NULL
rows at every branch for exactly that reason - the same rule that lets a
head-office debtor be billed anywhere.

WHAT IT PROVES

  * at Chinamano: Chinamano's bills and the group's, never Lobengula's;
  * the supplier is NOT scoped - a wholesaler billing only Lobengula is still
    findable from Chinamano, because the next order may come from there;
  * the whole-group view still sees all of it;
  * and a narrowed view does not claim to reconcile against the creditors
    control account, which carries no branch and never will.

Run: python qa/a-bill-belongs-to-a-shop-and-a-wholesaler-does-not.py [--plant]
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

SCRATCH = Path(tempfile.gettempdir()) / "a-bill-belongs-to-a-shop.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import branch_scope, tenancy                            # noqa: E402
from app.database import Base, SessionLocal, engine, job_session  # noqa: E402
from app.models import (Branch, Pharmacy, Supplier,              # noqa: E402
                        SupplierInvoice)
from app.services import payables                                # noqa: E402

branch_scope.install(SessionLocal)


def a_group_billed_three_ways():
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
    lobengula = Branch(pharmacy_id=shop.id, code="LOB", name="Lobengula",
                       is_default=False, active=True)
    db.add_all([central, chinamano, lobengula])
    db.commit()

    # One wholesaler billing Chinamano, another billing only Lobengula, and a
    # third whose bill is the group's.
    names = ("A wholesaler", "A Lobengula-only wholesaler", "The insurer")
    suppliers = [Supplier(pharmacy_id=shop.id, name=n) for n in names]
    db.add_all(suppliers)
    db.commit()

    plan = [(suppliers[0], chinamano.id, 100.0, "CHI-1"),
            (suppliers[1], lobengula.id, 250.0, "LOB-1"),
            (suppliers[2], None,         70.0,  "GRP-1")]
    for supplier, branch_id, total, number in plan:
        db.add(SupplierInvoice(
            pharmacy_id=shop.id, supplier_id=supplier.id,
            invoice_number=number, invoice_date=date.today(),
            due_date=date.today(), total=total, status="unmatched",
            branch_id=branch_id))
    db.commit()
    return db, shop, {"central": central.id, "chinamano": chinamano.id,
                      "lobengula": lobengula.id}, suppliers


def owed_at(db, branch_ids):
    """What the creditors screen shows with the top bar set to these shops."""
    token = branch_scope.set_visible_branches(
        None if branch_ids is None else frozenset(branch_ids))
    try:
        return payables.ageing(db)
    finally:
        branch_scope.reset_visible_branches(token)


def faults() -> list[str]:
    bad: list[str] = []
    db, shop, at, suppliers = a_group_billed_three_ways()

    # 1. AT CHINAMANO: its own bill plus the group's. Never Lobengula's.
    here = owed_at(db, [at["chinamano"]])
    total = round(here["total"], 2)
    if abs(total - 170.0) > 0.005:
        bad.append(
            f"Chinamano is owed {total}, expected 170.00 - its own 100.00 "
            f"plus the group's 70.00. Lobengula's 250.00 bill is {'IN' if total > 200 else 'not in'} "
            f"the figure.")
    # UPPER-CASED ON BOTH SIDES. `Supplier.name` is normalised on the way
    # in - the live rows read "CARE XPRESS", not "Care Xpress" - and a
    # case-sensitive comparison here fails against perfectly correct code,
    # which is exactly what it did on the first run of this guard.
    shown = {(row["supplier"] or "").upper() for row in here["suppliers"]}
    if "A LOBENGULA-ONLY WHOLESALER" in shown:
        bad.append("Lobengula's creditor is listed on Chinamano's screen")
    if "THE INSURER" not in shown:
        bad.append("the group's own bill vanished from the branch view, so a "
                   "premium nobody's shop owns is owed by nobody")

    # 2. THE SUPPLIER IS NOT SCOPED. The next order may come from here.
    token = branch_scope.set_visible_branches(frozenset([at["chinamano"]]))
    try:
        reachable = {(s.name or "").upper() for s in db.query(Supplier).all()}
    finally:
        branch_scope.reset_visible_branches(token)
    if "A LOBENGULA-ONLY WHOLESALER" not in reachable:
        bad.append(
            "a wholesaler that has only ever billed Lobengula cannot be found "
            "from Chinamano. A supplier serves the group; putting the branch "
            "on the SUPPLIER rather than the BILL is the bug this guards.")

    # 3. THE WHOLE GROUP STILL SEES ALL OF IT.
    everywhere = owed_at(db, None)
    if abs(round(everywhere["total"], 2) - 420.0) > 0.005:
        bad.append(f"the group view is owed {everywhere['total']}, expected "
                   f"420.00 - all three bills")

    # 4. A NARROWED VIEW DOES NOT CLAIM TO RECONCILE.
    if not here.get("control_is_group_wide"):
        bad.append(
            "a branch view did not say its control account is the group's, so "
            "the screen subtracts one shop's invoices from every shop's ledger "
            "and reports the rest as stock received with no invoice against it")
    if abs(round(here.get("difference", 0.0), 2)) > 0.005:
        bad.append(f"a branch view reported a difference of "
                   f"{here['difference']} against a control account that "
                   f"counts a different set of bills")
    if everywhere.get("control_is_group_wide"):
        bad.append("the whole-group view wrongly withheld the reconciliation, "
                   "so the one check that finds unbilled stock is never shown")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  a bill belongs to the shop it billed, a wholesaler belongs to "
          "the group, and a branch view does not fake a reconciliation")
    return 0


def plant() -> int:
    """Take the invoice back out of the branch filter's list."""
    target = ROOT / "backend" / "app" / "branch_scope.py"
    src = target.read_text(encoding="utf-8")
    anchor = '        "SupplierInvoice",\n'
    if anchor not in src:
        print("FAIL  could not plant: SupplierInvoice is no longer in "
              "branch_scoped_models, so plant mode is testing nothing")
        return 1
    target.write_text(src.replace(anchor, "", 1), encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: every shop was shown every shop's "
              "creditors again")
        for line in said.splitlines():
            if line.strip().startswith("-"):
                print("     ", line.strip()[:140])
        return 0
    print("FAIL  planted fault NOT caught - this guard does not check what it "
          "claims. It said:\n" + said[:800])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
