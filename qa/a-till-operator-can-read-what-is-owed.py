"""Seeing what is owed is not paying it, and the two were one capability.

    python -E qa/a-till-operator-can-read-what-is-owed.py
    python -E qa/a-till-operator-can-read-what-is-owed.py --plant 2
    python -E qa/a-till-operator-can-read-what-is-owed.py --all-plants

ASKED FOR FROM THE COUNTER: everyone, pharmacists and till operators
included, should reach Creditors, credit accounts and inter-branch transfers.

Two of the three were already open, which is worth recording so nobody
"fixes" them again:

  Branch transfers   the nav takes ANY of stock.count_in, stock.transfer or
                     stock.request_transfer, and pharmacist and cashier hold
                     all three.
  Credit accounts    account.charge, which names both - and for this exact
                     reason, the note beside it recording the same request
                     being made once before.

  Creditors          supplier.pay, which is admin, manager and accountant.
                     The one real gap.

A pharmacist signing for a delivery and a cashier on the telephone to a
wholesaler are both asked what is outstanding, and the only answer either
could give was to go and find a manager. The page already read safely for
them - the payables router gates reading on nothing more than being signed
in, and every write inside carries its own role check - so the server never
needed changing. Only the door did.

THE HALF THAT IS EASY TO FORGET, and the reason for the second group of
checks: widening the nav without hiding the controls shows a cashier a Pay
button the server will refuse. A button that throws looks like a fault in the
software; a button that is not there looks like a decision somebody made.

AND THE GUARD CHECKS BOTH DIRECTIONS. A capability that is widened until
everybody holds everything passes "can a till operator read it" and fails the
thing that matters, so paying a supplier and reversing an expense are
asserted to stay narrow. `a-guard-on-a-proxy-is-not-a-guard`: the roles are
read off CAPABILITIES, which is the rule, and `permissions.check` is then
CALLED with a real user per role so a fault in the resolution itself cannot
hide behind a correct-looking table.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

LAYOUT = ROOT / "frontend" / "src" / "components" / "Layout.tsx"
PAYABLES = ROOT / "frontend" / "src" / "pages" / "Payables.tsx"

#: Capability -> the roles that must hold it. The counter roles, because they
#: are the ones that were asked for.
MUST_HOLD = {
    "supplier.view": ("pharmacist", "cashier"),
    "account.charge": ("pharmacist", "cashier"),
    "account.collect": ("pharmacist", "cashier"),
    "stock.transfer": ("pharmacist", "cashier"),
    "stock.count_in": ("pharmacist", "cashier"),
    "stock.request_transfer": ("pharmacist", "cashier"),
}

#: And the ones that must NOT widen. Without these a guard passes by granting
#: everybody everything, which is the opposite of what was asked for.
MUST_NOT_HOLD = {
    "supplier.pay": ("pharmacist", "cashier", "assistant", "supervisor"),
    "expenses.void": ("pharmacist", "cashier", "assistant", "accountant"),
    "account.open": ("pharmacist", "cashier", "assistant"),
}


def faults() -> list[str]:
    from app import tenancy
    from app.database import SessionLocal, engine
    from app.models import Base, Pharmacy, User
    from app.services import permissions
    from app.tenancy import set_current_pharmacy

    bad: list[str] = []
    declared = {key: set(roles) for key, _label, roles
                in permissions.CAPABILITIES}

    # ---- the table, which is the rule itself ---------------------------
    for key, roles in MUST_HOLD.items():
        if key not in declared:
            bad.append(f"there is no capability {key!r} at all")
            continue
        for role in roles:
            if role not in declared[key]:
                bad.append(f"a {role} does not hold {key}, and the counter "
                           f"asked for exactly this")
    for key, roles in MUST_NOT_HOLD.items():
        if key not in declared:
            bad.append(f"there is no capability {key!r} at all")
            continue
        for role in roles:
            if role in declared[key]:
                bad.append(f"a {role} now holds {key}. Opening a page to a "
                           f"reader is not granting them the act: this is the "
                           f"widening the change was written to avoid")

    # ---- and the resolution, CALLED ------------------------------------
    Base.metadata.create_all(bind=engine)
    set_current_pharmacy(1)
    db = SessionLocal()
    tenancy.stamp(db)
    db.add(Pharmacy(id=1, name="Guard Pharmacy"))
    db.flush()
    people = {}
    for n, role in enumerate(("pharmacist", "cashier", "manager"), start=1):
        u = User(id=n, username=f"guard-{role}", password_hash="x",
                 full_name=role.title(), role=role, pharmacy_id=1)
        db.add(u)
        people[role] = u
    db.commit()

    for role in ("pharmacist", "cashier"):
        said = permissions.check(db, people[role], "supplier.view")
        if not said["allowed"]:
            bad.append(f"permissions.check refuses supplier.view to a {role}: "
                       f"{said.get('why')!r}. The table says they hold it, so "
                       f"the resolution and the table disagree.")
        said = permissions.check(db, people[role], "supplier.pay")
        if said["allowed"]:
            bad.append(f"permissions.check ALLOWS supplier.pay to a {role}. "
                       f"Reading what is owed is not paying it.")
    said = permissions.check(db, people["manager"], "supplier.pay")
    if not said["allowed"]:
        bad.append("a manager can no longer pay a supplier, which nobody "
                   "asked for")
    db.close()
    engine.dispose()

    # ---- the door ------------------------------------------------------
    nav = LAYOUT.read_text(encoding="utf-8")
    if 'needs: "supplier.pay" }' in nav:
        bad.append('the Creditors nav still asks for `supplier.pay`, so a '
                   'pharmacist and a till operator cannot see the page at '
                   'all')
    if 'needs: "supplier.view" }' not in nav:
        bad.append('the Creditors nav does not ask for `supplier.view`')

    # ---- and the controls behind it ------------------------------------
    pay = PAYABLES.read_text(encoding="utf-8")
    if 'useCan("supplier.pay")' not in pay:
        bad.append("Payables never asks whether this reader may pay, so every "
                   "reader is shown a Pay button the server refuses")
    for label, needle in (
            ("Pay", "setPaying(s)"),
            ("Record the bill", "setBilling(w)"),
            # The BUTTON, not the confirm dialog's title - which also reads
            # "Approve for payment?" and sits 760 lines earlier, so a search
            # for the words alone finds the wrong one and reports a gate
            # missing from a gate that is there.
            ("Approve for payment", "<BusyButton onClick={approve}>")):
        at = pay.find(needle)
        if at < 0:
            bad.append(f"the {label} control is not in Payables any more, so "
                       f"this check has stopped meaning anything")
            continue
        # The gate must be ABOVE the control and close to it. A `mayPay`
        # somewhere else in the file is not a gate on this button.
        if "mayPay" not in pay[max(0, at - 700):at]:
            bad.append(f"the {label} control is not behind `mayPay`, so a "
                       f"reader who cannot pay is shown a button that throws")
    return bad


PLANTS = {
    1: ("put the Creditors nav back on supplier.pay",
        "frontend/src/components/Layout.tsx",
        'needs: "supplier.view" }',
        'needs: "supplier.pay" }'),
    2: ("drop the cashier from supplier.view",
        "backend/app/services/permissions.py",
        '    ("supplier.view", "See what the pharmacy owes its suppliers",\n'
        '     ("admin", "manager", "supervisor", "pharmacist", "cashier",\n'
        '      "assistant", "accountant")),',
        '    ("supplier.view", "See what the pharmacy owes its suppliers",\n'
        '     ("admin", "manager", "supervisor", "pharmacist",\n'
        '      "assistant", "accountant")),'),
    3: ("open the page by widening supplier.pay instead",
        "backend/app/services/permissions.py",
        '    ("supplier.pay", "Record a payment to a supplier",\n'
        '     ("admin", "manager", "accountant")),',
        '    ("supplier.pay", "Record a payment to a supplier",\n'
        '     ("admin", "manager", "accountant", "pharmacist", "cashier")),'),
    4: ("stop asking whether this reader may pay",
        "frontend/src/pages/Payables.tsx",
        'const mayPay = useCan("supplier.pay");',
        'const mayPay = true;'),
    5: ("take the pharmacist back off account.collect",
        "backend/app/services/permissions.py",
        '    ("account.collect", "Take a payment against an account",\n'
        '     ("admin", "manager", "supervisor", "pharmacist", "cashier")),',
        '    ("account.collect", "Take a payment against an account",\n'
        '     ("admin", "manager", "supervisor", "cashier")),'),
    6: ("let anybody reverse an expense",
        "backend/app/services/permissions.py",
        '    ("expenses.void", "Reverse an expense recorded in error",\n'
        '     ("admin", "manager")),',
        '    ("expenses.void", "Reverse an expense recorded in error",\n'
        '     ("admin", "manager", "cashier")),'),
}


def plant(n: int) -> int:
    what, rel, old, new = PLANTS[n]
    path = ROOT / rel
    before = path.read_text(encoding="utf-8")
    if before.count(old) != 1:
        print(f"plant {n} ({what}): its anchor is not in {rel} exactly once "
              f"({before.count(old)}). The guard cannot be trusted until the "
              f"anchor is fixed.")
        return 1
    path.write_text(before.replace(old, new, 1), encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        noticed = done.returncode != 0
    finally:
        path.write_text(before, encoding="utf-8")
    print(f"plant {n} ({what}): "
          + ("caught" if noticed else "NOT CAUGHT - the guard is blind to it"))
    return 0 if noticed else 1


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s)")
        return 1
    print("ok   a pharmacist and a till operator can read what is owed, "
          "reach a credit account and move stock between branches - and "
          "cannot pay a supplier, open an account or reverse an expense")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", type=int)
    ap.add_argument("--all-plants", action="store_true")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["DATABASE_URL"] = f"sqlite:///{Path(tmp) / 'guard.db'}"
        if args.all_plants:
            raise SystemExit(sum(plant(n) for n in sorted(PLANTS)))
        if args.plant:
            raise SystemExit(plant(args.plant))
        raise SystemExit(report())
