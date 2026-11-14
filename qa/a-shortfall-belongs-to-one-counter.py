"""A shortfall is billed for what the funder left, and reaches the counter next door.

THE QUESTION THIS ANSWERS

A pharmacist dispenses, the funder accepts part of it, and a shortfall is
left. Three things have to be true before anybody at a counter can take that
money, and they are three different things:

  1. THE FIGURE. The till must ask for the shortfall and not the whole sale.
     Getting this wrong in one direction charges the patient for what their
     medical aid already paid; in the other it hands them the medicine and
     bills nobody.

  2. THE PLACE. A cashier standing in the same shop as the pharmacist who
     dispensed it must see the bag in their queue. A cashier in another shop
     must not: that is somebody else's patient at somebody else's counter,
     and their takings would be wrong at cash-up.

  3. THE SETTLEMENT. Taking it must close the sale, and taking part of it
     must leave the rest still owed and still in the queue - a shortfall
     settled in two goes is an ordinary afternoon.

NOT THE SAME CLAIM AS `a-shortfall-is-already-at-the-till.py`

That one proves the bag ARRIVES on the pending list with nothing called
afterwards. This one proves what is on it when it gets there: the right
figure, at one counter rather than all of them, and settling in one go or
two.

WHAT IT DELIBERATELY DOES NOT ANSWER

How fast the bag appears on the cashier's screen. That is not a figure in the
database, it is `EVERY` in `components/TillCall.tsx`, and it is read and
asserted at the bottom of this file so that the number in the answer cannot
drift away from the number in the product.

    python -E qa/a-shortfall-belongs-to-one-counter.py
"""
import os
import pathlib
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "shortfall.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine, SessionLocal           # noqa: E402
from app import branch_scope, models, tenancy                 # noqa: E402
from app.services import till                                 # noqa: E402

Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


def money(x):
    return f"{x:,.2f}"


# ---------------------------------------------------------------- the shop
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    group = models.Pharmacy(name="Zvandiri Pharmacies")
    db.add(group)
    db.commit()
    tenancy.set_current_pharmacy(group.id)

    avondale = models.Branch(name="Avondale", code="AVN", pharmacy_id=group.id)
    borrowdale = models.Branch(name="Borrowdale", code="BOR", pharmacy_id=group.id)
    db.add_all([avondale, borrowdale])
    db.commit()
    avn, bor = avondale.id, borrowdale.id

    # The pharmacist who dispenses, the cashier beside her, and a cashier in
    # the other shop. All three are placed, or the permissive default for an
    # unplaced user would make the third check pass for the wrong reason.
    bench = models.User(username="vanessa", password_hash="x",
                        full_name="Vanessa Chikoore", role="pharmacist",
                        branch_id=avn, pharmacy_id=group.id)
    counter = models.User(username="tsitsi", password_hash="x",
                          full_name="Tsitsi Mangena", role="cashier",
                          branch_id=avn, pharmacy_id=group.id)
    elsewhere = models.User(username="rudo", password_hash="x",
                            full_name="Rudo Katsande", role="cashier",
                            branch_id=bor, pharmacy_id=group.id)
    db.add_all([bench, counter, elsewhere])
    db.commit()
    bench_id, counter_id, elsewhere_id = bench.id, counter.id, elsewhere.id

    patient = models.Patient(first_name="Bradley", last_name="Nieva",
                             pharmacy_id=group.id)
    db.add(patient)
    db.commit()

    # The bag: $48.00 of medicine, dispensed at Avondale, not yet paid for.
    sale = models.Sale(sale_number="AVN-10041", total=48.00, status="pending",
                       branch_id=avn, patient_id=patient.id,
                       pharmacy_id=group.id)
    db.add(sale)
    db.commit()

    funder = models.MedicalAid(name="Generation Health", scheme_code="GEN")
    db.add(funder)
    db.commit()

    # The funder accepts $35.50 of it. $12.50 is the patient's.
    claim = models.Claim(sale_id=sale.id, claim_number="CLM-77120",
                         patient_id=patient.id, medical_aid_id=funder.id,
                         status="approved", amount_claimed=48.00,
                         amount_approved=35.50,
                         patient_liable=12.50, pharmacy_id=group.id)
    db.add(claim)
    db.commit()
    sale_id = sale.id
    group_id = group.id
    db.close()

print("\nA $48.00 bag, the funder takes $35.50, the patient owes $12.50.\n")

# ------------------------------------------------- 1. THE FIGURE
print("What the till asks for")
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    s = db.get(models.Sale, sale_id)
    share = till.scheme_share(s)
    owed = till.owed_on(s)
    check(abs(share - 35.50) < 0.005,
          f"the funder's share is ${money(share)}, which the till may not ask for")
    check(abs(owed - 12.50) < 0.005,
          f"the counter asks for ${money(owed)}, the shortfall and nothing else")
    check(abs(owed - s.total) > 0.005,
          f"it is not the whole ${money(s.total)}, which would charge for what "
          "the medical aid already paid")

    # A claim that was refused, taken back or never sent is not cover. These
    # are the product's own words, from `till.NO_COVER` and the status line on
    # the model: submitted | approved | partial | rejected | reversed |
    # deferred. Inventing a word here would test nothing.
    for dead in till.NO_COVER:
        s.claim.status = dead
        db.flush()
        check(abs(till.owed_on(s) - 48.00) < 0.005,
              f"a {dead} claim is no cover: the whole ${money(48.0)} is the patient's")

    # AND THE ONE THAT IS EASIEST TO GET WRONG. `submitted` is NOT in
    # NO_COVER - a claim that has been sent is a claim that might pay - so the
    # figure has to come from somewhere else, and it does: `patient_liable`
    # starts at the whole sale and only falls when the funder answers. If it
    # ever started at zero, a till would hand over medicine and bill nobody.
    s.claim.status = "submitted"
    s.claim.patient_liable = s.total
    db.flush()
    check(abs(till.owed_on(s) - 48.00) < 0.005,
          "a claim sent and not yet answered covers nothing yet: the counter "
          f"asks for the whole ${money(48.0)}")

    s.claim.status = "partial"
    s.claim.patient_liable = 12.50
    db.flush()
    check(abs(till.owed_on(s) - 12.50) < 0.005,
          "a partially approved claim leaves exactly the shortfall")

    s.claim.status = "approved"
    db.flush()

    # Part paid, then the rest.
    check(abs(till.owed_on(s, 5.00) - 7.50) < 0.005,
          "after $5.00 is taken, $7.50 is still owed and not $12.50 again")
    check(abs(till.owed_on(s, 12.50) - 0.0) < 0.005,
          "once the shortfall is in, nothing more is owed")
    check(abs(till.owed_on(s, 99.00) - 0.0) < 0.005,
          "an over-tender never asks the counter to hand money back")
    db.close()

# ------------------------------------------------- 2. THE PLACE
print("\nWho can see the bag")


def as_user(user_id):
    """The sales that person's own session would return, unsuspectingly."""
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        user = db.get(models.User, user_id)
        visible = branch_scope.for_user(db, user)
        db.close()
    # Scoped exactly as a request carrying that person's token would be, and
    # then an unsuspecting query - the plain kind somebody writes without
    # having read a word about branches. If that leaks, the design has failed
    # whatever any one router does.
    pharmacy = tenancy.set_current_pharmacy(group_id)
    branches = branch_scope.set_visible_branches(visible)
    try:
        db = SessionLocal()
        rows = (db.query(models.Sale)
                  .filter(models.Sale.status.in_(till.STILL_OWED))
                  .all())
        numbers = [r.sale_number for r in rows]
        db.close()
    finally:
        branch_scope.reset_visible_branches(branches)
        tenancy.reset_current_pharmacy(pharmacy)
    return numbers


at_counter = as_user(counter_id)
at_other = as_user(elsewhere_id)
check("AVN-10041" in at_counter,
      "the cashier at Avondale, beside the pharmacist who dispensed it, "
      "has the bag in her queue")
check("AVN-10041" not in at_other,
      "the cashier at Borrowdale does not: another shop's patient is not "
      "her takings to collect")

# AND THE ONE THAT WAS ACTUALLY WRONG.
#
# A sale written with NO branch is not hidden from everybody, it is shown to
# everybody: the filter keeps NULL on purpose so that rows written before
# branches existed stay visible. So an unplaced bag is offered to every
# counter in the group at once, and settles into none of their cash-ups.
#
# It happened whenever the dispensing account could see every branch -
# `branch_scope.stamp` answers from the request's scope, and an admin's scope
# names no single branch. Sixteen such bags were in CareXpress's queue when
# this was written, about $660 of shortfalls, each offered to three counters.
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    db.add(models.Sale(sale_number="NO-BRANCH", total=20.0, status="pending",
                       branch_id=None, pharmacy_id=group_id))
    db.commit()
    db.close()

check("NO-BRANCH" in as_user(counter_id) and "NO-BRANCH" in as_user(elsewhere_id),
      "a sale with no branch is offered to EVERY counter at once - which is "
      "why the dispensary must write the branch itself and not leave it to "
      "the stamp")

# The resolver both counters now share, against the three people who matter.
from app.services import branches as branch_svc                   # noqa: E402

with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    placed = db.get(models.User, bench_id)
    check(branch_svc.standing_branch(db, placed) == avn,
          "a pharmacist placed at one shop is standing in that shop")

    roaming = models.User(username="group", password_hash="x",
                          full_name="The Owner", role="admin",
                          all_branches=True, pharmacy_id=group_id)
    db.add(roaming)
    db.commit()
    # Nothing to go on, so the dispensary falls back the way the till does
    # rather than refusing - but it writes SOMETHING, which is the whole point.
    from app.routers import dispensing_router                     # noqa: E402
    stamped = dispensing_router._branch_of(db, roaming)
    check(isinstance(stamped, int) and stamped in (avn, bor),
          f"an account that can see every branch still writes a branch "
          f"({stamped}), so the bag lands in one queue and one cash-up")
    db.close()

# ------------------------------------------------- 3. THE SETTLEMENT
print("\nTaking the money")
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    s = db.get(models.Sale, sale_id)
    db.add(models.SaleTender(sale_id=s.id, method="cash", amount=5.00,
                             currency_code="USD", amount_in_base=5.00,
                             pharmacy_id=group_id))
    db.commit()
    taken = till.collected_on(db, [s.id]).get(s.id, 0.0)
    check(abs(taken - 5.00) < 0.005,
          f"${money(taken)} is recorded against the sale from the tender itself")
    check(abs(till.owed_on(s, taken) - 7.50) < 0.005,
          "$7.50 is still owed, so the bag stays in the queue")

    db.add(models.SaleTender(sale_id=s.id, method="cash", amount=7.50,
                             currency_code="USD", amount_in_base=7.50,
                             pharmacy_id=group_id))
    db.commit()
    taken = till.collected_on(db, [s.id]).get(s.id, 0.0)
    check(abs(till.owed_on(s, taken) - 0.0) < 0.005,
          "after the rest, nothing is owed and the shortfall is settled")
    check(abs(taken - 12.50) < 0.005,
          f"${money(taken)} was taken in total - the shortfall, not the sale")
    db.close()

# ------------------------------------------------- how fast, read from the source
print("\nHow fast it appears")
source = (ROOT / "frontend/src/components/TillCall.tsx").read_text(encoding="utf-8")
m = re.search(r"const EVERY = ([\d_]+);", source)
every = int(m.group(1).replace("_", "")) / 1000 if m else None
check(every is not None, "the counter's poll interval is stated in TillCall.tsx")
if every is not None:
    print(f"       the counter asks every {every:g}s, on every screen in the "
          "product, so nobody refreshes anything - but a bag can sit for up "
          f"to {every:g}s before it is seen")

print()
if failures:
    print(f"FAIL  {len(failures)} thing(s) a counter depends on")
    raise SystemExit(1)
print("ok  the shortfall is billed, scoped to the shop that dispensed it, and "
      "settles in one go or two")
