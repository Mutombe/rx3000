"""A scanned pack must arrive complete, because nothing asks twice now.

WHY THIS GUARD EXISTS

Scanning a pack at a dispensing bench used to be two requests:

    POST /api/scan            named the medicine
    GET  /api/products/{id}   fetched the whole record to draw the line

and the second one is the product RECORD PAGE's endpoint - every batch in
stock, forty stock movements, and two aggregate sums over every dispensing and
every sale of that line, ever. To put one row in a basket.

A round trip to the hosted API costs about 220ms before it does anything at
all; that is measured against an endpoint which returns one dict and touches
no database. So every pack scanned cost over half a second of a dispenser's
time, and the slower half of it ran a report nobody read.

The second request is gone. `addItem(res.product)` now draws the line from
what the scan itself answered.

WHAT THAT MAKES FRAGILE

`_product_brief` is named for what it used to be: thirteen fields. If anybody
trims it back towards that name, the dispensary does not fail - it draws a
line with no price, no pack size and no branch figure, and it says nothing at
all, because a missing field in TypeScript at runtime is simply undefined.
The basket would look right and bill wrong.

So this holds the scan to the medicine search, which is the path the basket
already took happily and the one `addItem` was written against. Not to the
front end's `Product` interface: that declares `mmap_price`, which no schema
defines, no endpoint sends and no screen reads, so the search has never sent
it either and demanding it of the scan would demand more than the path it
replaced.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "backend"))


def faults() -> list[str]:
    bad: list[str] = []
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import SessionLocal
    from app import auth, models, tenancy

    s = SessionLocal()
    try:
        shop = s.query(models.Pharmacy).first()
        if shop is None:
            print("   no pharmacy in this database; nothing to scan.")
            return bad
        tenancy.set_current_pharmacy(shop.id)
        who = (s.query(models.User)
               .filter(models.User.role == "admin").first())
        if who is None:
            print("   nobody to scan as.")
            return bad
        head = {"Authorization": f"Bearer {auth.create_token(who, s)}"}

        pack = (s.query(models.Product)
                .filter(models.Product.barcode.isnot(None),
                        models.Product.barcode != "").first())
        if pack is None:
            print("   no product carries a barcode here.")
            return bad

        client = TestClient(app)
        answer = client.post("/api/scan",
                             json={"code": pack.barcode, "context": "dispense"},
                             headers=head)
        if answer.status_code != 200:
            bad.append(f"a scan of a real barcode answered "
                       f"{answer.status_code}, not 200")
            return bad
        scanned = (answer.json() or {}).get("product") or {}
        if not scanned:
            bad.append("the scan named no product at all")
            return bad

        # The shape the basket already accepted, from the search.
        found = client.get(
            f"/api/dispensing/products?q={pack.name[:6]}", headers=head).json()
        searched = (found or [{}])[0] if isinstance(found, list) else {}
        if not searched:
            print("   the search found nothing to compare against; "
                  "checking the scan on its own.")
            searched = {}

        short = [f for f in searched if f not in scanned]
        if short:
            bad.append("a scanned pack arrives without what the search sends, "
                       "so a basket line drawn from it is incomplete: "
                       + ", ".join(sorted(short)))

        # The three the basket cannot do without, named rather than counted:
        # a line with no price bills nothing, and a line with no branch figure
        # is the "5 in stock" that the counter then refuses.
        for field in ("unit_price", "pack_size", "here"):
            if field not in scanned:
                bad.append(f"a scanned pack carries no {field!r}")

        print(f"   the search sends {len(searched)} fields, "
              f"the scan {len(scanned)}; here={scanned.get('here')}")

        # And the front end must not have gone back to asking twice.
        page = os.path.join(ROOT, "frontend", "src", "pages", "Dispense.tsx")
        with open(page, encoding="utf-8") as fh:
            tsx = fh.read()
        where = tsx.find("async function scanPack")
        # To the function's own closing brace, not a guessed number of
        # characters: this guard first failed on its own explanatory comment
        # pushing the line it was looking for past a 3000-character window.
        body = ""
        if where >= 0:
            depth, i = 0, tsx.index("{", where)
            start = i
            while i < len(tsx):
                if tsx[i] == "{":
                    depth += 1
                elif tsx[i] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            body = tsx[start:i + 1]
        # WITHOUT ITS COMMENTS. The code explains why the second request was
        # removed, and it names the endpoint to do so - which this guard read
        # as the request being back. A comment mentioning an endpoint is not a
        # call to it.
        code = re.sub(r"/\*.*?\*/", " ", body, flags=re.S)
        code = re.sub(r"//[^\n]*", " ", code)
        if not body:
            bad.append("scanPack has gone from Dispense.tsx; "
                       "this guard no longer watches anything")
        elif "/api/products/" in code:
            bad.append("scanPack fetches /api/products/{id} again - the second "
                       "round trip is back, and it is the product record "
                       "page's endpoint")
        elif "addItem(res.product)" not in code:
            bad.append("scanPack no longer draws the line from the scan's own "
                       "answer; check what it fetches instead")
    finally:
        s.close()
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("PASS  a scanned pack arrives complete, in one trip.")
        return 0
    print("FAIL  a scan no longer answers with everything the basket needs.")
    for line in bad:
        print("  - " + line)
    return 1


def plant() -> int:
    """Trim the scan back towards its old name and prove this catches it."""
    import subprocess

    target = os.path.join(ROOT, "backend", "app", "routers", "scan_router.py")
    with open(target, encoding="utf-8") as fh:
        was = fh.read()

    broken = was.replace(
        '''    shown = schemas.ProductOut.model_validate(p, from_attributes=True)
    said = shown.model_dump()''',
        '''    said = {"id": p.id, "name": p.name, "barcode": p.barcode,
            "nappi_code": p.nappi_code, "schedule": p.schedule}''')
    if broken == was:
        print("PLANT could not find the serialiser to trim.")
        return 1

    try:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(broken)
        done = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                              capture_output=True, text=True)
        caught = done.returncode != 0
        print((done.stdout or done.stderr).strip()[-700:])
    finally:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(was)

    if caught:
        print("PLANT ok: a scan trimmed back to a name and a barcode is caught.")
        return 0
    print("PLANT FAILED: the basket would have been handed a half-product.")
    return 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
