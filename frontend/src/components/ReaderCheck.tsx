/** The fingerprint reader on this till: whether it is there, and a test scan.
 *
 *  WHY IT SITS BESIDE THE PRINTERS
 *
 *  A reader is a property of the machine, exactly like the label roll, and the
 *  two questions a pharmacy asks about it are the same two: is it connected,
 *  and does it read. Until now neither could be answered anywhere in the
 *  product. The only place a print was taken was the dialog that opens mid
 *  dispensing, with a patient at the counter - so "is the reader working" was
 *  a question somebody had to answer by starting a real claim for a real
 *  member and seeing what happened.
 *
 *  WHAT A TEST SCAN PROVES, AND WHAT IT DELIBERATELY DOES NOT KEEP
 *
 *  It proves the chain: this browser can reach the device agent, the agent has
 *  a driver, the driver can talk to the reader, and the image that came back
 *  was good enough to send to a funder. It reports the quality and the format,
 *  which are the two things NH263 answers on, and nothing else: the template
 *  is read into a variable, measured, and dropped on the next render. There is
 *  no column for one anywhere in this product and there is not going to be -
 *  see `schemas.BiometricCapture` and `gateway.redact`.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowsClockwise, Fingerprint } from "@phosphor-icons/react";

import { captureFingerprint, probe, type AgentStatus } from "../deviceAgent";
import { errorText } from "../api";
import { useToast } from "./Toast";

/** What a till needs installed for a print to be possible, in the order it is
 *  installed. Said in words rather than left to a support call, because the
 *  three parts fail in three different ways and look identical from here. */
const WHAT_IT_TAKES = [
  ["The reader's own Windows driver", "plug it in and let Windows Update find it, "
    + "or take it from secugen.com/download"],
  ["SecuGen's WebAPI service (SgiBioSrv)", "from webapi.secugen.com; it answers on "
    + "this machine only, at localhost:8000"],
  ["The RX5000 device agent, started with BIOMETRIC_DRIVER=secugen",
    "setup-till.ps1 in the device-agent folder does all three and starts the "
    + "agent with Windows"],
] as const;

export default function ReaderCheck() {
  const [agent, setAgent] = useState<AgentStatus | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [tone, setTone] = useState<"ok" | "bad" | "">("");
  const toast = useToast();

  const look = useCallback(() => {
    setAgent(undefined);
    probe().then(setAgent).catch(() => setAgent(null));
  }, []);
  useEffect(look, [look]);

  const reader = agent === undefined ? undefined : (agent?.biometric ?? null);
  const ready = !!reader?.ready;

  async function test() {
    setBusy(true);
    setSaid("");
    setTone("");
    try {
      const print = await captureFingerprint("right_index");
      if (print.captured && print.template) {
        // The length is the only thing said about the template itself, and it
        // is said to prove one came back rather than to describe it.
        setTone("ok");
        setSaid(`The reader works. ${print.quality ?? "?"}% quality, `
                + `${print.format || "format not stated"}, `
                + `${print.template.length} characters, sent nowhere and `
                + `kept nowhere.`);
      } else {
        setTone("bad");
        setSaid(print.message
                || (print.retake ? "The image was too poor to send. Wipe the "
                     + "sensor and try again."
                   : "No finger was presented."));
      }
    } catch (err) {
      setTone("bad");
      setSaid(errorText(err, "The reader could not be reached."));
    } finally {
      setBusy(false);
      // The status may have changed meaning: a reader that was unplugged
      // answers the probe differently from one that merely timed out.
      probe().then(setAgent).catch(() => setAgent(null));
    }
  }

  return (
    <section className="card">
      <h3>
        Fingerprint reader
        <button type="button" className="linkish fpr-again" onClick={look}
                aria-label="Look again" title="Look again">
          <ArrowsClockwise size={13} />
        </button>
      </h3>

      {/* THE STATE IN WORDS, not a green dot. A dot says "something is wrong"
          and a sentence says which of the four things it is. */}
      <p className={reader === undefined ? "muted"
        : ready ? "muted" : "alert error"}>
        {reader === undefined ? "Looking for the reader on this till…"
          : reader === null
            ? "The device agent is not running on this machine, so this till "
              + "cannot take a print. Claims to schemes that verify by "
              + "fingerprint will travel on the funder's own bypass."
            : ready
              ? `Ready · ${reader.driver}`
                + (reader.device_id ? ` · ${reader.device_id}` : "")
              : reader.message
                || `${reader.driver} is configured and the reader did not answer.`}
      </p>

      {ready && (
        <p className="muted small">
          {reader?.min_quality
            ? `A print below ${reader.min_quality}% quality is refused here `
              + "rather than sent and rejected weeks later. "
            : ""}
          Nothing is stored: a print is taken, sent with the claim it proves,
          and dropped.
        </p>
      )}

      <div className="dt-filters">
        <button type="button" className="btn secondary" onClick={test}
                disabled={busy || !ready}
                title={ready ? "Put a finger on the reader and press this"
                  : "No reader on this till"}>
          <Fingerprint size={14} weight="fill" />
          {busy ? "Place a finger on the reader…" : "Test the reader"}
        </button>
        {said && (
          <span className={tone === "ok" ? "tone-ok small" : "tone-warn small"}>
            {said}
          </span>
        )}
      </div>

      {/* Only where there is something to fix. On a working till this is three
          lines of installation instructions nobody needs to read again. */}
      {reader !== undefined && !ready && (
        <dl className="fpr-needs">
          {WHAT_IT_TAKES.map(([part, how]) => (
            <div key={part}>
              <dt>{part}</dt>
              <dd className="muted">{how}</dd>
            </div>
          ))}
        </dl>
      )}

      {/* A reader that is present and not configured is a different fault from
          one that is missing, and the agent knows which: it names the driver
          it was started with, and "none" is the one nobody chose. */}
      {reader && !ready
        && (reader.driver === "none" || reader.configured === false) && (
        <p className="muted small">
          The agent is running with no reader driver chosen. Start it with
          BIOMETRIC_DRIVER=secugen, or run setup-till.ps1, which writes that
          for you.
          <button type="button" className="linkish"
                  onClick={() => { void navigator.clipboard
                    ?.writeText("BIOMETRIC_DRIVER=secugen")
                    .then(() => toast.ok("Copied."))
                    .catch(() => toast.warn("This browser would not copy it.")); }}>
            Copy
          </button>
        </p>
      )}
    </section>
  );
}
