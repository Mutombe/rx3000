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
    python scheme_codes_remote.py --apply --pick   # answer every pair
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



# `models` is imported for its side effect only: it registers every mapper,
# which `job_session` and the tenancy filter both need. Nothing here maps a
# row to an object any more - see `everything_at` for why.
from app import models as m                                      # noqa: E402,F401
from app.database import job_session                             # noqa: E402

from app.services import code_proposals as cp                    # noqa: E402
from app.importers.drug_code_book import (form_from,     # noqa: E402
                                           label_of)
from app.services import scheme_codes                     # noqa: E402
from app.services.scheme_codes import (FUNDERS, WHOSE,            # noqa: E402,F401
                                       whose_list)
from app.tenancy import set_current_pharmacy                     # noqa: E402

#: The source recorded against a code written from a published list.
SAID = "published list"
#: And against one the list could not settle, so that the two are never
#: confused. Both contain "published list", so `--drop-stale` still reaches
#: them and a counter correction still outranks them; see `write_them`.
GUESSED = "published list, chosen among several"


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
    # ONE STATEMENT PER CHUNK, NOT ONE PER ROW.
    #
    # This passed a LIST of parameter sets to one `execute`, which reads like a
    # batch and is not: psycopg sends an INSERT per set, and a round trip to
    # the hosted database is about 95ms. 29,000 codes across 76 schemes is
    # 29,000 round trips, which is three quarters of an hour of waiting, and
    # it is the reason two earlier runs were killed partway - both after Cimas
    # and before the other eight, which is the worst state this table can be
    # in: it looks populated and every other funder still reads a code it does
    # not publish.
    #
    # Built as one INSERT with many VALUES rows instead. 500 to a statement,
    # so the whole estate is 60-odd round trips rather than 29,000, and the
    # run finishes inside the time a hosted connection stays up. The ceiling
    # is Postgres's 65,535 bind parameters per statement; 500 rows is 1,003 of
    # them.
    items = [(pid, (code or "").strip()[:24]) for pid, code in codes.items()]
    for at in range(0, len(items), 500):
        chunk = items[at:at + 500]
        rows = ", ".join(f"(:aid, :p{i}, :c{i}, :source, :shop, now())"
                         for i in range(len(chunk)))
        args = {"aid": medical_aid_id, "source": source, "shop": pharmacy_id}
        for i, (product_id, code) in enumerate(chunk):
            args[f"p{i}"] = product_id
            args[f"c{i}"] = code
        db.execute(text(f"""
            INSERT INTO scheme_product_codes
                   (medical_aid_id, product_id, code, source, pharmacy_id,
                    updated_at)
            VALUES {rows}
            ON CONFLICT (medical_aid_id, product_id) DO UPDATE
               SET code = EXCLUDED.code,
                   source = EXCLUDED.source,
                   updated_at = now()
             WHERE scheme_product_codes.source NOT ILIKE '%counter%'
            """), args)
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
        funder: ({}, {}, {}, {}, {}, {}) for funder in FUNDERS}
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
            by_both, by_name, index, forms, shapes, packs = out[name]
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
            # AND WHAT THE CODE IS, so two codes can be compared for being
            # the same medicine. See `code_proposals.settle`: the funders
            # publish one medicine under several codes - three for metformin
            # 500mg at Cimas, five for ibuprofen 400mg - and an ambiguous set
            # whose members all reduce to the same words, dose and form has
            # no wrong answer in it about WHAT is being claimed for.
            held = cp.packs_in(description or "")
            shapes.setdefault(code, set()).add(
                (key, dose, frozenset(shape), frozenset(held)))
            if held:
                packs.setdefault(code, set()).update(held)
    print(f"the book read once: {len(rows):,} rows")
    for funder in FUNDERS:
        print(f"   {funder:<14} {len(out[funder][1]):>6,} distinct names, "
              f"{len(out[funder][3]):>5,} with a form, "
              f"{len(out[funder][5]):>5,} with a pack")
    return out, said


def dispensed_at(db, pharmacy_id: int) -> list:
    """The medicines this pharmacy has actually put over the counter.

    The catalogue is 16,590 items and most of them are front shop - crisps,
    water, sanitary pads, a BP check. A code is only worth anything on a
    medicine that leaves the shelf, and asking the book about a chocolate bar
    is how "DOVE COTTON BUDS" came out as "essentiale capsules".
    """
    return db.execute(text(
        "SELECT p.id, p.name, p.nappi_code, p.pack_size, p.units_per_pack, "
        "       p.strength, p.dosage_form "
        "  FROM products p "
        " WHERE p.pharmacy_id = :p AND p.id IN "
        "       (SELECT DISTINCT product_id FROM sale_items "
        "         WHERE pharmacy_id = :p AND product_id IS NOT NULL) "
        " ORDER BY p.id"), {"p": pharmacy_id}).all()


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

    THREE COLUMNS AS PLAIN ROWS, NOT ORM OBJECTS, AND THAT IS WHAT MAKES THIS
    RUN AT ALL. `write_them` commits, and a commit EXPIRES every object in the
    session - so the next funder's pass over the same shelf re-read all 18,106
    medicines ONE ROW AT A TIME, with the whole row's forty columns, to get at
    a name it had already had. Two runs died in it:

        sqlalchemy.exc.OperationalError: consuming input failed: server closed
        the connection unexpectedly
        [SQL: SELECT products.id, products.name, ... FROM products
         WHERE products.id = %(pk_1)s::INTEGER]

    one lazy SELECT per medicine per funder against a hosted database, which
    is where the connection went. Tuples cannot expire, so the shelf is read
    once for the whole run. It is also most of the memory: 18,106 mapped
    instances with forty loaded attributes each, held while nine funders'
    indexes are also in hand.
    """
    return db.execute(text(
        "SELECT id, name, nappi_code, pack_size, units_per_pack, "
        "       strength, dosage_form "
        "  FROM products "
        " WHERE pharmacy_id = :p AND active IS NOT FALSE "
        "   AND coalesce(lower(category), '') <> 'airtime' "
        " ORDER BY id"), {"p": pharmacy_id}).all()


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
    # One statement per chunk, for the reason in `write_them`.
    for at in range(0, len(stale), 500):
        chunk = stale[at:at + 500]
        pairs = ", ".join(f"(:a{i}, :p{i})" for i in range(len(chunk)))
        args = {}
        for i, (aid, product) in enumerate(chunk):
            args[f"a{i}"] = aid
            args[f"p{i}"] = product
        db.execute(text(
            f"DELETE FROM scheme_product_codes "
            f" WHERE source ILIKE '%published list%' "
            f"   AND (medical_aid_id, product_id) IN ({pairs})"), args)
        db.commit()
    return len(stale)


def check(db) -> int:
    """What is actually stored, read back THROUGH THE CLAIM PATH'S OWN CALL.

    A write log says what a script believes it did. This asks the question the
    claim asks - `scheme_codes.for_products`, which is what
    `claim_switch` calls on every line of every script - so a row that was
    written but is invisible to the thing that sends it would show up here as
    an origin of "general" or "none". That has happened in this codebase
    before: a `TenantMixin` row saved with the wrong pharmacy exists, belongs
    to nobody, and reads as a failed save.
    """
    rows = db.execute(text(
        "SELECT source, count(*) FROM scheme_product_codes "
        " GROUP BY source ORDER BY count(*) DESC")).all()
    total = sum(n for _, n in rows)
    print(f"\n{total:,} (funder, medicine) code(s) stored\n")
    for source, n in rows:
        print(f"   {n:>7,}  {source or '(no source recorded)'}")

    # Read back through the claim path, for one scheme of each list.
    print("")
    seen = db.execute(text(
        "SELECT medical_aid_id, product_id FROM scheme_product_codes "
        " WHERE source ILIKE '%published list%' "
        " ORDER BY random() LIMIT 12")).all()
    wrong = 0
    for aid_id, product_id in seen:
        shop = db.execute(text(
            "SELECT pharmacy_id FROM products WHERE id = :p"),
            {"p": product_id}).scalar()
        set_current_pharmacy(shop)
        known = scheme_codes.for_products(db, aid_id, [product_id])
        row = known.get(product_id) or {}
        name = db.execute(text("SELECT name FROM products WHERE id = :p"),
                          {"p": product_id}).scalar()
        aid = db.execute(text("SELECT name FROM medical_aids WHERE id = :a"),
                         {"a": aid_id}).scalar()
        ok = row.get("origin") == scheme_codes.SCHEME and row.get("code")
        if not ok:
            wrong += 1
        print(f"   {'ok ' if ok else 'X  '} {(aid or '')[:26]:<26} "
              f"{(name or '')[:34]:<34} {row.get('code', ''):<8} "
              f"{row.get('origin', '')}")
    if wrong:
        print(f"\n{wrong} of those are not being read back as this scheme's "
              f"own code, which is what a claim would send.")
        return 1
    print("\nEvery one read back as the scheme's own code, which is what the "
          "claim sends.")
    return 0


def main() -> int:
    apply = "--apply" in sys.argv
    whole = "--all" in sys.argv
    csv_at = next((a for i, a in enumerate(sys.argv)
                   if i and sys.argv[i - 1] == "--csv"), "")
    amb_at = next((a for i, a in enumerate(sys.argv)
                   if i and sys.argv[i - 1] == "--ambiguous"), "")
    # EVERY PAIR GETS AN ANSWER. Asked for from the counter, 28 November
    # 2026: "just give products their respective codes for the 2045 man, the
    # pharmacist will correct it if they think its worng". Off by default,
    # because a chosen code is a different kind of thing from a settled one
    # and the default should not quietly produce them.
    pick = "--pick" in sys.argv
    only = next((int(a) for a in sys.argv[1:] if a.isdigit()), None)

    with job_session() as db:
        if "--schemes" in sys.argv:
            return list_the_schemes(db)
        if "--check" in sys.argv:
            return check(db)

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
        amb: list[str] = []
        padding_only = 0
        keep: set[tuple] = set()

        written = counted = chose = 0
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
                (by_both, by_name, index, forms, shapes,
                 packs) = book[funder]
                said = []
                for (product_id, product_name, product_code,
                     pack_size, per_pack, strength,
                     dosage_form) in products:
                    had = (product_code or "").strip()
                    # THE WHOLE RECORD. A catalogue line reading "CARVEDILOL"
                    # with 12.5mg in its strength column is not a medicine
                    # whose strength is unknown; see `label_of`.
                    label = label_of(product_name or "", strength or "")
                    guess = cp.for_one(label, by_both, by_name,
                                       had, index, forms,
                                       form_from(dosage_form or "",
                                                 product_name or ""),
                                       shapes, packs,
                                       cp.our_pack(product_name or "",
                                                   per_pack),
                                       pick)
                    said.append({"product_id": product_id,
                                 "name": product_name,
                                 "matched": (label if label != (product_name
                                                                or "") else ""),
                                 "had": had,
                                 "pack": pack_size,
                                 "per_pack": per_pack,
                                 "strength": strength,
                                 "form": dosage_form,
                                 "confidence": guess["confidence"],
                                 "codes": guess["codes"]})
                    if (guess["confidence"] == cp.CONFIRMED
                            and guess["codes"] and guess["codes"][0] != had):
                        # CONFIRMED, BUT NOT THE SAME STRING, SO IT IS
                        # WORTH WRITING. The two routes agreed on the PADDED
                        # form and the medicine holds the unpadded one - 7313
                        # against 007313 - and nothing in the claim path pads
                        # anything: `claim_switch` sends
                        # `scheme_codes.for_products`' answer verbatim, which
                        # for an uncoded pair is the medicine's own field as
                        # typed. So the claim goes out short of its leading
                        # zeros, and Alliance refused one of exactly that
                        # shape on 18 October 2026 - "A21 Drug/Tariff
                        # code/ICD not found".
                        #
                        # THIS IS THE ONE PART OF `confirmed` THAT CHANGES A
                        # CLAIM, and the module's reason for skipping the tier
                        # is precisely that the rest of it does not: a code
                        # pinned per scheme that merely repeats the medicine's
                        # own field outlives a correction to that field. A
                        # code that differs from it does not repeat anything.
                        #
                        # AND IT IS NOT ASKED OF ANYBODY AT A TILL. Decided
                        # from the counter, 28 November 2026: "you can put the
                        # leading zeros for all if it works, but its not a
                        # requirement in the Pay & Dispense for users" - so
                        # the padded form is written here, where a sweep can
                        # do it once, and the field in the dispensary still
                        # takes whatever is read off the box. `nappi_shaped`
                        # stays as it is, which is "a code is there or it is
                        # not".
                        padding_only += 1
                # A single code that does not agree with the record. The ones
                # that DO agree are `confirmed` and are deliberately skipped;
                # see this module's docstring.
                sure = [r for r in said
                        if r["confidence"] in (cp.NAME_AND_STRENGTH,
                                               cp.MOLECULE_AND_STRENGTH,
                                               # One of several, chosen and
                                               # stamped as such - only ever
                                               # under --pick.
                                               cp.CHOSEN,
                                               # Settled from the book's own
                                               # words - `cp.settle`.
                                               cp.SAME_MEDICINE,
                                               cp.PACK_DECIDES)
                        or (r["confidence"] == cp.CONFIRMED and r["codes"]
                            and r["codes"][0] != r["had"])]
                near = [r for r in said if r["confidence"] == cp.SEVERAL]
                if not sure and not near:
                    continue
                counted += len(near)
                if amb_at:
                    for r in near:
                        for code in r["codes"]:
                            amb.append(",".join([
                                funder, str(r["product_id"]),
                                '"' + (r["name"] or "").replace('"', "'")
                                + '"',
                                str(r["pack"] or ""), str(r["per_pack"] or ""),
                                '"' + str(r["strength"] or "").replace('"', "'")
                                + '"',
                                '"' + str(r["form"] or "").replace('"', "'")
                                + '"',
                                str(len(r["codes"])), code,
                                '"' + " / ".join(
                                    described.get((funder, code), [])
                                )[:120].replace('"', "'") + '"']))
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
                            # WHAT WAS MATCHED ON, where that is not the name.
                            # A reviewer reading "DIAZEPAM -> 002340 DIAZEPAM
                            # 5MG TABLETS" cannot tell a sound match from a
                            # guess at the strength, and the difference is
                            # the whole safety of this: the 5mg came from the
                            # record's own strength column or it came from
                            # nowhere. Blank where the name said it all.
                            '"' + (r["matched"] or "").replace('"', "'")
                            + '"',
                            r["confidence"], r["codes"][0],
                            '"' + words.replace('"', "'") + '"']))
                # Counted and written apart, because they are not the
                # same claim about a code. A `chosen` row is the funder
                # publishing several and nothing in our record saying which.
                guessed = [r for r in sure if r["confidence"] == cp.CHOSEN]
                settled = [r for r in sure if r["confidence"] != cp.CHOSEN]
                chose += len(guessed)
                print(f"   {funder:<14} {len(settled):>4} to write, "
                      + (f"{len(guessed):>4} chosen, "
                         if guessed else f"{len(near):>4} ambiguous, ")
                      + f"on {len(rows)} scheme(s)")
                if not apply:
                    continue
                for group, source in ((settled, f"{funder} {SAID}"),
                                      (guessed, f"{funder} {GUESSED}")):
                    if not group:
                        continue
                    codes = {r["product_id"]: r["codes"][0] for r in group}
                    keep.update((aid["id"], pid)
                                for aid in rows for pid in codes)
                    for aid in rows:
                        written += write_them(
                            db, pharmacy_id=shop["id"],
                            medical_aid_id=aid["id"], codes=codes,
                            source=source)
                        print(f"      #{aid['id']:<4} "
                              f"{(aid['name'] or '')[:30]:<30} "
                              f"{len(codes):>4} written"
                              + ("  (chosen)" if group is guessed else ""),
                              flush=True)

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
            print(f"{padding_only:,} of those are `confirmed` only once the "
                  f"leading zeros are put back - the medicine holds 7313 and "
                  f"the funder publishes 007313. Nothing pads a claim, so "
                  f"without this they go out short. Written per scheme; the "
                  f"medicine's own field and the field at the till are left "
                  f"exactly as they are.")
            print("")
        if amb_at and amb:
            pathlib.Path(amb_at).write_text(
                "funder,product_id,shelf label,pack_size,units_per_pack,"
                "strength,dosage_form,candidates,code,"
                "what the book calls it\n"
                + "\n".join(amb) + "\n", encoding="utf-8")
            print(f"{len(amb):,} row(s) across the ambiguous sets, every "
                  f"candidate with its own words: {amb_at}")
            print("")
        if csv_at and review:
            pathlib.Path(csv_at).write_text(
                "funder,product_id,shelf label,matched on,tier,code,"
                "what the book calls that code\n" + "\n".join(review) + "\n",
                encoding="utf-8")
            print(f"{len(review):,} proposal(s) to check, with the book's own "
                  f"description beside each: {csv_at}")
            print("")
        if chose:
            print(f"{chose:,} of those were CHOSEN rather than "
                  f"established: the funder\npublishes several codes at "
                  f"that dose and nothing in the record says\nwhich. Each "
                  f"is the candidate sharing most of the label's own "
                  f"wording,\nthen the one naming our dose, then the lowest "
                  f"code. Each is stamped\n'<FUNDER> {GUESSED}', so the "
                  f"till can say which are chosen, a later\nrun may revise "
                  f"them, and a correction typed at a counter still beats\n"
                  f"them.")
            print("")
        if apply:
            print(f"{written:,} scheme code(s) written.")
        elif chose:
            print("nothing written. Pass --apply.")
        else:
            print(f"nothing written. {counted:,} pair(s) are ambiguous - the "
                  f"funder publishes more\nthan one code at that dose, which "
                  f"is the pack, and the name cannot say\nwhich. Those are "
                  f"left for a person whatever happens. Pass --apply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
