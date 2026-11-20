"""What to put in the directions box when a product is chosen.

THE PROBLEM THIS SOLVES

A dispenser types directions on every line of every script. Most of those
directions are the same words they typed yesterday for the same medicine. On
this pharmacy's own data, amitriptyline carries "one daily" on 134 of its 184
lines and amlodipine on 66 of 120 — the typing is real work and almost all of
it is repetition.

WHERE THE ANSWER COMES FROM, IN ORDER

  1. What the prescriber wrote. Never overridden, never second-guessed: the
     script says what the script says, and a system that quietly replaces a
     prescriber's instruction is one that will one day replace a deliberate
     one.
  2. What this pharmacy has pinned for that product. A pharmacist deciding
     the wording beats a tally of what has been typed.
  3. What this pharmacy actually types. Read off its own history, counted, and
     offered with the count visible.
  4. A standard direction shipped with the software, for a product this
     pharmacy has never dispensed.

AND IT IS A SUGGESTION, NOT AN ANSWER

Measured on this pharmacy's data: metformin and gliclazide, both tablets, have
"inject as instructed, keep refrigerated" as their commonest direction. Putting
that on a label is a dispensing error with a pharmacist's name on it. So:

  * the box is filled, and is a normal editable box — nothing is committed by
    suggesting it;
  * the count is shown, so "134 of 184 times" and "2 of 3 times" do not look
    alike;
  * a suggestion that contradicts the product's own dosage form is withheld
    and the reason said, because a tablet that says inject is not a wording
    preference, it is wrong.

WHAT THIS DELIBERATELY DOES NOT DO

It does not calculate a dose. Nothing here multiplies a weight by a milligram
figure or decides a paediatric quantity: those need the prescriber's intent and
the patient in front of somebody, and a system that guesses them is a system
that will eventually guess one badly.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..models import PrescriptionItem, Product, ProductDirection

#: How many times a wording must have been used before it is worth offering.
#:
#: Twice is a coincidence. Three times is a habit, and the count is shown
#: anyway so a dispenser can weigh a thin one themselves.
ENOUGH = 3

#: What share of a product's lines the commonest wording must hold.
#:
#: Below this the pharmacy does not have one way of saying it, and picking the
#: plurality would be inventing a convention rather than following one.
DOMINANT = 0.5

#: A word in a direction, and the forms it cannot possibly be describing.
#:
#: BOTH WAYS ROUND, which the first version of this got wrong and the data
#: caught. It looked only for "inject" against a tablet, so it stopped
#: metformin being injected and happily offered "Take ONE or TWO tablets every
#: four to six hours" for PARACETAMOL 10MG/ML 100ML INJ — a direction telling
#: somebody to swallow an ampoule. One of those is a wrong word on a label; the
#: other is the same error pointing the other way, and a check that only looks
#: one way is a check that misses half of them.
#:
#: Deliberately narrow. It is not trying to validate English, only to catch a
#: direction describing a route the product cannot take.
ROUTE_WORDS = {
    # Said of a medicine that is swallowed.
    "tablet": ("injection", "ampoule", "vial", "cream", "ointment", "lotion",
               "drops", "spray", "pessary", "suppository", "gel"),
    "tablets": ("injection", "ampoule", "vial", "cream", "ointment", "lotion",
                "drops", "spray", "pessary", "suppository", "gel"),
    "capsule": ("injection", "ampoule", "vial", "cream", "ointment", "lotion",
                "drops", "spray", "pessary", "suppository", "gel"),
    "capsules": ("injection", "ampoule", "vial", "cream", "ointment", "lotion",
                 "drops", "spray", "pessary", "suppository", "gel"),
    "swallow": ("injection", "ampoule", "vial", "cream", "ointment", "lotion",
                "drops", "spray"),
    "by mouth": ("injection", "ampoule", "vial", "cream", "ointment"),
    # Said of a medicine that is not.
    "inject": ("tablet", "capsule", "syrup", "suspension", "mixture",
               "lozenge", "sachet", "linctus"),
    "apply": ("tablet", "capsule", "injection", "ampoule", "vial"),
    "rub": ("tablet", "capsule", "injection", "ampoule", "vial"),
}


@dataclass
class Suggestion:
    """A direction worth offering, and everything needed to judge it."""
    directions: str = ""
    #: prescriber | house | learned | reference | none
    source: str = "none"
    #: What to say on screen about where it came from.
    says: str = ""
    #: How many lines carried it, and out of how many. Zero where it was not
    #: counted — a pinned wording is not a tally.
    used: int = 0
    of: int = 0
    #: Something the dispenser should know before accepting it.
    caution: str = ""
    #: Why nothing is being offered, where that is the answer.
    withheld: str = ""

    def as_dict(self) -> dict:
        # CAPITALS ON THE WAY OUT. A direction offered for a medicine is one a
        # dispenser accepts with a keystroke, so it lands in the field and
        # then on the box - and `sig.shown` is the one rule for how a stored
        # direction reads. Asked for from the counter: "all direction
        # inclsuing the ones in the codes page and in the dropdown and ones
        # that are autofilled per medicine, they should all be in capital
        # letters inluding when they do on the label". The archive holds
        # whatever case it was written in, which is exactly why this is
        # applied where it is READ.
        from . import sig
        return {
            "directions": sig.shown(self.directions), "source": self.source,
            "says": self.says, "used": self.used, "of": self.of,
            "caution": self.caution, "withheld": self.withheld,
        }


def _contradicts_form(said: str, product: Product) -> str:
    """Whether a direction says something the product's form cannot do."""
    form = form_of(product)
    if not form:
        return ""
    # Word boundaries, so "tablet" does not fire on "tabletop" and — more to
    # the point — "inject" fires on "injected" and "injection".
    lowered = f" {' '.join(said.lower().replace('.', ' ').replace(',', ' ').split())} "
    for word, forms in ROUTE_WORDS.items():
        if f" {word}" not in lowered:
            continue
        if any(f in form for f in forms):
            article = "an" if form[:1] in "aeiou" else "a"
            return (f"The wording says \"{word}\" and this is {article} "
                    f"{form}. That "
                    f"is not a difference of phrasing — it describes a route "
                    f"this medicine cannot take — so it is not offered.")
    return ""


def _learned(db: Session, product: Product) -> Suggestion:
    """The wording this pharmacy actually uses, read off its own history."""
    rows = (db.query(PrescriptionItem.dosage_instructions)
            .filter(PrescriptionItem.product_id == product.id)
            .filter(PrescriptionItem.dosage_instructions.isnot(None))
            .filter(PrescriptionItem.dosage_instructions != "")
            .limit(2000).all())
    if not rows:
        return Suggestion()

    # Counted on the words rather than the keystrokes: "One Daily." and
    # "one daily" are the same instruction and should not split the vote.
    tally = collections.Counter(
        " ".join((said or "").strip().lower().split()) for (said,) in rows)
    said, used = tally.most_common(1)[0]
    total = sum(tally.values())
    if used < ENOUGH or used / total < DOMINANT:
        return Suggestion(
            withheld=(f"This pharmacy has written {len(tally)} different "
                      f"directions for {product.name} and none of them is the "
                      f"usual one, so there is nothing to suggest."))

    wrong = _contradicts_form(said, product)
    if wrong:
        return Suggestion(withheld=wrong)

    # Given back in the casing it was most often written in, rather than the
    # lowercase the counting used.
    original = collections.Counter(
        (s or "").strip() for (s,) in rows
        if " ".join((s or "").strip().lower().split()) == said)
    return Suggestion(
        directions=original.most_common(1)[0][0],
        source="learned", used=used, of=total,
        says=(f"What this pharmacy usually writes for {product.name}, "
              f"used {used} of the last {total} times."))


def suggest(db: Session, product_id: int, *,
            prescribed: str = "") -> Suggestion:
    """What to put in the directions box, and why.

    `prescribed` is whatever the script already says. Given, it wins outright
    and nothing else is consulted — a system that quietly replaces a
    prescriber's instruction is one that will one day replace a deliberate one.
    """
    if (prescribed or "").strip():
        return Suggestion(
            directions=prescribed.strip(), source="prescriber",
            says="What the prescriber wrote. Nothing has been changed.")

    product = db.get(Product, product_id)
    if product is None:
        return Suggestion(withheld="There is no product with that number.")

    pinned = (db.query(ProductDirection)
              .filter(ProductDirection.product_id == product_id)
              .order_by(ProductDirection.id.desc()).first())
    if pinned is not None:
        return Suggestion(
            directions=pinned.directions, source=pinned.source,
            caution=pinned.caution or "",
            says=("Set for this product by the pharmacy."
                  if pinned.source == "house" else
                  "A standard direction. Check it against the script and the "
                  "patient before accepting it."))

    learned = _learned(db, product)
    if learned.directions:
        return learned

    # AFTER THE PHARMACY'S OWN WORDING, NEVER BEFORE IT. A standard direction
    # is the right answer for a medicine this counter has never handed over
    # and the wrong one for a medicine it hands over daily in its own words.
    reference = _reference(product)
    if reference.directions:
        return reference

    if learned.withheld:
        return learned
    if reference.withheld:
        return reference
    return Suggestion(
        withheld=f"{product.name} has not been dispensed here before and is "
                 f"not one of the medicines a standard direction is known "
                 f"for, so there is nothing to go on.")


# ---------------------------------------------------------------------------
# WHAT A MEDICINE IS USUALLY TAKEN AS, WHERE THIS PHARMACY HAS NO HISTORY
# ---------------------------------------------------------------------------
#
# Read off published patient-facing guidance rather than written from memory:
# the NHS medicines pages for the chronic medicines, the manufacturers' patient
# leaflets on medicines.org.uk for the analgesics and the antibiotic. The
# wording here is the patient-facing instruction, not the prescribing dose —
# "one capsule each morning" is what goes on a label; "20 to 40mg daily" is
# what goes in a textbook.
#
# THREE THINGS THIS IS NOT.
#
# It is not a prescribing decision. Every one of these is offered only when the
# script itself says nothing, is marked on screen as a standard direction to
# check, and is overridden by anything the prescriber wrote.
#
# It is not a paediatric dose. Children are dosed by weight and by age and
# nothing here attempts it; a product given to a child needs the prescriber's
# instruction, and the caution says so where the medicine is commonly given to
# one.
#
# It is not a substitute for the pharmacist. The dispenser reads it, and the
# pharmacy can pin its own wording over any of it, which is what `house` is.
#
# Keyed on the molecule, because this catalogue is trade names: "OMEPRAZOLE
# (OMICAP) 20MG CAPS" and "ESOMEPRAZOLE 40MG ( CP ) TABS" are both on the
# shelf and only one of them is omeprazole.
REFERENCE: dict[str, tuple[str, str]] = {
    "paracetamol": (
        "Take ONE or TWO tablets every four to six hours when needed.",
        "Not more than eight tablets in twenty-four hours. Leave at least four "
        "hours between doses, and see a doctor if it is still needed after "
        "three days."),
    "ibuprofen": (
        "Take ONE tablet three times a day, with or just after food.",
        "With food, because it can irritate the stomach. Not for somebody with "
        "a stomach ulcer, or in late pregnancy."),
    "amoxicillin": (
        "Take ONE capsule three times a day.",
        "Finish the whole course even once the patient feels better."),
    "omeprazole": (
        "Take ONE capsule each morning.",
        "Usually before food. Swallow whole."),
    "esomeprazole": (
        "Take ONE tablet each morning.",
        "Usually before food. Swallow whole."),
    "amlodipine": (
        "Take ONE tablet each morning.",
        "At the same time each day. Ankle swelling is common and worth "
        "mentioning to the prescriber."),
    "metformin": (
        "Take ONE tablet twice a day, with food.",
        "With meals, which reduces the stomach upset. Never injected — this is "
        "a tablet."),
    "prednisolone": (
        "Take the tablets together each morning, after breakfast.",
        "After food. Do not stop suddenly on a long course without asking the "
        "prescriber."),
    "aspirin": (
        "Take ONE tablet each morning, with or after food.",
        "The low dose is for the heart, not for pain. With food."),
    "atorvastatin": (
        "Take ONE tablet at night.",
        "At night, when the body makes most of its cholesterol."),
    "rosuvastatin": (
        "Take ONE tablet at night.",
        "At night, when the body makes most of its cholesterol."),
    "losartan": ("Take ONE tablet each morning.", "At the same time each day."),
    "enalapril": ("Take ONE tablet each morning.", "At the same time each day."),
    "bisoprolol": (
        "Take ONE tablet each morning.",
        "Do not stop suddenly without asking the prescriber."),
    "levonorgestrel": (
        "Take the tablet as soon as possible, and within seventy-two hours.",
        "The sooner it is taken the better it works. If the patient is sick "
        "within three hours, another tablet is needed."),
    "cetirizine": ("Take ONE tablet at night.", "May cause drowsiness."),
    "loratadine": ("Take ONE tablet each morning.", ""),
    "ceftriaxone": (
        "To be given by injection by a nurse or doctor.",
        "Not for the patient to take at home."),
}

#: What a product's name says it is, where nobody filled the form in.
#:
#: On this pharmacy's catalogue the column is set on 234 products out of
#: 16,780 — and the NAME says it on about four thousand more. "OMEPRAZOLE
#: (OMICAP) 20MG CAPS" is a capsule whatever the column is. Reading it costs
#: nothing and is what makes the route check below work at all.
FORM_WORDS = [
    ("linctus", "linctus"), ("suspension", "suspension"), ("susp", "suspension"),
    ("injection", "injection"), ("inj", "injection"), ("ampoule", "ampoule"),
    ("vial", "vial"), ("tablet", "tablet"), ("tabs", "tablet"),
    ("tab", "tablet"), ("capsule", "capsule"), ("caps", "capsule"),
    ("syrup", "syrup"), ("cream", "cream"), ("ointment", "ointment"),
    ("oint", "ointment"), ("drops", "drops"), ("spray", "spray"),
    ("sachet", "sachet"), ("lotion", "lotion"), ("pessary", "pessary"),
    ("suppository", "suppository"), ("supp", "suppository"), ("gel", "gel"),
]


def form_of(product: Product) -> str:
    """The product's form, from the column or from its own name."""
    said = (product.dosage_form or "").strip().lower()
    if said:
        return said
    name = (product.name or "").lower()
    for mark, form in FORM_WORDS:
        if mark in name:
            return form
    return ""


def _reference(product: Product) -> Suggestion:
    """A standard direction, where the molecule is one this knows."""
    name = (product.name or "").lower()
    for molecule, (said, caution) in REFERENCE.items():
        if molecule not in name:
            continue
        wrong = _contradicts_form(said, product)
        if wrong:
            return Suggestion(withheld=wrong)
        return Suggestion(
            directions=said, source="reference", caution=caution,
            says=("A standard adult direction, not this pharmacy's own. Check "
                  "it against the script and the patient before accepting it."))
    return Suggestion()
