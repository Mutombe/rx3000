"""Choosing what is being made, and where it goes, settles the rest.

WHY THE FORM AND THE BASIS MUST NOT BE TWO QUESTIONS

A cream is made up by weight, so one per cent of it is 1g in 100g. An oral
solution is made up to a volume, so one per cent of it is 1g in 100ml. Those
are different weights of the same drug, and nothing on the finished label shows
which was meant.

Asked separately, the two can disagree. A pharmacist choosing "cream" and then
"w/v" has not made an unusual preparation; they have made a mistake, and the
only reliable way to stop it is to not ask the question twice. So the form is
chosen and the basis follows from it.

AND WHY STERILITY BELONGS TO THE ROUTE AND NOT THE FORM

A solution is an ordinary bench job for the mouth and a licensed-unit job for
the eye, and it is the same solution. Holding sterility on the form forced
"eye drops" and "oral drops" to be two different things, which is a catalogue
talking, not a preparation. It is one form going two places, and only one of
those places demands sterility.

WHAT THIS CHECKS

That a table of twenty-five forms and nine routes cannot contradict itself:

  * a semisolid or a solid is measured by weight, because you cannot make an
    ointment up to a volume;
  * w/w is always made up to grams, w/v and v/v always to millilitres;
  * every route a form lists exists, and every form goes somewhere;
  * the basis does not move when the route changes, because it follows from
    what the preparation physically is;
  * and every combination reaching an eye or a vein is marked sterile and
    refused, because a dispensary bench cannot make it and ought to say so when
    the form is chosen rather than after everything is weighed out.

Run: python qa/a-form-settles-its-own-basis.py [--plant]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services import preparations as prep                  # noqa: E402

#: Routes reaching somewhere the body keeps sterile. A preparation going here
#: is not a bench job whatever it physically is.
MUST_BE_STERILE = ("ophthalmic", "parenteral")


def _check(forms) -> list[str]:
    faults: list[str] = []
    for f in forms:
        if f.state in ("semisolid", "solid") and f.basis != "w/w":
            faults.append(
                f"{f.name} is {f.state} and measured {f.basis}. A preparation "
                f"you weigh out cannot be made up to a volume, and one per "
                f"cent of it would come out a different weight than intended")
        if f.basis == "w/w" and f.unit != "g":
            faults.append(f"{f.name} is w/w but made up to {f.unit}. w/w is "
                          f"grams in grams")
        if f.basis in ("w/v", "v/v") and f.unit != "ml":
            faults.append(f"{f.name} is {f.basis} but made up to {f.unit}. "
                          f"Both measure a preparation in millilitres")
        if f.state not in prep.STATES:
            faults.append(f"{f.name} is \"{f.state}\", which is not a state")
        if not f.routes:
            faults.append(f"{f.name} goes nowhere, so nothing can be said "
                          f"about whether it has to be sterile")

        for route in f.routes:
            if route not in prep.ROUTE_BY_NAME:
                faults.append(f"{f.name} lists the route \"{route}\", which is "
                              f"not a route this names, so the screen prints "
                              f"a blank")
                continue
            got = prep.implied(f.name, route)
            must = route in MUST_BE_STERILE
            if got["sterile"] != must:
                faults.append(
                    f"{f.name} going {route} is marked "
                    f"{'sterile' if got['sterile'] else 'not sterile'} and "
                    f"should be the other. Anything reaching an eye or a vein "
                    f"has to be sterile whatever it physically is")
            if must and not got["refuses"]:
                faults.append(f"{f.name} going {route} has to be sterile and "
                              f"nothing refuses it, so a bench could be asked "
                              f"to make it")
            if not must and got["refuses"]:
                faults.append(f"{f.name} going {route} can be made at a bench "
                              f"and is refused anyway")
            if got["basis"] != f.basis:
                faults.append(
                    f"{f.name} is {f.basis} but reads as {got['basis']} going "
                    f"{route}. The basis follows from what the preparation "
                    f"physically is, and the route cannot move it")

    # And a form nobody knows assumes nothing rather than guessing.
    unknown = prep.implied("something nobody has heard of")
    if unknown.get("known") or unknown.get("basis"):
        faults.append("an unrecognised form came back with assumptions "
                      "attached. Guessing a basis is how a liquid gets made "
                      "at the wrong strength")
    return faults


def main() -> int:
    plant = "--plant" in sys.argv
    forms = list(prep.FORMS)

    if plant:
        # THE FAULT THIS PREVENTS: a semisolid measured by volume, which is
        # what asking for the form and the basis separately would allow.
        planted = prep.Form("planted cream", "semisolid", "w/v", "ml",
                            ("topical",))
        forms.append(planted)
        # Registered as well as appended, because `implied` reads the module's
        # own table and a form that exists only in this list is invisible to it.
        prep.BY_NAME[planted.name] = planted

    try:
        faults = _check(forms)
    finally:
        prep.BY_NAME.pop("planted cream", None)

    if plant:
        if faults:
            print("ok  planted fault caught: a semisolid measured by volume, "
                  "which is exactly what asking for the form and the basis "
                  "separately would allow")
            return 0
        print("FAIL  a form contradicting its own basis went unreported")
        return 1

    if not faults:
        print(f"ok  all {len(forms)} forms agree with their own basis, unit "
              f"and state across all {len(prep.combinations())} form-and-route "
              f"combinations, and every route reaching an eye or a vein is "
              f"refused")
        return 0

    print(f"\nFAIL  {len(faults)} contradiction(s) in the preparation table\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
