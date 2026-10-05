"""Everything this pharmacy sends out is in the pharmacy's own face.

WHY THIS IS CHECKED RATHER THAN TRUSTED

`brand.use_fonts` falls back to Helvetica when the font files cannot be read,
and says so by returning that name — which is right, because a document that
prints in Helvetica is far better than one that does not print. But the
fallback is silent at the call site: nothing downstream looks at what it
returned, so a missing or renamed TTF turns every exported document in the
product into Helvetica and the only symptom is that it looks slightly wrong to
somebody who may not know why.

DECLARING A FONT IS NOT USING ONE

ReportLab writes `/F1 12 Tf` — its Helvetica default — into the resources of
every page whether or not a single character follows it. So checking which
fonts a PDF DECLARES proves nothing; the first version of this check said
"Manrope and Helvetica" about a document that was entirely Manrope. What
settles it is walking the content stream and asking which font was selected
each time text was actually shown.

Run: python qa/every-pdf-is-set-in-manrope.py [--plant]
"""
from __future__ import annotations

import io
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SELECT = re.compile(rb"/([A-Za-z0-9+]+)\s+[\d.]+\s+Tf")
SHOW = re.compile(rb"\)\s*Tj|\]\s*TJ|\)\s*'|\)\s*\"")


def faces_drawn(pdf: bytes) -> dict[str, int]:
    """Every face that actually shows a glyph, and how many runs it draws."""
    from pypdf import PdfReader

    out: dict[str, int] = {}
    for page in PdfReader(io.BytesIO(pdf)).pages:
        fonts = {
            k.lstrip("/"): str(v.get_object().get("/BaseFont", "?"))
            for k, v in page.get("/Resources", {}).get("/Font", {}).items()
        }
        stream = page.get_contents().get_data()
        marks = [(m.start(), "select", m.group(1).decode())
                 for m in SELECT.finditer(stream)]
        marks += [(m.start(), "show", "") for m in SHOW.finditer(stream)]
        marks.sort()
        current = ""
        for _, what, name in marks:
            if what == "select":
                current = fonts.get(name, name)
            elif current:
                out[current] = out.get(current, 0) + 1
    return out


#: The sample each writer is asked to produce. Two rows and no rows, because an
#: empty export still has to be a document rather than a blank page.
ROWS = [
    {"code": "12421", "name": "Amoxicillin", "strength": "500mg",
     "pack": 21, "price": 4.5, "on_hand": 120, "expires": date(2027, 3, 1)},
    {"code": "AVAK0096", "name": "Paracetamol", "strength": "500mg",
     "pack": 24, "price": 1.2, "on_hand": 480, "expires": None},
]


def samples(plant: bool) -> list[tuple[str, bytes]]:
    from app.routers.dispensing_extras_router import _pdf

    if plant:
        # What `brand.use_fonts` falls back to when the TTFs cannot be read.
        # Built directly rather than by breaking the font path: the faces are
        # already registered in this process, so the fallback cannot be reached
        # a second time, and a plant that cannot run is not a plant.
        return [("a document set in the fallback face", _helvetica_page())]
    return [("a dataset export", _pdf(ROWS, "sample.pdf", None).body),
            ("an empty dataset export", _pdf([], "empty.pdf", None).body)]


def _helvetica_page() -> bytes:
    """A page set in the fallback face, to prove the check can see one."""
    from reportlab.pdfgen import canvas as rl_canvas

    buffer = io.BytesIO()
    c = rl_canvas.Canvas(buffer)
    c.setFont("Helvetica", 12)
    c.drawString(60, 700, "This document is not in the pharmacy's own face.")
    c.save()
    return buffer.getvalue()


def main() -> int:
    plant = "--plant" in sys.argv
    bad = []
    checked = 0
    for what, pdf in samples(plant):
        if not pdf:
            continue
        if pdf[:5] != b"%PDF-":
            bad.append(f"{what} did not produce a PDF at all")
            continue
        drawn = faces_drawn(pdf)
        checked += 1
        if not drawn:
            bad.append(f"{what} drew no text, so either the writer produced an "
                       f"empty page or this check cannot read its stream")
            continue
        strays = {f: n for f, n in drawn.items() if "Manrope" not in f}
        if strays:
            bad.append(
                f"{what} draws text in {', '.join(sorted(strays))}. Everything "
                f"this pharmacy sends out is set in Manrope — a report in "
                f"another face is the only thing leaving the building that is "
                f"not in the pharmacy's own")

    if plant:
        caught = any("draws text in" in b for b in bad)
        print("ok  planted fault caught: a document set in the fallback face, "
              "which is what a missing or renamed TTF silently produces"
              if caught else
              "FAIL  a Helvetica document went unreported")
        return 0 if caught else 1

    if bad:
        print(f"\nFAIL  {len(bad)} document(s) not in the pharmacy's face\n")
        for line in bad:
            print("  " + line)
        return 1
    print(f"ok  every run of text in {checked} exported document(s) is drawn "
          f"in Manrope, checked by walking the content stream rather than by "
          f"reading the font table")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
