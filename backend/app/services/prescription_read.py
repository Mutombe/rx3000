"""Turning the words off a photographed script into a proposal.

THE ONE RULE EVERYTHING HERE FOLLOWS FROM

A photograph is a proposal, never an answer. What comes out of this module
fills a dispenser's console the way a colleague reading the script aloud would:
fast, usually right, and visibly somebody else's reading until a pharmacist has
looked at it. Nothing in here writes to a script, a claim or a patient record.

WHAT THE MODEL IS FOR, AND WHAT IT IS NOT TRUSTED WITH

The model reads. It is handed the OCR text and a shortlist of this pharmacy's
own catalogue, and it returns which words are the patient, which are the
prescriber, and which line is which medicine. It is NOT trusted to decide who
the patient is or who the doctor is: those two matches happen in Python below,
against the database, by rules that can be read and tested. A prompt is not
where a safety rule belongs.

  * A medicine is a `product_id` from the shortlist, or nothing. Never a name
    the station then has to guess at - dispensing the wrong strength is the
    worst possible outcome of a convenience.
  * A patient is selected only on a UNIQUE name AND date of birth. Anything
    less is candidates. RX261100057 was dispensed under the wrong patient's
    name once already, and it was not a photograph that did it.
  * A prescriber is matched on AHFoZ number first, then on a unique name.

EVERY FIELD CARRIES WHAT WAS READ

Beside every match is the text it was matched from, and where there was no
match the text is still there. A line whose medicine the catalogue could not
place must not render identically to an empty line: the dispenser needs to see
"Amlodipine 5mg" greyed out so they can search for it, not a blank row.

ONE MODEL CALL, NOT TWO

The candidate shortlist is built here, in SQL, off the words in the OCR text.
It would be tidier to ask the model what the medicines are and then look them
up, and it would also double the wait a dispenser stands through. One call,
with the catalogue already in it.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import tenancy
from ..models import Doctor, Patient, Product
from . import ai_service, medicine_index

log = logging.getLogger(__name__)

#: How many catalogue rows the model is shown. A seven line script where each
#: line puts forward eight rows of its own wants more than eighty places, and
#: the letterhead, the patient and the date all put rows forward too; at
#: eighty, real scripts were having their last medicines squeezed out. A
#: catalogue row costs about sixty characters, so this is some seven thousand
#: - cheap beside a photograph.
MAX_CANDIDATES = 120

#: Words too short or too common to look a medicine up by. Without this, "mg"
#: and "tabs" match the entire catalogue and the shortlist is noise.
NOISE = {
    "the", "and", "for", "with", "tab", "tabs", "tablet", "tablets", "cap",
    "caps", "capsule", "capsules", "mane", "nocte", "bd", "tds", "qid", "prn",
    "stat", "mitte", "take", "daily", "twice", "three", "times", "day", "days",
    "night", "morning", "oral", "orally", "dose", "doses", "food", "water",
    "pharmacy", "medical", "centre", "center", "clinic", "hospital", "doctor",
    "patient", "name", "date", "birth", "signed", "signature", "address",
    "phone", "cell", "number", "scheme", "member", "membership", "dependant",
    "dependent", "ahfoz", "mbchb", "repeat", "repeats", "diagnosis", "icd",
    "sig", "rx", "script", "prescription", "qty", "quantity", "each", "weeks",
    "week", "month", "months", "hourly", "hours", "needed", "required",
}


def _words(text: str) -> list[str]:
    """The words worth looking a medicine up by, longest first.

    Longest first because "amlodipine" finds the right shelf and "5mg" finds
    half of it, and the shortlist is capped.
    """
    seen: dict[str, None] = {}
    for raw in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text):
        word = raw.lower().strip("-")
        if len(word) < 4 or word in NOISE:
            continue
        seen.setdefault(word, None)
    return sorted(seen, key=len, reverse=True)


def candidates(db: Session, text: str) -> list[Product]:
    """This pharmacy's own rows that any line on the paper could be about.

    Scoped to the pharmacy in force, so a capture at one branch is never
    offered another pharmacy's catalogue.

    THIS USED TO BE `name ILIKE '%word%'`, and a substring match is a
    promise that the camera read every letter. Vision reads AMOXYCILLIN, the
    shelf says AMOXICILLIN, and the right row was not in the shortlist at
    all - after which the model refuses, correctly, and the suggestion beside
    the refusal ranks the same list that never held the answer. The lookup
    now goes through `medicine_index`, which also knows what a dose is and
    that the bracketed half of a name is the same medicine under its other
    name.

    The old query also ORed `active_ingredient ILIKE …` into every lookup.
    That column is empty on all 2,940 medicines at the pharmacy running this,
    so half of every scan was work that could not match anything.
    """
    shop = tenancy.current_pharmacy_id()
    if not shop:
        return []
    return medicine_index.look_up(db, shop, text, MAX_CANDIDATES)


def _catalogue_lines(rows: list[Product]) -> str:
    out = []
    for row in rows:
        bits = [row.name or ""]
        # The strength as the catalogue really carries it. Reading `strength`
        # alone told the model nothing on 2,932 of 2,940 rows, so it was
        # being asked to tell two strengths apart with neither of them shown.
        said = medicine_index.strength_of(row)
        if said and said.lower() not in (row.name or "").lower():
            bits.append(said)
        if row.dosage_form:
            bits.append(row.dosage_form)
        if row.pack_size:
            bits.append(f"pack of {row.pack_size}")
        out.append(f"{row.id}: " + " | ".join(b for b in bits if b))
    return "\n".join(out)


# SHORT KEYS, AND EVERY EMPTY FIELD LEFT OUT.
#
# Not golf. A dispenser is standing at a counter waiting for this, and the
# answer comes back at about twenty-five tokens a second - so the length of
# the JSON IS the wait. Measured on a real script: the long-keyed version
# with every empty field spelled out ran to a hundred tokens and took 4.2
# seconds; the same answer written this way is under half that.
#
# A prescription is mostly absent fields. This one had a name, an AHFoZ
# number and one medicine, and eight of its fields were empty strings the
# model had to type out before the console could draw anything.
#
#   p  patient      n name, d date of birth, m membership, s scheme
#   r  prescriber   n name, a AHFoZ number
#
# The practice name is deliberately NOT asked for. Nothing matches on it and
# no screen shows it, and "SAMUEL LEON PHYSICIANS CONSORTIUM" is ten tokens -
# half a second of a dispenser's wait - to produce a field that is read by
# nobody.
#   d  date on the script
#   l  lines        m medicine as written, i product id, q quantity as
#                   written, n quantity as a number, s directions, x diagnosis
SYSTEM = """You read photographed prescriptions from a Zimbabwean pharmacy and \
return JSON. You do not diagnose, advise or comment.

Return ONLY a JSON object, no prose and no code fence:

{"p":{"n":"patient name","d":"date of birth","m":"membership number",
      "s":"scheme"},
 "r":{"n":"prescriber name","a":"AHFoZ number"},
 "d":"date on the script",
 "l":[{"m":"medicine as written","i":catalogue id or null,
       "q":"quantity as written","n":quantity as a number,
       "s":"directions as written","x":"diagnosis as written"}]}

Rules:
- LEAVE OUT any field that is not on the paper. Do not write "" and do not
  write null for it - omit the key. Omit "p", "r" or "l" entirely if there is
  nothing of them on the paper.
- Copy what is written. Do not correct spelling, expand abbreviations or
  invent anything.
- "i" MUST be an id from the catalogue you are given, or omitted. Never guess
  an id, and never pick a different strength or form from the one written:
  5mg is not 10mg, and tablets are not a suspension. If the strength written
  is genuinely not in the catalogue, omit "i" and keep "m" as written.
- The text came off a camera, so a strength is often mis-rendered: 40M5 and
  40MC are 40mg, 1Omg is 10mg, 5OO is 500. Read what the writing plainly
  means and match on that. This is about the SAME number badly transcribed -
  it is never a licence to match a different one.
- "n" only where the paper plainly says how many (mitte 30, x 60, #21).
- Dates stay in the format on the paper.
- One object in "l" per prescribed medicine, in the order they appear."""


def _model_read(text: str, catalogue: str) -> dict:
    user = (
        "CATALOGUE (id: name | strength | form | pack)\n"
        f"{catalogue or '(no catalogue rows matched any word on this script)'}"
        "\n\nPRESCRIPTION, as read off the photograph by OCR. It may contain "
        "OCR mistakes and the line order may be imperfect.\n\n"
        f"{text}")
    # THINKING STAYS ON, AND IT IS MOST OF THE DISPENSER'S WAIT.
    #
    # Measured, because the wait is real: the model returns ~1,400 output
    # tokens of thinking to produce about 150 characters of JSON, and
    # `ask_json` throws the thinking away - it keeps only the text block. So
    # roughly five seconds of every capture is reasoning nobody reads.
    # Turning it off took one script from 6,235ms to 1,007ms.
    #
    # IT IS STILL ON BECAUSE THE GUARD SAID NO.
    #
    # `qa/a-capture-reads-the-same-without-thinking.py` re-read every capture
    # on file both ways. On seven of eight the matched medicine was
    # identical. On the eighth, thinking-off matched two medicines where
    # thinking-on matched none - and the same guard, run thinking-on against
    # thinking-on, matched identically on eight of eight. So the model is
    # stable on this field between identical calls, which means that eighth
    # script is the thinking's doing and not the weather.
    #
    # Two medicines proposed where the careful reading proposed none is
    # exactly the trade this product does not make. `basketText.ts`:
    # dispensing the wrong strength is the worst possible outcome of a
    # convenience. Five seconds is cheaper.
    #
    # Worth trying next, and not tried yet: a LIMITED thinking budget rather
    # than none, which may buy most of the speed without changing the
    # answer. The guard above is how that would be decided.
    said = ai_service.ask_json(SYSTEM, user).strip()
    # A model told not to use a code fence sometimes uses one anyway, and
    # dying on a backtick after the reading already succeeded would be a silly
    # way to lose a capture.
    if said.startswith("```"):
        said = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", said).strip()
    start, end = said.find("{"), said.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("the reading did not come back as JSON")
    return _unpack(json.loads(said[start:end + 1]))


def _unpack(said: dict) -> dict:
    """The short keys back into names, with every absent field spelled out.

    The compact shape exists to keep the wait down and goes no further than
    this function: everything below works in full words, because a field
    called `x` is a field somebody will misread in six months. Absent keys
    become empty strings here, so no caller has to know which the model chose
    to leave out.
    """
    def text(holder: dict, key: str) -> str:
        got = holder.get(key)
        return got.strip() if isinstance(got, str) else ""

    patient = said.get("p") if isinstance(said.get("p"), dict) else {}
    prescriber = said.get("r") if isinstance(said.get("r"), dict) else {}
    lines = []
    for raw in (said.get("l") or []):
        if not isinstance(raw, dict):
            continue
        lines.append({
            "medicine_read": text(raw, "m"),
            "product_id": raw.get("i"),
            "quantity_read": text(raw, "q"),
            "quantity": raw.get("n"),
            "directions_read": text(raw, "s"),
            "diagnosis_read": text(raw, "x"),
        })
    return {
        "patient": {"name_read": text(patient, "n"),
                    "dob_read": text(patient, "d"),
                    "membership_read": text(patient, "m"),
                    "scheme_read": text(patient, "s")},
        "prescriber": {"name_read": text(prescriber, "n"),
                       "ahfoz_read": text(prescriber, "a"),
                       "practice_read": ""},
        "date_read": text(said, "d"),
        "lines": lines,
    }


# ---------------------------------------------------------------------------
# The two matches that are not the model's to make
# ---------------------------------------------------------------------------

def _dates(said: str) -> list[date]:
    """Every date a written date could mean, most likely first.

    Day first, because a Zimbabwean script is written day first and a system
    that silently reads 03/04 as the third of April has moved a child's
    birthday by a month.
    """
    said = (said or "").strip()
    if not said:
        return []
    out: list[date] = []
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d",
                "%d %B %Y", "%d %b %Y", "%m/%d/%Y"):
        try:
            got = datetime.strptime(said, fmt).date()
        except ValueError:
            continue
        if got not in out:
            out.append(got)
    return out


def _name_parts(said: str) -> list[str]:
    bits = [b for b in re.split(r"[^A-Za-z'\-]+", said or "") if len(b) > 1]
    return [b for b in bits if b.lower() not in
            ("mr", "mrs", "ms", "miss", "dr", "master", "prof")]


def match_patient(db: Session, read: dict) -> tuple[int | None, list[dict], str]:
    """Who the paper is about: one id where it is beyond doubt, else candidates.

    BEYOND DOUBT MEANS NAME **AND** DATE OF BIRTH, AND ONE ROW.

    Two sisters on one medical aid share a surname, a scheme and an address,
    and a pharmacy that serves a family serves them both. A name on its own is
    not an identification, and this product has already dispensed a script
    under the wrong patient's name. So a single name match returns a
    CANDIDATE, not a selection, and the dispenser taps the person in front of
    them.
    """
    name = (read.get("name_read") or "").strip()
    parts = _name_parts(name)
    if not parts:
        return None, [], ""
    tests = []
    for part in parts:
        like = f"%{part}%"
        tests.append(func.lower(Patient.first_name).ilike(like.lower()))
        tests.append(func.lower(Patient.last_name).ilike(like.lower()))
    rows = (db.query(Patient).filter(or_(*tests))
            .order_by(Patient.last_name, Patient.first_name).limit(25).all())

    # A row only counts as a name match if it answers on at least as many of
    # the written parts as the paper gave, up to two: "Nomsa Khumalo" must
    # match both, or it is somebody else called Nomsa.
    want = min(len(parts), 2)

    def hits(row: Patient) -> int:
        whole = f"{row.first_name or ''} {row.last_name or ''}".lower()
        return sum(1 for p in parts if p.lower() in whole)

    by_name = [r for r in rows if hits(r) >= want]
    # A SURNAME MISREAD BY ONE LETTER MUST NOT EMPTY THE LIST.
    #
    # Measured on a real script: a handwritten "Chiukanga" came back off the
    # camera as "Chintanga". Requiring both parts then matched nobody, and the
    # console showed no candidates at all - for a patient who is on file, in
    # front of the dispenser, with her first name read perfectly. An empty
    # list reads as "this person is not registered", which was false and is
    # the worst thing a wrong answer can be.
    #
    # So where both parts find nobody, one part is enough to be OFFERED.
    # Nothing here selects anybody either way: this widens the list a
    # dispenser taps from, and the rule that a selection needs a name AND a
    # date of birth is untouched below.
    if not by_name and want > 1:
        by_name = [r for r in rows if hits(r) >= 1]
    wanted = _dates(read.get("dob_read") or "")
    on_dob = [r for r in by_name
              if r.date_of_birth and r.date_of_birth in wanted]

    def shown(row: Patient) -> dict:
        return {"id": row.id,
                "name": f"{row.first_name or ''} {row.last_name or ''}".strip(),
                "date_of_birth": (row.date_of_birth.isoformat()
                                  if row.date_of_birth else None),
                "medical_aid_number": row.medical_aid_number or "",
                "phone": row.phone or ""}

    if len(on_dob) == 1:
        return on_dob[0].id, [shown(on_dob[0])], "name and date of birth"
    if on_dob:
        return None, [shown(r) for r in on_dob], "name and date of birth"
    if by_name:
        why = ("name only, because no date of birth was read off the script"
               if not wanted else
               "name only, because no file shows that date of birth")
        return None, [shown(r) for r in by_name[:8]], why
    return None, [], ""


def _just_the_number(said: str) -> str:
    """The registration number out of whatever was written around it.

    "AHFOZ 102100", "AHFoZ No: 102100" and "102100" are all the same number,
    and a prescriber's own letterhead prints the label in whichever of those
    it likes. The longest run of digits is the number: a label never contains
    one, and where a line genuinely has two numbers on it the longer is the
    registration rather than a phone extension or a year.
    """
    runs = re.findall(r"\d{3,}", said or "")
    if not runs:
        return ""
    return max(runs, key=len)


def match_prescriber(db: Session, read: dict) -> tuple[int | None, list[dict], str]:
    """The doctor: by AHFoZ number first, because that is the one that is theirs.

    A name is shared and mistyped; an AHFoZ number identifies a prescriber to
    the funder, which is the thing the claim is about to be built on.
    """
    def shown(row: Doctor) -> dict:
        return {"id": row.id, "name": row.name or "",
                "ahfoz_number": row.ahfoz_number or "",
                "practice_number": row.practice_number or ""}

    # THE LABEL COMES WITH THE NUMBER, because it is printed beside it.
    #
    # Measured on a real script: the field came back as "AHFOZ 102100", and
    # stripping only the punctuation left "AHFOZ102100", which matched no
    # doctor. The prescriber was then found by NAME - which worked that day
    # because the name was printed, and would not have on a script where it
    # is signed rather than typed. The number is the thing that identifies a
    # prescriber to the funder, so it is worth digging out of its own label.
    ahfoz = _just_the_number(read.get("ahfoz_read") or "")
    if ahfoz:
        rows = (db.query(Doctor)
                .filter(func.replace(func.replace(Doctor.ahfoz_number, " ", ""),
                                     "-", "") == ahfoz)
                .limit(5).all())
        if len(rows) == 1:
            return rows[0].id, [shown(rows[0])], "AHFoZ number"
        if rows:
            return None, [shown(r) for r in rows], "AHFoZ number"

    parts = _name_parts(read.get("name_read") or "")
    if not parts:
        return None, [], ""
    tests = [func.lower(Doctor.name).ilike(f"%{p.lower()}%") for p in parts]
    rows = db.query(Doctor).filter(or_(*tests)).limit(12).all()
    want = min(len(parts), 2)
    close = [r for r in rows
             if sum(1 for p in parts if p.lower() in (r.name or "").lower())
             >= want]
    if len(close) == 1:
        return close[0].id, [shown(close[0])], "name"
    return None, [shown(r) for r in close[:8]], "name" if close else ""


# ---------------------------------------------------------------------------
# The whole reading
# ---------------------------------------------------------------------------

#: Words that only appear on THIS PROGRAM'S OWN SCREENS, never on a
#: prescription. A phone pointed at the counter's monitor instead of the paper
#: reads back a patient and a medicine - found by photographing the Pay and
#: dispense screen, which came through as "Emmah Muzvidziwa" with a line of
#: amoxycillin and not one word of warning. Nothing else in this module can
#: tell that apart from a script, because as data it IS a script; what gives
#: it away is the furniture around it.
OUR_OWN_SCREEN = (
    "pay & dispense", "pay and dispense", "the bill", "mobile money",
    "not said", "new script", "worklist", "dispense & bill", "shortfall",
    "gross", "settle", "rx5000",
)


def _photograph_of_a_screen(text: str) -> bool:
    low = (text or "").lower()
    return sum(1 for word in OUR_OWN_SCREEN if word in low) >= 3


def _did_you_mean(db: Session, wrote: str, rows: list[Product],
                  limit: int = 3) -> list[dict]:
    """The catalogue rows closest to what was written, best first.

    FOR A LINE THE READING WOULD NOT MATCH, WHICH IS A DIFFERENT THING FROM A
    LINE IT COULD NOT READ. The model is told to take a product id from the
    shortlist or none at all, and to refuse a different strength or form -
    correctly, because 5mg and 10mg of the same tablet sit on the same shelf
    and `dispensing the wrong strength is the worst possible outcome of a
    convenience`. So it refuses often, and the console was left saying "no
    medicine on it could be matched to the catalogue" over a shortlist that
    had the right shelf in it all along.

    It is asked of the WHOLE catalogue rather than of the shortlist the model
    was shown, and that is the point of it. The commonest reason a line is
    refused is that the right row never reached the shortlist, so ranking the
    shortlist again offers the dispenser the same misses in a tidier order.
    The rows come back through `medicine_index`, which is the same scoped
    catalogue by a better route - never a row from another pharmacy, and
    never a name invented here.

    Nothing in it selects. A tap is a decision by a pharmacist; a silent
    match would be this module guessing a strength, which it must never do.
    """
    shop = tenancy.current_pharmacy_id()
    if not shop or not (wrote or "").strip():
        return []
    found = medicine_index.closest(db, shop, wrote, limit=limit)
    if not found:
        # Nothing the index could reach. Fall back to the shortlist the model
        # had, so a pharmacy whose index is cold is not simply told no.
        found = [row for row in rows
                 if set(_words(wrote)) & set(_words(row.name or ""))][:limit]
    return [{"id": row.id, "name": row.name or "",
             # The strength as the catalogue really carries it, which on 2,940
             # of these rows is inside the name rather than in the column.
             "strength": medicine_index.strength_of(row),
             "dosage_form": row.dosage_form or ""}
            for row in found]


def _not_a_prescription(patient: dict, prescriber: dict,
                        lines: list[dict]) -> str:
    """What this photograph is, where it is plainly not a script.

    THE WRONG PHOTOGRAPH IS AN ORDINARY EVENT AT A COUNTER, and it was
    answered with silence. Measured on four of them: a photograph of a person
    is refused by Vision with a sentence, which is right - but an advert came
    back `read`, with every field empty and nothing said, which on screen is
    indistinguishable from a script with nothing on it; a medical aid card
    came back as a patient with no medicines; and a photograph of the PACK
    came back as one dispensable line, 28 of Pantoprazole 40mg, with no
    patient, no prescriber and no warning at all. That last one is the
    dangerous one: the medicine in the dispenser's hand is exactly the
    medicine that fills, so nothing about the screen looks wrong.

    A prescription names a person and it names who prescribed. A photograph
    with medicines on it and neither of those is a pack or a shelf label, and
    saying so costs one sentence. The proposal is still handed over - a
    dispenser who meant to photograph the pack may well want the line - but it
    is handed over labelled.
    """
    has_patient = bool(patient.get("name_read") or patient.get("membership_read"))
    has_prescriber = bool(prescriber.get("name_read")
                          or prescriber.get("ahfoz_read"))
    if not lines and not has_patient and not has_prescriber:
        return ("Nothing on this photograph reads like a prescription. Check "
                "that it is the script itself and not the pack, the card or a "
                "receipt, then photograph it again.")
    if lines and not has_patient and not has_prescriber:
        return ("This photograph has medicines on it but names no patient and "
                "no prescriber, so it may be the pack rather than the script. "
                "Check it against the paper before dispensing.")
    if not lines:
        what = ("a patient's details" if has_patient
                else "a prescriber's details")
        return (f"No medicine could be read off this photograph, only {what}. "
                "If this is the medical aid card rather than the script, the "
                "script still has to be photographed or typed in.")
    return ""


def parse(db: Session, text: str) -> dict:
    """The proposal this photograph makes, as the station will receive it.

    Never raises on a reading that went badly. A capture that could not be
    structured still carries the words off the paper, and the station shows
    them: a dispenser with the text in front of them is better off than one
    told nothing, and far better off than one shown empty fields that look
    like a script with nothing on it.
    """
    rows = candidates(db, text)
    allowed = {r.id: r for r in rows}
    said: dict = {}
    trouble = ""
    try:
        said = _model_read(text, _catalogue_lines(rows))
    except Exception as exc:                                   # noqa: BLE001
        log.warning("A capture could not be structured: %s", exc)
        trouble = ("The words on this script were read, but they could not be "
                   "sorted into fields. Check them against the picture.")

    patient_read = said.get("patient") or {}
    prescriber_read = said.get("prescriber") or {}
    patient_id, patient_options, patient_by = match_patient(db, patient_read)
    doctor_id, doctor_options, doctor_by = match_prescriber(db, prescriber_read)

    lines = []
    for raw in (said.get("lines") or [])[:30]:
        if not isinstance(raw, dict):
            continue
        wrote = (raw.get("medicine_read") or "").strip()
        product_id = raw.get("product_id")
        # A product id the model did not get from the shortlist is a guess,
        # and a guessed medicine is the one thing this must never hand over.
        product = allowed.get(product_id) if isinstance(product_id, int) else None
        quantity = raw.get("quantity")
        if not isinstance(quantity, int) or quantity <= 0 or quantity > 10000:
            quantity = None
        if not wrote and product is None:
            continue
        lines.append({
            "medicine_read": wrote,
            "product_id": product.id if product else None,
            #: Where nothing was matched, what it might have been - as a
            #: question for the counter, never as an answer. Empty on a line
            #: that matched, because there is nothing to ask.
            "options": [] if product else _did_you_mean(db, wrote, rows),
            "product_name": product.name if product else "",
            # Through the index, because the column is empty on nearly every
            # real row and the figure is inside the name. A matched line that
            # shows no strength is a line nobody can check against the paper.
            "strength": (medicine_index.strength_of(product)
                         if product else ""),
            "dosage_form": (product.dosage_form or "") if product else "",
            "quantity": quantity,
            "quantity_read": (raw.get("quantity_read") or "").strip(),
            "directions_read": (raw.get("directions_read") or "").strip(),
            "diagnosis_read": (raw.get("diagnosis_read") or "").strip(),
        })

    # Said only where the structuring itself worked: a reading that could not
    # be sorted into fields has nothing to judge, and "this is not a
    # prescription" on top of "this could not be sorted" would be a second
    # sentence making a claim the first one has already withdrawn.
    #: Day first, decided once, here. `_dates` returns every reading a written
    #: date could have, most likely first.
    reads = _dates(patient_read.get("dob_read") or "")
    born = reads[0] if reads else None

    if not trouble:
        trouble = (
            "This is a photograph of this program's own screen rather than "
            "the prescription. Point the phone at the paper."
            if _photograph_of_a_screen(text)
            else _not_a_prescription(patient_read, prescriber_read, lines))

    return {
        "patient": {
            "id": patient_id,
            "name_read": (patient_read.get("name_read") or "").strip(),
            "dob_read": (patient_read.get("dob_read") or "").strip(),
            #: The same date as `dob_read`, as a date rather than as writing,
            #: so nothing downstream parses "02/04/1969" a second time. Day
            #: first is decided here, once, by `_dates` - a console that read
            #: it again would be a second place for the third of April to
            #: become the fourth of March. Empty where the writing was not a
            #: date this understands, which is a thing to type and not a
            #: thing to guess.
            "dob": born.isoformat() if born else "",
            "membership_read": (patient_read.get("membership_read") or "").strip(),
            "scheme_read": (patient_read.get("scheme_read") or "").strip(),
            "matched_on": patient_by,
            "options": patient_options,
        },
        "prescriber": {
            "id": doctor_id,
            "name_read": (prescriber_read.get("name_read") or "").strip(),
            "ahfoz_read": (prescriber_read.get("ahfoz_read") or "").strip(),
            "practice_read": (prescriber_read.get("practice_read") or "").strip(),
            "matched_on": doctor_by,
            "options": doctor_options,
        },
        "date_read": (said.get("date_read") or "").strip(),
        "lines": lines,
        #: Said in words when the structuring failed, so the station can show
        #: the OCR text and explain why the fields are empty rather than
        #: letting empty fields imply an empty script.
        "trouble": trouble,
        "catalogue_seen": len(rows),
    }
