# -*- coding: utf-8 -*-
"""The strip under the script totals what the sale will actually charge.

WHAT WENT WRONG, AND IT WAS DIAGNOSED ONCE BEFORE AND FIXED THE WRONG WAY

First report: "[Gross, Margin, Cost] seem to be only correct when the patient
has no medical aid, the moment we put medical aid the numbers start to be
wrong." Three real lines on First Mutual Health:

    rows on the console   3,468.00
    footer Gross          5,202.00

The 1,734.00 that explains the gap is a PROFESSIONAL FEE, which
`pricing.price_line` estimates from the scheme's fee model. The conclusion
drawn at the time was that Gross was right and the strip was merely failing
to show its working, so a Fee cell was added and the two reconciled.

That was the wrong half. The rows were right.

NO SALE THIS PRODUCT HAS EVER WRITTEN CHARGES A DISPENSING FEE.
`prescriptions_router` bills each line as `billed_per_unit() * quantity` and
sets `sale.total` to the sum of those plus VAT. There is no fee in it. A
dispensing fee is the FUNDER'S figure - it comes back in their adjudication,
where `nexus_claim` maps `dispensingFeeAmount` onto `claim.dispensing_fee` -
and an estimate of one had leaked out of the claim and into the price of the
medicine.

Second report, from the counter, which is the one that settled it: "its doing
bad calculations you're making things up... there is no such thing as 'fee',
where did you get it". Measured on two ordinary lines on Discovery Health:

    the sale will charge      28.00
    the strip said Gross      42.00
    the strip said Margin     25.10   against a real 11.10

WHY THIS GUARD IS BEHAVIOURAL AND THE OLD ONE WAS NOT

The guard that stood here checked the SHAPE of the code: that a fee was
totalled, that Gross was built from `claimable + patient_portion`, that a
cell existed to show the fee. Every one of those passed while the strip
overstated the script by fifty per cent, because they were assertions that
the wrong arithmetic was present and correct.

So this one prices a real basket through the real endpoint and checks the
figures against what `prescriptions_router` would charge for the same basket.
A guard about arithmetic has to do the arithmetic.

    python -E qa/the-footer-adds-up-on-a-scheme-script.py
    python -E qa/the-footer-adds-up-on-a-scheme-script.py --plant
"""
import logging
import os
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"
STRIP = ROOT / "frontend" / "src" / "components" / "ScriptTotals.tsx"
SCRATCH = Path(os.environ.get("TEMP", ".")) / "rx5000-footer-guard"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def near(a: float, b: float, slack: float = 0.02) -> bool:
    return abs(a - b) <= slack


def sweep() -> None:
    print("The footer totals what the sale will charge")
    logging.disable(logging.WARNING)
    warnings.filterwarnings("ignore")

    # ITS OWN DATABASE, set before the app is imported. A behavioural guard
    # that shares the dev database writes into it.
    SCRATCH.mkdir(parents=True, exist_ok=True)
    db_file = SCRATCH / "footer.db"
    shutil.copyfile(ROOT / "backend" / "rx5000.db", db_file)
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    sys.path.insert(0, str(ROOT / "backend"))

    from fastapi.testclient import TestClient
    from app import auth, branch_scope, models, tenancy
    from app.database import SessionLocal
    from app.main import app

    password = "profile-only-not-a-real-password"
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        user = db.query(models.User).filter(
            models.User.username == "admin").first()
        user.password_hash = auth.hash_password(password)
        db.commit()
        # A scheme that HAS a fee model, because a scheme without one cannot
        # show this fault at all: the fee is nought and every formula agrees.
        scheme = db.query(models.MedicalAid).filter(
            models.MedicalAid.fee_model_id.isnot(None)).first()
        products = db.query(models.Product).filter(
            models.Product.active == 1,
            models.Product.unit_price > 0).limit(2).all()
        if scheme is None or len(products) < 2:
            report(False, "the data has no scheme with a fee model, or too "
                          "few products: this guard cannot run")
            return
        qty = 2
        # WHAT THE SALE WILL CHARGE, by the sale's own formula. Not copied
        # from the endpoint - taken from `prescriptions_router`, which builds
        # `line_total = billed_per_unit() * quantity` and totals those.
        will_charge = round(sum(round(p.per_unit() * qty, 2) for p in products), 2)
        will_cost = round(sum(round(p.unit_cost() * qty, 2) for p in products), 2)
        ids = [p.id for p in products]
        scheme_id, scheme_name = scheme.id, scheme.name
    db.close()

    client = TestClient(app)
    token = client.post("/api/auth/login", json={
        "username": "admin", "password": password}).json()["access_token"]
    head = {"Authorization": f"Bearer {token}"}

    def ask(aid_id):
        return client.post("/api/script-totals", headers=head, json={
            "items": [{"product_id": i, "quantity": qty} for i in ids],
            "medical_aid_id": aid_id}).json()

    for label, aid_id in ((f"on {scheme_name}", scheme_id), ("for cash", None)):
        reply = ask(aid_id)
        t = reply["totals"]
        print(f"  -- {label}: the sale charges {will_charge:.2f} --")

        # ---- 1. Gross is the sale ---------------------------------------
        report(near(t["gross"], will_charge),
               f"Gross {t['gross']:.2f} is what the sale will charge "
               f"({will_charge:.2f})")

        # ---- 2. no fee anywhere -----------------------------------------
        report(near(t["fee"], 0.0, 0.001),
               f"no professional fee is added to the price (fee "
               f"{t['fee']:.2f}) - it is the funder's figure, not ours")
        report(all(near(row["fee"], 0.0, 0.001) for row in reply["lines"]),
               "and no line carries one either")

        # ---- 3. the two shares add up to it ------------------------------
        both = round(t["claim"] + t["patient_pays"], 2)
        report(near(both, will_charge),
               f"what the scheme is asked for ({t['claim']:.2f}) plus what "
               f"the patient pays ({t['patient_pays']:.2f}) is {both:.2f}, "
               f"the whole script and no more")

        # ---- 4. margin is against the real gross -------------------------
        report(near(t["profit"], round(will_charge - will_cost, 2)),
               f"Margin {t['profit']:.2f} is Gross minus cost "
               f"({will_charge - will_cost:.2f}), not a margin on a figure "
               f"nobody is charged")

        # ---- 5. the rows total the footer --------------------------------
        rows = round(sum(row["gross"] for row in reply["lines"]), 2)
        report(near(rows, t["gross"]),
               f"the rows add to the footer ({rows:.2f}), which is the "
               f"complaint this whole guard exists for")

    # ---- 6. and the strip shows no fee cell -----------------------------
    front = STRIP.read_text(encoding="utf-8", errors="replace")
    report("t.fee" not in front,
           "the strip has no Fee cell in either variant")


PLANTS = [
    (ROUTER,
     "        billed = round(priced.base_price, 2)",
     "        billed = (round(priced.claimable + priced.patient_portion, 2)\n"
     "                  if on_a_scheme else round(priced.gross, 2))",
     "Gross goes back to a figure with a professional fee in it"),
    (ROUTER,
     "            totals[\"claim\"] += claim_share",
     "            totals[\"claim\"] += priced.claimable",
     "the scheme's share goes back to one that includes the fee, so the two "
     "shares no longer add up to the script"),
    (ROUTER,
     '            "fee": 0.0,',
     '            "fee": round(priced.dispensing_fee, 2),',
     "a line starts reporting a fee again"),
    (ROUTER,
     "        totals[\"cost\"] += cost",
     "        totals[\"cost\"] += cost / 2",
     "the cost is halved, so the margin flatters every script"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the anchor appears "
                  f"{text.count(anchor)} times, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS, and no bytecode. This guard imports the app, so
            # a planted module this process already loaded would be served
            # from memory, and a .pyc of it would outlive the restore.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
