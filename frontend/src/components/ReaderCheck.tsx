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
 *  It proves the chain: this machine can reach SecuGen's service - itself in
 *  the installed app, through the device agent in a browser tab - the service
 *  has the reader, and the image that came back was good enough to send to a
 *  funder. It reports the quality and the format,
 *  which are the two things NH263 answers on, and nothing else: the template
 *  is read into a variable, measured, and dropped on the next render. There is
 *  no column for one anywhere in this product and there is not going to be -
 *  see `schemas.BiometricCapture` and `gateway.redact`.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowsClockwise, Fingerprint } from "@phosphor-icons/react";

import { readerLicence, readerStatus, setReaderLicence, takePrint, via,
         type ReaderState } from "../reader";
import { errorText } from "../api";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";

/** What a till needs installed for a print to be possible.
 *
 *  TWO THINGS, NOT THREE. It said three, and the third was ours: the device
 *  agent, a separate Python program that an installer does not put on a till.
 *  The desktop app talks to SecuGen's service itself now, so a pharmacy
 *  installs what SecuGen supply and nothing else. */
const WHAT_IT_TAKES = [
  ["The reader's own Windows driver", "plug it in and let Windows Update find it, "
    + "or take it from secugen.com/download"],
  ["SecuGen's WebAPI service (SgiBioSrv)", "from webapi.secugen.com; it answers "
    + "on this machine only, on port 8443, or 8000 on an older install — both "
    + "are tried, so there is nothing to set. It is not a Windows service: it "
    + "starts when somebody signs in, so if nothing answers, sign out and in "
    + "again"],
] as const;

export default function ReaderCheck() {
  const [found, setFound] = useState<ReaderState | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [tone, setTone] = useState<"ok" | "bad" | "">("");
  const [licence, setLicence] = useState(readerLicence());
  const toast = useToast();

  const look = useCallback(() => {
    setFound(undefined);
    readerStatus().then(setFound).catch(() => setFound(null));
  }, []);
  useEffect(look, [look]);

  const reader = found;
  const ready = !!reader?.ready;

  async function test() {
    setBusy(true);
    setSaid("");
    setTone("");
    try {
      const print = await takePrint("right_index");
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
      // answers differently from one that merely timed out.
      readerStatus().then(setFound).catch(() => setFound(null));
    }
  }

  return (
    <section className="card">
      <div className="card-head">
      <h3>
        Fingerprint reader
        <InfoHint>
          <p>
            A member's print is what a funder accepts instead of a card, so
            this till needs a reader it can reach. What is below says whether
            it can.
          </p>
          <p>
            {reader?.min_quality
              ? `A print below ${reader.min_quality}% quality is refused here `
                + "rather than sent and rejected weeks later."
              : "A poor print is refused here rather than sent and rejected "
                + "weeks later."}{" "}
            Nothing is stored: a print is taken, sent with the claim it proves,
            and dropped.
          </p>
        </InfoHint>
        <button type="button" className="linkish fpr-again" onClick={look}
                aria-label="Look again" title="Look again">
          <ArrowsClockwise size={13} />
        </button>
      </h3>
      {/* THE VERDICT IN THE SAME PLACE AS EVERY OTHER CARD'S.
          Backups and "what is connected" put their one-word answer in the
          top right. This card said its verdict in a sentence underneath and
          nowhere else, so somebody scanning the page for "is anything
          wrong" found two cards answering and two staying silent. The
          sentence stays: it says WHICH of the four states this is, which a
          chip cannot. */}
      {reader !== undefined && (
        <span className={`badge ${ready ? "ok" : "danger"}`}>
          {ready ? "Ready" : reader === null ? "No reader" : "Not answering"}
        </span>
      )}
      </div>

      {/* THE STATE IN WORDS, not a green dot. A dot says "something is wrong"
          and a sentence says which of the four things it is. */}
      <p className={reader === undefined ? "muted"
        : ready ? "muted" : "alert error"}>
        {reader === undefined ? "Looking for the reader on this till…"
          : reader === null
            ? "Nothing on this machine can reach a reader. In the installed "
              + "app the reader is read directly; in a browser tab it needs "
              + "the device agent running beside it."
            : ready
              ? `Ready · ${reader.driver}`
                + (reader.device_id ? ` · ${reader.device_id}` : "")
              : reader.message
                || `${reader.driver} is configured and the reader did not answer.`}
        {/* WHAT TO GO AND INSTALL, BEHIND THE ICON ON THE SENTENCE THAT
            SAYS IT IS MISSING.
            It was a two-item list standing open on the card. It only showed
            on a till with something wrong, which is the right MOMENT - and
            it is still a recipe, the same two paragraphs every time, under a
            sentence that has already said what is wrong. Somebody fixing the
            till reads it once; everybody else reads it on every visit to a
            screen they came to for something else. So it is one tap from the
            sentence it belongs to and nowhere otherwise. */}
        {reader !== undefined && !ready && (
          <InfoHint label="What this till needs installed">
            <dl className="fpr-needs">
              {WHAT_IT_TAKES.map(([part, how]) => (
                <div key={part}>
                  <dt>{part}</dt>
                  <dd className="muted">{how}</dd>
                </div>
              ))}
            </dl>
          </InfoHint>
        )}
        {/* WHERE IT IS BEING READ FROM. A figure that changes, so it is not
            folded into the heading's explanation - but it is the answer to a
            question nobody asks twice, so it is not standing on the screen
            either. */}
        {reader && (
          <InfoHint label="How this till reaches the reader">
            {reader.via === "shell"
              ? reader.url
                ? `Read directly from SecuGen's service, at ${
                    reader.url.replace(/^https?:\/\//, "")}.`
                : "Read directly from SecuGen's service on this machine."
              : reader.url
                ? "Read through the device agent beside this browser, which "
                  + `found SecuGen's service at ${
                      reader.url.replace(/^https?:\/\//, "")}.`
                : "Read through the device agent beside this browser."}
          </InfoHint>
        )}
      </p>

      {/* ONE RAIL FOR THE WHOLE MACHINE.
          The printer routes directly above this card lay a route out as a
          name, the thing it is set to, and the control that acts on it. This
          card had a loose button on one line and a label-field-button grid on
          another, each measuring itself, so three cards on one page about one
          machine put their labels in three different places and their buttons
          in two. They share the rail now. */}
      <div className="fpr-rows">
        <span className="pr-name">Test the reader</span>
        <span className="pr-going">
          {busy ? "Waiting for a finger…"
            : said
              ? <em className={tone === "ok" ? "tone-ok" : "tone-warn"}>{said}</em>
              : ready ? "Not tested on this till yet"
                : "There is nothing here to test"}
        </span>
        <button type="button" className="btn secondary" onClick={test}
                disabled={busy || !ready}
                title={ready ? "Put a finger on the reader and press this"
                  : "No reader on this till"}>
          <Fingerprint size={14} weight="fill" />
          {busy ? "Place a finger…" : "Test"}
        </button>
      </div>


      {/* SIXTY DAYS. SecuGen's service captures without a licence key and then
          refuses every scan, so a till that has worked since installation
          stops on a day nobody changed anything. The key is per machine, so it
          belongs here beside the printer routes and not in the pharmacy's
          data. */}
      {via() === "shell" && (
        <div className="fpr-rows">
          <label htmlFor="fpr-lic" className="pr-name">
            SecuGen licence for this machine
          </label>
          <input id="fpr-lic" type="password" value={licence} autoComplete="off"
                 placeholder="Blank until SecuGen issue one"
                 onChange={(e) => setLicence(e.target.value)} />
          <button type="button" className="btn secondary"
                  disabled={licence === readerLicence()}
                  onClick={() => {
                    setReaderLicence(licence);
                    setLicence(readerLicence());
                    toast.ok(readerLicence()
                      ? "Saved on this till."
                      : "Removed from this till.");
                    look();
                  }}>
            Save
          </button>
          {/* STAYS ON THE SCREEN. A licence that runs out makes a working
              reader look broken on a day nobody changed anything, which is
              the sort of thing somebody has to read without going looking
              for it. */}
          <p className="muted small" data-said>
            {reader?.licensed
              ? "A key is saved on this till and goes with every scan."
              : "No key on this till. SecuGen's service captures for sixty days "
                + "from the day it was installed and then refuses every scan, "
                + "which looks exactly like a broken reader."}
          </p>
        </div>
      )}

      {/* A reader that is present and not configured is a different fault from
          one that is missing, and the agent knows which: it names the driver
          it was started with, and "none" is the one nobody chose. */}
      {reader && !ready && reader.via === "agent"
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
