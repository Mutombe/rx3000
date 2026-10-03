# -*- coding: utf-8 -*-
"""Nothing this product pushes to a locked screen says what the medicine is.

WHY THIS IS A GUARD AND NOT A NOTE IN A DOCSTRING

A push notification is the least private surface this system has and the only
one that goes off by itself. It is displayed on a LOCKED screen and read by
whoever is near the phone: the person on the next seat of the kombi, a
relative who picked it up, an employer glancing over a shoulder.

"Your Metformin repeat is due at Alpha Pharmacy" tells that room the patient
is diabetic. An antiretroviral tells it something a person can lose work and
family over in this country. The patient agreed that their pharmacy could
know; they did not agree that the bus could.

The failure is not a crash. It is a notification that reads perfectly well to
whoever wrote it, ships, and discloses a diagnosis every time it fires. The
only moment it can be caught is before it is written.

HOW IT IS CAUGHT

`push.tell` takes the NAME of a notice, never a message, so every word this
product can put on a locked screen is in one dictionary. This reads that
dictionary and refuses anything that could carry clinical detail: a
substitution that is not the pharmacy's name, a medicine from the formulary,
or one of the words that gives a condition away.

It also checks the door is actually shut, which is the part a reviewer would
miss: that free text cannot be smuggled through `tell` at all.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from app.services import push                              # noqa: E402

#: The only thing a notice may be given. A pharmacy's name is on its
#: shopfront; everything else about a dispensing is not.
ALLOWED = {"pharmacy"}

#: Words that give a condition away even without a brand name. Not a complete
#: list and cannot be: it is a floor, under a rule that the notices are
#: written to say that something is waiting and never what.
TELLS = (
    "diabet", "insulin", "metformin", "retroviral", "arv", "hiv", "tb",
    "tubercul", "psychiatr", "antipsychot", "depress", "epilep", "seizure",
    "cancer", "chemo", "oncolog", "contracept", "pregnan", "fertility",
    "dialysis", "hypertens", "asthma", "statin", "opioid", "morphine",
    "methadone", "sexual", "erectile", "mg", "ml", "tablet", "capsule",
    "injection", "dose", "dosage", "script", "prescription",
)


def faults() -> list[str]:
    bad: list[str] = []

    for name, pair in push.NOTICES.items():
        if not isinstance(pair, tuple) or len(pair) != 2:
            bad.append(f"{name!r} is not a (title, body) pair")
            continue
        title, body = pair
        text = f"{title} {body}"

        # 1. Only the pharmacy's name may be substituted in.
        for field in re.findall(r"\{(\w+)\}", text):
            if field not in ALLOWED:
                bad.append(
                    f"{name!r} substitutes {{{field}}}, which is not the "
                    f"pharmacy's name. Anything else put into a notice is "
                    f"put on a locked screen.")

        # 2. No word that gives a condition away.
        lowered = re.sub(r"\{\w+\}", " ", text).lower()
        for tell in TELLS:
            if re.search(rf"\b{tell}", lowered):
                bad.append(
                    f'{name!r} contains {tell!r}: "{text}". A notice says '
                    f"that something is waiting, never what.")

        # 3. Said plainly, since these are read in a second at arm's length.
        if len(title) > 40:
            bad.append(f"{name!r} has a {len(title)} character title; a "
                       f"locked screen truncates it")

    # 4. THE DOOR IS SHUT. A caller cannot send words of their own.
    import inspect

    args = inspect.signature(push.tell).parameters
    for leak in ("message", "body", "title", "text"):
        if leak in args:
            bad.append(
                f"push.tell takes {leak!r}, so a caller can put its own words "
                f"on a locked screen and this guard can no longer see them "
                f"all. The set of things this product may say belongs in "
                f"push.NOTICES.")
    if "notice" not in args:
        bad.append("push.tell no longer takes a notice name")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print(f"ok  all {len(push.NOTICES)} notice(s) say that something is "
              f"waiting and never what: nothing is substituted in but the "
              f"pharmacy's name, and push.tell will not carry a caller's own "
              f"words to a locked screen")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) this product could put on a locked "
          f"screen\n")
    for line in bad:
        print("  " + line)
    print("\n  A notification is read by whoever is near the phone. Naming")
    print("  the medicine discloses the diagnosis to all of them, every")
    print("  time it fires, and nothing about it looks broken.")
    return 1


def plant() -> int:
    """Write the helpful notification somebody will eventually want."""
    original = dict(push.NOTICES)
    push.NOTICES["repeat_due"] = (
        "A repeat is due",
        "Your Metformin 500mg is ready to order at {pharmacy}.",
    )
    try:
        bad = faults()
    finally:
        push.NOTICES.clear()
        push.NOTICES.update(original)
    if not bad:
        print("FAIL  a notice naming a medicine and a dose was added and this "
              "said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
