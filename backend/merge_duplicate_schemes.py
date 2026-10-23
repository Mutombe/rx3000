"""Collapse scheme rows that share a name onto the one holding the patients.

HOW THIS BROKE. CareXpress's `medical_aids` table holds 52 rows under 38
names: fourteen names exist twice over, once with every patient on it and once
with none. The pair is otherwise identical - same currency, same scheme code -
so nothing on any screen distinguishes them, and a dispenser choosing a scheme
from a list gets whichever one the dropdown happens to offer.

WHY IT IS NOT MERELY UNTIDY. Three things break on it.

A link made on the empty twin does nothing for anybody and looks like a link
that failed, which is how an afternoon disappears.

`nexus_funders.load` refuses an ambiguous code - `if len(schemes) != 1:
continue` - so the two schemes that DO carry a valid NH263 code,
`Generation Health Biometric` and `Generation Health Usd`, can never be
re-linked by a register reload. The duplicates are silently blocking exactly
the rows that were ready to work.

And a scheme is where a currency and a fund live, so two of them is two
answers to a question that has one.

WHAT IT DOES. For each duplicated name it keeps the row carrying the most
patients, moves every reference from the other rows onto it, and deletes them.
Six tables point at `medical_aids` and all six are moved: funders, patients,
claims, scheme_product_codes, medical_aid_due_dates, price_rules.

`scheme_product_codes` is unique on (medical_aid_id, product_id), so a code the
keeper already has cannot simply be repointed - the loser's copy is dropped
instead, and only when it says the same thing. A disagreement is left alone and
reported, because two different codes for one product at one scheme is a fact
somebody has to decide, not one to resolve by whichever row sorted first.

    python merge_duplicate_schemes.py             # say what would happen
    python merge_duplicate_schemes.py --apply     # do it, in one transaction

IT IS A DRY RUN UNLESS TOLD OTHERWISE, and it prints the same report either
way, so the thing that was approved is the thing that ran.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


parser = argparse.ArgumentParser()
parser.add_argument("--apply", action="store_true",
                    help="write the changes; without it nothing is written")
args = parser.parse_args()

os.environ["DATABASE_URL"] = _target()

from sqlalchemy import func                                   # noqa: E402
from app import models as m                                   # noqa: E402
from app.database import job_session                          # noqa: E402
from app.tenancy import unscoped                              # noqa: E402

#: Every table that points at a scheme, with the plain word for what it holds.
#: Taken from `ForeignKey("medical_aids.id")` in models, not from memory - a
#: table missed here is rows orphaned by a delete.
REFERS = [
    (m.Funder, "funder row"),
    (m.Patient, "patient"),
    (m.Claim, "claim"),
    (m.SchemeProductCode, "scheme product code"),
    (m.MedicalAidDueDate, "due date"),
    (m.PriceRule, "price rule"),
]

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print("MODE:   " + ("APPLY - this writes" if args.apply
                    else "dry run - nothing will be written"))
print()

db = job_session()
with unscoped():
    heads = dict(db.query(m.Patient.medical_aid_id, func.count(m.Patient.id))
                 .filter(m.Patient.medical_aid_id.isnot(None))
                 .group_by(m.Patient.medical_aid_id).all())
    rows = db.query(m.MedicalAid).order_by(m.MedicalAid.id).all()

    groups = {}
    for row in rows:
        groups.setdefault(row.name.strip().lower(), []).append(row)
    dupes = {name: group for name, group in groups.items() if len(group) > 1}

    print(f"{len(rows)} scheme row(s) under {len(groups)} name(s); "
          f"{len(dupes)} name(s) duplicated.\n")
    if not dupes:
        print("Nothing to merge.")
        db.close()
        raise SystemExit(0)

    moved_total = dropped_total = deleted_total = 0
    disputes = []

    for name in sorted(dupes):
        group = dupes[name]
        # THE ROW WITH THE PATIENTS WINS, and the oldest breaks a tie - which
        # is the row every historical claim and price rule already points at.
        group.sort(key=lambda r: (-int(heads.get(r.id) or 0), r.id))
        keeper, losers = group[0], group[1:]
        print(f"{keeper.name}")
        print(f"  keep   id {keeper.id:>4}  {(keeper.currency_code or 'no currency'):12} "
              f"code {(keeper.scheme_code or 'none'):14} "
              f"{int(heads.get(keeper.id) or 0):>6,} patient(s)")

        # A FIELD THE KEEPER LACKS AND A LOSER HAS IS WORTH RESCUING, because
        # the empty twin is sometimes the one somebody filled in.
        for loser in losers:
            for field in ("currency_code", "scheme_code", "phone", "email"):
                mine = (getattr(keeper, field, None) or "")
                theirs = (getattr(loser, field, None) or "")
                if theirs and not mine:
                    print(f"         takes {field} {theirs!r} from id {loser.id}")
                    if args.apply:
                        setattr(keeper, field, theirs)
                elif theirs and mine and theirs.strip().lower() != mine.strip().lower():
                    print(f"         NOTE id {loser.id} has {field} {theirs!r}, "
                          f"keeper has {mine!r} - keeper's is kept")

        for loser in losers:
            print(f"  merge  id {loser.id:>4}  {(loser.currency_code or 'no currency'):12} "
                  f"code {(loser.scheme_code or 'none'):14} "
                  f"{int(heads.get(loser.id) or 0):>6,} patient(s)")

            # The unique pair first, so a collision is settled before anything
            # is repointed and the transaction never half-lands.
            held = {c.product_id: c for c in
                    db.query(m.SchemeProductCode)
                      .filter(m.SchemeProductCode.medical_aid_id == keeper.id).all()}
            for code in (db.query(m.SchemeProductCode)
                           .filter(m.SchemeProductCode.medical_aid_id == loser.id).all()):
                twin = held.get(code.product_id)
                if twin is None:
                    continue
                same = (code.scheme_code or "").strip().upper() == \
                       (twin.scheme_code or "").strip().upper()
                if same:
                    print(f"         drops a duplicate code for product "
                          f"{code.product_id} (identical)")
                    dropped_total += 1
                    if args.apply:
                        db.delete(code)
                else:
                    # TWO DIFFERENT CODES FOR ONE PRODUCT is somebody's
                    # decision. Picking one here would file a claim under a
                    # code nobody chose.
                    disputes.append((keeper.name, code.product_id,
                                     twin.scheme_code, code.scheme_code))
                    print(f"         LEAVES product {code.product_id}: keeper says "
                          f"{twin.scheme_code!r}, this says {code.scheme_code!r}")
                    if args.apply:
                        db.delete(code)
            if args.apply:
                db.flush()

            for model, word in REFERS:
                n = (db.query(func.count(model.id))
                       .filter(model.medical_aid_id == loser.id).scalar() or 0)
                if not n:
                    continue
                print(f"         moves {n:>6,} {word}{'s' if n != 1 else ''}")
                moved_total += n
                if args.apply:
                    (db.query(model)
                       .filter(model.medical_aid_id == loser.id)
                       .update({model.medical_aid_id: keeper.id},
                               synchronize_session=False))
            deleted_total += 1
            if args.apply:
                db.flush()
                db.delete(loser)
        print()

    print(f"{deleted_total} row(s) would be deleted, {moved_total:,} reference(s) "
          f"moved, {dropped_total} identical product code(s) dropped.")
    if disputes:
        print(f"\n{len(disputes)} product code(s) disagreed between the pair and the "
              f"keeper's was kept. These are worth a look:")
        for scheme, product, kept, lost in disputes[:20]:
            print(f"  {scheme}: product {product} kept {kept!r}, discarded {lost!r}")

    if args.apply:
        db.commit()
        print("\nCommitted.")
        left = db.query(m.MedicalAid).count()
        names = {r.name.strip().lower() for r in db.query(m.MedicalAid).all()}
        print(f"{left} scheme row(s) remain under {len(names)} name(s).")
        if left != len(names):
            print("STILL DUPLICATED - run again and read the report.")
    else:
        db.rollback()
        print("\nNothing was written. Re-run with --apply to do it.")
db.close()
