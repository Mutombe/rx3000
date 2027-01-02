"""One statement of what an RX5000 document looks like.

Everything this system prints on paper leaves the pharmacy carrying its name: a
claim copy a funder reads, a code sheet an inspector holds, a sign-in sheet
handed to staff. Three files were building their own headers, their own greys
and their own type, so the three looked like three different products.

They now come through here. A document is not decorated by adding a logo to it;
it is recognisable because everything on it — the ink, the rules, the type, the
way the foot of the page is set — is the same as on the last one.

THE PALETTE IS THE INTERFACE'S, SAMPLED FROM THE MARK

`#032153` is the ink the wordmark sets "RX" in, and `#12306b` is the lighter
navy beside it. Both are taken from the artwork rather than chosen to go with
it, which is why they match on screen and on paper without anybody maintaining
two lists.

THE RED IN THE LOGO IS NOT IN THE PALETTE, AND THAT IS DELIBERATE

The mark is navy and red. The interface uses red to mean stop — an expired
batch, a refused claim, a schedule 5 badge — so a brand red on a table rule or
a heading would be the one place the colour language contradicts itself. The
logo carries the red; the document carries the navy. The same rule the stylesheet
states, applied to paper so the two cannot drift.

TYPE

Manrope, in the weights the interface uses, converted to TrueType because
reportlab refuses PostScript outlines. Registered once here, so a document that
forgets to do it cannot silently fall back to Helvetica and look like somebody
else's letterhead.
"""
from __future__ import annotations

import base64
import io

import pathlib

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"
FONTS = ASSETS / "fonts"
LOGO = ASSETS / "logo-full.png"
MARK = ASSETS / "logo-mark.png"

# ---------------------------------------------------------------- the palette
#: The wordmark's own ink. Headings, and anything that carries the identity.
INK = colors.HexColor("#032153")
#: The lighter navy beside it. Section headings and accents.
NAVY = colors.HexColor("#12306b")
#: Body text. Near-black rather than the brand navy: a page set entirely in
#: brand colour reads as a brochure, and these are documents somebody works from.
BODY = colors.HexColor("#16161d")
SOFT = colors.HexColor("#4a4956")
FAINT = colors.HexColor("#8a8a99")
#: Rules and row tints, tinted toward the navy so they belong to it.
RULE = colors.HexColor("#d5dae6")
#: The same rule, a tier down, for a hairline that repeats. Thirty rules at
#: the weight above, down one page, is a timetable rather than a table.
RULE_SOFT = colors.HexColor("#e9ebf1")
TINT = colors.HexColor("#f2f4f9")
#: State, kept outside the brand palette on purpose — see the module note.
STOP = colors.HexColor("#9e3226")
GO = colors.HexColor("#1f6b4f")
#: The third state. A cash drawer that is OVER is not wrong and is not right,
#: and printing it in the same red as a shortage sends a supervisor looking
#: for a theft that did not happen.
WARN = colors.HexColor("#8a6100")
#: The wash behind a state, for a row that has to be found by eye across a
#: page of rows. Tinted off its own ink rather than picked separately, so a
#: state and its background cannot disagree about which state it is.
STOP_WASH = colors.HexColor("#fbeeec")
WARN_WASH = colors.HexColor("#fdf6e8")
GO_WASH = colors.HexColor("#edf5f1")


def xl(colour) -> str:
    """A palette colour as openpyxl spells it: "RRGGBB", no hash.

    THE SPREADSHEETS WERE THE HALF OF THE ESTATE NOBODY BRANDED. Every PDF in
    this product comes through the palette above; every workbook it exports
    was typing its own near-black into a `PatternFill` — `2F2F3A` in the
    report engine and in the reconciliation sheet, `2B2A4C` in claims
    receivable. Three shades of almost-navy, none of them ours, on documents
    that leave the pharmacy exactly as often as the PDFs do.

    They are not a separate palette and there is no reason for them to be one.
    reportlab wants a Color and openpyxl wants a string; this turns the first
    into the second so the two cannot drift apart.
    """
    return colour.hexval()[2:]


def xl_styles() -> dict:
    """The fonts and fills every RX5000 workbook is set in.

    The same job `styles()` does for a PDF, for the other half of what this
    product hands people. Three builders were each declaring a bold white
    header over a near-black fill, and the three near-blacks were different,
    so the reconciliation sheet, the receivables workbook and every report
    export looked like three companies' spreadsheets.

    WHY THE FACE IS NOT SET, AND THAT IS NOT AN OVERSIGHT. A PDF carries its
    type inside it; a workbook only names a font, and the reader's own machine
    supplies it. Setting Manrope here would brand the file on the one machine
    that has it and fall back to whatever Excel picks on every other one, and
    a pharmacy emailing a statement to a funder cannot know which it went to.
    So a workbook is branded by colour, which travels, and left in the
    reader's default face, which works.
    """
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    rule = Side(style="thin", color=xl(RULE))
    return {
        "title": Font(bold=True, size=14, color=xl(INK)),
        "note": Font(size=9, italic=True, color=xl(FAINT)),
        "head_font": Font(bold=True, color="FFFFFF"),
        "head_fill": PatternFill("solid", fgColor=xl(INK)),
        "bold": Font(bold=True, color=xl(BODY)),
        "body": Font(color=xl(BODY)),
        "tint": PatternFill("solid", fgColor=xl(TINT)),
        "stop": Font(bold=True, color=xl(STOP)),
        "warn": Font(bold=True, color=xl(WARN)),
        "go": Font(bold=True, color=xl(GO)),
        "rule": rule,
        "box": Border(left=rule, right=rule, top=rule, bottom=rule),
        "centred": Alignment(horizontal="center"),
        "left": Alignment(horizontal="left"),
    }

_registered = False


def use_fonts() -> str:
    """Register Manrope and return the body face's name.

    Idempotent: a process building three documents registers once. Falls back
    to Helvetica only if the files are genuinely absent, and says so by
    returning that name rather than pretending.
    """
    global _registered
    if _registered:
        return "Manrope-Regular"
    try:
        for weight in ("Regular", "Medium", "Semibold", "Bold", "Extrabold"):
            path = FONTS / f"Manrope-{weight}.ttf"
            pdfmetrics.registerFont(TTFont(f"Manrope-{weight}", str(path)))
        pdfmetrics.registerFontFamily(
            "Manrope-Regular", normal="Manrope-Regular", bold="Manrope-Bold",
            italic="Manrope-Regular", boldItalic="Manrope-Bold")
        _registered = True
        return "Manrope-Regular"
    except Exception:
        # A document that prints in Helvetica is worse than one that prints in
        # Manrope, and far better than one that does not print.
        return "Helvetica"


def styles() -> dict[str, ParagraphStyle]:
    """The paragraph styles every RX5000 document is set in."""
    use_fonts()
    return {
        "title": ParagraphStyle("t", fontName="Manrope-Extrabold", fontSize=19,
                                leading=22, textColor=INK, spaceAfter=1),
        "sub": ParagraphStyle("s", fontName="Manrope-Regular", fontSize=9,
                              leading=12, textColor=SOFT),
        "kind": ParagraphStyle("k", fontName="Manrope-Bold", fontSize=10.5,
                               leading=13, textColor=NAVY),
        "section": ParagraphStyle("sec", fontName="Manrope-Bold", fontSize=13,
                                  leading=16, textColor=NAVY),
        "head": ParagraphStyle("h", fontName="Manrope-Semibold", fontSize=7.4,
                               leading=9, textColor=FAINT),
        "body": ParagraphStyle("b", fontName="Manrope-Regular", fontSize=9.5,
                               leading=12.5, textColor=BODY),
        "strong": ParagraphStyle("st", fontName="Manrope-Semibold", fontSize=9.6,
                                 leading=12, textColor=BODY),
        "small": ParagraphStyle("sm", fontName="Manrope-Regular", fontSize=8.2,
                                leading=10.5, textColor=SOFT),
        "mono": ParagraphStyle("m", fontName="Manrope-Extrabold", fontSize=11.5,
                               leading=14, textColor=BODY),
        "warn": ParagraphStyle("w", fontName="Manrope-Medium", fontSize=9,
                               leading=12.5, textColor=STOP),
        "foot": ParagraphStyle("f", fontName="Manrope-Regular", fontSize=7.6,
                               leading=10, textColor=FAINT),
    }


def logo(height: float = 11 * mm) -> Image | None:
    """The wordmark, scaled to a height and keeping its proportions."""
    if not LOGO.exists():
        return None
    from reportlab.lib.utils import ImageReader

    w, h = ImageReader(str(LOGO)).getSize()
    return Image(str(LOGO), width=height * (w / h), height=height, mask="auto")


def mark(data_uri: str, height: float = 11 * mm) -> Image | None:
    """THE PHARMACY'S OWN LOGO, off the `company.logo` setting.

    A pharmacy uploads its mark on the company profile and it is held there as
    a data URI, per `Setting`: a shop running one machine in a back office has
    no object store, and a path into a filesystem is a broken link the first
    time somebody restores a backup onto a different box.

    IT WAS BEING READ AND NEVER PRINTED. `pharmacy_identity.of` has carried
    `logo` for as long as the profile screen has offered the upload, and the
    screen says "that mark will now appear on everything this pharmacy
    prints" - but every printed document called `logo()` above, which is the
    RX5000 wordmark baked into the build. So a pharmacy uploaded its logo,
    was told it would be used, and went on sending statements, advices and
    cash-ups under the software vendor's branding.

    SVG IS NOT HANDLED, and is reported rather than guessed at: reportlab
    draws raster images, the profile screen accepts SVG, and a vector mark
    needs svglib, which is not a dependency. A pharmacy whose only mark is an
    SVG gets the product wordmark and the caller can say so, which is better
    than a blank space where a logo should be.
    """
    if not (data_uri or "").startswith("data:"):
        return None
    try:
        header, _, encoded = data_uri.partition(",")
        if "svg" in header.lower() or not encoded:
            return None
        from reportlab.lib.utils import ImageReader

        raw = io.BytesIO(base64.b64decode(encoded))
        raw = _trimmed(raw)
        w, h = ImageReader(raw).getSize()
        if not w or not h:
            return None
        raw.seek(0)
        return Image(raw, width=height * (w / h), height=height, mask="auto")
    except Exception:
        # A LOGO IS NEVER WORTH A FAILED DOCUMENT. A statement that prints
        # without a mark is a statement; one that raises is a 500 on a
        # download link, which reads as the internet rather than the software.
        return None


def _trimmed(buf: "io.BytesIO") -> "io.BytesIO":
    """An uploaded mark with its blank border cut off.

    WHY, AND IT IS NOT FUSSINESS. A pharmacy does not upload a tightly
    cropped wordmark; it uploads the file it has, which is usually a logo
    sitting in the middle of a much larger canvas. CareXpress's is 1058x595
    with the mark occupying about a third of the height.

    Scaled to a 9mm band, that logo draws at about 4mm and reads as a smudge,
    while the product's own tightly-cropped wordmark fills the same 9mm. The
    pharmacy would see its logo "used" and still think the document was not
    theirs - which is worse than not using it, because there is nothing
    obvious to report.

    So the blank is measured off the CORNER PIXEL and removed. A mark on
    white trims against white, one on transparency against transparency, and
    a photograph - which has no uniform border - trims to itself and is
    returned unchanged.

    Pillow does the measuring and is not declared: it arrives with reportlab,
    which needs it for raster images, so a build without it could not draw a
    logo at all. Its absence returns the image untrimmed rather than raising,
    because a slightly small logo is a cosmetic fault and a failed document
    is not.
    """
    try:
        from PIL import Image as PILImage, ImageChops
    except ImportError:  # pragma: no cover - reportlab needs it
        buf.seek(0)
        return buf

    try:
        buf.seek(0)
        img = PILImage.open(buf)
        img.load()
        # An alpha channel is the border, where there is one. Otherwise the
        # top-left pixel is: a logo file does not start on its own ink.
        if img.mode in ("RGBA", "LA") or "transparency" in img.info:
            box = img.convert("RGBA").getchannel("A").getbbox()
        else:
            flat = img.convert("RGB")
            corner = PILImage.new("RGB", flat.size, flat.getpixel((0, 0)))
            box = ImageChops.difference(flat, corner).getbbox()
        if not box:
            # EVERY PIXEL IS THE SAME COLOUR. A blank image, so there is
            # nothing to trim to and nothing worth drawing either - hand it
            # back and let the caller print the product mark instead.
            buf.seek(0)
            return buf
        left, top, right, bottom = box
        if (right - left) < 8 or (bottom - top) < 8:
            buf.seek(0)
            return buf
        # A HAIR OF MARGIN BACK, so the ink does not touch the hairline rule
        # under the band.
        pad = max(1, round(min(img.width, img.height) * 0.01))
        box = (max(0, left - pad), max(0, top - pad),
               min(img.width, right + pad), min(img.height, bottom + pad))
        out = io.BytesIO()
        img.crop(box).save(out, format="PNG")
        out.seek(0)
        return out
    except Exception:
        buf.seek(0)
        return buf


def letterhead(canvas, doc, *, kind: str = "", stamp: str = "",
               footer_left: str = "", footer_right: str = "",
               top: float = 30 * mm, number: bool = True,
               logo_uri: str = "") -> None:
    """The band across the top of every page, and the line across the foot.

    Drawn on the canvas rather than flowed, so it repeats on page four without
    the document having to remember to add it — a second page with no
    letterhead is the page that gets separated from the rest and lost.
    """
    use_fonts()
    canvas.saveState()
    page_w, page_h = doc.pagesize

    # THE PHARMACY'S MARK WHERE IT HAS ONE, the product's where it does not.
    # A document goes to that pharmacy's customer, not to ours.
    art = mark(logo_uri, height=9 * mm) if logo_uri else None
    if art is None:
        art = logo(height=9 * mm)
    if art is not None:
        art.drawOn(canvas, doc.leftMargin, page_h - top + 3.5 * mm)

    if kind:
        canvas.setFont("Manrope-Bold", 9.5)
        canvas.setFillColor(NAVY)
        canvas.drawRightString(page_w - doc.rightMargin,
                               page_h - top + 8 * mm, kind.upper())
    if stamp:
        canvas.setFont("Manrope-Regular", 7.6)
        canvas.setFillColor(FAINT)
        canvas.drawRightString(page_w - doc.rightMargin,
                               page_h - top + 3.8 * mm, stamp)

    # A navy hairline under the band. One rule, the full measure, so every
    # document has the same horizon.
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.8)
    canvas.line(doc.leftMargin, page_h - top,
                page_w - doc.rightMargin, page_h - top)

    canvas.setFont("Manrope-Regular", 7.2)
    canvas.setFillColor(FAINT)
    if footer_left:
        canvas.drawString(doc.leftMargin, 11 * mm, footer_left)
    if footer_right:
        canvas.drawRightString(page_w - doc.rightMargin, 11 * mm, footer_right)
    # A BARE NUMBER ONLY WHERE NOTHING BETTER IS AVAILABLE.
    #
    # reportlab draws each page as it goes and cannot know the total, so this
    # is the best a document gets without holding its pages back to the end.
    # One that does hold them - see `report_doc.Numbered` - says "Page 2 of 7"
    # in this same spot, and both drawn together overprint each other.
    #
    # ON ITS OWN LINE, BECAUSE THE FOOTER REACHES THE MIDDLE OF THE PAGE.
    # All three were drawn on one baseline: the page number centred, the two
    # sentences pushed out to the margins. A footer long enough to cross the
    # centre - which the transfer receipt's is, and the goods received
    # voucher's - had the number printed THROUGH it, and "another branch1 of
    # the same pharmacy" reads as a typo in the document rather than as a
    # page number. Dropped below the sentences, where it collides with
    # nothing at any length.
    if number:
        canvas.drawCentredString(page_w / 2,
                                 7 * mm if (footer_left or footer_right)
                                 else 11 * mm,
                                 f"{canvas.getPageNumber()}")
    canvas.restoreState()


def table_style(rows: int, *, tint_alternate: bool = True) -> list:
    """The table every RX5000 document sets its rows in.

    A tint on alternate rows rather than a rule under each. Thirty ruled rows
    is a timetable; a tint lets the eye track one row across the page and keeps
    the sheet quiet enough that the content is the loudest thing on it.
    """
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 1), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, INK),
    ]
    if tint_alternate:
        style += [("BACKGROUND", (0, r), (-1, r), TINT)
                  for r in range(1, rows) if r % 2 == 0]
    return style
