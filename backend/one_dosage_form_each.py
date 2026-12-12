"""A product has ONE dosage form. Put the form in the form field.

    python -E one_dosage_form_each.py                 # dry run
    python -E one_dosage_form_each.py --write

READ ONLY until --write. Writes a reversal file.

WHAT IS WRONG NOW

`products.dosage_form` holds a mixture of two different questions. Across
CareXpress: ORAL 839, TOPICAL 143, INTRAMUSCULAR 5, VAGINAL 2, RECTAL 1 -
every one of those is a ROUTE, where the medicine goes. Only 37 rows hold
an actual FORM: TABLET, CREAM, OINTMENT, INHALER, EYE DROPS.

`services/preparations.py` already says why that cannot work, in its own
first paragraph: a preparation is a FORM and a ROUTE chosen separately,
because "eye drops", "nasal drops" and "oral drops" are one form going
three places. The model was right and the column never followed it.

It reached the counter. The dispensing label printed the quantity followed
by this field, so a tube of cream said "1 TOPICAL" and an ampoule "1 INJ" -
1,204 products carrying a route or a category where a counting noun
belongs. The label stopped doing that in 1.8.189; this fixes the field it
was reading.

NO ROUTE IS LOST BY THIS. preparations.Form carries the routes each form
can take and which is usual, so a tablet implies oral. The form is the more
informative fact, and it is the one the column is named for.

HOW THE FORM IS READ

From the product name, which is the pharmacy's own and which this system
has already been reconciled to - 15,935 names agreeing with their export.

  BRACKETS ARE IGNORED. In this catalogue a bracketed token is a brand or a
  pack qualifier: (PP), (S-75), (VAR), (APO), (VARICHEM), (CAPS). Reading
  forms inside them turns CAPS Holdings into capsules, which is how
  "ASPIRIN 300MG TABS (CAPS) 1000S" looked like a product claiming to be a
  tablet and a capsule at once. It is not. It is CAPS's aspirin tablets.

  ONE FORM OR NOTHING. Where the name outside its brackets names exactly
  one form, that is the form. Where it names two, or none, the field is
  LEFT ALONE and listed - a product cannot have two and a script may not
  invent the answer to which.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import re
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", default="")
parser.add_argument("--move-routes", action="store_true",
                    help="move a ROUTE out of dosage_form into route")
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

from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

#: The words a Zimbabwean pharmacy writes, and the one form each means.
#: Grouped so TABS and TABLETS are one answer: the question is never how it
#: is spelled, it is what the thing is.
SAYS = {
    "tablet": ("TABLET", "TABLETS", "TABS", "TAB", "CAPLET", "CAPLETS"),
    "capsule": ("CAPSULE", "CAPSULES", "CAPS", "CAP"),
    "injection": ("INJECTION", "INJ", "VIAL", "VIALS", "AMP", "AMPS",
                  "AMPOULE", "AMPOULES"),
    "syrup": ("SYRUP", "SYR", "LINCTUS"),
    "suspension": ("SUSPENSION", "SUSP"),
    "solution": ("SOLUTION", "SOLN"),
    "drops": ("DROPS", "DROP"),
    "cream": ("CREAM",),
    "ointment": ("OINTMENT", "OINT"),
    "gel": ("GEL",),
    "lotion": ("LOTION",),
    "inhaler": ("INHALER", "EVOHALER", "NEBULES", "MDI"),
    "suppository": ("SUPPOSITORY", "SUPPOSITORIES", "SUPP"),
    "pessary": ("PESSARY", "PESSARIES"),
    "patch": ("PATCH", "PATCHES"),
    "powder": ("POWDER", "SACHET", "SACHETS"),
}
WORD = {w: f for f, ws in SAYS.items() for w in ws}
#: Routes, which is what the column is wrongly full of.
ROUTES = {"ORAL", "TOPICAL", "INTRAMUSCULAR", "INTRAVENOUS", "VAGINAL",
          "RECTAL", "NASAL", "SUBCUTANEOUS", "OPHTHALMIC", "OTIC"}
BRACKETED = re.compile(r"\([^)]*\)")


def form_from(name: str) -> tuple[str, set[str]]:
    plain = BRACKETED.sub(" ", (name or "").upper())
    seen = {WORD[w] for w in re.findall(r"[A-Z]+", plain) if w in WORD}
    return (next(iter(seen)) if len(seen) == 1 else ""), seen


if args.move_routes:
    # THE REST OF THE SAME FIX. A route in the form field is not a form the
    # name failed to mention - it is an answer to a different question, and
    # it stays an answer: it moves to `route` rather than being thrown away.
    # dosage_form is then left EMPTY, which is the honest state for a
    # product whose own name never says what it is. Empty asks; "ORAL"
    # asserts, and asserts the wrong kind of thing.
    db = SessionLocal()
    with unscoped():
        rows = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
        moving = [p for p in rows
                  if (p.dosage_form or "").strip().upper() in ROUTES]
        counts = collections.Counter(
            (p.dosage_form or "").strip().upper() for p in moving)
        print(f"\n{'would move' if not args.write else 'moving':<11} "
              f"{len(moving):,} route(s) out of the form field")
        for k, v in counts.most_common():
            print(f"    {k:<18} {v:>6,}")
        if not args.write:
            print("\nDRY RUN. Nothing written. Add --write to do it.")
            db.close()
            raise SystemExit(0)
        stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        done = {"when": stamp, "changed": []}
        for p in moving:
            had = (p.dosage_form or "").strip()
            done["changed"].append({"id": p.id, "was": had, "now": ""})
            p.route = had.lower()
            p.dosage_form = ""
        db.commit()
    out = pathlib.Path(__file__).with_name(f"routes-moved-{stamp}.json")
    out.write_text(json.dumps(done), encoding="utf-8")
    print(f"\nmoved {len(done['changed']):,}; undo with")
    print(f"  python -E one_dosage_form_each.py --undo \"{out}\"")
    db.close()
    raise SystemExit(0)

if args.undo:
    done = json.loads(pathlib.Path(args.undo).read_text(encoding="utf-8"))
    db = SessionLocal()
    with unscoped():
        back = 0
        for row in done["changed"]:
            p = db.get(m.Product, row["id"])
            if p is not None and (p.dosage_form or "") == row["now"]:
                p.dosage_form = row["was"]
                back += 1
        db.commit()
    print(f"put back {back:,} dosage form(s)")
    db.close()
    raise SystemExit(0)

db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())

change, two, none_said = [], [], 0
was_route = collections.Counter()
for p in products:
    form, seen = form_from(p.name)
    had = (p.dosage_form or "").strip()
    if len(seen) > 1:
        two.append((p, sorted(seen)))
        continue
    if not form:
        none_said += 1
        continue
    if had.upper() == form.upper():
        continue
    if had.upper() in ROUTES:
        was_route[had.upper()] += 1
    change.append((p, had, form))

print(f"\n{len(products):,} products at pharmacy {args.pharmacy}")
print(f"  {'would set' if not args.write else 'setting':<10} "
      f"{len(change):>6,} dosage form(s) from the product's own name")
print(f"  {'':10} {sum(was_route.values()):>6,} of those are replacing a "
      f"ROUTE with the form")
for k, v in was_route.most_common():
    print(f"  {'':12} {k:<16} {v:>6,}")
print(f"  leaving    {none_said:>6,} whose name does not say a form")
print(f"  leaving    {len(two):>6,} whose name says TWO - a product has one, "
      f"so these need a person")
for p, seen in two:
    print(f"      {p.stock_code:<12} {' + '.join(seen):<22} {p.name[:50]}")

by_form = collections.Counter(f for _, _, f in change)
print("\n  the forms being set:")
for k, v in by_form.most_common():
    print(f"      {k:<14} {v:>6,}")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
done = {"when": stamp, "changed": []}
with unscoped():
    for p, had, form in change:
        done["changed"].append({"id": p.id, "was": had, "now": form})
        p.dosage_form = form
    db.commit()
out = pathlib.Path(__file__).with_name(f"dosage-forms-{stamp}.json")
out.write_text(json.dumps(done), encoding="utf-8")
print(f"\nset {len(done['changed']):,}; undo with")
print(f"  python -E one_dosage_form_each.py --undo \"{out}\"")
db.close()
