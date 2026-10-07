"""What is being made, where it is going, and what that implies about making it.

TWO DIMENSIONS, NOT ONE LIST

The first version of this file held "eye drops", "nasal drops" and "oral drops"
as three separate forms, which is how a catalogue reads and not how a
preparation works. They are one form — drops — going three places, and the
difference between them is not the arithmetic. It is that one of them has to be
sterile.

So a preparation is a FORM and a ROUTE, chosen separately:

    the form   what it physically is: a cream, a solution, a powder. This
               settles its physical state, and it settles the basis, because a
               semisolid is weighed out and a liquid is made up to a volume.

    the route  where it goes. This settles whether it has to be sterile,
               because that follows from the destination and never from the
               form: a solution is an ordinary bench job for the mouth and a
               licensed-unit job for the eye, and it is the same solution.

That collapses "ophthalmic solution", "nasal solution", "rectal cream" and the
rest back into what they are — a form and a route — and it means a combination
nobody thought to list still works, which is the point of modelling something
rather than enumerating it.

WHAT THE FORM DECIDES, AND WHY IT MATTERS MORE THAN IT LOOKS

The basis. A cream and an oral solution both take "2%", and the two mean
different weights: 2g in 100g against 2g in 100ml. Nothing on the finished
label shows which was meant. Asking the form and the basis as separate
questions lets them disagree, and a cream measured by volume is not an unusual
preparation, it is a mistake.

WHAT THIS DOES NOT DO

It decides nothing clinical: no formula, no dose, no strength, and not the
route for any particular prescription. It says what kind of thing is being
made, what that implies arithmetically, and where a dispensary bench has to
stop.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Route:
    """Where a preparation goes, and what the destination demands.

    STERILITY LIVES HERE AND NOT ON THE FORM. Anything entering the eye or the
    bloodstream has to be sterile whatever it physically is, and a dispensary
    bench cannot do sterile work. Recording one is fine; making one is not.
    """
    name: str
    says: str
    sterile: bool = False


ROUTES: tuple[Route, ...] = (
    Route("topical", "on the skin"),
    Route("oral", "by mouth"),
    Route("rectal", "into the rectum"),
    Route("vaginal", "into the vagina"),
    Route("aural", "into the ear"),
    Route("nasal", "into the nose"),
    Route("inhaled", "breathed in"),
    Route("ophthalmic", "into the eye", sterile=True),
    Route("parenteral", "by injection", sterile=True),
)

ROUTE_BY_NAME = {r.name: r for r in ROUTES}

#: What it physically is. Decides how it is measured out and how it is packed.
STATES = ("solid", "liquid", "semisolid")


@dataclass(frozen=True)
class Form:
    """One dosage form: what it is, and therefore how its strengths are read."""
    name: str
    state: str
    #: w/w, w/v or v/v. The single most useful thing a form settles.
    basis: str
    #: g or ml, following the basis.
    unit: str
    #: Where this form can go. The first is the usual one.
    routes: tuple[str, ...] = ()
    #: Said on screen where the form carries a consequence worth knowing.
    note: str = ""

    @property
    def usual_route(self) -> str:
        return self.routes[0] if self.routes else ""


#: THE FORMS A DISPENSARY COMPOUNDS.
#:
#: Semisolids and solids are made up by weight, so w/w. Liquids are made up to a
#: volume, so a solid dissolved in one is w/v and a liquid in a liquid is v/v.
#: That rule is why this table earns its place: it is exactly the thing that is
#: obvious to a pharmacist and invisible to a form field.
FORMS: tuple[Form, ...] = (
    # ---- semisolid ------------------------------------------------------
    Form("cream", "semisolid", "w/w", "g",
         ("topical", "rectal", "vaginal", "ophthalmic")),
    Form("ointment", "semisolid", "w/w", "g",
         ("topical", "rectal", "nasal", "ophthalmic")),
    Form("gel", "semisolid", "w/w", "g", ("topical", "oral", "nasal")),
    Form("paste", "semisolid", "w/w", "g", ("topical", "oral"),
         note="A high proportion of solids, so it is stiff to mix."),
    Form("foam", "semisolid", "w/w", "g", ("topical", "rectal", "vaginal"),
         note="Gas dispersed through the preparation, so it is made in the "
              "container it is delivered from."),
    # ---- liquid ---------------------------------------------------------
    Form("solution", "liquid", "w/v", "ml",
         ("oral", "topical", "nasal", "aural", "ophthalmic", "parenteral")),
    Form("suspension", "liquid", "w/v", "ml",
         ("oral", "topical", "ophthalmic", "parenteral"),
         note="Solids held in the liquid rather than dissolved, so the label "
              "has to say shake it."),
    Form("emulsion", "liquid", "v/v", "ml", ("topical", "oral"),
         note="One liquid dispersed in another it will not mix with, so it "
              "separates if it is not made properly."),
    Form("lotion", "liquid", "w/v", "ml", ("topical",)),
    Form("liniment", "liquid", "v/v", "ml", ("topical",),
         note="Rubbed into the skin, so it is made thin on purpose."),
    Form("syrup", "liquid", "w/v", "ml", ("oral",)),
    Form("elixir", "liquid", "w/v", "ml", ("oral",)),
    Form("mixture", "liquid", "w/v", "ml", ("oral",)),
    Form("drops", "liquid", "w/v", "ml",
         ("oral", "aural", "nasal", "ophthalmic"),
         note="Measured in drops at the patient's end, so a small error in "
              "the strength is a large one in the dose."),
    Form("spray", "liquid", "w/v", "ml", ("topical", "nasal", "oral")),
    Form("enema", "liquid", "w/v", "ml", ("rectal",)),
    Form("inhalation", "liquid", "w/v", "ml", ("inhaled",),
         note="Breathed into the lung, which is not a surface a bench "
              "preparation should reach untested."),
    Form("infusion", "liquid", "w/v", "ml", ("parenteral",)),
    # ---- solid ----------------------------------------------------------
    Form("powder", "solid", "w/w", "g", ("oral", "topical")),
    Form("dusting powder", "solid", "w/w", "g", ("topical",)),
    Form("granules", "solid", "w/w", "g", ("oral",)),
    Form("capsules", "solid", "w/w", "g", ("oral",),
         note="Made as a powder and then filled, so the weight is the weight "
              "of the whole batch and not of one capsule."),
    Form("lozenges", "solid", "w/w", "g", ("oral",),
         note="Also called troches."),
    Form("suppositories", "solid", "w/w", "g", ("rectal",),
         note="Moulded, so the batch is a number of moulds and the weight is "
              "what fills them."),
    Form("pessaries", "solid", "w/w", "g", ("vaginal",)),
)

BY_NAME = {f.name: f for f in FORMS}

#: Forms whose names are already plural. "A drops has to be prepared" is what
#: happens without this, on a line a pharmacist reads every time.
PLURAL = {"drops", "granules", "capsules", "lozenges", "suppositories",
          "pessaries"}

#: What a pharmacist actually calls the combination, where it is not simply the
#: two words. Display only: nothing is looked up by these.
ALSO_CALLED = {
    ("drops", "ophthalmic"): "eye drops",
    ("drops", "aural"): "ear drops",
    ("drops", "nasal"): "nasal drops",
    ("drops", "oral"): "oral drops",
    ("ointment", "ophthalmic"): "eye ointment",
    ("solution", "parenteral"): "injection",
    ("suspension", "parenteral"): "injectable suspension",
    ("lozenges", "oral"): "troches",
}


def form_of(name: str) -> Form | None:
    """The form by its name, however it was typed."""
    return BY_NAME.get(" ".join((name or "").lower().split()))


def _named(form: Form) -> tuple[str, str, str, str]:
    """The form's name with its article and verbs that agree with it."""
    if form.name in PLURAL:
        return form.name.capitalize(), "are", "have", "go"
    article = "An" if form.name[0] in "aeiou" else "A"
    return f"{article} {form.name}", "is", "has", "goes"


def called(form_name: str, route_name: str = "") -> str:
    """What a pharmacist would call this combination."""
    form = form_of(form_name)
    if form is None:
        return form_name
    known = ALSO_CALLED.get((form.name, route_name))
    if known:
        return known
    if route_name and route_name != form.usual_route:
        return f"{route_name} {form.name}"
    return form.name


def implied(name: str, route: str = "") -> dict:
    """Everything choosing a form and a route settles, for a screen to fill in.

    Answered here rather than on screen because these are not independent and
    must never be able to disagree. A cream measured w/v is not an unusual
    preparation, it is a mistake, and the only reliable way to prevent it is to
    not ask the question twice.
    """
    form = form_of(name)
    if form is None:
        return {
            "known": False,
            "says": (f"“{name}” is not a form this knows, so nothing "
                     f"can be assumed about it. The basis has to be said "
                     f"outright."),
        }
    route_name = (route or "").strip().lower() or form.usual_route
    route_obj = ROUTE_BY_NAME.get(route_name)
    # A COMBINATION NOBODY LISTED IS STILL ARITHMETIC. The basis follows from
    # the form's physical state, which does not change because somebody is
    # putting it somewhere unusual, so this says so rather than refusing.
    unusual = bool(form.routes) and route_name not in form.routes
    out = {
        "known": True,
        "form": form.name,
        "called": called(form.name, route_name),
        "state": form.state,
        "route": route_name,
        "route_says": route_obj.says if route_obj else route_name,
        "routes": list(form.routes),
        "basis": form.basis,
        "unit": form.unit,
        "sterile": bool(route_obj and route_obj.sterile),
        "note": form.note,
        "unusual": unusual,
        "refuses": refuses(form.name, route_name),
    }
    out["says"] = (
        f"A {form.name} going {route_name} is not a combination this knows. It "
        f"can still be made, and its strengths are {form.basis} because that "
        f"follows from its being {form.state}."
        if unusual else _says(form, route_obj))
    return out


def _says(form: Form, route: Route | None) -> str:
    """One sentence a pharmacist can check the assumption against."""
    measured = ("by weight" if form.basis == "w/w"
                else "by volume" if form.basis == "v/v"
                else "as a weight made up to a volume")
    subject, is_are, _has, go_goes = _named(form)
    where = f", {go_goes} {route.says}," if route else ","
    head = (f"{subject} {is_are} {form.state}{where} and {is_are} made up "
            f"{measured} — so a strength written as a percentage is "
            f"{form.basis}, and it is made up to {form.unit}.")
    if route and route.sterile:
        head += (" It has to be sterile, which is not something a dispensary "
                 "bench can do: this needs a licensed sterile unit.")
    if form.note:
        head += " " + form.note
    return head


def refuses(form_name: str, route: str = "") -> str:
    """Why this cannot be made at a dispensary bench, if it cannot.

    Said when the form and route are chosen rather than after everything is
    weighed out. The reason is always the route: a solution is an ordinary
    bench job for the mouth and a licensed-unit job for the eye.
    """
    form = form_of(form_name)
    if form is None:
        return ""
    route_name = (route or "").strip().lower() or form.usual_route
    route_obj = ROUTE_BY_NAME.get(route_name)
    if route_obj is None or not route_obj.sterile:
        return ""
    subject, _is, has_have, _go = _named(form)
    what = called(form.name, route_name)
    # The common name only where it adds something. "going by injection —
    # injection —" says the same word twice in one breath.
    extra = ("" if what == form.name or what in route_obj.says
             else f" — {what} —")
    return (f"{subject} going {route_obj.says}{extra} {has_have} to be "
            f"prepared sterile, under conditions a dispensary bench does not "
            f"have. It can be recorded here, but it cannot be made here.")


def combinations() -> list[dict]:
    """Every form and route a dispensary might record, for a filter to offer.

    Built rather than enumerated, which is the whole reason for holding two
    dimensions: "ophthalmic suspension" is not a row somebody remembered to
    add, it is a suspension going into an eye.
    """
    out = []
    for form in FORMS:
        for route_name in (form.routes or ("",)):
            route_obj = ROUTE_BY_NAME.get(route_name)
            out.append({
                "form": form.name,
                "route": route_name,
                "called": called(form.name, route_name),
                "state": form.state,
                "basis": form.basis,
                "unit": form.unit,
                "sterile": bool(route_obj and route_obj.sterile),
            })
    return out
