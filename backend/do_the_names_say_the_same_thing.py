"""Where our name for a medicine and the branch's name disagree, and how badly.

    python -E do_the_names_say_the_same_thing.py <their-export.xlsx>
    python -E do_the_names_say_the_same_thing.py <sheet> --kind form

READ ONLY.

WHY, IN THE PHARMACISTS' OWN WORDS

Tablets with INJECTION written in front of them. A name is not decoration
on a dispensary screen: it is what the person holding the box checks
against the script. A product that says INJ and is a tablet is a wrong
answer at the exact moment somebody is relying on a right one.

The stock-totals importer already knew 416 names differed by more than
spacing and deliberately left them alone, because a rename carries the old
product's sales history onto the new name and stock codes get reused -
code 10405 is an eye shadow in one export and tea tree oil in a newer one.
Left alone is right for a code that was reused. It is wrong for a tablet
labelled an injection, and until now nothing told the two apart.

SO THEY ARE SORTED BY WHAT KIND OF WRONG THEY ARE:

  form      the two names claim different dosage forms - tablet against
            injection, cream against drops. The complaint, and the only
            kind that can mislead a person holding a box.
  strength  same form, different strength or volume - 50ML against 300ML
  other     a different medicine entirely, which is a reused stock code
            and must NEVER be renamed: it would carry one medicine's
            sales history onto another
  wording   the same thing said differently - abbreviations, brand in
            brackets, word order
"""
from __future__ import annotations

import argparse
import collections
import os
import pathlib
import re
import sys

parser = argparse.ArgumentParser()
parser.add_argument("sheet")
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--kind", default="", help="form | strength | other | wording")
parser.add_argument("--show", type=int, default=30)
args = parser.parse_args()


def _target() -> str:
    for line in pathlib.Path(__file__).with_name(".env").read_text(
            encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

import openpyxl                                               # noqa: E402
from app.database import SessionLocal                          # noqa: E402
from app import models as m                                    # noqa: E402
from app.tenancy import unscoped                               # noqa: E402

# A FORM IS WHAT YOU DO WITH IT, and the words a Zimbabwean pharmacy writes
# for each. Grouped, so TABS and TABLETS are one answer and INJ, VIAL and
# AMPS are another - the question is never "is the spelling the same", it is
# "would these two be handled the same way".
FORMS = {
    "tablet":     ("TABLET", "TABLETS", "TABS", "TAB", "TBS", "CAPLET"),
    "capsule":    ("CAPSULE", "CAPSULES", "CAPS", "CAP"),
    "injection":  ("INJECTION", "INJ", "VIAL", "VIALS", "AMP", "AMPS",
                   "AMPOULE", "AMPOULES", "IV", "IM"),
    "liquid":     ("SYRUP", "SYR", "SUSPENSION", "SUSP", "ELIXIR", "SOLUTION",
                   "LINCTUS", "MIXTURE"),
    "drops":      ("DROPS", "DROP", "EYEDROPS"),
    "topical":    ("CREAM", "OINTMENT", "OINT", "GEL", "LOTION", "BALM"),
    "inhaler":    ("INHALER", "PUFF", "PUFFS", "NEBULES", "EVOHALER", "MDI"),
    "suppository": ("SUPPOSITORY", "SUPPOSITORIES", "SUPP", "PESSARY",
                    "PESSARIES"),
    "patch":      ("PATCH", "PATCHES"),
}
WORD_TO_FORM = {w: f for f, ws in FORMS.items() for w in ws}


def words(name: str) -> list[str]:
    return re.findall(r"[A-Z]+", (name or "").upper())


def forms_in(name: str) -> set[str]:
    return {WORD_TO_FORM[w] for w in words(name) if w in WORD_TO_FORM}


def amounts(name: str) -> set[str]:
    """Every strength and volume written in it, normalised."""
    out = set()
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(MG|MCG|G|ML|L|IU|%)",
                                (name or "").upper()):
        out.add(f"{float(num):g}{unit}")
    return out


def letters(name: str) -> set[str]:
    return {w for w in words(name) if len(w) > 3}


book = openpyxl.load_workbook(args.sheet, read_only=True, data_only=True)
page = book[book.sheetnames[0]]
head, theirs = None, {}
for row in page.iter_rows(values_only=True):
    if head is None:
        if row and str(row[0] or "").strip().upper() == "STOCKCD":
            head = [str(c or "").strip().upper() for c in row]
        continue
    at = dict(zip(head, row))
    code = str(at.get("STOCKCD") or "").strip()
    name = str(at.get("DESCR") or "").strip()
    if code and name:
        theirs.setdefault(code, []).append(
            {"name": name, "dept": str(at.get("DEPDESCR") or "").strip(),
             "on_hand": at.get("STOCKOH") or 0})

db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
ours = {}
for p in products:
    code = (p.stock_code or "").strip()
    if code:
        ours.setdefault(code, []).append(p)

found = collections.defaultdict(list)
for code, rows in theirs.items():
    for p in ours.get(code, []):
        mine, theirsname = p.name or "", None
        # Against the row that is most plainly the same thing: most shared
        # long words. A reused code means the other row is a DIFFERENT
        # product and comparing against it invents a fault.
        best, score = None, -1
        for r in rows:
            n = len(letters(mine) & letters(r["name"]))
            if n > score:
                best, score = r, n
        theirsname = best["name"]
        if re.sub(r"[^A-Z0-9]", "", mine.upper()) == \
           re.sub(r"[^A-Z0-9]", "", theirsname.upper()):
            continue

        f_mine, f_theirs = forms_in(mine), forms_in(theirsname)
        a_mine, a_theirs = amounts(mine), amounts(theirsname)
        shared = letters(mine) & letters(theirsname)
        row = (code, mine, theirsname, best["dept"], best["on_hand"], p.id)

        if f_mine and f_theirs and not (f_mine & f_theirs):
            found["form"].append(row + (f"{'/'.join(sorted(f_mine))} vs "
                                        f"{'/'.join(sorted(f_theirs))}",))
        elif not shared:
            found["other"].append(row + ("no word in common",))
        elif a_mine and a_theirs and not (a_mine & a_theirs):
            found["strength"].append(row + (f"{'/'.join(sorted(a_mine))} vs "
                                            f"{'/'.join(sorted(a_theirs))}",))
        else:
            found["wording"].append(row + ("",))

print(f"\n{sum(len(v) for v in found.values()):,} name(s) disagree, of "
      f"{len(products):,} products\n")
ORDER = ("form", "other", "strength", "wording")
WHAT = {"form": "DIFFERENT DOSAGE FORM - the complaint, and the dangerous one",
        "other": "no word in common - a REUSED stock code; never rename these",
        "strength": "same form, different strength or volume",
        "wording": "the same thing said differently"}
for kind in ORDER:
    print(f"  {kind:<10} {len(found[kind]):>5,}   {WHAT[kind]}")

for kind in ([args.kind] if args.kind else ORDER):
    rows = sorted(found[kind], key=lambda r: -(float(r[4] or 0)))
    if not rows:
        continue
    print(f"\n--- {kind}: {len(rows):,} ---")
    for code, mine, theirsname, dept, held, pid, why in rows[:args.show]:
        print(f"  {code:<12} {dept[:10]:<11} hold {float(held or 0):>7,.0f}  {why}")
        print(f"       ours   {mine[:66]}")
        print(f"       theirs {theirsname[:66]}")
db.close()
