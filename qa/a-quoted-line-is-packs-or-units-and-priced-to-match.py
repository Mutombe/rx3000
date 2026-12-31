"""A quotation line says whether it is packs or single units, and is priced for it.

WHAT WAS WRONG, IN THE WORDS IT WAS REPORTED IN: "people are failing to put
just units when making a quotation". They were not failing. There was no way
to do it.

A quotation line carried a Qty, a free-text Unit column - "AMP", "1L", "30s" -
a Unit price and a total. Adding a product from the catalogue copied
`product.unit_price`, which is WHAT A PACK SELLS FOR, and filled the Unit
column with "30s". Every line was therefore a pack line, and the only way to
quote sixty loose tablets was to type "60" in the Qty box and the word
"tablets" over the "30s".

Which looks right and is a bill for sixty boxes.

Free text cannot drive arithmetic. The Unit column is wording the customer
reads; nothing downstream looked at it, so changing it changed the paper and
not the money, and the error is invisible precisely because the document still
reads perfectly: 60, tablets, 14.00, 840.00. Nobody checks a quotation by
dividing. A clinic is told 840.00 for what should cost 28.00, loses the tender
or - worse - accepts it, and the pharmacy has promised in writing.

THE PROPERTY THIS GUARD HOLDS. The basis is a fact on the line, `sold_as`, and
the price follows it:

  - the SAME MEDICINE COSTS THE SAME MONEY whichever way it is quoted. Two
    packs of thirty and sixty single tablets are the same sixty tablets, so
    they are the same money. This is the check that cannot be passed by
    accident;
  - changing a line's basis RE-PRICES IT. A basis somebody can change without
    the money moving is not flexibility, it is a second way to be wrong - and
    a quieter one, because the line was right when it was written;
  - except where they typed their own price in the same breath, which is the
    whole point of a quotation;
  - a product that comes one to a pack - a 1L bag, a bottle - defaults to
    units, because it has no pack to speak of;
  - and the paper SAYS which, in words, so "60" is never ambiguous.

WHAT IT DOES NOT DO. It does not multiply the figures out itself and compare -
see `a-guard-on-a-proxy-is-not-a-guard`. Every number below comes out of
`quotation.add_line`, `quotation.reprice` and `quotation.facts`.

It runs against the LOCAL snapshot inside a transaction and rolls back, so it
never writes.
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# ITS OWN DATABASE, built from nothing. A guard that quotes against whatever
# product happens to be first on the local snapshot is a guard whose numbers
# change when somebody re-seeds; and the pack size is the whole subject here,
# so it has to be a figure this file chose.
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"quote-basis-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)

PASSWORD = "Guard-Basis-7741"

#: A pack of thirty at fourteen dollars. Thirty because that is the commonest
#: box on this shelf, and because 14.00/30 does not divide cleanly - a basis
#: that only works on round numbers is not a basis.
PER_PACK = 30
PACK_PRICE = 14.00
#: Two boxes, quoted one way; the same sixty tablets, quoted the other.
PACKS = 2
UNITS = PER_PACK * PACKS
#: Something that comes one to a pack - a 1L bag, a bottle. It has no pack to
#: speak of, so it must not be offered a choice between a box of one and one.
ALONE_PRICE = 6.50


def faults() -> list[str]:
    from fastapi.testclient import TestClient
    from app import branch_scope, models, tenancy
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine
    from app.services import quotation as quotes

    bad: list[str] = []

    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Group")
        db.add(shop)
        db.flush()
        branch = models.Branch(name="Guard Shop", code="GS",
                              pharmacy_id=shop.id, is_default=True,
                              active=True)
        db.add(branch)
        db.flush()
        db.add(models.User(username="guardbasis",
                           password_hash=hash_password(PASSWORD),
                           full_name="Guard Basis", role="manager",
                           user_type="staff", active=True,
                           branch_id=branch.id, pharmacy_id=shop.id))
        boxed = models.Product(name="Guard Amlodipine 5mg", pharmacy_id=shop.id,
                               active=True, unit_price=PACK_PRICE,
                               units_per_pack=PER_PACK, dosage_form="Tablet")
        alone = models.Product(name="Guard Sodium Chloride 1L",
                               pharmacy_id=shop.id, active=True,
                               unit_price=ALONE_PRICE, units_per_pack=1,
                               dosage_form="")
        db.add_all([boxed, alone])
        db.commit()
        ids = (shop.id, boxed.id, alone.id)
        db.close()
    shop_id, boxed_id, alone_id = ids

    # ================================================================
    #  OVER THE WIRE FIRST, because the thing reported was a screen
    #  that could not say "units", and a field the router drops never
    #  reaches the rules below however right they are.
    # ================================================================
    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardbasis", "password": PASSWORD})
    if grant.status_code != 200:
        return [f"could not sign in: {grant.status_code} {grant.text[:120]}"]
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    made = client.post("/api/quotations", headers=head,
                       json={"customer_name": "Guard Clinic"})
    if made.status_code not in (200, 201):
        return [f"a quotation could not be raised: {made.status_code} "
                f"{made.text[:200]}"]
    qid = made.json().get("id")
    if not qid:
        return ["the new quotation came back with no id"]

    def add(**body) -> dict:
        got = client.post(f"/api/quotations/{qid}/lines", headers=head,
                          json=body)
        return got.json() if got.status_code == 200 else {"error": got.text}

    def shown() -> dict:
        got = client.get(f"/api/quotations/{qid}", headers=head)
        rows = got.json().get("lines", []) if got.status_code == 200 else []
        return {l["id"]: l for l in rows}

    pack_line = add(product_id=boxed_id, quantity=PACKS, sold_as="pack")
    unit_line = add(product_id=boxed_id, quantity=UNITS, sold_as="unit")
    if "error" in pack_line or "error" in unit_line:
        return [f"a line could not be added: "
                f"{pack_line.get('error') or unit_line.get('error')}"]
    pack_id = pack_line["line_id"]
    unit_id = unit_line["line_id"]
    rows = shown()

    # ---- 1. THE SAME MEDICINE, QUOTED BOTH WAYS, IS THE SAME MONEY ----
    was = rows.get(pack_id, {})
    now = rows.get(unit_id, {})
    if abs(float(was.get("line_total") or 0) - PACK_PRICE * PACKS) > 0.005:
        bad.append(
            f"{PACKS} packs at {PACK_PRICE:.2f} came to "
            f"{was.get('line_total')}, not {PACK_PRICE * PACKS:.2f}")
    if abs(float(now.get("line_total") or 0)
           - float(was.get("line_total") or 0)) > 0.02:
        bad.append(
            f"THE SAME SIXTY TABLETS COST TWO DIFFERENT AMOUNTS: {PACKS} "
            f"packs of {PER_PACK} comes to {was.get('line_total')}, and "
            f"{UNITS} single units comes to {now.get('line_total')}. One of "
            f"those is what a clinic is being told")
    # AND THE UNIT PRICE IS THE DIVIDED ONE, not the pack price with a
    # different word beside it. Checked separately because a line total can
    # be right for the wrong reason - a quantity silently converted to packs
    # would also total 28.00 while printing "2" where the customer asked
    # for 60.
    if abs(float(now.get("unit_price") or 0) - PACK_PRICE) < 0.005:
        bad.append(
            f"a line quoted in single units carries the PACK price "
            f"({now.get('unit_price')}), so every tablet is priced as a box")
    if abs(float(now.get("quantity") or 0) - UNITS) > 0.005:
        bad.append(
            f"a line quoted in units does not hold the quantity that was "
            f"asked for: {now.get('quantity')} against {UNITS}")

    # ---- 2. THE PAPER SAYS WHICH ----
    if now.get("sold_as") != "unit":
        bad.append(
            "the quotation does not say that a line is quoted in single "
            "units, so the screen cannot draw it and the customer reads a "
            "bare number")
    if was.get("sold_as") != "pack":
        bad.append("a pack line does not say it is a pack line")
    label = (now.get("pack") or "").lower()
    if not label or label == f"{PER_PACK}s":
        bad.append(
            f"a line quoted in single units is labelled {label!r} - the pack "
            f"wording - so the paper says boxes and the price says tablets")

    # ---- 3. CHANGING THE BASIS OVER THE WIRE RE-PRICES THE LINE ----
    #
    # The trap the column exists to close, and the one the screen's own
    # toggle takes: a line written as two packs and switched to units is now
    # two TABLETS, and a pack price left standing quotes two tablets at a box
    # each.
    client.patch(f"/api/quotations/{qid}/lines/{pack_id}", headers=head,
                 json={"sold_as": "unit"})
    moved = shown().get(pack_id, {})
    if abs(float(moved.get("unit_price") or 0) - PACK_PRICE) < 0.005:
        bad.append(
            f"switching a line from packs to units left the pack price on it "
            f"({moved.get('unit_price')}), so the quantity means tablets and "
            f"the money means boxes")
    # A CENT EITHER WAY. The document shows prices to two places and holds
    # them to four - a thirtieth of 14.00 is 0.4667 stored and 0.47 printed -
    # so the multiplication a reader does on the page is a cent out by
    # arithmetic, not by fault. Tightening this to half a cent made the guard
    # fail on correct code, which is worse than not checking it.
    if abs(float(moved.get("line_total") or 0)
           - float(moved.get("unit_price") or 0) * PACKS) > 0.02:
        bad.append(
            f"switching a basis did not carry the line total with it: "
            f"{moved.get('line_total')} against "
            f"{moved.get('unit_price')} x {PACKS}")
    # AND IT IS NO LONGER THE PACK FIGURE, which is the fault being hunted:
    # a total left standing while the basis moved under it.
    if abs(float(moved.get("line_total") or 0)
           - PACK_PRICE * PACKS) < 0.005:
        bad.append(
            f"switching a line to units left it totalling "
            f"{moved.get('line_total')} - the same as {PACKS} whole packs")
    if (moved.get("pack") or "").lower() == f"{PER_PACK}s":
        bad.append("switching a line to units left the pack wording in the "
                   "Unit column")
    if moved.get("sold_as") != "unit":
        bad.append("the switch did not stick")

    # ---- 4. A BASIS NOBODY RECOGNISES IS REFUSED, IN WORDS ----
    said = client.patch(f"/api/quotations/{qid}/lines/{pack_id}", headers=head,
                        json={"sold_as": "dozens"})
    if said.status_code == 200:
        bad.append(
            "a line was accepted as being quoted in 'dozens', which prices "
            "it against nothing")
    elif said.status_code >= 500:
        bad.append(f"a basis nobody recognises answers {said.status_code} "
                   f"rather than saying what the two are")

    # ---- 5. SOMETHING ONE TO A PACK IS QUOTED IN UNITS, UNASKED ----
    lonely = add(product_id=alone_id, quantity=3)
    if "error" not in lonely:
        row = shown().get(lonely["line_id"], {})
        if row.get("sold_as") != "unit":
            bad.append(
                f"a product that comes one to a pack defaulted to "
                f"{row.get('sold_as')!r}, offering a choice between a box of "
                f"one and one")
        if abs(float(row.get("line_total") or 0) - ALONE_PRICE * 3) > 0.005:
            bad.append(
                f"a one-per-pack product priced wrong: {row.get('line_total')}"
                f" against {ALONE_PRICE * 3:.2f}")

    # ---- 6. A LINE WRITTEN WITH NO BASIS AT ALL IS A PACK LINE ----
    #
    # Which is what every line written before this column existed meant, and
    # what the migration defaults them to.
    older = add(product_id=boxed_id, quantity=PACKS)
    if "error" not in older:
        row = shown().get(older["line_id"], {})
        if row.get("sold_as") != "pack":
            bad.append(
                f"a boxed product with nothing said about the basis came out "
                f"as {row.get('sold_as')!r}, so every quotation already on "
                f"file changes meaning")
        if abs(float(row.get("unit_price") or 0) - PACK_PRICE) > 0.005:
            bad.append(
                f"a line with nothing said about the basis is not at the pack "
                f"price: {row.get('unit_price')}")

    # ---- 7. THE INVOICE IS THE QUOTATION'S OWN MONEY ----
    #
    # A unit line becomes a sale line counting single units at the per-unit
    # price, which is exactly what the dispensary writes; a pack line counts
    # packs at the pack price, which is what the till writes. Both are sale
    # lines, so the bill has to come to what the paper came to - to the cent,
    # with both kinds on it.
    due = client.get(f"/api/quotations/{qid}", headers=head).json()
    billed = client.post(f"/api/quotations/{qid}/invoice", headers=head)
    if billed.status_code != 200:
        bad.append(f"a quotation of packs and units could not be invoiced: "
                   f"{billed.status_code} {billed.text[:160]}")
    elif abs(float(billed.json().get("total") or 0)
             - float(due.get("due") or 0)) > 0.02:
        bad.append(
            f"the invoice bills {billed.json().get('total')} where the "
            f"quotation says {due.get('due')}. A customer holding the "
            f"quotation is being asked for a different figure")

    # ---- 8. THE PRINTED COLUMN MULTIPLIES OUT ----
    #
    # WHAT A CUSTOMER DOES WITH A QUOTATION: reads the Qty, reads the Unit
    # price, multiplies, and compares. A single tablet out of a box of thirty
    # costs 0.4667, and a document printing 0.47 beside a quantity of 60 and
    # a total of 28.00 is twenty cents out BY ITS OWN ARITHMETIC - visible to
    # anyone, explainable by nobody. Checked by reading the figure back off
    # the renderer's own cell rather than by formatting one here.
    from app.services import quotation_doc
    for which, row in (("units", shown().get(unit_id, {})),
                       ("packs", shown().get(older.get("line_id"), {}))):
        if not row:
            continue
        cell = quotation_doc._price(row.get("unit_price"), "USD",
                                    row.get("quantity"), row.get("line_total"))
        try:
            figure = float(cell.replace("USD", "").replace(",", "").strip())
        except ValueError:
            bad.append(f"the unit price prints as {cell!r}, which is not a "
                       f"figure anybody can multiply")
            continue
        if abs(figure * float(row.get("quantity") or 0)
               - float(row.get("line_total") or 0)) > 0.005:
            bad.append(
                f"a line quoted in {which} prints a column that does not "
                f"multiply out: {row.get('quantity')} x {cell} is "
                f"{figure * float(row.get('quantity') or 0):.2f}, and the "
                f"line total printed beside it says "
                f"{row.get('line_total')}")

    # ================================================================
    #  AND THE RULES THEMSELVES, called directly - the two things the
    #  wire cannot reach: a typed price and a typed wording surviving
    #  a basis change made in the same breath.
    # ================================================================
    tenancy.set_current_pharmacy(shop_id)
    db = SessionLocal()
    tenancy.stamp(db)
    try:
        product = db.query(models.Product).filter(
            models.Product.id == boxed_id).first()
        user = db.query(models.User).filter(
            models.User.username == "guardbasis").first()
        row = quotes.start(db, user=user, customer_name="Guard Clinic Two",
                           currency_code="USD")

        # ---- 9. A PRICE THEY TYPED IN THE SAME BREATH IS THEIRS ----
        #
        # Switching to units AND naming a figure is a negotiated unit price,
        # not an invitation to overwrite it from the catalogue. A quotation
        # that cannot hold a typed price is not a quotation.
        theirs = 0.35
        typed = quotes.add_line(db, row, product_id=boxed_id, quantity=100,
                                sold_as="pack")
        quotes.reprice(typed, sold_as="unit", unit_price=theirs,
                       product=product)
        db.flush()
        if abs((typed.unit_price or 0) - theirs) > 0.005:
            bad.append(
                f"a price typed while changing the basis was overwritten from "
                f"the catalogue: asked for {theirs}, the line holds "
                f"{typed.unit_price}")

        # ---- 10. A HAND-TYPED WORDING IS LEFT ALONE ----
        #
        # Their own quotation carries "AMP", "1L" and "200ML", none of which
        # come out of a catalogue. Re-pricing must not tidy those away.
        mine = quotes.add_line(db, row, product_id=boxed_id, pack="200ML",
                               quantity=4, sold_as="pack")
        quotes.reprice(mine, sold_as="unit", product=product)
        db.flush()
        if (mine.pack or "") != "200ML":
            bad.append(
                f"a wording somebody typed themselves was replaced when the "
                f"basis changed: 200ML became {mine.pack!r}")
    finally:
        db.rollback()
        db.close()

    return bad



PLANTS = {
    "a unit line priced at the pack price": (
        "backend/app/services/quotation.py",
        '    return float(product.per_unit() if on == "unit"\n'
        '                 else (product.unit_price or 0.0))',
        "    return float(product.unit_price or 0.0)",
    ),
    "the basis ignored when the price is copied": (
        "backend/app/services/quotation.py",
        "    on = basis(sold_as, product)\n"
        "    shelf = catalogue_price(product, on)",
        '    on = basis(sold_as, product)\n'
        '    shelf = catalogue_price(product, "pack")',
    ),
    "a basis change that leaves the old price standing": (
        "backend/app/services/quotation.py",
        "        if moved and product is not None and unit_price is None:\n"
        "            item.unit_price = round(catalogue_price(product, want), 4)",
        "        if False and product is not None and unit_price is None:\n"
        "            item.unit_price = round(catalogue_price(product, want), 4)",
    ),
    # THE PLANT HERE IS THE PRICE LOSING TO THE BASIS, not the other way
    # round. Re-pricing from the catalogue before applying a typed figure is
    # harmless - the typed figure lands last and wins - so a plant that only
    # widens that condition changes nothing anybody can see, and a plant with
    # no effect is not a test. The real failure is a basis that OWNS the
    # price: "they changed the basis, so the catalogue decides", which reads
    # like consistency and silently throws away a negotiated figure.
    "a typed price losing to the basis that was changed with it": (
        "backend/app/services/quotation.py",
        "    if unit_price is not None:\n"
        "        item.unit_price = round(float(unit_price), 4)",
        "    if unit_price is not None and sold_as is None:\n"
        "        item.unit_price = round(float(unit_price), 4)",
    ),
    "a hand-typed wording tidied away": (
        "backend/app/services/quotation.py",
        '            if (item.pack or "") in ("", pack_label(product, other)):',
        "            if True:",
    ),
    "the pack wording left on a unit line": (
        "backend/app/services/quotation.py",
        '    if on == "unit":\n        return unit_word(product)',
        '    if on == "unit" and False:\n        return unit_word(product)',
    ),
    "a one-per-pack product defaulted to packs": (
        "backend/app/services/quotation.py",
        "    if product is not None and product.per_pack <= 1:\n"
        '        return "unit"',
        "    if False:\n"
        '        return "unit"',
    ),
    "a unit price printed at two places it does not fit in": (
        "backend/app/services/quotation_doc.py",
        "    if quantity is not None and total is not None:\n"
        "        if abs(shown * float(quantity) - float(total)) < 0.005:\n"
        "            return _money(shown, currency)",
        "    if quantity is not None and total is not None:\n"
        "        if True:\n"
        "            return _money(shown, currency)",
    ),
    "the basis never reaching the paper": (
        "backend/app/services/quotation.py",
        '            "sold_as": (item.sold_as or "pack"),',
        '            "sold_as": "pack",',
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a quotation cannot honestly say packs or units")
        for line in bad:
            print(f"  - {line}")
        return 1
    print(f"ok   {PACKS} packs of {PER_PACK} at {PACK_PRICE:.2f} and {UNITS} "
          f"single units both come to {PACK_PRICE * PACKS:.2f}; switching a "
          f"basis re-prices the line and re-words its Unit column, a typed "
          f"price and a typed wording survive it, a one-per-pack product "
          f"quotes in units, a line that says nothing is a pack line, and "
          f"the paper says which")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8")
        if "\r\n" in text:
            # THIS REPO IS MIXED. An anchor written with \n matches nothing in
            # a CRLF file, and the guard reports STALE while the product is
            # untouched.
            old = old.replace("\n", "\r\n")
            new = new.replace("\n", "\r\n")
        if text.count(old) != 1:
            print(f"  STALE  {name}: anchor appears {text.count(old)} times")
            missed.append(name)
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the module being planted, so re-running `faults()`
            # here would test the copy in memory; and a .pyc written from
            # planted source outlives the restore and fails the next honest
            # run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
