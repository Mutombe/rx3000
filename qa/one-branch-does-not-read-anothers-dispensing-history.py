"""A dispenser reads their own shop's history, and the group's old rows.

REPORTED FROM THE COUNTER: "people in Central see what Chinamano did in the
dispensary history."

THE FILTER EXISTED AND WAS SWITCHED OFF. `Dispensing` belongs in
`branch_scope.branch_scoped_models` and sits commented out of it. Putting it
there was correct and was ROLLED BACK: the API booted clean, served about two
minutes of ordinary counter traffic and died on 2GB, repeatedly. An index on
`branch_id` moved the measured query from 0.40s to 0.24s and came nowhere
near explaining two gigabytes, so the cause was never established - and the
note left behind says a pharmacy mid-trading is not where an unproven theory
gets tested. It is still not.

So the scoping is done on the queries that serve the history instead of on
every query in the product that touches a dispensing. This guard holds that
narrower promise, and holds the two things that make it right rather than
merely quiet:

  1. A reader sees their own branch and NOT a sibling's.
  2. A row with NO branch is shown to everybody. 332,273 dispensings came out
     of the system this pharmacy used before and have no branch recoverable
     from anywhere; hiding them would make every branch's history begin on
     the day this shipped. That is `__branch_optional__` on the model, and it
     is the half a filter is most likely to get wrong.
  3. Somebody who may see the whole group still does.

    python -E qa/one-branch-does-not-read-anothers-dispensing-history.py [--plant]
"""
import datetime as dt
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend/app/routers/dispensing_router.py"
fails: list[str] = []


def main() -> int:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "hist.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app import branch_scope                                 # noqa: E402
    from app.database import Base, SessionLocal, engine           # noqa: E402
    from app.tenancy import set_current_pharmacy                  # noqa: E402
    from app.models import (Branch, Dispensing, Patient,          # noqa: E402
                            Pharmacy, Prescription,
                            PrescriptionItem, Product, User)
    from app.routers.dispensing_router import _history_base       # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        set_current_pharmacy(shop.id)

        with branch_scope.every_branch():
            central = Branch(pharmacy_id=shop.id, name="Central", code="CEN")
            china = Branch(pharmacy_id=shop.id, name="Chinamano", code="CHI")
            db.add_all([central, china])
            db.flush()

            # A dispensing names who handed it over, and the column is
            # NOT NULL - the register has to be able to say who.
            who = User(pharmacy_id=shop.id, username="guard",
                       full_name="Guard Dispenser", role="pharmacist",
                       password_hash="x", branch_id=central.id)
            db.add(who)
            db.flush()
            product = Product(pharmacy_id=shop.id, name="GUARD TABS")
            patient = Patient(pharmacy_id=shop.id, first_name="A", last_name="B")
            db.add_all([product, patient])
            db.flush()
            script = Prescription(pharmacy_id=shop.id, patient_id=patient.id)
            db.add(script)
            db.flush()
            item = PrescriptionItem(pharmacy_id=shop.id,
                                    prescription_id=script.id,
                                    product_id=product.id, quantity=1)
            db.add(item)
            db.flush()

            made = {}
            for label, branch_id in (("central", central.id),
                                     ("chinamano", china.id),
                                     ("legacy", None)):
                row = Dispensing(pharmacy_id=shop.id,
                                 prescription_item_id=item.id,
                                 quantity=1, branch_id=branch_id,
                                 dispensed_by_id=who.id,
                                 dispensed_at=dt.datetime(2026, 12, 1))
                db.add(row)
                db.flush()
                made[row.id] = label
            db.commit()

        def seen(visible):
            token = branch_scope.set_visible_branches(visible)
            try:
                return {made[r.id] for r in _history_base(db, eager=False).all()}
            finally:
                branch_scope.reset_visible_branches(token)

        at_central = seen(frozenset({central.id}))
        if "chinamano" in at_central:
            fails.append("a reader at Central saw Chinamano's dispensing - "
                         "the fault this guard exists for")
        if "central" not in at_central:
            fails.append("a reader at Central could not see Central's own "
                         "dispensing")
        if "legacy" not in at_central:
            fails.append("a dispensing with NO branch was hidden from "
                         "Central. Those are the rows from before branches "
                         "existed, and hiding them makes every branch's "
                         "history start on the day this shipped")

        at_china = seen(frozenset({china.id}))
        if "central" in at_china:
            fails.append("a reader at Chinamano saw Central's dispensing")
        if at_china != {"chinamano", "legacy"}:
            fails.append(f"a reader at Chinamano saw {sorted(at_china)} and "
                         f"should see Chinamano's own plus the unbranched")

        whole = seen(None)
        if whole != {"central", "chinamano", "legacy"}:
            fails.append(f"somebody who may read the whole group saw "
                         f"{sorted(whole)} rather than all three")

        both = seen(frozenset({central.id, china.id}))
        if both != {"central", "chinamano", "legacy"}:
            fails.append(f"an area manager reading two shops saw "
                         f"{sorted(both)} rather than both and the unbranched")

        # ONE SHOP ASKED FOR BY NAME, which is the page's first filter. A
        # named branch wants that branch's work and not the group's
        # unbranched history with it.
        def named(visible, chosen):
            token = branch_scope.set_visible_branches(visible)
            try:
                return {made[r.id] for r in
                        _history_base(db, branch_id=chosen, eager=False).all()}
            finally:
                branch_scope.reset_visible_branches(token)

        picked = named(None, china.id)
        if picked != {"chinamano"}:
            fails.append(f"asking for Chinamano by name returned "
                         f"{sorted(picked)} rather than Chinamano's own work")

        # AND THE PICKER IS NOT A WAY ROUND THE FILTER. Somebody who may read
        # only Central, asking for Chinamano, is refused rather than served.
        from fastapi import HTTPException
        try:
            named(frozenset({central.id}), china.id)
            fails.append("a reader confined to Central asked for Chinamano "
                         "by name and was served it - the branch picker is a "
                         "way around the filter rather than a way through it")
        except HTTPException as exc:
            if exc.status_code != 403:
                fails.append(f"asking for a branch out of reach raised "
                             f"{exc.status_code}, which is not a refusal")
    finally:
        db.close()

    if fails:
        print("one branch reads another's dispensing history:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok a branch reads its own history and the rows from before "
          "branches,")
    print("   never a sibling's, and the whole group still reads the whole "
          "group")
    return 0


def plant() -> int:
    """Take the filter out and prove the checks above catch it."""
    was = ROUTER.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace("    query = _only_these_branches(query)\n",
                          "    pass\n", 1)
    if broken == text:
        broken = text.replace("    query = _only_these_branches(query)\r\n",
                              "    pass\r\n", 1)
    if broken == text:
        print("plant could not be set: the filter call was not found",
              file=sys.stderr)
        return 1
    try:
        ROUTER.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        ROUTER.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: the history was served unscoped and the "
              "guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
