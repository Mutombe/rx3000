"""The same facts, in a different order, read by their headings.

WHY THIS EXISTS

`carexpress_scripts` read every column by POSITION, which was right for as
long as there was one branch. Central Avenue's Patient Item Detail export
carries exactly the same facts as Lobengula's and not in the same order:

    field          Lobengula    Central Avenue
    Stock Code             5                29
    Qty                    7                 5
    Firstname             11                 9
    Surname               12                10
    Doctor                22                20
    Dispenser             24                22
    ICD10CD               31                30

Run as it stood against Central Avenue, the importer would have looked up a
QUANTITY as a stock code and an IDENTITY NUMBER as a person's first name.
That is the dangerous part: every one of those lookups fails QUIETLY. No
product found, no patient found, nothing raised. The run reads 63,600 rows,
writes almost nothing, and reports a column of zeroes that looks exactly
like a branch whose catalogue has not been loaded yet - which is a thing
that genuinely happens, so nobody would have questioned it.

The file states its own headings. They are what should have been read all
along.

WHAT THIS GUARD CHECKS

Both real layouts, as header rows, through `carexpress_scripts.columns()`.
It calls the function rather than restating the mapping -
`a-guard-on-a-proxy-is-not-a-guard`.

And it checks the thing that actually matters, which is not that the mapping
is right but that READING BY POSITION WOULD HAVE BEEN WRONG. A guard that
only asserts the right answer passes just as happily against a file whose
layout happens to match the old positions, and says nothing about the case
it exists for.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

#: Lobengula's and Chinamano's export, as its heading row reads. Trimmed to
#: the columns this importer wants, with the rest named as the file names
#: them so the positions are the real ones.
LOBENGULA = [
    "Sctno", "Script Date", "Levy Processed", "Item Claim", "Supplier",
    "Stock Code", "Item Description", "Qty", "Retail", "Cost", "Packsize",
    "Firstname", "Surname", "ID No", "Addr Line1", "Addr Line2",
    "Addr Line3", "Addr Line4", "Postal CD", "Medical Aid CD", "Medical Aid",
    "Member No", "Doctor", "Cell No", "Dispenser", "Email", "Home Nr",
    "Work Nr", "ND", "NC", "Last Visit", "ICD10CD",
]

#: Central Avenue's, which is the one that found this.
CENTRAL = [
    "Sctno", "Script Date", "ND", "NC", "Item Description", "Qty", "Retail",
    "Cost", "Packsize", "Firstname", "Surname", "ID No", "Addr Line1",
    "Addr Line2", "Addr Line3", "Addr Line4", "Postal CD", "Medical Aid CD",
    "Medical Aid", "Member No", "Doctor", "Supplier", "Dispenser",
    "Levy Processed", "Item Claim", "Cell No", "Email", "Home Nr", "Work Nr",
    "Stock Code", "ICD10CD",
]

#: What each layout must come out as. Measured off the two real exports.
WANT = {
    "Lobengula": (LOBENGULA, {
        "number": 0, "date": 1, "code": 5, "quantity": 7,
        "first_name": 11, "last_name": 12, "doctor": 22, "dispenser": 24,
        "icd": 31,
    }),
    "Central Avenue": (CENTRAL, {
        "number": 0, "date": 1, "code": 29, "quantity": 5,
        "first_name": 9, "last_name": 10, "doctor": 20, "dispenser": 22,
        "icd": 30,
    }),
}

#: Spelled differently by different exports of the same report. Each must
#: still land on the same field, because this is somebody else's system and
#: the wording drifts between versions of it.
SPELLINGS = [
    (["Script No", "Date", "Item Code", "Quantity", "First Name",
      "Last Name"],
     {"number": 0, "date": 1, "code": 2, "quantity": 3, "first_name": 4,
      "last_name": 5}),
]


def faults() -> list[str]:
    from app.importers import carexpress_scripts as mod

    bad: list[str] = []

    for label, (heads, want) in WANT.items():
        got = mod.columns(heads)
        for field, where in want.items():
            if got.get(field) != where:
                bad.append(f"{label}: {field} is column {where} in this file "
                           f"and was read as {got.get(field)!r}")
        for field in mod.ESSENTIAL:
            if field not in got:
                bad.append(f"{label}: {field} was not found at all, and a "
                           f"script cannot be written without it")

    # THE TWO LAYOUTS MUST GENUINELY DIFFER, or this guard proves nothing.
    lob, cen = WANT["Lobengula"][1], WANT["Central Avenue"][1]
    moved = [f for f in lob if lob[f] != cen.get(f)]
    if not moved:
        bad.append("the two layouts in this guard are identical, so it "
                   "cannot tell reading-by-heading from reading-by-position")

    # AND READING BY POSITION MUST BE WRONG FOR AT LEAST ONE OF THEM.
    #
    # The point is not that the mapping is right; it is that the old way was
    # wrong. Without this, the guard passes against a file that happens to
    # match the old positions and says nothing about the case it exists for.
    by_position = dict(mod.BY_POSITION)
    cen_wrong = [f for f, where in cen.items()
                 if by_position.get(f) is not None
                 and by_position[f] != where]
    if not cen_wrong:
        bad.append("reading Central Avenue by the Lobengula positions comes "
                   "out right, which means this guard is not testing what "
                   "it says it tests")
    else:
        # ...and the mis-read must land on a REAL column, which is why it was
        # silent. A position past the end of the row would at least be empty.
        for field in ("code", "first_name"):
            at = by_position.get(field)
            if at is None or at >= len(CENTRAL):
                continue
            landed = CENTRAL[at]
            if landed.strip().lower() in [n.lower()
                                          for n in mod.WANTED[field]]:
                bad.append(f"reading {field} at position {at} in Central "
                           f"Avenue lands on {landed!r}, which IS that "
                           f"field - the layouts chosen here do not "
                           f"reproduce the fault")

    for heads, want in SPELLINGS:
        got = mod.columns(heads)
        for field, where in want.items():
            if got.get(field) != where:
                bad.append(f"spelled {heads[where]!r}, {field} was read as "
                           f"{got.get(field)!r} and not {where}")

    # A HEADING IS MATCHED WHOLE, NOT BY ITS OPENING WORDS.
    #
    # These reports carry several columns that START with the word another
    # column is called. "Date Of Birth" begins with "date"; "Qty Supplied"
    # begins with "qty". Match on a prefix and whichever happens to sit
    # leftmost wins, so a patient's date of birth becomes the script date -
    # and every script in the file is then filed on the wrong day, which
    # nothing downstream can detect because a date is a date.
    prefixed = mod.columns([
        "Sctno", "Date Of Birth", "Qty Supplied", "Stock Code Description",
        "Date", "Qty", "Stock Code", "Firstname", "Surname",
    ])
    for field, where, decoy in (("date", 4, "Date Of Birth"),
                                ("quantity", 5, "Qty Supplied"),
                                ("code", 6, "Stock Code Description")):
        if prefixed.get(field) != where:
            bad.append(f"with {decoy!r} to its left, {field} was read as "
                       f"column {prefixed.get(field)!r} and not {where}")

    # A HEADING THAT APPEARS TWICE IS TAKEN AT ITS FIRST COLUMN.
    #
    # First wins on purpose. These exports repeat a heading where the same
    # word means something else further right - a second `Qty` for what was
    # ordered rather than what was dispensed - and the leftmost is the one
    # the report is about. Taking the later one reads a quantity that is
    # real, plausible and not the one that was given to the patient.
    twice = mod.columns([
        "Sctno", "Script Date", "Stock Code", "Qty", "Retail", "Qty",
        "Firstname", "Surname",
    ])
    if twice.get("quantity") != 3:
        bad.append(f"with Qty in columns 3 and 5, quantity was read as "
                   f"{twice.get('quantity')!r}; the leftmost is what the "
                   f"report is about")

    # A HEADING ROW THAT IS NOT ONE MUST NOT LOOK LIKE ONE. The loop accepts
    # a row as the headings only once every essential field is on it, so a
    # data row that happens to carry one or two must not satisfy it.
    pretend = mod.columns(["CA00001", "2026-01-04", "", "", "PARACETAMOL",
                           "30", "1.20", "0.80"])
    if all(f in pretend for f in mod.ESSENTIAL):
        bad.append("a row of data was accepted as the heading row, so the "
                   "first script in the file becomes the column names")

    return bad


PLANTS = {
    "read by position regardless": (
        "backend/app/importers/carexpress_scripts.py",
        "    found: dict[str, int] = {}",
        "    return dict(BY_POSITION)\n    found: dict[str, int] = {}",
    ),
    "a heading matched on a prefix": (
        "backend/app/importers/carexpress_scripts.py",
        "            if name in seen:\n                found[field] = seen[name]",
        "            hit = next((k for k in seen if k.startswith(name)), None)\n"
        "            if hit:\n                found[field] = seen[hit]",
    ),
    "the first spelling wins over the right one": (
        "backend/app/importers/carexpress_scripts.py",
        '    "code": ("stock code", "stockcode", "stockcd", "item code"),',
        '    "code": ("item description", "stock code"),',
    ),
    "nothing is essential": (
        "backend/app/importers/carexpress_scripts.py",
        'ESSENTIAL = ("number", "date", "code", "quantity", "first_name", "last_name")',
        'ESSENTIAL = ()',
    ),
    "a repeated heading takes the later column": (
        "backend/app/importers/carexpress_scripts.py",
        "        if text and text not in seen:\n            seen[text] = i",
        "        if text:\n            seen[text] = i",
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a column is read by where it sat and not by what it says")
        for line in bad:
            print(f"  - {line}")
        return 1
    moved = sum(1 for f in WANT["Lobengula"][1]
                if WANT["Lobengula"][1][f] != WANT["Central Avenue"][1].get(f))
    print(f"ok   both exports map by their headings, {moved} of "
          f"{len(WANT['Lobengula'][1])} columns sit somewhere different in "
          f"each, and reading Central Avenue by the Lobengula positions "
          f"would have taken a quantity for a stock code and an identity "
          f"number for a first name")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8")
        # This repository is CRLF and the anchors are written with \n.
        if "\r\n" in text:
            old = old.replace("\n", "\r\n")
            new = new.replace("\n", "\r\n")
        if text.count(old) != 1:
            print(f"  STALE  {name}: anchor appears {text.count(old)} times")
            missed.append(name)
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            # A fresh process, and no bytecode: this one has already imported
            # the module, and a .pyc from planted source outlives the
            # restore and fails the next honest run.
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
