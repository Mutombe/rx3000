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
    "member_name": "person", "customer_name": "person",
    "dispensed_by": "person", "created_by": "person",
    "requested_by": "person", "approved_by": "person",
    "given_to": "person", "full_name": "person",
    "doctor": "prescriber", "doctor_name": "prescriber",
    "prescriber": "prescriber",
    "product": "medicine", "product_name": "medicine", "drug": "medicine",
    "rx_number": "script",
}

#: What already carries a family, so a cell holding one of these is covered.
#: `script-id` is in here because the stylesheet gives that class the script
#: colour by name — it IS a script number, and said so in CSS rather than at
#: four call sites.
CARRIES = (
    "tone-person", "tone-prescriber", "tone-script", "tone-medicine",
    "tone-money", "<EntityLink", "<Person ", "script-id",
)

#: A cell can MENTION an entity without DRAWING it, and those are not names
#: on a screen: a button's `aria-label`, a `title` for a tooltip, a money
#: figure worked out from a product's price. Colouring them would mean
#: colouring nothing, since there is no text there to colour.
NOT_A_NAME = ('aria-label', 'className="actions', 'className="num',
              'title={', 'dh-actions')

#: A code is not a name. Every stock code in the product is drawn mono and
#: grey, and the medicine's NAME beside it carries the colour — which is the
#: rule: the record's name wears its family, and a secondary identifier
#: beside it stays quiet so the two are told apart at a glance.
A_CODE_NOT_A_NAME = ("stock_code", "barcode", "username", "policy_number")

#: Cells that name one of the four and are deliberately NOT coloured, with the
#: reason. A quiet row must not shout its family — the stylesheet says so in
#: as many words next to `.entity-link.muted`.
QUIETLY = {
    ("pages/RaiseTransferNote.tsx", "product"):
        "the stock CODE column, drawn mono beside the product name, which "
        "does carry the colour. A code is an identifier and a name is a "
        "name, and the whole product draws codes quietly so the two are "
        "told apart",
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


def cells_of(src: str):
    """Yield (offset, text) for each <td>...</td>, counting nesting.

    A regex cannot do this: `<td><b>{x}</b></td>` and a cell containing
    another table both need the depth counted, and the old one-expression
    pattern dodged the problem by only ever matching cells with nothing in
    them. That is why it passed over every screen this was reported on.
    """
    for opened in re.finditer(r"<td\b", src):
        depth = 0
        at = opened.start()
        while True:
            nxt_open = src.find("<td", at + 1)
            nxt_shut = src.find("</td>", at + 1)
            if nxt_shut < 0:
                break
            if 0 <= nxt_open < nxt_shut:
                depth += 1
                at = nxt_open
                continue
            if depth == 0:
                yield opened.start(), src[opened.start():nxt_shut + 5]
                break
            depth -= 1
            at = nxt_shut


def renders_of(src: str):
    """Yield (offset, text) for each column `render: (row) => ...` body.

    A third of this product's tables are built from column definitions
    rather than written as rows, and the stock table — the one somebody
    asked about by name — is one of them. A check that reads only `<td>`
    does not see them at all.
    """
    for opened in re.finditer(r"render:\s*\([^)]*\)\s*=>", src):
        tail = src[opened.end():opened.end() + 500]
        cut = tail.find("render:")
        body = tail[:cut] if cut > 0 else tail
        yield opened.start(), body.split("\n    {")[0]


def a_name_in_a_table_wears_its_family() -> list[str]:
    """4. Anything in a table that names a record is coloured, or excused.

    Reads both shapes a table is written in, and both the cell's attributes
    and everything inside it — because the colour can be on the cell, on a
    span, on the `<b>` or on an `EntityLink`, and all four are correct.
    """
    wrong = []
    for path in sorted(SRC.rglob("*.tsx")):
        if "node_modules" in path.parts:
            continue
        rel = path.relative_to(SRC).as_posix()
        src = path.read_text(encoding="utf-8")

        for where, text in [*cells_of(src), *renders_of(src)]:
            if any(skip in text for skip in NOT_A_NAME):
                continue
            named = {}
            for hit in re.finditer(r"\.(\w+)\b", text):
                field = hit.group(1)
                if field in A_CODE_NOT_A_NAME:
                    continue
                family = FIELD_FAMILY.get(field)
                if family:
                    named.setdefault(family, field)
            if not named:
                continue
            covered = any(c in text for c in CARRIES)
            for family, field in sorted(named.items()):
                if f"tone-{family}" in text:
                    continue
                if covered:
                    # Something in this cell carries a family. It may be a
                    # different field's, which is why the survey that found
                    # these was run by hand — but failing here would mean
                    # failing every correctly-coloured cell that also
                    # mentions a second record, and that is noise.
                    continue
                if (rel, field) in QUIETLY:
                    continue
                line = src.count("\n", 0, where) + 1
                wrong.append(
                    f"FAIL {rel}:{line} names a {family} (`{field}`) in a "
                    f"table with no colour. Link it, wrap it in a "
                    f"`tone-{family}`, or add it to QUIETLY with the "
                    f"reason - a medicine that is raspberry on one screen "
                    f"and grey on the next teaches nothing")
    return wrong


CHECKS = [
    ("every record type has a colour and an address", the_routes_resolve),
    ("a name in a table wears its family", a_name_in_a_table_wears_its_family),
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


def plant_the_will_call_list() -> int:
    """Put the reported bug back: an uncoloured name in a real table.

    This is the plant that matters, because the check that was here before
    read only `<td>{x.field}</td>` and the four screens this was reported on
    were all written some other way. Every one of them passed.
    """
    where = SRC / "pages" / "StockTake.tsx"
    src = where.read_text(encoding="utf-8")
    broken = src.replace('<td><b className="tone-medicine">{r.product}</b></td>',
                         "<td><b>{r.product}</b></td>")
    if broken == src:
        print("could not plant: StockTake does not colour its medicine as "
              "expected")
        return 1
    where.write_text(broken, encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        said = done.stdout + done.stderr
        print(said)
        if "names a medicine (`product`) in a table with no colour" in said:
            print("PLANT CAUGHT")
            return 0
        print("PLANT MISSED - a bold grey medicine in the stock-take table "
              "passed, which is the shape of every screen this was reported "
              "on")
        return 1
    finally:
        where.write_text(src, encoding="utf-8")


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
    if "--plant" in sys.argv:
        sys.exit(plant())
    if "--plant-cell" in sys.argv:
        sys.exit(plant_the_will_call_list())
    sys.exit(report())
