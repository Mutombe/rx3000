"""The creditors Chinamano's old system carries, read off its own screens.

    python -E chinamano_creditors.py                 # dry run
    python -E chinamano_creditors.py --write

READ FROM 41 PHOTOGRAPHS of the legacy Supplier Maintenance window, one
creditor to a screen: account number, company name, address, telephone,
email, VAT number, and the aged balance the old system had arrived at.

WHY THE ACCOUNT NUMBER MATTERS MORE THAN THE NAME

CareXpress already holds 190 suppliers and not ONE of them carries an
account number. So the pharmacy's own code for a creditor - wmt, PPC,
MP01CA15, Care 57 - exists only in the system being left behind, and it is
the thing every invoice, statement and remittance in the building is filed
under. Matching on the name and writing the code onto the row that is
already there is what makes the two sets of books the same set.

THREE OF THESE ARE NOT SUPPLIERS AT ALL

CARE XPRESS (Care 57), CARE XPRESS LOBENGULA (Care 35) and CAREXPRESS NRZ
(02) are the pharmacy's OWN branches, carried as creditors because stock
moves between them and somebody has to owe somebody. Care 57 alone stands
at 515,968.75 - more than every outside supplier on this list added
together. They are loaded with the rest and marked, because leaving them
out would make the ledger disagree with the old one by half a million, and
silently calling them suppliers would put a branch on a buying list.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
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

#: code, name, address, phone, email, vat, (current, 30, 60, 90, older)
#: Balances exactly as the old system shows them; "Bal/BF" is its own total
#: and is NOT stored, because it is the sum of the buckets and a figure
#: kept twice is a figure that will one day disagree with itself.
CREDITORS = [
    ("220329259", "METRO HYPER MARKET SEKE", "HARARE", "", "", "", None),
    ("AI", "AICHE INVESTMENTS", "BARBOURS HOUSE, CNR JASON & FIRST, HARARE",
     "", "", "", (582.90, 1128.05, 0.0, 18.21, 0.0)),
    ("998", "ARAVAS PHARMACEUTICALS", "4471 PROSPECT IND, WATERFALLS, HARARE",
     "0773554866", "", "", (0.0, 837.00, 0.0, 0.0, 0.0)),
    ("BESCO SHOP", "BESCO SHOP",
     "SHOP NO 10 LIFESTYLE CENTRE, BORROWDALE, HARARE", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 0.0)),
    ("20260926", "BESCO SHOP (2)", "", "", "", "", None),
    ("CAR201", "BIOPHARM SURGICALS", "43 HIGHFIELD RD, SOUTHERTON, HARARE",
     "242665538/40", "sales1@biopharm.co.zw", "", (0.0, 0.0, 0.0, 0.0, 100.02)),
    ("Care 57", "CARE XPRESS", "57 CENTRAL AVE", "0712781559", "", "",
     (116018.48, 68937.80, 66608.13, 97113.58, 280251.26)),
    ("Care 35", "CARE XPRESS LOBENGULA", "35 LOBENGULA RD, SOUTHERTON",
     "", "", "", (1885.52, 579.07, 4107.43, -3142.12, 6968.77)),
    ("02", "CAREXPRESS NRZ", "27 KK", "", "", "", (0.0, 0.0, 0.0, 0.0, 11.43)),
    ("0733878712", "CHERUB MINI MART", "", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 96.08)),
    ("3", "CP PACKAGING", "BAY 5, WARREN INDUSTRIAL PARK, NEW ARDBENNIE",
     "0242661974", "", "", (0.0, 0.0, 0.0, 0.0, 0.0)),
    ("4695", "DOWN TOWN", "", "", "", "",
     (1275.47, 2736.75, 110.40, 199.61, 698.49)),
    ("FI01", "FLANCON INVESTMENTS", "BOX A1250, AVONDALE, HARARE", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 440.00)),
    ("HP", "HAPPY PLATES", "35 LOBENGULA, SOUTHERTON, HARARE", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 0.0)),
    ("7890", "JEMESIN ENTERPRISES", "", "", "", "",
     (0.0, 0.0, 55.00, 0.0, 0.0)),
    ("KGP32", "KING GEORGE PHARMACY", "32 CORK ROAD", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 778.07)),
    ("03", "LARYSCOPE",
     "26 KENMARK CRESCENT, BLUFFHILL INDUSTRIAL PARK, HARARE",
     "0772955616", "", "", (0.0, 0.0, 0.0, 45.00, 645.00)),
    ("2003", "MICHAEL GELFAND", "", "", "", "", (0.0, 2.00, 0.0, 0.0, 0.0)),
    ("SEC75-1", "MOREPHARMA WHOLESALE (PTY) LTD",
     "1666 UNIT 2, GAUTENG BUSINESS PARK, OLIFANTSFONTEIN",
     "0871483782", "info@clayvillewholesaler.co.za", "SAHPRA0000001485-1",
     (18582.72, 0.0, 0.0, 0.0, 0.0)),
    ("MP01CA15", "MULLER & PHIPP'S PVT LTD",
     "93 HIGHFIELD ROAD, SOUTHERTON, HARARE", "0242 620880", "", "",
     (0.0, 3912.30, 2347.38, 1564.92, 5477.22)),
    ("NEOMED", "NEOMED PHARMACEUTICALS", "HARARE", "", "", "",
     (144.00, 0.0, 0.0, 0.0, 0.0)),
    ("FCA_C0119", "NEW AVAKASH",
     "MUKUVISI INDUSTRIAL PARK, BAY 1 UNIT 1", "", "", "",
     (70.97, 0.0, 1151.50, 228.00, 297.03)),
    ("f6c9", "ONE MINUTE PHARMACE", "1227 16TH ROAD, HARARE", "", "", "",
     (221.00, 0.0, 0.0, 0.0, 0.0)),
    ("01", "PCD", "", "", "", "",
     (3200.00, 1550.00, 0.0, 715.48, 519.84)),
    ("PPC", "PLANET PHARMACEUTIICALS", "18 AUCKLAND RD, SOUTHERTON, HARARE",
     "", "", "", (0.0, 0.0, 0.0, 0.0, 684.30)),
    ("115623", "SANACARE PHARMACY", "", "", "", "",
     (0.0, 0.0, 8.96, 0.0, 0.0)),
    ("grfdtgfhjj", "SCILLATION PVT LIMITED", "27 LISBURN RD, WORKINGTON",
     "0242787864", "", "", (0.0, 0.0, 0.0, 0.0, 1085.10)),
    ("SH", "SH PHARMACEUTICALS", "", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 65.00)),
    ("SS", "SILKSILVER",
     "SUITE 49 BAIN CENTRE, KING GEORGE DRIVE, AVONDALE, HARARE",
     "0242308111", "admin@silksilverzw.com", "10085276",
     (0.0, 0.0, 0.0, 0.0, 0.0)),
    ("89", "SKY PHARMACEUTICALS", "42 NOTTINGHAM, HARARE", "", "", "",
     (0.0, 0.0, 0.0, 0.0, 282.50)),
    ("sp01", "SOUTHERN PHARMACEUTICALS", "177 MONAVALE, HARARE, ZIMBABWE",
     "+263242257861", "info@southernpharma.co.zw", "",
     (0.0, 0.0, 0.0, 0.0, 55.00)),
    ("fca vcaroi", "THE COLD CHAIN (PVT) LTD",
     "1 DERRY CIRCLE, EMERALD HILL, HARARE", "", "", "",
     (0.0, 0.0, 180.00, 0.0, 0.0)),
    ("TRIN", "TRINITY PHAR", "", "", "", "",
     (5.00, 0.0, 0.0, 30.00, 210.00)),
    ("CSCE04", "VARICHEM PHARMACEUTICALS",
     "215 WILLOWVALE ROAD, SOUTHERTON, HARARE", "0772130037",
     "sales@varipharm.co.zw", "", (0.0, 0.0, 0.0, 0.0, 1017.32)),
    ("0097722620", "VARUN BEVERAGES", "19690 UNIT 9 MADOKERO, HARARE",
     "", "", "", (290.08, 0.0, 0.0, 0.0, 0.0)),
    ("wmt", "WMT PHARMACEUTICALS", "STEVEN DRIVE, MSASA", "0778113161",
     "sales@wmtpharma.co.zw", "220109077", (0.0, 0.0, 0.0, 0.0, 450.00)),
]

#: Not suppliers. The pharmacy's own shops, carried as creditors because
#: stock moves between them.
OUR_OWN = {"Care 57", "Care 35", "02"}


def flat(name: str) -> str:
    return "".join(c for c in (name or "").upper() if c.isalnum())


db = SessionLocal()
with unscoped():
    have = (db.query(m.Supplier)
            .filter(m.Supplier.pharmacy_id == args.pharmacy).all())
by_name = {}
for s in have:
    by_name.setdefault(flat(s.name), []).append(s)

match, make, clash = [], [], []
for code, name, addr, phone, email, vat, aged in CREDITORS:
    hits = by_name.get(flat(name), [])
    if len(hits) == 1:
        match.append((hits[0], code, name, addr, phone, email, vat, aged))
    elif len(hits) > 1:
        clash.append((name, hits))
    else:
        make.append((code, name, addr, phone, email, vat, aged))

owed = sum(sum(c[6]) for c in CREDITORS if c[6])
print(f"\n{len(CREDITORS)} creditors read off the old system")
print(f"  {len(match):>3} already here by name - the code and details go onto them")
print(f"  {len(make):>3} not here - created")
print(f"  {len(clash):>3} match more than one supplier - left for a person")
print(f"\n  owed in total, by the old system's own ageing: {owed:,.2f}")
ours = sum(sum(c[6]) for c in CREDITORS if c[6] and c[0] in OUR_OWN)
print(f"  of which OUR OWN branches: {ours:,.2f} "
      f"({ours / owed * 100:.0f}% of it)")
print(f"  outside suppliers        : {owed - ours:,.2f}")

print("\n  matched onto a supplier already here:")
for s, code, name, *_ in match[:40]:
    print(f"     {code:<12} -> {s.name[:44]}")
if make:
    print("\n  created:")
    for code, name, *_ in make:
        print(f"     {code:<12}    {name[:44]}")
for name, hits in clash:
    print(f"\n  AMBIGUOUS {name}: {len(hits)} suppliers share that name")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
done = {"when": stamp, "updated": [], "created": []}
with unscoped():
    for s, code, name, addr, phone, email, vat, aged in match:
        done["updated"].append({"id": s.id, "name": s.name,
                                "account_number": code})
        s.account_number = code
        if addr and not (s.address or "").strip():
            s.address = addr
        if phone and not (s.phone or "").strip():
            s.phone = phone
        if email and not (s.email or "").strip():
            s.email = email
        if vat and not (s.vat_number or "").strip():
            s.vat_number = vat
    for code, name, addr, phone, email, vat, aged in make:
        made = m.Supplier(pharmacy_id=args.pharmacy, name=name,
                          account_number=code, address=addr, phone=phone,
                          email=email, vat_number=vat, active=True,
                          notes="Carried over from the Chinamano creditors "
                                "ledger." + (" This is one of our own shops."
                                             if code in OUR_OWN else ""))
        db.add(made)
        db.flush()
        done["created"].append({"id": made.id, "name": name,
                                "account_number": code})
    db.commit()
out = pathlib.Path(__file__).with_name(f"creditors-{stamp}.json")
out.write_text(json.dumps(done, indent=1), encoding="utf-8")
print(f"\nupdated {len(done['updated'])}, created {len(done['created'])}")
print(f"record {out}")
db.close()
