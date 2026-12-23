"""The inter-branch transfers into Kwekwe, transcribed from the paper.

HOW THESE WERE READ, AND WHY THAT IS SAFE

They were read off photographs of the sending branch's own printout. A
photograph read by eye - mine or anybody's - can be misread, and the stock on
a shelf is not a place to find that out. So nothing here is trusted on the
strength of having been read carefully. Every document carries two checks
that the paper itself provides:

  per line      QTY x COST = NETT, printed on the same row. Three numbers
                that have to agree, so a misread digit in any one of them
                fails against the other two.

  per document  the lines sum to the printed SUB TOTAL, and the quantities
                sum to the printed item count.

`load_transfers.py` refuses a document whose lines do not reconcile both
ways. A transcription error does not reach the shelf; it stops at the check.

WHAT EACH FIELD IS

  code      the sending branch's stock code. Their system's, not ours - it
            usually matches `Product.stock_code` and sometimes does not, so
            the loader falls back to the description.
  name      as printed. Used to match where the code does not, and recorded
            on the line so a human can audit the match afterwards.
  packs     the QTY column. A count of PACKS, like everything else in
            receiving - see `receiving.add_line`.
  cost      COST or PRICE(Incl) - what ONE PACK cost. Per pack, like
            `Product.cost_price`.
  nett      the printed line total. The checksum, not an input.
"""

#: Documents whose pages are all present and whose totals are printed.
#:
#: `from_branch` is the code of the shop that sent it, `received_by` the
#: username the receipt is filed under. The pharmacy asked for these to be
#: recorded as done by the administrator or by Ethel Bare; the sending
#: branch's own assistant is kept in `their_assistant` because it is on the
#: paper and is the only name that can be checked against it.
TRANSFERS = [
    {
        "reference": "IBT624",
        "their_invoice": "IBT624",
        "from_branch": "CX-CHI",
        "from_branch_name": "CARE XPRESS CHINAMANO",
        "to_branch": "CX-KWE",
        "dated": "2026-12-21",
        "their_assistant": "ANESU",
        "printed_total": 337.85,
        "printed_items": 24.0,
        # THE DOCUMENT'S OWN STATED ROUNDING, printed on its face as
        # "Rounding Total 0.03". The first check of this transcription made
        # 337.88 against a printed 337.85 and reported a mismatch - and it
        # was right to: three cents is exactly the size of a misread digit.
        # It is not one. Their system rounds the total and says by how much,
        # so the figure is carried here and the check allows for it rather
        # than for an unexplained tolerance. A difference this does not
        # account for is still a failure.
        "printed_rounding": 0.03,
        "lines": [
            ("INS02",     "CAFLON STUDS PLAIN",                            15, 4.00,  60.00),
            ("PLAN0135",  "URAZIDE (AMILORIDE/HCT 5/50MG)1000S TABS",       5, 32.51, 162.55),
            ("GRA0890",   "PYRIDOXINE 25MG TABS 1000S",                     1, 20.43,  20.43),
            ("VAR0030",   "AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES",        1, 30.50,  30.50),
            ("MAC0715",   "AMOXYCILLIN 500MG (CAPS) 1000S",                 2, 32.20,  64.40),
        ],
    },
{
        "reference": "CRN0002377",
        "their_invoice": "INV0003277",
        "from_branch": "CX-CEN",
        "from_branch_name": "CARE XPRESS CENTRAL AVENUE",
        "to_branch": "CX-KWE",
        "dated": "2026-12-16",
        "their_assistant": "ASHLEY CHIKONO",
        "printed_total": 424.89,
        "printed_items": 126.0,
        "lines": [
            ("ZFPC2000",    "SECURE SINGLES",                         15,  0.28,   4.20),
            ("ZFPC1000",    "CONTROL SINGLES",                        18,  0.33,   5.94),
            ("13691",       "CORILIEF 5 FLU SYRUP 200ML",              5,  4.73,  23.65),
            ("12640",       "ROCAL D TABS 60S",                        2,  6.58,  13.16),
            ("REM046",      "TRAMADOL 50MG CAPSULES (TRAMOL)",         2,  6.30,  12.60),
            ("12491",       "TRAMACET (TRAMOL P) 37.5MG TABS",         1,  7.88,   7.88),
            ("PCD2097",     "METFORMIN 1G TABS 30S (RANOPHAGE)",       2,  4.49,   8.98),
            ("12789",       "REFPAIN (ACECLOFENAC/PARACETAMOL)",       2,  4.60,   9.20),
            ("ZUN004",      "HIV TEST KITS REGULAR",                  20,  1.20,  24.00),
            ("PCD0350",     "NIFEDIPINE (CALCIGARD) 20MG TABS 100S",   3,  4.04,  12.12),
            ("13738",       "CIPROFLOXACIN 500MG (CIPRIND) 100S",      1,  7.66,   7.66),
            ("VAR0305",     "CO-CODAMOL 8/500 (CAPS) TABS 1000S",      1, 48.41,  48.41),
            ("PCD2100",     "TENORIC 50MG TABS CO-TENIDONE",          10,  5.11,  51.10),
            ("AMA008",      "CARBOXY METHYL CELLULOSE EYE DROPS",     10,  2.40,  24.00),
            ("61787836",    "ALBENDAZOLE 400MG TABS (ANTHEL)",        10,  2.20,  22.00),
            ("VARAMOX0005", "AMOXYCILLIN (AMOXEN) 500MG CAPSULES",     1, 29.40,  29.40),
            ("268",         "MMT TABS 1000S (NEUTRACID TAB)",          1, 33.38,  33.38),
            ("MAC0725",     "OMEPRAZOLE (OMICAP) 20MG CAPS 100S",      2,  5.28,  10.56),
            ("5261957",     "PROCEDYL LINCTUS 100ML",                  5,  7.35,  36.75),
            ("PCD0377",     "TETRACYCLINE EYE OINT 1%",               10,  0.91,   9.10),
            ("PLU0116",     "ENALAPRIL 10MG TABS 100S (INTAS)",        1,  3.19,   3.19),
            ("AST0059",     "CELECOXIB 200MG CAPSULES 100S",           1,  8.70,   8.70),
            ("12593",       "AMLODIPINE 10MG 100S (AMLOVAR)",          1,  5.99,   5.99),
            ("58",          "ZITHROMAX SUSP 200MG/5ML 15ML",           2,  6.46,  12.92),
        ],
    },
    {
        "reference": "CRN0000247",
        "their_invoice": "IBT 3",
        "from_branch": "CX-LOB",
        "from_branch_name": "CARE XPRESS LOBENGULA",
        "to_branch": "CX-KWE",
        "dated": "2026-12-15",
        "their_assistant": "MELISA",
        "printed_total": 330.02,
        "printed_items": 60.0,
        "lines": [
            ("1212121",  "SILVER SULFADIAZINE 20G",                 3,  1.18,  3.54),
            ("PLU0320",  "SILVER SULPHADIAZINE CREAM 500G",         3, 15.40, 46.20),
            ("4928",     "ACYCLOVIR TOP 15G",                       8,  2.00, 16.00),
            ("NAV1",     "SODIUM VALPROATE SYRUP 50MG/ML",          5, 12.00, 60.00),
            ("TP-DURO",  "DURO-TUSS LINCTUS 150ML",                 2,  9.25, 18.50),
            ("VAR0005",  "ACYCLOVIR 200MG/5ML SUSP (VARICHEM)",     4,  5.23, 20.92),
            ("VAR0315",  "COTRIMOXAZOLE (BENCOLE) 240MG/5ML",       4,  1.70,  6.80),
            ("85693631", "VIFEX COUGH SYRUP 100ML",                 5,  2.59, 12.95),
            ("10660",    "KETOCONAZOLE CREAM 15G",                  3,  1.37,  4.11),
            ("91244383", "CLOTRIMAZOLE 1% TOPICAL CREAM 20G",       4,  1.50,  6.00),
            ("4833",     "PARAFFIN STERILE GAUZE 10X10CM 10S",      5,  2.50, 12.50),
            ("31486388", "AVASALF 50/250 MCG",                      3, 15.70, 47.10),
            ("48178821", "SEROCORT 250 INHALER",                    3,  9.30, 27.90),
            ("32251530", "A TO Z MULTI-VITAMIN NUTR",               3,  3.50, 10.50),
            ("FLIN005",  "LACTULOSE 3.3G/5ML SYRUP 200ML",          5,  7.40, 37.00),
        ],
    },
    {
        "reference": "CRN0000245",
        "their_invoice": "IBT 2",
        "from_branch": "CX-LOB",
        "from_branch_name": "CARE XPRESS LOBENGULA",
        "to_branch": "CX-KWE",
        "dated": "2026-12-15",
        "their_assistant": "MELISA",
        "printed_total": 1016.05,
        "printed_items": 117.0,
        "lines": [
            ("PCD0070",    "ATENOLOL 50MG TABS 100S",                 5,   2.40,  12.00),
            ("PCD0006",    "AMLODIPINE (AMLOCOR) 10MG TABS 100S",     2,   6.37,  12.74),
            ("UNI011",     "AMLODIPINE 5MG (AMLOSIN) TABS 30S",       5,   1.50,   7.50),
            ("12593",      "AMLODIPINE (VAR) 10MG 100S TABS",         2,   5.99,  11.98),
            ("PCD0005",    "AMLODIPINE (AMLOCOR) 5MG TABS 100S",      2,   5.50,  11.00),
            ("ARIP001",    "ARIPIPRAZOLE 10MG TABS 30S",              3,  15.08,  45.24),
            ("77830665",   "ARIPIPRAZOLE 5MG 30S",                    3,   8.75,  26.25),
            ("12668",      "ATORVASTATIN (INTAS) 20MG 30S",           3,   3.80,  11.40),
            ("12750",      "CELECOXIB 200MG (CELEBIB) 30S",           5,   3.00,  15.00),
            ("PMC0201",    "COLCHICINE 0.5MG TABS 100S",              2,  12.29,  24.58),
            ("MORN0330S",  "CHLORPROMAZINE 100MG TABS 100S",          1, 125.00, 125.00),
            ("PCD0037",    "CLOPIDOGREL TABS 75MG 30S",               2,  13.00,  26.00),
            ("VAR0245",    "CIMETIDINE (ULCERMED) 400MG TABS",        1,  12.49,  12.49),
            ("127251",     "CO-DIOVAN 160/12.5MG (VALSARTAN/HCT)",    2,  22.53,  45.06),
            ("BEZZ05",     "LEVODOPA/CARBIDOPA 250MG/25MG TABS",      1,  15.31,  15.31),
            ("PCD0180",    "DICLOFENAC 25MG TABS 100S (VIVIAN)",      2,   1.20,   2.40),
            ("AVAK0160",   "ENALAPRIL 20MG VIACE 100S",               2,   7.39,  14.78),
            ("PLU0116",    "ENALAPRIL 10MG VIACE 100S",               2,   4.10,   8.20),
            ("73792044",   "AMUCO 200EFF TABS 20S",                   5,   7.00,  35.00),
            ("73399242",   "AMUCO 600MG TABS 10S",                    5,  10.00,  50.00),
            ("10863",      "MISOPROSTOL (MISOCLEAR) 200MCG TABS",    10,   5.00,  50.00),
            ("13651",      "MIFEPRISTONE 200MG/MISOPROSTOL 200MCG",  10,   5.00,  50.00),
            ("11305",      "METFORMIN (GLUSIS) ER 1000MG TABS",       3,   3.19,   9.57),
            ("MAC0725",    "OMEPRAZOLE (OMICAP) 20MG CAPS 100S",      1,   5.50,   5.50),
            ("PCD0350",    "NIFEDIPINE (TORRENT) 20MG TABS 100S",     5,   4.04,  20.20),
            ("PULS25",     "NORFLEX CO TABS 120S",                    1,  18.19,  18.19),
            ("TRAMACET02", "TRAMADOL/PARACET TABS (VARICHEM)",        2,   7.50,  15.00),
            ("12789",      "REFPAIN (ACECLOFENAC/PARACETAMOL)",       5,   4.60,  23.00),
            ("SAV0140",    "RISPERIDONE 2MG TABS 30S",                5,   6.94,  34.70),
            ("VAR0591",    "PRAZOSIN 1MG TABS (VARICHEM) 100S",       3,   7.62,  22.86),
            ("VAR0595",    "PRAZOSIN 2MG TABS (VARICHEM) 100S",       3,  14.04,  42.12),
            ("VAR0600",    "PRAZOSIN 5MG TABS (VARICHEM) 100S",       2,  19.49,  38.98),
            ("REM046",     "TRAMADOL 50MG CAPSULES (VAR) 100S",       2,   6.00,  12.00),
            ("PLAN0135",   "URAZIDE (AMILORIDE/HCT 5/50MG) 1000S",    2,  38.00,  76.00),
            ("11612",      "FEXOFENADINE 120MG TABS 30S",             3,   7.00,  21.00),
            ("58667336",   "RIVAROXABAN 10MG (VAROXA-10) 30S",        5,  13.00,  65.00),
        ],
    },
{
        "reference": "CRN0000246",
        "their_invoice": "IBT2",
        "from_branch": "CX-LOB",
        "from_branch_name": "CARE XPRESS LOBENGULA",
        "to_branch": "CX-KWE",
        "dated": "2026-12-15",
        "their_assistant": "MELISA",
        "printed_total": 724.30,
        "printed_items": 341.0,
        "lines": [
            ("PCD0377",   "TETRACYCLINE EYE OINT 1%",                 100, 0.73, 73.00),
            ("30514713",  "BIOPLUS SYRUP 200ML",                        2, 4.83,  9.66),
            ("6095",      "MED-FLU TABS 8S",                           20, 1.50, 30.00),
            ("125131",    "CORILIEF SINUS PAIN N/D TABS 20S",          10, 3.83, 38.30),
            ("10515",     "IBUCET CAPS 30S",                           12, 2.89, 34.64),
            ("ARA000123", "ARA-VIT D3 30ML DROPS",                     10, 1.00, 10.00),
            ("LOR001",    "LORATIDINE 5MG/5ML SUSPENSION 60ML",         5, 2.57, 12.85),
            ("ZUN004",    "HIV TEST KITS REGULAR",                     20, 1.26, 25.20),
            ("11210",     "NASO GASTRIC TUBE 16/125CM",                25, 1.10, 27.50),
            ("77684523",  "AVACORT 100/6 120 INHALER",                  3, 23.60, 70.80),
            ("99685323",  "AVACORT 200/6",                              3, 23.80, 71.40),
            ("32121681",  "AVACORT INHALER 400/12MCG 60",               3, 19.00, 57.00),
            ("10883",     "ALLERMEP (MEPYRAMINE)",                      5, 3.00, 15.00),
            ("37566867",  "SALBUTAMOL RESPIRATORY SOLUTION",            6, 3.50, 21.00),
            ("125151",    "CORILIEF SINUS PAIN & ALLERGY 532MG",        5, 2.90, 14.50),
            ("MC0026",    "BETACO SYRUP 100ML",                        10, 2.57, 25.70),
            ("MULL0015",  "ALFOXID SUSPENSION 100ML",                  10, 2.62, 26.20),
            ("71454377",  "SECNIDAZOLE (TAGERA FORTE) 1G TABS",        10, 1.00, 10.00),
            ("72810141",  "AMOXYCLAV 1G TABS 14S (CLEDOMOX)",           6, 5.40, 32.40),
            ("2832",      "NITROFURANTOIN 100MG 28S",                   3, 11.38, 34.14),
            ("RA61416",   "LOPERAMIDE (LOCKIT) 2MG TABS 10S",          30, 0.35, 10.50),
            ("AST0050",   "ALBENDAZOLE 400MG 1S TABS",                 30, 0.22,  6.60),
            ("587",       "TEEJEL GEL",                                 5, 5.20, 26.00),
            ("70165",     "OROFER SYRUP 150ML",                         5, 3.33, 16.65),
            ("33",        "GAVISCON DOUBLE ACTION 300ML",               3, 8.42, 25.26),
        ],
    },
{
        "reference": "IBT619",
        "their_invoice": "IBT619",
        "from_branch": "CX-CHI",
        "from_branch_name": "CARE XPRESS CHINAMANO",
        "to_branch": "CX-KWE",
        "dated": "2026-12-18",
        "their_assistant": "ANESU",
        "printed_total": 849.00,
        "printed_items": 80.0,
        "printed_rounding": 0.01,
        "lines": [
            ("12257",    "HUGGIES GOLD SIZE 4 66",                        2, 13.00, 26.00),
            ("125091",   "HUGGIES GOLD SIZE 3 76S",                       2, 12.00, 24.00),
            ("HUG",      "HUGGIES EXTRA CARE SIZE 0 (25S)",               2,  5.00, 10.00),
            ("12823",    "HUGGIES GOLD 5 52S",                            2, 12.00, 24.00),
            ("KORM5465", "BENZOYL PEROXIDE 5% TONER 130ML",               3,  3.04,  9.12),
            ("KORM54",   "BENZOYL PEROXIDE 10% ACNE GEL 30G",             2,  3.04,  6.08),
            ("KORM153",  "BENZOYL PEROXIDE SPOT FADING SERUM",            1,  3.04,  3.04),
            ("KORM3215", "BENZOYL PEROXIDE 5% FACIAL CLEANSER",           1,  3.04,  3.04),
            ("15825",    "GLUTA-HYA SERUM BOOST LOTION",                  3, 23.48, 70.44),
            ("DFB+9BF",  "CERAVE RESURFACING RETINOL SERUM",              3, 11.00, 33.00),
            ("16784398", "CERAVE HYDRATING HYALURONIC SERUM 30ML",        3, 11.00, 33.00),
            ("CER1547",  "CERAVE SKIN RENEWING NIGHT CREAM",              2, 11.00, 22.00),
            ("PPOP4546", "CERAVE BLEMISH CONTROL CLEANSER 236ML",         2, 11.00, 22.00),
            ("4526",     "CERAVE SA SMOOTHING CLEANSER 236ML",            3, 15.66, 46.98),
            ("8610197",  "THE ORDINARY GLUCOSIDE FOAMING CLEANSER 150ML", 3, 21.93, 65.79),
            ("5987",     "THE ORDINARY NIACINAMIDE 10% +ZINC",            1, 19.00, 19.00),
            ("4464375",  "THE ORDINARY AZELAIC ACID SUSPENSION",          2, 14.00, 28.00),
            ("5989",     "THE ORDINARY MULTIPURPOSE LASH A",              2, 25.00, 50.00),
            ("0761",     "ADULT DIAPERS",                                 3,  6.90, 20.70),
            ("T000",     "DR TEALS SHEA BUTTER & ALMOND OIL WITH ESS OIL",1, 12.44, 12.44),
            ("T000",     "DR TEALS SHEA BUTTER & ALMOND OIL WITH ESS OIL",1, 12.44, 12.44),
            ("916",      "DR TEALS GLOW AND RADIANT VITAMIN C 1L",        2, 10.00, 20.00),
            ("T200",     "DR TEALS RELAX AND RELIEF EUCALYPTUS & SPEARMINT",1,12.44,12.44),
            ("417018",   "DR TEALS BODY WASH 710MLS",                     2, 11.84, 23.68),
            ("036",      "NIVEA FRANGIPANI",                              1, 10.00, 10.00),
            ("937",      "NIVEA DEEP CLEAN SHOWER GEL 500ML",             1,  6.20,  6.20),
            ("586",      "NIVEA BODY LOTION RADIANT & BEAUTY 400ML",      2,  6.30, 12.60),
            ("941",      "NIVEA RADIANT & BEAUTY EVEN GLOW LOTION 400ML", 1,  6.58,  6.58),
            ("020800",   "NIVEA REPAIR AND CARE LOTION",                  1,  7.04,  7.04),
            ("592688",   "NIVEA Q10 FIRMING -DRY SKIN ORGAN",             2,  7.92, 15.84),
            ("353568",   "NIVEA BODY LOTION 400MLS RICH NOURISHING",      2,  5.44, 10.88),
            ("97",       "NIVEA RICH NOURISHING LOTION 625ML",            2,  8.00, 16.00),
            ("81",       "NIVEA RADIANT TUB 400ML",                       1,  7.00,  7.00),
            ("03",       "EPIMAX ADULTS PLUS",                            1,  4.00,  4.00),
            ("21964",    "E45 CREAM 500G",                                1, 14.50, 14.50),
            ("94",       "E45 CREAM 125G",                                1,  8.80,  8.80),
            ("167",      "DOVE SOAP 100G BEAUTY CREAM",                   3,  0.75,  2.25),
            ("79",       "ASTRAL INTENSIVE FACE AND BODY MOISTURISER 5",  3,  6.00, 18.00),
            ("80",       "ASTRAL INTENSIVE FACE AND BODY MOISTURISER 2",  3,  3.00,  9.00),
            ("42642",    "OSH SUMMER ESSENTIALS GIFT SET",                2, 17.10, 34.20),
            ("77852",    "OSH MOONLIGHT FLORAL DECADENT D",               1, 22.60, 22.60),
            ("92460",    "CLICKS ECHANTE BLUSH 3 PIECE EAU D",            1, 20.00, 20.00),
            ("0065",     "SORBET BLOOM & NOURISH HAND CREAM",             1, 10.26, 10.26),
            ("2372",     "OSH FIRMING & NOURISHING GARDEN PARTY",         1, 16.07, 16.07),
        ],
    },
]


#: LINES THE MATCHER CANNOT SETTLE, SETTLED BY HAND.
#:
#: Keyed by (document, the code as printed) and giving the product id, with
#: the reason written next to it. An override is a decision somebody made and
#: can be argued with later; a looser matcher is a decision nobody made and
#: nobody can see. These three are here because the two systems name the same
#: product differently, not because the names are nearly alike.
OVERRIDES = {
    # Printed "NIVEA BODY LOTION RADIANT & BEAUTY 400ML". Ours is the only
    # NIVEA BODY LOTION RADIANT anything, and it is the same 400ml bottle.
    ("IBT619", "586"): (17844, "NIVEA BODY LOTION RADIANT BEAUTY ADVANCED "
                               "400ML - the only RADIANT body lotion we hold"),
    # Printed "NIVEA REPAIR AND CARE LOTION". Ours says CREAM, and it is the
    # only REPAIR AND CARE in the catalogue - the other is REPAIR AND PROTECT.
    ("IBT619", "020800"): (17843, "NIVEA REPAIR AND CARE CREAM 400ML - the "
                                  "only REPAIR AND CARE line we hold"),
    # Printed "E45 CREAM 500G", and the catalogue holds that name TWICE:
    # 19177 with no stock code and one batch, 5144 with code E452 and two.
    # The coded one is the real record; the other is an import duplicate and
    # is worth tidying separately.
    ("IBT619", "21964"): (5144, "E45 CREAM 500G - the entry carrying the "
                                "stock code; 19177 is a duplicate of it"),
}

#: Lines nobody should settle without the pharmacy looking at the shelf.
#:
#: "NIVEA BODY LOTION 400MLS RICH NOURISHING" has two equally good answers -
#: `NIVEA RICH NOURISHING LTN 400ML` and `NIVEA BODY LTN 400ML NOURISHING DRY
#: SKIN` - both lotions, both 400ml, both nourishing. Guessing between them
#: puts two packs of stock against a product the shop did not receive, and
#: nothing afterwards would say which.
UNDECIDED = {
    ("IBT619", "353568"): "two 400ml nourishing NIVEA lotions match equally "
                          "well; the shelf decides which",
}
