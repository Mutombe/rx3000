# -*- coding: utf-8 -*-
"""A medicine read off a photograph is a catalogue row, or it is words.

WHY THIS GUARD EXISTS

The whole safety of reading prescriptions with a camera sits on one line in
`basketText.ts`: dispensing the wrong strength is the worst possible outcome
of a convenience. A photograph gives a name, and a name is not a medicine -
"Amlodipine" is on the shelf at 5mg and 10mg, and a model that answers a name
has told a dispenser nothing while appearing to tell them everything.

So `prescription_read.parse` is only allowed one of two answers per line:

  * a `product_id` that came out of THIS pharmacy's own shortlist, or
  * nothing at all, with the words that were read carried beside it.

The second one is as important as the first. A script with four medicines on
it that fills three rows looks finished, and the fourth is how a patient goes
home without a medicine. Per `a-read-that-failed-is-not-an-empty-answer`: a
failed match must not render identically to an empty line.

WHAT IT PROVES, against a real catalogue on a scratch database

  * a line the catalogue matches produces that product's id, and the id is one
    of the rows the reading was actually shown;
  * a line the catalogue does not stock produces NO product and still carries
    `medicine_read`, so the station can say what it read;
  * a product id the model invented - one that exists in the database but was
    never in the shortlist - is thrown away, because an id nobody offered is a
    guess however real it looks;
  * a nonsense quantity is dropped rather than dispensed;
  * and the whole thing survives the model failing: the words are kept and the
    reason is said in `trouble`.

WHAT IT DOES NOT PROVE

How good the reading is. The model is stubbed here, deliberately: this guard
is about what the code does with an answer, not about whether Vision and
Haiku can read a doctor's handwriting. That question is answered by
photographing real scripts, and no test can stand in for it.

Run: python qa/a-captured-medicine-is-matched-or-said.py [--plant]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-captured-medicine.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                          # noqa: E402
from app.database import Base, engine, job_session               # noqa: E402
from app.models import Doctor, Patient, Pharmacy, Product        # noqa: E402
from app.services import prescription_read                       # noqa: E402

#: A script with four medicines on it, one of which this pharmacy does not
#: stock. Written the way a Zimbabwean one is.
PAPER = """HARARE MEDICAL CENTRE
Dr T. Moyo   MBChB
AHFoZ No: 270822

Patient: Nomsa Khumalo
DOB: 14/03/1978

Rx
1. Amlodipine 5mg tabs   mitte 30
   1 tab nocte
2. Metformin 500mg tabs  mitte 60
   1 tab bd with food
3. Rosuvastatin 20mg tabs  mitte 28
   1 tab nocte
4. Amoxicillin 500mg caps  mitte 21
   1 cap tds x 7 days
"""


def a_shop_with_a_catalogue():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Borrowdale Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        rows = [
            # Two strengths of the same medicine on the shelf, which is the
            # whole reason a name is not an answer.
            Product(pharmacy_id=shop.id, name="Amlodipine", strength="5mg",
                    dosage_form="tablet", category="medicine",
                    active_ingredient="amlodipine besylate", sep_price=3.5),
            Product(pharmacy_id=shop.id, name="Amlodipine", strength="10mg",
                    dosage_form="tablet", category="medicine",
                    active_ingredient="amlodipine besylate", sep_price=4.2),
            Product(pharmacy_id=shop.id, name="Metformin", strength="500mg",
                    dosage_form="tablet", category="medicine",
                    active_ingredient="metformin hydrochloride",
                    sep_price=2.8),
            Product(pharmacy_id=shop.id, name="Amoxicillin", strength="500mg",
                    dosage_form="capsule", category="medicine",
                    active_ingredient="amoxicillin trihydrate",
                    sep_price=5.1),
            # Never offered to the reading, because no word on the script
            # matches it. It exists so an invented id can be an id that is
            # really in the database - which is the only invented id worth
            # testing against.
            Product(pharmacy_id=shop.id, name="Warfarin", strength="5mg",
                    dosage_form="tablet", category="medicine",
                    active_ingredient="warfarin sodium", sep_price=6.0),
        ]
        patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                          last_name="Khumalo")
        doctor = Doctor(pharmacy_id=shop.id, name="Dr T. Moyo",
                        ahfoz_number="270822")
        db.add_all(rows + [patient, doctor])
        db.commit()
        return db, shop.id, {f"{r.name} {r.strength}": r.id for r in rows}


def faults() -> list[str]:
    bad: list[str] = []
    db, shop_id, ids = a_shop_with_a_catalogue()

    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)

        # What the reading is shown. Asserted first, because every claim below
        # about "an id it was offered" depends on this being the real list.
        shown = prescription_read.candidates(db, PAPER)
        offered = {r.id for r in shown}
        if ids["Amlodipine 5mg"] not in offered:
            bad.append("the 5mg Amlodipine on this script was not even "
                       "offered to the reading, so nothing below is a test of "
                       "matching")
        if ids["Warfarin 5mg"] in offered:
            bad.append("a medicine no word on the script mentions was put in "
                       "the shortlist, which means the shortlist is not built "
                       "off the paper")

        # The model's answer, stubbed. This is the one thing in here that is
        # NOT the code under test: Vision and Haiku reading a doctor's
        # handwriting is a question for real scripts, and the question here is
        # what this code does with an answer once it has one.
        # THE MODEL'S ANSWER, in the compact shape it really replies in.
        # Short keys and absent fields left out: see `prescription_read.SYSTEM`
        # for why, which is that the length of this JSON is how long a
        # dispenser stands at a counter waiting for it.
        #
        # This is the one thing in here that is NOT the code under test.
        # Vision and Haiku reading a doctor's handwriting is a question for
        # real scripts; the question here is what this code does with an
        # answer once it has one.
        answered = {
            "p": {"n": "Nomsa Khumalo", "d": "14/03/1978"},
            "r": {"n": "Dr T. Moyo", "a": "270822"},
            "d": "21/11/2026",
            "l": [
                # Matched, and the right strength.
                {"m": "Amlodipine 5mg tabs", "i": ids["Amlodipine 5mg"],
                 "q": "mitte 30", "n": 30, "s": "1 tab nocte"},
                # Matched.
                {"m": "Metformin 500mg tabs", "i": ids["Metformin 500mg"],
                 "q": "mitte 60", "n": 60, "s": "1 tab bd with food"},
                # NOT STOCKED. The model correctly omits the id, and the
                # words have to survive.
                {"m": "Rosuvastatin 20mg tabs", "q": "mitte 28", "n": 28,
                 "s": "1 tab nocte"},
                # AN ID THAT WAS NEVER OFFERED. It is a real product in this
                # pharmacy, so nothing about it looks wrong from the outside -
                # and dispensing warfarin against an amoxicillin line is the
                # worst thing in this file.
                {"m": "Amoxicillin 500mg caps", "i": ids["Warfarin 5mg"],
                 "q": "mitte 21", "n": 21, "s": "1 cap tds x 7 days"},
                # A quantity nobody would dispense.
                {"m": "Amlodipine 10mg tabs", "i": ids["Amlodipine 10mg"],
                 "q": "mitte 30", "n": 999999, "s": "1 tab mane"},
            ],
        }
        was = prescription_read.ai_service.ask_json
        prescription_read.ai_service.ask_json = (
            lambda system, user, **kw: json.dumps(answered))
        try:
            read = prescription_read.parse(db, PAPER)
        finally:
            prescription_read.ai_service.ask_json = was

        lines = read.get("lines") or []
        if len(lines) != 5:
            bad.append(f"{len(lines)} lines came back off a five line answer")

        by_words = {l["medicine_read"]: l for l in lines}

        # 1. A MATCH IS AN ID FROM THE SHORTLIST.
        got = by_words.get("Amlodipine 5mg tabs")
        if not got or got.get("product_id") != ids["Amlodipine 5mg"]:
            bad.append("a medicine this pharmacy stocks at the strength "
                       "written was not matched to it")
        elif got["product_id"] not in offered:
            bad.append("a matched line carries a product that was never in "
                       "the shortlist")
        if got and got.get("quantity") != 30:
            bad.append("mitte 30 did not come through as a quantity of 30")
        if got and got.get("directions_read") != "1 tab nocte":
            bad.append("the dose line was not carried through as written")

        # 2. A MEDICINE THIS SHOP DOES NOT STOCK IS SAID, NOT DROPPED.
        missing = by_words.get("Rosuvastatin 20mg tabs")
        if missing is None:
            bad.append("a line whose medicine is not stocked was dropped "
                       "entirely, so the script silently lost a medicine")
        else:
            if missing.get("product_id") is not None:
                bad.append("a medicine this pharmacy does not stock was "
                           "matched to something anyway")
            if not (missing.get("medicine_read") or "").strip():
                bad.append("a line that could not be matched came back with "
                           "nothing to show, so it renders the same as an "
                           "empty row")

        # 3. AN ID NOBODY OFFERED IS A GUESS. This is the one that dispenses
        #    the wrong medicine if it is wrong.
        invented = by_words.get("Amoxicillin 500mg caps")
        if invented is None:
            bad.append("a line carrying an id that was never offered was "
                       "dropped rather than kept with its words")
        elif invented.get("product_id") is not None:
            name = invented.get("product_name") or invented["product_id"]
            bad.append("a product id the reading was never shown was accepted "
                       f"({name}), so a medicine can be dispensed against a "
                       "line that does not name it")

        # 4. A NONSENSE QUANTITY IS NOT A QUANTITY.
        silly = by_words.get("Amlodipine 10mg tabs")
        if silly and silly.get("quantity") is not None:
            bad.append(f"a quantity of {silly['quantity']} was accepted")

        # 5. THE MODEL FAILING KEEPS THE WORDS AND SAYS WHY.
        def refuse(system, user, **kw):
            raise RuntimeError("no key configured")

        prescription_read.ai_service.ask_json = refuse
        try:
            broken = prescription_read.parse(db, PAPER)
        finally:
            prescription_read.ai_service.ask_json = was
        if not (broken.get("trouble") or "").strip():
            bad.append("a reading whose structuring failed said nothing about "
                       "it, so the console shows empty fields that look like "
                       "an empty script")
        if broken.get("lines"):
            bad.append("lines appeared out of a reading that failed")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a medicine read off a photograph is matched to a catalogue "
              "row the reading was actually offered, or it is left unmatched "
              "with the words that were read; an id nobody offered and a "
              "nonsense quantity are both thrown away; and a reading that "
              "could not be structured keeps its words and says why")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about what a photograph may propose\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Accept whatever id the model returned, which is the obvious shortcut.

    It passes every happy case: the four stocked medicines match, the
    quantities come through, and the screen looks right. What it also does is
    hand over a product the reading was never shown - which on a line reading
    "Amoxicillin" can be warfarin.
    """
    target = ROOT / "backend" / "app" / "services" / "prescription_read.py"
    src = target.read_text(encoding="utf-8")
    anchor = ("        product = allowed.get(product_id) "
              "if isinstance(product_id, int) else None")
    if anchor not in src:
        print("FAIL  could not plant: `parse` no longer checks a product id "
              "against the shortlist where this guard expects, so plant mode "
              "is testing nothing")
        return 1
    broken = src.replace(
        anchor,
        "        from ..models import Product as _P\n"
        "        product = (db.get(_P, product_id)\n"
        "                   if isinstance(product_id, int) else None)", 1)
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
        print("ok  planted fault caught: a product id the reading was never "
              "offered was accepted")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
