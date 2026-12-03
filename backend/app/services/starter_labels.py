"""Labels every pharmacy starts with, taken off a real counter.

WHERE THESE CAME FROM

CareXpress ran twenty-six saved labels in the incumbent's "Free Type Labels"
window and sent them over as photographs of the screen. They are the labels a
Zimbabwean dispensary actually reaches for: the extemporaneous suspensions a
paediatric script needs, the external preparations that must say so, and the
over-the-counter analgesics that go out with directions and no claim behind
them. A new pharmacy opening on this system should not have to type them out
to find that out.

THEY ARE NOT ROWS, AND THAT IS DELIBERATE

`FreetypeLabel` carries `TenantMixin`, so a shared row would have to be
written once per pharmacy and corrected once per pharmacy, or else kept with
no pharmacy at all and read through `unscoped()` - a hole in the one boundary
this product is most careful about, opened for twenty-five constants. Held
here instead: identical for everybody, including pharmacies that do not exist
yet, reviewable in a diff, and with nothing in any tenant's list until
somebody keeps one. "If they want to" is the whole requirement.

WHAT WAS CHANGED ON THE WAY IN, AND WHY

  the name is the medicine      Eleven of the twenty-six were filed under a
                                name that is not what the label prints. The
                                slot called LORAZEPAM 2MG prints DIAZEPAM
                                5MG; CENVITAN 10S prints FLUCYTOSINE; GENTAIN
                                VIOLET prints GBH LOTION; FLUCONAZOLE 50MG
                                prints FRUSIMIDE. A dispenser reuses a slot
                                and retypes the body without renaming it,
                                which costs nothing while one person knows
                                the list and is a labelling error waiting to
                                happen on a shelf. Each one here is named by
                                the medicine it actually prints.

  no batch, no expiry           Every second slot carried a batch number and
                                an expiry off one box - and the proof of how
                                badly that works is in the data itself:
                                BETADINE 100ML and BETADINE 100ML SOLUTION
                                are the same label twice, because the batch
                                changed and somebody made a second slot. A
                                saved template cannot know what is printed on
                                the box in hand, and a wrong expiry on a
                                bottle is not a cosmetic fault. The dispenser
                                types the two that are true today.

  no pharmacy, no patient       The footers named CareXpress and its address,
                                which is not every pharmacy's address; the
                                "Shop details" button puts the reader's own
                                on. One label also carried a patient's name,
                                left behind from the day it was typed, and
                                somebody else's name is not a template.

  nothing else                  The directions, the warnings and the
                                strengths are exactly as that counter wrote
                                them, misspellings included. FRUSIMIDE,
                                CHLOPHENIRAMINE and ACRPTEGA are how the
                                pharmacy spells them; correcting a medicine's
                                name is a pharmacist's decision, not a
                                tidy-up, and each is editable before it
                                prints. One word was put right -
                                REFRIGEGERATE, which is an instruction and
                                not a medicine - and it is the only one.

  twenty-five, not twenty-six   Two slots held the same BETADINE label with
                                different batch numbers, and collapse into
                                one once the batch comes off. PYRIDOXINE 25MG
                                is not here at all: that slot printed
                                FRUSEMIDE, which has its own entry, and
                                writing a pyridoxine label nobody wrote would
                                be worse than the mis-naming this undoes.
"""
from __future__ import annotations

#: Name, then the lines as they print. Order is the order a pharmacy reads
#: them in, which is alphabetical by what the sticker says.
STARTERS: list[tuple[str, list[str]]] = [
    ("ACRPTEGA 300/300/50 TABLETS", [
        "ACRPTEGA 300/300/50 TABLETS X 30",
        "TAKE ONE TABLET ONCE DAILY",
        "AFTER FOOD",
    ]),
    ("BETADINE 100ML", [
        "BETADINE 100ML",
        "**FOR EXTERNAL USE ONLY**",
        "APPLY TO THE AFFECTED AREAS",
        "FOR CLEANING AND WASHING WOUNDS",
        "USE AS DIRECTED BY DOCTOR OR PHARMACIST",
    ]),
    ("CAPTOPRIL 12.5MG/5ML SUSPENSION", [
        "CAPTOPRIL 12.5MG/5ML",
        "EACH 5MLS CONTAINS 12.5MG CAPTOPRIL",
        "*SHAKE THE BOTTLE WELL BEFORE USE*",
        "",
        "GIVE 2.5MLS TWICE A DAY",
        "AFTER FEED",
    ]),
    ("CHLOPHENIRAMINE 4MG TABLETS", [
        "CHLOPHENIRAMINE 4MG X 20 TABLETS",
        "TAKE 1 TABLET THREE TIMES A DAY",
        "MAY CAUSE DROWSINESS",
    ]),
    ("CO-CODAMOL 10S (GIGAPYN)", [
        "CO-CODAMOL 10S (GIGAPYN)",
        "TAKE 2 TABLETS THREE TIMES DAILY",
        "WHEN NECESSARY FOR PAIN",
    ]),
    ("DIAZEPAM 5MG TABLETS, REDUCING COURSE", [
        "DIAZEPAM 5MG TABLETS",
        "",
        "TAKE 2 TABLETS 3 TIMES A DAY FOR 3 DAYS",
        "THEN TAKE TWO TABLETS TWICE DAILY FOR 3 DAYS",
        "THEN TAKE TWO TABLETS AT NIGHT FOR 3 DAYS",
        "THEN TAKE ONE TABLET AT NIGHT FOR 3 DAYS",
    ]),
    ("FLUCYTOSINE 500MG", [
        "FLUCYTOSINE 500MG",
        "",
        "TAKE THREE TABLETS FOUR TIMES A DAY",
        "AFTER FOOD",
    ]),
    ("FRUSEMIDE 5MG/1ML SUSPENSION", [
        "FRUSEMIDE 5MG/1ML SUSPENSION",
        "",
        "SHAKE WELL BEFORE USE",
        "GIVE 1ML ONCE DAILY",
    ]),
    ("FRUSIMIDE 10MG/5ML SUSPENSION", [
        "FRUSIMIDE 10MG/5ML SUSPENSION",
        "",
        "EACH 5ML CONTAINS 10MG",
        "OF FRUSIMIDE",
        "GIVE 2.5MLS TWICE DAILY",
        "AFTER FOOD",
        "",
        "**SHAKE WELL BEFORE USE**",
        "**REFRIGERATE**",
    ]),
    ("GBH LOTION BP 100ML", [
        "GBH LOTION BP 100ML",
        "(1% GAMMA BENZINE HEXACHLORIDE IN",
        "WHITE OIL)",
        "",
        "APPLY TO AFFECTED AREA AND",
        "RINSE OFF AFTER 12 HOURS",
        "",
        "* FOR EXTERNAL USE *",
    ]),
    ("GLYCERINE AND ITCHAMOL 1000MLS", [
        "GLYCERINE AND ITCHAMOL 1000MLS",
        "",
        "APPLY TO THE AFFECTED AREA",
        "AS DIRECTED BY NURSE OR PHYSICIAN",
    ]),
    ("IBUPROFEN 400MG TABLETS", [
        "IBUPROFEN 400MG TABLETS",
        "TAKE 1 TABLET THREE TIMES A DAY",
        "WHEN NECESSARY",
        "FOR PAIN AND INFLAMMATION",
    ]),
    ("LETROZOLE 2.5MG TABLETS", [
        "LETROZOLE 2.5MG TABS",
        "",
        "TAKE 1 TABLET ONCE DAILY",
        "FROM THE SECOND DAY OF",
        "MENSTRUATION",
    ]),
    ("MAGNESIUM TRISILICATE (MMT) 20S", [
        "MAGNESIUM TRISILICATE (MMT) 20S",
        "",
        "CHEW/SUCK 2 TABLETS",
        "",
        "THREE TIMES A DAY",
    ]),
    ("MEFENAMIC ACID 250MG 10S", [
        "MEFENAMIC ACID 250 MG 10S",
        "TAKE ONE CAPSULE THREE TIMES DAILY",
        "WHEN NECESSARY",
        "FOR PAIN AND INFLAMMATION",
    ]),
    ("METRONIDAZOLE POWDER", [
        "METRONIDAZOLE POWDER (FOR EXTERNAL USE ONLY)",
        "APPLY TO THE AFFECTED AREAS AS",
        "DIRECTED BY NURSE",
        "OR DOCTOR",
    ]),
    ("PARACETAMOL 500MG (VARIPAN)", [
        "PARACETAMOL 500MG(VARIPAN) 30 TABLETS",
        "",
        "TAKE 2 TABLETS THREE TIMES DAILY",
        "",
        "WHEN NECESSARY FOR PAIN",
    ]),
    ("POTASSIUM CHLORIDE SLOW K 300MG/5ML", [
        "POTASSIUM CHLORIDE SLOW K 300MG/5ML",
        "",
        "SHAKE WELL BEFORE USE",
        "TAKE 5MLS TWICE A DAY AFTER FOOD UNTIL FINISHED",
    ]),
    ("PREDNISOLONE 5MG/5ML SUSPENSION", [
        "PREDNISOLONE 5MG/5ML SUSPENSION",
        "",
        "SHAKE WELL BEFORE USE",
        "GIVE 5ML ONCE DAILY FOR 2 DAYS THEN",
        "GIVE 2.5MLS ONCE DAILY FOR 3 DAYS",
    ]),
    ("PROPAIN TABLETS 10S", [
        "PROPAIN TABLETS 10S",
        "TAKE 2 TABLETS ORALLY",
        "THREE TIMES A DAY",
        "WHEN NECESSARY FOR PAIN",
    ]),
    ("PYNGO TABLETS 4S", [
        "PYNGO TABLETS 4S",
        "TAKE 2 TABLETS THREE TIMES DAILY",
        "WHEN NECESSARY FOR PAIN",
    ]),
    ("SODIUM CHLORIDE NASAL DROPS", [
        "SODIUM CHLORIDE NASAL DROPS",
        "",
        "INSTIL TWO DROPS IN BOTH NOSTRILS",
        "THREE TIMES DAILY WHEN NECESSARY",
    ]),
    ("SPIRONOLACTONE 3.125MG/5ML SUSPENSION", [
        "SPIRONOLACTONE 3.125MG/5ML",
        "",
        "EACH 5MLS CONTAINS 3.125MG SPIRONOLACTONE",
        "*SHAKE THE BOTTLE WELL BEFORE USE*",
        "GIVE 5ML TWICE DAILY",
        "AFTER FEED",
    ]),
    ("SURGICAL SPIRIT 100MLS", [
        "SURGICAL SPIRIT 100MLS",
        "",
        "**FOR EXTERNAL USE ONLY**",
        "APPLY TO THE AFFECTED AREAS",
    ]),
    ("TRANEXAMIC ACID 125MG/5ML", [
        "TRANEXAMIC ACID 125MG/5ML",
        "",
        "**SHAKE BOTTLE WELL**",
        "",
        "GIVE 5ML TWICE DAILY",
        "FOR 5 DAYS",
        "DISCARD REMAINDER",
    ]),
]


def offered(kept_names: set[str], needle: str = "",
            lines: int = 16) -> list[dict]:
    """The starters this pharmacy has not already got, matching `needle`.

    A pharmacy that has kept its own ASPIRIN TABS must not be offered a second
    row called the same thing: the two would sit side by side in one list with
    no way to tell them apart, and whichever was picked would be a coin toss.
    Matched on the name, upper-cased and squeezed, because that is the only
    thing either list is found by.

    `lines` is the roll's line count, passed in rather than imported so this
    module knows nothing about the router it is read through. Padding here and
    not in the caller keeps one shape coming out of the endpoint.
    """
    held = {" ".join(name.upper().split()) for name in kept_names}
    want = " ".join((needle or "").upper().split())
    out: list[dict] = []
    for name, body in STARTERS:
        if " ".join(name.upper().split()) in held:
            continue
        if want and want not in name.upper():
            continue
        out.append({
            "description": name,
            "lines": (list(body) + [""] * lines)[:lines],
        })
    return out
