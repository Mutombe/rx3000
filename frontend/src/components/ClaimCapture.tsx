/** The claim capture result, on the console where the claim was made.
 *
 *  WHAT THIS REPLACED
 *
 *  A dispensing that raised a claim used to end in a toast and a one-line
 *  bar: "Dispensed · RX261000418 · $26.00 to collect". Everything else the
 *  funder said arrived in the same reply and went nowhere — the transaction
 *  number, the line they cut, the warning that the amount exceeded their
 *  tariff, the message asking for the prescription to be linked. A pharmacist
 *  who wanted any of it had to open the funder's own portal on another
 *  machine and find the claim again.
 *
 *  So this is their Claim Capture Result screen, on our console, in our
 *  words. The shape is deliberately theirs — the people using this already
 *  read that screen every day and two orders for the same facts is one more
 *  thing to learn for nothing. What is ours: the medicines by name rather
 *  than by consumable code, their message codes written out as the thing to
 *  go and do, and the money read as three figures rather than six boxes.
 *
 *  WHAT IT IS NOT
 *
 *  It is not a receipt and it is not the claim. `Print claim` is the funder's
 *  sheet and `Claim copy` is the certified copy for the file; both are PDFs
 *  with their own renderers. This is the screen you read before deciding
 *  which of them you need, or whether to take the whole thing back.
 *
 *  NOTHING HERE IS A DASH. A claim that never reached a funder, one settled
 *  in this pharmacy, one raised before any of this existed: all three have no
 *  capture result and all three are different. The server says which, in a
 *  sentence, and that sentence is what this draws.
 */
import { useState } from "react";
import {
  ArrowClockwise, ArrowUUpLeft, ArrowsClockwise, Check, Info, PencilSimple,
  Trash, Warning, XCircle,
} from "@phosphor-icons/react";
import { api, errorText, fmtDateTime, money } from "../api";
import BusyButton from "./BusyButton";
import PrescriberEdit from "./PrescriberEdit";

export type CaptureLine = {
  line_number: number;
  code: string;
  description: string;
  icd10: string;
  quantity: number | null;
  gross: number | null;
  /** What the funder priced the line at, where that is not what was asked
   *  for. A line cut to their tariff before adjudication used to look like a
   *  line paid in full, because only our own figure was shown. */
  their_gross: number | null;
  nett: number | null;
  patient_pays: number | null;
  status: string;
  said: string;
  funder_reference: string;
  /** The rest of their Total Values for this line - levy, discount, generic
   *  surcharge, the amount above their price, the fees. Twelve fields come
   *  back per line and two of them were being kept, so a short paid line
   *  could be shown as short paid and never as short paid BY WHAT. */
  values: { name: string; amount: number }[];
};

export type CaptureMessage = {
  code: string;
  kind: string;
  said: string;
  theirs: string;
};

export type Capture = {
  claim_id: number;
  sale_id: number;
  sale_number: string;
  prescription_id: number | null;
  patient: string;
  patient_id: number | null;
  funder: string;
  funder_code: string;
  status: string;
  said: string;
  from_the_funder: boolean;
  simulated: boolean;
  claim_number: string;
  provider_number: string;
  member_number: string;
  suffix: string;
  transaction_number: string;
  group_practice_number: string;
  /** Whether the funder was told this was a test.
   *
   *  A rehearsal looks exactly like a claim here otherwise: NH263 accept one
   *  marked as a test, answer it with a transaction number and approved
   *  amounts, and pay none of it. Read off the claim, so a result opened
   *  after going live still says what it was when it was filed. Optional for
   *  an older server. */
  filed_as_test?: boolean;
  response_code: string;
  response_said: string;
  authorisation: string;
  captured_at: string | null;
  reversed_at: string | null;
  reversal_reason: string;
  totals: {
    currency: string;
    gross: number | null;
    nett: number | null;
    patient_pays: number | null;
    levy: number | null;
    dispensing_fee: number | null;
    professional_fee: number | null;
    discount: number | null;
  };
  messages: CaptureMessage[];
  lines: CaptureLine[];
  nothing_from_the_funder: string;
  /** The same answer split back into the messages it was joined from. A
   *  funder sends several at once and only one of them is the thing to act
   *  on; joined with semicolons that one is impossible to find, so they are
   *  numbered. Optional, for a server that predates them. */
  nothing_points?: string[];
  /** Which of their messages would correct this claim. "send" for one nobody
   *  is holding, "amend" for one a funder has accepted in whole or in part,
   *  "none" where neither applies. */
  may_correct?: "send" | "amend" | "none";
  /** The prescriber the funder adjudicates this against, as the record that
   *  can be opened and corrected - which is the answer to their NX0309. */
  prescriber?: {
    id: number; name: string; ahfoz_number: string;
    practice_number: string; phone: string;
  };
  may_reverse: boolean;
  /** How much paper already stands against this claim. On the result so the
   *  console's Attach script button can say "done" rather than say nothing
   *  to a dispenser who still has the page in their hand. */
  documents: number;
};

/** What the claim's state means for the money, as a word and a colour.
 *
 *  The funder's response code is one letter and the claim's status is one
 *  word, and neither of them says what a dispenser needs to know, which is
 *  whether anybody is going to pay. Said here once rather than in three
 *  places down the file.
 */
function standing(c: Capture): { tone: string; word: string } {
  const status = (c.status || "").toLowerCase();
  if (c.reversed_at || status === "reversed")
    return { tone: "is-reversed", word: "Reversed" };
  if (status === "rejected") return { tone: "is-refused", word: "Rejected" };
  if (status === "deferred") return { tone: "is-held", word: "Held here" };
  if (status === "partial") return { tone: "is-part", word: "Accepted in part" };
  if (status === "approved") return { tone: "is-paid", word: "Accepted" };
  if (status === "submitted") return { tone: "is-part", word: "With the funder" };
  return { tone: "is-part", word: c.response_said || "Sent" };
}

function Fact({ label, value }: { label: string; value: string }) {
  // A fact with nothing in it is not drawn at all. The alternative is a label
  // over an empty box, which reads as a field somebody failed to fill in
  // rather than as one this funder does not use.
  if (!value.trim()) return null;
  return (
    <div className="cap-fact">
      <span className="cap-fact-label">{label}</span>
      <span className="cap-fact-value">{value}</span>
    </div>
  );
}

function Money({ label, amount, currency, big }: {
  label: string; amount: number | null; currency: string; big?: boolean;
}) {
  if (amount === null || amount === undefined) return null;
  return (
    <div className={`cap-money${big ? " is-big" : ""}`}>
      <span className="cap-money-label">{label}</span>
      <span className="cap-money-value">{money(amount, currency || undefined)}</span>
    </div>
  );
}

const ICON = {
  refused: <XCircle size={13} weight="fill" />,
  warning: <Warning size={13} weight="fill" />,
  information: <Info size={13} weight="fill" />,
};

export default function ClaimCapture({ capture, onClear, onCorrected }: {
  capture: Capture;
  onClear: () => void;
  /** Handed the new capture after a correction, so the console redraws the
   *  funder's second answer rather than the first one. */
  onCorrected?: (next: Capture) => void;
}) {
  const [showTheirs, setShowTheirs] = useState(false);
  const how = standing(capture);
  const t = capture.totals;
  const currency = t.currency || "";
  const points = capture.nothing_points || [];

  // WHICH LINES ARE BEING LEFT OFF. Held here and not on the server until the
  // moment it is sent, because a dispenser ticking a line is thinking, not
  // deciding: the claim at the funder does not change until they say so.
  const [dropped, setDropped] = useState<number[]>([]);
  const [fixing, setFixing] = useState(false);
  const [why, setWhy] = useState<number | null>(null);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState("");
  const correcting = capture.may_correct || "none";
  const canEdit = correcting !== "none" && !capture.reversed_at;

  const drop = (n: number) =>
    setDropped((on) => (on.includes(n) ? on.filter((x) => x !== n) : [...on, n]));

  async function sendAgain() {
    setSending(true);
    setFailed("");
    try {
      const next = await api.post<{ capture: Capture }>(
        `/claiming/capture/${capture.claim_id}/correct`,
        { drop: dropped, reason: "" });
      setDropped([]);
      if (next?.capture && onCorrected) onCorrected(next.capture);
    } catch (err) {
      setFailed(errorText(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <div className={`cap ${how.tone}`} aria-label="Claim capture result">
      <div className="cap-head">
        <div className="cap-head-what">
          <span className={`cap-badge ${how.tone}`}>{how.word}</span>
          <h3>
            {capture.funder || "The scheme"}
            {capture.response_code && (
              <span className="cap-code" title="The funder's own response code">
                {capture.response_code}
              </span>
            )}
          </h3>
          <span className="cap-who">
            {capture.patient}
            {capture.sale_number && ` · ${capture.sale_number}`}
          </span>
        </div>
        {/* NO BUTTONS HERE. What to do about a capture - reverse it, print
            it, file the copy - is on the bar at the foot of the console,
            which is where every other action on this screen lives and where
            Finish was standing a second ago. A result that carried its own
            buttons would have the console offering actions in two places and
            the dispenser looking in both. */}
      </div>

      {capture.simulated && (
        <p className="cap-note is-warn">
          <Warning size={13} weight="fill" />
          <span>
            Adjudicated by the claims simulator. No funder has seen this and
            nothing here is owed by anybody.
          </span>
        </p>
      )}
      {!capture.from_the_funder && capture.nothing_from_the_funder && (
        <div className="cap-note">
          <Info size={13} weight="fill" />
          {/* ONE POINT READS AS A SENTENCE; SEVERAL READ AS A LIST.
              A funder answering with four messages used to arrive as one
              paragraph joined by semicolons, with the single refusal that
              stopped the claim buried in the middle of three notes about the
              test environment. Numbered, a dispenser can say "the second
              one" to the funder and be understood. */}
          {points.length > 1 ? (
            <div>
              <span>{capture.nothing_from_the_funder}</span>
              <ol className="cap-points">
                {points.map((point, at) => <li key={at}>{point}</li>)}
              </ol>
            </div>
          ) : (
            <span>
              {capture.nothing_from_the_funder}
              {points.length === 1 && ` ${points[0]}`}
            </span>
          )}
        </div>
      )}
      {capture.reversed_at && (
        <p className="cap-note is-warn">
          <ArrowUUpLeft size={13} weight="bold" />
          <span>
            Reversed {fmtDateTime(capture.reversed_at)}
            {capture.reversal_reason && `: ${capture.reversal_reason}`}
          </span>
        </p>
      )}

      {/* THE MONEY FIRST, because it is the only part everybody reads. The
          funder's own screen puts six boxes in a row at the same size; what
          a pharmacist is looking for is what the scheme pays and what the
          patient owes, and the rest is detail behind them. */}
      <div className="cap-monies">
        <Money label="Claimed" amount={t.gross} currency={currency} />
        <Money label={`${capture.funder || "Scheme"} pays`} amount={t.nett}
               currency={currency} big />
        <Money label="Patient pays" amount={t.patient_pays} currency={currency} big />
        <Money label="Levy" amount={t.levy || null} currency={currency} />
        <Money label="Dispensing fee" amount={t.dispensing_fee || null} currency={currency} />
        <Money label="Professional fee" amount={t.professional_fee || null} currency={currency} />
      </div>

      <div className="cap-facts">
        <Fact label="Claim number" value={capture.claim_number} />
        <Fact label="Transaction" value={capture.transaction_number} />
        <Fact label="Member" value={capture.member_number
          + (capture.suffix ? ` · ${capture.suffix}` : "")} />
        <Fact label="Fund" value={capture.funder_code} />
        {/* ONLY WHERE A FUNDER ACTUALLY ANSWERED. A claim settled in this
            pharmacy was not filed with anybody, as a test or otherwise, and
            the sentence above the table already says so - tagging it here as
            well would be two different facts wearing one label. */}
        {capture.from_the_funder && (
          <Fact label="Filed as"
                value={capture.filed_as_test === false
                  ? "A real claim"
                  : "A test - the funder will not pay it"} />
        )}
        <Fact label="Practice" value={capture.provider_number} />
        {/* THE PRESCRIBER, AND A WAY INTO THE RECORD. Drawn like the other
            facts and not like a button, because most of the time it is just
            another fact; the pencil only matters on the day their register
            does not know the number. */}
        {capture.prescriber?.id ? (
          <div className="cap-fact">
            <span className="cap-fact-label">Prescriber</span>
            <span className="cap-fact-value">
              {capture.prescriber.name || "Not named"}
              {capture.prescriber.ahfoz_number
                ? ` · AHFoZ ${capture.prescriber.ahfoz_number}`
                : " · no AHFoZ number on file"}
              <button type="button" className="cap-fix"
                      title="Correct this prescriber's details"
                      onClick={() => setFixing(true)}>
                <PencilSimple size={12} weight="bold" />
              </button>
            </span>
          </div>
        ) : null}
        <Fact label="Group practice" value={capture.group_practice_number} />
        <Fact label="Authorisation" value={capture.authorisation} />
        <Fact label="Captured"
              value={capture.captured_at ? fmtDateTime(capture.captured_at) : ""} />
      </div>

      {capture.messages.length > 0 && (
        <div className="cap-said">
          <h4>
            What {capture.funder || "the funder"} said
            {capture.messages.some((m) => m.theirs && m.theirs !== m.said) && (
              <button type="button" className="linkish"
                      onClick={() => setShowTheirs((on) => !on)}>
                {showTheirs ? "Our words" : "Their words"}
              </button>
            )}
          </h4>
          <ul>
            {capture.messages.map((m, at) => (
              <li key={`${m.code}-${at}`} className={`cap-msg is-${m.kind}`}>
                {/* NUMBERED ONLY WHERE THERE IS MORE THAN ONE. A single
                    message numbered "1." reads as a list somebody forgot to
                    finish; four of them unnumbered cannot be referred to at
                    all, by the pharmacy or by the funder on the phone. */}
                {capture.messages.length > 1 && (
                  <span className="cap-msg-no">{at + 1}</span>
                )}
                {ICON[m.kind as keyof typeof ICON] ?? ICON.information}
                {m.code && <span className="cap-msg-code">{m.code}</span>}
                <span>{(showTheirs && m.theirs) || m.said || m.theirs}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* THE LAST TWO COLUMNS ARE THE FUNDER'S ANSWER, so they are drawn
          only where there is one. They used to be ruled whatever had
          happened, with "not said" on every row of a claim nobody had been
          asked about - a table that reads as a fault rather than as a claim
          settled here. What a locally answered claim knows is the claim's own
          total, which is above, and the sentence under the table says so. */}
      {capture.lines.length > 0 && (
        <table className={`dt cap-lines${capture.from_the_funder ? "" : " is-ours"}`}>
          <thead>
            <tr>
              <th>Medicine</th>
              <th className="num">Qty</th>
              <th className="num">Claimed</th>
              {capture.from_the_funder && <th className="num">Scheme pays</th>}
              {capture.from_the_funder && <th className="num">Patient pays</th>}
              {canEdit && <th className="num" aria-label="Leave off" />}
            </tr>
          </thead>
          <tbody>
            {capture.lines.map((line) => (
              <tr key={line.line_number}
                  className={`${line.status === "REJECTED" ? "is-refused" : ""}`
                    + `${dropped.includes(line.line_number) ? " is-dropped" : ""}`}>
                <td>
                  <b>{line.description || `Line ${line.line_number}`}</b>
                  {line.code && <span className="cap-nappi">{line.code}</span>}
                  {/* The funder's word about THIS line, under it. On their
                      screen it is a row of its own in a second table and the
                      medicine it belongs to is three columns away. */}
                  {/* WHY THIS LINE WENT THE WAY IT DID, on the line itself.
                      It was drawn as a sentence under the medicine, which is
                      right when there is one line and unreadable when there
                      are eight. As a marker it is the same information at a
                      glance, and the sentence is a hover or a tap away. */}
                  {line.said && (
                    <button type="button" className="cap-line-why"
                            title={line.said}
                            aria-label={`Why: ${line.said}`}
                            onClick={() => setWhy(
                              why === line.line_number ? null : line.line_number)}>
                      <Info size={12} weight="fill" />
                      <span>Why</span>
                    </button>
                  )}
                  {line.said && why === line.line_number && (
                    <span className="cap-line-said">{line.said}</span>
                  )}
                  {/* WHAT TOOK THE MONEY OFF THIS LINE. A levy, a discount,
                      a surcharge for the brand, an amount above their own
                      price: all of it comes back per line and none of it was
                      kept. Only the figures they actually put something in,
                      because a funder answering nought on a fee has told us
                      nothing worth a row. */}
                  {(line.values || []).some((v) => v.amount) && (
                    <span className="cap-line-values">
                      {line.values.filter((v) => v.amount).map((v) => (
                        <span key={v.name}>
                          {v.name} {money(v.amount, currency || undefined)}
                        </span>
                      ))}
                    </span>
                  )}
                </td>
                <td className="num">{line.quantity ?? ""}</td>
                <td className="num">
                  {line.gross === null ? "" : money(line.gross, currency || undefined)}
                  {/* Their price for it, where they priced it differently. */}
                  {line.their_gross != null && line.gross != null
                    && Math.abs(line.their_gross - line.gross) >= 0.005 && (
                    <span className="cap-line-theirs">
                      they allowed {money(line.their_gross, currency || undefined)}
                    </span>
                  )}
                </td>
                {capture.from_the_funder && (
                  <td className="num">
                    {line.nett === null
                      ? <span className="muted">not said</span>
                      : money(line.nett, currency || undefined)}
                  </td>
                )}
                {capture.from_the_funder && (
                  <td className="num">
                    {line.patient_pays === null
                      ? <span className="muted">not said</span>
                      : money(line.patient_pays, currency || undefined)}
                  </td>
                )}
                {/* LEAVING A LINE OFF IS NOT DELETING IT. The medicine has
                    been handed over; what changes is who is being asked to
                    pay for it. So the row stays, struck through, and comes
                    back with the same button - a dispenser who drops the
                    wrong one has not lost anything. */}
                {canEdit && (
                  <td className="num">
                    <button type="button" className="cap-drop"
                            aria-pressed={dropped.includes(line.line_number)}
                            title={dropped.includes(line.line_number)
                              ? "Put this medicine back on the claim"
                              : "Leave this medicine off and let the patient pay it"}
                            onClick={() => drop(line.line_number)}>
                      {dropped.includes(line.line_number)
                        ? <ArrowUUpLeft size={13} weight="bold" />
                        : <Trash size={13} weight="bold" />}
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {capture.lines.length > 0 && !capture.from_the_funder && (
        <p className="cap-line-note">
          What the scheme carries and what the patient owes are the figures at
          the top, for the claim as a whole. There is no split per medicine:
          the levy is charged on the claim, not on each line, so a column of
          per-medicine figures here would be made up.
        </p>
      )}

      {/* SEND IT AGAIN, AND SAY WHICH OF THEIR MESSAGES THAT IS.
          A rejected claim is held by nobody, so it goes as an ordinary claim.
          One the funder has accepted, in whole or in part, is replaced by
          their amendment - section 6.5, linked to the original - rather than
          reversed and refiled, which would leave two documents at the funder
          for one dispensing. The button says which, because a pharmacist is
          entitled to know what is about to be sent in their name. */}
      {canEdit && (
        <div className="cap-correct">
          <span className="cap-correct-says">
            {correcting === "amend"
              ? `${capture.funder || "The funder"} is holding this claim. `
                + "Sending it again amends what they hold."
              : "Nothing is at the funder. Correct what was wrong and send it."}
            {dropped.length > 0 && ` ${dropped.length} medicine`
              + `${dropped.length === 1 ? "" : "s"} left off, for the patient `
              + "to pay."}
          </span>
          <BusyButton className="btn secondary" busyLabel="Sending…"
                      disabled={sending}
                      onClick={sendAgain}>
            {correcting === "amend"
              ? <><ArrowsClockwise size={13} weight="bold" /> Amend the claim</>
              : <><ArrowClockwise size={13} weight="bold" /> Send it again</>}
          </BusyButton>
        </div>
      )}
      {failed && <p className="cap-note is-warn">
        <Warning size={13} weight="fill" /><span>{failed}</span>
      </p>}

      {fixing && capture.prescriber?.id && (
        <PrescriberEdit who={capture.prescriber}
                        onClose={() => setFixing(false)}
                        onSaved={() => setFixing(false)} />
      )}

      <p className="cap-clear">
        <Check size={12} weight="bold" />
        <span>
          New script, or Esc, clears this and starts the next one.
        </span>
        <button type="button" className="linkish" onClick={onClear}>Clear now</button>
      </p>
    </div>
  );
}
