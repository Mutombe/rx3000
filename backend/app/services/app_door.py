"""The app's front door: a phone number and the four digits the shop gave you.

WHAT THIS REPLACES, AND WHY

It was a six digit code texted to the handset. Two things were wrong with that.

The first is practical and total: there is no SMS gateway on this deployment
yet, so the text does not arrive and the door does not open. A sign in screen
whose only route in is a message nobody receives is not a door.

The second is that the code already existed. Every pharmacy here already issues
a patient four digits for the web portal, from the counter, with the person
standing there; `services/portal_pins.py` hashes it and holds the lockout. The
app was asking the same person to prove the same phone a second way. So the app
uses the code the pharmacy gave them, and signing in and linking to that
pharmacy become one act instead of two, which is also the honest description of
what happened: the counter identified them and issued digits.

A driver's door is the same door. Their code is on the same columns, issued the
same way, and the round their code opens is the round they are driving.

WHY A DOOR IS NOT `portal_pins.check`

A phone number is not one row. One number can be on three pharmacies' patient
records, and the person types the code ONE pharmacy gave them. `check` verifies
and counts a failure in the same breath, which would mean that typing the right
code at pharmacy A counted a wrong try at B and C: two honest sign ins and the
patient is locked out everywhere, by the system, for being right.

So the rule here, and it is the whole module:

    ASK EVERY CANDIDATE FIRST. Count a failure only where the answer was no
    EVERYWHERE, and then count it against every candidate, because at that
    point somebody is guessing at that number's code and all of them are the
    thing being guessed at.

WHAT IT WILL NOT SAY: ONE SENTENCE FOR EVERY REFUSAL

A number nobody has heard of, a number on a pharmacy's books with the wrong
code typed, a number with no code issued yet, and a number sitting out a
lockout all get the SAME sentence, word for word. Anything else turns the sign
in screen into a way of asking whether a given person uses a pharmacy, which is
the question this product must never answer to somebody typing guesses.

That costs the one courtesy the portals offer, and it is worth naming what is
given up: `portal_pins` tells its user how many tries are left, because a
person who can see the count stops guessing and rings. It can afford to. A
portal link already names its subject, so the count discloses nothing. Here the
count would be the disclosure: "4 tries left" means this number is on a
pharmacy's books and "they do not go together" means it is not.

So no counts, and the one sentence ends where every refusal here has to end,
because nobody at this door has a password to fall back on: ring the pharmacy.
The lockout still happens, silently, and still stops a guesser.

The only exception is four digits that are not four digits, which is a fact
about what the person just typed and about nobody at all.
"""
from __future__ import annotations

from . import portal_pins

#: THE ONLY REFUSAL. Every way of failing at this door says this and nothing
#: else, for the reason in the module note. It names what to do, because for
#: the person who really is locked out that is the only useful half.
NOTHING = ("That number and code do not go together. Ring your pharmacy and "
           "ask for your four digit code.")


class Refused(RuntimeError):
    """Refused, with the sentence to show the person who was refused."""


def open_up(db, candidates: list, code: str) -> list:
    """Try the code against every candidate. Hand back the ones it opened.

    `candidates` are rows carrying `portal_pins`' five columns: `Patient` rows
    for the patient door, `Driver` rows for the driver's. This module knows
    nothing else about them, which is why one door serves both.

    Raises `Refused` rather than returning an empty list, so a caller cannot
    treat "nothing matched" as "nobody asked".
    """
    code = (code or "").strip()
    if not code.isdigit() or len(code) != 4:
        raise Refused("A code is four digits.")

    # No candidates, every candidate locked out, and no candidate with a code
    # are three different situations and one sentence. Nothing about which of
    # them it was reaches the handset.
    with_a_code = [c for c in candidates
                   if portal_pins.has_pin(c) and not portal_pins.locked_for(c)]
    if not with_a_code:
        raise Refused(NOTHING)

    opened: list = []
    for row in with_a_code:
        matched, stale = portal_pins.matches(row, code)
        if matched:
            portal_pins.note_success(db, row, code, stale=stale)
            opened.append(row)

    if opened:
        return opened

    # Nothing matched anywhere. NOW the failure is counted, against each of
    # them, because at this point somebody is guessing at this number's code
    # and every row carrying it is the thing being guessed at.
    #
    # `note_failure` raises the portal's own wording, with the try count in
    # it. That wording is swallowed here and never reaches the handset: see
    # the module note on why the count is the disclosure.
    for row in with_a_code:
        try:
            portal_pins.note_failure(db, row)
        except portal_pins.PortalPinError:
            pass
    raise Refused(NOTHING)
