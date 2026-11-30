# -*- coding: utf-8 -*-
"""A claim form can be taken away as a file, and the file is a form.

WHY THIS EXISTS

    "is is possible to just download a filled claim form, yes there is a
    printing option but what about downloading if the machine that need that
    old form is not working"

Every route to a claim form in this product ended at a printer, and the printer
is the one thing in a pharmacy that is broken. A shortfall found on a Saturday
with the pad printer dead, a funder who asks for the form by mail, a till with
nothing routed for claims at all - in all three the sheet was already built on
the server and there was no way to get hold of it.

THE RULE THIS FILE HOLDS

A download is always the WHOLE DRAWN FORM on A4 - boxes, captions and values -
and never either of the other two things this endpoint can return.

  The overlay is the figures alone on an empty page the size of the bought
  stationery. Opened away from that stationery it is a scatter of numbers with
  no captions, which is worse than nothing: it reads as a corrupted form rather
  than as an overlay, and somebody will send it to a funder.

  The ESC/P stream is not a document at all. It is characters on an Epson
  LX-350's own grid, and a `.prn` in Downloads can be read, mailed or printed
  on exactly one machine - the machine whose being broken is the reason
  somebody pressed Download.

So `claimFormFile` sends `paper=blank`, which is the only place in the product
that deliberately overrides `claimform.paper`. If that parameter is ever
dropped as a tidy-up, a pharmacy set up for its pad will download a `.prn` and
the feature silently stops being a feature.

WHAT IS GUARDED

  1. the download asks for `paper=blank`
  2. `blank` reaches the whole-form renderer in the router, and the character
     stream is only reachable by naming the matrix
  3. the whole form really does carry the captions - it is a form, not an
     overlay
  4. every screen that prints a claim form also offers to save one
  5. the download goes through the shared download route, so it works in the
     desktop shell, and never through the printer chooser

Run: python -E qa/a-claim-form-can-be-taken-away-as-a-file.py [--plant]
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

RULE = ROOT / "frontend/src/claimFormPrint.ts"
BUTTON = ROOT / "frontend/src/components/ClaimFormButton.tsx"
ROUTER = ROOT / "backend/app/routers/prescriptions_router.py"

#: Screens that can print a claim form, and must therefore be able to save one.
#: Named rather than discovered, so a sixth screen is a deliberate addition to
#: this list and not a quiet omission from the feature.
SCREENS = [
    "frontend/src/pages/DispensingDetail.tsx",
    "frontend/src/pages/PrescriptionDetail.tsx",
    "frontend/src/pages/Scripts.tsx",
    "frontend/src/pages/DispensingHistory.tsx",
    "frontend/src/pages/Dispense.tsx",
]


def asks_for_the_whole_form() -> list[str]:
    """1. The download names plain paper, overriding the pharmacy's setting."""
    src = RULE.read_text(encoding="utf-8")
    cut = src.find("export function claimFormFile")
    if cut < 0:
        return ["claimFormFile is gone from claimFormPrint.ts"]
    # To the end of the function. The FIRST brace in the first column closes
    # the declared return type, not the body, so it is the second one.
    said = src[cut:]
    ends = list(re.finditer("\n}", said))
    if len(ends) > 1:
        said = said[:ends[1].end()]
    if "paper=blank" not in said:
        return ["FAIL the download does not ask for paper=blank, so a "
                "pharmacy set up for its pad downloads an ESC/P stream "
                "instead of a form"]
    if "claim-form.pdf" not in said:
        return ["claimFormFile no longer points at claim-form.pdf"]
    return []


def blank_means_the_whole_form() -> list[str]:
    """2. The router's branches: blank draws, matrix must be named to reach."""
    src = ROUTER.read_text(encoding="utf-8")
    cut = src.find("def claim_form_pdf")
    if cut < 0:
        return ["the claim-form endpoint is gone"]
    body = src[cut:src.find("\n@router", cut)]

    matrix = re.search(r'if want in \(([^)]*)\):\s*\n\s*from \.\.services '
                       r'import claim_form_escp', body)
    if not matrix:
        return ["the character-stream branch is no longer chosen by `want`, "
                "so a download cannot be kept away from it"]
    if "blank" in matrix.group(1):
        return ["FAIL `blank` is listed on the character-stream branch, so a "
                "download returns a .prn"]

    plain = re.search(r'elif want in \(([^)]*)\):\s*\n\s*pdf = '
                      r'claim_form\.render_full', body)
    if not plain:
        return ["FAIL `blank` no longer reaches render_full, so a download is "
                "the overlay rather than the form"]
    if '"blank"' not in plain.group(1):
        return ["FAIL `blank` is not on the whole-form branch"]
    return []


def the_file_is_a_form() -> list[str]:
    """3. The captions are on the paper, so it reads as a form on its own."""
    from app.services import claim_form

    values = {name: "X" for name in claim_form.FORM.fields}
    lines = [{"drug": "AMOXIL 500MG CAP", "price_code": "123456",
              "quantity": "21", "day": "30", "month": "11", "year": "26",
              "charge": "12.00", "repeats": ""}]
    whole = claim_form.render_full(values, lines, ["AMOXIL: one three times"],
                                   paper="A4")
    overlay = claim_form.render(values, lines, ["AMOXIL: one three times"],
                                offset=(0, 0))
    if not whole.startswith(b"%PDF-"):
        return ["the whole form is not a PDF"]

    said = drawn_text(whole)
    missing = [c.text for c in claim_form.FORM.captions[:12]
               if c.text not in said]
    if missing:
        return [f"FAIL the downloaded form is missing its own captions "
                f"({', '.join(missing[:3])}), so it is an overlay with no "
                f"boxes to read the figures against"]
    if len(whole) <= len(overlay):
        return ["FAIL the whole form is no larger than the overlay, so it is "
                "drawing nothing extra"]
    return []


def drawn_text(pdf: bytes) -> str:
    """Whatever text the page actually draws, streams decompressed.

    ReportLab compresses its content streams, so the captions are not findable
    in the bytes as they stand - and a check that looked for them raw would
    pass the day somebody turned compression off and fail every other day.
    """
    out = []
    for raw in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        body = raw.strip()
        # ReportLab's own pair of filters, outermost first: ASCII85 over
        # Flate. All three are tried, so this still says something on the day
        # compression is turned off rather than silently finding nothing.
        for undo in (lambda b: zlib.decompress(base64.a85decode(b, adobe=True)),
                     zlib.decompress,
                     lambda b: b):
            try:
                out.append(undo(body).decode("latin-1"))
                break
            except Exception:
                continue
    return "".join(out)


def every_screen_can_save_it() -> list[str]:
    """4. Nowhere prints a claim form without also being able to save one."""
    wrong = []
    for name in SCREENS:
        src = (ROOT / name).read_text(encoding="utf-8")
        prints = ("ClaimFormButton" in src or "printClaimForm" in src)
        saves = ("ClaimFormDownload" in src or "useClaimFormDownload" in src)
        if prints and not saves:
            wrong.append(f"FAIL {name} can print a claim form and cannot save "
                         f"one, which is the screen somebody is on when the "
                         f"printer is dead")
    return wrong


def the_download_is_not_a_print() -> list[str]:
    """5. Through the shared download route, and nowhere near the printer."""
    src = BUTTON.read_text(encoding="utf-8")
    cut = src.find("export function useClaimFormDownload")
    if cut < 0:
        return ["useClaimFormDownload is gone"]
    body = src[cut:src.find("\n}", cut)]
    if "fetchFile" not in body:
        return ["FAIL the download does not go through the shared download "
                "route, and an anchor click saves nothing in the desktop "
                "shell - the press lands and no file ever appears"]
    if "sendClaimForm" in body or "willPrintDirectly" in body:
        return ["FAIL the download asks the printer chooser, which can hand "
                "it to a printer instead of saving it"]
    return []


CHECKS = [
    ("the download asks for the whole form", asks_for_the_whole_form),
    ("blank reaches the whole-form renderer", blank_means_the_whole_form),
    ("the file is a form, captions and all", the_file_is_a_form),
    ("every screen that prints can save", every_screen_can_save_it),
    ("the download never asks the printer", the_download_is_not_a_print),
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
    print("\nA claim form can be taken away as a file, and the file is a form.")
    return 0


def plant() -> int:
    """Drop `paper=blank` and prove the first check catches it.

    In a fresh subprocess with no bytecode written: this process has already
    imported the renderer, and a plant whose re-check runs here would be
    reading a module that no longer matches the file on disk.
    """
    src = RULE.read_text(encoding="utf-8")
    broken = src.replace("claim-form.pdf?paper=blank", "claim-form.pdf")
    if broken == src:
        print("could not plant: the path is not written as expected")
        return 1
    RULE.write_text(broken, encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        said = done.stdout + done.stderr
        print(said)
        if "does not ask for paper=blank" in said:
            print("PLANT CAUGHT")
            return 0
        print("PLANT MISSED - the guard passed a download that returns a "
              ".prn to a pharmacy with a pad")
        return 1
    finally:
        RULE.write_text(src, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
