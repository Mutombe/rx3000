# -*- coding: utf-8 -*-
"""Where a claim goes is worked out once, not four times.

WHAT WAS HAPPENING

`claim_switch.route` answers one question - which fund, in which currency,
behind this patient's scheme. It is neither cheap nor local: where the scheme
carries no usable fund code it calls `member_fund`, which ASKS THE FUNDER over
HTTPS with a sixty-second timeout, and it reads eight rows getting there.

Four functions on one claim path worked it out separately, each from scratch,
for the same patient and the same sale:

    already_paid_for          the repeat hold
    a_line_has_no_diagnosis   the diagnosis hold
    send                      whether there is a switch to carry it
    claims_engine             the sentence saying why nobody was asked

Same inputs, same answer by construction, up to four times. Measured on a
claimed dispensing: `route` four times and three funder lookups for one
script. On a scheme with no fund linked - which is most schemes in Zimbabwe,
and all 7-of-38 that carry no recorded terms - that is up to four sixty-second
timeouts stacked inside one dispensing.

So the caller works it out once and hands it down as `known_route`.

NOTHING IS CACHED BETWEEN REQUESTS, deliberately. A fund linked a minute ago
must be seen by the very next claim, and a cache keyed on a patient is exactly
how it would not be. The answer is reused for the length of one claim and then
thrown away.

WHAT THIS GUARD HOLDS

Both halves, because either alone passes while the bug is present:

  BEHAVIOURAL - each of the four honours a route it was handed, and does not
    go and work out its own; and
  STRUCTURAL - `claims_engine` actually hands one down at every call site. A
    function that accepts `known_route` and a caller that never passes it look
    identical from inside the function.

    python -E qa/a-funder-is-asked-where-it-goes-once.py
    python -E qa/a-funder-is-asked-where-it-goes-once.py --plant
"""
import ast
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-one-route.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy                  # noqa: E402
from app.database import Base, SessionLocal, engine            # noqa: E402
from app.services import claim_switch                          # noqa: E402

Base.metadata.create_all(engine)

ENGINE = pathlib.Path(ROOT / "backend" / "app" / "services" / "claims_engine.py")

#: The claim_switch functions that take a route, and so must be handed one.
TAKES_A_ROUTE = ("already_paid_for", "a_line_has_no_diagnosis", "send",
                 "seen_before")


def one_shop():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name="One Route Pharmacy")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)
    with branch_scope.every_branch():
        # MedicalAid is NOT tenanted - the scheme list is the
        # country's, not one shop's - so it carries no pharmacy_id.
        scheme = models.MedicalAid(name="Guard Health",
                                   scheme_code="GUARD")
        db.add(scheme)
        db.flush()
        patient = models.Patient(first_name="Route", last_name="Guard",
                                 pharmacy_id=shop.id,
                                 medical_aid_id=scheme.id,
                                 medical_aid_number="000001")
        sale = models.Sale(sale_number="INV000000001", pharmacy_id=shop.id,
                           status="paid", subtotal=10.0, vat_amount=0.0,
                           total=10.0)
        db.add_all([patient, sale])
        db.commit()
    return db, patient, sale


def behavioural() -> list[str]:
    """Handed a route, each of the four must not work out another."""
    bad: list[str] = []
    db, patient, sale = one_shop()

    asked = {"n": 0}
    real = claim_switch.route

    def counted(*a, **k):
        asked["n"] += 1
        return real(*a, **k)

    # A route that names no fund, which is the ordinary Zimbabwean case: most
    # schemes are not on a switch at all. Every one of the four should take
    # this, see there is nowhere to send a claim, and say so without asking.
    given = claim_switch.Route(funder=None, said="handed down by the guard",
                               linked=False)
    claim = models.Claim(claim_number="CLM000000001", sale_id=sale.id,
                         patient_id=patient.id,
                         medical_aid_id=patient.medical_aid_id,
                         amount_claimed=10.0, currency_code="USD",
                         status="deferred")
    with branch_scope.every_branch():
        db.add(claim)
        db.commit()

    claim_switch.route = counted
    try:
        for name in TAKES_A_ROUTE:
            fn = getattr(claim_switch, name, None)
            if fn is None:
                bad.append(f"claim_switch.{name} is gone, so this guard is "
                           f"holding a path that no longer exists")
                continue
            asked["n"] = 0
            try:
                if name == "send":
                    fn(db, sale, patient, claim, known_route=given)
                else:
                    fn(db, sale, patient, known_route=given)
            except TypeError as wrong:
                bad.append(f"claim_switch.{name} does not take a route it "
                           f"could have been handed: {wrong}")
                continue
            except Exception:                              # noqa: BLE001
                # Only the asking is under test. A function that fails for its
                # own reasons on a bare fixture has still either asked or not.
                pass
            if asked["n"]:
                bad.append(
                    f"claim_switch.{name} worked out the route "
                    f"{asked['n']} more time(s) after being handed one - on a "
                    f"scheme with no fund linked that is another funder "
                    f"lookup, with a sixty-second timeout, for an answer it "
                    f"was already given")
    finally:
        claim_switch.route = real
        db.close()
    return bad


def structural() -> list[str]:
    """`claims_engine` must hand one down, and only work one out itself."""
    bad: list[str] = []
    tree = ast.parse(ENGINE.read_text(encoding="utf-8"))

    for fn in [n for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        routes, missing = 0, []
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if not isinstance(f, ast.Attribute):
                continue
            if getattr(f.value, "id", "") != "claim_switch":
                continue
            if f.attr == "route":
                routes += 1
            elif f.attr in TAKES_A_ROUTE:
                if not any(k.arg == "known_route" for k in node.keywords):
                    missing.append(f"{f.attr} (line {node.lineno})")
        if routes > 1:
            bad.append(
                f"{fn.name} works out claim_switch.route {routes} times. It is "
                f"one answer about one patient and one sale - work it out once "
                f"and hand it down, because on an unlinked scheme each one "
                f"asks the funder.")
        for call in missing:
            bad.append(
                f"{fn.name} calls claim_switch.{call} without handing it the "
                f"route, so it works out its own - the saving is in the "
                f"caller, not the callee.")
    return bad


def faults() -> list[str]:
    return behavioural() + structural()


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL where a claim goes is worked out more than once")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   where a claim goes is worked out once and handed down, so an "
          "unlinked\n     scheme is one funder lookup rather than four")
    return 0


PLANTS = {
    "the send left to work out its own route": (
        "backend/app/services/claims_engine.py",
        "                                                 biometric=biometric,\n"
        "                                                 known_route=to)",
        "                                                 biometric=biometric)"),
    "the repeat hold left to work out its own route": (
        "backend/app/services/claims_engine.py",
        "              claim_switch.already_paid_for(db, sale, patient,\n"
        "                                            known_route=to))",
        "              claim_switch.already_paid_for(db, sale, patient))"),
    "the held-claim screen asking twice again": (
        "backend/app/services/claims_engine.py",
        "    stayed = to\n    said = repeat or stayed.said",
        "    stayed = claim_switch.route(db, patient, sale)\n"
        "    said = repeat or stayed.said"),
    # Anchored on the end of `send`'s own note, because the line itself now
    # appears at all four call sites and is not unique on its own.
    "a route handed over and then ignored anyway": (
        "backend/app/services/claim_switch.py",
        "    # claim, and a cache keyed on a patient is exactly how it would "
        "not be.\n"
        "    chosen = known_route if known_route is not None else "
        "route(db, patient, sale)",
        "    chosen = route(db, patient, sale)"),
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
