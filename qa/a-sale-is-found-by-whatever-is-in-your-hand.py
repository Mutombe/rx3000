"""A sale is found by any of the four numbers somebody actually holds.

    python -E qa/a-sale-is-found-by-whatever-is-in-your-hand.py
    python -E qa/a-sale-is-found-by-whatever-is-in-your-hand.py --plant

WHY THIS EXISTS

    "In the search, it should be possible to search by the script number or
     even the claim number as well. We just need flexibility."

A person at a counter, or on the telephone, is holding exactly one piece of
paper, and which one is not a question they should have to answer before they
are allowed to look anything up:

    the slip          sales.sale_number
    the person        the patient's name
    the bag's label   prescriptions.rx_number, printed and barcoded on it
    the claim copy    claims.claim_number

THE CLAIM NUMBER WAS THE MISSING ONE, and it is the one that arrives by
telephone - a patient ringing about CLM261299777, or a funder querying it. The
sale's number is a different string, so the only route from one to the other
was: open the claim, read the sale number off it, type that in. Three steps,
performed while somebody waits on the line.

AND IT WAS MISSING TWICE. The awaiting-payment list and the register each
carried their own copy of the same search, which is how the register came to
answer about three of the four. So this guard asks BOTH screens the same four
questions. A box that answers about a claim number on one screen and not on
the next is worse than one that answers nowhere, because the first teaches you
to trust it.

THREE SCREENS, ONE QUESTION. The awaiting-payment list and the register look
for a SALE; the dispensary console looks for a SCRIPT. All three are asked by
somebody holding one piece of paper, so all three are checked here - including
the hardest one, a script found by the claim number on the claim copy, which
has no column joining it and has to go back through the per-line link.

THE DUPLICATE IS THE OTHER HALF, AND IT HIDES. Sale to line is one to many,
and sale to claim is too: a reversal and its replacement both point at the
same sale. Done as a join, the bag matches twice - but legacy `Query.all()`
returns unique entities, so the LIST still looks right and nothing on screen
is wrong.

What is not deduplicated is the register's own `total`, which `paging.page`
works out with a separate `count()`. A join there makes the register state
"2 sales" above a list showing one, and gives it an empty last page. So this
guard gives one sale TWO claims and reads the TOTAL, not just the rows -
checking the rows alone passes while the bug is live, which is how a guard
comes to certify the thing it was written to catch.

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
#: ONE FILE PER PROCESS. The plant runner is a subprocess and this parent
#: holds its own engine; a shared name kills the child on PermissionError,
#: and a crash exits non-zero, which reads as "caught".
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-found-by-hand-{os.getpid()}.db")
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

#: THE FOUR NUMBERS, and deliberately four shapes that cannot be mistaken for
#: one another. A fixture where the invoice and the claim share a prefix would
#: pass with a search that matched the wrong column.
INVOICE = "INV-900001"
SCRIPT = "RX261299001"
CLAIM = "CLM261299777"
REPLACEMENT = "CLM261299778"
#: A surname and nothing else. No real person's details go in this repository.
SURNAME = "MAKONI"


def shop(db) -> tuple[str, int]:
    """A pharmacy with a cashier, a drawer, and one bag carrying all four."""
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

    # NO `pharmacy_id` ON A MEDICAL AID. The table is shared rather than
    # tenanted - a society exists whether or not this pharmacy deals with it
    # - and `scheme_code` is NOT NULL.
    aid = models.MedicalAid(name="Sunrise Health", scheme_code="SUN")
    db.add(aid)
    db.commit()

    patient = models.Patient(first_name="Tendai", last_name=SURNAME,
                             medical_aid_id=aid.id, pharmacy_id=gid)
    db.add(patient)
    db.commit()

    # Schedule 1 is P, over the counter: a till may not sell anything higher,
    # and a fixture that used one would be testing the refusal instead.
    product = models.Product(name="PARACETAMOL TABS 20S", strength="500mg",
                             schedule=1, unit_price=12.0, cost_price=3.0,
                             vat_rate=0.0, units_per_pack=20,
                             quantity_on_hand=100, active=True,
                             pharmacy_id=gid)
    db.add(product)
    db.commit()
    db.add(models.StockBatch(product_id=product.id, batch_number="L1",
                             expiry_date=LATER, quantity_received=100,
                             quantity_remaining=100, unit_cost=3.0,
                             branch_id=branch.id, pharmacy_id=gid))
    db.commit()

    script = models.Prescription(rx_number=SCRIPT, patient_id=patient.id,
                                 date_prescribed=date.today(),
                                 status="dispensed", pharmacy_id=gid)
    db.add(script)
    db.commit()
    line = models.PrescriptionItem(prescription_id=script.id,
                                   product_id=product.id, quantity=20,
                                   pharmacy_id=gid)
    db.add(line)
    db.commit()

    sale = models.Sale(sale_number=INVOICE, patient_id=patient.id,
                       cashier_id=who.id, subtotal=12.0, vat_amount=0.0,
                       total=12.0, payment_method="", status="pending",
                       branch_id=branch.id, pharmacy_id=gid,
                       created_at=datetime.utcnow())
    db.add(sale)
    db.commit()
    db.add(models.SaleItem(sale_id=sale.id, product_id=product.id,
                           description="PARACETAMOL TABS 20S", quantity=1,
                           unit_price=12.0, vat_rate=0.0, line_total=12.0,
                           prescription_item_id=line.id, pharmacy_id=gid))
    db.commit()

    # TWO CLAIMS ON ONE SALE, which is the ordinary case rather than a corner:
    # a claim is reversed and a replacement is raised against the same bag.
    # Both must find it, and finding it twice must not show it twice.
    for number, state in ((CLAIM, "reversed"), (REPLACEMENT, "submitted")):
        db.add(models.Claim(claim_number=number, sale_id=sale.id,
                            patient_id=patient.id, medical_aid_id=aid.id,
                            amount_claimed=12.0, status=state,
                            pharmacy_id=gid))
    db.commit()

    # A SECOND BAG THAT MUST NOT COME BACK. Without a stranger in the list,
    # a search that ignored its term entirely would pass every check above.
    other = models.Sale(sale_number="INV-900002", cashier_id=who.id,
                        subtotal=3.0, vat_amount=0.0, total=3.0,
                        payment_method="", status="pending",
                        branch_id=branch.id, pharmacy_id=gid,
                        created_at=datetime.utcnow())
    db.add(other)
    db.commit()
    return who.username, sale.id


def checks() -> list[str]:
    wrong: list[str] = []
    # `job_session` and not a bare `SessionLocal`: the tenant stamp is
    # registered per session, and rows written without it carry no pharmacy
    # and are invisible to every scoped query that follows.
    db = job_session()
    who, sale_id = shop(db)
    db.close()

    # NOT inside the lifespan: `create_all` above has already built the
    # schema, and the startup seeder expects a user called "admin".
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

    def awaiting(term: str):
        got = client.get("/api/pos/sales?status=pending,part_paid&limit=50"
                         f"&q={term}", headers=head)
        return got.status_code, (got.json() if got.status_code == 200 else [])

    #: The register's rows AND the figure it states above them. They are two
    #: different queries - `paging.page` counts separately from what it slices
    #: - so they can disagree, and when they do the stated one is the lie
    #: somebody acts on.
    def register(term: str):
        got = client.get(f"/api/pos/sales/history?status=pending&q={term}",
                         headers=head)
        if got.status_code != 200:
            return got.status_code, [], -1
        body = got.json()
        return 200, body.get("items", []), body.get("total", -1)

    #: Each of the four, on both screens. The term, and what to call it.
    ASKED = ((INVOICE, "the invoice number off the slip"),
             (SURNAME, "the patient's surname"),
             (SCRIPT, "the script number off the bag's label"),
             (CLAIM, "the claim number off the claim copy"),
             (REPLACEMENT, "the replacement claim's number"))

    for term, called in ASKED:
        code, rows = awaiting(term)
        ids = [r["id"] for r in rows] if code == 200 else []
        say(code == 200 and ids == [sale_id],
            f"Awaiting payment finds the bag by {called}"
            + ("" if code == 200 and ids == [sale_id]
               else f" - {code}, got {len(ids)} row(s) {ids}, wanted [{sale_id}]"))

    for term, called in ASKED:
        code, rows, total = register(term)
        ids = [r["id"] for r in rows] if code == 200 else []
        say(code == 200 and ids == [sale_id],
            f"the register finds the bag by {called}"
            + ("" if code == 200 and ids == [sale_id]
               else f" - {code}, got {len(ids)} row(s) {ids}, wanted [{sale_id}]"))
        # AND SAYS SO HONESTLY. One bag found, so the figure above the list is
        # one - however many claims or lines matched to find it.
        say(total == 1,
            f"the register counts it once when found by {called} "
            f"(it says {total})")

    # AND THE DISPENSARY, which is the third screen asking the same question.
    #
    # A dispenser holding a claim copy was the one person who could not find
    # the SCRIPT by the number on it. There is no column joining the two - the
    # link is per line, the same one `Sale.rx_number` walks the other way - so
    # this goes back through the chain, and it is the part most likely to be
    # quietly dropped in a refactor.
    def scripts_for(term: str):
        got = client.get(f"/api/prescriptions?q={term}&limit=20", headers=head)
        return got.status_code, (got.json() if got.status_code == 200 else [])

    for term, called in ((SCRIPT, "its own number"),
                         (SURNAME, "the patient's surname"),
                         (CLAIM, "the claim number off the claim copy"),
                         (REPLACEMENT, "the replacement claim's number")):
        code, rows = scripts_for(term)
        numbers = [r.get("rx_number") for r in rows] if code == 200 else []
        say(code == 200 and numbers == [SCRIPT],
            f"the dispensary finds the script by {called}"
            + ("" if code == 200 and numbers == [SCRIPT]
               else f" - {code}, got {len(numbers)} {numbers}"))

    code, rows = scripts_for("ZZQQ99")
    say(code == 200 and not rows,
        "the dispensary finds no script for a number nobody holds"
        + ("" if code == 200 and not rows else f" - {code}, {len(rows)} row(s)"))

    # A TERM NOTHING CARRIES. Without this a search that returned the whole
    # list would pass every check above.
    code, rows = awaiting("ZZQQ99")
    say(code == 200 and not rows,
        "Awaiting payment finds nothing for a number nobody holds"
        + ("" if code == 200 and not rows else f" - {code}, {len(rows)} row(s)"))
    code, rows, total = register("ZZQQ99")
    say(code == 200 and not rows and total == 0,
        "the register finds nothing, and counts nothing, for a number nobody "
        "holds" + ("" if code == 200 and not rows and total == 0
                   else f" - {code}, {len(rows)} row(s), total {total}"))

    return wrong


def report() -> int:
    wrong = checks()
    engine.dispose()
    SCRATCH.unlink(missing_ok=True)
    if wrong:
        print("\nThe box does not answer about everything somebody holds:")
        for line in wrong:
            print("  - " + line)
        print("\nall four live in `_asked_about` in pos_router, and both "
              "screens\nmust go through it - that is the whole point of it "
              "being one function.")
        return 1
    print("\nok   the slip, the person, the script and the claim all find it, "
          "on all\n     three screens, and a bag with two claims appears once "
          "and is counted once")
    return 0


PLANTS = {
    # THE SAME GAP ON THE DISPENSARY'S SIDE. `scripts.search` matched the
    # script number, the draft reference, the patient and the prescriber, and
    # not the claim number - so a dispenser holding a claim copy had nothing
    # to type it into.
    "the claim number dropped from the script search": (
        "backend/app/services/scripts.py",
        "                     Prescription.id.in_(off_a_claim),\n",
        ""),
    # THE FAULT THIS WAS WRITTEN FOR: the claim number not searched at all,
    # which is how it stood until today.
    "the claim number dropped from the search": (
        "backend/app/routers/pos_router.py",
        "                Sale.id.in_(off_a_script),\n"
        "                Sale.id.in_(on_a_claim),",
        "                Sale.id.in_(off_a_script),"),
    # THE DUPLICATE. A join instead of a subquery, which is the obvious way to
    # write it and shows a bag once per claim against it.
    "the claim matched by a join, so one bag appears twice": (
        "backend/app/routers/pos_router.py",
        "    return (query.outerjoin(Patient, Sale.patient_id == Patient.id)\n"
        "            .filter(or_(\n"
        "                func.lower(Sale.sale_number).like(like),",
        "    return (query.outerjoin(Patient, Sale.patient_id == Patient.id)\n"
        "            .outerjoin(Claim, Claim.sale_id == Sale.id)\n"
        "            .filter(or_(\n"
        "                func.lower(Claim.claim_number).like(like),\n"
        "                func.lower(Sale.sale_number).like(like),"),
    # AND THE DRIFT, which is the reason this is one function. The register
    # going back to its own copy of the search - three of the four - is
    # exactly the state the code was in, and it has to fail on the register's
    # half of the checks while the awaiting-payment half still passes.
    "the register back on its own copy of the search": (
        "backend/app/routers/pos_router.py",
        # The trailing newline is load bearing: without it this also matches
        # `list_sales`, whose next line begins `return query.order_by(...)`,
        # and the plant finds its anchor twice.
        "        query = _asked_about(db, query, term)\n"
        "    return query\n",
        "        like = f\"%{term.lower()}%\"\n"
        "        query = (query.outerjoin(Patient, Sale.patient_id == Patient.id)\n"
        "                 .filter(func.lower(Sale.sale_number).like(like)))\n"
        "    return query\n"),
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
