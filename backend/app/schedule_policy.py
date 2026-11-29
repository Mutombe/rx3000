"""Dispensing policy by medicine schedule.

The rules themselves live in `jurisdictions.py` — this module resolves them for
whichever pack the installation runs under, so callers never need to know which
country they are in.
"""
from dataclasses import asdict

from .config import settings
from .jurisdictions import SchedulePolicy  # re-exported for type hints

__all__ = ["SchedulePolicy", "policy_for", "route_for", "all_policies",
           "schedules_for_route", "effective_max_repeats", "all_policies_raw",
           "code_for", "range_for", "schedule_for_code", "codes_on_offer"]


def schedules_for_route(route: str) -> list[int]:
    """Which schedule numbers a dispensing route covers in this jurisdiction.

    Routes are stable across packs (otc / prescription / controlled / prohibited)
    but the schedules behind them are not, so callers must ask rather than assume.
    """
    return [s for s, p in settings.jurisdiction.schedules.items() if p.route == route]


def policy_for(schedule: int | None) -> SchedulePolicy:
    return settings.jurisdiction.policy_for(schedule)


def code_for(schedule: int | None) -> str:
    """What THIS country writes on the box, the label and the register.

    The one line every caller wants and none of them had, which is why forty of
    them wrote `f"S{n}"` instead. A schedule number is an internal ordinal; the
    code is what a pharmacist says out loud and what an inspector asks about,
    and the two are only the same in South Africa.

    A register printed in Harare read "S5" where the law, the box and the
    inspector all say PP10. It sorted correctly, it looked plausible, and it was
    wrong about the single thing the column exists to say.
    """
    return policy_for(schedule).code or f"S{int(schedule or 0)}"


#: Categories that share a rank with one already in the pack.
#:
#: A jurisdiction's table maps one rank to one policy, so a category that is
#: exactly as strict as another cannot live in it - there is no second key to
#: give it. PCM is that case: pharmacy complementary medicine is sold under
#: the same conditions as P and has no room between HR and P in the ordinal
#: scale. It is a real category a label and a register must name, so it is
#: offered and resolved here, and stored as the letter on the product.
SHARES_A_RANK = {
    "ZW": {"PCM": ("P", "Pharmacy complementary medicine")},
}


def _alongside() -> dict[str, tuple[str, str]]:
    return SHARES_A_RANK.get(settings.jurisdiction.code, {})


def code_of(product) -> str:
    """The category letter for a product: the stored one, else the rank's.

    THE STORED LETTER WINS, and is usually absent. Every medicine on file
    before the column existed has a rank and no letter, and for all but the
    shared-rank categories the rank says everything - so deriving it is right
    rather than a fallback, and blank must never render as "no category".
    """
    stored = (getattr(product, "schedule_code", "") or "").strip().upper()
    return stored or code_for(getattr(product, "schedule", 0))


def schedule_for_code(code: str) -> int | None:
    """The ordinal to store for a category letter, or None if it is not one.

    THE WAY BACK, which did not exist. `code_for` turned a stored ordinal into
    the letter on the box, and forty callers needed it; nothing went the other
    way, so the one place that accepts a letter from a human - booking in a
    delivery - invented a `product.schedule_code` attribute that is not a
    column on any model. Reading it raised AttributeError, which arrived at the
    counter as "Something went wrong at our end", on every single line added to
    a goods receipt.

    THE STRICTEST ORDINAL WINS where a code has more than one. PP is stored as
    3 or 4 and SR as 7 or 8, so a letter does not name a single number. Both
    pairs happen to carry identical policies, so today it makes no difference -
    but the rule has to be decided rather than left to dict ordering, and for a
    field that decides whether a medicine needs a prescription, the safe
    direction is the strict one. Being too careful with a schedule is a
    nuisance; being too loose is a medicine handed over that should not have
    been.
    """
    wanted = (code or "").strip().upper()
    if not wanted:
        return None
    beside = _alongside().get(wanted)
    if beside:
        # Resolves to the rank of the category it sits beside, which is the
        # whole point: equally strict, told apart by the letter.
        wanted = beside[0]
    hits = [s for s, p in settings.jurisdiction.schedules.items()
            if (p.code or "").strip().upper() == wanted]
    return max(hits) if hits else None


def codes_on_offer() -> list[dict]:
    """Every category in this pack, loosest first, for a screen to offer.

    One entry per CODE rather than per ordinal, because PP appearing twice in
    a dropdown is a bug to the person reading it even though it is correct
    about the table underneath.
    """
    seen: dict[str, dict] = {}
    for ordinal, policy in sorted(settings.jurisdiction.schedules.items()):
        code = (policy.code or "").strip().upper()
        if not code or code in seen:
            continue
        seen[code] = {"code": code, "label": policy.label,
                      "schedule": ordinal, "route": policy.route,
                      "requires_prescription": policy.requires_prescription}
        # A category sharing this rank is offered right after the one it
        # sits beside, so the list still reads loosest-first.
        for letter, (beside, label) in _alongside().items():
            if beside == code and letter not in seen:
                seen[letter] = {"code": letter, "label": label,
                                "schedule": ordinal, "route": policy.route,
                                "requires_prescription":
                                    policy.requires_prescription}
    return list(seen.values())


def range_for(low: int, high: int, joiner: str = "and") -> str:
    """Two codes as a person says them: "S5 and S6", or "PP10 and N".

    The joiner is a parameter because both readings occur and they are not
    interchangeable. A register covers PP10 AND N; a single item on a shelf is
    PP10 OR N, and "a PP10 and N item" describes one box that is somehow both.
    """
    return f"{code_for(low)} {joiner} {code_for(high)}"


def route_for(schedule: int | None) -> str:
    return policy_for(schedule).route


def all_policies() -> list[dict]:
    return [asdict(p) for p in settings.jurisdiction.schedules.values()]


def all_policies_raw() -> list[SchedulePolicy]:
    """The policy objects themselves, for callers that want to read fields."""
    return list(settings.jurisdiction.schedules.values())


def effective_max_repeats(schedule: int | None, requested: int) -> int:
    """Cap a script's requested repeats at what the schedule legally allows."""
    policy = policy_for(schedule)
    if policy.max_repeats < 0:
        return requested
    return min(requested, policy.max_repeats)
