"""The statement ceiling must be transaction scoped, and must never refuse.

WHAT THIS GUARDS

3 December 2026, within an hour of each other, two ways of getting the same
thing wrong:

  A two-minute `statement_timeout` was put in `_PG_CONNECT_ARGS` as
  `options: -c statement_timeout=...`. That is a STARTUP PARAMETER, and the
  hosted database is behind a pooler where a server connection is shared
  between clients - so the setting would become everybody's. Neon refuses it
  outright and the API did not boot at all. Not one request was served.

  The refusal was also almost unreadable. psycopg tries every address the
  hostname resolves to; three were IPv6 and unreachable from the host, so the
  traceback ENDED in "Network is unreachable" and read like broken DNS. The
  sentence that mattered was four lines from the bottom of two hundred.

So this file asserts two things that are easy to undo by accident:

  1. nothing in the Postgres connect arguments rides in the startup packet;
  2. the ceiling is applied per transaction, and a database that will not
     accept it loses the ceiling rather than the request.

    python -E qa/a-ceiling-must-not-ride-in-the-startup-packet.py
    python -E qa/a-ceiling-must-not-ride-in-the-startup-packet.py --plant
"""
from __future__ import annotations

import sys

sys.path.insert(0, "backend")

from app import database  # noqa: E402

PLANT = "--plant" in sys.argv

#: Connect arguments a pooler reads out of the startup packet and refuses.
#: `options` is the one that bit; the others are here because they are the
#: same kind of mistake and cost nothing to name.
IN_THE_STARTUP_PACKET = {"options", "session_attrs", "target_session_attrs"}


class Refuses:
    """A database that will not accept the ceiling."""

    def __init__(self):
        self.rolled_back = False

    def execute(self, *_a, **_k):
        raise RuntimeError(
            'unsupported startup parameter in options: statement_timeout')

    def rollback(self):
        self.rolled_back = True


class Accepts:
    """One that will, and remembers what it was asked."""

    def __init__(self):
        self.statements = []

    def execute(self, clause, *_a, **_k):
        self.statements.append(str(clause))

    def rollback(self):
        pass


def main() -> int:
    if PLANT:
        # Exactly the change that took production down.
        database._PG_CONNECT_ARGS["options"] = "-c statement_timeout=120000"
        print("PLANTED: the ceiling back in the startup packet\n")

    bad = sorted(set(database._PG_CONNECT_ARGS) & IN_THE_STARTUP_PACKET)
    if bad:
        print(f"FAIL: {', '.join(bad)} is sent in the startup packet, which a "
              "pooler refuses.")
        print("      Neon answers 'unsupported startup parameter' and the "
              "application does not\n      boot. Use SET LOCAL in `get_db` "
              "instead - it is scoped to the transaction,\n      which is "
              "what a transaction-mode pooler actually hands out.")
        return 1
    print("  nothing rides in the startup packet")

    # It must ask for the ceiling, per transaction.
    good = Accepts()
    # FORCE THE POSTGRES PATH. Development runs on SQLite, which has no
    # statement timeout and is skipped by design - so without this the guard
    # would print a pass having checked nothing, on the only machine anybody
    # runs it on. The fault being guarded exists only on the hosted database.
    was_sqlite, database._is_sqlite = database._is_sqlite, False
    try:
        database._hold_it_to_two_minutes(good)
    finally:
        database._is_sqlite = was_sqlite
    asked = " ".join(good.statements).upper()
    if "SET LOCAL" not in asked or "STATEMENT_TIMEOUT" not in asked:
        print(f"FAIL: it did not set a transaction-scoped ceiling: "
              f"{good.statements}")
        return 1
    else:
        print(f"  asks per transaction: {good.statements[0]}")

    # And a database that refuses it must cost the ceiling, not the request.
    database._said_no_ceiling = False
    refuses = Refuses()
    was_sqlite, database._is_sqlite = database._is_sqlite, False
    try:
        database._hold_it_to_two_minutes(refuses)
    except Exception as exc:                                   # noqa: BLE001
        print(f"FAIL: a refused ceiling raised into the request: {exc!r}")
        print("      A backstop that can refuse a request has traded an old "
              "fault for a new one.")
        return 1
    finally:
        database._is_sqlite = was_sqlite
    if not refuses.rolled_back:
        print("FAIL: it swallowed the error but left the session in it.")
        return 1
    print("  a database that refuses it keeps serving\n")
    print("PASS: transaction scoped, and it cannot take a request down.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
