"""What is being made, and what that implies about making it.

WHY A FORM IS NOT A LABEL

"Cream" is not a word on a dropdown. It settles four separate things at once:
that the preparation is semisolid, that it is made up by weight and so its
percentages are w/w, that it goes on skin, and that it is not sterile. A system
that stores the word and none of the consequences makes the pharmacist answer
all four again, every time, and lets them be answered inconsistently.

So the form is asked and the rest is worked out. One choice, four answers, all
of them overridable where a particular preparation is unusual.

WHAT GOES WRONG WITHOUT THIS

The basis is the one that bites. A cream and an oral solution both take "2%",
and the two mean different weights: 2g in 100g against 2g in 100ml. Somebody
choosing "solution" should not also have to remember to choose w/v, because the
day they forget is the day a liquid is made at the wrong strength and nothing
on the label shows it.

STERILE PREPARATIONS ARE MARKED AND NOT MADE

Eye drops, injections and anything else going somewhere the body keeps sterile
are listed here so they can be recognised and refused. A pharmacy that cannot
make them should be told so when it picks the form, not after it has weighed
everything out. This file does not make a dispensary capable of sterile
compounding by knowing the word.

Sources for the taxonomy are the ordinary pharmaceutical ones — the dosage
forms a pharmacy compounds, grouped the way a pharmacist already thinks about
them. Nothing clinical is decided here: no formula, no dose, no strength. This
is what kind of thing is being made and what that implies arithmetically.
"""
from __future__ import annotations

from dataclasses import dataclass

#: Where a preparation goes. Not the same as what it is: a solution can be
#: oral, topical, ophthalmic or injected, and those are four different risks.
ROUTES = {
    "topical": "on the skin",
    "oral": "by mouth",
    "ophthalmic": "into the eye",
    "aural": "into the ear",
    "nasal": "into the nose",
    "rectal": "into the rectum",
    "vaginal": "into the vagina",
    "inhaled": "breathed in",
    "parenteral": "by injection",
}

#: What it physically is. Decides how it is measured out and how it is packed.
STATES = ("solid", "liquid", "semisolid")


@dataclass(frozen=True)
class Form:
    """One dosage form, and everything it settles."""
    name: str
    state: str
    #: The route it is normally made for. A pharmacist can say otherwise.
    route: str
    #: w/w, w/v or v/v. The single most useful thing a form decides, because a
    #: percentage means nothing without it.
    basis: str
    #: g or ml, following the basis.
    unit: str
    sterile: bool = False
    #: Said on screen where the form carries a consequence worth knowing.
    note: str = ""


#: THE FORMS A DISPENSARY COMPOUNDS.
#:
#: Semisolids and solids are made up by weight, so w/w. Liquids are made up to a
#: volume, so a solid dissolved in one is w/v and a liquid in a liquid is v/v.
#: That rule is the whole reason this table earns its place: it is exactly the
#: thing that is obvious to a pharmacist and invisible to a form field.
FORMS: tuple[Form, ...] = (
    # ---- semisolid, on the skin ----------------------------------------
    Form("cream", "semisolid", "topical", "w/w", "g"),
    Form("ointment", "semisolid", "topical", "w/w", "g"),
    Form("gel", "semisolid", "topical", "w/w", "g"),
    Form("paste", "semisolid", "topical", "w/w", "g",
         note="A high proportion of solids, so it is stiff to mix."),
    # ---- liquid, on the skin -------------------------------------------
    Form("lotion", "liquid", "topical", "w/v", "ml"),
    Form("liniment", "liquid", "topical", "v/v", "ml"),
    Form("emulsion", "liquid", "topical", "v/v", "ml",
         note="One liquid dispersed in another it will not mix with, so it "
              "separates if it is not made properly."),
    # ---- liquid, by mouth ----------------------------------------------
    Form("solution", "liquid", "oral", "w/v", "ml"),
    Form("suspension", "liquid", "oral", "w/v", "ml",
         note="Solids held in a liquid rather than dissolved, so the label "
              "has to say shake it."),
    Form("syrup", "liquid", "oral", "w/v", "ml"),
    Form("elixir", "liquid", "oral", "w/v", "ml"),
    Form("mixture", "liquid", "oral", "w/v", "ml"),
    Form("oral drops", "liquid", "oral", "w/v", "ml"),
    # ---- solid ----------------------------------------------------------
    Form("powder", "solid", "oral", "w/w", "g"),
    Form("dusting powder", "solid", "topical", "w/w", "g"),
    Form("granules", "solid", "oral", "w/w", "g"),
    Form("capsules", "solid", "oral", "w/w", "g",
         note="Made as a powder and then filled, so the weight is the weight "
              "of the whole batch and not of one capsule."),
    Form("lozenges", "solid", "oral", "w/w", "g"),
    Form("suppositories", "solid", "rectal", "w/w", "g",
         note="Moulded, so the batch is a number of moulds and the weight is "
              "what fills them."),
    Form("pessaries", "solid", "vaginal", "w/w", "g"),
    # ---- the other openings ---------------------------------------------
    Form("enema", "liquid", "rectal", "w/v", "ml"),
    Form("ear drops", "liquid", "aural", "w/v", "ml"),
    Form("nasal drops", "liquid", "nasal", "w/v", "ml"),
    Form("nasal spray", "liquid", "nasal", "w/v", "ml"),
    # ---- and the ones that have to be sterile ---------------------------
    #
    # Listed so they can be recognised and refused, not so they can be made.
    Form("eye drops", "liquid", "ophthalmic", "w/v", "ml", sterile=True),
    Form("eye ointment", "semisolid", "ophthalmic", "w/w", "g", sterile=True),
    Form("injection", "liquid", "parenteral", "w/v", "ml", sterile=True),
    Form("infusion", "liquid", "parenteral", "w/v", "ml", sterile=True),
)

BY_NAME = {f.name: f for f in FORMS}

#: Forms whose names are already plural. "A eye drops has to be prepared" is
#: what happens without this, on a line a pharmacist reads every time.
PLURAL = {"eye drops", "ear drops", "nasal drops", "oral drops", "granules",
          "capsules", "lozenges", "suppositories", "pessaries"}


def _named(form: "Form") -> tuple[str, str, str, str]:
    """The form's name with its article and the verb that agrees with it."""
    if form.name in PLURAL:
        return form.name.capitalize(), "are", "have", "go"
    article = "An" if form.name[0] in "aeiou" else "A"
    return f"{article} {form.name}", "is", "has", "goes"


def form_of(name: str) -> Form | None:
    """The form by its name, however it was typed."""
    return BY_NAME.get(" ".join((name or "").lower().split()))


def implied(name: str) -> dict:
    """Everything choosing one form settles, for a screen to fill in.

    The point of answering here rather than on screen is that these four are
    not independent and should never be able to disagree. A preparation that is
    a cream and measured w/v is not an unusual preparation, it is a mistake,
    and the only reliable way to prevent it is to not ask the question twice.
    """
    form = form_of(name)
    if form is None:
        return {
            "known": False,
            "says": (f"“{name}” is not a form this knows, so nothing "
                     f"can be assumed about it. The basis has to be said "
                     f"outright."),
        }
    return {
        "known": True,
        "form": form.name,
        "state": form.state,
        "route": form.route,
        "route_says": ROUTES.get(form.route, form.route),
        "basis": form.basis,
        "unit": form.unit,
        "sterile": form.sterile,
        "note": form.note,
        "says": _says(form),
    }


def _says(form: Form) -> str:
    """One sentence a pharmacist can check the assumption against."""
    measured = ("by weight" if form.basis == "w/w"
                else "by volume" if form.basis == "v/v"
                else "as a weight made up to a volume")
    subject, is_are, _, go_goes = _named(form)
    head = (f"{subject} {is_are} {form.state}, {go_goes} "
            f"{ROUTES.get(form.route, form.route)}, and {is_are} made up "
            f"{measured} — so a strength written as a percentage is "
            f"{form.basis}, and it is made up to {form.unit}.")
    if form.sterile:
        head += (" It has to be sterile, which is not something a dispensary "
                 "bench can do: this needs a licensed sterile unit.")
    if form.note:
        head += " " + form.note
    return head


def refuses(name: str) -> str:
    """Why this preparation cannot be made at a dispensary bench, if it cannot.

    Said when the form is chosen rather than after everything is weighed out.
    """
    form = form_of(name)
    if form is None or not form.sterile:
        return ""
    subject, _, has_have, _go = _named(form)
    return (f"{subject} {has_have} to be prepared sterile, under conditions a "
            f"dispensary bench does not have. It can be recorded here, but it "
            f"cannot be made here.")
