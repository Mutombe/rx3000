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
{
        "reference": "CRN0002399",
        "their_invoice": "INV0002345",
        "from_branch": "CX-CEN",
        "from_branch_name": "CARE XPRESS CENTRAL AVENUE",
        "to_branch": "CX-KWE",
        "dated": "2026-12-21",
        "their_assistant": "ASHLEY CHIKONO",
        # THE PRINTED TOTAL IS CUT OFF BY THE EDGE OF THE SCAN. It reads
        # "905.9" with one digit missing, and the Nett column is clipped on
        # the last several rows too. The lines come to 906.04, which cannot
        # be 905.9-anything, so one figure I read is out by about ten cents
        # - most likely ENERGEN, printed "18.1..." where 25 x 0.73 is 18.25.
        #
        # It would be easy to set that line to 18.15 and the total to 905.94
        # and watch it balance. That is choosing the numbers to make the
        # check pass, which is not a check. The QUANTITIES are all legible
        # and every line's own arithmetic holds, so the stock is right; the
        # valuation of one line may be ten cents out until somebody sends a
        # photograph of that page's right-hand edge.
        "printed_total": None,
        "printed_items": None,
        "lines": [
            ("AMA008",      "CARBOXY METHYL CELLULOSE EYE DROPS",      40,  2.40,  96.00),
            ("PMC0100",     "BENYLIN DRY COUGH 100ML",                 12,  4.28,  51.36),
            ("12583",       "B-VIT TABS 30S",                          10,  2.50,  25.00),
            ("12640",       "ROCAL D TABS 60S",                         6,  6.58,  39.48),
            ("DAT0500",     "SOLPHYLLIN SYRUP 200ML",                   6,  5.68,  34.08),
            ("95885340",    "COFSYL DRY SYRUP 200ML",                   2,  4.32,   8.64),
            ("COFDM2001",   "COFSYL DM 200MLS",                         2,  5.80,  11.60),
            ("92697349",    "COFSYL ORIGINAL SYRUP 200ML",              4,  4.14,  16.56),
            ("125131",      "CORILIEF SINUS PAIN N/D TABS 20S",        12,  4.02,  48.24),
            ("133331",      "LOPERAMIDE (LOCKIT) CAPSULES",            20,  0.37,   7.40),
            ("3922",        "ELASTOPLAST SINGLES",                    500,  0.03,  15.00),
            ("68952499",    "MEDI-FLU TABS 8S",                         5,  1.56,   7.80),
            ("PCD0525",     "CEFALEXIN 250MG CAPS 100S",                3,  8.28,  24.84),
            ("VAR0017",     "NEUTRAGEL SUSP 100ML",                     6,  2.63,  15.78),
            ("14591",       "PYNRID 20S",                               8,  2.05,  16.40),
            ("125291",      "COLDSEAL LOZENGES 24S",                    6,  2.58,  15.48),
            ("86795893",    "PARACETAMOL SUPPS 125MG 6S PAEDIATRIC",    4,  2.74,  10.96),
            ("93028748",    "PYROSEAL IBS 100S",                        5, 11.22,  56.10),
            ("VAR08000",    "FLUMED SYRUP 100ML",                       3,  2.00,   6.00),
            ("92661017",    "DICLOFENAC-VIVIAN GEL 1%",                 4,  1.73,   6.92),
            ("11021",       "PYNGO TABLETS 50S",                        9,  5.85,  52.65),
            ("1202",        "PREDNISOLONE 5MG (CAPS) 1000S TABS",       1, 23.90,  23.90),
            ("VAR0430",     "IBUPROFEN 400MG TABS 1000S",               1, 30.45,  30.45),
            ("11102",       "HISTACET SYRUP 5MG/5ML 100ML VARICHEM",    2,  5.10,  10.20),
            ("85693631",    "VIFEX COUGH SYRUP 100ML",                  1,  2.59,   2.59),
            ("DAT0070",     "BIOPLUS TONIC 200ML",                      7,  4.83,  33.81),
            ("14474",       "ENERGEN TABS ASST",                       25,  0.73,  18.25),
            ("VP-IBU100MG", "IBUPROFEN 100MG/5ML SUSP VARICHEM",        7,  2.08,  14.56),
            ("VAR0675",     "VARIPAN SYRUP 100ML",                     22,  1.37,  30.14),
            ("13146",       "PAIN EEZE 120S",                           1,  5.90,   5.90),
            ("PMC1269",     "AUTRIN CAPS 30S",                         10, 14.00, 140.00),
            ("29359428",    "INNOBION (VIT B1, B6, B12) 30S",           5,  5.99,  29.95),
        ],
    },
{
        "reference": "IBT621",
        "their_invoice": "IBT621",
        "from_branch": "CX-CHI",
        "from_branch_name": "CARE XPRESS CHINAMANO",
        "to_branch": "CX-KWE",
        "dated": "2026-12-21",
        "their_assistant": "ANESU",
        "printed_total": 1999.60,
        "printed_items": 673.0,
        "lines": [
            (           'PC027', 'AMOXYCLAV 250MG DISP (RAPICLAV)',                20,   6.00,   120.00),
            (            '2844', 'MINCY-Z SYRUP (WEST COAST) 100MLS',              20,   2.00,    40.00),
            (          'IB0003', 'FIBOLAX POWDER SATCHETS',                        15,   3.00,    45.00),
            (         '0514713', 'BIOPLUS SYRUP 200ML',                            20,   4.83,    96.60),
            (          'AT0515', 'STOPAYNE SYRUP 100ML',                           12,   3.62,    43.44),
            (            '4465', 'GINSOMIN SOFTGEL CAPS',                           3,   9.02,    27.06),
            (            '4463', 'ENAT 400MG [VITAMIN E]',                          1,   9.02,     9.02),
            (            '3831', 'CALCIUM CARBONATE TABS',                          6,   2.50,    15.00),
            (            '2640', 'ROCAL D TABLETS',                                10,   6.58,    65.80),
            (           'AR005', 'CORILIEF DAY/NIGHT TABS 24S',                    20,   4.50,    90.00),
            (           '54554', 'MEDI-FLU TABS 8S',                               30,   0.92,    27.60),
            (         '7486878', 'ALLERGEX ELIXIR 100ML',                          12,   2.37,    28.44),
            (         'VAK0097', 'RELCER GEL 180ML',                               15,   3.75,    56.25),
            (         '2784532', 'GAVISCON LIQ P/MINT 300ML',                      10,   9.73,    97.30),
            (         '4789637', 'GAVISCON DBL/ACT MINT TABS 24S',                  6,   3.89,    23.34),
            (          'AT0485', 'RUBRAGEL SUSPENSION 200ML',                      10,   5.93,    59.30),
            (              '84', 'ENO REGULAR SATCHETS',                           72,   0.25,    18.00),
            (         '4057027', 'PAIN EEZE',                                      72,   0.10,     7.20),
            (            '3331', 'LOPERAMIDE (LOCKIT) TABS 10S',                   20,   0.32,     6.40),
            (          '230733', 'AVAFEM PROBIOTICS',                               3,  12.00,    36.00),
            (           'GH567', 'NUROFEN (IBUPROFEN) 100MG/5ML 100ML',             5,   5.00,    25.00),
            (           'KA006', 'VITAMAKS SYRUP 200ML',                            4,   1.33,     5.32),
            (          'KY0340', 'RANFERON CAPS 30S',                              15,   2.46,    36.90),
            (             '583', 'B-VIT TABS 30S (B COMPLEX)',                     30,   2.50,    75.00),
            (             '102', 'HISTACET SYRUP 5MG/5ML 100ML VARICHEM',           4,   4.86,    19.44),
            (          'AR0605', 'HISTABAN SYRUP 100ML',                           10,   4.62,    46.20),
            (            '4564', 'ALLERCHLOR SUSPENSION 100MLS',                   10,   1.79,    17.90),
            (           '54UIJ', 'COFSYL DM 200ML',                                10,   5.34,    53.40),
            (             '691', 'CORILIEF 5 FLU SYRUP 200ML',                      4,   4.50,    18.00),
            (          '1C0060', 'BENYLIN ORIGINAL 100ML',                          4,   4.82,    19.28),
            (          '860789', 'BENYLIN WET COUGH MUCUS RELIEF 100ML',            8,   3.38,    27.04),
            (          '567173', 'BENYLIN WET COUGH MENTHOL SYRUP',                 4,   3.38,    13.52),
            (           'C0026', 'BETACO SYRUP 100ML',                              8,   2.70,    21.60),
            (             '316', 'PCD DRY COUGH 100ML',                             7,   2.00,    14.00),
            (            'C024', 'PCD CHESTY COUGH',                                4,   2.00,     8.00),
            (             '543', 'BETAPRO DM SYRUP 200ML',                          5,   5.31,    26.55),
            (          'A63052', 'CHOATS C/SYRUP 50ML',                             8,   2.06,    16.48),
            (           'C0033', 'BETAPRO SYRUP 100ML',                             8,   2.98,    23.84),
            (           'T0601', 'MYPRODOL CAPSULES 30S',                          12,   3.92,    47.04),
            (          '572110', 'GENPAYNE CAPS 30S',                               8,   4.53,    36.24),
            (               '4', 'ADCO DOL TABS 20S',                               8,   2.45,    19.60),
            (              '98', 'LATEX GLOVES',                                    7,   2.50,    17.50),
            (             '554', 'MEDI-FLU TABS 8S',                               10,   0.92,     9.20),
            (   '0908888777666', 'LACTULOSE 3.35GM/5ML SOLUTION (LAXALINK)',       10,   7.40,    74.00),
            (           '55733', 'ALFOXID SUSPENSION 100ML',                       12,   2.62,    31.44),
            (          'LL0080', 'GOLDGESIC SYRUP 100ML',                           6,   3.01,    18.06),
            (           'J0285', 'PARACETAMOL (+5) SYRUP 100ML',                   10,   1.10,    11.00),
            (             '027', 'AMOXYCLAV 250MG DISP (RAPICLAV)',                55,   6.00,   330.00),
            (           'D0000', 'BETACIDE MOUTH WASH 200ML',                      10,   2.63,    26.30),
        ],
    },
{
        "reference": "IBT617",
        "their_invoice": "IBT617",
        "from_branch": "CX-CHI",
        "from_branch_name": "CARE XPRESS CHINAMANO",
        "to_branch": "CX-KWE",
        "dated": "2026-12-17",
        "their_assistant": "ANESU",
        "printed_total": 896.10,
        "printed_items": 218.0,
        "printed_rounding": 0.03,
        "lines": [
            ('PCD2210', 'REPLACE CLASSIC VANILLA 400G', 2, 10.00, 20.00),
            ('41473279', 'GLUCERNA (ENSURE) DIABETIC', 1, 12.55, 12.55),
            ('5888', 'ENSURE 400G VANILLA', 2, 13.00, 26.00),
            ('38262788', 'ALULA GOLD STAGE 1', 1, 13.00, 13.00),
            ('MUELL0212', 'SINOCARE ARM TYPE BP MACHINE', 1, 14.40, 14.40),
            ('11406', 'SINOCARE GLUCO-STRIPS 50S (SAFE AQ)', 4, 13.00, 52.00),
            ('12575', 'CODE FREE STRIPS', 1, 10.00, 10.00),
            ('37062771', 'SINOCARE GLUCOMETER', 1, 12.00, 12.00),
            ('68543', 'BETAPRO DM SYRUP 200ML', 2, 5.31, 10.62),
            ('MAC0033', 'BETAPRO SYRUP 100ML', 2, 2.98, 5.96),
            ('MC0026', 'BETACO SYRUP 100ML', 3, 2.70, 8.10),
            ('11616', 'PCD DRY COUGH 100ML', 3, 2.00, 6.00),
            ('VAR0605', 'HISTABAN SYRUP 100ML', 4, 4.62, 18.48),
            ('11827488', 'DICLOFENAC GEL', 3, 5.00, 15.00),
            ('DGH567', 'NUROFEN (IBUPROFEN) 100MG/5ML 100ML', 3, 5.00, 15.00),
            ('97486878', 'ALLERGEX ELIXIR 100ML', 2, 2.37, 4.74),
            ('ALLERSTOP', 'ALLESTOP SYRUP', 2, 2.57, 5.14),
            ('12587', 'TEEJEL GEL 10G', 2, 4.05, 8.10),
            ('PENT', 'PENTACOL COLIC DROPS', 2, 5.00, 10.00),
            ('564564', 'ALLERCHLOR SUSPENSION 100MLS', 2, 1.79, 3.58),
            ('SKA006', 'VITAMAKS SYRUP 200ML', 4, 1.33, 5.32),
            ('SKY0340', 'RANFERON CAPS 30S', 3, 2.46, 7.38),
            ('13809', 'CENVITAN MEN (WEST COAST) 60S', 1, 6.00, 6.00),
            ('12586', 'CENVITAN BABY SYRUP 100ML', 3, 1.00, 3.00),
            ('12685', 'CENVITAN ADULT', 2, 6.00, 12.00),
            ('12318', 'FACE MASKS B/50', 6, 1.30, 7.80),
            ('12198', 'LATEX GLOVES', 3, 2.50, 7.50),
            ('FIB0003', 'FIBOLAX POWDER SATCHETS', 10, 3.00, 30.00),
            ('SODI', 'SODIUM BICARBONATE EAR DROP 10 ML', 6, 3.20, 19.20),
            ('122673', 'BREATHIN (SODIUM CHLORIDE NASAL DROPS)', 25, 2.00, 50.00),
            ('654QSQ', 'OMCACOD 1000 CAPS', 2, 4.20, 8.40),
            ('19440579', 'ARTIFICIAL TEARS (CARBOXYMETHYLCELLULOSE) 0.5', 10, 2.60, 26.00),
            ('6340', 'RENU MULTIPURPOSE 120ML SENSETIVE', 2, 5.50, 11.00),
            ('30949982', 'RENU MULTIPLUS SOLUTION 240ML', 2, 9.99, 19.98),
            ('VIT1612', 'INNOBION (VIT B1, B6, B12) TAB', 3, 5.99, 17.97),
            ('6722', 'VITAMIN B6 TABS 100S', 1, 2.31, 2.31),
            ('64049178', 'COLLAGEN TABS CHEWABLE 1000SCO', 4, 13.80, 55.20),
            ('12640', 'ROCAL D TABLETS', 5, 6.58, 32.90),
            ('PMC0006', 'PREGNATAL TABS 30S', 4, 4.52, 18.08),
            ('30514713', 'BIOPLUS SYRUP 200ML', 1, 4.83, 4.83),
            ('13287', 'VIGORNEED CAPSULES 60S', 1, 6.00, 6.00),
            ('41230733', 'AVAFEM PROBIOTICS', 3, 12.00, 36.00),
            ('12585', 'CRAMPNIL CREAM 50G', 4, 2.00, 8.00),
            ('14465', 'GINSOMIN SOFTGEL CAPS', 2, 9.02, 18.04),
            ('14463', 'ENAT 400MG [VITAMIN E]', 1, 9.02, 9.02),
            ('13831', 'CALCIUM CARBONATE TABS', 4, 2.50, 10.00),
            ('BLISS', 'ANOMEX SUPPOSITIES', 2, 4.50, 9.00),
            ('CLIC00005221', 'ANUSOL OINTMENT 25G', 1, 8.01, 8.01),
            ('19110332', 'DEEP HEATRUB', 1, 4.00, 4.00),
            ('125131', 'CORILIEF SINUS PAIN NON-DROWSY TABS 20S', 4, 3.83, 15.32),
            ('125151', 'CORILIEF SINUS PAIN & ALLERGY 532MG TABS 20S', 2, 3.90, 7.80),
            ('14652', 'FLUCOR DAY CAPS', 2, 1.33, 2.66),
            ('VAR005', 'CORILIEF DAY/NIGHT TABS 24S', 5, 4.50, 22.50),
            ('654554', 'MEDI-FLU TABS 8S', 4, 0.92, 3.68),
            ('DAT0601', 'MYPRODOL CAPSULES 30S', 4, 3.92, 15.68),
            ('6734', 'ADCO DOL TABS 20S', 4, 2.45, 9.80),
            ('12844', 'MINCY-Z SYRUP (WEST COAST) 100MLS', 4, 2.00, 8.00),
            ('95335321', 'GLUCOPECT 200MLS', 4, 7.00, 28.00),
            ('ZUN004', 'HIV TEST KITS REGULAR', 10, 1.26, 12.60),
            ('54789637', 'GAVISCON DBL/ACT MINT TABS 24S', 4, 3.89, 15.56),
            ('11399', 'IBUCET MENSTRUAL CAPS 20S', 4, 2.80, 11.20),
            ('1487558', 'COLDSEAL LOZENGES 24S GINGER/HONEY', 4, 2.30, 9.20),
            ('20000000', 'BETACIDE MOUTH WASH 200ML', 4, 2.63, 10.52),
        ],
    },
{
        "reference": "IBT618",
        "their_invoice": "IBT618",
        "from_branch": "CX-CHI",
        "from_branch_name": "CARE XPRESS CHINAMANO",
        "to_branch": "CX-KWE",
        "dated": "2026-12-17",
        "their_assistant": "ANESU",
        "printed_total": 2429.40,
        "printed_items": 341.0,
        "printed_rounding": 0.02,
        "lines": [
            ('PCD014', 'AMIODARONE 100MG TABS (UNISON PHARMA)', 1, 4.50, 4.50),
            ('13295', 'ATORVASTATIN (LIPITAS) 20MG', 3, 3.46, 10.38),
            ('PULS030', 'EXFORGE 10MG/160MG TABS 28S (AMLODIPINE/VALSARTAN)', 3, 21.80, 65.40),
            ('SUN039', 'AMLODIPINE / VALSARTAN 10/160MG (STARVAL-AM)', 3, 7.50, 22.50),
            ('IHD0010', 'BAYER ASPIRIN CARDIO 100MG 30S', 6, 3.40, 20.40),
            ('93224123', 'BISOPROLOL 5MG TABS (BILOCOR)', 10, 0.00, 0.00),
            ('BEZZ004C', 'BISOPROLOL (BISOTROL) 10MG TABS', 10, 3.80, 38.00),
            ('API53154', 'APIXABAN 5MG TABS (APIQX) 30S', 2, 8.00, 16.00),
            ('13017', 'ATORVASTATIN 20MG (ASPAVOR)', 3, 5.00, 15.00),
            ('1330', 'ATORVASTATIN (ASPAVOR) 10MG TABS', 3, 3.82, 11.46),
            ('PCD0006', 'AMLODIPINE 10MG TABS (AMLOCOR)', 1, 7.00, 7.00),
            ('PCD0005', 'AMLODIPINE 5MG TABS 100S (AMLOCOR)', 1, 3.50, 3.50),
            ('1339', 'ATENOLOL 50MG', 2, 2.18, 4.36),
            ('CELETOR200MG', 'CELECOXIB 200MG CAPS (CELE)', 3, 3.28, 9.84),
            ('ETOFLAM 60', 'ETORICOXIB 60MG (ETOFLAM) TABLETS', 3, 9.26, 27.78),
            ('ETOCOX90', 'ETORICOXIB 90MG TABS 30S (ETOCOXX)', 3, 9.83, 29.49),
            ('ETOFL01', 'ETORICOXIB (ETOFLAM) 120MG TABLET', 3, 10.93, 32.79),
            ('77028126', 'FEBUXOSTAT 40MG (FEBINNO 40) TABLETS', 2, 4.75, 9.50),
            ('653236', 'FEBUXOSTAT 80MG [URINORM] TABLETS', 2, 7.60, 15.20),
            ('MED0015', 'FEXOFENADINE 120MG (SKY) TABS', 3, 8.00, 24.00),
            ('AVAK0165', 'ENALAPRIL 10MG TABS 100S (ENVAS)', 1, 3.00, 3.00),
            ('13426', 'ELTROXIN 100MG 30S', 2, 3.51, 7.02),
            ('13312', 'ELTROXIN 50MCG 30S TABS', 2, 3.64, 7.28),
            ('49393681', 'LEVOTHYROXINE 25MCG (LETHYROX) TABLETS', 2, 8.50, 17.00),
            ('ACMES', 'ESOMEPRAZOLE (CP) 40MG TABS', 5, 9.50, 47.50),
            ('ACMES2', 'ESOMEPRAZOLE 20MG (CP) TAB', 5, 5.80, 29.00),
            ('27962373', 'DULOXETINE 30MG TABLET (HENKA) 30S', 3, 8.00, 24.00),
            ('13305', 'DULOXETINE 60MG TABS (DEULOKS) 28S', 3, 10.00, 30.00),
            ('1347', 'CARDURA 4MG (DOXAZOSIN) XL TABLETS', 2, 18.00, 36.00),
            ('DUR567', 'CARDURA 8MG (DOXAZOSIN) XL TABLETS', 2, 35.00, 70.00),
            ('8066995', 'DUTASTERIDE 0.5MG (PRODART) CAPSULES', 2, 14.25, 28.50),
            ('77533870', 'DIAZEPAM 5MG (DOVAL) TABLETS', 2, 5.23, 10.46),
            ('EAST0300', 'DICLOFENAC 50MG (VIVIAN) TABS', 2, 2.09, 4.18),
            ('PCD0180', 'DICLOFENAC 25MG TABS 100S', 2, 1.09, 2.18),
            ('90589214', 'ZIMDART (DUTASTERIDE 0.5MG/TAMSULOSIN 0.4MG)', 2, 13.95, 27.90),
            ('PCD0350', 'NIFEDIPINE (CALCIGARD) 20MG TABS 100S', 2, 4.00, 8.00),
            ('BEZZ24', 'MONTELUKAST 10MG TABS 30S', 3, 5.50, 16.50),
            ('MSN001', 'MONTELUKAST 5MG TABS 30S', 3, 3.50, 10.50),
            ('PCD2097', 'METFORMIN 1G TABS 30S (RANOPHAGE)', 3, 4.49, 13.47),
            ('64121381', 'PREDNISOLONE (CAPS) 5MG TABLET', 1, 22.28, 22.28),
            ('VAR0485', 'MEFENAMIC ACID CAPS 250MG (PONSTAN) 20S', 2, 4.50, 9.00),
            ('VAR0600', 'PRAZOSIN 5MG (VARIPREX) TABS', 1, 19.49, 19.49),
            ('VAR0591', 'PRAZOSIN 1MG (VARIPREX) TABS', 1, 7.62, 7.62),
            ('13744', 'OLANZAPINE 5MG (OROZAPIN) TABLETS', 2, 6.60, 13.20),
            ('JUB007', 'OLANZAPINE 10MG TABS 30S', 2, 7.25, 14.50),
            ('3084438766391', 'RUPATADINE 10MG TABS', 1, 2.55, 2.55),
            ('10859', 'QUETIAPINE 25MG (QUETAMAC) TABS', 1, 12.00, 12.00),
            ('211565', 'PANTOPRAZOLE 20MG TABS [PANTOR] 30S', 1, 4.82, 4.82),
            ('APO0011', 'NAPROXEN (APO) 250MG TABS', 2, 6.83, 13.66),
            ('16003', 'NITROFURANTOIN 100MG CAPS 28S', 1, 12.50, 12.50),
            ('RIVAR', 'RIVAROXABAN 10MG [VAROXA]', 3, 13.00, 39.00),
            ('XATOR20', 'RIVAROXABAN 20MG 30S (VAROXA)', 3, 18.00, 54.00),
            ('12928', 'SOLIFENACIN 10MG (GOAB) TABLETS', 1, 11.00, 11.00),
            ('MEDS272', 'SERTRALINE 50MG TABS 50S', 1, 9.57, 9.57),
            ('MULL0580', 'SULPIRIDE 200MG (DEVODIL) TABLETS', 1, 26.50, 26.50),
            ('ALDA', 'SPIRONOLACTONE ALDACTONE 25MG', 3, 6.60, 19.80),
            ('PCD0420', 'SODIUM VALPROATE 200MG (TORRENT) TABS', 2, 13.66, 27.32),
            ('14250039C', 'TRIOLMESAR (40MG/ 12.5MG/ 10MG)', 2, 13.75, 27.50),
            ('11695', 'TAMSULOSIN (CONTIFLO) 0.4MG TABS 10S', 2, 3.17, 6.34),
            ('12956', 'AMLOTEL 10/40MG (INNORVATA) TABLETS', 1, 12.30, 12.30),
            ('12775', 'AMLOTEL 5/40MG (INNORVATA) TABLETS', 1, 8.84, 8.84),
            ('TEL40/12', 'TELMISARTAN/HCT 40/12.5 30S', 1, 5.79, 5.79),
            ('ATL', 'AMLOTEL 5/80MG (INNORVATA) TABLETS', 1, 14.50, 14.50),
            ('14877', 'TELMISARTAN 80MG (CARDIZ) TABLETS', 2, 6.37, 12.74),
            ('15963', 'DOMADOL PLUS TABLETS', 1, 9.12, 9.12),
            ('PCD02345889', 'TADALAFIL TADANOX 20MG TAB', 1, 16.00, 16.00),
            ('13224', 'TRANEXAMIC (PAUSE 500) TABLETS 30S', 2, 15.00, 30.00),
            ('YGX54455', 'TADALAFIL 10MG (MEGALIS)', 4, 4.00, 16.00),
            ('90465', 'GALVUS 50MG (VILDAGLIPTIN) TAB', 1, 13.09, 13.09),
            ('PCD004', 'GALVUS MET 50/1000MG TABS 30S', 1, 16.06, 16.06),
            ('10529', 'VALSARTAN 160MG TABS 30S', 1, 20.40, 20.40),
            ('14293', 'AMUCO 200EFF TABS 20S', 3, 7.00, 21.00),
            ('15294', 'AMUCO 600 10S', 3, 10.00, 30.00),
            ('13667', 'ITRACONAZOLE 100MG (ITRAZOLE) CAPSULES', 1, 42.50, 42.50),
            ('IPC027', 'AMOXYCLAV 250MG DISP (RAPICLAV)', 3, 6.00, 18.00),
            ('132490000', 'AZITHROMYCIN 500MG (ZEE)', 10, 1.87, 18.70),
            ('PFIZ0350', 'ZITHROMAX 500MG TABS 3S', 5, 4.80, 24.00),
            ('63965917', 'CEFUROXIME 250 MG 10S CEROXIM', 3, 3.50, 10.50),
            ('78435630', 'CEFUROXIME 500MG TABLET 10S (CEROXIM)', 3, 4.96, 14.88),
            ('1065', 'ACYCLOVIR 200MG 100S (APOTEX)', 2, 11.50, 23.00),
            ('VAR0265', 'CLINDAMYCIN (VAR) 150MG CAPSULES 100S', 6, 25.50, 153.00),
            ('120671', 'FML EYE DROPS 5ML FLOUROMETHALONE', 2, 17.60, 35.20),
            ('31717813', 'AVACORT 400/12MCG INHALER', 4, 19.00, 76.00),
            ('79975853', 'AVACORT 100/6 120 INHALER', 2, 23.80, 47.60),
            ('74078211', 'SEROCORT 250/50 INHALER', 1, 9.30, 9.30),
            ('PCD0240', 'FLOMIST NASAL SPRAY', 2, 7.40, 14.80),
            ('PMC1060', 'VENTEZE COMPLETE INHALER', 2, 2.10, 4.20),
            ('1388', 'CEFTRIAXONE INJ 1G (UTRIXONE)', 10, 2.00, 20.00),
            ('SW1', 'PHENYTOIN 250MG INJ COSPHARM', 1, 25.00, 25.00),
            ('FRES0003', 'FRUSEMIDE 20MG/2ML INJ 10S', 1, 2.75, 2.75),
            ('13642', 'SODIUM CHLORIDE 200ML', 3, 1.00, 3.00),
            ('136423', 'SODIUM CHLORIDE 0.9% 1000ML', 2, 1.65, 3.30),
            ('1196', 'LIGNOCAINE (LICAINE) 2% INJ 20MLS', 3, 3.24, 9.72),
            ('6091', 'HYDROCORTISONE INJ 100MG', 10, 1.05, 10.50),
            ('DEXA001', 'DEXAMETHASONE 4MG/2ML INJECTION', 1, 1.04, 1.04),
            ('PCD0194', 'DICLOFENAC (25MG/ML) INJECTION 3ML', 10, 0.25, 2.50),
            ('7206', 'DEXTROSE 50% 50ML', 3, 2.82, 8.46),
            ('1281', 'METRONIDAZOLE INJ 5MG/ML 100ML', 10, 0.60, 6.00),
            ('13325', 'DICLOFENAC EYE DROPS', 3, 1.00, 3.00),
            ('15373', 'PREDNISOLONE EYE DROPS', 2, 3.50, 7.00),
            ('23766191', 'OFLOXACIN OPTHALMIC EYE DROPS', 1, 0.00, 0.00),
            ('11305', 'METFORMIN (GLUSIS) ER 1000MG TABS 30S', 2, 3.50, 7.00),
            ('16897696', 'METFORMIN (VIAPHAGE) 500MG TABLETS', 2, 36.85, 73.70),
            ('MFXR', 'METFORMIN 1000MG TABS (DIAMET XR)', 2, 4.25, 8.50),
            ('11523', 'LEVETIRACETAM 500MG (TORLEVA) TABS', 3, 13.88, 41.64),
            ('HET0028', 'LETROZOLE (LETERO) 2.5MG TABS 30S', 2, 18.00, 36.00),
            ('CARBLEVO100/25', 'LEVODOPA/CARBIDOPA 100/25MG TABLETS (CP)', 1, 15.00, 15.00),
            ('PCD0320', 'LOSARTAN 25MG TABS 30S (PRESARTAN)', 3, 1.81, 5.43),
            ('PCD0330', 'LOSARTAN 50MG TABS 30S (PRESARTAN)', 2, 2.18, 4.36),
            ('1626', 'LOSARTAN (PRESARTAN) 100MG TABS', 3, 3.50, 10.50),
            ('13148', 'LOSARTAN (VALOSAR) 100MG', 2, 3.20, 6.40),
            ('1193', 'LANSOPRAZOLE 30MG (LAN-30) CAPSULES', 2, 5.50, 11.00),
            ('BEZZ06', 'INDAPAMIDE SR 1.5MG (LORVAS) TABS', 2, 7.28, 14.56),
            ('SKY0490', 'ISOSORBIDE DINITRATE (APG) 10MG TABS 100S', 1, 4.31, 4.31),
            ('UY678', 'FLUOXETINE (DAWNEX) 20MG CAPS', 1, 5.41, 5.41),
            ('50058', 'GABAPENTIN 100MG CAPS [AVAGABA]', 2, 12.00, 24.00),
            ('32581787', 'GABAPENTIN 300MG (AVAGABA) CAPSULES', 1, 28.15, 28.15),
            ('IPC8012', 'GLICLAZIDE (GLYCINORM) 80MG TABS 100S', 2, 9.20, 18.40),
            ('59575626', 'GLIMEPIRIDE 2MG (GLIMISON) TABLETS', 4, 7.00, 28.00),
            ('91831263', 'BLOCPAIN 100/500MG TABLETS 10S', 3, 1.42, 4.26),
            ('GHS2010', 'ROSUVASTATIN (LDNIL) 20MG TABS 30S', 4, 6.07, 24.28),
            ('15018', 'ROSUVASTATIN 10MG (LDNIL) TABS', 1, 3.51, 3.51),
            ('12789', 'REFPAIN (ACECLOFENAC/PARACETAMOL) 100/500MG', 3, 4.50, 13.50),
            ('1303', 'POTASSIUM CHLORIDE ER 600MG TABS', 1, 7.00, 7.00),
            ('PCD0215', 'PHENYTOIN 100MG (EPANUITIN) CAPS', 1, 7.00, 7.00),
            ('MSN165', 'PREGABALIN TABS 165MG EPIBALIN', 1, 14.56, 14.56),
            ('MSN038', 'PREGABALIN 82.5MG [EPIBALIN] TABLETS', 1, 11.00, 11.00),
            ('11791', 'PREGABALIN 50MG (EPIBALIN) CAPSULES', 2, 4.31, 8.62),
            ('12788', 'PREGABALIN 75MG (CP) CAPSULES', 4, 3.19, 12.76),
            ('AVAK0080', 'MAXITROL 1% EYE DROPS', 3, 7.34, 22.02),
            ('AVAK0075', 'MAXIDEX 1% EYE DROPS', 3, 8.84, 26.52),
        ],
    },
    {
        "reference": "CRN0002393",
        "their_invoice": "CRN0002393",
        "from_branch": "CX-CEN",
        "from_branch_name": "CARE EXPRESS CENTRAL",
        "to_branch": "CX-KWE",
        "dated": "2026-12-19",
        "their_assistant": "RACHEAL MHLANGA",
        "printed_total": 18.00,
        "printed_items": 2.0,
        "lines": [
            ("UK005", "PREGNANCY TEST KIT (CLEAR BLUE DIGITAL)", 2, 9.00, 18.00),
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

    # ---- settled after the pharmacy checked by hand and found gaps -------
    #
    # Each of these was reported as "not in the app". None of them was a
    # transcription error: they are a clipped stock code, an O typed for a
    # zero, and a line the matcher would not take because two rows carry
    # a similar name. Settled here so the reason travels with the decision.

    # The code on the page IS this product's code. The catalogue spells the
    # size with a letter O - "SILVER SULFADIAZINE 2OG" - so no name rule
    # could ever reach it, and the code is the only honest way in.
    ("CRN0000247", "1212121"): (18478, "SILVER SULFADIAZINE 2OG - the code "
                                       "matches exactly; the catalogue "
                                       "spells 20G with a letter O"),
    # Clipped at the page edge: 654554 printed as 554 on one line and 54554
    # on another. Only one MEDI-FLU carries a code ending either way.
    ("IBT621", "554"): (9122, "MEDI-FLU TABS 8S code 654554 - the page "
                              "clipped the code to its last three digits"),
    ("IBT621", "54554"): (9122, "MEDI-FLU TABS 8S code 654554 - the same "
                                "code clipped to five digits"),
    # Clipped the same way: 12198, printed as 98. The IBT617 line for the
    # same gloves carried the whole code and matched this row.
    ("IBT621", "98"): (13249, "LATEX GLOVES code 12198 - the page clipped "
                              "the code; IBT617 booked the same gloves here"),
    # THE NAME DECIDES THIS ONE, NOT THE CODE. Clipping 12832 to 2832 points
    # at the 100S pack, and the line says 28S in plain words. IBT618 booked
    # the same medicine on this row from a code that was not clipped.
    ("CRN0000246", "2832"): (17926, "NITROFURANTOIN PR 100MG CAPS 28S - the "
                                    "line says 28S and this is the 28s; the "
                                    "clipped code would point at the 100s"),
    # Exact code match, and the only pregnancy test carrying UK005.
    ("CRN0002393", "UK005"): (17162, "PREGNANCY TEST KIT (CLEAR BLUE "
                                     "DIGITAL) - the code matches exactly"),
}

#: Lines whose product the catalogue does not hold AT ALL, created from the
#: page itself.
#:
#: A branch does not transfer a medicine that does not exist. Where no row
#: in 17,798 answers to the code OR the name, the catalogue is short of a
#: line, and refusing the stock leaves a shelf holding goods the system has
#: no word for. Each is created with the page's own code, description, pack
#: size and cost, and nothing is invented beyond them - no selling price,
#: because these pages do not carry one for these lines.
MAKE = {
    ("CRN0000247", "10660"): ("KETOCONAZOLE CREAM 15G", "10660", 1,
                              "ours is the 30G; 15G is a different pack"),
    ("CRN0000247", "4833"): ("PARAFFIN STERILE GAUZE 10X10CM 10S", "4833", 10,
                             "we hold 1S and 36S, not the 10s"),
    ("IBT618", "93224123"): ("BISOPROLOL 5MG TABS (BILOCOR)", "93224123", 30,
                             "no BILOCOR anywhere in the catalogue"),
    ("IBT618", "23766191"): ("OFLOXACIN OPTHALMIC EYE DROPS", "23766191", 1,
                             "no ofloxacin eye drop at all; we hold "
                             "ciprofloxacin and levofloxacin"),
    ("CRN0002399", "93028748"): ("PYROSEAL IBS 100S", "93028748", 100,
                                 "ours are the 20s; this is the 100s"),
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
