"""The national drug code book, loaded from what the funders publish.

    python -m app.importers.drug_code_book --file "DRUG CODE DICTIONARY.xlsx"
    python -m app.importers.drug_code_book --file … --apply
    python -m app.importers.drug_code_book --file a.xlsx --file b.xlsx --apply

WHY THIS EXISTS

A claim line is adjudicated on the drug code and the pharmacy had no book to
read one out of. Measured on this installation: of the 1,480 medicines Care
Xpress has actually dispensed, 793 carry no code at all and 606 carry a code
that cannot be a drug code - a four or five digit number out of the pharmacy's
own catalogue, sitting in the field a funder adjudicates on. Eighty-one could
be a real code. That is 94% of what goes over the counter unidentifiable to a
funder, and it is the other half of why every claim came back a shortfall.

NINE FILES, ONE BOOK

Nine funders published nine spreadsheets, which looks like nine code systems
and is not. Of the 3,234 medicines named by more than one of them, 2,820 carry
the same code at every funder. Alliance Health's own file settles it: its
columns are "H263 Code" and "Alliance Health Code", and the second is the first
with the leading zeros taken off.

So the book is loaded once and `listed_by` records which funders publish each
code. Where a funder genuinely differs, that belongs in `SchemeProductCode`,
which is per (scheme, product) and already exists.

THE PADDING IS THE WHOLE BALL GAME

Their files disagree about it and only about it: Alliance writes 000127, BonVie
writes 127. The padded six-digit form is the real one, Excel having read the
code as a number and eaten the zeros. `scheme_codes.nappi_shaped` refuses
anything under six digits, and Alliance rejected a live claim on 18 October
2026 - "A21 Drug/Tariff code/ICD not found" - against a four-digit code. Every
code is padded here, on the way in, once.

WHAT IT DOES NOT DO

It does not touch a single product. Matching shelf labels to published
descriptions by text was measured before this was written and it is not safe:
it put "1ML SYRINGE PROCEDURE" against a box of needles, and proposed a
different code for a medicine that already had a valid one. A wrong code is
worse than a missing one and does not look worse. So this loads the book, and
`services/code_proposals` suggests from it; writing a code against a medicine
stays a decision a person makes, at the counter or on the review screen.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter

from ..database import SessionLocal
from ..models import DrugCode
from ..tenancy import unscoped

#: The same funder under two names. The nine-sheet dictionary heads First
#: Mutual's sheet "FMH" and their own file is called "FIrst mutual DRUG CODES",
#: so without this `listed_by` reports one funder twice and a pharmacy asking
#: "does First Mutual publish this code" gets the answer under a name it does
#: not recognise.
ALIASES = {
    "FMH": "FIRST MUTUAL",
    "FIRST MUTUAL HEALTH": "FIRST MUTUAL",
    "ALLIANCE HEALTH": "ALLIANCE",
}


#: Words that say nothing about WHICH medicine this is: the dose form, the
#: pack, the packaging. A published description and a shelf label disagree
#: about all of them and agree about the molecule.
FORM_WORDS = {
    "tablets", "tablet", "tabs", "tab", "caplets", "caplet", "capsules",
    "capsule", "caps", "cap", "syrup", "syr", "linctus", "suspension", "susp",
    "injection", "inj", "vial", "vials", "ampoule", "ampoules", "amp",
    "cream", "ointment", "oint", "gel", "drops", "drop", "solution", "soln",
    "spray", "sachet", "sachets", "suppositories", "suppository", "supp",
    "powder", "lotion", "shampoo", "pessary", "pessaries", "patch", "patches",
    "nasal", "eye", "ear", "oral", "topical", "coated", "mr", "sr", "cr",
    "xl", "er", "la", "forte", "plus", "with", "water", "for", "and", "the",
    "of", "pkt", "pack", "box", "bottle", "tube", "singles",
}


def pad(raw) -> str:
    """A published code in the form a funder adjudicates on.

    Six digits, zero-padded. Excel reads a code as a number, so one file's
    000127 is another's 127 and they are the same medicine. Returns "" for
    anything that is not a plain number, which is how the twelve prose entries
    in the Cimas sheet are left out rather than loaded as codes.

    THE PADDING IS ON THE VALUE, NOT THE TEXT, and it refuses what will not
    fit in six. `zfill` alone returned a cell unchanged whenever it was
    already longer, so two kinds of bad cell went straight through:

    * Cimas writes "0010119" for Acular, which is 010119 carrying one extra
      leading zero. In a zero-padded numeric field a leading zero means
      nothing, so reading it as its value is a correction and not a guess -
      and 010119 is independently Acular's code at Generation.
    * Row 928 of the same sheet holds the integer 2173002174002470: three
      codes typed into one cell with nothing between them, by which point
      Excel has eaten the first one's leading zeros. That cannot be read back
      and is refused here - see `refused_in`.

    SQLite accepted both without complaint. Postgres refused the long one with
    `value too long for type character varying(12)`, which is the only reason
    either was ever seen, and is the reason this importer is never again
    proved by a local run alone.
    """
    text = str(raw or "").strip()
    if text.endswith(".0"):
        text = text[:-2]
    # A cell holding several codes - Cimas writes "015223  015085  015087" for
    # one description, which is three pack sizes of one medicine. Each is a
    # code in its own right; see `codes_in`.
    text = text.split()[0] if text.split() else ""
    if not text.isdigit():
        return ""
    value = str(int(text))
    return value.zfill(6) if len(value) <= 6 else ""


def refused_in(raw) -> list[str]:
    """What a code cell holds that cannot be read as a code at all.

    Listed rather than guessed at, which is this importer's rule everywhere
    else and `code_proposals`' rule for the same reason: a wrong code is worse
    than a missing one and it does not look worse. Three cells in thirty
    thousand, all three in one funder's sheet, and each one is a cell somebody
    has to open rather than a defect this can repair.
    """
    out = []
    for part in str(raw or "").replace(",", " ").replace("/", " ").split():
        text = part[:-2] if part.endswith(".0") else part
        if text.isdigit() and len(str(int(text))) > 6:
            out.append(text)
    return out


def codes_in(raw) -> list[str]:
    """Every code in one cell. Cimas puts three in 272 of them.

    Separated by spaces, by commas, or by a slash - First Mutual writes
    "2525/2279" against Cardio Aspirin, meaning both codes answer for it. A
    slash is safe to split on HERE and nowhere else: this is the code column,
    a code is digits, and `pad` refuses anything that is not. In a description
    a slash means a combination strength - "10/1000MG" - and splitting that
    would be wrong, which is why this is not applied to the other column.
    """
    out = []
    for part in str(raw or "").replace(",", " ").replace("/", " ").split():
        code = pad(part)
        if code and code not in out:
            out.append(code)
    return out


def strengths_in(text: str) -> str:
    """The dose figures in a description, sorted, as one comparable string.

    A SET rather than a sequence because a combination is written in either
    order: "10/1000MG" at one funder and "1000/10MG" at the next. Sorted so
    the two produce the same string.
    """
    found: set[str] = set()
    body = str(text or "").lower()
    for combo, unit in re.findall(
            r"((?:\d+(?:[.,]\d+)?/)+\d+(?:[.,]\d+)?)\s*(mg|mcg|ug|g|ml|iu|%)",
            body):
        for part in combo.split("/"):
            found.add(f"{float(part.replace(',', '.')):g}{unit}")
    for num, unit in re.findall(
            r"(\d+(?:[.,]\d+)?)\s*(mg|mcg|ug|g|ml|l|iu|%)", body):
        found.add(f"{float(num.replace(',', '.')):g}{unit}")
    return " ".join(sorted(found))[:120]


#: What a description says the medicine IS, by the words that name a dose
#: form. `FORM_WORDS` above throws all of these away before matching, which is
#: right for telling two spellings of one medicine apart and WRONG as the last
#: word on the subject:
#:
#:     NEXIUM(ESOMEPRAZOLE) 40MG INJ 10S   ->  011358
#:     the book, for 011358:  "ESOZ 40MG (ESOMEPRAZOLE) TABLETS 10S"
#:
#: One is a vial and one is a box of tablets. Stripped of "inj" and "tablets"
#: the two labels are the same medicine at the same dose, the match is perfect,
#: and the funder is asked to pay for the wrong thing. Found in a sample of
#: twenty-two proposals on the live catalogue, twice.
#:
#: Grouped coarsely and on purpose. The question this answers is not "which
#: form is it" but "could these two possibly be the same package", and a rule
#: fine enough to tell a caplet from a tablet would refuse correct matches all
#: day - which is the failure that teaches a dispenser to click past a warning.
FORM_CLASSES = {
    "inject": ("inj", "injection", "injections", "injectable", "vial",
               "vials", "ampoule", "ampoules", "amp", "amps", "iv", "im"),
    "oral solid": ("tab", "tabs", "tablet", "tablets", "caplet", "caplets",
                   "cap", "caps", "capsule", "capsules", "dispersible"),
    "liquid": ("syrup", "syr", "suspension", "susp", "linctus", "elixir",
               "solution", "soln", "liquid", "mixture", "emulsion"),
    #: "topical" ITSELF belongs here, and its absence was a silent hole:
    #: the word is in `FORM_WORDS`, so `match_key` strips it and it never
    #: reaches the key - but it was in no group, so `form_of` did not see it
    #: either and a label reading "ACYCLOVIR TOPICAL 20G" said nothing about
    #: its form. It was given 020735, "ACYCLOVIR 200MG TABLETS".
    "topical": ("cream", "ointment", "oint", "gel", "lotion", "shampoo",
                "paste", "liniment", "topical"),
    # The abbreviations matter as much as the words here, because this is one
    # of the `UNMISTAKABLE` forms: a label reading "SUPPOS" that this does not
    # recognise counts as silent, and silence against a suppository is treated
    # as a conflict - so a missing spelling turns a correct match into a
    # refusal rather than into a wrong code.
    "suppository": ("suppository", "suppositories", "suppos", "supp", "supps",
                    "pessary", "pessaries", "pess", "enema", "enemas"),
    "inhaled": ("inhaler", "inhalation", "nebules", "nebuliser", "puffs",
                "mdi", "turbuhaler", "accuhaler", "evohaler"),
    "drops": ("drops", "drop", "eye", "ear", "otic", "ophthalmic"),
    "patch": ("patch", "patches", "transdermal"),
    "sachet": ("sachet", "sachets", "powder", "granules", "effervescent"),
    #: MODIFIED RELEASE IS A DIFFERENT ARTICLE AND A DIFFERENT CODE.
    #: `FORM_WORDS` strips "sr", "cr", "mr", "xl" and "er" before matching,
    #: so an immediate-release tablet and a sustained-release one reduce to
    #: the same words at the same dose and the book's two codes for them
    #: become one ambiguous set. Found on the live catalogue:
    #:
    #:     CARBAMAZEPINE CR 200MG 50'S   002383
    #:     CARBAMAZEPINE 200MG TABS      002421
    #:     METFORMIN 500MG SR            021262
    #:     METFORMIN 500MG TABLETS       021272
    #:
    #: Two-letter abbreviations only where they are unambiguous: "la" and
    #: "od" are left out, because they occur in ordinary words and in a
    #: description split on punctuation they would mark half the book.
    "modified release": ("sr", "cr", "mr", "xl", "er", "xr", "retard",
                         "modified", "sustained", "prolonged", "slow"),
}

_FORM_OF_WORD = {word: group
                 for group, words in FORM_CLASSES.items() for word in words}


def form_of(text: str) -> set[str]:
    """Which dose form(s) a description declares, or an empty set.

    EMPTY IS NOT A DISAGREEMENT. Most published descriptions name no form at
    all - "AMLODIPINE 10MG" - and most shelf labels do. A rule that demanded a
    form on both sides would refuse the great majority of correct matches, so
    this is only ever consulted to find a CONTRADICTION: see `form_conflict`.
    """
    body = re.sub(r"[()\[\]/,.]", " ", str(text or "").lower())
    found = set()
    for word in body.split():
        group = _FORM_OF_WORD.get(word)
        if group:
            found.add(group)
    return found


#: Forms a pharmacy's own shelf label never leaves out.
#:
#: A LABEL IS ALLOWED TO BE SILENT ABOUT MOST FORMS AND NOT ABOUT THESE.
#: "CEFACLOR 250MG/5ML [SUN]" says nothing about being a suspension and
#: "NEOSTIGMINE 2.5MG/ML METHYLSULPHATE" says nothing about being an ampoule,
#: because the dose figures already say it to anybody who dispenses - so
#: silence about a liquid or an injection is normal and refusing it would
#: refuse correct matches by the hundred.
#:
#: Nobody writes a pessary, a patch, an enema or a suppository without saying
#: so. Found on the live catalogue:
#:
#:     PARACETAMOL (ANTALGIC) 500MG 100S  ->  "PARACETAMOL 500MG SUPPOSITORIES"
#:
#: A hundred tablets took the code for suppositories, because our label named
#: no form at all and `form_conflict` needs both sides to speak. These are the
#: forms where one side speaking is enough.
RELEASE = "modified release"

UNMISTAKABLE = frozenset({"suppository", "patch", "inhaled",
                          #: And modified release, for the same reason: a
                          #: pharmacy writes CR, SR or XL on the label when
                          #: that is what the box says, and the price and the
                          #: code both differ from the plain tablet. A
                          #: description that says nothing is a plain tablet.
                          "modified release"})


def form_conflict(ours: set[str], theirs: set[str]) -> bool:
    """Whether these two cannot be the same package.

    True only when BOTH sides have said what they are and they share nothing.
    A vial against a box of tablets is a conflict; a vial against a
    description that says nothing is not, because the book routinely says
    nothing and refusing those would be refusing the book.
    """
    if not theirs:
        return False
    if not ours:
        # ONE SIDE IS ENOUGH FOR THESE. See `UNMISTAKABLE`. Only where the
        # book says NOTHING BUT an unmistakable form: a code published as both
        # a tablet and a suppository is not evidence about which this is, and
        # refusing it would lose the tablet too.
        return theirs <= UNMISTAKABLE
    # MODIFIED RELEASE IS A DIMENSION AND NOT A MEMBER, so it is compared on
    # its own. Overlap is the wrong test for it: a CR tablet and a plain
    # tablet are both "oral solid", they intersect, and the conflict is never
    # seen. Cimas publish four codes for carbamazepine 200mg -
    #
    #     002217  CARBAMAZEPINE TABLETS  200MG TABLETS
    #     002310  CARBAMAZEPINE TABLETS  200MG TABLETS
    #     002384  CARBAMAZEPINE TABLETS)  200MG CR
    #     002385  CARBAMAZEPINE TABLETS  200MG TABLETS
    #
    # - and a plain 200mg tablet has to refuse the third. Asked this way the
    # other three are left, which is one medicine under three codes and a
    # question `settle` can answer.
    if (RELEASE in ours) != (RELEASE in theirs):
        return True
    ours, theirs = ours - {RELEASE}, theirs - {RELEASE}
    if not ours or not theirs:
        # One of them said only how it releases. That is agreement about the
        # release and silence about everything else, which is not a conflict.
        return False
    return not (ours & theirs)


#: How many of a label's leading words have to be recognised by the book.
#:
#: TWO, AND IT IS NOT A ROUND NUMBER. One is too few: "APO-IMIPRAMINE 50MG
#: 1000S" leads with the maker's prefix and the book says "IMIPRAMINE 50MG
#: TABLETS", so a one-word rule refuses a correct match. Three starts reaching
#: into the pack and the strength, where the book has no reason to agree.
HEAD_WORDS = 2


def head_words(text: str, count: int = HEAD_WORDS) -> set[str]:
    """The opening words of a label - the ones that name the thing itself.

    WHY THE FRONT IS SPECIAL, when `match_key` deliberately sorts the rest
    into a set. A pharmacy's shelf label leads with the thing itself - the
    molecule or the brand - and qualifies it afterwards with the pack, the
    maker and the dose. The subset tier in `code_proposals` lets the book say
    LESS than our label, which is what makes it work on "AMLODIPINE 10MG 100S
    (AMLOVAR)", and it is also what let this through on the live catalogue:

        HALF DARROWS H/C 5% DEXTROSE 1000ML  ->  "DEXTROSE 5% 1000ML"

    The book's words are a subset of ours and every dose figure agrees. The
    extra words are not a brand or a pack - they are the name of a DIFFERENT
    FLUID, and half-strength Darrow's in 5% dextrose is not 5% dextrose. The
    book's row has to share one of our opening words for the match to be about
    the same medicine at all, and "DEXTROSE" is neither "HALF" nor "DARROWS".
    """
    body = re.sub(r"[()\[\]]", " ", str(text or "").lower())
    out: set[str] = set()
    for word in re.split(r"[^a-z]+", body):
        if len(word) > 2 and word not in FORM_WORDS:
            out.add(word)
            if len(out) >= count:
                break
    return out


def label_of(name: str, strength: str = "") -> str:
    """The text to match a medicine on: its name, completed from its record.

    A SHELF LABEL IS NOT THE WHOLE RECORD, and this product spent a long time
    behaving as though it were. `match_key` and `strengths_in` read `name`,
    and `name` is what a dispenser types to find something - so at Care Xpress
    there are catalogue lines that read

        IBUPROFEN            strength 400mg   dosage_form TABLET
        CARVEDILOL           strength 12.5mg  dosage_form TABLET
        OMEPRAZOLE           strength 20mg    dosage_form CAPSULE

    and the matcher saw one word. The book answers with every strength the
    molecule is published at - carvedilol at 25, 12.5, 6.25 and 3.125mg - the
    set is ambiguous, and 1,257 pairs on the live estate were set aside as
    undecidable while the deciding fact sat in the next column.

    ONLY WHAT IS MISSING IS ADDED, and that is the whole safety of it. Where
    the name already carries a dose figure, the column is NOT appended: if the
    two disagree - "ATORVASTATIN 10MG" against a column reading 20mg - the
    appended text would produce the dose set "10mg 20mg", which matches
    nothing, and a medicine that used to match correctly would silently stop.
    The name wins because it is what the dispenser reads off the shelf.

    IT ALSO MAKES THE MATCHER REFUSE THINGS IT USED TO OFFER, which is the
    other half of being right. "METFORMIN" with a column reading 850mg was
    being offered the 500mg codes; completed, it matches none of them, which
    is the true answer and leaves the line for a person.

    THE STRENGTH ONLY, AND NEVER THE DOSAGE FORM. `match_key` keeps every word
    over two letters that is not in `FORM_WORDS`, and it strips a dose figure
    outright - so "400mg" appended to a name vanishes from the key and is read
    by `strengths_in`, exactly as wanted, while "LIQUID" or "EACH" appended
    from a `dosage_form` column becomes PART OF THE KEY and the medicine then
    matches nothing at all. Measured: appending the form took Alliance from
    454 proposals to 17, silently, because the key gained a word no published
    description has. The form is a separate argument to `for_one`, where it
    reaches `form_of` and nothing else.
    """
    text = str(name or "").strip()
    if not strengths_in(text) and str(strength or "").strip():
        text = f"{text} {str(strength).strip()}"
    return text


#: What a `dosage_form` column means where `form_of` does not know the word.
#: Deliberately a set of several forms rather than one: ORAL is "swallowed,
#: and not a cream, a vial or a drop", which is a real constraint and not a
#: guess at which oral form it is.
SWALLOWED = frozenset({"oral solid", "liquid", "sachet"})

FORM_COLUMN = {
    "oral": SWALLOWED,
    "oral solid": SWALLOWED,
    "topical": frozenset({"topical"}),
}


def packs_in(text: str) -> set[str]:
    """The counts and the sizes a description carries, which `match_key` drops.

    `match_key` deletes "30S", "1000`S" and "x30" on purpose: a pack is not
    which medicine something is, and two pack sizes of one tablet have to
    reduce to the same words or nothing matches at all. For an AMBIGUOUS set
    the pack is the entire question - the funder has published a code per pack
    of the same tablet - so the thing thrown away is the thing needed, and it
    is read back here rather than by weakening the key.

    Dimensions too, which are not strengths to `strengths_in` (its units are
    mg, mcg, g, ml, iu and %) and so vanish completely:

        GAUZE SWABS 100MM X100MM 100S   ours
        GAUZE SWABS 75MM X 75MM         605350
        GAUZE SWABS 100MM X 100MM       608390

    two words each, indistinguishable, and one of them is the right code.
    """
    body = str(text or "").lower()
    out = set()
    for n in re.findall(r"\b(\d+)\s*['`\u2019]?s\b", body):
        out.add(f"{int(n)}s")
    for n in re.findall(r"\bx\s*(\d+)\b", body):
        out.add(f"{int(n)}s")
    for n, unit in re.findall(r"(\d+(?:[.,]\d+)?)\s*(mm|cm)\b", body):
        out.add(f"{float(n.replace(',', '.')):g}{unit}")
    return out


def form_from(dosage_form: str, name: str = "") -> set[str]:
    """The dose form a record states, where its name does not state one.

    Same rule as `label_of`: the name wins. A line reading "AMOXIL SYRUP"
    whose `dosage_form` column says CAPSULE is a syrup, because the name is
    what the dispenser read off the shelf and the column is what somebody once
    typed into a catalogue.

    AND THE COLUMN'S OWN VOCABULARY IS NOT THE BOOK'S. The commonest value at
    Care Xpress is ORAL, on 3,763 catalogue lines, and `form_of` does not know
    the word - so the record read as silent and a cream was never refused
    against a tablet. ORAL does not say which oral form it is, but it rules
    out every form that is not swallowed, which is the whole of what is needed
    here: "ACYCLOVIR 200MG 25S" was being offered three TOPICAL CREAM codes
    and an EYE OINTMENT.
    """
    return (form_of(name) or form_of(dosage_form)
            or FORM_COLUMN.get(str(dosage_form or "").strip().lower(), set()))


def match_key(text: str) -> str:
    """The words that name the medicine, in a fixed order.

    Sorted, because a shelf label writes the brand first and the published
    description writes the molecule first. The brand in brackets is kept: the
    funders' own files use the brand at one and the molecule at another, so
    whichever the pharmacy wrote is the one that has to be able to match.
    """
    body = re.sub(r"[()\[\]]", " ", str(text or "").lower())
    body = re.sub(r"\b\d+\s*['`’]?s\b", " ", body)      # 30S, 1000`S
    body = re.sub(r"\bx\s*\d+\b", " ", body)                 # x30
    body = re.sub(r"(?:\d+(?:[.,]\d+)?/)+\d+(?:[.,]\d+)?", " ", body)
    body = re.sub(r"\d+(?:[.,]\d+)?\s*(mg|mcg|ug|g|ml|l|iu|%)\b", " ", body)
    words = [w for w in re.split(r"[^a-z]+", body) if len(w) > 2]
    return " ".join(sorted(set(w for w in words if w not in FORM_WORDS)))[:220]


def read_sheet(path: str, sheet, funder: str,
               refused: list[dict] | None = None) -> list[dict]:
    """Every (code, description) pair on one sheet, however it is laid out.

    THE COLUMNS ARE FOUND RATHER THAN NUMBERED. Their nine sheets head the code
    column "Drug Code", "DRUG CODE", "tariff_code", "H263 Code", "F" and, in
    two of them, nothing at all; First Mutual puts the NAME first and the code
    second, which read positionally would load every description as a code and
    every code as a name.
    """
    rows = [[("" if c is None else str(c).strip()) for c in raw]
            for raw in sheet.iter_rows(values_only=True)]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []

    def columns(line: list[str]) -> tuple[int, int]:
        """Where the code and the description are, by their headings."""
        head = [h.lower() for h in line]

        def find(*names) -> int:
            for n in names:
                for i, h in enumerate(head):
                    if n in h:
                        return i
            return -1

        return (find("drug code", "tariff_code", "h263", "code", "tariff"),
                find("description", "drug name", "name"))

    # THE HEADER IS NOT ALWAYS THE FIRST ROW. First Mutual's file opens with
    # the title "FIRST MUTUAL HEALTH CODES" and puts "DRUG NAME | CODE"
    # underneath it - and that title contains the word "codes", so read as a
    # header it names column 0 the code column. It is the name column. Read
    # that way the file loaded 39 of its 1,046 rows, the 39 being the ones
    # whose NAME happened to be a number, and nobody would have noticed.
    #
    # So the first few rows are tried and the one that names BOTH columns wins.
    head_at = code_at = desc_at = -1
    for n, line in enumerate(rows[:5]):
        c, d = columns(line)
        if c >= 0 and d >= 0 and c != d:
            head_at, code_at, desc_at = n, c, d
            break
    if head_at < 0:
        # A sheet that heads neither column, which is the common case once the
        # headings are ignored: the code is first and the description second.
        # The first row is a header where its first cell is not a code - the
        # word "F", which is how two of these sheets head the code column.
        code_at, desc_at = 0, 1
        head_at = 0 if not pad(rows[0][0] if rows[0] else "") else -1
    body = rows[head_at + 1:] if head_at >= 0 else rows

    out: list[dict] = []
    for row in body:
        if max(code_at, desc_at) >= len(row):
            continue
        desc = row[desc_at].strip()
        if not desc or desc.lower() in ("description", "drug name", "name",
                                        "drug description"):
            continue
        # WHAT COULD NOT BE READ IS COLLECTED, NOT DROPPED SILENTLY. The
        # caller passes a list in; three cells in thirty thousand land in it,
        # and a run that says nothing about them is how they stayed invisible
        # until Postgres refused one outright.
        if refused is not None:
            for bad in refused_in(row[code_at]):
                refused.append({"funder": ALIASES.get(funder, funder),
                                "code": bad, "description": desc[:220]})
        for code in codes_in(row[code_at]):
            out.append({"code": code, "description": desc[:220],
                        "match_key": match_key(desc),
                        "strengths": strengths_in(desc),
                        "funder": ALIASES.get(funder, funder)})
    return out


def read_file(path: str,
              refused: list[dict] | None = None) -> list[dict]:
    """Every pair in a workbook, whichever of the two shapes it has.

    A sheet per funder - the nine-sheet dictionary - or one funder per file,
    which is how Cellmed, Alliance and First Mutual sent theirs. The funder's
    name is the sheet's where the sheet is named after one and the file's
    otherwise, so "Sheet0" does not end up in `listed_by`.
    """
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    stem = re.sub(r"[^A-Za-z ]+", " ", path.split("/")[-1].split("\\")[-1])
    # "xlsx" and "drug"/"codes" are in every one of these filenames and name
    # no funder, so they do not belong in `listed_by`.
    noise = {"xlsx", "xls", "drug", "drugs", "code", "codes", "list", "file",
             "master", "dictionary", "updated", "autosaved", "all", "medical",
             "aid", "and", "for", "nh"}
    words = [w for w in stem.upper().split() if w.lower() not in noise]
    stem = " ".join(words[:3]).strip() or "UNNAMED"
    out: list[dict] = []
    for name in book.sheetnames:
        anonymous = re.fullmatch(r"(sheet\d*|worksheet|drug file|\s*)",
                                 name.strip().lower())
        out.extend(read_sheet(path, book[name],
                              stem if anonymous else name.upper(),
                              refused=refused))
    book.close()
    return out


def load(db, rows: list[dict], *, source: str, country: str = "ZW",
         apply: bool = False) -> dict:
    """Put the book in the table. Counts what it would do unless applied."""
    with unscoped():
        held = {(d.country, d.code, d.description): d
                for d in db.query(DrugCode).filter(
                    DrugCode.country == country).all()}

    # One row per (code, description), with every funder that publishes it.
    folded: dict[tuple, dict] = {}
    for row in rows:
        key = (country, row["code"], row["description"])
        at = folded.setdefault(key, {**row, "funders": set()})
        at["funders"].add(row["funder"])

    added = changed = same = 0
    for key, row in folded.items():
        listed = ",".join(sorted(row["funders"]))[:200]
        found = held.get(key)
        if found is None:
            added += 1
            if apply:
                db.add(DrugCode(country=country, code=row["code"],
                                description=row["description"],
                                match_key=row["match_key"],
                                strengths=row["strengths"],
                                listed_by=listed, source=source, active=True))
            continue
        # A RE-RUN OVERWRITES THE DERIVED FIELDS AND NOT `active`. A code a
        # pharmacy has withdrawn stays withdrawn; a match key improved by a
        # later edit is recomputed for everything the next load touches.
        wants = {"match_key": row["match_key"], "strengths": row["strengths"],
                 "listed_by": listed}
        if any(getattr(found, k) != v for k, v in wants.items()):
            changed += 1
            if apply:
                for k, v in wants.items():
                    setattr(found, k, v)
                found.source = source
        else:
            same += 1

    if apply:
        db.commit()
    return {"added": added, "changed": changed, "unchanged": same,
            "pairs": len(folded), "rows": len(rows)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", action="append", required=True,
                        help="a published list, as .xlsx. Repeatable.")
    parser.add_argument("--country", default="ZW",
                        help="ISO code. The book is national.")
    parser.add_argument("--source", default="",
                        help="which edition this is, for the record")
    parser.add_argument("--apply", action="store_true",
                        help="write it. Without this, nothing is changed.")
    args = parser.parse_args(argv)

    rows: list[dict] = []
    refused: list[dict] = []
    for path in args.file:
        got = read_file(path, refused=refused)
        print(f"{len(got):>6} rows from {path.split('/')[-1]}")
        rows.extend(got)
    if not rows:
        print("Nothing readable. Expected a code column and a description.")
        return 1

    funders = Counter(r["funder"] for r in rows)
    print(f"\n{len(rows)} rows, {len({r['code'] for r in rows})} distinct codes, "
          f"from {len(funders)} list(s)")
    for f, n in funders.most_common():
        print(f"  {f:<34} {n}")

    db = SessionLocal()
    try:
        out = load(db, rows, source=args.source or "published lists",
                   country=args.country, apply=args.apply)
    finally:
        db.close()

    print()
    print(f"  {out['added']} to add, {out['changed']} to update, "
          f"{out['unchanged']} already right")
    print("  No product was touched. A code is written against a medicine by "
          "somebody who has looked at both - see services/code_proposals.")
    if refused:
        # NAMED, EVERY TIME, APPLIED OR NOT. A code is six digits; a cell
        # holding more is codes run together, and the leading zeros of the
        # first are already gone. Somebody has to open the sheet.
        print()
        print(f"  {len(refused)} cell(s) hold something that cannot be read "
              "as a code and were left out rather than guessed at:")
        for bad in refused:
            print(f"    {bad['funder']:<14} {bad['code']:<20} "
                  f"{bad['description'][:42]}")
    if not args.apply:
        print("  Nothing was written. Run it again with --apply.")
    return 0


if __name__ == "__main__":                                   # pragma: no cover
    sys.exit(main())
