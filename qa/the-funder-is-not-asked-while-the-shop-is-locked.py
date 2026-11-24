# -*- coding: utf-8 -*-
"""One patient's medical aid must not freeze every till in the branch.

WHAT WAS HAPPENING

`concurrency.serialise` takes a `pg_advisory_xact_lock`, which is
TRANSACTION-scoped: held until the transaction ends and not a moment less. By
the time `_dispense` raised a claim it was holding

    {pharmacy}:number:sales:sale_number:INV   taken by `next_number`
    {pharmacy}:product:{id}                   taken per line by FEFO

and the claim speaks to NH263 over HTTPS with a sixty-second timeout, as many
as three calls in a row. No `lock_timeout` is set anywhere, so waiters do not
fail - they queue. `pos_router.create_sale` asks for that same invoice-number
key, so one claim waiting on a funder stopped EVERY TILL IN THE SHOP from
ringing up a sale, for up to a minute, with nothing on any screen to say why.

WHY THIS GUARD IS STRUCTURAL AND NOT BEHAVIOURAL

Because the property cannot be observed on SQLite, and that was learnt the
hard way. A behavioural check was written first: patch `claim_switch.send`,
and from a SECOND session try to read the sale at the moment the funder is
asked - visible means committed, committed means the lock is released. It
passed. Then the commit was planted out, and IT PASSED AGAIN.

Two reasons, both worth knowing:

  `concurrency.serialise` runs `BEGIN IMMEDIATE` on the RAW DBAPI connection
    on SQLite, outside SQLAlchemy's bookkeeping, so transaction boundaries
    there are not the ones the ORM believes in; and

  `fund_discovery.ask_the_funder` calls `gateway.record` with its default
    `commit=True` and then commits again itself - so the caller's transaction
    was being committed from inside a logging path regardless. That is the
    exact fault `gateway.record`'s own docstring warns about: "committing from
    inside that would save a half-settled sale if anything after it failed".

So the ordering is asserted on the source, which is where the property
actually lives. A guard that cannot see the thing it guards is worse than no
guard, and planting it is how you find out which one you wrote.

    python -E qa/the-funder-is-not-asked-while-the-shop-is-locked.py
    python -E qa/the-funder-is-not-asked-while-the-shop-is-locked.py --plant
"""
import ast
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RX = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"

#: Calls that take a lock held to the end of the transaction.
LOCKERS = ("next_number", "consume_stock_fefo")
#: Calls that speak to the funder, or set in train something that does.
FUNDER = ("submit_claim", "defer_claim")
#: Claim-independent work that must stay on the dispensing's own transaction,
#: because a dispensing committed without it is a script the history filters
#: cannot see.
# `settle_all` as well as `settle`: the per-line loop became one batched call,
# and a guard that only knew the old name stopped seeing its own subject and
# went on saying ok. Found by changing the code the guard was written for.
WITH_THE_DISPENSING = ("settle", "settle_all")


def _dispense_body() -> list:
    tree = ast.parse(RX.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == "_dispense":
            return node.body
    raise RuntimeError("_dispense is not in prescriptions_router any more")


def _called(node) -> str:
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def faults() -> list[str]:
    bad: list[str] = []
    body = _dispense_body()

    locks, funder, commits, settles = [], [], [], []
    for node in ast.walk(ast.Module(body=body, type_ignores=[])):
        if not isinstance(node, ast.Call):
            continue
        name = _called(node)
        if name in LOCKERS:
            locks.append(node.lineno)
        elif name in FUNDER:
            funder.append(node.lineno)
        elif name in WITH_THE_DISPENSING:
            settles.append(node.lineno)
        elif (name == "commit" and isinstance(node.func, ast.Attribute)
                and getattr(node.func.value, "id", "") == "db"):
            commits.append(node.lineno)

    if not locks:
        bad.append("nothing in _dispense takes a lock any more, so either the "
                   "numbering changed or this guard is reading the wrong "
                   "function")
        return bad
    if not funder:
        bad.append("_dispense no longer raises a claim, so this guard cannot "
                   "see the thing it exists to hold")
        return bad

    last_lock, first_funder = max(locks), min(funder)
    between = [c for c in commits if last_lock < c < first_funder]

    if not between:
        bad.append(
            "no db.commit() between the last lock (line %d) and the claim "
            "(line %d). The dispensing's transaction - and so the shop's "
            "invoice-number lock - is held across the funder's HTTPS call, "
            "and every till in the branch queues behind it."
            % (last_lock, first_funder))
        return bad

    # And the claim-independent writes belong on the dispensing's side of it,
    # or a committed dispensing has no supply facts and no settled attempts.
    late = [s for s in settles if s > between[0]]
    if late:
        bad.append(
            "settle() is called at line %d, after the dispensing is committed "
            "at line %d. It writes what is true of a dispensing the moment it "
            "exists, so it belongs on the same transaction - a crash in the "
            "claim would otherwise leave a script the history filters cannot "
            "see." % (late[0], between[0]))
    return bad


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL the funder is asked while the shop is locked")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   the dispensing is committed before the funder is asked, so no "
          "claim\n     can hold another till's invoice number")
    return 0


COMMIT_LINE = "    # `client_ref` was added.\n    db.commit()\n"

PLANTS = {
    "the commit taken away, so the lock spans the funder call": (
        COMMIT_LINE, "    # `client_ref` was added.\n    pass\n"),
    # Not "the call deleted" - that is a different bug and a weaker plant.
    # This is the regression shape: somebody puts the claim-independent write
    # back onto the claim's transaction, where a funder timeout loses it.
    "the supply facts put back onto the claim's transaction": (
        "    db.commit()\n    db.refresh(sale)\n",
        "    db.commit()\n    supply_facts.settle_all(db, made)\n"
        "    db.refresh(sale)\n"),
}


def plant() -> int:
    missed = []
    original = RX.read_bytes()
    text = original.decode("utf-8").replace("\r\n", "\n")
    for name, (old, new) in PLANTS.items():
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            RX.write_text(text.replace(old, new, 1), encoding="utf-8")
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
            RX.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
