/** The member's fingerprint, taken at the counter for the claim that needs it.
 *
 *  WHY THIS DIALOG EXISTS AT ALL
 *
 *  Health 263's claim specification gives three ways a claim can prove who it
 *  was for: a print on the claim, a stated bypass reason, or a verification
 *  the funder already holds from the last day or two. Everything in this
 *  product below the counter was ready for the first - the agent has
 *  `/biometric/capture`, the gateway validates quality and refuses a biometric
 *  funder without one, `nexus_claim` sends the FPI block, and the audit trail
 *  redacts the template - and there was no way for a person to take a print.
 *  So every claim went out on the bypass, including to the schemes that do not
 *  accept one, and the dispensary never mentioned fingerprints.
 *
 *  IT LISTENS AS SOON AS IT OPENS
 *
 *  A reader with Auto-On is already watching its own glass, so a button that
 *  says "take the print" is the software asking permission to do the thing
 *  everybody in the room is waiting for. The dialog opens, the pad starts
 *  pulsing, and the patient puts a finger down: the capture is already running
 *  and returns the moment the sensor has an image. Nothing to press. A scan
 *  that finds no finger simply starts listening again, because a patient who
 *  was still rolling up a sleeve has not done anything wrong.
 *
 *  WHAT IT DELIBERATELY DOES NOT DO
 *
 *  It does not store anything. A template is biometric personal data under the
 *  Cyber and Data Protection Act, it is held for as long as this dialog is
 *  open, handed to the dispensing that claims with it, and dropped. There is
 *  no column for one on `Patient` and there is not going to be: an enrolment
 *  register is the funder's business, not a pharmacy's.
 *
 *  It also does not block. A dispensary with no reader is the normal case
 *  today, and a counter that cannot hand over medicine because a sensor is
 *  missing is worse than a claim that travels on the funder's own documented
 *  bypass. The dialog says which of the two is about to happen, in words, and
 *  lets the person carry on.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Fingerprint, Warning, X } from "@phosphor-icons/react";
import type { Fingerprint as Print } from "../deviceAgent";
// THE SHELL FIRST, THE DEVICE AGENT SECOND, and this dialog does not care
// which: `reader` answers for whichever path this build has. It used to ask
// the agent directly, which is a separate program a pharmacy never installed -
// so a till with the reader plugged in and SecuGen's service running reported
// no reader, and every claim went out on the funder's bypass. See reader.ts.
import { readerStatus, takePrint, type ReaderState } from "../reader";
import { errorText } from "../api";

/** Which finger, in the order a funder's own forms ask for them. */
const FINGERS: [string, string][] = [
  ["right_index", "Right index"],
  ["left_index", "Left index"],
  ["right_thumb", "Right thumb"],
  ["left_thumb", "Left thumb"],
];

/** How many times it re-arms itself before it stops and waits to be asked.
 *
 *  Each round is a reader timeout, so this is about a minute and a half of
 *  listening. Left unbounded, a dialog forgotten behind another window would
 *  hold the sensor open all afternoon. */
const ROUNDS = 3;

export default function FingerprintCheck({
  scheme, member, onTaken, onSkip, onClose,
}: {
  /** The scheme asking for it, named so the person can say why to the patient. */
  scheme: string;
  /** The membership number this print will be verified against, for the header. */
  member?: string;
  /** A print good enough to send. The dialog closes on it. */
  onTaken: (print: Print) => void;
  /** Carry on with no print: the claim travels on the funder's bypass. Absent
   *  where the caller will not allow that. */
  onSkip?: () => void;
  onClose: () => void;
}) {
  const [found, setFound] = useState<ReaderState | null | undefined>(undefined);
  const [finger, setFinger] = useState("right_index");
  const [waiting, setWaiting] = useState(false);
  const [said, setSaid] = useState("");
  const [poor, setPoor] = useState(false);
  const [pickFinger, setPickFinger] = useState(false);
  const alive = useRef(true);
  const rounds = useRef(0);

  useEffect(() => {
    alive.current = true;
    readerStatus().then((s) => { if (alive.current) setFound(s); })
      .catch(() => { if (alive.current) setFound(null); });
    return () => { alive.current = false; };
  }, []);

  /** What the reader is, as far as this till can tell.
   *
   *  `undefined` while whichever path this build has is still being asked -
   *  which is a third state, not a slow "no", and showing "no reader" during
   *  it would have somebody reaching for the bypass a second before the
   *  sensor appears. */
  const reader = found;
  const ready = !!reader?.ready;

  const listen = useCallback(async function listen(which: string) {
    if (!alive.current) return;
    setWaiting(true);
    setSaid("");
    setPoor(false);
    try {
      const print = await takePrint(which);
      if (!alive.current) return;
      if (print.captured && print.template) {
        onTaken(print);
        return;
      }
      // The reader answered and there is no print: nobody presented a finger,
      // or the image is too poor to send. Both are the person's to fix, and
      // the agent's own sentence says which. Either way the sensor goes back
      // to watching, which is what the person expects it to be doing.
      setPoor(!!print.retake);
      setSaid(print.message || "No print that time.");
      if (++rounds.current < ROUNDS) return void listen(which);
    } catch (err: any) {
      // Not the reader answering - the agent itself could not be reached, and
      // trying again in a loop would only ask a dead service four times.
      if (alive.current) setSaid(errorText(err, "The reader could not be reached."));
    } finally {
      if (alive.current) setWaiting(false);
    }
  }, [onTaken]);

  /** Start listening the moment there is something to listen with. */
  useEffect(() => {
    if (ready && !waiting && !said && rounds.current === 0) void listen(finger);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);

  function again(which = finger) {
    rounds.current = 0;
    setFinger(which);
    setPickFinger(false);
    void listen(which);
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label="The member's fingerprint"
         onClick={(e) => { if (e.target === e.currentTarget && !waiting) onClose(); }}>
      <div className="modal fp-modal" style={{ maxWidth: 400 }}>
        <div className="fp-head">
          <h2>Fingerprint</h2>
          <button type="button" className="btn ghost sm" aria-label="Close"
                  onClick={onClose}>
            <X size={14} />
          </button>
        </div>
        <p className="muted">
          {scheme} verifies by print{member ? ` · ${member}` : ""}
        </p>

        {/* THE PING ITSELF. One target, the size of a thumb, that says what
            the reader is doing: watching for a finger, or not there at all.
            A spinner in a corner would be the software reporting on itself
            while the patient waits for an instruction. */}
        <div className={`fp-pad${waiting ? " is-waiting" : ""}`}
             aria-live="polite">
          <Fingerprint size={56} weight={waiting ? "duotone" : "light"} />
          <b>
            {waiting ? "Place a finger on the reader"
              : reader === undefined ? "Looking for the reader"
                : ready ? "Ready"
                  : "No reader on this till"}
          </b>
          {reader && !ready && reader.message && (
            <span className="muted small">{reader.message}</span>
          )}
          {/* No path to a sensor at all, which on a till means the shell is
              not the one talking - a browser tab, in other words - and in
              development means the device agent is not running. Said as the
              fact rather than as the name of a program nobody at a counter
              has heard of. */}
          {reader === null && (
            <span className="muted small">
              Nothing on this machine can reach a reader. On a till, open This
              Till to see what is missing.
            </span>
          )}
        </div>

        {said && !waiting && (
          <p className={`fin-note ${poor ? "is-warn" : "is-bad"}`}>
            <Warning size={13} weight="fill" /><span>{said}</span>
          </p>
        )}

        <div className="modal-actions fp-actions">
          {onSkip && (
            /* WHAT HAPPENS IF NOBODY TAKES ONE, said on the button rather
               than discovered from a rejection three weeks later. */
            <button type="button" className="secondary" onClick={onSkip}
                    title={"The claim goes on the funder's own documented "
                           + "bypass, which they may check."}>
              Carry on without a print
            </button>
          )}
          {/* No "take the print" button: it is already listening. This appears
              only once it has stopped - a reader that timed out, or an agent
              that could not be reached. */}
          {ready && !waiting && (
            <button type="button" onClick={() => again()}>Scan again</button>
          )}
        </div>

        {/* The finger is right index unless somebody says otherwise, which is
            rare enough to be a line of text rather than four buttons sitting
            in front of every patient who has nothing wrong with that hand. */}
        {ready && (
          pickFinger ? (
            <div className="seg fp-fingers" role="radiogroup" aria-label="Which finger">
              {FINGERS.map(([key, label]) => (
                <button key={key} type="button" role="radio"
                        aria-checked={finger === key}
                        className={finger === key ? "on" : ""}
                        onClick={() => again(key)}>
                  {label}
                </button>
              ))}
            </div>
          ) : (
            <button type="button" className="fp-other"
                    onClick={() => setPickFinger(true)}>
              {FINGERS.find(([k]) => k === finger)?.[1]} · use another finger
            </button>
          )
        )}
      </div>
    </div>
  );
}
