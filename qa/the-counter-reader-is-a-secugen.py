# -*- coding: utf-8 -*-
"""The reader on the counter is a SecuGen, and the agent speaks to it properly.

WHAT THIS IS

Health 263 issue the fingerprint reader with the HSP connection and the
contract names no model, so the driver for it was a stub that raised
NotImplementedError. The device turned out to be a **SecuGen Hamster Pro,
model HUPx-AP**, 500 dpi optical over USB, badged "New Health 263" on the
case. SecuGen ship a local service for exactly this - `SgiBioSrv`, their
WebAPI client - which owns the sensor and offers `SGIFPCapture` on loopback:
one call that takes an impression and extracts a template.

So the driver is an HTTP call to a documented contract rather than a binding
to a DLL whose struct layouts have to be guessed, and this guard can check it
without a reader on the bench - which is the point, because the alternative
place to discover a mistake in it is at a counter with a patient waiting.

Checked here: their JSON becomes what the rest of this product expects, every
error number they document becomes a sentence a cashier can act on, the
request asks for no image, and nothing in the driver writes a template down.

    Run: python qa/the-counter-reader-is-a-secugen.py
"""
from __future__ import annotations

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "device-agent"))

import biometric                                             # noqa: E402

passed = failed = 0


def check(what: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {what}")
    else:
        failed += 1
        print(f"  BAD  {what}" + (f"\n       {detail}" if detail else ""))


# --------------------------------------------------------------------------
# A stand-in for their service, so the whole call can be driven.
# --------------------------------------------------------------------------

ANSWER: dict = {}
ASKED: list = []


class Stub(BaseHTTPRequestHandler):
    def do_POST(self):          # noqa: N802 - their name, not ours
        length = int(self.headers.get("Content-Length") or 0)
        ASKED.append({"route": self.path,
                      # Their service refuses a call that carries no origin -
                      # ErrorCode 10004 - so what the driver sends is as much
                      # part of the contract as the fields are.
                      "origin": self.headers.get("Origin"),
                      "fields": {k: v[0] for k, v in
                                 parse_qs(self.rfile.read(length).decode()).items()}})
        body = json.dumps(ANSWER).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


server = HTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=server.serve_forever, daemon=True).start()
PORT = server.server_address[1]


def reader(**env) -> biometric.SecuGenReader:
    """A driver pointed at the stand-in rather than at a counter."""
    r = biometric.SecuGenReader()
    r.base = f"http://127.0.0.1:{PORT}"
    # BOTH, OR THIS GUARD TALKS TO THE REAL SERVICE. The driver looks for
    # SecuGen's service on the ports it is known to use, so a `base` alone
    # leaves the search free to escape to port 8443 on a developer's machine -
    # which it did, and the answers came from the reader on the bench.
    r.bases = [r.base]
    for k, v in env.items():
        setattr(r, k, v)
    return r


GOOD = {
    "ErrorCode": 0,
    "Manufacturer": "SecuGen",
    "Model": "Hamster Pro",
    "SerialNumber": "H64240401045",
    "ImageWidth": 260, "ImageHeight": 300, "ImageDPI": 500,
    "ImageQuality": 84, "NFIQ": 2,
    "TemplateBase64": "Uk9PVC1URU1QTEFURS1GT1ItVEVTVA==",
}

print("\nWhat their service says, and what the counter hears\n")

ANSWER.clear(); ANSWER.update(GOOD)
ASKED.clear()
out = reader().capture("right_thumb", timeout=3)

check("a good scan comes back captured", out.get("captured") is True, json.dumps(out)[:160])
check("the template is passed through untouched",
      out.get("template") == GOOD["TemplateBase64"])
check("the quality is their number, not one of ours", out.get("quality") == 84)
check("the finger asked for is the finger reported", out.get("finger") == "right_thumb")
check("the reader's serial travels with it",
      out.get("device_id") == "H64240401045")
check("and NIST's own quality number comes too, because a funder quotes it back",
      out.get("nfiq") == 2)
check("the format named is NH263's own word for it, because the claim is "
      "where this string lands",
      out.get("format") == "ISO_19794_2", str(out.get("format")))

asked = ASKED[-1]
check("the call is the documented one", asked["route"] == "/SGIFPCapture", asked["route"])
check("it asks for no image at all - a fingertip picture is the one thing here "
      "worth stealing", asked["fields"].get("ImageWSQRate") == "0",
      json.dumps(asked["fields"]))
check("the timeout it is given is the one the counter asked for, in their "
      "milliseconds", asked["fields"].get("Timeout") == "3000",
      asked["fields"].get("Timeout", "missing"))
check("fake-finger detection is off, because a high setting refuses dry hands",
      asked["fields"].get("FakeDetection") == "0")
check("no licence key is sent when the till has none",
      "Licstr" not in asked["fields"])

ASKED.clear()
reader(licence="A-REAL-KEY").capture()
check("and it is sent when it has one",
      ASKED[-1]["fields"].get("Licstr") == "A-REAL-KEY")

ASKED.clear()
ansi = reader(template_format="ANSI", standard="ANSI378").capture()
check("the template format is settable, since which one the switch wants is "
      "theirs to say", ASKED[-1]["fields"].get("TemplateFormat") == "ANSI")
check("and it is their name for it that travels", ansi.get("format") == "ANSI378")
check("their specification asks for six impressions to enrol somebody, not "
      "the three a reader would otherwise take",
      biometric.SecuGenReader.enrolment_captures == 6,
      str(biometric.SecuGenReader.enrolment_captures))

print("\nA poor print is sent back to the counter, not on to the funder\n")

ANSWER.clear(); ANSWER.update(GOOD, ImageQuality=41)
poor = reader().capture()
check("a scan under the quality floor is not a capture",
      poor.get("captured") is False and poor.get("retake") is True)
check("it says so in words the cashier can act on",
      "wipe the sensor" in poor.get("message", "").lower(), poor.get("message", ""))
check("the number it scored comes back, because that is what a funder quotes",
      poor.get("quality") == 41 and biometric.MIN_QUALITY > 41)
# The dangerous shape is a poor scan that still carries a template: something
# sends it, the funder refuses the claim, and the counter hears weeks later.
# The gateway still refuses one on submission - that check is the backstop for
# an older agent, not the first line of defence it used to be.
check("and the template is withheld, not merely complained about",
      "template" not in poor, str(sorted(poor)))

ANSWER.clear(); ANSWER.update(GOOD, TemplateBase64="")
empty = reader().capture()
check("an image with no template made of it is not a capture",
      empty.get("captured") is False and "no template" in empty.get("message", "").lower(),
      empty.get("message", ""))

print("\nEvery number they document becomes an instruction\n")

for code, must_say in [
    (54, "no finger"),
    (55, "no fingerprint reader"),
    (57, "wipe the sensor"),
    (58, "usb"),
    (59, "busy"),
    (61, "not supported"),
    (101, "fingertip"),
    (10003, "expired"),
]:
    ANSWER.clear(); ANSWER.update({"ErrorCode": code})
    said = reader().capture().get("message", "")
    check(f"code {code} says {must_say!r}", must_say in said.lower(), said)

ANSWER.clear(); ANSWER.update({"ErrorCode": 9999})
unknown = reader().capture()
check("a number they have not documented still carries the number, so it can "
      "be looked up", "9999" in unknown.get("message", ""), unknown.get("message", ""))
check("and it is not reported as a successful capture",
      unknown.get("captured") is False)

print("\nWhether there is a reader at all\n")

ANSWER.clear(); ANSWER.update({"ErrorCode": 54})
st = reader().status()
check("a sensor waiting for a finger reads as ready", st.get("ready") is True, json.dumps(st))

ANSWER.clear(); ANSWER.update(GOOD)
st = reader().status()
check("so does one that answered with a print", reader().status().get("ready") is True)
check("and it names the reader's own serial", st.get("device_id") == "H64240401045")

ANSWER.clear(); ANSWER.update({"ErrorCode": 55})
st = reader().status()
check("an empty USB port does not", st.get("ready") is False)
check("and says which it is", "no fingerprint reader" in st.get("message", "").lower(),
      st.get("message", ""))

dead = biometric.SecuGenReader()
dead.base = "http://127.0.0.1:1"      # nothing listens there, ever
dead.bases = [dead.base]
st = dead.status()
check("their service not being installed reads as no reader, with what to "
      "install", st.get("ready") is False and "SgiBioSrv" in st.get("message", ""),
      st.get("message", ""))
check("and it names where it looked, because a port is the thing to check",
      "127.0.0.1:1" in st.get("message", ""), st.get("message", ""))
check("and a capture against it refuses rather than raising",
      dead.capture().get("captured") is False)

print("\nIt finds their service wherever their installer put it\n")

# THE FAULT THIS SECTION EXISTS FOR. Their manual documents 8000; the service
# they ship today binds 8443. A single hard-coded port is a till that reports
# no reader with the reader plugged in and SecuGen's own demo page scanning
# fingers on the same machine a second earlier.
check("8443 is one of the ports looked at",
      "https://localhost:8443" in biometric.SecuGenReader.PORTS,
      str(biometric.SecuGenReader.PORTS))
check("and their manual's 8000 is still another",
      any(p.endswith(":8000") for p in biometric.SecuGenReader.PORTS))

# The machine's own statement of the port, which is what their installer
# leaves behind: HKLM\...\Run, SgiBioSrv = "...\sgibiosrv.exe -s -p:8443".
port_in = biometric.SecuGenReader._port_in
check("the port is read out of SecuGen's own Run command",
      port_in(r"C:\Program Files\SecuGen\SgiBioSrv\sgibiosrv.exe -s -p:8443")
      == "8443")
check("a command that names no port is not guessed at",
      port_in(r"C:\Program Files 64\SecuGen\sgibiosrv.exe -s") == "")
check("and neither is a flag with nothing after it",
      port_in("sgibiosrv.exe -s -p:") == "")
check("a port out of range is no port",
      port_in("sgibiosrv.exe -p:99999") == "")

ANSWER.clear(); ANSWER.update({"ErrorCode": 54})
ASKED.clear()
moved = biometric.SecuGenReader()
moved.bases = ["http://127.0.0.1:1", f"http://127.0.0.1:{PORT}"]
moved.base = moved.bases[0]
st = moved.status()
check("a service on the second port is found anyway", st.get("ready") is True,
      st.get("message", ""))
check("and the port that answered is the one asked next time",
      moved.base == f"http://127.0.0.1:{PORT}", moved.base)
check("the call carried an Origin header, without which their service "
      "refuses it (10004)",
      ASKED and ASKED[-1].get("origin") == "https://localhost",
      str(ASKED[-1].get("origin") if ASKED else "nothing was asked"))

# Something else on the port is not their service, and 8000 is a popular port.
elsewhere = biometric.SecuGenReader()
elsewhere.bases = [f"http://127.0.0.1:{PORT}"]
elsewhere.base = elsewhere.bases[0]
ANSWER.clear(); ANSWER.update({"hello": "I am a dev server"})
st = elsewhere.status()
check("something else answering on the port is not mistaken for a reader",
      st.get("ready") is False and "SgiBioSrv" in st.get("message", ""),
      st.get("message", ""))

print("\nThe template is in transit and never at rest\n")

source = (ROOT / "device-agent" / "biometric.py").read_text(encoding="utf-8")
check("the driver file opens no file of its own",
      not re.search(r"\bopen\s*\(", source))
check("and logs quality and finger, never a template",
      not re.search(r"log\.[a-z]+\([^)]*template", source, re.I))
check("the registry answers to what the contract calls it, as well as to what "
      "it is", biometric.DRIVERS.get("health263") is biometric.SecuGenReader
      and biometric.DRIVERS.get("secugen") is biometric.SecuGenReader)
check("and a till with nothing set still gets the driver that asks for "
      "nothing", biometric.DRIVERS.get("none") is biometric.NoBiometric)

server.shutdown()

print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nThe counter's reader is not being spoken to properly.")
    sys.exit(1)
print("\nThe SecuGen on the counter is driven by their own service, every "
      "refusal it gives becomes an instruction, and no template is written "
      "down.")
sys.exit(0)
