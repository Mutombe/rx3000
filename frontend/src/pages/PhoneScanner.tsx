/** A phone, borrowed as a barcode scanner for one counter.
 *
 *  A pharmacy that has not bought a scanner for every station still has a
 *  camera in everybody's pocket. This is that camera, pointed at a counter.
 *
 *  PUBLIC, AND DELIBERATELY SO
 *
 *  Nobody signs in here. The pairing code shown on the counter's screen IS the
 *  credential: single use, three minutes, and worth nothing once claimed. A
 *  member of staff who had to type their password into a phone at a counter,
 *  in front of a queue, would type it where somebody can watch — which is a
 *  worse trade than a code that expires in three minutes.
 *
 *  WHAT THIS SCREEN NEVER SHOWS
 *
 *  What it scanned. It sends a string and is told "sent". It does not learn
 *  the patient, the medicine or the script, and its token opens nothing else.
 *  That is the whole design: this phone can put a code onto one screen a
 *  pharmacist is looking at, and read nothing.
 *
 *  So the screen says how many it has sent and what the last one looked like,
 *  because a person needs to know a scan registered — and nothing else.
 *
 *  THREE WAYS IN, AND THE FIRST ONE NEVER REACHES THIS SCREEN'S CAMERA
 *
 *  The counter draws its pairing code as a QR of a LINK to this page carrying
 *  that code. So the ordinary route is the phone's OWN camera app: point it at
 *  the counter, open what it offers, and this page claims the pairing as it
 *  loads. Nobody finds this page first, and nobody types anything.
 *
 *  That matters because of the step it removes. This page's own viewfinder
 *  could always read a pairing code, and that was no help to somebody who was
 *  not on this page yet — they had to find it, from a phone, at a counter,
 *  before the camera was worth anything.
 *
 *  The other two remain, because the first one has conditions. A phone whose
 *  camera app will not open links, a counter on an address the phone cannot
 *  reach, a cracked lens: for those, this page still reads a pairing code
 *  through its own viewfinder, and still takes the six characters typed.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, apiBase, errorText } from "../api";
import { Camera, Check, Copy, Keyboard, PaperPlaneTilt, Prohibit, Warning } from "@phosphor-icons/react";
import { ScanCamera, beep, cameraSupported } from "../components/Scanner";
import { readStored, writeStored } from "../storage";
import { OneScan, PAIRING_SHAPE, notAPairingCode } from "../utils/oneScan";

/** This phone's own client.
 *
 *  Not the shared `api`, and not because of laziness. Every other caller in
 *  this application is a signed-in member of staff whose token the shared
 *  client attaches; this one is nobody, holding a pairing token that goes in
 *  a header of its own, calling three endpoints. Widening the shared client
 *  with a headers argument for a single unauthenticated page would put that
 *  argument in front of every other caller forever.
 */
async function ask<T>(path: string, body?: unknown, token?: string): Promise<T> {
  const r = await fetch(apiBase + path, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(token ? { "X-Scanner": token } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const said = await r.json().catch(() => ({}));
  if (!r.ok) {
    // An ApiError, not a plain Error, and that difference was the whole bug.
    //
    // `errorText` unwraps ApiError and Refused and nothing else, so a plain
    // Error fell through to the caller's fallback. The server computes a
    // sentence saying exactly what is wrong — "That code is not one this
    // pharmacy is showing", "That code has expired. Ask the counter for a new
    // one" — and every one of them was replaced, on the screen of the person
    // standing there holding the phone, by "That code could not be used."
    //
    // Software that works out what went wrong and then says something vaguer
    // is worse than software that never worked it out.
    const spoken = said?.detail?.message
      ?? (typeof said?.detail === "string" ? said.detail : "");
    const err = new ApiError(r.status, spoken || "That did not work.");
    (err as ApiError & { detail?: unknown }).detail = said?.detail;
    throw err;
  }
  return said as T;
}

/** Send a photograph up, with the pairing token and nothing else.
 *
 *  Its own function rather than a branch inside `ask`, because a multipart
 *  body and a JSON body share nothing but the header: no `Content-Type` is
 *  set here on purpose, since the browser has to add the multipart boundary
 *  itself and setting the type by hand produces a request the server cannot
 *  parse and cannot explain.
 */
async function upload<T>(path: string, shot: Blob, token: string): Promise<T> {
  const form = new FormData();
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "");
  form.append("image", shot, `script-${stamp}.jpg`);
  const r = await fetch(apiBase + path, {
    method: "POST",
    headers: token ? { "X-Scanner": token } : {},
    body: form,
  });
  const said = await r.json().catch(() => ({}));
  if (!r.ok) {
    const spoken = said?.detail?.message
      ?? (typeof said?.detail === "string" ? said.detail : "");
    throw new ApiError(r.status, spoken || "That photograph did not reach the "
                                          + "counter.");
  }
  return said as T;
}

/** The pairing, kept so a phone that locks its screen comes back to work. */
const HELD = "scanner_pairing";

/** A pairing code handed over in the address, or "".
 *
 *  WHY THE CODE TRAVELS IN A QUERY AND NOT A PATH SEGMENT
 *
 *  `/scanner/K7M2PQ` is the tidier address and it is the one that breaks. The
 *  marketing site answers any path it does not recognise with a permanent
 *  redirect to /index.html, and a code in the path is by definition a path
 *  nobody declared; `/scanner/` is a directory that has always answered 200.
 *  The whole history is in `ScannerChip.tsx` and it cost a day. A query string
 *  is carried through by every host, every redirect and every rewrite rule
 *  there is, which on the one address this product reads out loud to somebody
 *  holding a phone is worth more than a tidy path.
 *
 *  A pairing code is not personal data and this is the one place a URL
 *  parameter is the right home for a credential: it is single use, it is
 *  worthless the moment it is claimed, it is rotated every half minute while
 *  it is on screen, and it buys a token that can post a string and read
 *  nothing. It is also removed from the address bar immediately below, so it
 *  does not sit in history to be shared or reloaded.
 */
function invitation(): string {
  try {
    return (new URLSearchParams(window.location.search).get("pair") || "")
      .trim().toUpperCase();
  } catch {
    return "";
  }
}

// The pairing code's shape and the one box one scan rule both live in
// utils/oneScan.ts now, which the app's scanner shares. See that file: the
// window this used to send on was a clock rather than the lens.

interface Pairing {
  token: string; station: string; id: number;
  /** Whether this deployment can read a photograph at all.
   *
   *  Decided by the server, not here, because it depends on a Google
   *  credential this phone knows nothing about. Absent on a pairing stored by
   *  an older version of this page, which is why every read of it treats
   *  undefined as no: a shutter that is offered and then refuses is worse
   *  than one that was never there, and the person holding the phone has the
   *  patient's paper in their hand while they find out.
   */
  can_capture?: boolean;
}

/** One scan this phone has taken, and what became of it. */
interface Shot {
  code: string;
  /** The symbology the camera read it from, where it reported one. */
  format: string;
  at: number;
  state: "sent" | "failed";
  why?: string;
}

/** The decoder's format names, said the way the label says them.
 *
 *  It reports `code_128` and `ean_13`. A dispenser reading a screen at the
 *  shelf should see the name printed in every pharmacy catalogue, not an
 *  enum.
 */
const SYMBOL_NAMES: Record<string, string> = {
  code_128: "Code 128",
  code_39: "Code 39",
  code_93: "Code 93",
  codabar: "Codabar",
  ean_13: "EAN-13",
  ean_8: "EAN-8",
  upc_a: "UPC-A",
  upc_e: "UPC-E",
  itf: "ITF",
  qr_code: "QR",
  data_matrix: "Data Matrix",
  aztec: "Aztec",
  pdf417: "PDF417",
};

function symbolName(raw: string): string {
  if (!raw) return "";
  return SYMBOL_NAMES[raw] ?? raw.replace(/_/g, " ").toUpperCase();
}

export default function PhoneScanner() {
  const [pairing, setPairing] = useState<Pairing | null>(() => {
    try {
      const raw = readStored(HELD);
      return raw ? (JSON.parse(raw) as Pairing) : null;
    } catch { return null; }
  });
  /** What this phone has sent this session, newest first.
   *
   *  A running total alone answers "did that count" and nothing else. When a
   *  scan goes astray — a torn label read as the wrong digits, a pack scanned
   *  twice, a pairing that lapsed mid-shift — the question is always "what did
   *  it actually send", and a number cannot answer it. So each one is kept
   *  with what it read, what symbol it read it from, and whether it arrived.
   *
   *  Kept in memory only, and deliberately. These are script numbers and pack
   *  codes; writing a patient's prescription number into a file on somebody's
   *  own phone is a leak with no upside, because the counter already has every
   *  one of them and is where they belong.
   */
  const [shots, setShots] = useState<Shot[]>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  /** The code somebody read off the counter screen and typed. */
  const [typed, setTyped] = useState("");
  /** Which code was last copied, so the button can confirm it. */
  const [copied, setCopied] = useState("");
  /** Whether the viewfinder is up. `ScanCamera` is a full screen sheet with
   *  its own Done button, so closing it has to land somewhere rather than
   *  unpairing: an accidental tap should not cost somebody the pairing and a
   *  walk back to the counter. */
  const [scanning, setScanning] = useState(true);
  /** Which camera the phone is being, because they are not the same job.
   *
   *  "scan" reads a code off a pack and fires the instant it sees one.
   *  "capture" photographs a prescription when somebody presses the shutter.
   *  A decoder that fires on its own would be actively wrong while somebody
   *  is lining a page up - a script with a repeat barcode printed on it would
   *  send that code to the counter the moment it came into frame - so the two
   *  modes are exclusive rather than one camera doing both.
   */
  const [mode, setMode] = useState<"scan" | "capture">("scan");
  /** A photograph taken and not yet sent. Held so it can be looked at and
   *  retaken: a blurred script is worse than no script, because it arrives at
   *  the counter looking like an answer. */
  const [held, setHeld] = useState<{ shot: Blob; url: string } | null>(null);
  /** How many scripts this phone has sent this session, for the same reason
   *  the scan count exists: somebody needs to know it registered. */
  const [scripts, setScripts] = useState(0);
  const [sending, setSending] = useState(false);
  /** One box, moved past the lens, is one scan. See utils/oneScan.ts: this
   *  was a 2.5 second window, which sent a pack held still four times and
   *  swallowed the second of two identical boxes. */
  const boxes = useRef(new OneScan());

  const forget = useCallback(() => {
    writeStored(HELD, null);
    setPairing(null);
    setShots([]);
    boxes.current.clear();
  }, []);

  /** A code the address arrived with, from a camera that read the symbol. */
  const invited = useRef(invitation());

  // Check the pairing is still live when the page opens. A phone left in a
  // pocket overnight should say so rather than swallowing scans.
  useEffect(() => {
    // SKIPPED WHEN THE ADDRESS CARRIES A CODE, AND IT HAD TO BE.
    //
    // This effect and the one below both run on mount, and this one ends in
    // `forget()`. A phone arriving on a link while holding yesterday's dead
    // pairing would race: the invitation claims a good one, this says the old
    // one is dead and throws the new one away, and the person is looking at
    // "point this at the counter" having just done exactly that. Nothing is
    // lost by skipping it — a pairing claimed one second ago does not need
    // asking after.
    if (invited.current) return;
    if (!pairing) return;
    ask<{ status: string; station: string; can_capture?: boolean }>(
        "/api/scanner/paired", undefined, pairing.token)
      .then((said) => {
        if (said.status !== "live") { forget(); return; }
        // Picked up here rather than only at pairing, so a phone already
        // paired when the credential was installed gains the shutter on its
        // next wake instead of needing a walk back to the counter.
        setPairing((was) => (was && !!was.can_capture !== !!said.can_capture
          ? { ...was, can_capture: !!said.can_capture } : was));
      })
      .catch(() => forget());
  }, [pairing?.token, forget]);

  // PAIRED BY ARRIVING, WHICH IS THE WHOLE FEATURE.
  //
  // Somebody pointed a camera at the counter and opened what it offered. They
  // have already done the only action this asks of anybody, so nothing here
  // waits for a tap, and a pairing already held is replaced rather than kept:
  // the address names a counter, that is an instruction, and it is a later one
  // than whatever is in storage.
  useEffect(() => {
    const code = invited.current;
    if (!code) return;
    // OUT OF THE ADDRESS BAR BEFORE IT IS USED.
    //
    // A code left in the address is a code that gets reloaded, bookmarked and
    // forwarded, and every one of those is a refusal in front of somebody who
    // did nothing wrong — the code is single use, so the second attempt always
    // fails. Replaced rather than pushed, so Back does not return to it.
    try {
      window.history.replaceState({}, "", window.location.pathname);
    } catch { /* an address bar that cannot be rewritten is not a reason to
                 refuse the pairing */ }
    void claim(code);
    // Once, on arrival. `claim` is hoisted and reads the current state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function claim(code: string) {
    // IS THIS EVEN A PAIRING CODE?
    //
    // The camera reads thirteen symbologies and fires on whatever it sees
    // first. Point this screen at a dispensing label — the obvious thing to
    // do, since scanning labels is what the phone is FOR — and it read the Rx
    // number off it, posted that to the server as a pairing code, and came
    // back with a refusal that explained nothing.
    //
    // A pairing code is six characters from a known alphabet. Anything else
    // is not a failed pairing, it is somebody scanning the right thing at the
    // wrong moment, and it deserves to be told which.
    const seen = code.trim().toUpperCase();
    if (!PAIRING_SHAPE.test(seen)) {
      // ONCE, not on every frame. The camera offers this again twenty times a
      // second for as long as the label is in shot, and buzzing each one is a
      // device that vibrates without stopping.
      if (boxes.current.refusedFor(seen)) return;
      if (!boxes.current.offer(seen)) return;
      boxes.current.refuse(seen, "not a pairing code");
      setProblem(notAPairingCode(seen));
      if (navigator.vibrate) navigator.vibrate([90, 70, 90]);
      return;
    }
    if (boxes.current.refusedFor(seen)) return;
    setBusy(true);
    setProblem("");
    try {
      const said = await ask<{ token: string; station: string; id: number;
                               can_capture?: boolean; message: string }>(
        "/api/scanner/claim",
        { code, device: navigator.userAgent.slice(0, 80) });
      const held = { token: said.token, station: said.station, id: said.id,
                     can_capture: !!said.can_capture };
      writeStored(HELD, JSON.stringify(held));
      setPairing(held);
      if (navigator.vibrate) navigator.vibrate([40, 60, 40]);
    } catch (e) {
      setProblem(errorText(e, "That code could not be used."));
    } finally {
      setBusy(false);
    }
  }

  async function send(code: string, format = "") {
    if (!pairing) return;
    const now = Date.now();
    if (!boxes.current.offer(code, now)) return;

    setProblem("");
    try {
      await ask("/api/scanner/scan", { code }, pairing.token);
      setShots((all) =>
        [{ code, format, at: now, state: "sent" as const }, ...all].slice(0, 50));
    } catch (e) {
      const said = errorText(e, "That scan did not reach the counter.");
      setProblem(said);
      // Kept in the list as a failure rather than dropped. A scan that
      // vanished silently is the thing this whole screen exists to prevent,
      // and "it said it sent forty and the counter has thirty-nine" is not a
      // conversation anybody can have without a list.
      setShots((all) =>
        [{ code, format, at: now, state: "failed" as const, why: said }, ...all].slice(0, 50));
      // A double buzz and a low tone: the operator is looking at the goods,
      // not at the screen, and needs to know this one did not count.
      if (navigator.vibrate) navigator.vibrate([70, 60, 70]);
      beep(false);
      // The pairing is the only thing that can be wrong in a way the person
      // holding the phone can fix, so it is said plainly rather than left as
      // a failed scan they will repeat.
      if (/paired/i.test(said)) forget();
    }
  }

  /** Let go of a photograph, revoking the preview's own object URL.
   *
   *  Not housekeeping for its own sake: each of these holds a few hundred
   *  kilobytes of image alive, and a phone used all morning at a counter
   *  takes thirty of them.
   */
  const release = useCallback(() => {
    setHeld((was) => {
      if (was) { try { URL.revokeObjectURL(was.url); } catch { /* gone */ } }
      return null;
    });
  }, []);

  /** Send the photograph being held, and say what the counter will do next.
   *
   *  THE ANSWER CARRIES NOTHING ABOUT THE SCRIPT, AND THAT IS THE DESIGN.
   *
   *  The server replies "sent". Not the patient it matched, not the medicines
   *  it read, not the words off the paper. This phone is an input device
   *  holding a three-minute pairing token, and a phone left on a counter must
   *  not be a way to read a patient's prescription. So the only thing shown
   *  here is that it arrived, and the counter screen is where the reading
   *  appears.
   */
  async function sendScript() {
    if (!pairing || !held || sending) return;
    setSending(true);
    setProblem("");
    try {
      await upload("/api/scanner/capture", held.shot, pairing.token);
      setScripts((n) => n + 1);
      release();
      if (navigator.vibrate) navigator.vibrate([40, 60, 40]);
    } catch (e) {
      const said = errorText(e, "That photograph did not reach the counter.");
      setProblem(said);
      if (navigator.vibrate) navigator.vibrate([70, 60, 70]);
      // The photograph is deliberately KEPT on a failure. Throwing it away
      // would mean asking somebody to photograph a piece of paper a patient
      // may already have taken back.
      if (/paired/i.test(said)) forget();
    } finally {
      setSending(false);
    }
  }

  /** Copy a code out, for the one case where somebody has to read it to a
   *  colleague or paste it into a message. */
  async function copy(code: string) {
    try {
      await navigator.clipboard?.writeText(code);
      setCopied(code);
      window.setTimeout(() => setCopied((c) => (c === code ? "" : c)), 1400);
    } catch {
      // Clipboard access is refused on some phones inside an iframe. The code
      // is on screen and can be read; nothing is lost worth interrupting for.
    }
  }

  if (!cameraSupported()) {
    return (
      <div className="ph-wrap">
        <div className="ph-card">
          <h1>This phone cannot be used as a scanner</h1>
          <p className="muted" data-said>
            The camera is not available to this browser. On a phone that
            usually means the page is not on a secure connection, or the
            browser was refused access to the camera.
          </p>
        </div>
      </div>
    );
  }

  if (!pairing) {
    return (
      <ScanCamera
        continuous
        title="Point this at the counter"
        onScan={(code) => { if (!busy) void claim(code); }}
        onClose={() => { /* there is nothing to close back to */ }}
      >
        {/* ARRIVING ON A LINK IS A DIFFERENT SITUATION, SO IT IS TOLD A
            DIFFERENT THING.

            Somebody who followed the symbol with their phone's own camera has
            already done the one action this asks for. Showing them the
            instructions for doing it reads as having failed, at the exact
            moment it is working. They get "pairing this phone" and, a beat
            later, the counter's name.

            If it does fail — a code claimed by another phone, a code older
            than its grace window — `problem` says which, and the camera below
            is open and pointed at the counter already, which is the thing to
            do next. */}
        <p className="ph-say">
          {busy && invited.current
            ? <>Pairing this phone to the counter…</>
            : <>
                On the counter screen press <b>Use a phone as a scanner</b>.
                Point this at the code it shows and this phone becomes a
                scanner for that station.
              </>}
        </p>
        {problem && <p className="alert error">{problem}</p>}

        {/* TYPING IT IN, BECAUSE A CAMERA IS NOT ALWAYS THE ANSWER.
            The counter shows the six characters under the symbol and this
            page had no way to use them: a glossy monitor, a cracked lens or a
            dim shop left somebody with a code they could read perfectly well
            and no way in. Six characters is a few seconds of typing. */}
        <form className="ph-typed" onSubmit={(e) => {
          e.preventDefault();
          if (!busy && typed.trim()) void claim(typed);
        }}>
          <label htmlFor="ph-typed-code">or type the six characters</label>
          <div className="ph-typed-row">
            <input id="ph-typed-code" value={typed} inputMode="text"
                   autoCapitalize="characters" autoCorrect="off"
                   spellCheck={false} maxLength={6} placeholder="A2C4EF"
                   onChange={(e) => setTyped(e.target.value.toUpperCase())} />
            <button type="submit" className="btn primary"
                    disabled={busy || typed.trim().length < 6}>
              {busy ? "Pairing…" : "Pair"}
            </button>
          </div>
        </form>
      </ScanCamera>
    );
  }

  const sent = shots.filter((s) => s.state === "sent").length;

  /** What it sent, and what became of each one.
   *
   *  The count stays the headline because that is what somebody glances at
   *  between packs. The list is underneath for the moment the count and the
   *  counter disagree.
   *
   *  What is deliberately NOT here: what the code meant. The counter knows
   *  that it is Mrs Chirenje's amoxicillin; this phone does not need to, and
   *  a phone that displays patients' medicines is a phone that shows them to
   *  whoever is standing next to it.
   */
  const tally = (
    <>
      <div className="ph-count">
        <span className="ph-count-n">{sent}</span>
        <span>
          scan{sent === 1 ? "" : "s"} sent to {pairing.station || "the counter"}
        </span>
      </div>

      {problem && <p className="alert error ph-problem">{problem}</p>}

      {shots.length > 0 && (
        <ul className="ph-shots">
          {shots.slice(0, 8).map((s) => (
            <li key={`${s.at}-${s.code}`}
                className={s.state === "failed" ? "is-failed" : undefined}>
              <span className="ph-shot-mark" aria-hidden="true">
                {s.state === "sent"
                  ? <Check size={18} weight="bold" />
                  : <Warning size={18} weight="fill" />}
              </span>
              <span className="ph-shot-body">
                <span className="ph-shot-code mono">{s.code}</span>
                <span className="ph-shot-meta">
                  {s.format && <span className="ph-chip">{symbolName(s.format)}</span>}
                  {s.state === "failed"
                    ? <span className="ph-shot-why">{s.why}</span>
                    : <span className="ph-shot-why">
                        {new Date(s.at).toLocaleTimeString([], {
                          hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                      </span>}
                </span>
              </span>
              <button type="button" className="ph-shot-copy"
                      onClick={() => void copy(s.code)}
                      aria-label={`Copy ${s.code}`}>
                {copied === s.code
                  ? <Check size={18} weight="bold" />
                  : <Copy size={18} />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  );

  /** Switching between reading a pack and photographing a page.
   *
   *  Two taps away from each other and never both at once. Put under the
   *  lens rather than in the header because it is a thing somebody does
   *  mid-task - a patient hands over a script, then three boxes come off the
   *  shelf - and the header is where Done lives, which is the tap that must
   *  not be hit by accident.
   */
  const modeSwitch = !pairing.can_capture ? null : (
    <div className="ph-modes" role="group" aria-label="What this camera is for">
      <button type="button"
              className={"btn " + (mode === "scan" ? "primary" : "secondary")}
              aria-pressed={mode === "scan"}
              onClick={() => { release(); setMode("scan"); }}>
        Scan a pack
      </button>
      <button type="button"
              className={"btn " + (mode === "capture" ? "primary" : "secondary")}
              aria-pressed={mode === "capture"}
              onClick={() => setMode("capture")}>
        <Camera size={14} weight="bold" /> Photograph a script
      </button>
    </div>
  );

  if (scanning && mode === "capture" && pairing.can_capture) {
    return (
      <ScanCamera
        continuous={false}
        title={`Photographing for ${pairing.station || "the counter"}`}
        // The decoder is deliberately inert here. See `mode` above: a script
        // with a repeat barcode on it would otherwise send that code to the
        // counter while somebody was still lining the page up.
        onScan={() => { /* not reading codes in this mode */ }}
        onStill={(shot) => {
          release();
          setProblem("");
          setHeld({ shot, url: URL.createObjectURL(shot) });
        }}
        stillLabel="Capture"
        onClose={() => setScanning(false)}
      >
        {/* WHAT WAS TAKEN, BEFORE IT IS SENT.
            A photograph of a prescription arrives at the counter looking like
            an answer, and a blurred one is worse than none at all - somebody
            will squint at it and type what they think it says. So it is shown
            back at the size of the screen, with a retake beside the send. */}
        {held ? (
          <div className="ph-shot">
            <img src={held.url} alt="The script just photographed" />
            <p className="ph-say">
              Can you read every line of this? If not, take it again.
            </p>
            {problem && <p className="alert error ph-problem">{problem}</p>}
            <div className="ph-shot-acts">
              <button type="button" className="btn secondary"
                      onClick={release} disabled={sending}>
                Take it again
              </button>
              <button type="button" className="btn primary"
                      onClick={() => void sendScript()} disabled={sending}>
                <PaperPlaneTilt size={14} weight="bold" />{" "}
                {sending ? "Sending…" : "Send to the counter"}
              </button>
            </div>
          </div>
        ) : (
          <>
            <p className="ph-say">
              Lay the script flat and fill the frame with it, then press
              Capture. {scripts > 0 && (
                <>{scripts} script{scripts === 1 ? "" : "s"} sent so far.</>
              )}
            </p>
            {problem && <p className="alert error ph-problem">{problem}</p>}
            {modeSwitch}
          </>
        )}
      </ScanCamera>
    );
  }

  if (scanning) {
    return (
      <ScanCamera
        continuous
        title={`Scanning for ${pairing.station || "the counter"}`}
        onScan={(code, format) => void send(code, format)}
        onClose={() => setScanning(false)}
      >
        {tally}
        {modeSwitch}
        {/* A LABEL THE CAMERA WILL NOT READ.
            Torn, creased, under shrink wrap, or printed by a ribbon that ran
            out half way: a pharmacy is full of barcodes that no longer scan,
            and the number under the bars is always still legible. Without
            this the only way past one was to walk it to the counter. */}
        <form className="ph-typed ph-typed-inline" onSubmit={(e) => {
          e.preventDefault();
          const value = typed.trim();
          if (!value) return;
          setTyped("");
          void send(value, "");
        }}>
          <label htmlFor="ph-by-hand">
            <Keyboard size={16} /> or type the number under the bars
          </label>
          <div className="ph-typed-row">
            <input id="ph-by-hand" value={typed} inputMode="text"
                   autoCapitalize="characters" autoCorrect="off"
                   spellCheck={false} placeholder="e.g. RX260900015"
                   onChange={(e) => setTyped(e.target.value.toUpperCase())} />
            <button type="submit" className="btn primary"
                    disabled={!typed.trim()}><PaperPlaneTilt size={14} weight="bold" /> 
              Send
            </button>
          </div>
        </form>
      </ScanCamera>
    );
  }

  return (
    <div className="ph-wrap">
      <div className="ph-card">
        <div className="ph-head">
          <div>
            <span className="ph-live">Paired to</span>
            <h1>{pairing.station || "the counter"}</h1>
          </div>
        </div>
        {tally}
        {pairing.can_capture ? (
          <div className="ph-modes">
            <button type="button" className="btn primary"
                    onClick={() => { setMode("scan"); setScanning(true); }}>
              Scan a pack
            </button>
            <button type="button" className="btn secondary"
                    onClick={() => { setMode("capture"); setScanning(true); }}>
              <Camera size={14} weight="bold" /> Photograph a script
            </button>
          </div>
        ) : (
          <button type="button" className="btn secondary"
                  onClick={() => { setMode("scan"); setScanning(true); }}>
            Scan
          </button>
        )}
        {/* Below the one they want, because unpairing means walking back to
            the counter for a new code. */}
        <button type="button" className="btn secondary" onClick={forget}><Prohibit size={14} weight="bold" /> 
          Stop using this phone as a scanner
        </button>
      </div>
    </div>
  );
}
