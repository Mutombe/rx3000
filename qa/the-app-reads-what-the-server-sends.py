# -*- coding: utf-8 -*-
"""Every field the phone app reads is a field the server actually sends.

THE FAILURE THIS CATCHES, WHICH SHIPPED

The app's record screen read `script.what`, `script.date_prescribed`,
`fill.when` and `patient.chronic_conditions`. Not one of those exists. The
server sends `rx_number`, `date`, `on` and `conditions`.

Nothing objected. The client typed the record loosely, with a handful of
fields and an index signature, so TypeScript had no opinion about any name at
all; the screens fell back to "A script" and an empty date, and would have
done forever. There is no error, no warning and no crash: just a record screen
that is confidently blank for every patient.

This is the ordinary fate of a hand written client. The server is Python and
the app is TypeScript and nothing holds the two together except somebody
remembering, which works until the portal gains a field or renames one.

WHAT THIS CHECKS

The field names are read out of the app's OWN type declarations in
packages/api/src/index.ts, and every one of them must appear in a real
response built from real data. So the types cannot quietly describe a server
that does not exist, and the next rename fails here rather than on a handset.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

CLIENT = ROOT / "mobile" / "packages" / "api" / "src" / "index.ts"

#: The app type, and where its fields live in the response.
#:
#: `None` means the type describes the record itself rather than a list on it.
WHERE = {
    "PharmacyRecord": None,
    "Script": "scripts",
    "Fill": "history",
    "Due": "due",
    "Waiting": "waiting",
    "Delivery": "deliveries",
}

FIELD = re.compile(r"^\s{2}(\w+)\??:", re.M)


def declared(name: str) -> set[str]:
    """The field names the app's own type says it will read."""
    text = CLIENT.read_text(encoding="utf-8")
    match = re.search(rf"export type {name} = \{{(.*?)^\}};", text,
                      re.S | re.M)
    if not match:
        return set()
    return set(FIELD.findall(match.group(1)))


def a_record():
    """A real patient's record, through the path the app actually calls."""
    from app import tenancy
    from app.database import SessionLocal
    from app.models import Patient
    from app.services import patient_portal

    db = SessionLocal()
    with tenancy.unscoped():
        # The one with the most on it, so the lists are not empty.
        best, rows = None, db.query(Patient).filter(
            Patient.phone.isnot(None), Patient.phone != "").limit(400).all()
        for patient in rows:
            tenancy.set_current_pharmacy(patient.pharmacy_id)
            got = patient_portal.record(db, patient)
            score = sum(len(got.get(k) or [])
                        for k in ("scripts", "history", "due", "waiting"))
            if best is None or score > best[0]:
                best = (score, got)
            if score > 6:
                break
    return best[1] if best else {}


#: Where the server builds each list, for when the data has no live example.
SOURCE = ROOT / "backend" / "app" / "services" / "patient_portal.py"


def keys_in_source(key: str) -> set[str]:
    """The keys of the dict literal the server builds for one list."""
    text = SOURCE.read_text(encoding="utf-8")
    at = text.find(f'"{key}": [{{')
    if at < 0:
        return set()
    chunk = text[at:at + 700]
    return set(re.findall(r'"(\w+)":', chunk)) - {key}


def faults() -> list[str]:
    bad: list[str] = []
    if not CLIENT.is_file():
        return [f"{CLIENT} is missing"]
    record = a_record()
    if not record:
        return ["no patient record could be built, so nothing was checked"]

    for name, key in WHERE.items():
        wants = declared(name)
        if not wants:
            bad.append(f"the app declares no type {name}")
            continue
        if key is None:
            have = set(record)
            where = "the record"
        else:
            rows = record.get(key) or []
            if rows:
                have = set(rows[0])
                where = f"a row of {key}"
            else:
                # No live row of this kind anywhere in the data: no patient
                # has an open delivery today, and that is not a fault. Read
                # the keys off the source instead, which still catches a
                # rename and is honest about being the weaker check.
                have = keys_in_source(key)
                where = f"the {key} the server builds"
                if not have:
                    bad.append(f"no {key} on any patient and none could be "
                               f"read from patient_portal.py either, so "
                               f"{name} was checked against nothing")
                    continue
        missing = sorted(wants - have)
        if missing:
            bad.append(
                f"{name} declares {', '.join(repr(m) for m in missing)}, "
                f"which {where} does not carry. The app will read undefined "
                f"and render nothing, silently.")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        total = sum(len(declared(n)) for n in WHERE)
        print(f"ok  all {total} field(s) the phone app declares are sent by "
              f"the server, across the record and its five lists")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) the app reads and the server does not "
          f"send\n")
    for line in bad:
        print("  " + line)
    print("\n  This produces no error. The screen renders a placeholder for")
    print("  every line and keeps doing it.")
    return 1


def plant() -> int:
    """Rename a field in the app's types, the way the server renaming one
    would look from this side."""
    original = CLIENT.read_text(encoding="utf-8")
    CLIENT.write_text(
        original.replace("  conditions: string;",
                         "  chronic_conditions: string;", 1),
        encoding="utf-8")
    try:
        bad = faults()
    finally:
        CLIENT.write_text(original, encoding="utf-8")
    if not bad:
        print("FAIL  the app was made to read a field the server does not "
              "send and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
