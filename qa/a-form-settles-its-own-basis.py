"""Choosing what is being made settles how its strengths are measured.

WHY THE FORM AND THE BASIS MUST NOT BE TWO QUESTIONS

A cream is made up by weight, so one per cent of it is 1g in 100g. An oral
solution is made up to a volume, so one per cent of it is 1g in 100ml. Those
are different weights of the same drug, and nothing on the finished label shows
which was meant.

Asked separately, the two can disagree. A pharmacist choosing "cream" and then
"w/v" has not made an unusual preparation; they have made a mistake, and the
only reliable way to stop it is to not ask the question twice. So the form is
chosen and the basis follows from it.

WHAT THIS CHECKS

That the table cannot contradict itself, which is what a hand-written table of
twenty-eight entries does:

  * a semisolid or a solid is measured by weight, because you cannot make an
    ointment up to a volume;
  * w/w is always made up to grams and w/v and v/v always to millilitres,
    because the basis names the unit;
  * every form names a route that exists, so no screen prints a blank;
  * and everything going somewhere the body keeps sterile is marked sterile and
    refused, because a dispensary bench cannot make it and ought to say so when
    the form is chosen rather than after everything is weighed out.

Run: python qa/a-form-settles-its-own-basis.py [--plant]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services import preparations as prep                  # noqa: E402

#: Routes that reach somewhere the body keeps sterile. A preparation going here
#: is not a bench job whatever else is true of it.
MUST_BE_STERILE = ("ophthalmic", "parenteral")


def main() -> int:
    plant = "--plant" in sys.argv
    forms = list(prep.FORMS)

    if plant:
        # THE FAULT THIS PREVENTS: a semisolid measured by volume, which is the
        # one a pharmacist would make if the two were asked separately.
        forms.append(prep.Form("planted cream", "semisolid", "topical",
                               "w/v", "ml"))

    faults = []
    for f in forms:
        if f.state in ("semisolid", "solid") and f.basis != "w/w":
            faults.append(
                f"{f.name} is {f.state} and measured {f.basis}. A preparation "
                f"you weigh out cannot be made up to a volume, and one per "
                f"cent would come out a different weight than intended")
        if f.basis == "w/w" and f.unit != "g":
            faults.append(f"{f.name} is w/w but made up to {f.unit}. w/w is "
                          f"grams in grams")
        if f.basis in ("w/v", "v/v") and f.unit != "ml":
            faults.append(f"{f.name} is {f.basis} but made up to {f.unit}. "
                          f"Both measure a preparation in millilitres")
        if f.route not in prep.ROUTES:
            faults.append(f"{f.name} goes by \"{f.route}\", which is not a "
                          f"route this names, so the screen prints a blank")
        if f.state not in prep.STATES:
            faults.append(f"{f.name} is \"{f.state}\", which is not a state")
        if f.route in MUST_BE_STERILE and not f.sterile:
            faults.append(
                f"{f.name} goes {prep.ROUTES.get(f.route, f.route)} and is not "
                f"marked sterile. Anything reaching there has to be, and a "
                f"bench that cannot make it must say so before somebody "
                f"weighs it out")
        if f.sterile and not prep.refuses(f.name):
            faults.append(f"{f.name} is marked sterile and nothing refuses it")
        if not f.sterile and prep.refuses(f.name):
            faults.append(f"{f.name} can be made and is refused anyway")

    # And a form nobody knows assumes nothing rather than guessing.
    unknown = prep.implied("something nobody has heard of")
    if unknown.get("known") or unknown.get("basis"):
        faults.append("an unrecognised form came back with assumptions "
                      "attached. Guessing a basis is how a liquid gets made "
                      "at the wrong strength")

    if plant:
        if faults:
            print("ok  planted fault caught: a semisolid measured by volume, "
                  "which is exactly what asking for the form and the basis "
                  "separately would allow")
            return 0
        print("FAIL  a form contradicting its own basis went unreported")
        return 1

    if not faults:
        print(f"ok  all {len(forms)} forms agree with their own basis, unit, "
              f"route and state, and every sterile one is refused")
        return 0

    print(f"\nFAIL  {len(faults)} contradiction(s) in the preparation table\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
