"""Fingerprint reader drivers.

Health 263 supplies the fingerprint reader as physical hardware at the till and
retains ownership of it, so it sits here alongside the printer and the cash
drawer rather than anywhere in RX3000 itself.

    BIOMETRIC_DRIVER    secugen | simulator | none        (default: none)

**The template never rests here.** A fingerprint is biometric personal data
under the Cyber and Data Protection Act, and the matching happens at the switch
against the funder's own enrolment — not on the till. So a capture is read from
the sensor, handed straight to the caller, and forgotten. Nothing on this
machine writes a template to disk, and the gateway redacts it from the audit
trail. The only lasting record of a verification is that one happened, when, and
whether it matched.
"""
import base64
import hashlib
import json
import logging
import os
import random
import ssl
import time
import urllib.parse
import urllib.request

from drivers import is_production, simulator_refusal

log = logging.getLogger("rx3000.agent.biometric")


class BiometricDriver:
    """Interface a fingerprint reader must satisfy.

    `capture` blocks until a finger is presented and the sensor has an image,
    then returns:

        captured    bool
        template    base64 of the vendor's template — passed straight through
        format      the vendor's template format, so the switch knows how to read it
        quality     0-100; a poor image is worth retaking before it is sent
        finger      which finger was asked for
        message     human-readable outcome, shown to the cashier

    `enrol` is the same capture repeated: funders want several impressions of
    the same finger before they will register it.
    """

    name = "base"
    # How many impressions an enrolment takes. Verification always takes one.
    enrolment_captures = 3

    def status(self) -> dict:
        raise NotImplementedError

    def capture(self, finger: str = "right_index", timeout: float = 20.0) -> dict:
        raise NotImplementedError

    def cancel(self) -> dict:
        return {"cancelled": False, "message": "This driver cannot cancel a capture"}


class NoBiometric(BiometricDriver):
    """No reader wired up — the member is identified by card and ID instead."""

    name = "none"

    def status(self) -> dict:
        return {"driver": self.name, "ready": False,
                "message": "No fingerprint reader configured — verify the member by card and ID"}

    def capture(self, finger: str = "right_index", timeout: float = 20.0) -> dict:
        return {"captured": False,
                "message": "No fingerprint reader is connected to this till"}


class SimulatorBiometric(BiometricDriver):
    """Produces a deterministic template so the whole flow is exercisable.

    The template is derived from the finger name, so the same finger always
    yields the same bytes and a match can be asserted rather than hoped for.
    Deliberate triggers instead of random failure:

        finger name containing "wet"    a poor-quality image, worth retaking
        finger name containing "none"   no finger presented before the timeout
    """

    name = "simulator"

    def __init__(self):
        self.delay = float(os.getenv("BIOMETRIC_SIM_DELAY", "1.2"))
        self.device_id = os.getenv("BIOMETRIC_DEVICE_ID", "SIMFP001")

    def status(self) -> dict:
        live = is_production()
        return {"driver": self.name, "ready": not live, "device_id": self.device_id,
                "simulated": True,
                "format": "SIM-TEMPLATE-1", "enrolment_captures": self.enrolment_captures,
                "message": (simulator_refusal("fingerprint reader", "BIOMETRIC_DRIVER", "health263")
                            if live else
                            'Simulated reader — a finger named "wet" scans poorly, "none" times out')}

    def capture(self, finger: str = "right_index", timeout: float = 20.0) -> dict:
        # A simulated match is an identity claim nobody made. Never in production.
        if is_production():
            return {"captured": False, "finger": finger,
                    "message": simulator_refusal("fingerprint reader", "BIOMETRIC_DRIVER",
                                                 "health263")}
        time.sleep(self.delay)
        finger = (finger or "right_index").lower()

        if "none" in finger:
            return {"captured": False, "finger": finger,
                    "message": "No finger was presented before the reader timed out"}

        quality = random.randint(30, 45) if "wet" in finger else random.randint(78, 99)
        digest = hashlib.sha256(f"rx3000:{finger}".encode()).digest()
        result = {
            "captured": True,
            "template": base64.b64encode(digest).decode(),
            "format": "SIM-TEMPLATE-1",
            "quality": quality,
            "finger": finger,
            "device_id": self.device_id,
            "message": "Fingerprint captured",
        }
        if quality < 60:
            result["message"] = (f"Image quality is {quality}% — wipe the sensor "
                                 "and the finger, then scan again")
        # The template is logged nowhere. Quality and finger are all that is safe.
        log.info("captured %s at quality %d", finger, quality)
        return result


class SecuGenReader(BiometricDriver):
    """The SecuGen optical reader Health 263 issues under the HSP contract.

    The device on the counter is a SecuGen Hamster Pro, model HUPx-AP, 500 dpi
    optical, USB, badged "New Health 263" on the case. SecuGen's own local
    service, `SgiBioSrv` (the WebAPI client), owns the sensor and offers it over
    loopback HTTP as `SGIFPCapture`, which captures an impression and extracts a
    template in one call. So this driver is an HTTP call, not an SDK binding:
    the vendor's service does the talking to the device, and the one thing this
    agent must not do - invent its own idea of a template format - cannot
    happen.

        BIOMETRIC_SECUGEN_URL   https://localhost:8000  (their default port)
        BIOMETRIC_LICENSE       the per-domain licence key; without one their
                                service runs for sixty days and then stops
        BIOMETRIC_TEMPLATE_FORMAT   ISO (their default) or ANSI
        BIOMETRIC_FAKE_DETECTION    0 off, up to 5; a high level refuses real
                                    fingers on dry hands, so it is off here

    WHY THE CERTIFICATE IS NOT CHECKED. Their service is HTTPS on localhost
    with a certificate issued to localhost, which no public authority will ever
    vouch for. The connection does not leave the machine, so the certificate
    proves nothing either way; what matters is that the port is loopback.

    The template crosses this process and is forgotten, as with every driver
    here: it is returned to the caller and never written down.
    """

    name = "secugen"

    # NH263's specification, 4.1: "A minimum of 6 biometric records is required
    # when enrolling a person." Verification stays one impression.
    enrolment_captures = 6

    # What SecuGen's service calls a format, and what NH263 call the same thing
    # in `biometricStandard`. Their own verify sample carries a template that
    # begins `Rk1SACAyMAAA` — "FMR 20", the ISO 19794-2 header — so ISO is both
    # SecuGen's default and the one their switch is shown handling.
    STANDARDS = {"ISO": "ISO_19794_2", "ANSI": "ANSI378", "SG400": "SG400"}

    # Their own error numbers, from the WebAPI manual. Worth translating,
    # because "ErrorCode 55" at a counter is not an instruction and "the reader
    # is not plugged in" is.
    SAYS = {
        1: "The reader is not installed properly on this till — reinstall the SecuGen driver.",
        2: "This till's reader is not one the service supports.",
        5: "The SecuGen service is missing part of itself. Reinstall it.",
        6: "The reader's driver did not load. Unplug it, plug it back in, and try again.",
        7: "The fingerprint algorithm did not load. Reinstall the SecuGen service.",
        51: "The SecuGen service could not load a system file.",
        52: "The sensor did not start. Unplug the reader and plug it in again.",
        53: "The reader dropped the image halfway. Try again.",
        54: "No finger was presented before the reader timed out.",
        55: "No fingerprint reader is plugged into this till.",
        56: "The reader's driver failed to load.",
        57: "That image cannot be read. Wipe the sensor and the finger, then scan again.",
        58: "The USB port has no bandwidth for the reader. Try another port, without a hub.",
        59: "The reader is busy with another program.",
        60: "The reader would not give its serial number.",
        61: "That reader model is not supported by the installed service.",
        101: "Too little of the print was read. Press the whole fingertip flat and scan again.",
        105: "No usable detail in that image. Wipe the sensor and the finger, then scan again.",
        1000: "The till is out of memory.",
        4000: "The reader was asked for something it did not understand.",
        10001: "The SecuGen licence on this till is not valid.",
        10002: "The SecuGen licence does not cover this till.",
        10003: "The SecuGen licence has expired.",
    }

    def __init__(self):
        self.base = os.getenv("BIOMETRIC_SECUGEN_URL", "https://localhost:8000").rstrip("/")
        self.licence = os.getenv("BIOMETRIC_LICENSE", "")
        self.template_format = os.getenv("BIOMETRIC_TEMPLATE_FORMAT", "ISO").upper()
        # Reported to the claim in NH263's vocabulary, not SecuGen's, because
        # the claim is where this string ends up.
        self.standard = self.STANDARDS.get(self.template_format, self.template_format)
        self.fake_detection = os.getenv("BIOMETRIC_FAKE_DETECTION", "0")
        self.device_id = os.getenv("BIOMETRIC_DEVICE_ID", "")

    # -- the wire ---------------------------------------------------------

    def _post(self, route: str, fields: dict, timeout: float) -> dict:
        body = urllib.parse.urlencode(fields).encode()
        req = urllib.request.Request(
            f"{self.base}/{route}", data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as res:
            return json.loads(res.read().decode() or "{}")

    def _said(self, code: int, fallback: str) -> str:
        return self.SAYS.get(code, f"{fallback} (SecuGen code {code})")

    # -- what the agent asks for ------------------------------------------

    def status(self) -> dict:
        """Ask the service for a reader without asking anybody for a finger.

        A zero-millisecond capture returns at once: either their "no finger
        before the timeout", which means the sensor is there and waiting, or
        the reason there is no sensor.
        """
        out = {"driver": self.name, "format": self.standard,
               "enrolment_captures": self.enrolment_captures,
               "licensed": bool(self.licence)}
        try:
            data = self._post("SGIFPCapture", self._fields(timeout_ms=1), timeout=8)
        except Exception as exc:  # their service not installed, or not running
            log.info("secugen service unreachable: %s", exc)
            out.update(ready=False, message=(
                "The SecuGen service is not running on this till. Install "
                "SecuGen WebAPI (SgiBioSrv) and plug the reader in."))
            return out
        code = int(data.get("ErrorCode") or 0)
        present = code in (0, 54)  # 54 is "nobody put a finger on it", which is fine
        if present:
            out.update(
                ready=True,
                device_id=data.get("SerialNumber") or self.device_id or None,
                model=data.get("Model") or "SecuGen",
                message="Reader ready")
        else:
            out.update(ready=False, message=self._said(code, "The reader did not answer."))
        return out

    def _fields(self, timeout_ms: int) -> dict:
        fields = {
            "Timeout": str(int(timeout_ms)),
            "TemplateFormat": self.template_format,
            "FakeDetection": self.fake_detection,
            # No image comes back with the template: a WSQ of the fingertip is
            # the one thing here that would be worth stealing, and nothing in
            # this product displays it.
            "ImageWSQRate": "0",
        }
        if self.licence:
            fields["Licstr"] = self.licence
        return fields

    def capture(self, finger: str = "right_index", timeout: float = 20.0) -> dict:
        """One impression, with the template their extractor made of it."""
        try:
            data = self._post("SGIFPCapture",
                              self._fields(timeout_ms=int(timeout * 1000)),
                              timeout=timeout + 10)
        except Exception as exc:
            log.warning("secugen capture failed: %s", exc)
            return {"captured": False, "finger": finger,
                    "message": "The SecuGen service on this till did not answer."}
        return self._outcome(data, finger)

    def _outcome(self, data: dict, finger: str) -> dict:
        """Their JSON, as the rest of this product expects to receive it.

        Kept apart from the call itself so it can be checked without a reader
        on the bench, which is where most of the mistakes in this file would
        otherwise only show up: on a counter, in front of a patient.
        """
        code = int(data.get("ErrorCode") or 0)
        if code:
            return {"captured": False, "finger": finger,
                    "message": self._said(code, "The reader refused that scan.")}
        template = data.get("TemplateBase64") or ""
        if not template:
            return {"captured": False, "finger": finger,
                    "message": "The reader read a print but made no template of it."}
        quality = int(data.get("ImageQuality") or 0)
        # A SCAN BELOW THE FLOOR IS NOT A CAPTURE.
        #
        # It used to come back as one, carrying its template, with a "wipe the
        # sensor" message - and `agent.py` then stripped the template before
        # answering the browser. So the rule was real but it lived one layer
        # up, and anything calling this driver directly got a poor print it
        # could send: `frontend/src/reader.ts`, which is the path a real till
        # now takes, had to be written knowing that. The rule belongs where the
        # floor is, and the agent's own check stays as a backstop for the
        # drivers that are not this one.
        good = quality >= MIN_QUALITY
        out = {
            "captured": good,
            "retake": not good,
            "format": self.standard,
            "quality": quality,
            "finger": finger,
            "device_id": data.get("SerialNumber") or self.device_id or "",
            "model": data.get("Model") or "",
            # NIST's own number, 1 best to 5 worst. Sent on because a funder
            # that rejects a print often quotes it back.
            "nfiq": data.get("NFIQ"),
            "message": "Fingerprint captured",
        }
        if good:
            out["template"] = template
        else:
            # Withheld deliberately: a template that is in the answer is a
            # template something can send by accident.
            out["message"] = (f"Image quality is {quality}% — wipe the sensor "
                              "and the finger, then scan again")
        # Quality and finger are all that is safe to log. Never the template.
        log.info("captured %s at quality %d", finger, quality)
        return out


DRIVERS = {
    "none": NoBiometric,
    "simulator": SimulatorBiometric,
    "secugen": SecuGenReader,
    # What the HSP contract calls the device, which is what somebody setting a
    # till up from that paperwork will type.
    "health263": SecuGenReader,
}

# A poor image sent to a switch comes back as a failed match, which reads to the
# cashier as "the member is a fraud" rather than "wipe the sensor". Gate it here.
MIN_QUALITY = int(os.getenv("BIOMETRIC_MIN_QUALITY", "60"))


def get_biometric_driver() -> BiometricDriver:
    choice = os.getenv("BIOMETRIC_DRIVER", "none").lower()
    driver = DRIVERS.get(choice, NoBiometric)
    log.info("biometric driver: %s", choice)
    return driver()
