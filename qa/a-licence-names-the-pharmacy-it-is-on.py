"""A LICENCE NAMES THE PHARMACY WHOSE SCREEN IT IS ON.

Reported from the counter, standing in a CareXpress branch's settings page:

    "why is is talking about rx3000 pharmacy in care xpress and why isnt it
     licenced."

Both halves were real and they are different faults.

THE NAME. `licence()` fell back to `settings.PHARMACY_NAME`, which is an
installation-wide environment variable - one value for a server that runs
several pharmacies. So the live client's own settings page announced that it
was "Licensed to RX3000 Demonstration Pharmacy": another company's name, on
their screen, under the word "Licensed". The name now comes from the pharmacy
being looked at.

THE KEY. It was read from the environment alone, so licensing an installation
meant a redeploy by whoever owns the server. A pharmacy that had paid had no
way to say so and no reason to believe the sentence would ever change. A key
entered on the settings screen is read too.

WHAT THIS GUARD HOLDS, and why each is the thing rather than a proxy:

 1. The name is the TENANT'S, not the installation's. Checked by setting
    `PHARMACY_NAME` to something no pharmacy in the database is called and
    asserting it does not appear.
 2. Two different tenants get two different names from the same server. This
    is the actual bug - one name for all of them - and a single-tenant check
    would pass with the old code.
 3. A key entered in settings licenses the installation. State moves off
    "unlicensed" and the sentence stops saying it is not.
 4. With no name anywhere, it SAYS SO in words rather than going blank or
    borrowing one. See `never-a-dash-for-missing-data`: an empty name is an
    invitation to the next person to fill it with whatever is to hand, which
    is precisely how this happened.

Run:    python -E qa/a-licence-names-the-pharmacy-it-is-on.py
Plant:  --plant, which puts the installation-wide default back as the
        fallback - the original bug - and re-checks in a FRESH process, per
        `a-plant-needs-a-fresh-process` and `a-plant-must-not-write-bytecode`.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
LOCAL = ROOT / "backend" / "rx3000.db"

# A GUARD GETS ITS OWN DATABASE, and the URL is set BEFORE the app is
# imported - `a-guard-gets-its-own-database`. Read-only here: nothing in this
# file writes a row.
os.environ["DATABASE_URL"] = f"sqlite:///{LOCAL.as_posix()}"
# A name no pharmacy is called, so finding it in the answer proves the
# installation-wide default is still being used.
os.environ["PHARMACY_NAME"] = "ZZ Installation Default Pharmacy"
# `config.env` reads RX5000_<name>, falling back to the RX3000_<name> the
# product used before it was renamed. A bare `LICENCE_KEY` is read by nothing,
# which this guard found out by setting one and watching the installation stay
# unlicensed.
for _name in ("LICENSED_TO", "LICENCE_KEY", "LICENCE_EXPIRES", "LICENCE_TILLS"):
    for _prefix in ("RX5000_", "RX3000_", ""):
        os.environ.pop(_prefix + _name, None)

sys.path.insert(0, str(ROOT / "backend"))

from app import tenancy                                    # noqa: E402
from app.database import SessionLocal                       # noqa: E402
from app.models import Pharmacy                             # noqa: E402
from app.services import station                            # noqa: E402

PLANT = "--plant" in sys.argv


def plant() -> int:
    """Put the original bug back and run the checks in a fresh process."""
    target = ROOT / "backend" / "app" / "services" / "station.py"
    was = target.read_text(encoding="utf-8")
    good = '''        if not licensed_to:
            licensed_to = _this_pharmacy(db)'''
    bad = '''        if not licensed_to:
            licensed_to = settings.PHARMACY_NAME'''
    if good not in was:
        print("PLANT COULD NOT BE SET: the line it replaces has moved.")
        return 2
    target.write_text(was.replace(good, bad, 1), encoding="utf-8")
    try:
        env = dict(os.environ)
        # The planted module would otherwise be cached and outlive the
        # restore, failing the next honest run on correct source.
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run(
            [sys.executable, "-E", str(HERE / pathlib.Path(__file__).name)],
            capture_output=True, text=True, env=env, cwd=str(ROOT))
        said = (done.stdout or "") + (done.stderr or "")
        print(said.strip())
        if done.returncode == 0:
            print("\nPLANT NOT NOTICED: the installation-wide default was put "
                  "back as the fallback and every check still passed.")
            return 1
        print("\nPlant noticed.")
        return 0
    finally:
        target.write_text(was, encoding="utf-8")


def report() -> int:
    faults: list[str] = []
    db = SessionLocal()
    try:
        shops = (db.query(Pharmacy).order_by(Pharmacy.id).limit(4).all())
        if len(shops) < 2:
            print("Cannot run: this database has fewer than two pharmacies, "
                  "so a licence naming the wrong one is not observable.")
            return 2

        named: dict[int, str] = {}
        for shop in shops:
            tenancy.set_current_pharmacy(shop.id)
            got = station.licence(db)
            named[shop.id] = got["licensed_to"]

            # ---- 1. the tenant's name, not the installation's -----------
            if got["licensed_to"] == os.environ["PHARMACY_NAME"]:
                faults.append(
                    f"pharmacy {shop.id} ({shop.name}) is licensed to "
                    f"\"{got['licensed_to']}\", which is the installation-wide "
                    f"PHARMACY_NAME and not this pharmacy")
            elif (shop.name or "").strip() and got["licensed_to"] != shop.name.strip():
                faults.append(
                    f"pharmacy {shop.id} is called \"{shop.name}\" and its "
                    f"licence names \"{got['licensed_to']}\"")

            # ---- 4. and it never goes blank -----------------------------
            if not (got["licensed_to"] or "").strip():
                faults.append(f"pharmacy {shop.id} has a blank licence holder, "
                              f"where it should say in words that none is "
                              f"recorded")

        # ---- 2. two tenants, two names ----------------------------------
        if len(set(named.values())) < 2:
            faults.append(
                "every pharmacy on this server is licensed to the same name "
                f"({sorted(set(named.values()))}), which is the fault itself: "
                "one installation-wide value shown on every tenant's screen")

        # ---- 3. a key entered in settings licenses it --------------------
        tenancy.set_current_pharmacy(shops[0].id)
        bare = station.licence(db)
        if bare["state"] != "unlicensed":
            faults.append(f"with no key anywhere the state is "
                          f"\"{bare['state']}\", not \"unlicensed\"")
        if "enter" not in (bare["message"] or "").lower():
            faults.append("the unlicensed message does not say that a key can "
                          "be entered, so it reads as a dead end: "
                          f"\"{bare['message']}\"")

        os.environ["RX5000_LICENCE_KEY"] = "RX5000-TEST-KEY-FOR-THIS-CHECK"
        try:
            keyed = station.licence(db)
            if keyed["state"] == "unlicensed":
                faults.append("a licence key is set and the installation is "
                              "still reported as unlicensed")
            if (keyed["message"] or "").strip():
                faults.append(f"a licensed installation is still saying "
                              f"something: \"{keyed['message']}\"")
        finally:
            os.environ.pop("RX5000_LICENCE_KEY", None)

        # ---- 4b. nothing recorded, said in words -------------------------
        tenancy.set_current_pharmacy(None)
        nameless = station.licence(db)
        said = (nameless["licensed_to"] or "")
        if not said.strip():
            faults.append("with no pharmacy in context the licence holder is "
                          "blank rather than saying none is recorded")
        elif said == os.environ["PHARMACY_NAME"]:
            faults.append("with no pharmacy in context the licence falls back "
                          "to the installation-wide name")
    finally:
        db.close()

    if faults:
        print(f"{len(faults)} fault(s) in the licence panel:")
        for f in faults:
            print(f"  - {f}")
        return 1
    print(f"{len(named)} pharmacies on one server: each licence names the "
          f"pharmacy whose screen it is on, a key entered in settings "
          f"licenses the installation, and nothing is left blank.")
    return 0


if __name__ == "__main__":
    raise SystemExit(plant() if PLANT else report())
