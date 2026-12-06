"""Remove a patient account and keep their history, then give it back.

    cd backend
    python -E patient_park.py --id 19831 --park      # account goes, history stays
    ... the counter adds the patient again ...
    python -E patient_park.py --restore --onto 20004

ASKED FOR DIRECTLY:

  "remove her patient account, thts the one we want to add over again, if it
   has prescription history keep it here you will have to add it after i add
   back the patient"

WHY IT IS TWO STEPS AND NOT ONE DELETE.

`Prescription.patient_id` and `Claim.patient_id` are NOT NULL. Measured, not
assumed. So the history CANNOT sit detached while somebody re-adds the patient
at the counter - there is no state in this schema where a prescription exists
and belongs to nobody. A plain delete therefore has only two outcomes: it
fails on the constraint, or it takes the prescriptions, the sales and the
claims with it.

Neither is what was asked for. So the history is moved to a HOLDING RECORD
first - one patient row at the same shop, named so that nobody at a counter
could mistake it for a person - and the real account is then deleted. The
holding record is the only thing a cascade can reach, and it has nothing on it
but the rows being kept.

When the patient has been added again, `--restore --onto <new id>` moves every
parked row onto the new account and deletes the holding record. The manifest
written at park time names each row by id, so the restore moves exactly what
was parked and nothing that arrived in between.

WHAT THIS DOES NOT DO.

  * It does not decide which patient. `--id` is required, and
    `patient_card_out.py` is how you find it: a name can be on file at several
    shops, and a deletion aimed by name is aimed at whoever sorted first.
  * It does not run unless `--park` or `--restore` is passed. Reading the
    plan is the default.
  * It does not touch the funder. A membership is the medical aid's record,
    not ours; deleting an account here tells First Mutual nothing and is
    exactly why re-adding a patient was never a fix for a refused
    fingerprint.
  * It writes nothing on `--dry-run`, which is how the plan below is produced.

THE HOLDING RECORD IS VISIBLE. It is a patient row at a real shop and it will
appear in a patient search until the restore removes it. It is named
"PARKED RECORD - DO NOT DISPENSE" with the original id in the surname, because
a holding record that looks like a person is worse than no holding record.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
from datetime import datetime


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from app import models as m, tenancy                           # noqa: E402
from app.database import SessionLocal                          # noqa: E402

#: Tables that are a STAFF account rather than a patient's history. A login
#: cannot be parked on a holding record: it is a person's access to this
#: system, not something that happened to a patient.
STAFF = {"users"}


def what_points_at_a_patient() -> list[tuple[type, str]]:
    """Every mapped column that is a foreign key into `patients`.

    READ OFF THE SCHEMA, NOT WRITTEN DOWN. The first version of this listed
    fourteen tables by hand, taken from the models file. There are
    TWENTY-FOUR, and the delete failed on a foreign key from one of the ten
    that were missed - after the move had already been committed in the same
    transaction. A hand-written list of what references a patient is a list
    that is wrong the next time somebody adds a table, and the way it fails
    is a half-finished move.

    It also catches the column that is NOT called `patient_id`:
    `credit_accounts.holder_patient_id`. A sweep that looked for the obvious
    name would have left a credit account pointing at a deleted person.
    """
    found: list[tuple[type, str]] = []
    for mapper in m.Base.registry.mappers:
        model = mapper.class_
        for column in mapper.columns:
            for fk in column.foreign_keys:
                if fk.column.table.name == "patients":
                    found.append((model, column.key))
    # Stable, so the plan reads the same way twice.
    return sorted(set(found), key=lambda pair: (pair[0].__tablename__,
                                                pair[1]))

PARKED = pathlib.Path(__file__).resolve().parents[1] / "parked_patient.json"


def _rows(db, model, patient_id):
    return db.query(model).filter(model.patient_id == patient_id).all()


def _find_in_any_shop(db, shops, patient_id):
    """A row fetched under the wrong pharmacy is None, which reads as absent."""
    for shop_id, _ in shops:
        tenancy.set_current_pharmacy(shop_id)
        found = db.get(m.Patient, patient_id)
        if found is not None:
            return found
    return None


def park(db, shops, patient_id: int, write: bool) -> int:
    her = _find_in_any_shop(db, shops, patient_id)
    if her is None:
        print(f"No patient #{patient_id} at any of the {len(shops)} shops.")
        return 1
    if PARKED.exists():
        print(f"{PARKED} already exists. A second park would overwrite the "
              "first and lose whatever it is holding. Restore it, or move it "
              "aside, before parking another.")
        return 1

    shop = db.get(m.Pharmacy, her.pharmacy_id)
    who = f"{her.first_name} {her.last_name}".strip()
    print(f"Patient #{her.id}, {who}, at "
          f"{getattr(shop, 'name', None) or her.pharmacy_id}.")
    print(f"Medical aid number {her.medical_aid_number or '(none)'}, "
          f"dependant code {her.dependent_code or '(none)'}.\n")

    plan: dict[str, list[int]] = {}
    staff_rows: dict[str, list[int]] = {}
    total = 0
    for model, column in what_points_at_a_patient():
        table = model.__tablename__
        try:
            ids = [r.id for r in
                   db.query(model).filter(getattr(model, column) == her.id)]
        except Exception as could_not:                         # noqa: BLE001
            print(f"  {table:<30}  COULD NOT BE READ: "
                  f"{type(could_not).__name__} - stopping, because parking "
                  f"what can be read and leaving the rest behind is worse "
                  f"than doing nothing.")
            return 1
        if not ids:
            continue
        if table in STAFF:
            staff_rows[f"{table}.{column}"] = ids
            print(f"  {table:<30}  {len(ids)} STAFF ACCOUNT(S) - not history")
            continue
        plan[f"{table}.{column}"] = ids
        total += len(ids)
        print(f"  {table:<30}  {len(ids)} -> holding record")

    if staff_rows:
        # SAID OF THIS VERY PATIENT: "she is a patient in Chinamano and also a
        # pharmacist there". A pharmacist's login is not patient history and
        # must not be parked on a holding record - but it does point at the
        # row being deleted, so the delete cannot simply proceed either.
        print(f"\n  STOP. {sum(len(v) for v in staff_rows.values())} staff "
              f"login(s) point at this patient record.")
        print("  A login is somebody's access to this system, not something "
              "that happened to a\n  patient, so it is not parked. Deleting "
              "the patient row unlinks it.")
        print("  The link is recorded and put back by --restore, but the "
              "staff account itself is\n  never moved or deleted. Pass "
              "--unlink-staff to go ahead on that basis.")
        if "--unlink-staff" not in sys.argv:
            print("\nNothing has been written.")
            return 1

    if not total and not staff_rows:
        print("  nothing is attached to this patient, so there is nothing to "
              "park. A plain delete would do.")

    if not write:
        print(f"\n{total} row(s) would move to a holding record, and patient "
              f"#{her.id} would then be deleted.")
        print("Nothing has been written. Add --park to do it.")
        return 0

    # THE HOLDING RECORD. Named so that nobody mistakes it for a person.
    tenancy.set_current_pharmacy(her.pharmacy_id)
    holding = m.Patient(
        pharmacy_id=her.pharmacy_id,
        first_name="PARKED RECORD - DO NOT DISPENSE",
        last_name=f"(was patient {her.id})",
    )
    db.add(holding)
    db.flush()

    by_table = {f"{model.__tablename__}.{column}": (model, column)
                for model, column in what_points_at_a_patient()}
    for key, ids in plan.items():
        model, column = by_table[key]
        for row in db.query(model).filter(model.id.in_(ids)).all():
            setattr(row, column, holding.id)
    # A STAFF LOGIN IS UNLINKED, NEVER MOVED. Nullable by schema, checked
    # above; the id is kept so --restore can put the link back.
    for key, ids in staff_rows.items():
        model, column = by_table[key]
        for row in db.query(model).filter(model.id.in_(ids)).all():
            setattr(row, column, None)

    # FLUSH, THEN FORGET HER, BEFORE DELETING HER.
    #
    # This is the whole reason the script was run against a copy first.
    # `db.delete(her)` does not just issue a DELETE: the ORM walks her
    # relationships and NULLIFIES the child foreign keys, which is the default
    # cascade. Her `prescriptions` collection was still loaded and still held
    # the rows that had just been moved, so the delete re-pointed every one of
    # them back to nobody - AFTER the move:
    #
    #   UPDATE prescriptions SET patient_id=NULL WHERE id = ...
    #   IntegrityError: NOT NULL constraint failed: prescriptions.patient_id
    #
    # The constraint caught it here. On a table where the column happened to
    # be nullable it would not have, and the history would have been silently
    # orphaned by the step that was supposed to preserve it.
    #
    # So the move is flushed, and then she is expired so those collections are
    # re-read from the database - where they are now empty - before the delete
    # is allowed to look at them.
    db.flush()
    db.expire(her)
    keep = {
        "parked_at": datetime.now().isoformat(timespec="seconds"),
        "holding_patient_id": holding.id,
        "original_patient_id": her.id,
        "pharmacy_id": her.pharmacy_id,
        "pharmacy_name": getattr(shop, "name", None),
        "who": who,
        "medical_aid_number": her.medical_aid_number,
        "dependent_code": her.dependent_code,
        "rows": plan,
        "staff": staff_rows,
    }
    db.delete(her)
    db.commit()
    PARKED.write_text(json.dumps(keep, indent=2), encoding="utf-8")

    print(f"\nPatient #{her.id} is deleted.")
    print(f"{total} row(s) are held on patient #{holding.id}, "
          f'"PARKED RECORD - DO NOT DISPENSE".')
    print(f"The manifest is at {PARKED}.")
    print("\nAdd the patient again at the counter, then:")
    print("    python -E patient_park.py --restore --onto <the new id>")
    return 0


def restore(db, shops, onto: int, write: bool) -> int:
    if not PARKED.exists():
        print(f"No manifest at {PARKED}, so there is nothing recorded as "
              "parked. Nothing has been read or written.")
        return 1
    keep = json.loads(PARKED.read_text(encoding="utf-8"))

    fresh = _find_in_any_shop(db, shops, onto)
    if fresh is None:
        print(f"No patient #{onto} at any of the {len(shops)} shops.")
        return 1
    if fresh.pharmacy_id != keep["pharmacy_id"]:
        print(f"Patient #{onto} is at pharmacy {fresh.pharmacy_id} and the "
              f"history was parked at {keep['pharmacy_id']}. Moving a "
              f"prescription between shops is a different operation with "
              f"different rules, so this stops here.")
        return 1

    print(f"Parked {keep['parked_at']} from patient "
          f"#{keep['original_patient_id']} ({keep['who']}).")
    print(f"Onto patient #{fresh.id}, {fresh.first_name} {fresh.last_name}, "
          f"at {keep.get('pharmacy_name') or fresh.pharmacy_id}.\n")

    tenancy.set_current_pharmacy(fresh.pharmacy_id)
    by_table = {f"{model.__tablename__}.{column}": (model, column)
                for model, column in what_points_at_a_patient()}
    total = 0
    for key, ids in {**keep["rows"], **keep.get("staff", {})}.items():
        if key not in by_table:
            print(f"  {key:<30}  no such column now; "
                  f"{len(ids)} row(s) CANNOT be restored")
            continue
        model, column = by_table[key]
        rows = db.query(model).filter(model.id.in_(ids)).all()
        # BY ID, so a row that arrived on the holding record since the park -
        # which should be impossible, and so is exactly the thing to check -
        # is not swept along with it.
        if len(rows) != len(ids):
            print(f"  {key:<30}  {len(ids)} parked, {len(rows)} found. "
                  f"The difference is not guessed at: stopping.")
            return 1
        for row in rows:
            setattr(row, column, fresh.id)
        total += len(rows)
        print(f"  {key:<30}  {len(rows)} -> patient #{fresh.id}")

    if not write:
        print(f"\n{total} row(s) would move onto patient #{fresh.id}, and the "
              f"holding record #{keep['holding_patient_id']} would be "
              f"deleted.")
        print("Nothing has been written. Add --restore to do it.")
        db.rollback()
        return 0

    # THE SAME CASCADE, THE OTHER WAY ROUND. Deleting the holding record
    # nullifies whatever its relationships still hold - which is everything
    # just handed to the new patient. It failed here exactly as it failed on
    # the park, and for the same reason, so the move is flushed and the
    # holding record expired before the delete is allowed to see it.
    db.flush()
    holding = db.get(m.Patient, keep["holding_patient_id"])
    if holding is not None:
        db.expire(holding)
        db.delete(holding)
    db.commit()
    PARKED.rename(PARKED.with_suffix(".json.done"))
    print(f"\n{total} row(s) are on patient #{fresh.id}.")
    print(f"The holding record is deleted and the manifest is kept as "
          f"{PARKED.with_suffix('.json.done')}.")
    return 0


def forget(db, shops, patient_id: int, write: bool) -> int:
    """Delete a patient who has NOTHING attached, and refuse otherwise.

    WHY THIS IS NOT `--park`. Parking exists to keep a history while the
    account goes, and it writes a manifest so the history can be put back.
    A record added an hour ago and typed wrong has no history: parking it
    builds a holding record for nothing, and - the reason this exists - it
    would OVERWRITE the manifest of an earlier park that has not been
    restored yet, losing the only note of where those rows went.

    So this is the other case, said out loud: nothing attached, nothing to
    keep, nothing to write down. It counts first and refuses if it finds
    anything at all, which is what makes it safe to run on a live book.
    """
    her = _find_in_any_shop(db, shops, patient_id)
    if her is None:
        print(f"No patient #{patient_id} at any shop.")
        return 1
    print(f"{her.first_name} {her.last_name}  #{her.id}"
          f"  membership {her.medical_aid_number or '(none)'}"
          f"  dep {her.dependent_code or '--'}")

    attached = []
    for model, column in what_points_at_a_patient():
        table = model.__tablename__
        # THE COLUMN THE PAIR NAMES, NOT AN ASSUMED `patient_id`. Two of the
        # twenty-four point at a patient under another name -
        # `credit_accounts.holder_patient_id` is the one that found this -
        # and reading them all as `patient_id` raises rather than counting,
        # which on a delete is the right way to fail but the wrong answer.
        count = (db.query(model)
                   .filter(getattr(model, column) == patient_id).count())
        if count:
            attached.append((table, column, count))
    if attached:
        print("\nThis patient is NOT empty, so nothing has been deleted:")
        for table, column, count in attached:
            print(f"    {count:>5}  {table}.{column}")
        print("\nUse --park instead, which keeps all of that and gives it "
              "back with --restore.")
        return 1

    print("\nNothing is attached to this patient: no prescriptions, no "
          "sales, no claims, no documents.")
    if not write:
        print("Nothing has been written. Add --forget to delete the record.")
        return 0
    db.delete(her)
    db.commit()
    print(f"Deleted patient #{patient_id}. Adding them again makes a new id.")
    return 0


def main(argv: list[str]) -> int:
    doing_park = "--park" in argv
    doing_restore = "--restore" in argv
    doing_forget = "--forget" in argv
    if sum([doing_park, doing_restore, doing_forget]) > 1:
        print("--park, --restore and --forget are different things; "
              "pick one.")
        return 2
    if not (doing_park or doing_restore or doing_forget):
        print(__doc__)
        return 2

    def _after(flag: str) -> int:
        try:
            return int(argv[argv.index(flag) + 1])
        except (IndexError, ValueError):
            return 0

    write = "--dry-run" not in argv
    patient_id = _after("--id")
    onto = _after("--onto")

    db = SessionLocal()
    try:
        shops = [(s.id, s.name) for s in
                 db.query(m.Pharmacy).order_by(m.Pharmacy.id).all()]
        if not shops:
            print("No pharmacies on file.")
            return 1
        if doing_forget:
            if not patient_id:
                print("--forget needs --id <patient>.")
                return 2
            return forget(db, shops, patient_id, write)
        if doing_park:
            if not patient_id:
                print("--park needs --id <patient>. Find it with "
                      "`python -E patient_card_out.py <name>`, which lists "
                      "every shop a name is on file at.")
                return 2
            return park(db, shops, patient_id, write)
        if not onto:
            print("--restore needs --onto <the newly added patient's id>.")
            return 2
        return restore(db, shops, onto, write)
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
