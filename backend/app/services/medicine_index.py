# -*- coding: utf-8 -*-
"""Finding the shelf a scrawled medicine is about.

WHY THIS EXISTS

The reading hands a model a shortlist of this pharmacy's own catalogue and
lets it pick a row or refuse. That shortlist was built with
`name ILIKE '%word%'` — a SUBSTRING match — so a single letter misread took
the right row out of the list entirely. Vision reads AMOXYCILLIN, the shelf
says AMOXICILLIN, nothing comes back, the model correctly refuses, and the
"Did you mean" row then ranks the same empty shortlist. The model was never
the bottleneck; the shortlist is the ceiling on everything after it.

WHAT THE REAL CATALOGUE LOOKS LIKE, MEASURED

Care Xpress, 2,940 medicines:

  * `active_ingredient` is filled in on **0** of them. The old query ORed
    `active_ingredient ILIKE …` into every lookup and it has never matched.
  * `strength` is filled in on **8**. The strength lives inside the NAME on
    1,610 of them — `METFORMIN 1000MG TABS (DIAMET XR)` — so every rule that
    ranked or quoted `row.strength` was working on an empty column.
  * 468 names carry a bracketed alternative name, brand and generic both
    ways round: `RANOLAZINE (NIZACARD)`, `LUPRODEX … (LEUPROLIDE ACETATE)`.
    The brand-to-generic bridge is already in the data, unindexed.
  * 2,441 of 2,940 share a first word with another row. `amlo` reaches 38
    rows, `chlo` 44; only 306 of 751 four-letter openings name exactly one
    medicine.

That last figure is the whole design. **The first few letters are the right
thing to retrieve on and never enough to decide on.** This module retrieves.
Deciding stays where it was: the model picks a row or refuses, and a
pharmacist taps.

HOW IT MATCHES

Three keys per catalogue word, so an OCR slip has three ways to survive:

  * the word itself, and its first four letters;
  * a consonant SKELETON — ph→f, y→i, c→k or s, x→ks, doubles collapsed, all
    but the leading vowel dropped. amoxycillin and amoxicillin both become
    `amksln`; frusemide and furosemide both `frsmd`; sulphate and sulfate
    both `slft`; co-trimoxazole and cotrimoxazole the same thing;
  * a bounded edit distance for the rest.

And the dose is parsed out of the name at index time, so a strength written
on the paper can finally rank the row that carries it.

Nothing here writes. Nothing here selects: it returns rows in order, and a
row being first is a question, not an answer.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Product

#: How long an index may be reused before the catalogue is counted again.
#: A pharmacy adds a medicine at the counter and expects to find it on the
#: next script, not after a restart.
FRESH_FOR = 180.0

#: Words that are packaging, not medicine. A name is mostly these.
FORMS = {
    "tab", "tabs", "tablet", "tablets", "cap", "caps", "capsule", "capsules",
    "inj", "injection", "vial", "amp", "ampoule", "syr", "syrup", "susp",
    "suspension", "soln", "solution", "cream", "ointment", "oint", "gel",
    "lotion", "drops", "drop", "inhaler", "puffs", "spray", "supp",
    "suppository", "pessary", "powder", "sachet", "sachets", "patch",
    "patches", "elixir", "mixture", "emulsion", "paste", "shampoo", "foam",
    "nebules", "respules", "granules", "pack", "packs", "bottle", "tube",
}

#: Salts and esters. The molecule is what a prescriber writes; which salt the
#: shelf carries is the wholesaler's business. Dropping them is what makes
#: "Sodium Valproate" and "Valproate" the same question.
SALTS = {
    "sodium", "potassium", "calcium", "magnesium", "hydrochloride", "hcl",
    "besylate", "maleate", "mesylate", "tartrate", "sulphate", "sulfate",
    "succinate", "acetate", "fumarate", "citrate", "phosphate", "nitrate",
    "valerate", "dipropionate", "propionate", "furoate", "bromide",
    "chloride", "carbonate", "lactate", "stearate", "monohydrate", "anhydrous",
    "dihydrate", "bp", "usp", "ep", "bpc",
}

#: A dose, however it is written: 500mg, 3.75MG, 100IU, 5ML, 875/125mg, 0.5%.
DOSE = re.compile(
    r"\b(\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?:[.,]\d+)?)*)\s*"
    r"(mg|mcg|ug|g|ml|l|iu|units?|%)\b", re.I)

#: A pack count: 30S, 10'S, 28 TABS, 4S.
PACK = re.compile(r"\b(\d+)\s*(?:'?s|tabs?|caps?|pcs)\b", re.I)


def _tidy(text: str) -> str:
    """Lowercase, and every separator the same separator.

    The hyphen survives on purpose. Turned into a space, CO-TRIMOXAZOLE
    becomes "co trimoxazole", the "co" is dropped as too short, and a script
    written COTRIMOXAZOLE - which is how most people write it - has nothing
    in common with the row any more.
    """
    return re.sub(r"[^a-z0-9%./-]+", " ", (text or "").lower()).strip()


def skeleton(word: str) -> str:
    """A word's consonant shape, so two spellings of it meet.

    Not a general phonetic algorithm and deliberately not: drug names are
    Latinate, long, and misread in a small number of ways. This covers the
    ones that actually turn up — ph/f, y/i, c/k/s, x/ks, z/s, doubled letters,
    and the vowels nobody agrees on in the middle of a long name.
    """
    w = re.sub(r"[^a-z]", "", (word or "").lower())
    if not w:
        return ""
    w = w.replace("ph", "f").replace("gh", "g").replace("ck", "k")
    w = w.replace("q", "k").replace("x", "ks").replace("z", "s")
    w = re.sub(r"c(?=[eiy])", "s", w)
    w = w.replace("c", "k").replace("y", "i")
    # Every vowel but the first letter's goes. "amoxicillin" and
    # "amoxycillin" are the same word written by two people.
    w = w[0] + re.sub(r"[aeiou]", "", w[1:])
    return re.sub(r"(.)\1+", r"\1", w)


def _distance(a: str, b: str, most: int = 2) -> int:
    """Levenshtein, abandoned as soon as it exceeds `most`.

    Bounded because the answer "a long way off" is the same answer whatever
    the number is, and this runs over a few hundred rows per line.
    """
    if a == b:
        return 0
    if abs(len(a) - len(b)) > most:
        return most + 1
    was = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        now = [i]
        best = i
        for j, cb in enumerate(b, start=1):
            now.append(min(was[j] + 1, now[j - 1] + 1,
                           was[j - 1] + (ca != cb)))
            best = min(best, now[j])
        if best > most:
            return most + 1
        was = now
    return was[-1]


@dataclass
class Shape:
    """What a written medicine actually says, taken apart.

    Used for a catalogue row and for a line off a prescription alike, which
    is the point: both sides are read the same way or the comparison is
    between two different things.
    """
    words: list[str] = field(default_factory=list)
    sounds: list[str] = field(default_factory=list)
    doses: list[str] = field(default_factory=list)
    pack: str = ""
    form: str = ""

    @property
    def stem(self) -> str:
        """The longest word left after the packaging came off."""
        return max(self.words, key=len) if self.words else ""


def read_shape(text: str) -> Shape:
    """Take a medicine name apart, from either side of the comparison."""
    said = _tidy(text)
    doses = []
    for figure, unit in DOSE.findall(said):
        doses.append(re.sub(r"\s+", "", figure).replace(",", ".")
                     + unit.lower().replace("ug", "mcg").rstrip("s"))
    pack = ""
    found = PACK.search(said)
    if found:
        pack = found.group(1)
    rest = PACK.sub(" ", DOSE.sub(" ", said))
    form = ""
    words: list[str] = []
    for raw in re.findall(r"[a-z][a-z-]{1,}", rest):
        word = raw.strip("-")
        if word in FORMS:
            form = form or word
            continue
        if word in SALTS or len(word) < 3:
            continue
        # A HYPHENATED NAME IS WRITTEN BOTH WAYS and has to be found both
        # ways, so it is held as the joined word as well as the parts.
        for form_of_it in ({word, word.replace("-", "")}
                           | set(word.split("-"))):
            if (len(form_of_it) >= 3 and form_of_it not in SALTS
                    and form_of_it not in FORMS
                    and form_of_it not in words):
                words.append(form_of_it)
    return Shape(words=words, sounds=[skeleton(w) for w in words],
                 doses=doses, pack=pack, form=form)


@dataclass
class Entry:
    id: int
    name: str
    shape: Shape
    row: Product


class Shelf:
    """One pharmacy's medicines, indexed for a misspelling."""

    def __init__(self, entries: list[Entry]):
        self.entries = entries
        self.made_at = time.monotonic()
        self.by_key: dict[str, set[int]] = {}
        for at, entry in enumerate(entries):
            for key in self._keys(entry.shape):
                self.by_key.setdefault(key, set()).add(at)

    @staticmethod
    def _keys(shape: Shape) -> set[str]:
        keys: set[str] = set()
        for word in shape.words:
            keys.add("w:" + word)
            keys.add("p:" + word[:4])
        for sound in shape.sounds:
            if sound:
                keys.add("s:" + sound)
                keys.add("q:" + sound[:3])
                # A letter lost or swapped INSIDE the first few characters
                # defeats both prefixes above, and the bench says that is the
                # commonest miss left: ATALGIC for ANTALGIC, ASARAGINASE for
                # ASPARAGINASE, CEAPCOL for CEPACOL. So each sound is also
                # filed under itself with one character missing, and a written
                # line asks with the same variants - two sounds a single
                # letter apart therefore always share a drawer, and because
                # both sides drop one, so do two sounds two letters apart.
                #
                # The sound itself goes in that same drawer, not just its
                # variants: one side's "missing a letter" has to be able to
                # meet the other side's whole word, or CONERTA never reaches
                # CONCERTA however many variants each of them files.
                if len(sound) >= 4:
                    keys.add("d:" + sound)
                    for cut in range(len(sound)):
                        keys.add("d:" + sound[:cut] + sound[cut + 1:])
        return keys

    def reachable(self, shape: Shape) -> list[Entry]:
        """Every row any key of this written line can reach.

        Bounded work: the alternative is scoring the whole catalogue once per
        word on the page, which on 2,940 rows and forty words is a wait a
        counter notices.
        """
        at: set[int] = set()
        for key in self._keys(shape):
            at |= self.by_key.get(key, set())
        return [self.entries[i] for i in at]


#: One shelf per pharmacy, rebuilt when the catalogue changes size or when it
#: goes stale. Keyed by pharmacy so a second tenant in the same process can
#: never be served another's rows.
_shelves: dict[int, tuple[Shelf, int, int]] = {}


def _count(db: Session, pharmacy_id: int) -> tuple[int, int]:
    got = db.query(func.count(Product.id), func.max(Product.id)).filter(
        Product.pharmacy_id == pharmacy_id,
        Product.category == "medicine").one()
    return int(got[0] or 0), int(got[1] or 0)


def shelf(db: Session, pharmacy_id: int) -> Shelf:
    """This pharmacy's medicines, indexed, built at most once in a while."""
    held = _shelves.get(pharmacy_id)
    if held is not None:
        made, count, top = held
        if time.monotonic() - made.made_at < FRESH_FOR:
            return made
        if (count, top) == _count(db, pharmacy_id):
            made.made_at = time.monotonic()
            return made
    rows = (db.query(Product)
            .filter(Product.pharmacy_id == pharmacy_id,
                    Product.category == "medicine")
            .all())
    entries = []
    for row in rows:
        # The bracketed half of a name is an alternative name for the same
        # medicine, so it is indexed as one shape with the other: a script
        # written in the brand finds the row filed under the generic.
        entries.append(Entry(id=row.id, name=row.name or "",
                             shape=read_shape(
                                 f"{row.name or ''} {row.active_ingredient or ''} "
                                 f"{row.strength or ''}"),
                             row=row))
    made = Shelf(entries)
    _shelves[pharmacy_id] = (made, *_count(db, pharmacy_id))
    return made


def forget(pharmacy_id: int | None = None) -> None:
    """Drop the held index. For tests, and for anything that reshapes stock."""
    if pharmacy_id is None:
        _shelves.clear()
    else:
        _shelves.pop(pharmacy_id, None)


def score(written: Shape, against: Shape) -> int:
    """How much this row looks like what was written. Higher is closer.

    Every term is a reason somebody could give out loud. A row scoring zero
    is not offered at all, because an unreachable suggestion beside a line
    the reading failed on is worse than no suggestion: it reads as the
    system's best idea.
    """
    if not written.words:
        return 0
    points = 0
    for word, sound in zip(written.words, written.sounds):
        exact = word in against.words
        heard = bool(sound) and sound in against.sounds
        near = any(_distance(word, other) <= (1 if len(word) < 6 else 2)
                   for other in against.words)
        begins = any(other[:4] == word[:4] for other in against.words
                     if len(other) >= 4 and len(word) >= 4)
        if exact:
            points += 6
        elif heard:
            points += 5
        elif near:
            points += 4
        elif begins:
            points += 3
    if not points:
        return 0
    # THE DOSE IS THE DISTINCTION THAT MATTERS. 2,441 of 2,940 rows share a
    # first word with another row, so the figure written on the paper is
    # usually the only thing separating the right shelf from the wrong one.
    if written.doses and against.doses:
        if set(written.doses) & set(against.doses):
            points += 6
        else:
            points -= 3
    if written.pack and written.pack == against.pack:
        points += 1
    if written.form and written.form == against.form:
        points += 1
    return max(points, 0)


def closest(db: Session, pharmacy_id: int, written: str,
            limit: int = 3) -> list[Product]:
    """The catalogue rows a written medicine is most likely to be about."""
    shape = read_shape(written)
    if not shape.words:
        return []
    ranked = []
    for entry in shelf(db, pharmacy_id).reachable(shape):
        got = score(shape, entry.shape)
        if got:
            # Shorter name first on a tie: a plain row beats a combination
            # that happens to contain the same word.
            ranked.append((got, -len(entry.name), entry.row))
    ranked.sort(key=lambda got: (-got[0], got[1]))
    return [row for _, _, row in ranked[:limit]]


def look_up(db: Session, pharmacy_id: int, text: str,
            limit: int) -> list[Product]:
    """The shortlist for a whole page of words.

    Each line of the OCR text is asked about separately and the answers are
    merged, because a page is not one medicine: scoring every row against
    every word on the sheet at once lets a patient's surname decide which
    tablets are offered.
    """
    found: dict[int, Product] = {}
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        for row in closest(db, pharmacy_id, line, limit=6):
            found.setdefault(row.id, row)
        if len(found) >= limit:
            break
    return list(found.values())[:limit]


def strength_of(row: Product) -> str:
    """The strength to show for a row, whether or not the column holds it.

    Filled in on 8 of 2,940 rows at the pharmacy this was measured on. The
    figure is in the name instead, so that is where it is read from when the
    column is empty - otherwise every "Did you mean" row offers a medicine
    with no dose on it, which is not a question anybody can answer.
    """
    said = (row.strength or "").strip()
    if said:
        return said
    doses = read_shape(row.name or "").doses
    return " / ".join(doses[:2])
