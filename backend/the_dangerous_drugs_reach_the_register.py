"""Every Dangerous Drug carries schedule 6, so it has a register page.

    python -E the_dangerous_drugs_reach_the_register.py            # dry run
    python -E the_dangerous_drugs_reach_the_register.py --write
    python -E the_dangerous_drugs_reach_the_register.py --undo <file.json>

TWO REGISTERS, NOT ONE, AND THEY ARE DIFFERENT LAWS

`register_router.DANGEROUS_DRUGS = 6` already says it: schedule 6 is DD,
the Dangerous Drugs Act [Chapter 15:02], the bound book with a page per
drug. Schedule 5 is PP10, the Tenth Schedule - also a statutory record and
a DIFFERENT one. A product carries one schedule, so a drug is in one book.

WHAT THE ACT ACTUALLY LISTS, read from the Act and not from memory

Part I of its Schedule is opiates and a short related list: morphine,
pethidine, fentanyl, sufentanil, methadone, oxycodone, oxymorphone,
hydromorphone, hydrocodone, levorphanol, tilidine, thebaine, dronabinol,
dextropropoxyphene, diphenoxylate, ethylmorphine, opium and opiates,
ecgonine and cocaine - and, by paragraph 2(d), ALL PREPARATIONS AND
MIXTURES of them. It also names METHYLPHENIDATE AND THE DERIVATIVES
THEREOF.

WHAT IT DOES NOT LIST, and this is the half that matters most here:
diazepam, lorazepam, alprazolam, clonazepam, midazolam, zolpidem,
zopiclone, eszopiclone, pregabalin, tramadol, ketamine, phenobarbitone,
buprenorphine. Not one of them is in this Act. They are controlled under
the Medicines and Allied Substances Control Act, which is the PP10 book,
and putting them in the DD register is how a pregabalin hand-over came to
sit in what a pharmacist calls the DD register.

CODEINE IS NOT DECIDED HERE. Plain codeine is absent from the Schedule;
section 10(3) lets the Minister apply Part IV to methylmorphine (codeine)
and ethylmorphine by statutory instrument. Whether co-codamol is a DD
therefore turns on an SI this script has not got, and CareXpress holds
about 15,000 units of codeine combinations. That is a question for a
pharmacist and a copy of the instrument, not for a parser.

WORD BOUNDARIES, ALWAYS. OPIUM is inside IPRATROPIUM and inside thirteen
bottles of YSL perfume; a substring match reported all fourteen as
dangerous drugs. It is the same trap as EYE inside EYESHADOW.

IT ONLY RAISES INTO THE REGISTER, never out of it. Lowering a schedule
removes a substance from a book somebody is legally required to keep.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import re
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", default="")
args = parser.parse_args()


def _target() -> str:
    for line in pathlib.Path(__file__).with_name(".env").read_text(
            encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

DANGEROUS_DRUGS = 6

#: Part I of the Schedule, with the brand names this catalogue writes.
ACT_PART_I = {
    "morphine": r"\bMORPHINE\b",
    "pethidine": r"\bPETHIDINE\b",
    "fentanyl": r"\bFENTANYL\b|\bSUFENTANIL\b",
    "methadone": r"\bMETHADONE\b",
    "oxycodone": r"\bOXYCODONE\b|\bOXYNORM\b|\bOXYCONTIN\b|\bTARGIN\b",
    "oxymorphone": r"\bOXYMORPHONE\b",
    "hydromorphone": r"\bHYDROMORPHONE\b|\bDILAUDID\b",
    "hydrocodone": r"\bHYDROCODONE\b",
    "levorphanol": r"\bLEVORPHANOL\b",
    "methylphenidate": r"\bMETHYLPHENIDATE\b|\bRITALIN\b|\bCONCERTA\b",
    "dextropropoxyphene": r"\bDEXTROPROPOXYPHENE\b|\bDOLOXENE\b",
    "diphenoxylate": r"\bDIPHENOXYLATE\b|\bLOMOTIL\b",
    "difenoxin": r"\bDIFENOXIN\b",
    "tilidine": r"\bTILIDINE\b|\bVALORON\b",
    "thebaine": r"\bTHEBAINE\b|\bTHEBACON\b",
    "dronabinol": r"\bDRONABINOL\b",
    "ethylmorphine": r"\bETHYLMORPHINE\b",
    # CODEINE, BY DECISION OF THE PHARMACY, 12 December 2026.
    #
    # Plain codeine is absent from the Schedule; section 10(3) lets the
    # Minister apply Part IV to methylmorphine and ethylmorphine by
    # statutory instrument. Asked, and answered: codeine is registered
    # as a dangerous drug here. Paragraph 2(d) then carries every
    # preparation and mixture of it, which is what the combination
    # analgesics below are - each one is codeine with paracetamol,
    # ibuprofen or doxylamine beside it.
    "codeine": (r"\bCODEIN\w*\b|\bCO-?CODAMOL\b|\bPARACODEINE\b|\bGIGAPYN\b"
                r"|\bPARCODIN\b|\bSTOPAYNE\b|\bBETAPYN\b|\bADCO-?DOL\b"
                r"|\bMYPRODOL\b|\bGOLDGESIC\b|\bLINCTOPENT\b"),
    "opium": r"\bOPIUM\b|\bPAREGORIC\b",
    "cocaine": r"\bCOCAINE\b|\bECGONINE\b",
    "dextromoramide": r"\bDEXTROMORAMIDE\b|\bPALFIUM\b",
    "piritramide": r"\bPIRITRAMIDE\b",
    "phenoperidine": r"\bPHENOPERIDINE\b",
}
#: A bottle of scent is not a dangerous drug.
NOT_A_MEDICINE = re.compile(
    r"\bYSL\b|\bEDP\b|\bEDT\b|\bDEO\b|POUR HOMME|POUR FEMME|BLACK OPIUM"
    r"|\bPERFUME\b|\bCOLOGNE\b|\bBODY SPRAY\b")


def act_substance(name: str) -> str:
    up = (name or "").upper()
    if NOT_A_MEDICINE.search(up):
        return ""
    for mol, rx in ACT_PART_I.items():
        if re.search(rx, up):
            return mol
    return ""


if args.undo:
    done = json.loads(pathlib.Path(args.undo).read_text(encoding="utf-8"))
    db = SessionLocal()
    with unscoped():
        back = 0
        for row in done["changed"]:
            p = db.get(m.Product, row["id"])
            if p is not None and (p.schedule or 0) == row["now"]:
                p.schedule = row["was"]
                back += 1
        db.commit()
    print(f"put back {back} schedule(s)")
    db.close()
    raise SystemExit(0)

db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())

missing, already, strangers = [], [], []
for p in products:
    mol = act_substance(p.name)
    if mol and (p.schedule or 0) != DANGEROUS_DRUGS:
        missing.append((p, mol))
    elif mol:
        already.append((p, mol))
    elif (p.schedule or 0) == DANGEROUS_DRUGS:
        strangers.append(p)

print(f"\n{len(already) + len(missing)} product(s) name a Part I substance")
print(f"  {len(already):>4} already at S6, with a register page")
print(f"  {len(missing):>4} {'would move' if not args.write else 'moving'} "
      f"into the register")
for p, mol in sorted(missing, key=lambda r: -(r[0].quantity_on_hand or 0)):
    print(f"      S{p.schedule or 0} -> S6   qty {p.quantity_on_hand or 0:>6,}  "
          f"{mol:<18} {p.stock_code:<12} {p.name[:42]}")
if strangers:
    print(f"\n  {len(strangers)} at S6 that this does not recognise as a Part I "
          f"substance - NOT lowered, because taking a drug out of the register "
          f"is the one direction that destroys a required record:")
    for p in strangers:
        print(f"      {p.stock_code:<12} {p.name[:50]}")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
done = {"when": stamp, "act": "Dangerous Drugs Act [Chapter 15:02], Schedule "
        "Part I", "changed": []}
with unscoped():
    for p, mol in missing:
        done["changed"].append({"id": p.id, "stock_code": p.stock_code,
                                "name": p.name, "was": p.schedule or 0,
                                "now": DANGEROUS_DRUGS, "substance": mol})
        p.schedule = DANGEROUS_DRUGS
    db.commit()
out = pathlib.Path(__file__).with_name(f"dd-schedule-{stamp}.json")
out.write_text(json.dumps(done, indent=1), encoding="utf-8")
print(f"\nmoved {len(done['changed'])} into the DD register; undo with")
print(f"  python -E the_dangerous_drugs_reach_the_register.py --undo \"{out}\"")
db.close()
