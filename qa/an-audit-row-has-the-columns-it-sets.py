"""Nothing builds a row out of columns the table does not have.

WHAT WENT WRONG

Marking a script as queried answered 500 every single time it was pressed. The
endpoint built an `AuditLog` with `entity_type`, `entity_id` and `detail` —
none of which are columns on that table — so SQLAlchemy raised a TypeError
before anything reached the database.

Ten calls across three routers did the same thing: the sweep, detaching a
payment, changing a branch, changing a sale's customer. Every one of them was
an action a pharmacist takes, every one answered 500, and none of them could
have worked since the day they were written. The shape is seductive because it
reads like a reasonable audit row; it is simply not this table's.

`action` would have failed too, independently: it is VARCHAR(10) and was being
handed "claim.payment_detached", twenty-two characters. On SQLite that is
silently stored in full; on Postgres it is an error. So a build that passed
locally would have failed in the pharmacy.

WHAT THIS CHECKS

Every keyword a model is constructed with in this product is a real column or
relationship on that model, and every string literal assigned to a bounded
column fits inside it. Read from the source, because a constructor that cannot
run is not a test failure anywhere — it is a 500 the first time somebody
presses the button.

Run: python qa/an-audit-row-has-the-columns-it-sets.py [--plant]
"""
from __future__ import annotations

import ast
import os
import pathlib
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import inspect as sa_inspect                   # noqa: E402

from app import models                                        # noqa: E402

BACKEND = pathlib.Path(__file__).resolve().parent.parent / "backend" / "app"

#: Every mapped class by name, with the keywords its constructor accepts.
def _known() -> dict[str, tuple[set, dict]]:
    out = {}
    for name in dir(models):
        thing = getattr(models, name)
        if not isinstance(thing, type):
            continue
        try:
            mapper = sa_inspect(thing)
        except Exception:                                      # noqa: BLE001
            continue
        if not hasattr(mapper, "columns"):
            continue
        allowed = {c.key for c in mapper.columns}
        allowed |= set(mapper.relationships.keys())
        # How long a string column may be, for the second half of the check.
        limits = {}
        for column in mapper.columns:
            length = getattr(column.type, "length", None)
            if isinstance(length, int):
                limits[column.key] = length
        out[name] = (allowed, limits)
    return out


def faults(extra: str = "") -> list[str]:
    known = _known()
    bad = []
    for path in sorted(BACKEND.rglob("*.py")):
        source = path.read_text(encoding="utf-8", errors="replace")
        if path.name == "claiming_router.py" and extra:
            source += extra
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        where = str(path.relative_to(BACKEND.parent)).replace("\\", "/")

        # WHAT EACH LOCAL NAME REALLY REFERS TO.
        #
        # `from ..models import CounterMessage as Message` means the `Message`
        # in that file is a different table from the `Message` in models, and
        # checking the name alone reported six faults in a router that is
        # perfectly correct. An alias nobody resolved is a guard that cries
        # wolf, and a guard that cries wolf gets switched off.
        alias: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for item in node.names:
                    if item.asname:
                        alias[item.asname] = item.name

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = (node.func.id if isinstance(node.func, ast.Name)
                      else node.func.attr if isinstance(node.func, ast.Attribute)
                      else None)
            name = alias.get(called, called)
            if name not in known:
                continue
            allowed, limits = known[name]

            for keyword in node.keywords:
                if keyword.arg is None:        # **kwargs; nothing to check
                    continue
                if keyword.arg not in allowed:
                    bad.append(
                        f"{where}:{node.lineno}  {name}({keyword.arg}=…) — "
                        f"`{keyword.arg}` is not a column or relationship on "
                        f"{name}. SQLAlchemy raises a TypeError before "
                        f"anything reaches the database, so the endpoint "
                        f"answers 500 the first time somebody presses the "
                        f"button and every time after")
                    continue
                limit = limits.get(keyword.arg)
                if (limit and isinstance(keyword.value, ast.Constant)
                        and isinstance(keyword.value.value, str)
                        and len(keyword.value.value) > limit):
                    bad.append(
                        f"{where}:{node.lineno}  {name}({keyword.arg}="
                        f"{keyword.value.value!r}) is "
                        f"{len(keyword.value.value)} characters into a column "
                        f"that holds {limit}. SQLite stores it anyway and "
                        f"Postgres refuses it, so this passes here and fails "
                        f"in the pharmacy")
    return bad


if __name__ == "__main__":
    planted = '''
def _planted(db, user):
    db.add(AuditLog(user_id=user.id, action="claim.something_long",
                    entity_type="claim", entity_id=1, detail="a note"))
'''
    if "--plant" in sys.argv:
        found = faults(planted)
        caught = any("entity_type" in f for f in found)
        print("ok  planted fault caught: an audit row built from columns that "
              "table does not have, which is what answered 500 every time "
              "somebody marked a script as queried"
              if caught else
              "FAIL  a constructor that cannot run went unreported")
        raise SystemExit(0 if caught else 1)

    found = faults()
    if not found:
        print("ok  every model is built from columns it actually has, and "
              "every literal fits the column it is written to")
        raise SystemExit(0)
    print(f"\nFAIL  {len(found)} constructor(s) that cannot run\n")
    for line in found:
        print("  " + line)
    raise SystemExit(1)
