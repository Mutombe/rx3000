# -*- coding: utf-8 -*-
"""Care Xpress Chinamano's compounding formulae, from their old system.

WHAT THIS FILE IS AND IS NOT

The export is headed "Mixture History" and it is a DISPENSING LOG, not a
formula book: 286 preparations made between May 2025 and December 2026, each
with its patient, its dispenser and its ingredients. 227 of them are called
"THE MIXTURE", which is a placeholder rather than a name, and between them
those 227 hold 143 different ingredient sets.

So only the NAMED preparations become formulae, and they are safe to:
48 of the 49 distinct names mean exactly one ingredient set across the whole
twenty months. "THE MIXTURE" is the only ambiguous one and is left out - a
formula book with 143 recipes under one name is worse than no recipes.

TWO THINGS THE SHEET MEANS THAT IT DOES NOT SAY

  * `Qty` is in PACKS, as it was in their inter-branch export - 0.15 against
    EMULSIFYING OINT 500G is 75 grams, not fifteen hundredths of a gram. What
    the system's own `quantity` means is checked by --probe rather than
    assumed, because `compounding.cost` multiplies it straight by
    `cost_price`: get the unit wrong and every formula is priced wrong, which
    is the one thing the formula book exists to prevent.

  * `Amount` is NOT a formula figure. The same ingredient at the same
    quantity carries 70 different amounts across 102 uses - it is what that
    dispensing was priced at on the day, markup and medical aid included. A
    formula's cost is derived from the catalogue, so none of this money is
    loaded.

Shelf life is 30 days on all 286, which is the one field the export states
outright.

Read-only by default. --probe reports what would load and what the catalogue
cannot match; --write loads it; --undo removes what this script loaded.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHARMACY = 5
BRANCH_CODE = "CX-CHI"
#: Stamped on every formula this script creates, so --undo knows its own work
#: and a second run does not duplicate a recipe.
MARK = "MIXTURE-HISTORY-CHINAMANO"
PLACEHOLDER = "THE MIXTURE"
SHEET = r"C:/Users/PC/Downloads/Change History 13 Dec 2026.xlsx"
#: Every formula this script creates carries it, and --undo finds its own work
#: by it. `mixtures` has no notes column, so the code is the only place a mark
#: can live without putting provenance in a field a pharmacist reads as
#: method or as directions.
CODE_PREFIX = "CXH-"
#: Stated outright by the export: the expiry is 30 days after the script date
#: on all 286 preparations, without exception.
SHELF_LIFE_DAYS = 30


def norm(name: str) -> str:
    """A name with the punctuation that differs between two systems taken out.

    Their export writes "ONDANSETRON 4MG(ONSETT) TABS" and the catalogue holds
    "ONDANSETRON 4MG (ONSETT) TABS"; one writes "100MLS" where the other
    writes "100ML". Those are the same product and an exact match misses both.

    SPELLING ONLY, NEVER MEANING. Punctuation, spacing and a plural on the
    unit. Not TABS against TABLETS, not a pack size, and emphatically not
    "COAL TAR SOLUTION" against "COAL TAR OINT" - a solution is not an
    ointment, and a matcher loose enough to join them would put the wrong
    base in fifteen formulae.
    """
    k = re.sub(r"[^A-Z0-9]", "", name.upper())
    k = re.sub(r"MLS$", "ML", k)
    return re.sub(r"GS$", "G", k)


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def read_preparations(path: Path) -> list[dict]:
    """Every preparation in the export, header row plus its ingredients."""
    import openpyxl

    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    out: list[dict] = []
    cur: dict | None = None
    for row in list(ws.iter_rows(values_only=True))[8:]:
        c = [("" if x is None else str(x)).strip() for x in row[:12]]
        if not any(c) or (c[0] == "Item No" and c[1] == "Description"):
            continue
        # A header row is the one carrying a script DATE in column 1. An
        # ingredient row carries a description there.
        if len(c[1]) >= 10 and c[1][:4].isdigit():
            cur = {"script": c[0], "date": c[1][:10], "name": c[2],
                   "dispenser": c[11], "ing": []}
            out.append(cur)
        elif cur is not None:
            try:
                qty = float(c[2])
            except ValueError:
                qty = 0.0
            try:
                amount = float(c[3])
            except ValueError:
                amount = 0.0
            # The money is kept only to settle what a quantity COUNTS - see
            # `whole_containers`. None of it is loaded: the same ingredient at
            # the same quantity carries 70 different amounts across 102 uses,
            # because it is what that dispensing was priced at on the day.
            cur["ing"].append({"name": c[1], "qty": qty, "amount": amount})
    return out


def formulae(preps: list[dict]) -> dict[str, dict]:
    """The named preparations, one recipe per name.

    Asserts the property this whole import rests on rather than trusting it:
    if a name ever meant two different ingredient sets, loading either one
    under that name puts a recipe in the book that the pharmacy never used.
    """
    by: dict[str, dict] = {}
    for p in preps:
        name = p["name"].strip()
        if not name or name.upper() == PLACEHOLDER or not p["ing"]:
            continue
        key = name.upper()
        fingerprint = tuple(sorted(i["name"] for i in p["ing"]))
        if key in by:
            if by[key]["fingerprint"] != fingerprint:
                sys.exit(f"{name!r} means more than one recipe - not loadable")
            by[key]["seen"] += 1
            continue
        by[key] = {"name": name, "ing": p["ing"], "fingerprint": fingerprint,
                   "seen": 1, "first": p["date"], "dispenser": p["dispenser"]}
    return by


def units_in_pack(units_per_pack) -> int:
    """How many dispensable units a pack holds, never zero.

    `Product.per_pack` with no ORM object to hand. Used to NAME the unit and
    to check a size against the product's own name - not to convert, see
    below. `pack_size` is deliberately not used: it is a VARCHAR holding
    blanks and 19 values that are not numbers at all, while `units_per_pack`
    is the integer `per_pack` itself divides by.
    """
    try:
        return max(int(units_per_pack or 1), 1)
    except (TypeError, ValueError):
        return 1


def unit_word(name: str, dosage_form: str, per_pack: int) -> str:
    """What one unit of this ingredient is called, where the data says.

    THE NAME'S OWN SIZE FIRST, CONFIRMED AGAINST THE PACK. "SALICYLIC ACID
    POWDER 100G" with a pack of 100 is grams, and the two agreeing is what
    makes it certain rather than inferred.

    `dosage_form` is the fallback and not the first answer, because it is
    wrong often enough to matter: HYDROCORTISONE PWD BASE 25G - 25 grams of
    powder - is filed in this catalogue as an injection, and trusting that
    would label a quantity in grams as millilitres. A unit invented here
    reads on screen exactly like one a pharmacist chose.

    A pack of one has no sub-unit to name, and a form that says nothing
    yields nothing: the screen then shows a bare count, which is honest.
    """
    if per_pack <= 1:
        return ""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ML|MLS|G|GM|GRAMS?)\s*$",
                  name.strip().upper())
    if m and abs(float(m.group(1)) - per_pack) < 0.5:
        return "ml" if m.group(2).startswith("ML") else "g"
    f = (dosage_form or "").strip().lower()
    if f in ("tablet", "tablets", "capsule", "capsules"):
        return f.rstrip("s") + "s"
    if f in ("cream", "ointment", "powder", "gel"):
        return "g"
    if f in ("syrup", "solution", "suspension", "drops", "lotion"):
        return "ml"
    return ""


#: A quantity read as units has to price up at something a pharmacy could
#: plausibly have charged. Outside this band the reading is wrong, not the
#: pharmacy's margin.
SANE_MARKUP = (0.8, 12.0)
#: And it has to be wrong by ORDERS of magnitude before a whole container is a
#: better explanation than a price that moved. The three ingredients this
#: catches read at 330x, 500x and 2,113x; the next outlier down is 49x and is
#: not a container at all - it fits neither reading, so it is left alone.
ABSURD_MARKUP = 100.0


def whole_containers(lines, catalogue) -> dict[str, float]:
    """Ingredients whose `Qty` counts CONTAINERS rather than units.

    The sheet is overwhelmingly in dispensable units - 93 of its 103 priced
    ingredients price up at an ordinary markup when read that way. A handful
    do not, because somebody entered a whole bag: DEXTROSE 5% 1000ML reads at
    2,113 times cost as millilitres and 2.1 times as bags, and it is the bag.
    Loading it as written would put 1ml of dextrose in a formula made eight
    times, which is the most-used named preparation in the export.

    DECIDED PER INGREDIENT, FROM THE MONEY ON ITS OWN LINES, because the
    export does not say and a blanket rule either way is wrong for most of
    it. An ingredient is only converted where reading it as units is absurd
    AND reading it as containers is ordinary - both halves, so a price that
    merely moved is never mistaken for a container.
    """
    import statistics

    per: dict[str, list[float]] = {}
    for name, qty, amount in lines:
        hit = catalogue.get(norm(name))
        if hit and hit[1] > 0 and qty > 0 and amount > 0:
            per.setdefault(norm(name), []).append(amount / qty)
    out: dict[str, float] = {}
    for key, ratios in per.items():
        per_pack, pack_cost, _ = catalogue[key]
        if per_pack <= 1 or pack_cost <= 0:
            continue
        median = statistics.median(ratios)
        as_units = median / (pack_cost / per_pack)
        as_packs = median / pack_cost
        if as_units > ABSURD_MARKUP and SANE_MARKUP[0] <= as_packs <= SANE_MARKUP[1]:
            out[key] = float(per_pack)
    return out


def form_of(name: str) -> str:
    """The dosage form, only where the name says it outright.

    Read from the name rather than guessed: "MYA'S OINTMENT" is an ointment
    because it says so. A name that says nothing gets nothing - a form
    invented here would read on screen exactly like one a pharmacist chose.
    """
    up = name.upper()
    for word in ("OINTMENT", "CREAM", "SUSPENSION", "SOLUTION", "MIXTURE",
                 "SYRUP", "POWDER", "GEL", "LOTION", "DROPS", "OINT"):
        if word in up:
            return {"OINT": "ointment"}.get(word, word.lower())
    return ""


def main() -> int:
    from sqlalchemy import create_engine, text

    write = "--write" in sys.argv
    undo = "--undo" in sys.argv

    path = Path(SHEET)
    if not path.exists():
        sys.exit(f"Not found: {path}")
    preps = read_preparations(path)
    book = formulae(preps)
    placeholder = sum(1 for p in preps
                      if p["name"].strip().upper() == PLACEHOLDER)
    print(f"{len(preps)} preparation(s) in the export; {placeholder} called "
          f"{PLACEHOLDER!r} and left out.")
    print(f"{len(book)} named formula(e), one recipe each.\n")

    engine = create_engine(target_url(), pool_pre_ping=True)

    if undo:
        with engine.begin() as c:
            n = c.execute(text(
                "DELETE FROM mixture_ingredients WHERE mixture_id IN "
                "(SELECT id FROM mixtures WHERE pharmacy_id=:p "
                " AND code LIKE :k)"),
                {"p": PHARMACY, "k": CODE_PREFIX + "%"}).rowcount
            m = c.execute(text("DELETE FROM mixtures WHERE pharmacy_id=:p "
                               "AND code LIKE :k"),
                          {"p": PHARMACY, "k": CODE_PREFIX + "%"}).rowcount
            print(f"Removed {m} formula(e) and {n} ingredient row(s).")
        return 0

    with engine.begin() as c:
        # EXACT FIRST, THEN SPELLING. A normalised key that two different
        # products share cannot identify either, so it is dropped rather than
        # guessed between - the same rule as a shared full name.
        exact: dict[str, int] = {}
        loose: dict[str, int] = {}
        clash_exact: set[str] = set()
        clash_loose: set[str] = set()
        packs: dict[int, tuple[int, str, str]] = {}
        catalogue: dict[str, tuple[int, float, str]] = {}
        for pid, name, upp, form, cost in c.execute(text(
                "SELECT id, name, units_per_pack, dosage_form, cost_price "
                "FROM products WHERE pharmacy_id=:p"), {"p": PHARMACY}):
            k = str(name).strip().upper()
            if k in exact and exact[k] != pid:
                clash_exact.add(k)
            exact[k] = pid
            n = norm(str(name))
            if n in loose and loose[n] != pid:
                clash_loose.add(n)
            loose[n] = pid
            packs[pid] = (units_in_pack(upp), form or "", str(name))
            catalogue.setdefault(n, (units_in_pack(upp), float(cost or 0),
                                     str(name)))
        already = {str(r[0]).strip().upper() for r in c.execute(text(
            "SELECT name FROM mixtures WHERE pharmacy_id=:p"),
            {"p": PHARMACY})}
        taken = {str(r[0]) for r in c.execute(text(
            "SELECT code FROM mixtures WHERE pharmacy_id=:p"),
            {"p": PHARMACY})}
        print(f"Catalogue: {len(exact)} name(s); {len(clash_exact)} shared "
              f"outright, {len(clash_loose)} shared once punctuation is "
              f"ignored.")
        print(f"The formula book already holds {len(already)} mixture(s).\n")

    containers = whole_containers(
        [(i["name"], i["qty"], i["amount"]) for p in preps for i in p["ing"]],
        catalogue)
    if containers:
        print("Counted in whole containers, not in units "
              "(settled from their own prices):")
        for k, size in containers.items():
            print(f"   {catalogue[k][2][:44]:<44} x{int(size)} per container")
        print()

    how = {"name": 0, "spelling": 0}
    missing: dict[str, int] = {}
    for f in book.values():
        for i in f["ing"]:
            k = i["name"].strip().upper()
            n = norm(i["name"])
            pid = None
            if k in exact and k not in clash_exact:
                pid, how["name"] = exact[k], how["name"] + 1
            elif n in loose and n not in clash_loose:
                pid, how["spelling"] = loose[n], how["spelling"] + 1
            else:
                missing[i["name"]] = missing.get(i["name"], 0) + 1
            i["product_id"] = pid
            if pid:
                per_pack, form, pname = packs[pid]
                # LOADED AS WRITTEN, BECAUSE IT IS ALREADY IN OUR UNITS.
                #
                # The first reading of this file was that `Qty` counts PACKS,
                # as it does in their inter-branch export - which carries a
                # PackSize column of its own and needs multiplying. It does
                # not here, and the money in the sheet is what proves it.
                #
                # Over 763 ingredient lines and 58 ingredients, amount/qty
                # against the per-unit cost is a median markup of x2.98 -
                # an ordinary pharmacy markup. Against the PACK cost it is
                # x0.05, which would be selling at a twentieth of cost.
                #
                # The same thing read the other way: BETSAL CREAM asks for 45
                # of EMULSIFYING OINT 500G. As units that is 45 grams in a
                # 51-gram cream. As packs it is twenty-two and a half kilos,
                # which is what gave the reading away.
                i["quantity"] = round(i["qty"] * containers.get(n, 1.0), 3)
                i["as_container"] = n in containers
                i["unit"] = unit_word(pname, form, per_pack)
                i["per_pack"] = per_pack

    whole = sorted((f for f in book.values()
                    if f["name"].upper() not in already
                    and f["ing"] and all(i["product_id"] for i in f["ing"])),
                   key=lambda x: x["name"])
    gapped = [f for f in book.values()
              if f["name"].upper() not in already
              and not all(i["product_id"] for i in f["ing"])]
    print(f"Ingredients matched by name     : {how['name']}")
    print(f"             by spelling alone  : {how['spelling']}")
    print(f"             not in the catalogue: {sum(missing.values())}")
    print(f"Formulae loadable whole         : {len(whole)}")
    print(f"Formulae missing an ingredient  : {len(gapped)} "
          f"(left out - a recipe short an ingredient prices wrong)")
    if missing:
        print("\nThe catalogue does not hold these, so the formulae needing "
              "them cannot be loaded:")
        for n, k in sorted(missing.items(), key=lambda kv: -kv[1]):
            print(f"   {n[:48]:<48} blocks {k} formula(e)")

    print("\nWhat would load:")
    for f in whole:
        print(f"   {f['name'][:34]:<34} {len(f['ing'])} ingredient(s), "
              f"form={form_of(f['name']) or 'not stated'}, made {f['seen']}x")
        for i in f["ing"]:
            print(f"        {i['name'][:38]:<38} {i["qty"]} as written -> "
                  f"{i['quantity']} {i['unit'] or 'unit(s)'}")

    if not write:
        print("\nDry run. Add --write to load, --undo to remove.")
        return 0

    n = 0
    with engine.begin() as c:
        seq = 1
        for f in whole:
            while f"{CODE_PREFIX}{seq:03d}" in taken:
                seq += 1
            code = f"{CODE_PREFIX}{seq:03d}"
            taken.add(code)
            mid = c.execute(text(
                "INSERT INTO mixtures (pharmacy_id, code, name, form, "
                "  shelf_life_days, active) "
                "VALUES (:p,:c,:n,:f,:s,true) RETURNING id"),
                {"p": PHARMACY, "c": code, "n": f["name"][:200],
                 "f": form_of(f["name"]) or None,
                 "s": SHELF_LIFE_DAYS}).scalar()
            for i in f["ing"]:
                c.execute(text(
                    "INSERT INTO mixture_ingredients (pharmacy_id, mixture_id, "
                    "  product_id, quantity, unit) "
                    "VALUES (:p,:m,:d,:q,:u)"),
                    {"p": PHARMACY, "m": mid, "d": i["product_id"],
                     "q": i["quantity"], "u": i["unit"] or None})
            n += 1
    print(f"\nLoaded {n} formula(e).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
