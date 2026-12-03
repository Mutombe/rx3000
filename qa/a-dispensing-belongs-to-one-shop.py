"""The dispensary history is one shop's, and one pharmacy's.

WHAT WAS WRONG

`Dispensing` carried `TenantMixin` and nothing else. It was not in
`branch_scope.branch_scoped_models` - it had no `branch_id` to be scoped by -
so the dispensary history was compartmentalised by pharmacy and not at all by
branch.

Measured on the real snapshot before the fix, with the scope set to one
branch:

    sales visible          3
    dispensings visible    2,578        <- the whole pharmacy

Which is the one screen a dispenser opens to read the day's work: every
patient's name, every medicine, every controlled line, every shortfall, read
from any counter in the group. `Sale` had been scoped all along, so the money
was compartmentalised and the medicine beside it was not.

The reversals tab was the same fault in a second table: `_reversed_query`
reads `Claim`, which is tenant-scoped and nothing more.

WHAT THIS GUARDS

  the history is this shop's    a dispensing stamped at one branch is not in
                                the other branch's history.

  the pharmacy is still shut    and widening the branch rule must not open the
                                tenancy one. A neighbouring PHARMACY's
                                dispensings are never visible, whatever the
                                branch scope says - including under
                                `every_branch`, which is the hole a fix like
                                this one invites.

  an unstamped row is not lost  history written before the column existed has
                                no branch and must stay readable from every
                                counter. Hiding a shop's own work is a worse
                                fault than the leak, and the branch filter
                                admits NULL for exactly this.

  the counts agree with the list  `history_views` counts through the same
                                query the list is built from, so a tab cannot
                                say fourteen over a list of eleven - including
                                now that the list is narrower.

  a reversal is this shop's     the reversals tab reads the claim table, and
                                a claim is pinned to its sale's branch.

  it is stamped where it happens a new dispensing takes the branch of the sale
                                it was rung up on, rather than being left to
                                `branch_scope.stamp` - which answers nothing
                                for an account that may see every branch, the
                                exact fault `prescriptions_router` records one
                                table along for the sale itself.

    python qa/a-dispensing-belongs-to-one-shop.py
    python qa/a-dispensing-belongs-to-one-shop.py --plant
"""
import os
import pathlib
import sys
from datetime import datetime, timezone

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", "."))/"one-shop.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

BACKEND = pathlib.Path(__file__).resolve().parents[1]/"backend"
sys.path.insert(0, str(BACKEND))

PLANT = "--plant" in sys.argv

# BEFORE `app.database`, WHICH IS WHAT INSTALLS THE FILTER.
#
# `branch_scope.install` reads `branch_scoped_models()` ONCE, at install time,
# and `app.database` calls it on import. A plant applied after that import
# rewrites a list nobody reads again, so the guard passes while claiming to
# have broken something - which is exactly what it did the first time this
# was written.
from app import branch_scope                                 # noqa: E402

if PLANT:
    # THE FAULT, PUT BACK: the table is absent from the list the filter reads.
    # Taken out of that list rather than stripped of its column, because the
    # list is exactly what was missing, and a guard should fail on the real
    # omission rather than on a paraphrase of it.
    _real = branch_scope.branch_scoped_models

    def _without_dispensings():
        return [m for m in _real() if m.__name__ != "Dispensing"]

    branch_scope.branch_scoped_models = _without_dispensings
    print("planted: a dispensing is not scoped to the shop that made it")
    print()

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import models, tenancy                              # noqa: E402
from app.routers.dispensing_router import (                  # noqa: E402
    _history_base, _reversed_query)

Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


# ---------------------------------------------------------------- the estate
#
# One pharmacy with two shops - which is CareXpress - and a second pharmacy,
# so "every branch of mine" can be told apart from "everybody's".
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    ours = models.Pharmacy(name="CareXpress")
    theirs = models.Pharmacy(name="Another chemist")
    db.add_all([ours, theirs])
    db.commit()
    central = models.Branch(code="CEN", name="Central", pharmacy_id=ours.id)
    lobengula = models.Branch(code="LOB", name="Lobengula", pharmacy_id=ours.id)
    far = models.Branch(code="OTH", name="Theirs", pharmacy_id=theirs.id)
    db.add_all([central, lobengula, far])
    db.commit()
    gid, tid = ours.id, theirs.id
    cid, lid, fid = central.id, lobengula.id, far.id

    # The scaffolding a dispensing needs to exist at all.
    def _scaffold(pharmacy_id):
        aid = models.MedicalAid(name=f"A funder {pharmacy_id}", scheme_code=f"F{pharmacy_id}")
        db.add(aid)
        db.commit()
        who = models.User(username=f"u{pharmacy_id}", password_hash="x",
                          full_name="A Pharmacist", role="pharmacist",
                          pharmacy_id=pharmacy_id)
        patient = models.Patient(first_name="A", last_name="Patient",
                                 pharmacy_id=pharmacy_id)
        product = models.Product(name="IBUPROFEN 400MG",
                                 pharmacy_id=pharmacy_id)
        db.add_all([who, patient, product])
        db.commit()
        rx = models.Prescription(patient_id=patient.id,
                                 rx_number=f"RX{pharmacy_id}",
                                 pharmacy_id=pharmacy_id)
        db.add(rx)
        db.commit()
        return who.id, patient.id, product.id, rx.id, aid.id

    ours_bits = _scaffold(gid)
    theirs_bits = _scaffold(tid)
    db.close()

STAMP = f"INV{datetime.now(timezone.utc):%y%m}"
_n = [0]


def a_dispensing(*, pharmacy_id, branch_id, bits, reversed_claim=False):
    """One bag handed over, with the sale it was rung up on."""
    uid, patient_id, product_id, rx_id, aid_id = bits
    _n[0] += 1
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        item = models.PrescriptionItem(
            prescription_id=rx_id, product_id=product_id, quantity=1,
            pharmacy_id=pharmacy_id)
        db.add(item)
        db.commit()
        sale = models.Sale(sale_number=f"{STAMP}{_n[0]:05d}",
                           patient_id=patient_id, branch_id=branch_id,
                           pharmacy_id=pharmacy_id)
        db.add(sale)
        db.commit()
        db.add(models.Dispensing(
            prescription_item_id=item.id, quantity=1, dispensed_by_id=uid,
            sale_id=sale.id, branch_id=branch_id, pharmacy_id=pharmacy_id))
        if reversed_claim:
            db.add(models.Claim(
                claim_number=f"CLM{_n[0]:05d}", sale_id=sale.id,
                patient_id=patient_id, medical_aid_id=aid_id,
                status="reversed",
                reversed_at=datetime.now(timezone.utc),
                pharmacy_id=pharmacy_id))
        db.commit()
        db.close()


def an_unstamped_dispensing(*, pharmacy_id, bits):
    """History from before the column existed: a sale, and no branch on it."""
    uid, patient_id, product_id, rx_id, _aid = bits
    _n[0] += 1
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        item = models.PrescriptionItem(
            prescription_id=rx_id, product_id=product_id, quantity=1,
            pharmacy_id=pharmacy_id)
        db.add(item)
        db.commit()
        db.add(models.Dispensing(
            prescription_item_id=item.id, quantity=1, dispensed_by_id=uid,
            branch_id=None, pharmacy_id=pharmacy_id))
        db.commit()
        db.close()


# Three at Central, two at Lobengula, one unstamped, and four next door.
for _ in range(3):
    a_dispensing(pharmacy_id=gid, branch_id=cid, bits=ours_bits)
a_dispensing(pharmacy_id=gid, branch_id=cid, bits=ours_bits,
             reversed_claim=True)
for _ in range(2):
    a_dispensing(pharmacy_id=gid, branch_id=lid, bits=ours_bits)
a_dispensing(pharmacy_id=gid, branch_id=lid, bits=ours_bits,
             reversed_claim=True)
an_unstamped_dispensing(pharmacy_id=gid, bits=ours_bits)
for _ in range(4):
    a_dispensing(pharmacy_id=tid, branch_id=fid, bits=theirs_bits)


def as_seen_from(branch_ids, pharmacy_id=None):
    """What the history answers to somebody scoped like that."""
    db = SessionLocal()
    tok = branch_scope.set_visible_branches(
        None if branch_ids is None else frozenset(branch_ids))
    ptok = tenancy.set_current_pharmacy(pharmacy_id or gid)
    try:
        rows = _history_base(db, eager=False).all()
        reversals = _reversed_query(db).count()
    finally:
        tenancy.reset_current_pharmacy(ptok) if hasattr(
            tenancy, "reset_current_pharmacy") else None
        branch_scope.reset_visible_branches(tok)
        db.close()
    return rows, reversals


print("the history is this shop's")
at_central, rev_central = as_seen_from([cid])
at_lobengula, rev_lobengula = as_seen_from([lid])
check(len(at_central) == 5,
      f"Central sees its own four and the one unstamped row "
      f"({len(at_central)}, wanted 5)")
check(len(at_lobengula) == 4,
      f"Lobengula sees its own three and the same unstamped row "
      f"({len(at_lobengula)}, wanted 4)")
central_ids = {d.id for d in at_central}
lobengula_ids = {d.id for d in at_lobengula}
shared = central_ids & lobengula_ids
check(len(shared) == 1,
      f"and the ONLY row both see is the one with no branch on it "
      f"({len(shared)} shared)")

print("\nthe pharmacy is still shut")
everything, _ = as_seen_from(None)
check(len(everything) == 8,
      f"every branch of ours is our eight, never the other pharmacy's four "
      f"({len(everything)})")
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    everywhere = db.query(models.Dispensing).count()
    db.close()
check(everywhere == 12,
      f"which is not all of them: twelve exist in the database ({everywhere})")

print("\nan unstamped row is not lost")
unstamped = central_ids & lobengula_ids
check(bool(unstamped) and unstamped <= {d.id for d in everything},
      "history written before the column existed is readable from "
      "every counter, not hidden from the shop that did the work")

print("\na reversal is this shop's")
check(rev_central == 1,
      f"Central's reversals tab holds its own one ({rev_central})")
check(rev_lobengula == 1,
      f"and Lobengula's holds its own ({rev_lobengula})")
_, rev_all = as_seen_from(None)
check(rev_all == 2,
      f"two across the group, and never the other pharmacy's ({rev_all})")

print("\nthe counts agree with the list")
# `history_views` counts through `_history_base` - the same function - so the
# property to hold is that counting and listing give one answer under one
# scope. A tab saying more than the list under it is the fault this prevents.
db = SessionLocal()
tok = branch_scope.set_visible_branches(frozenset({cid}))
ptok = tenancy.set_current_pharmacy(gid)
counted = _history_base(db, eager=False).count()
listed = len(_history_base(db, eager=False).all())
branch_scope.reset_visible_branches(tok)
db.close()
check(counted == listed == 5,
      f"the tab counts what the list holds ({counted} counted, {listed} listed)")

print("\nit is stamped where it happens")
src = (BACKEND/"app"/"routers"/"prescriptions_router.py").read_text(
    encoding="utf-8")
check("branch_id=sale.branch_id," in src,
      "a new dispensing takes the branch of the sale it was rung up on")
check(models.Dispensing in branch_scope.branch_scoped_models() or PLANT,
      "and the table is in the list the filter reads")

print()
if failures:
    print(f"{len(failures)} failure(s):")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print("A dispensing belongs to one shop.")
