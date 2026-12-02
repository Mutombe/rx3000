"""A claim with more medicines than the form holds runs onto more sheets.

THE FAULT

`claim_form.FORM.table.rows` is 5, and all three renderers walked it:

    for n in range(form.table.rows):
        row = lines[n] if n < len(lines) else {}

That is the FORM's rows, not the claim's lines, so a sixth medicine was
dropped. Silently, with one `showPage()` per renderer, on the document that
goes to the funder and the one the patient is handed. A nine-line script
produced a five-line claim and nothing anywhere said so.

WHAT IS ASSERTED, by rendering real documents and reading them back - not by
reading the source, because the fault was never in a name:

  every medicine prints        the last line of a 13-line claim is on a sheet
  the sheets appear            6 medicines is 2 sheets, 13 is 3, 5 is still 1
  a short claim is unchanged   5 medicines prints exactly one sheet, as it
                               always did
  the total is claimed ONCE    `gross_claimed` on two sheets reads as two
                               claims for the same money, and a clerk keying
                               both would bill the scheme twice
  the total is on the last     and not missing altogether, which is how the
                               first version of `values_for` failed: it
                               filtered to the identity block first and the
                               "keep the total on the last sheet" line had
                               nothing left to keep
  a sheet says whose it is     the membership number is on EVERY sheet, or a
                               page separated in a funder's post room cannot
                               be put back
  and which sheet it is        a paginated claim says "Page 2 of 3"; a claim
                               that fits one page says nothing, because
                               "Page 1 of 1" is noise on every claim ever
                               printed
  the address is not repeated  a continuation sheet is not posted on its own

    python -E qa/a-claim-does-not-stop-at-five-medicines.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services import claim_form, claim_form_escp, claim_pages  # noqa: E402

PASS, FAIL = [], []

#: Values a real claim carries, chosen so each is findable in the output and
#: unambiguous: no figure here is a substring of another.
VALUES = {
    "patient_name": "KUSANGAYA TSITSI",
    "medical_scheme": "CIMAS",
    "member_surname": "KUSANGAYA",
    "member_number": "778899",
    "dependant_suffix": "01",
    "postal_address": "BOX 4417 BULAWAYO",
    "gross_claimed": "149.37",
    "prescription_no": "RX261100057",
    "pharmacy_no": "270822",
}

FF = chr(12)


def ok(what: str) -> None:
    PASS.append(what)
    print(f"  ok   {what}")


def no(what: str, why: str) -> None:
    FAIL.append(what)
    print(f"  X    {what}\n       {why}")


def medicines(n: int) -> list[dict]:
    """n lines, each named so the last one is findable on its own."""
    return [{"drug": f"MEDICINE-{i + 1:02d}", "quantity": "30",
             "charge": "10.00", "price_code": "A"} for i in range(n)]


def pdf_sheets(raw: bytes) -> list[str]:
    """One string per printed page, in order.

    reportlab writes a content stream per page, and the text-showing ones are
    the pages: a stream with no `Tj` in it is a font or an image. Returning
    them separately is what lets this guard say WHICH sheet a value is on,
    which is the property that matters and the one a whole-document count
    cannot see.
    """
    return [sheet for sheet in _streams(raw) if "Tj" in sheet or "TJ" in sheet]


def _streams(raw: bytes) -> list[str]:
    """Every stream in a PDF, decoded, in the order they appear."""
    import base64
    import zlib
    out: list[str] = []
    for blob in re.findall(rb"stream\r?\n(.*?)endstream", raw, re.S):
        # TWO FILTERS, IN THE ORDER REPORTLAB WRITES THEM. Its default is
        # ASCII85 over Flate, so inflating the raw bytes fails with
        # "incorrect header check" - and the first version of this guard
        # therefore found no text at all and reported every property of every
        # document broken, including the ones that were right.
        body = blob.strip()
        for undo in (
            lambda b: zlib.decompress(base64.a85decode(b, adobe=True)),
            zlib.decompress,
            lambda b: base64.a85decode(b, adobe=True),
        ):
            try:
                out.append(undo(body).decode("latin-1", "replace"))
                break
            except Exception:                              # noqa: BLE001
                continue
    return out


def check(name: str, sheets: list[str], *, want_sheets: int, lines: int):
    """Every property, for one rendering of one claim.

    SHEET BY SHEET, NOT A COUNT OVER THE WHOLE DOCUMENT. The first version of
    this took the concatenated text and counted occurrences, and a plant that
    moved the TOTAL from the last sheet to the first sailed through it: the
    figure still appeared exactly once. Which sheet a value is on is the whole
    property, so the text arrives split.
    """
    where = f"{name}, {lines} medicines"
    whole = "".join(sheets)

    if len(sheets) != want_sheets:
        no(f"{where}: {want_sheets} sheet(s)",
           f"it produced {len(sheets)}, so medicines are either dropped or "
           f"reprinted")
        return
    ok(f"{where}: {want_sheets} sheet(s)")

    last = f"MEDICINE-{lines:02d}"
    if last not in whole:
        no(f"{where}: the last medicine is printed",
           f"{last} is on no sheet; this is the bug the funder sees - a claim "
           f"for medicines it does not list")
    else:
        ok(f"{where}: the last medicine is printed")

    # --------------------------------------------- the total, and only once
    on = [n + 1 for n, sheet in enumerate(sheets)
          if VALUES["gross_claimed"] in sheet]
    if not on:
        no(f"{where}: the amount claimed is on the claim",
           "no total on any sheet, which a funder rejects outright")
    elif len(on) > 1:
        no(f"{where}: the amount claimed is on one sheet",
           f"it is on sheets {on}, so a clerk keying each sheet would bill "
           f"the scheme {len(on)} times for one dispensing")
    elif on[0] != want_sheets:
        no(f"{where}: the amount claimed is on the LAST sheet",
           f"it is on sheet {on[0]} of {want_sheets}; a total above the "
           f"medicines it totals reads as the claim ending there")
    else:
        ok(f"{where}: the amount claimed is on the last sheet, once")

    # ------------------------------------------ whose claim, on every sheet
    naked = [n + 1 for n, sheet in enumerate(sheets)
             if VALUES["member_number"] not in sheet]
    if naked:
        no(f"{where}: every sheet says whose claim it is",
           f"sheet(s) {naked} carry no membership number, so one separated "
           f"in a funder's post room cannot be put back")
    else:
        ok(f"{where}: every sheet carries the membership number")

    # ----------------------------------------- the address, first sheet only
    posted = [n + 1 for n, sheet in enumerate(sheets)
              if VALUES["postal_address"] in sheet]
    if posted != [1]:
        no(f"{where}: the address is on the first sheet only",
           f"it is on sheets {posted}; a continuation sheet is not posted on "
           f"its own")
    else:
        ok(f"{where}: the address is on the first sheet only")

    # ------------------------------------------------------ the page marker
    marked = [n + 1 for n, sheet in enumerate(sheets)
              if f"of {want_sheets}" in sheet]
    if want_sheets > 1 and len(marked) != want_sheets:
        no(f"{where}: every sheet says which it is",
           f"only sheet(s) {marked} are marked, so a funder holding one of "
           f"{want_sheets} cannot tell, and nor can the dispensary filing it")
    elif want_sheets == 1 and marked:
        no(f"{where}: a single sheet says nothing about pages",
           "it printed a page marker on a claim that fits one page, which is "
           "noise on every claim the dispensary prints")
    else:
        ok(f"{where}: the page marker is on every sheet when there is more "
           f"than one, and on none when there is not")


def run():
    # ------------------------------------------------- the arithmetic alone
    sums = [(0, 1), (1, 1), (5, 1), (6, 2), (10, 2), (11, 3), (13, 3)]
    bad = [(n, want) for n, want in sums
           if claim_pages.how_many(medicines(n), 5) != want]
    if bad:
        no("the sheet count is right at the boundaries",
           f"wrong for {bad}; 5 must be one sheet and 6 must be two")
    else:
        ok("the sheet count is right at the boundaries, 0 and 5 and 6 and 11")

    # A claim with nothing on it still prints: a dispenser who opens the form
    # to fill in by hand gets a form, not an empty file.
    if claim_pages.how_many([], 5) != 1:
        no("an empty claim still prints one sheet", "it produced none")
    else:
        ok("an empty claim still prints one sheet")

    # ------------------------------------------- numbering runs through
    if claim_pages.line_number(1, 0, 5) != "06":
        no("the line numbers run through the sheets",
           f"row one of sheet two is "
           f"{claim_pages.line_number(1, 0, 5)}, so two medicines share a "
           f"number and the funder cannot tell them apart")
    else:
        ok("the line numbers run through the sheets, 06 on sheet two")

    # ------------------------------------------------- the real documents
    for n, want in ((5, 1), (6, 2), (13, 3)):
        lines = medicines(n)

        raw = claim_form.render(VALUES, lines, ["Take with food."])
        check("overlay PDF", pdf_sheets(raw), want_sheets=want, lines=n)

        raw = claim_form.render_full(VALUES, lines, ["Take with food."])
        check("blank-paper PDF", pdf_sheets(raw), want_sheets=want, lines=n)

        # The printer stream ends each sheet with a form feed, so the split
        # has one empty tail to drop.
        out = claim_form_escp.render(VALUES, lines, ["Take with food."])
        body = out.decode("cp437", "replace")
        check("printer stream", [bit for bit in body.split(FF) if bit.strip()],
              want_sheets=want, lines=n)


def main() -> int:
    print("\n  a claim does not stop at five medicines\n")
    run()
    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
    return 1 if FAIL else 0


PLANTS = {
    "the form truncates at its own row count again": [
        "backend/app/services/claim_pages.py",
        "    return max(1, ceil(len(lines or []) / per_page))",
        "    return 1",
    ],
    "the total is printed on every sheet": [
        "backend/app/services/claim_pages.py",
        'LAST_PAGE_ONLY = ("gross_claimed",)',
        "LAST_PAGE_ONLY = ()",
    ],
    "a continuation sheet stops saying whose it is": [
        "backend/app/services/claim_pages.py",
        '    "member_number",\n',
        "",
    ],
    "the page marker goes quiet": [
        "backend/app/services/claim_pages.py",
        '        return f"Page {page + 1} of {pages} - {more} on the next sheet."',
        '        return ""',
    ],
    "a one-page claim starts announcing itself": [
        "backend/app/services/claim_pages.py",
        "    if pages <= 1:\n        return \"\"",
        "    if pages <= 0:\n        return \"\"",
    ],
    "the overlay stops paginating": [
        "backend/app/services/claim_form.py",
        "    pages = 1 if show_boxes else claim_pages.how_many(lines, per)",
        "    pages = 1",
    ],
    "the printer stream stops paginating": [
        "backend/app/services/claim_form_escp.py",
        "    sheets = claim_pages.how_many(lines, form.table.rows)",
        "    sheets = 1",
    ],
}


def plant() -> int:
    missed = []
    for name, (rel, frm, to) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if frm not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(frm, to, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS, AND NO BYTECODE: this process imported the
            # module being planted, so re-running in here would test the copy
            # in memory, and a .pyc written now would outlive the restore and
            # fail the next honest run on correct source.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(HERE / pathlib.Path(__file__).name)],
                cwd=ROOT, capture_output=True, env=env)
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
            for junk in (ROOT / rel).parent.glob("__pycache__/*.pyc"):
                try:
                    junk.unlink()
                except OSError:
                    pass
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
