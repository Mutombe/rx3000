"""A supplier carries what paying them and declaring them needs.

WHAT WAS ASKED, by the accountants on 10 December 2026, setting up the
creditors section for the first time:

    "For Creditors we also need to register all of our suppliers into the
     system, we need to create vendor numbers, put their Vat and Tin
     numbers, addresses, contact details and bank details"

WHAT THE RECORD HELD. The supplier register was built for BUYING - who to
ring, where to send the money, how long the terms are. None of this was
anywhere, and a VAT invoice from a supplier whose VAT number the system
does not hold cannot be supported in a ZIMRA return, so it was living in
the spreadsheet this is supposed to replace.

TWO TRAPS THIS HOLDS SHUT

  1. A FIELD THAT CAN BE WRITTEN AND NOT READ. `SupplierOut` carries its
     own comment about this, because it happened before with the bank
     account: "ACCEPTED ON THE WAY IN AND NEVER RETURNED ... so a pharmacy
     could record the new account number and then had no way to read it
     back and check it - which is the entire point of recording it." A VAT
     number in a write-only box is worth nothing on the day ZIMRA asks.

  2. AN EDITOR THAT LISTS ITS FIELDS BY HAND. The form built its state by
     naming each field; anything not named read as empty when the dialog
     opened and was saved back as empty. It spreads BLANK now, so a field
     on the record is a field the form carries.

AND WHOSE ACCOUNT IT IS. `account_number` is the number money is sent to,
and the form already warns that a wholesaler changing its bank account is
indistinguishable from a fraudster pretending to. A clerk can only tell
them apart against something, and a number matches nothing on its own - so
the account NAME is recorded beside it.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-supplier-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, schemas, tenancy                       # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402

Base.metadata.create_all(engine)

#: Everything the accountants named, in the words they named it.
THEY_ASKED_FOR = {
    "vendor_number": "ZP-10042",
    "vat_number": "10034567",
    "tin_number": "2000412345",
    "address": "14 Simon Mazorodze Rd, Southerton, Harare",
    "bank_account_name": "Zimpharm Wholesalers (Pvt) Ltd",
    "bank_name": "CBZ Bank",
    "bank_branch": "Kwame Nkrumah",
}

FORM = "frontend/src/pages/Suppliers.tsx"


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    db = job_session()
    shop = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)

    # ---- 1. IT CAN BE SET WHEN THE SUPPLIER IS REGISTERED ------------
    #
    # Not only as an edit afterwards: a bookkeeper types these off the
    # statement in front of them, and a register full of half-made
    # suppliers is what making them an afterthought produces.
    missing = [f for f in THEY_ASKED_FOR
               if f not in schemas.SupplierBase.model_fields]
    say(not missing,
        f"a supplier can be registered with all of it at once "
        f"(missing {missing or 'none'})")

    body = schemas.SupplierBase(name="Zimpharm Wholesalers",
                                contact_person="R. Chikomo",
                                phone="+263242700111",
                                email="accounts@zimpharm.co.zw",
                                account_number="02214560120034",
                                payment_terms="30 days",
                                **THEY_ASKED_FOR)
    made = models.Supplier(**body.model_dump())
    db.add(made)
    db.commit()
    db.refresh(made)

    # ---- 2. AND READ BACK, WHICH IS THE POINT OF RECORDING IT --------
    out = schemas.SupplierOut.model_validate(made)
    blank = [f for f, v in THEY_ASKED_FOR.items()
             if str(getattr(out, f, "") or "") != v]
    say(not blank,
        f"and every one of them is returned, not write-only "
        f"(wrong or empty: {blank or 'none'})")
    say(str(getattr(out, "account_number", "")) == "02214560120034",
        "the bank account still reads back too")

    # ---- 3. THE ACCOUNT HAS A NAME, WHICH IS THE FRAUD CHECK ---------
    say("bank_account_name" in schemas.SupplierOut.model_fields,
        "the bank account carries whose name it is, so a change can be "
        "checked against something rather than taken on trust")

    # ---- 4. THE FORM DOES NOT DROP WHAT IT WAS NOT TOLD ABOUT --------
    form = (ROOT / FORM).read_text(encoding="utf-8")
    say("{ ...BLANK,\n" in form or "...BLANK," in form,
        "the editor builds its state from the blank record outwards, so a "
        "new field is carried rather than silently emptied")
    shown = [f for f in THEY_ASKED_FOR if f"form.{f}" in form]
    say(len(shown) == len(THEY_ASKED_FOR),
        f"and every field has a box on the form "
        f"({len(shown)} of {len(THEY_ASKED_FOR)})")

    # ---- 5. FOUND BY THE NUMBER ON THE STATEMENT ---------------------
    say("s.vendor_number" in form,
        "a supplier can be searched for by their vendor number, which is "
        "what a statement is headed with")

    db.close()
    return wrong


PLANTS = {
    "writeonly": ("backend/app/schemas.py",
                  "    vendor_number: str = \"\"\n    vat_number: str = \"\"",
                  "    vat_number: str = \"\""),
    "noname": ("backend/app/models.py",
               "    bank_account_name = Column(String(120), default=\"\")",
               "    bank_account_name_removed = Column(String(120), "
               "default=\"\")"),
    "handlisted": ("frontend/src/pages/Suppliers.tsx",
                   "    ? { ...BLANK,\n        name: supplier.name,",
                   "    ? { name: supplier.name,"),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    raw = target.read_bytes()
    flat = raw.decode("utf-8").replace("\r\n", "\n")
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
    if said:
        print("  " + said[0].strip())
    else:
        # IT DID NOT FAIL A CHECK, IT FELL OVER. Still a detection, but a
        # different one, and printing the last line of stdout here made a
        # crash look like a passing check scrolled into view.
        last = [ln for ln in (run.stderr or "").strip().splitlines() if ln]
        print(f"  the run could not finish: {last[-1] if last else '?'}")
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
        print(f"\nFAIL a supplier cannot be paid or declared from what is on "
              f"file ({len(wrong)} wrong)")
        return 1
    print("\nok   a supplier carries their vendor number, their tax numbers, "
          "where they are and whose bank account it is")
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
