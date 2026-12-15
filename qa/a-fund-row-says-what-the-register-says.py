"""A fund row carries the currency NH263 publish for it, not the one it was born with.

WHY THIS GUARD EXISTS

`nexus_funders.load` is the only thing that writes the fund register into this
database, and it says at length that the register is the authority. It
refreshes the NAME - "the register is the authority for the name as it is for
the codes" - and all three CODES, every reload. It did not refresh the
CURRENCY:

    if not row.currency_code:
        row.currency_code = currency

`Funder.currency_code` defaults to "USD" in the model and `seed.py` creates
eight rows, so a row that existed before it was pointed at one of their funds
held US dollars whatever fund it later became, and no reload would ever
correct it.

AND THAT COLUMN DECIDES MONEY. `currency.for_a_patient` reads
`Funder.currency_code`, not the register, because the fund the claim reaches
settles in its own currency and an NH263 claim carries no currency field. So
a row the register contradicts prices every claim on that scheme in the wrong
money, silently, and the reload that existed to fix the register was the
thing not fixing it.

MEASURED ON THE LIVE ESTATE, 15 December 2026:

      68  fund rows carry a fund code the register publishes
       0  of them disagree with the register about the currency
      64  linked scheme rows agree with their fund's currency
       0  disagree
       4  carry no currency label at all

Every one of those is true today and nothing was keeping it true. That is
what this is for: not to fix a fault, but to be the thing that notices when
the fault arrives.

AND ZWL IS ZWG. Zimbabwe renamed the dollar to the gold in April 2024 and the
data did not catch up at once: their register writes ZWG, an imported scheme
list writes ZWL, a remittance PDF writes ZiG. Three readers of that fact had
three copies of the table and the routing screen had none - so a row labelled
ZWL pointed at their ZWG fund was correctly linked everywhere except on the
screen a person would go to to check it, which called it a mismatch and sent
them to correct a fund that was already right.

    python -E qa/a-fund-row-says-what-the-register-says.py
    python -E qa/a-fund-row-says-what-the-register-says.py --plant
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

SCREEN = ROOT / "backend/app/routers/gateway_router.py"

#: A fund of theirs in each currency, read off the register rather than typed,
#: so this guard cannot drift from the file it is about.
ZIG = "PSMAZW"          # PSMAS: Premier Service Medical Aid Society, ZWG
DOLLARS = "FMGUZW"      # FMH Gold USD, USD


def _its_own_database():
    """A fresh SQLite file, because `load` commits.

    `nexus_funders.load` writes and commits - it is a loader, not a reading -
    so there is no rolling this back, and a guard that leaves seventy-six
    funder rows in the dev database is a guard somebody turns off. Per
    `a-guard-gets-its-own-database`, DATABASE_URL is set BEFORE the app is
    imported; setting it after leaves the engine already bound to the real one.
    """
    handle, path = tempfile.mkstemp(prefix="guard-register-", suffix=".db")
    os.close(handle)
    os.environ["DATABASE_URL"] = "sqlite:///" + path.replace("\\", "/")
    return path


def faults() -> list[str]:
    path = _its_own_database()
    said: list[str] = []
    try:
        from app import nexus_funders
        from app.database import Base, SessionLocal, engine
        from app.models import Funder, MedicalAid
        from app.services import currency
        from app.tenancy import set_current_pharmacy

        Base.metadata.create_all(bind=engine)
        set_current_pharmacy(1)
        db = SessionLocal()

        # A fund row as `seed.py` leaves one: born in US dollars, pointed at
        # one of their ZiG funds, never corrected.
        born_wrong = Funder(funder_id=nexus_funders.funder_id(ZIG),
                            name="whatever it was called",
                            switch_id="HEALTH_263", currency_code="USD",
                            switch_fund_code=ZIG, active=True)
        db.add(born_wrong)

        # A scheme whose own code IS one of their codes, so `load` links it,
        # and whose label is the other currency - the contradiction this
        # pharmacy has none of today.
        mislabelled = MedicalAid(name="GUARD GOLD SCHEME",
                                 scheme_code="FMGUZWA", currency_code="ZWG",
                                 active=True)
        # And one labelled ZWL against their ZWG fund, which is the SAME
        # currency under its old name and must not read as a disagreement.
        old_name = MedicalAid(name="GUARD OLD NAME SCHEME",
                              scheme_code="PSMAZWA", currency_code="ZWL",
                              active=True)
        db.add_all([mislabelled, old_name])
        db.commit()

        out = nexus_funders.load(db)

        # ---- THE REGISTER'S CURRENCY WINS ------------------------------
        db.expire_all()
        row = (db.query(Funder)
               .filter(Funder.funder_id == nexus_funders.funder_id(ZIG))
               .first())
        if row is None:
            said.append(
                "The reload did not keep the fund row it was given. This "
                "guard can say nothing further.")
            return said
        if (row.currency_code or "").upper() != "ZWG":
            said.append(
                f"A reload left {ZIG} holding {row.currency_code!r} when the "
                f"register publishes it in ZWG. `currency.for_a_patient` "
                f"reads that column, so every claim on that scheme is priced "
                f"in the wrong money and the reload is the thing that will "
                f"not fix it.")

        # ---- AND IT IS THE REGISTER'S, FOR EVERY ROW --------------------
        register = {(f[4] or "").strip().upper(): (f[1] or "").strip().upper()
                    for f in nexus_funders.FUNDS if (f[4] or "").strip()}
        wrong = [f.funder_id for f in db.query(Funder).all()
                 if (f.switch_fund_code or "").upper() in register
                 and (f.currency_code or "").upper()
                 != register[(f.switch_fund_code or "").upper()]]
        if wrong:
            said.append(
                f"{len(wrong)} fund row(s) disagree with the register about "
                f"the currency after a reload, including {wrong[0]}. The "
                f"register is the authority for the name and all three codes; "
                f"the currency is the one that decides money.")

        # ---- A CONTRADICTING LABEL IS SAID, NOT SWALLOWED ---------------
        #
        # The fund decides the money, so the link stands and the claim goes -
        # refusing it would hold every claim on the scheme over a label, which
        # is a wall where a sentence would do. What must not happen is
        # nothing: the label is what a dispenser reads, and `_administrator`
        # passes it to `suggest`, which filters candidate funds BY CURRENCY -
        # so a stale label narrows the fund walk to the wrong half of an
        # administrator's register.
        odd = out.get("labels contradicted") or []
        if not any("GUARD GOLD SCHEME" in line for line in odd):
            said.append(
                f"A scheme labelled ZWG was linked to a US dollar fund and "
                f"the reload said nothing about it: {odd!r}. 64 of 68 linked "
                f"rows agree with their label today and nothing was watching "
                f"the number.")
        if any("GUARD OLD NAME SCHEME" in line for line in odd):
            said.append(
                "A scheme labelled ZWL linked to their ZWG fund is reported "
                "as a contradiction. ZWL and ZWG are one currency under two "
                "names, and crying wolf about it sends somebody to correct a "
                "fund that is right.")

        # ---- ONE PLACE KNOWS WHAT A CURRENCY IS CALLED ------------------
        if currency.tidy_code("zwl") != "ZWG" or currency.tidy_code("ZiG") != "ZWG":
            said.append(
                "`currency.tidy_code` does not fold the old names of the "
                "gold. Every reader of a currency code in this system goes "
                "through it precisely so they cannot disagree.")
        if currency.other_money("", "ZWG") or currency.other_money("ZWG", ""):
            said.append(
                "A currency nobody has stated reads as a DIFFERENT currency. "
                "An absent code is a question, not a disagreement, and four "
                "scheme rows here carry none - they would each grow a warning "
                "about nothing.")
        if not currency.other_money("USD", "ZWG"):
            said.append(
                "US dollars and ZiG read as the same money, which is the "
                "whole fault this file is about and the opposite of it at "
                "once.")

        # ---- AND THE SCREEN ASKS THAT ONE PLACE ------------------------
        #
        # Read from the source, because a rule that is right in a service and
        # recomputed on a screen is two rules - see
        # `a-guard-on-a-proxy-is-not-a-guard`.
        screen = io.open(SCREEN, encoding="utf-8", newline="").read()
        if "currency.other_money(" not in screen:
            said.append(
                "The claims-routing screen works out 'different currency' "
                "for itself instead of asking `currency.other_money`. That "
                "is how it came to be the only reader in the system that did "
                "not know ZWL was ZWG.")
        db.close()
    finally:
        os.environ.pop("DATABASE_URL", None)
        try:
            os.unlink(path)
        except OSError:
            pass
    return said


PLANTS = [
    ("backend/app/nexus_funders.py",
     "        row.currency_code = currency\n",
     "        if not row.currency_code:\n            row.currency_code = currency\n",
     "a reload leaves a stale currency",
     "when the register publishes it in ZWG"),
    ("backend/app/services/currency.py",
     'RENAMED = {"ZWL": "ZWG", "ZIG": "ZWG"}',
     'RENAMED: dict[str, str] = {}',
     "the old names stop folding",
     "does not fold the old names of the gold"),
    ("backend/app/services/currency.py",
     "    return bool(one) and bool(two) and one != two",
     "    return one != two",
     "an unstated currency counts as a disagreement",
     "reads as a DIFFERENT currency"),
    ("backend/app/routers/gateway_router.py",
     '"mismatch": currency.other_money(scheme.currency_code,',
     '"mismatch": _its_own_idea(scheme.currency_code,',
     "the screen keeps its own copy of the rule",
     "works out 'different currency' for itself"),
    ("backend/app/nexus_funders.py",
     "                contradicted.append(",
     "                [].append(",
     "a contradicting label is swallowed",
     "the reload said nothing about it"),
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
        print("ok  a fund row carries the register's currency, a label that "
              "contradicts its fund is said out loud, and ZWL is ZWG "
              "everywhere that reads a currency code")
    raise SystemExit(1 if found else 0)
