"""A named view means one thing, and its tab says how many that is.

WHY THIS IS THE ONE TO GUARD

The dispensary history had eleven independent filters. Every one was added
for a real question, and together they made the real questions hard to ask:
"which claims were rejected" meant knowing which three switches to set and
which eight to leave alone, so nobody set them and the rejected claims were
not looked at. The fix is that the question is picked by name - rejected,
shortfalls, fully claimed, reversed, Rx linked (claims), Rx linked (cash),
not dispensed - and the controls that remain narrow the answer rather than
define it.

That is only an improvement while three things hold, and each fails silently.

    1. A TAB SAYS WHAT ITS LIST WILL SHOW. The counts are their own request,
       built from their own query, for a good reason: the list is what
       somebody is waiting to read and must not queue behind eight counts.
       The cost is that the definition of a view now exists in two places
       unless something stops it, and the copy that drifts is the counts.
       A tab reading "Rejected 14" over a list of eleven rows is a screen
       that has to be checked by hand, which is the thing it was built to
       end.

    2. A SUB-FILTER ACTS ONLY WHERE IT MEANS SOMETHING. "Is the paper on
       file" is a question about a claim and nonsense about a cash sale. Left
       to apply everywhere it would silently halve a list for a reason the
       screen does not show.

    3. A PAGE COSTS THE SAME WHATEVER IS ASKED. The views exist so a
       dispensary with years of history can find forty rows in it. A view
       that costs a query per row, or a count per tab, turns the fix into the
       slower screen it replaced. Measured, not asserted: eight tab counts
       are ONE query, and a page of rows is a fixed number whichever view and
       however deep the page.

Run:  python -E qa/a-tab-says-what-its-list-will-show.py
      python -E qa/a-tab-says-what-its-list-will-show.py --plant
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-history-views-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

#: The shape of the world this guard builds, one line per dispensing. The
#: point is that every view has something in it AND something not in it: a
#: view that matches everything and a view that matches nothing both pass a
#: test that only checks it runs.
#:
#:   (claim status, what the patient is left with, reversed, paper on file)
WORLD = [
    ("rejected", 0.00, False, False),
    ("rejected", 0.00, False, True),
    ("partial", 42.50, False, False),
    ("approved", 11.00, False, True),      # approved WITH a levy: a shortfall
    ("approved", 0.00, False, True),       # approved with nothing left: not
    ("settled", 0.00, False, False),
    ("reversed", 0.00, False, False),
    ("approved", 0.00, True, False),       # the dispensing itself taken back
    (None, 0.00, False, False),            # cash: no claim at all
    (None, 0.00, False, False),
]

#: What each view must hold, counted off WORLD by hand. Written out rather
#: than computed, because a count computed from the same rule it is checking
#: agrees with a wrong rule.
EXPECTED = {
    "all": 10,
    "rejected": 2,
    "shortfall": 2,       # the partial, and the approved-with-a-levy
    "claimed": 3,         # approved x2 with nothing left, and the settled
    "reversed": 2,        # the reversed claim, and the reversed dispensing
    "rx_claim": 8,
    "rx_cash": 2,
}

#: And with the sub-filter set. Only the four claim views may move.
EXPECTED_PAPER = {
    "linked": {"rejected": 1, "shortfall": 1, "claimed": 1, "rx_claim": 3},
    "missing": {"rejected": 1, "shortfall": 1, "claimed": 2, "rx_claim": 5},
}


def build():
    from app import auth, helpers, models, tenancy
    from app.database import Base, engine, job_session

    Base.metadata.create_all(bind=engine)
    with tenancy.unscoped():
        with job_session() as db:
            shop = models.Pharmacy(name="Guard Pharmacy", active=True)
            db.add(shop)
            db.flush()
            tenancy.set_current_pharmacy(shop.id)
            branch = models.Branch(name="Guard Counter", code="GRD",
                                   pharmacy_id=shop.id)
            db.add(branch)
            db.flush()
            user = models.User(
                username="guardviews", full_name="Guard Dispenser",
                role="pharmacist", pharmacy_id=shop.id, branch_id=branch.id,
                active=True,
                password_hash=auth.hash_password("guard-views-7719"))
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            product = models.Product(
                name="GUARDAMOL TABS 500MG", pharmacy_id=shop.id,
                sep_price=4.0, average_cost=2.0, active=True)
            # MedicalAid is estate-wide rather than per pharmacy: a
            # scheme is the same scheme in every branch.
            funder = models.MedicalAid(name="Guard Health",
                                       scheme_code="GRD")
            db.add_all([user, patient, product, funder])
            db.flush()
            rx = models.Prescription(
                rx_number=helpers.next_number(db, models.Prescription, "RX",
                                              "rx_number"),
                patient_id=patient.id, pharmacy_id=shop.id,
                date_prescribed=datetime.utcnow().date())
            db.add(rx)
            db.flush()

            for n, (status, liable, undone, papered) in enumerate(WORLD):
                item = models.PrescriptionItem(
                    prescription_id=rx.id, product_id=product.id,
                    quantity=30, pharmacy_id=shop.id)
                db.add(item)
                db.flush()
                sale = models.Sale(
                    sale_number=helpers.next_number(db, models.Sale, "INV",
                                                    "sale_number"),
                    patient_id=patient.id, branch_id=branch.id,
                    pharmacy_id=shop.id, cashier_id=user.id, total=120.0,
                    status="paid", created_at=datetime.utcnow())
                db.add(sale)
                db.flush()
                dispensing = models.Dispensing(
                    prescription_item_id=item.id, quantity=30,
                    # A dispensing carries no branch of its own; where it
                    # happened comes from the stock that moved.
                    dispensed_by_id=user.id, pharmacy_id=shop.id,
                    sale_id=sale.id,
                    dispensed_at=datetime.utcnow() - timedelta(hours=n),
                    reversed_at=datetime.utcnow() if undone else None)
                db.add(dispensing)
                if status is not None:
                    claim = models.Claim(
                        claim_number=f"CLMGUARD{n:03d}", sale_id=sale.id,
                        patient_id=patient.id, medical_aid_id=funder.id,
                        pharmacy_id=shop.id, status=status,
                        amount_claimed=120.0, patient_liable=liable,
                        reversed_at=(datetime.utcnow()
                                     if status == "reversed" else None))
                    db.add(claim)
                    db.flush()
                    if papered:
                        paper = models.ScriptDocument(
                            pharmacy_id=shop.id, kind="prescription",
                            file_name=f"guard-{n}.jpg", sha256=f"{n:064d}",
                            byte_count=46_000)
                        db.add(paper)
                        db.flush()
                        db.add(models.ClaimDocumentLink(
                            pharmacy_id=shop.id, claim_id=claim.id,
                            document_id=paper.id))
            db.commit()
            return shop.id, user.id


def faults(shop_id: int, user_id: int) -> list[str]:
    from app import models, tenancy
    from app.database import engine, job_session
    from app.routers import dispensing_router as history
    from sqlalchemy import event

    found: list[str] = []
    trips: list[str] = []
    event.listen(engine, "before_cursor_execute",
                 lambda c, cur, stmt, *a: trips.append(stmt))

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)

            # ---------------------------------------------- 1. tab = list
            said = history.history_views(db=db)
            tabs = {v["name"]: v["count"] for v in said["views"]}
            for name, ought in EXPECTED.items():
                if tabs.get(name) != ought:
                    found.append(
                        f"the {name} tab says {tabs.get(name)} and there are "
                        f"{ought} - a tab that does not say what its list "
                        f"holds has to be checked by hand")
            for name in EXPECTED:
                rows = history.dispensing_history(view=name, per_page=100,
                                                  db=db)
                if rows["total"] != tabs.get(name):
                    found.append(
                        f"the {name} tab says {tabs.get(name)} and its own "
                        f"list returns {rows['total']} - the counts and the "
                        f"rows have stopped agreeing")
                if len(rows["items"]) != rows["total"]:
                    found.append(
                        f"the {name} list says {rows['total']} and returned "
                        f"{len(rows['items'])} rows on one page")

            # A view nobody defined must not quietly become a filter that
            # matches nothing: an unknown name falls back to everything.
            made_up = history.dispensing_history(view="whatever", db=db)
            if made_up["total"] != EXPECTED["all"]:
                found.append(
                    f"a view name nothing defines returned "
                    f"{made_up['total']} rows instead of everything - an "
                    f"unrecognised view must not silently empty the screen")

            # -------------------------------------- 2. the sub-filter's reach
            for paper, oughts in EXPECTED_PAPER.items():
                tabs_now = {v["name"]: v["count"]
                            for v in history.history_views(paper=paper,
                                                           db=db)["views"]}
                for name, ought in oughts.items():
                    if tabs_now.get(name) != ought:
                        found.append(
                            f"with paper {paper}, the {name} tab says "
                            f"{tabs_now.get(name)} and there are {ought}")
                    rows = history.dispensing_history(
                        view=name, paper=paper, per_page=100, db=db)
                    if rows["total"] != ought:
                        found.append(
                            f"with paper {paper}, the {name} list returned "
                            f"{rows['total']} rows and there are {ought}")
                # THE VIEWS IT MUST NOT TOUCH. A control that acts where the
                # screen does not show it is a list short for no visible
                # reason.
                for name in ("all", "reversed", "rx_cash"):
                    if tabs_now.get(name) != EXPECTED[name]:
                        found.append(
                            f"setting paper to {paper} changed the {name} "
                            f"tab from {EXPECTED[name]} to "
                            f"{tabs_now.get(name)}, and the paper behind a "
                            f"claim says nothing about that view")

            # ------------------------------------------------- 3. the cost
            trips.clear()
            history.history_views(db=db)
            # One for the seven dispensing views, one for the lines that were
            # never dispensed, which are a different table.
            if len(trips) > 2:
                found.append(
                    f"the eight tab counts cost {len(trips)} queries; they "
                    f"are meant to cost 2, and one per tab is how this "
                    f"screen became slower than the one it replaced")

            trips.clear()
            history.dispensing_history(view="rx_claim", per_page=5, db=db)
            shallow = len(trips)
            trips.clear()
            history.dispensing_history(view="rx_claim", per_page=5, page=2,
                                       db=db)
            deeper = len(trips)
            if deeper != shallow:
                found.append(
                    f"page 1 of a view cost {shallow} queries and page 2 "
                    f"cost {deeper} - a page must cost the same however deep "
                    f"it is")
            if shallow > 10:
                found.append(
                    f"one page of five rows cost {shallow} queries, which is "
                    f"a query per row rather than a query per page")

            # ----------------------------- 4. the sum of the parts is the whole
            #
            # Claims and cash are the two halves of everything. If they stop
            # adding up, a dispensing has fallen out of both and is on no
            # tab at all - invisible on a screen whose whole job is that
            # nothing is.
            halves = tabs["rx_claim"] + tabs["rx_cash"]
            if halves != tabs["all"]:
                found.append(
                    f"{tabs['rx_claim']} claimed plus {tabs['rx_cash']} cash "
                    f"is {halves}, and there are {tabs['all']} dispensings - "
                    f"some row is on neither tab")

            # ------------------------------------- 5. and it never says a dash
            nothing = history.history_not_dispensed(db=db)
            db.add(models.PrescriptionItem(
                prescription_id=db.query(models.Prescription).first().id,
                product_id=db.query(models.Product).first().id,
                quantity=14, pharmacy_id=shop_id, not_dispensed=True))
            db.commit()
            now = history.history_not_dispensed(db=db)
            if now["total"] != nothing["total"] + 1:
                found.append(
                    f"a line marked not dispensed did not appear on the "
                    f"tab for them: {nothing['total']} before, "
                    f"{now['total']} after")
            elif not (now["items"][0]["reason"] or "").strip():
                found.append(
                    "a line that was not dispensed gave an empty reason; it "
                    "must say in words that no reason is recorded rather "
                    "than draw a cell somebody has to go and ask about")
    return found


def report() -> int:
    shop_id, user_id = build()
    found = faults(shop_id, user_id)
    if not found:
        print("ok  every tab says what its list holds, the paper filter acts "
              "only on claims, and eight counts cost two queries")
        return 0
    for said in found:
        print(f"FAIL  {said}")
    return 1


#: Each of these is a way the screen stops being worth having, and each looks
#: completely fine on the counter it was written on.
PLANTS = [
    (
        "the counts given their own definition of a shortfall",
        '''    elif view == "shortfall":''',
        '''    elif view == "shortfall":
        # planted: the counts' own idea of a shortfall, which is what
        # happens the first time somebody "clarifies" one of the two copies
        return and_(Claim.id.isnot(None), Claim.patient_liable > 0.005)
    elif view == "__never":''',
    ),
    (
        "the paper filter applied to every view",
        '''    if paper and view in PAPER_APPLIES_TO and db is not None:''',
        '''    if paper and db is not None:          # planted: everywhere''',
    ),
    (
        "one count per tab instead of one query for all of them",
        '''    row = base.with_entities(*asked).one()
    counts = {name: int(getattr(row, name) or 0) for name, _, _ in VIEWS}''',
        '''    # planted: a count per tab, which is how it was written first
    counts = {}
    for name, _, _ in VIEWS:
        one = _with_claim(_history_base(db, days=days, eager=False))
        where = view_condition(name, paper, db)
        if where is not None:
            one = one.filter(where)
        counts[name] = int(
            one.with_entities(func.count(func.distinct(Dispensing.id)))
            .scalar() or 0)''',
    ),
    (
        "a view nobody defined emptying the screen instead of widening it",
        '''    if view not in {name for name, _, _ in VIEWS}:
        view = "all"''',
        '''    if view not in {name for name, _, _ in VIEWS}:
        # planted: refuse it strictly, which reads as careful and shows a
        # dispenser an empty history after a bookmark goes stale
        return query.filter(Dispensing.id < 0)''',
    ),
]


def plant() -> int:
    target = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"
    src = target.read_text(encoding="utf-8")
    worst = 0
    for called, anchor, instead in PLANTS:
        if anchor not in src:
            print(f"FAIL  could not plant {called[:48]}...: the code it "
                  "replaces is no longer shaped the way this guard knows")
            worst = 1
            continue
        target.write_text(src.replace(anchor, instead, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS. This one has already imported the router, and
            # rewriting a module that is already in memory tests nothing. No
            # bytecode either: a cached planted module outlives the restore
            # and fails the next honest run.
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
            said = done.stdout or done.stderr or ""
        finally:
            target.write_text(src, encoding="utf-8")
        if caught:
            told = said.split("FAIL")[-1].strip().splitlines()
            print(f"ok  planted fault caught - {called}:")
            print("      " + (told[0].strip()[:150] if told else "reported"))
        else:
            print(f"FAIL  planted {called} and nothing was reported")
            print(said[-1200:])
            worst = 1
    return worst


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
