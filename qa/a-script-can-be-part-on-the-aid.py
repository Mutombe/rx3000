# -*- coding: utf-8 -*-
"""Two medicines on the medical aid, two at the till, one dispensing.

WHAT THIS IS FOR

A script is not all-or-nothing. A scheme may not cover one of four medicines,
or the patient may rather pay cash for one than spend their benefit on it. Until
this worked the dispenser had to write the script twice.

`PrescriptionItem.no_claim` has been the column for it from the start, and
`claims_engine.claimable_lines` has always honoured it - "sending those to the
funder either overclaims, which is fraud, however accidental". What was missing
was any way to SAY so at the moment it is decided, which is when the bag is
handed over. `DispenseRequest.not_on_aid` is that way.

WHAT MUST BE TRUE, AND WHY EACH ONE IS HERE

  the claim covers only what was ticked     anything else bills a medical aid
                                            for medicine the patient is paying
                                            cash for.

  the claim is raised FOR what was ticked   both claim-raising paths wrote
                                            `sale.total` into `amount_claimed`.
                                            On a whole-script claim that is the
                                            same number; on a mixed one it
                                            records the funder as asked for the
                                            cash lines too, and reconciles
                                            against that for months.

  the till is owed both parts               the lines off the aid in full, plus
                                            whatever the scheme left on the
                                            ones that stayed. This is the
                                            figure the cashier asks for and the
                                            patient hands over.

  the estimate agrees with the dispensing   to the cent. The dispenser reads the
                                            estimate out loud to the patient
                                            before the medicine goes. A figure
                                            contradicted thirty seconds later
                                            at the till is worse than no figure.

  nothing ticked means no claim             a claim with no lines is not a
                                            smaller claim. It is a request to a
                                            medical aid to pay for nothing, and
                                            `claim_switch` would send it.

  a client with no opinion changes nothing  the desktop app updates on its own
                                            schedule. A build that does not
                                            know about this field sends None,
                                            and None must not un-mark a line
                                            somebody marked cash on the script.

    python -E qa/a-script-can-be-part-on-the-aid.py
    python -E qa/a-script-can-be-part-on-the-aid.py --plant
"""
import logging
import os
import pathlib
import shutil
import sqlite3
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
    dst = pathlib.Path(tempfile.gettempdir()) / "rx-part-on-the-aid.db"
    shutil.copyfile(src, dst)
    # Repeats reset so a line can be dispensed more than once across the
    # scenarios below, and every flag cleared so the fixture starts from the
    # state an untouched script is actually in.
    raw = sqlite3.connect(dst)
    raw.execute("UPDATE prescription_items SET repeats_allowed = 9, "
                "repeats_used = 0, next_repeat_date = NULL, no_claim = 0")
    raw.commit()
    raw.close()
    return dst, src.name


COPY, WHICH = newest_copy()
if COPY is None:
    print(f"  --   {WHICH}; the split was not dispensed")
    sys.exit(0)

os.environ["DATABASE_URL"] = f"sqlite:///{COPY.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient                      # noqa: E402
from sqlalchemy import text as sa_text                         # noqa: E402

from app import auth, branch_scope, models, tenancy            # noqa: E402
from app.database import SessionLocal                          # noqa: E402
from app.main import app                                       # noqa: E402
from app.services import claims_engine, till                   # noqa: E402

PASSWORD = "part-on-the-aid-guard-on-a-throwaway-copy"

failures: list[str] = []


def check(ok: bool, message: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {message}")
    if not ok:
        failures.append(message)


def a_script_of(how_many: int, scheme_id: int, shop: int) -> tuple:
    """A fresh script of `how_many` stocked, priced lines on that scheme.

    BUILT, NOT FOUND. The development database has no four-line script whose
    every medicine is in stock and priced, and a guard that silently skipped
    for want of one would be a guard that never ran. What it builds is INPUT -
    a script waiting to be dispensed - and not the end state being tested:
    nothing here sets a claim, a sale or a flag, which is the shape of fixture
    that waves a broken feature through.

    The patient has nothing on their allergy record, so the dispensing is
    refused for the thing under test and not by a real clinical guard.
    """
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            goods = db.execute(sa_text(
                "SELECT id FROM products WHERE pharmacy_id = :shop AND active = 1 "
                "  AND quantity_on_hand > 40 AND unit_price > 0 "
                "LIMIT :n"), {"shop": shop, "n": how_many}).fetchall()
            if len(goods) < how_many:
                raise RuntimeError(
                    f"{WHICH} has only {len(goods)} active, priced, stocked "
                    f"products; {how_many} are needed")
            patient = next(
                (p for p in db.query(models.Patient)
                 .filter(models.Patient.pharmacy_id == shop).all()
                 if not (p.allergies or "").strip()), None)
            if patient is None:
                raise RuntimeError(f"every patient in {WHICH} has an allergy "
                                   f"recorded; one without is needed")
            patient.medical_aid_id = scheme_id
            patient.medical_aid_number = "SPLIT0119"
            patient.dependent_code = "00"
            rx = models.Prescription(patient_id=patient.id, pharmacy_id=shop,
                                     status="active")
            db.add(rx)
            db.flush()
            for (gid,) in goods:
                db.add(models.PrescriptionItem(
                    prescription_id=rx.id, product_id=gid, quantity=2,
                    dosage_instructions="One twice a day",
                    repeat_interval_days=30, supply_days=30, pharmacy_id=shop))
            db.commit()
            rx_id = rx.id
            rx = db.get(models.Prescription, rx_id)
            lines = [(i.id, i.product_id,
                      f"{i.product.name} {i.product.strength or ''}".strip(),
                      round(i.product.per_unit() * 2, 2)) for i in rx.items]
            return rx_id, patient.id, lines
    finally:
        db.close()


def prepare():
    """A signed-in dispensary and a scheme whose terms are on file."""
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
        shop = user.pharmacy_id
        # RECORDED TERMS, because without them the honest answer is that nobody
        # knows what the scheme leaves until the claim is answered - the
        # patient owes the whole bill, and the split this guard is about would
        # be invisible in every figure.
        scheme = next((a for a in db.query(models.MedicalAid).all()
                       if claims_engine.recorded_terms(a) is not None), None)
        if scheme is None:
            raise RuntimeError(f"no scheme in {WHICH} has its terms recorded, "
                               f"so no shortfall can be worked out")
        scheme_id, scheme_name = scheme.id, scheme.name
    db.close()

    client = TestClient(app)
    got = client.post("/api/auth/login",
                      json={"username": "admin", "password": PASSWORD})
    if got.status_code != 200:
        raise RuntimeError(f"could not sign in to the copy of {WHICH}: "
                           f"{got.text[:160]}")
    return client, {"Authorization": f"Bearer {got.json()['access_token']}"}, \
        scheme_id, scheme_name, shop


def dispense(client, headers, rx_id, item_ids, not_on_aid, scheme_id):
    body = {"item_ids": item_ids,
            "claim": {"medical_aid_id": scheme_id,
                      "member_number": "SPLIT0119", "dependent_code": "00"},
            "pharmacist_initial": "KD", "script_sighted": True,
            "id_verified": True, "prescriber_verified": True}
    if not_on_aid is not None:
        body["not_on_aid"] = not_on_aid
    got = client.post(f"/api/prescriptions/{rx_id}/dispense",
                      headers=headers, json=body)
    if got.status_code != 200:
        raise RuntimeError(f"the dispensing was refused: {got.text[:300]}")
    return got.json()["id"]


def read_sale(sale_id: int):
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            sale = db.get(models.Sale, sale_id)
            claim = (db.query(models.Claim)
                     .filter(models.Claim.sale_id == sale_id).first())
            covers = [(x.product.name or "") for x
                      in claims_engine.claimable_lines(sale)]
            # THE CLAIM AS IF ANSWERED. The scheme in the development data has
            # no fund code, so the claim stays here - and a claim nobody has
            # answered rightly leaves the WHOLE bill with the patient, which
            # would hide the split in `owed_on`. Flipped to a status the till
            # counts, to read the figure a cashier will actually be shown.
            owed_held = till.owed_on(sale)
            if claim is not None:
                claim.status = "submitted"
                db.flush()
                db.refresh(sale)
            return {
                "total": round(float(sale.total or 0), 2),
                "lines": len(sale.items),
                "covers": covers,
                "asked": round(float(claim.amount_claimed or 0), 2) if claim else None,
                "approved": round(float(claim.amount_approved or 0), 2) if claim else None,
                "liable": round(float(claim.patient_liable or 0), 2) if claim else None,
                "owed_held": round(owed_held, 2),
                "owed": round(till.owed_on(sale), 2),
            }
    finally:
        db.rollback()
        db.close()


def main() -> int:
    client, headers, scheme_id, scheme_name, shop = prepare()

    # ---- the ordinary mixed script -----------------------------------
    print(f"\ntwo on {scheme_name[:20]}, two at the till")
    rx_id, patient_id, lines = a_script_of(4, scheme_id, shop)
    off = [lines[0][0], lines[1][0]]
    off_total = round(sum(a for i, g, n, a in lines if i in off), 2)
    on_total = round(sum(a for i, g, n, a in lines if i not in off), 2)
    whole = round(off_total + on_total, 2)
    for iid, gid, name, amount in lines:
        print(f"       {'till' if iid in off else 'aid '}  {name[:30]:30s} "
              f"{amount:>8.2f}")

    # The estimate the dispenser reads BEFORE the medicine goes.
    est = client.post("/api/claim-estimate", headers=headers, json={
        "patient_id": patient_id,
        "items": [{"product_id": g, "quantity": 2, "no_claim": i in off}
                  for i, g, n, a in lines]}).json()

    sale_id = dispense(client, headers, rx_id,
                       [i for i, g, n, a in lines], off, scheme_id)
    got = read_sale(sale_id)

    check(got["lines"] == 4 and got["total"] == whole,
          f"all four medicines are on the sale and it comes to {whole:.2f} "
          f"(got {got['lines']} lines, {got['total']:.2f})")
    check(len(got["covers"]) == 2,
          f"the claim covers the two that were ticked, not the script "
          f"(covers {len(got['covers'])}: {', '.join(got['covers'])})")
    check(got["asked"] == on_total,
          f"and it is raised FOR {on_total:.2f} - what the funder is asked - "
          f"not the sale's {whole:.2f} (got {got['asked']})")
    shortfall = round((got["asked"] or 0) - (got["approved"] or 0), 2)
    check(got["owed"] == round(off_total + shortfall, 2),
          f"the till is owed {off_total:.2f} off the aid plus the "
          f"{shortfall:.2f} shortfall = {off_total + shortfall:.2f} "
          f"(got {got['owed']:.2f})")
    check(got["liable"] == got["owed"],
          f"the claim's own figure for the patient agrees with the till "
          f"({got['liable']} against {got['owed']})")
    check(abs(float(est.get("patient_pays") or 0) - got["owed"]) < 0.011,
          f"and the estimate read to the patient beforehand said the same: "
          f"{est.get('patient_pays')} against {got['owed']:.2f}")
    check(abs(float(est.get("claimed") or 0) - on_total) < 0.011,
          f"the estimate asked the scheme for {on_total:.2f} too "
          f"(said {est.get('claimed')})")

    # ---- nothing on the aid at all -----------------------------------
    print("\nnothing on the aid is a cash script")
    rx2, _p2, lines2 = a_script_of(2, scheme_id, shop)
    all_off = [i for i, g, n, a in lines2]
    whole2 = round(sum(a for i, g, n, a in lines2), 2)
    sale2 = dispense(client, headers, rx2, all_off, all_off, scheme_id)
    got2 = read_sale(sale2)
    check(got2["asked"] is None,
          f"no claim is raised when the funder is asked for nothing - a claim "
          f"with no lines is a request to pay for nothing, and the switch "
          f"would send it (raised one for {got2['asked']})")
    check(got2["owed_held"] == whole2,
          f"and the patient owes the whole {whole2:.2f} at the till "
          f"(got {got2['owed_held']:.2f})")

    # ---- a client that says nothing ----------------------------------
    print("\na build that does not know about the field changes nothing")
    rx3, _p3, lines3 = a_script_of(2, scheme_id, shop)
    marked = lines3[0][0]
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        db.get(models.PrescriptionItem, marked).no_claim = True
        db.commit()
    db.close()
    sale3 = dispense(client, headers, rx3, [i for i, g, n, a in lines3],
                     None, scheme_id)
    got3 = read_sale(sale3)
    check(len(got3["covers"]) == 1,
          f"a line marked cash on the script stays cash when the request says "
          f"nothing about it (the claim covers {len(got3['covers'])} of 2)")

    print()
    if failures:
        print(f"FAIL {len(failures)} thing(s) wrong with the split:")
        for line in failures:
            print("       " + line)
        return 1
    print("ok   a script can be part on the aid and part at the till")
    return 0


PLANTS = {
    # The dispenser's answer thrown away: every line goes to the funder.
    "the request's answer ignored": (
        "backend/app/routers/prescriptions_router.py",
        "    if body.not_on_aid is not None:",
        "    if False:"),
    # THE FAULT THIS COST A MEASUREMENT TO FIND. The session is
    # `autoflush=False`, so the flag set and not flushed is invisible to every
    # query after it - and `populate_existing` reads over it from the database.
    # The claim went out covering all four lines and nothing raised.
    "the decision left pending instead of written": (
        "backend/app/routers/prescriptions_router.py",
        "        if moved:\n            db.flush()",
        "        if False:\n            db.flush()"),
    # The funder recorded as asked for the cash lines too.
    "the claim raised for the whole sale again": (
        "backend/app/services/claims_engine.py",
        "        amount_claimed=currency.from_base(asked_of_the_funder(sale), code, rate),\n"
        "        currency_code=code,\n    )",
        "        amount_claimed=currency.from_base(sale.total, code, rate),\n"
        "        currency_code=code,\n    )"),
    # A claim with no lines on it, sent to a medical aid.
    "a claim raised with nothing on it": (
        "backend/app/routers/prescriptions_router.py",
        "            and anything_for_the_funder):",
        "            and True):"),
    # The figure read to the patient before the medicine goes, claiming lines
    # the dispensing will not claim.
    "the estimate claiming a line the dispensing will not": (
        "backend/app/services/claims_engine.py",
        "        off_aid = bool(line[4]) if len(line) > 4 else False",
        "        off_aid = False"),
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
        print(f"FAIL the split could not be dispensed: {exc}")
        sys.exit(1)
