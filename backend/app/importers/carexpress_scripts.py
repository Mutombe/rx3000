"""CareXpress's dispensing history, out of the same Patient Item Detail export.

That file was already read once, for the people in it — patients, their
schemes, their prescribers. What was left on the floor is the reason the file
exists: **26,543 scripts made of 53,206 dispensed lines**, each with the
medicine, the quantity, what it was sold at, who prescribed it and who handed
it over.

Until this ran, the CareXpress tenant had 45,728 sales and not one
prescription. Every clinical screen in the software — the dispensing history, a
patient's own record, the controlled register, repeats, chronics, churn — was
empty for a pharmacy with sixteen months of trading behind it.

WHAT A SCRIPT IS HERE

`Sctno` groups the lines. One script number, one date, one patient, one
prescriber, one or more medicines. That grouping is the whole value of the
file: a sale tells you money changed hands, a script tells you what a person
was being treated for and what they are due next.

THREE THINGS THIS DELIBERATELY DOES NOT DO

  **It does not invent a diagnosis.** 53,141 of the 53,206 lines carry
  `Z76.9`: the incumbent's placeholder for "no reason recorded". Loading that
  would give every script in the pharmacy a diagnosis code, and every claim
  screen would then believe one had been recorded. The 65 real ones are kept
  and the placeholder is dropped.

  **It does not move stock.** These medicines left the shelf in another system,
  months ago, and the stock on hand was imported as counted. Replaying the
  movements would take the shelf down twice.

  **It does not set a repeat due date.** Nothing in the export says a script was
  repeatable, and guessing would put twenty-six thousand invented reminders on
  the call sheet. What is loaded is what happened; what is due next is a
  decision for the pharmacist.

Idempotent: keyed on the script number within the tenant, so a second run
changes nothing. Every write is scoped to CareXpress.

    python -m app.importers.carexpress_scripts "C:/path/patient detail.xlsx"
"""
from __future__ import annotations

import sys
from datetime import datetime

import openpyxl

from sqlalchemy import insert

from ..database import SessionLocal
from ..models import (Dispensing, Doctor, Patient, Pharmacy, Prescription,
                      PrescriptionItem, Product, User)
from ..tenancy import unscoped

TENANT = "CareXpress Pharmacy"
HEADER_ROW = 8

#: The incumbent's "no reason recorded". Kept out rather than loaded: a
#: diagnosis on every script that means nothing is worse than none at all,
#: because every claim screen would believe one had been recorded.
PLACEHOLDER_ICD = "Z76.9"

#: Written in batches so an interrupted run resumes rather than losing
#: everything, and so 26,000 scripts do not sit in one transaction.
BATCH = 400

#: What this importer needs, and the heading each branch's export calls it.
#:
#: A COLUMN AT THE SAME POSITION IS NOT THE SAME COLUMN. Lobengula's export
#: and Central Avenue's carry the same facts in a different order - position
#: 5 is `Stock Code` in one and `Qty` in the other, position 11 is
#: `Firstname` in one and `ID No` in the other. Read by position, Central
#: Avenue's quantities would have been looked up as stock codes and its
#: identity numbers as first names. Every one of those lookups fails
#: quietly: the run reports two hundred thousand rows read, writes almost
#: nothing, and nothing anywhere says why.
#:
#: Several spellings per field because these are reports out of somebody
#: else's system and the wording drifts between them.
WANTED: dict[str, tuple[str, ...]] = {
    "number": ("sctno", "scriptno", "script no", "script number"),
    "date": ("script date", "scriptdate", "date"),
    "code": ("stock code", "stockcode", "stockcd", "item code"),
    "quantity": ("qty", "quantity"),
    "first_name": ("firstname", "first name"),
    "last_name": ("surname", "lastname", "last name"),
    "doctor": ("doctor", "doctor name", "prescriber"),
    "dispenser": ("dispenser", "dispensed by"),
    "icd": ("icd10cd", "icd10", "icd 10", "icd"),
}

#: Where these sat in the Lobengula export, for a file that arrives with no
#: heading row at all. Used only then, and the run says so.
BY_POSITION = {"number": 0, "date": 1, "code": 5, "quantity": 7,
               "first_name": 11, "last_name": 12, "doctor": 22,
               "dispenser": 24, "icd": 31}

#: The fields a script cannot be written without. A file missing any of
#: these is refused rather than half loaded.
ESSENTIAL = ("number", "date", "code", "quantity", "first_name", "last_name")


def columns(row) -> dict[str, int]:
    """Map each wanted field to its column in THIS file, by its heading."""
    seen = {}
    for i, cell in enumerate(row or ()):
        text = _clean(cell).lower().strip()
        if text and text not in seen:
            seen[text] = i
    found: dict[str, int] = {}
    for field, names in WANTED.items():
        for name in names:
            if name in seen:
                found[field] = seen[name]
                break
    return found


def _clean(value) -> str:
    return str(value).strip() if value is not None else ""


def _when(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = _clean(value)
    if not text:
        return None
    for shape in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, shape)
        except ValueError:
            continue
    return None


def _qty(value) -> int:
    """A quantity, rounded up to something dispensable.

    The export carries fractions — 6.533333 of a 28-pack, 0.021 of a tin —
    because the incumbent divided a pack. A prescription line is a count of
    units handed to a person, so anything above nothing becomes at least one.
    """
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 1
    if n <= 0:
        return 1
    return max(1, int(round(n)))


def load(path: str, *, limit: int = 0, pharmacy_id: int | None = None,
         prefix: str = "CX") -> dict:
    """Load the dispensing history out of a Patient Item Detail export.

    `pharmacy_id` names the tenant by id where it is given; see the same
    note on `carexpress_patients.run`.

    `prefix` IS WHAT KEEPS TWO BRANCHES' HISTORIES APART, and it is the
    whole of this importer's idempotency. The numbers in these exports are
    the incumbent's own counters and they restart per branch: Central Avenue
    sent 1..26542 and Lobengula sends 1..102097, the same integers for
    different scripts for different people. Loaded under one prefix the
    second import would find every number already taken, report 102,097
    scripts "skipped, existing" and write nothing - and that reads like a
    successful re-run rather than like total failure.

    So one prefix per export. CX is Central Avenue's and is the default
    because that is what is already in the database; Lobengula is LB.
    """
    prefix = (prefix or "").strip().upper()
    if not prefix.isalpha():
        raise SystemExit("--prefix must be letters: it is what keeps one "
                         "branch's script numbers from colliding with "
                         "another's, and the numbers themselves collide "
                         "completely.")
    db = SessionLocal()
    counts = {
        "rows": 0, "scripts": 0, "items": 0, "dispensings": 0,
        "skipped_existing": 0, "no_patient": 0, "no_product": 0,
        "real_diagnoses": 0,
    }
    try:
        with unscoped():
            pharmacy = (db.query(Pharmacy).filter(Pharmacy.id == pharmacy_id).first()
                        if pharmacy_id
                        else db.query(Pharmacy).filter(Pharmacy.name == TENANT).first())
            if pharmacy is None:
                raise SystemExit(f"No pharmacy {pharmacy_id or TENANT!r}. Load "
                                 f"the catalogue and the patients first.")

            # Everything this needs to resolve a row, read once. 53,206 rows
            # against a lookup per row would be a quarter of a million queries.
            products = {
                _clean(code).upper(): pid
                for pid, code in db.query(Product.id, Product.stock_code)
                .filter(Product.pharmacy_id == pharmacy.id).all() if code
            }
            people = {
                f"{_clean(f).upper()} {_clean(l).upper()}".strip(): pid
                for pid, f, l in db.query(Patient.id, Patient.first_name,
                                          Patient.last_name)
                .filter(Patient.pharmacy_id == pharmacy.id).all()
            }
            doctors = {
                _clean(name).upper(): did
                for did, name in db.query(Doctor.id, Doctor.name)
                .filter(Doctor.pharmacy_id == pharmacy.id).all() if name
            }
            # Whoever this pharmacy's records are written against. The export
            # names 39 dispensers who are not users of this system; the
            # dispensing record keeps their name in the initials field rather
            # than inventing 39 logins that nobody can sign in to.
            actor = (db.query(User).filter(User.pharmacy_id == pharmacy.id)
                     .order_by(User.id).first())
            # AND IT IS NOT OPTIONAL, WHICH `or None` ABOVE IMPLIES IT IS.
            #
            # `dispensings.dispensed_by_id` is NOT NULL. With no user in the
            # tenant the None went down the wire and Postgres refused the
            # whole batch with an integrity error naming a column, hundreds of
            # scripts into a run that had already said it was going well. Said
            # here instead, before the workbook is even opened.
            if actor is None:
                raise SystemExit(
                    f"{pharmacy.name} has no users, and every dispensing has "
                    f"to record who dispensed it. Nothing has been written. "
                    f"Add one person to this pharmacy and run it again - the "
                    f"dispensers named in the export are kept in the "
                    f"initials field either way, so this is only the account "
                    f"the import itself acts under.")
            already = {
                n for (n,) in db.query(Prescription.rx_number)
                .filter(Prescription.pharmacy_id == pharmacy.id).all() if n
            }

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheet = book.worksheets[0]

        current: dict | None = None
        pending: list[dict] = []

        def flush() -> None:
            """Write the scripts gathered so far, three round trips a batch.

            AND NOW IT ACTUALLY IS THREE, WHICH IT WAS NOT.

            The note below this one has been right about the arithmetic and
            wrong about the remedy since it was written. `add_all` followed by
            one `flush` looks like one write per layer and is not: the unit of
            work needs each new row's id back, so it sends ONE INSERT PER ROW.
            Counted on this very file, with a statement counter on the engine:
            2,000 prescriptions through `add_all` produced 2,000 insert
            statements. For the Lobengula export - 102,040 scripts and 201,330
            lines - that is about 485,000 round trips, which at the hosted
            database's ninety-five milliseconds is twelve and a half hours. It
            finishes in fourteen minutes against a SQLite file on the same
            disk, where a round trip costs nothing, which is exactly why the
            fault survived two imports.

            So the three layers go in through Core inserts, which batch. Same
            rows, same values, same order; measured at 1,000 rows a statement.

            AND THE IDS ARE NOT ZIPPED BY POSITION, BECAUSE THAT CANNOT BE
            MADE BOTH SAFE AND FAST.

            RETURNING hands ids back in whatever order the database likes
            unless `sort_by_parameter_order=True` is passed, and zipping an
            unordered return against the rows it came from would attach one
            patient's medicines to another patient's prescription - silently,
            with every count correct, across two hundred thousand lines.
            There is no sentence on any screen that would say so.

            But that flag buys its guarantee by sending one row per statement
            whenever it cannot find a sentinel column to sort on, which is
            what it did here: the dispensings layer, which asks for nothing
            back, collapsed to a single statement while the two layers that
            ask for ids stayed at one statement per row. Seven and a half
            hours instead of twelve and a half.

            So each layer is KEYED instead. Prescriptions come back with
            their own `rx_number`, unique in this tenant and already this
            importer's idempotency key. Items come back with their
            `prescription_id`, and each script's lines are zipped against
            that script's own ids sorted ascending - never against the
            batch - which holds because both engines allocate an
            autoincrement key in the order the VALUES were written. Nothing
            depends on the order the rows come back in.
            """
            if not pending:
                return

            got = db.execute(
                insert(Prescription).returning(Prescription.id,
                                               Prescription.rx_number),
                [{
                    "rx_number": script["number"],
                    "patient_id": script["patient_id"],
                    "doctor_id": script["doctor_id"],
                    "date_prescribed": script["at"].date(),
                    "status": "active",
                    "finalised_at": script["at"],
                    "created_at": script["at"],
                    # The diagnosis is a property of the line, not the script:
                    # `Prescription` has no icd10_code and `PrescriptionItem`
                    # does, which is the right way round — one script can treat
                    # two things.
                    "notes": "Imported from CareXpress",
                    "pharmacy_id": pharmacy.id,
                } for script in pending]).all()
            by_number = {number: rx_id for rx_id, number in got}
            # Not a length check for its own sake: every script below looks
            # its id up by number, so a number that did not come back would
            # raise a KeyError deep in the loop. Said here instead, once,
            # before anything else is written.
            missed = [s_["number"] for s_ in pending
                      if s_["number"] not in by_number]
            if missed:
                raise SystemExit(
                    f"{len(pending)} scripts were sent and {len(got)} came "
                    f"back; {len(missed)} are missing, the first being "
                    f"{missed[0]}. Nothing further has been written.")

            rows, owners = [], []
            for script in pending:
                rx_id = by_number[script["number"]]
                for line in script["lines"]:
                    rows.append({
                        "prescription_id": rx_id,
                        "product_id": line["product_id"],
                        "quantity": line["quantity"],
                        # The export carries no directions. Left empty rather
                        # than filled with the product's own description.
                        "dosage_instructions": "",
                        "icd10_code": script["icd"],
                        # Nothing in the export says a script was repeatable.
                        "repeats_allowed": 0,
                        "repeats_used": 0,
                        "pharmacy_id": pharmacy.id,
                    })
                    owners.append((script, line))
            items: list = []
            if rows:
                back = db.execute(
                    insert(PrescriptionItem).returning(
                        PrescriptionItem.id,
                        PrescriptionItem.prescription_id),
                    rows).all()
                if len(back) != len(rows):
                    raise SystemExit(
                        f"{len(rows)} lines were sent and {len(back)} came "
                        f"back. Nothing further has been written.")
                # Grouped by the script each line belongs to, and ascending
                # inside each group, which is the order they were written in.
                mine: dict[int, list[int]] = {}
                for item_id, rx_id in back:
                    mine.setdefault(rx_id, []).append(item_id)
                for ids in mine.values():
                    ids.sort()
                # Walked in exactly the order `rows` was built, so each line
                # takes the id that was written for it.
                at: dict[int, int] = {}
                for row in rows:
                    rx_id = row["prescription_id"]
                    n = at.get(rx_id, 0)
                    items.append(mine[rx_id][n])
                    at[rx_id] = n + 1

            # No RETURNING on this one: nothing below it needs an id, and
            # asking for them back is a page of rows over the wire for
            # nothing.
            if items:
                db.execute(insert(Dispensing), [
                {
                    "prescription_item_id": item_id,
                    "quantity": row["quantity"],
                    "dispensed_at": script["at"],
                    "dispensed_by_id": actor.id if actor else None,
                    # The person who actually handed it over, as the incumbent
                    # recorded them. They are not users here.
                    #
                    # Eight characters, because that is what the column is.
                    # This sliced at ten and SQLite accepted it without a word
                    #, it does not enforce a VARCHAR length, so it loaded
                    # cleanly here and failed on the first batch against
                    # Postgres with "value too long for type character
                    # varying(8)". The dialect that accepts more is always the
                    # one you develop against.
                    "pharmacist_initial": line["dispenser"][:8].upper(),
                    "is_repeat": False,
                    "script_sighted": True,
                    # Handed over on the day, not waiting on a shelf.
                    #
                    # Left unset, every imported dispensing became a will-call
                    # bag: fifty-three thousand of them, so the shelf a
                    # dispenser works from listed a year and a half of history
                    # and none of today's actual bags could be found in it.
                    "collected_at": script["at"],
                    "compliance_notes": "Imported from CareXpress",
                    "pharmacy_id": pharmacy.id,
                }
                for item_id, row, (script, line)
                in zip(items, rows, owners)])
            db.commit()

            counts["scripts"] += len(by_number)
            counts["items"] += len(items)
            counts["dispensings"] += len(items)
            print(f"  {counts['scripts']:,} scripts … {counts['items']:,} lines",
                  flush=True)
            pending.clear()

        at_col: dict[str, int] = {}
        for n, row in enumerate(sheet.iter_rows(values_only=True)):
            # THE HEADING ROW DECIDES WHICH COLUMN IS WHICH, every run.
            if not at_col:
                found = columns(row)
                if all(f in found for f in ESSENTIAL):
                    at_col = found
                    missing = [f for f in WANTED if f not in found]
                    print(f"  columns read from the heading on row {n + 1}"
                          + (f"; not in this file: {', '.join(missing)}"
                             if missing else ""), flush=True)
                    continue
                if n < HEADER_ROW:
                    continue
                # Past where a heading should have been and none found, so
                # this is a file without one. Say so, rather than silently
                # falling back to positions that may not be this file's.
                at_col = dict(BY_POSITION)
                print("  no heading row found; reading the Lobengula column "
                      "positions. Check the first script that lands.",
                      flush=True)
            if not row:
                continue

            def cell(field: str) -> str:
                i = at_col.get(field, -1)
                return _clean(row[i]) if 0 <= i < len(row) else ""

            number = cell("number")
            if not number or number.lower() == "sctno":
                continue
            counts["rows"] += 1
            if limit and counts["scripts"] >= limit:
                break

            i_date = at_col.get("date", 1)
            at = (_when(row[i_date]) if 0 <= i_date < len(row) else None) \
                or datetime.utcnow()
            # BUILT THE WAY `carexpress_patients` WRITES IT, which is
            # not the same as the raw file value.
            #
            # That importer writes `first_name = first or "Unknown"`, so
            # the file's first='' last='CHIVERO' is stored as the
            # patient "Unknown Chivero". Looking the person up as
            # "CHIVERO" finds nobody - the record is sitting right
            # there - the script counts as `no_patient`, and nothing is
            # written for it. Four scripts for three people went missing
            # this way out of the Lobengula file, and the only trace was
            # a number in a dictionary at the end of the run.
            #
            # `carexpress_patients` skips a row with BOTH names blank,
            # so the case that matters is one of the two missing.
            _f = cell("first_name")
            _l = cell("last_name")
            name = (f"{(_f or 'Unknown').upper()} "
                    f"{(_l or 'Unknown').upper()}".strip()
                    if (_f or _l) else "")
            patient_id = people.get(name)
            doctor_id = doctors.get(cell("doctor").upper()) or None
            icd_raw = cell("icd")
            icd = "" if icd_raw.upper() == PLACEHOLDER_ICD else icd_raw

            key = f"{prefix}{number}"

            # The script number changing is what ends one script and begins the
            # next; the file is grouped, not keyed. Everything that decides
            # whether to start a new one, already loaded, no patient, belongs
            # HERE and only here. Testing `already` on every row instead meant
            # the second line of a script found its own number already taken by
            # its first line, and every script came out with exactly one item.
            if current is None or current["number"] != key:
                if current is not None and current["lines"]:
                    pending.append(current)
                    if len(pending) >= BATCH:
                        flush()
                current = None

                if key in already:
                    counts["skipped_existing"] += 1
                    continue
                if patient_id is None:
                    counts["no_patient"] += 1
                    continue
                if icd:
                    counts["real_diagnoses"] += 1
                current = {"number": key, "at": at, "patient_id": patient_id,
                           "doctor_id": doctor_id, "icd": icd, "lines": []}
                already.add(key)

            if current is None:
                continue

            code = cell("code").upper()
            product_id = products.get(code)
            if not product_id:
                # A stock code this catalogue does not hold. Counted rather
                # than guessed at: pinning it to an invented product would put
                # a medicine on a patient's record that they were never given.
                counts["no_product"] += 1
                continue
            current["lines"].append({
                "product_id": product_id,
                "quantity": _qty(row[at_col["quantity"]]),
                # The export carries no directions — only the product's own
                # description, which is not how to take it. Putting that in the
                # directions field would print "BETADINE ANTISEP SLTN 5L" on a
                # label where "apply twice daily" belongs, and a patient record
                # would then show directions for every historical script that
                # were never given.
                "dispenser": cell("dispenser"),
            })

        if current is not None and current["lines"]:
            pending.append(current)
        flush()
        return counts
    finally:
        db.close()


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    counts = load(sys.argv[1], limit=limit)
    print(f"  {counts['rows']:>7,} rows read")
    print(f"  {counts['scripts']:>7,} scripts written")
    print(f"  {counts['items']:>7,} lines on them")
    print(f"  {counts['dispensings']:>7,} dispensing records")
    print(f"  {counts['real_diagnoses']:>7,} carried a real diagnosis "
          f"(the rest were the incumbent's placeholder)")
    if counts["skipped_existing"]:
        print(f"  {counts['skipped_existing']:>7,} rows already loaded, left alone")
    if counts["no_patient"]:
        print(f"  {counts['no_patient']:>7,} scripts skipped — no patient of that name")
    if counts["no_product"]:
        print(f"  {counts['no_product']:>7,} lines skipped — stock code not in the catalogue")


if __name__ == "__main__":
    main()
