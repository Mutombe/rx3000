# -*- coding: utf-8 -*-
"""Settings cost one read a request, and never the wrong pharmacy's.

WHAT THIS IS ABOUT

`settings_router.get_value` read a row per key. A request asks for several - a
dispensing asks three - and each was its own round trip, about 95ms on the
hosted database, on the path a pharmacist waits on. There are a few dozen
settings in all, so reading the lot costs the same single journey as reading
one of them. It is now read once and held on the session, which lives exactly
as long as the request.

WHY THIS GUARD EXISTS, AND IT IS NOT THE SPEED

`Setting` carries `TenantMixin`. The query behind the cache is already
filtered to the pharmacy in force, so a cache that ignored WHICH pharmacy
would hand one shop's settings to the next one asked. That is not a
theoretical worry: the scheduled jobs walk every pharmacy on ONE session,
calling `set_current_pharmacy` round the loop. A cache keyed only on the
session would give shop two shop one's answers, silently, for every setting
the job reads - the dispensing rules, the claim form numbers, the rounding
limit.

This is the same shape as the fault `ledger.ensure_chart` shipped with a day
earlier: a per-process memo that did not key on the tenant, which marked the
chart of accounts complete for every pharmacy in the estate the first time a
job touched it.

So: one read, the right shop's, and what a request writes a request sees.

    python -E qa/a-setting-is-read-once-and-belongs-to-one-shop.py
    python -E qa/a-setting-is-read-once-and-belongs-to-one-shop.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-settings-cache.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from sqlalchemy import event                                    # noqa: E402

from app import branch_scope, models, tenancy                   # noqa: E402
from app.database import Base, SessionLocal, engine             # noqa: E402
from app.routers import settings_router                         # noqa: E402
from app.services import config                                 # noqa: E402

Base.metadata.create_all(engine)

#: Three declared settings, so the "several keys, one read" case is real.
THREE = ["dispensing.require_pharmacist_initial",
         "dispensing.default_icd10",
         "till.rounding_limit"]

COUNT = {"n": 0, "on": False}


@event.listens_for(engine, "before_cursor_execute")
def _count(conn, cur, statement, params, context, many):
    if COUNT["on"] and " settings" in statement.lower():
        COUNT["n"] += 1


def two_shops():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    with tenancy.unscoped(), branch_scope.every_branch():
        one = models.Pharmacy(name="Settings Shop One")
        two = models.Pharmacy(name="Settings Shop Two")
        db.add_all([one, two])
        db.commit()
        ids = (one.id, two.id)
    return db, ids


def put(db, shop, key, value):
    """A stored setting belonging to one shop, written as that shop."""
    tenancy.set_current_pharmacy(shop)
    with branch_scope.every_branch():
        db.add(models.Setting(key=key, value=value, pharmacy_id=shop))
        db.commit()
    settings_router.forget_settings(db)


def faults() -> list[str]:
    bad: list[str] = []
    db, (one, two) = two_shops()

    # ---- 1. several keys, one read ------------------------------------
    tenancy.set_current_pharmacy(one)
    settings_router.forget_settings(db)
    COUNT.update(n=0, on=True)
    for key in THREE:
        settings_router.get_value(db, key)
    COUNT["on"] = False
    if COUNT["n"] != 1:
        bad.append(f"three settings cost {COUNT['n']} read(s) of the settings "
                   f"table, not 1 - at 95ms each that is time a pharmacist "
                   f"spends waiting for answers already in hand")

    # ---- 2. AND NOT THE OTHER SHOP'S, which is the half that matters --
    #
    # Written as two different values of the SAME key, one per shop, on one
    # session - exactly what a scheduled job walking the estate does.
    put(db, one, "dispensing.default_icd10", "A000")
    put(db, two, "dispensing.default_icd10", "Z999")

    tenancy.set_current_pharmacy(one)
    settings_router.forget_settings(db)
    mine = settings_router.get_value(db, "dispensing.default_icd10")
    tenancy.set_current_pharmacy(two)
    theirs = settings_router.get_value(db, "dispensing.default_icd10")

    if mine != "A000":
        bad.append(f"shop one reads its own setting as {mine!r}, not 'A000'")
    if theirs != "Z999":
        bad.append(
            f"shop two reads {theirs!r} for a setting it has as 'Z999'. The "
            f"cache is not keyed on the pharmacy, so one shop is being handed "
            f"another's settings - and the scheduled jobs walk every pharmacy "
            f"on one session, so this is every shop after the first")

    # ---- 3. what a request writes, a request sees --------------------
    tenancy.set_current_pharmacy(one)
    settings_router.forget_settings(db)
    settings_router.get_value(db, "dispensing.default_icd10")     # warm it
    with branch_scope.every_branch():
        row = (db.query(models.Setting)
               .filter(models.Setting.key == "dispensing.default_icd10")
               .first())
        row.value = "B111"
        db.commit()
    settings_router.forget_settings(db)
    after = settings_router.get_value(db, "dispensing.default_icd10")
    if after != "B111":
        bad.append(f"a setting written in this request still reads {after!r}, "
                   f"not 'B111' - the settings screen writes and then reads "
                   f"back, so it would show the old value to whoever just "
                   f"changed it")

    # ---- 4. config.text reads the same shop's -------------------------
    tenancy.set_current_pharmacy(two)
    settings_router.forget_settings(db)
    by_config = config.text(db, "dispensing.default_icd10")
    if by_config != "Z999":
        bad.append(f"config.text reads {by_config!r} where shop two has "
                   f"'Z999' - the two readers disagree, which is worse than "
                   f"either being slow")

    # ---- 5. unscoped, nothing is cached ------------------------------
    #
    # Every pharmacy's rows come back at once and the key is not unique
    # across them, so there is nothing safe to hold. It must say so rather
    # than keep the first row it saw.
    settings_router.forget_settings(db)
    with tenancy.unscoped():
        held = settings_router._settings_now(db)
    if held is not None:
        bad.append("unscoped, the settings were cached anyway - with no "
                   "pharmacy in force the rows of every shop come back "
                   "together and the key is not unique across them, so "
                   "whichever landed first would be served to all of them")
    db.close()
    return bad


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a setting is read once and belongs to one shop")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   settings cost one read a request, belong to the shop that set "
          "them,\n     and a request sees what it just wrote")
    return 0


PLANTS = {
    "the cache not keyed on the pharmacy": (
        "backend/app/routers/settings_router.py",
        "    if isinstance(held, tuple) and held[0] == whose:",
        "    if isinstance(held, tuple):"),
    "the saving given back, a read per setting": (
        "backend/app/routers/settings_router.py",
        "    held = _settings_now(db)\n    if held is not None:\n"
        "        raw = held.get(key, \"\")",
        "    held = None\n    if held is not None:\n"
        "        raw = held.get(key, \"\")"),
    # THE FAULT THIS GUARD ACTUALLY FOUND. `tenancy.unscoped()` sets its own
    # flag and leaves `current_pharmacy_id()` answering, so the read comes
    # back with every shop's rows while the key still names one of them.
    "cached inside unscoped, so one shop holds every shop's settings": (
        "backend/app/routers/settings_router.py",
        "    if whose is None or tenancy.is_unscoped():\n        return None",
        "    if whose is None:\n        return None"),
    "config.text reading past the request's copy": (
        "backend/app/services/config.py",
        "    held = _settings_now(db)\n    if held is not None:\n"
        "        value = (held.get(key) or \"\")",
        "    held = _settings_now(db)\n    if held is not None:\n"
        "        value = \"\""),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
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
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
