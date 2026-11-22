# -*- coding: utf-8 -*-
"""A medicine the reading would not match is OFFERED, not matched, not hidden.

WHAT THIS IS ABOUT

The model is told to take a product id from the shortlist it was given or none
at all, and to refuse a different strength or form - correctly, because 5mg
and 10mg of the same tablet sit on the same shelf and dispensing the wrong
strength is the worst outcome a convenience can have. So it refuses often, and
the console used to answer that refusal with a sentence: "No medicine on it
could be matched to the catalogue", over a shortlist that had the right shelf
in it the whole time.

`_did_you_mean` turns that into a question with the whole row quoted - name,
strength, form - for a pharmacist to answer with one tap. This guard is about
the line between the two:

  - it must OFFER, never select. Nothing in the reading may set `product_id`
    from a suggestion.
  - it must quote the STRENGTH AND THE FORM on every suggestion, because
    "Carbamazepine" answers nothing when the shelf holds 200mg and 400mg.
  - a line that DID match is offered nothing, because there is no question.
  - it must rank the row whose strength is written on the paper first.
  - and it must never suggest a row the model was not itself shown, which is
    the same rule the matching keeps.

Run: python -E qa/a-reading-asks-rather-than-guesses.py [--plant]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "a-reading-asks.db"
if SCRATCH.exists():
    try:
        SCRATCH.unlink()
    except OSError:
        pass
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import tenancy                                        # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Patient, Pharmacy, Product              # noqa: E402
from app.services import ai_service, prescription_read         # noqa: E402

#: The script. Two medicines: one the catalogue holds at the written strength,
#: one it holds only at another strength.
PAPER = """SAMUEL LEON PHYSICIANS CONSORTIUM
Patient: Fungisai Chirochangu
CARBAMAZEPINE 200MG TABS   mitte 60
SODIUM VALPROATE 750MG     mitte 30
Dr S Fon
"""

SHELF = [
    ("Carbamazepine", "200mg", "tablet", "carbamazepine"),
    ("Carbamazepine", "400mg", "tablet", "carbamazepine"),
    ("Sodium Valproate", "200mg", "tablet", "sodium valproate"),
    ("Sodium Valproate", "500mg", "tablet", "sodium valproate"),
    ("Amlodipine", "5mg", "tablet", "amlodipine besylate"),
]


def a_shop(db):
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        made = {}
        for name, strength, form, ingredient in SHELF:
            row = Product(pharmacy_id=shop.id, name=name, strength=strength,
                          dosage_form=form, category="medicine",
                          active_ingredient=ingredient, sep_price=2.0)
            db.add(row)
            db.commit()
            made[f"{name} {strength}"] = row.id
        db.add(Patient(pharmacy_id=shop.id, first_name="Fungisai",
                       last_name="Chirochangu"))
        db.commit()
        return shop.id, made


def faults() -> list[str]:
    bad: list[str] = []
    Base.metadata.create_all(bind=engine)
    db = job_session()
    shop_id, made = a_shop(db)

    # THE MODEL IS STUBBED, deliberately, and stubbed to REFUSE. What is under
    # test is what the console is offered when nothing was matched, so a real
    # model that happened to match would test nothing at all.
    def refuses(system: str, user: str, **kw) -> str:
        if "CARBAMAZEPINE" not in user:
            bad.append("the reading was not given the words off the paper")
        if "Carbamazepine" not in user or "200mg" not in user:
            bad.append("the shortlist handed to the model does not carry the "
                       "catalogue rows this guard is about")
        return json.dumps({
            "p": {"n": "Fungisai Chirochangu"},
            "r": {"n": "Dr S Fon"},
            "l": [{"m": "CARBAMAZEPINE 200MG TABS", "q": "mitte 60", "n": 60},
                  {"m": "SODIUM VALPROATE 750MG", "q": "mitte 30", "n": 30}],
        })

    was = ai_service.ask_json
    ai_service.ask_json = refuses
    try:
        with tenancy.unscoped():
            tenancy.set_current_pharmacy(shop_id)
            read = prescription_read.parse(db, PAPER)
    finally:
        ai_service.ask_json = was

    lines = read.get("lines") or []
    if len(lines) != 2:
        db.close()
        return bad + [f"two medicines were written and {len(lines)} came "
                      "back, so nothing else here can be checked"]

    carba, valp = lines[0], lines[1]

    # ------------------------------------------------------------------
    # 1. NOTHING IS SELECTED. A suggestion is not a match.
    # ------------------------------------------------------------------
    for line in lines:
        if line.get("product_id") is not None:
            bad.append(f"the reading matched {line.get('medicine_read')!r} to "
                       f"product {line['product_id']} although the model "
                       "offered no id - a suggestion has become a selection, "
                       "which is how a 200mg script fills with 400mg")

    # ------------------------------------------------------------------
    # 2. EACH ONE IS ASKED ABOUT, with the closest row on the shelf.
    # ------------------------------------------------------------------
    for line in lines:
        if not line.get("options"):
            bad.append(f"{line.get('medicine_read')!r} was matched to nothing "
                       "and suggested nothing, so the console can only say "
                       "that it failed")

    # ------------------------------------------------------------------
    # 3. THE STRENGTH ON THE PAPER RANKS FIRST. The shelf holds 200mg and
    #    400mg carbamazepine; the paper says 200mg.
    # ------------------------------------------------------------------
    first = (carba.get("options") or [{}])[0]
    if first.get("id") != made["Carbamazepine 200mg"]:
        bad.append("the first thing offered for a 200mg line is "
                   f"{first.get('name')!r} {first.get('strength')!r} rather "
                   "than the 200mg row the paper actually names")

    # ------------------------------------------------------------------
    # 4. EVERY SUGGESTION QUOTES ITS STRENGTH AND FORM. "Carbamazepine" on
    #    its own is not an answer to a question about carbamazepine.
    # ------------------------------------------------------------------
    for line in lines:
        for option in (line.get("options") or []):
            if not option.get("name"):
                bad.append("a suggestion was offered with no name")
            if not option.get("strength"):
                bad.append(f"{option.get('name')!r} is offered with no "
                           "strength, so the dispenser cannot tell which of "
                           "two rows they are being asked about")
            if not option.get("dosage_form"):
                bad.append(f"{option.get('name')!r} is offered with no form, "
                           "so tablets and a suspension look identical")

    # ------------------------------------------------------------------
    # 5. ONLY A MEDICINE ON THIS PHARMACY'S OWN SHELF. The earlier rule here
    #    was narrower - only rows from the shortlist the model was shown -
    #    and it is deliberately relaxed: a suggestion is now drawn from the
    #    same scoped catalogue by a better route than the shortlist was, so
    #    a good suggestion the model never saw is a feature. What must stay
    #    true is the part that protects anybody: a suggestion is a medicine
    #    this shop stocks, and never a row belonging to another pharmacy.
    # ------------------------------------------------------------------
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        mine = {r.id for r in db.query(Product).filter(
            Product.pharmacy_id == shop_id,
            Product.category == "medicine").all()}
        elsewhere = {r.id for r in db.query(Product).filter(
            Product.pharmacy_id != shop_id).all()}
    for line in lines:
        for option in (line.get("options") or []):
            if option.get("id") in elsewhere:
                bad.append(f"product {option.get('id')} was offered for "
                           f"{line.get('medicine_read')!r} and belongs to "
                           "another pharmacy altogether")
            elif option.get("id") not in mine:
                bad.append(f"product {option.get('id')} was offered for "
                           f"{line.get('medicine_read')!r} and is not a "
                           "medicine on this shop's shelf")

    # A line about valproate must not be answered with amlodipine.
    for option in (valp.get("options") or []):
        if "valproate" not in (option.get("name") or "").lower():
            bad.append("a sodium valproate line was offered "
                       f"{option.get('name')!r}, which shares nothing with it")

    # ------------------------------------------------------------------
    # 6. A LINE THAT MATCHED IS OFFERED NOTHING. There is no question, and a
    #    question beside an answered line is a dispenser re-deciding something
    #    the catalogue already settled.
    # ------------------------------------------------------------------
    def matches(system: str, user: str, **kw) -> str:
        return json.dumps({
            "l": [{"m": "CARBAMAZEPINE 200MG TABS",
                   "i": made["Carbamazepine 200mg"], "n": 60}],
        })

    ai_service.ask_json = matches
    try:
        with tenancy.unscoped():
            tenancy.set_current_pharmacy(shop_id)
            settled = prescription_read.parse(db, PAPER)
    finally:
        ai_service.ask_json = was
    placed = (settled.get("lines") or [{}])[0]
    if placed.get("product_id") != made["Carbamazepine 200mg"]:
        bad.append("a line the model DID match came back unmatched, so this "
                   "section is not testing what it says it is")
    elif placed.get("options"):
        bad.append("a line that was matched is still being asked about: "
                   f"{placed['options']!r}")

    db.close()
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a medicine the reading would not match is offered the "
              "closest rows on this pharmacy's own shelf, strength and form "
              "quoted, the strength written on the paper first, and nothing "
              "is selected by it; a line that was matched is not asked "
              "about at all")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about what an unmatched line offers\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


def plant() -> int:
    """Let the suggestion select the product.

    One line, and it is the line somebody writes while thinking they are
    improving the feature: the shortlist's best row goes straight onto the
    script. It looks superb on every script whose strength is unambiguous,
    and it dispenses 400mg against a 200mg line the first time a pharmacy
    stocks both.
    """
    target = ROOT / "backend" / "app" / "services" / "prescription_read.py"
    src = target.read_text(encoding="utf-8")
    anchor = '            "options": [] if product else _did_you_mean(db, wrote, rows),'
    if anchor not in src:
        print("FAIL  could not plant: the line no longer carries its "
              "suggestions where this guard expects")
        return 1
    broken = src.replace(
        anchor,
        '            "options": [] if product else _did_you_mean(db, wrote, rows),\n'
        '            # planted\n'
        '            **({} if product else\n'
        '               {"product_id": (_did_you_mean(db, wrote, rows) or [{}])[0]\n'
        '                .get("id")}),', 1)
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a suggestion was put onto the script "
              "as a match")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
