"""A pharmacy catalogue is full of commas, and they are inside the names.

    python -E qa/a-dumped-column-survives-a-comma.py
    python -E qa/a-dumped-column-survives-a-comma.py --plant 2

WHAT THIS IS GUARDING

Central Avenue's catalogue arrived as 16,123 raw INSERT statements rather than
a spreadsheet, so `import_central.values()` has to split one VALUES(...) into
columns itself. Everything downstream is addressed BY POSITION - pack size is
column 4, cost is 5, retail is 6, stock on hand is 12 - so a split that gets
the column count wrong does not fail. It shifts, and then a pack size is read
out of the cost column and 462 tablets become 4.

And the thing that shifts it is ordinary. "PANADO 500MG, 20S" is how a
dispensary writes a product name; "ACRIPTEGA 30'S" is how it writes a pack.
Both appear in this file. A naive `line.split(",")` reads the first as two
columns and loses the rest of the row, and a naive quote scan reads the second
as the start of a string that never ends and swallows the whole statement.

WHY NOT eval OR ast.literal_eval

The dump is a downloaded file from somebody else's system. Nothing in it is
executed, by design - it is read as text. A guard that proves the text reader
is correct is what makes that choice safe rather than merely cautious.

WHAT IT CHECKS

A fixture statement built to hold every shape that breaks a naive reader:
commas inside names, a doubled quote, an apostrophe in a pack size, an empty
string, NULLs, a negative count, a fractional count and a trailing NULL. It
asserts the column COUNT first - because that is what shifts - and then that
each value landed in the column it belongs to, by name.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "scripts"))

#: One statement carrying every shape that breaks a naive reader. The column
#: names are STOCK's own, in the order the dump writes them.
HEAD = ("INSERT INTO STOCK (" + ", ".join(
    "STOCKID DEPARTID STOCKCD DESCR PACKSIZE COST RETAIL PTYPE RETAIL1 "
    "RETAIL2 RETAIL3 RETAIL4 STOCKOH AVGCOST AVGRETAIL MANUFACTURER SUPPLIER "
    "MINLEVEL MAXLEVEL ISSEASON ISDISCONT ISNET ISACTIV".split())
        + ") VALUES (")

#: value, and what it must read back as. Order is the column order.
FIXTURE: list[tuple[str, str]] = [
    ("7", "7"),
    ("2", "2"),
    ("'PMC0227'", "PMC0227"),
    # The headline: two commas inside one product name, and a closing
    # parenthesis inside it too. The real file is full of both - "SINOCARE
    # GLUCOMETER (SAFE ACCU)", "TRANEXAMIC (PAUSE) 500MG" - and a reader that
    # ends the statement at the first ")" truncates the row there.
    ("'PANADO 500MG, 20S (BLISTER), BOXED'",
     "PANADO 500MG, 20S (BLISTER), BOXED"),
    ("100", "100"),
    ("1.0871518", "1.0871518"),
    ("4", "4"),
    ("'N'", "N"),
    ("0", "0"),
    ("NULL", "NULL"),
    ("NULL", "NULL"),
    ("NULL", "NULL"),
    # Fractional, because StockOH counts packs and 368 lines are fractional.
    ("4.62", "4.62"),
    ("-2", "-2"),
    ("86", "86"),
    # A doubled quote is how the dump writes an apostrophe.
    ("'ACRIPTEGA 30''S'", "ACRIPTEGA 30'S"),
    ("'P & G         '", "P & G"),
    ("NULL", "NULL"),
    ("NULL", "NULL"),
    ("'N'", "N"),
    # An empty string, which is not the same as NULL and must not collapse.
    ("''", ""),
    ("'N'", "N"),
    ("NULL", "NULL"),
]

LINE = HEAD + ", ".join(v for v, _ in FIXTURE) + ");\n"


def faults() -> list[str]:
    import import_central as ic

    bad: list[str] = []
    got = ic.values(LINE)

    # THE COLUMN COUNT FIRST. This is what a comma inside a name breaks, and
    # every check after it is meaningless if the count is wrong - the values
    # would be compared against the wrong column names.
    if len(got) != len(FIXTURE):
        bad.append(
            f"the statement has {len(FIXTURE)} columns and the reader found "
            f"{len(got)}. A comma inside a product name has shifted the row, "
            f"so pack size, cost, retail and stock on hand are all being "
            f"read out of the wrong column.")
        return bad

    for i, (raw, want) in enumerate(FIXTURE):
        name = ic.STOCK_COLS[i]
        if got[i] != want:
            bad.append(f"column {i} ({name}) was written {raw} and read back "
                       f"{got[i]!r}, not {want!r}")

    # And the columns the importer actually addresses by position must be the
    # ones it thinks they are. A row that parses into the right NUMBER of
    # columns can still have AT wrong.
    path = Path(os.environ["SCRATCH_DUMP"])
    #: Two catalogue rows and one MOVEMENT row. The movement must be ignored:
    #: its table name starts with the catalogue's, and its columns are not
    #: the catalogue's columns, so reading it puts a movement quantity where
    #: a pack size belongs.
    #: Deliberately as WIDE as a catalogue row. A narrow one is thrown out
    #: by read_stock's own length guard, which would hide the fault rather
    #: than fix it - a real movement table has thirty-odd columns, so width
    #: tells the two apart only by luck. Only the table name really does.
    movement = ("INSERT INTO STOCKMOVEMENT (STOCKID, DEPARTID, STOCKCD, "
                "DESCR, QTY, COST, RETAIL, MTYPE, M1, M2, M3, M4, ONHAND, "
                "AVGCOST, AVGRETAIL, WHO, REF, MIN, MAX, A, B, C, D) "
                "VALUES (7, 2, 'MOVEMENT-NOT-A-PRODUCT', "
                "'ISSUED TO CENTRAL AVENUE', 480, 1.09, 4, 'M', 0, NULL, "
                "NULL, NULL, 96, 1.09, 4, 'FC', '', NULL, NULL, 'N', 'N', "
                "'N', NULL);\n")
    path.write_text(LINE + movement + LINE, encoding="utf-8")
    rows = ic.read_stock(path)
    strays = [r for r in rows if "MOVEMENT" in r["StockCd"].upper()]
    if strays:
        bad.append(f"a STOCKMOVEMENT row was read as a catalogue row "
                   f"({strays[0]['StockCd']}). A table name matched as a "
                   f"prefix takes STOCKMOVEMENT and STOCKTAKE too, and a "
                   f"movement quantity then lands where a pack size goes: "
                   f"this one reads {strays[0]['Pack Size']:g} to a pack.")
    elif len(rows) != 2:
        bad.append(f"two catalogue rows and one STOCKMOVEMENT row in the "
                   f"file, and {len(rows)} row(s) were read out")
    elif rows:
        row = rows[0]
        want_row = {"StockCd": "PMC0227",
                    "Descr": "PANADO 500MG, 20S (BLISTER), BOXED",
                    "Pack Size": 100.0, "TP0Cost": 1.0871518,
                    "TP0Retail": 4.0, "StockOH": 4.62}
        for key, want in want_row.items():
            if row[key] != want:
                bad.append(f"read_stock put {row[key]!r} in {key}, "
                           f"not {want!r} - the column map is out")
    return bad


PLANTS = {
    1: ("split on commas, ignoring quotes",
        "backend/scripts/import_central.py",
        '        elif c == "'"'"'":\n            quoted = True',
        '        elif c == "@@NEVER@@":\n            quoted = True'),
    2: ("treat a doubled quote as the end of the string",
        "backend/scripts/import_central.py",
        '                if i + 1 < end and line[i + 1] == "'"'"'":',
        '                if False:'),
    3: ("shift the column map by one",
        "backend/scripts/import_central.py",
        'AT = {name: i for i, name in enumerate(STOCK_COLS)}',
        'AT = {name: i + 1 for i, name in enumerate(STOCK_COLS)}'),
    4: ("read cost where retail belongs",
        "backend/scripts/import_central.py",
        '"TP0Retail": _num(v[AT["RETAIL"]]),',
        '"TP0Retail": _num(v[AT["COST"]]),'),
    # Two plants were tried here and discarded for proving nothing: a
    # `if cur:` on the append (the dump separates with ", ", so a space
    # always reaches `cur` first and the variant is identical) and
    # ending the statement at any ")" (a real one is always inside
    # quotes, so the position check never fires). Looking for a plant
    # the fixture could actually expose is what turned up the prefix
    # fault below, which was real.
    5: ("match the table name as a prefix, so STOCKMOVEMENT is read as STOCK",
        "backend/scripts/import_central.py",
        'if not line.startswith("INSERT INTO STOCK ("):',
        'if not line.startswith("INSERT INTO STOCK"):'),
}


def plant(n: int) -> int:
    """Break it on purpose, in a FRESH process, and check the guard notices."""
    what, rel, old, new = PLANTS[n]
    path = ROOT / rel
    before = path.read_text(encoding="utf-8")
    if before.count(old) != 1:
        print(f"plant {n} ({what}): its anchor is not in {rel} exactly once "
              f"({before.count(old)}). The guard cannot be trusted until the "
              f"anchor is fixed.")
        return 1
    path.write_text(before.replace(old, new, 1), encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        noticed = done.returncode != 0
    finally:
        path.write_text(before, encoding="utf-8")
    print(f"plant {n} ({what}): "
          + ("caught" if noticed else "NOT CAUGHT - the guard is blind to it"))
    return 0 if noticed else 1


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s)")
        return 1
    print("ok   a product name with commas and an apostrophe in it still "
          "lands in the column it belongs to")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", type=int)
    ap.add_argument("--all-plants", action="store_true")
    args = ap.parse_args()

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.setdefault("SCRATCH_DUMP", str(Path(tmp) / "fixture.sql"))
        os.environ.setdefault("DATABASE_URL",
                              f"sqlite:///{Path(tmp) / 'x.db'}")
        if args.all_plants:
            raise SystemExit(sum(plant(n) for n in sorted(PLANTS)))
        if args.plant:
            raise SystemExit(plant(args.plant))
        raise SystemExit(report())
