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
import math
import os
import random
import ssl
import struct
import time
import urllib.parse
import urllib.request
import zlib

try:                                  # a till is Windows; a developer may not be
    import winreg
except ImportError:                   # pragma: no cover - not Windows
    winreg = None

from drivers import is_production, simulator_refusal

log = logging.getLogger("rx3000.agent.biometric")


def drawn_impression(seed: str, quality: int, w: int = 180, h: int = 240) -> str:
    """A picture of a fingerprint that is nobody's, as a PNG data URI.

    FOR THE SIMULATOR ONLY, and invented end to end - which is the simulator's
    whole contract. The template it returns beside this is a hash of the
    finger's name; these are ridges drawn from the same seed. It exists so the
    capture dialog can be driven on a bench with no reader plugged in, and
    `is_production()` refuses the driver that calls it long before here.

    The ridges are a sine of the distance from a core, warped into the loop
    pattern a real print makes and faded at the edges, because a fingertip
    does not reach the corners of the glass. A poor quality adds speckle, so
    the "wet finger" the simulator offers looks like what it claims to be.
    """
    rng = random.Random(seed)
    lean = rng.uniform(-0.14, 0.14)
    phase = rng.uniform(0, 6.28)
    # About thirty ridges across the pad, which is the pitch of a real finger
    # at the 500 dpi this sensor reads at. Fewer and it draws a dartboard.
    turns = rng.uniform(96.0, 112.0)
    core_x, core_y = w * 0.5 + rng.uniform(-6, 6), h * 0.46
    speckle = max(0, 70 - quality) / 70.0
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            dx = (x - core_x) / (w * 0.5)
            dy = (y - core_y) / (h * 0.5)
            # Tighter above the core than below it: that asymmetry is what
            # makes a loop a loop rather than a set of rings.
            dyw = dy * 0.66 if dy < 0 else dy * 0.34
            angle = math.atan2(dyw, dx)
            d = (math.sqrt(dx * dx + dyw * dyw) + dy * 0.20 + lean * dx
                 + 0.035 * math.sin(2.0 * angle + 1.1)
                 + 0.022 * math.sin(3.0 * angle - 0.4))
            ink = 240 - 200 * ((math.sin(d * turns + phase) * 0.5 + 0.5) ** 1.5)
            fade = 1.0 - (dx * dx * 1.05 + dy * dy * 0.74)
            v = 250 - (250 - ink) * max(0.0, min(1.0, fade * 2.6))
            if speckle:
                v += rng.uniform(-70, 70) * speckle
            row.append(max(0, min(255, int(v))))
        rows.append(bytes(row))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return (struct.pack(">I", len(payload)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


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
            # Drawn, not read. Same seed as the template beside it, so one
            # finger looks the same twice, and a poor scan looks poor.
            "image": drawn_impression(f"rx3000:{finger}", quality),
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

        BIOMETRIC_SECUGEN_URL   where their service is, if it is not on one of
                                the ports in `PORTS`
        BIOMETRIC_LICENSE       the per-domain licence key; without one their
                                service runs for sixty days and then stops
        BIOMETRIC_TEMPLATE_FORMAT   ISO (their default) or ANSI
        BIOMETRIC_FAKE_DETECTION    0 off, up to 5; a high level refuses real
                                    fingers on dry hands, so it is off here

    WHICH PORT. Their manual says 8000 and warns that "the port number may
    change depending on the way the service is configured"; the service they
    ship today binds 8443. A single hard-coded port is therefore a till that
    reports no reader with the reader plugged in, so `PORTS` are tried in turn
    and the one that answers is kept for the rest of the run.

    THE ORIGIN HEADER IS REQUIRED. Their licence is per domain, so the service
    reads `Origin` and refuses the call with 10004 when the request carries
    none - which a browser never does and a program always does.

    WHY THE CERTIFICATE IS NOT CHECKED. Their service presents a certificate
    for SGWEBAPI signed by SecuGen's own authority, which their installer
    trusts machine-wide. The connection does not leave the machine, so the
    certificate proves little either way; what matters is that the port is
    loopback, and a till whose trust store never got their authority must not
    lose its reader over it.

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

    # Where their service may be listening, in the order worth trying: 8443 is
    # what the current service binds, 8000 is their manual's default and what
    # older installations answer on. All loopback, so a port with nothing
    # behind it is refused at once rather than timing out.
    #
    # Twin of `PORTS` in frontend/src/reader.ts. Edit neither alone.
    PORTS = ("https://localhost:8443", "https://localhost:8000",
             "http://localhost:8000")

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
        102: "That template is of a kind this service does not read.",
        103: "That template cannot be read.",
        104: "That template cannot be read.",
        105: "No usable detail in that image. Wipe the sensor and the finger, then scan again.",
        106: "The two prints did not match.",
        1000: "The till is out of memory.",
        2000: "Something went wrong inside the SecuGen service. Restart it.",
        3000: "Something went wrong inside the SecuGen service. Restart it.",
        4000: "The reader was asked for something it did not understand.",
        6000: "The SecuGen service could not read its own certificate. Reinstall it.",
        10001: "The SecuGen licence on this till is not valid.",
        10002: "The SecuGen licence does not cover this till.",
        # Their manual calls 10003 "License expired"; their service also
        # answers it for a key it cannot decode, which is what a mistyped one
        # looks like.
        10003: "The SecuGen licence on this till was refused — it has expired, or it was pasted wrong.",
        # Ours to fix, not the pharmacy's: their service refuses a call that
        # carries no Origin header, and a browser is the only caller that sends
        # one for free.
        10004: "This till asked SecuGen's service without an origin, which it refuses. Update RX5000.",
    }

    def __init__(self):
        # One port where somebody has named one, the search otherwise. `base`
        # is wherever the service was last found, so the second call onwards
        # costs one request.
        named = os.getenv("BIOMETRIC_SECUGEN_URL", "").rstrip("/")
        if named:
            self.bases = [named]
        else:
            # What the machine itself says first, then the documented ports.
            self.bases = list(dict.fromkeys(self._written_down()
                                            + list(self.PORTS)))
        self.base = self.bases[0]
        # (when, what) of the last status, see `status`.
        self._remembered: tuple[float, dict] | None = None
        self.licence = os.getenv("BIOMETRIC_LICENSE", "")
        self.template_format = os.getenv("BIOMETRIC_TEMPLATE_FORMAT", "ISO").upper()
        # Reported to the claim in NH263's vocabulary, not SecuGen's, because
        # the claim is where this string ends up.
        self.standard = self.STANDARDS.get(self.template_format, self.template_format)
        self.fake_detection = os.getenv("BIOMETRIC_FAKE_DETECTION", "0")
        self.device_id = os.getenv("BIOMETRIC_DEVICE_ID", "")

    # Where their installer says the service is, which is the one statement of
    # it on the machine. SecuGen register no Windows service: they put a
    # program in the Run key so it starts at logon, and the command names the
    # port - "sgibiosrv.exe -s -p:8443". The documented ports are tried anyway;
    # this is what makes a till whose service was moved work with nothing set.
    RUN_KEYS = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
                r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run")

    @classmethod
    def _written_down(cls) -> list:
        if winreg is None:
            return []
        for path in cls.RUN_KEYS:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                    command = str(winreg.QueryValueEx(key, "SgiBioSrv")[0])
            except OSError:
                continue
            port = cls._port_in(command)
            if port:
                return [f"https://localhost:{port}"]
        return []

    @staticmethod
    def _port_in(command: str) -> str:
        """The port out of a Run command, or "" if it names none.

        Their own flag and not any number on the line: the path to the program
        has digits in it on plenty of machines, and a guessed port is worse
        than no guess - it is a port this would then try first for ever.
        """
        _, flag, rest = command.partition("-p:")
        if not flag:
            return ""
        digits = ""
        for ch in rest:
            if not ch.isdigit():
                break
            digits += ch
        return digits if digits and 0 < int(digits) < 65536 else ""

    # -- the wire ---------------------------------------------------------

    def _post(self, route: str, fields: dict, timeout: float) -> dict:
        """Their service, at whichever of `bases` has it.

        Raises `OSError` when none of them does, naming what was tried: the
        caller turns that into the sentence a counter reads.
        """
        body = urllib.parse.urlencode(fields).encode()
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        tried = []
        for base in [self.base] + [b for b in self.bases if b != self.base]:
            req = urllib.request.Request(
                f"{base}/{route}", data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded",
                         # NOT OPTIONAL: no Origin, no scan. Their licence is
                         # per domain, so the service answers 10004 and never
                         # looks at the sensor. localhost is the domain their
                         # own default licence covers.
                         "Origin": "https://localhost"})
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as res:
                    answer = json.loads(res.read().decode() or "{}")
            except Exception as exc:  # nothing there, or not their service
                tried.append(f"{base} ({exc})")
                continue
            # Every answer of theirs carries one, refusals included, so this is
            # what "SgiBioSrv is on this port" looks like. 8000 is a popular
            # port and a till may well have something else on it.
            if "ErrorCode" not in answer:
                tried.append(f"{base} (not SecuGen's service)")
                continue
            self.base = base
            return answer
        raise OSError("; ".join(tried) or "no port to try")

    def _said(self, code: int, fallback: str) -> str:
        return self.SAYS.get(code, f"{fallback} (SecuGen code {code})")

    # -- what the agent asks for ------------------------------------------

    def status(self) -> dict:
        """Ask the service for a reader without asking anybody for a finger.

        A zero-millisecond capture returns at once: either their "no finger
        before the timeout", which means the sensor is there and waiting, or
        the reason there is no sensor.

        BRIEFLY REMEMBERED, AND IT HAS TO BE. "At once" is two and a quarter
        seconds when nothing is plugged in, because their service goes and
        enumerates the USB bus before it answers. The browser gives the whole
        of `/status` 1.2 seconds - printers, drawer, terminal and reader - and
        anything slower reads as no agent at all, so a till with the reader
        unplugged lost its printers too. Three seconds is long enough to
        coalesce the several probes one page load makes and short enough that
        plugging a reader in and looking again shows it.
        """
        fresh = self._remembered
        if fresh and (time.monotonic() - fresh[0]) < 3.0:
            return dict(fresh[1])
        out = self._ask()
        self._remembered = (time.monotonic(), dict(out))
        return out

    def _ask(self) -> dict:
        out = {"driver": self.name, "format": self.standard,
               "enrolment_captures": self.enrolment_captures,
               "licensed": bool(self.licence)}
        try:
            data = self._post("SGIFPCapture", self._fields(timeout_ms=1), timeout=8)
        except Exception as exc:  # their service not installed, or not running
            log.info("secugen service unreachable: %s", exc)
            # The same sentence the installed till says, because a pharmacy
            # reading it out over the telephone should not get two of them.
            # The scheme is ours to worry about and not a counter's: http and
            # https on one port are one place to a pharmacy, so the list is
            # the ports, said once each.
            where = dict.fromkeys(b.split("//")[-1] for b in self.bases)
            out.update(ready=False, message=(
                "Nothing answered on this till at " + ", ".join(where)
                + ". SecuGen's service (SgiBioSrv) is not running on this "
                  "machine."))
            return out
        code = int(data.get("ErrorCode") or 0)
        # Where it was found, for the screen that has to say so.
        out["url"] = self.base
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
            # NO WSQ. Their service returns a plain bitmap of the impression
            # whatever this is set to, and the counter shows that for a second
            # so somebody can see the glass read a print rather than a smudge.
            # The WSQ is the other thing: the compressed format enrolment
            # registers are built from, worth stealing and of no use here.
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
        # A capture is better evidence than the remembered status, in either
        # direction: a print proves the reader is there, and a refusal names a
        # fault the next `/status` should not paper over for three seconds.
        self._remembered = None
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
            # THE IMPRESSION AS A PICTURE, for the dialog to show while it
            # closes. Handed to the browser and kept by nobody: it is not
            # logged here, it is stripped before the print goes to a claim,
            # and there is no column for one anywhere in this product.
            "image": (f"data:image/bmp;base64,{data['BMPBase64']}"
                      if data.get("BMPBase64") else ""),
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
