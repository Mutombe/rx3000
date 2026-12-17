# -*- coding: utf-8 -*-
"""The unlinked-claims pile holds claims somebody could still be asked about.

WHAT WENT WRONG

"In the Rx unlinked claims - because we want their numbers to be correct -
make sure there are no reversed in there, or rejected ones."

The chip is a worklist. Its own sentence is "sent to a funder with no
prescription on file; if they ask, there is nothing to send", and it is read
as the pile to work down. A claim that was REFUSED had already been excluded,
with the reasoning written out: nobody rings up asking for the prescription
behind a claim they declined.

Exactly the same is true of a claim that was TAKEN BACK, and it was counted.

Measured on production when this was written, of the claims with no paper on
file at CareXpress:

    reversed    256      counted, and nobody will ever ask about one
    partial      79      real work
    approved     58      real work
    rejected     36      already excluded
    deferred      4      real work

So the chip read 397 against a real worklist of 140 - nearly two thirds of it
rows that cannot be acted on. A worklist that is mostly noise is one people
stop working down.

ONE DEFINITION OF "TAKEN BACK", which is the other half of this. The Reversed
chip answers the question with `Dispensing.reversed_at OR Claim.reversed_at
OR status == 'reversed'`, because a dispenser means either kind. This pile
has to exclude exactly what that chip shows, or two chips that are supposed
to partition the screen disagree about a row. The file already warns about
this in those words, so the expression is written once and called twice.

WHAT IS CHECKED, against a real database through the real query

  a refused claim      is not in the pile.
  a withdrawn claim    is not in the pile either, however it was withdrawn.
  a live one is        - part paid, approved, deferred, submitted all stay.
  the paper matters    a claim WITH its prescription on file is not in it.
  one definition       the Reversed chip and this exclusion use the same
                       expression, so no row can be in both or in neither.

Run: python qa/a-worklist-holds-only-work.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"worklist-work-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)


def faults() -> list[str]:
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine

    Base.metadata.create_all(engine)
    made: dict[str, int] = {}
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Group")
        db.add(shop)
        db.flush()
        branch = models.Branch(name="Guard Shop", code="GS",
                               pharmacy_id=shop.id, active=True)
        db.add(branch)
        db.flush()
        aid = models.MedicalAid(name="GUARD SCHEME", scheme_code="GS",
                                currency_code="USD")
        patient = models.Patient(pharmacy_id=shop.id, first_name="A",
                                 last_name="B")
        db.add_all([aid, patient])
        db.flush()
        #: The chain a dispensing hangs off: somebody dispensed something
        #: from a script. All of it NOT NULL, so none of it is optional.
        who = models.User(username="guarddispenser", password_hash="x",
                          full_name="Guard Dispenser", role="pharmacist",
                          user_type="staff", active=True,
                          branch_id=branch.id, pharmacy_id=shop.id)
        thing = models.Product(name="Guard Amoxicillin", pharmacy_id=shop.id,
                               active=True)
        script = models.Prescription(patient_id=patient.id,
                                     pharmacy_id=shop.id)
        db.add_all([who, thing, script])
        db.flush()
        item = models.PrescriptionItem(prescription_id=script.id,
                                       product_id=thing.id,
                                       pharmacy_id=shop.id, quantity=1)
        db.add(item)
        db.flush()

        #: One claim per state, each with NO paper on file, so the only
        #: thing separating them is the status this pile is supposed to
        #: read.
        states = [("approved", None), ("partial", None), ("deferred", None),
                  ("submitted", None), ("rejected", None),
                  ("reversed", None), ("submitted", datetime.utcnow())]
        for n, (status, taken_back) in enumerate(states):
            #: `claims.sale_id` is NOT NULL - a claim is always about a
            #: bill - so each one gets its own.
            sale = models.Sale(
                sale_number=f"INV-GUARD-{n}", pharmacy_id=shop.id,
                branch_id=branch.id, currency_code="USD",
                status="paid", total=10.0, subtotal=10.0)
            db.add(sale)
            db.flush()
            #: The real query starts at `Dispensing` and joins out to the
            #: sale and its claim, and `_taken_back` reads
            #: `Dispensing.reversed_at` - so a fixture of claims with no
            #: dispensings tests nothing: the join finds nothing and every
            #: row is excluded for the wrong reason.
            db.add(models.Dispensing(
                sale_id=sale.id, pharmacy_id=shop.id,
                prescription_item_id=item.id, dispensed_by_id=who.id,
                quantity=1))
            claim = models.Claim(
                sale_id=sale.id,
                pharmacy_id=shop.id, patient_id=patient.id,
                medical_aid_id=aid.id, currency_code="USD",
                claim_number=f"CLM-{n}-{status}", status=status,
                reversed_at=taken_back)
            db.add(claim)
            db.flush()
            key = f"{status}:{'back' if taken_back else 'live'}"
            made[key] = claim.id
        db.commit()
        db.close()
    return made


def pile() -> set[int]:
    """The ids the chip's own expression selects, asked of the real code."""
    from app import branch_scope, tenancy
    from app.database import SessionLocal
    from app.models import Claim
    from app.routers import dispensing_router as dr

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        #: Asked exactly the way the screen asks it - Dispensing outer
        #: joined to its sale and that sale's claim - so this is the real
        #: filter on the real shape and not a near neighbour of it.
        from app.models import Dispensing
        query = dr._with_claim(db.query(Dispensing))
        where = dr.view_condition("rx_claim_unlinked", db=db)
        got = {row[0] for row in
               query.filter(where).with_entities(Claim.id).all() if row[0]}
        db.close()
    return got


def check() -> list[str]:
    made = faults()
    bad: list[str] = []
    try:
        chosen = pile()
    except Exception as exc:  # noqa: BLE001
        return [f"the chip's own filter could not be asked: "
                f"{type(exc).__name__}: {exc}"]

    if made["rejected:live"] in chosen:
        bad.append("a REFUSED claim is in the unlinked pile. Nobody asks for "
                   "the prescription behind a claim they declined, so it is "
                   "a row that can never be worked")
    if made["reversed:live"] in chosen:
        bad.append(
            "a WITHDRAWN claim is in the unlinked pile. 256 of the 397 rows "
            "at the live pharmacy are these, so the worklist is mostly "
            "things nobody will ever be asked about")
    if made["submitted:back"] in chosen:
        bad.append("a claim carrying `reversed_at` is in the pile, so the "
                   "two kinds of reversal are being read differently here "
                   "and on the Reversed chip")
    for live in ("approved:live", "partial:live", "deferred:live",
                 "submitted:live"):
        if made[live] not in chosen:
            bad.append(f"a {live.split(':')[0]} claim with no paper on file "
                       f"is NOT in the pile, and it is exactly the work this "
                       f"chip exists to list")
    return bad


PLANTS = [
    (ROUTER,
     "                     not_(_taken_back()),",
     "",
     "withdrawn claims are counted as work again",
     "a WITHDRAWN claim is in the unlinked pile"),
    (ROUTER,
     '                     Claim.status != "rejected",\n'
     "                     not_(_taken_back()),",
     "                     not_(_taken_back()),",
     "refused claims are counted as work again",
     "a REFUSED claim is in the unlinked pile"),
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
                print("    " + said.strip().replace("\n", "\n    ")[:500])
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
    problems = check()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: the unlinked pile holds claims somebody could still be "
              "asked about, and neither the refused nor the withdrawn.")
    raise SystemExit(1 if problems else 0)
