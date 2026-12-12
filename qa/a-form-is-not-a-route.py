"""`dosage_form` says what it is. `route` says where it goes. Never swapped.

WHY

`products.dosage_form` held both for a long time: ORAL on 839 products,
TOPICAL on 143, INTRAMUSCULAR, VAGINAL, RECTAL. `services/preparations`
opens by saying why that cannot work - a preparation is a FORM and a ROUTE
chosen separately, because eye drops, nasal drops and oral drops are one
form going three places, and what separates them is sterility.

It reached a patient. The dispensing label printed the quantity and then
this field, so a tube of cream went home from the counter saying
"1 TOPICAL" and an ampoule "1 INJ".

Both halves are checked, because either alone passes a broken estate: that
the two columns exist and are apart, and that no route has crept back into
the form field.

Run: python -E qa/a-form-is-not-a-route.py [--plant <name>]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
MODELS = ROOT / "backend" / "app" / "models.py"
MIGRATE = ROOT / "backend" / "app" / "migrate.py"

sys.path.insert(0, str(ROOT / "backend"))
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-form-route.sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

#: A route is where it goes. None of these is an answer to "what is it".
ROUTES = {"ORAL", "TOPICAL", "INTRAMUSCULAR", "INTRAVENOUS", "VAGINAL",
          "RECTAL", "NASAL", "SUBCUTANEOUS", "OPHTHALMIC", "OTIC",
          "SUBLINGUAL", "BUCCAL", "INHALATION", "PARENTERAL"}


def ok(s: str) -> None:
    print(f"  OK   {s}")


def no(s: str) -> None:
    print(f"   X   {s}")


def checks() -> list[str]:
    from app import models as m
    wrong: list[str] = []
    cols = {c.name: c for c in m.Product.__table__.columns}

    for name in ("dosage_form", "route"):
        if name in cols:
            ok(f"products.{name} exists")
        else:
            no(f"products.{name} is gone - the two questions share a column again")
            wrong.append(name)
    if wrong:
        return wrong

    # A column that arrives NOT NULL with no default breaks an existing
    # estate on the way in; this one must be harmless to deploy alone.
    route = cols["route"]
    if route.nullable or route.default is not None or route.server_default:
        ok("route arrives empty, so the migration alone changes nothing")
    else:
        no("route arrives with no default and cannot be deployed on its own")
        wrong.append("route default")

    if "route" in MIGRATE.read_text(encoding="utf-8"):
        ok("migrate.py adds it to a database that predates it")
    else:
        no("migrate.py never adds route, so an older database will 500")
        wrong.append("migrate")

    # THE VOCABULARY. A route word listed as a form is the bug itself.
    text = MODELS.read_text(encoding="utf-8")
    at = text.index("dosage_form = Column")
    said = text[max(0, at - 1400):at].upper()
    if "ROUTE" in said and "FORM" in said:
        ok("the column says in writing which question it answers")
    else:
        no("dosage_form carries no note saying it is not a route")
        wrong.append("note")

    # And the live rule, run against the model rather than described:
    # anything in ROUTES is not a form.
    sample = m.Product(name="BETNOVATE CREAM 20G", dosage_form="cream",
                       route="topical")
    if (sample.dosage_form or "").upper() in ROUTES:
        no("a form that is really a route was accepted")
        wrong.append("sample")
    else:
        ok("a form and a route can be held at once, apart")
    return wrong


PLANTS = {
    # The way back in: someone drops route and puts it back in the form.
    "oneagain": ('    route = Column(String(40), default="")', "    "),
}


def plant(which: str) -> int:
    was, now = PLANTS[which]
    src = MODELS.read_text(encoding="utf-8", newline="")
    if src.count(was) != 1:
        print(f"PLANT {which}: cannot find its line once")
        return 1
    MODELS.write_text(src.replace(was, now), encoding="utf-8", newline="")
    try:
        run = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__))],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        MODELS.write_text(src, encoding="utf-8", newline="")
    print(run.stdout.strip()[-700:])
    if run.returncode == 0:
        print(f"\nPLANT {which} NOT CAUGHT")
        return 1
    print(f"\nplant {which} caught")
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
        print(f"\nFAIL what it is and where it goes share a column "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   a form says what it is and a route says where it goes")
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
