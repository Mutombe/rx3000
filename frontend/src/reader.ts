/** The fingerprint reader at this counter, however this build can reach it.
 *
 *  TWO WAYS TO THE SAME SENSOR, AND ONLY ONE OF THEM EXISTS ON A REAL TILL.
 *
 *  SecuGen's own Windows service owns the reader and offers it at
 *  `https://localhost:8000/SGIFPCapture`. Two things in this product can make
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
 *  The page cannot make the call itself. Their certificate is issued to
 *  `localhost` and signed by nobody, so a browser refuses the connection until
 *  somebody clicks through a warning page - which is why SecuGen's own demo
 *  works in Edge, where that was clicked once, and nothing worked in ours.
 *
 *  So: the shell where there is one, the agent otherwise, and the rest of the
 *  product asks this module rather than either of them.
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

/** Where SecuGen's service answers. Their manual's default, and it moves only
 *  where somebody has reconfigured their service. */
const DEFAULT_URL = "https://localhost:8000";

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
  105: "No usable detail in that image. Wipe the sensor and the finger, then scan again.",
  1000: "The till is out of memory.",
  4000: "The reader was asked for something it did not understand.",
  10001: "The SecuGen licence on this till is not valid.",
  10002: "The SecuGen licence does not cover this till.",
  10003: "The SecuGen licence has expired.",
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

export function readerUrl(): string {
  return readStored("reader_url") || DEFAULT_URL;
}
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
}

/** Their form fields, as the agent's driver sends them. */
function fields(timeoutMs: number): string {
  const form = new URLSearchParams({
    Timeout: String(Math.max(1, Math.round(timeoutMs))),
    TemplateFormat: readerFormat(),
    // Off: a high level refuses real fingers on dry hands, and a dispensary
    // sees plenty of those.
    FakeDetection: "0",
    // No image comes back with the template. A picture of a fingertip is the
    // one thing here worth stealing and nothing in this product shows one.
    ImageWSQRate: "0",
  });
  const licence = readerLicence();
  if (licence) form.set("Licstr", licence);
  return form.toString();
}

async function post(timeoutMs: number): Promise<any> {
  const text = await invokeShell<string>("secugen_post", {
    url: `${readerUrl()}/SGIFPCapture`,
    body: fields(timeoutMs),
    timeoutMs: Math.round(timeoutMs) + 10_000,
  });
  try {
    return JSON.parse(text || "{}");
  } catch {
    // Something other than their service is listening on that port, which is
    // worth saying plainly rather than as a JSON parse error.
    // `Said`, not `Error`: a plain Error is replaced by "that did not work"
    // the moment anything passes it through `errorText`, and this sentence is
    // the one that tells a till something other than SgiBioSrv has the port.
    throw new Said("What answered on that port is not SecuGen's service.");
  }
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
  let data: any;
  try {
    data = await post(1);
  } catch (err: any) {
    return { ...base, message: String(err?.message || err) };
  }
  const code = Number(data.ErrorCode || 0);
  if (code === 0 || code === 54) {
    return {
      ...base, ready: true,
      device_id: data.SerialNumber || null,
      model: data.Model || "SecuGen",
      message: "Reader ready",
    };
  }
  return { ...base, message: said(code, "The reader did not answer.") };
}

/** One impression, through the shell. */
async function shellCapture(finger: string, timeoutMs: number): Promise<Fingerprint> {
  let data: any;
  try {
    data = await post(timeoutMs);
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
  return {
    captured: quality >= MIN_QUALITY,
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
