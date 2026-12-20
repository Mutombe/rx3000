import logging
import time
from importlib import import_module
from datetime import datetime, timezone
from pathlib import Path
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from .middleware_tenancy import TenancyMiddleware
from .middleware_delete import DeletesNeedTheRightMiddleware
from .middleware_freeze import BranchFreezeMiddleware
from fastapi.responses import JSONResponse
from fastapi import encoders

from . import schedule_policy
from .services import pharmacy_identity
from .audit import AuditMiddleware
from .config import settings
from sqlalchemy.orm import Session

from .auth import get_current_user
from .database import Base, SessionLocal, engine, get_db
from .models import User
from .limits import RequestSizeLimit
from .migrate import run_migrations
from .routers import (
    admin_router, ai_router, auth_router, claiming_router, claims_admin_router,
    compounding_router,
    crm_router, currency_router, deferred_router,
    price_rules_router,
    notifications_router,
    transfer_notes_router,
    captures_router,
    dispensing_extras_router, freetype_router, gateway_router,
    repack_router,
    dispensing_router,
    helpdesk_router, leads_router, ledger_router, marketing_router, payables_router,
    clinical_terms_router,
    scorecard_router,
    pharmacies_router,
    detail_router,
    edit_router,
    messages_router,
    patients_router,
    periods_router, pos_router,
    prescriptions_router, register_router, reminders_router, reports_router,
    accounts_router,
    branches_router,
    portal_router,
    driver_portal_router,
    app_router,
    updates_router,
    profile_router,
    settings_router,
    stocktake_router,
    hr_router,
    scan_router,
    scanner_router,
    search_router,
    terminals_router,
    shifts_router, stock_router, system_router, to_follows_router,
    samples_router,
    instruments_router,
    claim_recon_router,
    recon_router,
    seasons_router,
    performance_router,
    compliance_router,
    hq_router,
    order_formats_router, quotations_router,
    rfq_router,
)
from .seed import (
    seed, seed_claiming_if_empty, seed_crm_if_empty,
    seed_diagnosis_codes_if_empty, seed_formulary_if_empty,
    seed_gateway_if_empty,
)
from .services import scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")


#: The key for the boot lock. Arbitrary and fixed; it only has to be the same
#: number in every worker of this service and different from anything else
#: taking an advisory lock on this database.
BOOT_LOCK = 7950001

#: How long a worker waits for the one ahead of it to finish migrating.
#: Generous, because the wait is for a real migration on a real database and
#: the alternative to waiting is running it twice at once.
BOOT_LOCK_WAIT = "600s"


def _take_the_boot_lock():
    """Hold a lock so exactly one worker does the startup writes.

    WHAT THIS FIXES, AND IT WAS NEVER A MEMORY PROBLEM

    Render starts uvicorn with `WEB_CONCURRENCY=2` - it says so in the deploy
    log - so TWO worker processes run this lifespan against one database at
    the same moment. Every boot write below was therefore being done twice,
    concurrently: `create_all`, the migrations, the tenancy backfill, the
    branch backfill, the chart of accounts, every `seed_*_if_empty`.

    Mostly that raced harmlessly: each piece is short and idempotent. It
    stopped being harmless the day a migration updated a large table.

        psycopg.errors.DeadlockDetected: deadlock detected
        DETAIL: Process 560319 waits for ShareLock on relation 33317;
                blocked by process 560317.
                Process 560317 waits for ShareLock on relation 33317;
                blocked by process 560319.

    Two workers, one relation, each holding what the other wanted. The
    lifespan raised, uvicorn restarted the worker, the worker imported the
    application again - 137 MB a time - and Render killed the instance for
    using over 2 GB. The memory was the symptom, the restart loop was the
    mechanism, and this deadlock is the fault. Every till read "No connection
    to the server" and dispensing was closed.

    A LOCK, NOT A FLAG. An environment variable or a file saying "this one
    migrates" is another thing to get right at deploy time and is wrong the
    first time that worker dies. Postgres already has exactly this: an
    advisory lock belongs to a session and is released when the session ends,
    including when the process is killed - so a worker that dies halfway
    through a migration does not leave the next deployment waiting for ever.

    THE SECOND WORKER STILL MIGRATES once it has the lock. It does not skip:
    it runs against a database the first worker has already brought up to
    date, where every step is a no-op costing a few milliseconds of
    inspection. Skipping would mean trusting that the other worker got as far
    as this one needs, which is the same race with a longer fuse.

    Returns the connection holding the lock, or None where there is nothing
    to hold it with - SQLite, and anything else with one process.
    """
    if engine.dialect.name != "postgresql":
        return None
    conn = engine.connect()
    try:
        # BOUNDED, because an endless wait is the same outage wearing a
        # quieter face: the worker would sit in "Waiting for application
        # startup" for ever and the platform would report a timeout instead
        # of a deadlock. `lock_timeout` covers the advisory wait.
        # NO STATEMENT CEILING ON THIS ONE. `database._PG_CONNECT_ARGS`
        # puts a two-minute `statement_timeout` on every connection, and
        # waiting for an advisory lock IS a statement - so without this the
        # wait below would be cancelled at two minutes however long
        # `lock_timeout` says, and the second worker would barge into a
        # migration the first one is still running. That is the deadlock this
        # whole function exists to prevent.
        conn.exec_driver_sql("SET statement_timeout = 0")
        conn.exec_driver_sql(f"SET lock_timeout = '{BOOT_LOCK_WAIT}'")
        # `exec_driver_sql` with the constant interpolated rather than a
        # bound parameter: BOOT_LOCK is a module constant integer, and the
        # two drivers this has to work under spell their placeholders
        # differently.
        conn.exec_driver_sql(f"SELECT pg_advisory_lock({BOOT_LOCK})")
        conn.exec_driver_sql("SET lock_timeout = 0")
        conn.commit()
        return conn
    except Exception:                                          # noqa: BLE001
        # Timed out, or the lock could not be taken. Another worker has been
        # migrating for ten minutes, so it is either nearly done or wedged,
        # and this worker helps in neither case by refusing to start. Go on
        # and let the migrations find what they find: they are idempotent,
        # and a server that will not boot is worse than one that checked
        # twice.
        log.warning(
            "Did not get the boot lock within %s. Another worker is still "
            "migrating; starting anyway and letting the migrations run as "
            "no-ops.", BOOT_LOCK_WAIT)
        try:
            conn.close()
        except Exception:                                      # noqa: BLE001
            pass
        return None


def _drop_the_boot_lock(conn) -> None:
    """Let the next worker in. The lock goes with the session regardless."""
    if conn is None:
        return
    try:
        conn.exec_driver_sql(f"SELECT pg_advisory_unlock({BOOT_LOCK})")
        conn.commit()
    except Exception:                                          # noqa: BLE001
        log.warning("Could not release the boot lock explicitly; it is "
                    "released when this connection closes.")
    try:
        conn.close()
    except Exception:                                          # noqa: BLE001
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ONE WORKER AT A TIME, from here to the end of the seeding. See
    # `_take_the_boot_lock`: everything between these two calls writes, and
    # two workers doing it at once deadlocked production.
    _boot_lock = _take_the_boot_lock()
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    # Before anything serves a request. The scoping narrows a query with no
    # pharmacy in force to nothing, so a deployment that adds the column and
    # stops there comes up with every screen empty and every patient apparently
    # gone, which is a worse morning than a failed migration.
    from .tenancy_backfill import run as _backfill_tenants
    from . import tenancy as _tenancy
    stamped, founding_pharmacy = _backfill_tenants(engine)
    if stamped:
        log.info("Tenancy backfill stamped %s row(s)", stamped)

    # The rest of startup runs *as* the founding pharmacy.
    #
    # Boot-time work — the default branch, the chart of accounts, the
    # demonstration data — writes rows like any request does, and a row written
    # with no pharmacy in force belongs to nobody and is visible to nobody. The
    # first symptom of getting this wrong is not an error: it is
    # `default_branch` failing to see the branch that already exists, deciding
    # there is none, and colliding with its unique code.
    _tenant_token = _tenancy.set_current_pharmacy(founding_pharmacy)
    # Every pre-branch row gets a home. A batch belonging to no branch is stock
    # that has vanished from the system while sitting on a shelf.
    from .database import SessionLocal
    from .services import branches as _branches
    with SessionLocal() as _db:
        moved = _branches.ensure_backfilled(_db)
        if moved:
            log.info("Backfilled %s row(s) to the default branch", moved)
    db = SessionLocal()
    # Seeded rows belong to the founding pharmacy, as a request's would. Without
    # the stamp a fresh database wrote its first users with no pharmacy, the
    # scoping then hid them from the very next query, and startup failed on
    # "no admin" — every new installation, before anybody could sign in.
    _tenancy.stamp(db)
    try:
        seed(db)
        seed_crm_if_empty(db)
        seed_claiming_if_empty(db)
        seed_formulary_if_empty(db)
        seed_diagnosis_codes_if_empty(db)
        seed_gateway_if_empty(db)
        # The vocabulary behind the allergy and condition fields. Added on
        # every boot rather than only a fresh one, so an existing pharmacy
        # picks up terms shipped in a later release.
        from .routers.clinical_terms_router import seed_if_empty as _terms
        _terms(db)
        from .services.ledger import ensure_chart
        ensure_chart(db)
        from .services import sig as _sig
        _sig.seed_if_empty(db)
        from .helpers import ensure_opening_batches
        if ensure_opening_batches(db):
            db.commit()

        # A deployment with nothing in it gets the demonstration pharmacy.
        #
        # Until now this only ever ran from a laptop, against the local SQLite
        # file, while production runs Postgres, so every screen was empty there
        # and the reason was invisible from either side. It refuses to touch a
        # database that already has trade in it.
        if settings.SEED_DEMO_DATA:
            try:
                from .realseed import run_if_thin
                made = run_if_thin(db)
                if made:
                    log.info("Seeded the demonstration pharmacy: %s",
                             ", ".join(f"{v} {k}" for k, v in made.items() if v))
            except Exception:  # noqa: BLE001 - seed data is never worth the server
                log.exception("Could not seed demonstration data; starting anyway")
                db.rollback()
    finally:
        db.close()
        _tenancy.reset_current_pharmacy(_tenant_token)
        # The writes are done. Everything after this - warming the imports,
        # starting the scheduler - is per-worker by nature and wants no lock.
        _drop_the_boot_lock(_boot_lock)
    # EVERY MODULE A COUNTER NEEDS, IN BEFORE THE COUNTER OPENS.
    #
    # Most of the services below are imported inside the handler that uses
    # them, because importing them at the top of a router makes a cycle. That
    # is the right shape for the code and the wrong shape for the first person
    # to use it after a restart: measured, capturing the first script of the
    # morning cost 546ms against 78ms for the second, and all of the
    # difference was imports.
    #
    # Nothing is imported here that is not already imported somewhere below -
    # this only decides WHEN, and boot is the moment nobody is waiting. A
    # module that cannot be imported at boot is not fatal: it will be imported
    # on first use exactly as it is today.
    _warm = 0
    for module in (
            ".services.scripts", ".services.sig", ".services.claim_form",
            ".services.claim_form_rx", ".services.claim_copy",
            ".services.claim_switch", ".services.claims_engine",
            ".services.dispense_attempts", ".services.script_cancel",
            ".services.pharmacy_identity", ".services.barcodes",
            ".services.counselling", ".services.messages",
            ".services.schedule_policy", ".services.holds",
            ".services.member_standing", ".services.to_follows",
            ".services.labels", ".services.nav_counts", ".concurrency",
    ):
        try:
            import_module(module, __package__)
            _warm += 1
        except Exception:  # noqa: BLE001 - a warm-up never stops a boot
            log.debug("Could not warm %s; it will import on first use", module)
    log.info("Warmed %s dispensary module(s)", _warm)

    scheduler.start()
    yield
    # The audit rows that were still being written when this began. They are
    # no longer awaited per request, so shutdown is where they are collected —
    # otherwise a deploy silently drops whatever was in flight, which is the
    # one thing a log that exists to be complete must not do.
    from . import audit as _audit
    settled = await _audit.settle()
    if settled:
        log.info("Settled %s audit write(s) before shutdown", settled)
    scheduler.stop()


# When this process began, as an epoch and as a readable time.
#
# Two values on purpose. `datetime.utcnow().timestamp()` reads a naive UTC time as
# local, which here shifted the comparison by two hours and reported a
# just-started server as stale — the check accusing itself of the fault it exists
# to find.
_STARTED_EPOCH = time.time()
_STARTED = datetime.utcnow()

# ---------------------------------------------------------------------------
# EVERY TIME THIS API SENDS SAYS WHICH ZONE IT IS IN
# ---------------------------------------------------------------------------
#
# This software stores UTC - 315 calls to `datetime.utcnow()` against a
# handful of `datetime.now()`, and those few are filenames and printed
# strings. What it SENT was bare: `jsonable_encoder` turns a naive datetime
# into "2026-11-20T06:15:33" with nothing to say which zone that is, and
# `new Date(...)` in a browser reads a string with no zone as LOCAL time.
#
# Harare is UTC+2, so every timestamp this API has ever drawn on a screen was
# TWO HOURS EARLY. A sale at 08:15 showed as 06:15. The till picks up a
# shortfall bag by its time, a cash-up is argued from the times on the sales
# in it, and an audit row is only worth having if its clock agrees with the
# clock on the wall.
#
# It was found and fixed twice already, module by module - `script_documents`
# and `nexus_documents` each grew their own `_utc` helper, and the first one's
# comment says why. Two modules out of forty is not a fix, it is two places
# that happen to be right. This is the one place every response passes
# through, so it is where the rule belongs.
#
# NAIVE ONLY. A value that already carries a zone is sent as it is - it knows
# better than this does. `date` is untouched: a date of birth is not an
# instant and has no zone.
def _as_utc(value: datetime) -> str:
    return (value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None else value).isoformat()


encoders.ENCODERS_BY_TYPE[datetime] = _as_utc

app = FastAPI(title="RX5000 Pharmacy Management System", version="1.0.0", lifespan=lifespan)

# Bounds every size parameter before a handler sees it. Above the audit log so
# what is recorded is what was actually served.
# Outermost of the application middlewares, so the pharmacy is in force before
# anything else, including the audit log, reads a row.
# Inside tenancy, so the pharmacy is already in force, and before
# anything writes. A freeze enforced in each router is a freeze missing
# from the one endpoint nobody remembered.
# INNERMOST of the three, so the pharmacy is already in force when it asks
# `permissions.check` what this role may do here - the role matrix is a
# per-pharmacy table. Starlette runs the LAST one added outermost, so first
# here is innermost. Only DELETE requests reach past its first line.
app.add_middleware(DeletesNeedTheRightMiddleware)
app.add_middleware(BranchFreezeMiddleware)
app.add_middleware(TenancyMiddleware)
app.add_middleware(RequestSizeLimit)

app.add_middleware(AuditMiddleware)


def keep_the_fault(request: Request, exc: BaseException) -> str:
    """Write an unhandled error down where somebody can read it. Returns a mark.

    THE MESSAGE PROMISED A LOG THAT DID NOT EXIST.

    "The pharmacy's support log has the detail" was true only of a log file on
    a hosted server that nobody at a pharmacy can open, and that the person
    diagnosing it cannot read either. So the one sentence the product says when
    it has no other answer sent everybody to a place with nothing in it. A
    counter reported "the support log error" four times in one morning and
    there was no way to tell which of four faults any of them was.

    So the fault is written to the audit trail, which is in the database the
    pharmacy already owns, next to the request that caused it - and the
    response carries a short mark so that "it failed again" can be matched to
    one row rather than to a morning.

    It can never make things worse: the whole thing is inside a try, and a
    failure to record a fault must not replace the fault. The original
    exception is already being logged by the caller either way.
    """
    mark = f"{int(time.time() * 1000) % 100_000_000:08d}"
    try:
        from .models import AuditLog

        detail = f"{type(exc).__name__}: {exc}".replace("\n", " ")
        db = SessionLocal()
        try:
            db.add(AuditLog(
                action=(request.method or "")[:10],
                path=str(request.url.path)[:200],
                # The type and message, which is what says WHICH fault this is.
                # Truncated to the column rather than widened: a stack trace
                # belongs in the server log, and the top line is what names it.
                summary=f"[{mark}] {detail}"[:200],
                status_code=500,
                username=getattr(getattr(request, "state", None),
                                 "actor_name", "")[:50] or "",
                user_id=getattr(getattr(request, "state", None),
                                "actor_id", None),
                created_at=datetime.utcnow()))
            db.commit()
        finally:
            db.close()
    except Exception:                                      # noqa: BLE001
        logging.getLogger("rx5000").exception(
            "could not record the fault that just happened")
    return mark


class ErrorsKeepTheirHeaders(BaseHTTPMiddleware):
    """Catch an unhandled exception INSIDE the CORS layer.

    `@app.exception_handler(Exception)` is registered below and does not do
    this, whatever its docstring claimed. Starlette installs a handler for
    `Exception` into `ServerErrorMiddleware`, which is the outermost layer of
    the stack, outside CORS. Its response therefore never passes back through
    the CORS middleware and carries no `Access-Control-Allow-Origin`.

    The browser can only see that the header is absent, so it reports a
    cross-origin failure. That has now cost two diagnoses here: a per-branch
    query filtering on a column that does not exist, and a draft that would not
    finalise. Both were server errors with a real traceback in the log, and
    both arrived as "blocked by CORS policy", pointing at the deployment
    configuration, on a different layer, in a different subsystem.

    Added BEFORE `CORSMiddleware`, which with `add_middleware` means it sits
    inside it: the last middleware added is the outermost. So an exception is
    turned into an ordinary response here, and the CORS layer decorates it on
    the way out like any other.
    """

    async def dispatch(self, request: Request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:                           # noqa: BLE001
            log_early = logging.getLogger("rx5000")
            log_early.exception("Unhandled error on %s %s",
                                request.method, request.url.path)
            mark = keep_the_fault(request, exc)
            return JSONResponse(
                status_code=500,
                content={
                    "detail": f"Something went wrong at our end. Quote {mark} "
                              f"to whoever looks after this system and they "
                              f"can see exactly what it was.",
                    # Enough to find it in the log without putting a stack
                    # trace on a public endpoint.
                    "where": f"{request.method} {request.url.path}",
                    "mark": mark,
                })


class ConfirmationFollowsTheWork(BaseHTTPMiddleware):
    """Renew a live confirmation on the way out, so it expires on idleness.

    `services/at_the_counter` issues a short-lived token naming whoever is
    standing at the till. Short, because a signed token cannot be revoked and
    that lifetime is the only thing standing in for revocation. But a hard
    twenty minutes would also cut off somebody who has been serving a queue
    continuously for twenty-one, which is not the behaviour anybody wants: the
    question a confirmation answers is "is this person still here", and a
    stream of requests is the answer.

    So every answered request hands back a fresh token. The front end stores
    what comes back, and the confirmation then lapses from quiet rather than
    from elapsed time - the same shape as the screen lock, for the same
    reason.

    Nothing is minted for a request that did not carry one, and nothing is
    checked here: this re-signs the same subject the token already names, and
    a header that cannot be read is simply left alone for the route that
    actually resolves it to refuse.

    IT IS USELESS WITHOUT `expose_headers`. See the CORS block below: every
    front end here is cross-origin, so a response header the browser is not
    told to expose is one the page cannot read, with nothing failing anywhere.
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        said = request.headers.get("x-actor", "")
        if said and response.status_code < 400:
            from .services import at_the_counter
            try:
                response.headers["X-Actor"] = at_the_counter.slide(said)
            except Exception:  # noqa: BLE001
                # A confirmation that cannot be renewed is one the route has
                # already refused, or one about to be. Never worth an error of
                # its own here.
                pass
        return response


app.add_middleware(ConfirmationFollowsTheWork)
app.add_middleware(ErrorsKeepTheirHeaders)

app.add_middleware(
    CORSMiddleware,
    # Development origins, plus whatever the deployment says its site is. A
    # hosted API and a hosted static site are two different origins, so without
    # the deployed hostname here every request from the browser is blocked by
    # CORS and the application looks broken with no error in the server log.
    allow_origins=[
        "http://localhost:5180", "http://127.0.0.1:5180",
        # The desktop shell. Its webview is a real browser with a real origin,
        # so the API has to allow it like any other: Tauri serves the bundled
        # front end from tauri://localhost on macOS and Linux and from
        # http://tauri.localhost on Windows. Without these the till renders,
        # the user types a password, and fetch fails before a request ever
        # leaves the machine — reported only as "Failed to fetch", with nothing
        # in the server log because the server was never reached.
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
        *[o for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()],
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # A RESPONSE HEADER THE BROWSER CANNOT READ IS A HEADER THAT WAS NOT SENT.
    #
    # `allow_headers` is about what the browser may SEND. Reading one back off
    # a cross-origin response needs `expose_headers`, and every front end here
    # is cross-origin: the dev server on 5180 talks to 8177, and the desktop
    # shell's webview talks to a hosted API from http://tauri.localhost. So
    # without this the server sets the header, the browser hides it, and
    # `res.headers.get(...)` is null with nothing failing anywhere.
    #
    # `X-Actor` is a renewed confirmation of who is standing at the till. Lose
    # it and the symptom is that the named person silently stops being named
    # about twenty minutes in - no error, no console warning, nothing in the
    # server log, because the server did its part correctly.
    #
    # `X-Actor-Stale` tells the till that the confirmation ran out so it can
    # ask again, rather than putting a refusal in front of somebody who is
    # still standing there.
    expose_headers=["X-Actor", "X-Actor-Stale", "X-Actor-Void",
                    # Over a ceiling, and a second person can approve it.
                    # Sent by `auth.requires` and `permissions.spend` since
                    # each was written and unreadable by every front end
                    # here, all of which are cross-origin - so a refusal
                    # that could have been escalated arrived looking like a
                    # flat no, and the screen's only move was to say no too.
                    "X-Needs-Approval",
                    # THE NAME EVERY DOWNLOAD IS SAVED UNDER.
                    #
                    # `Content-Disposition` is not a simple response header,
                    # so a browser hides it from cross-origin JavaScript
                    # unless it is listed here - and EVERY front end in this
                    # product is cross-origin to this API. So
                    # `res.headers.get("Content-Disposition")` has always
                    # come back null in the browser, `api.blob` has always
                    # parsed an empty filename, and `downloads.fetchFile`
                    # has always fallen through to its last resort: the
                    # BUTTON'S LABEL with the spaces hyphenated.
                    #
                    # An inter-branch transfer note therefore saved as
                    # "the-IBT-note" - no extension - which Windows will
                    # not open and which reads as a corrupt file. Reported
                    # as "I don't understand the format of the IBT notes
                    # and receipts, why don't you just make them PDFs".
                    # They were PDFs the whole time. They arrived unnamed.
                    #
                    # The exports that escaped it are the ones whose caller
                    # passes a filename of its own; that argument is a
                    # belt, and this is the braces it was standing in for.
                    "Content-Disposition"],
)

for router_module in (
    auth_router, patients_router, prescriptions_router, dispensing_router, pos_router,
    stock_router, register_router, reminders_router, reports_router,
    shifts_router, admin_router, crm_router, leads_router, marketing_router,
    helpdesk_router, ai_router, currency_router, claiming_router,
    compounding_router, gateway_router, claims_admin_router, periods_router,
    to_follows_router, deferred_router, messages_router, ledger_router,
    dispensing_extras_router, system_router, profile_router, portal_router,
    driver_portal_router, app_router, updates_router,
    accounts_router,
    branches_router, scan_router, scanner_router, stocktake_router,
    hr_router,
    captures_router,
    settings_router, payables_router, detail_router, clinical_terms_router,
    scorecard_router,
    pharmacies_router,
    instruments_router,
    claim_recon_router,
    recon_router,
    seasons_router,
    performance_router,
    compliance_router,
    hq_router,
    order_formats_router, rfq_router,
    freetype_router,
    repack_router,
    edit_router,
    search_router,
    terminals_router,
):
    app.include_router(router_module.router)
app.include_router(samples_router.router)

app.include_router(portal_router.admin)  # staff-side link issuing
app.include_router(leads_router.public)  # unauthenticated web-to-lead / web-to-case
app.include_router(price_rules_router.router)
app.include_router(transfer_notes_router.router)  # stock between shops
app.include_router(notifications_router.router)  # the bell
app.include_router(performance_router.money)  # recording what was spent
app.include_router(order_formats_router.orders)  # an order as a file
app.include_router(order_formats_router.catalogue)  # their codes for our lines
app.include_router(quotations_router.router)  # a price offered to a company


log = logging.getLogger("rx5000")


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    """Return a real response for an unhandled error, not a bare 500.

    Starlette's default error handler sits *outside* the CORS middleware, so an
    unhandled exception reaches the browser with no Access-Control-Allow-Origin
    header. Chrome then reports it as a CORS failure, and you go looking for a
    configuration problem that does not exist while the actual traceback sits in
    the server log. Handling it here means the response passes back through the
    middleware stack, keeps its CORS headers, and says what it is.

    The message is deliberately generic: the log has the detail, and a stack
    trace on a public endpoint tells an attacker about your dependencies.
    """
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    mark = keep_the_fault(request, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Something went wrong at our end. Quote {mark} to "
                           f"whoever looks after this system and they can see "
                           f"exactly what it was.",
                 "mark": mark},
    )


#: The last answer `_code_stamp` worked out, and when.
_STAMP_SAID: dict = {}
_STAMP_AT: float = 0.0

#: How long that answer stands for.
#:
#: NOT A GUESS AT HOW OFTEN CODE CHANGES - a bound on how long this may be
#: wrong by. Half a minute is far shorter than any deploy takes to go round,
#: and far longer than the gap between two tills asking.
_STAMP_FOR = 30.0


def _code_stamp() -> dict:
    """When the code this process is running was last written.

    A server left running while the code moves on answers every request happily
    with yesterday's behaviour, and the symptom is a 404 on an endpoint that
    plainly exists. That has cost five separate diagnoses here, and once left
    production serving an API three days older than the front end talking to it.

    The newest mtime across the app is a good enough stamp and needs no build
    tooling: it is exactly the question being asked — is this process older than
    the code on disk?

    WORKED OUT AT MOST TWICE A MINUTE, THOUGH. The front end polls /api/health
    on a timer from every till in every shop, and answering it walks 292 source
    files and stats each one: measured at 20-34ms of the server's time, per
    till, per tick, for a fact that changes when somebody deploys. So the
    answer stands for `_STAMP_FOR` seconds. What it costs is being up to half a
    minute late in saying the code moved, which is nothing against how long a
    deploy takes; what it buys is the poll becoming free.
    """
    global _STAMP_SAID, _STAMP_AT
    now = time.time()
    if _STAMP_SAID and now - _STAMP_AT < _STAMP_FOR:
        return dict(_STAMP_SAID)
    here = Path(__file__).resolve().parent
    newest = 0.0
    for path in here.rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    _STAMP_SAID = {
        "code_written_at": datetime.utcfromtimestamp(newest).isoformat() + "Z" if newest else None,
        "process_started_at": _STARTED.isoformat() + "Z",
        # The comparison a caller actually wants, made here rather than left to
        # every client to get right.
        # Both epochs, so no timezone assumption enters the comparison. A second
        # of slack: writing a file during startup is not staleness.
        "running_stale_code": bool(newest and newest > _STARTED_EPOCH + 1),
    }
    _STAMP_AT = now
    return dict(_STAMP_SAID)


@app.get("/api/health")
def health(db_probe: int = 0):
    """Alive, and what code is running.

    `?db_probe=N` ALSO TIMES N TRIVIAL ROUND TRIPS TO THE DATABASE.

    Everything we believe about why this product is slow rests on one figure:
    what a single database round trip costs from inside this server. It was
    inferred from OUTSIDE, by comparing an endpoint that makes no query with
    one that makes exactly one, and that inference carries the whole of the
    server's own CPU and scheduling with it - on a small instance that could
    be most of the difference rather than the wire.

    So it is measured here instead, where the only thing between the two
    timestamps is the network and Postgres parsing `SELECT 1`.

    Off by default, so the ordinary health poll still makes no query at all.
    Capped at ten, runs nothing but `SELECT 1`, returns no data of any kind
    and takes no parameter that reaches the database. It exists to answer one
    question and it cannot answer any other.
    """
    out = {"status": "ok", "pharmacy": settings.PHARMACY_NAME, **_code_stamp()}
    if db_probe:
        import time

        from sqlalchemy import text as _text

        from .database import SessionLocal

        rounds = max(1, min(10, int(db_probe)))
        probe = SessionLocal()
        try:
            probe.execute(_text("SELECT 1"))          # warm: pool checkout
            each = []
            for _ in range(rounds):
                at = time.perf_counter()
                probe.execute(_text("SELECT 1"))
                each.append(round((time.perf_counter() - at) * 1000, 2))
            each.sort()
            out["db_probe"] = {
                "rounds": rounds,
                "fastest_ms": each[0],
                "median_ms": each[len(each) // 2],
                "slowest_ms": each[-1],
                "dialect": probe.bind.dialect.name,
            }
        except Exception as wrong:                     # noqa: BLE001
            out["db_probe"] = {"failed": str(wrong)[:200]}
        finally:
            probe.close()
    return out


@app.get("/api/nav/counts")
def nav_counts_endpoint(db: Session = Depends(get_db),
                        _: User = Depends(get_current_user)):
    """What needs doing, per navigation entry.

    One call rather than fourteen: the sidebar asks once and every badge is
    consistent with the others, which a badge-per-request cannot promise.
    Counted in SQL — none of these load rows to measure their length.
    """
    from .services import nav_counts

    return nav_counts.for_nav(db)


@app.get("/api/jurisdiction")
def jurisdiction(db: Session = Depends(get_db)):
    """The regulatory pack this installation runs under.

    The front end reads this for currency, locale and statute wording instead of
    hard-coding a country, and surfaces `caveat` when the pack is unverified.
    """
    j = settings.jurisdiction
    return {
        "code": j.code, "name": j.name, "regulator": j.regulator,
        "privacy_act": j.privacy_act, "product_code_label": j.product_code_label,
        "id_number_label": j.id_number_label, "locale": j.locale,
        "currencies": [{"code": c.code, "symbol": c.symbol, "decimals": c.decimals}
                       for c in j.currencies],
        "base_currency": {"code": j.base_currency.code, "symbol": j.base_currency.symbol,
                          "decimals": j.base_currency.decimals},
        "vat_rate": settings.VAT_RATE,
        "tax_year_start": f"{j.tax_year_start_day:02d}-{j.tax_year_start_month:02d}",
        "medical_schemes": j.medical_schemes,
        # Routes are stable across packs; the schedules behind them are not.
        # Publishing the mapping is what lets a caller label a screen "Schedule
        # 6-7" in Zimbabwe and "Schedule 5-6" in South Africa without knowing
        # which country it is in.
        "schedule_routes": {
            route: schedule_policy.schedules_for_route(route)
            for route in ("otc", "prescription", "controlled", "prohibited")
        },
        "register_schedules": sorted(
            s for s, p in j.schedules.items() if p.register_entry
        ),
        # The label for each class. Zimbabwe classifies by MCAZ letter category,
        # not by number, so a caller that renders the ordinal would show a South
        # African schedule number that does not exist in Zimbabwean law.
        "schedule_codes": {s: p.code for s, p in sorted(j.schedules.items())},
        # THE SAME CATEGORIES, SHAPED FOR A DROPDOWN. `schedule_codes` is keyed
        # by ordinal, so a screen rendering it offers PP twice and SR twice -
        # correct about the table and wrong to the person reading it. This is
        # one entry per category, loosest first, with the label and whether it
        # needs a script, so no screen has to keep its own list. One did, and
        # it had drifted to South African schedules - GSL, S1, S2, S3, S4 -
        # none of which exist in Zimbabwean law.
        "schedule_options": schedule_policy.codes_on_offer(),
        "classification": ("MCAZ distribution category" if j.code == "ZW"
                           else "Schedule"),
        "verified": j.verified,
        "caveat": j.caveat,
        # WHOSE PHARMACY THIS IS, FROM THE PHARMACY'S OWN RECORD.
        #
        # These two were read straight off the environment, which is right for
        # a desktop install serving one shop and wrong for a hosted server
        # holding several: every receipt printed the name in the server's env
        # file. `pharmacy_identity` was written to fix exactly that and this
        # endpoint — the one the till asks before printing — never used it.
        #
        # The rest is what a tax invoice has to carry, read off a real slip:
        # the registered company under the trading name, the address and the
        # town, the telephone number, and the VAT and taxpayer numbers.
        **_whose_pharmacy(db),
    }


def _whose_pharmacy(db: Session) -> dict:
    """The letterhead, or the environment's if there is no record to read."""
    try:
        me = pharmacy_identity.of(db)
    except Exception:  # noqa: BLE001 - an unauthenticated caller has no tenant
        me = {}
    return {
        "pharmacy_name": me.get("name") or settings.PHARMACY_NAME,
        "pharmacy_reg_no": me.get("reg_no") or settings.PHARMACY_REG_NO,
        "pharmacy_registered_name": me.get("registered_name", ""),
        # WHICH SHOP, where the business has more than one and the asking till
        # stands in one of them. The name over the door is the group's; this is
        # the line that tells a customer which counter served them, and the
        # address under it is that counter's rather than head office's.
        "pharmacy_branch": me.get("branch", ""),
        "pharmacy_address": me.get("address") or settings.PHARMACY_ADDRESS,
        "pharmacy_city": me.get("city", ""),
        "pharmacy_phone": me.get("phone") or settings.PHARMACY_PHONE,
        "pharmacy_vat_no": me.get("vat_number", ""),
        "pharmacy_tin": me.get("tin", ""),
        # THE WORDMARK, for the head of a printed slip. Served here rather than
        # fetched separately by every till: a receipt printer is handed its
        # whole letterhead in one call or it prints half of one.
        "pharmacy_logo": me.get("logo", ""),
    }
