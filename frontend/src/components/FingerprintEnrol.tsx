/** The beneficiary's prints, taken once and filed with the funder.
 *
 *  WHY THIS DIALOG EXISTS
 *
 *  NH263's section 4 is an order of operations in one line: "ENROL once per
 *  beneficiary, then for every claim event call VERIFY to confirm identity."
 *  Only the second half of it had a screen. So every verification this
 *  product ever sent came back refused with no score against it - their vault
 *  had nothing of that person to compare with - and every claim for a member
 *  they have not enrolled travelled on their bypass, which their own 6.3.2
 *  says "must not be allowed by default and should only be enabled for
 *  specific providers". First Mutual Health refused 948 patients' claims over
 *  exactly that.
 *
 *  AND IT IS THE PHARMACY'S TO DO, which is the part that looks wrong and is
 *  not. Their enrolment is addressed to the provider, sent with the provider's
 *  own ahfozNumber, and the reader is on this counter. A dispensary told to
 *  wait for the funder to enrol somebody is being sent to wait for something
 *  nobody is going to do.
 *
 *  SIX PRINTS, BECAUSE THEIR 4.1 SAYS SIX
 *
 *  "A minimum of 6 biometric records is required when enrolling a person", up
 *  to ten. A part-enrolment is worse than none: their vault would hold prints
 *  that cannot satisfy their own rule, and every later verification would fail
 *  for a reason invisible from a pharmacy. So the six are taken here, in one
 *  sitting, and the call is only made when all six are in hand.
 *
 *  IT TAKES THEM IN ORDER AND LISTENS FOR EACH ONE
 *
 *  Same as the verification dialog: a reader with Auto-On is already watching
 *  its own glass, so there is no button to press. The slot that is being
 *  asked for is named above the pad, the impression lands in the frame for a
 *  beat, and the next finger is asked for. A finger that cannot be read -
 *  bandaged, scarred, missing - is swapped for the next unused one rather
 *  than stopping the enrolment, because their rule is six records and not six
 *  particular fingers.
 *
 *  NOTHING IS KEPT HERE OR ANYWHERE ELSE
 *
 *  Six templates are biometric personal data under the Cyber and Data
 *  Protection Act. They live in this component's state, go to the funder in
 *  one request, and die with the dialog. The server has no column for one and
 *  `gateway.redact` strips every one of them out of the switch log. The
 *  impressions the sensor draws never leave this file at all.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Warning, X } from "@phosphor-icons/react";
import type { Fingerprint as Print } from "../deviceAgent";
import ModalClose from "./ModalClose";
import { readerStatus, takePrint, type ReaderState } from "../reader";
import { api, errorText } from "../api";

/** Their 4.5 indicators, in the order a funder's own enrolment forms ask for
 *  them: the six that make up a normal enrolment first, then the four that
 *  stand in for a finger that cannot be read. */
const FINGERS: [string, string][] = [
  ["right_thumb", "Right thumb"],
  ["right_index", "Right index"],
  ["right_middle", "Right middle"],
  ["left_thumb", "Left thumb"],
  ["left_index", "Left index"],
  ["left_middle", "Left middle"],
  ["right_ring", "Right ring"],
  ["right_little", "Right little"],
  ["left_ring", "Left ring"],
  ["left_little", "Left little"],
];

/** Their 4.1 minimum, which is also what this dialog asks for. Ten is their
 *  cap and there is nothing to be gained from the extra four: six satisfies
 *  their rule and every print after that is one more thing to go wrong in
 *  front of a patient. */
const NEEDED = 6;

/** How many times the reader re-arms itself on one finger before it stops and
 *  offers the next one instead. Each round is a reader timeout. */
const ROUNDS = 3;

/** How long an impression stays on the glass before the dialog moves on. */
const LOOK_AT_IT = 900;

/** The drawn print that holds the frame while the sensor watches, so the
 *  window already looks like what it is about to show. Eleven nested arches
 *  leaning off true, which is a loop, which is most fingers. Copied in shape
 *  from the verification dialog on purpose: the two are the same piece of
 *  equipment doing the same thing, and they should not look like two
 *  products. */
const RIDGES: string[] = Array.from({ length: 18 }, (_, i) => {
  const cx = 152, cy = 214;
  const rx = 10 + i * 8.2, ry = 8 + i * 9.6;
  const lean = i * 1.0;
  const foot = Math.min(400, cy + 58 + i * 48);
  return `M ${cx - rx + lean} ${foot}`
    + ` C ${cx - rx - 2} ${cy + ry * 0.72}, ${cx - rx * 0.94} ${cy - ry},`
    + ` ${cx + lean * 0.5} ${cy - ry}`
    + ` C ${cx + rx * 0.94} ${cy - ry}, ${cx + rx + 2} ${cy + ry * 0.72},`
    + ` ${cx + rx - lean} ${foot}`;
});

type Taken = { finger: string; template: string; format: string;
               quality: number | null };

export default function FingerprintEnrol({
  scheme, schemeId, member, dependant, patientId, onEnrolled, onClose,
}: {
  /** The funder whose vault these go into, named so the person can say why. */
  scheme: string;
  schemeId: number;
  /** The membership and dependant code they will be filed against: the card
   *  in the hand, not the record, same as everything else on Finish. */
  member: string;
  dependant: string;
  patientId?: number | null;
  /** The funder filed them. The caller re-asks the member standing, because
   *  their own lookup is the authority on who is enrolled. */
  onEnrolled: (said: string) => void;
  onClose: () => void;
}) {
  const [found, setFound] = useState<ReaderState | null | undefined>(undefined);
  /** The prints in hand. Nothing else in this application holds one. */
  const [taken, setTaken] = useState<Taken[]>([]);
  /** Which fingers this enrolment is asking for, which starts as the first
   *  six and changes when one of them cannot be read. */
  const [plan, setPlan] = useState<string[]>(
    FINGERS.slice(0, NEEDED).map(([key]) => key));
  const [waiting, setWaiting] = useState(false);
  const [said, setSaid] = useState("");
  const [poor, setPoor] = useState(false);
  const [shot, setShot] = useState("");
  const [score, setScore] = useState<number | null>(null);
  /** Filing with the funder: the one point in this dialog where somebody is
   *  waiting on a network rather than on a finger. */
  const [filing, setFiling] = useState(false);
  /** The funder's own answer, where they refused. Kept on screen with the six
   *  prints still in hand, so a refusal over a fund code can be tried again
   *  without putting the patient through six more scans. */
  const [refused, setRefused] = useState("");
  /** Whether the finger for this slot is being chosen by hand. */
  const [picking, setPicking] = useState(false);
  const alive = useRef(true);
  const rounds = useRef(0);
  const hold = useRef(0);
  /** THE FINGER THE ROOM IS NOW ASKING FOR, which can change while the sensor
   *  is already watching for a different one. A reader timeout is thirty
   *  seconds, and the moment a dispenser realises a thumb is bandaged is in
   *  the middle of one - so the choice takes effect at once and whatever the
   *  old scan returns is dropped. */
  const wanted = useRef("");

  const at = taken.length;
  const finger = plan[at] || "";
  const label = FINGERS.find(([k]) => k === finger)?.[1] ?? finger;
  const reader = found;
  const ready = !!reader?.ready;
  const complete = at >= NEEDED;

  useEffect(() => {
    alive.current = true;
    readerStatus().then((s) => { if (alive.current) setFound(s); })
      .catch(() => { if (alive.current) setFound(null); });
    return () => { alive.current = false; window.clearTimeout(hold.current); };
  }, []);

  /** Take one print, for the slot being asked for now. */
  const listen = useCallback(async function listen(which: string) {
    if (!alive.current || !which) return;
    setWaiting(true);
    setSaid("");
    setPoor(false);
    setShot("");
    setScore(null);
    try {
      const print: Print = await takePrint(which);
      if (!alive.current) return;
      // SOMEBODY ASKED FOR A DIFFERENT FINGER WHILE THIS ONE WAS SCANNING.
      // Whatever came back is dropped: a print of the finger they have just
      // said cannot be used is not an answer to the question on the screen.
      if (wanted.current && which !== wanted.current) {
        void listen(wanted.current);
        return;
      }
      // THE PICTURE IS SHOWN AND DROPPED. It is not part of what is sent and
      // it never leaves this component; see the header.
      if (print.image) setShot(print.image);
      if (typeof print.quality === "number") setScore(print.quality);
      if (print.captured && print.template) {
        const keep: Taken = {
          finger: print.finger || which,
          template: print.template,
          format: print.format || "",
          quality: print.quality ?? null,
        };
        rounds.current = 0;
        hold.current = window.setTimeout(() => {
          if (alive.current) setTaken((was) => [...was, keep]);
        }, print.image ? LOOK_AT_IT : 0);
        return;
      }
      setPoor(!!print.retake);
      setSaid(print.message || "No print that time.");
      if (++rounds.current < ROUNDS) {
        hold.current = window.setTimeout(() => {
          if (alive.current) void listen(wanted.current || which);
        }, print.image ? LOOK_AT_IT : 0);
      }
    } catch (err: any) {
      if (alive.current) {
        setSaid(errorText(err, "The reader could not be reached."));
      }
    } finally {
      if (alive.current) setWaiting(false);
    }
  }, []);

  /** Ask for the next finger the moment the last one lands, and start the
   *  first one as soon as there is a reader to start it with. */
  useEffect(() => {
    wanted.current = finger;
    if (!ready || complete || waiting || said) return;
    rounds.current = 0;
    void listen(finger);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, at, finger]);

  /** Which fingers are still available for this slot.
   *
   *  A print already taken cannot be offered again - six records of one finger
   *  is one finger enrolled six times as far as their vault is concerned - and
   *  neither can one this enrolment is already going to ask for later on. */
  const spare = FINGERS.filter(([key]) =>
    !taken.some((t) => t.finger === key)
    && !plan.slice(at + 1).includes(key));

  /** Ask for a different finger in this slot.
   *
   *  THEIR RULE IS SIX RECORDS, NOT SIX PARTICULAR FINGERS. A bandaged thumb,
   *  a scar or an amputation is a substitution rather than the end of the
   *  enrolment - and NH263's own acceptance test asks for the little, ring and
   *  middle finger of each hand, which is a different six from the one this
   *  dialog asks for by default. Both have to be reachable, so the finger is
   *  chosen rather than guessed at.
   *
   *  The default six are the thumbs, index and middle fingers deliberately:
   *  the verification at the counter asks for a right index print, and a
   *  member enrolled on six fingers that do not include it would be refused a
   *  match on every claim they ever make. */
  function chooseFinger(key: string) {
    window.clearTimeout(hold.current);
    rounds.current = 0;
    wanted.current = key;
    setPicking(false);
    setSaid("");
    setPlan((was) => was.map((k, i) => (i === at ? key : k)));
  }

  /** Start the whole enrolment again, dropping every print in hand. */
  function startOver() {
    window.clearTimeout(hold.current);
    rounds.current = 0;
    setRefused("");
    setSaid("");
    setShot("");
    setScore(null);
    setTaken([]);
    setPlan(FINGERS.slice(0, NEEDED).map(([key]) => key));
  }

  /** File the six with the funder. The one network call in this dialog. */
  const file = useCallback(async function file(prints: Taken[]) {
    setFiling(true);
    setRefused("");
    try {
      const answer = await api.post<{
        state: "enrolled" | "refused" | "unavailable";
        enrolled: boolean; records: number; said: string; where?: string;
      }>("/api/claiming/biometric/enrol", {
        medical_aid_id: schemeId,
        member_number: member,
        dependent_code: dependant,
        patient_id: patientId ?? null,
        prints: prints.map((p) => ({
          template: p.template, format: p.format,
          quality: p.quality, finger: p.finger,
        })),
      });
      if (!alive.current) return;
      if (answer.enrolled) { onEnrolled(answer.said); return; }
      setRefused(answer.said || "The funder did not file these prints and "
                               + "gave no reason for it.");
    } catch (err: any) {
      if (alive.current) {
        setRefused(errorText(err, "The funder could not be asked to file "
                                  + "these prints."));
      }
    } finally {
      if (alive.current) setFiling(false);
    }
  }, [schemeId, member, dependant, patientId, onEnrolled]);

  /** The sixth print is the trigger. Nothing to press: the dialog was opened
   *  to do one thing and it has everything it needs to do it. */
  useEffect(() => {
    if (complete && !filing && !refused) void file(taken);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [complete]);

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label="Enrol the member's fingerprints"
         onClick={(e) => {
           if (e.target === e.currentTarget && !waiting && !filing) onClose();
         }}>
      <div className="modal fp-modal" style={{ maxWidth: 380 }}>
        <ModalClose onClose={onClose} />
        <div className="fp-head">
          <h2>Enrol fingerprints</h2>
          <button type="button" className="btn ghost sm" aria-label="Close"
                  onClick={onClose}>
            <X size={14} />
          </button>
        </div>
        <p className="muted">
          {scheme} file {NEEDED} prints per member
          {member ? ` · ${member}${dependant ? `/${dependant}` : ""}` : ""}
        </p>

        {/* WHERE THIS IS UP TO, as the thing itself rather than a percentage.
            Six slots, each named, filling as the prints land. A patient can
            see how many more times they are being asked for a hand. */}
        <ol className="fp-slots">
          {plan.map((key, i) => (
            <li key={`${key}-${i}`}
                className={i < at ? "is-done" : i === at ? "is-now" : ""}>
              <span className="fp-slot-mark" aria-hidden="true">
                {i < at ? <Check size={11} weight="bold" /> : i + 1}
              </span>
              {/* A FILLED SLOT IS NAMED BY THE PRINT IN IT, not by the plan.
                  Swapping a finger that will not read leaves a scan already
                  in flight for the old one, and if that scan lands the slot
                  must say which finger the funder is actually getting. */}
              <span className="fp-slot-name">
                {(() => {
                  const was = i < at ? taken[i]?.finger : "";
                  const which = was || key;
                  return FINGERS.find(([k]) => k === which)?.[1] ?? which;
                })()}
              </span>
            </li>
          ))}
        </ol>

        <div className={`fp-pad${waiting ? " is-waiting" : ""}`}
             aria-live="polite">
          <div className={`fp-window${waiting ? " is-live" : ""}`
                          + `${shot ? " is-shot" : ""}`
                          + `${complete ? " is-done" : ""}`}>
            {shot ? (
              <img className="fp-shot" src={shot}
                   alt="The impression the reader took" />
            ) : (
              <svg className="fp-ridges" viewBox="0 0 300 400" aria-hidden="true">
                {RIDGES.map((d, i) => <path key={i} d={d} />)}
              </svg>
            )}
            <span className="fp-corners" aria-hidden="true">
              <i /><i /><i /><i />
            </span>
          </div>
          <span className="fp-readout">
            {score !== null ? (
              <>
                <b>{score}%</b> quality
                <em>{at} of {NEEDED} taken</em>
              </>
            ) : (
              <>
                <b>{reader?.device_id ? "Sensor live" : "Sensor"}</b>
                <em>{reader?.model || "SecuGen"} · 500 dpi</em>
              </>
            )}
          </span>
          <b>
            {filing ? `Filing with ${scheme}`
              : complete ? "All six taken"
                : waiting ? `${label} on the reader`
                  : reader === undefined ? "Looking for the reader"
                    : ready ? `${label} next`
                      : "No reader on this till"}
          </b>
          {reader && !ready && reader.message && (
            <span className="muted small">{reader.message}</span>
          )}
          {/* NO READER, NO ENROLMENT, AND NOTHING ELSE BREAKS. Said as the
              fact rather than as the name of a program nobody at a counter
              has heard of - and the claim still goes, on whatever terms the
              funder sets for a member with no print on record. */}
          {reader === null && (
            <span className="muted small">
              Nothing on this machine can reach a reader, so nobody can be
              enrolled here. On a till, open This Till to see what is missing.
            </span>
          )}
        </div>

        {said && !waiting && !complete && (
          <p className={`fin-note ${poor ? "is-warn" : "is-bad"}`}>
            <Warning size={13} weight="fill" /><span>{said}</span>
          </p>
        )}
        {/* THEIR REFUSAL, WITH THE PRINTS STILL IN HAND. The commonest one is
            a fund code missing from this pharmacy's own routing, which is
            fixed in another screen and then retried - and putting the patient
            through six more scans to find that out would be this software
            charging them for its own configuration. */}
        {refused && (
          <p className="fin-note is-bad">
            <Warning size={13} weight="fill" /><span>{refused}</span>
          </p>
        )}

        <div className="modal-actions fp-actions">
          {refused ? (
            <>
              <button type="button" className="secondary" onClick={startOver}>
                Take them again
              </button>
              <button type="button" disabled={filing}
                      onClick={() => void file(taken)}>
                {filing ? "Filing…" : "Send these again"}
              </button>
            </>
          ) : (
            ready && !complete && !waiting && (
              <>
                <button type="button" className="secondary"
                        onClick={() => setPicking((on) => !on)}>
                  Use another finger
                </button>
                <button type="button" onClick={() => {
                  rounds.current = 0;
                  void listen(finger);
                }}>
                  Scan again
                </button>
              </>
            )
          )}
        </div>

        {/* WHICH FINGER THIS SLOT TAKES, where it is not the one asked for.
            A bandage, a scar or an amputation is a substitution rather than
            the end of the enrolment, and NH263's own acceptance test asks for
            a different six from the default - the little, ring and middle
            finger of each hand - so every finger has to be reachable. Offered
            while the sensor is still watching as well, because the moment a
            dispenser realises a thumb is wrapped is in the middle of a
            thirty-second timeout. */}
        {ready && !complete && (
          picking ? (
            <div className="seg fp-fingers fp-ten" role="radiogroup"
                 aria-label="Which finger this one takes">
              {spare.map(([key, name]) => (
                <button key={key} type="button" role="radio"
                        aria-checked={finger === key}
                        className={finger === key ? "on" : ""}
                        onClick={() => chooseFinger(key)}>
                  {name}
                </button>
              ))}
            </div>
          ) : (
            <button type="button" className="fp-other"
                    onClick={() => setPicking(true)}>
              {label} · use another finger for this one
            </button>
          )
        )}
      </div>
    </div>
  );
}
