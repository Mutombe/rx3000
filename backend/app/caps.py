"""Names are stored in capitals, wherever they come from.

WHY THIS IS A FLUSH HOOK AND NOT A RULE IN THE FORMS.

The ask was that product names, patient names, prescriber names and medical
aid names are in capitals "everywhere in the software". The obvious answer is
to uppercase them in the input fields, and the obvious answer is wrong on its
own: this product writes names from the dispensary console, the patient
modal, the stock screens, the supplier screens, eleven importers, the phone,
the funder's own lookup replies and a dozen scripts. A rule in the forms
covers the forms, and the first spreadsheet somebody loads puts mixed case
straight back.

So the rule lives where every one of those paths has to pass: the session's
`before_flush`. Type it, import it, let the funder answer with it - it is in
capitals by the time it is a row. The forms uppercase as you type as well,
but as a courtesy so the screen agrees with what will be saved, never as the
thing that makes it true.

WHAT IS NOT IN HERE, AND WHY.

- **Emails.** The local part of an address is case-sensitive by the standard
  and uppercasing one can stop mail arriving.
- **Codes, numbers and references** - NAPPI, barcodes, stock codes, AHFoZ
  and practice numbers, membership numbers. They are already upper or
  numeric, and the ones that are not are somebody else's identifier, which
  we echo back exactly as it was given.
- **Strengths and pack sizes.** "500mg" is not "500MG": mg, ml, mcg and IU
  are SI symbols where case carries meaning, and a milli- that becomes a
  mega- is the kind of mistake this product exists to prevent.
- **Anything hashed, and any free clinical note.**

Extending it is one line in NAMES below, and the sweep picks it up with no
other change.
"""

from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.orm import Session

#: The columns that hold a name, by model. Everything here is a name a human
#: reads off a label, a statement or a claim - not an identifier, not a
#: measurement, not a note.
NAMES: dict[str, tuple[str, ...]] = {
    # `category` IS NOT IN HERE AND MUST NOT BE. It reads like a name and is
    # really a discriminator: `product.category == "airtime"` decides whether
    # something is stock at all, and appears in seven places across the till,
    # the scanner, receiving and stock; `== "medicine"` gates what the
    # dispensing console will offer. Uppercasing it makes every one of those
    # comparisons quietly False - airtime becomes ordinary stock, and nothing
    # on any screen looks wrong. Caught by grepping for the comparison before
    # shipping, not by anything failing.
    "Product": ("name", "active_ingredient", "manufacturer", "dosage_form"),
    "Patient": ("first_name", "last_name"),
    "Doctor": ("name", "speciality"),
    "MedicalAid": ("name",),
    "Funder": ("name",),
    "Company": ("name",),
    "Supplier": ("name", "contact_person"),
}


def upper(value):
    """Capitals, with the spacing tidied, leaving anything else alone.

    Returns the value UNTOUCHED unless it is a string that would actually
    change. Handing back a new equal string on every flush would mark clean
    rows dirty and turn a quiet save into an UPDATE on every name in the
    session.
    """
    if not isinstance(value, str):
        return value
    # A name typed with a stray double space or a trailing one is the same
    # name; it only looks like two different customers on a report.
    tidy = " ".join(value.split()).upper()
    return tidy if tidy != value else value


def stamp(session: Session) -> None:
    """Put every name on this session into capitals before it is written."""

    @event.listens_for(session, "before_flush")
    def _caps(sess, flush_context, instances) -> None:
        # Updates as well as inserts: a name edited on a screen that has not
        # been taught the rule must still land in capitals, and that is
        # exactly the path a rule living in the forms would miss.
        for row in list(sess.new) + list(sess.dirty):
            fields = NAMES.get(type(row).__name__)
            if not fields:
                continue
            for field in fields:
                try:
                    was = getattr(row, field)
                except Exception:        # an unloaded or absent attribute
                    continue
                now = upper(was)
                if now is not was:
                    setattr(row, field, now)
