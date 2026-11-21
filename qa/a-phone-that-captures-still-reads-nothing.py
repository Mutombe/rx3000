# -*- coding: utf-8 -*-
"""A phone that photographs a script still cannot read a record.

WHY THIS GUARD EXISTS

`services/scanner_link` states the property the phone side of this product is
built on, in one sentence: "A phone left on a counter can put a code onto one
screen somebody is looking at. It cannot read a record."

That sentence is what makes the pairing acceptable. Nobody signs in on the
phone - the six characters on the counter screen ARE the credential, single
use, three minutes - and the only reason a credential that weak is safe is
that what it buys is weak too: posting a string to one counter.

Capture puts patient health data through that same door. A photograph of a
prescription carries a name, a date of birth, a membership number, a diagnosis
and a list of medicines, and the phone is now the thing that sends it. The
asymmetry is therefore no longer incidental - it is the whole mitigation, and
it has to be a fact rather than an intention.

WHAT IT PROVES, through the real HTTP stack on a scratch database

  * a pairing token can post a photograph and gets back only that it arrived -
    no patient, no medicines, no words off the paper, no capture id;
  * the capture ROW holds a real reading, so none of the above was bought by
    the reading not happening;
  * the same token cannot fetch that capture, or any capture, or the patient
    it matched: everything the reading produced is served to a signed-in
    dispenser and to nobody else;
  * and a signed-in dispenser CAN fetch it, so the asymmetry is the point
    rather than a wall.

Run: python qa/a-phone-that-captures-still-reads-nothing.py [--plant]
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-phone-reads-nothing.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")
os.environ["SEED_DEMO_DATA"] = "0"
# A credential has to LOOK present or the endpoint refuses before any of this
# is reached. It is never used: Vision is stubbed below, because this guard is
# about what leaves the building, not about Google.
_fake = Path(tempfile.gettempdir()) / "a-guard-credential-nobody-ships.json"
_fake.write_text("{}", encoding="utf-8")
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(_fake)

from fastapi.testclient import TestClient                        # noqa: E402

from app import tenancy                                          # noqa: E402
from app.auth import create_token, hash_password                 # noqa: E402
from app.database import Base, engine, job_session               # noqa: E402
from app.main import app                                         # noqa: E402
from app.models import (Patient, Pharmacy, PrescriptionCapture,   # noqa: E402
                        Product, ScannerLink, User)
from app.routers import scanner_router                            # noqa: E402
from app.services import (ocr_vision, prescription_capture,       # noqa: E402
                          prescription_read, scanner_link)

#: A one pixel JPEG. The bytes do not matter - the reading is stubbed - and it
#: has to be a real image only so nothing refuses it on the way in.
PIXEL = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300ffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffc2000b080001000101011100ffc400"
    "1f0000010501010101010100000000000000000102030405060708090a0bffda0008"
    "01010000013f10")

PAPER = """CITY MEDICAL CENTRE
Dr T. Moyo
Patient: Nomsa Khumalo
DOB: 14/03/1978
Rx
1. Amlodipine 5mg tabs mitte 30
   1 tab nocte
"""

#: Every word in a reading that must never cross to the phone. Checked against
#: the response body as text, so a field nobody thought of is caught too.
SECRETS = ("Nomsa", "Khumalo", "14/03/1978", "Amlodipine", "nocte",
           "Moyo", "ocr_text", "parsed")


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Borrowdale Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        staff = User(pharmacy_id=shop.id, username="kdeshe",
                     password_hash=hash_password("rx5000staff"),
                     full_name="K Deshe", role="pharmacist", active=True)
        patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                          last_name="Khumalo")
        product = Product(pharmacy_id=shop.id, name="Amlodipine",
                          strength="5mg", dosage_form="tablet",
                          category="medicine",
                          active_ingredient="amlodipine besylate")
        db.add_all([staff, patient, product])
        db.commit()
        link = scanner_link.offer(db, user=staff, station="Front counter")
        db.commit()
        code = link.code
        _, token = scanner_link.claim(db, code=code, device="a guard's phone")
        db.commit()
        return db, shop.id, staff, token, link.id


def faults() -> list[str]:
    bad: list[str] = []
    db, shop_id, staff, phone_token, link_id = a_shop()
    client = TestClient(app)

    # Vision and the model, stubbed. Neither is the subject: the subject is
    # what the server hands back to a phone once a reading has succeeded, and
    # that needs a reading that succeeded.
    was_read = ocr_vision.read
    was_ask = prescription_read.ai_service.ask_json
    ocr_vision.read = lambda content, **kw: (PAPER, 820)
    prescription_read.ai_service.ask_json = lambda system, user, **kw: json.dumps({
        "p": {"n": "Nomsa Khumalo", "d": "14/03/1978"},
        "r": {"n": "Dr T. Moyo"},
        "l": [{"m": "Amlodipine 5mg tabs", "q": "mitte 30", "n": 30,
               "s": "1 tab nocte"}],
    })
    try:
        sent = client.post(
            "/api/scanner/capture",
            headers={"X-Scanner": phone_token},
            files={"image": ("script.jpg", io.BytesIO(PIXEL), "image/jpeg")})
    finally:
        ocr_vision.read = was_read
        prescription_read.ai_service.ask_json = was_ask

    if sent.status_code != 200:
        return [f"a paired phone could not send a photograph at all: "
                f"HTTP {sent.status_code} {sent.text[:200]}"]

    # ------------------------------------------------------------------
    # 1. WHAT THE PHONE WAS TOLD. Nothing but that it arrived.
    # ------------------------------------------------------------------
    body = sent.text
    for word in SECRETS:
        if word.lower() in body.lower():
            bad.append(f"the phone was told {word!r} in the answer to its own "
                       "upload, so a phone on a counter can read a patient's "
                       "script")
    said = sent.json()
    if said.get("sent") is not True:
        bad.append("a phone that sent a photograph was not told it arrived")
    # A capture id is a key to the reading, and the phone must not hold one.
    for key in ("id", "capture_id", "capture", "patient", "patient_id",
                "lines", "document_id"):
        if key in said:
            bad.append(f"the phone's answer carries {key!r}, which is a way "
                       "in to the reading")

    # ------------------------------------------------------------------
    # 2. AND THE READING REALLY HAPPENED, so none of the above is because
    #    nothing was read. `TestClient` runs background tasks before it
    #    returns, so by here the row is finished.
    # ------------------------------------------------------------------
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        row = (db.query(PrescriptionCapture)
               .order_by(PrescriptionCapture.id.desc()).first())
    if row is None:
        return bad + ["no capture row was written at all, so this guard is "
                      "proving nothing about what is kept back"]
    if row.state != "read":
        bad.append(f"the capture is {row.state!r} rather than read, so the "
                   "secrecy proved above may only be the reading not having "
                   "happened")
    if "Khumalo" not in (row.ocr_text or ""):
        bad.append("the capture row does not hold the words off the paper, so "
                   "there was nothing to leak")
    if row.pharmacy_id != shop_id:
        bad.append("the capture was written outside the pharmacy whose phone "
                   "took it, which makes it invisible to that counter")
    if not row.document_id:
        bad.append("the photograph itself was not kept")

    # ------------------------------------------------------------------
    # 3. THE SAME TOKEN CANNOT READ IT BACK. The door is one way.
    # ------------------------------------------------------------------
    for path in (f"/api/captures/{row.id}", "/api/captures/latest",
                 f"/api/patients/{row.patient_id or 1}",
                 "/api/scanner/links"):
        got = client.get(path, headers={"X-Scanner": phone_token})
        if got.status_code < 400:
            bad.append(f"a phone's pairing token opened {path} "
                       f"(HTTP {got.status_code}), so it reads records")
        else:
            for word in SECRETS:
                if word.lower() in got.text.lower():
                    bad.append(f"{path} refused the phone and said {word!r} "
                               "while refusing it")

    staff_token = create_token(staff, db)

    # ------------------------------------------------------------------
    # 4. AND A SIGNED-IN DISPENSER CAN. The asymmetry is the design, not a
    #    wall: a capture nobody can fetch is a feature that does nothing.
    # ------------------------------------------------------------------
    mine = client.get(f"/api/captures/{row.id}",
                      headers={"Authorization": f"Bearer {staff_token}"})
    if mine.status_code != 200:
        bad.append("a signed-in dispenser at the same counter could not fetch "
                   f"the capture: HTTP {mine.status_code} {mine.text[:200]}")
    else:
        seen = mine.json()
        if "Khumalo" not in json.dumps(seen):
            bad.append("the dispenser was served a capture with nothing of "
                       "the reading on it")
        if seen.get("state") != "read":
            bad.append("the dispenser was not told the reading had finished")

    # ------------------------------------------------------------------
    # 5. AND THE COUNTER IS TOLD AT ALL.
    #
    #    Every claim above would pass perfectly on a feature that did
    #    nothing: a phone learns no secrets from a capture nobody ever
    #    receives. The stream the counter already holds has to carry the
    #    frame, and the frame has to carry the id and nothing else - the
    #    reading is still going when it is sent, which is the point of
    #    sending it then.
    # ------------------------------------------------------------------
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        fresh = db.get(ScannerLink, link_id)
        pending = PrescriptionCapture(link=fresh, pharmacy_id=shop_id,
                                      document_id=row.document_id,
                                      state="reading")
        db.add(pending)
        db.commit()
        pending_id = pending.id

    # DRIVEN DIRECTLY, NOT OVER HTTP.
    #
    # The counter's stream is long lived by design: it polls every 0.4s and
    # stays open for a shift. Read through a test client it is a guard that
    # takes two minutes and can hang, and a guard nobody runs is worse than no
    # guard. So the route's own generator is stepped a bounded number of times
    # - it is the same code the counter is served - and nothing here can wait
    # on a socket.
    class NotHungUpOn:
        """Enough of a request for the stream: it asks one thing of it."""
        async def is_disconnected(self):
            return False

    async def listen() -> str:
        reply = await scanner_router.stream(link_id, NotHungUpOn(), staff)
        said = ""
        steps = 0
        # ONE STEP PAST THE FRAME, on purpose. The generator yields each
        # capture and commits `delivered_at` only once it is resumed past the
        # last of them, so stopping on the frame itself would report a
        # delivery that was never written down - and that is the fault this
        # check exists for.
        needle = '"id": %d' % pending_id
        found = False
        async for part in reply.body_iterator:
            said += part if isinstance(part, str) else part.decode()
            steps += 1
            if needle in said:
                if found:
                    break
                found = True
            if steps > 10:
                break
        return said

    frames = asyncio.run(listen())
    if "event: capture" not in frames:
        bad.append("a capture was queued and the counter's stream never said "
                   "so, which is a photograph the phone reported as sent that "
                   "no screen ever moved for")
    else:
        # Every capture frame, not the first. The photograph sent earlier in
        # this guard was never delivered either - no stream was open when it
        # arrived, which is exactly the case `delivered_at` exists for - so
        # the queue is two deep by the time anybody is listening.
        shots = [part.split("\n\n", 1)[0]
                 for part in frames.split("event: capture")[1:]]
        if not any(f'"id": {pending_id}' in part for part in shots):
            bad.append("no capture frame names the capture that was waiting, "
                       f"so the console has nothing to fetch: {shots!r}")
        for part in shots:
            for word in ("Khumalo", "Amlodipine", "ocr_text", "parsed"):
                if word.lower() in part.lower():
                    bad.append(f"a capture frame carries {word!r}; it is sent "
                               "before the reading has finished and must "
                               "carry only the id")
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        # Read fresh. The stream has its own session, so this one is still
        # holding the row as it was before the delivery was written - an
        # identity map agreeing with itself is not evidence.
        db.expire_all()
        again = db.get(PrescriptionCapture, pending_id)
        if again is not None and again.delivered_at is None:
            bad.append("a capture the stream handed over was not marked "
                       "delivered, so the next stream sends it again and the "
                       "console jumps twice")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a paired phone can send a photograph and is told only that "
              "it arrived; the reading really happened and is on the row; the "
              "same token opens neither that capture nor any record; the "
              "counter's stream is told, by id and nothing else, and the "
              "delivery is written down before it goes out; and a signed-in "
              "dispenser at the counter is served all of it")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about what a phone may learn\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Hand the reading back to the phone, which is the obvious kindness.

    It looks like a better product: the person holding the phone sees the
    patient's name confirmed and knows it worked. What it actually is, is a
    phone left face up on a counter that anybody can photograph a script with
    and read a patient's medicines off.
    """
    target = ROOT / "backend" / "app" / "routers" / "scanner_router.py"
    src = target.read_text(encoding="utf-8")
    anchor = ('    return {"sent": True,\n'
              '            "station": link.station or "the counter",\n'
              '            "message": "Sent. Watch the counter screen."}')
    if anchor not in src:
        print("FAIL  could not plant: the capture endpoint no longer answers "
              "where this guard expects, so plant mode is testing nothing")
        return 1
    broken = src.replace(
        anchor,
        '    prescription_capture.read_in_background(row.id, link.pharmacy_id)\n'
        '    db.expire_all()\n'
        '    row = db.get(type(row), row.id)\n'
        '    return {"sent": True,\n'
        '            "station": link.station or "the counter",\n'
        '            "read": prescription_capture.shape(row),\n'
        '            "message": "Sent. Watch the counter screen."}', 1)
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the phone was handed the reading")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
