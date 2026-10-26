"""One way of reading what somebody typed into a search box.

WHY THIS EXISTS

Every lookup in this product was written the same way and had the same two
faults.

**A phrase was compared against each field whole.** `Patient.first_name ILIKE
'%Sonia Dumba%'` is false, and so is the same test on `last_name`: there is no
column holding both halves of a person's name. So typing the name off the bag
in front of you found nobody, and a dispenser in a queue concluded the patient
was not on file and registered them again. The same held for "amox 500", for
"machingura a", for a surname and a membership number together. The one place
that had already noticed - the dispensing history - says so in its own comment,
and the fix stayed in that one function.

**A near miss was silence.** "Nothing matches" is the right answer to a search
for somebody who is not there and the wrong answer to a search for somebody
whose name was typed with one letter out of place. The person is at the
counter; the record is in the database; nothing on the screen joins them.

WHAT IS DONE ABOUT IT

`words` splits what was typed. `narrowed` makes every word match somewhere,
which is the rule a person expects: more typing narrows the list rather than
emptying it. `close_to` is the second pass, run only where the first found
nothing, and it answers in the shape a screen can offer back - "Do you mean
...?" - rather than correcting anybody silently.

NOTHING HERE IS CLEVER ON PURPOSE. There is no trigram index, no stemming and
no spell dictionary, because this runs on SQLite in a dispensary and on
Postgres in the cloud and the two must not disagree about what a search found.
See `qa/a-migration-runs-on-postgres-too.py` for why that matters.
"""
from __future__ import annotations

from difflib import SequenceMatcher

from sqlalchemy import or_

#: How many words of a query are used. A sixth word narrows nothing that the
#: first five have not already narrowed, and each one is another OR across
#: every column in the list.
MOST_WORDS = 5

#: How alike two strings have to be before one is offered as the other.
#:
#: MEASURED AGAINST THE MISTAKES PEOPLE ACTUALLY MAKE, not chosen. A letter
#: doubled, dropped, swapped or mistyped scores between 0.80 and 0.95 on
#: `SequenceMatcher`: amoxycilin/amoxycillin 0.95, paracetamal/paracetamol
#: 0.91, machingure/machingura 0.90, sonai/sonia 0.80. Two different names of
#: a similar shape score 0.67: dube/dumba, simba/simbarashe. The gap between
#: those two groups is where this sits, and the low side of it, so that
#: amoxil/amoxycillin at 0.71 is offered rather than lost.
CLOSE_ENOUGH = 0.70

#: Below this length a word is matched from the front or not at all.
#:
#: Three letters are too few to be wrong in an interesting way and too few to
#: tell two words apart: at any useful threshold "abc" is near "abd", "cbc"
#: and "aba", none of which anybody meant. A short word that is the start of
#: something was already found by the ordinary search, so nothing is lost.
TOO_SHORT_TO_GUESS = 4

#: How many rows the forgiving pass will look at. It only runs when the strict
#: one found nothing, so it is rare; this is here so that "rare" cannot become
#: "sixteen thousand rows on every keystroke" the day somebody calls it from
#: the wrong place.
MOST_CANDIDATES = 8000


def words(typed: str, most: int = MOST_WORDS) -> list[str]:
    """What was typed, as the words a search should narrow on.

    Punctuation is left alone deliberately: a membership number can carry a
    slash and an ID number a dash, and splitting those apart would turn one
    search into two that each match half the roster.
    """
    return [word for word in (typed or "").split() if word][:most]


def narrowed(query, typed: str, columns, *, most: int = MOST_WORDS):
    """The same query, with every word of `typed` matching one of `columns`.

    AND ACROSS THE WORDS, OR ACROSS THE COLUMNS. "Sonia Dumba" asks for a row
    with Sonia somewhere and Dumba somewhere, which is what a person means by
    typing both; "Dumba 10362109" asks for the name and the membership number
    on one row, which is how somebody checks a card against a record.

    An empty query is returned untouched, because a search box nobody has
    typed in is not a filter.
    """
    for word in words(typed, most):
        like = f"%{word}%"
        query = query.filter(or_(*[column.ilike(like) for column in columns]))
    return query


def slices(word: str, size: int = 3) -> list[str]:
    """Every run of `size` letters in a word, in order.

    A misspelling keeps most of these. "amoxil" and "amoxycillin" share `amo`
    and `mox`; "machingura" survives a dropped letter anywhere but the first
    two. They are what the database is asked for before anything is compared
    properly, because comparing properly means pulling rows into Python and a
    catalogue is sixteen thousand of them.
    """
    word = (word or "").strip()
    if len(word) <= size:
        return [word] if word else []
    return [word[at:at + size] for at in range(len(word) - size + 1)]


def roughly(query, typed: str, columns, *, cap: int = MOST_CANDIDATES):
    """The same query, cut down to rows that could be a spelling of `typed`.

    THE CHEAP HALF OF A FORGIVING SEARCH. A row that shares not one run of
    three letters with the longest word somebody typed is not a near miss,
    and asking the database that question costs one indexless scan rather
    than eight thousand string comparisons in Python.

    It is deliberately generous: this is the net, and `close_to` is the
    judgement. A query with nothing in it narrows nothing, which would hand
    the whole table to the caller, so it comes back with no rows instead.
    """
    longest = max(words(typed), key=len, default="")
    bits = slices(longest)
    if not bits:
        return query.filter(False)
    tests = [column.ilike(f"%{bit}%") for bit in bits for column in columns]
    return query.filter(or_(*tests)).limit(cap)


def _alike(wanted: str, candidate: str) -> float:
    """How close two strings are, 0 to 1, cheaply and in one direction.

    A candidate much longer or much shorter than what was typed cannot be a
    spelling of it, and saying so before the comparison is what keeps this
    affordable over a whole catalogue.
    """
    if not candidate:
        return 0.0
    if len(wanted) < TOO_SHORT_TO_GUESS:
        return 1.0 if candidate.startswith(wanted) else 0.0
    short, long = sorted((len(wanted), len(candidate)))
    if long > short * 2 + 4:
        return 0.0
    return SequenceMatcher(None, wanted, candidate).ratio()


def close_to(typed: str, rows, said, *, most: int = 3,
             floor: float = CLOSE_ENOUGH) -> list:
    """The rows whose words are near enough to what was typed to be offered.

    `rows` is whatever the caller has - model objects, tuples, anything - and
    `said` turns one of them into the text to compare against. The rows come
    back in the order they are worth offering, best first, and an empty list
    means nothing was close, which is a real answer and is said as one.

    MATCHED WORD BY WORD, FOR THE SAME REASON `narrowed` IS. "Sonai Dumba"
    against "Sonia Dumba" is two words, one of them perfect; compared whole it
    scores lower than the same mistake in a single-word name would, and a
    patient with two names would need to be typed more carefully than a
    patient with one.
    """
    wanted = [word.lower() for word in words(typed)]
    if not wanted:
        return []

    scored = []
    for seen, row in enumerate(rows):
        if seen >= MOST_CANDIDATES:
            break
        haystack = [part.lower() for part in (said(row) or "").split() if part]
        if not haystack:
            continue
        # Each typed word takes its best match among the row's own words, and
        # the row is scored on the worst of those: a row that answers one word
        # well and ignores the other is not what was asked for.
        best = [max((_alike(word, part) for part in haystack), default=0.0)
                for word in wanted]
        score = min(best)
        if score >= floor:
            scored.append((score, seen, row))

    scored.sort(key=lambda row: (-row[0], row[1]))
    return [row for _, _, row in scored[:most]]
