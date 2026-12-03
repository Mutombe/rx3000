"""What is holding the hosted database, and optionally let it go.

WHY THIS EXISTS

Two uvicorn workers ran the startup migrations at once and deadlocked. The
workers were killed; the SESSIONS they were using can outlive them on a
hosted Postgres behind a pooler, still holding locks on the tables the next
boot has to touch. Every subsequent deployment then blocks on a lock nobody
is going to release, waits, and the platform reports a timeout rather than
the deadlock that started it.

    python -E backend/scripts/whats_blocking.py            # read only
    python -E backend/scripts/whats_blocking.py --clear     # end stale sessions

READ ONLY WITHOUT `--clear`. It reports sessions, their state, how long they
have been in it, and what they are waiting for. `--clear` terminates only
sessions that are idle in a transaction or waiting on a lock AND older than
`--older-than` seconds (default 120) AND not this script's own - never an
active query, because a long SELECT somebody is waiting on is not a fault.

Reads SEED_TARGET_URL from backend/.env itself and never prints it: the
connection string carries the password. Needs `dangerouslyDisableSandbox`;
a refused connection here looks exactly like broken DNS.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def target() -> str:
    """The hosted database, from backend/.env, without ever echoing it."""
    env = pathlib.Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"no {env} to read SEED_TARGET_URL from")
    url = ""
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not url:
        raise SystemExit("SEED_TARGET_URL is not set in backend/.env")
    os.environ["DATABASE_URL"] = url
    return url


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clear", action="store_true",
                    help="terminate stale sessions (never an active query)")
    ap.add_argument("--older-than", type=int, default=120,
                    help="seconds a session must have been stuck (default 120)")
    args = ap.parse_args()

    url = target()
    host = url.split("@")[-1].split("/")[0] if "@" in url else "?"
    print(f"the hosted database at {host}\n")

    from sqlalchemy import create_engine, text
    engine = create_engine(url, pool_pre_ping=True)

    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT pid, state, wait_event_type, wait_event,
                   ROUND(EXTRACT(EPOCH FROM (now() - state_change)))::int AS secs,
                   LEFT(COALESCE(query, ''), 90) AS q,
                   application_name
              FROM pg_stat_activity
             WHERE datname = current_database()
               AND pid <> pg_backend_pid()
             ORDER BY state_change
        """)).fetchall()

        if not rows:
            print("  nothing else is connected.")
        for r in rows:
            waiting = f" waiting on {r.wait_event_type}/{r.wait_event}" \
                      if r.wait_event_type else ""
            print(f"  pid {r.pid:<8} {r.state or '?':<20} {r.secs or 0:>5}s"
                  f"{waiting}")
            if r.q.strip():
                print(f"      {r.q.strip()}")

        # The advisory lock the boot takes. Held means a worker is migrating
        # right now - or died while doing so.
        held = conn.execute(text("""
            SELECT pid, ROUND(EXTRACT(EPOCH FROM (now() - a.state_change)))::int
              FROM pg_locks l
              JOIN pg_stat_activity a USING (pid)
             WHERE l.locktype = 'advisory' AND l.granted
        """)).fetchall()
        print(f"\n  boot lock: "
              + (", ".join(f"held by pid {p} for {s}s" for p, s in held)
                 if held else "nobody is holding it"))

        stuck = [r for r in rows
                 if (r.state == "idle in transaction"
                     or (r.wait_event_type == "Lock"))
                 and (r.secs or 0) >= args.older_than]
        print(f"\n  stale and worth ending: {len(stuck)}")
        for r in stuck:
            print(f"    pid {r.pid}  {r.state}  {r.secs}s")

        if not args.clear:
            if stuck:
                print("\n  Re-run with --clear to end those sessions.")
            return 0

        if not stuck:
            print("\n  Nothing to clear.")
            return 0

        for r in stuck:
            ok = conn.execute(text("SELECT pg_terminate_backend(:p)"),
                              {"p": r.pid}).scalar()
            print(f"    pid {r.pid}: {'ended' if ok else 'would not end'}")
        conn.commit()
        print("\n  Done. Redeploy, or let the service restart.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
