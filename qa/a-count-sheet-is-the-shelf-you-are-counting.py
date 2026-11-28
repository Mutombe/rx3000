"""The sheet somebody walks the shelf with is the shelf they are counting.

WHAT WAS WRONG

A stock take happens on paper. Whatever is on the screen, somebody is up a
ladder with a pen, and the figures are typed in afterwards - so the printed
sheet is not a convenience next to the real feature, it IS the feature.

The sheet this product handed over was built from the product table instead of
from the count, and every consequence followed from that one mistake:

    IT IGNORED THE SCOPE.      A count opened over one department produced a
                               sheet of the entire active catalogue. Reported
                               from the counter as "there is no sheet for a
                               product category to download", which is
                               exactly what it was.

    IT WAS IN NAME ORDER.      A shelf is not in alphabetical order, so an
                               alphabetical sheet is walked end to end once
                               per letter. The screen's own sheet endpoint
                               had always sorted by bin and said why; the
                               downloadable one did not.

    IT READ THE GLOBAL FIGURE. `product.quantity_on_hand` rather than this
                               shop's. On a two-branch estate every expected
                               figure on the paper was both shops added up.

    IT PRINTED THAT FIGURE.    Beside the blank box. A counter who can see 40
                               printed next to the box writes 40 - that is
                               not cynicism about counters, it is what
                               counting is, and the eye finds the number it
                               was given.

WHAT THIS CHECKS

That the sheet is the scope, in walking order, blind, from this shop - and
that the figure is still available to somebody who asks for it, because a
manager reconciling afterwards needs it and a control that cannot be turned
off gets worked around instead.

It also checks the two scopes that did not exist: the controlled cabinet,
which is counted on its own cycle because the register has to tie to the
shelf, and "nothing counted in N days", which is cycle counting and the only
kind a busy pharmacy keeps up.

Run: python qa/a-count-sheet-is-the-shelf-you-are-counting.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "backend"))
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.gettempdir(), "count-sheet-guard-app.db")

from sqlalchemy import create_engine                            # noqa: E402
from sqlalchemy.orm import sessionmaker                         # noqa: E402

from app.models import (Base, Product, StockBatch, StockTake,   # noqa: E402
                        StockTakeLine)
from app.services import stocktake as st                        # noqa: E402

TODAY = date.today()


def _world(db):
    """Two departments, three shelves, a cabinet, and a box out of date."""
    def product(name, *, bin_location, category, schedule=0, on_hand=10):
        row = Product(name=name, category=category, bin_location=bin_location,
                      schedule=schedule, active=True, pack_size="30",
                      cost_price=1.5, unit_price=3.0,
                      quantity_on_hand=on_hand)
        db.add(row)
        db.flush()
        db.add(StockBatch(product_id=row.id, batch_number=f"B{row.id}",
                          expiry_date=TODAY + timedelta(days=400),
                          quantity_received=on_hand,
                          quantity_remaining=on_hand, unit_cost=1.5))
        db.flush()
        return row

    # DELIBERATELY ALPHABETICAL AGAINST THE SHELVES. Amoxicillin is on C1 and
    # Zinc is on A1, so a sheet in name order and a sheet in walking order
    # are in opposite orders - which is the only way to tell them apart.
    amox = product("Amoxicillin 500mg", bin_location="C1",
                   category="Antibiotics")
    zinc = product("Zinc tablets", bin_location="A1", category="Front shop")
    para = product("Paracetamol 500mg", bin_location="B2",
                   category="Front shop")
    # The cabinet. Schedule 6 is controlled in this pack.
    morph = product("Morphine 10mg", bin_location="CAB", category="Controlled",
                    schedule=6)

    # A BOX OUT OF DATE, on a line that otherwise looks ordinary. The count is
    # the only occasion anybody looks at every box, so it is when this is
    # found - and only if the sheet says so.
    db.add(StockBatch(product_id=para.id, batch_number="OLD1",
                      expiry_date=TODAY - timedelta(days=30),
                      quantity_received=5, quantity_remaining=5,
                      unit_cost=1.5))

    # COUNTED RECENTLY, IN A TAKE THAT CLOSED. Must drop out of a cycle count.
    closed = StockTake(reference="ST-OLD", status="closed",
                       created_at=datetime.utcnow() - timedelta(days=10),
                       closed_at=datetime.utcnow() - timedelta(days=10))
    db.add(closed)
    db.flush()
    db.add(StockTakeLine(stock_take_id=closed.id, product_id=zinc.id,
                         counted=10, expected=10, unit_cost=1.5,
                         counted_at=datetime.utcnow() - timedelta(days=10)))

    # COUNTED RECENTLY IN A TAKE SOMEBODY ABANDONED. An abandoned count is not
    # evidence that the shelf was checked, so this one must STAY in a cycle
    # count - and a naive "has it been counted lately" query would drop it.
    dropped = StockTake(reference="ST-DEAD", status="abandoned",
                        created_at=datetime.utcnow() - timedelta(days=5))
    db.add(dropped)
    db.flush()
    db.add(StockTakeLine(stock_take_id=dropped.id, product_id=para.id,
                         counted=10, expected=10, unit_cost=1.5,
                         counted_at=datetime.utcnow() - timedelta(days=5)))
    db.commit()
    return {"amox": amox.id, "zinc": zinc.id, "para": para.id,
            "morph": morph.id}


def run(db, ids) -> list[str]:
    faults: list[str] = []

    # ---- the scope is the sheet ------------------------------------------
    one = st.sheet(db, category="Antibiotics")
    got = {l["product_id"] for l in one["lines"]}
    if got != {ids["amox"]}:
        faults.append(
            f"a sheet for the Antibiotics department has {len(got)} line(s) "
            f"on it, not the 1 line in that department. This is the defect "
            f"itself: somebody printing a sheet to go and count one shelf "
            f"was handed the whole catalogue, which is a reason to count "
            f"from memory")

    shelf = st.sheet(db, bin_name="B2")
    if {l["product_id"] for l in shelf["lines"]} != {ids["para"]}:
        faults.append("a sheet for shelf B2 is not shelf B2")

    # ---- walking order, not alphabetical order ---------------------------
    everything = st.sheet(db)
    order = [l["bin"] for l in everything["lines"]]
    if order != sorted(order, key=lambda b: __import__(
            "app.services.bins", fromlist=["x"]).sort_key(b)):
        faults.append(
            f"the sheet is in {order} order. A shelf is not in alphabetical "
            f"order, so an alphabetical sheet is walked from one end to the "
            f"other once per letter")
    names = [l["product"] for l in everything["lines"]]
    if names == sorted(names):
        faults.append(
            f"the sheet is in name order ({names[0]} first). The world here "
            f"is built so that name order and walking order are opposites, "
            f"so this means the bin sort is not being applied at all")

    # ---- blind by default ------------------------------------------------
    if any(l["expected"] is not None for l in everything["lines"]):
        faults.append(
            "the sheet carries the system's own figure without being asked. "
            "A counter who can see 40 printed beside the box writes 40, and "
            "then the count agrees with the system by construction and "
            "proves nothing")

    # ---- and available to somebody who asks ------------------------------
    open_eyed = st.sheet(db, blind=False)
    if all(l["expected"] is None for l in open_eyed["lines"]):
        faults.append(
            "the system figure cannot be had even when it is asked for. A "
            "manager reconciling afterwards needs it, and a control that "
            "cannot be switched off is one people work around instead")

    # ---- the cabinet is its own exercise ---------------------------------
    cabinet = st.sheet(db, schedule="controlled")
    if {l["product_id"] for l in cabinet["lines"]} != {ids["morph"]}:
        faults.append(
            "a count of the controlled cabinet does not return the "
            "controlled lines. The register has to tie to the shelf and that "
            "is a weekly exercise where the front shop is quarterly, so it "
            "cannot be something a counter picks out by eye")

    # ---- cycle counting --------------------------------------------------
    stale = st.sheet(db, stale_days=30)
    ids_stale = {l["product_id"] for l in stale["lines"]}
    if ids["zinc"] in ids_stale:
        faults.append(
            "a cycle count of 'nothing counted in 30 days' includes a line "
            "counted 10 days ago in a take that closed, so it points at the "
            "shelf that was just done instead of the one nobody has touched")
    if ids["para"] not in ids_stale:
        faults.append(
            "a cycle count excludes a line whose only count was in a take "
            "somebody ABANDONED. An abandoned count is not evidence the "
            "shelf was checked - treating it as one signs off a shelf nobody "
            "walked, and nobody goes back to a shelf that has been signed "
            "off")

    # ---- the boxes and their dates ---------------------------------------
    para_line = next((l for l in everything["lines"]
                      if l["product_id"] == ids["para"]), None)
    if para_line is None:
        faults.append("the full sheet has lost a line that is on a shelf")
    elif "EXPIRED" not in (para_line["expiry_warning"] or "").upper():
        faults.append(
            f"a line with a batch that expired a month ago says "
            f"{para_line['expiry_warning']!r} on the sheet. A count is the "
            f"only occasion anybody looks at every box on a shelf, so it is "
            f"when out-of-date stock is found - and a sheet that asks for "
            f"one number per product throws that away")

    # ---- it says what it is ----------------------------------------------
    if "Antibiotics" not in one["says"]:
        faults.append(
            f"the sheet describes its own scope as {one['says']!r}. Somebody "
            f"holding a sheet has to be able to read what they are supposed "
            f"to be counting off the top of it")

    return faults


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "count-sheet-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    ids = _world(db)

    if plant:
        # THE FAULT PUT BACK, exactly as it shipped: the sheet is the product
        # table in name order, with the global figure printed on it, and the
        # scope is ignored.
        def old_sheet(session, **kw):
            rows = [{"product_id": p.id, "product": p.name,
                     "stock_code": p.stock_code or "",
                     "nappi_code": p.nappi_code or "",
                     "bin": p.bin_location or "", "pack_size": p.pack_size or "",
                     "schedule": p.schedule or 0,
                     "expected": p.quantity_on_hand, "counted": None,
                     "variance": None, "expired_units": None,
                     "batches": [], "expiry_warning": ""}
                    for p in session.query(Product).filter(Product.active)
                                    .order_by(Product.name).all()]
            return {"reference": "", "scope": {}, "says": "", "blind": True,
                    "branch_id": None, "lines": rows,
                    "expected_lines": len(rows), "counted_lines": 0,
                    "outstanding": len(rows), "expiring": 0, "unbinned": 0,
                    "nothing": ""}
        st.sheet = old_sheet

    faults = run(db, ids)
    db.close()

    if plant:
        if faults:
            print(f"ok  planted fault caught ({len(faults)} complaint(s)): "
                  + faults[0].split(". ")[0][:88])
            return 0
        print("FAIL  the old sheet - whole catalogue, name order, system "
              "figure printed - went unreported")
        return 1

    if not faults:
        print("ok  the sheet is the scope, in walking order, blind, with the "
              "batches and their dates on it")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s)\n")
    for fault in faults:
        print("  " + fault)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
