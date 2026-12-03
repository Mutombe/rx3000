# -*- coding: utf-8 -*-
"""One bag, one set of labels — whatever else is on the script.

THE COMPLAINT

"They dispense a script with three lines of medicine. Maybe the claim goes
through, maybe it does not, and they reverse it. Next time they serve the same
patient they take two of the lines off and dispense just the one. When they
print the label for that latest claim with the one item, it produces multiple
labels with the other medicine they did in the previous claim, which they have
reversed."

WHAT IT IS

A label is printed for a DISPENSING and was fetched for a SCRIPT.

    GET /api/prescriptions/{id}/labels

walked `rx.items` — every line ever written on that script — and for each one
took `item.dispensings[-1]`, the newest dispensing of that line whether or not
it stands. So the second bag, holding one medicine, printed three stickers:
one right, and two naming medicine that went back on the shelf when the first
claim was reversed. Both of those stickers carry the patient's name, the
dispensing date and a batch number, and the box they would go on is not in the
bag.

Two different screens reach it:

  the dispensary   prints the moment a script is finished, through
                   `printRxLabels` -> `sendLabels(rxId)`, with no word about
                   WHICH dispensing had just happened
  the reprint      the dispensing history, a will-call bag and a dispensing's
                   own page all carry a button reading "Print the labels for
                   this dispensing", and all three passed only the script

Note that `Dispensing.reversed_at` is NOT what makes those two lines stale.
Reversing a claim, or voiding the sale, leaves the dispensing row standing —
measured on the live estate, 0 dispensings carry `reversed_at` while 20 claims
do. So "skip the reversed ones" is not the fix on its own; the sale behind the
bag has to be looked at too.

WHAT IS ASSERTED, by dispensing through the real route twice

  the second bag prints one label    the thing that was reported
  and it is the right medicine       a count of one proves nothing if it is
                                     the wrong sticker
  a bag is reprintable by name       `?sale_id=` gives back exactly that
                                     bag's labels, months later
  the first bag still prints three   the fix must not quietly stop printing
                                     labels for a script of three
  a voided bag prints nothing        the medicine went back on the shelf
  an undispensed script still        the preview before anything is
  previews every line                dispensed is unchanged
  the dispensary says which bag      the screen passes the sale it just
                                     made, rather than hoping

    python -E qa/a-label-prints-only-this-dispensing.py
    python -E qa/a-label-prints-only-this-dispensing.py --plant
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
    """A throwaway copy of the development database.

    Copied rather than used, because this guard dispenses twice and voids a
    sale, and a guard that moves real stock is a guard nobody runs twice.
    """
    found = [p for p in (ROOT / "backend").glob("*.db")
             if p.stat().st_size > 1_000_000
             and "before-" not in p.name and p.name != "profile.db"]
    if not found:
        return None, "no development database to copy"
    src = max(found, key=lambda p: p.stat().st_mtime)
    dst = pathlib.Path(tempfile.gettempdir()) / "rx-label-one-bag.db"
    shutil.copyfile(src, dst)
    raw = sqlite3.connect(dst)
    # A line has to be dispensable twice for the reported sequence to exist
    # at all: three lines, reversed, then one of them again.
    raw.execute("UPDATE prescription_items SET repeats_allowed = 9, "
                "repeats_used = 0, next_repeat_date = NULL")
    raw.commit()
    raw.close()
    return dst, src.name


COPY, WHICH = newest_copy()
if COPY is None:
    print(f"  --   {WHICH}; no labels were printed")
    sys.exit(0)

os.environ["DATABASE_URL"] = f"sqlite:///{COPY.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient                      # noqa: E402
from sqlalchemy import text as sa_text                          # noqa: E402

from app import auth, branch_scope, models, tenancy             # noqa: E402
from app.database import SessionLocal                           # noqa: E402
from app.main import app                                        # noqa: E402

PASSWORD = "label-one-bag-guard-on-a-throwaway-copy"

failures: list[str] = []


def check(ok: bool, message: str, why: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {message}")
    if not ok:
        failures.append(message)
        if why:
            print(f"       {why}")


def prepare():
    """Signed in, and the shop this is happening in."""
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
    db.close()
    client = TestClient(app)
    got = client.post("/api/auth/login",
                      json={"username": "admin", "password": PASSWORD})
    if got.status_code != 200:
        raise RuntimeError(f"could not sign in to the copy of {WHICH}: "
                           f"{got.text[:200]}")
    return client, {"Authorization": f"Bearer {got.json()['access_token']}"}, shop


def a_script_of(client, headers, how_many: int, shop: int):
    """A fresh script of stocked, priced lines, waiting to be dispensed.

    Written through the real route, so it carries a real script number and is
    the same record a dispenser would be looking at.

    INPUT, not the end state under test: nothing here writes a dispensing, a
    sale or a label. The thing being checked is what comes back AFTER the
    real route has dispensed it.
    """
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            goods = db.execute(sa_text(
                "SELECT id FROM products WHERE pharmacy_id = :shop "
                "  AND active = 1 AND quantity_on_hand > 40 AND unit_price > 0 "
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
            patient_id = patient.id
            doctor = db.query(models.Doctor).first()
            if doctor is None:
                raise RuntimeError(f"no prescriber on file in {WHICH}")
            doctor_id = doctor.id
    finally:
        db.close()

    made = client.post("/api/prescriptions", headers=headers, json={
        "patient_id": patient_id, "doctor_id": doctor_id,
        "items": [{"product_id": gid, "quantity": 2,
                   "dosage_instructions": "One twice a day",
                   "repeats_allowed": 9, "repeat_interval_days": 0}
                  for (gid,) in goods],
    })
    if made.status_code not in (200, 201):
        raise RuntimeError(f"the script could not be written: {made.text[:300]}")
    rx = made.json()
    lines = [(i["id"], (i.get("product_name") or "").strip())
             for i in rx["items"]]
    if not all(name for _, name in lines):
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        try:
            with tenancy.unscoped(), branch_scope.every_branch():
                held = db.get(models.Prescription, rx["id"])
                lines = [(i.id, (i.product.name or "").strip())
                         for i in held.items]
        finally:
            db.close()
    return rx["id"], lines


def dispense(client, headers, rx_id, item_ids):
    got = client.post(f"/api/prescriptions/{rx_id}/dispense", headers=headers,
                      json={"item_ids": item_ids, "send_anyway": True,
                            "pharmacist_initial": "KD", "script_sighted": True,
                            "id_verified": True, "prescriber_verified": True})
    if got.status_code != 200:
        raise RuntimeError(f"the dispensing was refused: {got.text[:300]}")
    return got.json()


def labels(client, headers, rx_id, query=""):
    got = client.get(f"/api/prescriptions/{rx_id}/labels{query}",
                     headers=headers)
    if got.status_code != 200:
        raise RuntimeError(f"the labels could not be read: {got.text[:300]}")
    return got.json()


def reverse_the_claim(sale_id: int) -> None:
    """The claim taken back, with the dispensings left standing.

    Written the way the live estate actually looks - `Claim.reversed_at` set
    and `Dispensing.reversed_at` not - because that is the half that made the
    obvious fix ("skip reversed dispensings") no fix at all.
    """
    from datetime import datetime
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            claim = (db.query(models.Claim)
                     .filter(models.Claim.sale_id == sale_id).first())
            if claim is not None:
                claim.status = "reversed"
                claim.reversed_at = datetime.utcnow()
            sale = db.get(models.Sale, sale_id)
            if sale is not None:
                sale.status = "void"
            db.commit()
    finally:
        db.close()


def bag_dispensings(sale_id: int) -> set[int]:
    """The dispensing rows that went out on one bag."""
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            return {int(d.id) for d in db.query(models.Dispensing)
                    .filter(models.Dispensing.sale_id == int(sale_id)).all()}
    finally:
        db.close()


def run() -> None:
    client, headers, shop = prepare()

    # ---------------------------------------------- the reported sequence
    rx_id, lines = a_script_of(client, headers, 3, shop)
    three = [i for i, _ in lines]
    first = dispense(client, headers, rx_id, three)

    was = labels(client, headers, rx_id, f"?sale_id={first['id']}")
    check(len(was) == 3,
          "a script of three dispensed whole prints three labels",
          f"it printed {len(was)}. The fix must not stop a three-line bag "
          f"getting three stickers")

    # The claim is taken back and the bag is void. The dispensing rows stand.
    reverse_the_claim(first["id"])

    # And now the same script again, with two lines taken off the screen.
    one = [three[0]]
    second = dispense(client, headers, rx_id, one)
    now = labels(client, headers, rx_id, f"?sale_id={second['id']}")

    check(len(now) == 1,
          "the second bag, of one medicine, prints one label",
          f"it printed {len(now)} - "
          + ", ".join(sorted({l['product_name'] for l in now}))
          + ". The extra stickers name medicine from the reversed claim, "
            "carry this patient's name and a batch number, and belong to no "
            "box in the bag")
    if now:
        wanted = lines[0][1]
        got = (now[0]["product_name"] or "").strip()
        check(got == wanted,
              "and it is the medicine that was actually dispensed",
              f"the sticker says {got!r} and the bag holds {wanted!r}")

    # ------------------- an older bag reprints the dispensing IT was, not
    # the newest one of that line.
    #
    # The same medicine is supplied again a week later, so the line now has
    # two dispensings that both stand. Reprinting the earlier bag has to put
    # that bag's own date and batch on the sticker: the newest would quietly
    # restamp an old label with today.
    third = dispense(client, headers, rx_id, one)
    held = bag_dispensings(second["id"])
    newer = bag_dispensings(third["id"])
    older = labels(client, headers, rx_id, f"?sale_id={second['id']}")
    check(len(older) == 1 and older[0].get("dispensing_id") in held,
          "an older bag reprints its own dispensing, not the newest one",
          f"the sticker names dispensing {older[0].get('dispensing_id') if older else None} "
          f"- the bag holds {sorted(held)} and the newest is {sorted(newer)}. "
          f"A reprint that restamps an old label with today's batch and date "
          f"is a traceability record that disagrees with itself")

    # ------------------------------- the same bag, asked for by name later
    #
    # This is what the reprint button on the dispensing history has to be able
    # to do: print THAT bag, not the script it came from.
    again = labels(client, headers, rx_id,
                   f"?dispensing_id={sorted(held)[0]}" if held
                   else f"?sale_id={second['id']}")
    check([(l["product_name"] or "").strip() for l in again] == [lines[0][1]],
          "a bag can be reprinted by name, and gives back only its own labels",
          f"it gave back {len(again)}: "
          + ", ".join(sorted({(l['product_name'] or '').strip()
                              for l in again})))

    # ------------------------------------------- a bag that was taken back
    gone = labels(client, headers, rx_id, f"?sale_id={first['id']}")
    check(len(gone) == 0,
          "a voided bag prints no labels at all",
          f"it printed {len(gone)}. That medicine is back on the shelf")

    # ----------------------------- and with nothing said, the newest bag
    plain = labels(client, headers, rx_id)
    check([(l["product_name"] or "").strip() for l in plain] == [lines[0][1]]
          and (not plain or plain[0].get("dispensing_id") in newer),
          "asked about the script alone, it answers with the newest bag",
          f"it answered with {len(plain)} labels - "
          + ", ".join(sorted({(l['product_name'] or '').strip()
                              for l in plain}))
          + f" - rather than the one medicine in the bag that was actually "
            f"dispensed")

    # ------------------------- a script nobody has dispensed still previews
    fresh_id, fresh_lines = a_script_of(client, headers, 2, shop)
    preview = labels(client, headers, fresh_id)
    check(len(preview) == len(fresh_lines),
          "a script not yet dispensed still previews every line",
          f"it previewed {len(preview)} of {len(fresh_lines)}. The reprint "
          f"dialog is also how somebody looks at a label before the medicine "
          f"goes in the bag")

    # ---------------------------------- the dispensary says which bag it is
    #
    # The server cannot fix this on its own: `printRxLabels` is called the
    # instant a script is finished, when the newest bag IS the one that was
    # just made - but the same screen's buttons print again minutes later,
    # and a reprint from the history is about a bag chosen by hand.
    screen = (ROOT / "frontend/src/pages/Dispense.tsx").read_text(
        encoding="utf-8", errors="replace")
    body = screen[screen.index("async function printRxLabels"):]
    body = body[:body.index("\n  }")]
    check("sendLabels(rxId, { saleId" in body,
          "the dispensary tells the server which bag it just dispensed",
          "`printRxLabels` sends only the script id, so the labels it prints "
          "are whatever the server decides is newest - which is a guess on a "
          "screen that knows the answer")

    run_file = (ROOT / "frontend/src/labelRun.ts").read_text(
        encoding="utf-8", errors="replace")
    check("/labels${scope(run)}" in run_file,
          "and `sendLabels` carries it through to the server",
          "`labelRun.sendLabels` has no way to name a bag, so every screen "
          "that prints a label is asking about a whole script")

    printer = (ROOT / "frontend/src/hooks/useLabelPrinter.ts").read_text(
        encoding="utf-8", errors="replace")
    check("saleId: saleId ?? null" in printer,
          "the reprint button prints the dispensing it is sitting on",
          "the button says \"Print the labels for this dispensing\" and "
          "passes only the prescription, so a row in the history reprints "
          "every line the script has ever carried")


def plant() -> None:
    """Break it on purpose, four ways, and check each is caught."""
    import re
    targets = {
        "the route goes back to walking every line on the script": (
            "backend/app/routers/prescriptions_router.py",
            lambda s: s.replace(
                "    items = _labelled_items(db, rx, wanted, bag, one, stands)",
                "    items = [i for i in rx.items if not wanted or i.id in wanted]"),
        ),
        "a reversed or voided bag's dispensing is labelled anyway": (
            "backend/app/routers/prescriptions_router.py",
            lambda s: s.replace(
                "        dispensing = _label_dispensing(db, item, bag, one, stands)",
                "        dispensing = item.dispensings[-1] if item.dispensings else None"),
        ),
        "the dispensary stops saying which bag": (
            "frontend/src/pages/Dispense.tsx",
            lambda s: s.replace(
                "sendLabels(rxId, { saleId: saleId ?? null })",
                "sendLabels(rxId)"),
        ),
        "`sendLabels` drops the bag on the floor": (
            "frontend/src/labelRun.ts",
            lambda s: s.replace("${scope(run)}", ""),
        ),
    }
    caught = 0
    for what, (rel, hurt) in targets.items():
        path = ROOT / rel
        before = path.read_text(encoding="utf-8")
        after = hurt(before)
        if after == before:
            print(f"  PLANT NOT APPLIED  {what}")
            print("       the source it rewrites is no longer there, so this "
                  "plant proves nothing")
            continue
        path.write_text(after, encoding="utf-8")
        try:
            # A FRESH PROCESS. This one has already imported the module being
            # rewritten, so re-running in here would check the old bytes -
            # `a-plant-needs-a-fresh-process`.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            got = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                 capture_output=True, text=True, env=env,
                                 cwd=str(ROOT))
            if got.returncode == 0:
                print(f"  ESCAPED  {what}")
            else:
                caught += 1
                print(f"  caught   {what}")
        finally:
            path.write_text(before, encoding="utf-8")
    print(f"\n{caught}/{len(targets)} plants caught")
    sys.exit(0 if caught == len(targets) else 1)


if __name__ == "__main__":
    if "--plant" in sys.argv:
        plant()
    print(__doc__.strip().splitlines()[0])
    run()
    print()
    if failures:
        print(f"{len(failures)} of the things a label must be are not true:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print("One bag, one set of labels.")
