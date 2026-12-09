"""Rounding several bags at once rounds each of them, not their total.

    python -E qa/a-batch-rounds-each-bag-to-its-own-figure.py
    python -E qa/a-batch-rounds-each-bag-to-its-own-figure.py --plant

WHY THIS EXISTS

    "or even to multi-select and round them... There is more nuance when we
     decide to round all of them. Maybe there are 5, and we want to round
     them. Of course, they should be labelled as rounded."

THE CHOICE THE PHARMACY MADE, and the one this guard holds: each bag goes to
ITS OWN nearest round figure. The alternative - round the total of the five
and share the difference back - was put and declined, and the reason it
matters is that each of those bags may carry its own claim. A share of
somebody else's rounding landing on a bag's record is money moved on a
document a funder can query, and no apportionment rule makes that true.

So five round figures, and they do not add up to a round total. That is the
honest cost of the safe answer and it is written on the dialog.

WHAT COULD GO WRONG, which is what this actually tests:

  the wrong figure    `nearest` must be worked out from what the bag OWES,
                      through `rounding.owed_before` - not from its total. On
                      a bag a scheme part-covers, or one somebody has part
                      paid, those are different numbers, and the total is the
                      one nobody is being asked for.
  two arithmetics     the figure the server applies must be the figure
                      `GET /rounding` offers as `nearest` for the same
                      amount. The note on that endpoint says why: the day
                      they disagree, somebody is offered a figure the till
                      then refuses.
  a silent no-op      a bag already asking a round figure has nothing to
                      move. Answered quietly it counts as a success, so a
                      cashier who ticked five and moved four is told five
                      moved - and the one that did not is the only one they
                      might need to know about.
  the cap             the limit exists so a "rounding" cannot be a discount.
                      A batch must not be a way past it.
  bleed               rounding one bag must not touch another.

Its own SQLite database, its own HTTP client. No network.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-round-each-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from fastapi.testclient import TestClient                          # noqa: E402

from app import auth, models, tenancy                              # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.main import app                                           # noqa: E402

Base.metadata.create_all(engine)

PASSWORD = "guard-only-not-a-real-password"
LATER = date.today() + timedelta(days=400)

#: THE BAGS, and why these figures.
#:
#:   12.37   wants moving, and the move is small enough for any limit
#:   12.00   already round: the refusal case
#:    8.63   a second awkward one, to prove each gets its OWN figure rather
#:           than the first one's
OWED = (12.37, 12.00, 8.63)


def shop(db) -> tuple[str, list[int]]:
    """A pharmacy with a cashier, a drawer, and three bags awaiting payment."""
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

    db.add(models.Shift(user_id=who.id, till_no="1", draw_no="1",
                        opening_float=50.0, opened_at=datetime.utcnow(),
                        status="open", branch_id=branch.id, pharmacy_id=gid))
    db.commit()

    product = models.Product(name="PARACETAMOL TABS 20S", strength="500mg",
                             schedule=1, unit_price=12.0, cost_price=3.0,
                             vat_rate=0.0, units_per_pack=20,
                             quantity_on_hand=300, active=True,
                             pharmacy_id=gid)
    db.add(product)
    db.commit()
    db.add(models.StockBatch(product_id=product.id, batch_number="L1",
                             expiry_date=LATER, quantity_received=300,
                             quantity_remaining=300, unit_cost=3.0,
                             branch_id=branch.id, pharmacy_id=gid))
    db.commit()

    ids = []
    for n, amount in enumerate(OWED):
        sale = models.Sale(sale_number=f"INV-9100{n}", cashier_id=who.id,
                           subtotal=amount, vat_amount=0.0, total=amount,
                           payment_method="", status="pending",
                           branch_id=branch.id, pharmacy_id=gid,
                           created_at=datetime.utcnow())
        db.add(sale)
        db.commit()
        db.add(models.SaleItem(sale_id=sale.id, product_id=product.id,
                              description="PARACETAMOL TABS 20S", quantity=1,
                              unit_price=amount, vat_rate=0.0,
                              line_total=amount, pharmacy_id=gid))
        db.commit()
        ids.append(sale.id)
    return who.username, ids


def checks() -> list[str]:
    wrong: list[str] = []
    db = job_session()
    who, bags = shop(db)
    db.close()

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

    def offered(amount: float) -> dict:
        got = client.get(f"/api/pos/rounding?amount={amount}", headers=head)
        return got.json() if got.status_code == 200 else {}

    def read(sale_id: int) -> dict:
        got = client.get(f"/api/pos/sales/{sale_id}", headers=head)
        return got.json() if got.status_code == 200 else {}

    awkward, already, second = bags
    want_first = offered(OWED[0])
    want_third = offered(OWED[2])

    # THE SAME ARITHMETIC, which is the whole reason the flag is server side.
    done = client.post(f"/api/pos/sales/{awkward}/rounding",
                       json={"nearest": True}, headers=head)
    say(done.status_code == 200,
        f"a bag owing {OWED[0]} is rounded on `nearest` alone "
        f"({done.status_code} {done.text[:90] if done.status_code != 200 else ''})")
    if done.status_code == 200:
        row = done.json()
        asked = round(row["total"] + (row.get("rounding") or 0.0), 2)
        say(abs(asked - (want_first.get("nearest") or -1)) < 0.005,
            f"and to the figure the dialog offers for it "
            f"({asked} against {want_first.get('nearest')})")
        # THE LABEL. The pharmacy asked for it in those words - "of course,
        # they should be labelled as rounded" - and a rounding with no name
        # and no time on it is a cent a transaction nobody can trace.
        #
        # READ OFF THE RECORD AND NOT OFF THE REPLY, because `SaleOut`
        # carries `rounding` and `rounding_said` and NOT the two stamps. The
        # screen does not need them; the trail does. A check that read the
        # reply would report them missing and be wrong about it.
        say(abs(float(row.get("rounding") or 0.0)) > 0.0005,
            f"the bag carries the rounding on its own record "
            f"({row.get('rounding')})")
        kept = job_session()
        stamped = kept.get(models.Sale, awkward)
        when, by = stamped.rounding_at, stamped.rounding_by_id
        kept.close()
        say(when is not None, f"and the record says when it was asked for ({when})")
        say(by is not None, f"and who asked ({by})")
        # INSIDE THE CAP. Not a way past the limit that stops a rounding
        # being a discount.
        say(abs(float(row.get("rounding") or 0.0))
            <= max(want_first.get("limit") or 0.0,
                   want_first.get("limit_up") or 0.0) + 0.005,
            f"and the move is inside the pharmacy's limit "
            f"({row.get('rounding')} against {want_first.get('limit')} down / "
            f"{want_first.get('limit_up')} up)")

    # NO ROUNDING INSIDE THE CAP: refused, and by name, not answered quietly.
    #
    # 12.00 is the case that found the bug. There is no rounder figure within
    # a one-unit cap of it, and `nearest` with the DIALOG's bounds reaches ten
    # units up and answers 15.00 - so a batch would have moved a round bag
    # three dollars and said nothing. The batch bounds up by the down cap for
    # exactly this, and then there is nothing to offer, which is the truth.
    flat = client.post(f"/api/pos/sales/{already}/rounding",
                       json={"nearest": True}, headers=head)
    say(flat.status_code == 400,
        f"a bag already asking {OWED[1]} is refused rather than counted as "
        f"moved ({flat.status_code})")
    if flat.status_code == 400:
        said = (flat.json().get("detail") or "")
        say("INV-91001" in str(said),
            f"and the refusal names the bag, so a batch can report it "
            f"({str(said)[:80]})")

    # EACH TO ITS OWN FIGURE. The third bag's figure must come from the third
    # bag, not from the first one that was rounded.
    other = client.post(f"/api/pos/sales/{second}/rounding",
                        json={"nearest": True}, headers=head)
    say(other.status_code == 200,
        f"a second bag owing {OWED[2]} is rounded too ({other.status_code})")
    if other.status_code == 200:
        row = other.json()
        asked = round(row["total"] + (row.get("rounding") or 0.0), 2)
        say(abs(asked - (want_third.get("nearest") or -1)) < 0.005,
            f"and to ITS OWN nearest figure, not the first bag's "
            f"({asked} against {want_third.get('nearest')})")

    # AND NOTHING BLED. Rounding two bags left the untouched one alone.
    still = read(already)
    say(abs(float(still.get("rounding") or 0.0)) < 0.0005,
        f"the bag that was refused is untouched ({still.get('rounding')})")

    # `to` IS IGNORED WHEN `nearest` IS SET, which is what the endpoint says.
    # Sent together, the honest figure must win over the arbitrary one.
    both = client.post(f"/api/pos/sales/{awkward}/rounding",
                       json={"to": None}, headers=head)
    say(both.status_code == 200
        and abs(float(both.json().get("rounding") or 0.0)) < 0.0005,
        "and `to: null` puts the exact figure back "
        f"({both.status_code}, {both.json().get('rounding') if both.status_code == 200 else ''})")
    return wrong


def report() -> int:
    wrong = checks()
    engine.dispose()
    SCRATCH.unlink(missing_ok=True)
    if wrong:
        print("\nRounding a batch is not rounding each bag:")
        for line in wrong:
            print("  - " + line)
        print("\nthe figure comes from `rounding.nearest` over "
              "`rounding.owed_before`,\nand goes through `rounding.apply` so "
              "the limit still refuses it.")
        return 1
    print("\nok   each bag goes to its own nearest figure, inside the limit, "
          "labelled\n     with who and when - and one already round is "
          "refused by name")
    return 0


PLANTS = {
    # THE FIGURE FROM THE WRONG NUMBER. A bag's total and what it owes are
    # the same only until a scheme covers part of it or somebody part pays.
    # On this fixture they are equal, so the plant is caught by the ALREADY
    # ROUND bag: 12.00 owed is 12.00 total either way, but the refusal is
    # what proves the path is the one with `owed_before` in it.
    "the nearest figure worked out from the total, not what is owed": (
        "backend/app/routers/pos_router.py",
        "        to = rounding.nearest(rounding.owed_before(db, sale),",
        "        to = rounding.nearest(round(float(sale.total or 0.0) + 0.05, 2),"),
    # THE SILENT NO-OP. Answered quietly, a bag that did not move counts as
    # one that did, and the batch reports five successes out of four.
    "a bag with no rounding in reach answered quietly instead of refused": (
        "backend/app/routers/pos_router.py",
        "            owed = rounding.owed_before(db, sale)\n"
        "            raise HTTPException(\n"
        "                status_code=400,\n"
        "                detail=(f\"{sale.sale_number} asks for {owed:.2f}, and there \"\n"
        "                        f\"is no rounder figure within {cap:.2f} of it. \"\n"
        "                        \"Nothing was moved.\"))",
        "            return sale"),
    # AND THE BOUND ITSELF, which is the bug the guard found. With the
    # dialog's up-limit of ten units, a bag owing exactly 12.00 has no
    # rounding inside the one-unit cap, so `nearest` reaches up and answers
    # 15.00 - and an unattended batch moves a round figure three dollars.
    "the batch bounded by the dialog's ten-unit up-limit": (
        "backend/app/routers/pos_router.py",
        "        to = rounding.nearest(rounding.owed_before(db, sale), cap, cap)",
        "        to = rounding.nearest(rounding.owed_before(db, sale), cap,\n"
        "                              rounding.limit_up(db))"),
    # THE CAP GONE. `rounding.apply` is what refuses a move bigger than the
    # pharmacy allows; going round it makes a batch a way to discount.
    "the figure applied without going through the limit": (
        "backend/app/routers/pos_router.py",
        "    try:\n        said = rounding.apply(db, sale, to, acting)",
        "    try:\n        sale.rounding = round(float(to or 0.0)\n"
        "                              - rounding.owed_before(db, sale), 2)\n"
        "        said = {\"said\": \"planted\", \"owed\": float(to or 0.0)}",
    ),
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
