"""Dosage shorthand, and the label a patient actually reads.

A dispenser types the same directions dozens of times a day. Left to typing,
"one tablet three times a day after food" becomes "1t tds pc" *on the label* —
because the shortcut a dispenser needs and the words a patient needs are the
same field. That is the failure this exists to prevent: the abbreviation lives
in the input, the sentence prints on the box.

THE ONE RULE THIS FILE IS BUILT ON

**No code ever reaches a label.** Every abbreviation here is expanded into plain
words before anything prints. That is not a convenience; it is the whole safety
argument. The Institute for Safe Medication Practices publishes a list of
abbreviations implicated in real dispensing errors, and the reason they are
dangerous is that they are read by somebody other than the person who wrote
them: a patient at home, a nurse on a ward, a locum the next morning. A code
that is expanded at the point of entry is read by nobody but the dispenser who
typed it, three seconds after typing it.

So the codes are chosen for how a Zimbabwean dispenser actually writes, and the
expansions are chosen for how a patient actually reads. Those are two different
vocabularies and this file is the join between them.

WHERE A CODE IS AMBIGUOUS, IT SAYS SO

`od` is the clearest case. In Zimbabwean and South African dispensing practice
it is *omni die*, once a day. In the ophthalmic literature it is *oculus
dexter*, the right eye. Both readings are in daily use in the same building.
This system takes `od` as once a day, because that is what a dispenser here
means nineteen times in twenty, and it does not offer any Latin code for eye
laterality at all — the eyes are typed `r-eye`, `l-eye` and `b-eye`, which
cannot be read as anything else and expand to the words written in full. That
is what ISMP asks for and it costs one hyphen.

The earlier version handled the collision by inventing `od_eye` and `os_eye`.
No dispenser has ever typed an underscore into a directions field, so those
codes were unreachable: the collision was not resolved, only hidden.

SPELLING

Corrected after inspection: `instil` → `instill`. Both are defensible English —
the single `l` is the British form, but pharmacy labelling worldwide, and USP
in particular, uses the double `l`, and a label is not the place to be
interesting about orthography. Where British and American spellings differ
elsewhere (`nebuliser`, not `nebulizer`) the British form is kept, because that
is what Zimbabwean training and the MCAZ's own documents use.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from sqlalchemy import func, or_

from ..models import DosageAbbreviation

#: code, what prints on the label, its origin, category, caution
#:
#: Categories order the book on screen and in the printed sheet: a dispenser
#: composing directions reaches for a quantity, then a frequency, then timing,
#: and the book should not make them hunt across that.
SEED: list[tuple[str, str, str, str, str]] = [
    # ------------------------------------------------------------- quantity
    # Roman numerals are how a prescriber writes it by hand, so they are how a
    # dispenser reads it back. `iv` is deliberately absent: four is written `4`
    # here, because `iv` is intravenous and the two cannot share a field.
    ("i", "ONE", "roman numeral", "quantity", ""),
    ("ii", "TWO", "roman numeral", "quantity", ""),
    ("iii", "THREE", "roman numeral", "quantity", ""),
    ("1t", "take ONE tablet", "", "quantity", ""),
    ("2t", "take TWO tablets", "", "quantity", ""),
    ("3t", "take THREE tablets", "", "quantity", ""),
    ("halft", "take HALF a tablet", "", "quantity", ""),
    ("1c", "take ONE capsule", "", "quantity", ""),
    ("2c", "take TWO capsules", "", "quantity", ""),
    ("tab", "tablet", "tabuletta", "quantity", ""),
    ("caps", "capsule", "capsula", "quantity", ""),
    ("5ml", "take 5ml (one medicine spoon)", "", "quantity", ""),
    ("10ml", "take 10ml (two medicine spoons)", "", "quantity", ""),
    ("15ml", "take 15ml (three medicine spoons)", "", "quantity", ""),
    ("1d", "instill ONE drop", "gutta", "quantity", ""),
    ("2d", "instill TWO drops", "guttae", "quantity", ""),
    # Bare nouns, so a numeral in front of them reads correctly: `ii gtt`
    # becomes "TWO drops". They carry no verb and no count of their own,
    # because `gtt ii` used to expand to "instill ONE drop TWO".
    ("gtt", "drop", "gutta", "quantity", ""),
    ("gtts", "drops", "guttae", "quantity", ""),
    ("inst", "instill", "instilla", "quantity", ""),
    ("1p", "use ONE puff", "", "quantity", ""),
    ("2p", "use TWO puffs", "", "quantity", ""),
    ("1supp", "insert ONE suppository", "", "quantity", ""),
    ("1pess", "insert ONE pessary", "", "quantity", ""),
    ("ss", "HALF", "semis", "quantity",
     "ISMP error-prone: also read as the number 55. `halft` is clearer."),
    ("aa", "of each", "ana", "quantity", ""),

    # ------------------------------------------------------------ frequency
    ("od", "once a day", "omni die", "frequency",
     "Once a day here. Never the right eye. For eyes use `r-eye`, `l-eye` or "
     "`b-eye`, which cannot be read two ways."),
    ("bd", "twice a day", "bis die", "frequency", ""),
    ("bid", "twice a day", "bis in die", "frequency", ""),
    ("tds", "three times a day", "ter die sumendus", "frequency", ""),
    ("tid", "three times a day", "ter in die", "frequency", ""),
    ("qds", "four times a day", "quater die sumendus", "frequency", ""),
    ("qid", "four times a day", "quater in die", "frequency", ""),
    ("q4h", "every four hours", "quaque 4 hora", "frequency", ""),
    ("q6h", "every six hours", "quaque 6 hora", "frequency", ""),
    ("q8h", "every eight hours", "quaque 8 hora", "frequency", ""),
    ("q12h", "every twelve hours", "quaque 12 hora", "frequency", ""),
    ("eod", "on alternate days", "every other day", "frequency", ""),
    ("altd", "on alternate days", "alternis diebus", "frequency", ""),
    ("weekly", "once a week", "", "frequency", ""),
    ("prn", "when required", "pro re nata", "frequency",
     "Give it a reason and a ceiling: \"when required for pain, no more than "
     "four doses in 24 hours\". `prn` on its own is not a direction."),
    ("sos", "if necessary", "si opus sit", "frequency", ""),
    ("stat", "immediately", "statim", "frequency", ""),
    ("mdu", "as directed", "more dicto utendus", "frequency",
     "Tells the patient nothing. Use it only where the prescriber's own "
     "instruction is written out beside it."),
    ("ud", "as directed", "ut dictum", "frequency",
     "Tells the patient nothing. Use it only where the prescriber's own "
     "instruction is written out beside it."),

    # --------------------------------------------------------------- timing
    ("mane", "in the morning", "mane", "timing", ""),
    ("nocte", "at night", "nocte", "timing", ""),
    ("om", "every morning", "omni mane", "timing", ""),
    ("on", "every night", "omni nocte", "timing",
     "Reads as the English word \"on\" in a sentence. `nocte` is clearer."),
    ("hs", "at bedtime", "hora somni", "timing",
     "ISMP error-prone: also read as \"half strength\". `nocte` is clearer."),
    ("ac", "before food", "ante cibum", "timing", ""),
    ("pc", "after food", "post cibum", "timing", ""),
    ("cc", "with food", "cum cibo", "timing", ""),

    # ---------------------------------------------------------------- route
    ("po", "by mouth", "per os", "route", ""),
    ("sl", "under the tongue", "sub lingua", "route", ""),
    ("pr", "into the rectum", "per rectum", "route", ""),
    ("pv", "into the vagina", "per vaginam", "route", ""),
    ("top", "apply to the affected area", "topically", "route", ""),
    ("inh", "by inhalation", "inhaled", "route", ""),
    ("neb", "through a nebuliser", "nebulised", "route", ""),
    ("im", "by injection into the muscle", "intramuscular", "route", ""),
    ("iv", "by injection into a vein", "intravenous", "route", ""),
    ("subcut", "by injection under the skin", "subcutaneous", "route",
     "Written `subcut`, never `sc` or `sq`: ISMP records both being read as "
     "`sl`, under the tongue."),
    ("nas", "into the nostril", "nasally", "route", ""),
    # Laterality in full, and hyphenated so it cannot collide with a Latin
    # frequency or with an ordinary English word.
    ("r-eye", "into the RIGHT eye", "written in full on purpose", "route", ""),
    ("l-eye", "into the LEFT eye", "written in full on purpose", "route", ""),
    ("b-eye", "into BOTH eyes", "written in full on purpose", "route", ""),
    ("r-ear", "into the RIGHT ear", "written in full on purpose", "route", ""),
    ("l-ear", "into the LEFT ear", "written in full on purpose", "route", ""),
    ("b-ear", "into BOTH ears", "written in full on purpose", "route", ""),

    # ----------------------------------------------------------------- form
    ("ung", "ointment", "unguentum", "form", ""),
    ("crm", "cream", "cremor", "form", ""),
    ("lot", "lotion", "lotio", "form", ""),
    ("syr", "syrup", "syrupus", "form", ""),
    ("susp", "suspension", "suspensio", "form", ""),
    ("mist", "mixture", "mistura", "form", ""),

    # ----------------------------------------- the series that stopped at one
    #
    # Found by reading the book rather than by guessing at it. `mm1` was here
    # and `mm2` to `mm6` were not; `dr1` and `dr2` without `dr3`; `m1` alone;
    # `p1` alone; `t1` through `t10` and then `t12`. A dispenser typing `mm3`
    # got nothing back and typed the sentence out, which is exactly the work
    # this book exists to save. Each one follows the wording its own first
    # member already uses, so the series reads as one thing.
    ("mm2", "take TWO medicine measures (10ml)", "", "quantity", ""),
    ("mm3", "take THREE medicine measures (15ml)", "", "quantity", ""),
    ("mm4", "take FOUR medicine measures (20ml)", "", "quantity", ""),
    ("mm5", "take FIVE medicine measures (25ml)", "", "quantity", ""),
    ("mm6", "take SIX medicine measures (30ml)", "", "quantity", ""),
    ("m2", "take 10ml", "", "quantity", ""),
    ("m3", "take 15ml", "", "quantity", ""),
    ("m4", "take 20ml", "", "quantity", ""),
    ("m5", "take 25ml", "", "quantity", ""),
    ("m6", "take 30ml", "", "quantity", ""),
    ("dr3", "instill THREE drops", "", "quantity", ""),
    ("dr4", "instill FOUR drops", "", "quantity", ""),
    ("dr5", "instill FIVE drops", "", "quantity", ""),
    ("dr6", "instill SIX drops", "", "quantity", ""),
    ("d4", "instill FOUR drops", "", "quantity", ""),
    ("d5", "instill FIVE drops", "", "quantity", ""),
    ("d6", "instill SIX drops", "", "quantity", ""),
    ("p2", "insert TWO pessaries", "", "quantity", ""),
    ("s3", "insert THREE suppositories", "", "quantity", ""),
    ("a2", "insert TWO applicatorfuls", "", "quantity", ""),
    ("c5", "take FIVE capsules", "", "quantity", ""),
    ("c6", "take SIX capsules", "", "quantity", ""),
    ("t11", "take ELEVEN tablets", "", "quantity", ""),
    ("g2", "give 2.5ml", "", "quantity", ""),
    ("g25", "give 25ml", "", "quantity", ""),
    ("g30", "give 30ml", "", "quantity", ""),

    # ----------------------------------------------- every-N-hours, completed
    #
    # `q12` stood on its own. The interval a prescriber actually writes is four,
    # six or eight hours far more often than twelve.
    ("q4", "every four hours", "quaque quarta hora", "frequency", ""),
    ("q6", "every six hours", "quaque sexta hora", "frequency", ""),
    ("q8", "every eight hours", "quaque octava hora", "frequency", ""),
    ("q24", "every twenty-four hours", "", "frequency", ""),
    ("q48", "every two days", "", "frequency", ""),

    # ------------------------------------------------------ applying, and `0`
    #
    # `0` for apply is what the dispensary asked for, and it sits where a hand
    # already is. `ap` stays beside it: renaming a code people know costs a
    # week of everybody being slower, and two ways to say apply costs nothing.
    ("0", "apply", "", "route", ""),
    ("00", "apply sparingly", "", "route", ""),
    ("0af", "apply to the affected area", "", "route", ""),
    ("0thin", "apply a THIN layer", "", "route", ""),

    # -------------------------------------------- standard codes not yet here
    #
    # Checked against the published sig vocabulary rather than invented. Four
    # of the codes that vocabulary lists are deliberately NOT here: `os`, `ad`,
    # `as` and `au` are the eye and ear sides, and this book already uses `od`
    # for once daily. A code meaning once-daily in one pharmacy and the right
    # eye in the next is the error those lists exist to prevent, so the sides
    # are spelled out in words that cannot be read two ways.
    ("qam", "each morning", "quaque ante meridiem", "timing", ""),
    ("qpm", "each evening", "quaque post meridiem", "timing", ""),
    ("npo", "NOTHING BY MOUTH", "nil per os", "caution", ""),
    ("daw", "dispense as written — do not substitute", "", "dispensary", ""),
    ("lefteye", "into the LEFT eye", "", "route", ""),
    ("righteye", "into the RIGHT eye", "", "route", ""),
    ("botheyes", "into BOTH eyes", "", "route", ""),
    ("leftear", "into the LEFT ear", "", "route", ""),
    ("rightear", "into the RIGHT ear", "", "route", ""),
    ("bothears", "into BOTH ears", "", "route", ""),
    ("leftnos", "into the LEFT nostril", "", "route", ""),
    ("rightnos", "into the RIGHT nostril", "", "route", ""),
    ("bothnos", "into BOTH nostrils", "", "route", ""),

    # ------------------------------------------------- one phase, then next
    #
    # WHAT A COMMA MEANS IN A DIRECTION, which is a real question with a
    # narrow answer: nothing. No sig system treats it as a code. Fred
    # Dispense and FSI, the two whose manuals say, both match SPACE-SEPARATED
    # tokens against their code file and let punctuation ride along on
    # whatever it was typed after. There is no Latin for it.
    #
    # What it DOES is separate one phase of a course from the next, and in a
    # taper it reads as "then":
    #
    #     ii PO qAM x 5d, then i PO qAM x 5d, then 1/2 PO qAM x 5d
    #
    # So it is punctuation that carries meaning, and the thing that was
    # actually broken was that this function deleted it - see the note in
    # `expand`. A comma typed after a code is now kept.
    #
    # These two are the typeable half of the same idea, because a comma on
    # its own is not a word a dispenser can look up in the panel, and `x`
    # is already taken here ("expiry date:"). `then` reads as itself, which
    # is the point: it is in the book so the code panel can explain the
    # comma, and it costs nobody anything to type.
    ("then", "then", "a comma separates one phase of a course from the next, "
             "and reads as this", "timing", ""),
    ("tn", "then", "short for `then`", "timing", ""),
]

#: Expansions this file used to ship, which a correction should overwrite.
#:
#: A pharmacy may edit any row in its own book — that is the point of storing
#: them, so a re-seed must not flatten somebody's wording. It only replaces
#: text that is still exactly what an earlier version of this file put there.
#: Anything a pharmacy has touched no longer matches, and is left alone.
SUPERSEDED: dict[str, set[str]] = {
    "1d": {"instil ONE drop"},
    "2d": {"instil TWO drops"},
    # These two carried a verb and a count of their own, so `ii gtt` read
    # "TWO instill ONE drop". A numeral needs a bare noun in front of it.
    "gtt": {"instill ONE drop"},
    "gtts": {"instill the drops"},
    "neb": {"by nebuliser"},
    "inh": {"by inhalation"},
    "top": {"apply to the affected area"},
    "om": {"in the morning"},
    "on": {"at night"},
    "altd": {"on alternate days"},
}

#: Codes an earlier version seeded that no dispenser can type, so they are
#: retired rather than left in the book pretending to be reachable.
#:
#: `od_eye` and `os_eye` were invented to dodge the `od` collision. A directions
#: field is typed at speed from a handwritten script; nobody has ever put an
#: underscore in one. They are replaced by `r-eye` / `l-eye` / `b-eye`.
RETIRED: dict[str, str] = {
    "od_eye": "r-eye",
    "os_eye": "l-eye",
    "ou": "b-eye",
    "sc": "subcut",
}


def seed_if_empty(db: Session) -> int:
    if db.query(DosageAbbreviation).first():
        return 0
    for code, expansion, meaning, category, caution in SEED:
        db.add(DosageAbbreviation(code=code, expansion=expansion,
                                  meaning=meaning, category=category,
                                  caution=caution))
    db.commit()
    forget_shipped()
    return len(SEED)


def refresh(db: Session) -> dict[str, list[str]]:
    """Bring an existing book up to the current list, without overwriting edits.

    Three things happen and each is reported, because a book that changed under
    a dispensary silently is a book nobody trusts:

      codes that did not exist are added;
      expansions still carrying wording this file previously shipped are
        corrected, which is how `instil` becomes `instill` on a database that
        was seeded before the correction;
      codes that cannot be typed are deactivated, not deleted — a script
        dispensed last year may have been written with one, and the history has
        to keep expanding.
    """
    added: list[str] = []
    corrected: list[str] = []
    retired: list[str] = []

    existing = {row.code.lower(): row
                for row in db.query(DosageAbbreviation).all()}

    for code, expansion, meaning, category, caution in SEED:
        row = existing.get(code)
        if row is None:
            db.add(DosageAbbreviation(code=code, expansion=expansion,
                                      meaning=meaning, category=category,
                                      caution=caution))
            added.append(code)
            continue
        # Only where the text actually differs. Several codes appear in
        # SUPERSEDED with wording that survived the rewrite unchanged, and
        # reporting those as corrections would put eight lines in front of a
        # pharmacist of which six say nothing happened.
        if (row.expansion in SUPERSEDED.get(code, set())
                and row.expansion != expansion):
            corrected.append(f"{code}: {row.expansion} -> {expansion}")
            row.expansion = expansion
        # The caution is this file's to state, not the pharmacy's to lose, so
        # it is kept current on every row whatever else was edited.
        if (row.caution or "") != caution:
            row.caution = caution
        if not row.meaning and meaning:
            row.meaning = meaning

    for code, replacement in RETIRED.items():
        row = existing.get(code)
        if row is not None and row.active:
            row.active = False
            retired.append(f"{code} -> {replacement}")

    db.commit()
    # THE ONE EDIT THE FINGERPRINT CANNOT SEE. Adding and retiring change the
    # count or the highest id, so `_stamp` catches them on the next request.
    # A corrected expansion changes neither - same row, same id, new words -
    # so this says so outright. `refresh` runs at migration, before anything
    # is being served, which is why one process saying it is enough.
    forget_shipped()
    return {"added": added, "corrected": corrected, "retired": retired}


def flipped(code: str) -> str:
    """`1t` written the other way round, as a dispenser often types it.

    The quantity codes are a numeral then the thing — `1t`, `2c`, `1supp` — and
    a hand coming off another system reaches for `t1` just as readily. Neither
    spelling collides with any other code in the book, so both are accepted
    rather than one of them silently doing nothing.
    """
    text = (code or "").lower()
    return text[1:] + text[0] if re.fullmatch(r"\d[a-z]+", text) else ""


#: THE SHIPPED BOOK, READ ONCE PER PROCESS INSTEAD OF ONCE PER LINE.
#:
#: Measured before this existed: capturing a one-line script cost 78ms, of
#: which 65 were in here - `expand` built the whole book from the database for
#: every line, as 444 fully instrumented ORM objects, and `book_for` built it
#: again underneath. A five-line script did that ten times. Four milliseconds
#: of it was the database; the rest was Python making objects to throw away.
#:
#: It is safe to hold because of what this table IS. `DosageAbbreviation` has
#: no `TenantMixin` - it is the book this software ships, identical for every
#: pharmacy, and nothing edits a row of it at runtime. A pharmacy's own
#: wording lives in `DosageAbbreviationOverride`, which is tenant-scoped and
#: is NOT cached here: it is read per request, so somebody changing their own
#: wording sees it on the next label, as they always have.
#:
#: Rows added or retired are still picked up: `_stamp` is one cheap aggregate
#: that changes when the set does, and the whole book is rebuilt when it does.
_SHIPPED: dict[str, dict] | None = None
_SHIPPED_STAMP: tuple | None = None


def _stamp(db: Session) -> tuple:
    """A cheap fingerprint of the shipped book, asked once per request."""
    held = db.info.get("sig_stamp")
    if held is None:
        held = tuple(db.query(func.count(DosageAbbreviation.id),
                              func.max(DosageAbbreviation.id))
                       .filter(DosageAbbreviation.active).one())
        db.info["sig_stamp"] = held
    return held


def shipped(db: Session) -> dict[str, dict]:
    """The codes this software ships, keyed by lower-case code.

    The returned dictionary is SHARED. Callers build their own from it and
    never write into it - see `table` and `book_for`, which both do.
    """
    global _SHIPPED, _SHIPPED_STAMP
    now = _stamp(db)
    if _SHIPPED is None or _SHIPPED_STAMP != now:
        _SHIPPED = {
            code.lower(): {
                "code": code, "expansion": expansion,
                "meaning": meaning or "", "category": category or "",
                "caution": caution or "",
            }
            for code, expansion, meaning, category, caution in db.query(
                DosageAbbreviation.code, DosageAbbreviation.expansion,
                DosageAbbreviation.meaning, DosageAbbreviation.category,
                DosageAbbreviation.caution)
            .filter(DosageAbbreviation.active).all()
        }
        _SHIPPED_STAMP = now
    return _SHIPPED


def forget_shipped() -> None:
    """Drop the held book. For the seeding paths, which do edit the rows."""
    global _SHIPPED, _SHIPPED_STAMP
    _SHIPPED, _SHIPPED_STAMP = None, None


def table(db: Session, *, user_id: int | None = None,
          branch_id: int | None = None) -> dict[str, str]:
    # ONE BUILD PER REQUEST. A session is created per request and closed with
    # it, so this holds for exactly as long as the work it serves - no shorter,
    # which would mean building it per line again, and no longer, which would
    # mean one dispenser's overrides reaching another.
    key = ("sig_table", user_id, branch_id)
    held = db.info.get(key)
    if held is not None:
        return held
    codes = {code: row["expansion"] for code, row in shipped(db).items()}
    # WHOSE WORDING ACTUALLY PRINTS. Without this the personalisation screen is
    # decoration: a dispenser could change what `bd` says, see it listed as
    # changed, and still have the installed wording come out on the label. The
    # override has to reach the one function that turns shorthand into the
    # sentence on the box.
    if user_id or branch_id:
        for code, over in book_for(db, user_id=user_id,
                                   branch_id=branch_id).items():
            if over.get("hidden"):
                # A HIDDEN CODE STILL EXPANDS. Hiding takes it out of the
                # picker so nobody has to read past it; it does not make a
                # script written with it last year stop rendering, and it does
                # not make the code mean nothing if somebody types it anyway.
                continue
            if over.get("expansion"):
                codes[code] = over["expansion"]
    # The transposed spellings, added only where nothing already uses them.
    for code, expansion in list(codes.items()):
        other = flipped(code)
        if other and other not in codes:
            codes[other] = expansion
    db.info[key] = codes
    return codes


#: Nouns a numeral in front of has to agree with, and their plurals.
#:
#: `ii tab tds` expanded to "TWO tablet three times a day" and printed that way.
#: A label with a grammatical error in it is read as a label somebody did not
#: check, and a patient who decides the pharmacy is careless about the words is
#: entitled to wonder about the tablets.
PLURALS = {
    "tablet": "tablets", "capsule": "capsules", "drop": "drops",
    "puff": "puffs", "spoon": "spoons", "sachet": "sachets",
    "suppository": "suppositories", "pessary": "pessaries",
    "spray": "sprays", "patch": "patches", "lozenge": "lozenges",
}

#: Words this file expands to that mean "more than one".
MANY = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"}


def _pluralise(sentence: str) -> str:
    """Make a countable noun agree with the numeral in front of it.

    Only ever acts on a word immediately after a number, so ordinary prose in
    the field is untouched: "one tablet with water" keeps its "water".
    """
    # Split on the whitespace RUNS, keeping them, so a direction somebody
    # spaced out on purpose comes back spaced the same way - and so the word
    # before `tablet` is the word, not the gap. Splitting on a single space
    # left empty strings between the pieces of a double space, which read as
    # the preceding word and quietly switched the plural off.
    pieces = re.split(r"(\s+)", sentence)
    previous = ""
    for i, piece in enumerate(pieces):
        if not piece or piece.isspace():
            continue
        before = previous.strip(".,;").lower()
        previous = piece
        plural = before in MANY or (before.isdigit() and int(before) != 1)
        if not plural:
            continue
        bare = piece.strip(".,;").lower()
        if bare in PLURALS:
            pieces[i] = piece.lower().replace(bare, PLURALS[bare], 1)
    return "".join(pieces)


def expand(db: Session, shorthand: str, *, user_id: int | None = None,
           branch_id: int | None = None) -> str:
    """Turn `1t tds pc` into `Take ONE tablet three times a day after food`.

    Unknown tokens are passed through untouched rather than dropped. A dispenser
    typing "1t tds pc with water" must not silently lose "with water" — a label
    missing part of its instruction is worse than one that reads slightly
    awkwardly, because nothing on the box shows the omission.
    """
    text = shorthand or ""
    if not text.strip():
        return ""
    codes = table(db, user_id=user_id, branch_id=branch_id)
    out: list[str] = []
    # THE SPACING IS THE TYPIST'S. Split so that the whitespace runs come
    # back as pieces of their own and are put down again exactly as they
    # were: `re.split(r"\s+", text)` collapsed every run to one space, so a
    # direction typed `F    APPLY` printed `F APPLY`. The console's field did
    # the same thing on its way out and that is what was reported - "i should
    # even be able to do more spaces after that" - so both halves are fixed
    # together or the preview and the label disagree again.
    for token in re.split(r"(\s+)", text):
        if token.isspace():
            out.append(token)
            continue
        # Keep trailing punctuation attached to whatever it followed. Hyphens
        # are left alone: `r-eye` is a code, not two words.
        #
        # AND PUT IT BACK, WHICH THIS DID NOT. The comment above has always
        # said punctuation stays attached and it only did so for a word the
        # book does not hold: a token that MATCHED a code was replaced by the
        # expansion alone and its punctuation went with the original. So
        # "1t, tds" printed TAKE ONE TABLET THREE TIMES A DAY and the comma
        # was gone.
        #
        # That comma is the one piece of punctuation in a direction that
        # carries meaning. It separates one phase of a course from the next -
        # "TAKE TWO DAILY FOR FIVE DAYS, THEN ONE DAILY" - and a taper with
        # its commas removed is a different instruction. It survived only by
        # accident, when the word in front of it happened not to be a code:
        # "for 5 days," kept it, "5d," would not have.
        bare = token.strip(".,;").lower()
        replacement = codes.get(bare)
        if replacement:
            # Only the TRAILING run, and only what was actually there.
            tail = token[len(token.rstrip(".,;")):]
            out.append(replacement + tail)
        else:
            out.append(token)
    sentence = _pluralise("".join(out))
    # CAPITALS, and a full stop, because this prints on a box.
    #
    # Asked for from the counter on 19 November 2026 - "all directions should
    # be in CAPS(CAPITAL LETTERS)" - and it is the setting a dispensing label
    # has always used: it is read at arm's length, in a kitchen, by somebody
    # who may not have their glasses on, off a curved surface in a bad light.
    #
    # THIS IS THE ONE PLACE EVERY PRINTED DIRECTION PASSES THROUGH - the
    # label, the claim form's counselling half and the A4 claim copy all call
    # it - so a direction that reached the shelf by some other route than the
    # dispensary console's own field is still capitals on the box. The
    # front-end's `expandLocal` does the same thing to the preview, so the
    # two cannot show different labels for one script.
    # The full stop goes after the last WORD, not after a trailing space the
    # dispenser left there on purpose.
    if sentence.strip():
        body = sentence.rstrip()
        if body[-1] not in ".!":
            sentence = body + "." + sentence[len(body):]
    return sentence.upper()


def shown(text: str | None) -> str:
    """A stored direction, as it should appear wherever it is read.

    `expand` capitalises what it writes, so everything dispensed from 19
    November 2026 is already in capitals in the column. THE ARCHIVE IS NOT:
    a script dispensed last month holds whatever sentence case it was
    written with, and a label reprinted from it would come out in a
    different voice from the one beside it in the same bag.

    So the rule is applied where directions are READ as well as where they
    are written. One function, because "all directions should be in CAPS"
    is one rule and it should not be spelled out at each of the four places
    that print them.
    """
    return (text or "").upper()


def unknown_tokens(db: Session, shorthand: str) -> list[str]:
    """The words in this shorthand that the book does not recognise.

    Not an error — ordinary English is a valid direction and passes straight
    through. It is shown so a dispenser can see at a glance which parts of what
    they typed were understood as codes and which will print as written, which
    is the difference between `stat` meaning "immediately" and `stst` meaning
    nothing at all and printing anyway.
    """
    codes = table(db)
    return [t for t in re.split(r"\s+", (shorthand or "").strip())
            if t and t.strip(".,;").lower() not in codes]


def book(db: Session, *, user_id: int | None = None,
         branch_id: int | None = None) -> dict:
    """The whole book, grouped, for the picker and for the printed sheet.

    Scoped where a user is given: what one dispenser at one counter sees,
    which is their own wording over their branch's over the pharmacy's over
    what this software ships. Unscoped it is the shipped book, which is what
    the printed sheet wants.
    """
    rows = list(shipped(db).values())
    # Curated order, not alphabetical. Sorting by code put "10ml, 15ml, 1c, 1d"
    # at the head of the quantities, which is what a string sort does to numbers
    # and no help to anybody reading down the page. The order in SEED is the one
    # a dispenser composes in — numerals, then tablets, then capsules, then
    # liquids, and a pharmacy's own additions follow alphabetically after.
    position = {code: i for i, (code, *_) in enumerate(SEED)}
    rows.sort(key=lambda r: (position.get(r["code"].lower(), len(SEED)),
                             r["code"].lower()))
    # The order a direction is composed in, then the things that hang off it.
    # `indication`, `caution`, `dispensary` and `greeting` arrived with the
    # Proppharm vocabulary — see services/proppharm.py. They sit after the four
    # that build a sentence because that is the order a dispenser reaches for
    # them: how much, how often, when, where, and only then the warning.
    order = ["quantity", "frequency", "timing", "route", "form",
             "indication", "caution", "dispensary", "greeting"]
    # WHOSE WORDING WINS, laid over the shipped rows. Only consulted where a
    # user is given, so the printed sheet and the label renderer are untouched.
    mine = (book_for(db, user_id=user_id, branch_id=branch_id)
            if (user_id or branch_id) else {})

    groups: dict[str, list[dict]] = {}
    shown = 0
    for row in rows:
        over = mine.get(row["code"].lower())
        # HIDDEN IS HIDDEN. A dispenser who never wants `azo` offered should
        # not have to read past it, and a code they hid is not in their book.
        if over and over.get("hidden"):
            continue
        shown += 1
        groups.setdefault(
            (over or {}).get("category") or row["category"] or "other", []).append({
                "code": row["code"],
                "expansion": (over or {}).get("expansion") or row["expansion"],
                "meaning": (over or {}).get("meaning") or row["meaning"] or "",
                "caution": (over or {}).get("caution") or row["caution"] or "",
                # WHERE THIS WORDING CAME FROM, so the configuration screen can
                # say which lines are the dispenser's own and which are not.
                "scope": (over or {}).get("scope", "the standard book"),
                "standard": row["expansion"],
            })
    # A CODE OF THIS DISPENSER'S OWN MAKING, WHICH THIS WALK CANNOT REACH.
    #
    # Everything above is a pass over `shipped()`, so an override is only ever
    # a new WORDING for a code this software already knows. A dispenser who
    # invented one of their own - and `set_override` has always let them, and
    # `table()` has always expanded it - got a code that worked when typed and
    # appeared in no list anywhere: not in the picker they summon while
    # writing directions, not in their own book, not on the printed sheet.
    # The one place it showed was "what is not the installed wording", which
    # is the revert list, where it read as a change to something that does not
    # exist.
    #
    # Reported as the gap it is: "under my codes page i dont see an CRUD
    # buttons to add custom directions, that one can then summon whenrever
    # they write their directions". The buttons were missing, and so was the
    # half of the book they would have written into.
    #
    # Their own, last in their group: the curated order above is the order a
    # direction is composed in, and a pharmacy's additions follow it.
    known = {row["code"].lower() for row in rows}
    for code, over in sorted(mine.items()):
        if code in known or over.get("hidden") or not over.get("expansion"):
            continue
        shown += 1
        groups.setdefault(over.get("category") or "dispensary", []).append({
            "code": over.get("code") or code,
            "expansion": over["expansion"],
            "meaning": over.get("meaning") or "",
            "caution": over.get("caution") or "",
            "scope": over.get("scope", "mine here"),
            # NOTHING TO PUT BACK TO. It was never installed, so the revert
            # control must not offer to restore a wording that never existed -
            # the screen reads this to tell the two apart.
            "standard": "",
            "own": True,
        })

    ordered = {k: groups[k] for k in order if k in groups}
    ordered.update({k: v for k, v in groups.items() if k not in order})
    return {"count": shown, "groups": ordered}


def label(db: Session, *, patient: str, product: str, instructions: str,
          quantity: int, dispensed_on: str, pharmacy: str,
          pharmacist: str = "", warnings: list[str] | None = None,
          rx_number: str = "", expiry: str = "") -> dict:
    """The fields that go on the sticker, in the order they are read.

    The patient's name first and the directions largest: somebody holding the box
    is looking for what to take and when, not for the pharmacy's telephone
    number. Everything else is provenance, and belongs underneath.
    """
    expanded = expand(db, instructions)
    return {
        "patient": patient,
        "product": product,
        # The line the whole sticker exists for.
        "directions": expanded or instructions,
        "quantity": quantity,
        "rx_number": rx_number,
        "dispensed_on": dispensed_on,
        "expiry": expiry,
        "pharmacy": pharmacy,
        # Named, not a witness signature. Whoever checked it says so.
        "pharmacist": pharmacist,
        "warnings": warnings or [],
        # Printed on every label without being asked for, because it is the one
        # instruction that applies to all of them.
        "keep_out_of_reach": "Keep all medicines out of the reach of children.",
    }


# ---------------------------------------------------------------------------
# WHOSE BOOK IT IS
# ---------------------------------------------------------------------------
#
# A dispensary's shorthand is inherited from wherever somebody trained. Two
# dispensers at one counter will disagree about what `bd` should print and both
# are right about their own habit, so a book with a single global edit button is
# one where the last person to touch it wins and everybody else is quietly
# slowed down for a week.
#
# The narrowest override wins, and reverting is deleting: the shipped book is
# what is left when the overrides are gone, which is why reverting cannot
# half-work.

#: Narrowest first. The first scope that holds a code is the one that answers.
SCOPES = ("mine here", "mine", "this branch", "this pharmacy")


def _scope_of(row) -> str:
    if row.user_id and row.branch_id:
        return "mine here"
    if row.user_id:
        return "mine"
    if row.branch_id:
        return "this branch"
    return "this pharmacy"


def book_for(db: Session, *, user_id: int | None = None,
             branch_id: int | None = None) -> dict[str, dict]:
    """The code book as one person at one counter sees it.

    Built by laying the overrides over the shipped book narrowest last, so a
    dispenser's own wording sits on top of their branch's, which sits on top of
    the pharmacy's, which sits on top of what this software ships.
    """
    from ..models import DosageAbbreviationOverride

    # Built from the held copy, and each entry copied rather than referenced:
    # what is written below is this caller's book, not everybody's.
    book: dict[str, dict] = {
        code: {**row, "scope": "the standard book", "hidden": False}
        for code, row in shipped(db).items()
    }

    # `IN (1, NULL)` NEVER MATCHES THE NULL ROWS, which is how this was first
    # written and why only the narrowest override appeared to work. SQL does
    # not compare anything to NULL with `=`, so a pharmacy-wide override — the
    # whole point of an administrator being able to set one — was silently
    # excluded from every lookup. Said as two conditions, which is what was
    # meant.
    mine = (or_(DosageAbbreviationOverride.user_id == user_id,
                DosageAbbreviationOverride.user_id.is_(None))
            if user_id else DosageAbbreviationOverride.user_id.is_(None))
    here = (or_(DosageAbbreviationOverride.branch_id == branch_id,
                DosageAbbreviationOverride.branch_id.is_(None))
            if branch_id else DosageAbbreviationOverride.branch_id.is_(None))
    rows = (db.query(DosageAbbreviationOverride)
            .filter(mine).filter(here).all())

    # WIDEST FIRST, so the narrowest is written last and wins. Sorting by the
    # scope rather than by id, because an administrator's pharmacy-wide edit
    # made this morning must not overwrite a dispenser's own from last year.
    order = {s: i for i, s in enumerate(reversed(SCOPES))}
    for row in sorted(rows, key=lambda r: order.get(_scope_of(r), 0)):
        code = row.code.lower()
        base = book.get(code, {"code": row.code, "meaning": "", "category": "",
                               "caution": "", "hidden": False})
        book[code] = {
            **base,
            "code": row.code,
            "expansion": row.expansion or base.get("expansion", ""),
            "meaning": row.meaning or base.get("meaning", ""),
            "category": row.category or base.get("category", ""),
            "caution": row.caution or base.get("caution", ""),
            "hidden": bool(row.hidden),
            "scope": _scope_of(row),
        }
    return book


def set_override(db: Session, code: str, *, user_id: int | None,
                 branch_id: int | None, expansion: str = "",
                 caution: str = "", hidden: bool = False,
                 set_by: str = "", meaning: str = "",
                 category: str = "") -> None:
    """Write one override at one scope, replacing any at the same scope."""
    from ..models import DosageAbbreviationOverride

    code = (code or "").strip().lower()[:20]
    existing = (db.query(DosageAbbreviationOverride)
                .filter(DosageAbbreviationOverride.code == code)
                .filter(DosageAbbreviationOverride.user_id.is_(user_id)
                        if user_id is None else
                        DosageAbbreviationOverride.user_id == user_id)
                .filter(DosageAbbreviationOverride.branch_id.is_(branch_id)
                        if branch_id is None else
                        DosageAbbreviationOverride.branch_id == branch_id)
                .first())
    if existing is None:
        existing = DosageAbbreviationOverride(
            code=code, user_id=user_id, branch_id=branch_id)
        db.add(existing)
    existing.expansion = (expansion or "").strip()[:200]
    existing.caution = (caution or "").strip()[:200]
    existing.hidden = bool(hidden)
    existing.set_by = (set_by or "")[:50]
    # WHICH GROUP IT BELONGS IN, on a code this pharmacy invented.
    #
    # Only written where something was given: a change to a SHIPPED code must
    # not move it out of the group the rest of its family lives in just
    # because the form that edited it sent no category. A code of somebody's
    # own has nowhere to inherit one from, and the screen asks.
    if (meaning or "").strip():
        existing.meaning = meaning.strip()[:200]
    if (category or "").strip():
        existing.category = category.strip()[:40]


def revert(db: Session, code: str, *, user_id: int | None,
           branch_id: int | None) -> int:
    """Take an override away, which is the whole of reverting.

    There is no default row to restore: the shipped book is what is left when
    the override is gone. That is why this cannot half-work, and why a code
    nobody has touched costs nothing to store.
    """
    from ..models import DosageAbbreviationOverride

    q = (db.query(DosageAbbreviationOverride)
         .filter(DosageAbbreviationOverride.code == (code or "").strip().lower()))
    q = (q.filter(DosageAbbreviationOverride.user_id.is_(None)) if user_id is None
         else q.filter(DosageAbbreviationOverride.user_id == user_id))
    q = (q.filter(DosageAbbreviationOverride.branch_id.is_(None))
         if branch_id is None
         else q.filter(DosageAbbreviationOverride.branch_id == branch_id))
    gone = q.count()
    q.delete(synchronize_session=False)
    return gone
