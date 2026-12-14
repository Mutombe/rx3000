"""Background jobs: repeat-prescription reminders, auto-refill queueing,
birthday messages, and delivery of pending messages.
"""
import logging
from datetime import date, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import extract

from ..config import settings
from ..database import SessionLocal, job_session
from ..models import Message, Patient, PrescriptionItem
from . import messaging
from . import pharmacy_identity

log = logging.getLogger("rx5000.scheduler")

REMIND_DAYS_AHEAD = 3


def _already_queued(db, patient_id: int, message_type: str, ref_body_fragment: str) -> bool:
    cutoff = datetime.utcnow() - timedelta(days=14)
    return (
        db.query(Message)
        .filter(
            Message.patient_id == patient_id,
            Message.message_type == message_type,
            Message.scheduled_for >= cutoff,
            Message.body.contains(ref_body_fragment),
        )
        .count()
        > 0
    )


def each_pharmacy(db):
    """Yield every pharmacy id with that pharmacy in force, then put it back.

    WHY EVERY NIGHTLY JOB NEEDS THIS

    A scheduled job has no request behind it and therefore no tenant, and the
    tenant filter narrows an unset tenant to rows with NO pharmacy rather than
    to all of them. That is deliberate and it is the right default: forgetting
    shows up as an empty screen rather than as one shop reading another's
    patients.

    The cost is that a job which simply queries is blind, and it is blind
    SILENTLY, because an empty result is exactly what a quiet night looks
    like. On this database the repeat reminder saw 0 of 591 due repeats and
    the birthday job 0 of 5, every morning, and nothing anywhere said so.

    `unscoped()` is not the fix for a job that WRITES. These jobs write
    `Message` rows, which are themselves tenant rows: written with no pharmacy
    in force they are stamped with none, and a message belonging to nobody is
    invisible to the shop that is meant to send it. That is the same bug a
    second time, further downstream and harder to see.

    So: one pharmacy at a time, set, worked, and restored. Reads find that
    shop's rows and writes are stamped with that shop.
    """
    from ..models import Pharmacy
    from ..tenancy import (current_pharmacy_id, set_current_pharmacy,
                           unscoped)

    before = current_pharmacy_id()
    try:
        with unscoped():
            shops = [p.id for p in db.query(Pharmacy).all()]
        for shop in shops:
            set_current_pharmacy(shop)
            yield shop
    finally:
        set_current_pharmacy(before)


def queue_repeat_reminders() -> int:
    """Queue reminders for repeats due within the next few days.

    PER PHARMACY, and that is not a tidy-up.

    This ran for a long time and queued nothing at all. A job has no request
    behind it and therefore no tenant in force, and the tenant filter narrows
    to rows with NO pharmacy rather than to every row, deliberately, so that
    forgetting shows up as an empty screen rather than as one shop reading
    another's patients. On a database holding 591 due repeats this query
    returned 0, every morning, for every pharmacy, and nothing anywhere said
    so: an empty result is what a quiet night looks like.

    `unscoped()` alone would have been the wrong fix and the same bug twice
    over, because the `Message` rows written below are themselves tenant rows:
    written with no pharmacy in force they would be stamped with none, and a
    message belonging to nobody is invisible to the shop that is supposed to
    send it. So this walks the pharmacies and sets each one, which is what
    `ask_around` already does and says it does.
    """
    from ..tenancy import current_pharmacy_id, set_current_pharmacy

    db = job_session()
    created = 0
    shops = 0
    # each_pharmacy restores what it found, but the second loop below sets the
    # pharmacy per item and is outside it. Restored here, because a job that
    # leaves a tenant set scopes whatever the scheduler runs next to the wrong
    # shop, and that one would not be quiet.
    before = current_pharmacy_id()
    try:
        horizon = date.today() + timedelta(days=REMIND_DAYS_AHEAD)
        items = []
        for _ in each_pharmacy(db):
            shops += 1
            items.extend(
                db.query(PrescriptionItem)
                .filter(
                    PrescriptionItem.next_repeat_date.isnot(None),
                    PrescriptionItem.next_repeat_date <= horizon,
                    PrescriptionItem.repeats_used
                    < PrescriptionItem.repeats_allowed,
                )
                .all()
            )
        for item in items:
            # Back to the shop this item belongs to, so the Message written
            # below is stamped with it. See each_pharmacy.
            set_current_pharmacy(item.pharmacy_id)
            patient = item.prescription.patient
            product = item.product
            if _already_queued(db, patient.id, "repeat", product.name):
                continue
            msg_type = "auto_refill" if item.auto_refill else "repeat"
            # THE PHARMACY SENDING IT, not the one in the environment. This
            # loop sets the tenant per pharmacy and says why at length, and
            # then signed every message with one global name - so CareXpress's
            # patients were told their repeat was ready by "RX5000 Pharmacy
            # Central", a business they have never heard of.
            shop_name = pharmacy_identity.name_of(db)
            if item.auto_refill:
                body = (
                    f"Hi {patient.first_name}, your repeat of {product.name} is being prepared "
                    f"automatically and will be ready for collection from {item.next_repeat_date:%d %b}. "
                    f"- {shop_name}"
                )
            else:
                body = (
                    f"Hi {patient.first_name}, your repeat of {product.name} is due on "
                    f"{item.next_repeat_date:%d %b}. Reply or visit us to have it ready. "
                    f"- {shop_name}"
                )
            db.add(Message(
                patient_id=patient.id,
                channel="sms" if patient.phone else "email",
                message_type="repeat",
                subject=f"Repeat prescription due: {product.name}",
                body=body,
            ))
            created += 1

            # And the app, where the patient has it. Deliberately AFTER the
            # message row and deliberately unable to raise: the text is the
            # thing the pharmacy is relying on, and a push that fails must
            # not cost it. What the notification says never names the
            # medicine; see services/push.py.
            from . import patient_app

            patient_app.tell_the_patient(
                db, patient_id=patient.id, pharmacy_id=item.pharmacy_id,
                notice="repeat_due")
        db.commit()
        if created:
            log.info("Queued %d repeat reminders across %d pharmacy(ies)",
                     created, shops)
        return created
    finally:
        set_current_pharmacy(before)
        db.close()


def queue_birthday_messages() -> int:
    """Per pharmacy, for the reason each_pharmacy gives: this saw 0 of 5."""
    from ..tenancy import current_pharmacy_id, set_current_pharmacy

    db = job_session()
    created = 0
    before = current_pharmacy_id()
    try:
        today = date.today()
        patients = []
        for _ in each_pharmacy(db):
            patients.extend(
                db.query(Patient)
                .filter(
                    Patient.date_of_birth.isnot(None),
                    extract("month", Patient.date_of_birth) == today.month,
                    extract("day", Patient.date_of_birth) == today.day,
                )
                .all()
            )
        for patient in patients:
            # Stamped with the shop whose patient this is.
            set_current_pharmacy(patient.pharmacy_id)
            if _already_queued(db, patient.id, "birthday", "birthday"):
                continue
            db.add(Message(
                patient_id=patient.id,
                channel="sms" if patient.phone else "email",
                message_type="birthday",
                subject="Happy birthday!",
                body=(
                    f"Happy birthday {patient.first_name}! Wishing you a healthy year ahead "
                    f"from all of us at {pharmacy_identity.name_of(db)}."
                ),
            ))
            created += 1
        db.commit()
        return created
    finally:
        set_current_pharmacy(before)
        db.close()


def send_pending_messages() -> int:
    """Per pharmacy, and the limit is per pharmacy too.

    `Message` is a tenant row, so with no pharmacy in force this found its own
    queue empty however full it was. The two jobs above write into that queue;
    all three were blind, which is why nothing was noticed downstream of
    anything.

    Fifty A PHARMACY rather than fifty in total: a single shop with a backlog
    would otherwise starve every other shop on the estate of its morning
    texts, and the shop that got them would be whichever one the database
    happened to return first.
    """
    db = job_session()
    sent = 0
    try:
        for _ in each_pharmacy(db):
            # ONLY MESSAGES WHOSE PATIENT THIS PHARMACY CAN ACTUALLY READ.
            #
            # Without the join, a message stamped with one pharmacy whose
            # patient belongs to another comes back, and `message.patient` -
            # a scoped load - is None. That threw `None.phone` out of
            # `deliver`, past the commit and out of the job, so NOTHING was
            # sent and nothing was marked: the same rows were at the front of
            # the queue again five minutes later, for ten weeks.
            #
            # On production every one of the 76,798 pending messages is
            # stamped to a pharmacy abandoned in September while its patients
            # sit in five others. The join leaves those where they are rather
            # than marking three months of real reminders failed on the
            # strength of a bad stamp - that is a stamp to put right, and a
            # decision about whether ten-week-old reminders should still go
            # out at all, not something a five-minute job should settle.
            pending = (
                db.query(Message)
                .join(Patient, Patient.id == Message.patient_id)
                .filter(Message.status == "pending",
                        Message.scheduled_for <= datetime.utcnow())
                .limit(50)
                .all()
            )
            for message in pending:
                # ONE BAD MESSAGE MUST NOT STOP THE QUEUE BEHIND IT.
                #
                # This ran `deliver` bare. A single message whose patient had
                # gone raised out of the loop, past the commit, and out of the
                # job - so nothing was marked sent, nothing was committed, and
                # the same message threw again five minutes later. The queue
                # stood still, every five minutes, for as long as that one row
                # was at the front of it.
                #
                # The failure goes on the row, which is where somebody can see
                # it, and the batch carries on.
                try:
                    messaging.deliver(message)
                except Exception as exc:                      # noqa: BLE001
                    log.exception("message %s could not be delivered",
                                  message.id)
                    message.status = "failed"
                    message.detail = f"{type(exc).__name__}: {exc}"[:190]
                if message.status == "sent":
                    sent += 1
            db.commit()
        return sent
    finally:
        db.close()


def nightly_backup() -> str:
    """Automated database backup (keeps the most recent 20)."""
    from ..routers.admin_router import create_backup
    try:
        path = create_backup()
        log.info("Backup written: %s", path.name)
        return path.name
    except Exception as exc:  # noqa: BLE001
        log.error("Backup failed: %s", exc)
        return ""


def escalate_tickets() -> int:
    """Raise the priority of help-desk tickets that have blown their SLA."""
    from . import automation
    db = job_session()
    try:
        return automation.escalate_overdue_tickets(db)
    finally:
        db.close()


def run_all_jobs() -> dict:
    """Run the full reminder pipeline once (also exposed via the API)."""
    return {
        "repeat_reminders_queued": queue_repeat_reminders(),
        "birthday_messages_queued": queue_birthday_messages(),
        "messages_sent": send_pending_messages(),
        "tickets_escalated": escalate_tickets(),
        # The employment diary is a reminder pipeline too, so "run the
        # reminders now" has to include it or pressing that button does
        # three quarters of what it says.
        "employment_diary": mind_the_staff(),
    }


scheduler = BackgroundScheduler()


def sweep_the_shelves() -> str:
    """Write down what the shelves are trying to say, across every pharmacy.

    Unscoped on purpose. A scheduled job has no request behind it and so no
    tenant in force, and the tenant filter narrows to nothing rather than
    showing everything when nobody has said which pharmacy this is. Without
    widening it here the sweep would look at an empty estate every morning and
    report, truthfully and uselessly, that there is nothing wrong.
    """
    from ..tenancy import unscoped
    from . import stock_watch

    db = job_session()
    try:
        with unscoped():
            result = stock_watch.sweep(db)
        return (f"{result['new_total']} new stock finding(s), "
                f"{result['resolved']} resolved")
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The stock watch did not finish")
        return f"stock watch failed: {exc}"
    finally:
        db.close()


def mind_the_staff() -> str:
    """Push the employment diary to whoever can act on it, once a day.

    THE REASON THIS IS A JOB AND NOT A BUTTON.

    Every date it reports was already in the database the moment somebody
    typed it in. A screen showing them is still a screen somebody has to
    decide to open, on a Tuesday, having first thought of it - and the whole
    failure being fixed here is that nobody ever did. A practising
    certificate that expires on the 31st of December is not a thing anybody
    forgets on purpose.

    PER PHARMACY, through `each_pharmacy`, because the notices are a tenant's
    own: one shop's certificates are not another's, and a job with no tenant
    in force would see an empty estate and report, truthfully and uselessly,
    that there is nothing wrong.

    Deduped by fact rather than by day, so a standing certificate expiry
    updates its one notice instead of arriving again every morning until
    nobody reads the bell at all.
    """
    from . import hr_diary

    db = job_session()
    sent = 0
    shops = 0
    try:
        for _pharmacy_id in each_pharmacy(db):
            try:
                sent += hr_diary.tell_everyone(db)
                shops += 1
            except Exception:                                  # noqa: BLE001
                # ONE SHOP'S BAD DATA MUST NOT SILENCE THE ESTATE. A single
                # unparseable date should cost that pharmacy its notices for
                # the morning, not everybody else's.
                log.exception("The employment diary failed for one pharmacy")
                db.rollback()
        return f"{sent} employment notice(s) across {shops} pharmacy(ies)"
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The employment diary did not finish")
        return f"employment diary failed: {exc}"
    finally:
        db.close()


def ask_around() -> str:
    """Put this morning's finished lines out for quotation, as drafts.

    Never sends. See services/rfq_auto for why a machine emailing
    wholesalers unattended is one bad night's data away from costing the
    pharmacy the thing it cannot buy back, which is a supplier's willingness
    to answer the next request.

    Unlike the shelf sweep this runs PER PHARMACY rather than unscoped,
    because it writes rows that belong to one shop and takes a reference
    number that is issued per shop.
    """
    from ..models import Pharmacy
    from ..tenancy import unscoped
    from . import rfq_auto

    db = job_session()
    try:
        with unscoped():
            shops = db.query(Pharmacy).all()
        result = rfq_auto.run(db, shops)
        return (f"{result['raised']} request(s) raised, "
                f"{result['nothing_to_ask']} pharmacy(ies) had nothing to ask")
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The automatic quotation run did not finish")
        return f"automatic quotations failed: {exc}"
    finally:
        db.close()


def chase_the_documents() -> str:
    """Get the prescription behind each claim to the switch before it is too late.

    Every four minutes, and the interval is not arbitrary: NH263 give one hour
    from submitting a claim to uploading the documents behind it, and then
    reverse the claim automatically. A sweep slower than the five-minute margin
    in `claim_documents` could let a failing upload run out of time between two
    runs without anybody being told, which is the whole failure this guards
    against.

    The first attempt happens when the claim is submitted, not here. This is
    the retry, and the thing that notices a claim about to go undocumented.
    """
    from . import claim_documents

    return claim_documents.run()


def start() -> None:
    scheduler.add_job(queue_repeat_reminders, "cron", hour=7, minute=0, id="repeats")
    scheduler.add_job(queue_birthday_messages, "cron", hour=7, minute=5, id="birthdays")
    scheduler.add_job(send_pending_messages, "interval", minutes=5, id="sender")
    scheduler.add_job(nightly_backup, "cron", hour=23, minute=30, id="backup")
    # Ten past seven, after the repeat reminders and before the shop opens, so
    # whoever unlocks the door finds the morning's findings already on the
    # screen rather than having to go looking for them.
    scheduler.add_job(sweep_the_shelves, "cron", hour=7, minute=10, id="stock-watch")
    # A quarter past, after the sweep has established what has run out, so
    # the request is raised against this morning's shelves rather than
    # yesterday's. Drafts only: nothing is emailed by a machine.
    scheduler.add_job(ask_around, "cron", hour=7, minute=15, id="auto-rfq")
    # TWENTY PAST SEVEN, once a day and not oftener. Nothing in the
    # employment diary changes within a day - a certificate expiry, a
    # contract end, a remittance deadline - so checking more often would only
    # cost requests and could only ever re-send what is already in the bell.
    # Before the shop opens, because a lapsed certificate is a decision about
    # who stands behind the counter this morning.
    scheduler.add_job(mind_the_staff, "cron", hour=7, minute=20, id="hr-diary")
    # All day, not once a night: an unuploaded document costs the claim within
    # the hour. See `chase_the_documents`.
    scheduler.add_job(chase_the_documents, "interval", minutes=4, id="claim-documents")
    scheduler.start()
    log.info("Scheduler started")


def stop() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
