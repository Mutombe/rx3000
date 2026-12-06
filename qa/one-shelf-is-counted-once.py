"""The console's count and the Finish check count the same shelf.

    python -E qa/one-shelf-is-counted-once.py
    python -E qa/one-shelf-is-counted-once.py --plant

WHY THIS EXISTS

    "why do i keep seeing this error in the [Pay & Dispense] modal [3 lines
     want more than the shelf holds, starting with GLYDA DAPAGLIFLOZIN] ...
     its happening even when the stock is there"
    "is the quantity being calculated in packs ?"
    "so why is it appearing when the stock is there ?"
    "it still says 3 lines want more than the shelf holds, starting with
     ELTROXIN 50MCG (LEVOTHYROXINE) TABS"

It was not packs, and it was not undated stock. BOTH were investigated and
BOTH were wrong, and the second one was wrong after being written, type-checked
and nearly published - on the strength of a comment in `branches.py` that
flatly contradicted the line of code beneath it. The data settles it:

    ELTROXIN 50MCG (LEVOTHYROXINE) TABS
      products.quantity_on_hand = 870      <- the whole pharmacy
      Central Ave   shelf 15    check allows 15
      Chinamano     shelf 750   check allows 750
      Lobengula     shelf 105   check allows 105   (105 of them undated)

The two figures agree to the unit on every branch. What disagreed was the
number on the SCREEN: `get_prescription` returned each line's product straight
off the ORM, so `here` was null, and five places in `Dispense.tsx` read
`product.here ?? product.quantity_on_hand`. That fallback is not a smaller
version of the same number - it is the group's shelf. The table said 870 and
the check said 15, over one shelf holding 15.

The medicine search had sent `here` for weeks. A script loaded with `?rx=`
never went through it. Two doors into one console, one of them honest.

WHAT IT CHECKS

  undated stock may go out          - the pharmacy decided this; a guard that
                                      let it be undone would re-open the fault
                                      that shut Lobengula
  the two counts agree              - `_stock_here` against
                                      `on_hand_many(sellable_only=True)`,
                                      branch by branch, including the undated
                                      and the expired and the quarantined
  a loaded script carries `here`    - and it is the BRANCH figure, not the
                                      group's, which is the whole bug
  the short line names the shop     - `elsewhere` holds the other branches and
                                      never the one asking
  nothing falls back to the group   - no `?? quantity_on_hand` anywhere in the
                                      dispensary's branch figures

Its own SQLite database. No network.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS, because the plant runner is a SUBPROCESS and this
# parent is still holding its own engine open. A shared filename made every
# child die on `PermissionError: used by another process` before it ran a
# single check - and a plant whose subprocess crashes exits non-zero, which
# this runner reads as "caught". All four plants reported caught and not one
# of them had been tested. See `a-plant-needs-a-fresh-process`.
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-one-shelf-counted-once-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                  # noqa: E402
from app.database import Base, SessionLocal, engine               # noqa: E402

Base.metadata.create_all(engine)

TODAY = date.today()
DISPENSE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
SCRIPTS = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
BRANCHES = ROOT / "backend" / "app" / "services" / "branches.py"


class Shop:
    """One pharmacy, two shops, and a shelf built so a wrong answer shows.

    THE NUMBERS ARE DELIBERATELY NOT ROUND AND DELIBERATELY NOT EQUAL. The
    real fault was a figure that happened to be the sum of three branches, so
    a fixture where the group total and one branch's shelf could be confused
    for each other is the only one worth writing. Here the near shop holds 15,
    the far shop holds 750, and the product row says 870 - which is a number
    no shelf in this fixture holds.
    """

    def __init__(self, db):
        group = models.Pharmacy(name="Rushinga Pharmacies")
        db.add(group)
        db.commit()
        self.gid = group.id

        near = models.Branch(name="Rushinga Central", code="RC", pharmacy_id=self.gid)
        far = models.Branch(name="Rushinga Chimanda", code="RCH", pharmacy_id=self.gid)
        db.add_all([near, far])
        db.commit()
        self.near, self.far = near.id, far.id

        #: 870 on the product row: 15 + 750 + 105, which is exactly the trap.
        thyro = models.Product(name="Levothyroxine", strength="50mcg",
                               pharmacy_id=self.gid, quantity_on_hand=870,
                               units_per_pack=30, active=True)
        #: Nothing at the near shop at all, and 30 at the far one.
        glyda = models.Product(name="Dapagliflozin", strength="10mg",
                               pharmacy_id=self.gid, quantity_on_hand=120,
                               units_per_pack=1, active=True)
        db.add_all([thyro, glyda])
        db.commit()
        self.thyro, self.glyda = thyro.id, glyda.id

        db.add_all([
            # The near shop: 15 good, and three kinds of stock that is on the
            # premises. The undated five MAY go out; the expired and the
            # quarantined may not.
            models.StockBatch(product_id=self.thyro, branch_id=self.near,
                              batch_number="T-good", quantity_remaining=15,
                              expiry_date=TODAY + timedelta(days=300),
                              pharmacy_id=self.gid),
            models.StockBatch(product_id=self.thyro, branch_id=self.near,
                              batch_number="T-undated", quantity_remaining=5,
                              expiry_date=None, pharmacy_id=self.gid),
            models.StockBatch(product_id=self.thyro, branch_id=self.near,
                              batch_number="T-expired", quantity_remaining=40,
                              expiry_date=TODAY - timedelta(days=3),
                              pharmacy_id=self.gid),
            models.StockBatch(product_id=self.thyro, branch_id=self.near,
                              batch_number="T-held", quantity_remaining=60,
                              status="quarantined",
                              expiry_date=TODAY + timedelta(days=300),
                              pharmacy_id=self.gid),
            # The far shop, which is where the medicine actually is.
            models.StockBatch(product_id=self.thyro, branch_id=self.far,
                              batch_number="T-far", quantity_remaining=750,
                              expiry_date=TODAY + timedelta(days=300),
                              pharmacy_id=self.gid),
            models.StockBatch(product_id=self.glyda, branch_id=self.far,
                              batch_number="G-far", quantity_remaining=30,
                              expiry_date=TODAY + timedelta(days=300),
                              pharmacy_id=self.gid),
        ])
        db.commit()

        self.user = models.User(username="rutendo", password_hash="x",
                                full_name="Rutendo C", role="pharmacist",
                                branch_id=self.near, pharmacy_id=self.gid)
        patient = models.Patient(first_name="Nyarai", last_name="Masango",
                                 pharmacy_id=self.gid)
        db.add_all([self.user, patient])
        db.commit()

        rx = models.Prescription(patient_id=patient.id, rx_number="RX-ONE-SHELF",
                                 status="pending", pharmacy_id=self.gid)
        db.add(rx)
        db.commit()
        db.add_all([
            models.PrescriptionItem(prescription_id=rx.id, product_id=self.thyro,
                                    quantity=30, pharmacy_id=self.gid),
            models.PrescriptionItem(prescription_id=rx.id, product_id=self.glyda,
                                    quantity=28, pharmacy_id=self.gid),
        ])
        db.commit()
        self.rx = rx.id


# ---------------------------------------------------------------- the checks

def undated_stock_may_still_go_out(db, shop) -> list[str]:
    """The pharmacy's own decision, and the one a tidy-minded fix undoes.

    "JUST PUT THE MEDICINE WITH NO EXPIRY DATA... IF THE MEDICINE IS THERE USE
    THE MEDICINE, IF THEY WANT TO PUT THE EXPIRY DATE THEY WILL." Refusing it
    read a 288,170-unit shelf as 234 and closed a shop full of medicine.
    """
    from app.services import branches as svc
    allowed = svc.on_hand_many(db, [shop.thyro], shop.near,
                               sellable_only=True).get(shop.thyro, 0)
    wrong = []
    if allowed != 20:
        wrong.append(f"the near shop may hand over {allowed}, not 20 "
                     "(15 dated + 5 undated; the expired 40 and the held 60 "
                     "are on the premises and are not available)")
    return wrong


def the_table_and_the_check_count_the_same(db, shop) -> list[str]:
    """Two functions, two screens, one shelf - branch by branch.

    This is the property the whole complaint was about, and it has to be
    asserted on BOTH shops: a check that only looks at the one holding the
    stock cannot see a filter that drops a branch.
    """
    from app.routers.dispensing_router import _stock_here
    from app.services import branches as svc

    wrong = []
    for name, branch in (("near", shop.near), ("far", shop.far)):
        for pid, label in ((shop.thyro, "levothyroxine"), (shop.glyda, "dapagliflozin")):
            table = _stock_here(db, [pid], branch)[pid][0]
            check = svc.on_hand_many(db, [pid], branch,
                                     sellable_only=True).get(pid, 0)
            if table != check:
                wrong.append(f"{label} at the {name} shop: the table shows "
                             f"{table} and the check allows {check}")
    return wrong


def a_loaded_script_carries_this_branch_figure(db, shop) -> list[str]:
    """`?rx=` is the door the bug came through.

    `get_prescription` returned the ORM row, so every line's `here` was null
    and the console fell back to the group's 870. The figure that must come
    back is the NEAR shop's 20 - not 870, and not the far shop's 750.
    """
    from app.routers import prescriptions_router as rxr

    out = rxr.get_prescription(shop.rx, db=db, user=shop.user)
    lines = {i.product.id: i.product for i in (out.items or []) if i.product}
    wrong = []
    if set(lines) != {shop.thyro, shop.glyda}:
        return [f"the script came back with products {sorted(lines)}"]

    thyro = lines[shop.thyro]
    if thyro.here is None:
        wrong.append("the levothyroxine line carries no branch figure at all, "
                     "so the console falls back to the group's 870")
    elif thyro.here != 20:
        wrong.append(f"the levothyroxine line says {thyro.here} is here; "
                     "the near shop holds 20 (870 is the group, 750 the far shop)")
    if thyro.here_undated != 5:
        wrong.append(f"the levothyroxine line says {thyro.here_undated} still "
                     "need a date off the pack; five of the twenty do")

    glyda = lines[shop.glyda]
    if glyda.here != 0:
        wrong.append(f"the dapagliflozin line says {glyda.here} is here; "
                     "the near shop holds none of it")
    return wrong


def a_short_line_says_which_shop_has_it(db, shop) -> list[str]:
    """A shortfall nobody can act on is the complaint, not the answer.

    The medicine is at another CareXpress branch nearly every time, so the
    check carries the other shops - and must never carry the one asking,
    which would read as "Central Ave has 15" to somebody standing in it.
    """
    from app.routers import dispensing_router as dr

    lines = [{"product_id": shop.thyro, "quantity": 30},
             {"product_id": shop.glyda, "quantity": 28}]
    short = dr.stock_check(lines=lines, db=db, user=shop.user)
    by_id = {row["product_id"]: row for row in short}
    wrong = []
    if set(by_id) != {shop.thyro, shop.glyda}:
        return [f"the check reported {sorted(by_id)}; both lines are short "
                "at the near shop (20 of 30, and 0 of 28)"]

    for pid, label in ((shop.thyro, "levothyroxine"), (shop.glyda, "dapagliflozin")):
        where = by_id[pid].get("elsewhere") or []
        if not where:
            wrong.append(f"the {label} line does not say where the stock is; "
                         "the far shop holds it")
            continue
        if any(r["branch_id"] == shop.near for r in where):
            wrong.append(f"the {label} line offers the shop that is asking as "
                         "somewhere else to look")
        if where[0]["branch_id"] != shop.far:
            wrong.append(f"the {label} line names {where[0]['branch']} first; "
                         "the biggest shelf is the far shop's")

    thyro = by_id[shop.thyro]
    if (thyro["on_hand"], thyro["wanted"], thyro["short"]) != (20, 30, 10):
        wrong.append(f"the levothyroxine line reads {thyro['on_hand']} of "
                     f"{thyro['wanted']}, short {thyro['short']}; it is 20 of 30")
    return wrong


def the_console_never_shows_the_group_total(db, shop) -> list[str]:
    """Read off the source, because this is a fallback and not a branch.

    A fallback fires on the path nobody is testing, which is why the fault
    survived a fix to the search list: see `a-fallback-path-fix-is-not-the-fix`.
    So the rule is checked as a rule - `quantity_on_hand` may be written to
    and reported, and may never stand in for a branch's shelf.
    """
    wrong = []
    for line_no, line in enumerate(DISPENSE.read_text(encoding="utf-8")
                                   .splitlines(), 1):
        if "?? " in line and "quantity_on_hand" in line and "*" not in line:
            wrong.append(f"Dispense.tsx:{line_no} falls back to the whole "
                         f"pharmacy's shelf: {line.strip()[:72]}")
    if "def shelfHere" in DISPENSE.read_text(encoding="utf-8"):
        wrong.append("shelfHere is declared as Python in a .tsx file")
    return wrong


def main() -> int:
    db = SessionLocal()
    # SCOPED, LIKE A REQUEST. Every query the routers send is tenant-filtered,
    # so a guard that builds its fixture unscoped and then calls them finds
    # nothing and reads as a 404 rather than as a missing pharmacy. See
    # `a-probe-must-run-scoped`.
    with tenancy.unscoped():
        shop = Shop(db)
    tenancy.set_current_pharmacy(shop.gid)
    checks = [undated_stock_may_still_go_out,
              the_table_and_the_check_count_the_same,
              a_loaded_script_carries_this_branch_figure,
              a_short_line_says_which_shop_has_it,
              the_console_never_shows_the_group_total]
    bad = 0
    for check in checks:
        wrong = check(db, shop)
        name = check.__name__.replace("_", " ")
        if wrong:
            bad += len(wrong)
            print(f"FAIL  {name}")
            for line in wrong:
                print(f"        {line}")
        else:
            print(f"ok    {name}")
    db.close()
    engine.dispose()
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass
    if bad:
        print(f"\n{bad} problem(s).")
        return 1
    print("\n  one shelf, counted once: the table and the Finish check agree")
    print("  branch by branch, a loaded script carries the branch's own")
    print("  figure, and a short line names the shop that has the medicine.")
    print("\nok")
    return 0


#: Each plant is a way this has actually been got wrong, or was one edit away
#: from being got wrong, and each must be CAUGHT.
PLANTS = {
    "1": (SCRIPTS,
          "        shelf = _stock_here(db, [i.product.id for i in lines], _branch_of(db, user))",
          "        shelf = {}",
          "send a loaded script with no branch figure, so the console falls "
          "back to the group's 870 - the original fault, exactly"),
    "2": (DISPENSE,
          "const here = shelfHere(it.product) ?? 0;",
          "const here = Number(it.product.here ?? it.product.quantity_on_hand ?? 0);",
          "put the group-total fallback back on the table row"),
    "3": (BRANCHES,
          "        if not units or branch_id == not_branch_id:",
          "        if not units:",
          "offer the shop that is asking as somewhere else to look, so a "
          "dispenser at Central Ave is told Central Ave has it"),
    "4": (BRANCHES,
          "        query = query.filter(_h.may_go_out())",
          "        query = query.filter(StockBatch.expiry_date >= date.today())",
          "refuse undated stock, which is the fix that was nearly shipped and "
          "which closes a shop full of medicine"),
}


if __name__ == "__main__":
    if "--plant" in sys.argv:
        named = [a for a in sys.argv[sys.argv.index("--plant") + 1:]
                 if a in PLANTS]
        failed = []
        for key in (named or list(PLANTS)):
            path, frm, to, what = PLANTS[key]
            original = path.read_text(encoding="utf-8")
            if frm not in original:
                print(f"plant {key}: anchor gone from {path.name}; "
                      "the guard cannot prove itself.")
                raise SystemExit(2)
            print(f"\n--- plant {key}: {what}")
            try:
                path.write_text(original.replace(frm, to, 1), encoding="utf-8")
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                env.pop("DATABASE_URL", None)
                done = subprocess.run(
                    [sys.executable, "-E", str(pathlib.Path(__file__))],
                    capture_output=True, text=True, env=env)
                sys.stdout.write(done.stdout)
                sys.stdout.write(done.stderr[-600:] if done.returncode else "")
                code = done.returncode
            finally:
                path.write_text(original, encoding="utf-8")
            if code == 0:
                failed.append(key)
        if failed:
            print(f"\nPLANT(S) {', '.join(failed)} PASSED, "
                  "so the guard proves nothing there.")
            raise SystemExit(1)
        print("\nevery plant was caught, as they must be.")
        raise SystemExit(0)
    raise SystemExit(main())
