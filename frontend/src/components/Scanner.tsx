/** Scanning, on a desktop counter and on a phone, through one interface.
 *
 *  These are not the same mechanism wearing one name. A counter scanner is a
 *  *keyboard*: it types the digits and presses Enter, faster than a person can.
 *  A phone is a *camera*: frames go to a decoder and a code falls out. Writing
 *  each screen against both would double every scanning workflow, so both are
 *  reduced here to the same event, a string arrived, and the screens above
 *  never learn which one it came from.
 *
 *  Two decisions worth stating, because both are easy to get wrong:
 *
 *  **Scanning works anywhere on the page, not only in a scan box.** A dispenser
 *  holding a pack in one hand should not have to click into a field first. The
 *  cost is that the keystrokes still land wherever the caret happens to be, so
 *  the burst detector snapshots the focused field before a burst and restores
 *  it after — otherwise a scan taken while a patient's name is half-typed would
 *  quietly corrupt it.
 *
 *  **A person typing fast is not a scan.** The test is a burst of at least six
 *  characters, terminated by Enter, whose TYPICAL gap is under 35ms. 35ms per
 *  key is around 340 words a minute sustained; scanners run at 5–15ms. The
 *  margin between the two is wide enough that neither side of the mistake
 *  happens.
 *
 *  Typical, not every gap, because every gap was too strict. One slow frame —
 *  a React re-render, a garbage collection, a busy till — stretches a single
 *  gap past the threshold, and the burst was then read as two: the code was cut
 *  in half, and half of it was left behind in whatever field the caret was in.
 *  A machine with one hiccup is still a machine, so the median decides and a
 *  single long gap is forgiven; a run where the gaps are genuinely human is
 *  still not a scan.
 */
import React, {
  useCallback, useEffect, useRef, useState,
} from "react";
import { api, errorText  } from "../api";
import * as catalogue from "../offline/catalogue";
import { useConnection } from "./Connection";
import { Camera, Check, Flashlight, Plus, X } from "@phosphor-icons/react";
import { useToast } from "./Toast";
import BusyButton from "./BusyButton";

/* ------------------------------------------------------------------ types */

export interface ScanResult {
  found: boolean;
  code: string;
  symbology: string;
  matched_on: string;
  quantity_multiplier: number;
  batch_number: string;
  expiry_date: string | null;
  serial: string;
  product: {
    id: number; name: string; category: string; schedule: number;
    strength: string; dosage_form: string; pack_size: string;
    unit_price: number; cost_price: number; barcode: string;
    nappi_code: string; quantity_on_hand: number;
  } | null;
  /** What the server recognised. A script number resolves to a prescription;
   *  everything else is a product. Declared rather than inferred from which
   *  key is populated, because "no product" and "this is a script" are
   *  different facts and a screen that confuses them opens the wrong thing. */
  kind?: "product" | "prescription";
  prescription?: {
    id: number; rx_number: string; status: string; says: string;
    may_dispense: boolean; refuse: string;
    patient_id: number | null; patient: string;
    prescriber: string; written_on: string;
    /** The highest schedule anything on it carries, so the screen opens on
     *  the route that governs the strictest line. */
    schedule: number;
    lines: {
      item_id: number; product_id: number; medicine: string;
      quantity: number; dispensed: number; outstanding: number;
      directions: string; repeats_allowed: number; repeats_used: number;
      not_dispensed: boolean;
    }[];
  } | null;
  suggestions: { id: number; name: string; barcode: string }[];
  warnings: string[];
  message?: string;
  open_batches?: {
    id: number; batch_number: string; expiry_date: string | null;
    quantity_remaining: number;
  }[];
  order_line?: {
    id: number; quantity_ordered: number; quantity_received: number;
    outstanding: number; unit_cost: number;
  };
}

export type ScanContext = "pos" | "stock" | "receive";

/* --------------------------------------------------- the wedge (desktop) */

/** How close together keystrokes must be before we believe a machine typed them. */
const MAX_GAP_MS = 35;
/** Shorter bursts are too easy to produce by hand to be worth acting on. */
const MIN_LENGTH = 6;
/** Silence longer than this ends whatever was being typed, machine or person. */
const IDLE_MS = 600;

interface WedgeOptions {
  onScan: (code: string) => void;
  /** Off while a modal owns the keyboard, or the same pack scans twice. */
  enabled?: boolean;
}

/** Put a value back into a field React is controlling.
 *
 *  Assigning `el.value` is not enough. React keeps a tracker on the node and
 *  updates it when the value is set from outside, so the `input` event that
 *  follows looks like a no-op, `onChange` never fires, the component's state
 *  still holds what the scanner typed, and the very next render puts it back on
 *  screen. The field then keeps half a barcode and nothing says why.
 *
 *  Going through the prototype's own setter leaves the tracker stale, which is
 *  what makes React believe the value really changed.
 */
function putBack(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto = el instanceof HTMLTextAreaElement
    ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  if (setter) {
    setter.call(el, value);
  } else {
    el.value = value;
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

export function useWedgeScanner({ onScan, enabled = true }: WedgeOptions) {
  // Refs throughout: a keystroke handler that re-subscribes on every character
  // would drop the burst it is in the middle of reading.
  const buffer = useRef("");
  const gaps = useRef<number[]>([]);
  const lastKey = useRef(0);
  const restore = useRef<{ el: HTMLInputElement | HTMLTextAreaElement; value: string } | null>(null);
  const handler = useRef(onScan);
  handler.current = onScan;

  useEffect(() => {
    if (!enabled) return;

    function reset() {
      buffer.current = "";
      gaps.current = [];
      restore.current = null;
    }

    /** Whether the gaps between these keystrokes read as a machine's.
     *
     *  Judged on the END of the burst, not the whole of it. Scanning into a
     *  field costs a re-render per character while React catches up, so the
     *  first half-dozen keystrokes of a real scan arrive 60–85ms apart and the
     *  rest at 15. Measured across the whole burst that reads as a fast human;
     *  measured where it has settled it is unmistakable, and a person typing
     *  does not speed up to 15ms a key half way through a barcode.
     */
    function machineTyped(): boolean {
      const seen = gaps.current;
      if (seen.length < MIN_LENGTH - 1) return false;
      const tail = seen.slice(-6);
      const sorted = [...tail].sort((a, b) => a - b);
      const median = sorted[Math.floor(sorted.length / 2)];
      // The cap keeps a genuine pause — somebody walking away mid-word — from
      // being swept up with it.
      return median <= MAX_GAP_MS && Math.max(...seen) <= IDLE_MS;
    }

    function onKeyDown(e: KeyboardEvent) {
      const now = performance.now();
      const gap = now - lastKey.current;
      lastKey.current = now;

      if (e.key === "Enter") {
        const code = buffer.current;
        // A trailing Enter only means something if a burst preceded it. Left
        // alone otherwise, so Enter still submits forms normally.
        if (code.length >= MIN_LENGTH && machineTyped()) {
          e.preventDefault();
          e.stopPropagation();
          // Put back whatever the scanner typed into an unrelated field.
          const r = restore.current;
          if (r && document.contains(r.el)) {
            putBack(r.el, r.value);
          }
          reset();
          handler.current(code);
          return;
        }
        reset();
        return;
      }

      // Printable characters only. GS (\x1d) arrives from GS1 scanners as a
      // one-character key and is part of the payload, not a control press.
      if (e.key.length !== 1) return;

      if (gap > IDLE_MS || !buffer.current) {
        // Nothing has been typed for long enough that this is a fresh start —
        // a new pack, or a person beginning a word. What the field held before
        // it is snapshotted now, and kept until Enter: snapshotting again
        // part-way through would save the half-typed code as the thing to
        // restore, which is precisely what used to be left behind.
        buffer.current = e.key;
        gaps.current = [];
        const el = document.activeElement as HTMLInputElement | null;
        restore.current =
          el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA")
            ? { el, value: el.value }
            : null;
        return;
      }
      buffer.current += e.key;
      gaps.current.push(gap);
    }

    // Capture phase: a scan must be recognised before a page-level Enter
    // handler submits a half-filled form with the barcode still in it.
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [enabled]);
}

/* --------------------------------------------------- the camera (phone) */

/** Whether a camera scan is worth offering on this device.
 *
 *  This used to test for `BarcodeDetector`, and that was wrong in a way that
 *  hid the feature from most of the people meant to use it. That API ships on
 *  Android Chrome and essentially nowhere else: not on Windows, not in the
 *  WebView2 control the desktop build runs inside, not on iPhone. So the camera
 *  button appeared on an Android phone and silently vanished everywhere else.
 *
 *  A decoder is bundled now, so the only real question left is whether this
 *  device has a camera we are allowed to open.
 */
export function cameraSupported(): boolean {
  return typeof navigator !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
}

const FORMATS = [
  "ean_13", "ean_8", "upc_a", "upc_e",
  "code_128", "code_39", "code_93", "codabar", "itf",
  "data_matrix", "qr_code", "pdf417", "aztec",
];

/** Native where it genuinely works, bundled decoder everywhere else.
 *
 *  The import is dynamic on purpose. The decoder carries a WebAssembly module,
 *  and a till that never opens the camera should not pay for it on every page
 *  load; it is fetched the first time somebody actually scans.
 */
let detectorPromise: Promise<any> | null = null;
function getDetector(): Promise<any> {
  if (!detectorPromise) {
    detectorPromise = (async () => {
      const Native = (globalThis as any).BarcodeDetector;
      if (Native) {
        try {
          const supported = await Native.getSupportedFormats?.();
          // Some builds expose the constructor but support nothing useful.
          // Treat that as absent rather than trusting it and decoding nothing.
          if (!supported || supported.includes("ean_13")) {
            return new Native({ formats: FORMATS });
          }
        } catch {
          // Fall through to the bundled decoder.
        }
      }
      const mod = await import("barcode-detector/pure");
      // The decoder fetches its WebAssembly from a CDN unless told otherwise,
      // which would make camera scanning the one feature that stops working
      // when the line goes down — in a product whose whole argument is that it
      // keeps running when the line goes down. Vite emits the module as an
      // asset of this build, so it is served from the same origin as the app
      // and is present inside the desktop bundle.
      mod.setZXingModuleOverrides({
        locateFile: (path: string, prefix: string) =>
          (path.endsWith(".wasm")
            ? `${import.meta.env.BASE_URL}zxing_reader.wasm`
            : prefix + path),
      });
      return new mod.BarcodeDetector({ formats: FORMATS as any });
    })();
  }
  return detectorPromise;
}

/** A short, clean beep, synthesised rather than fetched.
 *
 *  Every handheld scanner in every shop beeps, and people trust the beep more
 *  than the screen: it says "that one counted" without anybody looking up from
 *  the goods. A phone pretending to be a scanner that stays silent feels
 *  broken even when it is working perfectly.
 *
 *  Synthesised with an oscillator because an audio file would be a network
 *  request at the exact moment the operator needs the answer, and a pharmacy
 *  on a bad connection would get silence. This needs nothing and works
 *  offline. Created lazily and reused: browsers refuse an AudioContext until
 *  a gesture has happened, and the first tap is that gesture.
 */
let toneBox: AudioContext | null = null;
export function beep(ok = true): void {
  try {
    const Ctor = window.AudioContext
      ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return;
    toneBox = toneBox ?? new Ctor();
    if (toneBox.state === "suspended") void toneBox.resume();
    const at = toneBox.currentTime;
    const osc = toneBox.createOscillator();
    const gain = toneBox.createGain();
    // A clean high tone for a hit, a lower double for a refusal: the two have
    // to be told apart across a room without looking.
    osc.type = "square";
    osc.frequency.setValueAtTime(ok ? 2_000 : 380, at);
    // Shaped rather than switched. A square wave started and stopped at full
    // gain clicks, and a click among a hundred scans becomes grating.
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(0.16, at + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + (ok ? 0.09 : 0.22));
    osc.connect(gain).connect(toneBox.destination);
    osc.start(at);
    osc.stop(at + (ok ? 0.1 : 0.24));
  } catch {
    // No audio on this device, or the browser has not had its gesture yet.
    // The flash and the buzz still say the same thing.
  }
}

interface CameraProps {
  /** The decoded string, and the symbology it was read from where the
   *  decoder reported one. The second argument is optional so every existing
   *  caller keeps working unchanged. */
  onScan: (code: string, format?: string) => void;
  onClose: () => void;
  /** Keep the viewfinder open and keep reading. The default, for a basket. */
  continuous?: boolean;
  /** What has been captured so far, shown under the viewfinder. */
  children?: React.ReactNode;
  title?: string;
  /** Offer a shutter, and hand back a still of whatever is in frame.
   *
   *  WHY A STILL BELONGS IN THE SAME COMPONENT AS THE DECODER
   *
   *  Not because a photograph is a kind of scan - it is not - but because
   *  everything around the lens is the same work, and it is work that took a
   *  long time to get right: the back camera rather than the selfie one, the
   *  secure-context refusal explained in words, the lamp that some devices
   *  claim and then deny, and the track teardown that is the only thing that
   *  turns the camera light off. A second camera component would be a second
   *  copy of all of that, and the copy is the one that leaves the light on.
   *
   *  The blob is already downscaled and compressed. See `shoot` below: that
   *  decision is most of what makes a capture feel instant on Zimbabwean
   *  mobile data, and leaving it to each caller would mean a caller forgets.
   */
  onStill?: (shot: Blob) => void;
  /** What the shutter says. Named by the caller, because "Capture" and
   *  "Photograph the script" are different promises. */
  stillLabel?: string;
}

/** The long edge a still is reduced to before it leaves the handset.
 *
 *  1600 pixels at quality 72 is about 50KB against a four megabyte phone
 *  photograph, and it is still comfortably enough resolution to read a
 *  doctor's printed strength. The upload is the whole of the delay on a
 *  mobile connection - not the camera, not the reading - so this one number
 *  is most of what "fast" means here.
 */
const STILL_EDGE = 1600;
const STILL_QUALITY = 0.72;

/** The viewfinder.
 *
 *  Deliberately not a dialog that closes on its first hit. At a counter, or at
 *  a delivery, scanning is repetitive, five packs, twenty packs, and a camera
 *  that shuts after each one turns a single gesture into three. So the lens
 *  stays live and what has been captured accumulates underneath it, where it
 *  can be checked without looking away from the goods.
 */
export function ScanCamera({
  onScan, onClose, continuous = true, children, title = "Scan",
  onStill, stillLabel = "Capture",
}: CameraProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [flash, setFlash] = useState(false);
  /** The camera's own lamp. A back shelf, a stock room and a delivery bay at
   *  six in the morning are all darker than a barcode decoder likes, and the
   *  phone is already holding a light. Offered only where the device admits
   *  to having one, because a dead button is worse than no button. */
  const [lamp, setLamp] = useState(false);
  const [hasLamp, setHasLamp] = useState(false);
  const track = useRef<MediaStreamTrack | null>(null);
  const stopped = useRef(false);
  const lastHit = useRef<{ code: string; at: number }>({ code: "", at: 0 });
  const onScanRef = useRef(onScan);
  onScanRef.current = onScan;
  /** Whether this viewfinder is also a shutter, read inside the start effect.
   *  A ref rather than a dependency: changing it would tear the camera down
   *  and build it again, and the camera is the slow part. */
  const wantsStill = useRef(Boolean(onStill));
  wantsStill.current = Boolean(onStill);
  const [shooting, setShooting] = useState(false);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let timer = 0;
    stopped.current = false;

    async function start() {
      // Checked before asking, because this failure is a browser policy rather
      // than a device fault, and the two need different advice. A pharmacy
      // running this against its own server reaches it over plain HTTP at a LAN
      // address, and every browser refuses camera access to a page loaded that
      // way. Unnamed, it looks like a camera that simply never opens.
      if (!window.isSecureContext) {
        setError(
          "Your browser only allows camera access over a secure connection. This "
          + "page was opened over plain HTTP, so the camera is blocked. Reach the "
          + "system over HTTPS, or use a USB scanner in the meantime.",
        );
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        setError("This browser does not give web pages access to a camera.");
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: {
            // The back camera on a phone. Without this a phone opens the selfie
            // camera and the operator has to work out why nothing decodes. A
            // laptop has one camera and ignores the preference.
            facingMode: { ideal: "environment" },
            // A barcode is fine detail, and the default resolution loses the
            // bars at arm's length.
            //
            // A PAGE OF PRINT NEEDS MORE THAN A BARCODE DOES. A barcode is a
            // dozen thick bars and 1280 reads them at arm's length; a
            // prescription is three or four hundred small characters, and at
            // 1280 a 5mg reads as 6mg often enough to matter. So a viewfinder
            // that offers a shutter asks for as much as the device will give,
            // and the picture is reduced on the way out instead.
            width: { ideal: wantsStill.current ? 2560 : 1280 },
            height: { ideal: wantsStill.current ? 1440 : 720 },
          },
        });
        const video = videoRef.current;
        if (!video) return;
        video.srcObject = stream;
        await video.play();
        setReady(true);

        // Whether this camera has a lamp at all. Asked of the track rather
        // than assumed from the platform: plenty of phones report no torch,
        // every laptop does, and offering a switch that does nothing is worse
        // than not offering one.
        const [feed] = stream.getVideoTracks();
        track.current = feed ?? null;
        try {
          const able = feed?.getCapabilities?.() as { torch?: boolean } | undefined;
          setHasLamp(Boolean(able?.torch));
        } catch {
          setHasLamp(false);
        }

        const detector = await getDetector();

        const tick = async () => {
          if (stopped.current) return;
          try {
            const found = await detector.detect(video);
            const value = found?.[0]?.rawValue as string | undefined;
            const symbology = found?.[0]?.format as string | undefined;
            if (value) {
              const now = Date.now();
              // A pack held in front of a lens decodes many times a second and
              // the operator means one item. Anything else double-counts stock.
              const repeat = lastHit.current.code === value && now - lastHit.current.at < 1800;
              if (!repeat) {
                lastHit.current = { code: value, at: now };
                // Three channels at once, because a shop is loud, a pocket is
                // deaf and a screen is not being looked at: a beep, a buzz and
                // a flash. Any one of them is enough to know it counted.
                navigator.vibrate?.(60);
                beep(true);
                setFlash(true);
                window.setTimeout(() => setFlash(false), 220);
                onScanRef.current(value, symbology);
                if (!continuous) { stopped.current = true; return; }
              }
            }
          } catch {
            // A frame that will not decode is the normal case, not an error.
          }
          // Throttled rather than run every frame: decoding is the expensive
          // part, and eight looks a second is past what a hand can present.
          timer = window.setTimeout(tick, 120);
        };
        tick();
      } catch (e: any) {
        setError(
          e?.name === "NotAllowedError"
            ? "Camera access was refused. Allow the camera for this site in your browser, then try again."
            : e?.name === "NotFoundError"
              ? "No camera was found on this device."
              : "The camera could not be started on this device.",
        );
      }
    }

    start();
    return () => {
      stopped.current = true;
      track.current = null;
      window.clearTimeout(timer);
      // Releasing every track is what turns the camera light off. Skip it and
      // the light stays on after the sheet closes, which people read — quite
      // correctly — as the application still watching them.
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [continuous]);

  /** Turn the camera's lamp on or off. */
  async function toggleLamp() {
    const feed = track.current;
    if (!feed) return;
    const want = !lamp;
    try {
      await feed.applyConstraints(
        { advanced: [{ torch: want }] } as unknown as MediaTrackConstraints);
      setLamp(want);
    } catch {
      // Some devices claim the capability and then refuse it. Say so by
      // withdrawing the control rather than leaving a switch that lies.
      setHasLamp(false);
    }
  }

  /** A still of whatever is in frame, reduced and compressed before it goes.
   *
   *  Drawn off the live video rather than taken with `ImageCapture`, which
   *  two of the three browsers a Zimbabwean pharmacy's phones actually run
   *  do not implement. A canvas draw of the video is what every phone can do,
   *  and what it costs is one frame's worth of motion blur if the hand moves -
   *  which is also what a retake is for.
   */
  async function shoot() {
    const video = videoRef.current;
    if (!video || !onStill || shooting) return;
    const wide = video.videoWidth;
    const high = video.videoHeight;
    if (!wide || !high) return;
    setShooting(true);
    try {
      const scale = Math.min(1, STILL_EDGE / Math.max(wide, high));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(wide * scale);
      canvas.height = Math.round(high * scale);
      const pen = canvas.getContext("2d");
      if (!pen) return;
      pen.drawImage(video, 0, 0, canvas.width, canvas.height);
      const shot: Blob | null = await new Promise((done) => {
        canvas.toBlob((b) => done(b), "image/jpeg", STILL_QUALITY);
      });
      if (shot) {
        setFlash(true);
        window.setTimeout(() => setFlash(false), 180);
        // A shutter is the one place a phone should buzz without being asked:
        // the person is looking at the paper, not at this screen.
        if (navigator.vibrate) navigator.vibrate(30);
        onStill(shot);
      }
    } finally {
      setShooting(false);
    }
  }

  return (
    <div className={"scan-sheet" + (onStill ? " is-page" : "")}
         role="dialog" aria-modal="true" aria-label={title}>
      <div className="scan-sheet-head">
        <span>{title}</span>
        <div className="scan-sheet-tools">
          {hasLamp && !error && (
            <button type="button"
                    className={"scan-tool" + (lamp ? " is-on" : "")}
                    onClick={toggleLamp}
                    aria-pressed={lamp}
                    aria-label={lamp ? "Turn the light off" : "Turn the light on"}>
              <Flashlight size={22} weight={lamp ? "fill" : "regular"} />
            </button>
          )}
          <button className="btn ghost" onClick={onClose} aria-label="Close the scanner"><Check size={14} weight="bold" /> 
            Done
          </button>
        </div>
      </div>

      <div className={"scan-stage" + (flash ? " is-hit" : "")}>
        {error ? (
          <p className="scan-error">{error}</p>
        ) : (
          <>
            <video ref={videoRef} className="scan-video" playsInline muted />
            {/* Four corners rather than a box: a full rectangle reads as a
                required alignment, and people waste time squaring the pack up
                inside it. */}
            <div className="scan-reticle" aria-hidden="true" />
            {!ready && <p className="scan-hint scan-hint-over">Starting the camera…</p>}
            {/* THE SHUTTER SITS ON THE LENS, NOT UNDER THE LIST.
                Somebody holding a phone flat over a prescription is steadying
                it with both hands and pressing with a thumb. A button below
                the feed means moving the hand that is holding the paper
                still. */}
            {onStill && ready && (
              <button type="button" className="btn primary scan-shutter"
                      onClick={() => void shoot()} disabled={shooting}>
                <Camera size={20} weight="fill" /> {stillLabel}
              </button>
            )}
          </>
        )}
      </div>

      {/* What has been captured, under the lens, where it can be checked
          without looking away from the goods. */}
      {children && <div className="scan-feed">{children}</div>}
    </div>
  );
}

/* ------------------------------------------------------- resolving a scan */

/** Ask the server what a scanned string is. One path for every caller. */
export function useScanResolver(context: ScanContext, extra?: { branch_id?: number; order_id?: number }) {
  const branchId = extra?.branch_id;
  const orderId = extra?.order_id;
  return useCallback(
    (code: string) =>
      api.post<ScanResult>("/api/scan", {
        code, context, branch_id: branchId, order_id: orderId,
      }),
    [context, branchId, orderId],
  );
}

/** Answer a scan from the local catalogue, in the server's own shape.
 *
 *  Returning the same object as the endpoint is the point: every screen above
 *  this handles one case, and a till behaves the same whether or not the line
 *  is up. The differences that cannot be hidden are stated as warnings rather
 *  than quietly ignored — alternate barcodes are not cached, and the stock
 *  figure is as at the last sync, which is a fact the operator should have.
 */
async function resolveLocally(code: string): Promise<ScanResult> {
  const hit = await catalogue.lookup(code);
  const base: ScanResult = {
    found: false, code, symbology: "plain", matched_on: "",
    quantity_multiplier: 1, batch_number: "", expiry_date: null, serial: "",
    product: null, suggestions: [], warnings: [],
  };

  if (!(await catalogue.usable())) {
    return {
      ...base,
      message:
        "There is no local copy of the catalogue on this till yet, so nothing "
        + "can be looked up while the server is unreachable.",
    };
  }

  if (!hit) {
    const near = await catalogue.search(code, 5);
    return {
      ...base,
      suggestions: near.map((p) => ({ id: p.id, name: p.name, barcode: p.barcode })),
      message:
        "Nothing in the offline catalogue matches that code. Alternate barcodes "
        + "are not held locally, so it may still be a code the system knows.",
    };
  }

  const warnings = ["Offline. Stock shown is as at the last sync."];
  if (hit.schedule >= 5) {
    warnings.push(
      `Schedule ${hit.schedule}. This cannot be sold at the till, and cannot be `
      + "dispensed while the server is unreachable.",
    );
  }

  return {
    ...base,
    found: true,
    matched_on: "local catalogue",
    product: {
      id: hit.id, name: hit.name, category: hit.category, schedule: hit.schedule,
      strength: hit.strength, dosage_form: "", pack_size: "",
      unit_price: hit.unit_price, cost_price: hit.cost_price,
      barcode: hit.barcode, nappi_code: hit.nappi_code,
      quantity_on_hand: hit.quantity_on_hand,
    },
    warnings,
  };
}

/* ------------------------------------------------------------- the field */

interface ScanBarProps {
  /** Called with a resolved scan. Warnings are already surfaced as toasts. */
  onResolved: (result: ScanResult) => void;
  context: ScanContext;
  branchId?: number;
  orderId?: number;
  placeholder?: string;
  /** Turn off the page-wide listener while a dialog is open. */
  enabled?: boolean;
  autoFocus?: boolean;
  /** Controlled text, for screens that also search as you type. Leave both out
   *  and the field manages its own text. */
  value?: string;
  onValueChange?: (next: string) => void;
  /** For screens with a "focus the scan box" hotkey. */
  inputRef?: React.RefObject<HTMLInputElement>;
  /** The screen's own key handling, offered the key BEFORE the box acts on
   *  it. Return true to say "handled, stop".
   *
   *  The box's own Enter means "resolve what is typed as a code", which is
   *  right when something is typed and wrong in the two cases a screen may
   *  want: a list of matches under the box that the arrows are walking, and
   *  an Enter on an empty box, which on a till means "that is the basket,
   *  take the money". Neither can be expressed by the box, because neither
   *  is about codes. */
  onKeys?: (e: React.KeyboardEvent<HTMLInputElement>) => boolean;
  /** Rendered under the viewfinder while the camera is open — the basket, the
   *  delivery so far. Without it the operator is scanning blind. */
  cameraFeed?: React.ReactNode;
  cameraTitle?: string;
  /** Take back an answer given from the local catalogue before the server
   *  had spoken.
   *
   *  Providing this is what turns scanning optimistic. Without it a scan
   *  waits on the server, which against the hosted API is over two seconds —
   *  a basket of six is thirteen seconds of somebody standing still. With it,
   *  a code the browser already knows is answered at once and this is called
   *  when the server replies: `agreed` for the ordinary case, where the only
   *  job is to settle the pack size and the branch stock figure the catalogue
   *  could not know, and false where the line has to be replaced or removed.
   *
   *  It is opt in because the correction is the hard half, and because most
   *  screens should NOT have it. Where the line is drawn, and why:
   *
   *  The till has it. A basket line is provisional by nature — it sits in
   *  front of the cashier, is reviewed before payment, and a correction that
   *  lands two seconds later lands while they are still scanning.
   *
   *  The stock screen does not. A scan there opens an adjustment for that
   *  product, and swapping the product underneath somebody who has already
   *  typed a quantity is worse than the wait: the adjustment is a write to
   *  the shelf.
   *
   *  Goods receipt does not. Each scan books a pack in. A provisional booking
   *  is a real one, and there is no version of taking it back that is better
   *  than being right the first time.
   *
   *  The dispensary does not. The scan there confirms the pack in the
   *  dispenser's hand is the one on the script, and a tick that appears
   *  before that has been established is the one thing the check exists to
   *  prevent. */
  onCorrect?: (fix: { was: number; applied: number; result: ScanResult;
                      agreed: boolean }) => void;
  /** The screen answers an unknown code itself.
   *
   *  The bar draws its own panel for a miss — search the catalogue, attach
   *  the code — and for most screens that is the whole of what can be done
   *  about one. Inventory can do more: it can create the product. Two panels
   *  offering overlapping halves of one decision is worse than either, so a
   *  screen that passes this gets the miss handed over and the bar draws
   *  nothing. */
  onMiss?: (result: ScanResult) => void;
  /** The screen can create the line, so the miss panel offers that too.
   *
   *  The panel's one answer has always been "find the product this code
   *  belongs to and attach it", which assumes the product is in the catalogue
   *  and only the code is missing. On sixteen thousand lines that is usually
   *  true and it is not always true: a line nobody has ever bought has nothing
   *  to attach a code to, and the panel's only other button is Dismiss. Then
   *  the sale stops while somebody is found who can add it.
   *
   *  So a screen that may create a line passes this and the panel grows a
   *  second door. A screen - or a person - that may not passes nothing and the
   *  door is not drawn, rather than drawn and refused after a form has been
   *  filled in. `onMiss` remains the other answer, for a screen that wants to
   *  replace the panel rather than extend it. */
  onNew?: (code: string) => void;
}

/** The scan input: a wedge target, a typed fallback, and a camera button.
 *
 *  All three end at the same `onResolved`, so a screen using this handles one
 *  case regardless of how the code was captured.
 */
export function ScanBar({
  onResolved, context, branchId, orderId,
  placeholder = "Scan a barcode, or type a code or name…",
  enabled = true, autoFocus = false, value, onValueChange, inputRef: externalRef,
  cameraFeed, cameraTitle, onCorrect, onMiss, onNew, onKeys,
}: ScanBarProps) {
  const toast = useToast();
  const { online } = useConnection();
  const resolve = useScanResolver(context, { branch_id: branchId, order_id: orderId });
  const [ownText, setOwnText] = useState("");
  const controlled = value !== undefined;
  const typed = controlled ? value : ownText;
  const setTyped = useCallback(
    (next: string) => {
      if (!controlled) setOwnText(next);
      onValueChange?.(next);
    },
    [controlled, onValueChange],
  );
  const [busy, setBusy] = useState(false);
  const [camera, setCamera] = useState(false);
  const [miss, setMiss] = useState<ScanResult | null>(null);
  const [hunt, setHunt] = useState("");
  const [hits, setHits] = useState<{ id: number; name: string }[]>([]);
  const ownRef = useRef<HTMLInputElement>(null);
  const inputRef = externalRef ?? ownRef;
  // The same pack held in front of a camera decodes many times a second.
  const lastCode = useRef<{ code: string; at: number }>({ code: "", at: 0 });

  /** Check a local answer against the server, and correct it if they differ.
   *
   *  Quiet when they agree, which is the ordinary case. When they do not, the
   *  screen has already acted on the local answer, so this says what actually
   *  happened rather than leaving somebody holding a pack the system thinks
   *  is something else.
   */
  const confirm = useCallback(
    async (code: string, guess: ScanResult) => {
      try {
        const real = await resolve(code);
        const same = real.found && real.product?.id === guess.product?.id;
        // Handed to the screen's own correction handler, never to
        // `onResolved` again: that one ADDS a line, so calling it twice would
        // put the same pack in the basket twice rather than settling it.
        // `applied` is what the screen acted on, so it can adjust by the
        // difference rather than guessing. The catalogue does not hold the
        // alternate barcodes that carry a pack size, so a case scanned off
        // its outer code reads as one locally and as twelve from the server.
        onCorrect!({ was: guess.product!.id,
                     applied: Math.max(1, guess.quantity_multiplier || 1),
                     result: real, agreed: !!same });
        if (!same) {
          toast.error(real.found && real.product
            ? `That code is ${real.product.name}, not ${guess.product?.name}. `
              + "The line has been corrected."
            : (real.message || "That code is not one this pharmacy stocks."));
        }
      } catch {
        // The scan stands on the local answer. A confirmation that could not
        // be made is not a reason to undo work somebody has already done.
      }
    },
    [resolve, onResolved, toast],
  );

  const handle = useCallback(
    async (code: string) => {
      const clean = code.trim();
      if (!clean) return;
      const now = Date.now();
      if (lastCode.current.code === clean && now - lastCode.current.at < 1200) return;
      lastCode.current = { code: clean, at: now };

      setBusy(true);
      try {
        // ANSWER FROM THE SHELF IN THE BROWSER FIRST, THEN CONFIRM.
        //
        // Offline this was the only path; online it was never used, and every
        // scan waited on a round trip. Measured against the hosted API that
        // round trip is over two seconds, so a cashier scanning a basket of
        // six stood there for thirteen — for an answer the browser already
        // had, because the catalogue is synced for exactly this.
        //
        // So a code the local catalogue knows is answered immediately and the
        // server is asked in the background. The screen moves on the scan;
        // the confirmation either agrees, in which case nothing happens, or
        // it does not, in which case it corrects the line and says so.
        //
        // Only an exact, confident hit is trusted this way. A miss goes to
        // the server as it always did, because "this code is unknown" is a
        // claim the browser is not entitled to make: it holds a catalogue and
        // the server holds every alternate barcode anybody has ever taught.
        let result: ScanResult;
        if (!online) {
          result = await resolveLocally(clean);
        } else {
          // Only where the screen has said it can take a correction back. A
          // screen without that contract would be handed a second answer it
          // could only add, so those keep waiting for the server, which is
          // slower and always right.
          const guess = onCorrect
            ? await resolveLocally(clean).catch(() => null)
            : null;
          if (guess?.found && guess.product) {
            result = guess;
            void confirm(clean, guess);
          } else {
            result = await resolve(clean);
          }
        }
        setTyped("");
        // Warnings are advisory — an out-of-stock line or a schedule 5 item is
        // still added, the operator is just told. Errors come back as throws.
        result.warnings?.forEach((w) => toast.warn(w));
        if (!result.found) {
          // A miss is the start of a workflow, not the end of one. Offer to
          // attach the code to a product rather than leaving a dead end.
          //
          // Handed over where the screen said it answers these itself, which
          // is how Inventory gets to offer "or it is new" in the same breath
          // without this drawing a second, narrower panel beside it.
          if (onMiss) onMiss(result);
          else setMiss(result);
          // AND NOT A TOAST AS WELL.
          //
          // This used to raise the server's message - "Nothing is stocked
          // under that code." - at the same moment as opening a panel whose
          // own first line says the same thing. A red toast beside a dialog
          // that already answers the question reads as a second, worse
          // problem, and on a screen that also warns about the check digit
          // the operator got three messages about one scan.
          //
          // The message is not lost: whatever handles the miss prints it.
          // What is dropped is saying it twice in two tones at once.
        } else {
          setMiss(null);
        }
        onResolved(result);
      } catch (e: any) {
        // "Try again" is advice that cannot work: a barcode this system does
      // not hold does not become known on the second scan.
      toast.error(errorText(e, "That barcode could not be checked against the "
        + "catalogue. It may not be one this pharmacy holds."));
      } finally {
        setBusy(false);
        inputRef.current?.focus();
      }
    },
    [resolve, onResolved, toast, online, confirm, onMiss],
  );

  // Looking for the product an unknown code belongs to.
  useEffect(() => {
    if (!miss || hunt.trim().length < 2) { setHits([]); return; }
    let cancelled = false;
    api.get<{ id: number; name: string }[]>(
      `/api/products?q=${encodeURIComponent(hunt.trim())}&limit=6`,
    )
      .then((rows) => { if (!cancelled) setHits(rows); })
      .catch(() => { if (!cancelled) setHits([]); });
    return () => { cancelled = true; };
  }, [hunt, miss]);

  /** Attach the code that just missed to a product the operator picked. */
  async function teach(productId: number) {
    if (!miss) return;
    try {
      const res = await api.post<{ message: string }>("/api/scan/link", {
        code: miss.code, product_id: productId,
      });
      toast.ok(res.message);
      const code = miss.code;
      setMiss(null); setHunt(""); setHits([]);
      // Re-scan it. The operator wanted the product, not the bookkeeping, and
      // this puts them exactly where the successful scan would have.
      handle(code);
    } catch (e: any) {
      toast.error(errorText(e, "That code could not be attached."));
    }
  }

  // The camera sheet owns the screen while it is open; a wedge listener
  // underneath it would fire on nothing useful.
  useWedgeScanner({ onScan: handle, enabled: enabled && !camera });

  useEffect(() => {
    if (autoFocus) inputRef.current?.focus();
  }, [autoFocus]);

  return (
    <>
      <div className={`scan-bar${busy ? " is-busy" : ""}`}>
        <span className="scan-icon" aria-hidden="true">
          {/* Deliberately not an emoji: this sits next to Phosphor icons. */}
          <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
            <path d="M2 5V3.5A1.5 1.5 0 0 1 3.5 2H5M15 2h1.5A1.5 1.5 0 0 1 18 3.5V5M18 15v1.5a1.5 1.5 0 0 1-1.5 1.5H15M5 18H3.5A1.5 1.5 0 0 1 2 16.5V15" strokeLinecap="round" />
            <path d="M5.5 6.5v7M8 6.5v7M10.5 6.5v7M14.5 6.5v7" strokeLinecap="round" />
          </svg>
        </span>
        <input
          ref={inputRef}
          className="scan-input"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            // The screen first: see `onKeys`.
            if (onKeys?.(e)) return;
            if (e.key === "Enter") {
              e.preventDefault();
              handle(typed);
            }
          }}
          placeholder={placeholder}
          // A barcode is a code, not prose. Phones autocapitalising it or
          // offering to correct it is the difference between a scan and a
          // support call.
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          inputMode="search"
          aria-label="Scan or search"
          disabled={busy}
        />
        {cameraSupported() && (
          <button
            type="button"
            className="btn ghost scan-cam-btn"
            onClick={() => setCamera(true)}
            aria-label="Scan with the camera"
            title="Scan with the camera"
          >
            <svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
              <path d="M2.5 6.5A1.5 1.5 0 0 1 4 5h1.8l1-1.6h4.4l1 1.6H16a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 16 16H4a1.5 1.5 0 0 1-1.5-1.5v-8Z" />
              <circle cx="10" cy="10.5" r="2.8" />
            </svg>
          </button>
        )}
      </div>
      {miss && (
        <div className="scan-catch">
          <div className="scan-catch-head">
            <span className="mono">{miss.code}</span>
            <span className="muted">is not on any product yet.</span>
            {onNew && (
              <button
                type="button"
                className="btn small scan-catch-new"
                onClick={() => {
                  const code = miss.code;
                  setMiss(null); setHunt(""); setHits([]);
                  onNew(code);
                }}
              ><Plus size={14} weight="bold" />
                Add it
              </button>
            )}
            <button
              type="button"
              className="btn ghost small"
              onClick={() => { setMiss(null); setHunt(""); setHits([]); }}
            ><X size={14} weight="bold" /> 
              Dismiss
            </button>
          </div>
          <p className="muted small" style={{ marginTop: 0 }}>
            Find the product it belongs to and it will be recognised from now
            on{onNew ? ", or add it if it is not here at all" : ""}.
          </p>
          <input
            value={hunt}
            onChange={(e) => setHunt(e.target.value)}
            placeholder="Search by name or ingredient…"
            autoFocus
          />
          <div className="scan-teach-list">
            {(hits.length ? hits : miss.suggestions).map((p) => (
              <BusyButton
                key={p.id}
                type="button"
                className="scan-teach-row"
                onClick={() => teach(p.id)}
              >
                <span>{p.name}</span>
                <span className="muted">Attach code</span>
              </BusyButton>
            ))}
          </div>
        </div>
      )}
      {camera && (
        <ScanCamera
          title={cameraTitle ?? "Scan"}
          onClose={() => setCamera(false)}
          // The lens stays open. Closing on the first hit would make a twenty
          // item basket twenty separate gestures.
          continuous
          onScan={handle}
        >
          {cameraFeed}
        </ScanCamera>
      )}
    </>
  );
}
