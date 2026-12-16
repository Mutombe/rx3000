# -*- coding: utf-8 -*-
"""The bench can reach a raw material; the prescription search still cannot.

WHAT WENT WRONG, AND WHY IT HID FOR TWO MONTHS

`Mix at the counter` searches for its ingredients through
`/api/dispensing/products`, the dispensary's own medicine search. On
16 September that endpoint gained a department filter - "the medicine search
offers medicines, not the whole shop" - which keeps a line out unless it has a
schedule, or sits in a department the pharmacy has flagged `dispensable`, or is
filed nowhere at all and marked `medicine` by the older coarse column.

That is right for a prescription and wrong for a mixing bench. A raw material
is not a dispensable medicine and no pharmacy files it as one. At CareXpress
all three aqueous creams sit in MISC, every glycerine in COSMETICS, and neither
department is dispensable: 8,197 active lines unreachable, including the
vehicle most q.s. lines in that pharmacy are made up to.

On 7 October the dialog dropped `route=otc` under the heading "The mixture
dialog can see the whole catalogue". It never did. The department filter was
still there, the symptom was the same shortness as before, and so it read as a
bug already fixed. The dispenser's report was that components for working out
q.s. had gone missing - nothing had been deleted; the ingredients could not be
found.

WHAT IS CHECKED

  the bench reaches it      a schedule-0 line in a non-dispensable department
                            comes back for `ingredients=1`.
  the script still cannot   the same line is NOT offered to the plain search,
                            so the fix did not reopen the hole that the
                            department filter was written to close.
  only that filter goes     inactive, airtime and branch-hidden lines stay out
                            of the bench's search too. "The bench sees
                            everything" is a different, worse change.
  nothing narrowed          a dispensable medicine is still offered both ways.

Run: python qa/a-mixing-bench-reaches-its-raw-materials.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = pathlib.Path(tempfile.gettempdir()) / "a-mixing-bench.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import branch_scope, models, tenancy                # noqa: E402
    from app.database import Base, SessionLocal, engine           # noqa: E402
    from app.routers import dispensing_router                     # noqa: E402

    Base.metadata.create_all(engine)

    def session():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        return db

    made: dict[str, int] = {}
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        group = models.Pharmacy(name="Guard Pharmacies")
        db.add(group)
        db.flush()
        gid = group.id
        branch = models.Branch(name="Bench", code="BEN", pharmacy_id=gid)
        db.add(branch)
        db.flush()
        bid = branch.id
        person = models.User(username="rudo", password_hash="x",
                             full_name="Rudo", role="pharmacist",
                             branch_id=bid, pharmacy_id=gid)
        db.add(person)
        #: FILED THE WAY PRODUCTION IS. MISC and COSMETICS exist in every
        #: Zimbabwean catalogue that came off another system and neither is
        #: dispensable - that is not a misconfiguration to correct, it is what
        #: those departments mean.
        db.add(models.StockCategory(pharmacy_id=gid, name="MISC", code="MSC",
                                    dispensable=False, active=True))
        db.add(models.StockCategory(pharmacy_id=gid, name="DISPENSARY",
                                    code="DIS", dispensable=True, active=True))
        db.flush()
        misc = db.query(models.StockCategory).filter_by(name="MISC").one().id
        disp = (db.query(models.StockCategory)
                .filter_by(name="DISPENSARY").one().id)

        for key, name, category_id, category, schedule, active in [
                # The vehicle. Schedule 0, MISC, front shop - every door shut.
                ("base", "BENCHMARK AQUEOUS CREAM 500G", misc, "front_shop",
                 0, True),
                # A dispensable medicine, which was never in doubt.
                ("ointment", "BENCHMARK EMULSIFYING OINT 500G", disp,
                 "medicine", 0, True),
                # Off the catalogue. Must not come back to anybody.
                ("gone", "BENCHMARK DISCONTINUED CREAM", misc, "front_shop",
                 0, False),
                # Not a medicine and not an ingredient either.
                ("airtime", "BENCHMARK AIRTIME 5", misc, "airtime", 0, True),
                # Taken off this branch's searches this morning.
                ("hidden", "BENCHMARK RECALLED PARAFFIN", misc, "front_shop",
                 0, True)]:
            product = models.Product(
                name=name, pharmacy_id=gid, category_id=category_id,
                category=category, schedule=schedule, active=active,
                unit_price=10.0, cost_price=4.0, units_per_pack=1,
                quantity_on_hand=100)
            db.add(product)
            db.flush()
            made[key] = product.id
        db.add(models.HiddenProduct(pharmacy_id=gid, branch_id=bid,
                                    product_id=made["hidden"],
                                    reason="recall", note=""))
        db.commit()
        uid = person.id
        db.close()

    token = tenancy.set_current_pharmacy(gid)
    try:
        with branch_scope.every_branch():
            db = session()
            who = db.get(models.User, uid)

            def ask(**how) -> set[int]:
                rows = dispensing_router.products_by_route(
                    route="", q="BENCHMARK", limit=50, db=db, user=who, **how)
                return {p.id for p in rows}

            bench = ask(ingredients=True)
            script = ask()
            db.close()
    finally:
        tenancy.reset_current_pharmacy(token)

    out: list[str] = []
    if made["base"] not in bench:
        out.append(
            "the mixing bench cannot reach aqueous cream in MISC. That is the "
            "fault: a q.s. line is made up to a vehicle the search will not "
            "offer, so the formula cannot be written at all - and the dialog "
            "shows a short list, which looks exactly like a pharmacy that "
            "does not stock it")
    if made["base"] in script:
        out.append(
            "the prescription search is offering a front-shop line in a "
            "non-dispensable department again. Widening the bench must not "
            "widen the script - that filter exists to stop a chocolate bar "
            "going on a prescription")
    if made["ointment"] not in bench or made["ointment"] not in script:
        out.append(
            "a dispensable medicine stopped being offered - the opt-in may "
            "only drop a filter, never add one")
    for key, why in [
            ("gone", "a line taken off the catalogue"),
            ("airtime", "phone credit"),
            ("hidden", "a line this branch hid this morning")]:
        if made[key] in bench:
            out.append(
                f"{why} came back on the bench's search. Only the department "
                f"filter is lifted; 'the bench sees everything' is a bigger "
                f"change than the one that was needed and puts a recalled "
                f"batch back in front of the one person who can weigh it out")
    return out


PLANTS = [
    (ROUTER,
     "    if not ingredients:\n"
     "        query = (query.outerjoin(StockCategory,",
     "    if True:\n"
     "        query = (query.outerjoin(StockCategory,",
     "the department filter is never lifted, as before the fix",
     "cannot reach aqueous cream"),
    (ROUTER,
     "                      near: bool = False, ingredients: bool = False,",
     "                      near: bool = False, ingredients: bool = True,",
     "every caller gets the bench's widening, not just the bench",
     "offering a front-shop line"),
    (ROUTER,
     '    query = query.filter(Product.category != "airtime")',
     '    if not ingredients:\n'
     '        query = query.filter(Product.category != "airtime")',
     "the opt-in widens past the one filter it is for",
     "phone credit came back"),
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
                print("    " + said.strip().replace("\n", "\n    ")[:900])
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
        print("PASS: the bench reaches its raw materials, the prescription "
              "search still does not, and nothing else was let in.")
    raise SystemExit(1 if problems else 0)
