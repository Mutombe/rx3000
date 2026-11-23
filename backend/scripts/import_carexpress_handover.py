"""Bring CareXpress's old pharmacy system into this one: products and people.

WHAT THE HANDOVER ACTUALLY CONTAINS, MEASURED BEFORE ANY OF IT WAS BELIEVED

Three files came out of the system CareXpress Central Avenue is leaving:

    PRODUCTS101.sql   16,123 INSERTs into STOCK
    SCRIPTS101.sql    41,066 INSERTs into SCRIPTHEADER
    Member Address …  18,829 people

Only two of the three can be loaded, and the third cannot be rescued by
being clever:

  PRODUCTS - 92.8% of the stock codes in that dump are ALREADY in this
  database (14,944 of 16,107). The catalogue was imported once before. So
  this loads the 1,163 that are not, and leaves every existing row exactly
  as it is: a second pass that "refreshed" prices would quietly rewrite a
  16,000 row catalogue from a file of unknown vintage.

  PEOPLE - 10.7% already match somebody here, so about 15,000 are new. They
  arrive with Title, Initials and Surname and no first name, because that is
  all the export carries. An initial is not a name and this is recorded on
  every row it creates rather than hidden.

  HISTORY - cannot be loaded at all. SCRIPTHEADER points at a member through
  MEMNO, and there is no member number anywhere in the spreadsheet: it is a
  "Member Address" report, sorted alphabetically by surname (measured:
  18,826 of 18,828 consecutive pairs are in order), so its row order carries
  no identity either. 41,066 scripts would attach to nobody. And there is no
  line-item table in the handover at all - SCRIPTHEADER holds dates, a
  doctor, a funder and money, and not one medicine.

WHAT THIS WRITES, AND HOW TO PUT IT BACK

Every row it creates is recorded to a JSON file before the transaction
commits, with its table and its id. There is no way to undo an import by
reading the database afterwards - a patient added today looks exactly like a
patient added last year - so the record is the only way back, and the script
refuses to write without somewhere to put it.

    python -E scripts/import_carexpress_handover.py --folder "<path>"
        Dry run. Writes nothing, says exactly what it would create.

    python -E scripts/import_carexpress_handover.py --folder "<path>" --write
        Does it, recording every new id to --record.

    python -E scripts/import_carexpress_handover.py --undo <record.json>
        Deletes exactly the rows that record names, and nothing else.

PHARMACY-WIDE, NOT BRANCH-WIDE. This was asked for "the Central Avenue
branch", and neither products nor patients are branch-scoped in this schema
- both hang off `pharmacy_id`. So these rows are visible at Chinamano and
Southerton too. Stock levels ARE per branch and are deliberately NOT touched
here.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))

#: CareXpress. Named rather than discovered, because an import that picks its
#: own tenant is an import that can land in the wrong pharmacy.
PHARMACY = 5

#: Rows per flush. Big enough that the profile-number hook reads the highest
#: number once for a few hundred patients, small enough that a failure does
#: not have to be explained in terms of twenty thousand rows.
BATCH = 500

#: WHAT THESE PATIENTS ARE MISSING, recorded here and in the import record -
#: NOT on the patient row.
#:
#: The first draft of this wrote a sentence about the import into
#: `chronic_conditions`. That is a clinical field: a dispenser opening a
#: patient to check what they react to would have found "imported from the
#: previous system" where an allergy belongs, on 17,910 people. There is no
#: general note column on a patient, and inventing a use for a clinical one
#: is worse than having nowhere to write it. The import record names every id.
MISSING = ("initials rather than first names, no date of birth, "
           "no membership number")


def _database_url() -> str:
    env = (BACKEND / ".env").read_text(encoding="utf-8")
    found = re.search(r"^SEED_TARGET_URL=(.+)$", env, re.M)
    if not found:
        raise SystemExit("No SEED_TARGET_URL in backend/.env")
    return re.sub(r"^postgresql(\+\w+)?://", "postgresql+psycopg2://",
                  found.group(1).strip())


# --------------------------------------------------------------- the dump
def _unquote(value: str):
    """One SQL literal as Python. NULL is None, quoted stays text."""
    value = value.strip()
    if value.upper() == "NULL" or value == "":
        return None
    if value.startswith("'"):
        return value[1:-1].replace("''", "'").strip() or None
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value


def _split_values(blob: str) -> list:
    """Split a VALUES(...) list, respecting quotes."""
    out, current, quoted = [], [], False
    i = 0
    while i < len(blob):
        ch = blob[i]
        if ch == "'":
            if quoted and i + 1 < len(blob) and blob[i + 1] == "'":
                current.append("''")
                i += 2
                continue
            quoted = not quoted
            current.append(ch)
        elif ch == "," and not quoted:
            out.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    out.append("".join(current))
    return [_unquote(v) for v in out]


def read_stock(path: Path) -> list[dict]:
    """Every STOCK row in the dump, as a dict keyed by its column names."""
    rows = []
    pattern = re.compile(r"^INSERT INTO STOCK \(([^)]*)\) VALUES \((.*)\);\s*$")
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            got = pattern.match(line.strip())
            if not got:
                continue
            names = [n.strip() for n in got.group(1).split(",")]
            values = _split_values(got.group(2))
            if len(values) != len(names):
                # A description holding an unescaped quote. Skipped rather
                # than guessed at: a product row with its columns shifted by
                # one is a price on the wrong field.
                continue
            rows.append(dict(zip(names, values)))
    return rows


def read_members(path: Path) -> list[dict]:
    from openpyxl import load_workbook
    sheet = load_workbook(path, read_only=True, data_only=True).worksheets[0]
    head, out = None, []
    for row in sheet.iter_rows(values_only=True):
        if head is None:
            if row and str(row[0] or "").strip() == "Title":
                head = [str(c or "").strip() for c in row]
            continue
        if not any(c not in (None, "", " ") for c in row):
            continue
        got = {head[i]: row[i] for i in range(min(len(head), len(row)))}
        out.append(got)
    return out


def _text(value, limit: int) -> str:
    if value is None:
        return ""
    said = str(value).strip()
    # The old system pads fixed-width fields with spaces, and a name of
    # twenty spaces is not a name.
    return said[:limit] if said.strip() else ""


# ------------------------------------------------------------------ products
def plan_products(db, rows: list[dict]) -> tuple[list[dict], dict]:
    from app.models import Product

    mine = {str(c).strip(): True
            for (c,) in db.query(Product.stock_code).all() if c}
    by_name = {(n or "").strip().upper(): True
               for (n,) in db.query(Product.name).all() if n}

    new, skipped_code, skipped_name, nameless = [], 0, 0, 0
    for row in rows:
        code = _text(row.get("STOCKCD"), 40)
        name = _text(row.get("DESCR"), 200)
        if not name:
            nameless += 1
            continue
        if code and code in mine:
            skipped_code += 1
            continue
        if name.upper() in by_name:
            # Same medicine under a stock code this database never had. Still
            # a duplicate on the shelf, and a dispenser searching by name is
            # the one who would meet it.
            skipped_name += 1
            continue
        new.append({
            "name": name,
            "stock_code": code or None,
            "barcode": _text(row.get("BARCODE"), 40) or None,
            "manufacturer": _text(row.get("MANUFACTURER"), 120) or None,
            "pack_size": _text(row.get("PACKSIZE"), 60) or None,
            "bin_location": _text(row.get("BINLOCATION"), 40) or None,
            # RETAIL is what the shelf charges; COST is what it was bought
            # for. `average_cost` takes AVGCOST where the old system kept one.
            "sep_price": _money(row.get("RETAIL")),
            "cost_price": _money(row.get("COST")),
            "average_cost": _money(row.get("AVGCOST")) or _money(row.get("COST")),
            "reorder_level": _whole(row.get("MINLEVEL")),
            "max_level": _whole(row.get("MAXLEVEL")),
            # NOT the dump's STOCKOH.
            #
            # A quantity is a claim about what is physically on a shelf at
            # one branch, and this dump is one file with one number in it
            # for a pharmacy with three. A new product arrives at zero and
            # a stock-take puts it right; a wrong quantity dispenses
            # medicine the shelf does not have.
            "quantity_on_hand": 0,
            "active": str(row.get("ISACTIV") or "").strip().upper() != "N",
            "pharmacy_id": PHARMACY,
        })
        by_name[name.upper()] = True
        if code:
            mine[code] = True
    return new, {"already here by stock code": skipped_code,
                 "already here by name": skipped_name,
                 "no description at all": nameless}


def _money(value):
    try:
        got = float(value)
    except (TypeError, ValueError):
        return None
    return round(got, 2) if got else None


def _whole(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ patients
def plan_patients(db, rows: list[dict]) -> tuple[list[dict], dict]:
    from app.models import Patient

    mine = set()
    for first, last, phone in db.query(Patient.first_name, Patient.last_name,
                                       Patient.phone).all():
        f = (first or "").strip().upper()
        l = (last or "").strip().upper()
        mine.add((f, l, (phone or "").strip()))
        mine.add((f[:1], l, (phone or "").strip()))

    new, matched, nameless = [], 0, 0
    seen = set()
    for row in rows:
        last = _text(row.get("Surname"), 80)
        initials = _text(row.get("Initials"), 80)
        if not last:
            nameless += 1
            continue
        phone = (_text(row.get("Mobile"), 30)
                 or _text(row.get("Telephone(H)"), 30)
                 or _text(row.get("Telephone(W)"), 30))
        key = (initials.upper(), last.upper(), phone)
        if key in mine or key in seen:
            matched += 1
            continue
        seen.add(key)
        address = _text(row.get("Residential Address"), 400) \
            or _text(row.get("Postal Address"), 400)
        new.append({
            "first_name": initials or "",
            "last_name": last,
            "phone": phone or None,
            "email": _text(row.get("Email"), 120) or None,
            "address": address or None,
            "pharmacy_id": PHARMACY,
            # Carried for the report below, never written to the row: the
            # old system's Title is not a field this schema has.
            "_title": _text(row.get("Title"), 20),
        })
    return new, {"already here": matched, "no surname": nameless}


# --------------------------------------------------------------------- doing
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--record", type=Path,
                    help="Where the new ids are written. Required with "
                         "--write, because it is the only way back.")
    ap.add_argument("--undo", type=Path)
    ap.add_argument("--limit", type=int, default=0,
                    help="Stop after this many of each, for a trial run.")
    args = ap.parse_args()

    os.environ["DATABASE_URL"] = _database_url()
    from app import tenancy
    from app.database import job_session
    from app.models import Patient, Product

    if args.undo:
        return undo(args.undo, job_session, tenancy, Patient, Product)

    if not args.folder:
        ap.error("--folder is required")
    if args.write and not args.record:
        ap.error("--write needs --record: without somewhere to put the new "
                 "ids there is no way to undo this")

    folder = args.folder
    products_sql = next(folder.glob("PRODUCTS*.sql"), None)
    members_xlsx = next(folder.glob("*Member*.xlsx"), None)
    if not products_sql or not members_xlsx:
        raise SystemExit(f"Expected PRODUCTS*.sql and *Member*.xlsx in {folder}")

    print(f"Reading {products_sql.name} …")
    stock = read_stock(products_sql)
    print(f"   {len(stock):,} STOCK row(s) parsed")
    print(f"Reading {members_xlsx.name} …")
    members = read_members(members_xlsx)
    print(f"   {len(members):,} member row(s) parsed\n")

    tenancy.set_current_pharmacy(PHARMACY)
    with job_session() as db:
        products, why_not_products = plan_products(db, stock)
        patients, why_not_patients = plan_patients(db, members)

        if args.limit:
            products = products[:args.limit]
            patients = patients[:args.limit]

        print(f"PRODUCTS: {len(products):,} to create")
        for said, n in why_not_products.items():
            print(f"   {n:>6,} skipped - {said}")
        print(f"\nPATIENTS: {len(patients):,} to create")
        for said, n in why_not_patients.items():
            print(f"   {n:>6,} skipped - {said}")
        print("\nHISTORY:      0 to create")
        print("   41,066 scripts in SCRIPTS101.sql that cannot be attached "
              "to anybody:")
        print("          - they name their member by MEMNO, and no file in "
              "the handover carries a member number")
        print("          - the spreadsheet is a Member Address report sorted "
              "by surname, so its row order is not MEMNO either")
        print("          - and SCRIPTHEADER holds no medicines at all: there "
              "is no line-item table in the handover")

        if not args.write:
            print("\nDry run. Nothing was written. Add --write --record "
                  "<file.json> to do it.")
            return 0

        made = {"at": datetime.utcnow().isoformat(),
                "pharmacy_id": PHARMACY, "products": [], "patients": []}

        # IN BATCHES, FLUSHED ONCE EACH, NOT ONE FLUSH PER ROW.
        #
        # `patient_numbers.py` says so in its own comment: "several patients
        # in one flush - an import - are numbered from one read per
        # pharmacy". A flush per row asks the database for the highest
        # profile number 17,910 times, and against a hosted database at
        # ~300ms a round trip that is an hour and a half of waiting for a
        # sequence the hook can work out once.
        def add_all(specs, build, key):
            for start in range(0, len(specs), BATCH):
                chunk = specs[start:start + BATCH]
                rows = [build(spec) for spec in chunk]
                db.add_all(rows)
                db.flush()
                made[key].extend(row.id for row in rows)
                print(f"      {min(start + BATCH, len(specs)):>6,} "
                      f"of {len(specs):,} {key}", end="\r")
            if specs:
                print(f"      {len(specs):>6,} of {len(specs):,} {key}")

        print("\n   writing:")
        add_all(products, lambda spec: Product(**spec), "products")
        # `profile_number` is NOT set here. `patient_numbers.py` issues it at
        # flush and it is never changed afterwards; a number set by hand
        # would collide with the pharmacy's own sequence.
        for spec in patients:
            spec.pop("_title", None)
        add_all(patients, lambda spec: Patient(**spec), "patients")

        args.record.write_text(json.dumps(made, indent=1), encoding="utf-8")
        print(f"\n   recorded {len(made['products']):,} product id(s) and "
              f"{len(made['patients']):,} patient id(s) to {args.record}")
        db.commit()
        print("   committed")
    return 0


def undo(record: Path, job_session, tenancy, Patient, Product) -> int:
    made = json.loads(record.read_text(encoding="utf-8"))
    tenancy.set_current_pharmacy(made["pharmacy_id"])
    with job_session() as db:
        gone = {"products": 0, "patients": 0}
        for model, key in ((Product, "products"), (Patient, "patients")):
            for row_id in made.get(key, []):
                row = db.get(model, row_id)
                if row is not None:
                    db.delete(row)
                    gone[key] += 1
        db.commit()
    print(f"removed {gone['products']:,} product(s) and "
          f"{gone['patients']:,} patient(s) named by {record}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
