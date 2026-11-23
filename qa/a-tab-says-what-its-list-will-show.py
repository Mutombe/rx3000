"""A named view means one thing, and its chip says how many that is.

WHY THIS IS THE ONE TO GUARD

The dispensary history had eleven independent filters. Every one was added
for a real question, and together they made the real questions hard to ask:
"which claims were rejected" meant knowing which three switches to set and
which eight to leave alone, so nobody set them and the rejected claims were
not looked at. The fix is that the question is picked by name - rejected,
shortfalls, fully claimed, reversed, the four Rx linked/unlinked chips, not
dispensed - and the controls that remain narrow the answer rather than define
it.

That is only an improvement while four things hold, and each fails silently.

    1. A CHIP SAYS WHAT ITS LIST WILL SHOW. The counts are their own request,
       built from their own query, for a good reason: the list is what
       somebody is waiting to read and must not queue behind nine counts.
       The cost is that the definition of a view now exists in two places
       unless something stops it, and the copy that drifts is the counts.
       A chip reading "Rejected 14" over a list of eleven rows is a screen
       that has to be checked by hand, which is the thing it was built to
       end.

    2. THE CHIPS PARTITION. Claims-with-paper, claims-without,
       cash-with-paper and cash-without must add up to everything. They did
       not: "Rx linked (cash)" meant "has no claim" and "Rx unlinked (cash)"
       meant "has no paper", two different senses of linked in adjacent
       chips, and on CareXpress both returned the same 131 rows. A chip that
       overlaps its own opposite cannot be reasoned about, and a row in
       neither is invisible on a screen whose whole job is that nothing is.

    3. A CHIP THAT CANNOT BE ANSWERED FROM THE DISPENSINGS IS ANSWERED FROM
       ITS OWN TABLE. `reversed` read nought for ever while twenty CareXpress
       claims were reversed, because not one of them has a dispensing behind
       it. A permanently empty chip does not say "none of these"; it says
       "this never happens here", which is worse than no chip at all. The
       same is true of `not_dispensed`, which was always its own table.

    4. A PAGE COSTS THE SAME WHATEVER IS ASKED. The views exist so a
       dispensary with years of history can find forty rows in it. A view
       that costs a query per row, or a count per chip, turns the fix into
       the slower screen it replaced. Measured, not asserted.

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
#: `papered` means the prescription has a photograph filed against it - hung
#: off the CLAIM where there is one, and off the SCRIPT where there is not,
#: which is the asymmetry the two unlinked chips exist to cope with.
#:
#:   (claim status, what the patient is left with, reversed, paper on file)
WORLD = [
    ("rejected", 0.00, False, False),
    ("rejected", 0.00, False, True),
    # REJECTED AND A SHORTFALL BOTH. Here because without it the real rule
    # for a shortfall (a liability on a claim that was NOT rejected) and the
    # tempting wrong one (a liability on any claim) return the same rows, and
    # a guard that cannot tell them apart agrees with either.
    ("rejected", 18.00, False, False),
    ("partial", 42.50, False, False),
    ("approved", 11.00, False, True),      # approved WITH a levy: a shortfall
    ("approved", 0.00, False, True),       # approved with nothing left: not
    ("settled", 0.00, False, False),
    ("reversed", 0.00, False, False),
    ("approved", 0.00, True, False),       # the dispensing itself taken back
    (None, 0.00, False, True),             # cash, script photographed
    (None, 0.00, False, False),            # cash, nothing on file
]

#: What each view must hold, counted off WORLD by hand. Written out rather
#: than computed, because a count computed from the same rule it is checking
#: agrees with a wrong rule.
#:
#: A SEPARATE SCRIPT PER ROW. `build` gives every dispensing its own
#: prescription, because the cash chips ask about the SCRIPT and one shared
#: script would make all ten rows papered the moment any one of them was.
EXPECTED = {
    "all": 11,
    "rejected": 3,
    # The partial and the approved-with-a-levy. NOT the rejected one that
    # also carries 18.00: a rejection is its own chip, and a claim cannot be
    # both refused and short-paid.
    "shortfall": 2,
    "claimed": 3,              # approved x2 with nothing left, and the settled
    "rx_claim": 3,             # the three claims with paper on file
    "rx_claim_unlinked": 6,    # the other six claims
    "rx_cash": 1,              # the cash sale whose script was photographed
    "rx_cash_unlinked": 1,     # the cash sale with nothing on file
}

#: How many reversed claims have NO dispensing behind them. `build` makes
#: these as sales that were never dispensed against.
#:
#: THIS IS THE WHOLE POINT OF THE CHIP. On CareXpress every one of the twenty
#: reversed claims is like this, which is why a chip filtering the dispensing
#: list read nought for ever. Without them here, a count taken off the
#: dispensings gives the same answer as a count taken off the claims and the
#: guard cannot tell the broken version from the fixed one.
ORPHANED_REVERSALS = 2

#: THE CLAIM-SHAPED CHIP, counted off its own table rather than off WORLD's
#: dispensings: the one row of WORLD whose status says reversed, plus the
#: orphans above. NOT the row with a reversed DISPENSING under an approved
#: claim - that is not a reversed claim, and keeping the two apart is a
#: distinction this number exists to hold.
EXPECTED_REVERSED = 1 + ORPHANED_REVERSALS

#: And every chip's own list must return exactly what its chip said.
#: `reversed` is excluded from the dispensing-list check and gets its own,
#: because it is not a dispensing list at all.
DISPENSING_VIEWS = [n for n in EXPECTED]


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

            for n, (status, liable, undone, papered) in enumerate(WORLD):
                # ITS OWN SCRIPT. The cash chips ask whether THE SCRIPT has a
                # photograph, so a shared prescription would make every cash
                # row papered as soon as one of them was - and the guard
                # would agree with a rule that cannot tell them apart.
                rx = models.Prescription(
                    rx_number=helpers.next_number(db, models.Prescription,
                                                  "RX", "rx_number"),
                    patient_id=patient.id, pharmacy_id=shop.id,
                    date_prescribed=datetime.utcnow().date())
                db.add(rx)
                db.flush()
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

                paper = None
                if papered:
                    paper = models.ScriptDocument(
                        pharmacy_id=shop.id, kind="prescription",
                        file_name=f"guard-{n}.jpg", sha256=f"{n:064d}",
                        byte_count=46_000,
                        # THE SCRIPT SIDE OF THE LINK. This is what the cash
                        # chips read; a claim's own pages are the row below.
                        prescription_id=rx.id)
                    db.add(paper)
                    db.flush()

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
                    if paper is not None:
                        db.add(models.ClaimDocumentLink(
                            pharmacy_id=shop.id, claim_id=claim.id,
                            document_id=paper.id))
            # ------------------- REVERSED CLAIMS WITH NOTHING DISPENSED
            #
            # A claim raised against a sale that was never dispensed against,
            # then taken back. This is what a reversal actually looks like in
            # the pharmacy: the claim went, the funder refused or the figure
            # was wrong, it was withdrawn, and the medicine never left the
            # shelf - so there is no dispensing row anywhere to filter.
            for n in range(ORPHANED_REVERSALS):
                sale = models.Sale(
                    sale_number=helpers.next_number(db, models.Sale, "INV",
                                                    "sale_number"),
                    patient_id=patient.id, branch_id=branch.id,
                    pharmacy_id=shop.id, cashier_id=user.id, total=60.0,
                    status="void", created_at=datetime.utcnow())
                db.add(sale)
                db.flush()
                db.add(models.Claim(
                    claim_number=f"CLMORPHAN{n:03d}", sale_id=sale.id,
                    patient_id=patient.id, medical_aid_id=funder.id,
                    pharmacy_id=shop.id, status="reversed",
                    amount_claimed=60.0, patient_liable=0.0,
                    reversal_reason="CLAIM DID NOT GO THROUGH",
                    reversed_at=datetime.utcnow()))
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

            # ---------------------------------------------- 1. chip = list
            said = history.history_views(db=db)
            tabs = {v["name"]: v["count"] for v in said["views"]}
            for name, ought in EXPECTED.items():
                if tabs.get(name) != ought:
                    found.append(
                        f"the {name} chip says {tabs.get(name)} and there are "
                        f"{ought} - a chip that does not say what its list "
                        f"holds has to be checked by hand")
            for name in DISPENSING_VIEWS:
                rows = history.dispensing_history(view=name, per_page=100,
                                                  db=db)
                if rows["total"] != tabs.get(name):
                    found.append(
                        f"the {name} chip says {tabs.get(name)} and its own "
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

            # ------------------------- 2. the claim-shaped chip has content
            #
            # The headline of this change. A chip answered off the wrong
            # table reads nought for ever and nothing else goes wrong: no
            # error, no empty state that explains itself, just a tab nobody
            # presses twice.
            if tabs.get("reversed") != EXPECTED_REVERSED:
                found.append(
                    f"the reversed chip says {tabs.get('reversed')} and "
                    f"{EXPECTED_REVERSED} claim was taken back - a chip "
                    f"answered off the dispensings reads nought for ever, "
                    f"because a reversed claim usually has no dispensing "
                    f"behind it")
            rev = history.history_reversed(db=db)
            if rev["total"] != tabs.get("reversed"):
                found.append(
                    f"the reversed chip says {tabs.get('reversed')} and its "
                    f"own list returns {rev['total']}")
            if rev["total"] and not (rev["items"][0]["reason"] or "").strip():
                found.append(
                    "a reversed claim gave an empty reason; it must say in "
                    "words that none was recorded rather than draw a cell "
                    "somebody has to go and ask about")
            # AND IT CARRIES THE METADATA THE SCREEN DRAWS. A claim list
            # rendered through the dispensing columns is a row of blank cells
            # where the medicine and the quantity should be, so this list
            # has to answer with the claim's own facts.
            if rev["total"]:
                row = rev["items"][0]
                for field in ("claim_number", "scheme_name", "amount_claimed",
                              "amount_approved", "documents", "reversed_at"):
                    if field not in row:
                        found.append(
                            f"a reversed claim came back without "
                            f"{field} - the screen draws a column for it")

            # ------------------------------------------------- 3. the cost
            trips.clear()
            history.history_views(db=db)
            # One for the dispensing views, one for the lines that were never
            # dispensed, one for the reversed claims - three tables, three
            # queries, and the nine counts over them cost nothing more.
            if len(trips) > 3:
                found.append(
                    f"the ten chip counts cost {len(trips)} queries; they "
                    f"are meant to cost 3, and one per chip is how this "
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

            # --------------------------- 4. the four chips are a partition
            #
            # Linked and unlinked, claims and cash. If they stop adding up,
            # either a dispensing has fallen out of all four - invisible on a
            # screen whose whole job is that nothing is - or two of them
            # overlap, which is how "Rx linked (cash)" and "Rx unlinked
            # (cash)" came to return the same 131 rows on CareXpress.
            quarters = (tabs["rx_claim"] + tabs["rx_claim_unlinked"]
                        + tabs["rx_cash"] + tabs["rx_cash_unlinked"])
            if quarters != tabs["all"]:
                found.append(
                    f"the four Rx chips hold "
                    f"{tabs['rx_claim']}+{tabs['rx_claim_unlinked']}+"
                    f"{tabs['rx_cash']}+{tabs['rx_cash_unlinked']} = "
                    f"{quarters} between them and there are {tabs['all']} "
                    f"dispensings - either a row is on none of them or two "
                    f"of them overlap")
            # AND NO ROW IS ON BOTH OF A PAIR. The sum above can come out
            # right while a pair overlaps, if another row is missing from
            # both - so the pairs are checked by their ids, not their counts.
            for linked, unlinked in (("rx_claim", "rx_claim_unlinked"),
                                     ("rx_cash", "rx_cash_unlinked")):
                a = {r["id"] for r in history.dispensing_history(
                    view=linked, per_page=100, db=db)["items"]}
                b = {r["id"] for r in history.dispensing_history(
                    view=unlinked, per_page=100, db=db)["items"]}
                if a & b:
                    found.append(
                        f"{len(a & b)} dispensing(s) are on both {linked} "
                        f"and {unlinked} - one of them does not mean what "
                        f"its label says")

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
                    f"chip for them: {nothing['total']} before, "
                    f"{now['total']} after")
            elif not (now["items"][0]["reason"] or "").strip():
                found.append(
                    "a line that was not dispensed gave an empty reason; it "
                    "must say in words that no reason is recorded rather "
                    "than draw a cell somebody has to go and ask about")

            # ------------------------------ 6. the search reaches the claim
            #
            # A funder rings quoting a claim number and a patient brings a
            # till slip with a sale number on it. Both used to return
            # "nothing matches that", which on this screen reads as "it never
            # happened" rather than as "I do not search for that".
            claim = db.query(models.Claim).first()
            sale = db.query(models.Sale).first()
            for what, term in (("claim number", claim.claim_number),
                               ("sale number", sale.sale_number)):
                if not history.dispensing_history(q=term, db=db)["total"]:
                    found.append(
                        f"searching the {what} {term} found nothing, and the "
                        f"box says it searches for one")
    return found


def report() -> int:
    shop_id, user_id = build()
    found = faults(shop_id, user_id)
    if not found:
        print("ok  every chip says what its list holds, the four Rx chips "
              "partition, reversed is answered off its own table, and ten "
              "counts cost three queries")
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
        "the cash chips meaning 'has no claim' instead of 'has no paper', "
        "so a chip and its own opposite return the same rows",
        '''    elif view == "rx_cash" and db is not None:
        where = and_(Claim.id.is_(None),
                     PrescriptionItem.prescription_id.in_(_script_on_file(db)))''',
        '''    elif view == "rx_cash":
        where = Claim.id.is_(None)          # planted: the first cut of it''',
    ),
    (
        "reversed answered off the dispensings, where it reads nought for ever",
        '''    counts["reversed"] = int(
        _reversed_query(db, q=q, days=days)
        .with_entities(func.count(func.distinct(Claim.id))).scalar() or 0)''',
        '''    # planted: counted off the dispensings, which is where it was and
    # why twenty reversed claims showed as a nought
    counts["reversed"] = int(
        base.with_entities(func.count(func.distinct(Dispensing.id)))
        .filter(Claim.status == "reversed").scalar() or 0)''',
    ),
    (
        "one count per chip instead of one query for all of them",
        '''    row = base.with_entities(*asked).one()''',
        '''    # planted: a count per chip, which is how it was written first
    row = base.with_entities(*asked).one()
    for _name, _l, _a in VIEWS:
        if _name == "reversed":
            continue
        _one = _history_base(db, days=days, eager=False)
        _w = view_condition(_name, paper, db)
        if _w is not None:
            _one = _one.filter(_w)
        _one.with_entities(func.count(func.distinct(Dispensing.id))).scalar()''',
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
    (
        "the search narrowed back to the script, so a claim number finds nothing",
        '''                Claim.claim_number.ilike(like),
                Sale.sale_number.ilike(like),''',
        '''                # planted: back to what it searched before''',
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
