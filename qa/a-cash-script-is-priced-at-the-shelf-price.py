# -*- coding: utf-8 -*-
"""The strip under the dispensary table prices a cash script at its price.

WHAT WENT WRONG, BECAUSE THIS GUARD EXISTS FOR ONE SPECIFIC MISTAKE

`/api/script-totals` is read three times over by the console: the figures under
the table, the printed price quote, and the price sticker. For a while it
answered **a gross of nought** for every cash script, so the strip said

    This script sells at 14.31 below cost.   Gross -   Cost 14.31   Margin -14.31

on any medicine at all, and the printed quote offered the patient their
medicine for 0.00.

The cause was one word. `totals["gross"]` had been changed from the line's
gross to what the two payers between them hand over - `claimable` plus the
patient's portion, which is the right figure on a scheme line because it keeps
the MMAP excess in and leaves the scheme's discount out. The test for when that
does not apply was `no_claim`: a line a dispenser marked as not going to the
scheme.

THERE ARE TWO WAYS A LINE IS PRICED WITH NO SCHEME, and that is only the first.
The other is that the patient has no medical aid at all - `aid` is None, so
`price_line` was handed no scheme whatever the flag said - and that is MOST
SCRIPTS IN A ZIMBABWEAN PHARMACY. On those lines `claimable` and the portion
are both zero, and zero is what the footer showed.

WHAT THIS HOLDS

  a cash script costs its price   gross is the shelf price times the quantity,
                                  and a product that sells above cost does not
                                  report a loss.

  the patient pays all of it      a cash patient is not short of anything; they
                                  are buying the medicine. `patient_pays` is
                                  the whole of it, because the printed quote
                                  and the Finish dialog both read that field.

  a scheme script still adds up    claim + patient_pays = gross, to the cent.
                                  This is the property the broken change was
                                  made to establish, and fixing the cash path
                                  must not cost it.

  the fee is still carried        a scheme's professional fee is in gross and
                                  reported separately, which is why the footer
                                  can be made to agree with its own rows.

    python -E qa/a-cash-script-is-priced-at-the-shelf-price.py
    python -E qa/a-cash-script-is-priced-at-the-shelf-price.py --plant
"""
import logging
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import warnings

logging.disable(logging.WARNING)
warnings.filterwarnings("ignore")

ROOT = pathlib.Path(__file__).resolve().parents[1]


def newest_copy() -> tuple[pathlib.Path | None, str]:
    found = [p for p in (ROOT / "backend").glob("*.db")
             if p.stat().st_size > 1_000_000
             and "before-" not in p.name and p.name != "profile.db"]
    if not found:
        return None, "no development database to copy"
    src = max(found, key=lambda p: p.stat().st_mtime)
    dst = pathlib.Path(tempfile.gettempdir()) / "rx-cash-script.db"
    shutil.copyfile(src, dst)
    return dst, src.name


COPY, WHICH = newest_copy()
if COPY is None:
    print(f"  --   {WHICH}; the strip was not priced")
    sys.exit(0)

os.environ["DATABASE_URL"] = f"sqlite:///{COPY.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient                      # noqa: E402
from sqlalchemy import text as sa_text                         # noqa: E402

from app import auth, branch_scope, models, tenancy            # noqa: E402
from app.database import SessionLocal                          # noqa: E402
from app.main import app                                       # noqa: E402

#: Set on the throwaway copy only, and gone with the temporary file.
PASSWORD = "cash-script-guard-on-a-throwaway-copy"

failures: list[str] = []


def check(ok: bool, message: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {message}")
    if not ok:
        failures.append(message)


def prepare():
    """A signed-in dispensary, three priced medicines, and a scheme."""
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    with tenancy.unscoped(), branch_scope.every_branch():
        user = (db.query(models.User)
                .filter(models.User.username == "admin").first())
        if user is None:
            raise RuntimeError(f"no 'admin' user in {WHICH}")
        user.password_hash = auth.hash_password(PASSWORD)
        db.commit()
        # Priced ABOVE cost, so a loss reported on one is the guard's whole
        # point rather than an honest warning about a badly priced line.
        goods = db.execute(sa_text(
            "SELECT id, name, unit_price, cost_price, units_per_pack "
            "FROM products "
            "WHERE pharmacy_id = :shop AND active = 1 "
            "  AND unit_price > 0 AND cost_price > 0 "
            "  AND unit_price > cost_price "
            "LIMIT 3"), {"shop": user.pharmacy_id}).fetchall()
        if not goods:
            raise RuntimeError(
                f"nothing in {WHICH} with a price above its cost, so a "
                f"below-cost warning could not be told from the truth")
        scheme = db.execute(sa_text(
            "SELECT id, name FROM medical_aids LIMIT 1")).first()
    db.close()

    client = TestClient(app)
    got = client.post("/api/auth/login",
                      json={"username": "admin", "password": PASSWORD})
    if got.status_code != 200:
        raise RuntimeError(f"could not sign in to the copy of {WHICH}: "
                           f"{got.text[:160]}")
    return client, {"Authorization": f"Bearer {got.json()['access_token']}"}, \
        goods, scheme


def priced(client, headers, items, scheme_id):
    got = client.post("/api/script-totals", headers=headers,
                      json={"items": items, "medical_aid_id": scheme_id})
    if got.status_code != 200:
        raise RuntimeError(f"/api/script-totals refused: {got.text[:200]}")
    return got.json() or {}


def quoted_fee(product_id: int, scheme_id: int) -> tuple[float, float, float]:
    """What `pricing.price_line` quotes for 10 units of a 7.50 medicine.

    Driven against the pricing service itself rather than a screen, because
    this is the arithmetic every quote, estimate and coverage panel is
    derived from, and the fee was being added here.
    """
    from app.models import MedicalAid, Product
    from app.services import pricing
    db = SessionLocal()
    # STAMPED, because an unstamped session reads nothing and a probe that
    # reaches past the tenant reads somebody else's shop. See
    # a-probe-must-run-scoped.
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        # The same medicine the rest of this guard prices, fetched the way
        # `prepare` fetches it - by its id, inside the same scope.
        with tenancy.unscoped(), branch_scope.every_branch():
            product = db.get(Product, int(product_id))
            aid = db.get(MedicalAid, int(scheme_id))
            if product is None or aid is None:
                raise RuntimeError(
                    "no priced product or scheme to quote against")
            line = pricing.price_line(db, product, 10, aid)
            shelf = round(product.per_unit() * 10, 2)
        return round(line.gross, 2), round(line.dispensing_fee, 2), shelf
    finally:
        db.close()


def main() -> int:
    client, headers, goods, scheme = prepare()

    # ---- nothing quotes a fee nothing charges --------------------------
    #
    # "THIS CAN NEVER EXIST, THERE IS NO DISPENSARY FEE IN OUR SYSTEM" -
    # said of a ZWG25.78 on the price-quote panel, and correct. A sale is
    # billed at `billed_per_unit() * quantity` everywhere one is written,
    # and a claim asks for the sale's own line total. The fee was added into
    # `price_line`'s gross, which is upstream of the quote, the estimate,
    # the coverage panel, the levy base and the claimable figure - so every
    # one of them asked a patient for more than the till would take.
    print("\nno quote carries a fee no sale charges")
    gross, fee, shelf = quoted_fee(goods[0][0], scheme[0])
    check(abs(fee) < 0.005,
          f"a scheme line quotes no dispensing fee (quoted {fee:.2f})")
    check(abs(gross - shelf) < 0.011,
          f"and its gross is the shelf price the till will bill: "
          f"{shelf:.2f} (quoted {gross:.2f})")
    panel = (pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
             / "pages" / "Repeats.tsx").read_text(encoding="utf-8")
    check("<dt>Dispensing fee</dt>" not in panel,
          "and the price-quote panel has no row for one")

    print("\na cash script costs its price")
    for pid, name, price, cost, per_pack in goods:
        quantity = 2
        answer = priced(client, headers,
                        [{"product_id": pid, "quantity": quantity}], None)
        totals = answer.get("totals") or {}
        gross = float(totals.get("gross") or 0)
        want = round(float(price) / max(int(per_pack or 1), 1) * quantity, 2)
        check(abs(gross - want) < 0.011,
              f"{(name or '')[:22]:22s} {quantity} at {price} is a gross of "
              f"{want:.2f} (got {gross:.2f})")
        check(not answer.get("warning"),
              f"{(name or '')[:22]:22s} sells above cost, so nothing warns "
              f"of a loss (said {answer.get('warning') or 'nothing'!r})")

    print("\nthe patient pays all of it")
    pid, name, price, cost, per_pack = goods[0]
    answer = priced(client, headers, [{"product_id": pid, "quantity": 3}], None)
    totals = answer.get("totals") or {}
    gross = float(totals.get("gross") or 0)
    pays = float(totals.get("patient_pays") or 0)
    check(abs(pays - gross) < 0.011,
          f"a cash patient hands over the whole {gross:.2f}, which is what "
          f"the printed quote and the Finish dialog read (got {pays:.2f})")
    check(float(totals.get("claim") or 0) == 0.0,
          "and no scheme is asked for anything")

    print("\na scheme script still adds up")
    if scheme is None:
        print("  --   no medical aid on this database; the scheme half was "
              "not priced")
    else:
        answer = priced(client, headers,
                        [{"product_id": g[0], "quantity": 2} for g in goods],
                        scheme[0])
        totals = answer.get("totals") or {}
        gross = float(totals.get("gross") or 0)
        claim = float(totals.get("claim") or 0)
        pays = float(totals.get("patient_pays") or 0)
        check(gross > 0, f"{scheme[1][:18]} prices the script (got {gross})")
        check(abs((claim + pays) - gross) < 0.011,
              f"what the scheme is asked for plus what the member pays is the "
              f"gross: {claim:.2f} + {pays:.2f} = {gross:.2f}")
        # BOTH OF THESE USED TO ASSERT THE OPPOSITE, and they were wrong.
        #
        # They required a professional fee to be carried, and required a
        # scheme script to gross MORE than the same basket for cash "by the
        # fee". That is the fault, not the rule: no sale this product writes
        # charges a dispensing fee. `prescriptions_router` bills
        # `billed_per_unit() * quantity` and nothing else, whoever is paying.
        # A fee is the FUNDER'S figure and arrives in their adjudication.
        #
        # So the medicine costs what the medicine costs. Putting a patient's
        # scheme card on the counter does not make their script dearer, and a
        # strip that said it did overstated a 28.00 script as 42.00.
        check(float(totals.get("fee") or 0) < 0.005,
              f"no professional fee is added to the price (got "
              f"{totals.get('fee')}) - it is the funder's figure, not ours")
        cash = float((priced(client, headers,
                             [{"product_id": g[0], "quantity": 2}
                              for g in goods], None).get("totals")
                      or {}).get("gross") or 0)
        check(abs(gross - cash) < 0.011,
              f"and the same basket grosses the same on a scheme as for cash "
              f"({gross:.2f} against {cash:.2f}) - a scheme card changes who "
              f"pays, not what it costs")

    print()
    if failures:
        print(f"FAIL {len(failures)} thing(s) wrong with the strip:")
        for line in failures:
            print("       " + line)
        return 1
    print("ok   a cash script is priced at the shelf price, and a scheme "
          "script adds up")
    return 0


PLANTS = {
    # THE FEE PUT BACK INTO THE ARITHMETIC. It was never charged by
    # anything, so every figure derived from `gross` - the quote, the
    # estimate, the coverage panel, the levy base, the claimable - asked a
    # patient for more than the till would take. Seen as ZWG25.78 on the
    # price-quote panel, which is `professional_fee` at 46% of 56.00.
    "the professional fee added back into the quoted gross": (
        "backend/app/services/pricing.py",
        "    fee = 0.0",
        "    fee = professional_fee(model, medicine)"),
    # And the row that displayed it.
    "the dispensing-fee row back on the price-quote panel": (
        "frontend/src/pages/Repeats.tsx",
        "                    <div><dt>The scheme pays</dt>",
        "                    <div><dt>Dispensing fee</dt>"
        "<dd>{money(quote.dispensing_fee)}</dd></div>\n"
        "                    <div><dt>The scheme pays</dt>"),
    # THE ORIGINAL BUG, restored: the strip asked `no_claim` only, and so
    # priced every CASH script - a patient with no scheme at all - at a
    # claimable of nought. Gross came out nought and the printed quote
    # offered the medicine for 0.00.
    "the strip asking `no_claim` instead of whether a scheme priced it": (
        "backend/app/routers/dispensing_extras_router.py",
        "        billed = round(priced.base_price, 2)",
        "        billed = (round(priced.gross, 2) if no_claim\n"
        "                  else round(priced.claimable + priced.patient_portion, 2))"),
    # The same mistake in the patient's own figure, which is the one the
    # printed quote and the Finish dialog read.
    "the patient's share taken from a portion no scheme set": (
        "backend/app/routers/dispensing_extras_router.py",
        '            "levy": patient_share,',
        '            "levy": round(priced.gross if no_claim '
        'else priced.patient_portion, 2),'),
    # And the fault that followed it: pricing the line at anything that
    # carries the funder's professional fee, which no sale charges.
    # WAS: billed from `claimable + patient_portion` instead of
    # `base_price`. That plant stopped biting the day the fee left
    # `price_line`, because with no fee and no markup the two are the same
    # number - the guard was right to say nothing. Its fault is now planted
    # where it starts, in `pricing.py` above, which does bite.
    #
    # What is still worth planting here is the OTHER way the strip can
    # inflate a scheme line: billing the scheme's gross rather than what the
    # till charges. A markup is zero today and would make them differ again.
    "a scheme line billed at the scheme's gross rather than the shelf": (
        "backend/app/routers/dispensing_extras_router.py",
        "        billed = round(priced.base_price, 2)",
        "        billed = round(priced.gross + 5.0, 2)"),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once "
                  f"({text.count(old)})")
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)     # the child makes its own copy
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    try:
        sys.exit(main())
    except RuntimeError as exc:
        print(f"FAIL the strip could not be priced: {exc}")
        sys.exit(1)
