/** The fingerprint reader at this counter, however this build can reach it.
 *
 *  TWO WAYS TO THE SAME SENSOR, AND ONLY ONE OF THEM EXISTS ON A REAL TILL.
 *
 *  SecuGen's own Windows service owns the reader and offers it at
 *  `https://localhost:8443/SGIFPCapture`. Two things in this product can make
 *  that call:
 *
 *    the desktop shell, through `secugen_post` (see `reader.rs`), which is
 *      what a pharmacy actually runs and needs nothing installed beyond the
 *      reader's own driver and SecuGen's service;
 *
 *    the device agent, through `/biometric/capture`, which is a separate
 *      Python program with a Python runtime behind it. It is how this was
 *      first written and it is how a browser tab still reaches a reader in
 *      development - but the installer does not ship it, so on every real till
 *      the answer to "is there a reader" was no, whatever was plugged in.
 *
 *  So: the shell where there is one, the agent otherwise, and the rest of the
 *  product asks this module rather than either of them.
 *
 *  TWO THINGS THE MANUAL DOES NOT MAKE OBVIOUS, BOTH FOUND AGAINST THE REAL
 *  SERVICE, AND BOTH OF WHICH LOOKED EXACTLY LIKE A BROKEN READER.
 *
 *  THE PORT. The manual says 8000 and adds "the port number may change
 *  depending on the way the service is configured". The service SecuGen ship
 *  today binds 8443, so a till with everything installed and the reader
 *  plugged in reported that SgiBioSrv was not running, because nothing was
 *  listening on the one port we asked. Hence `PORTS`: the ones their service
 *  is known to use, tried in turn, and the one that answers is remembered.
 *
 *  THE ORIGIN HEADER. Their licence is per domain, so the service reads the
 *  request's `Origin` and refuses the call outright - ErrorCode 10004 - when
 *  there is not one. A browser always sends it; a call made from the shell
 *  does not unless it is told to, which is why `reader.rs` sends one and why
 *  the agent's driver does too.
 *
 *  THE ERROR TABLE IS A TWIN AND IS GUARDED AS ONE.
 *
 *  `device-agent/biometric.py` holds the same numbers and the same sentences,
 *  because the agent path still exists. Two copies of a table drift the first
 *  time either is edited, so `qa/the-till-and-the-agent-read-one-reader.py`
 *  compares them and fails on any difference.
 *
 *  NOTHING HERE KEEPS A TEMPLATE. It is returned to the caller, sent with the
 *  claim that needs it, and dropped - no storage, no log, no state.
 */
import { captureFingerprint as agentCapture, probe, type Fingerprint } from "./deviceAgent";
import { Said } from "./api";
import { canPrintDirect, invokeShell } from "./shellPrinter";
import { readStored, writeStored } from "./storage";

/** Where SecuGen's service may be listening, in the order worth trying.
 *
 *  8443 is what the service they ship today binds. 8000 is what their manual
 *  calls the default, and is what older installations answer on. Nothing here
 *  is slow: all three are loopback, and a port with nothing behind it is
 *  refused instantly rather than timing out.
 *
 *  Twin of `SecuGenReader.PORTS`. Edit neither alone. */
const PORTS = [
  "https://localhost:8443", "https://localhost:8000", "http://localhost:8000",
];

/** A print below this is refused here rather than sent and rejected weeks
 *  later by the funder. The agent's own floor, in its own words. */
export const MIN_QUALITY = 60;

/** Their error numbers, in sentences a counter can act on.
 *
 *  Twin of `SecuGenReader.SAYS`. Edit neither alone. */
const SAYS: Record<number, string> = {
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
  // Their manual calls 10003 "License expired"; their service also answers it
  // for a key it cannot decode, which is what a mistyped one looks like.
  10003: "The SecuGen licence on this till was refused — it has expired, or it was pasted wrong.",
  // Ours to fix, not the pharmacy's: their service refuses a call that carries
  // no Origin header, and a browser is the only caller that sends one for free.
  10004: "This till asked SecuGen's service without an origin, which it refuses. Update RX5000.",
};

/** What SecuGen call a template format, and what NH263 call the same thing in
 *  `biometricStandard` — which is the name that ends up on the claim. */
const STANDARDS: Record<string, string> = {
  ISO: "ISO_19794_2", ANSI: "ANSI378", SG400: "SG400",
};

function said(code: number, fallback: string): string {
  return SAYS[code] ?? `${fallback} (SecuGen code ${code})`;
}

/* ---------------------------------------------------------------- settings

   Three facts about this machine, held beside the printer routes and for the
   same reason: "the reader on this till" is a property of the till, not of the
   pharmacy's data. Nothing has to be filled in - the defaults are SecuGen's
   own - so a till with the service installed works with no setting touched. */

/** The port that answered last time, or where to start looking. */
export function readerUrl(): string {
  return readStored("reader_url") || PORTS[0];
}
/** For a service somebody has moved to a port of their own. Blank forgets it
 *  and goes back to trying `PORTS`. */
export function setReaderUrl(url: string) {
  writeStored("reader_url", url.trim() || null);
}
/** SecuGen's per-machine licence. Their service captures for sixty days
 *  without one and then refuses every scan, which is the failure that looks
 *  like a broken reader two months after installation. */
export function readerLicence(): string {
  return readStored("reader_licence") || "";
}
export function setReaderLicence(key: string) {
  writeStored("reader_licence", key.trim() || null);
}
export function readerFormat(): string {
  return readStored("reader_format") || "ISO";
}

/** Which path this build has to the reader, for a screen that has to explain
 *  itself. "shell" is a real till; "agent" is a browser with the device agent
 *  running beside it. */
export type Via = "shell" | "agent";

export function via(): Via {
  return canPrintDirect() ? "shell" : "agent";
}

/** What the reader is, as far as this till can tell.
 *
 *  Shaped exactly like the agent's own `biometric` block, because every caller
 *  was written against that and the shell is the newer of the two paths. */
export interface ReaderState {
  driver: string;
  ready: boolean;
  device_id?: string | null;
  model?: string;
  message?: string;
  min_quality?: number;
  format?: string;
  licensed?: boolean;
  /** The agent's own word for "running, but nobody chose a driver". */
  configured?: boolean;
  /** Which of the two paths answered. */
  via: Via;
  /** Where SecuGen's service was found, for a screen that has to say so. */
  url?: string;
}

/** Their form fields, as the agent's driver sends them. */
function fields(timeoutMs: number): string {
  const form = new URLSearchParams({
    Timeout: String(Math.max(1, Math.round(timeoutMs))),
    TemplateFormat: readerFormat(),
    // Off: a high level refuses real fingers on dry hands, and a dispensary
    // sees plenty of those.
    FakeDetection: "0",
    // NO WSQ. Their service hands back a plain bitmap of the impression
    // whatever this is set to, and the dialog shows that for a second so the
    // person can see the glass read a print and not a smudge. The WSQ is the
    // other thing: a compressed image in the format enrolment registers are
    // built from, which is the one thing in this exchange worth stealing and
    // which nothing in this product has any use for.
    ImageWSQRate: "0",
  });
  const licence = readerLicence();
  if (licence) form.set("Licstr", licence);
  return form.toString();
}

/** What `reader.rs` answers when nothing is listening on that port at all.
 *
 *  The one machine-readable thing it returns, and it has to be: this module
 *  tries more than one port, so it must tell "there is nothing there, try the
 *  next one" apart from "the service answered and the answer was no". The
 *  sentence a counter reads is written here, where the whole list is known. */
const NO_ANSWER = "NOANSWER";

function nothingThere(err: unknown): boolean {
  return String((err as any)?.message || err).startsWith(NO_ANSWER);
}

/** Where this machine says their service is, if it says anything.
 *
 *  Asked once per call and never remembered: a reinstall of theirs can move
 *  the port, and the answer costs a registry read. An older shell does not
 *  know the command at all, which is a reason to carry on with `PORTS` and
 *  not a fault worth a sentence. */
async function writtenDown(): Promise<string[]> {
  try {
    const port = await invokeShell<number | null>("secugen_port", {});
    return port ? [`https://localhost:${port}`] : [];
  } catch {
    return [];
  }
}

/** One call to SecuGen's service at a known port.
 *
 *  `null` where something answered that is not their service - port 8000 is a
 *  popular port and a till may well have something else on it. */
async function post(base: string, timeoutMs: number): Promise<any | null> {
  const text = await invokeShell<string>("secugen_post", {
    url: `${base}/SGIFPCapture`,
    body: fields(timeoutMs),
    timeoutMs: Math.round(timeoutMs) + 10_000,
  });
  try {
    const data = JSON.parse(text || "{}");
    // Their every answer carries one, including the refusals, so this is what
    // "SgiBioSrv is on this port" looks like.
    return "ErrorCode" in data ? data : null;
  } catch {
    return null;
  }
}

/** The same call, against whichever port their service is on.
 *
 *  The one that answered is remembered, so this costs a single request on
 *  every call after the first. An answer of "no reader" or "licence refused"
 *  is still an answer: the search stops there, because the service was found,
 *  and saying which fault it is is the entire job of this module.
 */
async function reach(timeoutMs: number): Promise<{ base: string; data: any }> {
  const first = readStored("reader_url");
  const order = [...new Set([
    // The port that answered last time, then the one SecuGen's own installer
    // wrote into this machine's Run key - which is the till stating its own
    // answer rather than anybody configuring it - then the documented two.
    ...(first ? [first] : []), ...(await writtenDown()), ...PORTS,
  ])];
  const silent: string[] = [];
  const others: string[] = [];
  // The scheme is ours to worry about and not a counter's: http and https on
  // one port are one place to a pharmacy, and naming it twice reads as a fault
  // in the message rather than in the till.
  const where = (base: string) => base.replace(/^https?:\/\//, "");
  const list = (places: string[]) => [...new Set(places)].join(", ");
  for (const base of order) {
    let data: any | null;
    try {
      data = await post(base, timeoutMs);
    } catch (err) {
      // Anything but "nothing is listening there" is a fault worth reading:
      // a certificate Windows would not accept, a host that is not loopback.
      if (!nothingThere(err)) throw err;
      silent.push(where(base));
      continue;
    }
    if (!data) {
      others.push(where(base));
      continue;
    }
    if (base !== first) writeStored("reader_url", base);
    return { base, data };
  }
  // `Said`, not `Error`: a plain Error is replaced by "that did not work" the
  // moment anything passes it through `errorText`, and this sentence is the
  // one that tells a till what to go and look at.
  throw new Said(others.length
    ? `What answered at ${list(others)} is not SecuGen's service, and nothing `
      + "answered anywhere else on this till. Is SgiBioSrv running?"
    : `Nothing answered on this till at ${list(silent)}. SecuGen's service `
      + "(SgiBioSrv) is not running on this machine.");
}

/** Is there a reader, without asking anybody for a finger.
 *
 *  A one-millisecond capture comes straight back: either their "nobody put a
 *  finger on it", which means the sensor is there and waiting, or the reason
 *  there is no sensor. Same trick the agent's driver uses.
 */
async function shellStatus(): Promise<ReaderState> {
  const base: ReaderState = {
    driver: "secugen", ready: false, via: "shell",
    format: STANDARDS[readerFormat()] ?? readerFormat(),
    min_quality: MIN_QUALITY, licensed: !!readerLicence(),
  };
  let found: { base: string; data: any };
  try {
    found = await reach(1);
  } catch (err: any) {
    return { ...base, message: String(err?.message || err) };
  }
  const { data } = found;
  const code = Number(data.ErrorCode || 0);
  if (code === 0 || code === 54) {
    return {
      ...base, ready: true, url: found.base,
      device_id: data.SerialNumber || null,
      model: data.Model || "SecuGen",
      message: "Reader ready",
    };
  }
  // The service was found and said no, which is the useful half of this: its
  // own number for "nothing is plugged in" reads as that and not as a missing
  // service.
  return { ...base, url: found.base,
           message: said(code, "The reader did not answer.") };
}

/** One impression, through the shell. */
async function shellCapture(finger: string, timeoutMs: number): Promise<Fingerprint> {
  let data: any;
  try {
    data = (await reach(timeoutMs)).data;
  } catch (err: any) {
    return { captured: false, finger, message: String(err?.message || err) };
  }
  const code = Number(data.ErrorCode || 0);
  if (code) return { captured: false, finger, message: said(code, "The reader refused that scan.") };
  const template = data.TemplateBase64 || "";
  if (!template) {
    return { captured: false, finger,
             message: "The reader read a print but made no template of it." };
  }
  const quality = Number(data.ImageQuality || 0);
  // Their own key for the impression as a bitmap. Carried on a poor scan too:
  // "that is what the glass read" is most of what a person needs in order to
  // know whether to wipe the sensor or to ask for a different finger.
  const bmp = data.BMPBase64 || "";
  return {
    captured: quality >= MIN_QUALITY,
    image: bmp ? `data:image/bmp;base64,${bmp}` : undefined,
    // A poor image is reported WITHOUT its template, exactly as the agent
    // does: a scan below the floor must not be sendable by accident.
    template: quality >= MIN_QUALITY ? template : undefined,
    format: STANDARDS[readerFormat()] ?? readerFormat(),
    quality,
    finger,
    device_id: data.SerialNumber || "",
    retake: quality < MIN_QUALITY,
    message: quality >= MIN_QUALITY
      ? "Fingerprint captured"
      : `Image quality is ${quality}% — wipe the sensor and the finger, `
        + "then scan again",
  };
}

/* ------------------------------------------------------------- what to call */

/** The reader on this till, by whichever path exists.
 *
 *  `null` means there is no path at all: a browser tab with no device agent
 *  running beside it, which in development is the normal state. */
export async function readerStatus(): Promise<ReaderState | null> {
  if (via() === "shell") return shellStatus();
  const agent = await probe().catch(() => null);
  if (!agent) return null;
  const bio = agent.biometric;
  if (!bio) {
    return { driver: "none", ready: false, via: "agent",
             message: "This device agent is older than the reader. Update it." };
  }
  return { ...bio, via: "agent" };
}

/** One impression, for the claim that needs it. Nothing keeps it. */
export function takePrint(finger = "right_index", timeoutMs = 30_000): Promise<Fingerprint> {
  return via() === "shell"
    ? shellCapture(finger, timeoutMs)
    : agentCapture(finger, timeoutMs);
}
