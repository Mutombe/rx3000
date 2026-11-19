"""A four-digit drug code is not shamed, because the funders pay them.

WHAT THIS IS ABOUT. `scheme_codes.nappi_shaped` required six to nine digits
and marked everything shorter as a code the funder would reject - on the line,
in the billing list, and in `missing_for`, which feeds the "lines it cannot
identify" count. Measured against every claim this pharmacy has actually filed
on the NH263 production estate, 19 November 2026:

    4 digits     26 sent     18 in an APPROVED claim   (69%)
    5 digits     25 sent     14 in an APPROVED claim   (56%)
    6 digits    186 sent     83 in an APPROVED claim   (45%)

Short codes are approved MORE often than six-digit ones, and not one refusal
in the log mentions the code - they are biometric and test-environment. The
catalogue meanwhile holds 5,875 four-digit entries against 770 six-digit ones,
so the rule marked most of the shop and was wrong about nearly all of it.
Reported from the counter:

    "4 digit codes are okay just as much as the 6 digit codes, there is no
    need to shame them"

WHY A WARNING THAT IS USUALLY WRONG IS WORSE THAN NO WARNING. `nappi_shaped`
was written deliberately loose "because being wrong in the strict direction
would mark correct codes and teach dispensers to click past the mark, which is
how a warning stops working". That reasoning was right and the threshold was
still too strict. This guard is the threshold's replacement: a code is there,
or it is not.

WHAT IS STILL REFUSED, and must stay refused: a line with NO code at all. The
funder cannot identify the medicine and the line is rejected, which is a true
thing to say and the only true thing left to say.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-shortcode.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy                # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import scheme_codes                        # noqa: E402

Base.metadata.create_all(engine)

#: Codes this pharmacy has actually had paid, shortest first. Real values from
#: approved claims on the production estate, not invented lengths.
PAID = ["2160", "2193", "3064", "11346", "19876", "001011", "002395"]


def run() -> list[str]:
    wrong: list[str] = []

    # ---- 1. A CODE THAT WAS PAID IS NOT CALLED UNPAYABLE -----------------
    for code in PAID:
        if not scheme_codes.nappi_shaped(code):
            wrong.append(
                f"{code} is marked as a code the funder cannot identify, and "
                f"this pharmacy has been PAID on it. A warning that is wrong "
                f"about the codes in the catalogue teaches a dispenser to "
                f"look past the one that is right.")

    # ---- 2. NOTHING IS STILL NOTHING -------------------------------------
    for empty in ("", "   ", None):
        if scheme_codes.nappi_shaped(empty):
            wrong.append(
                f"{empty!r} passes as a code. A line with nothing on it is "
                f"rejected by the funder and the screen has to say so.")

    # ---- 3. THROUGH THE ROUTE THE SCREEN READS ---------------------------
    db = SessionLocal()
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            shop = models.Pharmacy(name="Short Code Pharmacy")
            db.add(shop)
            db.flush()
            tenancy.stamp(db)

            scheme = models.MedicalAid(name="A Scheme", scheme_code="SCH1")
            db.add(scheme)
            db.flush()

            short = models.Product(name="Short Coded Tablet", nappi_code="2160",
                                   unit_price=1.0, pharmacy_id=shop.id)
            none = models.Product(name="Uncoded Tablet", nappi_code="",
                                  unit_price=1.0, pharmacy_id=shop.id)
            db.add_all([short, none])
            db.commit()

            missing = scheme_codes.missing_for(db, scheme.id,
                                               [short.id, none.id])
            if short.id in missing:
                wrong.append(
                    "a medicine carrying a four-digit code is counted among "
                    "the lines the funder cannot identify, so the billing "
                    "list warns about a line that will be paid.")
            if none.id not in missing:
                wrong.append(
                    "a medicine with no code at all is NOT counted as one the "
                    "funder cannot identify. That line really is rejected, "
                    "and nobody is told.")

            read = scheme_codes.for_products(db, scheme.id, [short.id])
            row = read.get(short.id) or {}
            if row.get("doubtful"):
                wrong.append(
                    "the four-digit code comes back flagged `doubtful`, so "
                    "the field colours it and the mark appears beside it.")
            if row.get("said"):
                wrong.append(
                    f"a four-digit code comes back with something to say "
                    f"about it: {row['said']!r}. There is nothing wrong with "
                    f"it, so there is nothing to say.")
    finally:
        db.close()
    return wrong


def plant() -> int:
    """The length rule comes back, which is what it used to be."""
    src = ROOT / "backend/app/services/scheme_codes.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = """    code = (code or "").strip()
    return bool(code)"""
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the lines it edits have moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, """    code = (code or "").strip()
    return bool(code) and code.isdigit() and len(code) in NAPPI_DIGITS""", 1)
    mine = pathlib.Path(tempfile.gettempdir()) / "rx-shortcode-plant.db"
    if mine.exists():
        mine.unlink()
    env = {**os.environ, "RX_GUARD_DB": str(mine),
           "DATABASE_URL": f"sqlite:///{mine.as_posix()}"}
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        # A fresh process: this one has already imported the module, and
        # rewriting a file it holds proves nothing.
        # `-B` and PYTHONDONTWRITEBYTECODE: the child imports the PLANTED
        # module and Python caches it, and the restored source can have the
        # same size and a timestamp inside the same second - so the cache
        # outlives the plant and the next honest run reads the planted code
        # out of __pycache__. Seen on 19 Nov 2026, as a guard failing
        # immediately after passing with correct source on disk.
        done = subprocess.run([sys.executable, "-E", "-B",
                               str(pathlib.Path(__file__))],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env={**env,
                                   "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - the length rule came back and passed, "
                  "or the re-check never ran:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with which drug "
              f"codes this product believes\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   a code that has been paid is not called unpayable, and a line "
          "with no code at all still says so")
