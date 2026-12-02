"""Printing onto the medical aid claim form a pharmacy buys by the box.

WHAT THIS IS

Zimbabwean pharmacies submit claims on pre-printed continuous stationery:
"CERTIFIED COPY OF DOCTOR'S PRESCRIPTION / MEDICAL AID DRUG CLAIM FORM", with
sprocket holes down both edges, the notes and the MedicAlert list pre-printed
on the back, and a PARAGON mark in the corner. The pharmacy buys the forms; the
software's whole job is to put the right values in the right boxes.

So this is NOT a document we design. `claim_copy.py` is that, and it is a
different thing for a different reader: our own A4 sheet for the shelf and the
inspector. This one is the sheet the funder accepts, and its layout belongs to
whoever printed it.

WHY THE POSITIONS ARE DATA AND NOT CODE

A form is a physical object with a geometry we do not control. The stationery
changes between print runs, printers differ by millimetres, and a tractor
loaded by hand on a Monday is not where it was on Friday. Any arrangement that
bakes coordinates into the drawing code makes each of those a code change.

`FORM` below is therefore a description, read by a renderer that knows nothing
about claims. Two consequences worth having:

  a field moves by editing one number, not by finding it in drawing code;
  a second renderer — ESC/P straight to a dot matrix, which is what tractor
  feed usually means and is far faster than a graphical print — can be written
  against the same description without the layout being done twice.

WHY CALIBRATION IS NOT OPTIONAL

Nothing here can be right out of the box. The numbers below are read off a
scan of a completed form, which is skewed, cropped by the scanner and of
unknown scale; they are a starting point and they say so. What makes it line up
in a particular pharmacy, on a particular printer, is `offset`, which shifts
every field together and is theirs to set once.

`calibration_sheet` exists for exactly that: it prints the boxes this thinks it
is filling, so somebody holds it against a real form, sees that everything is
four millimetres low, and types four. That is a two minute job once, against an
afternoon of trial and error with a stack of forms that cost money.

NOTHING IS PRINTED ON THE BACK. It is pre-printed advice and a tear-off.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field as dc_field
from datetime import date

from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


@dataclass(frozen=True)
class Box:
    """One value's place on the paper.

    `x` and `y` are millimetres from the TOP LEFT of the form, which is how
    somebody holding a ruler against a sheet measures, and not how PDF
    coordinates work — the renderer flips it. Getting that the wrong way round
    is the classic way a form prints upside down from the bottom.
    """
    x: float
    y: float
    #: How much room the value has. Longer text is shrunk to fit rather than
    #: allowed to run into the next box, because a name overrunning into the
    #: scheme column is a claim somebody has to re-key.
    width: float
    size: float = 9.0
    align: str = "left"          # left | right | centre


@dataclass(frozen=True)
class Grid:
    """The drug table: the same columns repeated down a fixed number of rows."""
    top: float                   # the first row's baseline, mm from the top
    row_height: float
    rows: int
    columns: dict[str, Box]      # x/width per column; y is ignored
    #: The heading row's height above the table's first rule, drawn only on
    #: blank paper. Zero leaves the headings standing on nothing, which is
    #: what they did: boxed columns under unboxed headings.
    head: float = 0.0


@dataclass(frozen=True)
class Caption:
    """A word the pre-printed form carries, for when we print the form too."""
    text: str
    x: float
    y: float
    size: float = 6.5
    bold: bool = False
    #: Centre the text in `x .. x + width` instead of starting it at `x`.
    #:
    #: A heading over a column is centred or it is wrong, and centring it by
    #: hand means measuring a string nobody has measured: every one of these
    #: was a guess, and REASON ended up touching the cell beside it. Giving
    #: the cell and letting the renderer do the arithmetic is one number
    #: instead of two and cannot drift when a column moves.
    width: float = 0.0


@dataclass(frozen=True)
class Rule:
    """A line or a box on the pre-printed form, in millimetres from the top."""
    x: float
    y: float
    width: float
    height: float = 0.0          # zero is a rule, anything else is a box


@dataclass(frozen=True)
class Form:
    name: str
    #: The paper, in millimetres. Continuous stationery is usually 9.5 by 11
    #: inches INCLUDING the sprocket strips, which is what the printer feeds
    #: and therefore what the page has to be.
    width: float
    height: float
    fields: dict[str, Box]
    table: Grid
    #: Free text under the counselling heading, one line per medicine.
    counselling: Grid
    #: THE FORM ITSELF, for printing on blank paper.
    #:
    #: Empty for a form we only overlay. Described here rather than in a second
    #: template because the captions have to sit beside the boxes the values
    #: land in, and two descriptions of one sheet drift the first time anybody
    #: moves a field.
    captions: tuple[Caption, ...] = ()
    rules: tuple[Rule, ...] = ()


#: The standard form, as read off a completed one.
#:
#: EVERY NUMBER HERE IS A STARTING POINT. They were measured from a scan with
#: no scale on it, so they are the shape of the form rather than its exact
#: geometry: the columns are in the right order and the right relative places,
#: and the whole lot will need shifting by a few millimetres against real
#: stationery. That is what `offset` is for, and why nothing here should be
#: nudged in code to fix one pharmacy's printer.
FORM = Form(
    name="RPA drug claim, continuous",
    # ---- WHERE THESE NUMBERS COME FROM ------------------------------------
    #
    # A photograph of a BLANK pad, 19 November 2026, rectified and then
    # measured. Not a scan of a filled one, which is what every figure here
    # used to be and is why they were wrong: a filled scan shows where the
    # LAST system printed, so measuring it reproduces that system's errors
    # along with its own, and a crop of unknown scale cannot tell the two
    # apart.
    #
    # The method, because it is repeatable and somebody will need to repeat it
    # when the pad is reprinted:
    #
    #   1. Photograph the whole blank form, as square-on as possible.
    #   2. Fit the four paper EDGES as lines and intersect them for the
    #      corners - not the extreme bright pixel, which is one pixel of a
    #      curled sheet.
    #   3. Warp that quadrilateral onto 203.2 x 279.4mm at 10 pixels to the
    #      millimetre. Every pixel is then a tenth of a millimetre and no
    #      scale is left to guess.
    #   4. Read the rules in the RED channel, where this form's blue ink is
    #      darkest and its grey tints nearly vanish.
    #
    # ACCURACY, stated rather than implied: about a millimetre, worse near the
    # corners, limited by lens distortion and a sheet that does not lie flat.
    # That is inside what `offset` absorbs and far inside what the figures it
    # replaces were out by - the drug table's columns were 5.5mm left at the
    # drug name and 2.7mm left at the repeat column, which is a stretch and
    # not a shift, so no offset could ever have rescued it.
    #
    # THE PAGE. 8 by 11 inches: the paper measured 897 x 1257 pixels in the
    # photograph, a ratio of 0.7136 against 0.7273 for eight by eleven and
    # 0.8638 for the nine-and-a-half-inch width this file once carried.
    width=203.2,
    height=279.4,
    fields={
        # ---- who it is for -------------------------------------------------
        # The ruled box right of PATIENT'S NAME runs 40.9 to 113.2mm and its
        # underside is at 15.4; a value sits 1.6mm above the rule it is
        # written on, which is the gap a typed form leaves and the one the
        # renderer's own nudge assumes.
        "patient_name":     Box(x=42.0, y=13.8, width=69.0),
        # POSTAL ADDRESS has no box. The label ends at 40mm and the divider
        # under the block is at 32.2, so the line is the gap between them.
        "postal_address":   Box(x=42.0, y=29.4, width=69.0),
        # MEDICAL / SCHEME is a two line label at 114.7 to 125.0mm. The value
        # goes beside it, in the clear strip above the claim number panel -
        # which starts at 135.0mm across but only below 29.2mm down.
        "medical_scheme":   Box(x=132.0, y=14.6, width=59.0),
        # Beside the form's own DATE, which ends at 136.7mm.
        "claim_date":       Box(x=138.5, y=22.3, width=54.0),
        # Between the end of MEMBER'S SURNAME (54.6mm) and the start of
        # MEMBER'S INITS. (90.5mm), and between that label's end (119.0) and
        # the claim panel.
        "member_surname":   Box(x=56.0, y=39.0, width=33.0),
        "member_initials":  Box(x=120.0, y=39.0, width=13.5),
        # The blue tab is the LABEL. The value box is the plain one beside it:
        # 60.2 to 86.2mm, underside 47.2.
        "member_number":    Box(x=61.5, y=45.5, width=23.5),
        # Likewise: the tab and the dollar sign end at 72.2, the box runs to
        # 93.0, underside 56.0.
        "gross_claimed":    Box(x=73.5, y=53.6, width=18.5, align="right"),
        # SUFFIX and DATE OF BIRTH are one row of cells under one blue tab,
        # 57.5 to 65.0mm deep. The dividers inside DATE OF BIRTH fall at 117.1
        # and 125.2, which is why the day's cell is the narrow one.
        "dependant_suffix": Box(x=102.0, y=63.2, width=6.3, align="centre"),
        "birth_day":        Box(x=110.5, y=63.2, width=6.3, align="centre"),
        "birth_month":      Box(x=117.4, y=63.2, width=7.5, align="centre"),
        "birth_year":       Box(x=125.5, y=63.2, width=7.7, align="centre"),
        # ---- who did it ----------------------------------------------------
        # Three boxes on one row, undersides 89.8, 89.5 and 89.3mm. They are
        # given one baseline: they are one row on the paper, and a tenth of a
        # millimetre of difference between them is the photograph, not the
        # form.
        "doctor_no":        Box(x=31.0, y=87.9, width=20.0),
        "pharmacy_no":      Box(x=70.0, y=87.9, width=17.0),
        "prescription_no":  Box(x=111.0, y=87.9, width=22.5),
        # NAME OF / PHARMACY and NAME OF / DOCTOR are two-line labels whose
        # second line sits at 99.0. The value goes beside the second line, so
        # it reads as the answer to the label and not as a third line of it.
        "pharmacy_name":    Box(x=42.0, y=99.0, width=71.0),
        "doctor_name":      Box(x=136.0, y=99.0, width=55.0),
        # ---- the totals ----------------------------------------------------
        # The box after the form's own GROSS and dollar sign: 115.2 to 130.0,
        # underside 144.8. It is the CHARGE column's own width, so the total
        # lines up under the charges above it.
        "gross_total":      Box(x=116.0, y=143.2, width=13.3, align="right"),
        # ---- the counselling half ------------------------------------------
        # On the rule at 185.4mm, after NAME (ends 41.0) and DATE (ends 138.5).
        "counsel_name":     Box(x=42.5, y=183.7, width=86.0),
        "counsel_date":     Box(x=140.0, y=183.7, width=47.0),
        # ---- the pharmacy's own footer -------------------------------------
        # The bottom third of the form is blank: nothing of the funder's is
        # printed below the counselling lines, so that space is the pharmacy's.
        "footer_1":         Box(x=20.0, y=240.0, width=98.8, size=8),
        "footer_2":         Box(x=20.0, y=244.5, width=98.8, size=8),
        "footer_3":         Box(x=20.0, y=249.0, width=98.8, size=8),
        "footer_4":         Box(x=20.0, y=253.5, width=98.8, size=8),
    },
    # Five lines on the form, and a sixth medicine needs a second form, which
    # the notes say to attach and submit together.
    #
    # THE COLUMNS ARE THE MEASURED RULES, each inset about a millimetre so a
    # value never touches one. The rules fall at 19.0, 61.8, 66.6, 71.5, 88.1,
    # 97.7, 103.6, 109.4, 115.2, 130.0 and 133.9mm, and the table's right-hand
    # edge - the funder's half - starts again at 136.3.
    #
    # LINE and P/R are the form's own: the line number is pre-printed on the
    # stationery and the repeat marker is written by hand, so we fill neither.
    # They are columns here because they are columns on the paper, and leaving
    # them out would run the drug name across both of them.
    table=Grid(
        # THE ROWS, fitted rather than eyeballed. The six rules bounding the
        # five lines were read at 107.35, 113.05, 119.45, 125.85, 132.20 and
        # 138.05mm; a least-squares line through them is 107.13 + 6.210n, so
        # the pitch is 6.21mm and the first value's baseline is 1.7mm above
        # the first rule under it.
        top=111.64, row_height=6.21, rows=5, head=5.03,
        columns={
            "drug":       Box(x=20.0, y=0.0, width=40.8, size=8),
            "line_no":    Box(x=62.3, y=0.0, width=3.8, size=6, align="centre"),
            "p_r":        Box(x=67.1, y=0.0, width=3.9, size=6, align="centre"),
            "price_code": Box(x=72.3, y=0.0, width=15.0, size=8),
            "quantity":   Box(x=88.8, y=0.0, width=8.2, size=8, align="right"),
            "day":        Box(x=98.2, y=0.0, width=4.9, size=8, align="centre"),
            "month":      Box(x=104.0, y=0.0, width=4.9, size=8, align="centre"),
            "year":       Box(x=109.9, y=0.0, width=4.9, size=8, align="centre"),
            "charge":     Box(x=116.0, y=0.0, width=13.3, size=8, align="right"),
            "repeats":    Box(x=130.4, y=0.0, width=3.0, size=6, align="centre"),
        },
    ),
    # The counselling half is the blank strip BELOW the NAME / DATE rule at
    # 185.4mm - everything above it is the form's own printed advice, and a
    # line written there lands on top of it. The strip runs to the foot of the
    # form, so eight lines at 5.6mm is comfortably inside it.
    counselling=Grid(
        top=191.5, row_height=5.6, rows=8,
        columns={"line": Box(x=20.0, y=0.0, width=160.0, size=11)},
    ),
    # ---- the form itself, drawn only when printing on blank paper ----------
    #
    # Deliberately NOT a facsimile. Printing somebody else's stationery is both
    # a copyright question and a losing game: the Paragon original has a
    # tinted ground, a logo and a MedicAlert list on the back that a laser on
    # bond paper cannot reproduce anyway.
    #
    # What it is instead: the same boxes, in the same places, carrying the same
    # captions, so a funder's clerk reading it finds every field where they
    # expect it. The claim is the information, not the artwork.
    #
    # The captions the original sets on two lines are set on two lines here,
    # which is not cosmetic: MEDICAL SCHEME on one line is twenty millimetres
    # long and runs into the box its own value lands in.
    captions=(
        # ALL OF THESE MOVED WITH THE FIELDS, 19 November 2026, and they had
        # to: the two halves of this template describe ONE sheet, and the
        # fields were re-measured off a photograph of the real pad while these
        # still carried the old figures. The result drew a box at 36mm and
        # printed its value at 42 - a form disagreeing with itself, which is
        # the exact failure the "one template" rule in the module docstring
        # exists to prevent and which it suffered anyway the moment half of it
        # was corrected on its own.
        #
        # So these are the measured positions too, same photograph, same
        # method. Baselines, like the fields.
        Caption("CERTIFIED COPY OF DOCTOR'S PRESCRIPTION / MEDICAL AID "
                "DRUG CLAIM FORM", 13.5, 5.2, 10.5, bold=True, width=176.5),
        Caption("PATIENT'S", 24.0, 14.4),
        Caption("NAME", 24.0, 18.4),
        Caption("POSTAL", 24.0, 25.6),
        Caption("ADDRESS", 24.0, 30.0),
        Caption("MEDICAL", 114.7, 13.5),
        Caption("SCHEME", 114.7, 18.0),
        Caption("DATE", 128.8, 22.5),
        Caption("MEMBER'S SURNAME", 21.8, 39.0),
        Caption("MEMBER'S INITS.", 90.5, 39.0),
        Caption("MEMBER'S NUMBER", 24.0, 45.5),
        Caption("GROSS AMOUNT CLAIMED", 24.0, 54.3),
        Caption("$", 69.5, 54.3),
        # The funder's own side of the sheet. We never write in these, and a
        # claim printed without them is missing the boxes a clerk date stamps.
        Caption("CLAIM NUMBER", 135.0, 34.0, 7, width=57.5),
        Caption("DATE STAMP", 135.0, 46.5, 7, width=28.75),
        Caption("DATE STAMP", 163.75, 46.5, 7, width=28.75),
        Caption("DELAY", 142.0, 66.5, 5, width=10.0),
        Caption("P.M.", 152.0, 66.5, 5, width=10.0),
        Caption("B/P", 164.5, 65.5, 4.5, width=11.5),
        Caption("O/R", 164.5, 67.8, 4.5, width=11.5),
        Caption("STAFF", 176.0, 66.5, 5, width=11.5),
        Caption("PATIENT DETAILS", 101.0, 53.8, 7, width=33.5),
        Caption("SUFFIX", 101.5, 57.0, 5, width=7.3),
        Caption("DATE OF BIRTH", 110.2, 57.0, 5, width=23.3),
        # The member's declaration, which is what makes the signature mean
        # something. Six lines on the original and six here, standing off the
        # box above them.
        Caption("I confirm that the details given above are correct and that "
                "this claim", 21.8, 59.6, 5),
        Caption("is lodged against my medical aid society in the utmost good "
                "faith.", 21.8, 61.5, 5),
        Caption("I confirm that the amount claimed herein is not claimable "
                "from", 21.8, 63.4, 5),
        Caption("another source and I understand that no awards are payable "
                "in", 21.8, 65.3, 5),
        Caption("respect of this claim until such time as my medical aid "
                "society has", 21.8, 67.2, 5),
        Caption("received contributions in respect of the stated period of "
                "treatment.", 21.8, 69.1, 5),
        Caption("MEMBER'S SIGNATURE", 24.0, 77.2),
        Caption("DATE", 105.0, 77.2),
        Caption("DOCTOR'S No.", 29.8, 81.8, 6, width=22.4),
        Caption("PHARMACY No.", 68.7, 81.8, 6, width=19.1),
        Caption("PRESCRIPTION No.", 109.8, 81.8, 6, width=24.9),
        Caption("B/P", 153.0, 76.8, 4.5, width=11.7),
        Caption("O/R", 153.0, 79.1, 4.5, width=11.7),
        Caption("P.M.", 164.7, 78.0, 5, width=11.7),
        Caption("STAFF", 176.4, 78.0, 5, width=11.7),
        Caption("NAME OF", 26.8, 96.3, 6),
        Caption("PHARMACY", 26.8, 99.0, 6),
        Caption("NAME OF", 121.2, 96.3, 6),
        Caption("DOCTOR", 121.2, 99.0, 6),
        # The drug table's headings, each centred in its own column: the cells
        # are the gaps between the grid's own rules, so a column that moves
        # takes its heading with it. The band is 104.65 to 107.35 measured, so
        # the baseline sits at 106.8.
        Caption("NAME OF DRUG", 19.0, 106.8, 5.5, bold=True, width=42.8),
        Caption("LINE", 61.8, 106.8, 5.5, bold=True, width=4.75),
        Caption("P/R", 66.55, 106.8, 5.5, bold=True, width=4.9),
        Caption("PRICE CODE", 71.45, 106.8, 5.5, bold=True, width=16.6),
        Caption("QUANT.", 88.05, 106.8, 5.5, bold=True, width=9.65),
        Caption("DAY", 97.7, 106.8, 5.5, bold=True, width=5.85),
        Caption("MTH", 103.55, 106.8, 5.5, bold=True, width=5.85),
        Caption("YR", 109.4, 106.8, 5.5, bold=True, width=5.8),
        Caption("CHARGE", 115.2, 106.8, 5.5, bold=True, width=14.75),
        Caption("R.P.", 129.95, 106.8, 4.5, bold=True, width=3.9),
        # and the funder's columns beside them, which carry the SHORTFALL the
        # till later asks the patient for.
        Caption("AWARD", 136.3, 106.8, 5.5, bold=True, width=15.5),
        Caption("SHORTFALL", 151.8, 106.8, 5.5, bold=True, width=15.9),
        Caption("REASON", 167.7, 106.8, 5.5, bold=True, width=9.85),
        Caption("B/P", 177.55, 105.7, 4.5, bold=True, width=5.0),
        Caption("O/R", 177.55, 107.8, 4.5, bold=True, width=5.0),
        Caption("STAFF", 182.55, 106.8, 4.5, bold=True, width=7.35),
        Caption("GROSS", 98.0, 142.5, 9, bold=True),
        Caption("$", 113.0, 142.5, 8, bold=True),
        # The notes, in the band under the table. Note one says BLUE on the
        # original, meaning its tinted ground; on bond paper there is no blue,
        # so it says what is true of this sheet instead.
        Caption("NOTES", 18.8, 139.5, 5, bold=True),
        Caption("1) ANY SECTION NOT COMPLETED BY THE COMPUTER MUST BE "
                "COMPLETED BY", 18.8, 141.5, 5),
        Caption("   MEMBER/PATIENT. ALL OTHER SECTIONS ARE FOR OFFICIAL USE "
                "ONLY.", 18.8, 143.5, 5),
        Caption("2) IF ANOTHER CLAIM FORM IS ATTACHED TO THIS FORM, ENSURE "
                "THAT IT IS SUBMITTED TOGETHER WITH THIS FORM.",
                18.8, 145.5, 5),
        Caption("3) PLEASE ADHERE TO ANY OTHER SPECIAL CONDITIONS OF YOUR "
                "MEDICAL AID SOCIETY.", 18.8, 147.5, 5),
        Caption("4) CERTAIN SECTIONS OF THE FORM MAY NOT BE REQUIRED BY YOUR "
                "MEDICAL AID SOCIETY AND WILL REMAIN BLANK.",
                18.8, 149.5, 5),
        Caption("5) RETAIN THIS FORM FOR SUBMISSION TO THE DEPARTMENT OF "
                "TAXES IF YOU ARE NOT COVERED BY A DRUG BENEFIT SCHEME.",
                18.8, 151.5, 5),
        Caption("6) DO NOT LOSE THIS FORM AS A FEE MAY BE CHARGED FOR A COPY.",
                18.8, 153.5, 5),
        Caption("7) PLEASE CHECK ALL DETAILS CAREFULLY. IF ANY INFORMATION "
                "PRINTED BY THE COMPUTER IS INCORRECT OR HAS BEEN OMITTED, "
                "PLEASE NOTIFY US.", 18.8, 155.5, 5),
        # Over the box it labels, and not a hand's width to the right of it.
        Caption("REPEATS LEFT ON PRESCRIPTION", 136.3, 146.5, 7, bold=True,
                width=53.6),
        Caption("PATIENT COUNSELLING", 13.5, 163.5, 15, bold=True,
                width=176.5),
        Caption("THE INFORMATION GIVEN BELOW IS ONLY A GUIDE. IF IT DOES NOT",
                13.5, 169.0, 9, width=176.5),
        Caption("AGREE WITH INSTRUCTIONS GIVEN BY YOUR DOCTOR, PLEASE",
                13.5, 173.5, 9, width=176.5),
        Caption("FOLLOW THE DOCTOR'S INSTRUCTIONS.", 13.5, 178.0, 9,
                width=176.5),
        Caption("NAME", 31.5, 183.7, 8),
        Caption("DATE", 130.0, 183.7, 8),
    ),
    rules=(
        # The boxes the values go in, measured off the pad. Where the pad has
        # no box - the scheme, the date, the surname, the initials - there is
        # a rule under the value instead of a rectangle round it: a box drawn
        # where the stationery has none is a claim about the form that is not
        # true, and an underline says the same thing without making it.
        Rule(40.0, 10.0, 73.2, 6.5),      # patient's name
        Rule(40.0, 30.4, 73.2, 0),        # postal address, underlined
        Rule(130.5, 15.6, 61.5, 0),       # medical scheme, underlined
        Rule(137.0, 23.3, 56.0, 0),       # the claim date
        Rule(13.5, 31.5, 176.5, 0),       # the band under the patient
        Rule(55.0, 40.0, 35.0, 0),        # member's surname
        Rule(119.0, 40.0, 15.0, 0),       # member's initials
        Rule(60.2, 40.8, 26.0, 6.4),      # member's number
        Rule(72.4, 49.5, 20.6, 6.5),      # gross amount claimed
        # The patient's own panel, and the four cells inside it.
        Rule(101.0, 51.5, 33.5, 13.5),
        Rule(101.5, 57.5, 7.3, 7.5),      # suffix
        Rule(110.2, 57.5, 6.9, 7.5),      # day of birth
        Rule(117.1, 57.5, 8.1, 7.5),      # month
        Rule(125.2, 57.5, 8.3, 7.5),      # year
        # The funder's own side, square to the band's right edge at 192.5.
        Rule(135.0, 29.2, 57.5, 13.2),    # claim number
        Rule(135.0, 42.4, 28.75, 19.3),   # date stamp
        Rule(163.75, 42.4, 28.75, 19.3),  # date stamp
        Rule(142.0, 62.5, 10.0, 9.5), Rule(152.0, 62.5, 10.0, 9.5),
        Rule(164.5, 62.5, 11.5, 9.5), Rule(176.0, 62.5, 11.5, 9.5),
        # A signature needs room to be a signature, so the line is as long as
        # the space allows rather than as long as the word above it.
        Rule(55.0, 76.4, 41.0, 0), Rule(112.5, 76.4, 21.5, 0),
        Rule(15.5, 78.5, 174.0, 0),       # the band under the signature
        Rule(29.8, 82.5, 22.4, 7.3),      # doctor's number
        Rule(68.7, 82.5, 19.1, 7.3),      # pharmacy's number
        Rule(109.8, 82.5, 24.9, 7.3),     # prescription number
        Rule(153.0, 74.5, 11.7, 15.3), Rule(164.7, 74.5, 11.7, 15.3),
        Rule(176.4, 74.5, 11.7, 15.3),
        Rule(40.0, 94.5, 73.5, 5.5), Rule(134.5, 94.5, 57.0, 5.5),
        # The funder's columns beside the drug table: a heading cell and a
        # body cell each, which is the grid without thirty rectangles. Both
        # meet the drug table's own measured rules exactly - 107.35 under the
        # heading band and 138.05 under the fifth row.
        Rule(136.3, 104.65, 15.5, 2.7), Rule(136.3, 107.35, 15.5, 30.7),
        Rule(151.8, 104.65, 15.9, 2.7), Rule(151.8, 107.35, 15.9, 30.7),
        Rule(167.7, 104.65, 9.85, 2.7), Rule(167.7, 107.35, 9.85, 30.7),
        Rule(177.55, 104.65, 5.0, 2.7), Rule(177.55, 107.35, 5.0, 30.7),
        Rule(182.55, 104.65, 7.35, 2.7), Rule(182.55, 107.35, 7.35, 30.7),
        Rule(115.2, 138.0, 14.8, 6.8),    # the gross, under CHARGE
        # Somewhere to write the repeats that are left, which the caption has
        # been asking for on its own.
        Rule(136.3, 148.0, 53.6, 8.2),
        Rule(13.5, 185.4, 176.5, 0),      # under the counselling name and date
        # The pharmacy's own foot of the sheet, off the counselling half.
        Rule(13.5, 235.0, 176.5, 0),
    ),
)

def _fit(c: canvas.Canvas, text: str, box: Box) -> float:
    """The largest size at or below the box's own that still fits its width."""
    size = box.size
    while size > 4.5 and c.stringWidth(text, "Courier", size) > box.width * mm:
        size -= 0.25
    return size


def _put(c: canvas.Canvas, text: str, box: Box, dx: float, dy: float,
         height: float) -> None:
    """One value in one box, measured from the top of the page."""
    if text is None:
        return
    text = str(text).strip()
    if not text:
        return
    size = _fit(c, text, box)
    c.setFont("Courier", size)
    # Millimetres from the top become points from the bottom. The baseline sits
    # a little under the stated y so the text sits ON the ruled line rather
    # than above it, which is where a person writes.
    y = (height - (box.y + dy)) * mm - size * 0.25
    x = (box.x + dx) * mm
    if box.align == "right":
        x += box.width * mm - c.stringWidth(text, "Courier", size)
    elif box.align == "centre":
        x += (box.width * mm - c.stringWidth(text, "Courier", size)) / 2
    c.drawString(x, y, text)


from . import claim_pages


def render(values: dict, lines: list[dict], counselling: list[str], *,
           form: Form = FORM, offset: tuple[float, float] = (0.0, 0.0),
           show_boxes: bool = False) -> bytes:
    """The overlay: the values alone, in their places, on an empty page.

    `offset` is the pharmacy's calibration, in millimetres, applied to
    everything at once: a printer that starts 3mm low and 1mm right is
    (-1, -3). It is deliberately not per field — a tractor feed is off by one
    amount, not by twenty.

    `show_boxes` draws where each value is expected to land, for the
    calibration sheet. Never on a real claim.
    """
    dx, dy = offset
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(form.width * mm, form.height * mm))
    # No compression and no scaling: this has to come out of the printer at
    # exactly the size it was laid out, or every measurement below is a lie.
    c.setTitle(f"{form.name} overlay")

    if show_boxes:
        c.setLineWidth(0.3)
        c.setDash(1, 2)

    # AS MANY SHEETS AS THERE ARE MEDICINES.
    #
    # This loop used to be `for n in range(form.table.rows)` against a form
    # holding FIVE rows, so a sixth medicine was dropped without a word - on
    # the sheet that goes to the funder and the one the patient is handed.
    # See `services/claim_pages.py` for what a continuation sheet carries and
    # why the total is not on it.
    per = form.table.rows
    pages = 1 if show_boxes else claim_pages.how_many(lines, per)
    for page in range(pages):
        here = (lines if show_boxes
                else claim_pages.slice_for(lines, page, per))
        mine = (values if show_boxes
                else claim_pages.values_for(values, page, pages))

        for key, box in form.fields.items():
            if show_boxes:
                _outline(c, box, dx, dy, form.height, key)
            else:
                _put(c, mine.get(key, ""), box, dx, dy, form.height)

        for n in range(per):
            row = here[n] if n < len(here) else {}
            dy_row = dy + n * form.table.row_height
            for key, col in form.table.columns.items():
                at = Box(x=col.x, y=form.table.top, width=col.width,
                         size=col.size, align=col.align)
                if show_boxes:
                    _outline(c, at, dx, dy_row, form.height,
                             key if n == 0 else "")
                else:
                    _put(c, row.get(key, ""), at, dx, dy_row, form.height)

        notes = (counselling if show_boxes
                 else claim_pages.counselling_for(
                     counselling, page, pages, form.counselling.rows))
        line_box = form.counselling.columns["line"]
        for n in range(form.counselling.rows):
            said = notes[n] if n < len(notes) else ""
            # THE LAST ROW CARRIES THE PAGE MARKER, on a paginated claim only.
            # That strip is the one place on this layout known to be blank, so
            # it is the only place a marker can go without guessing about
            # somebody else's pre-printed stationery.
            if not show_boxes and n == form.counselling.rows - 1:
                left = max(0, len(lines or []) - (page + 1) * per)
                said = claim_pages.marker(page, pages, left) or said
            at = Box(x=line_box.x, y=form.counselling.top,
                     width=line_box.width, size=line_box.size)
            if show_boxes and n == 0:
                _outline(c, at, dx, dy, form.height, "counselling")
            elif not show_boxes:
                _put(c, said, at, dx, dy + n * form.counselling.row_height,
                     form.height)

        c.showPage()
    c.save()
    return buffer.getvalue()


#: Blank paper a pharmacy actually has in the office.
PAPERS: dict[str, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "form": (203.2, 279.4),      # the continuous stationery's own size
}


def render_full(values: dict, lines: list[dict], counselling: list[str], *,
                form: Form = FORM, paper: str = "A4") -> bytes:
    """The whole form, boxes and captions included, on blank paper.

    The other one is an overlay for stationery the pharmacy buys. This is for
    the day the box runs out, for a scheme that takes a printed claim, and for
    anybody who would rather not carry pre-printed stock at all.

    SAME TEMPLATE, SCALED. The field positions are the ones the overlay uses,
    multiplied to fit the paper in the tray — so a value sits in the same place
    relative to its caption whichever way it is printed, and a position fixed
    for one is fixed for both. A4 is narrower and taller than the stationery,
    so the scale is the smaller of the two ratios and the result is centred.

    No calibration here, and that is the point of it: nothing has to line up
    with anything already on the page, because there is nothing on the page.
    """
    w, h = PAPERS.get(paper, PAPERS["A4"])
    scale = min(w / form.width, h / form.height)
    # Centred, so a sheet fed slightly crooked still has margin on every side.
    ox = (w - form.width * scale) / 2
    oy = (h - form.height * scale) / 2

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(w * mm, h * mm))
    c.setTitle(f"{form.name} on {paper}")

    def at(x: float, y: float) -> tuple[float, float]:
        """Template millimetres to points on this paper, top left origin."""
        return ((ox + x * scale) * mm, (h - oy - y * scale) * mm)

    # THE BOXES AND CAPTIONS, DRAWN PER SHEET.
    #
    # This was straight-line code run once, which was right while a
    # claim was one page. A continuation sheet has to be a whole form
    # on its own - a page of bare medicine rows is not something a
    # funder's clerk can read - so it is a function now and the page
    # loop calls it for every sheet.
    g = form.table

    def frame() -> None:
        c.setStrokeColorRGB(0.45, 0.45, 0.45)
        c.setLineWidth(0.4)
        for rule in form.rules:
            px, py = at(rule.x, rule.y)
            if rule.height:
                c.rect(px, py - rule.height * scale * mm,
                       rule.width * scale * mm, rule.height * scale * mm)
            else:
                c.line(px, py, px + rule.width * scale * mm, py)

        c.setFillColorRGB(0.1, 0.1, 0.1)
        for cap in form.captions:
            px, py = at(cap.x, cap.y)
            font = "Helvetica-Bold" if cap.bold else "Helvetica"
            size = cap.size * scale
            c.setFont(font, size)
            if cap.width:
                px += (cap.width * scale * mm - c.stringWidth(cap.text, font, size)) / 2
            c.drawString(px, py, cap.text)

        cols = sorted(g.columns.values(), key=lambda b: b.x)
        left, right = cols[0].x - 1, cols[-1].x + cols[-1].width + 1
        # Where the row's top rule sits above its baseline. Measured, like the
        # pitch: a value on the stationery sits 1.7mm above the line under it, so
        # the line above it is a row height further up.
        lift = g.row_height - 1.7
        c.setLineWidth(0.4)
        for n in range(g.rows + 1):
            y = g.top - lift + n * g.row_height
            x1, y1 = at(left, y)
            x2, _ = at(right, y)
            c.line(x1, y1, x2, y1)
        # The heading band above it, so the column names sit in cells like the
        # funder's do rather than floating over the first rule.
        head_y = top_y = at(left, g.top - lift)[1]
        if g.head:
            head_y = at(left, g.top - lift - g.head)[1]
            x1, _ = at(left, 0)
            x2, _ = at(right, 0)
            c.line(x1, head_y, x2, head_y)
        bot_y = at(left, g.top - lift + g.rows * g.row_height)[1]
        for b in cols:
            x1, _ = at(b.x - 1, 0)
            c.line(x1, head_y, x1, bot_y)
        x1, _ = at(right, 0)
        c.line(x1, head_y, x1, bot_y)


    # And the values, through the same placement the overlay uses.
    c.setFillColorRGB(0, 0, 0)

    def value(text, box: Box, extra_y: float = 0.0) -> None:
        if not text:
            return
        text = str(text).strip()
        if not text:
            return
        size = box.size * scale
        while size > 3.5 and c.stringWidth(text, "Courier", size) > box.width * scale * mm:
            size -= 0.25
        c.setFont("Courier", size)
        px, py = at(box.x, box.y + extra_y)
        if box.align == "right":
            px += box.width * scale * mm - c.stringWidth(text, "Courier", size)
        elif box.align == "centre":
            px += (box.width * scale * mm - c.stringWidth(text, "Courier", size)) / 2
        c.drawString(px, py - size * 0.25, text)

    # AS MANY SHEETS AS THERE ARE MEDICINES; see the overlay above and
    # `services/claim_pages.py`. The whole form is drawn again on each one,
    # which is what makes a continuation sheet usable on its own.
    per = g.rows
    pages = claim_pages.how_many(lines, per)
    for page in range(pages):
        frame()
        here = claim_pages.slice_for(lines, page, per)
        mine = claim_pages.values_for(values, page, pages)
        for key, box in form.fields.items():
            value(mine.get(key, ""), box)
        for n in range(per):
            row = here[n] if n < len(here) else {}
            for key, col in g.columns.items():
                # The line number is pre-printed on the stationery, so the
                # overlay never supplies one. On blank paper nothing has
                # printed it yet - and it counts THROUGH the pages, or row
                # one of sheet two is numbered 01 alongside sheet one's.
                text = row.get(key, "")
                if key == "line_no" and not text:
                    text = claim_pages.line_number(page, n, per)
                value(text,
                      Box(x=col.x, y=g.top, width=col.width, size=col.size,
                          align=col.align), n * g.row_height)
        line = form.counselling.columns["line"]
        notes = claim_pages.counselling_for(counselling, page, pages,
                                            form.counselling.rows)
        for n in range(form.counselling.rows):
            said = notes[n] if n < len(notes) else ""
            if n == form.counselling.rows - 1:
                left = max(0, len(lines or []) - (page + 1) * per)
                said = claim_pages.marker(page, pages, left) or said
            if said:
                value(said,
                      Box(x=line.x, y=form.counselling.top, width=line.width,
                          size=line.size), n * form.counselling.row_height)
        c.showPage()
    c.save()
    return buffer.getvalue()


def _outline(c: canvas.Canvas, box: Box, dx: float, dy: float,
             height: float, label: str) -> None:
    """Where a value is expected to land, for somebody holding a real form."""
    y = (height - (box.y + dy)) * mm
    c.rect((box.x + dx) * mm, y - 1.2 * mm, box.width * mm, 4.4 * mm)
    if label:
        c.setFont("Helvetica", 4.5)
        c.drawString((box.x + dx) * mm, y + 3.6 * mm, label)


def calibration_sheet(offset: tuple[float, float] = (0.0, 0.0),
                      form: Form = FORM) -> bytes:
    """A sheet to hold against a real form, with a ruler down two edges.

    Printed once, on one form, to answer the only question that matters: how
    far out is this printer. Everything else here is guesswork until somebody
    has done it.
    """
    dx, dy = offset
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(form.width * mm, form.height * mm))
    c.setTitle("Claim form calibration")

    # A ruler along the top and down the left, because "it is about four
    # millimetres low" is a measurement somebody can actually take.
    c.setFont("Helvetica", 4.5)
    c.setLineWidth(0.3)
    for cm in range(0, int(form.width // 10) + 1):
        x = cm * 10 * mm
        c.line(x, form.height * mm, x, (form.height - 4) * mm)
        c.drawString(x + 0.6 * mm, (form.height - 3.4) * mm, f"{cm}")
    for cm in range(0, int(form.height // 10) + 1):
        y = (form.height - cm * 10) * mm
        c.line(0, y, 4 * mm, y)
        c.drawString(0.6 * mm, y - 3.2 * mm, f"{cm}")

    # In the empty band between the drug table and the counselling half, which
    # is the only part of the form with room for a sentence. It was at the top
    # and printed straight through the patient's name box, which on a sheet
    # meant to show where things land is the one mistake it must not make.
    c.setFont("Helvetica", 6)
    c.drawString(14 * mm, (form.height - 152) * mm,
                 f"RX5000 claim form calibration · offset "
                 f"{dx:+.1f}mm across, {dy:+.1f}mm down")
    c.drawString(14 * mm, (form.height - 157) * mm,
                 "Hold this against a blank form. Each box is where a value "
                 "will print, and the rulers are centimetres.")
    c.drawString(14 * mm, (form.height - 162) * mm,
                 "Measure how far out they are and set the offset in Settings. "
                 "Right and down are positive.")
    c.showPage()
    c.save()
    first = buffer.getvalue()

    # The boxes themselves come from the same description the real print uses,
    # so a sheet that lines up means the real one will.
    return _merge(first, render({}, [], [], form=form, offset=offset,
                                show_boxes=True))


def _merge(a: bytes, b: bytes) -> bytes:
    """Two single page PDFs onto one page.

    The ruler and the boxes are drawn by different callers and belong on the
    same sheet; merging is simpler than threading one canvas through both.
    """
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:                                # pragma: no cover
        return b
    one = PdfReader(io.BytesIO(a)).pages[0]
    two = PdfReader(io.BytesIO(b)).pages[0]
    one.merge_page(two)
    out, buffer = PdfWriter(), io.BytesIO()
    out.add_page(one)
    out.write(buffer)
    return buffer.getvalue()


def money(value) -> str:
    """Figures on this form carry no currency mark: the box is already money."""
    try:
        return f"{float(value or 0):.2f}"
    except (TypeError, ValueError):
        return ""


def split_date(when) -> tuple[str, str, str]:
    """Day, month and two digit year, which is how the table asks for it."""
    if not when:
        return "", "", ""
    if isinstance(when, str):
        try:
            when = date.fromisoformat(when[:10])
        except ValueError:
            return "", "", ""
    return f"{when.day:02d}", f"{when.month:02d}", f"{when.year % 100:02d}"
