# -*- coding: utf-8 -*-
"""The claim form sent as characters still lands where the boxes are.

WHY THIS NEEDS A GUARD AT ALL

The pharmacy's pad is pre-printed and multi-part, and it goes through an Epson
LX-350. `services/claim_form_escp` sends that printer characters on its own
10-cpi, 6-lpi grid instead of a page, because a page reaches an impact printer
as a bitmap that a driver is free to scale — and a form scaled to 97% has
every figure in the wrong box while looking entirely normal.

That fix only holds if three things stay true, and all three are the kind that
break silently:

  ONE GEOMETRY. Every placement must come from `claim_form.FORM`. The moment a
  second set of measurements exists, the PDF and the character print start
  disagreeing about where the member's number goes, and nobody finds out until
  a funder returns a batch.

  NOTHING LEAVES ITS BOX. A grid has no sub-character positioning, so a value
  longer than its column cannot be shrunk the way the PDF renderer shrinks it.
  It has to be cut. A name that runs on into the scheme column is a claim
  somebody re-keys by hand.

  THE OFFSET IS WHOLE UNITS AND MOVES EVERYTHING. A tractor feed is off by one
  amount, not by twenty, and the operator can only say "one line high".

And the stream itself has to carry the pitch, or the printer prints the form at
whatever the last job left it set to — which is the same misalignment wearing a
different hat.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault(
    "DATABASE_URL",
    f"sqlite:///{(pathlib.Path(tempfile.gettempdir()) / 'rx-escp.db').as_posix()}")
sys.path.insert(0, str(ROOT / "backend"))

from app.services import claim_form, claim_form_escp as escp   # noqa: E402

#: A long value in every box, because short ones prove nothing about overrun.
VALUES = {key: "X" * 60 for key in claim_form.FORM.fields}
LINES = [{key: "Y" * 60 for key in claim_form.FORM.table.columns}
         for _ in range(claim_form.FORM.table.rows)]
COUNSEL = ["Z" * 200 for _ in range(claim_form.FORM.counselling.rows)]


def faults() -> list[str]:
    bad: list[str] = []
    form = claim_form.FORM

    # --- the pitch is what the whole thing rests on ----------------------
    if abs(escp.CHAR_MM - 2.54) > 0.001:
        bad.append(f"a character is {escp.CHAR_MM}mm and 10 cpi is 2.54mm")
    if abs(escp.LINE_MM - 25.4 / 6) > 0.001:
        bad.append(f"a line is {escp.LINE_MM}mm and 6 lpi is 4.233mm")

    # --- one geometry, not two -------------------------------------------
    source = (ROOT / "backend" / "app" / "services"
              / "claim_form_escp.py").read_text(encoding="utf-8")
    if "FORM = Form(" in source or "Box(x=" in source.split("def _place")[0]:
        bad.append("this module declares its own measurements: the pad is one "
                   "piece of paper and two descriptions of it drift")
    if "from .claim_form import" not in source:
        bad.append("the placements are not taken from claim_form, so the two "
                   "renderers can disagree about the same box")

    # --- nothing leaves its box ------------------------------------------
    rows = escp.grid(VALUES, LINES, COUNSEL)
    widest = escp._col(form.width) + 8
    for n, row in enumerate(rows):
        if len(row) > widest:
            bad.append(f"line {n} is {len(row)} characters on a form "
                       f"{widest} wide")
            break
    # Every field, measured against its own column.
    for key, box in form.fields.items():
        allowed = max(1, int(box.width / escp.CHAR_MM))
        at = escp._row(box.y)
        if at >= len(rows):
            bad.append(f"{key} lands on line {at} of a {len(rows)}-line form")
            continue
        run = rows[at].count("X")
        if run > allowed * 1.0 and len([k for k, b in form.fields.items()
                                        if escp._row(b.y) == at]) == 1:
            bad.append(f"{key} printed {run} characters into a box that holds "
                       f"{allowed}: it has run into whatever is beside it")

    # --- the page is the form's own length -------------------------------
    want = escp._row(form.height)
    if len(rows) != want:
        bad.append(f"the grid is {len(rows)} lines and the form is {want}")

    # --- the offset moves everything, in whole units ---------------------
    plain = escp.grid(VALUES, LINES, COUNSEL)
    moved = escp.grid(VALUES, LINES, COUNSEL, offset=(3, 2))
    first = next((i for i, r in enumerate(plain) if r.strip()), None)
    first_moved = next((i for i, r in enumerate(moved) if r.strip()), None)
    if first is None or first_moved is None:
        bad.append("nothing printed at all")
    else:
        if first_moved - first != 2:
            bad.append(f"two lines down moved the first row by "
                       f"{first_moved - first}")
        across = (len(moved[first_moved]) - len(moved[first_moved].lstrip())
                  - (len(plain[first]) - len(plain[first].lstrip())))
        if across != 3:
            bad.append(f"three characters across moved the first row by "
                       f"{across}")

    # --- and the stream says what pitch it is in -------------------------
    stream = escp.render(VALUES, LINES, COUNSEL)
    if not stream.startswith(escp.RESET):
        bad.append("the stream does not reset the printer, so it inherits "
                   "whatever the last job set")
    if escp.PICA not in stream:
        bad.append("the stream does not select 10 cpi, so every column is "
                   "wherever the last job left the pitch")
    if escp.SIX_LPI not in stream:
        bad.append("the stream does not select 6 lpi, so every row is "
                   "wherever the last job left the line spacing")
    if not stream.endswith(escp.FORM_FEED):
        bad.append("the stream does not end with a form feed, so the pad "
                   "walks out of register over a run")
    if b"\x1b" not in stream[:8]:
        bad.append("the stream opens with no escape codes at all")

    # --- a value a printer cannot spell must not stop the print ----------
    try:
        escp.render({**VALUES, "patient_name": "Tendai Mušonza 中"},
                    LINES, COUNSEL)
    except UnicodeEncodeError:
        bad.append("a name with a character the printer has no glyph for "
                   "aborts the whole claim instead of being spelled plainly")

    return bad


PLANTS = {
    "the pitch is wrong": (
        "backend/app/services/claim_form_escp.py",
        "CHAR_MM = 25.4 / 10.0",
        "CHAR_MM = 25.4 / 12.0",
    ),
    "a value is allowed to overrun its box": (
        "backend/app/services/claim_form_escp.py",
        "    said = said[:width]",
        "    said = said",
    ),
    "the offset is ignored": (
        "backend/app/services/claim_form_escp.py",
        "    col_offset, row_offset = int(offset[0]), int(offset[1])",
        "    col_offset, row_offset = 0, 0",
    ),
    "the pitch is not sent": (
        "backend/app/services/claim_form_escp.py",
        "    out += RESET + PICA + SIX_LPI",
        "    out += RESET",
    ),
    "the form feed is dropped": (
        "backend/app/services/claim_form_escp.py",
        "    out += FORM_FEED",
        "    pass",
    ),
    "an unspellable name aborts the print": (
        "backend/app/services/claim_form_escp.py",
        'row.encode("cp437", "replace")',
        'row.encode("cp437")',
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL the claim form on a character grid does not land in its "
              "boxes")
        for line in bad:
            print(f"  - {line}")
        return 1
    print("ok   one geometry, nothing outside its box, whole-unit offsets, "
          "and the pitch is stated")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once")
            missed.append(name)
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            # A fresh process: this one has already imported the module.
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
