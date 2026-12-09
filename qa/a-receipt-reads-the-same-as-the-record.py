"""The reply a till prints from says exactly what the database ended up with.

    python -E qa/a-receipt-reads-the-same-as-the-record.py
    python -E qa/a-receipt-reads-the-same-as-the-record.py --plant

WHY THIS EXISTS

    "YEA BUT IT TAKES A WHITE A LITTLE WHILE TO GET THE RECIEPT PRINTED"

Nothing can print until the server answers, because the receipt carries the
invoice number. So the reply was moved to BEFORE the commit: a commit ends the
transaction, and reading the sale back afterwards costs a BEGIN as well as the
SELECT - about 95ms on the hosted database, with a customer waiting for a
slip.

THAT MAKES THE REPLY A DIFFERENT DOCUMENT FROM THE RECORD, unless it is
checked. It is now built from rows that are written but not yet committed, and
two things could make it lie:

  * `autoflush` is OFF in this product, so a query does not push the pending
    basket down by itself - and `one_sale_fully` uses `populate_existing`,
    which would read OVER the lines held in memory. The reply would come back
    with no lines on it and the receipt would print a total with nothing under
    it. See `an-unflushed-change-is-invisible-and-then-gone`.
  * anything the DATABASE fills in - a default, a trigger - is not in hand
    before the write reaches it.

So this takes a sale through the real endpoint, keeps the reply the till would
print from, reads the same sale back fresh AFTER the commit, and compares the
two documents field by field. They must be identical.

Its own SQLite database, its own HTTP client. No network.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import traceback
from datetime import date, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS: the plant runner is a subprocess and this parent holds
# its own engine; a shared name kills the child on PermissionError, and a
# crash exits non-zero, which reads as "caught".
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-receipt-reply-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from fastapi.testclient import TestClient                         # noqa: E402
from sqlalchemy import event                                      # noqa: E402

from app import auth, models, tenancy                             # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.main import app                                           # noqa: E402

Base.metadata.create_all(engine)

#: EVERY JOURNEY TO THE DATABASE, with the line of ours that sent it. A
#: statement, a BEGIN and a COMMIT each cost one: on the hosted database the
#: round trip IS the cost, about 95ms whatever it asks for, and
#: `before_cursor_execute` alone sees only the first of the three.
WATCH = {"on": False}
TRIPS: list[tuple[str, str]] = []

#: Work that happens AFTER the counter has its reply, and that nobody at a
#: till waits for. `TestClient` runs background tasks before it hands the
#: response back, so without this the ledger posting would be counted as part
#: of the cashier's wait - which is the exact opposite of what it is.
AFTERWARDS = ("posting.py", "filing.py", "supply_facts.py", "ledger.py",
              "periods.py")


def _who() -> str:
    """The deepest frame inside this product, which is who asked."""
    for frame in reversed(traceback.extract_stack()):
        path = frame.filename.replace("\\", "/")
        if "/backend/app/" in path:
            return f"{pathlib.Path(frame.filename).name}:{frame.lineno}"
    return "(outside the app)"


@event.listens_for(engine, "before_cursor_execute")
def _statement(conn, cur, statement, params, context, many):
    if WATCH["on"]:
        TRIPS.append((" ".join(statement.split())[:60], _who()))


for _name in ("begin", "commit", "rollback"):
    event.listen(engine, _name,
                 lambda *_a, _n=_name, **_k: (TRIPS.append((_n.upper(), _who()))
                                              if WATCH["on"] else None))


def waited_for() -> int:
    """How many of the recorded journeys happened before the reply."""
    for i, (_what, who) in enumerate(TRIPS):
        if any(tail in who for tail in AFTERWARDS):
            return i
    return len(TRIPS)

PASSWORD = "guard-only-not-a-real-password"
#: The most journeys a sale of this many lines may cost, counted on SQLite.
#: THE ONE-LINE CEILING IS EXACT, with no headroom, deliberately: the
#: saving being protected is one journey, and slack would let exactly
#: that slip back.
#:
#: The three-line one carries one, because `next_number` has a
#: conditional round trip of its own - it checks that the number it has
#: chosen is genuinely free only where the lock cannot already have
#: answered that, which is a question about what else the transaction has
#: done. Measured at 21 and 22 on identical runs. The exact ceiling above
#: is the one doing the work.
#:
#: If an honest change moves either, move the number and say in the
#: commit which journey was added and why it is worth 95ms at a counter.
BUDGET = {1: 15, 3: 22}
LATER = date.today() + timedelta(days=400)


def shop(db) -> tuple[str, list[int]]:
    """A pharmacy with a cashier, an open drawer, and three dated lots."""
    pharmacy = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(pharmacy)
    db.commit()
    gid = pharmacy.id
    tenancy.set_current_pharmacy(gid)

    branch = models.Branch(code="CHI", name="Chinamano", pharmacy_id=gid,
                           is_default=True)
    db.add(branch)
    db.commit()

    who = models.User(username="kdeshe", full_name="K Deshe",
                      password_hash=auth.hash_password(PASSWORD),
                      role="admin", branch_id=branch.id, pharmacy_id=gid)
    db.add(who)
    db.commit()

    # A drawer, or the till is refused before it reaches the code under test.
    db.add(models.Shift(user_id=who.id, till_no="1", draw_no="1",
                        opening_float=50.0, opened_at=datetime.utcnow(),
                        status="open", branch_id=branch.id, pharmacy_id=gid))
    db.commit()

    ids = []
    for n in range(3):
        # Schedule 1 is P, over the counter. A till may not sell anything
        # higher, and a fixture that used one would be testing the refusal.
        p = models.Product(name=f"PARACETAMOL {n} TABS 20S", strength="500mg",
                           schedule=1, unit_price=4.0 + n, cost_price=1.0,
                           vat_rate=0.0, units_per_pack=20,
                           quantity_on_hand=0, active=True, pharmacy_id=gid)
        db.add(p)
        db.commit()
        db.add(models.StockBatch(product_id=p.id, batch_number=f"L{n}",
                                 expiry_date=LATER, quantity_received=400,
                                 quantity_remaining=400, unit_cost=1.0,
                                 branch_id=branch.id, pharmacy_id=gid))
        p.quantity_on_hand = 400
        db.commit()
        ids.append(p.id)
    return who.username, ids


def differences(reply, record, path="") -> list[str]:
    """Every place the two documents disagree, named by its path."""
    out: list[str] = []
    if type(reply) is not type(record) and not (
            isinstance(reply, (int, float)) and isinstance(record, (int, float))):
        return [f"{path or 'the document'}: the reply is a "
                f"{type(reply).__name__} and the record a "
                f"{type(record).__name__}"]
    if isinstance(reply, dict):
        for key in sorted(set(reply) | set(record)):
            if key not in reply:
                out.append(f"{path}.{key}: missing from the reply")
            elif key not in record:
                out.append(f"{path}.{key}: in the reply and not the record")
            else:
                out += differences(reply[key], record[key], f"{path}.{key}")
    elif isinstance(reply, list):
        if len(reply) != len(record):
            return [f"{path}: the reply has {len(reply)} and the record "
                    f"{len(record)}"]
        for i, (a, b) in enumerate(zip(reply, record)):
            out += differences(a, b, f"{path}[{i}]")
    elif isinstance(reply, float) or isinstance(record, float):
        if abs(float(reply) - float(record)) > 0.0005:
            out.append(f"{path}: the reply says {reply} and the record {record}")
    elif reply != record:
        out.append(f"{path}: the reply says {reply!r} and the record {record!r}")
    return out


def checks() -> list[str]:
    wrong: list[str] = []
    # `job_session` and not a bare `SessionLocal`: the tenant stamp is
    # registered per session, and rows written without it carry no pharmacy.
    db = job_session()
    who, products = shop(db)
    db.close()

    # NOT inside the lifespan. `Base.metadata.create_all` above has already
    # built this schema, so there is nothing to migrate - and the startup
    # seeder expects a user called "admin" and would fail on a fixture that
    # names its cashier anything else.
    client = TestClient(app)
    token = client.post("/api/auth/login",
                        json={"username": who, "password": PASSWORD})
    if token.status_code != 200:
        return [f"the guard could not sign in ({token.status_code})"]
    head = {"Authorization": f"Bearer {token.json()['access_token']}"}

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    # ONE SALE FIRST, UNMEASURED. The first request through a fresh process
    # fills the permission and settings caches, so measuring it measures the
    # warm-up: 87 journeys where the next identical sale costs 15.
    client.post("/api/pos/sales", headers=head,
                json={"items": [{"product_id": products[0], "quantity": 1}],
                      "payment_method": "cash", "amount_tendered": 500.0})

    for lines, label in ((1, "one line"), (3, "three lines")):
        body = {"items": [{"product_id": p, "quantity": 1}
                          for p in products[:lines]],
                "payment_method": "cash", "amount_tendered": 500.0}
        TRIPS.clear()
        WATCH["on"] = True
        made = client.post("/api/pos/sales", json=body, headers=head)
        WATCH["on"] = False
        cost = waited_for()
        if made.status_code != 200:
            say(False, f"{label}: the sale was refused "
                       f"({made.status_code} {made.text[:120]})")
            continue
        reply = made.json()
        say(bool(reply.get("sale_number")),
            f"{label}: the reply carries the invoice number the receipt "
            f"prints ({reply.get('sale_number')})")
        say(len(reply.get("items") or []) == lines,
            f"{label}: and all {lines} line(s) are on it "
            f"({len(reply.get('items') or [])})")

        fresh = client.get(f"/api/pos/sales/{reply['id']}", headers=head)
        if fresh.status_code != 200:
            say(False, f"{label}: the sale could not be read back "
                       f"({fresh.status_code})")
            continue
        gaps = differences(reply, fresh.json())
        say(not gaps,
            f"{label}: the reply and the record are the same document"
            + ("" if not gaps else f" - {len(gaps)} difference(s): "
                                   + "; ".join(gaps[:4])))

        # AND WHAT IT COST TO SAY IT. The receipt cannot print until this
        # reply arrives, so every journey here is a customer waiting for a
        # slip - about 95ms each on the hosted database.
        #
        # These ceilings are SQLite's: twelve of a three-line sale's journeys
        # are the three inserts a line, which SQLite alone sends one at a time
        # because it has no insertmanyvalues sentinel. Postgres batches those,
        # and takes its advisory locks in one statement, so production sits
        # well under. Reading the reply after the commit instead of before it
        # puts one back; a flush inside the basket loop puts six back.
        ceiling = BUDGET[lines]
        say(cost <= ceiling,
            f"{label}: the cashier waits for {cost} journey(s) to the "
            f"database (ceiling {ceiling})")

    db = job_session()
    with tenancy.unscoped():
        nil = (db.query(models.BatchAllocation)
               .filter(models.BatchAllocation.quantity == 0).count())
    db.close()
    say(nil == 0, f"and no lot was drawn on for nothing ({nil})")
    return wrong


def report() -> int:
    wrong = checks()
    engine.dispose()
    SCRATCH.unlink(missing_ok=True)
    if wrong:
        print("\nThe reply the till prints from is not the record:")
        for line in wrong:
            print("  - " + line)
        print("\nit is built before the commit, so it has to be flushed and "
              "read, not assumed.")
        return 1
    print("\nok   the reply is built before the commit and says exactly what "
          "the\n     database ended up with, line for line")
    return 0


PLANTS = {
    # THE ONE THAT MATTERS. `autoflush` is off and `populate_existing` reads
    # over what is in memory, so without the flush the reply comes back with
    # no lines on it - and the receipt prints a total with nothing under it.
    "the reply read before the basket is flushed down": (
        "backend/app/routers/pos_router.py",
        "    db.flush()\n    reply = schemas.SaleOut.model_validate(",
        "    reply = schemas.SaleOut.model_validate("),
    # The journey this change removed, put back: a commit ends the
    # transaction, so a read after it costs a BEGIN as well as the SELECT. The
    # document is identical either way - only the count says so.
    "the reply read after the commit instead of before it": (
        "backend/app/routers/pos_router.py",
        "    db.flush()\n"
        "    reply = schemas.SaleOut.model_validate(_one_sale_fully(db, settled_id),\n"
        "                                           from_attributes=True)\n"
        "    db.commit()",
        "    db.commit()\n"
        "    reply = schemas.SaleOut.model_validate(_one_sale_fully(db, settled_id),\n"
        "                                           from_attributes=True)"),
    # And the one that unbatches every write in the basket.
    "a flush back inside the basket loop": (
        "backend/app/routers/pos_router.py",
        "        if authorised is not None:",
        "        db.flush()\n        if authorised is not None:"),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            # A fresh process, and no bytecode: this one has already imported
            # the module being rewritten, and a cached .pyc outlives the
            # restore and fails the next honest run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            path.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
