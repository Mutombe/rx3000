"""Which medical aid society a scheme row belongs to.

WHAT THIS IS FOR, in the user's words:

  "you're still displaying funders instead of just main medical aid names.
   since we said the funder will be automatically found, didn't you promise
   that? then why am I still seeing funders in all modal outlets for
   selecting the medical aid"

A fair complaint. The funder beneath a choice is worked out now, but the
CHOICE was still thirty-eight rows deep, and most of those rows are not
medical aids - they are the same medical aid in a different currency or
under a different mechanism:

  Cimas Medical Aid / Cimas Usd Manual / Cimas Zwl Manual /
  Cimas Usd Biometric / Cimas Main Biometric / Cimas Healthguard Biometric

That is one society and six rows, and no dispenser can tell from the names
which one a claim will be paid on. The currency and the mechanism are exactly
what the funder itself decides, so they have no business being a question.

WHY THIS IS A SEEDED COLUMN AND NOT A FUNCTION. Three rules suggest
themselves and all three are wrong:

  * BY NAME. Strips to seventeen groups, but "Fmh Usd Manual" never joins
    "First Mutual Health", and "Flimas Manual" never joins "Fidelity Life
    Medical Aid". Both are the same society under an abbreviation.
  * BY ADMINISTRATOR. Alliance and Northern SHARE `AHA` and are different
    societies. Collapsing on the administrator code merges them, and routing
    by administrator has already billed the wrong society twice.
  * BY SCHEME CODE. Works for most - "FMH" and "FMH USD" agree, "FLIMAS" and
    "FLIMAS" are identical - but two rows carry a code belonging to somebody
    else: `Generation Health` holds `FMGU`, which is FMH Gold's, and `AHSS
    Zimbabwe` holds `BONVZWA`, which is BonVie's.

So the grouping is PROPOSED from the evidence, written to a column, shown,
and corrected by somebody who knows the register. `propose` never writes; the
admin route does, one row at a time.

AND BLANK MEANS UNGROUPED, WHICH STILL SHOWS. Cellmed, Northern, Maisha and
Masca exist in this register ONLY as variants - there is no clean row for
them - so a rule that hides every variant takes those patients' medical aid
away. An ungrouped row appears under its own name.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from .. import models as m

#: Words that describe a CURRENCY or a MECHANISM rather than a society. Both
#: are the funder's answer, not the counter's question.
NOISE = re.compile(
    r"\b(usd|zwl|zwg|rtgs|manual|biometric|medical\s+aid|society|health|"
    r"select|main|gold|cmed|multimed|lite|plan)\b", re.I)

#: Abbreviations the register uses for a society it also spells out. Each one
#: is here because the SCHEME CODES agree, not because the names look alike:
#: "First Mutual Health" carries `FMH` and "Fmh Usd Manual" carries
#: `FMH USD`; "Fidelity Life Medical Aid" carries `FLIMAS` and "Flimas
#: Manual" carries `FLIMAS` exactly.
SAME_SOCIETY = {
    "FMH": "First Mutual Health",
    "FLIMAS": "Fidelity Life Medical Aid",
    "FIRST MUTUAL": "First Mutual Health",
    "FIDELITY LIFE": "Fidelity Life Medical Aid",
    # Healthguard is a Cimas plan, not a society. Confirmed by the user when
    # the grouping was put to them: "Part of Cimas".
    "CIMAS HEALTHGUARD": "Cimas Medical Aid",
    "CIMAS": "Cimas Medical Aid",
    "ALLIANCE": "Alliance Health",
    "BONVIE": "BonVie Medical Aid",
    "FBC": "FBC Health",
    "GENERATION": "Generation Health",
    "CELLMED": "Cellmed",
    "NORTHERN": "Northern",
    "MAISHA": "Maisha Health",
    "MASCA": "Masca",
    "NYARADZO": "Nyaradzo Medical Aid",
    "PSMAS": "PSMAS",
    "AHSS ZIMBABWE": "AHSS Zimbabwe",
    "FLIMAS MANUAL": "Fidelity Life Medical Aid",
}


def _stem(name: str) -> str:
    """The society-shaped remainder of a scheme name."""
    bare = NOISE.sub(" ", str(name or "")).replace(",", " ")
    return " ".join(bare.split()).upper()


def society_of(name: str, scheme_code: str = "") -> str:
    """The society a single row belongs to, or "" when nothing is evident.

    Split out so the migration can fill the column without a session and
    `propose` can explain the same decision - one rule, read two ways. A rule
    that exists twice drifts, and this one decides who gets billed.
    """
    stem = _stem(name)
    if stem in SAME_SOCIETY:
        return SAME_SOCIETY[stem]
    code = str(scheme_code or "").strip().upper()
    head = code.split()[0] if code else ""
    if head in SAME_SOCIETY:
        return SAME_SOCIETY[head]
    # NOT A GUESS DRESSED AS AN ANSWER. Where neither the name nor the code
    # matches anything known, the row stands under its own name rather than
    # being filed under a society invented from its spelling.
    return ""


def propose(db: Session) -> list[dict]:
    """A society for every scheme row, with the reason it was chosen.

    READS ONLY. The reason travels with the proposal because a grouping
    nobody can audit is a grouping nobody should trust: "because the scheme
    codes agree" and "because the names look similar" are different levels of
    evidence, and the second one is where the wrong society gets billed.
    """
    rows = db.query(m.MedicalAid).order_by(m.MedicalAid.id).all()

    # The scheme code's leading word, which is how the register abbreviates a
    # society before adding a currency: "FMH USD" -> "FMH".
    def head(code: str) -> str:
        return str(code or "").strip().upper().split()[0] if code else ""

    out: list[dict] = []
    for row in rows:
        stem = _stem(row.name)
        code = head(row.scheme_code)

        # ONE RULE, so what is explained is what was written.
        society = society_of(row.name, row.scheme_code)
        if not society:
            why = ("neither the name nor the scheme code matched anything "
                   "known, so this row stands alone. CHECK THIS ONE.")
        elif stem in SAME_SOCIETY:
            why = f"the name reduces to {stem!r}"
        else:
            why = (f"the scheme code {row.scheme_code!r} begins {code!r}, "
                   f"which is this society's")

        out.append({
            "id": row.id,
            "name": row.name,
            "scheme_code": row.scheme_code or "",
            "society_now": row.society or "",
            "society_proposed": society,
            "why": why,
        })
    return out


def the_societies(db: Session) -> list[dict]:
    """One entry per society, for a picker.

    A row with no society stands alone under its own name, because the
    alternative is a patient whose medical aid is not on the list.
    """
    rows = (db.query(m.MedicalAid)
              .filter(m.MedicalAid.active.is_(True))
              .order_by(m.MedicalAid.name).all())
    grouped: dict[str, list[m.MedicalAid]] = {}
    for row in rows:
        grouped.setdefault((row.society or "").strip() or row.name,
                           []).append(row)

    said = []
    for society, members in sorted(grouped.items()):
        # THE ROW A CLAIM STARTS ON. The society's own clean row where there
        # is one - the name with no currency and no mechanism in it - because
        # that is the row a human would have picked. Where every row is a
        # variant, the lowest id: it is the oldest, so it is the one the
        # existing patients are already on.
        clean = [r for r in members if not NOISE.search(
            r.name.replace("Medical Aid", "").replace("Health", ""))]
        # BY ID, NOT ALPHABETICALLY. The query is ordered by name, so taking
        # `[0]` made "Cellmed Cmed Biometric" the default for Cellmed over
        # "Cellmed Usd Manual" purely because C sorts before U - a billing
        # decision settled by the alphabet. The lowest id is the oldest row,
        # which is the one this pharmacy's existing patients are already on.
        default = min(clean or members, key=lambda r: r.id)
        said.append({
            "society": society,
            "medical_aid_id": default.id,
            "rows": [{"id": r.id, "name": r.name} for r in members],
            "is_grouped": bool((members[0].society or "").strip()),
        })
    return said


#: THE FIRST WORDS A ROW USES FOR EACH OF NH263'S SIXTEEN ADMINISTRATORS.
#:
#: A LAST RUNG, AND ONLY A LAST RUNG. The two rungs above it are facts - the
#: funder row's own `switch_funder_code`, and a scheme code that appears in
#: the shipped register - and both say who answers for a scheme without
#: reading its name. This is for the rows that carry neither, which on the
#: live estate is most of the forty-eight that were never grouped at all.
#:
#: Anchored to the sixteen administrators rather than stemmed freely,
#: because free stemming is what put Generation Health and AHSS Zimbabwe in
#: the wrong place: both carry another society's scheme code.
LEADS_WITH = {
    "ALLIANCE": "AHA", "NORTHERN": "AHA", "MULTIMED": "AHA",
    "BUDGET": "BH",
    "BONVIE": "BONVMA", "NYARADZO": "BONVMA",
    "CELLMED": "CHMF",
    "CIMAS": "CIMAS",
    "EMAF": "EMAF", "ENGINEERING": "EMAF",
    "EMERALD": "EMAS",
    "GENERATION": "GHMA",
    "FBC": "FHI",
    "FLIMAS": "FLIMAS", "FIDELITY": "FLIMAS",
    "FMH": "FMH", "FIRST": "FMH",
    "ULTRAMED": "UMHMAS", "ULTRA": "UMHMAS",
    "MASCA": "MASCA",
    "MAISHA": "MHF",
    "PSMAS": "PSMAS", "PREMIER": "PSMAS",
    "QUEST": "QVA",
}


def the_main_medical_aid(name: str, scheme_code: str = "",
                         funder_code: str = "") -> tuple[str, str]:
    """Which of NH263's sixteen administrators a scheme row belongs to.

    Returns (the name a counter should see, why we think so) - or ("", "")
    where nothing says. An empty answer leaves the row alone, which is
    always better than putting a patient under the wrong society.

        "ALL THESE FUND SHOULD BE REPRESENTED BY THEIR MAIN MEDICAL AID IN
         THE MEDICAL AID DROPDOWNS"

    Strongest evidence first, and the two strong rungs read codes rather
    than names, so neither can reach across societies.
    """
    from .. import nexus_funders

    code = str(funder_code or "").strip().upper()
    if code and nexus_funders.the_main_medical_aid(code):
        return nexus_funders.the_main_medical_aid(code), \
            f"its funder row answers as {code}"

    scheme = str(scheme_code or "").strip().upper()
    if scheme:
        known = nexus_funders.by_fund_code(scheme)
        if known:
            theirs = str(known.get("funder_code") or "").upper()
            main = nexus_funders.the_main_medical_aid(theirs)
            if main:
                return main, f"its scheme code {scheme} is {theirs}'s fund"

    words = re.findall(r"[A-Za-z0-9]+", str(name or "").upper())
    for word in words[:2]:
        theirs = LEADS_WITH.get(word)
        if theirs:
            main = nexus_funders.the_main_medical_aid(theirs)
            if main:
                return main, f"its name leads with {word}"
    return "", ""
