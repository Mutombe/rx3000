# -*- coding: utf-8 -*-
"""A till records what it took, on every way of taking it.

WHAT WENT WRONG

The till has two settlement paths. One writes a `SaleTender` row for each
payment and for the change. The other - one cash figure, or one card swipe,
which is HALF of everything the live pharmacy settles - stamped
`amount_tendered` on the sale and recorded nothing.

A comment in `pos_router` explained why that was fine: "A settled sale can get
away with `amount_tendered` alone because nothing asks it again."

Seven things ask it again. Every one of them grew its own fallback, each
reading the sale back and guessing what a tender row would have said outright:

  cashup.instrument_totals / system_totals   the cash office sheet
  cashup.taken_with_no_drawer                money handed in off a round
  shifts_router._totals                      the OPEN drawer's own screen
  shifts_router.takings                      takings per currency
  dispensary_performance                     the takings headline
  supply_facts.how_paid                      how the patient paid
  branch_scorecard                           takings per shop

Three of those guesses were wrong in production, and each cost real money to
find:

  254.25  missing from one month's takings headline - 32 sales the figure
          could not see, so a drawer counted against it came out over.
  every   ordinary cash sale reported as "On account", on the patient's own
          history and in every export that groups by it.
  814.36  of shortage invented against cashiers at CareXpress. A sale totalling
          154.00 where the scheme covered all but 21.00 left the sale saying
          total 154.00 and tendered 21.00 - indistinguishable, to a reader,
          from a 154.00 bill somebody underpaid. The drawer held 21.00. The
          sheet asked Charmaine for 154.00 and called her 133.00 short.

Each was fixed where it was found. The till went on not recording what it
took, so the next reader wrote the next fallback and the next wrong number
reached somebody's screen. THIS GUARD IS ABOUT THE CAUSE: money taken at a
counter is recorded as a payment, whichever screen took it.

WHAT IS CHECKED, by settling through the real handler and reading the rows back

  one cash figure        records a cash tender for what was handed over.
  change                 comes back out as a negative tender, so the drawer
                         is left holding the difference and not the note.
  one card swipe         records a card tender - 97 live card sales recorded
                         nothing at all, so no sheet could name the machine.
  A CLAIMED SALE         records the SHORTFALL the patient handed over, never
                         the bill the scheme is paying most of.
  a part payment         records what was found, as it already did.
  ITS BALANCE            records itself too. This is the shape no fallback
                         could ever have saved: the sale already has a tender,
                         so every reader judges it on its tenders alone and
                         money settled without one is invisible, not guessed
                         at. 19 live sales are marked paid with tender rows
                         that do not cover what the patient owed.
  an account sale        records NOTHING, because nothing went in a drawer -
                         and that must stay true.
  the cash office agrees the sheet reads those rows and lands on the money,
                         without any fallback being consulted.

Run: python qa/a-till-records-what-it-took.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "pos_router.py"

sys.path.insert(0, str(ROOT / "backend"))

#: Named for THIS process. A fixed name is a latent flake: the plant runner
#: starts a subprocess that builds the same fixture, and anything else running
#: this guard at the same time - a sweep over the whole of qa/, which is how
#: this was found - shares the file and one of them reads a half-built
#: database. It reports as a plant "saying the wrong thing", which sends
#: somebody hunting a bug in correct source.
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-till-records-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()


def _sweep_up() -> None:
    """Best effort. Windows holds the file open behind the engine, so a failure
    here is housekeeping, not a finding, and must not print over the verdict."""
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


class Asked:
    """What the till posts when it is not sending a list of tenders."""

    def __init__(self, part_payment: bool = False):
        self.tenders = None
        self.part_payment = part_payment


def faults() -> list[str]:
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine
    from app.routers import pos_router
    from app.services import cashup

    Base.metadata.create_all(engine)
    bad: list[str] = []
    opened = datetime.utcnow() - timedelta(hours=4)

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        group = models.Pharmacy(name="Guard Pharmacies")
        db.add(group)
        db.flush()
        gid = group.id
        branch = models.Branch(name="Counter", code="CNT", pharmacy_id=gid)
        db.add(branch)
        db.flush()
        bid = branch.id
        person = models.User(username="charmaine", password_hash="x",
                             full_name="Charmaine", role="cashier",
                             branch_id=bid, pharmacy_id=gid)
        db.add(person)
        db.flush()
        shift = models.Shift(user_id=person.id, branch_id=bid, pharmacy_id=gid,
                             opened_at=opened, opening_float=0.0)
        db.add(shift)
        db.flush()
        sid = shift.id

        aid = models.MedicalAid(name="CELLMED GUARD SCHEME",
                                scheme_code="GUARD", currency_code="USD")
        db.add(aid)
        db.flush()
        patient = models.Patient(pharmacy_id=gid, first_name="A", last_name="B")
        db.add(patient)
        db.flush()

        account = models.CreditAccount(pharmacy_id=gid, name="Guard Hospital",
                                       account_number="ACC-GUARD")
        db.add(account)
        db.flush()
        aid_id, patient_id, account_id = aid.id, patient.id, account.id
        db.commit()
        db.close()

    #: SETTLED WITH THE TENANT IN FORCE, which is what a request has.
    #:
    #: A tender is a `TenantMixin` row and the session stamps it. Settling
    #: unscoped would write every payment with no pharmacy - invisible to the
    #: shop that took the money - and the guard would never have noticed,
    #: because it reads the rows back with the same unscoped session that
    #: wrote them. All 652 tenders in production carry a pharmacy and these
    #: have to as well.
    token = tenancy.set_current_pharmacy(gid)
    try:
      with branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        person = db.get(models.User, db.query(models.User.id).scalar())
        shift = db.get(models.Shift, sid)
        aid = db.get(models.MedicalAid, aid_id)
        patient = db.get(models.Patient, patient_id)
        account = db.get(models.CreditAccount, account_id)

        def raise_sale(number, total, **how):
            row = models.Sale(sale_number=number, pharmacy_id=gid,
                              branch_id=bid, shift_id=sid,
                              cashier_id=person.id, currency_code="USD",
                              status="pending", total=total, subtotal=total,
                              created_at=opened + timedelta(minutes=10), **how)
            db.add(row)
            db.flush()
            return row

        def settle(sale, method, tendered, asked=None):
            pos_router._settle_payment(
                db, sale, method, tendered, 0, person,
                body_tenders=asked if asked is not None else Asked(),
                drawer_id=sid, acting=person, nothing_collected=True)
            db.flush()

        def tenders_on(sale):
            return (db.query(models.SaleTender)
                    .filter(models.SaleTender.sale_id == sale.id)
                    .order_by(models.SaleTender.id).all())

        def net(sale):
            return round(sum(float(t.amount_in_base or 0.0)
                             for t in tenders_on(sale)), 2)

        # ---- one cash figure, paid exactly -------------------------------
        exact = raise_sale("INV-EXACT", 10.0)
        settle(exact, "cash", 10.0)
        rows = tenders_on(exact)
        if len(rows) != 1:
            bad.append(f"a cash sale paid exactly recorded {len(rows)} "
                       f"payments, not one")
        elif rows[0].method != "cash" or net(exact) != 10.0:
            bad.append(f"a 10.00 cash sale recorded {rows[0].method} "
                       f"{net(exact)}")
        elif rows[0].shift_id != sid:
            bad.append("the payment does not name the drawer it went into")

        # ---- a twenty against a seven ------------------------------------
        changed = raise_sale("INV-CHANGE", 7.0)
        settle(changed, "cash", 20.0)
        rows = tenders_on(changed)
        back = [t for t in rows if t.is_change]
        if not back:
            bad.append("change was never recorded leaving the drawer, so a "
                       "20.00 note against a 7.00 sale reads as 20.00 taken")
        elif net(changed) != 7.0:
            bad.append(f"a 7.00 sale paid with 20.00 left {net(changed)} in "
                       f"the drawer, not 7.00")

        # ---- one card swipe ----------------------------------------------
        swiped = raise_sale("INV-CARD", 40.0)
        settle(swiped, "card", 0.0)
        rows = tenders_on(swiped)
        if len(rows) != 1 or rows[0].method != "card":
            bad.append(f"a card sale recorded {[r.method for r in rows]} "
                       f"instead of one card payment")
        elif net(swiped) != 40.0:
            bad.append(f"a 40.00 card sale recorded {net(swiped)}")

        # ---- THE ONE THE REPORT WAS ABOUT --------------------------------
        #: The scheme answered partial and the patient handed over the
        #: shortfall. `patient_liable` is what the till asks for; the rest
        #: arrives from the funder by bank transfer weeks later and was never
        #: in anybody's drawer.
        claimed = raise_sale("INV-CLAIMED", 154.0, patient_id=patient.id)
        db.add(models.Claim(sale_id=claimed.id, pharmacy_id=gid,
                            patient_id=patient.id, medical_aid_id=aid.id,
                            claim_number="CLM-GUARD", status="partial",
                            amount_claimed=153.0, amount_approved=132.86,
                            patient_liable=21.0, currency_code="USD"))
        db.flush()
        db.refresh(claimed)
        settle(claimed, "cash", 21.0)
        took = net(claimed)
        if took != 21.0:
            bad.append(f"a 154.00 sale where the scheme covered all but 21.00 "
                       f"recorded {took} as taken at the counter - the drawer "
                       f"held 21.00")

        # ---- a part payment -----------------------------------------------
        owing = raise_sale("INV-PART", 60.0, patient_id=patient.id)
        settle(owing, "cash", 20.0, asked=Asked(part_payment=True))
        if owing.status != "part_paid":
            bad.append(f"a short cash payment landed as {owing.status}")
        if net(owing) != 20.0:
            bad.append(f"a part payment of 20.00 recorded {net(owing)}")

        # ---- and the patient comes back with the balance -------------------
        #: THE WORST SHAPE OF THIS BUG, because the sale already HAS a tender.
        #:
        #: The part payment recorded 20.00. The balance was settled through the
        #: single-amount path, which recorded nothing - and because the sale
        #: had tenders, every reader judged it on its tenders alone and never
        #: consulted the fallback. 40.00 went into a drawer and no sheet in the
        #: product could see it. A fallback cannot save this one: the only fix
        #: is for the second settlement to record itself, like the first did.
        #:
        #: `nothing_collected` is False here, as it is for any sale the counter
        #: did not just create, so the balance is worked out from what the
        #: tenders already say was paid.
        pos_router._settle_payment(
            db, owing, "cash", 40.0, 0, person, body_tenders=Asked(),
            drawer_id=sid, acting=person, nothing_collected=False)
        db.flush()
        if owing.status != "paid":
            bad.append(f"a completed part payment landed as {owing.status}")
        if net(owing) != 60.0:
            bad.append(
                f"a 60.00 sale part-paid 20.00 and then finished with 40.00 "
                f"records {net(owing)} - the balance went into a drawer no "
                f"sheet can see, because a sale with tenders is read from "
                f"them and never from the fallback")

        # ---- on account, which is the absence of a payment ----------------
        on_account = raise_sale("INV-ACCOUNT", 88.0,
                                account_id=account.id, patient_id=patient.id)
        settle(on_account, "account", 0.0)
        if tenders_on(on_account):
            bad.append("an account sale recorded a payment into a drawer, and "
                       "nothing went into one - the pharmacy is owed")
        if on_account.status == "paid":
            bad.append("an account sale was marked paid, writing the debt off "
                       "in the act of creating it")

        # ---- and the cash office reads those rows -------------------------
        #: The point of recording it. Cash expected is 10.00 + 7.00 + 21.00 +
        #: 20.00 = 58.00, and the card is 40.00. Asked of the real sheet, not
        #: of the rows directly, because a guard on a proxy is not a guard.
        db.commit()
        cash = card = 0.0
        for row in cashup.instrument_totals(db, shift):
            if (row.get("method") or "") == "cash":
                cash = round(cash + float(row.get("in_base") or 0.0), 2)
            elif (row.get("method") or "") == "card":
                card = round(card + float(row.get("in_base") or 0.0), 2)
        if cash != 98.00:
            bad.append(f"the cash office makes the drawer {cash}, not 98.00 "
                       f"(10 exact + 7 after change + 21 shortfall + 60 on the "
                       f"sale part-paid then finished)")
        if card != 40.00:
            bad.append(f"the cash office makes the card total {card}, not 40.00")

        #: AND EVERY PAYMENT NAMES THE SHOP THAT TOOK IT.
        orphan = (db.query(models.SaleTender)
                  .filter(models.SaleTender.pharmacy_id.is_(None)).count())
        if orphan:
            bad.append(f"{orphan} payments were written with no pharmacy, so "
                       f"the shop that took the money cannot see them")

        db.close()
    finally:
        tenancy.reset_current_pharmacy(token)
    return bad


#: (file, what to find, what to break it to, label, what the run must say)
PLANTS = [
    (ROUTER,
     '''    code = currency.base_code()
    currency.record_tender(
        db, sale, method=payment_method, currency_code=code, amount=took,''',
     '''    code = currency.base_code()
    if False:
      currency.record_tender(
        db, sale, method=payment_method, currency_code=code, amount=took,''',
     "the till stops recording a single payment again",
     "recorded"),
    (ROUTER,
     '''    if change > 0.005:
        currency.record_tender(db, sale, method="cash", currency_code=code,
                               amount=change, is_change=True,
                               shift_id=drawer_id)''',
     '''    if False:
        currency.record_tender(db, sale, method="cash", currency_code=code,
                               amount=change, is_change=True,
                               shift_id=drawer_id)''',
     "change is not recorded leaving the drawer",
     "change"),
    (ROUTER,
     '''        sale.amount_tendered = amount_tendered
        sale.change_due = round(amount_tendered - amount_due, 2)
        took, change = amount_tendered, sale.change_due''',
     '''        sale.amount_tendered = amount_tendered
        sale.change_due = round(amount_tendered - amount_due, 2)
        took, change = sale.total, sale.change_due''',
     "the payment is recorded at the bill instead of what was handed over",
     "21.00"),
    #: THE OPPOSITE MISTAKE, and the easier one to make while closing this
    #: hole: recording a payment for a bill that went on account. Nothing was
    #: handed over - the pharmacy is owed - so a drawer counted against it
    #: comes up short by the whole bill, and the debt is written off in the
    #: act of creating it.
    (ROUTER,
     """        sale.transferred_at = sale.transferred_at or datetime.utcnow()
        sale.transferred_by_id = (acting or user).id""",
     """        sale.transferred_at = sale.transferred_at or datetime.utcnow()
        sale.transferred_by_id = (acting or user).id
        currency.record_tender(db, sale, method="account",
                               currency_code=currency.base_code(),
                               amount=sale.total, shift_id=drawer_id)""",
     "an account sale records money into a drawer",
     "nothing went into one"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:900])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: the till records what it took - a cash figure, its "
              "change, a card swipe and the shortfall on a claimed sale - and "
              "nothing at all when the bill went on account.")
    raise SystemExit(1 if problems else 0)
