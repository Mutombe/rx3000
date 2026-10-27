"""What each funder has actually done with a claim carrying no print.

    python -E tools/which_funders_link.py <database-url>
    python -E tools/which_funders_link.py <database-url> --claims

With no argument it reads DATABASE_URL from the environment, which is the
better way round for a hosted database: a connection string typed as an
argument is kept in the shell's history, and this one carries a password.

WHAT THIS IS FOR

`Funder.linking_hours` is nought everywhere, because NH263's 6.3.3 makes the
linking rule conditional on a funder's approval and their specification
provides no way to read that approval - no field on the member lookup, no
column on their register, one sentence in the whole of v1.4. Until they
publish it, every claim is signed, which costs a print taken again at a
counter rather than a refused claim on medicine already out of the door.

The approval is not the only evidence available, though. Every claim this
product has sent is kept with the funder's own answer on it, and
`capture["biometric"]` records which of their three modes it went on: "signed"
for a print, "bypass" for an override, and blank for their linking mode, which
is expressed by sending no biometric object at all. So the history says, per
funder, what that funder's platform has already done with a print-less claim,
and that is a fact rather than paperwork.

READ-ONLY, AND IT SENDS NOTHING

No claim is submitted, no member looked up, no row written. It reads what
their platform has already said. A probe that fired a fresh test claim at
sixty-one funds would create sixty-one claims on their side to answer a
question their own register ought to answer, and a test claim needs a
dispensing, which their platform treats as single-use.

WHAT IT CAN AND CANNOT PROVE

It can prove a negative outright: a funder that has refused a claim for
having no biometric object has not approved the rule, or has not implemented
it, and either way nought is right for that route. First Mutual is the worked
example - NX1233, "no matching biometric verification on record", forty-six
seconds after their own reply said code 130, "Biometric matched to
beneficiary".

It cannot prove a window. A funder that accepted a print-less claim has shown
it will take one; whether it linked that claim to a verification, waived the
requirement entirely, or simply does not check, the reply does not say, and
12, 24 and 36 all look identical from here. So an acceptance is reported as
what it is, permission observed once, and the hours stay theirs to publish.
Nothing here writes to the column.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict

from sqlalchemy import create_engine, text
from sqlalchemy.exc import ArgumentError

#: Their codes and words for "this claim needed a biometric object". NX1233 is
#: the one First Mutual answered; the sentences are kept beside it because
#: their message codes are not a published list and a fund that words it
#: differently is still saying the same thing.
NO_VERIFICATION = ("nx1233", "no matching biometric verification",
                   "has no biometric data", "biometric signature is required",
                   "no match found for biometric")
#: Their stamp saying which estate answered. It arrives on every single
#: rehearsal reply, so it is not a reason for anything.
AN_ESTATE = ("test environment", "test enviroment")


def _said(capture: dict) -> list:
    """Their messages as (kind, sentence), lowercased, estate stamps dropped."""
    out = []
    for row in (capture.get("messages") or []):
        if not isinstance(row, dict):
            continue
        theirs = row.get("theirs") or ""
        sentence = ((row.get("said") or "") + " " + theirs).lower()
        if any(stamp in sentence for stamp in AN_ESTATE):
            continue
        out.append((str(row.get("kind") or "").lower(), sentence.strip()))
    return out


def _wanted_a_print(capture: dict) -> str:
    """The funder's own sentence saying a biometric object was missing."""
    for kind, sentence in _said(capture):
        if kind != "refused":
            continue
        if any(phrase in sentence for phrase in NO_VERIFICATION):
            return sentence
    return ""


def main(url: str, show_claims: bool) -> int:
    # A PLACEHOLDER IS THE LIKELIEST THING TO ARRIVE HERE, and SQLAlchemy
    # answers it with eight frames of its own internals. The URL is the one
    # argument, so the one thing worth saying is which part of it is wrong -
    # and never the string itself, because it carries a password.
    try:
        engine = create_engine(url, future=True)
    except ArgumentError:
        shape = url.split("://", 1)[0] if "://" in url else ""
        print("That is not a database URL that can be connected to.")
        if not shape:
            print("It has no scheme, so it is probably still the "
                  "placeholder: <database-url> is where the real connection "
                  "string goes, in quotes.")
        else:
            print("The scheme reads " + repr(shape[:30]) + ", and a hosted "
                  "Postgres is postgresql:// or postgresql+psycopg2://")
        print("With no argument at all this reads DATABASE_URL instead, "
              "which keeps the password out of the shell's history.")
        return 2
    with engine.begin() as conn:
        routes = conn.execute(text(
            "SELECT funder_id, name, medical_aid_id, switch_fund_code, "
            "linking_hours, active FROM funders ORDER BY name")).fetchall()
        claims = conn.execute(text(
            "SELECT claim_number, status, medical_aid_id, capture_json, "
            "created_at FROM claims WHERE capture_json IS NOT NULL "
            "AND length(capture_json) > 2 ORDER BY created_at")).fetchall()

    print(str(len(routes)) + " funder route(s), " + str(len(claims)) +
          " claim(s) carrying the funder's own answer")
    if not claims:
        print("\nNo claim on this database holds a stored answer, so there is "
              "nothing here to read. The answers live wherever the claims "
              "were sent from.")
        return 0

    by_scheme = defaultdict(list)
    for route in routes:
        by_scheme[route.medical_aid_id].append(route)

    # scheme id -> counters. A scheme carrying two routes cannot have a claim
    # attributed to one of them from the claim row alone, so the ambiguity is
    # reported rather than resolved by picking the first.
    # A PRINT-LESS CLAIM REFUSED FOR SOMETHING ELSE IS NOT EVIDENCE.
    #
    # The first draft of this counted every refusal of a print-less claim
    # against the linking rule, and the exercise caught it: a claim sent with
    # no biometric object and refused "Member benefit exhausted" was read as
    # a platform refusing it for want of a print. Their refusal names what
    # stopped the claim, and that one names a benefit. So the two are counted
    # apart, and only a refusal in their own words about a missing or
    # unmatched verification is evidence about the rule.
    tally = defaultdict(lambda: {"printless": 0, "printless_ok": 0,
                                 "printless_no_biometric": [],
                                 "printless_other": [], "signed": 0,
                                 "signed_wanted_a_print": [],
                                 "bypass": 0, "unreadable": 0})
    for claim in claims:
        seen = tally[claim.medical_aid_id]
        try:
            capture = json.loads(claim.capture_json) or {}
        except ValueError:
            seen["unreadable"] += 1
            continue
        if not isinstance(capture, dict):
            seen["unreadable"] += 1
            continue
        mode = str(capture.get("biometric") or "").strip().lower()
        refused = str(claim.status or "").lower() == "rejected"
        wanted = _wanted_a_print(capture)
        if mode == "signed":
            seen["signed"] += 1
            if wanted:
                seen["signed_wanted_a_print"].append(
                    (claim.claim_number, wanted))
        elif mode == "bypass":
            seen["bypass"] += 1
        else:
            seen["printless"] += 1
            if not refused:
                seen["printless_ok"] += 1
            elif wanted:
                seen["printless_no_biometric"].append(
                    (claim.claim_number, wanted))
            else:
                first = next((sentence for kind, sentence in _said(capture)
                              if kind == "refused"), "no reason recorded")
                seen["printless_other"].append((claim.claim_number, first))

    print("\n==== what each scheme's platform has done with a print-less claim")
    nothing_either_way = []
    limit = 200 if show_claims else 6
    for scheme_id in sorted(tally, key=lambda s: (s is None, s)):
        seen = tally[scheme_id]
        here = by_scheme.get(scheme_id) or []
        label = here[0].name if here else "scheme " + str(scheme_id)
        funds = ", ".join(sorted(r.switch_fund_code for r in here
                                 if r.switch_fund_code)) or "no fund code"
        if len(here) > 1:
            label += ("  [" + str(len(here)) + " routes on this scheme row, "
                      "so a claim cannot be attributed to one of them]")
        if not seen["printless"] and not seen["signed_wanted_a_print"]:
            nothing_either_way.append((label, funds))
            continue
        print("\n  " + label)
        print("    funds: " + funds)
        if seen["printless"]:
            print("    sent with no biometric object: " +
                  str(seen["printless"]) + ", of which accepted " +
                  str(seen["printless_ok"]) + ", refused for want of a "
                  "verification " + str(len(seen["printless_no_biometric"])) +
                  ", refused for another reason " +
                  str(len(seen["printless_other"])))
        for number, why in seen["printless_no_biometric"][:limit]:
            print("      refused for want of one, " + str(number) + ": " +
                  why[:150])
        for number, why in seen["printless_other"][:limit]:
            print("      refused for another reason, " + str(number) + ": " +
                  why[:150])
        for number, why in seen["signed_wanted_a_print"][:limit]:
            print("      signed and still asked for one, " + str(number) +
                  ": " + why[:150])
        if seen["printless_no_biometric"] or seen["signed_wanted_a_print"]:
            print("    reading: this platform has refused a claim for want of "
                  "a biometric object, so nought is right for it until they "
                  "say otherwise in writing.")
        elif seen["printless_ok"]:
            print("    reading: this platform has accepted a claim with no "
                  "biometric object. That is permission observed, not a "
                  "window - 12, 24 and 36 all look like this from here.")
        elif seen["printless_other"]:
            print("    reading: a print-less claim reached this platform and "
                  "was refused over something else, which it named. So "
                  "nothing has been said here about the missing biometric "
                  "object, either way.")
        if seen["unreadable"]:
            print("    " + str(seen["unreadable"]) + " answer(s) on this "
                  "scheme could not be read as the shape they are stored in")

    print("\n==== " + str(len(nothing_either_way)) + " scheme(s) with no "
          "evidence either way")
    print("Every claim went with a print or a bypass, so their platform has "
          "never been asked to link one.")
    for label, funds in nothing_either_way[:40]:
        print("   " + label + "  [" + funds + "]")

    print("\n==== what this does not settle")
    print("The window itself. An acceptance says a print-less claim was "
          "taken; it does not say whether anything was linked to it, nor for "
          "how long. That is the sixth ask in the letter to NH263, and "
          "`linking_hours` stays as it is until they answer it.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    flags = {"--claims"}
    args = [a for a in sys.argv[1:] if a not in flags]
    # THE ENVIRONMENT IS THE BETTER PLACE FOR IT. `-E` makes Python ignore
    # PYTHONIOENCODING and friends, not the whole environment, so DATABASE_URL
    # still arrives - and a password that is never typed as an argument is a
    # password that is not in the shell's history afterwards.
    if not args:
        from os import environ
        from_env = (environ.get("DATABASE_URL") or "").strip()
        if not from_env:
            print(__doc__)
            sys.exit(2)
        sys.exit(main(from_env, "--claims" in sys.argv[1:]))
    if len(args) != 1:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(args[0], "--claims" in sys.argv[1:]))
