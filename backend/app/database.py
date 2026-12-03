import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings
from . import caps, tenancy

_is_sqlite = settings.DATABASE_URL.startswith("sqlite")


def _normalise(url: str) -> str:
    """Point a bare postgres URL at the driver that is actually installed.

    Hosting platforms hand out `postgresql://...` (and Heroku-style `postgres://`).
    SQLAlchemy maps both to psycopg2, which this project does not install — it
    uses psycopg 3. The build then succeeds and the process dies on first import
    with ModuleNotFoundError, which looks like a deployment fault rather than a
    one-word URL problem. Naming the driver explicitly avoids that entirely.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


#: Keepalives, so a connection that dies mid-query fails instead of hanging.
#:
#: `pool_pre_ping` checks a connection when it is handed out, which catches the
#: pooler having closed it between requests. It does nothing for a socket that
#: dies while a query is in flight: the read simply blocks, for ever, with no
#: exception for anything to retry. A seeding run against a hosted database sat
#: like that for twenty-five minutes at nought per cent CPU, looking from the
#: outside exactly like slow progress.
#:
#: These make the kernel probe an idle socket and give up after about a minute,
#: which turns a silent hang into an ordinary error the retry loop can act on.
#: FIFTEEN SECONDS IS THE RIGHT WAIT FOR A WEB REQUEST AND THE WRONG ONE FOR A
#: SCRIPT. A hosted Postgres that has gone to sleep takes several seconds to
#: wake, and on a slow line that first connection has been measured at over
#: nine; fifteen leaves almost nothing spare, and what the caller sees is
#: "connection timeout expired", which reads as the database being down. A
#: person waiting on a screen cannot be made to wait three quarters of a
#: minute, but a one-off run against the hosted database can and should, so the
#: wait is the default for the application and raised by the scripts that are
#: not serving anybody.
_PG_CONNECT_ARGS = {
    # NO SERVER-SIDE PREPARED STATEMENTS. The hosted database is reached
    # through a pooler in transaction mode, which hands a session's statements
    # to whichever server connection is free when the transaction starts.
    # psycopg prepares a statement it has seen five times and refers to it by
    # name afterwards, and that name belongs to the server connection the
    # PREPARE happened to land on — so the reference can arrive somewhere that
    # has never heard of it. What that looks like is not a missing statement
    # but a result stream out of step: `received 2 results from command
    # 'COMMIT'`, from a COMMIT that collected somebody else's answer as well
    # as its own. None means psycopg sends the query each time instead, which
    # costs a plan per execution and buys a server that boots.
    "prepare_threshold": None,
    "connect_timeout": int(os.environ.get("DB_CONNECT_TIMEOUT") or 15),
    # A CEILING ON ONE STATEMENT, WHICH IS A BACKSTOP AND NOT A POLICY.
    #
    # Nothing bounded how long a single query could run. On 3 December 2026 an
    # export asked a paged report for every row it had, and the process went
    # from 400 MB to the 2 GB instance limit between two samples of the
    # metrics graph - one vertical line, no climb, and no entry in the access
    # log, because uvicorn logs a request when it finishes and that one never
    # did. Three outages, and each closed dispensing across the pharmacy.
    #
    # The export is fixed where it was actually wrong, in
    # `reports/engine.EXPORT_CEILING` and a streaming workbook. This is for the
    # one nobody has found yet. Past two minutes a statement is not slow, it is
    # unbounded, and the difference matters: a slow query inconveniences the
    # person who asked for it, an unbounded one takes every till offline.
    # Postgres raises `QueryCanceled`, that one request answers 500, and the
    # other counters never find out.
    #
    # Two minutes rather than thirty seconds because the month-end reports
    # genuinely take tens of seconds over a year of sales, and a guard that
    # fires on correct work is a guard somebody switches off. The boot lifts it
    # for itself - see `main._take_the_boot_lock` and `migrate.run_migrations`,
    # both of which may legitimately run longer - and `DB_STATEMENT_TIMEOUT=0`
    # lifts it everywhere for a one-off.
    "options": "-c statement_timeout="
               + str(os.environ.get("DB_STATEMENT_TIMEOUT") or 120_000),
    "keepalives": 1,
    "keepalives_idle": 30,
    "keepalives_interval": 10,
    "keepalives_count": 5,
}

engine = create_engine(
    _normalise(settings.DATABASE_URL),
    connect_args=({"check_same_thread": False, "timeout": 30} if _is_sqlite
                  else _PG_CONNECT_ARGS),
    # WHY THIS IS NOT `pool_pre_ping`.
    #
    # Pre-ping sends a SELECT 1 on every checkout to prove the connection is
    # still alive. That is one database round trip before the query you
    # actually wanted, and it is free only when the database is next door.
    #
    # Measured against the hosted API it is not next door: a round trip costs
    # about a hundred milliseconds, so pre-ping was adding that to every
    # request, twice on a POST — once for the request's own session and once
    # for the audit write's.
    #
    # `pool_recycle` buys the same protection differently: a connection older
    # than this is discarded before it is handed out rather than tested. Set
    # below the idle timeout a pooler uses, so a connection is retired while it
    # is still certainly good instead of being checked after it might not be.
    # The keepalives above remain the guard against a socket that dies mid
    # query, which pre-ping never covered anyway.
    pool_pre_ping=_is_sqlite,
    pool_recycle=240,
    # More connections than the worker threads that can ask for one. At the
    # default five-plus-ten, requests waiting their turn on a lock held every
    # connection, and the request holding the lock could not get one to finish
    # with: thirty seconds of nothing, then errors, from twenty scripts at once.
    # Starlette runs sync endpoints on forty threads; middleware needs a few more.
    pool_size=10,
    max_overflow=40,
)


if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        """SQLite's defaults are wrong for a shop with more than one till.

        Three of these fix real problems rather than tuning anything:

        * **foreign_keys is OFF by default.** Every ForeignKey in models.py is
          decorative until this is set — SQLite will happily store a sale item
          pointing at a product that does not exist. This is the important one.

        * **The default journal is a rollback journal**, under which a writer
          locks the whole database against readers. Two tills billing at once
          is the normal case in a pharmacy, not an edge case. WAL lets readers
          carry on while a write is in flight.

        * **busy_timeout is 0**, so the second concurrent writer fails
          immediately with "database is locked" rather than waiting its turn.
          That surfaces to a cashier as a random failed sale. Five seconds of
          patience turns almost all of them into a slight pause instead.

        `synchronous=NORMAL` is the recommended pairing with WAL: durable across
        an application crash, and only at risk from a power cut mid-write, which
        is what the receipt hash chain and the fiscal queue exist to survive.
        """
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


# Every ORM read on a session from this factory is filtered by pharmacy. Done
# once, here, so that no query anywhere has to remember — see `tenancy` for why
# the alternative does not work.
tenancy.install(SessionLocal)

# And then narrowed again to the shops the person works in. Installed after
# tenancy and never instead of it: the two answer different questions, and a
# branch filter on its own would happily show one customer another customer's
# branch. See `branch_scope` for why the unset default points the opposite way
# to tenancy's.
#
# Imported here rather than at the top because it reads the models, which
# import this module for `Base`.
from . import branch_scope  # noqa: E402

branch_scope.install(SessionLocal)

# Every new patient is given a profile number as it is written, by whichever
# door it came in. See patient_numbers.py.
from . import patient_numbers  # noqa: E402

patient_numbers.install()


def job_session():
    """A session for work with no request behind it, carrying the same guards.

    `get_db` registers the tenant and branch stamps per session, because they
    bind to that session's identity map. Every scheduled job called
    `SessionLocal()` directly and therefore had NEITHER, which is not a
    theoretical difference: a job that writes a tenant row then writes it with
    no pharmacy, and a row with no pharmacy is invisible to the tenant it is
    about, because the scoping filter matches on that column.

    That is how the stock sweep filed 1,081 findings nobody could see. It was
    found by a person noticing a screen was emptier than it ought to be, which
    is not a detection method.

    A job still has no tenant in force, so the stamp has nothing to write with
    and says so in the log instead — which is the point. The job then passes
    `pharmacy_id=` explicitly, off the record it is working on, and the
    warning stops.
    """
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    # And names go in in capitals, from an importer exactly as from a screen.
    caps.stamp(db)
    return db


def get_db():
    db = SessionLocal()
    # New rows get the pharmacy in force. Registered per session rather than on
    # the class so the handler is bound to this session's identity map.
    tenancy.stamp(db)
    # And the branch, where the person works in exactly one.
    branch_scope.stamp(db)
    # NAMES ARE STORED IN CAPITALS, and this is the only place that makes it
    # true. The forms uppercase as you type, but as a courtesy - a rule that
    # lived only there would be undone by the first spreadsheet imported.
    caps.stamp(db)
    try:
        yield db
    finally:
        db.close()
