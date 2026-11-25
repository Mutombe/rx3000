"""A bill that was paid is still part of what this account has done.

WHY THIS IS THE ONE TO GUARD

Asked for from the counter: "each creditor should have a detail page where
there will be credit history". The screen already had a statement, and a
statement is a very particular thing - it is what is OUTSTANDING. Every bill
that has been settled drops out of it the moment it is settled, which is
correct for a document you send a hospital and useless for the question
somebody actually asks before extending more credit: does this payer pay.

So the history is a second answer over the same money, and there are exactly
two ways to get it wrong:

  1. BUILD IT OUT OF THE STATEMENT. A timeline assembled from
     `account_collect.open_bills` is a timeline with every settled bill
     missing, and it looks completely plausible - a hospital that has paid
     everything for two years shows a history of nothing at all, which reads
     as a brand new account rather than as the best payer on the books. This
     is the headline check: a paid bill must be in the history and must not
     be in the statement.

  2. CARRY A RUNNING BALANCE DOWN IT. The obvious column, and it cannot be
     right: a bill charged to an account may be settled at the till rather
     than by an `AccountPayment`, so charges-minus-payments over this list
     does not equal what the account owes, and the bottom of the history
     would quietly contradict the figure at the top of the page. The server
     states each event on its own and asks `_balance_of` for the balance, in
     the one place every other screen asks.

It also holds the smaller things that make the panel readable: the newest
event first, an undated import sorted to the bottom rather than the top, and
the brought-forward balance present as its own event - the money with no
invoice behind it is the money a payer argues about.

Run:  python -E qa/a-paid-bill-is-still-part-of-the-history.py
      python -E qa/a-paid-bill-is-still-part-of-the-history.py --plant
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

# A SCRATCH DATABASE, SET BEFORE THE APP IS IMPORTED, because importing the
# app binds an engine at import time. See `a-guard-gets-its-own-database`.
SCRATCH = Path(tempfile.gettempdir()) / "rx-credit-history-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

#: The bill that gets settled, and the one that does not. Different figures
#: so a check cannot pass by matching the wrong row.
SETTLED = 240.00
OPEN = 61.50
#: What the old system said was owed before any of this.
CARRIED = 118.25


def build() -> tuple[int, int, int, int]:
    """A shop, an account, two bills on it, and a drawer to take money into."""
    from app import auth, helpers, models, tenancy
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
                username="guardch", full_name="Guard Manager", role="manager",
                pharmacy_id=shop.id, branch_id=branch.id, active=True,
                password_hash=auth.hash_password("guard-ch-7781"))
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
            # TWO BILLS, DATED DAYS APART, so "newest first" is a real
            # question rather than something a stable sort gets right by
            # accident. The older one is the one that gets paid, which is
            # also the realistic shape: old bills are the settled ones.
            for amount, days_ago in ((SETTLED, 40), (OPEN, 3)):
                db.add(models.Sale(
                    sale_number=helpers.next_number(db, models.Sale, "INV",
                                                    "sale_number"),
                    patient_id=patient.id, branch_id=branch.id,
                    pharmacy_id=shop.id, status="pending",
                    account_id=account.id, shift_id=shift.id,
                    transferred_at=datetime.utcnow(),
                    total=amount, subtotal=amount, vat_amount=0.0,
                    currency_code="USD",
                    created_at=datetime.utcnow() - timedelta(days=days_ago)))
                db.flush()
            db.add(models.AccountOpeningBalance(
                pharmacy_id=shop.id, account_id=account.id,
                as_at=date(2026, 1, 31), current=0.0, days_30=0.0,
                days_60=0.0, days_90=0.0, days_older=CARRIED,
                source="Carried over from the previous system",
                created_by_id=user.id))
            made = (shop.id, account.id, user.id, shift.id)
            db.commit()
            return made


def settle_the_old_bill(shop_id: int, account_id: int, user_id: int) -> None:
    """Pay the oldest bill off, through the endpoint a cashier presses.

    Not by writing a row: the whole point of the check below is that the
    history still knows about a bill the statement has dropped, and a bill
    dropped by a hand-written fixture is not the same bill the product
    drops. See `a-fixture-that-sets-the-end-state-proves-nothing`.
    """
    from app import models, tenancy
    from app.database import job_session
    from app.routers import accounts_router

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            user = db.get(models.User, user_id)
            accounts_router.take_payment(
                account_id,
                accounts_router.PaymentIn(amount=SETTLED, method="cash",
                                          reference="cheque 4471"),
                db=db, user=user)
            db.commit()


def ask(shop_id: int, account_id: int, user_id: int, what: str) -> dict:
    from app import models, tenancy
    from app.database import job_session
    from app.routers import accounts_router

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            user = db.get(models.User, user_id)
            if what == "history":
                return accounts_router.account_history(account_id, db=db,
                                                       _=user)
            return accounts_router.statement(account_id, db=db, _=user)


def faults() -> list[str]:
    bad: list[str] = []
    shop_id, account_id, user_id, _shift = build()
    settle_the_old_bill(shop_id, account_id, user_id)

    said = ask(shop_id, account_id, user_id, "statement")
    story = ask(shop_id, account_id, user_id, "history")
    events = story.get("events") or []
    charges = [e for e in events if e["kind"] == "charged"]
    payments = [e for e in events if e["kind"] == "paid"]
    carried = [e for e in events if e["kind"] == "brought"]

    # ------------------------------------------------------------------
    # 0. THE FIXTURE DID WHAT IT CLAIMS. A guard whose setup silently
    #    failed to settle anything would pass every check below while
    #    proving none of them.
    # ------------------------------------------------------------------
    on_statement = {round(r["owed"], 2) for r in (said.get("items") or [])}
    if round(SETTLED, 2) in on_statement:
        bad.append(f"the {SETTLED} bill is still outstanding on the "
                   "statement, so nothing was settled and this guard is not "
                   "testing what it says it tests")
    if round(OPEN, 2) not in on_statement:
        bad.append(f"the {OPEN} bill is not outstanding on the statement, so "
                   "the two bills cannot be told apart")

    # ------------------------------------------------------------------
    # 1. THE PAID BILL IS STILL THERE. The headline.
    # ------------------------------------------------------------------
    settled_rows = [e for e in charges
                    if abs(e["amount"] - SETTLED) < 0.005]
    if not settled_rows:
        bad.append(f"the {SETTLED} bill that has been paid is missing from "
                   "the credit history, so a payer who has settled "
                   "everything for two years shows a history of nothing and "
                   "reads as a brand new account")
    elif not settled_rows[0].get("settled"):
        bad.append(f"the {SETTLED} bill is in the history but is not marked "
                   "settled, so a paid bill reads as money still owed")
    if not [e for e in charges if abs(e["amount"] - OPEN) < 0.005]:
        bad.append(f"the {OPEN} bill that is still owed is missing from the "
                   "credit history")

    # ------------------------------------------------------------------
    # 2. NO RUNNING BALANCE. Not an aesthetic: charges minus payments over
    #    this list is not what the account owes, because a bill can be
    #    settled at the till.
    # ------------------------------------------------------------------
    stray = sorted({key for e in events for key in e
                    if key in ("balance", "running", "running_balance")})
    if stray:
        bad.append(f"the history carries {stray} down the events, which is a "
                   "second arithmetic for the same money and disagrees with "
                   "the balance at the top of the page the first time a bill "
                   "is settled at the till rather than against the account")

    # ------------------------------------------------------------------
    # 3. THE BALANCE IT DOES CARRY IS THE ONE EVERY SCREEN ASKS FOR.
    # ------------------------------------------------------------------
    from app.routers import accounts_router as _ar
    from app import tenancy as _ten
    from app.database import job_session as _js
    with _ten.unscoped():
        with _js() as db:
            _ten.set_current_pharmacy(shop_id)
            agreed = round(_ar._balance_of(db, [account_id])
                           .get(account_id, 0.0), 2)
    quoted = round((story.get("account") or {}).get("balance", -1), 2)
    if abs(quoted - agreed) > 0.005:
        bad.append(f"the history page says the account owes {quoted} where "
                   f"`_balance_of` - which every other screen asks - says "
                   f"{agreed}")

    # ------------------------------------------------------------------
    # 4. NEWEST FIRST, AND THE UNDATED IMPORT AT THE BOTTOM.
    # ------------------------------------------------------------------
    # ON THE ISO TEXT, for the reason the endpoint sorts that way: a bill
    # carries a `datetime` and an opening balance its own as-at `date`, and
    # Python will not compare the two. Comparing them here as objects is
    # exactly the fault this check was written to find, and it found it.
    stamped = [e["at"].isoformat() for e in events if e["at"] is not None]
    if stamped != sorted(stamped, reverse=True):
        bad.append("the history is not newest first, so the thing that "
                   "happened this morning is somewhere down the page")
    if carried:
        if events and events[-1]["kind"] != "brought":
            bad.append("the brought-forward balance is not the oldest event "
                       "in the history, though it is the only thing that "
                       "happened before this pharmacy raised a bill")
    else:
        bad.append("the balance carried over from the old system is not an "
                   "event in the history at all, so the part of the debt "
                   "with no invoice behind it - the part a payer argues "
                   "about - cannot be seen to have a beginning")

    # ------------------------------------------------------------------
    # 5. THE PAYMENT IS THERE, AND SAYS WHAT IT CLEARED.
    # ------------------------------------------------------------------
    if not payments:
        bad.append("the payment taken against this account is not in its "
                   "history, so a timeline of bills has no money coming in")
    else:
        pay = payments[0]
        if abs(pay["amount"] - SETTLED) > 0.005:
            bad.append(f"the payment reads {pay['amount']} where {SETTLED} "
                       "was taken")
        if (pay.get("cleared") or 0) < 1:
            bad.append("the payment says it cleared nothing, though it paid "
                       f"the {SETTLED} bill off")

    # ------------------------------------------------------------------
    # 6. THE HEADLINE FIGURES COUNT THE BILLS THIS ANSWER CARRIES.
    # ------------------------------------------------------------------
    want = round(SETTLED + OPEN, 2)
    if abs(round(story.get("charged", 0.0), 2) - want) > 0.005:
        bad.append(f"the history totals {story.get('charged')} charged where "
                   f"{want} was billed over the events it returned")
    if story.get("bills_settled") != 1:
        bad.append(f"the history counts {story.get('bills_settled')} settled "
                   "bills where one was settled")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a settled bill is in the credit history and out of the "
              "statement, the money carried over is its own event, the "
              "newest thing is first, and no running balance is carried "
              "down the column to disagree with what the account owes")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about an account's credit history\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


#: Each: what the fault would be, the text to replace, and what to put there.
PLANTS = [
    (
        "the history built from the open bills, which is the statement - "
        "every settled bill silently missing",
        """    sales = (db.query(Sale)
             .filter(Sale.account_id == account_id, Sale.status != "void")
             .order_by(Sale.created_at.desc())
             .limit(max(1, min(limit, 1000))).all())""",
        """    sales = [s for s, _owed in              # planted: the statement
             account_collect.open_bills(db, account_id)]""",
    ),
    (
        "a running balance carried down the events, which contradicts the "
        "figure at the top of the page",
        """                reverse=True)""",
        """                reverse=True)
    _run = 0.0                               # planted: a second arithmetic
    for _e in reversed(events):
        _run += _e["amount"] * (-1 if _e["kind"] == "paid" else 1)
        _e["balance"] = round(_run, 2)""",
    ),
    (
        "the oldest event first, so this morning's bill is at the bottom of "
        "a two-year page",
        """                reverse=True)""",
        """                reverse=False)                       # planted""",
    ),
    (
        "the brought-forward balance left out of the history, so the debt "
        "with no invoice behind it has no beginning",
        """    if brought is not None and (brought.total or 0.0) > 0.005:""",
        """    if False:                                            # planted""",
    ),
    (
        "a settled bill marked as still owed, which is a paid hospital "
        "shown as a debtor",
        """            "settled": owed <= 0.005,""",
        """            "settled": False,                            # planted""",
    ),
]


def plant() -> int:
    target = ROOT / "backend" / "app" / "routers" / "accounts_router.py"
    src = target.read_text(encoding="utf-8")
    worst = 0
    for called, anchor, instead in PLANTS:
        if src.count(anchor) != 1:
            print(f"FAIL  could not plant {called[:48]}...: the code it "
                  f"replaces appears {src.count(anchor)} times, not once")
            worst = 1
            continue
        target.write_text(src.replace(anchor, instead, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS, WITH BYTECODE OFF. Rewriting a module this one
            # has already imported tests nothing, and a cached .pyc outlives
            # the restore and fails the next honest run. See
            # `a-plant-needs-a-fresh-process` and
            # `a-plant-must-not-write-bytecode`.
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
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
