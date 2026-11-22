# -*- coding: utf-8 -*-
"""One letter wrong must not take the right medicine off the list.

WHAT THIS IS ABOUT

The reading hands a model a shortlist of this pharmacy's catalogue and lets
it take a row or refuse. The shortlist was built with `name ILIKE '%word%'`,
a SUBSTRING match, which is a promise that the camera read every letter off
a doctor's handwriting. It does not. Vision reads AMOXYCILLIN, the shelf says
AMOXICILLIN, and the right row is not in the list at all - so the model
refuses, correctly, and the "Did you mean" beside the refusal ranks the same
list that never held the answer.

Measured on the catalogue this runs against:

  * `active_ingredient` is filled in on 0 of 2,940 medicines, and the old
    query ORed it into every lookup;
  * `strength` is filled in on 8 of 2,940 - the figure is inside the name;
  * 468 names carry the other name in brackets, brand and generic both ways;
  * 2,441 of 2,940 share a first word with another row, so the dose is
    usually the only thing separating the right shelf from the wrong one.

WHAT IT CHECKS

A small shelf with the traps on it, and a written line for each:

  - the spelling the camera got wrong still reaches the row;
  - the brand written on the paper reaches the row filed under the generic,
    and the other way round;
  - a salt nobody wrote is not a reason to miss ("Valproate" finds "Sodium
    Valproate 500mg");
  - the DOSE on the paper decides between two rows of the same medicine;
  - every offered row belongs to this pharmacy, and a medicine the shop does
    not stock at all is offered nothing rather than something;
  - and the strength shown is the one the catalogue really carries, which on
    these rows is inside the name.

Run: python -E qa/a-misspelt-medicine-still-finds-its-shelf.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "a-misspelt-medicine.db"
if SCRATCH.exists():
    try:
        SCRATCH.unlink()
    except OSError:
        pass
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import tenancy                                        # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Pharmacy, Product                       # noqa: E402
from app.services import medicine_index                        # noqa: E402

#: Written the way Care Xpress writes them: the dose in the name, the other
#: name in brackets, the column left empty.
SHELF = [
    "AMOXICILLIN 500MG CAPS",
    "AMOXICILLIN/CLAVULANATE 875/125MG TABS (AUGMENTIN)",
    "METFORMIN 500MG TABS (DIAMET)",
    "METFORMIN 1000MG TABS (DIAMET XR)",
    "SODIUM VALPROATE 500MG TABS",
    "SODIUM VALPROATE 200MG TABS",
    "FUROSEMIDE 40MG TABS (LASIX)",
    "CARBAMAZEPINE 200MG TABS (TEGRETOL)",
    "CARBAMAZEPINE 400MG TABS",
    "CO-TRIMOXAZOLE 480MG TABS",
    "RANOLAZINE (NIZACARD) TABS 500MG",
    "PARACETAMOL 500MG TABS (PANADO)",
]

#: What a counter actually types or a camera actually reads, and the row it
#: has to reach. Every misspelling here is one that turns up: a y for an i, a
#: ph for an f, the brand instead of the generic, the salt left off.
ASKED = [
    ("AMOXYCILLIN 500MG", "AMOXICILLIN 500MG CAPS"),
    ("AUGMENTIN 875/125", "AMOXICILLIN/CLAVULANATE 875/125MG TABS (AUGMENTIN)"),
    ("METPHORMIN 1000MG", "METFORMIN 1000MG TABS (DIAMET XR)"),
    ("DIAMET XR 1000", "METFORMIN 1000MG TABS (DIAMET XR)"),
    ("VALPROATE 500MG", "SODIUM VALPROATE 500MG TABS"),
    ("FRUSEMIDE 40MG", "FUROSEMIDE 40MG TABS (LASIX)"),
    ("LASIX 40", "FUROSEMIDE 40MG TABS (LASIX)"),
    ("CARBAMAZEPINE 200MG TABS", "CARBAMAZEPINE 200MG TABS (TEGRETOL)"),
    ("TEGRETOL 200", "CARBAMAZEPINE 200MG TABS (TEGRETOL)"),
    ("COTRIMOXAZOLE 480", "CO-TRIMOXAZOLE 480MG TABS"),
    ("NIZACARD 500MG", "RANOLAZINE (NIZACARD) TABS 500MG"),
    ("PANADO 500MG", "PARACETAMOL 500MG TABS (PANADO)"),
]


def a_shop(db):
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        for name in SHELF:
            # strength and active_ingredient left EMPTY on purpose. That is
            # how the real catalogue is, and a fixture that fills them in is
            # a fixture testing a column nothing writes to.
            db.add(Product(pharmacy_id=shop.id, name=name, category="medicine",
                           strength="", active_ingredient="", sep_price=1.0))
        # A medicine this shop FILES AS FRONT SHOP. Not an edge case: at
        # CareXpress 187 of the 305 lines ever dispensed on a script - 61% -
        # are rows whose category says front_shop, PREGABALIN 165MG and
        # TENORIC 50MG among them. `category` is where a row sits on the
        # floor, not whether somebody is prescribed it.
        db.add(Product(pharmacy_id=shop.id,
                       name="PREGABALIN TABS 165MG EPIBALIN",
                       category="front_shop", strength="",
                       active_ingredient="", sep_price=1.0))
        # A second pharmacy with the SAME medicines, to prove the scoping.
        other = Pharmacy(name="Somebody Else")
        db.add(other)
        db.commit()
        for name in SHELF:
            db.add(Product(pharmacy_id=other.id, name=name + " (THEIRS)",
                           category="medicine", strength="",
                           active_ingredient="", sep_price=1.0))
        db.commit()
        return shop.id, other.id


def faults() -> list[str]:
    bad: list[str] = []
    Base.metadata.create_all(bind=engine)
    db = job_session()
    shop_id, other_id = a_shop(db)
    medicine_index.forget()

    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)

        # --------------------------------------------------------------
        # 1. EVERY ONE OF THEM REACHES ITS ROW, and reaches it FIRST.
        # --------------------------------------------------------------
        for written, wanted in ASKED:
            found = medicine_index.closest(db, shop_id, written, limit=3)
            names = [r.name for r in found]
            if wanted not in names:
                bad.append(f"{written!r} did not reach {wanted!r} at all; "
                           f"it was offered {names or 'nothing'}")
            elif names[0] != wanted:
                bad.append(f"{written!r} reached {wanted!r} but offered "
                           f"{names[0]!r} first")

        # --------------------------------------------------------------
        # 2. THE DOSE DECIDES between two rows of the same medicine. This
        #    is the one that dispenses the wrong strength when it is wrong.
        # --------------------------------------------------------------
        for written, wanted in [
                ("CARBAMAZEPINE 400MG", "CARBAMAZEPINE 400MG TABS"),
                ("METFORMIN 500MG", "METFORMIN 500MG TABS (DIAMET)"),
                ("SODIUM VALPROATE 200MG", "SODIUM VALPROATE 200MG TABS")]:
            found = medicine_index.closest(db, shop_id, written, limit=2)
            first = found[0].name if found else "nothing"
            if first != wanted:
                bad.append(f"{written!r} offered {first!r} first; the figure "
                           "on the paper is the only thing telling those two "
                           "rows apart")

        # --------------------------------------------------------------
        # 3. A MEDICINE THE SHOP DOES NOT STOCK IS OFFERED NOTHING.
        #    An unreachable suggestion beside a failed line reads as the
        #    system's best idea, which is worse than silence.
        # --------------------------------------------------------------
        for written in ("WARFARIN 5MG", "INSULIN GLARGINE 100IU"):
            found = medicine_index.closest(db, shop_id, written, limit=3)
            if found:
                bad.append(f"{written!r} is not on this shelf and was still "
                           f"offered {[r.name for r in found]}")

        # --------------------------------------------------------------
        # 4. NEVER ANOTHER PHARMACY'S ROW.
        # --------------------------------------------------------------
        for written, _ in ASKED:
            for row in medicine_index.closest(db, shop_id, written, limit=5):
                if row.pharmacy_id != shop_id:
                    bad.append(f"{written!r} was offered product {row.id}, "
                               f"which belongs to pharmacy {row.pharmacy_id}")

        # --------------------------------------------------------------
        # 5. THE STRENGTH SHOWN IS THE ONE THE CATALOGUE CARRIES.
        # --------------------------------------------------------------
        for written, wanted in [("AMOXYCILLIN 500MG", "500mg"),
                                ("DIAMET XR 1000", "1000mg"),
                                ("AUGMENTIN 875/125", "875/125mg")]:
            found = medicine_index.closest(db, shop_id, written, limit=1)
            said = medicine_index.strength_of(found[0]) if found else ""
            if wanted not in said:
                bad.append(f"the row offered for {written!r} shows its "
                           f"strength as {said!r}, not {wanted!r} - the "
                           "column is empty and the figure is in the name")

        # --------------------------------------------------------------
        # 6. THE WHOLE PAGE'S SHORTLIST still covers every line on it.
        # --------------------------------------------------------------
        page = ("SAMUEL LEON PHYSICIANS\n"
                "Patient: Fungisai Chirochangu\n"
                "1. AMOXYCILLIN 500MG caps - mitte 21\n"
                "2. METPHORMIN 1000MG - mitte 60\n"
                "3. TEGRETOL 200 - mitte 60\n"
                "Dr S Fon\n")
        shortlist = {r.name for r in
                     medicine_index.look_up(db, shop_id, page, 80)}
        for wanted in ("AMOXICILLIN 500MG CAPS",
                       "METFORMIN 1000MG TABS (DIAMET XR)",
                       "CARBAMAZEPINE 200MG TABS (TEGRETOL)"):
            if wanted not in shortlist:
                bad.append(f"the shortlist the model is shown for a whole "
                           f"page left out {wanted!r}, so it cannot pick it "
                           "however well it reads")
        if any(name.endswith("(THEIRS)") for name in shortlist):
            bad.append("the whole-page shortlist reached into another "
                       "pharmacy's catalogue")

        # --------------------------------------------------------------
        # A MEDICINE FILED AS FRONT SHOP IS STILL A MEDICINE. This is the
        # one that was actually wrong in production: the index was built
        # from category = 'medicine' and so could not see most of what the
        # pharmacy dispenses.
        # --------------------------------------------------------------
        for written in ("Pregabalin 165mg", "Epibalin 165mg"):
            found = medicine_index.closest(db, shop_id, written, limit=3)
            if not any(r.name == "PREGABALIN TABS 165MG EPIBALIN"
                       for r in found):
                bad.append(
                    f"{written!r} did not reach PREGABALIN TABS 165MG "
                    "EPIBALIN, which this shop stocks and dispenses but "
                    "files as front shop - it was offered "
                    f"{[r.name for r in found] or 'nothing at all'}")
        page_of_it = "1. Pregabalin 165mg - mitte 30" + chr(10)
        if not any(r.name == "PREGABALIN TABS 165MG EPIBALIN" for r in
                   medicine_index.look_up(db, shop_id, page_of_it, 80)):
            bad.append("a whole page asking for pregabalin left the "
                       "pregabalin this shop stocks out of the shortlist "
                       "because of the shelf it sits on")

    db.close()
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a medicine written the way a camera reads one still finds "
              "its shelf: the misspelling, the brand for the generic and the "
              "generic for the brand, the salt left off, and the dose on the "
              "paper deciding between two strengths - with nothing offered "
              "for a medicine this shop does not stock, and never a row "
              "belonging to anybody else")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about finding the right shelf\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


#: Each plant is (what it is called, the text to find, what to put there).
#: Two, because this guard holds two separate properties and a plant that
#: only breaks one of them says nothing about the other.
PLANTS = [
    (
        "a substring match - a medicine is found only when the catalogue "
        "name contains what was typed, which passes every perfectly-read "
        "script and fails every handwritten one",
        """    ranked = []
    for entry in shelf(db, pharmacy_id).reachable(shape):
        got = score(shape, entry.shape)""",
        """    ranked = []
    for entry in shelf(db, pharmacy_id).reachable(shape):
        # planted: the substring match this module was written to replace
        whole = entry.name.lower()
        got = sum(6 for word in shape.words if word in whole)""",
    ),
    (
        "the shelf built from category = 'medicine' again, which is how this "
        "shipped and which hid 61% of everything the pharmacy dispenses",
        """    rows = (db.query(Product)
            .filter(Product.pharmacy_id == pharmacy_id)
            .all())""",
        """    rows = (db.query(Product)
            .filter(Product.pharmacy_id == pharmacy_id,
                    # planted: back to the shop-floor category
                    Product.category == "medicine")
            .all())""",
    ),
]


def plant() -> int:
    """Break each property in turn and require this guard to notice."""
    target = ROOT / "backend" / "app" / "services" / "medicine_index.py"
    src = target.read_text(encoding="utf-8")
    worst = 0
    for called, anchor, instead in PLANTS:
        if anchor not in src:
            print(f"FAIL  could not plant {called[:40]}...: the code it "
                  "replaces is no longer shaped the way this guard knows")
            worst = 1
            continue
        target.write_text(src.replace(anchor, instead, 1), encoding="utf-8")
        try:
            import subprocess
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
            said = (done.stdout or "") + (done.stderr or "")
        finally:
            # Restored before the next plant, so one failure cannot leave the
            # module broken for the one after it.
            target.write_text(src, encoding="utf-8")
        if caught:
            told = said.split("FAIL")[-1].strip().splitlines()
            print(f"ok  planted fault caught - {called}:")
            print("      " + (told[-1].strip()[:150] if told else "reported"))
        else:
            print(f"FAIL  planted {called} and nothing was reported")
            print(said[-1200:])
            worst = 1
    return worst


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
