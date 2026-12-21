# -*- coding: utf-8 -*-
"""A sale moved off the till lands on an account somebody can be asked for.

WHAT WENT WRONG

`POST /api/pos/sales/{id}/transfer-to-account` stamped `transferred_at` and
stopped. Two things follow from that one line and they pull in opposite
directions:

  * `transferred_at` takes the sale OFF the awaiting-payment list. `till`
    filters on exactly that column, so the money stops being expected at the
    door the instant it is set.
  * Every account in this product is reached through `Sale.account_id` - the
    statement, the aged analysis, the balance on the account row, what a
    payment may be allocated against. `accounts_router` opens by stating the
    division this broke: "`Sale.patient_id` is who took it, `Sale.account_id`
    is who owes".

So a sale transferred this way left the COD list and arrived nowhere. It was
owed by nobody, appeared on no statement, aged in no bucket and could not be
paid off. A debt that cannot be found is worse than a debt nobody moved.

It had not bitten because the path had never been taken: of the 12
transferred sales on the live estate on 21 December 2026, all 12 carry an
account, every one put there by the till - which has always chosen the
account WITH the customer. Offering "Account" on the collect-payment dialog
is what would have started taking it.

AND A PATIENT CANNOT ANSWER "WHOSE ACCOUNT". There are 416 accounts at Care
Xpress and exactly ONE names a patient as its holder, so resolving the
account from the person at the counter would find nobody for almost every
sale - and where it did find somebody it would be a guess about whose bill
this is. The account is asked for.

WHAT IS CHECKED, by calling the endpoint rather than reading it

  it lands            the sale carries the account afterwards, and the
                      account's own statement lists it. Reading the source
                      for `account_id =` would pass on an assignment that
                      never reaches a statement.
  it is not paid      no tender is written and the status does not become
                      paid - "on account" is the absence of a payment.
  it refuses blind    a transfer naming no account, on a sale carrying
                      none, is refused with what to do about it, not
                      accepted into nowhere.
  a closed account    refuses, and says the debt can still be paid off.
  the old call works  a sale that already carries an account still
                      transfers on an empty body, because `SaleDetail`
                      posts one.

Run: python qa/a-transferred-sale-lands-on-an-account.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parent.parent
POS = ROOT / "backend" / "app" / "routers" / "pos_router.py"
sys.path.insert(0, str(ROOT / "backend"))

# A GUARD THAT WRITES GETS ITS OWN DATABASE, named before the app is
# imported: `database.py` builds its engine at import time.
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-transfer-lands-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-xfer-8823"
bad: list[str] = []
ok: list[str] = []


def says(good: bool, said: str, otherwise: str = "") -> None:
    (ok if good else bad).append(said if good else (otherwise or said))


def build():
    """A shop, a cashier, a patient, a hospital, and a closed clinic."""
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

            who = models.User(
                username="guardxfer", full_name="Guard Cashier",
                role="manager", pharmacy_id=shop.id, branch_id=branch.id,
                active=True, password_hash=auth.hash_password(PASSWORD))
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            db.add_all([who, patient])
            db.flush()

            live = models.CreditAccount(
                name="Guard General Hospital", account_number="ACC0001",
                pharmacy_id=shop.id, active=True, terms_days=30)
            shut = models.CreditAccount(
                name="Closed Mission Clinic", account_number="ACC0002",
                pharmacy_id=shop.id, active=True, terms_days=30,
                closed_at=datetime.utcnow())
            db.add_all([live, shut])
            db.flush()
            made = (shop.id, branch.id, patient.id, live.id, shut.id)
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
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            sale = db.get(models.Sale, sale_id)
            tenders = (db.query(models.SaleTender)
                         .filter(models.SaleTender.sale_id == sale_id).count())
            return (sale.status, sale.transferred_at, sale.account_id, tenders)


def run() -> int:
    from fastapi.testclient import TestClient

    shop_id, branch_id, patient_id, live_id, shut_id = build()
    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardxfer", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign in: {grant.status_code} {grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    # ---- 1. It lands, and the account can see it ----------------------
    sale_id, sale_no = a_bag(shop_id, branch_id, patient_id, 120.00)
    r = client.post(f"/api/pos/sales/{sale_id}/transfer-to-account",
                    headers=head, json={"account_id": live_id})
    says(r.status_code == 200,
         f"a sale can be put on a named account ({sale_no})",
         f"naming the account on {sale_no} answered {r.status_code}: "
         f"{r.text[:200]}")

    status, transferred, account_id, tenders = state_of(shop_id, sale_id)
    says(account_id == live_id,
         "the sale carries the account afterwards",
         "the sale was taken off the awaiting-payment list and carries NO "
         "account. `transferred_at` is set and `account_id` is not, so the "
         "debt is owed by nobody: it is on no statement, in no ageing "
         "bucket, and no payment can be allocated against it.")
    says(transferred is not None,
         "it is marked as moved off the till")
    says(status != "paid",
         "it is not marked paid - nobody has paid",
         f"the sale reads {status!r}. On account is the absence of a "
         f"payment; marking it paid writes the debt off in the act of "
         f"creating it.")
    says(tenders == 0,
         "no tender is written - there is nothing in a drawer to count",
         f"{tenders} tender(s) were written for a sale nobody paid for, so "
         f"a drawer counted at five o'clock will not balance.")

    # THE STATEMENT IS THE TEST, not the column. A column set and never
    # read is the same invisible debt wearing a tidier face.
    seen = client.get(f"/api/accounts/{live_id}/sales", headers=head)
    listed = [row.get("sale_number")
              for row in (seen.json().get("items") or [])] \
        if seen.status_code == 200 else []
    says(sale_no in listed,
         "and the account's own statement lists it",
         f"{sale_no} is not on the account's statement ({seen.status_code}). "
         f"Whoever is chasing this money has no way to find it.")

    # ---- 2. It refuses to move a debt to nobody -----------------------
    blind_id, blind_no = a_bag(shop_id, branch_id, patient_id, 45.00)
    r = client.post(f"/api/pos/sales/{blind_id}/transfer-to-account",
                    headers=head, json={})
    says(r.status_code == 400,
         "a transfer that names no account is refused",
         f"a sale with no account on it was transferred anyway "
         f"({r.status_code}). That is the unattributed debt the aged "
         f"analysis keeps reporting, created on purpose.")
    said = (r.text or "").lower()
    says("account" in said and ("choose" in said or "which" in said),
         "and the refusal says what to do about it",
         f"the refusal does not say to choose an account: {r.text[:200]}")
    _s, transferred, _a, _t = state_of(shop_id, blind_id)
    says(transferred is None,
         "and the refused sale is still awaiting payment",
         "the sale was taken off the awaiting-payment list even though the "
         "transfer was refused, so it is waiting nowhere at all.")

    # ---- 3. A closed account will not take it -------------------------
    shut_sale_id, _no = a_bag(shop_id, branch_id, patient_id, 60.00)
    r = client.post(f"/api/pos/sales/{shut_sale_id}/transfer-to-account",
                    headers=head, json={"account_id": shut_id})
    says(r.status_code == 400,
         "a closed account will not take a new charge",
         f"a closed account accepted a new charge ({r.status_code}).")
    says("paid off" in (r.text or "").lower(),
         "and says the balance can still be paid off",
         f"the refusal does not say the account can still be paid off, "
         f"which is the one thing somebody may still do with it: "
         f"{r.text[:200]}")

    # ---- 4. The call that posts an empty body still works -------------
    # `SaleDetail` posts `{}` against a sale that already carries its
    # account. Breaking that would take away the only route this product
    # had, in the act of fixing it.
    kept_id, kept_no = a_bag(shop_id, branch_id, patient_id, 80.00,
                             account_id=live_id)
    r = client.post(f"/api/pos/sales/{kept_id}/transfer-to-account",
                    headers=head, json={})
    says(r.status_code == 200,
         "a sale that already names its account still transfers on an "
         "empty body",
         f"the empty-body call was refused ({r.status_code}) on a sale that "
         f"already carries its account: {r.text[:200]}")
    _s, _tr, account_id, _t = state_of(shop_id, kept_id)
    says(account_id == live_id,
         "and it stays on that account")

    for line in ok:
        print(f"ok  {line}")
    for line in bad:
        print(f"FAIL: {line}")
    return 1 if bad else 0


PLANTS = [
    (POS,
     """    sale.account_id = account.id
    sale.transferred_at = datetime.utcnow()""",
     """    sale.transferred_at = datetime.utcnow()""",
     "the transfer stops stamping the account",
     "carries NO account"),
    (POS,
     """    if account is None:
        raise HTTPException(
            status_code=400,
            detail=("This sale does not say whose account to put it on, and "
                    "a balance with nobody owing it cannot be collected or "
                    "chased. Choose the customer's account."))""",
     """    if account is None:
        account = None""",
     "a debt is moved to nobody",
     "transferred anyway"),
    (POS,
     """    if not account.usable:
        raise HTTPException(
            status_code=400,
            detail=(f"{account.name} is closed, so nothing further can be "
                    f"charged to it. It can still be paid off."))

    sale.account_id = account.id""",
     """    sale.account_id = account.id""",
     "a closed account takes a new charge",
     "closed account accepted a new charge"),
]


def plant() -> int:
    bad_plants = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad_plants += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            # A FRESH PROCESS. This guard imports the app it plants into, so
            # rewriting an already-imported module tests nothing; and no
            # bytecode, or the planted module outlives the restore. See
            # `a-plant-needs-a-fresh-process`.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad_plants += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[-700:])
                bad_plants += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad_plants


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    raise SystemExit(run())
