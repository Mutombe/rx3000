"""A dispensing must stay with the line it was written for.

WHY THIS EXISTS

`carexpress_scripts.flush` used to write its three layers through the ORM:
`add_all`, then `flush`, then read each new row's id off the object. Its own
docstring said that was three round trips a batch. It was one per ROW -
measured with a statement counter on the engine, 2,000 prescriptions through
`add_all` sent 2,000 INSERTs - because the unit of work needs every id back.
For the Lobengula export, 102,040 scripts and 201,330 lines, that is about
485,000 round trips: fourteen minutes against a SQLite file on the same disk
and TWELVE AND A HALF HOURS against the hosted database. The fault survived
two imports because the only place it shows is a network.

So the three layers now go in as Core inserts, which batch at a thousand rows
a statement - 1,900 statements became 21 - and the ids come back through
RETURNING.

AND THAT IS THE DANGEROUS PART, WHICH IS WHAT THIS GUARD IS FOR.

RETURNING does not promise to hand ids back in the order the rows were sent.
`sort_by_parameter_order=True` makes it promise, and pays for the promise by
sending one row per statement when it cannot find a sentinel to sort on -
which is exactly what it did here, so the flag is not an option. Each layer
is keyed instead: a prescription is found again by its own `rx_number`, and a
script's lines take that script's own ids in ascending order.

Get any of that wrong and the import attaches one patient's medicine to
another patient's script, in the right quantity, with every count on the
screen correct and nothing anywhere saying so. Two hundred thousand lines of
it. There is no error message for this failure; there is only this file.

WHAT IT CHECKS

    every dispensing has its own item   - no id used twice
    quantities agree, line by line      - the dispensing against its item
    the medicine belongs to the script  - the stock code the file named
    the script belongs to the patient   - the person the file named
    the dispenser is the file's          - initials are per line, not per script
    a batch boundary changes nothing    - run at a batch size of 3

That last one matters more than it looks: the keying is per batch, so a file
whose scripts straddle a flush is the case a single-batch test cannot see.

    python -E qa/a-batched-insert-keeps-the-line-with-its-script.py
    python -E qa/a-batched-insert-keeps-the-line-with-its-script.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / "rx-batched-insert-keeps-its-line.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                 # noqa: E402
from app.database import Base, SessionLocal, engine             # noqa: E402
from app.importers import carexpress_scripts                    # noqa: E402

Base.metadata.create_all(engine)

#: Built so the answer cannot be got right by accident.
#:
#: Three scripts share a patient's surname; two people share a first name; one
#: script carries four lines and another carries one; two scripts hold the
#: SAME medicine in different quantities; and the quantities are all distinct
#: so a swapped line is visible in the arithmetic rather than only in the ids.
#: A positional zip over an unordered return gets this wrong.
WANTED = [
    # (script, when, patient first, patient last, stock code, qty, dispenser)
    ("7001", "2026-03-02", "Tendai", "Moyo", "AMOX500", 21, "TM"),
    ("7001", "2026-03-02", "Tendai", "Moyo", "PARA500", 32, "TM"),
    ("7001", "2026-03-02", "Tendai", "Moyo", "METF850", 43, "TM"),
    ("7001", "2026-03-02", "Tendai", "Moyo", "ATEN50", 54, "TM"),
    ("7002", "2026-03-03", "Tendai", "Ncube", "PARA500", 65, "SK"),
    ("7003", "2026-03-04", "Rudo", "Moyo", "AMOX500", 76, "SK"),
    ("7003", "2026-03-04", "Rudo", "Moyo", "METF850", 87, "RN"),
    ("7004", "2026-03-05", "Farai", "Moyo", "ATEN50", 98, "RN"),
    ("7005", "2026-03-06", "Rudo", "Ncube", "AMOX500", 19, "TM"),
]

#: BY INDEX, BECAUSE THE IMPORTER READS BY INDEX.
#:
#: `carexpress_scripts` takes row[0] as the script number, row[11] and row[12]
#: as the names, row[5] as the stock code, row[7] as the quantity, row[22] as
#: the doctor, row[24] as the dispenser and row[31] as the diagnosis - never
#: by heading, which is right for a file whose headings it cannot rely on and
#: a trap for a fixture written from them. A first attempt at this guard put
#: the columns where the headings suggested and the importer read nothing at
#: all: five scripts in, nought written, and the failure looked like the
#: batching change rather than like the fixture.
#:
#: Confirmed against the real workbook: 32 columns, 'ICD10CD' at 31.
AT = {"Sctno": 0, "Script Date": 1, "Stock Code": 5, "Qty": 7,
      "Firstname": 11, "Surname": 12, "Doctor": 22, "Dispenser": 24,
      "ICD10CD": 31}
WIDTH = 32
HEAD = [""] * WIDTH
for _name, _i in AT.items():
    HEAD[_i] = _name


def a_file(path: pathlib.Path) -> None:
    """The export, in the shape the real ones come in.

    Seven rows of letterhead and then the headings, because that is what
    `HEADER_ROW` in the importer is counting past - a fixture that put the
    headings on row one would be testing a file this pharmacy never sends.
    """
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Patient Item Detail"
    for line in ("CARE XPRESS PHARMACY LOBENGULA", "35 LOBENGULA ST", "", "",
                 "", "", ""):
        sheet.append([line])
    sheet.append(HEAD)
    for number, when, first, last, code, qty, who in WANTED:
        row = [None] * WIDTH
        row[AT["Sctno"]] = number
        row[AT["Script Date"]] = when
        row[AT["Firstname"]] = first
        row[AT["Surname"]] = last
        row[AT["Stock Code"]] = code
        row[AT["Qty"]] = qty
        row[AT["Dispenser"]] = who
        row[AT["Doctor"]] = "DR T CHIKWANHA"
        sheet.append(row)
    book.save(path)
    book.close()


def build() -> int:
    """One tenant, the five people and the four medicines, nothing else."""
    db = SessionLocal()
    with tenancy.unscoped():
        shop = models.Pharmacy(name="Guard Pharmacy (batched insert)")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        seen = set()
        for _n, _w, first, last, *_rest in WANTED:
            if (first, last) in seen:
                continue
            seen.add((first, last))
            db.add(models.Patient(first_name=first, last_name=last,
                                  pharmacy_id=shop.id))
        # ONE USER, BECAUSE EVERY DISPENSING RECORDS WHO DISPENSED IT and
        # that column is NOT NULL. The importer acts as the tenant's
        # lowest-id user; the people named in the export are not users here
        # and stay in the initials field. A first pass at this fixture had no
        # user at all and the run died on an integrity error naming a column,
        # which is how the importer came to say so up front instead.
        db.add(models.User(username="guard", full_name="Guard Operator",
                           password_hash="x", role="pharmacist",
                           pharmacy_id=shop.id))
        for code in {w[4] for w in WANTED}:
            db.add(models.Product(stock_code=code, name=f"{code} tablets",
                                  unit_price=1.0, units_per_pack=1,
                                  pharmacy_id=shop.id))
        db.commit()
        got = shop.id
    db.close()
    return got


def faults() -> list[str]:
    bad: list[str] = []
    pharmacy_id = build()
    folder = pathlib.Path(tempfile.mkdtemp(prefix="rx-batched-"))
    path = folder / "detail.xlsx"
    a_file(path)

    # A BATCH SIZE OF THREE, so the nine lines straddle four flushes.
    #
    # The keying is per batch - `by_number` is rebuilt each time - so a run
    # that fits in one batch cannot see a boundary fault at all, and the real
    # file is 256 batches of them.
    was = carexpress_scripts.BATCH
    carexpress_scripts.BATCH = 3
    try:
        got = carexpress_scripts.load(str(path), pharmacy_id=pharmacy_id,
                                      prefix="GD")
    finally:
        carexpress_scripts.BATCH = was

    scripts = len({w[0] for w in WANTED})
    if got.get("scripts") != scripts:
        bad.append(f"{scripts} scripts were in the file and the importer "
                   f"wrote {got.get('scripts')}")
    if got.get("dispensings") != len(WANTED):
        bad.append(f"{len(WANTED)} lines were in the file and the importer "
                   f"wrote {got.get('dispensings')} dispensings")

    db = SessionLocal()
    with tenancy.unscoped():
        rows = (db.query(models.Dispensing, models.PrescriptionItem,
                         models.Prescription, models.Product, models.Patient)
                .join(models.PrescriptionItem,
                      models.PrescriptionItem.id
                      == models.Dispensing.prescription_item_id)
                .join(models.Prescription,
                      models.Prescription.id
                      == models.PrescriptionItem.prescription_id)
                .join(models.Product,
                      models.Product.id == models.PrescriptionItem.product_id)
                .join(models.Patient,
                      models.Patient.id == models.Prescription.patient_id)
                .filter(models.Prescription.pharmacy_id == pharmacy_id)
                .all())

        # NO ITEM SERVES TWO DISPENSINGS. This is what a mis-keyed group
        # produces first: `at[rx_id] = n` instead of `n + 1` hands every line
        # of a script the same item, and the counts still add up.
        used = [i.id for _d, i, *_r in rows]
        if len(set(used)) != len(used):
            twice = len(used) - len(set(used))
            bad.append(f"{twice} dispensing(s) share a prescription line with "
                       f"another: an item cannot have been dispensed twice by "
                       f"one import")

        # Every line of the file, as the database now holds it.
        here = sorted((p.rx_number, pr.stock_code, int(d.quantity or 0),
                       (d.pharmacist_initial or ""),
                       f"{pa.first_name} {pa.last_name}",
                       (d.dispensed_at or datetime(1, 1, 1)).date().isoformat())
                      for d, i, p, pr, pa in rows)
        want = sorted((f"GD{number}", code, qty, who.upper(),
                       f"{first} {last}", when)
                      for number, when, first, last, code, qty, who in WANTED)
        if here != want:
            # Said line by line. "The rows differ" sends somebody reading two
            # hundred thousand rows; naming the line says which fact moved.
            only_here = [r for r in here if r not in want]
            only_want = [r for r in want if r not in here]
            for row in only_want[:4]:
                bad.append(f"the file says {row} and nothing in the database "
                           f"says it")
            for row in only_here[:4]:
                bad.append(f"the database says {row} and the file never did")

        # AND THE QUANTITY ON THE DISPENSING IS THE QUANTITY ON ITS LINE.
        # Checked separately from the comparison above because a swap that
        # moved a pair of lines between two scripts of the same patient would
        # satisfy that comparison and still be wrong here.
        for d, i, p, _pr, _pa in rows:
            if int(d.quantity or 0) != int(i.quantity or 0):
                bad.append(f"{p.rx_number}: the dispensing says "
                           f"{d.quantity} and the line it is for says "
                           f"{i.quantity}")
    db.close()
    return bad


PLANTS = {
    "a script's lines are handed out in the wrong order": (
        "backend/app/importers/carexpress_scripts.py",
        "                for ids in mine.values():\n"
        "                    ids.sort()",
        "                for ids in mine.values():\n"
        "                    ids.sort(reverse=True)",
    ),
    "every line of a script takes the first line's id": (
        "backend/app/importers/carexpress_scripts.py",
        "                    at[rx_id] = n + 1",
        "                    at[rx_id] = n",
    ),
    "the lines are grouped by nothing and zipped by position": (
        "backend/app/importers/carexpress_scripts.py",
        "                    rx_id = row[\"prescription_id\"]\n"
        "                    n = at.get(rx_id, 0)\n"
        "                    items.append(mine[rx_id][n])\n"
        "                    at[rx_id] = n + 1",
        "                    items = [i for i, _rx in back]\n"
        "                    break",
    ),
    "a prescription is found by position instead of by its number": (
        "backend/app/importers/carexpress_scripts.py",
        "                rx_id = by_number[script[\"number\"]]",
        "                rx_id = list(by_number.values())[0]",
    ),
    "a short return is not noticed": (
        "backend/app/importers/carexpress_scripts.py",
        "            missed = [s_[\"number\"] for s_ in pending\n"
        "                      if s_[\"number\"] not in by_number]",
        "            missed = []",
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a batched insert has moved a line off its own script")
        for line in bad:
            print(f"  - {line}")
        return 1
    print(f"ok   {len(WANTED)} lines over "
          f"{len({w[0] for w in WANTED})} scripts, written in batches of 3, "
          f"each dispensing still on its own line, in its own quantity, on "
          f"its own patient's script")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once "
                  f"({text.count(old)})")
            missed.append(name)
            continue
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the module being planted, so re-running `faults()` here
            # would test the copy in memory; and a .pyc written from planted
            # source outlives the restore and fails the next honest run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
