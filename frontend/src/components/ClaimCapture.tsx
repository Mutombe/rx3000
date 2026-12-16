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
  ArrowUUpLeft, CaretRight, Check, Copy, Info, Trash, Warning, XCircle,
} from "@phosphor-icons/react";
import { fmtDateTime, money } from "../api";
import { NOT_SET, writeBasket } from "../basketText";
import { useToast } from "./Toast";

export type CaptureLine = {
  line_number: number;
  code: string;
  /** Which row of this pharmacy's catalogue the line is, where that could be
   *  established. A funder's reply names the medicine in the funder's own
   *  vocabulary — their code, their restatement of the description — and
   *  neither identifies a product here. Without it this screen can show a
   *  medicine and cannot say which one, which is the question behind every
   *  use of the result. Absent on a server that predates it and on a reply
   *  whose numbering did not survive the round trip. */
  product_id?: number | null;
  description: string;
  icd10: string;
  /** What the label said, taken from what we sent rather than from the
   *  funder's reply. This screen is the last place a dispensed basket exists,
   *  and a basket copied off it used to paste back with no directions on any
   *  line. Absent on a server that predates it, and on a capture read from a
   *  claim raised before it. */
  directions?: string;
  quantity: number | null;
  gross: number | null;
  /** What the funder priced the line at, where that is not what was asked
   *  for. A line cut to their tariff before adjudication used to look like a
   *  line paid in full, because only our own figure was shown. */
  their_gross: number | null;
  nett: number | null;
  patient_pays: number | null;
  /** Whether the share above is this pharmacy's own price for the line rather
   *  than a figure the funder sent. A refused medicine is the patient's to
   *  pay in full, and the funder never says so: they answer about their own
   *  share. Optional, for a server that predates it. */
  patient_pays_is_ours?: boolean;
  status: string;
  said: string;
  /** Whether the funder answered THIS line, which is a different question
   *  from what it allowed on it. A line that came back with no figures at
   *  all used to be stored as paid, because nought is not less than nought.
   *  BonVie refused a claim of ZWG 10,008.02 whole and all three medicines
   *  on it read as paid, MIRENA included. */
  answered: boolean;
  /** Whether the sentence against this line is the claim's rather than the
   *  line's own. A funder that refuses the claim and says why once leaves
   *  every line wordless, and borrowing that sentence without saying whose
   *  it is reads as a finding about this medicine. */
  said_is_about_the_claim: boolean;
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

/** A medicine on this dispensing that no funder was asked about.
 *
 *  Either the dispenser unticked it at the pay-and-dispense step, or there is
 *  no medical aid on the sale at all. It is NOT a claim line: nothing here
 *  went anywhere, and `gross` is in the till's own money and never the
 *  fund's. See `claim_capture.cash_lines`.
 */
export type CashLine = {
  line_number: number;
  product_id: number | null;
  description: string;
  quantity: number;
  gross: number;
  /** Why it is cash. "Cash" is the conclusion; this is the argument. */
  reason: string;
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
  /** Whether a person typed this in off the funder's own screen, rather than
   *  our gateway having been answered. Read BEFORE `from_the_funder` - see
   *  `badge` - because a manual claim is genuinely answered and genuinely
   *  unverified here, and those are both things the reader has to know.
   *  Optional, for a server that predates it. */
  recorded_by_hand?: boolean;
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
  /** The medicines nobody was asked about, for the bottom of the same table.
   *
   *  ONE TABLE AND NOT TWO. A dispenser reading this page is answering one
   *  question - what happened to this script - and a script part on the aid
   *  and part at the till is one script. Drawn as its own section under the
   *  claim lines so nothing here can ever be mistaken for something a funder
   *  said: no scheme-pays figure, and the patient's share is the whole of it.
   *
   *  Optional, for a server that predates it. */
  cash_lines?: CashLine[];
  /** The money those figures are in: the till's, always. */
  cash_currency?: string;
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
    /** Whether the patient's share above is this pharmacy's figure rather
     *  than the funder's. True where the funder refused the claim and named
     *  no share of their own: they pay nothing, so the patient pays it all,
     *  and that follows from the refusal rather than from anything they
     *  said. Optional, for a server that predates it. */
    patient_pays_is_ours?: boolean;
    /** What was billed. Their echo of it comes back nought on a refusal, and
     *  "Claimed 0.00" on a claim for 1.56 is wrong about the one figure this
     *  screen is certain of. Optional, for an older server. */
    asked_for?: number | null;
    /** What the patient owes in the money the TILL takes, where the fund
     *  settles in another one. Every other figure on this panel is the
     *  fund's, correctly — it is the claim — and on a ZiG fund in a dollar
     *  shop that is the rate out from what somebody is about to be asked
     *  for: ZWG 944.60 against USD 26.99 on CLM261200048. Absent where the
     *  two monies are the same, and on a server that predates it. */
    patient_pays_base?: number | null;
    /** The money the line above is in. */
    base_currency?: string;
    levy: number | null;
    dispensing_fee: number | null;
    professional_fee: number | null;
    discount: number | null;
  };
  messages: CaptureMessage[];
  /** THE REST OF THEIR HEADER FIGURES, where they filled any of them in.
   *
   *  Their Record 14 is twelve fields and four of them were read, so a claim
   *  cut at the header had nowhere to say what took the money off it. Each
   *  amount is null where that funder sent nothing under that name, which is
   *  different from their having answered nought. Optional, for a server that
   *  predates it. */
  header_values?: { name: string; amount: number | null }[];
  /** WHETHER THEIR MONEY CAME BACK PER MEDICINE AT ALL.
   *
   *  Alliance Health Options answer line by line. BonVie adjudicate the
   *  SERVICE and send noughts on every medicine beneath it - observed on
   *  CLM261000054, 26 October 2026, where a claim they paid ZWG1,425.30 of
   *  came back with six rows of nought. False means the two funder columns
   *  have nothing in them for any row, so they are not ruled at all and one
   *  sentence says why. Optional, for a server that predates it. */
  money_per_line?: boolean;
  lines: CaptureLine[];
  nothing_from_the_funder: string;
  /** The same answer split back into the messages it was joined from. A
   *  funder sends several at once and only one of them is the thing to act
   *  on; joined with semicolons that one is impossible to find, so they are
   *  numbered. Optional, for a server that predates them. */
  nothing_points?: string[];
  /** What this funder has already been sent today that is on this claim too,
   *  where they are not holding that claim now. Said and not acted on: a
   *  refused claim is corrected and sent again as a matter of course, and
   *  BonVie refused the same dispensing six times on 25 October 2026 through
   *  a new claim number and a successful reversal both. Optional, for a
   *  server that predates it. */
  seen_before?: string;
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

/** What happened to one medicine, in a word a dispenser already uses.
 *
 *  THE LINE IS THE UNIT A CLAIM IS ARGUED ABOUT. NH263's 6.2 says the funder
 *  "may accept, partially accept, or reject", and the row was showing none of
 *  that: it tinted red on a refusal and otherwise looked settled, so a pended
 *  line and a line the funder never mentioned both read as money received.
 *
 *  `NOT_SAID` is deliberately not called refused. A funder that answers
 *  nothing about a medicine has not refused it, and a pharmacy that writes it
 *  off has given away a line it could still have been paid for.
 */
const LINE_VERDICT: Record<string, string> = {
  PAID: "Paid",
  PART_PAID: "Paid in part",
  REJECTED: "Refused",
  PENDED: "With the funder",
  NOT_SAID: "Not answered",
};

/** The row's tone for each of those, so the colour and the word agree. */
const LINE_TONE: Record<string, string> = {
  PAID: "",
  PART_PAID: "is-short",
  REJECTED: "is-refused",
  PENDED: "is-pended",
  NOT_SAID: "is-unanswered",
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

  // NOBODY'S VERDICT BUT OURS, SAID IN THE BADGE AND NOT ONLY UNDERNEATH IT.
  //
  // `from_the_funder` is false when this claim was worked out in this
  // pharmacy - the scheme has no fund code, no adapter is registered, the
  // currency does not match - and the sentence that says so is already drawn
  // below. The badge was not reading it, so a claim no funder had seen was
  // headed "Accepted" in green, with "Transaction: None recorded" beside it
  // and the explanation three lines down. The badge is what is read first,
  // and a green Accepted is a statement the scheme never made.
  //
  // AND "SETTLED HERE" WAS STILL THE WRONG WORD, which is the second half of
  // the same fault. This read "Settled here" and "Part settled here" for a
  // day. Nothing was settled: a pharmacy cannot settle a claim, only the
  // funder who owes the money can, and no money had moved. The engine no
  // longer produces these statuses at all - a claim nobody was asked is HELD
  // now, so it arrives here as `deferred` - and these three lines answer for
  // the rows raised before that, which keep the status they were written
  // with. For those, "Nobody was asked" is the whole of what is true.
  // A CLAIM THE PHARMACY RAISED ON THE FUNDER'S OWN PLATFORM, READ FIRST.
  //
  // This has to come above the `from_the_funder` test below, and the order
  // is the whole point. A manual claim IS answered - the funder allowed
  // money and the patient owes the rest - but our gateway was never asked,
  // so `from_the_funder` is false and the next branch would head it "Nobody
  // was asked" over figures a funder really did pay.
  //
  // Nor can it read "Accepted": a green Accepted is a statement OUR switch
  // got an answer, and nothing here verified any of this. Somebody typed it
  // off another screen, and six weeks later, looking at a short payment,
  // that is the first thing anybody needs to know.
  if (c.recorded_by_hand) {
    if (status === "rejected")
      return { tone: "is-refused", word: "Refused · recorded by hand" };
    if (status === "partial")
      return { tone: "is-manual", word: "Part paid · recorded by hand" };
    return { tone: "is-manual", word: "Recorded by hand" };
  }

  if (!c.from_the_funder) {
    if (status === "approved" || status === "partial")
      return { tone: "is-ours", word: "Nobody was asked" };
    if (status === "rejected") return { tone: "is-refused", word: "Refused here" };
  }

  if (status === "rejected") return { tone: "is-refused", word: "Rejected" };
  if (status === "deferred") return { tone: "is-held", word: "Held here" };
  if (status === "partial") return { tone: "is-part", word: "Accepted in part" };
  if (status === "approved") return { tone: "is-paid", word: "Accepted" };
  if (status === "submitted") return { tone: "is-part", word: "With the funder" };
  return { tone: "is-part", word: c.response_said || "Sent" };
}

/* `Fact` stood here and is gone with the strip of eight it drew. The three
   numbers that survived are stacked beside the money as a <dl>, which is
   what they are: three labels and three values, read down rather than
   across. */

function Money({ label, amount, currency, big, ours }: {
  label: string; amount: number | null; currency: string; big?: boolean;
  /** Said under the figure where it is this pharmacy's and not the funder's.
   *  Every other figure on this panel came back from the medical aid, so one
   *  that did not has to say so where it stands rather than in a legend
   *  somebody has to go and find. */
  ours?: string;
}) {
  if (amount === null || amount === undefined) return null;
  return (
    <div className={`cap-money${big ? " is-big" : ""}`}>
      <span className="cap-money-label">{label}</span>
      <span className="cap-money-value">{money(amount, currency || undefined)}</span>
      {ours && <span className="cap-money-ours">{ours}</span>}
    </div>
  );
}

const ICON = {
  refused: <XCircle size={13} weight="fill" />,
  warning: <Warning size={13} weight="fill" />,
  information: <Info size={13} weight="fill" />,
};

export default function ClaimCapture({ capture, onClear, dropped = [],
                                       onDrop, onDispenseAgain }: {
  capture: Capture;
  onClear: () => void;
  /** Put the same medicines on a fresh script, which is the counter's answer
   *  to a claim refused over one code. It stands here, beside Clear now,
   *  rather than on the console's bar: the bar carries what to do about THIS
   *  claim - amend it, reverse it, print it - and this is the one act that
   *  abandons it and starts another. Absent on a server or a caller that
   *  cannot do it, so the sentence reads the same as it always did. */
  onDispenseAgain?: () => void;
  /** Which medicines are being left off, and the tick that changes it. Held
   *  by the console rather than here, because the button that acts on them
   *  now stands on the console's own bar beside Print claim: one action, one
   *  owner. The table still draws the ticks, which is where a dispenser is
   *  looking when they decide. */
  dropped?: number[];
  onDrop?: (lineNumber: number) => void;
}) {
  const [showTheirs, setShowTheirs] = useState(false);
  /* WHAT THE FUNDER SAID IS SHUT UNTIL IT IS ASKED FOR. The medicines and
     their figures are what this screen is for and the funder's notes were
     pushing the table down the page. Closed, the one message that decided
     the claim still shows on the header's own line - a refusal nobody opened
     is a refusal nobody acted on - and the rest is a press away. */
  const [sayMore, setSayMore] = useState(false);
  const how = standing(capture);
  const t = capture.totals;
  const currency = t.currency || "";
  const points = capture.nothing_points || [];

  /** WHETHER TO RULE THE TWO FUNDER COLUMNS AT ALL.
   *
   *  They are the funder's answer, so they need a funder AND a funder who
   *  answered per medicine. BonVie do not: they adjudicate the service and
   *  send nought on every medicine under it, which drew six rows of ZWG0.00
   *  beneath a claim they had paid. `!== false` because a server that
   *  predates the field has not said either way, and the columns are what
   *  that server has always drawn. */
  const perLine = capture.from_the_funder && capture.money_per_line !== false;

  const [why, setWhy] = useState<number | null>(null);
  const toast = useToast();

  /** This claim's medicines as a block of text, on the clipboard.
   *
   *  THIS SCREEN IS THE LAST PLACE THE BASKET EXISTS.
   *
   *  The console that built it has been cleared — that is what this result
   *  replaces — so once this goes, the only record of what was dispensed and
   *  at what is a sale somebody has to go and find. Anybody rehearsing a
   *  funder's integration sends the same basket four or five times in an
   *  afternoon, and until now each send meant retyping six medicines, six
   *  diagnoses and six prices, which is six chances to send a different claim
   *  from the one being tested.
   *
   *  So it writes the same block the console does, with the funder's own
   *  answer per medicine added as columns of its own: their code, their
   *  verdict, their sentence and their two figures. The console reads back
   *  the columns it knows and ignores the rest, so a basket copied from a
   *  refusal pastes straight into the next attempt — and the funder's reasons
   *  travel with it for whoever is reading the paste rather than pasting it.
   */
  async function copyLines() {
    const text = writeBasket(
      [capture.patient, capture.funder, capture.claim_number,
       capture.sale_number,
       capture.captured_at ? fmtDateTime(capture.captured_at) : ""]
        .map((p) => (p || "").trim()).filter(Boolean).join(" · "),
      capture.lines.map((line) => {
        const qty = Math.max(1, Number(line.quantity || 1));
        return {
          productId: Number(line.product_id || 0),
          name: line.description,
          quantity: qty,
          each: line.gross === null || line.gross === undefined
            ? undefined : Number(line.gross) / qty,
          icd10: line.icd10,
          // THE DIRECTIONS TRAVEL. They were the one thing the console writes
          // and this screen did not, so a basket copied from a refusal pasted
          // back with the medicines, the quantities and the prices and six
          // blank labels - and the dispenser retyped the sigs they had just
          // typed. The block carries the same column either way now.
          directions: line.directions || "",
          extra: [
            { header: "Code", value: line.code || "" },
            { header: "Status", value: line.answered ? line.status : "" },
            // Their sentence, and only where it is about THIS medicine. A
            // funder that refuses a claim and says why once leaves every line
            // wordless, and copying that sentence onto six rows would read as
            // six findings.
            { header: "Funder said",
              value: line.said_is_about_the_claim ? "" : line.said || "" },
            { header: "Scheme pays",
              value: line.nett === null || line.nett === undefined
                ? "" : String(line.nett) },
            { header: "Patient pays",
              value: line.patient_pays === null
                     || line.patient_pays === undefined
                ? ""
                : `${line.patient_pays}${line.patient_pays_is_ours
                     ? " (our price, not theirs)" : ""}` },
          ],
        };
      }));
    try {
      await navigator.clipboard.writeText(text);
      const n = capture.lines.length;
      const nameless = capture.lines.filter((l) => !l.product_id).length;
      toast.ok(`${n} line${n === 1 ? "" : "s"} copied`
        + (nameless
          ? `. ${nameless} of them say "${NOT_SET}" for the medicine and will `
            + "not come back on a script: the funder's reply did not say which "
            + "one it was."
          : ". Paste it on the dispensing console to build the script again."));
    } catch {
      toast.warn("This browser would not let us reach the clipboard. "
                 + "Select the table and copy it by hand.");
    }
  }

  const correcting = capture.may_correct || "none";
  const canEdit = correcting !== "none" && !capture.reversed_at;
  /** The medicines that went to the till, and the money they are counted in.
   *
   *  `cashMoney` is NOT `currency`. Every figure a claim carries is in the
   *  fund's currency and these are not a claim - on a ZiG fund the two differ
   *  by the rate, and labelling a till figure with the fund's code is how a
   *  patient gets read a number thirty-five times what they owe. The server
   *  sends the base code beside the rows for exactly this.
   */
  const cash = capture.cash_lines ?? [];
  const cashMoney = capture.cash_currency || "";
  /** How wide the "At the till" heading has to be to span the table.
   *
   *  Counted from the same conditions that rule the columns, so it cannot
   *  drift from them: a colSpan that disagrees with the header leaves a
   *  ragged edge down one side of the table and nothing says why.
   */
  /** Whether to rule a "Patient pays" column.
   *
   *  `perLine` governs the funder's two columns together, and on a cash
   *  dispensing there is no funder and no claim line - but the patient's
   *  share is the only thing the page is for, and it is the column the word
   *  "Full" belongs in. So the patient column is also drawn where the table
   *  is nothing but cash. A MIXED script whose funder sent no per-line money
   *  keeps today's three columns: adding one that says "not said" on every
   *  claim row to print "Full" on two cash rows would be the table of blanks
   *  the note above was written to get rid of.
   */
  const paysColumn = perLine
    || (cash.length > 0 && capture.lines.length === 0);
  const cashSpan = 3 + (perLine ? 1 : 0) + (paysColumn ? 1 : 0)
    + (canEdit ? 1 : 0);
  const drop = (n: number) => onDrop?.(n);

  return (
    <div className={`cap ${how.tone}`} aria-label="Claim capture result">
      <div className="cap-head">
        <div className="cap-head-what">
          <span className={`cap-badge ${how.tone}`}>{how.word}</span>
          <h3>
            {/* A funder is money in the colour language: it is who the money
                comes from. Where there is no funder the words are not a name,
                so they stay in ink. */}
            <span className={`cap-funder${capture.funder ? " tone-money" : ""}`}>
              {capture.funder || "The scheme"}
            </span>
            {capture.response_code && (
              <span className="cap-code" title="The funder's own response code">
                {capture.response_code}
              </span>
            )}
          </h3>
          {/* THE COLOUR LANGUAGE, ON THE CONSOLE THAT NAMES THE MOST THINGS.
              `entityTone` gives every record type one of five families and the
              rest of the product wears them; this screen names a patient, a
              sale, a claim, a membership and a list of medicines and wore none
              of them, so the one screen with the most to tell apart was the
              one telling a dispenser least. The families are the same ones the
              links use: who it is for is navy, money is bronze, the medicine
              is raspberry. */}
          <span className="cap-who">
            <span className="tone-person">{capture.patient}</span>
            {capture.sale_number && (
              <> · <span className="tone-money">{capture.sale_number}</span></>
            )}
          </span>
          {/* WHEN IT WAS CAPTURED BELONGS AT THE FAR END, not in the middle
              of a run of dots. Joined onto the patient and the sale number it
              read as a third thing about the patient, and it is not about the
              patient at all - it is when this answer arrived. At the end, with
              space before it, it is where a date is looked for and it stops
              competing with the name.

              THE ONE FACT FROM THE OLD STRIP THAT COULD NOT JUST GO travels
              with it. "Filed as: a test" is the difference between a claim and
              a rehearsal: the funder accepts it, answers it with a transaction
              number and approved amounts, and pays none of it. Drawn only
              where a funder actually answered, because a claim settled in this
              pharmacy was filed with nobody. */}
          <span className="cap-aside">
            {capture.captured_at && (
              <span className="cap-when">{fmtDateTime(capture.captured_at)}</span>
            )}
            {capture.from_the_funder && capture.filed_as_test !== false && (
              <span className="cap-test"
                    title="Filed as a test. The funder answers it and pays nobody.">
                Test
              </span>
            )}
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
      {/* THE SAME MEDICINE HAVING GONE TO THIS FUNDER ALREADY TODAY.
          A warning and not a refusal: the claim was sent, and this is the
          thing to read before sending it again. BonVie refused Shingairai's
          three medicines six times over on 25 October 2026 - through a line
          left off, a claim number they had never seen and a reversal they
          confirmed - because what they remember is the dispensing. Nobody at
          the counter could have known that, and now the panel says it. */}
      {capture.seen_before && (
        <p className="cap-note is-warn">
          <Warning size={13} weight="fill" />
          <span>{capture.seen_before}</span>
        </p>
      )}

      {/* THE MONEY, AND THE THREE NUMBERS SOMEBODY QUOTES.
          The funder's own screen puts six boxes in a row at the same size;
          what a pharmacist is looking for is what the scheme pays and what
          the patient owes. On the right, stacked, the three things that get
          read down a telephone when this claim is queried.

          EIGHT MORE FACTS STOOD HERE AND ARE GONE: the fund code, the
          practice number, the group practice number, the authorisation, the
          prescriber, and "filed as". None of them answers the question this
          screen is open for - did the claim go through, and if not why - and
          between them they wrapped over three lines, pushing the medicines
          and the funder's refusal below the fold. Each is still where it
          belongs: the prescriber in the lane at the top of the console, the
          practice and fund on the pharmacy's and the scheme's own screens,
          the authorisation on the claim. The one that could not simply go,
          "filed as a test", is a word beside the status instead. */}
      <div className="cap-top">
        <div className="cap-monies">
          {/* WHAT WAS CLAIMED IS OURS TO KNOW. Their echo of it comes back
              nought on a refusal - First Mutual on CLM261000058, 26 October
              2026 - and "Claimed USD0.00" over a script billed at USD1.56
              is this screen being wrong about the only figure on it that
              never depended on them. Theirs where they restated it, ours
              where they did not. */}
          <Money label="Claimed" amount={t.gross || t.asked_for || null}
                 currency={currency} />
          {/* AND THE SCHEME IS NOT SAID TO PAY A CLAIM IT HAS NOT SEEN.
              Reported from the dispensary on 24 October 2026: a held claim
              headed "Nothing has been sent yet. This sale is in USD and the
              switch knows this scheme only in ZWG", with "Generation Health
              pays USD1.28" printed underneath it. Both sentences were on the
              same panel, about the same claim, and only one of them was
              true. The figure is real - it is what the scheme's own recorded
              terms carry, and it is what decides the patient's share - but
              naming the scheme as the payer of a claim no funder will see is
              the one thing this screen must not do. Same correction as
              `Dispense.tsx` made for the line above its own figure. */}
          <Money label={capture.from_the_funder
                          ? `${capture.funder || "Scheme"} pays`
                          : "To claim"}
                 amount={t.nett} currency={currency} big />
          {/* AND WHAT THE PATIENT PAYS, WHICH A REFUSAL SETTLES WITHOUT
              THEM. A funder who refuses pays nothing, so the patient pays
              the whole thing; their nought under this label said the
              opposite to the one person who has to collect it. Marked as
              the till's, because it is. */}
          {/* AND IN WHICH MONEY, WHERE THE FUND DOES NOT SETTLE IN OURS.
              The figure beside it is the fund's and right; the person
              reading it is about to ask for money in the shop's. On
              CLM261200048 those were ZWG 944.60 and USD 26.99, the rate
              apart, and nothing on the panel said so. The till's own figure
              is the claim's `patient_liable`, so this quotes it rather than
              dividing and risking a second answer. */}
          <Money label="Patient pays" amount={t.patient_pays} currency={currency}
                 big ours={[
                   t.patient_pays_is_ours
                     ? `at the till · ${capture.funder || "the scheme"} `
                       + "refused it and named no share"
                     : "",
                   t.patient_pays_base !== null
                     && t.patient_pays_base !== undefined
                     ? `${money(t.patient_pays_base,
                                t.base_currency || undefined)} at the till`
                     : "",
                 ].filter(Boolean).join(" · ") || undefined} />
          <Money label="Levy" amount={t.levy || null} currency={currency} />
          <Money label="Dispensing fee" amount={t.dispensing_fee || null} currency={currency} />
          <Money label="Professional fee" amount={t.professional_fee || null} currency={currency} />
          {/* AND WHATEVER ELSE THEY TOOK OFF IT. Their Record 14 carries
              nine of these and the three above were all that was read, so a
              claim cut at the header - an amount above their own price, a
              generic surcharge, a variance - showed a smaller figure than
              was asked for and no account of the difference anywhere on the
              screen. Only the ones they actually filled in: a funder that
              sent nothing under a name has not charged nought under it. */}
          {(capture.header_values || [])
            .filter((v) => v.amount)
            .filter((v) => !["Levy", "Dispensing fee", "Professional fee"]
              .includes(v.name))
            .map((v) => (
              <Money key={v.name} label={v.name} amount={v.amount}
                     currency={currency} />
            ))}
        </div>
        <dl className="cap-ids">
          {/* THE COLOUR GOES ON THE NUMBER, NEVER ON ITS ABSENCE. "Not given"
              in bronze would dress a missing claim number as a claim number,
              which is the same mistake as printing a dash for it: the words
              saying a thing is missing have to read as words. */}
          <div>
            <dt>Claim number</dt>
            <dd className={capture.claim_number ? "tone-money" : "is-absent"}>
              {capture.claim_number || "Not given"}
            </dd>
          </div>
          <div>
            <dt>Transaction</dt>
            <dd className={capture.transaction_number ? "tone-money" : "is-absent"}>
              {capture.transaction_number || "None recorded"}
            </dd>
          </div>
          <div>
            <dt>Member</dt>
            {/* The membership is how the funder names the PERSON, so it takes
                the person's navy rather than the claim's bronze. */}
            <dd className={capture.member_number ? "tone-person" : "is-absent"}>
              {capture.member_number || "Not on the claim"}
              {capture.suffix && ` · ${capture.suffix}`}
            </dd>
          </div>
        </dl>
      </div>

      {capture.messages.length > 0 && (() => {
        /* The one that decided it leads when the panel is shut. Their type
           says which: R is the funder's decision, W something they did
           anyway. */
        const decided = capture.messages.find((m) => m.kind === "refused");
        const rest = capture.messages.length - (decided ? 1 : 0);
        return (
        <div className={`cap-said${sayMore ? " is-open" : ""}`}>
          <h4>
            <button type="button" className="cap-said-toggle"
                    aria-expanded={sayMore}
                    onClick={() => setSayMore((on) => !on)}>
              <CaretRight size={12} weight="bold" className="cap-said-caret" />
              What {capture.funder || "the funder"} said
              <span className="cap-said-count">
                {capture.messages.length === 1
                  ? "1 point"
                  : `${capture.messages.length} points`}
              </span>
            </button>
            {sayMore
             && capture.messages.some((m) => m.theirs && m.theirs !== m.said) && (
              <button type="button" className="linkish"
                      onClick={() => setShowTheirs((on) => !on)}>
                {showTheirs ? "Our words" : "Their words"}
              </button>
            )}
          </h4>
          {/* SHUT IS NOT SILENT. A refusal hidden behind a caret is a refusal
              nobody acts on, so the decisive one is on the line under the
              heading whether the panel is open or not; the notes and the
              stamps are what opening it adds. */}
          {!sayMore && decided && (
            <p className="cap-msg is-refused cap-said-lead">
              {ICON.refused}
              {decided.code
                && <span className="cap-msg-code">{decided.code}</span>}
              <span>{decided.said || decided.theirs}</span>
              {rest > 0 && (
                <button type="button" className="linkish"
                        onClick={() => setSayMore(true)}>
                  {rest === 1 ? "and 1 more" : `and ${rest} more`}
                </button>
              )}
            </p>
          )}
          {sayMore && (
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
          )}
        </div>
        );
      })()}

      {/* THE LAST TWO COLUMNS ARE THE FUNDER'S ANSWER, so they are drawn
          only where there is one. They used to be ruled whatever had
          happened, with "not said" on every row of a claim nobody had been
          asked about - a table that reads as a fault rather than as a claim
          settled here. What a locally answered claim knows is the claim's own
          total, which is above, and the sentence under the table says so. */}
      {/* DRAWN FOR A CASH DISPENSING TOO, which has no claim lines at all.
          A cash script used to finish with a toast and an empty panel where
          an aid script gets a table of what was handed over - asked for as
          "there should be a table in the dispensary result page as well
          listing the drugs/medicine and all labelled as cash and the patient
          in full". It is the same table; only the rows differ. */}
      {(capture.lines.length > 0 || cash.length > 0) && (
        <table className={`dt cap-lines${capture.from_the_funder ? "" : " is-ours"}`}>
          <thead>
            <tr>
              <th>Medicine</th>
              <th className="num">Qty</th>
              <th className="num">Claimed</th>
              {perLine && <th className="num">Scheme pays</th>}
              {paysColumn && <th className="num">Patient pays</th>}
              {canEdit && <th className="num" aria-label="Leave off" />}
            </tr>
          </thead>
          <tbody>
            {capture.lines.map((line) => (
              <tr key={line.line_number}
                  className={`${LINE_TONE[line.status] || ""}`
                    + `${dropped.includes(line.line_number) ? " is-dropped" : ""}`}>
                <td>
                  {/* THE CELL IS THE ANCHOR, NOT THE CONTAINER.
                      The sentence a "Why" opens is laid over the table from
                      here, so the row keeps its height whether it is open or
                      shut. See `.cap-line-cell` in the stylesheet. */}
                  <span className="cap-line-cell">
                  {/* The medicine's own raspberry. A line the funder could not
                      name is not a medicine name, so it stays in ink. */}
                  <b className={line.description ? "tone-medicine" : ""}>
                    {line.description || `Line ${line.line_number}`}
                  </b>
                  {line.code && <span className="cap-nappi">{line.code}</span>}
                  {/* WHAT HAPPENED TO THIS MEDICINE, IN A WORD.
                      The row carried no verdict at all: it turned red on a
                      refusal and otherwise looked like a line that had been
                      paid, so a pended line and an unanswered one read as
                      money received. Their 6.2 says a funder may accept,
                      partially accept or reject, so the line is the unit
                      this is argued about and it has to say which it was. */}
                  {capture.from_the_funder && LINE_VERDICT[line.status] && (
                    <span className={`cap-line-verdict ${
                      LINE_TONE[line.status] || ""}`}>
                      {LINE_VERDICT[line.status]}
                    </span>
                  )}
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
                            title={line.said_is_about_the_claim
                              ? `About the whole claim, not this medicine: `
                                + line.said
                              : line.said}
                            aria-label={line.said_is_about_the_claim
                              ? `Why the claim went this way: ${line.said}`
                              : `Why: ${line.said}`}
                            onClick={() => setWhy(
                              why === line.line_number ? null : line.line_number)}>
                      <Info size={12} weight="fill" />
                      {/* WHOSE SENTENCE IT IS, ON THE MARKER ITSELF. The
                          funder said it once about the claim; four medicines
                          each showing "Why" implies four findings. */}
                      <span>{line.said_is_about_the_claim
                        ? "Why the claim" : "Why"}</span>
                    </button>
                  )}
                  {line.said && why === line.line_number && (
                    <span className="cap-line-said" role="note">
                      {line.said_is_about_the_claim && (
                        <b>{capture.funder || "The funder"} said this about the
                          whole claim, not about this medicine.</b>
                      )}
                      {line.said}
                      <button type="button" className="cap-said-shut"
                              onClick={() => setWhy(null)}>
                        Close
                      </button>
                    </span>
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
                  </span>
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
                {perLine && (
                  <td className="num">
                    {line.nett === null
                      ? <span className="muted">not said</span>
                      : money(line.nett, currency || undefined)}
                  </td>
                )}
                {paysColumn && (
                  <td className="num">
                    {line.patient_pays === null
                      ? <span className="muted">not said</span>
                      : money(line.patient_pays, currency || undefined)}
                    {/* WHOSE FIGURE IT IS, ON THE ROW. A refused medicine is
                        the patient's to pay in full and the funder never
                        says so - they answer about their own share - so the
                        amount here is this pharmacy's price for the line and
                        is marked as such. Without the mark it reads as a
                        figure the medical aid sent, which is the mistake
                        their nought already made once. */}
                    {line.patient_pays_is_ours && (
                      <span className="cap-line-ours">at the till</span>
                    )}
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
            {/* AND THE MEDICINES THAT WENT STRAIGHT TO THE TILL.
                Asked for: "i should be able to see the cash drugs at the
                bottom in the claim result page, where the list of all the
                dispense drugs will be listed". Before this, a script part on
                the aid listed four medicines out of six and said nothing
                about the other two, so the counter held them in their head
                while reading a figure off the screen to a patient.
                A HEADING ROW RATHER THAN A SECOND TABLE, so the columns line
                up with the claim's and a reader's eye does not have to
                re-learn them halfway down. It is only drawn when there is
                something under it. */}
            {cash.length > 0 && (
              <tr className="cap-cash-head">
                <th scope="colgroup" colSpan={cashSpan}>
                  At the till
                  <span className="cap-cash-why">
                    {capture.lines.length > 0
                      ? "not claimed \u2014 the patient pays these in full"
                      : "no medical aid on this sale"}
                  </span>
                </th>
              </tr>
            )}
            {cash.map((line) => (
              <tr key={`cash-${line.line_number}`} className="is-cash">
                <td>
                  <span className="cap-line-cell">
                    <b className={line.description ? "tone-medicine" : ""}>
                      {line.description || `Line ${line.line_number}`}
                    </b>
                    {/* THE WORD, ON THE ROW. A reader scanning the column of
                        verdicts should not have to notice the heading above
                        to know what this row is. */}
                    <span className="cap-line-verdict is-cash">Cash</span>
                  </span>
                </td>
                <td className="num">{line.quantity}</td>
                <td className="num">
                  {money(line.gross, cashMoney || undefined)}
                </td>
                {/* NOT A FIGURE, A WORD. The scheme pays nothing on these and
                    writing 0.00 under "Scheme pays" reads as a funder having
                    refused them, which is a different and much worse fact -
                    the same mistake a nought already made once on this
                    screen. Nobody was asked. */}
                {perLine && <td className="num"><span className="muted">not asked</span></td>}
                {/* "FULL", IN THE COLUMN THAT ASKS WHAT THE PATIENT PAYS.
                    Asked for in those words. It is the whole of the line and
                    the figure is already in the Claimed column beside it, so
                    repeating it here would be the same number twice. */}
                {paysColumn && <td className="num"><b>Full</b></td>}
                {canEdit && <td className="num" />}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {/* WHERE THE FUNDER DECIDED IT, SAID ONCE RATHER THAN DRAWN SIX TIMES.
          A table of blanks under a claim that was paid reads as this software
          having lost something, and the first thing a dispenser does is
          send the claim again. The two columns above are gone instead, and
          this says why they are. */}
      {capture.from_the_funder && capture.money_per_line === false
       && capture.lines.length > 0 && (
        <p className="cap-note">
          {capture.funder || "The scheme"} answered on the claim as a whole.
          They sent no figure against any single medicine, so what each one
          was allowed is not something this pharmacy has been told
          {t.nett ? "" : " and nothing above is split either"}. The totals
          above are theirs.
        </p>
      )}

      {/* THE PARAGRAPH THAT STOOD HERE IS GONE. It explained, in four
          lines, why the table has no scheme-pays and patient-pays columns
          on a claim this pharmacy answered - which is a note about the
          software's reasoning, not a fact about the claim. The table simply
          does not rule columns it has no figures for, and the figures it
          does have are at the top under their own labels. Nothing is
          hidden by the removal: there was never a number here to show. */}

      {/* SENDING IT AGAIN IS ON THE CONSOLE'S BAR, NOT HERE.
          A rejected claim is held by nobody, so it goes as an ordinary claim;
          one the funder has accepted, in whole or in part, is replaced by
          their amendment - section 6.5, linked to the original - rather than
          reversed and refiled, which would leave two documents at the funder
          for one dispensing. Which of the two is about to happen is said on
          the button, and the button stands with Reverse claim and Print
          claim, because those are the three things to do about a capture and
          a dispenser should not have to look in two places for them. What
          belongs here is the ticks on the table, which is what this screen
          is: the result, and which of it to keep. */}
      {canEdit && dropped.length > 0 && (
        <p className="cap-note">
          <Info size={13} weight="fill" />
          <span>
            {dropped.length} medicine{dropped.length === 1 ? "" : "s"} left
            off, for the patient to pay.{" "}
            {correcting === "amend"
              ? `${capture.funder || "The funder"} is holding this claim, so `
                + "sending it again amends what they hold."
              : "Nothing is at the funder, so this goes as an ordinary claim."}
          </span>
        </p>
      )}

      <p className="cap-clear">
        <Check size={12} weight="bold" />
        <span>
          New script, or Esc, clears this and starts the next one.
        </span>
        {/* TAKE THE MEDICINES AWAY BEFORE IT CLEARS. Beside the two buttons
            that clear it, because that is the moment somebody wants it. */}
        {capture.lines.length > 0 && (
          <button type="button" className="linkish" onClick={copyLines}
                  title={"Copy every medicine on this claim, with the funder's "
                         + "code, verdict and figures. It pastes back onto the "
                         + "dispensing console as a script."}>
            <Copy size={12} aria-hidden="true" /> Copy the lines
          </button>
        )}
        {!!onDispenseAgain && !!capture.prescription_id && (
          <button type="button" className="linkish" onClick={onDispenseAgain}
                  title={"The same medicines and quantities on a new script "
                         + "with a number of its own, so a refused code can be "
                         + "corrected and sent as a fresh dispensing"}>
            Put these on a new script
          </button>
        )}
        <button type="button" className="linkish" onClick={onClear}>Clear now</button>
      </p>
    </div>
  );
}
