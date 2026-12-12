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
parser.add_argument("--one-case", action="store_true",
                    help="write every form and route in lower case")
parser.add_argument("--set", action="append", default=[],
                    metavar="CODE=FORM[:ROUTE]",
                    help="one product, decided by a person and recorded with "
                         "the reason; repeatable")
parser.add_argument("--because", default="",
                    help="the evidence for a --set, kept with it")
parser.add_argument("--finish-routes", action="store_true",
                    help="split a compound form, normalise a plural, and "
                         "read a route stated as a phrase in the name")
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
    # CRM IS HOW THIS CATALOGUE WRITES IT, and leaving it out had a cost:
    # BETAMETHASONE CRM 20S is filed under EYE DROPS, and because the name
    # read as naming no form at all, the stored value went unchallenged and
    # a steroid cream was about to be called drops and sent to an eye.
    "cream": ("CREAM", "CRM"),
    "ointment": ("OINTMENT", "OINT", "OINTM"),
    "gel": ("GEL",),
    "lotion": ("LOTION", "LOT"),
    "spray": ("SPRAY",),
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
    """The form the name states, reading its brackets only when they describe.

    A BRACKET IS USUALLY A BRAND HERE and ignoring it is what stops CAPS
    Holdings being read as capsules. But it is not ALWAYS a brand, and the
    difference is countable: a brand bracket is one word - (CAPS), (VAR),
    (APO), (PP), (S-75) - while a bracket of several words is a
    description of the thing itself.

    BREATHIN (SODIUM CHLORIDE NASAL DROPS) is the whole reason this exists.
    Outside its brackets the name says nothing about what it is, so the
    form was left as whatever was already stored - INJECTION - and the
    dispensary search offered a nasal drop labelled an injection. Four
    words inside the brackets had said DROPS all along.

    The plain text still wins where it names a form: the brackets are
    consulted only when it does not.
    """
    up = (name or "").upper()
    plain = BRACKETED.sub(" ", up)
    seen = {WORD[w] for w in re.findall(r"[A-Z]+", plain) if w in WORD}
    if len(seen) == 1:
        return next(iter(seen)), seen
    if not seen:
        described = set()
        for inside in re.findall(r"\(([^)]*)\)", up):
            words = re.findall(r"[A-Z]+", inside)
            if len(words) > 1:
                described |= {WORD[w] for w in words if w in WORD}
        if len(described) == 1:
            return next(iter(described)), described
        return "", described
    return "", seen


#: A ROUTE IS A PHRASE, NEVER A WORD ON ITS OWN.
#:
#: Counting the word alone said 366 products were ophthalmic. They were
#: eyeshadow, eyebrow pencils and eye-makeup remover: "EYE" is in all of
#: them and none is a medicine for an eye. "EAR " is inside CLEAR and WEAR.
#: The real figure is 92, and the difference between the two numbers is a
#: route written onto 274 cosmetics.
#:
#: So a route word only counts where a DOSAGE FORM follows it - EYE DROPS,
#: NASAL SPRAY, EAR OINTMENT - or where the word can mean nothing else.
#: An abbreviation is not enough either: matching S/L for sublingual
#: claimed a box of latex gloves labelled SL/PWD.
A_FORM = r"(?:DROPS?|OINTMENT|OINT|SPRAY|GEL|SOLUTION|CREAM|SUSPENSION|WASH)"
SAYS_ROUTE = [
    ("ophthalmic", re.compile(rf"\bEYE\s+{A_FORM}|\bOPHTHALMIC\b")),
    ("otic", re.compile(rf"\bEAR\s+{A_FORM}|\bOTIC\b|\bAURAL\b")),
    ("nasal", re.compile(rf"\bNASAL\s+{A_FORM}|\bNOSE\s+{A_FORM}")),
    ("rectal", re.compile(r"\bRECTAL\b")),
    ("vaginal", re.compile(r"\bVAGINAL\b|\bPESSAR")),
]
#: A value holding a form AND a route at once. The exact thing
#: `preparations` names in its opening: eye drops are DROPS going to an EYE.
COMPOUND = {"EYE DROPS": ("drops", "ophthalmic"),
            "EAR DROPS": ("drops", "otic"),
            "NASAL DROPS": ("drops", "nasal"),
            "NASAL SPRAY": ("spray", "nasal")}
#: One spelling per form.
ONE_SPELLING = {"TABLETS": "tablet", "CAPSULES": "capsule", "DROP": "drops"}

if args.one_case:
    # ONE SPELLING, AND CASE IS A SPELLING. 159 products carried
    # INJECTION where the rest carried "injection", so the register's
    # form filter offered INJECTION beside tablet and capsule as though
    # they were different kinds of answer - and a chip list sorted by
    # name put one of them nowhere near the others.
    #
    # Scoped to one pharmacy and run through this script rather than as a
    # bare UPDATE: the same change typed straight at the database had no
    # pharmacy in its WHERE and would have rewritten every tenant.
    db = SessionLocal()
    with unscoped():
        rows = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
        odd = [p for p in rows
               if ((p.dosage_form or "") != (p.dosage_form or "").lower()
                   or (getattr(p, "route", "") or "")
                   != (getattr(p, "route", "") or "").lower())]
        counts = collections.Counter(p.dosage_form for p in odd if p.dosage_form)
        print(f"\n{'would settle' if not args.write else 'settling'} the case "
              f"of {len(odd):,} product(s)")
        for k, v in counts.most_common(8):
            print(f"    {k:<14} -> {k.lower():<14} {v:>5,}")
        if not args.write:
            print("\nDRY RUN. Nothing written. Add --write to do it.")
            db.close()
            raise SystemExit(0)
        stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        done = {"when": stamp, "changed": []}
        for p in odd:
            done["changed"].append({"id": p.id, "was": p.dosage_form or "",
                                    "now": (p.dosage_form or "").lower()})
            p.dosage_form = (p.dosage_form or "").lower()
            if getattr(p, "route", None):
                p.route = (p.route or "").lower()
        db.commit()
    out = pathlib.Path(__file__).with_name(f"form-case-{stamp}.json")
    out.write_text(json.dumps(done), encoding="utf-8")
    print(f"\nsettled {len(done['changed']):,}; undo with")
    print(f"  python -E one_dosage_form_each.py --undo \"{out}\"")
    db.close()
    raise SystemExit(0)

if args.set:
    # THE ONES A SCRIPT MUST NOT DECIDE.
    #
    # Everything else here reads the product's own name. These are the
    # products whose name could not answer - it said two forms, or it
    # contradicted what was filed - and for those the evidence is somewhere
    # a parser cannot reach. So a person decides, and the reason is stored
    # beside the change rather than living in somebody's memory.
    db = SessionLocal()
    with unscoped():
        stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        done = {"when": stamp, "why": args.because, "changed": []}
        for item in args.set:
            code, _, rest = item.partition("=")
            form, _, route = rest.partition(":")
            hits = [p for p in db.query(m.Product)
                    .filter(m.Product.pharmacy_id == args.pharmacy,
                            m.Product.stock_code == code.strip()).all()]
            if len(hits) != 1:
                print(f"  {code}: {len(hits)} product(s) carry that code - "
                      f"not touched")
                continue
            p = hits[0]
            print(f"  {code:<12} {str(p.dosage_form or '(blank)'):<12} -> "
                  f"{form:<9} route {route or '(implied)':<12} {p.name[:38]}")
            if args.write:
                done["changed"].append({"id": p.id, "was": p.dosage_form or "",
                                        "now": form,
                                        "was_route": p.route or "",
                                        "route": route})
                p.dosage_form = form
                p.route = route
        if args.write:
            db.commit()
            out = pathlib.Path(__file__).with_name(f"decided-{stamp}.json")
            out.write_text(json.dumps(done, indent=1), encoding="utf-8")
            print(f"\nset {len(done['changed'])}; because: {args.because}")
            print(f"record {out}")
        else:
            print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

if args.finish_routes:
    db = SessionLocal()
    with unscoped():
        rows = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
        split, spelled, named = [], [], []
        split_wrong, two = [], []
        for p in rows:
            had = (p.dosage_form or "").strip().upper()
            if had in COMPOUND:
                # THE STORED VALUE IS NOT EVIDENCE. Two products filed under
                # EYE DROPS are BETAMETHASONE CRM 20S and ADCO-BETAMETHASONE
                # CRM 15G - creams, and nobody's eye drops. Splitting the
                # stored value as it stands would have written "drops" onto
                # a steroid cream and sent it to an eye.
                #
                # The NAME decides the form, as it does everywhere else in
                # this script: it is the field reconciled to the branch's
                # own export. The compound only supplies the ROUTE, and the
                # form it implies is used only where the name says nothing.
                said, seen = form_from(p.name)
                form, route = COMPOUND[had]
                if len(seen) > 1:
                    two.append((p, sorted(seen)))
                    continue
                if said and said != form:
                    split_wrong.append((p, had, said))
                    continue
                split.append((p, said or form, route))
                continue
            if had in ONE_SPELLING:
                spelled.append((p, ONE_SPELLING[had]))
                continue
            if (p.route or "").strip():
                continue
            for route, rx in SAYS_ROUTE:
                if rx.search((p.name or "").upper()):
                    named.append((p, route))
                    break
        print(f"\n  {'would split':<14} {len(split):>5,} compound form "
              f"value(s) into a form and a route")
        for p, f, r in split[:6]:
            print(f"      {p.stock_code:<12} {p.dosage_form:<12} -> "
                  f"{f} + {r:<12} {p.name[:34]}")
        if split_wrong:
            print(f"  {'name disagrees':<14} {len(split_wrong):>5,} filed under a "
                  f"form their own name contradicts - LEFT ALONE, and the "
                  f"route not guessed either")
            for p, had, said in split_wrong:
                print(f"      {p.stock_code:<12} filed {had:<11} but the name "
                      f"says {said:<10} {p.name[:34]}")
        print(f"  {'would settle':<14} {len(spelled):>5,} plural form value(s)")
        for p, f in spelled[:4]:
            print(f"      {p.stock_code:<12} {p.dosage_form} -> {f}")
        counts = collections.Counter(r for _, r in named)
        print(f"  {'would read':<14} {len(named):>5,} route(s) stated as a "
              f"phrase in the name")
        for k, v in counts.most_common():
            print(f"      {k:<14} {v:>5,}")
        if not args.write:
            print("\nDRY RUN. Nothing written. Add --write to do it.")
            db.close()
            raise SystemExit(0)
        stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        done = {"when": stamp, "changed": []}
        for p, f, r in split:
            done["changed"].append({"id": p.id, "was": p.dosage_form,
                                    "now": f, "route": r})
            p.dosage_form, p.route = f, r
        for p, f in spelled:
            done["changed"].append({"id": p.id, "was": p.dosage_form, "now": f})
            p.dosage_form = f
        for p, r in named:
            done["changed"].append({"id": p.id, "was": p.dosage_form,
                                    "now": p.dosage_form, "route": r})
            p.route = r
        db.commit()
    out = pathlib.Path(__file__).with_name(f"routes-finished-{stamp}.json")
    out.write_text(json.dumps(done), encoding="utf-8")
    print(f"\nchanged {len(done['changed']):,}; record {out}")
    db.close()
    raise SystemExit(0)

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
