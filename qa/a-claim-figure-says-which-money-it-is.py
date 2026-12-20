# -*- coding: utf-8 -*-
"""A claim figure is shown in the money it is actually in.

WHAT WENT WRONG

Reported from the dispensary: "the numbers are big - there may be ZiG
figures displaying as USD". They were right about one screen, and the
mechanism is worth stating because it is the same everywhere:

    `money(n)` in api.ts takes an OPTIONAL currency and falls back to the
    BASE symbol when it is not given one.

So `money(zwg)` does not fail, does not warn, and does not look wrong. It
prints a ZWG figure with a dollar sign. This estate trades in two currencies
whose rate is about 33:1, so a held ZWG claim of 6,370.00 rendered as
"$6,370.00" on a list beside USD claims of forty dollars.

The held-claims screen could not have done better: `deferred_router._row`
sent `amount_claimed` and NO CURRENCY AT ALL, so the figure arrived at the
browser with nothing to label it with.

And `/deferred/summary` summed `amount_claimed` across every currency into
one number and wrote it into a sentence as `{total:.2f}` - no currency, no
split. Nobody had seen that one wrong yet only because every claim held on
the day it was found happened to be USD. The first ZWG claim to be held
would have made it wrong without anything changing.

THE SHAPE THAT IS RIGHT is already in this product: `claim_recovery.books`
groups by currency and `ClaimRecovery.tsx` draws a book per currency using
`inCurrency`, with a comment saying exactly why `money()` will not do. This
guard holds the held-claims path to that standard.

WHAT IS CHECKED, by calling the endpoint

  two currencies held   the summary reports them SEPARATELY and never adds
                        them together.
  the sentence          names each currency rather than printing a bare
                        number that reads as dollars.
  every row             carries the currency its figure is in.
  the screen            formats with `inCurrency`, not with the base-symbol
                        fallback.

Run: python qa/a-claim-figure-says-which-money-it-is.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "deferred_router.py"
SCREEN = ROOT / "frontend" / "src" / "pages" / "DeferredClaims.tsx"
AGING = ROOT / "frontend" / "src" / "pages" / "ClaimAging.tsx"
REMIT = ROOT / "frontend" / "src" / "pages" / "Remittances.tsx"
ERA = ROOT / "backend" / "app" / "services" / "era.py"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-claim-figure-money-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine
    from app.routers import deferred_router as dr

    Base.metadata.create_all(engine)
    bad: list[str] = []

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        aid = models.MedicalAid(name="A Scheme", scheme_code="GUARD")
        who = models.Patient(first_name="A", last_name="Patient",
                             pharmacy_id=shop.id)
        db.add_all([aid, who])
        db.flush()

        # ONE HELD CLAIM IN EACH MONEY, at a rate that makes the mistake
        # unmissable: forty dollars beside six thousand ZiG.
        for n, (cur, amount) in enumerate(
                (("USD", 40.00), ("ZWG", 6370.00)), start=1):
            sale = models.Sale(sale_number=f"GUARD-{n}", pharmacy_id=shop.id,
                               total=amount, currency_code=cur, status="paid",
                               created_at=datetime.utcnow())
            db.add(sale)
            db.flush()
            db.add(models.Claim(
                claim_number=f"CLM-GUARD-{n}", sale_id=sale.id,
                patient_id=who.id, medical_aid_id=aid.id,
                amount_claimed=amount, currency_code=cur,
                status="deferred", pharmacy_id=shop.id,
                created_at=datetime.utcnow()))
        db.flush()

        out = dr.deferred_summary(db)
        by = out.get("held_by_currency")
        if not by:
            bad.append(
                "the held total is not split by currency, so a ZWG claim is "
                "added to the USD ones and the result can only be read as "
                "dollars.")
        else:
            seen = {r["currency"]: r["value"] for r in by}
            if seen.get("USD") != 40.00 or seen.get("ZWG") != 6370.00:
                bad.append(
                    f"the held money came back as {seen}, which is not "
                    "40.00 of USD and 6370.00 of ZWG held separately.")
            if any(abs(r["value"] - 6410.00) < 0.01 for r in by):
                bad.append("6410.00 appears, which is USD 40 added to "
                           "ZWG 6370 - two currencies in one figure.")
        said = out.get("message") or ""
        if "6410" in said.replace(",", ""):
            bad.append("the sentence quotes the two currencies added "
                       f"together: {said!r}")
        if said and "ZWG" not in said:
            bad.append(
                "the sentence does not name ZWG, so a held ZiG claim is "
                f"described in a bare number that reads as dollars: {said!r}")

        # `_row` directly: the list endpoint's parameters carry FastAPI
        # `Depends` defaults, which only resolve inside a request, so
        # calling it here hands a Depends object where a Session belongs.
        held = (db.query(models.Claim)
                .filter(models.Claim.status == "deferred").all())
        rows = [dr._row(c) for c in held]
        if rows:
            if any("currency" not in r for r in rows):
                bad.append(
                    "a held claim is listed without the money it is in, so "
                    "the screen has nothing to label the figure with and "
                    "falls back to the base symbol.")
            elif {r.get("currency") for r in rows} != {"USD", "ZWG"}:
                bad.append(
                    "the listed rows do not carry their own currency: "
                    f"{sorted({r.get('currency') for r in rows})}")
        db.rollback()

    # ---- AND THE SPLIT ACTUALLY RUNS, NOT JUST READS WELL -------------
    #
    # `outstanding_by_currency` was added, source-checked, and shipped
    # BROKEN: it built `upper(coalesce(nullif(...)))` separately for the
    # SELECT and for the GROUP BY. The two render identically to a human
    # and not to the database - SQLAlchemy numbers their literals as
    # different bind parameters, so Postgres sees two different
    # expressions and refuses: "column remittances.currency_code must
    # appear in the GROUP BY clause". A 500 on the remittances page, on
    # open, in production.
    #
    # TWO CHECKS, BECAUSE ONE WOULD NOT HAVE CAUGHT IT. Calling it proves
    # it runs; but this guard's database is SQLite, which tolerates a
    # select expression missing from the GROUP BY, so the call alone is
    # necessary and not sufficient (`sqlite-local-postgres-live`). The
    # second check is on the shape: one expression object, referenced
    # twice. That is the thing Postgres cares about and the thing that is
    # invisible in the rendered SQL.
    import inspect as _inspect
    from app.services import era

    try:
        era.outstanding_by_currency(db)
    except Exception as exc:                               # noqa: BLE001
        bad.append("the open shortfalls cannot be split by currency at "
                   f"all: {type(exc).__name__}: {str(exc)[:160]}")

    split = _inspect.getsource(era.outstanding_by_currency)
    if split.count("func.nullif(Remittance.currency_code") > 1:
        bad.append(
            "the currency expression is built more than once in "
            "`outstanding_by_currency`. Two expressions that read the same "
            "get different bind parameters, and Postgres rejects the "
            "GROUP BY - build it once and reference it twice.")
    if ".group_by(money)" not in split:
        bad.append(
            "`outstanding_by_currency` no longer groups on the same object "
            "it selects.")

    # ---- THE SAME RULE, ON EVERY CLAIMS SCREEN THAT CAN SEE BOTH -------
    #
    # Three screens were adding the two currencies together or drawing one
    # of them with the other's symbol. They are checked by source rather
    # than by fixture because each needs its own live data to exercise, and
    # a rule that is only enforced where a fixture happens to reach is a
    # rule that comes back on the screen nobody wrote a fixture for.
    for path, forbidden, why in [
        (AGING, "money(data!.matrix.reduce((t, c) => t + c.total, 0))",
         "the aging screen totals every scheme's row into one figure, and a "
         "row carries its own currency - a ZiG scheme added to a USD one"),
        (AGING, "money(c.total)",
         "an aging row's total is drawn in the base currency whatever "
         "currency the row is in"),
        (AGING, "{money(d.outstanding)} {d.currency}",
         "an aging detail row is drawn with a dollar sign AND a currency "
         "label - two currencies on one figure"),
        (REMIT, "money(a.total_claimed)",
         "a remittance advice's totals are drawn in the base currency, and "
         "an advice carries the money it was paid in"),
        (REMIT, "money(l.amount_claimed)",
         "a shortfall line is drawn in the base currency, and the line "
         "belongs to an advice that names its money"),
    ]:
        if forbidden in path.open(encoding="utf-8", newline="").read():
            bad.append(f"{path.name}: {why}.")

    # ---- and the screen uses it ----------------------------------------
    page = SCREEN.open(encoding="utf-8", newline="").read()
    if "inCurrency" not in page:
        bad.append(
            "the held-claims screen does not use `inCurrency`, so its "
            "figures are formatted with the base symbol whatever currency "
            "they are in.")
    if "money(c.amount_claimed)" in page:
        bad.append(
            "a claim amount is still formatted with bare `money()`, which "
            "falls back to the base symbol - a ZWG claim renders with a "
            "dollar sign.")
    return bad


PLANTS = [
    (ROUTER,
     '''            .group_by("currency").all())''',
     '''            .all())''',
     "the held total stops being split by currency",
     "two currencies in one figure"),
    (ROUTER,
     '''        "currency": ((claim.currency_code or "").upper()''',
     '''        "currency_was_here": ((claim.currency_code or "").upper()''',
     "the held row stops saying which money it is",
     "nothing to label the figure with"),
    (SCREEN,
     '''                    {inCurrency(c.currency || "USD", c.amount_claimed)}''',
     '''                    {money(c.amount_claimed)}''',
     "the screen goes back to the base-symbol fallback",
     "still formatted with bare `money()`"),
    (AGING,
     '''                <td className="num"><b>{inCurrency(c.currency, c.total)}</b></td>''',
     '''                <td className="num"><b>{money(c.total)}</b></td>''',
     "the aging row total goes back to the base symbol",
     "whatever currency the row is in"),
    (REMIT,
     '''                        {inCurrency(a.currency_code || "USD", a.total_claimed)}''',
     '''                        {money(a.total_claimed)}''',
     "a remittance advice goes back to the base symbol",
     "an advice carries the money it was paid in"),
    # THE BUG THAT WAS ACTUALLY SHIPPED, planted exactly as it was written.
    (ERA,
     '''    out = [{"currency": cur, "lines": int(n or 0), "total": round(float(v or 0), 2)}
           for cur, n, v in rows.group_by(money).all()]''',
     '''    out = [{"currency": cur, "lines": int(n or 0), "total": round(float(v or 0), 2)}
           for cur, n, v in rows.group_by(func.upper(func.coalesce(
               func.nullif(Remittance.currency_code, ""), "USD"))).all()]''',
     "the currency expression is built twice, as it was when this shipped",
     "built more than once"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:700])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: held claims are counted and shown in the money they are "
              "actually in, and two currencies are never added together.")
    raise SystemExit(1 if problems else 0)
