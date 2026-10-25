"""Put each medical aid's own published code on the medicines, where it is sure.

Same contract as `find_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

    python scheme_codes_remote.py                 # what it would write
    python scheme_codes_remote.py --apply         # writes the certain ones
    python scheme_codes_remote.py --apply 5       # one pharmacy only

Dry by default. Nothing is written without --apply.

WHY THIS EXISTS, AND WHY IT IS NOT `code_catalogue_remote.py`

That one writes the medicine's own code, on the stated grounds that "the
national book's answer is one number for every funder". Bonvie disproved it on
25 October 2026. CLM261000037 came back "The following drug codes were not
found in the system: 20488. Please input the correct Bonvie codes and
resubmit", against AMOXYCILLIN 250MG CAPSULES. Bonvie publish 020079 for that
medicine. So do FBC, Cimas, Alliance, Cellmed, Generation and Maisha. First
Mutual and Flimas publish 020734. One code on the product is right for seven
funders and refused by two, and there is no number that is right for all nine.

So the code is written per (medical aid, medicine), which is what
`SchemeProductCode` has always been keyed on, through `scheme_codes.remember`
- the same call the dispensary's own correction field makes, so a code written
here and a code typed at the counter are the same kind of thing and say so.

ONLY `confirmed`, AND WHAT THAT COSTS

`code_proposals.CONFIRMED` means two independent routes agreed: the funder's
own list, reached from the medicine's NAME, landed on exactly the code this
pharmacy already holds once padded to six digits. The label's words and the
label's number arriving at the same place.

Nothing weaker is written here. The pairs that rest on name and dose alone are
counted and left, because a wrong code is worse than a missing one and does
not look worse: a blank is marked on the screen and fixed at the counter,
while a plausible wrong code reads as answered and comes back weeks later as
"drug codes were not found", by which time the medicine and the patient have
gone.

AND WHY THE FUNDER HAS TO BE NAMED WHEN ASKING

Read against the book whole, a pharmacy holding First Mutual's 020734 is
`confirmed` for Bonvie too - two routes agreeing on a code Bonvie does not
publish and will refuse. Asking each funder about their own list dropped the
confirmed count from 811 to 354. The 457 that went were all of that shape.
"""
import os
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = pathlib.Path(__file__).resolve().parent
for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
    if line.startswith("SEED_TARGET_URL="):
        os.environ["DATABASE_URL"] = line.split("=", 1)[1].strip()
        break
else:
    sys.exit("SEED_TARGET_URL is not in backend/.env")
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

from sqlalchemy import text                                      # noqa: E402

from datetime import datetime                                    # noqa: E402

from app import models as m                                      # noqa: E402
from app.database import job_session                             # noqa: E402
from app.models import SchemeProductCode                         # noqa: E402
from app.services import code_proposals as cp                    # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

#: Which word in a medical aid's name says whose code list it adjudicates on.
#:
#: SPELLED OUT RATHER THAN MATCHED LOOSELY. A scheme whose funder cannot be
#: named from its own row is reported as having no list, never guessed at: the
#: nine funders who published are the nine, and PSMAS, Nyaradzo, AHSS,
#: Northern and Masca are not among them.
WHOSE = (
    ("CIMAS", ("cimas",)),
    ("FIRST MUTUAL", ("fmh", "first mutual")),
    ("ALLIANCE", ("alliance",)),
    ("BONVIE", ("bonvie", "bonv")),
    ("FBC", ("fbc",)),
    ("FLIMAS", ("flimas", "fidelity")),
    ("GENERATION", ("generation",)),
    ("CELLMED", ("cellmed", "cmed")),
    ("MAISHA", ("maisha",)),
)

#: The source recorded against a code written from a published list.
SAID = "published list"


def write_them(db, *, pharmacy_id: int, medical_aid_id: int,
               codes: dict[int, str], source: str) -> int:
    """Keep a whole funder's codes in one transaction.

    DELIBERATELY NOT `scheme_codes.remember` IN A LOOP, and it writes exactly
    what that would. `remember` commits and refreshes per row because it is
    called from the counter, where one row is the whole of what happened. Here
    it is 1,319 rows across 34 schemes: against a hosted database that is
    2,600 round trips, and the first run of this script got through one funder
    of nine before it ran out of time, leaving the shelf coded for Cimas and
    nobody else. The fields set below are `remember`'s own, so a row written
    here and a row typed at the counter are the same row.
    """
    held = {row.product_id: row for row in
            db.query(SchemeProductCode)
            .filter(SchemeProductCode.medical_aid_id == medical_aid_id,
                    SchemeProductCode.product_id.in_(list(codes)))
            .all()} if codes else {}
    now = datetime.utcnow()
    for product_id, code in codes.items():
        row = held.get(product_id)
        if row is None:
            row = SchemeProductCode(medical_aid_id=medical_aid_id,
                                    product_id=product_id,
                                    pharmacy_id=pharmacy_id)
            db.add(row)
        row.code = (code or "").strip()[:24]
        row.source = source
        row.set_by_id = None
        row.updated_at = now
    db.commit()
    return len(codes)


def the_book_once(db) -> dict[str, tuple[dict, dict, dict]]:
    """Every funder's three lookups, built from ONE read of the book.

    WHY NOT `code_proposals.for_products` PER FUNDER, which is the obvious
    thing and what this did first. That call reads the book itself, twice -
    once for the equality keys and once for the subset index - so nine funders
    is eighteen passes over 15,039 rows across the wire. Two runs of this
    script were killed partway, both of them after Cimas and before the other
    eight, which is the worst state the table can be in: it looks populated
    and every other funder still reads a code it does not publish.

    So the rows come over once and the per-funder split is done here. The
    tiers themselves are still `code_proposals.for_one`, untouched - this
    moves the loading and not the deciding.
    """
    out: dict[str, tuple[dict, dict, dict]] = {
        funder: ({}, {}, {}) for funder, _ in WHOSE}
    rows = db.execute(text(
        "SELECT code, match_key, strengths, listed_by FROM drug_codes "
        " WHERE country = 'ZW' AND active IS NOT FALSE")).all()
    for code, key, strengths, lists in rows:
        if not key:
            continue
        dose = strengths or ""
        words = frozenset(key.split())
        for name in str(lists or "").split(","):
            name = name.strip().upper()
            if name not in out:
                continue
            by_both, by_name, index = out[name]
            by_both.setdefault((key, dose), set()).add(code)
            by_name.setdefault(key, set()).add(code)
            for word in words:
                index.setdefault(word, []).append((words, dose, code))
    print(f"the book read once: {len(rows):,} rows")
    for funder, _ in WHOSE:
        print(f"   {funder:<14} {len(out[funder][1]):>6,} distinct names")
    return out


def whose_list(name: str) -> str:
    """The funder whose published list this medical aid reads, or ""."""
    low = (name or "").lower()
    for funder, words in WHOSE:
        if any(word in low for word in words):
            return funder
    return ""


def dispensed_at(db, pharmacy_id: int) -> list:
    """The medicines this pharmacy has actually put over the counter.

    The catalogue is 16,590 items and most of them are front shop - crisps,
    water, sanitary pads, a BP check. A code is only worth anything on a
    medicine that leaves the shelf, and asking the book about a chocolate bar
    is how "DOVE COTTON BUDS" came out as "essentiale capsules".
    """
    ids = [row[0] for row in db.execute(text(
        "SELECT DISTINCT product_id FROM sale_items "
        " WHERE pharmacy_id = :p AND product_id IS NOT NULL"),
        {"p": pharmacy_id}).all()]
    if not ids:
        return []
    return db.query(m.Product).filter(m.Product.id.in_(ids)).all()


def main() -> int:
    apply = "--apply" in sys.argv
    only = next((int(a) for a in sys.argv[1:] if a.isdigit()), None)

    with job_session() as db:
        aids = db.execute(text(
            "SELECT id, name FROM medical_aids ORDER BY id")).mappings().all()
        mine: dict[str, list] = {}
        for aid in aids:
            funder = whose_list(aid["name"])
            if funder:
                mine.setdefault(funder, []).append(aid)
        nobody = [a for a in aids if not whose_list(a["name"])]

        shops = db.execute(text(
            "SELECT id, name FROM pharmacies ORDER BY id")).mappings().all()
        book = the_book_once(db)

        written = counted = 0
        for shop in shops:
            if only is not None and shop["id"] != only:
                continue
            set_current_pharmacy(shop["id"])
            products = dispensed_at(db, shop["id"])
            if not products:
                continue
            print("")
            print(f"pharmacy {shop['id']} - {(shop['name'] or '')[:34]:<34} "
                  f"{len(products):,} dispensed")

            for funder, rows in mine.items():
                by_both, by_name, index = book[funder]
                said = []
                for product in products:
                    guess = cp.for_one(product.name or "", by_both, by_name,
                                       (product.nappi_code or "").strip(),
                                       index)
                    said.append({"product_id": product.id,
                                 "name": product.name,
                                 "confidence": guess["confidence"],
                                 "codes": guess["codes"]})
                sure = [r for r in said if r["confidence"] == cp.CONFIRMED]
                near = [r for r in said
                        if r["confidence"] in (cp.NAME_AND_STRENGTH,
                                               cp.MOLECULE_AND_STRENGTH)]
                if not sure and not near:
                    continue
                counted += len(near)
                print(f"   {funder:<14} {len(sure):>4} certain, "
                      f"{len(near):>4} for a person, on "
                      f"{len(rows)} scheme(s)")
                if not apply:
                    continue
                codes = {r["product_id"]: r["codes"][0] for r in sure}
                for aid in rows:
                    written += write_them(
                        db, pharmacy_id=shop["id"],
                        medical_aid_id=aid["id"], codes=codes,
                        source=f"{funder} {SAID}")
                    print(f"      #{aid['id']:<4} "
                          f"{(aid['name'] or '')[:30]:<30} "
                          f"{len(codes):>4} written", flush=True)

        print("")
        print("medical aids with no published list at all: "
              + ", ".join(f"#{a['id']} {a['name']}" for a in nobody))
        print("")
        if apply:
            print(f"{written:,} scheme code(s) written.")
        else:
            print(f"nothing written. {counted:,} pair(s) rest on name and dose "
                  f"alone and are\nleft for a person either way. Pass --apply "
                  f"to write the certain ones.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
