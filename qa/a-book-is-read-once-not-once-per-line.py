# -*- coding: utf-8 -*-
"""The shorthand book is read once per request, and the worklist does not sort.

WHAT WAS WRONG

Dispensing was reported slow from the counter, and claims were blamed first.
Measured, the claims were not in it. Capturing a one-line script cost 78ms, of
which FOUR were the database. The other 74 were `services/sig`: every call to
`expand` rebuilt the whole shorthand book out of the database as 444 fully
instrumented ORM objects, and `book_for` underneath it built the same 444
again. That happens once per LINE, so a five-line script did it ten times and
threw away 4,440 objects to turn ten short strings into sentences.

Beside it, the worklist. It asks for one shop's scripts, newest first, fifty
of them, and nothing in the schema could answer "newest first" - so the
database found the shop's 26,542 rows and sorted every one of them to hand
back fifty. `USE TEMP B-TREE FOR ORDER BY`, on every draw of the screen, 34ms
a time.

WHAT THIS CHECKS

  1. CAPTURING SIX LINES COSTS WHAT CAPTURING ONE COSTS. Not "is fast" - a
     guard that measures milliseconds fails on a busy laptop and passes on a
     slow server. It counts questions put to the database, which is the thing
     that actually grew per line.

  2. HOLDING THE BOOK DID NOT CHANGE WHAT IT SAYS. The whole risk of a cache
     is that it is right once. A code added after the book was first read is
     found; one retired after it is gone; a pharmacy's own wording still wins
     over the shipped word, and still wins for the pharmacy that set it and
     not for the one next door.

  3. THE WORKLIST DOES NOT SORT THE WHOLE TABLE. Asked of the database
     itself, in its own words, because an ORDER BY that falls back to a sort
     is invisible from the outside until the table is big.

Run:  python -E qa/a-book-is-read-once-not-once-per-line.py
      python -E qa/a-book-is-read-once-not-once-per-line.py --plant
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-book-read-once.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "guard-book-read-once")
os.environ["SEED_DEMO_DATA"] = "0"

PASSWORD = "guard-book-9913"

bad: list[str] = []
good: list[str] = []


def says(ok: bool, said: str, otherwise: str = "") -> None:
    (good if ok else bad).append(said if ok else (otherwise or said))


def build():
    """Two shops, a dispenser in each, a patient and a medicine apiece."""
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session
    from app.migrate import run_migrations
    from app.services import sig

    Base.metadata.create_all(bind=engine)
    # The indexes below are added by the migration, not by the models, so a
    # guard that only creates the tables is asking a different database than
    # the one that runs.
    run_migrations(engine)

    made = {}
    with tenancy.unscoped():
        with job_session() as db:
            # The shipped book, which both shops read and neither owns.
            sig.seed_if_empty(db)
            db.commit()

        for key, name in (("ours", "Guard Pharmacy"),
                          ("theirs", "The Shop Next Door")):
            with job_session() as db:
                shop = models.Pharmacy(name=name, active=True)
                db.add(shop)
                db.flush()
                tenancy.set_current_pharmacy(shop.id)
                branch = models.Branch(name=f"{name} Counter",
                                       code=key.upper()[:4],
                                       pharmacy_id=shop.id)
                db.add(branch)
                db.flush()
                who = models.User(
                    username=f"guardbook{key}", full_name="Guard Dispenser",
                    role="pharmacist", pharmacy_id=shop.id,
                    branch_id=branch.id, active=True,
                    password_hash=auth.hash_password(PASSWORD))
                patient = models.Patient(
                    first_name="Tendai", last_name=f"Moyo {key}",
                    pharmacy_id=shop.id)
                doctor = models.Doctor(name="Dr Guard", pharmacy_id=shop.id)
                db.add_all([who, patient, doctor])
                db.flush()
                products = []
                for i in range(6):
                    p = models.Product(
                        name=f"Guard Medicine {key} {i}", pharmacy_id=shop.id,
                        sep_price=5.0, average_cost=2.0, schedule=2,
                        quantity_on_hand=500)
                    db.add(p)
                    products.append(p)
                db.flush()
                made[key] = {
                    "shop": shop.id, "user": who.id, "branch": branch.id,
                    "patient": patient.id, "doctor": doctor.id,
                    "products": [p.id for p in products],
                }
                db.commit()
            tenancy.set_current_pharmacy(None)
    return made


def run() -> int:
    from fastapi.testclient import TestClient
    from sqlalchemy import event, text

    from app import tenancy
    from app.database import SessionLocal, engine, job_session
    from app.services import sig

    world = build()

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)

    def sign_in(key):
        grant = client.post("/api/auth/login",
                            json={"username": f"guardbook{key}",
                                  "password": PASSWORD})
        if grant.status_code != 200:
            says(False, "", f"could not sign {key} in: {grant.status_code} "
                            f"{grant.text[:160]}")
            return None
        return {"Authorization": f"Bearer {grant.json()['access_token']}"}

    ours = sign_in("ours")
    if ours is None:
        return report()

    # ---------------------------------------------------------------- 1. cost
    asked = {"n": 0, "book": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _watch(conn, cur, statement, params, ctx, many):   # noqa: ANN001
        asked["n"] += 1
        # THE STATEMENTS THIS IS ACTUALLY ABOUT. Counting every question a
        # capture asks is too blunt to catch the fault: each line legitimately
        # looks up its own medicine, and with the shipped book held in the
        # process, reading it again per line costs one small query rather than
        # the 444 objects it used to. Counted by the tables, the healthy case
        # is a fixed two however many lines there are, and the fault is two
        # per line.
        if "dosage_abbreviation" in statement.lower():
            asked["book"] += 1

    def capture(lines: int) -> int:
        body = {
            "patient_id": world["ours"]["patient"],
            "doctor_id": world["ours"]["doctor"],
            "items": [{"product_id": pid, "dosage_instructions": "1t tds pc",
                       "quantity": 10, "supply_days": 30}
                      for pid in world["ours"]["products"][:lines]],
        }
        asked["n"] = asked["book"] = 0
        out = client.post("/api/prescriptions", headers=ours, json=body)
        if out.status_code >= 400:
            says(False, "", f"capturing {lines} line(s) was refused: "
                            f"{out.status_code} {out.text[:200]}")
        return asked["n"], asked["book"]

    capture(1)                      # warm whatever is warmed once
    one_all, one_book = capture(1)
    six_all, six_book = capture(6)
    event.remove(engine, "before_cursor_execute", _watch)

    # ONE REQUEST, ONE READING OF THE BOOK. Six lines may not cost six.
    says(six_book <= one_book + 1,
         f"six lines read the shorthand book {six_book} time(s), the same as "
         f"one line's {one_book} ({six_all} questions in all against "
         f"{one_all})",
         f"a six-line script went to the shorthand tables {six_book} times "
         f"against {one_book} for a one-line script. The book is being read "
         f"per line again - see services/sig.table, which holds it on the "
         f"session for exactly the length of one request")

    says(six_book <= 3,
         f"and it costs {six_book} question(s) a request, not one per line",
         f"capturing one script asked the shorthand tables {six_book} "
         f"questions. Held properly it is two: the fingerprint that says the "
         f"shipped book has not changed, and this dispenser's own overrides")

    # ------------------------------------------------- 2. and it still answers
    with job_session() as db:
        plain = sig.expand(db, "1t tds pc")
    says("three times a day" in plain and "after food" in plain
         and plain.startswith("Take"),
         f"the book still expands: {plain!r}",
         f"`1t tds pc` expanded to {plain!r}, which is not the sentence this "
         f"book has always produced")

    # A code added AFTER the book was first read has to be found.
    from app.models import DosageAbbreviation

    with job_session() as db:
        with tenancy.unscoped():
            db.add(DosageAbbreviation(
                code="zzq", expansion="with the guard's compliments",
                meaning="", category="timing", caution=""))
            db.commit()
    with job_session() as db:
        after = sig.expand(db, "1t zzq")
    says("with the guard's compliments" in after,
         "a code added after the book was first read is found",
         f"`zzq` was added to the book and `1t zzq` still expanded to "
         f"{after!r}. A held copy that cannot see a new code is a book that "
         f"silently stops at whatever it was when the server started")

    # And one retired after it is gone.
    with job_session() as db:
        with tenancy.unscoped():
            row = (db.query(DosageAbbreviation)
                     .filter(DosageAbbreviation.code == "zzq").first())
            row.active = False
            db.commit()
    with job_session() as db:
        gone = sig.expand(db, "1t zzq")
    says("with the guard's compliments" not in gone,
         "a code retired after it was read stops expanding",
         f"`zzq` was retired and `1t zzq` still expanded to {gone!r}")

    # A pharmacy's own wording wins - for that pharmacy, and not next door.
    with job_session() as db:
        tenancy.set_current_pharmacy(world["ours"]["shop"])
        sig.set_override(db, "tds", user_id=None, branch_id=None,
                         expansion="THREE TIMES A DAY, OUR WAY",
                         set_by="the guard")
        db.commit()
        # NAMED, because that is how the application calls it: `table`
        # consults the override book only where there is somebody to consult
        # it for, and every call site in the routers passes the dispenser.
        mine = sig.table(db, user_id=world["ours"]["user"])
        tenancy.set_current_pharmacy(world["theirs"]["shop"])
        theirs = sig.table(db, user_id=world["theirs"]["user"])
        tenancy.set_current_pharmacy(None)

    says(mine.get("tds") == "THREE TIMES A DAY, OUR WAY",
         "a pharmacy's own wording still wins over the shipped word",
         f"this pharmacy set its own wording for `tds` and the book still "
         f"says {mine.get('tds')!r}")
    says(theirs.get("tds") != "THREE TIMES A DAY, OUR WAY",
         "and it does not reach the shop next door",
         f"the shop next door reads `tds` as {theirs.get('tds')!r}, which is "
         f"this pharmacy's own wording. A held book that crosses a tenant "
         f"boundary is the worst thing in this file")

    # ------------------------------------------------- 3. the worklist's sort
    with SessionLocal() as db:
        if engine.dialect.name == "sqlite":
            plan = [str(r[-1]) for r in db.execute(text(
                "EXPLAIN QUERY PLAN "
                "SELECT prescriptions.id FROM prescriptions "
                "WHERE prescriptions.pharmacy_id = 1 "
                "ORDER BY prescriptions.created_at DESC LIMIT 50")).all()]
            sorted_whole = any("B-TREE FOR ORDER BY" in line for line in plan)
            says(not sorted_whole,
                 "the worklist is read in order instead of being sorted whole",
                 "asked for one shop's fifty newest scripts, the database "
                 "says it will sort the whole table first: "
                 + " / ".join(plan)
                 + ". An index on (pharmacy_id, created_at) removes that; see "
                   "WANTED_INDEXES in migrate.py")
        else:
            says(True, "the worklist's plan is only read on sqlite")

    return report()


def report() -> int:
    for line in good:
        print(f"  ok   {line}")
    if bad:
        print(f"\nFAIL  {len(bad)} fault(s)\n")
        for line in bad:
            print("  " + line)
        return 1
    print("\nthe shorthand book is read once a request, says the same thing "
          "it always said, and the worklist is read in order")
    return 0


PLANTS = [
    ("the book read again for every line",
     "backend/app/services/sig.py",
     "    db.info[key] = codes\n    return codes",
     "    return codes",
     "read per line again"),
    ("a held book that can never see a new code",
     "backend/app/services/sig.py",
     "        held = tuple(db.query(func.count(DosageAbbreviation.id),",
     "        return (0, 0)\n"
     "        held = tuple(db.query(func.count(DosageAbbreviation.id),",
     "added to the book and"),
    ("one pharmacy's own wording reaching the shop next door",
     "backend/app/services/sig.py",
     "    rows = (db.query(DosageAbbreviationOverride)\n"
     "            .filter(mine).filter(here).all())",
     "    from .. import tenancy as _t\n"
     "    with _t.unscoped():\n"
     "        rows = (db.query(DosageAbbreviationOverride)\n"
     "                .filter(mine).filter(here).all())",
     "which is this pharmacy's own wording"),
    ("the worklist sorting the whole table again",
     "backend/app/migrate.py",
     '    ("prescriptions", "ix_prescriptions_shop_newest",\n'
     '     ("pharmacy_id", "created_at")),\n',
     "",
     "sort the whole table first"),
]


def plant() -> int:
    """Each fault put back, one at a time, in a process that has read neither.

    A module this process has already imported cannot be re-imported from the
    edited file, so every plant is checked by running this guard again as a
    subprocess - see qa/a-plant-needs-a-fresh-process.
    """
    import subprocess

    ok = True
    for said, rel, find, replace, expect in PLANTS:
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        caught, why = False, ""
        try:
            if was.count(find) != 1:
                why = f"could not find the line to break in {rel}"
            else:
                with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
                    fh.write(was.replace(find, replace, 1))
                out = subprocess.run(
                    [sys.executable, "-E", str(Path(__file__).resolve())],
                    cwd=str(ROOT), capture_output=True, text=True)
                caught = out.returncode != 0 and expect in (out.stdout or "")
                if not caught:
                    why = (out.stdout or out.stderr or "").strip()[-260:]
        finally:
            with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
                fh.write(was)
        print(f"  ok   {said} is caught" if caught
              else f"  FAIL {said} was put back and nothing noticed. {why}")
        ok = ok and caught
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
