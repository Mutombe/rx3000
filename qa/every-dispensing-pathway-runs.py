# -*- coding: utf-8 -*-
"""Every pathway a dispensing can take, walked end to end against a live API.

WHY THIS EXISTS, WHEN 270 OTHER GUARDS ALREADY DO

Each of those checks one thing. `dispense-to-till.py` walks a scheme patient to
the counter; `shortfall-split.py` checks that a part supply splits correctly;
`a-delivery-finds-its-bill.py` checks that a waybill reaches its sale. Every one
of them is a slice through the stack at one angle.

What none of them do is walk the whole thing. Dispensing is not one path with
options hanging off it. It is a stack of layers, each of which can be taken more
than one way: captured or still a draft, held or clear, ordinary or controlled,
claimed or not, in full or short, handed over the counter or left on the shelf
or driven to a house, made up in a bowl or taken off a shelf, labelled from the
script or typed by hand.

The faults that survive are almost never inside a layer. They are at the joins,
where one layer's "done" is the next layer's "not yet", and the only way to find
those is to walk the joins. So this walks them. Every pathway below is a real
sequence of real calls against a real API, and each asserts the thing that would
actually be wrong if a join had come apart: a register entry that was not
written, a debt that was not raised, money counted in two places at once, a
column the screens read that nothing ever set.

WHAT IT WRITES, AND WHERE

It writes. There is no way to test a dispensing without dispensing something,
and a read-only version of this would be a test of the query layer, which is not
where the faults are. So it is pointed at a development API by default, and when
nothing is listening it says so and passes rather than failing on somebody's
aeroplane.

    python qa/every-dispensing-pathway-runs.py
    RX5000_API=http://127.0.0.1:8000 python qa/every-dispensing-pathway-runs.py
    python qa/every-dispensing-pathway-runs.py --only money
    python qa/every-dispensing-pathway-runs.py --list

Settings it changes in order to exercise a gate, it changes back, in a finally.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta

BASE = os.environ.get("RX5000_API", "http://127.0.0.1:8000").rstrip("/")
TOKEN = ""

#: Every pathway, in the order the layers stack.
PATHWAYS: list[tuple[str, str, object]] = []


def pathway(layer: str, name: str):
    def take(fn):
        PATHWAYS.append((layer, name, fn))
        return fn
    return take


# ---------------------------------------------------------------------------
# The wire
# ---------------------------------------------------------------------------

class Offline(Exception):
    """Nothing is listening, which is neither a pass nor a fault in the code."""


def call(path: str, data=None, method=None, step_up: str = "", pin: str = ""):
    """One request. Returns (status, body), because a refusal is an answer here."""
    headers = {"Content-Type": "application/json"}
    if TOKEN and not pin:
        headers["Authorization"] = "Bearer " + TOKEN
    if step_up:
        headers["X-Step-Up"] = step_up
    if pin:
        headers["X-Portal-Pass"] = pin
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers, method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(request, timeout=180) as answer:
            blob = answer.read()
            try:
                text = blob.decode()
            except UnicodeDecodeError:
                return answer.getcode(), blob
            if text.strip()[:1] in ("{", "["):
                return answer.getcode(), json.loads(text)
            return answer.getcode(), text
    except urllib.error.HTTPError as refusal:
        text = refusal.read().decode(errors="replace")
        try:
            return refusal.code, json.loads(text)
        except ValueError:
            return refusal.code, text
    except urllib.error.URLError as broken:
        raise Offline(str(broken.reason)) from broken


def said(body) -> str:
    """The sentence the server actually put in front of somebody."""
    if isinstance(body, dict):
        inner = body.get("detail", body)
        if isinstance(inner, dict):
            return str(inner.get("message") or inner)
        return str(inner)
    return str(body)[:300]


def rows_of(body):
    """The list in an answer that is either a list or a paged envelope."""
    if isinstance(body, dict):
        for key in ("items", "rows", "queue", "drops", "stops", "results",
                    "made", "labels"):
            if isinstance(body.get(key), list):
                return body[key]
        return []
    return body if isinstance(body, list) else []


def step_up(action: str, password: str = "admin123") -> str:
    code, body = call("/api/step-up", data={"action": action, "password": password})
    if code != 200:
        raise RuntimeError(f"step-up for {action} refused: {said(body)}")
    return body["token"]


def setting(key: str, value: str) -> None:
    code, body = call(f"/api/settings/{key}", data={"value": value}, method="PUT",
                      step_up=step_up("settings.global"))
    if code != 200:
        raise RuntimeError(f"could not set {key}={value}: {said(body)}")


def setting_now(key: str) -> str:
    code, body = call(f"/api/settings/{key}")
    if code != 200:
        raise RuntimeError(f"could not read {key}: {said(body)}")
    if isinstance(body, dict):
        return str(body.get("value", ""))
    return str(body)


# ---------------------------------------------------------------------------
# The fixtures, found rather than seeded
# ---------------------------------------------------------------------------

class World:
    """What the pathways need, taken off the running system.

    Found rather than created wherever something suitable already exists: a
    guard that seeds its own world ends up testing the seed. The one thing it
    always creates is the scripts, because a script that has been dispensed
    cannot be dispensed again and every pathway here needs a fresh one.
    """

    def __init__(self) -> None:
        self.by_schedule: dict[int, dict] = {}
        self.patient_no_aid: dict = {}
        self.patient_on_aid: dict = {}
        self.doctor_id: int = 0
        self.aid_id: int = 0
        self.member_number: str = ""
        self.driver: dict = {}

    def gather(self) -> None:
        products = call("/api/products?limit=3000")[1]
        for schedule in range(0, 9):
            # RANKED ON `here`, NOT ON `quantity_on_hand`.
            #
            # `quantity_on_hand` is the group figure and counts stock that is
            # out of date or at another branch. `here` is what this branch can
            # actually sell today, which is the figure the dispense itself
            # checks — so ranking on the other one picks a product with a
            # thousand expired tablets and the walk stops four scripts in with
            # "only 1 in-date unit at this branch", which is the API being
            # right and the guard being wrong.
            stocked = sorted(
                (p for p in products if (p.get("schedule") or 0) == schedule
                 and (p.get("here") or 0) > 200),
                key=lambda p: -(p.get("here") or 0))
            if stocked:
                self.by_schedule[schedule] = stocked[0]
        patients = call("/api/patients?limit=400")[1]
        self.patient_no_aid = next(p for p in patients if not p.get("medical_aid_id"))
        self.patient_on_aid = next(p for p in patients if p.get("medical_aid_id"))
        self.aid_id = self.patient_on_aid["medical_aid_id"]
        self.member_number = self.patient_on_aid.get("medical_aid_number") or "HD-0001"
        self.doctor_id = call("/api/doctors?limit=20")[1][0]["id"]
        self.driver = next((d for d in call("/api/drivers")[1] if d.get("active")), {})

    def product(self, schedule: int) -> dict:
        if schedule not in self.by_schedule:
            # Schedule 7 and 8 are the ordinary case of this, and it is not a
            # fault: a specially restricted substance cannot be dispensed in a
            # retail pharmacy at all, `/api/dispensing/products` refuses the
            # route outright, and a catalogue holding none is a catalogue that
            # is right. The refusal still has code behind it, so the pathway
            # stays and says why it could not be walked.
            raise Skip(f"this catalogue holds no schedule {schedule} medicine "
                       f"with stock on the branch, so that pathway has nothing "
                       f"to walk with here")
        return self.by_schedule[schedule]


class Skip(Exception):
    """This database cannot answer the question. Not a fault in the code."""


W = World()


def script(*, schedule: int = 4, quantity: int = 4, patient: dict | None = None,
           repeats: int = 0, draft: bool = False, icd10: str = "",
           product_id: int | None = None) -> dict:
    """A fresh captured script, ready to be dispensed."""
    who = patient or W.patient_no_aid
    pid = product_id or W.product(schedule)["id"]
    code, body = call("/api/prescriptions", data={
        "patient_id": who["id"], "doctor_id": W.doctor_id, "draft": draft,
        "items": [{"product_id": pid, "quantity": quantity,
                   "dosage_instructions": "One twice a day",
                   "repeats_allowed": repeats, "repeat_interval_days": 28,
                   "supply_days": 7, "icd10_code": icd10}]})
    if code != 200:
        raise RuntimeError(f"could not capture a script: {said(body)}")
    return body


def controlled_body(**extra) -> dict:
    """Everything a controlled dispensing needs, so a pathway can take one away."""
    out = {"id_verified": True, "id_number_seen": "63-114908X63",
           "script_sighted": True, "prescriber_verified": True,
           "pharmacist_initial": "TM"}
    out.update(extra)
    return out


def dispense(rx: dict, **body) -> tuple[int, object]:
    body.setdefault("item_ids", [i["id"] for i in rx["items"]])
    body.setdefault("pharmacist_initial", "TM")
    return call(f"/api/prescriptions/{rx['id']}/dispense", data=body)


def refused(code: int, body, *, status: int, saying: str, what: str) -> list[str]:
    """A refusal is a feature. This checks it happened, and that it said why."""
    if code != status:
        return [f"{what}: expected {status}, got {code} — {said(body)}"]
    if saying.lower() not in said(body).lower():
        return [f"{what}: refused with {code} as it should, but the sentence does "
                f"not mention {saying!r}, so nobody at the counter learns what to "
                f"do next: {said(body)}"]
    return []


def dispensings_of(rx_id: int) -> list[dict]:
    """What has gone out against a script, newest first.

    `/full` is the shape with the trail on it. Its `dispensings` sit at the top
    level rather than under each line, because the screen it feeds lists the
    hand-overs in time order and not per medicine.
    """
    code, body = call(f"/api/prescriptions/{rx_id}/full")
    if code != 200:
        return []
    return body.get("dispensings") or []


def record_of(dispensing_id: int) -> dict:
    """One dispensing in full: the compliance record, the counselling, the scan.

    A separate call because `/full` carries only enough of each hand-over to
    list it. Everything a pharmacist or an inspector asks about one of them is
    on its own detail.
    """
    code, body = call(f"/api/dispensings/{dispensing_id}")
    return body if code == 200 and isinstance(body, dict) else {}


def first_record(rx_id: int) -> dict:
    rows = dispensings_of(rx_id)
    return record_of(rows[0]["id"]) if rows else {}


def covered(record: dict) -> set[str]:
    """The counselling points marked as said, out of the detail's own shape."""
    return {p["key"] for p in record.get("counselling") or [] if p.get("covered")}


def on_hand(product_id: int) -> float:
    """What this branch can sell today, which is what a dispensing draws on.

    `here` rather than `quantity_on_hand` for the reason `World.gather` gives:
    the group total counts other branches and out of date stock, so it does
    not move by what left this shelf.
    """
    code, body = call(f"/api/products/{product_id}")
    if code != 200:
        return 0.0
    inner = body.get("product", body) if isinstance(body, dict) else {}
    here = inner.get("here")
    return float(here if here is not None else (inner.get("quantity_on_hand") or 0))


def history_row(rx_number: str) -> dict:
    code, body = call("/api/dispensing/history?days=1&limit=400")
    if code != 200:
        return {}
    for row in rows_of(body):
        if row.get("rx_number") == rx_number:
            return row
    return {}


# ---------------------------------------------------------------------------
# Layer 1 — capture
# ---------------------------------------------------------------------------

@pathway("capture", "a draft is not a script, and will not dispense")
def draft_refuses() -> list[str]:
    rx = script(draft=True)
    bad = []
    if rx.get("rx_number"):
        bad.append("a draft was given an Rx number at capture, so the register's "
                   "numbering is spent on something that may never go out")
    code, body = dispense(rx)
    return bad + refused(code, body, status=400, saying="N-Repeat",
                         what="dispensing a draft")


@pathway("capture", "finishing a draft gives it its number")
def finalise_numbers_it() -> list[str]:
    rx = script(draft=True)
    code, body = call(f"/api/prescriptions/{rx['id']}/finalise", data={})
    if code != 200:
        return [f"finalising a draft: {code} — {said(body)}"]
    bad = []
    if not body.get("rx_number"):
        bad.append("a finished script still has no Rx number, so it cannot be "
                   "entered in the register")
    if body.get("status") == "draft":
        bad.append("a finished script is still a draft")
    code, out = dispense(body)
    if code != 200:
        bad.append(f"a finished draft still will not dispense: {said(out)}")
    return bad


@pathway("capture", "a cancelled script does not go out")
def cancelled_refuses() -> list[str]:
    rx = script()
    code, body = call(f"/api/prescriptions/{rx['id']}/cancel",
                      data={"reason": "Captured against the wrong patient."})
    if code != 200:
        return [f"cancelling a script: {code} — {said(body)}"]
    code, body = dispense(rx)
    return refused(code, body, status=400, saying="cancelled",
                   what="dispensing a cancelled script")


@pathway("capture", "an undispensed line can be corrected, with a reason")
def alter_before() -> list[str]:
    rx = script(quantity=4)
    item = rx["items"][0]
    code, body = call(f"/api/prescriptions/{rx['id']}/alter", data={
        "item_id": item["id"], "quantity": 9,
        "dosage_instructions": "Two at night",
        "reason": "Prescriber confirmed nine on the telephone."},
        step_up=step_up("script.alter"))
    if code != 200:
        return [f"altering an undispensed line: {code} — {said(body)}"]
    bad = []
    if not body.get("altered"):
        bad.append("the alteration reported that nothing changed")
    full = call(f"/api/prescriptions/{rx['id']}/full")[1]
    line = full["items"][0]
    if line.get("quantity") != 9:
        bad.append(f"the quantity was altered to 9 and reads {line.get('quantity')}")
    if "altered" not in (full.get("notes") or "").lower():
        bad.append("the alteration is not written into the script's notes, and a "
                   "silent edit is indistinguishable from a mistake")
    return bad


@pathway("capture", "an alteration needs a password")
def alter_needs_authority() -> list[str]:
    rx = script()
    code, body = call(f"/api/prescriptions/{rx['id']}/alter", data={
        "item_id": rx["items"][0]["id"], "quantity": 7,
        "reason": "No authority sent."})
    return refused(code, body, status=428, saying="password",
                   what="altering a script with no step-up")


@pathway("capture", "an alteration needs a reason")
def alter_needs_a_reason() -> list[str]:
    rx = script()
    code, body = call(f"/api/prescriptions/{rx['id']}/alter", data={
        "item_id": rx["items"][0]["id"], "quantity": 7, "reason": "   "},
        step_up=step_up("script.alter"))
    return refused(code, body, status=400, saying="reason",
                   what="altering with no reason")


@pathway("capture", "what has gone out cannot be altered")
def alter_after_refuses() -> list[str]:
    rx = script()
    code, body = dispense(rx)
    if code != 200:
        return [f"could not dispense before testing the alter refusal: {said(body)}"]
    code, body = call(f"/api/prescriptions/{rx['id']}/alter", data={
        "item_id": rx["items"][0]["id"], "quantity": 99,
        "reason": "Trying to edit history."},
        step_up=step_up("script.alter"))
    return refused(code, body, status=400, saying="already been dispensed",
                   what="altering a line that has been dispensed")


# ---------------------------------------------------------------------------
# Layer 2 — the gate
# ---------------------------------------------------------------------------

@pathway("gate", "a hold stops it, and clearing the hold releases it")
def hold_then_clear() -> list[str]:
    rx = script()
    code, body = call(f"/api/prescriptions/{rx['id']}/holds", data={
        "reason_code": "prescriber_query",
        "note": "Dose looks like a decimal slip."})
    if code != 200:
        return [f"placing a hold: {code} — {said(body)}"]
    hold_id = body.get("id") or (body.get("hold") or {}).get("id")
    code, out = dispense(rx)
    bad = refused(code, out, status=409, saying="hold",
                  what="dispensing a held script")
    if not hold_id:
        return bad + ["the hold came back with no id, so nothing can clear it"]
    code, out = call(f"/api/prescriptions/holds/{hold_id}/clear",
                     data={"note": "Prescriber confirmed."})
    if code != 200:
        return bad + [f"clearing the hold: {code} — {said(out)}"]
    code, out = dispense(rx)
    if code != 200:
        bad.append(f"the hold was cleared and it still will not dispense: {said(out)}")
    return bad


@pathway("gate", "a blocking message stops it until somebody takes it on by name")
def blocking_message() -> list[str]:
    patient = W.patient_no_aid
    code, message = call("/api/counter-messages", data={
        "scope": "patient", "target_id": patient["id"], "severity": "stop",
        "body": "Ask about the rash before handing anything over.",
        "category": "clinical"})
    if code != 200:
        return [f"could not raise a counter message: {said(message)}"]
    bad = []
    try:
        rx = script(patient=patient)
        code, body = dispense(rx)
        if code != 409:
            bad.append(f"a 'stop' message did not block the dispensing: "
                       f"{code} — {said(body)}")
        elif "MESSAGE_UNACKNOWLEDGED" not in json.dumps(body):
            bad.append(f"blocked, but not with the code a client switches on, so "
                       f"the screen cannot offer the acknowledgement: {said(body)}")
        code, body = dispense(rx, acknowledged_message_ids=[message["id"]])
        if code != 200:
            bad.append(f"acknowledging the message at the counter did not let it "
                       f"through: {said(body)}")
    finally:
        call(f"/api/counter-messages/{message['id']}/retire", data={})
    return bad


@pathway("gate", "a prohibited schedule is refused outright")
def prohibited_refused() -> list[str]:
    rx = script(schedule=7, quantity=1)
    code, body = dispense(rx, **controlled_body())
    return refused(code, body, status=400, saying="permit",
                   what="dispensing a specially restricted substance")


@pathway("gate", "a controlled script names what is missing before it goes out")
def controlled_needs_its_checks() -> list[str]:
    bad = []
    for missing, phrase in (("id_verified", "identity"),
                            ("script_sighted", "sighted"),
                            ("prescriber_verified", "prescriber")):
        rx = script(schedule=5, quantity=1)
        body = controlled_body()
        body[missing] = False
        code, out = dispense(rx, **body)
        bad += refused(code, out, status=400, saying=phrase,
                       what=f"a controlled dispensing with {missing} not done")
    return bad


@pathway("gate", "a complete controlled dispensing writes the register")
def controlled_writes_the_register() -> list[str]:
    rx = script(schedule=5, quantity=1)
    before = rows_of(call("/api/dispensing/controlled/log/paged?days=2&page_size=300")[1])
    code, body = dispense(rx, **controlled_body())
    if code != 200:
        return [f"a complete controlled dispensing was refused: {said(body)}"]
    after = rows_of(call("/api/dispensing/controlled/log/paged?days=2&page_size=300")[1])
    bad = []
    if len(after) <= len(before):
        bad.append("a schedule 5 went out and the controlled register did not "
                   "grow. The register is the legal record of exactly this")
    record = first_record(rx["id"])
    if not record:
        bad.append("no dispensing row was written for a controlled supply")
    else:
        if record.get("dispense_type") != "controlled":
            bad.append(f"the dispensing is typed {record.get('dispense_type')!r} "
                       f"rather than 'controlled', so the register view and the "
                       f"reports will not find it")
        for field, why in (("id_verified", "identity was verified at the counter"),
                           ("script_sighted", "the original script was sighted"),
                           ("prescriber_verified", "the prescriber was verified")):
            if not record.get(field):
                bad.append(f"{why} and the dispensing does not record it")
        if not (record.get("id_number_seen") or ""):
            bad.append("the identity number seen was sent and not kept, so the "
                       "register cannot answer who had it")
    return bad


@pathway("gate", "a witness schedule needs the checking pharmacist's initials")
def witness_needs_initials() -> list[str]:
    rx = script(schedule=6, quantity=1)
    code, out = dispense(rx, **controlled_body(pharmacist_initial=""))
    return refused(code, out, status=400, saying="initial",
                   what="a schedule 6 with no checking initials")


@pathway("gate", "a controlled line permits no repeat")
def controlled_no_repeat() -> list[str]:
    rx = script(schedule=5, quantity=1, repeats=3)
    code, body = dispense(rx, **controlled_body())
    if code != 200:
        return [f"the first controlled supply was refused: {said(body)}"]
    code, body = dispense(rx, **controlled_body())
    return refused(code, body, status=400, saying="no repeats",
                   what="a second supply of a controlled line")


@pathway("gate", "the initial that records who checked it is required when asked for")
def initial_required() -> list[str]:
    was = setting_now("dispensing.require_pharmacist_initial")
    bad = []
    try:
        setting("dispensing.require_pharmacist_initial", "true")
        rx = script()
        code, body = dispense(rx, pharmacist_initial="")
        bad += refused(code, body, status=400, saying="initials",
                       what="dispensing with no pharmacist initial")
        code, body = dispense(rx, pharmacist_initial="A VERY LONG NAME INDEED")
        bad += refused(code, body, status=400, saying="few letters",
                       what="dispensing with a full name in the initials box")
        code, body = dispense(rx, pharmacist_initial="TM")
        if code != 200:
            bad.append(f"an initial was given and it still refused: {said(body)}")
        else:
            kept = first_record(rx["id"]).get("pharmacist_initial") or ""
            if kept != "TM":
                bad.append(f"the initial was required, taken, and not stored: "
                           f"{kept!r}")
    finally:
        setting("dispensing.require_pharmacist_initial", was)
    return bad


@pathway("gate", "counselling is recorded before it goes out, where that is the rule")
def counselling_required() -> list[str]:
    was = setting_now("dispensing.require_counselling")
    bad = []
    try:
        setting("dispensing.require_counselling", "always")
        rx = script()
        code, body = dispense(rx)
        bad += refused(code, body, status=400, saying="counselling",
                       what="dispensing with no counselling recorded")
        code, body = dispense(rx, counselling_points=["dose", "duration"],
                              counselling_notes="Shown how to use the spacer.")
        if code != 200:
            bad.append(f"counselling was recorded and it still refused: {said(body)}")
        else:
            told = covered(first_record(rx["id"]))
            if not {"dose", "duration"} <= told:
                bad.append(f"the points the patient was told were not kept "
                           f"against the dispensing ({sorted(told)}), and that "
                           f"record is what an inspector asks for")
        # A stale client sending a point this server has never heard of must not
        # stop a dispensing over a label.
        rx = script()
        code, body = dispense(rx, counselling_points=["dose", "invented_point"])
        if code != 200:
            bad.append(f"an unknown counselling point refused the dispensing "
                       f"rather than being dropped: {said(body)}")
    finally:
        setting("dispensing.require_counselling", was)
    return bad


@pathway("gate", "a pack scanned against the wrong line is refused")
def wrong_pack_refused() -> list[str]:
    here, other = W.product(4), W.product(3)
    mine = f"9000{here['id']:08d}"
    theirs = f"9001{other['id']:08d}"
    call("/api/scan/link", data={"code": mine, "product_id": here["id"]})
    call("/api/scan/link", data={"code": theirs, "product_id": other["id"]})
    bad = []
    rx = script(schedule=4, quantity=2)
    item = str(rx["items"][0]["id"])
    code, body = dispense(rx, scanned_codes={item: theirs})
    bad += refused(code, body, status=400, saying="scan",
                   what="a pack scanned that is not that line's medicine")
    code, body = dispense(rx, scanned_codes={item: mine})
    if code != 200:
        bad.append(f"the right pack was scanned and it refused: {said(body)}")
    else:
        record = first_record(rx["id"])
        if not record.get("scan_verified"):
            bad.append("the pack was scanned and matched, and the dispensing does "
                       "not record that it was, so nothing can report on it")
        elif not (record.get("scan_code") or ""):
            bad.append("the dispensing says the pack was scanned and does not "
                       "keep the code, so the claim cannot be checked")
    return bad


@pathway("gate", "every pack is scanned first, where that is the rule")
def scan_check_required() -> list[str]:
    was = setting_now("dispensing.require_scan_check")
    try:
        setting("dispensing.require_scan_check", "true")
        rx = script(schedule=4, quantity=2)
        code, body = dispense(rx)
        return refused(code, body, status=400, saying="scan",
                       what="dispensing an unscanned pack where scanning is required")
    finally:
        setting("dispensing.require_scan_check", was)


@pathway("gate", "a pack already out of date does not leave the shelf")
def expired_pack_refused() -> list[str]:
    product = W.product(4)
    rx = script(schedule=4, quantity=2)
    gone = (date.today() - timedelta(days=3)).isoformat()
    code, body = dispense(rx, pack_expiries={str(product["id"]): gone})
    return refused(code, body, status=400, saying="expired",
                   what="a pack whose printed expiry has passed")


@pathway("gate", "a line with no repeats left needs a fresh script")
def repeats_exhausted() -> list[str]:
    rx = script(quantity=1, repeats=1)
    for turn in (1, 2):
        code, body = dispense(rx)
        if code != 200:
            return [f"supply {turn} of a one repeat line was refused: {said(body)}"]
    code, body = dispense(rx)
    return refused(code, body, status=400, saying="no repeats remaining",
                   what="a third supply of a line allowing one repeat")


# ---------------------------------------------------------------------------
# Layer 3 — the money
# ---------------------------------------------------------------------------

@pathway("money", "no scheme leaves a pending sale for the till")
def no_claim_pends() -> list[str]:
    rx = script(patient=W.patient_no_aid)
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    bad = []
    if sale.get("status") != "pending":
        bad.append(f"a dispensed sale is {sale.get('status')!r} rather than "
                   f"pending, so the till has nothing to collect")
    if (sale.get("total") or 0) <= 0:
        bad.append("the sale came to nothing, so the patient is charged nothing")
    row = history_row(rx["rx_number"])
    if row and (row.get("payment_type") or "unpaid") != "unpaid":
        bad.append(f"an unsettled sale reports its payment as "
                   f"{row.get('payment_type')!r} rather than unpaid")
    return bad


@pathway("money", "a scheme chosen at Finish is claimed there and then")
def claim_at_finish() -> list[str]:
    rx = script(patient=W.patient_on_aid, icd10="J06.9")
    code, sale = dispense(rx, claim={
        "medical_aid_id": W.aid_id, "member_number": W.member_number,
        "dependent_code": "00"})
    if code != 200:
        return [f"dispensing with a claim: {said(sale)}"]
    bad = []
    code, trail = call(f"/api/claiming/receivables?days=2")
    if code != 200:
        bad.append(f"the claim receivables will not open: {said(trail)}")
    claimed = (sale.get("claim") or sale.get("claim_id")
               or sale.get("claimed_amount") or sale.get("claims"))
    if not claimed:
        # The sale shape may not carry it. Ask the claims side, which must.
        code, unbatched = call("/api/claiming/unbatched")
        if code != 200 or not json.dumps(unbatched).strip("{}[]\" \n0,:"):
            bad.append("a scheme patient was dispensed with a claim chosen at "
                       "Finish and nothing on the claiming side knows about it")
    return bad


@pathway("money", "what the dispensary quotes is what the claim charges")
def quote_matches_the_claim() -> list[str]:
    """The one figure a patient is told to their face, against the one billed.

    `qa/shortfall-split.py` asks this of `claims_engine` directly, building its
    own sale by hand. That sale prices its lines per PACK while `estimate`
    prices per UNIT, so the two halves describe different baskets and it has
    reported a penny apart for some time. Asked here through the real path
    instead: the endpoint the Finish dialog calls, then the dispensing, then
    the claim the dispensing raised.
    """
    product = W.product(4)
    rx = script(schedule=4, quantity=6, patient=W.patient_on_aid, icd10="J06.9")
    code, quote = call("/api/claim-estimate", data={
        "patient_id": rx["patient_id"],
        "medical_aid_id": W.aid_id, "member_number": W.member_number,
        "items": [{"product_id": product["id"], "quantity": 6}]})
    if code != 200:
        return [f"the dispensary cannot quote the patient: {code} — {said(quote)}"]
    code, sale = dispense(rx, claim={
        "medical_aid_id": W.aid_id, "member_number": W.member_number})
    if code != 200:
        return [f"dispensing on that quote: {said(sale)}"]
    bad = []
    if abs((sale.get("total") or 0) - (quote.get("total") or 0)) > 0.005:
        bad.append(f"the dispensary quoted a gross of {quote.get('total')} and "
                   f"the sale came to {sale.get('total')}")
    row = history_row(rx["rx_number"])
    if not row or not row.get("claim_id"):
        return bad + ["the script was dispensed on a scheme and no claim is "
                      "against it"]
    scheme_pays = row.get("scheme_pays")
    if abs(float(scheme_pays or 0) - float(quote.get("scheme_pays") or 0)) > 0.005:
        bad.append(f"the dispensary told the patient the scheme would carry "
                   f"{quote.get('scheme_pays')} and the claim asks it for "
                   f"{scheme_pays}. Somebody is told one figure and charged "
                   f"another, which is the one thing this must never do")
    owed = row.get("outstanding")
    if abs(float(owed or 0) - float(quote.get("patient_pays") or 0)) > 0.005:
        bad.append(f"the dispensary quoted the patient {quote.get('patient_pays')} "
                   f"and the till will ask for {owed}")
    return bad


@pathway("money", "a claim with no member number is refused before anything moves")
def claim_needs_a_number() -> list[str]:
    rx = script(patient=W.patient_on_aid)
    code, body = dispense(rx, claim={
        "medical_aid_id": W.aid_id, "member_number": "  "})
    bad = refused(code, body, status=400, saying="member number",
                  what="a claim with no member number")
    if dispensings_of(rx["id"]):
        bad.append("the claim was refused and the medicine went out anyway. The "
                   "refusal has to happen before the stock moves")
    return bad


@pathway("money", "a claim held at the counter says why")
def claim_held() -> list[str]:
    rx = script(patient=W.patient_on_aid)
    code, body = dispense(rx, claim={
        "medical_aid_id": W.aid_id, "member_number": W.member_number,
        "hold": True, "hold_reason": "a"})
    bad = refused(code, body, status=400, saying="why",
                  what="holding a claim with a one letter reason")
    code, sale = dispense(rx, claim={
        "medical_aid_id": W.aid_id, "member_number": W.member_number,
        "hold": True, "hold_reason": "Switch is down; authorisation pending."})
    if code != 200:
        bad.append(f"holding a claim with a reason was refused: {said(sale)}")
    return bad


@pathway("money", "settling at the till records how it was paid")
def till_settles() -> list[str]:
    rx = script(patient=W.patient_no_aid)
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    code, paid = call(f"/api/pos/sales/{sale['id']}/pay", data={
        "payment_method": "cash",
        "amount_tendered": round((sale["total"] or 0) + 5, 2)})
    if code != 200:
        return [f"settling at the till: {code} — {said(paid)}"]
    bad = []
    if paid.get("status") != "paid":
        bad.append(f"a settled sale is {paid.get('status')!r}")
    row = history_row(rx["rx_number"])
    if not row:
        bad.append("a dispensing settled a moment ago is not in today's history")
    elif row.get("payment_type") != "cash":
        bad.append(f"paid in cash at the till and the dispensing says "
                   f"{row.get('payment_type')!r}. This is the fact the patient's "
                   f"app, the history and the reports all read")
    elif row.get("payment_said") != "Cash":
        bad.append(f"the history filters on 'cash' and shows "
                   f"{row.get('payment_said')!r}, so the badge and the filter "
                   f"disagree")
    return bad


@pathway("money", "a sale raised at the dispensary cannot be settled twice")
def no_double_settle() -> list[str]:
    rx = script()
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    due = round((sale["total"] or 0) + 1, 2)
    code, body = call(f"/api/pos/sales/{sale['id']}/pay", data={
        "payment_method": "cash", "amount_tendered": due})
    if code != 200:
        return [f"settling once: {said(body)}"]
    code, body = call(f"/api/pos/sales/{sale['id']}/pay", data={
        "payment_method": "cash", "amount_tendered": due})
    if code == 200:
        return ["a paid sale took a second payment, so the day's takings are over "
                "by the value of the script and the drawer will not balance"]
    return []


# ---------------------------------------------------------------------------
# Layer 4 — the shortfall
# ---------------------------------------------------------------------------

@pathway("short", "a part supply bills in full and owes the rest")
def part_supply() -> list[str]:
    product = W.product(4)
    rx = script(schedule=4, quantity=10)
    item = rx["items"][0]["id"]
    before = on_hand(product["id"])
    owed_before = rows_of(call(
        f"/api/to-follows?status=outstanding&patient_id={rx['patient_id']}")[1])
    code, sale = dispense(rx, supply={str(item): 4},
                          promised_for=str(date.today() + timedelta(days=2)))
    if code != 200:
        return [f"a part supply was refused: {said(sale)}"]
    bad = []
    moved = before - on_hand(product["id"])
    if abs(moved - 4) > 0.001:
        bad.append(f"four of ten were handed over and the shelf moved by {moved}. "
                   f"Only what left the shelf may be deducted; the owed balance is "
                   f"not stock the pharmacy has")
    line = next((i for i in sale.get("items", [])
                 if i.get("prescription_item_id") == item), None)
    if line and line.get("quantity") != 10:
        bad.append(f"the patient was billed for {line.get('quantity')} of the ten "
                   f"the script asks for; a short supply is still owed for")
    owed_after = rows_of(call(
        f"/api/to-follows?status=outstanding&patient_id={rx['patient_id']}")[1])
    if len(owed_after) <= len(owed_before):
        bad.append("six were not handed over and no to-follow was raised, so the "
                   "patient is owed medicine that nothing is tracking")
    return bad


@pathway("short", "a part supply says so on the dispensing, not only on the debt")
def part_supply_is_visible() -> list[str]:
    rx = script(schedule=4, quantity=10)
    item = rx["items"][0]["id"]
    code, sale = dispense(rx, supply={str(item): 4})
    if code != 200:
        return [f"a part supply was refused: {said(sale)}"]
    rows = dispensings_of(rx["id"])
    if not rows:
        return ["no dispensing row behind a part supply"]
    said_qty = rows[0].get("quantity")
    if said_qty == 10:
        return [f"four of ten were handed over and the dispensing records "
                f"{said_qty}. Anybody reading the patient's record, the label or "
                f"the register is told ten left the shelf when four did"]
    if said_qty != 4:
        return [f"four of ten were handed over and the dispensing records "
                f"{said_qty!r}"]
    return []


@pathway("short", "more than the script says cannot be handed over")
def over_supply_refused() -> list[str]:
    rx = script(schedule=4, quantity=3)
    item = str(rx["items"][0]["id"])
    code, body = dispense(rx, supply={item: 9})
    return refused(code, body, status=400, saying="cannot supply",
                   what="handing over more than was prescribed")


@pathway("short", "a to-follow settles and stops being owed")
def to_follow_settles() -> list[str]:
    rx = script(schedule=4, quantity=8)
    item = rx["items"][0]["id"]
    code, sale = dispense(rx, supply={str(item): 2})
    if code != 200:
        return [f"a part supply was refused: {said(sale)}"]
    queue = rows_of(call(
        f"/api/to-follows?status=outstanding&patient_id={rx['patient_id']}")[1])
    mine = [r for r in queue if r.get("prescription_item_id") == item]
    if not mine:
        return ["the to-follow raised by a part supply cannot be found on the queue"]
    owed = mine[0]
    code, body = call(f"/api/to-follows/{owed['id']}/settle", data={"quantity": 0})
    if code != 200:
        return [f"settling a to-follow: {code} — {said(body)}"]
    still = rows_of(call(
        f"/api/to-follows?status=outstanding&patient_id={rx['patient_id']}")[1])
    if any(r.get("id") == owed["id"] for r in still):
        return ["a settled to-follow is still outstanding, so the patient will be "
                "chased for medicine they already have"]
    return []


# ---------------------------------------------------------------------------
# Layer 5 — the handover
# ---------------------------------------------------------------------------

@pathway("hand", "a bag that waits is on the will-call shelf, and comes off it")
def will_call_round_trip() -> list[str]:
    rx = script()
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    rows = dispensings_of(rx["id"])
    if not rows:
        return ["no dispensing row to collect"]
    d = rows[0]
    bad = []
    row = history_row(rx["rx_number"])
    # Required outright rather than treating blank as the shelf. Blank IS the
    # fault: the history's own `supply=will_call` filter matches on this
    # column, so a bag nobody has come for is invisible to the screen whose
    # whole job is finding it.
    if row and row.get("supply_type") != "will_call":
        bad.append(f"dispensed a moment ago and not collected reads "
                   f"{row.get('supply_type')!r} rather than the will-call "
                   f"shelf, which is what it is by definition")
    if row and row.get("payment_type") != "unpaid":
        bad.append(f"dispensed and not settled reads "
                   f"{row.get('payment_type')!r} rather than unpaid")
    # And the filters themselves, which are the reason the columns exist.
    code, shelf = call("/api/dispensing/history?days=1&supply=will_call&limit=400")
    if code == 200 and not any(r.get("rx_number") == rx["rx_number"]
                               for r in rows_of(shelf)):
        bad.append("a bag on the will-call shelf cannot be found by filtering "
                   "the history for what is on the will-call shelf")
    code, body = call(f"/api/dispensing/will-call/{d['id']}/collect",
                      data={"taken_by": "Rufaro Chikwava", "id_seen": ""})
    if code != 200:
        return bad + [f"collecting from the will-call shelf: {code} — {said(body)}"]
    taken = record_of(d["id"])
    if not taken.get("collected_at"):
        bad.append("collected, and nothing records when")
    if (taken.get("collected_name") or "") != "Rufaro Chikwava":
        bad.append(f"a relative collected it and the record says "
                   f"{taken.get('collected_name')!r}. On a controlled item this "
                   f"is the answer to who had it")
    row = history_row(rx["rx_number"])
    if row and row.get("supply_type") != "counter":
        bad.append(f"collected in the same visit and it reads "
                   f"{row.get('supply_type')!r} rather than a counter supply")
    code, body = call(f"/api/dispensing/will-call/{d['id']}/uncollect", data={})
    if code != 200:
        bad.append(f"a collection marked in error cannot be put back: {said(body)}")
    elif record_of(d["id"]).get("collected_at"):
        bad.append("uncollected, and it is still recorded as collected")
    return bad


@pathway("hand", "a controlled bag is not handed to a nobody")
def controlled_collection_named() -> list[str]:
    rx = script(schedule=5, quantity=1)
    code, sale = dispense(rx, **controlled_body())
    if code != 200:
        return [f"a controlled dispensing was refused: {said(sale)}"]
    rows = dispensings_of(rx["id"])
    if not rows:
        return ["no dispensing row for a controlled supply"]
    code, body = call(f"/api/dispensing/will-call/{rows[0]['id']}/collect",
                      data={"taken_by": "", "id_seen": ""})
    return refused(code, body, status=400, saying="who took it",
                   what="handing a schedule 5 bag to an unnamed person")


# ---------------------------------------------------------------------------
# Layer 6 — the delivery
# ---------------------------------------------------------------------------

#: Every waybill this walk raised, so it can close the road behind itself.
#: A delivery left dispatched is not untidiness. `deliveries.on_the_road` is a
#: live total and `qa/delivery-money.py` asserts the exact figure out on it, so
#: one waybill left out by this guard makes that one fail with a number that
#: looks like a money fault and is in fact this guard's litter.
RAISED: list[int] = []


def tidy() -> list[str]:
    """Close anything this walk left on the road, and say what it closed."""
    closed = []
    for waybill_id in RAISED:
        code, row = call(f"/api/waybills/{waybill_id}")
        if code != 200 or row.get("status") not in ("pending", "out"):
            continue
        done, _ = call(f"/api/waybills/{waybill_id}/fail",
                       data={"reason": "Closed by the pathway walk; this was "
                                       "never a real delivery."})
        if done == 200:
            closed.append(row.get("waybill_number") or str(waybill_id))
    return closed


def delivered_sale(schedule: int = 4, **extra) -> tuple[dict, dict]:
    """A dispensed sale with a waybill against it."""
    rx = script(schedule=schedule, quantity=2)
    body = controlled_body() if schedule >= 5 else {}
    body.update(extra)
    code, sale = dispense(rx, **body)
    if code != 200:
        raise RuntimeError(f"dispensing before a delivery: {said(sale)}")
    code, waybill = call("/api/waybills", data={
        "sale_id": sale["id"], "patient_id": rx["patient_id"],
        "address": "14 Samora Machel Ave, Harare", "phone": "0772 114 908",
        "instructions": "Gate code 4411.", "delivery_fee": 2.5})
    if code != 200:
        raise RuntimeError(f"raising a waybill: {said(waybill)}")
    RAISED.append(waybill["id"])
    return rx, waybill


@pathway("deliver", "raising a waybill makes the supply a delivery")
def waybill_marks_it_driven() -> list[str]:
    rx, waybill = delivered_sale()
    bad = []
    row = history_row(rx["rx_number"])
    if not row:
        bad.append("the dispensing behind a delivery is not in today's history")
    elif row.get("supply_type") != "delivery":
        bad.append(f"a waybill was raised and the dispensing still reads "
                   f"{row.get('supply_type')!r}. A pharmacy asking whether "
                   f"delivery pays for itself groups on exactly this")
    if (waybill.get("cod_amount") or 0) <= 0:
        bad.append("an unpaid sale went out on a bike with nothing to collect "
                   "recorded, so the driver does not know what to ask for")
    return bad


@pathway("deliver", "a delivery needs somewhere to go")
def waybill_needs_an_address() -> list[str]:
    rx = script()
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    code, body = call("/api/waybills", data={
        "sale_id": sale["id"], "recipient": "Somebody", "address": ""})
    return refused(code, body, status=400, saying="address",
                   what="a waybill with no address")


@pathway("deliver", "a driver whose licence has run out is not sent out")
def expired_licence_refused() -> list[str]:
    code, made = call("/api/drivers", data={
        "full_name": "Tapiwa Nyoni", "phone": "0771 000 112",
        "vehicle_type": "motorbike", "licence_number": "63-000112M63",
        "licence_expiry": (date.today() - timedelta(days=10)).isoformat(),
        "cod_limit": 500})
    if code != 200:
        return [f"could not add a driver to test the licence rule: {said(made)}"]
    bad = []
    try:
        rx, waybill = delivered_sale()
        code, body = call(f"/api/waybills/{waybill['id']}/dispatch",
                          data={"driver_profile_id": made["id"]})
        bad += refused(code, body, status=400, saying="licence",
                       what="dispatching a driver whose licence has expired")
        code, body = call(f"/api/portal-admin/links/driver/{made['id']}", data={})
        bad += refused(code, body, status=400, saying="licence",
                       what="issuing a round link to a driver whose licence has expired")
    finally:
        call(f"/api/drivers/{made['id']}", method="DELETE")
    return bad


@pathway("deliver", "a retired driver is not sent out")
def retired_driver_refused() -> list[str]:
    code, made = call("/api/drivers", data={
        "full_name": "Kudzai Mutasa", "phone": "0771 000 113",
        "vehicle_type": "car", "licence_number": "63-000113K63",
        "licence_expiry": (date.today() + timedelta(days=400)).isoformat()})
    if code != 200:
        return [f"could not add a driver: {said(made)}"]
    call(f"/api/drivers/{made['id']}", method="DELETE")
    rx, waybill = delivered_sale()
    code, body = call(f"/api/waybills/{waybill['id']}/dispatch",
                      data={"driver_profile_id": made["id"]})
    return refused(code, body, status=400, saying="retired",
                   what="dispatching a retired driver")


@pathway("deliver", "a parcel signed for by nobody is not a delivery")
def delivery_needs_a_name() -> list[str]:
    rx, waybill = delivered_sale()
    code, body = call(f"/api/waybills/{waybill['id']}/deliver",
                      data={"received_by": "   "})
    return refused(code, body, status=400, saying="who took delivery",
                   what="closing a delivery with no recipient")


@pathway("deliver", "a controlled delivery is identified at the door")
def controlled_delivery_needs_id() -> list[str]:
    rx, waybill = delivered_sale(schedule=5)
    bad = []
    if not waybill.get("requires_id_check"):
        bad.append("a schedule 5 is on its way to a house and the waybill does "
                   "not ask for identity at the door")
    code, body = call(f"/api/waybills/{waybill['id']}/deliver",
                      data={"received_by": "Chipo Moyo", "id_number_seen": ""})
    bad += refused(code, body, status=400, saying="identity",
                   what="closing a controlled delivery with no identity seen")
    return bad


@pathway("deliver", "the round is closed at the door, with a signature")
def driver_closes_at_the_door() -> list[str]:
    if not W.driver:
        raise Skip("no active driver on this database")
    rx, waybill = delivered_sale()
    code, body = call(f"/api/waybills/{waybill['id']}/dispatch",
                      data={"driver_profile_id": W.driver["id"]})
    if code != 200:
        return [f"dispatching: {code} — {said(body)}"]
    code, link = call(f"/api/portal-admin/links/driver/{W.driver['id']}", data={})
    if code != 200:
        return [f"issuing the driver's round link: {code} — {said(link)}"]
    token, pin = link["token"], link["code"]
    bad = []
    # The code is entered once, at the door, and the device gets a pass. The
    # four digits are never the pass themselves: a pass is scoped to this link
    # and expires on its own.
    code, opened = call(f"/api/portal/driver/{token}")
    if code == 200:
        bad.append("the driver's round opened with no code at all. The link names "
                   "live addresses and telephone numbers and travels by SMS")
    code, refusal = call(f"/api/portal/unlock/driver/{token}",
                         data={"code": "0000" if pin != "0000" else "1111"})
    if code == 200 and refusal.get("pass"):
        bad.append("the wrong four digits opened the round")
    code, unlocked = call(f"/api/portal/unlock/driver/{token}", data={"code": pin})
    if code != 200 or not unlocked.get("pass"):
        return bad + [f"the right code would not open the round: "
                      f"{code} — {said(unlocked)}"]
    pin = unlocked["pass"]
    code, round_ = call(f"/api/portal/driver/{token}", pin=pin)
    if code != 200:
        return bad + [f"the driver's own round will not open: {code} — {said(round_)}"]
    drops = rows_of(round_)
    if not any(d.get("id") == waybill["id"] for d in drops):
        bad.append("a waybill dispatched to this driver is not on their round")
    blob = json.dumps(round_).lower()
    for secret in ("icd10", "diagnos", "allerg"):
        if secret in blob:
            bad.append(f"the driver's round mentions {secret!r}. A runner needs an "
                       f"address and a bag, not a medical record")
    code, body = call(
        f"/api/portal/driver/{token}/drops/{waybill['id']}/delivered",
        data={"received_by": "Chipo Moyo",
              "signature": "data:image/png;base64,iVBORw0KGgo=",
              "collected": waybill.get("cod_amount") or 0}, pin=pin)
    if code != 200:
        return bad + [f"closing the drop at the door: {code} — {said(body)}"]
    code, after = call(f"/api/waybills/{waybill['id']}")
    if code == 200:
        if after.get("status") != "delivered":
            bad.append(f"the drop was closed at the door and the waybill is "
                       f"{after.get('status')!r}")
        if not after.get("received_by"):
            bad.append("delivered, and nobody is recorded as having taken it")
    row = history_row(rx["rx_number"])
    if row and not row.get("signed"):
        bad.append("the recipient signed on the driver's phone and the dispensing "
                   "history does not know it was signed for. That signature is "
                   "what a disputed delivery is argued from")
    return bad


@pathway("deliver", "a delivery that did not happen comes back with a reason")
def failed_delivery() -> list[str]:
    rx, waybill = delivered_sale()
    code, body = call(f"/api/waybills/{waybill['id']}/fail", data={"reason": "  "})
    bad = refused(code, body, status=400, saying="reason",
                  what="failing a delivery with no reason")
    code, body = call(f"/api/waybills/{waybill['id']}/fail",
                      data={"reason": "Nobody in; gate locked."})
    if code != 200:
        bad.append(f"failing a delivery with a reason: {said(body)}")
    elif body.get("status") != "failed":
        bad.append(f"a failed delivery reads {body.get('status')!r}")
    return bad


@pathway("deliver", "money taken at the door is the driver's until it is handed in")
def cod_is_tracked() -> list[str]:
    if not W.driver:
        raise Skip("no active driver on this database")
    rx, waybill = delivered_sale()
    code, body = call(f"/api/waybills/{waybill['id']}/dispatch",
                      data={"driver_profile_id": W.driver["id"]})
    if code != 200:
        return [f"dispatching: {said(body)}"]
    due = waybill.get("cod_amount") or 0
    before = call(f"/api/drivers/{W.driver['id']}/account")[1]
    held_before = float(before.get("holding") or 0)
    code, body = call(f"/api/waybills/{waybill['id']}/deliver", data={
        "received_by": "Chipo Moyo", "collected": due, "cod_instrument": "cash"})
    if code != 200:
        return [f"closing the delivery: {said(body)}"]
    code, account = call(f"/api/drivers/{W.driver['id']}/account")
    if code != 200:
        return [f"the driver's account will not open: {said(account)}"]
    held_after = float(account.get("holding") or 0)
    if held_after - held_before < due - 0.01:
        return [f"{due} was collected at the door and the driver's holding moved "
                f"from {held_before} to {held_after}. Until it is handed in that "
                f"money is on a motorbike, not in a till"]
    return []


# ---------------------------------------------------------------------------
# Layer 7 — the made-up
# ---------------------------------------------------------------------------

@pathway("mix", "a quote for a preparation writes nothing")
def mix_quote() -> list[str]:
    a, b = W.product(4), W.product(0)
    before = on_hand(a["id"])
    code, quote = call("/api/compounding/at-the-counter/quote", data={
        "ingredients": [{"product_id": a["id"], "quantity": 2},
                        {"product_id": b["id"], "quantity": 3}],
        "fee": 5})
    if code != 200:
        return [f"quoting a counter mix: {code} — {said(quote)}"]
    bad = []
    after = on_hand(a["id"])
    if after != before:
        bad.append(f"a quote moved stock: {before} to {after}. A quote is a "
                   f"question, not an act")
    if not any(k in json.dumps(quote).lower() for k in ("cost", "price", "total")):
        bad.append("a quote came back with no figure on it")
    return bad


@pathway("mix", "making one up at the counter draws its ingredients")
def mix_made() -> list[str]:
    a, b = W.product(4), W.product(0)
    before = on_hand(a["id"])
    code, made = call("/api/compounding/at-the-counter", data={
        "name": "Calamine and menthol lotion", "makes": 1, "unit": "bottle",
        "ingredients": [{"product_id": a["id"], "quantity": 2},
                        {"product_id": b["id"], "quantity": 3}],
        "shelf_life_days": 14, "directions": "Apply twice a day",
        "price": 12.5, "fee": 5})
    if code != 200:
        return [f"making a preparation at the counter: {code} — {said(made)}"]
    bad = []
    moved = before - on_hand(a["id"])
    if abs(moved - 2) > 0.001:
        bad.append(f"two units of an ingredient went into the bowl and the shelf "
                   f"moved by {moved}")
    rows = rows_of(call("/api/compounding/made?limit=20")[1])
    if not any("calamine" in json.dumps(r).lower() for r in rows):
        bad.append("a preparation was made up and does not appear in what this "
                   "pharmacy has made")
    return bad


@pathway("mix", "a preparation carries the schedule of its strongest ingredient")
def mix_schedule() -> list[str]:
    strong, mild = W.product(5), W.product(0)
    code, quote = call("/api/compounding/at-the-counter/quote", data={
        "ingredients": [{"product_id": mild["id"], "quantity": 5},
                        {"product_id": strong["id"], "quantity": 1}],
        "fee": 0})
    if code != 200:
        return [f"quoting a mix with a controlled ingredient: {said(quote)}"]
    # `effective_schedule` is the costing's own name for it, beside
    # `schedule_source`, which says which ingredient it was inherited from.
    got = quote.get("effective_schedule")
    if got is not None and not (quote.get("schedule_source") or "").strip():
        return ["a mix reports a schedule and does not say which ingredient it "
                "came from, so a pharmacist cannot check it"]
    if got is None:
        return ["a mix containing a schedule 5 does not report a schedule, so "
                "nothing downstream can know the preparation is controlled"]
    if int(got) < 5:
        return [f"a mix containing a schedule 5 reports schedule {got}. A "
                f"preparation is as controlled as its strongest ingredient"]
    return []


# ---------------------------------------------------------------------------
# Layer 8 — the label
# ---------------------------------------------------------------------------

@pathway("label", "a dispensed script has a label to print")
def script_labels() -> list[str]:
    rx = script(quantity=6)
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    code, labels = call(f"/api/prescriptions/{rx['id']}/labels")
    if code != 200:
        return [f"asking for the labels: {code} — {said(labels)}"]
    if not labels:
        return ["a script was dispensed and has no label, so the medicine goes "
                "out in an unmarked box"]
    one = labels[0]
    bad = []
    for field, why in (("patient_name", "who it is for"),
                       ("product_name", "what it is"),
                       ("dosage_instructions", "how to take it"),
                       ("pharmacy_name", "which pharmacy dispensed it"),
                       ("dispensed_by", "who handed it over")):
        if not str(one.get(field) or "").strip():
            bad.append(f"the label does not say {why} ({field} is empty)")
    return bad


@pathway("label", "a typed label is kept, printed, and forgotten")
def freetype_round_trip() -> list[str]:
    bad = []
    code, body = call("/api/labels/freetype", data={"description": "x", "lines": ["a"]})
    bad += refused(code, body, status=400, saying="name",
                   what="keeping a label with a one letter name")
    code, body = call("/api/labels/freetype", data={
        "description": "Chlorhexidine mouthwash", "lines": ["", "  "]})
    bad += refused(code, body, status=400, saying="at least one line",
                   what="keeping a label with nothing on it")
    code, kept = call("/api/labels/freetype", data={
        "description": "Chlorhexidine mouthwash",
        "lines": ["CHLORHEXIDINE 0.2%", "Rinse twice a day", "Do not swallow"]})
    if code != 200:
        return bad + [f"keeping a typed label: {code} — {said(kept)}"]
    code, again = call("/api/labels/freetype", data={
        "description": "Chlorhexidine mouthwash",
        "lines": ["CHLORHEXIDINE 0.2%", "Rinse three times a day"]})
    if code == 200 and again.get("id") != kept.get("id"):
        bad.append("keeping a label under a name already in use made a second row; "
                   "two identical names in one list is a list nobody can use")
    code, body = call(f"/api/labels/freetype/{kept['id']}/printed", data={"copies": 2})
    if code != 200:
        bad.append(f"recording that a label printed: {said(body)}")
    code, body = call(f"/api/labels/freetype/{kept['id']}", method="DELETE")
    if code != 200:
        bad.append(f"taking a label out of the list: {said(body)}")
    if any(r.get("id") == kept["id"]
           for r in rows_of(call("/api/labels/freetype")[1])):
        bad.append("a forgotten label is still in the list")
    return bad


# ---------------------------------------------------------------------------
# Layer 9 — what it leaves behind
# ---------------------------------------------------------------------------

@pathway("after", "the history carries the four facts that follow a dispensing")
def history_carries_the_facts() -> list[str]:
    rx = script()
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    call(f"/api/pos/sales/{sale['id']}/pay", data={
        "payment_method": "cash",
        "amount_tendered": round((sale["total"] or 0) + 1, 2)})
    code, history = call("/api/dispensing/history?days=1&limit=400")
    if code != 200:
        return [f"the dispensing history will not open: {code} — {said(history)}"]
    mine = [r for r in rows_of(history) if r.get("rx_number") == rx["rx_number"]]
    if not mine:
        return ["a dispensing made a moment ago is not in today's history"]
    row = mine[0]
    bad = []
    for field, why in (("supply_type", "how it reached them"),
                       ("supply_said", "how it reached them, in words"),
                       ("payment_type", "how it was paid for"),
                       ("payment_said", "how it was paid for, in words"),
                       ("signed", "whether it was signed for"),
                       ("rating", "what they thought of it")):
        if field not in row:
            bad.append(f"the history does not report {why} ({field!r} is absent). "
                       f"This is the screen a pharmacist answers a query from")
    if row.get("payment_type") and row.get("payment_type") != "cash":
        bad.append(f"settled in cash and the history says "
                   f"{row.get('payment_type')!r}")
    return bad


@pathway("after", "the export carries them too, because that is where a claim is argued")
def export_carries_the_facts() -> list[str]:
    code, blob = call("/api/export/dispensings?days=2")
    if code != 200:
        return [f"the dispensings export will not run: {code} — {said(blob)}"]
    text = ""
    if isinstance(blob, bytes):
        try:
            import io
            import zipfile
            book = zipfile.ZipFile(io.BytesIO(blob))
            text = " ".join(book.read(n).decode(errors="replace")
                            for n in book.namelist()
                            if n.startswith("xl/") and n.endswith(".xml"))
        except Exception:                       # noqa: BLE001
            text = blob.decode(errors="replace")
    else:
        text = str(blob)
    # The writer title-cases a heading for the person reading the sheet, so
    # `how_it_reached_them` is written "How It Reached Them". Compared with the
    # punctuation and the spaces taken out, so the check is about the column
    # being there rather than about how it is capitalised.
    low = "".join(ch for ch in text.lower() if ch.isalnum())
    bad = []
    # By the column headings the sheet actually carries, not by a word that
    # might appear anywhere in it: a cell holding a patient called Paid would
    # otherwise pass this.
    for column, why in (("how_it_reached_them", "how it reached them"),
                        ("how_it_was_paid", "how it was paid for"),
                        ("signed_for", "whether it was signed for"),
                        ("rating", "what they thought of it")):
        if column.replace("_", "") not in low:
            bad.append(f"the exported dispensings do not carry {why} (no "
                       f"{column!r} column). The spreadsheet is where a disputed "
                       f"delivery is actually argued from")
    return bad


@pathway("after", "every filter on the history narrows to exactly what it names")
def filters_narrow() -> list[str]:
    """The three facts are filters rather than columns somebody counts by eye.

    That is the whole argument for storing them as columns: "how much of what
    we do is delivery" is the question, and a column you have to count down
    does not answer it. The screen offers all three, so each one is asked here
    for what it names and checked against what came back.

    A filter that silently matches nothing is the failure to look for. It
    reads as "we never deliver" rather than as a broken screen, and the stored
    spelling is where it goes wrong: `will_call` and `mobile_money` are this
    system's own words, and a screen that sends back the sentence it printed
    matches nothing at all.
    """
    bad = []
    for value in ("counter", "will_call", "delivery"):
        code, body = call(f"/api/dispensing/history?days=0&per_page=200&supply={value}")
        if code != 200:
            bad.append(f"the history refuses supply={value}: {said(body)}")
            continue
        stray = {r.get("supply_type") for r in rows_of(body)} - {value}
        if stray:
            bad.append(f"supply={value} also returned {sorted(stray)}")
    for value in ("cash", "card", "mobile_money", "medical_aid", "account",
                  "split", "unpaid"):
        code, body = call(f"/api/dispensing/history?days=0&per_page=200&payment={value}")
        if code != 200:
            bad.append(f"the history refuses payment={value}: {said(body)}")
            continue
        stray = {r.get("payment_type") for r in rows_of(body)} - {value}
        if stray:
            bad.append(f"payment={value} also returned {sorted(stray)}")
    code, body = call("/api/dispensing/history?days=0&per_page=200&rated=unhappy")
    if code != 200:
        bad.append(f"the history refuses rated=unhappy: {said(body)}")
    else:
        wrong = [r.get("rating") for r in rows_of(body)
                 if not 1 <= int(r.get("rating") or 0) <= 3]
        if wrong:
            bad.append(f"rated=unhappy returned ratings of {wrong[:3]}; it is "
                       f"three of five or worse, the ones worth a telephone call")

    # And the one that matters most, because it is the one a dispensary asks
    # every morning: a bag dispensed and not collected has to be findable by
    # asking for bags dispensed and not collected.
    rx = script()
    code, sale = dispense(rx)
    if code != 200:
        return bad + [f"dispensing: {said(sale)}"]
    for param, why in (("supply=will_call", "on the will-call shelf"),
                       ("payment=unpaid", "not yet paid for")):
        code, body = call(f"/api/dispensing/history?days=1&per_page=400&{param}")
        if code == 200 and not any(r.get("rx_number") == rx["rx_number"]
                                   for r in rows_of(body)):
            bad.append(f"a script dispensed a moment ago is {why} and asking "
                       f"the history for exactly that does not find it")
    return bad


@pathway("after", "a dispensing nobody has rated does not claim a rating")
def review_starts_empty() -> list[str]:
    rx = script(quantity=3)
    code, sale = dispense(rx)
    if code != 200:
        return [f"dispensing: {said(sale)}"]
    row = history_row(rx["rx_number"])
    if row and row.get("rating") not in (0, None, ""):
        return [f"a dispensing made a moment ago already carries a rating of "
                f"{row.get('rating')!r}"]
    return []


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------

def report(only: str = "") -> int:
    global TOKEN
    print(f"Walking the dispensing pathways against {BASE}\n")
    code, body = call("/api/auth/login",
                      data={"username": "admin", "password": "admin123"})
    if code != 200:
        print(f"FAIL  could not sign in to {BASE}: {said(body)}")
        return 1
    TOKEN = body["access_token"]
    W.gather()

    failures: list[tuple[str, str, str]] = []
    skips: list[tuple[str, str]] = []
    ran = 0
    layer_now = ""
    for layer, name, fn in PATHWAYS:
        if only and only != layer:
            continue
        if layer != layer_now:
            layer_now = layer
            print(f"  {layer}")
        try:
            bad = fn()
        except Offline:
            raise
        except Skip as why:
            print(f"    --    {name}\n            skipped: {why}")
            skips.append((name, str(why)))
            continue
        except Exception as broke:               # noqa: BLE001
            bad = [f"the pathway itself came apart: "
                   f"{type(broke).__name__}: {broke}"]
        ran += 1
        if not bad:
            print(f"    ok    {name}")
        else:
            print(f"    FAIL  {name}")
            for line in bad:
                print(f"            {line}")
            failures += [(layer, name, line) for line in bad]

    left = tidy()
    if left:
        joined = ", ".join(left)
        print(f"\n  closed {len(left)} delivery(ies) this walk had left on "
              f"the road: {joined}")

    print(f"\n{ran} pathway(s) walked, {len(skips)} skipped, "
          f"{len(failures)} finding(s)")
    if failures:
        print("\nWhat is wrong:\n")
        for layer, name, line in failures:
            print(f"  [{layer}] {name}\n      {line}\n")
        return 1
    print("\nEvery pathway walked end to end, and every join held.")
    return 0


if __name__ == "__main__":
    if "--list" in sys.argv:
        for layer, name, _ in PATHWAYS:
            print(f"{layer:9} {name}")
        sys.exit(0)
    which = ""
    if "--only" in sys.argv:
        which = sys.argv[sys.argv.index("--only") + 1]
    try:
        sys.exit(report(which))
    except Offline as why:
        print(f"ok  skipped: nothing is listening on {BASE} ({why}). This guard "
              f"dispenses real scripts through a real API by its nature; start a "
              f"development API and run it again.")
        sys.exit(0)
