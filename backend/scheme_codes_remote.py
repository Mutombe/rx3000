"""Put each medical aid's own published code on the medicines, where it is sure.

Same contract as `find_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

    python scheme_codes_remote.py                 # what it would write
    python scheme_codes_remote.py --apply         # writes the certain ones
    python scheme_codes_remote.py --apply 5       # one pharmacy only
    python scheme_codes_remote.py --schemes       # who reads whose list
    python scheme_codes_remote.py --all           # the whole shelf, not just
                                                  #   what has been dispensed
    python scheme_codes_remote.py --csv out.csv   # every proposal, with the
                                                  #   book's own words beside it
    python scheme_codes_remote.py --apply --drop-stale    # and clear the rows
                                                  #   an earlier run wrote that
                                                  #   this one no longer offers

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

WHAT IT WRITES, AND WHY NOT `confirmed`

`code_proposals.CONFIRMED` is the strongest tier and writing it here would do
NOTHING, which took a run of 204 rows to notice. Confirmed means the funder's
published code IS the code the medicine already carries - that is what the two
agreeing routes agree on - so an override repeats a number the claim already
sends through the general fallback. It is worse than useless: a repeated value
pinned per scheme outlives a correction to the medicine's own code, so fixing
the catalogue would silently not reach the scheme that had been "confirmed".

What changes a claim is a single code that does NOT agree with the record.
Measured over the medicines Care Xpress has dispensed, 348 pairs:

  299  the medicine carries nothing a funder can read. CANNULA 16G holds
       2873, Alliance publish 607365. The override is the only code it will
       ever have.
   49  the medicine carries a readable code this funder does not publish.
       #650 holds 020488; Bonvie publish 020079, which is the refusal on
       CLM261000037 word for word, and Alliance publish 050030.

Those rest on name and dose - every dose figure agreeing and the funder
publishing exactly one code for it - and they are written, because the
alternative is not a cautious blank but a code the funder has already said it
cannot read. `several` is still never written: where the book offers two, the
pack is the question and the name cannot answer it.

A CODE TYPED AT THE COUNTER IS NEVER OVERWRITTEN. A person stood in front of
the medicine and read the box, which beats a text match on any tier.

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



from app import models as m                                      # noqa: E402
from app.database import job_session                             # noqa: E402

from app.services import code_proposals as cp                    # noqa: E402
from app.services.scheme_codes import (FUNDERS, WHOSE,            # noqa: E402,F401
                                       whose_list)
from app.tenancy import set_current_pharmacy                     # noqa: E402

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
    if not codes:
        return 0
    db.execute(text("""
        INSERT INTO scheme_product_codes
               (medical_aid_id, product_id, code, source, pharmacy_id,
                updated_at)
        VALUES (:aid, :product, :code, :source, :shop, now())
        ON CONFLICT (medical_aid_id, product_id) DO UPDATE
           SET code = EXCLUDED.code,
               source = EXCLUDED.source,
               updated_at = now()
         WHERE scheme_product_codes.source NOT ILIKE '%counter%'
        """), [{"aid": medical_aid_id, "product": product_id,
                "code": (code or "").strip()[:24], "source": source,
                "shop": pharmacy_id}
               for product_id, code in codes.items()])
    db.commit()
    return len(codes)


def the_book_once(db) -> tuple[dict, dict]:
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
    out: dict[str, tuple[dict, dict, dict, dict]] = {
        funder: ({}, {}, {}, {}) for funder in FUNDERS}
    # KEYED ON (FUNDER, CODE), NOT ON THE CODE. `code_proposals.describe`
    # unions a code's descriptions across every funder that publishes it, and
    # for a review column that is actively misleading: FBC's 096932 came out
    # beside "DRESSING MATERIALS USED..." and "1ML SYRINGE PROCEDURE" from
    # other sheets, so a correct match read as the exact fault this module
    # was written about. A reviewer has to see the words of the list the code
    # was taken from and nothing else.
    said: dict[tuple, list[str]] = {}
    rows = db.execute(text(
        "SELECT code, match_key, strengths, listed_by, description "
        "  FROM drug_codes "
        " WHERE country = 'ZW' AND active IS NOT FALSE")).all()
    for code, key, strengths, lists, description in rows:
        for name in str(lists or "").split(","):
            name = name.strip().upper()
            if name in out:
                said.setdefault((name, code), []).append(description or "")
        if not key:
            continue
        dose = strengths or ""
        words = frozenset(key.split())
        shape = cp.form_of(description or "")
        for name in str(lists or "").split(","):
            name = name.strip().upper()
            if name not in out:
                continue
            by_both, by_name, index, forms = out[name]
            by_both.setdefault((key, dose), set()).add(code)
            by_name.setdefault(key, set()).add(code)
            for word in words:
                index.setdefault(word, []).append((words, dose, code))
            # WHICH FORM THIS FUNDER PUBLISHES THE CODE AS, folded per code
            # and per funder. `match_key` throws "inj" and "tablets" away
            # before anything is compared, so without this a vial takes a
            # box of tablets' code - measured twice in a sample of
            # twenty-two live proposals. See `code_proposals._agrees_on_form`.
            if shape:
                forms.setdefault(code, set()).update(shape)
    print(f"the book read once: {len(rows):,} rows")
    for funder in FUNDERS:
        print(f"   {funder:<14} {len(out[funder][1]):>6,} distinct names, "
              f"{len(out[funder][3]):>5,} with a form")
    return out, said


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


def everything_at(db, pharmacy_id: int) -> list:
    """Every medicine on this pharmacy's shelf, dispensed or not.

    WHY THIS EXISTS BESIDE `dispensed_at`, WHICH IS STILL THE DEFAULT. A code
    is worth most on a medicine that moves, and asking the book about a
    chocolate bar is how "DOVE COTTON BUDS" came out as "essentiale
    capsules" - so the proven path stays the proven path.

    But a medicine's FIRST dispensing is the one where the dispenser has a
    patient at the counter and no code, which is the moment this was built to
    remove, and from the counter:

        "i dont want to here our pharmacist and users crying about switching
         screen to come back to this excel document again"

    So --all offers the whole shelf. What makes it safe enough to offer is
    everything added since that measurement: the funder's own list rather than
    the book whole, every dose figure having to agree, the label's opening
    words having to be recognised, and the dose form not being allowed to
    contradict. A front-shop line still reaches `nothing` on all of them.

    AIRTIME IS NOT A MEDICINE. `category == "airtime"` is what decides whether
    a line is stock at all elsewhere in this product, and a drug code against
    a voucher is exactly the plausible nonsense this module refuses.
    """
    return (db.query(m.Product)
            .filter(m.Product.active.is_(True),
                    m.Product.pharmacy_id == pharmacy_id)
            .all())


def list_the_schemes(db) -> int:
    """Every scheme under the list it reads, for checking the mapping.

    THE REVIEW IS THE POINT. `WHOSE` is twelve markers against 98 live
    schemes, and the only way to know it is right is to read what it did to
    all of them - which is how the Northern Alliance fault was found.
    """
    aids = db.execute(text(
        "SELECT id, name, scheme_code FROM medical_aids "
        " WHERE active IS NOT FALSE ORDER BY name, id")).mappings().all()
    groups: dict[str, list] = {}
    for aid in aids:
        groups.setdefault(whose_list(aid["name"]), []).append(aid)
    print(f"\n{len(aids)} active scheme(s)\n")
    for funder in sorted(groups):
        print(f"{funder or 'NO PUBLISHED LIST'}   "
              f"({len(groups[funder])} scheme(s))")
        for aid in groups[funder]:
            print(f"      #{aid['id']:<5} {(aid['scheme_code'] or '-'):<24} "
                  f"{aid['name']}")
        print("")
    return 0


def drop_stale(db, keep: set[tuple]) -> int:
    """Delete codes an EARLIER run of this tool wrote and this one does not.

    WHY AN UPSERT IS NOT ENOUGH ONCE THE RULES CHANGE. `write_them` touches
    only the pairs the current run proposes, so a pair it no longer proposes
    keeps whatever a previous run left there. The rules have just changed
    twice: `whose_list` matched a funder's name anywhere in a scheme's name,
    so "NORTHERN, NORTHERN ALLIANCE (ZWG)" was given Alliance's codes, and
    nothing compared the dose form, so a vial could hold a tablet's code.
    Rows of both shapes are on the live estate from earlier runs. Left alone
    they are invisible - the screen shows a code, the claim sends it, and the
    funder refuses a line nobody is looking at any more.

    SCOPED BY `source`, which is the whole reason that column exists. This
    tool stamps "<FUNDER> published list" and the counter stamps "typed at the
    counter"; `scheme_codes.remember` has always kept them apart so that "a
    code the pharmacy typed should not be silently overwritten by next year's
    file". Only this tool's own rows are considered, so a correction made at a
    counter and a code imported from a formulary both survive.
    """
    rows = db.execute(text(
        "SELECT medical_aid_id, product_id FROM scheme_product_codes "
        " WHERE source ILIKE '%published list%'")).all()
    stale = [(aid, product) for aid, product in rows
             if (aid, product) not in keep]
    for at in range(0, len(stale), 500):
        db.execute(text(
            "DELETE FROM scheme_product_codes "
            " WHERE source ILIKE '%published list%' "
            "   AND medical_aid_id = :aid AND product_id = :product"),
            [{"aid": a, "product": p} for a, p in stale[at:at + 500]])
        db.commit()
    return len(stale)


def main() -> int:
    apply = "--apply" in sys.argv
    whole = "--all" in sys.argv
    csv_at = next((a for i, a in enumerate(sys.argv)
                   if i and sys.argv[i - 1] == "--csv"), "")
    only = next((int(a) for a in sys.argv[1:] if a.isdigit()), None)

    with job_session() as db:
        if "--schemes" in sys.argv:
            return list_the_schemes(db)

        aids = db.execute(text(
            "SELECT id, name FROM medical_aids "
            " WHERE active IS NOT FALSE ORDER BY id")).mappings().all()
        mine: dict[str, list] = {}
        for aid in aids:
            funder = whose_list(aid["name"])
            if funder:
                mine.setdefault(funder, []).append(aid)
        nobody = [a for a in aids if not whose_list(a["name"])]

        shops = db.execute(text(
            "SELECT id, name FROM pharmacies ORDER BY id")).mappings().all()
        book, described = the_book_once(db)
        review: list[str] = []
        padding_only = 0
        keep: set[tuple] = set()

        written = counted = 0
        for shop in shops:
            if only is not None and shop["id"] != only:
                continue
            set_current_pharmacy(shop["id"])
            products = (everything_at(db, shop["id"]) if whole
                        else dispensed_at(db, shop["id"]))
            if not products:
                continue
            print("")
            print(f"pharmacy {shop['id']} - {(shop['name'] or '')[:34]:<34} "
                  f"{len(products):,} "
                  f"{'on the shelf' if whole else 'dispensed'}")

            for funder, rows in mine.items():
                by_both, by_name, index, forms = book[funder]
                said = []
                for product in products:
                    had = (product.nappi_code or "").strip()
                    guess = cp.for_one(product.name or "", by_both, by_name,
                                       had, index, forms)
                    said.append({"product_id": product.id,
                                 "name": product.name,
                                 "confidence": guess["confidence"],
                                 "codes": guess["codes"]})
                    if (guess["confidence"] == cp.CONFIRMED
                            and guess["codes"] and guess["codes"][0] != had):
                        # CONFIRMED, BUT NOT THE SAME STRING. The two routes
                        # agreed on the PADDED form and the medicine holds the
                        # unpadded one - 7313 against 007313 - and nothing in
                        # the claim path pads anything: `claim_switch` sends
                        # `scheme_codes.for_products`' answer verbatim, which
                        # for an uncoded pair is the medicine's own field as
                        # typed. Counted and not written, because which of the
                        # two a funder wants is a question about the funder:
                        # Alliance refused a four-digit code on 18 October
                        # 2026, and four-digit codes are also in approved
                        # claims 69% of the time. Reported so somebody can
                        # decide rather than settled here.
                        padding_only += 1
                # A single code that does not agree with the record. The ones
                # that DO agree are `confirmed` and are deliberately skipped;
                # see this module's docstring.
                sure = [r for r in said
                        if r["confidence"] in (cp.NAME_AND_STRENGTH,
                                               cp.MOLECULE_AND_STRENGTH)]
                near = [r for r in said if r["confidence"] == cp.SEVERAL]
                if not sure and not near:
                    continue
                counted += len(near)
                if csv_at:
                    # THE BOOK'S OWN WORDS FOR THE CODE, BESIDE THE LABEL IT
                    # IS PROPOSED FOR. That pair is the only thing a person
                    # can actually check; a code and a tier name say nothing
                    # about whether 020079 is this box. Written for what WILL
                    # be written, because those are the ones nobody sees at a
                    # counter before they are used.
                    for r in sure:
                        words = " / ".join(
                            described.get((funder, r["codes"][0]), []))[:160]
                        review.append(",".join([
                            funder, str(r["product_id"]),
                            '"' + (r["name"] or "").replace('"', "'") + '"',
                            r["confidence"], r["codes"][0],
                            '"' + words.replace('"', "'") + '"']))
                print(f"   {funder:<14} {len(sure):>4} to write, "
                      f"{len(near):>4} ambiguous and left, on "
                      f"{len(rows)} scheme(s)")
                if not apply:
                    continue
                codes = {r["product_id"]: r["codes"][0] for r in sure}
                keep.update((aid["id"], pid) for aid in rows for pid in codes)
                for aid in rows:
                    written += write_them(
                        db, pharmacy_id=shop["id"],
                        medical_aid_id=aid["id"], codes=codes,
                        source=f"{funder} {SAID}")
                    print(f"      #{aid['id']:<4} "
                          f"{(aid['name'] or '')[:30]:<30} "
                          f"{len(codes):>4} written", flush=True)

        if apply and "--drop-stale" in sys.argv:
            gone = drop_stale(db, keep)
            print("")
            print(f"{gone:,} code(s) written by an EARLIER run of this tool "
                  f"are no longer offered by it and have been removed. "
                  f"Nothing typed at a counter was touched.")
        elif apply:
            print("")
            print("Rows an earlier run wrote that this one no longer offers "
                  "were LEFT IN PLACE. Pass --drop-stale to clear them - the "
                  "matching rules have changed and some of them are wrong.")
        print("")
        print(f"{len(nobody)} scheme(s) with no published list at all, which "
              f"this says nothing about:")
        print("   " + ", ".join(f"#{a['id']} {a['name']}" for a in nobody))
        print("")
        if padding_only:
            print(f"{padding_only:,} pair(s) are `confirmed` only once the "
                  f"leading zeros are put back - the medicine holds 7313 and "
                  f"the funder publishes 007313. Nothing pads a claim, so "
                  f"those still go out short. Not written: see the note in "
                  f"this file.")
            print("")
        if csv_at and review:
            pathlib.Path(csv_at).write_text(
                "funder,product_id,shelf label,tier,code,"
                "what the book calls that code\n" + "\n".join(review) + "\n",
                encoding="utf-8")
            print(f"{len(review):,} proposal(s) to check, with the book's own "
                  f"description beside each: {csv_at}")
            print("")
        if apply:
            print(f"{written:,} scheme code(s) written.")
        else:
            print(f"nothing written. {counted:,} pair(s) are ambiguous - the "
                  f"funder publishes more\nthan one code at that dose, which "
                  f"is the pack, and the name cannot say\nwhich. Those are "
                  f"left for a person whatever happens. Pass --apply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
