"""Where no fund answers, the scheme's own label is asked before the shelf's currency.

WHY THIS GUARD EXISTS

`currency.for_a_patient` decides what money a dispensing and its claim are
held in, and it asks the best evidence first: the fund the funder's own
platform named for this membership; the funds this scheme row links, where
they agree; the single currency an administrator settles in, read off NH263's
published register. Where all three had nothing to say it returned the BASE
currency - which is not a fact about the patient at all. It is a fact about
the shelf.

MEASURED AT CARE XPRESS, 15 December 2026:

      30  scheme rows link no fund of their own
     320  patients sit on them
     137  of those are settled by the register already - six PSMAS rows,
          whose administrator runs the single ZiG fund PSMAZW
      37  are on a row labelled in a currency that is NOT the base one,
          34 of them FMH ZWL MANUAL

Those 37 were priced in US dollars against a row that says ZiG, because a row
labelled ZWG saying nothing and a row labelled nothing saying nothing were
answered identically.

IS THE LABEL WORTH TRUSTING? It was the one thing here that could be measured,
so it was: of 68 fund rows linked to a scheme, 64 agree with that scheme's
label and NONE disagree. Wherever the label can be checked against the fund a
claim actually reaches, it is right - and `nexus_funders.load` now says so
when that stops being true. See `a-fund-row-says-what-the-register-says`.

AND IT IS STILL THE LAST THING ASKED. Two PSMAS rows at that shop are
labelled USD while NH263 publish exactly one PSMAS fund, in ZiG. The label is
weaker evidence than the funder's answer, than a linked fund, and than the
register, and promoting it above any of them would undo the fault of
9 December - a claim ROUTED to one fund and DENOMINATED off another, which
cost real money on CLM261200081.

    python -E qa/a-scheme-with-no-fund-is-not-priced-in-dollars.py
    python -E qa/a-scheme-with-no-fund-is-not-priced-in-dollars.py --plant
"""
import io
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _its_own_database():
    """A fresh SQLite file. Per `a-guard-gets-its-own-database`, before import."""
    handle, path = tempfile.mkstemp(prefix="guard-nofund-", suffix=".db")
    os.close(handle)
    os.environ["DATABASE_URL"] = "sqlite:///" + path.replace("\\", "/")
    return path


def faults() -> list[str]:
    path = _its_own_database()
    said: list[str] = []
    try:
        from datetime import datetime

        from app import branch_scope, tenancy
        from app.database import Base, SessionLocal, engine
        from app.models import (Branch, ExchangeRate, Funder, MedicalAid,
                                Patient, Pharmacy)
        from app.services import currency
        from app.tenancy import set_current_pharmacy

        Base.metadata.create_all(bind=engine)
        set_current_pharmacy(1)
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        # A tenant to hang the rows off. Every tenanted table has a real
        # foreign key to it, so a rate written against pharmacy 1 of an empty
        # database is refused by SQLite before any rule is reached.
        db.add(Pharmacy(id=1, name="GUARD PHARMACY", active=True))
        db.flush()
        db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="GUARD BRANCH",
                        active=True))
        db.flush()

        # The shop can price in ZiG, or none of this is reachable: a currency
        # with no rate on record cannot be totalled, VATed or banked, and
        # `_usable` sends it back to base for exactly that reason.
        db.add(ExchangeRate(currency_code="ZWG", units_per_base=35.0,
                            effective_from=datetime(2026, 1, 1),
                            source="guard", pharmacy_id=1))

        def a_scheme(name, label, code="", fund_currency=""):
            aid = MedicalAid(name=name, scheme_code=code or f"G{abs(hash(name)) % 9999}",
                             currency_code=label, active=True)
            db.add(aid)
            db.flush()
            if fund_currency:
                db.add(Funder(funder_id=f"NX_GUARD_{aid.id}", name=name,
                              switch_id="HEALTH_263", currency_code=fund_currency,
                              medical_aid_id=aid.id, active=True))
                db.flush()
            return aid

        def a_member(aid, named=""):
            p = Patient(first_name="GUARD", last_name="FUND", pharmacy_id=1,
                        medical_aid_id=aid.id, medical_aid_number="G1",
                        funder_fund_code=named)
            p.medical_aid = aid
            # Added, not left loose: assigning the relationship on a detached
            # object makes SQLAlchemy warn on the next flush, and a guard that
            # prints a warning every run is a guard whose output stops being
            # read.
            db.add(p)
            db.flush()
            return p

        # ---- NO FUND, A LABEL: THE LABEL ANSWERS ------------------------
        #
        # "FMH ZWL MANUAL" is the real row, 34 patients, no fund linked, and
        # First Mutual run funds in both currencies so the register cannot
        # narrow it either.
        zig = a_scheme("FMH ZWL MANUAL", "ZWG")
        got = currency.for_a_patient(db, a_member(zig))
        if got != "ZWG":
            said.append(
                f"A scheme row labelled ZWG with no fund linked is priced in "
                f"{got}. 37 patients at Care Xpress sit on four such rows, "
                f"and the base currency is a fact about the shelf rather than "
                f"about any of them.")
        # And the rate comes with it, or the claim is converted by nothing.
        code, rate = currency.for_a_claim(db, a_member(zig))
        if code != "ZWG" or abs(rate - 35.0) > 1e-9:
            said.append(
                f"The claim for that patient is raised as {code} at {rate}. A "
                f"currency with no rate behind it converts nothing, and an "
                f"NH263 claim carries no currency field - the figures go as "
                f"they are and are read in the fund's money.")

        # ---- AND ZWL IS THE SAME LABEL ---------------------------------
        old = a_scheme("GUARD OLD NAME", "ZWL")
        if currency.for_a_patient(db, a_member(old)) != "ZWG":
            said.append(
                "A row labelled ZWL is not read as ZiG. It is the same "
                "currency under the name it had before April 2024, and an "
                "imported scheme list is where that name comes from.")

        # ---- NO LABEL IS NOT A LABEL -----------------------------------
        #
        # Four rows at that shop carry no currency at all. Nothing is known
        # about them, and inventing something would be the fund lottery again
        # in a smaller costume.
        blank = a_scheme("GUARD NO LABEL", "")
        if currency.for_a_patient(db, a_member(blank)) != currency.base_code():
            said.append(
                "A scheme row with no currency label at all is priced in "
                "something other than the base currency. There is nothing to "
                "read there, and a guess would be the thing this function "
                "exists to prevent.")

        # ---- A CURRENCY THIS SHOP CANNOT PRICE IN ----------------------
        unpriceable = a_scheme("GUARD NO RATE", "ZAR")
        if currency.for_a_patient(db, a_member(unpriceable)) != currency.base_code():
            said.append(
                "A label naming a currency with no rate on record is used "
                "anyway. An unpriceable sale cannot be totalled, VATed, "
                "tendered or banked, which is worse than a held claim - the "
                "held claim says what to do about itself.")

        # ---- THE LABEL IS LAST, AND THAT IS THE POINT ------------------
        #
        # Each of these is a stronger answer than the label and must beat it.
        # Reversing any one of them re-opens 9 December: a claim routed to one
        # fund and denominated off another.
        linked = a_scheme("GUARD LINKED", "ZWG", fund_currency="USD")
        if currency.for_a_patient(db, a_member(linked)) != "USD":
            said.append(
                "A scheme row's own label beat the fund it is linked to. The "
                "fund decides the money - `claim_switch.decide` matches the "
                "sale against `Funder.currency_code` - and the label is a "
                "word beside it.")

        named_usd = a_scheme("GUARD NAMED", "ZWG", fund_currency="ZWG")
        db.add(Funder(funder_id="NX_FMGUZW_GUARD", name="FMH Gold USD",
                      switch_id="HEALTH_263", currency_code="USD",
                      switch_fund_code="FMGUZW", active=True))
        db.flush()
        if currency.for_a_patient(db, a_member(named_usd, named="FMGUZW")) != "USD":
            said.append(
                "The fund the FUNDER named did not decide the money. That is "
                "CLM261200081 exactly: the card was on FMGUZW, the record sat "
                "on a ZiG row, and 26.00 left as 910.00.")

        # PSMAS: labelled USD on two live rows, and NH263 publish one PSMAS
        # fund - PSMAZW, in ZiG. The register has to beat the label or 22 of
        # those patients go back to being asked for dollars by a ZiG vault.
        psmas = a_scheme("PSMAS MANUAL USD", "USD")
        if currency.for_a_patient(db, a_member(psmas)) != "ZWG":
            said.append(
                "A PSMAS row labelled USD is priced in US dollars. Their "
                "whole published register is one fund, PSMAZW, in ZiG - so "
                "the register knows and the label is wrong, and the label "
                "must not be asked first.")
        db.close()
    finally:
        os.environ.pop("DATABASE_URL", None)
        try:
            os.unlink(path)
        except OSError:
            pass
    return said


PLANTS = [
    ("backend/app/services/currency.py",
     "    if label:\n        return _usable(db, label)\n    return base",
     "    return base",
     "the label is thrown away again",
     "with no fund linked is priced in USD"),
    ("backend/app/services/currency.py",
     "    label = tidy_code(getattr(scheme, \"currency_code\", \"\") if scheme else \"\")",
     "    label = str(getattr(scheme, \"currency_code\", \"\") or \"\").upper()",
     "ZWL stops being read as ZiG",
     "is not read as ZiG"),
    ("backend/app/services/currency.py",
     "    if label:\n        return _usable(db, label)",
     "    if label:\n        return label",
     "an unpriceable label is used anyway",
     "with no rate on record is used"),
    ("backend/app/services/currency.py",
     "    theirs = named_fund(db, patient)\n    if theirs is not None and (theirs.currency_code or \"\").strip():",
     "    theirs = named_fund(db, patient)\n    if False:",
     "the funder's own answer is ignored",
     "did not decide the money"),
    # THE TWO THAT STOP 9 DECEMBER HAPPENING AGAIN. Each disables one of the
    # answers the label must stay below, so the label gets asked in its place.
    ("backend/app/services/currency.py",
     "    if len(codes) == 1:\n        return _usable(db, codes.pop())",
     "    if False:\n        return _usable(db, codes.pop())",
     "the label outranks the linked fund",
     "beat the fund it is linked to"),
    ("backend/app/services/currency.py",
     "            if len(theirs) == 1:\n                return _usable(db, theirs.pop())",
     "            if False:\n                return _usable(db, theirs.pop())",
     "the label outranks their register",
     "labelled USD is priced in US dollars"),
]


def plant() -> int:
    bad = 0
    for rel, find, hurt_with, label, must_say in PLANTS:
        path = ROOT / rel
        original = io.open(path, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in original else "\n"
        look = find.replace("\n", nl)
        if original.count(look) != 1:
            print(f"{label:<44} COULD NOT PLANT ({original.count(look)})")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(look, hurt_with.replace("\n", nl)))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<44} {'seen' if seen else 'MISSED'}")
            bad += 0 if seen else 1
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(original)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    found = faults()
    for line in found:
        print(" - " + line)
    if not found:
        print("ok  a scheme with no fund is priced on its own label, and the "
              "label is asked last - after the funder, the linked fund and "
              "the register")
    raise SystemExit(1 if found else 0)
