"""A basket's lines each draw their own stock, from one reading of the shelf.

    python -E qa/a-basket-draws-each-line-from-its-own-lot.py
    python -E qa/a-basket-draws-each-line-from-its-own-lot.py --plant

WHY THIS EXISTS

The till used to read the shelf once per line and flush once per line, which
cost seven round trips a line - about 660ms of a cashier's wait each, on the
hosted database, growing with the basket. It now takes every line's lock
first, reads the whole basket's lots in ONE statement, and flushes once.

That makes two things true that were not true before, and both of them are
ways to hand out medicine that is not there:

  * TWO LINES OF ONE BASKET SHARE THE SHELF. A basket can name the same
    medicine twice - two boxes of the same thing, or a quantity typed again
    rather than edited - and the second line now walks lots the first line has
    already drawn down IN MEMORY, because nothing has been flushed in between.
    `consume_stock_fefo` re-applies `quantity_remaining > 0` to what it is
    handed for exactly that reason. Without it both lines take the same units,
    the shelf figure ends up right by luck in one place and wrong in another,
    and two batches go negative.

  * A LINE'S ALLOCATIONS NO LONGER NEED A FLUSH TO KNOW THEIR LINE. The
    allocation is given the `SaleItem` OBJECT instead of an id read back from
    the database, so the unit of work fills the foreign key in. If that
    reverts to an id that is still None, every lot drawn by every line belongs
    to no line, a void restores nothing, and the totals all still add up. See
    `a-batched-insert-keeps-the-line-with-its-script`, which is the same shape
    of fault one layer down.

And one thing that must NOT have changed: the prefetch has to refuse exactly
what the per-line read refused. Expired lots, quarantined lots and another
branch's lots are the whole of what `shelf_query` is for, and it is now the
one definition both paths use.

WHAT IT CHECKS

  one line, one lot          - the obvious case still draws and still files
  FEFO across two lots       - the nearest expiry empties first
  the same medicine twice    - the second line sees the first line's take
  one lot too far            - refused, in packs, with nothing drawn
  expired stock stays        - the prefetch refuses what the walk refused
  another branch stays       - and does not cross the shop
  every lot names its line   - no allocation is left parentless

Its own SQLite database. No network, no HTTP, no other pharmacy.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS. The plant runner is a subprocess and this parent still
# holds its own engine; a shared name kills the child on PermissionError
# before it runs a check, and a crash exits non-zero, which reads as "caught".
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-basket-shelf-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from sqlalchemy import event                                      # noqa: E402

from app import models, schemas, tenancy                          # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.routers import pos_router                                 # noqa: E402

Base.metadata.create_all(engine)

#: Every statement sent while `WATCH` is on, as "VERB table". The count is the
#: figure, not the local milliseconds: this runs on SQLite where a round trip
#: is 0.05ms, and production is Neon where it is about 95.
WATCH = {"on": False}
SENT: list[str] = []


@event.listens_for(engine, "before_cursor_execute")
def _sent(conn, cursor, statement, params, context, many):
    if not WATCH["on"]:
        return
    head = " ".join(statement.split())
    verb = head.split(" ", 1)[0].upper()
    if verb == "SELECT":
        table = head.split(" FROM ", 1)[-1].split(" ")[0] if " FROM " in head else "?"
    else:
        bits = head.split(" ")
        table = bits[2] if len(bits) > 2 else "?"
    SENT.append(f"{verb} {table}")

SOON = date.today() + timedelta(days=30)
LATER = date.today() + timedelta(days=400)
GONE = date.today() - timedelta(days=5)


class Shop:
    """One pharmacy, two branches, one cashier, and a dated shelf.

    Everything sold here is schedule 1 - P, over the counter - because a till
    may not sell a prescription line at all, and a fixture that quietly used
    one would be testing that refusal rather than the shelf.
    """

    def __init__(self, db):
        self.db = db
        shop = models.Pharmacy(name="Rushinga Pharmacies")
        db.add(shop)
        db.commit()
        self.gid = shop.id
        tenancy.set_current_pharmacy(self.gid)

        here = models.Branch(code="CHI", name="Chinamano",
                             pharmacy_id=self.gid, is_default=True)
        away = models.Branch(code="LOB", name="Lobengula",
                             pharmacy_id=self.gid)
        db.add_all([here, away])
        db.commit()
        self.here, self.away = here.id, away.id

        who = models.User(username="kdeshe", full_name="K Deshe",
                          password_hash="not-a-password", role="cashier",
                          branch_id=self.here, pharmacy_id=self.gid)
        db.add(who)
        db.commit()
        self.user = db.get(models.User, who.id)

    def product(self, name: str, *, per_pack: int, price: float) -> int:
        p = models.Product(name=name, strength="500mg",
                           schedule=1, unit_price=price, cost_price=1.0,
                           vat_rate=0.0, units_per_pack=per_pack,
                           quantity_on_hand=0, active=True,
                           pharmacy_id=self.gid)
        self.db.add(p)
        self.db.commit()
        return p.id

    def lot(self, product_id: int, *, units: int, expiry, branch=None,
            status: str = "active", number: str = "L1") -> int:
        b = models.StockBatch(product_id=product_id, batch_number=number,
                              expiry_date=expiry, quantity_received=units,
                              quantity_remaining=units, unit_cost=1.0,
                              status=status,
                              branch_id=self.here if branch is None else branch,
                              pharmacy_id=self.gid)
        self.db.add(b)
        p = self.db.get(models.Product, product_id)
        p.quantity_on_hand = (p.quantity_on_hand or 0) + units
        self.db.commit()
        return b.id

    def basket(self, lines) -> models.Sale:
        """Ring `lines` up as one sale, the way the endpoint does.

        `_basket_onto` and not the HTTP route, deliberately: the shelf, the
        locks and the single flush all live in that function, and a route
        would add a login, a drawer and a payment to a test about stock.
        """
        sale = models.Sale(sale_number=f"INV-T{len(lines)}-{os.getpid()}",
                           branch_id=self.here, cashier_id=self.user.id,
                           status="pending", pharmacy_id=self.gid)
        self.db.add(sale)
        self.db.flush()
        items = [schemas.SaleItemIn(product_id=pid, quantity=qty)
                 for pid, qty in lines]
        subtotal, vat = pos_router._basket_onto(
            self.db, sale, items, user=self.user, x_step_up="",
            pack_expiries=None, patient_id=None, acting=self.user)
        sale.subtotal, sale.vat_amount = subtotal, vat
        sale.total = round(subtotal + vat, 2)
        self.db.commit()
        return sale


def allocations(db, sale) -> dict[int, list[tuple[int, int]]]:
    """Per sale-item id, the (batch id, units) it drew."""
    out: dict[int, list[tuple[int, int]]] = {}
    rows = (db.query(models.BatchAllocation)
            .filter(models.BatchAllocation.reference == sale.sale_number).all())
    for a in rows:
        out.setdefault(a.sale_item_id, []).append((a.batch_id, a.quantity))
    return out


def left(db, batch_id: int) -> int:
    return int(db.get(models.StockBatch, batch_id).quantity_remaining or 0)


def on_hand(db, product_id: int) -> int:
    return int(db.get(models.Product, product_id).quantity_on_hand or 0)


def checks() -> list[str]:
    wrong: list[str] = []
    # `job_session` and NOT a bare `SessionLocal`: the tenant and branch
    # stamps are registered per session by `get_db`, and a session without
    # them writes rows with no pharmacy on them - which the scoping filter
    # then hides from the tenant they are about. See
    # `a-guard-gets-its-own-database`. It does not commit for itself.
    db = job_session()
    shop = Shop(db)

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    # ----- one line, one lot -------------------------------------------
    plain = shop.product("PARACETAMOL", per_pack=20, price=3.0)
    lot = shop.lot(plain, units=200, expiry=LATER)
    sale = shop.basket([(plain, 2)])
    drew = allocations(db, sale)
    say(sum(q for pairs in drew.values() for _b, q in pairs) == 40,
        "two packs of twenty came off the shelf as forty units "
        f"(drew {sum(q for pairs in drew.values() for _b, q in pairs)})")
    say(left(db, lot) == 160, f"the lot is down to 160 ({left(db, lot)})")
    say(on_hand(db, plain) == 160,
        f"and so is the shelf figure ({on_hand(db, plain)})")

    # ----- FEFO across two lots ---------------------------------------
    two = shop.product("IBUPROFEN", per_pack=10, price=4.0)
    near = shop.lot(two, units=25, expiry=SOON, number="NEAR")
    far = shop.lot(two, units=100, expiry=LATER, number="FAR")
    sale = shop.basket([(two, 3)])
    say(left(db, near) == 0 and left(db, far) == 95,
        "thirty units took the nearest expiry out first and five off the next "
        f"(near {left(db, near)}, far {left(db, far)})")

    # ----- THE HEADLINE: the same medicine twice in one basket ---------
    # THE FIRST LOT HOLDS EXACTLY ONE PACK, which is the arrangement that
    # tells the two versions apart. The first line empties it outright, so the
    # second line is handed a lot with nothing in it - and a walk that does not
    # re-check takes nought from it and files the nought.
    twice = shop.product("CETIRIZINE", per_pack=10, price=2.0)
    a = shop.lot(twice, units=10, expiry=SOON, number="A")
    b = shop.lot(twice, units=60, expiry=LATER, number="B")
    sale = shop.basket([(twice, 1), (twice, 2)])
    drew = allocations(db, sale)
    say(len(drew) == 2 and None not in drew,
        f"both lines own their own allocations ({sorted(drew)})")
    say(sum(q for pairs in drew.values() for _b, q in pairs) == 30,
        "thirty units in all for one pack and then two "
        f"({sum(q for pairs in drew.values() for _b, q in pairs)})")
    say(left(db, a) == 0,
        f"the first lot is emptied and not oversold ({left(db, a)})")
    say(left(db, b) == 40,
        f"the second line saw what the first one took ({left(db, b)})")
    say(on_hand(db, twice) == 40,
        f"and the shelf figure agrees with the lots ({on_hand(db, twice)})")

    # ----- one lot too far, refused in packs --------------------------
    short = shop.product("LORATADINE", per_pack=10, price=2.5)
    only = shop.lot(short, units=25, expiry=LATER)
    before = on_hand(db, short)
    refused = ""
    try:
        shop.basket([(short, 2), (short, 2)])
    except Exception as exc:                                  # noqa: BLE001
        refused = str(getattr(exc, "detail", exc))
    db.rollback()
    say("pack" in refused.lower(),
        f"four packs out of two and a half are refused in packs ({refused[:72]})")
    say(left(db, only) == 25 and on_hand(db, short) == before,
        f"and nothing left the shelf ({left(db, only)} of 25)")

    # ----- expired stock is still refused -----------------------------
    dated = shop.product("AMOXICILLIN", per_pack=10, price=5.0)
    dead = shop.lot(dated, units=90, expiry=GONE, number="EXPIRED")
    refused = ""
    try:
        shop.basket([(dated, 1)])
    except Exception as exc:                                  # noqa: BLE001
        refused = str(getattr(exc, "detail", exc))
    db.rollback()
    say(bool(refused) and left(db, dead) == 90,
        f"an expired lot is not sold by the basket read either ({refused[:60]})")

    # ----- another branch's stock stays there -------------------------
    far_shop = shop.product("CHLORPHENIRAMINE", per_pack=10, price=1.5)
    theirs = shop.lot(far_shop, units=80, expiry=LATER, branch=shop.away)
    refused = ""
    try:
        shop.basket([(far_shop, 1)])
    except Exception as exc:                                  # noqa: BLE001
        refused = str(getattr(exc, "detail", exc))
    db.rollback()
    say(bool(refused) and left(db, theirs) == 80,
        f"and the other shop's lot is not drawn on ({refused[:60]})")

    # ----- a quarantined lot stays quarantined ------------------------
    held = shop.product("METFORMIN", per_pack=10, price=6.0)
    pulled = shop.lot(held, units=70, expiry=LATER, status="quarantined")
    refused = ""
    try:
        shop.basket([(held, 1)])
    except Exception as exc:                                  # noqa: BLE001
        refused = str(getattr(exc, "detail", exc))
    db.rollback()
    say(bool(refused) and left(db, pulled) == 70,
        f"nor a lot pulled into quarantine ({refused[:60]})")

    # ----- no allocation is left parentless ---------------------------
    orphans = (db.query(models.BatchAllocation)
               .filter(models.BatchAllocation.sale_item_id.is_(None)).count())
    say(orphans == 0,
        f"every lot drawn names the line that drew it ({orphans} parentless)")

    # ----- AND NOTHING OF NOTHING -------------------------------------
    #
    # A walk handed a lot it has already emptied takes `min(0, wanted)` from
    # it, which is arithmetically harmless and files a BatchAllocation of nil
    # units and a StockMovement of minus nothing. Every total still adds up.
    # It is junk in the two tables a recall and a void are read out of, so it
    # is a fault here rather than an untidiness.
    nil_lots = (db.query(models.BatchAllocation)
                .filter(models.BatchAllocation.quantity == 0).count())
    nil_moves = (db.query(models.StockMovement)
                 .filter(models.StockMovement.quantity_delta == 0).count())
    say(nil_lots == 0 and nil_moves == 0,
        f"no lot was drawn on for nothing ({nil_lots} allocations, "
        f"{nil_moves} movements of nil)")

    # ----- AND THE COST, WHICH IS WHY ANY OF THIS CHANGED -------------
    #
    # The shelf and the basket are each read ONCE for the whole sale. Read
    # once a line instead and the answers are all still right - which is
    # exactly why this has to be measured rather than trusted: the fault is
    # invisible on a laptop and is six round trips of a cashier's wait on a
    # four line basket at the counter.
    four = [shop.product(f"VITAMIN-{n}", per_pack=10, price=1.0)
            for n in range(4)]
    for pid in four:
        shop.lot(pid, units=50, expiry=LATER, number=f"V{pid}")
    SENT.clear()
    WATCH["on"] = True
    shop.basket([(pid, 1) for pid in four])
    WATCH["on"] = False
    shelf_reads = sum(1 for x in SENT if x == "SELECT stock_batches")
    basket_reads = sum(1 for x in SENT if x == "SELECT products")
    say(shelf_reads == 1,
        f"a four line basket reads the shelf once ({shelf_reads} times)")
    say(basket_reads == 1,
        f"and reads the four medicines once ({basket_reads} times)")
    # Twenty, measured at nineteen. Twelve of the nineteen are the three
    # inserts a line, which SQLITE ALONE sends one at a time: it has no
    # sentinel for insertmanyvalues, so an ORM flush that asks for ids back
    # degrades to a statement a row. Postgres batches those three into
    # three, so this budget is a SQLite ceiling and production is well
    # under it. Putting the flush back inside the loop sends twenty-five.
    say(len(SENT) <= 20,
        f"and sends {len(SENT)} statements in all, where a flush a line "
        "sends twenty-five (budget 20)")

    db.close()
    return wrong


def report() -> int:
    wrong = checks()
    engine.dispose()
    SCRATCH.unlink(missing_ok=True)
    if wrong:
        print("\nA basket does not draw each line from its own lot:")
        for line in wrong:
            print("  - " + line)
        print("\nthe shelf is read once for the whole basket now, so one "
              "line's take has to be visible to the next one.")
        return 1
    print("\nok   each line draws its own stock, the second line of a "
          "medicine\n     sees the first one's take, and the one shelf "
          "read refuses what\n     the per-line read refused")
    return 0


#: Each plant is a real way to lose stock, and every one of them leaves the
#: receipt and the totals looking perfectly correct.
PLANTS = {
    # Two lines of one basket, and the second one walks a lot the first
    # emptied: nil-unit allocations and nil-unit movements, with every figure
    # on the receipt still correct.
    "the shelf handed over without re-checking what is left": (
        "backend/app/helpers.py",
        "        batches = [b for b in shelf.get(product.id, [])\n"
        "                   if (b.quantity_remaining or 0) > 0]",
        "        batches = list(shelf.get(product.id, []))"),
    "the allocation told the line by a number that is still None": (
        "backend/app/helpers.py",
        '            **({"sale_item": sale_item} if sale_item is not None\n'
        '               else {"sale_item_id": sale_item_id}),',
        "            sale_item_id=sale_item_id,"),
    "the one shelf read forgetting the expiry": (
        "backend/app/helpers.py",
        "        query = query.filter(may_go_out())",
        "        query = query.filter(True)"),
    "the one shelf read forgetting the branch": (
        "backend/app/helpers.py",
        "                     StockBatch.branch_id == branch_id))",
        "                     StockBatch.branch_id.isnot(None)))"),
    # THE ONE THAT MATTERS, and it is a cost rather than a wrong figure: the
    # shelf read per line is still CORRECT, which is how it stood for the life
    # of the till. Only the count says so.
    "the shelf read once a line again, which is right and slow": (
        "backend/app/routers/pos_router.py",
        "    shelf = helpers.shelf_for(db, [l.product_id for l in items], "
        "shelf_branch)",
        "    shelf = None"),
    # The old arrangement: read the rows, then lock them and read them AGAIN
    # because the first read may predate somebody else's commit. Correct, and
    # a round trip a basket dearer.
    "the basket read, then locked, then read again": (
        "backend/app/routers/pos_router.py",
        "              .populate_existing().all()}",
        "              .populate_existing().all()}\n"
        "    _concurrency.lock_products(db, list(basket.values()))"),
    "a flush back inside the loop, which unbatches every write": (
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
            # A FRESH PROCESS, and no bytecode: this one has already imported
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
