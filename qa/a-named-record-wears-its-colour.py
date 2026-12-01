# -*- coding: utf-8 -*-
"""A record named in a table wears its family's colour, however it was linked.

WHY THIS EXISTS

    "rememeber the the how the color of patients/scripts/medicine metadata is
    in the dispensary history page, i feel like that what every table show be
    as well, the color codes, every table should color its metadata like that"

The colours existed. `qa/colour-language.py` measured them, `entityTone.ts`
decided what each means, and `qa/every-screen-speaks-the-colour-language.mjs`
checks that each SCREEN has a subject. None of the three asked the question
this one asks, which is the one a person actually sees:

    is the patient's name on this row navy, or is it grey?

AND ON SIXTY-FIVE ROWS IT WAS GREY. `EntityLink` coloured itself from `kind`:

    className={`entity-link ${toneClass(kind)}`}

and `toneClass(undefined)` is the empty string. Sixty-five links in this
product are written the short way - `to={`/products/${l.product_id}`}` - with
no `kind`, because the caller already knows the address. Every one of them
rendered with no colour at all. Which is worse than a product with no colour
language, because the same medicine was raspberry in the repeats table and
grey in the goods receipt, for a reason nobody could see and nothing said.

`EntityLink` now works the family out from the address when no `kind` is
given, and the eight record types that had routes but no entry in the map -
a goods received note, a return, an RFQ, a stock take, a bin, a remittance, a
claim receivable, a ledger account - were named so there was a colour to give.
Sixty-one of the sixty-five. The other four link to LIST screens rather than
to records, and a list is not a record.

WHAT IS GUARDED

  1. the address of every record type resolves to a family, and the
     longest-prefix rule still holds - so `/claim-batches/4` is money and not
     the stock `/batches/4`, and `/credit-accounts/3` is the ledger and not
     the CRM company at `/accounts/3`
  2. `EntityLink` still derives a family when it is given no kind
  3. every record type in the route map has a family, which TypeScript
     enforces at compile time and this restates at the level of the product:
     a route with no colour is a grey name on somebody's screen
  4. a table that names a patient, a prescriber, a medicine or a script as
     plain text says which it is, either by linking it or by wearing the class

Run: python -E qa/a-named-record-wears-its-colour.py [--plant]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
ROUTES = SRC / "entityRoutes.ts"
TONE = SRC / "entityTone.ts"
LINK = SRC / "components" / "Filters.tsx"

#: The field names that are unambiguously one of the four families. Only names
#: that mean one thing in this product: `name` could be anybody's and `code`
#: could be anything, so neither is here.
FIELD_FAMILY = {
    "patient": "person", "patient_name": "person",
    "doctor": "prescriber", "doctor_name": "prescriber",
    "prescriber": "prescriber",
    "product": "medicine", "product_name": "medicine", "drug": "medicine",
    "rx_number": "script",
}

#: Cells that name one of the four and are deliberately NOT coloured, with the
#: reason. A quiet row must not shout its family — the stylesheet says so in
#: as many words next to `.entity-link.muted`.
QUIETLY = {
    ("pages/StockPerformance.tsx", "product"):
        "the three top sellers behind a dead-stock figure, drawn `muted "
        "small` on purpose: it is context for the money beside it, and a row "
        "of raspberry names there reads as the subject of the table",
}


def the_routes_resolve() -> list[str]:
    """1, 2 and 3, read off the two modules rather than guessed.

    The resolver itself is TypeScript, so what is checked here is that the
    pieces it needs are present and that the ordering rule is stated. The
    resolution is exercised for real by qa/every-screen-speaks-the-colour-
    language.mjs, which compiles the module.
    """
    wrong = []
    routes = ROUTES.read_text(encoding="utf-8")
    tone = TONE.read_text(encoding="utf-8")
    link = LINK.read_text(encoding="utf-8")

    kinds = set(re.findall(r"^  (\w+): \(id: Id\)", routes, re.M))
    if not kinds:
        return ["no record types found in entityRoutes.ts"]

    # 3. Every route has a family. TypeScript enforces it; this says what it
    #    MEANS, which is the part a compiler cannot say.
    cut = tone.find("export const FAMILY")
    family_block = tone[cut:tone.find("};", cut)]
    named = set(re.findall(r"^  (\w+):", family_block, re.M))
    missing = sorted(kinds - named)
    if missing:
        wrong.append(
            f"FAIL {', '.join(missing)} can be linked to and has no family, "
            f"so wherever it is named it draws grey")

    # 1. The longest-prefix rule, which is what keeps the nested routes apart.
    if "familyOfPath" not in tone:
        wrong.append("FAIL entityTone has no familyOfPath, so a link written "
                     "with an address and no kind has no colour - which was "
                     "sixty-five of them")
    else:
        resolver = tone[tone.find("const BY_PATH"):tone.find("export function toneClass")]
        if "sort(" not in resolver:
            wrong.append(
                "FAIL the path lookup is not ordered, so a nested route is "
                "decided by whichever prefix is tested first: "
                "/claim-batches/4 reads as the stock /batches/4 and "
                "/credit-accounts/3 as the CRM company at /accounts/3")

    # 2. And the link actually uses it. Read from the function body, not the
    #    file: the import line names it too, so a check over the whole file
    #    passes a component that imports the resolver and never calls it -
    #    which is exactly what the plant does.
    cut = link.find("export function EntityLink")
    if cut >= 0:
        # THE FIRST BRACE IN THE FIRST COLUMN IS NOT THE FUNCTION'S. The
        # declared prop type closes with `}) {`, so the body ends at the
        # SECOND one. The same slip in
        # qa/a-claim-form-can-be-taken-away-as-a-file.py has the same note.
        body = link[cut:]
        ends = list(re.finditer(r"\n\}", body))
        link = body[:ends[1].end()] if len(ends) > 1 else body
    else:
        link = ""
    if not link:
        wrong.append("FAIL EntityLink is gone from components/Filters.tsx")
    elif "familyOfPath" not in link:
        wrong.append("FAIL EntityLink does not work a family out from the "
                     "address, so every link written with `to` and no `kind` "
                     "is uncoloured again")
    return wrong


def plain_names_say_what_they_are() -> list[str]:
    """4. A cell that prints an entity as text is coloured or is excused."""
    wrong = []
    cell = re.compile(r"<td([^>]*)>\s*\{([a-z]\w*)\.(\w+)\}\s*</td>")
    for path in sorted(SRC.rglob("*.tsx")):
        if "node_modules" in path.parts:
            continue
        rel = path.relative_to(SRC).as_posix()
        src = path.read_text(encoding="utf-8")
        for hit in cell.finditer(src):
            field = hit.group(3)
            family = FIELD_FAMILY.get(field)
            if not family:
                continue
            if (rel, field) in QUIETLY:
                continue
            if f"tone-{family}" in hit.group(1):
                continue
            line = src.count("\n", 0, hit.start()) + 1
            wrong.append(
                f"FAIL {rel}:{line} names a {family} as plain text with no "
                f"colour. Either link it or give it `tone-{family}` - a "
                f"medicine that is raspberry on one screen and grey on the "
                f"next teaches nothing")
    return wrong


CHECKS = [
    ("every record type has a colour and an address", the_routes_resolve),
    ("a plain name in a table says what it is", plain_names_say_what_they_are),
]


def report() -> int:
    wrong: list[str] = []
    for said, check in CHECKS:
        found = check()
        print(("  ok   " if not found else "  FAIL ") + said)
        for line in found:
            print("         " + line)
        wrong += found
    if wrong:
        print(f"\n{len(wrong)} problem(s)")
        return 1
    print("\nA named record wears its colour, however it was linked.")
    return 0


def plant() -> int:
    """Take the address lookup away from the link and prove it is caught."""
    src = LINK.read_text(encoding="utf-8")
    broken = src.replace(
        "  const family = kind ? undefined : familyOfPath(href);\n"
        "  const tone = kind ? toneClass(kind) : familyClass(family);",
        "  const tone = toneClass(kind);")
    if broken == src:
        print("could not plant: EntityLink does not derive a tone as expected")
        return 1
    LINK.write_text(broken, encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        said = done.stdout + done.stderr
        print(said)
        if "does not work a family out from the address" in said:
            print("PLANT CAUGHT")
            return 0
        print("PLANT MISSED - sixty-five grey links passed")
        return 1
    finally:
        LINK.write_text(src, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
