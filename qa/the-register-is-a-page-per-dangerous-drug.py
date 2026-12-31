"""The controlled register is DD, a page per drug, received and supplied.

ASKED FOR, with a photograph of the book:

    "the controlled register should only have DDs, dangerous drugs, there
     should be a list of the drigs in the main page and when we click the
     drug we should be able to see the register ... we should show every
     deduction and addition which means whern the stock is recived we
     should be able to see it, the recieval line should be marked and
     colored"

THE BOOK IN THE PHOTOGRAPH is headed "Name of Drug" and ruled into Date /
Name and address of patient or supplier / Reference / Amount received /
Amount supplied / Stock on Hand / Signature. A page per substance, with
deliveries and hand-overs on the same running balance.

WHAT THIS PRODUCT HAD was one list of every controlled movement in date
order, across schedules 5 and 6 together. That is a different document.

DD IS SCHEDULE 6, AND SCHEDULE 5 IS NOT. `jurisdictions` says it plainly:
6 is "Dangerous drug", code DD, the Dangerous Drugs Act the category is
named for; 5 is "Prescription preparation, Tenth Schedule", code PP10.
Both carry `register=True` because both are statutory records - and they
are two records, not one. A pregabalin hand-over was sitting in what a
pharmacist calls the DD register.

WHAT THIS COSTS, SAID OUT LOUD: at the pharmacy this was asked for, the
DD register is EMPTY. 17 schedule-6 products are stocked and none has
ever been dispensed, while the 65 entries on the old screen were
pregabalin, tramadol and diazepam. That is the correct answer and it will
look like a regression, which is why it is written down here.

PP10 is one choice away rather than deleted. Losing a legal record
because it was not the one being asked about would be the worse mistake.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-dd-register-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
# ZW_SCHEDULES, not a generic name: this product serves more than one
# country and the codes differ. DD is a Zimbabwean category.
from app.jurisdictions import ZW_SCHEDULES                     # noqa: E402
from app.routers import register_router as rr                  # noqa: E402

Base.metadata.create_all(engine)

PAGE = "frontend/src/pages/Register.tsx"
CSS = "frontend/src/styles.css"


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    # ---- 1. DD IS SCHEDULE 6, FROM THE PACK AND NOT FROM MEMORY -----
    six = ZW_SCHEDULES.get(6)
    five = ZW_SCHEDULES.get(5)
    say(getattr(six, "code", "") == "DD",
        f"schedule 6 is the one the law calls DD "
        f"(pack says {getattr(six, 'code', '?')!r})")
    say(getattr(five, "code", "") != "DD",
        f"and schedule 5 is not - it is "
        f"{getattr(five, 'code', '?')!r}, a different statutory record")
    say(rr.DANGEROUS_DRUGS == 6,
        "the register asks for the one the law calls DD")

    db = job_session()
    shop = models.Pharmacy(name="Care Xpress Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)
    dd = models.Product(name="PETHIDINE 100MG/2ML", schedule=6,
                        quantity_on_hand=72, stock_code="PETH100")
    pp10 = models.Product(name="PREGABALIN 75MG", schedule=5,
                          quantity_on_hand=64, stock_code="PREG75")
    db.add_all([dd, pp10])
    db.commit()

    # ---- 2. THE MAIN PAGE IS A LIST OF DRUGS ------------------------
    got = rr.drugs_with_a_register(db=db, _grant=None)
    names = [d["name"] for d in got["drugs"]]
    say(names == ["PETHIDINE 100MG/2ML"],
        f"the register lists the dangerous drugs and nothing else "
        f"(got {names})")
    say(got["drugs"][0]["quantity_on_hand"] == 72,
        "and each one says what is on the shelf against it")

    # A DRUG THAT HAS NEVER MOVED STILL HAS A PAGE.
    say(got["drugs"][0]["entries"] == 0,
        "a drug held and never dispensed is listed with no entries, "
        "rather than left out - which would make the register look like "
        "the shelf")

    # ---- 3. PP10 IS ONE CHOICE AWAY, NOT DELETED --------------------
    other = rr.drugs_with_a_register(schedule=5, db=db, _grant=None)
    say([d["name"] for d in other["drugs"]] == ["PREGABALIN 75MG"],
        "the Tenth Schedule record is still reachable by asking for it")

    # ---- 4. BOTH SIDES OF THE BOOK ----------------------------------
    db.add_all([
        models.RegisterEntry(product_id=dd.id, schedule=6,
                             entry_type="receive", quantity_delta=100,
                             balance_after=172, reference="INV-88213"),
        models.RegisterEntry(product_id=dd.id, schedule=6,
                             entry_type="dispense", quantity_delta=-100,
                             balance_after=72, reference="RX261200184"),
    ])
    db.commit()
    again = rr.drugs_with_a_register(db=db, _grant=None)
    say(again["drugs"][0]["entries"] == 2,
        "a delivery and a hand-over both count as entries on the page - "
        "the book has an Amount received column as well as a supplied one")

    page = (ROOT / PAGE).read_text(encoding="utf-8")
    say('params.set("product_id"' in page,
        "opening a drug asks for that drug's entries, not the whole "
        "register filtered by eye")
    # THE RULE, NOT THE EXPRESSION THAT HAPPENED TO IMPLEMENT IT.
    #
    # This asserted the literal source line
    # `className={e.quantity_delta > 0 ? "reg-in" : ""}`, which is a
    # ternary and not a rule: rewriting the same behaviour any other way
    # failed it, and writing any other behaviour into the same ternary
    # passed it. What the register actually owes a reader is that a line
    # which moved stock WITHOUT a patient behind it is marked, and that
    # the three ways that happens are told apart - a delivery from a
    # supplier, stock gone to another branch, stock in from one.
    # The rule exists AND the row is wired to it. Checking only the first
    # let a plant that blanked the row's className sail through: `look`
    # still said all the right things and nothing on screen wore them.
    say("className={look(" in page,
        "the row wears whatever that rule decides, rather than deciding "
        "again for itself")
    say('row: "reg-in"' in page,
        "a line that brought stock IN is marked as one")
    say('"reg-ibt-out"' in page and '"reg-ibt-in"' in page,
        "and a branch transfer is marked as its own thing, either way")
    say('delta > 0 ? "reg-in" : ""' in page,
        "a kind nobody has taught the page still says which way the "
        "stock went, rather than drawing as an ordinary dispensing")

    css = (ROOT / CSS).read_text(encoding="utf-8")
    say(".reg-table tr.reg-in > td {" in css,
        "marked with a colour, which is what was asked for")
    say(".reg-table tr.reg-ibt-out > td {" in css
        and ".reg-table tr.reg-ibt-in > td {" in css,
        "and the two transfer directions have colours of their own")

    db.close()
    return wrong


PLANTS = {
    "pp10back": ("backend/app/routers/register_router.py",
                 "DANGEROUS_DRUGS = 6", "DANGEROUS_DRUGS = 5"),
    "hidequiet": ("backend/app/routers/register_router.py",
                  "            .filter(Product.schedule == schedule)\n"
                  "            .order_by(Product.name).all())",
                  "            .filter(Product.schedule == schedule,\n"
                  "                    Product.quantity_on_hand > 1000)\n"
                  "            .order_by(Product.name).all())"),
    # Every line draws the same, so a delivery and a hand-over to a patient
    # are told apart only by which number column is empty.
    "nomark": ("frontend/src/pages/Register.tsx",
               'className={look(e.entry_type, e.quantity_delta).row}',
               'className=""'),
    # The loud one made quiet: controlled stock leaving the building for
    # another shop drawn exactly like a dispensing.
    "ibtquiet": ("frontend/src/pages/Register.tsx",
                 'return { word: "to a branch", tone: "danger", '
                 'row: "reg-ibt-out" };',
                 'return { word: "to a branch", tone: "muted", row: "" };'),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    raw = target.read_bytes()
    flat = raw.decode("utf-8").replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    if said:
        print("  " + said[0].strip())
    else:
        last = [ln for ln in (run.stderr or "").strip().splitlines() if ln]
        print(f"  the run could not finish: {last[-1] if last else '?'}")
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL the register is not the book an inspector opens "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   a page per dangerous drug, with what came in and what "
          "went out on it")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
