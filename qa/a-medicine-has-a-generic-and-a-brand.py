"""A medicine is filed under what it is and what it is called, and an old
one does not lose the only name it has.

WHAT WAS ASKED FOR

    "we should also be able to add the generic name and brand name when
     adding a new product in the product adding modal, actually we should
     remove the 'name' entirely and put the generic and the brand name"

One free-text `name` had to carry both, and usually the strength and the
pack with them - "AMARIL 1MG TABS 30S(GLIMEPIRIDE)". A dispenser looking for
glimepiride had to know somebody typed it in brackets, and nothing in the
record could tell a brand from a molecule.

WHAT WAS NOT DONE, AND WHY IT IS THE POINT OF THIS GUARD

`name` was not removed. 379 places read it, the label prints it and a claim
carries it; it is also the only one of the three that every existing product
has. So the FORM lost it and the COLUMN did not: the server composes it from
the two new fields.

That leaves one way to do real damage, and it is not the new products. It is
the 18,330 old ones, which have neither a generic nor a brand. Compose a
name from two empty strings and a pharmacist editing a BIN LOCATION - on a
form where nobody typed a name at all - blanks the only name that medicine
has, on the shelf, on the label and on every claim after it. Check 3 is that
case and the plant is that mistake.

AND THE SEARCH HAS TO READ THE NEW COLUMNS. A field nobody can search by is
a field nobody will fill in.
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-generic-brand-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models                                       # noqa: E402
from app.database import Base, engine                        # noqa: E402

Base.metadata.create_all(engine)

ROUTER = ROOT / "backend" / "app" / "routers" / "stock_router.py"
SEARCH = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"
FORM = ROOT / "frontend" / "src" / "pages" / "Stock.tsx"


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    compose = models.Product.compose_name

    # ---- 1. THE TWO FACTS ARE KEPT AS TWO FACTS ------------------------
    for column in ("generic_name", "brand_name"):
        say(column in models.Product.__table__.columns,
            f"a product has a {column}")

    # ---- 2. AND THE ONE NAME IS BUILT FROM THEM ------------------------
    say(compose("AMARIL", "GLIMEPIRIDE") == "AMARIL (GLIMEPIRIDE)",
        f"both together read brand first, molecule after "
        f"(got {compose('AMARIL', 'GLIMEPIRIDE')!r})")
    say(compose("", "PARACETAMOL") == "PARACETAMOL",
        f"a generic on its own has no empty bracket "
        f"(got {compose('', 'PARACETAMOL')!r})")
    say(compose("PANADO", "") == "PANADO",
        f"and so does a brand on its own (got {compose('PANADO', '')!r})")
    say(compose("ASPIRIN", "aspirin") == "ASPIRIN",
        f"a brand that IS the molecule is not said twice "
        f"(got {compose('ASPIRIN', 'aspirin')!r})")

    # ---- 3. THE ONE THAT MATTERS ---------------------------------------
    #
    # Every product in the live catalogue is this case.
    say(compose("", "", "ELTROXIN 100MCG TABS 28S") == "ELTROXIN 100MCG TABS 28S",
        f"a product with NEITHER keeps the name it already had "
        f"(got {compose('', '', 'ELTROXIN 100MCG TABS 28S')!r})")
    say(compose("", "", "") == "",
        "and nothing at all composes to nothing, so the caller can refuse it")

    # AND THE ENDPOINT THAT EDITS ONE MUST ACT ON THAT.
    router = ROUTER.read_text(encoding="utf-8")
    body = router[router.find("def update_product"):]
    body = body[:body.find("\n@router")] if "\n@router" in body else body
    composed = re.search(r"compose_name\(([^)]*)\)", body, re.S)
    say(composed is not None,
        "the edit endpoint composes the name rather than taking one typed")
    if composed:
        say("product.name" in composed.group(1),
            "and passes the name already on the row as the fallback, so an "
            "edit that touches neither field cannot blank it")
        say(re.search(r"if composed:\s*\n\s*product\.name", body) is not None,
            "and only writes it when there is something to write")

    # ---- 4. A FIELD NOBODY CAN SEARCH IS A FIELD NOBODY FILLS IN -------
    search = SEARCH.read_text(encoding="utf-8")
    # To the closing bracket in COLUMN ONE, not to the first `)` in the
    # block - the comment inside it explains the naming with examples like
    # "AMARIL (GLIMEPIRIDE)", and a lazy `[^)]*` stopped at the first of
    # those and read an empty list of fields.
    at = search.find("MEDICINE_FIELDS")
    end = search.find("\n)", at) if at >= 0 else -1
    said = search[at:end] if at >= 0 and end > at else ""
    for column in ("generic_name", "brand_name"):
        say(f"Product.{column}" in said,
            f"the dispensary search looks at {column}")

    # ---- 5. AND THE FORM ASKS FOR THEM, NOT FOR A NAME -----------------
    form = FORM.read_text(encoding="utf-8")
    code = re.sub(r"\{/\*.*?\*/\}", "", form, flags=re.S)
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    say('value={form.generic_name}' in code and 'value={form.brand_name}' in code,
        "the product form asks for the generic and the brand")
    say('value={form.name}' not in code,
        "and no longer asks anybody to type the composed name themselves")

    return wrong


PLANTS = {
    # THE DAMAGING ONE: compose with no fallback, so an ordinary edit of an
    # old product blanks its name.
    "blank": (ROUTER,
              "        body.brand_name, body.generic_name, product.name or \"\")",
              "        body.brand_name, body.generic_name, \"\")"),
    # Write it whether or not there was anything to compose from.
    "always": (ROUTER,
               "    if composed:\n        product.name = composed",
               "    product.name = composed"),
    # The new columns unsearchable.
    "unsearchable": (SEARCH, "    Product.generic_name,\n    Product.brand_name,\n", ""),
}


def plant(which: str) -> int:
    target, before, after = PLANTS[which]
    # RESTORED BYTE FOR BYTE - see the sibling guards. `read_text`
    # translates newlines in and `newline=""` writes them back as
    # held, so a CRLF repo came back LF and every planted file was
    # left "modified" with no content change at all.
    raw = target.read_bytes()
    was = raw.decode("utf-8")
    flat = was.replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    print("  " + (said[0].strip() if said else run.stdout[-300:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL {len(wrong)} thing(s) wrong with the generic and the "
              f"brand")
        return 1
    print("\nok   a medicine has a generic and a brand, and an old one keeps "
          "its name")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
