"""A sale put on an account is a debt, and the product can find it.

WHAT THIS IS ABOUT

"On account" is the absence of a payment, not a way of making one. The goods
leave, nobody hands anything over, and the pharmacy is owed. Every path
through `_settle_payment` ends at `status = "paid"`, so an account branch that
falls through to one of them writes the debt off in the act of creating it:
the sale closed, the stock gone, and nothing anywhere saying who owes for it.

That is a silent fault. On screen a paid sale looks exactly like a paid sale.
The only way to see it is to ask what is owed afterwards, which is what this
guard does.

AND THE SECOND HALF, WHICH IS THE ONE THAT WAS ALREADY WRONG

`/api/pos/owed` filtered `status == "part_paid"` alone. A sale on account
stays `pending` - correctly, it IS awaiting payment - so it matched nothing
and appeared on no collection list at all. Putting a sale on account made the
debt LESS visible than leaving it a plain COD, which is the opposite of what
the button is for. A feature that creates invisible debt is worse than no
feature, so this is checked as hard as the first half.

    1. Settling on account does not mark the sale paid.
    2. It writes no tender - there is nothing in a drawer to count.
    3. The stock is still billed; the shelf does not wait for the money.
    4. The debt appears in Money owed, against the account by name.
    5. It does NOT call the till - a debt is not an interruption.
    6. A closed account refuses, and says the debt can still be paid off.
    7. A sale with no account on it cannot go on account.

Run:  python -E qa/a-debt-is-owed-by-somebody.py
      python -E qa/a-debt-is-owed-by-somebody.py --plant
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# A GUARD THAT WRITES GETS ITS OWN DATABASE, named before the app is imported:
# `database.py` builds its engine at import time.
SCRATCH = Path(tempfile.gettempdir()) / "rx-account-debt-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-acct-4471"
bad: list[str] = []
ok: list[str] = []


def says(good: bool, said: str, otherwise: str = "") -> None:
    (ok if good else bad).append(said if good else (otherwise or said))


def build():
    """A shop, a cashier, a patient, and a hospital that is billed monthly."""
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session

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

            till_op = models.User(
                username="guardacct", full_name="Guard Cashier",
                role="manager", pharmacy_id=shop.id, branch_id=branch.id,
                active=True, password_hash=auth.hash_password(PASSWORD))
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            db.add_all([till_op, patient])
            db.flush()

            # The hospital, and one that has been closed.
            live = models.CreditAccount(
                name="Guard General Hospital", account_number="ACC0001",
                pharmacy_id=shop.id, active=True, terms_days=30)
            shut = models.CreditAccount(
                name="Closed Mission Clinic", account_number="ACC0002",
                pharmacy_id=shop.id, active=True, terms_days=30,
                closed_at=datetime.utcnow())
            db.add_all([live, shut])
            db.flush()

            made = (shop.id, branch.id, till_op.id, patient.id,
                    live.id, shut.id)
            db.commit()
            return made


def a_bag(shop_id, branch_id, patient_id, total, account_id=None):
    """A dispensary sale awaiting payment, with a payer on it or not."""
    from app import helpers, models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            sale = models.Sale(
                sale_number=helpers.next_number(db, models.Sale, "INV",
                                                "sale_number"),
                patient_id=patient_id, branch_id=branch_id,
                pharmacy_id=shop_id, status="pending",
                account_id=account_id,
                total=total, subtotal=total, vat_amount=0.0,
                currency_code="USD", created_at=datetime.utcnow())
            db.add(sale)
            db.flush()
            made = (sale.id, sale.sale_number)
            db.commit()
            return made


def state_of(shop_id, sale_id):
    """What the sale and its tenders look like now, read back honestly."""
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            sale = db.get(models.Sale, sale_id)
            tenders = (db.query(models.SaleTender)
                         .filter(models.SaleTender.sale_id == sale_id).all())
            return (sale.status, sale.payment_method, sale.transferred_at,
                    sale.account_id, len(tenders), sale.stock_taken)


def run() -> int:
    from fastapi.testclient import TestClient

    shop_id, branch_id, _user_id, patient_id, live_id, shut_id = build()

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardacct", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign in: {grant.status_code} {grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    # ---- 1-3. Settling on account ------------------------------------
    sale_id, sale_no = a_bag(shop_id, branch_id, patient_id, 120.00,
                             account_id=live_id)
    r = client.post(f"/api/pos/sales/{sale_id}/pay", headers=head,
                    json={"payment_method": "account", "amount_tendered": 0})
    says(r.status_code == 200,
         f"a sale can be put on an account ({sale_no})",
         f"putting {sale_no} on account answered {r.status_code}: "
         f"{r.text[:200]}")

    status, method, transferred, account_id, tenders, stock = \
        state_of(shop_id, sale_id)

    says(status != "paid",
         "and it is NOT marked paid - nobody has paid",
         f"{sale_no} is {status!r} after going on account. The debt was "
         f"written off in the act of creating it: the goods are gone, the "
         f"sale is closed, and nothing says who owes for it")
    says(transferred is not None and account_id == live_id,
         "it is stamped with when, and with whose account",
         f"transferred_at={transferred!r} account_id={account_id!r} - "
         f"without both, no report can age it or address it")
    says(tenders == 0,
         "no tender was written - there is nothing in a drawer to count",
         f"{tenders} tender(s) exist for a sale nobody paid for, so the "
         f"cash office will expect money that was never handed over")
    says(bool(stock),
         "and the stock is still billed; the shelf does not wait for money",
         "the stock was not billed, so the shelf still believes it holds "
         "medicine that has left the building")

    # ---- 4. The debt is findable -------------------------------------
    owed = client.get("/api/pos/owed", headers=head)
    if owed.status_code != 200:
        says(False, "", f"Money owed answered {owed.status_code}")
        rows = []
    else:
        rows = owed.json().get("items", [])
    mine = [r for r in rows if r.get("sale_id") == sale_id]
    says(bool(mine),
         "the debt is on Money owed, where somebody will chase it",
         f"{sale_no} is owed by an account and appears on NO collection "
         f"list. Putting it on account made it less visible than leaving "
         f"it alone, which is the opposite of what the button is for")
    if mine:
        row = mine[0]
        says(row.get("account") == "Guard General Hospital",
             "and the row names the account, not just the patient",
             f"the row says account={row.get('account')!r} - a collector "
             f"sent to the patient would be asking the wrong person for a "
             f"hospital's bill")
        says(abs(float(row.get("balance") or 0) - 120.00) < 0.005,
             "for the whole amount, which is what is owed",
             f"the balance is {row.get('balance')!r}, not 120.00")

    # ---- 5. It does not call the till --------------------------------
    call = client.get("/api/pos/till-call", headers=head)
    if call.status_code == 200:
        body = call.json()
        called = []
        for key in ("bags", "items", "waiting", "calls"):
            value = body.get(key)
            if isinstance(value, list):
                called.extend(value)
        hit = [c for c in called
               if isinstance(c, dict) and c.get("sale_id") == sale_id]
        says(not hit,
             "and it does not call the till - a debt is not an interruption",
             f"{sale_no} is calling a cashier to the counter for money due "
             f"in thirty days. Every account bill of the month would, and "
             f"the real calls would be lost among them")

    # ---- 6. A closed account refuses ---------------------------------
    shut_sale, shut_no = a_bag(shop_id, branch_id, patient_id, 40.00,
                               account_id=shut_id)
    r = client.post(f"/api/pos/sales/{shut_sale}/pay", headers=head,
                    json={"payment_method": "account", "amount_tendered": 0})
    says(r.status_code == 400,
         "a closed account refuses the charge",
         f"charging a closed account answered {r.status_code} - a closed "
         f"account is the only hard stop there is, because the limit "
         f"deliberately only warns")
    if r.status_code == 400:
        said = (r.json().get("detail") or "").lower()
        says("paid off" in said or "pay" in said,
             "and says the debt can still be paid off",
             f"the refusal reads {said[:90]!r} - a pharmacy closing an "
             f"account still has to collect what is on it")

    # ---- 7. Nobody is not an account ---------------------------------
    orphan, orphan_no = a_bag(shop_id, branch_id, patient_id, 15.00)
    r = client.post(f"/api/pos/sales/{orphan}/pay", headers=head,
                    json={"payment_method": "account", "amount_tendered": 0})
    says(r.status_code == 400,
         "a sale with no account on it cannot go on account",
         f"{orphan_no} went on account with no account named "
         f"({r.status_code}) - that is a debt owed by nobody, which is the "
         f"unattributed balance the aged analysis keeps reporting")
    state = state_of(shop_id, orphan)
    says(state[0] == "pending",
         "and it is left exactly where it was, awaiting payment",
         f"the refused sale is now {state[0]!r}")

    for line in ok:
        print(f"   ok   {line}")
    for line in bad:
        print(f"   FAIL {line}")
    print()
    if bad:
        print(f"FAIL  a debt can go missing ({len(bad)} fault(s)).")
        return 1
    print("ok  a sale on an account is a debt, and the product can find it.")
    return 0


def plant() -> int:
    """Let the account branch fall through to the paid path, in a fresh process.

    This is the fault as it would really happen: not a deliberate sabotage but
    the branch simply not being there, which is what the code did before this
    phase and what it looks like on screen - a paid sale, indistinguishable
    from one somebody paid for.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "pos_router.py"
    # READ PRESERVING THE LINE ENDINGS, so the restore below puts the
    # file back byte for byte. Without `newline=""` here, `read_text`
    # translates on the way in and `write_text(..., newline="")` writes
    # back what it is holding - so a CRLF repo comes back LF and the
    # file is left rewritten end to end with no content change. A
    # whole-file line-ending diff is one nobody can review, and it sits
    # in the tree waiting for the next `git add -A` to sweep it into a
    # commit behind a real change.
    text = target.read_text(encoding="utf-8", newline="")

    # Identified by what it is - the test that sends an account sale down its
    # own path - rather than by a line number that moves.
    needle = 'if payment_method == "account":'
    if needle not in text:
        print("plant: the account branch is not where it was. Look again "
              "before trusting this guard.")
        return 1
    # `False and ...` keeps the block syntactically whole and stops it running,
    # so the sale falls through to the ordinary settlement below it.
    broken = text.replace(needle, 'if False and payment_method == "account":', 1)

    target.write_text(broken, encoding="utf-8", newline="")
    try:
        # A FRESH PROCESS, AND NO BYTECODE. This one has already imported the
        # module, and a planted module left cached outlives the restore - the
        # next honest run then fails on correct source.
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run(
            [sys.executable, "-B", "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, env=env, cwd=str(ROOT))
    finally:
        target.write_text(text, encoding="utf-8", newline="")

    caught = done.returncode != 0
    print(done.stdout[-1500:] if done.stdout else done.stderr[-800:])
    print()
    if caught:
        print("ok  the plant was caught: with the account branch disabled, "
              "the guard fails.")
        return 0
    print("FAIL  the plant was NOT caught. The guard passes whether or not "
          "the account branch runs, so it is checking nothing.")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
