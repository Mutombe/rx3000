"""Put each fund link on the scheme row that actually holds the patients.

WHAT WENT WRONG, WHICH IS NOT WHAT IT LOOKED LIKE.

Every dispensing at CareXpress said the scheme had no NH263 fund code and the
claim had been worked out in-house. It was true, and the obvious reading of it
was wrong: not one fund code is missing or incorrect. All sixty-one ship in
`nexus_funders` and all sixty-one are correct on the funder rows.

The links are simply on the wrong scheme rows. The import left each society
split in two - a large `... Manual` row carrying every patient, and a small
`... Biometric` row carrying one to four patients AND the fund link:

    Cimas Usd Manual      1,456 patients   no link
    Cimas Usd Biometric       2 patients   CIMUZW

AND THE SOFTWARE MADE IT UNFIXABLE BY HAND. `point_a_scheme_at_a_fund` refuses
to aim a second scheme at a fund already spoken for - "one fund answers for one
scheme" - which is right, and which means the 1,456-patient row can never take
CIMUZW while the 2-patient row holds it. So the counter said "ask the funder",
the funder answered correctly, the picker refused the answer, and the message
came back. A person could repeat that forever and never move.

WHAT THIS DOES. Per society: moves the patients off the small row onto the
large one, carries the biometric requirement with them because it is a fact
about the fund rather than about the row, moves the fund link across, and
leaves the emptied row in place - claims point at it, and history is not
something to tidy away.

Then it makes the links the funders themselves named for the societies that
had no link anywhere.

NOTHING IS GUESSED. Every fund below was either already linked by somebody at
this pharmacy, or named by that funder's own platform in answer to a
funder-code-only member lookup. The currency is checked against the register
before anything is written, because a claim in the wrong currency is settled to
the wrong account and found a month later on a remittance.

    python move_the_fund_links.py             # say what would happen
    python move_the_fund_links.py --apply     # do it, in one transaction
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

#: (row holding the link and a few patients, row holding everybody).
#: Matched on a case-insensitive prefix so a name that is longer on the row
#: than it is here still resolves, and an ambiguous prefix stops the run.
SWAPS = [
    ("Cimas Usd Biometric",      "Cimas Usd Manual"),
    ("Fmh Gold Usd Biometric",   "Fmh Usd Manual"),
    ("Alliance Multimed, Select Usd", "Alliance Usd Manual"),
    ("Fbc Usd Biometric",        "Fbc Usd Manual"),
    ("Northern Usd Biometric",   "Northern Usd Manual"),
    # Found by `funds_remote --apply` refusing to link: Cimas MAIN was spoken
    # for by a one-patient row while twelve waited on it. The same shape as
    # the five above, and the reason that refusal is worth reading rather
    # than retrying.
    ("Cimas Main Biometric",     "Cimas Zwl Manual"),
]

#: (scheme, the fund its funder named). Societies with no link anywhere.
FRESH = [
    ("Cellmed Usd Manual",    "CLDPZW"),
    ("Flimas Manual",         "FLMSZW"),
    ("Bonvie Usd Manual",     "BPLUZW"),
    ("Generation Health Usd", "GLITZW"),
    ("Maisha Health Manual",  "MSHMZW"),
    ("Cellmed Zwl Manual",    "CZGMZW"),
]

#: (patients on this scheme, belong on this one). Where the member's fund is
#: real but the row they sit on could never reach it - the register has no
#: plain USD First Mutual fund, and the ZWG row already holds FMHZW.
REHOME = [
    ("First Mutual Health", "First Mutual Health ZWG"),
    # The generic society rows. Somebody picking "CIMAS Medical Aid" from a
    # dropdown lands on a row that reaches nobody, while the row holding 1,456
    # Cimas members claims perfectly well - and `_unrouted` already tells the
    # pharmacist, patient by patient, to move them across. Doing it once beats
    # doing it at a counter with somebody waiting.
    ("CIMAS Medical Aid", "Cimas Usd Manual"),
    ("Alliance Health", "Alliance Usd Manual"),
]


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


parser = argparse.ArgumentParser()
parser.add_argument("--apply", action="store_true")
args = parser.parse_args()
os.environ["DATABASE_URL"] = _target()

from sqlalchemy import func                                   # noqa: E402
from app import models as m, nexus_funders as nf              # noqa: E402
from app.database import job_session                          # noqa: E402
from app.tenancy import unscoped                              # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print("MODE:   " + ("APPLY - this writes" if args.apply
                    else "dry run - nothing will be written"))
print()

db = job_session()
trouble = []
with unscoped():
    aids = db.query(m.MedicalAid).all()
    heads = dict(db.query(m.Patient.medical_aid_id, func.count(m.Patient.id))
                 .filter(m.Patient.medical_aid_number != "")
                 .group_by(m.Patient.medical_aid_id).all())

    def find(prefix):
        want = prefix.strip().lower()
        # AN EXACT NAME BEATS A PREFIX, because several of these names are
        # prefixes of each other - "Generation Health Usd" is the whole name
        # of one row and the start of another, and "First Mutual Health" of
        # two. Without this the pair that most needs separating is the pair
        # this refuses to act on.
        exact = [a for a in aids if a.name.strip().lower() == want]
        if len(exact) == 1:
            return exact[0]
        hit = [a for a in aids if a.name.strip().lower().startswith(want)]
        if len(hit) != 1:
            trouble.append(f"{prefix!r} matched {len(hit)} scheme(s)")
            return None
        return hit[0]

    def funder_on(scheme_id):
        return (db.query(m.Funder)
                  .filter(m.Funder.medical_aid_id == scheme_id).first())

    print("MOVING A LINK ONTO THE ROW WITH THE PATIENTS\n")
    for small_name, big_name in SWAPS:
        small, big = find(small_name), find(big_name)
        if small is None or big is None:
            continue
        link = funder_on(small.id)
        if link is None:
            print(f"  {big.name}: {small.name} holds no link; nothing to move")
            continue
        if funder_on(big.id) is not None:
            print(f"  {big.name}: already linked; left alone")
            continue

        fund = nf.by_fund_code(link.switch_fund_code or "")
        theirs = (fund or {}).get("currency", "").upper()
        ours = (big.currency_code or "").upper()
        if ours and theirs and ours != theirs:
            trouble.append(f"{big.name} is {ours}, {link.name} claims in {theirs}")
            print(f"  {big.name}: REFUSED - {ours} row, {theirs} fund")
            continue

        n = int(heads.get(small.id) or 0)
        print(f"  {big.name}  <-  {link.switch_fund_code} ({link.name})")
        print(f"      {int(heads.get(big.id) or 0):>6,} patient(s) here gain a route")
        if n:
            print(f"      {n:>6,} patient(s) move off {small.name}")
        if small.biometric_required and not big.biometric_required:
            print(f"      and the biometric requirement comes with the fund")
        if args.apply:
            (db.query(m.Patient)
               .filter(m.Patient.medical_aid_id == small.id)
               .update({m.Patient.medical_aid_id: big.id},
                       synchronize_session=False))
            if small.biometric_required:
                big.biometric_required = True
            if not ours and theirs:
                big.currency_code = theirs
            # The emptied row keeps its history and loses its claim on the
            # fund; the fund is a thing one scheme may hold at a time.
            link.medical_aid_id = big.id
            big.scheme_code = (fund or {}).get("submission_code") or big.scheme_code
            db.flush()

    print("\nLINKING WHAT THE FUNDERS THEMSELVES NAMED\n")
    for scheme_name, code in FRESH:
        scheme = find(scheme_name)
        if scheme is None:
            continue
        if funder_on(scheme.id) is not None:
            print(f"  {scheme.name}: already linked; left alone")
            continue
        fund = nf.by_fund_code(code)
        if fund is None:
            trouble.append(f"{code} is not a fund code in the register")
            continue
        row = (db.query(m.Funder)
                 .filter(func.upper(m.Funder.switch_fund_code) == code.upper())
                 .first())
        if row is None:
            trouble.append(f"no funder row carries {code}")
            continue
        if row.medical_aid_id:
            other = next((a.name for a in aids if a.id == row.medical_aid_id), "?")
            trouble.append(f"{code} is already held by {other}")
            print(f"  {scheme.name}: REFUSED - {code} is held by {other}")
            continue
        ours = (scheme.currency_code or "").upper()
        theirs = (fund["currency"] or "").upper()
        if ours and theirs and ours != theirs:
            trouble.append(f"{scheme.name} is {ours}, {fund['name']} claims in {theirs}")
            print(f"  {scheme.name}: REFUSED - {ours} row, {theirs} fund")
            continue
        print(f"  {scheme.name}  <-  {code} ({fund['name']} [{fund['currency']}])"
              f"   {int(heads.get(scheme.id) or 0):,} patient(s)")
        if args.apply:
            row.medical_aid_id = scheme.id
            scheme.scheme_code = fund["submission_code"]
            if not ours:
                scheme.currency_code = theirs
            db.flush()

    print("\nPATIENTS ON A ROW THAT COULD NEVER REACH THEIR FUND\n")
    for from_name, to_name in REHOME:
        src, dst = find(from_name), find(to_name)
        if src is None or dst is None:
            continue
        n = int(heads.get(src.id) or 0)
        print(f"  {n:,} patient(s) move from {src.name} to {dst.name} "
              f"(which holds {(funder_on(dst.id) or type('x',(),{'switch_fund_code':'no'})).switch_fund_code})")
        # THE FINGERPRINT REQUIREMENT TRAVELS WITH THEM, and the first run of
        # this forgot it. `biometric_required` lives on the scheme, so moving
        # patients off a scheme that demands a print onto one that does not
        # silently stops asking for it - and the Pay & dispense panel simply
        # loses its "Take the print" button, which is how it was noticed.
        # Only two rows in the whole table carried the flag and this emptied
        # both, so the loss was total rather than partial.
        #
        # It is a fact about the funder, not about the row, so it is carried
        # the same way the swap branch above carries it.
        if src.biometric_required and not dst.biometric_required:
            print(f"      and the fingerprint requirement comes with them")
            if args.apply:
                dst.biometric_required = True
        if args.apply and n:
            (db.query(m.Patient)
               .filter(m.Patient.medical_aid_id == src.id)
               .update({m.Patient.medical_aid_id: dst.id},
                       synchronize_session=False))
            db.flush()

    if args.apply:
        db.commit()
        print("\nCommitted.")
        linked = {f.medical_aid_id for f in db.query(m.Funder).all() if f.medical_aid_id}
        can = (db.query(func.count(m.Patient.id))
                 .filter(m.Patient.pharmacy_id == 5,
                         m.Patient.medical_aid_number != "",
                         m.Patient.medical_aid_id.in_(linked)).scalar() or 0)
        all_ = (db.query(func.count(m.Patient.id))
                  .filter(m.Patient.pharmacy_id == 5,
                          m.Patient.medical_aid_number != "").scalar() or 0)
        print(f"{can:,} of {all_:,} insured patients at CareXpress can now route "
              f"a claim.")
    else:
        db.rollback()
        print("\nNothing was written. Re-run with --apply to do it.")

if trouble:
    print(f"\n{len(trouble)} thing(s) this would not do on its own:")
    for t in trouble:
        print(f"  - {t}")
db.close()
