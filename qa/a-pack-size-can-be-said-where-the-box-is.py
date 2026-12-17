# -*- coding: utf-8 -*-
"""The pack size can be answered by whoever is holding the box, and it says
what that does to the price.

WHAT WENT WRONG

Asked for, twice: "can we have an option for packs and units separately on
quantity, in the inventory adjustment modals."

The two fields were already built. They are gated on `packsMatter(each)` -
`units_per_pack > 1` - and the default for every product nobody has told us
about is 1. Measured at CareXpress:

    units_per_pack recorded                       2,753
    pack size only in the free-text column, >1      152
    recorded as "1" - genuinely single units      5,795
    nothing recorded at all                       8,693

So on roughly seven stocked lines in ten the dialog had no divisor and could
only show one field. The feature was not missing; its input was.

WHY THIS IS NOT A BACKFILL. The obvious fix is to read the 152 out of
`pack_size` and be done. `Product.per_unit()` is the pack price over the pack
size, so writing that column changes what a patient is charged. Checked
against what those products actually sold for, and it goes BOTH ways:
NITROFURANTOIN 100S is priced 28.00 and sells at 0.51, so it is priced per
pack and sold per unit and the correction helps; TADALAFIL 4S is priced 5.10
and sells at 5.10, so correcting it would quarter the price of a real sale.
136 of the 152 have never been sold at all, so there is no evidence either
way. A sweep would have moved live prices in both directions on no evidence.

So a person decides, one product at a time, at the moment they are holding
the box - and the screen says what the unit price becomes before they press.

WHAT IS CHECKED, by calling the endpoint

  it sets the pack size      and the product then splits into packs and loose.
  the unit price follows     pack price over pack size, reported both ways so
                             the dialog can say it before it is pressed.
  the books may not          it is a price change, so it is `stock.price` -
                             which a cashier DOES hold here, deliberately, so
                             the accountant is who this proves it with.
  nonsense is refused        nought and negatives never reach the column; a
                             division by them is how a shelf becomes infinite.

Run: python qa/a-pack-size-can-be-said-where-the-box-is.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "stock_router.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"pack-size-said-{os.getpid()}.sqlite")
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

PASSWORD = "Guard-Pack-2291"


def faults() -> list[str]:
    from fastapi.testclient import TestClient
    from app import branch_scope, models, tenancy
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine

    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Group")
        db.add(shop)
        db.flush()
        here = models.Branch(name="Guard Shop", code="GS",
                             pharmacy_id=shop.id, is_default=True, active=True)
        db.add(here)
        db.flush()
        #: AN ACCOUNTANT, NOT A CASHIER. `stock.price` is deliberately held
        #: by admin, manager, supervisor, pharmacist AND cashier - "the
        #: person who marks up the shelf in a small shop is the person on
        #: it" - so a cashier is the wrong role to prove a gate with. The
        #: books do not price the shelf, and that is who this refuses.
        for who, role in (("guardpricer", "manager"),
                          ("guardbooks", "accountant")):
            db.add(models.User(username=who, password_hash=hash_password(PASSWORD),
                               full_name=who, role=role, user_type="staff",
                               active=True, branch_id=here.id,
                               pharmacy_id=shop.id))
        #: Priced at what a PACK sells for, with no pack size recorded - the
        #: state 8,693 lines are in.
        thing = models.Product(name="Guard Valsartan 160mg", pharmacy_id=shop.id,
                               active=True, unit_price=14.25, cost_price=9.0,
                               units_per_pack=1, quantity_on_hand=60)
        db.add(thing)
        db.commit()
        pid = thing.id
        db.close()

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    bad: list[str] = []

    def signed_in(who: str) -> dict:
        grant = client.post("/api/auth/login",
                            json={"username": who, "password": PASSWORD})
        if grant.status_code != 200:
            bad.append(f"could not sign {who} in: {grant.status_code}")
            return {}
        return {"Authorization": f"Bearer {grant.json()['access_token']}"}

    # ---- somebody without stock.price may not move it -------------------
    books = signed_in("guardbooks")
    if books:
        refused = client.post(f"/api/products/{pid}/pack-size",
                              headers=books, json={"units_per_pack": 30})
        if refused.status_code != 403:
            bad.append(
                f"an accountant set the pack size ({refused.status_code}). "
                f"It divides the price, so answering 30 on a 14.25 line "
                f"moves one tablet to 0.475 - that is a price change and "
                f"belongs to whoever may change prices")

    pricer = signed_in("guardpricer")
    if not pricer:
        return bad

    # ---- nonsense never reaches the column ------------------------------
    for silly in (0, -5):
        said = client.post(f"/api/products/{pid}/pack-size",
                           headers=pricer, json={"units_per_pack": silly})
        if said.status_code == 200:
            bad.append(f"a pack size of {silly} was accepted; every price and "
                       f"every shelf figure is divided by it")

    # ---- and the real answer is taken, with its consequence named --------
    said = client.post(f"/api/products/{pid}/pack-size",
                       headers=pricer, json={"units_per_pack": 30})
    if said.status_code != 200:
        bad.append(f"the pack size could not be set: {said.status_code} "
                   f"{said.text[:160]}")
        return bad
    got = said.json()
    if got.get("units_per_pack") != 30:
        bad.append(f"the pack size came back as {got.get('units_per_pack')}")
    if abs(float(got.get("unit_price_was", 0)) - 14.25) > 0.001:
        bad.append(f"it did not report the price before "
                   f"({got.get('unit_price_was')}), so a dialog cannot show "
                   f"what is about to change")
    if abs(float(got.get("unit_price_now", 0)) - 0.475) > 0.001:
        bad.append(f"one unit prices at {got.get('unit_price_now')} rather "
                   f"than 14.25/30 = 0.475")

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        fresh = db.get(models.Product, pid)
        if fresh.per_pack != 30:
            bad.append(f"the product still reads {fresh.per_pack} per pack, "
                       f"so the dialog still cannot split the boxes")
        db.close()
    return bad


PLANTS = [
    (ROUTER,
     '                  _may=Depends(auth.requires("stock.price"))):',
     "                  ):",
     "the pack size stops being a price change",
     "an accountant set the pack size"),
    (ROUTER,
     "    units_per_pack: int = Field(..., ge=1, le=100000)",
     "    units_per_pack: int = 1",
     "nought and negatives are allowed through",
     "every shelf figure is divided by it"),
    (ROUTER,
     "    product.units_per_pack = max(1, int(body.units_per_pack))",
     "    product.units_per_pack = 1",
     "the answer is taken and thrown away",
     "still cannot split the boxes"),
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
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: the pack size can be said by whoever may price, it is "
              "refused to everybody else, and it reports what one unit costs "
              "before and after.")
    raise SystemExit(1 if problems else 0)
