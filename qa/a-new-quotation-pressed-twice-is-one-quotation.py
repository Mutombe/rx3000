# -*- coding: utf-8 -*-
"""Pressing "New quotation" twice does not make two.

WHAT WENT WRONG

Starting a quotation requires nothing - "the user comes to just add the
products" - so the button posts an empty body and the server writes a row.
Every press wrote one: a number spent, a line on the list, a draft naming
nobody. Somebody who opened one, was interrupted, came back and pressed it
again had two; a day of that is a column of empty drafts.

The quotations list is read weeks later, by a customer who says "you quoted
us in September" and nothing else, so it is the one screen that has to stay
searchable. Asked for in these words: "do not duplicate the quotation - if
the user has not changed anything, do not duplicate it in the list".

WHAT COUNTS AS A CHANGE

What somebody would have typed: a customer, a company, their reference, a
line. What `quotes.start` fills in by itself - the number, the dates, the
banking, the terms, the currency - is not work and must not count, or the
rule never fires and the fix is decorative.

WHAT IS CHECKED, by calling the endpoint rather than reading it

  pressed twice      one quotation, and the SAME one both times.
  after naming       a customer named on the first makes the second a new
                     one - the first is somebody's work now.
  after a line       the same, for a quotation with a line on it.
  somebody else's    a colleague's blank draft is never handed over.
  sent or accepted   only a DRAFT is reused; a quotation that has gone out
                     is a record.
  asked WITH details a post that names a customer always makes a new one,
                     because it is not the empty press this is about.

Run: python qa/a-new-quotation-pressed-twice-is-one-quotation.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "quotations_router.py"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-new-quotation-twice-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine
    from app.routers import quotations_router as qr

    Base.metadata.create_all(engine)
    bad: list[str] = []

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        me = models.User(username="g-me", full_name="A Quoter",
                         password_hash="x", role="manager",
                         pharmacy_id=shop.id)
        them = models.User(username="g-them", full_name="A Colleague",
                           password_hash="x", role="manager",
                           pharmacy_id=shop.id)
        db.add_all([me, them])
        db.flush()

        def press(user=me, **body):
            return qr.start_quotation(body, db, user)

        # 1. TWICE IS ONCE.
        first = press()
        again = press()
        if first["id"] != again["id"]:
            bad.append(
                "pressing New quotation twice made two quotations. Nothing "
                "had been typed into the first, so the second is a spent "
                "number and a blank row on a list people search.")

        # 2. UNTIL SOMEBODY TYPES SOMETHING. A named customer is work.
        held = db.get(models.Quotation, first["id"])
        held.customer_name = "Parirenyatwa"
        db.flush()
        third = press()
        if third["id"] == first["id"]:
            bad.append(
                "a quotation with a customer on it was handed back as the "
                "blank one, so somebody's work is what the next press opens.")

        # 3. A LINE IS WORK TOO.
        db.add(models.QuotationItem(quotation_id=third["id"],
                                    description="A MEDICINE", quantity=1,
                                    unit_price=10.0))
        db.flush()
        fourth = press()
        if fourth["id"] == third["id"]:
            bad.append(
                "a quotation with a line on it was handed back as the blank "
                "one, so the next press opens a quotation that is started.")

        # 4. NOT SOMEBODY ELSE'S.
        mine_now = press()
        theirs = press(user=them)
        if theirs["id"] == mine_now["id"]:
            bad.append(
                "a colleague was handed this user's blank draft. A quotation "
                "carries who prepared it, and that is not a thing to inherit "
                "by pressing a button.")

        # 5. ONLY A DRAFT.
        sent = db.get(models.Quotation, mine_now["id"])
        sent.status = "sent"
        db.flush()
        after = press()
        if after["id"] == mine_now["id"]:
            bad.append(
                "a quotation that has gone to the customer was reopened as "
                "the blank draft. Once it is sent it is a record.")

        # 6. ASKED WITH DETAILS, ALWAYS A NEW ONE.
        spare = press()
        named = press(customer_name="Someone Else")
        if named["id"] == spare["id"]:
            bad.append(
                "a post that named a customer was answered with an existing "
                "blank draft, so starting a quotation FOR somebody quietly "
                "reuses whatever was lying about.")
        db.rollback()
    return bad


PLANTS = [
    (ROUTER,
     '''        if spare is not None:
            return quotes.facts(db, _get(db, spare.id))''',
     '''        if False:
            return quotes.facts(db, _get(db, spare.id))''',
     "every press writes a new quotation again",
     "made two quotations"),
    (ROUTER,
     '''                         QuotationItem.id.is_(None))''',
     '''                         )''',
     "a quotation with lines on it counts as blank",
     "with a line on it"),
    (ROUTER,
     '''                 .filter(Quotation.prepared_by_id == user.id,''',
     '''                 .filter(Quotation.id > 0,''',
     "anybody's blank draft is handed over",
     "a colleague was handed"),
    (ROUTER,
     '''                         Quotation.status == "draft",''',
     '''                         Quotation.status != "zzz",''',
     "a sent quotation is reopened as a draft",
     "gone to the customer"),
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
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:700])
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
        print("PASS: an untouched blank draft is reused; anything somebody "
              "has typed into is left alone.")
    raise SystemExit(1 if problems else 0)
