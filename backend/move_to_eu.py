# -*- coding: utf-8 -*-
"""Move the whole record to a database in another region, server to server.

WHY THIS EXISTS, AND WHY IT IS NOT `pg_dump | pg_restore`
---------------------------------------------------------
The obvious command pulls every row down to whoever is typing it and pushes
every row back up. Measured from Harare on 9 December 2026 that is 5.2 Mbit/s
each way against 609 MB, so the obvious command takes the better part of an
hour and dies if the line blinks.

`postgres_fdw` asks the NEW database to fetch from the old one itself. The
rows go Frankfurt to Ohio inside AWS and never touch the pharmacy's line.
What still has to come down a wire is the SCHEMA, which is `pg_dump
--schema-only` and is measured in kilobytes - run that first, separately, so
this script never has to guess at a table definition. The schema a product
has in production is the only honest source of it.

WHAT THIS SCRIPT WILL NOT DO
----------------------------
It will not create a table. If a table is missing on the far side it says so
and stops, because inventing one here is how a column quietly changes type
between two copies of the same pharmacy.

It will not touch the source. Every statement it sends to the source is a
SELECT, issued by the destination over the foreign-data wrapper.

HOW TO RUN IT, AND WHY IN THREE PARTS
-------------------------------------
This database has 795 indexes and 179 sequences, and no views, functions,
triggers, identity columns or generated columns at all. That shape decides the
order. If the indexes and the foreign keys exist while a million rows land,
every row pays for all of them, and the children have to go in after their
parents. Load into bare tables and build the rest afterwards, which is what
`pg_restore` does by itself and what `--section` asks `pg_dump` for:

    cd backend
    # 1. BARE TABLES, sequences and column defaults - no index, no key.
    pg_dump --section=pre-data  --no-owner --no-privileges -d "$SRC" | psql "$DST"
    # 2. THE ROWS, Frankfurt fetching from Ohio. Order does not matter now.
    EU_DATABASE_URL='postgresql://...' python -E move_to_eu.py --copy
    # 3. PRIMARY KEYS, INDEXES AND FOREIGN KEYS, built once over full tables.
    #    Every key is validated as it is added, so this step is also the
    #    strongest check that the copy is sound: a duplicate or an orphan
    #    stops it.
    pg_dump --section=post-data --no-owner --no-privileges -d "$SRC" | psql "$DST"
    # 4. and count both sides.
    EU_DATABASE_URL='...' python -E move_to_eu.py --check

    EU_DATABASE_URL='...' python -E move_to_eu.py --link      # prove the path
    EU_DATABASE_URL='...' python -E move_to_eu.py --wipe      # empty it again
    EU_DATABASE_URL='...' python -E move_to_eu.py --teardown  # forget the link

**Nothing here is idempotent by primary key during step 2**, because in step 2
there are no primary keys yet. A table that already holds rows is therefore
left alone rather than topped up; to redo a copy, `--wipe` first.

A NOTE ON THE CREDENTIAL
------------------------
A user mapping stores the SOURCE password inside the DESTINATION's catalogue.
That is how the wrapper works and there is no way round it.

**THE LINK IS LEFT IN PLACE. The pharmacy asked for it on 9 December 2026:
do not tear it down.** `--teardown` exists and is never run as part of the
move. It is there for the day somebody decides the old region is finished
with, and only that person should run it. Keeping the link means a re-copy is
one command away, which is what the cutover needs.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.parse as urlparse
from pathlib import Path

import psycopg2
import psycopg2.extras

#: The name the link and the mirrored schema take on the destination. Plain
#: words, so that anybody who finds them later can tell what they were for.
SERVER = "the_old_region"
MIRROR = "over_there"

#: Tables that are the database's own bookkeeping rather than the pharmacy's
#: record. A copy of these is noise at best and a lie at worst.
SKIP = {"alembic_version"}


def _env_file() -> dict[str, str]:
    out: dict[str, str] = {}
    path = Path(__file__).with_name(".env")
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, _, value = line.partition("=")
            out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def addresses() -> tuple[str, str]:
    """The old database and the new one, neither of them ever printed."""
    env = _env_file()
    source = (os.environ.get("SOURCE_DATABASE_URL")
              or env.get("SEED_TARGET_URL") or env.get("DATABASE_URL") or "")
    dest = os.environ.get("EU_DATABASE_URL", "")
    if not source:
        sys.exit("No source. Set SOURCE_DATABASE_URL or SEED_TARGET_URL in "
                 "backend/.env.")
    if not dest:
        sys.exit("No destination. Set EU_DATABASE_URL.")
    return source, dest


def unpooled(url: str) -> str:
    """Neon's pooler is for an application, not for a bulk read.

    The pooler cannot hold the session state a long COPY or a foreign scan
    needs, and Neon's own migration note says to avoid it. The direct host is
    the same name with the pooler label taken out.
    """
    parts = urlparse.urlsplit(url)
    host = (parts.hostname or "").replace("-pooler", "")
    port = f":{parts.port}" if parts.port else ""
    user = parts.username or ""
    secret = parts.password or ""
    auth = f"{urlparse.quote(user)}:{urlparse.quote(secret)}@" if user else ""
    return urlparse.urlunsplit((parts.scheme, f"{auth}{host}{port}",
                                parts.path, parts.query, parts.fragment))


def tables(cur) -> list[str]:
    cur.execute("""
        SELECT c.relname
          FROM pg_class c
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public' AND c.relkind = 'r'
         ORDER BY c.relname
    """)
    return [r[0] for r in cur.fetchall() if r[0] not in SKIP]


def counted(cur, schema: str, names: list[str]) -> dict[str, int]:
    """Every table's row count in ONE round trip.

    180 separate counts is 180 journeys, and on a hosted database a journey
    is the cost. `query_to_xml` runs each count where the rows are.
    """
    if not names:
        return {}
    #: The doubled %% is for psycopg2, which reads this string with Python's
    #: own percent formatting first and raises on a bare %I. What Postgres
    #: receives is format('... %I.%I', ...).
    cur.execute("""
        SELECT t, (xpath('/row/c/text()',
                   query_to_xml(format('SELECT count(*) AS c FROM %%I.%%I',
                                       %s, t), false, true, '')))[1]
                  ::text::bigint
          FROM unnest(CAST(%s AS text[])) AS t
    """, (schema, names))
    return {name: int(n) for name, n in cur.fetchall()}


def in_dependency_order(cur, names: list[str]) -> tuple[list[str], list[str]]:
    """Parents before children, and whatever is left in a knot.

    A foreign key is checked as each row lands, so a child inserted before
    its parent is refused. Sorting the tables removes the need to disable
    anything - and a cycle, which no sort can satisfy, is returned separately
    rather than silently reordered.
    """
    wanted = set(names)
    cur.execute("""
        SELECT DISTINCT child.relname, parent.relname
          FROM pg_constraint k
          JOIN pg_class child  ON child.oid  = k.conrelid
          JOIN pg_class parent ON parent.oid = k.confrelid
          JOIN pg_namespace n   ON n.oid = child.relnamespace
         WHERE k.contype = 'f' AND n.nspname = 'public'
    """)
    needs: dict[str, set[str]] = {name: set() for name in names}
    for child, parent in cur.fetchall():
        if child in wanted and parent in wanted and child != parent:
            needs[child].add(parent)

    order: list[str] = []
    done: set[str] = set()
    left = set(names)
    while left:
        ready = sorted(t for t in left if not (needs[t] - done))
        if not ready:
            return order, sorted(left)          # a cycle; the caller decides
        order.extend(ready)
        done |= set(ready)
        left -= set(ready)
    return order, []


def columns_of(cur, schema: str, name: str) -> list[str]:
    cur.execute("""
        SELECT a.attname
          FROM pg_attribute a
          JOIN pg_class c ON c.oid = a.attrelid
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = %s AND c.relname = %s
           AND a.attnum > 0 AND NOT a.attisdropped
         ORDER BY a.attnum
    """, (schema, name))
    return [r[0] for r in cur.fetchall()]


def link(cur, source: str) -> None:
    """Point the new database at the old one."""
    parts = urlparse.urlsplit(unpooled(source))
    cur.execute("CREATE EXTENSION IF NOT EXISTS postgres_fdw")
    cur.execute(f"DROP SERVER IF EXISTS {SERVER} CASCADE")
    #: fetch_size is the whole performance of this. The wrapper's default is
    #: 100 rows a round trip, which across an ocean turns a 149 MB table into
    #: tens of thousands of journeys.
    cur.execute(f"""
        CREATE SERVER {SERVER} FOREIGN DATA WRAPPER postgres_fdw
        OPTIONS (host %s, port %s, dbname %s, sslmode 'require',
                 fetch_size '50000')
    """,
        (parts.hostname, str(parts.port or 5432),
         (parts.path or "/").lstrip("/").split("?")[0]))
    cur.execute(f"""
        CREATE USER MAPPING FOR CURRENT_USER SERVER {SERVER}
        OPTIONS (user %s, password %s)
    """, (parts.username, parts.password))
    cur.execute(f"DROP SCHEMA IF EXISTS {MIRROR} CASCADE")
    cur.execute(f"CREATE SCHEMA {MIRROR}")
    cur.execute(f"IMPORT FOREIGN SCHEMA public FROM SERVER {SERVER} "
                f"INTO {MIRROR}")

#: The tables a cutover has to be quiet in. A sale is the money; an audit row
#: is every other write the application makes, including the ones that take no
#: money at all; and a dispensing, a claim or a stock movement is a counter
#: still working even if nobody has paid yet. If none of these five has moved
#: between two readings a minute apart, nobody is using the system.
WATCH = ["sales", "audit_logs", "claims", "prescriptions", "stock_movements"]


def latest(cur, names):
    """When each of these was last written to, ON THE SOURCE.

    Asked ACROSS THE LINK, so this is still one connection to the destination
    and still nothing but a SELECT on the old region. Deliberately NOT the
    application's own clock: `now()` here and `max(created_at)` there are read
    in the same breath, so a reading carries its own reference point.
    """
    out = []
    for name in names:
        table = psycopg2.extensions.quote_ident(name, cur)
        cur.execute(f"SELECT max(created_at)::text, count(*) "
                    f"FROM {MIRROR}.{table}")
        when, rows = cur.fetchone()
        out.append((name, when, rows))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--copy", action="store_true",
                    help="link, then copy every table that is empty here")
    ap.add_argument("--quiet", action="store_true",
                    help="say when the SOURCE was last written to, so a "
                         "cutover is started on evidence rather than on "
                         "somebody's word that the tills are closed")
    ap.add_argument("--check", action="store_true",
                    help="count both sides and say where they differ")
    ap.add_argument("--wipe", action="store_true",
                    help="empty every table on the DESTINATION")
    ap.add_argument("--link", action="store_true",
                    help="only point the new database at the old one and "
                         "count what is over there - proves the cross-region "
                         "path before any schema exists here")
    ap.add_argument("--teardown", action="store_true",
                    help="forget the link, and the password it holds. NOT "
                         "part of the move - the pharmacy asked for the link "
                         "to be kept. Only run this deliberately.")
    ap.add_argument("--only", default="",
                    help="one table, for a retry")
    args = ap.parse_args()
    if not any((args.copy, args.check, args.wipe, args.teardown, args.link,
                args.quiet)):
        ap.error("say what to do")

    source, dest = addresses()
    here = psycopg2.connect(unpooled(dest))
    here.autocommit = True
    cur = here.cursor()

    cur.execute("SELECT current_setting('server_version'), current_database()")
    version, dbname = cur.fetchone()
    print(f"destination: PostgreSQL {version}, database {dbname}")

    if args.quiet:
        link(cur, source)
        cur.execute("SELECT now()::text")
        print(f"read at {cur.fetchone()[0]}")
        for name, when, rows in latest(cur, WATCH):
            print(f"  {name}: last written {when or 'never'}, "
                  f"{rows} row(s)")
        print("Read this TWICE, a minute apart. Two identical readings is "
              "the evidence; one reading is a guess.")
        return 0

    if args.link:
        clock = time.time()
        link(cur, source)
        cur.execute("""
            SELECT c.relname FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = %s AND c.relkind = 'f' ORDER BY 1
        """, (MIRROR,))
        over_there = [r[0] for r in cur.fetchall() if r[0] not in SKIP]
        built = time.time() - clock
        clock = time.time()
        want = counted(cur, MIRROR, over_there)
        print(f"the link took {built:.1f}s to build; counting all "
              f"{len(over_there)} table(s) across it took "
              f"{time.time() - clock:.1f}s")
        print(f"the old region holds {sum(want.values())} row(s) in "
              f"{sum(1 for v in want.values() if v)} non-empty table(s)")
        return 0

    mine = tables(cur)
    if not mine:
        print("The destination has no tables. Restore the schema first:\n"
              "  pg_dump --schema-only --no-owner --no-privileges -d <source>"
              " | psql -d <dest>")
        return 2
    print(f"destination holds {len(mine)} table(s)")

    if args.teardown:
        cur.execute(f"DROP SCHEMA IF EXISTS {MIRROR} CASCADE")
        cur.execute(f"DROP SERVER IF EXISTS {SERVER} CASCADE")
        print("The link is gone, and with it the stored password.")
        return 0

    if args.wipe:
        #: One statement, so the foreign keys between them never see a half
        #: emptied database. CASCADE is the truncation's, not a delete's.
        joined = ", ".join(f"public.{psycopg2.extensions.quote_ident(t, cur)}"
                           for t in mine)
        cur.execute(f"TRUNCATE {joined} RESTART IDENTITY CASCADE")
        print(f"emptied {len(mine)} table(s) on the destination")
        return 0

    link(cur, source)
    cur.execute("""
        SELECT c.relname FROM pg_class c
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = %s AND c.relkind = 'f'
    """, (MIRROR,))
    over_there = {r[0] for r in cur.fetchall()}

    missing = [t for t in mine if t not in over_there]
    extra = sorted(over_there - set(mine) - SKIP)
    if missing:
        print(f"NOT ON THE SOURCE, so nothing to copy: {missing}")
    if extra:
        print(f"ON THE SOURCE BUT NOT HERE - the schema is behind: {extra}")
        return 2

    work = [t for t in mine if t in over_there]
    if args.only:
        work = [t for t in work if t == args.only]
        if not work:
            print(f"no such table: {args.only}")
            return 1

    want = counted(cur, MIRROR, work)
    have = counted(cur, "public", work)

    if args.check:
        bad = [(t, want[t], have[t]) for t in work if want[t] != have[t]]
        for name, there, here_n in bad:
            print(f"  {name}: source {there}, destination {here_n}")
        total_there = sum(want.values())
        total_here = sum(have.values())
        print(f"{len(work) - len(bad)}/{len(work)} table(s) agree; "
              f"{total_there} row(s) on the source, {total_here} here")
        return 0 if not bad else 1

    order, knotted = in_dependency_order(cur, work)
    if knotted:
        print(f"these tables reference each other in a circle and are left "
              f"to the end: {knotted}")
        order = order + knotted

    started = time.time()
    moved = 0
    for name in order:
        if have[name]:
            print(f"  {name}: already holds {have[name]} row(s), left alone")
            continue
        if not want[name]:
            continue
        cols = columns_of(cur, "public", name)
        theirs_cols = set(columns_of(cur, MIRROR, name))
        gone = [c for c in cols if c not in theirs_cols]
        if gone:
            print(f"  {name}: SKIPPED - the source has no {gone}")
            continue
        quoted = ", ".join(psycopg2.extensions.quote_ident(c, cur)
                           for c in cols)
        table = psycopg2.extensions.quote_ident(name, cur)
        clock = time.time()
        try:
            cur.execute(f"INSERT INTO public.{table} ({quoted}) "
                        f"SELECT {quoted} FROM {MIRROR}.{table}")
        except psycopg2.Error as problem:
            print(f"  {name}: REFUSED after "
                  f"{time.time() - clock:.1f}s - "
                  f"{str(problem).strip().splitlines()[0]}")
            continue
        moved += cur.rowcount
        print(f"  {name}: {cur.rowcount} row(s) in "
              f"{time.time() - clock:.1f}s")

    #: Every sequence has to be told where the numbering got to, or the first
    #: sale after the cutover takes an id that is already on a receipt.
    cur.execute("""
        SELECT n.nspname, s.relname, dc.relname, a.attname
          FROM pg_class s
          JOIN pg_namespace n ON n.oid = s.relnamespace
          JOIN pg_depend d ON d.objid = s.oid AND d.classid = 'pg_class'::regclass
          JOIN pg_class dc ON dc.oid = d.refobjid
          JOIN pg_attribute a ON a.attrelid = dc.oid AND a.attnum = d.refobjsubid
         WHERE s.relkind = 'S' AND n.nspname = 'public'
    """)
    behind = 0
    for schema, seq, owner, column in cur.fetchall():
        cur.execute(
            f"SELECT setval(%s, COALESCE((SELECT max("
            f"{psycopg2.extensions.quote_ident(column, cur)}) FROM "
            f"public.{psycopg2.extensions.quote_ident(owner, cur)}), 1), "
            f"(SELECT max({psycopg2.extensions.quote_ident(column, cur)}) "
            f"IS NOT NULL FROM "
            f"public.{psycopg2.extensions.quote_ident(owner, cur)}))",
            (f"{schema}.{seq}",))
        behind += 1
    print(f"{behind} sequence(s) set to carry on from the last row")
    print(f"{moved} row(s) in {time.time() - started:.0f}s. "
          f"Now run --check.")
    here.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
