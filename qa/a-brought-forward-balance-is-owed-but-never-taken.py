"""What an account owed before it arrived is owed, and was never sold today.

WHY THIS IS THE ONE TO GUARD

CareXpress came across from another system with 99 credit accounts and
91,531.59 already on them, aged over months by software that is being
switched off. A balance in this product is the sum of unpaid sales and
nothing else, so the obvious way to carry that across is to raise a sale per
account - and it is wrong in a way nobody notices for a month: ninety-one
thousand dollars of medicine goes through today's takings, today's
reconciliation, today's VAT and today's cost of sales, for stock that left
the shelf last year. The day's figures are then wrong, the cash-up is wrong,
and the only person who can tell you why is whoever typed it in.

So a brought-forward balance is its own row. This guard holds the two halves
that make that worth doing, because each is useless without the other:

    1. IT IS OWED. It is in what the account owes on every screen, because
       every screen asks `_balance_of`, and it is on the statement as its own
       line so a payer can see what was carried in.
    2. IT WAS NEVER TAKEN. It is in no drawer, no shift, no takings and no
       cash-up, and no module that reports what was sold may read it.

    3. AND IT KEEPS ITS AGE. The old system aged those months; re-ageing them
       from the day of the import would call a two-year-old debt current, and
       a pharmacy chasing it would be wrong in the one fact it is arguing
       about.

Run:  python -E qa/a-brought-forward-balance-is-owed-but-never-taken.py
      python -E qa/a-brought-forward-balance-is-owed-but-never-taken.py --plant
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-brought-forward-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

#: What the old system said this account owed, aged the way it aged it.
CARRIED = {"current": 778.30, "days_30": 564.50, "days_60": 213.50,
           "days_90": 363.00, "days_older": 1425.36}
CARRIED_TOTAL = round(sum(CARRIED.values()), 2)      # 3344.66
BILL = 120.00


def build():
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session
    from app.services import instruments

    Base.metadata.create_all(bind=engine)
    with tenancy.unscoped():
        with job_session() as db:
            shop = models.Pharmacy(name="Guard Pharmacy", active=True)
            db.add(shop)
            db.flush()
            tenancy.set_current_pharmacy(shop.id)
            branch = models.Branch(name="Guard Counter", code="GRD",
                                   pharmacy_id=shop.id)
            db.add(branch)
            db.flush()
            user = models.User(
                username="guardbf", full_name="Guard Cashier", role="manager",
                pharmacy_id=shop.id, branch_id=branch.id, active=True,
                password_hash=auth.hash_password("guard-bf-4412"))
            db.add(user)
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            db.add(patient)
            db.flush()
            account = models.CreditAccount(
                name="Guard General Hospital", account_number="ACC0001",
                pharmacy_id=shop.id, active=True, terms_days=30)
            db.add(account)
            db.flush()
            shift = models.Shift(pharmacy_id=shop.id, branch_id=branch.id,
                                 user_id=user.id, opened_at=datetime.utcnow(),
                                 opening_float=0.0, status="open")
            db.add(shift)
            db.flush()
            instruments.ensure(db, shop.id)
            # One ordinary unpaid bill, so the account is not empty and the
            # brought-forward figure has something to be added to.
            from app import helpers
            sale = models.Sale(
                sale_number=helpers.next_number(db, models.Sale, "INV",
                                                "sale_number"),
                patient_id=patient.id, branch_id=branch.id,
                pharmacy_id=shop.id, status="pending", account_id=account.id,
                shift_id=shift.id, transferred_at=datetime.utcnow(),
                total=BILL, subtotal=BILL, vat_amount=0.0,
                currency_code="USD", created_at=datetime.utcnow())
            db.add(sale)
            db.flush()
            made = (shop.id, account.id, user.id, shift.id)
            db.commit()
            return made


def carry_it_across(shop_id: int, account_id: int, user_id: int) -> None:
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            db.add(models.AccountOpeningBalance(
                pharmacy_id=shop_id, account_id=account_id,
                as_at=date(2026, 11, 22),
                source="Carried over from the previous system",
                created_by_id=user_id, **CARRIED))
            db.commit()


def owes(shop_id: int, account_id: int) -> float:
    """What every screen says this account owes - the one place they ask."""
    from app import tenancy
    from app.database import job_session
    from app.routers import accounts_router

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            return round(accounts_router._balance_of(
                db, [account_id]).get(account_id, 0.0), 2)


def the_statement(shop_id: int, account_id: int, user_id: int) -> dict:
    from app import models, tenancy
    from app.database import job_session
    from app.routers import accounts_router

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            user = db.get(models.User, user_id)
            return accounts_router.statement(account_id, db=db, _=user)


def drawer_holds(shop_id: int, shift_id: int) -> float:
    """What the cash office says is in the drawer, in base."""
    from app import models, tenancy
    from app.database import job_session
    from app.services import cashup

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            shift = db.get(models.Shift, shift_id)
            return round(sum(r["in_base"]
                             for r in cashup.instrument_totals(db, shift)), 2)


def faults() -> list[str]:
    bad: list[str] = []
    shop_id, account_id, user_id, shift_id = build()

    before_owed = owes(shop_id, account_id)
    before_drawer = drawer_holds(shop_id, shift_id)
    if abs(before_owed - BILL) > 0.005:
        bad.append(f"before anything was carried across the account owed "
                   f"{before_owed} and not the {BILL} of its one bill, so "
                   "this guard is measuring the wrong thing")

    carry_it_across(shop_id, account_id, user_id)

    # ------------------------------------------------------------------
    # 1. IT IS OWED.
    # ------------------------------------------------------------------
    after_owed = owes(shop_id, account_id)
    want = round(BILL + CARRIED_TOTAL, 2)
    if abs(after_owed - want) > 0.005:
        bad.append(f"an account carrying {CARRIED_TOTAL} from the old system "
                   f"and one unpaid bill of {BILL} is shown as owing "
                   f"{after_owed}, not {want} - the money that came across is "
                   "owed by nobody")

    said = the_statement(shop_id, account_id, user_id)
    if abs(round(said.get("owed", 0.0), 2) - want) > 0.005:
        bad.append(f"the statement totals {said.get('owed')} where the "
                   f"account owes {want}")
    carried = said.get("brought_forward")
    if not carried:
        bad.append("the statement does not say what was brought forward, so "
                   "a payer cannot see which part of the debt never had an "
                   "invoice from this pharmacy")
    elif abs(round(carried.get("total", 0.0), 2) - CARRIED_TOTAL) > 0.005:
        bad.append(f"the statement says {carried.get('total')} was brought "
                   f"forward where {CARRIED_TOTAL} was")

    # ------------------------------------------------------------------
    # 2. IT WAS NEVER TAKEN.
    # ------------------------------------------------------------------
    after_drawer = drawer_holds(shop_id, shift_id)
    if abs(after_drawer - before_drawer) > 0.005:
        bad.append(f"carrying {CARRIED_TOTAL} across changed what the cash "
                   f"office says is in the drawer, from {before_drawer} to "
                   f"{after_drawer} - money nobody handed over is being "
                   "counted as takings")

    # And no module that reports what was sold may read it at all, because
    # the first one that does is the one that puts it in a day's figures.
    may_read = {"models.py", "accounts_router.py"}
    reads = set()
    for path in (ROOT / "backend" / "app").rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        if "AccountOpeningBalance" in path.read_text(encoding="utf-8"):
            reads.add(path.name)
    strayed = reads - may_read
    if strayed:
        bad.append("a brought-forward balance is read by "
                   f"{sorted(strayed)}, which is outside the account screens "
                   "- if any of those report what was sold or what is in a "
                   "drawer, the day's figures now include money nobody paid "
                   "today")

    # ------------------------------------------------------------------
    # 3. IT KEEPS ITS AGE.
    # ------------------------------------------------------------------
    buckets = said.get("buckets") or {}
    if abs(round(buckets.get("older", 0.0), 2)
           - CARRIED["days_older"]) > 0.005:
        bad.append(f"the oldest {CARRIED['days_older']} that came across is "
                   f"shown in the 'older' bucket as {buckets.get('older')} - "
                   "its age was recomputed from the day of the import, so a "
                   "debt from last year now reads as a recent one")
    if abs(round(buckets.get("90", 0.0), 2) - CARRIED["days_90"]) > 0.005:
        bad.append(f"the 90-day money that came across reads as "
                   f"{buckets.get('90')} and not {CARRIED['days_90']}")
    # The one bill raised today must still be current, and alone there.
    if abs(round(buckets.get("current", 0.0), 2)
           - round(CARRIED["current"] + BILL, 2)) > 0.005:
        bad.append(f"the current bucket holds {buckets.get('current')} where "
                   f"it should hold today's {BILL} bill and the "
                   f"{CARRIED['current']} the old system called current")

    # ------------------------------------------------------------------
    # 4. ONE OPINION PER ACCOUNT.
    # ------------------------------------------------------------------
    try:
        carry_it_across(shop_id, account_id, user_id)
        bad.append("a second brought-forward balance was accepted for the "
                   "same account, so an account can now carry two different "
                   "opinions about the same history")
    except Exception:                                          # noqa: BLE001
        pass
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  what an account owed before it arrived is in what it owes "
              "and on its statement in its own words, its age is the age the "
              "old system gave it, and it is in no drawer, no cash-up and no "
              "module that reports what was sold")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about a brought-forward balance\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


PLANTS = [
    (
        "the brought-forward balance left out of `_balance_of`, which is how "
        "it would look if it were only ever drawn on the statement",
        """    for brought in (db.query(AccountOpeningBalance)
                      .filter(AccountOpeningBalance.account_id.in_(account_ids))
                      .all()):""",
        """    for brought in []:   # planted: owed by nobody""",
    ),
    (
        "the carried ageing recomputed from today, which calls a debt from "
        "last year current",
        """        for key, amount in (("current", brought.current),
                            ("30", brought.days_30), ("60", brought.days_60),
                            ("90", brought.days_90),
                            ("older", brought.days_older)):
            buckets[key] = round(buckets[key] + (amount or 0.0), 2)""",
        """        # planted: aged from the day of the import
        buckets["current"] = round(buckets["current"] + brought.total, 2)""",
    ),
]


def plant() -> int:
    target = ROOT / "backend" / "app" / "routers" / "accounts_router.py"
    src = target.read_text(encoding="utf-8")
    worst = 0
    for called, anchor, instead in PLANTS:
        if anchor not in src:
            print(f"FAIL  could not plant {called[:48]}...: the code it "
                  "replaces is no longer shaped the way this guard knows")
            worst = 1
            continue
        target.write_text(src.replace(anchor, instead, 1), encoding="utf-8")
        try:
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
            # The guard's own report, not the interpreter's warnings: stderr
            # here is full of deprecation notices and quoting one of those
            # says nothing about what was caught.
            said = done.stdout or done.stderr or ""
        finally:
            target.write_text(src, encoding="utf-8")
        if caught:
            told = said.split("FAIL")[-1].strip().splitlines()
            print(f"ok  planted fault caught - {called}:")
            print("      " + (told[-1].strip()[:150] if told else "reported"))
        else:
            print(f"FAIL  planted {called} and nothing was reported")
            print(said[-1200:])
            worst = 1
    return worst


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
