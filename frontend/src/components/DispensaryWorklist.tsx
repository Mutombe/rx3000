/** What the dispensary has to do, beside the screen where it gets done.
 *
 *  This sits down the right of the dispensary rather than on a page of its own,
 *  because a queue you have to navigate to is a queue you check twice a day. The
 *  whole point is that it is in view while the work is happening.
 *
 *  EVERY WORD ON THIS RAIL, AND WHERE IT IS DECIDED
 *
 *  Eight words were printed here and not one of them said what it meant, so
 *  two dispensers could read the same number differently and both be certain.
 *  Each is settled in exactly one place in the backend, and that place is
 *  named below. `MEANS` carries the same sentences to the screen, as the title
 *  on each tile and tab: the rail is 320px and cannot print a definition, and
 *  a word nobody can look up is a word nobody trusts.
 *
 *    Waiting        A prescription line captured and not yet fully handed
 *                   out: the script is neither a draft nor cancelled, the
 *                   line is not marked do-not-dispense, and less has gone out
 *                   than was written. `worklist._pending_base`, and the count
 *                   is of the whole backlog rather than the sixty rows sent.
 *    Time-critical  Of what is waiting, the lines where a missed dose matters
 *                   in hours: the medicine's name or active ingredient is one
 *                   of about twenty held in `worklist.URGENT_WORDS` — insulin,
 *                   warfarin, amoxicillin, phenytoin, rifampicin — or its
 *                   category is one of the nine in `URGENT_CATEGORIES`.
 *                   Explicitly NOT the drug schedule: a schedule is a legal
 *                   classification, and reading it as urgency puts a
 *                   controlled sleeping tablet above a child's antibiotic.
 *                   `worklist._severity`, band 1.
 *    Overdue        A repeat whose next collection date is already past and
 *                   which still has repeats left. The late slice of Due, not
 *                   a list of its own. `worklist.due_reminders`, `days < 0`.
 *    Asked          What patients have asked for THEMSELVES through the app
 *                   and nobody has answered: a repeat request, a question, or
 *                   a correction they say their own record needs.
 *                   `repeat_requests.waiting` + `patient_messages.waiting`,
 *                   both on `status == "asked"`.
 *    Chronic        The patient's own record says so — their conditions field
 *                   names diabetes, hypertension, asthma, epilepsy, HIV or
 *                   one of the other thirteen in `worklist.CHRONIC_WORDS`. A
 *                   fact about the person, not about the medicine, which is
 *                   why it is not the same thing as band 2 on the queue.
 *    Due            A repeat falling within the next fortnight, the overdue
 *                   ones included. Fourteen days, defined once as
 *                   `worklist.REPEAT_HORIZON_DAYS`, because this rail and the
 *                   panel beside it once used 7 and 14 and printed
 *                   "Repeats due 53" next to "Due 0" on one screen.
 *    Draft          A script somebody started capturing and never finished.
 *                   It holds no Rx number, and Waiting excludes drafts by
 *                   name, so the queue cannot see it: a patient was served
 *                   halfway and the only person who knows is whoever walked
 *                   away from it. `/api/prescriptions/queue/unfinished`.
 *    Queue          Was a fifth tab, and was Waiting under a second name —
 *                   the same filter, the same rows, the same number printed
 *                   twice. It is gone, which is what leaves four.
 *
 *  THREE TILES ARE THE FILTERS; FOUR TABS ARE THE LISTS
 *
 *  The tiles were three ways of pressing two tabs. Now Waiting opens the
 *  queue, Time-critical opens the queue narrowed to band 1, and Overdue opens
 *  the repeat book narrowed to what is late — so each tile reaches somewhere
 *  no tab does, and the four tabs are the four lists that genuinely differ
 *  from one another.
 *
 *  Every row is truncated at the source — a name that pushes the quantity out
 *  of a narrow column makes the panel useless at exactly the width it has to
 *  live at. That is also the limit on the search that replaced the heading: it
 *  looks through what the server sent, which is sixty queue lines and sixty
 *  due repeats, worst first. Where that is not the whole list the rail says
 *  so, because an absent name must not read as no such patient.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText } from "../api";
import { rowTone } from "../claimVerdict";
import { useToast } from "./Toast";
import { ArrowClockwise, ArrowsClockwise, ArrowUUpLeft, CaretLeft,
         CaretRight, DotsThreeVertical, MagnifyingGlass, Paperclip, Phone,
         ShieldCheck, Trash, Truck, XCircle } from "@phosphor-icons/react";
import ScriptPaper from "./ScriptPaper";
import BusyButton from "./BusyButton";
import { takeItBack } from "./TakeItBack";
import { printDeliveryLabel } from "./DeliveryLabel";
import RepeatValue from "./RepeatValue";
import { DRAFT_SCRIPT_PLURAL } from "../terms";
import { Block, Figure, GhostRows } from "./Skeleton";
import { useScheduleCodes } from "../schedules";

interface QueueRow {
  item_id: number; prescription_id: number; rx_number: string;
  patient_id: number | null; patient: string; product: string;
  quantity: number; band: number; band_label: string; reason: string;
  booked_for: string; waiting_days: number; schedule: number; chronic: boolean;
  /** On a scheme, with a membership number on file. It changes what the
   *  dispensing is before it starts - a card to check, a claim to raise, a
   *  shortfall to explain - and the rail said nothing, so a dispenser found
   *  out on the Finish dialog with the script already built. */
  insured?: boolean;
  /** How many times this script has been tried and refused without going
   *  out. The counter had no way of knowing, so the next dispenser repeated
   *  the last one's attempt word for word in front of the same patient. */
  refused?: number;
  value: number; value_remaining: number;
  /** Whether this line has gone out before, and how much of the script is left.
   *  A repeat is checked differently from a first dispensing, and the queue used
   *  to say nothing — you had to open the script to find out. */
  is_repeat: boolean; repeats_used: number; repeats_allowed: number; repeats_left: number;
  /** Put down on purpose, and why. Held rows come after every workable one. */
  hold?: { reason: string; since: string | null } | null;
}
interface ChronicRow {
  patient_id: number; patient: string; conditions: string;
  next_due: string; days_to_due: number | null; state: string;
  call: string; phone: string;
  /** What this patient's repeat book is worth each cycle. */
  value: number;
}
export interface ReminderRow {
  patient_id: number; patient: string; product: string; due: string;
  days: number; overdue: boolean; call: string; phone: string;
  value: number; value_remaining: number;
  repeats_left: number;
  /** Enough to open the line rather than only read it. */
  item_id: number; prescription_id: number; product_id: number;
  doctor_id: number | null; quantity: number; dosage_instructions: string;
  schedule: number;
}
/** A patient has asked for a repeat from the app. See services/repeat_requests. */
export interface AskedRow {
  id: number;
  patient: string;
  patient_id: number;
  product: string;
  quantity: number | null;
  repeats_left: number;
  want: "collect" | "deliver";
  deliver_to: string;
  note: string;
  asked_at: string;
  phone: string;
}

/** A question, or a correction a patient says their record needs. */
export interface SaidRow {
  id: number;
  kind: "question" | "detail";
  patient: string;
  patient_id: number;
  phone: string;
  body: string;
  field: string;
  field_said: string;
  proposed: string;
  /** What the proposal would replace, so a change can be seen as a change. */
  current: string;
  asked_at: string;
}

interface Worklist {
  requests: AskedRow[];
  messages: SaidRow[];
  queue: QueueRow[];
  bands: Record<string, number>;
  chronics: ChronicRow[];
  reminders: ReminderRow[];
  counts: { asked?: number; waiting: number; showing: number;
            time_critical: number;
            /** The whole repeat book; `reminders` is a page of it. */
            due?: number; overdue_repeats: number };
}

export type WorklistPanel =
  | "history" | "queue" | "asked" | "chronics" | "due" | "drafts";
type Panel = WorklistPanel;

/** One line of what has already gone out, for the history the rail opens on.
 *
 *  Deliberately the DISPENSING history and not the prescription table: a
 *  script that was captured and never handed over answers a different
 *  question, and the one being asked at the counter is "what has this
 *  person actually had".
 */
type PastLine = {
  id: number;
  dispensed_at: string;
  quantity: number;
  rx_number: string;
  prescription_id: number | null;
  patient_id: number | null;
  patient: string;
  product: string;
  prescriber: string;
  sale_id: number | null;
  sale_number: string;
  claim_id: number | null;
  claim_number: string;
  claim_status: string;
  /** What the funder left on the patient on THIS line. */
  patient_liable?: number;
  scheme_name: string;
  /** HOW IT REACHED THEM: counter, will_call or delivery. Derived by
   *  `supply_facts.supply_of` from a waybill against the same sale, so it
   *  is the server's answer and not a guess from the row. Optional because
   *  an older API does not send it, and a missing field must read as "not a
   *  delivery" rather than drawing a control that cannot work. */
  supply_type?: string;
  /** WAS THIS HAND-OVER A REPEAT. The server's own field off the dispensing,
   *  not a guess from how many scripts a patient has had. */
  is_repeat?: boolean;
  /** How many files are on the script. Optional: an older API does not send
   *  it, and missing has to read as "none on file" rather than drawing a
   *  mark that claims there is paper. */
  script_documents?: number;
};

/** A SCRIPT, which is what a dispenser thinks in.
 *
 *      "that display should be displaying dispensary history each item as
 *       a script not just a drug, it should be script which if clicked,
 *       its items. patient etc should fill the console"
 *
 *  The history comes back a DISPENSED LINE at a time, because that is what
 *  was handed over. Four lines of one script read as four events on this
 *  rail, and pressing one of them could only ever mean its script anyway.
 *  So they are gathered back into the thing they came from.
 */
type PastScript = {
  prescription_id: number | null;
  patient_id: number | null;
  patient: string;
  rx_number: string;
  when: string;
  medicines: string[];
  /** WHETHER A FUNDER PAID FOR IT, which is the first thing a dispenser
   *  wants to know about a script they are looking back at: it decides
   *  whether putting it right is a reversal with the medical aid or a
   *  line taken back off a till slip. */
  claim_id: number | null;
  claim_number: string;
  claim_status: string;
  /** What the funder left on the patient. Carried so this list can draw the
   *  same mark the dispensing history draws - `claimVerdict.verdict` reads
   *  the status AND this, because an approved claim with a levy on it is a
   *  shortfall to the person at the counter whatever the funder called it. */
  patient_liable: number;
  scheme_name: string;
  sale_id: number | null;
  sale_number: string;
  /** The last line handed over, and what it was. The two corrections act
   *  on a DISPENSING, and a script can have several - so the row names
   *  which one it would act on rather than implying it acts on all. */
  last_dispensing_id: number;
  last_product: string;
  lines: number;
  /** WAS ANY OF IT DRIVEN OUT. A script dispensed over two visits can be
   *  half collected and half delivered; the bag that went in a car is the
   *  one with a label to reprint, so one delivered line makes the script a
   *  delivery. The opposite rule would hide the control on exactly the
   *  script somebody is looking for. */
  delivered: boolean;
  /** A SCRIPT IS A REPEAT IF ANY HAND-OVER ON IT WAS. The same reading as
   *  the claim above: a script collected over two visits, the second of
   *  them a repeat, is a repeat script to the person looking at it. */
  is_repeat: boolean;
  /** Files on the script. Taken from whichever line carries it - the count
   *  is per script, so every line of one script reports the same number. */
  script_documents: number;
};

/** Claim states from the mildest to the one a dispenser must not miss.
 *
 *  A script's row takes the worst of its lines. Anything this does not list
 *  sorts below everything it does - `indexOf` returns -1 - which is right:
 *  an unknown state is not evidence of trouble and must not outrank a
 *  rejection. */
const WORSE = ["", "approved", "settled", "partial", "submitted", "deferred",
               "rejected", "reversed"];

/** The lines as the scripts they were dispensed from, newest first. */
function intoScripts(lines: PastLine[]): PastScript[] {
  const by = new Map<string, PastScript>();
  for (const line of lines) {
    // Keyed on the script where there is one, and on the dispensing where
    // there is not: a line with no prescription is a counter supply, and
    // folding all of those together under one key would merge unrelated
    // handovers into a single row.
    const key = line.prescription_id ? `rx:${line.prescription_id}`
                                     : `one:${line.id}`;
    const seen = by.get(key);
    if (seen) {
      if (!seen.medicines.includes(line.product)) {
        seen.medicines.push(line.product);
      }
      // The script is dated by its LAST handover, which is the one a
      // dispenser is thinking of when they look for it.
      if (line.dispensed_at > seen.when) {
        seen.when = line.dispensed_at;
        seen.last_dispensing_id = line.id;
        seen.last_product = line.product;
      }
      // A SCRIPT IS CLAIMED IF ANY OF IT WAS. Part on the aid and part in
      // cash is ordinary here, and a row that called that "cash" because
      // its first line happened to be would send a dispenser to the till
      // to undo something the funder paid for.
      if (!seen.claim_id && line.claim_id) {
        seen.claim_id = line.claim_id;
        seen.claim_number = line.claim_number;
        seen.scheme_name = line.scheme_name;
        seen.claim_status = line.claim_status || "";
      }
      // AND THE WORST VERDICT ON THE SCRIPT WINS THE MARK.
      //
      // Same reasoning as the line above: part on the aid and part in cash
      // is ordinary, and so is one refused line among four accepted ones.
      // A row marked from whichever line happened to come first would be
      // green for a script with a refusal in it - which is the row a
      // dispenser is looking for, drawn as the row they can ignore. The
      // shortfall is summed for the same reason the status is taken at its
      // worst: a script owing on two lines owes the total.
      seen.patient_liable += Number(line.patient_liable) || 0;
      if (WORSE.indexOf(line.claim_status || "")
          > WORSE.indexOf(seen.claim_status || "")) {
        seen.claim_status = line.claim_status || "";
      }
      if (!seen.sale_id && line.sale_id) {
        seen.sale_id = line.sale_id;
        seen.sale_number = line.sale_number;
      }
      if (line.supply_type === "delivery") seen.delivered = true;
      if (line.is_repeat) seen.is_repeat = true;
      // The count is per SCRIPT, so the largest is the truthful one: a line
      // from an older response carrying nothing must not erase it.
      seen.script_documents = Math.max(seen.script_documents,
                                       Number(line.script_documents) || 0);
      seen.lines += 1;
      continue;
    }
    by.set(key, {
      prescription_id: line.prescription_id,
      patient_id: line.patient_id,
      patient: line.patient,
      rx_number: line.rx_number,
      when: line.dispensed_at,
      medicines: [line.product],
      claim_id: line.claim_id,
      claim_number: line.claim_number,
      claim_status: line.claim_status || "",
      patient_liable: Number(line.patient_liable) || 0,
      scheme_name: line.scheme_name,
      sale_id: line.sale_id,
      sale_number: line.sale_number,
      last_dispensing_id: line.id,
      last_product: line.product,
      lines: 1,
      delivered: line.supply_type === "delivery",
      is_repeat: !!line.is_repeat,
      script_documents: Number(line.script_documents) || 0,
    });
  }
  return [...by.values()].sort((a, b) => (a.when < b.when ? 1 : -1));
}

/** Band colour. Only the top band is loud — if everything is red, nothing is. */
const BAND_CLASS: Record<number, string> = {
  1: "wl-band-1", 2: "wl-band-2", 3: "wl-band-3", 4: "wl-band-4", 5: "wl-band-5",
};

/** What each word on the rail means, said on the control that carries it.
 *
 *  The file docstring above says the same things at length and names the
 *  function that decides each one; this is the sentence a dispenser gets by
 *  resting on the tile. Here rather than in a help panel because a help panel
 *  is a screen somebody has to decide to open about a word they have already
 *  guessed the meaning of — and they guess wrong in the direction that costs
 *  the most, which is reading Time-critical as "the controlled drugs".
 *
 *  Keyed by `Panel` where there is one, so the tabs index it directly. */
/** HOW MANY ROWS OF ANY LIST THE RAIL DRAWS AT ONCE.
 *
 *  Every panel used to render every row it had and let the box scroll. That
 *  is fine at today's sizes and is a trap at tomorrow's: these lists grow
 *  with the pharmacy, not with the screen, and the queue is already sent
 *  sixty at a time. A shop with four hundred waiting would have been laying
 *  out four hundred rows inside a 320px rail on every single refresh - which
 *  is every two minutes, all day, next to the till.
 *
 *  Twelve because the rail holds about that many without scrolling at the
 *  heights it is actually used at, so the common case gains a footer and
 *  loses nothing, and the uncommon case stops being a scroll with no end in
 *  sight. */
const ROWS_A_PAGE = 12;

/** WHAT THE RAIL REMEMBERS BETWEEN MOUNTS.
 *
 *  The rail is mounted by the dispensary console, so it is unmounted and
 *  remounted every time somebody leaves the console and comes back - and on
 *  every one of those it painted six grey bars and waited on two requests,
 *  although the answer it was about to get was almost always the answer it
 *  had thirty seconds earlier.
 *
 *  Kept at module scope rather than in a store: one rail is ever on screen,
 *  it belongs to one pharmacy, and it dies with the tab. It is painted
 *  IMMEDIATELY on mount and then refreshed underneath, so what is on screen
 *  is never older than one request - the opposite of a cache that serves
 *  stale rows and waits to be asked. `STALE_AFTER` is the point past which
 *  the remembered copy is not worth painting at all: a queue from an hour
 *  ago is worse than six grey bars, because it reads as current.
 *
 *  NOT a replacement for the two-minute refresh, which still runs. */
const STALE_AFTER = 120_000;
let remembered: { at: number; work: Worklist; drafts: any[] } | null = null;

const MEANS: Record<string, string> = {
  waiting:
    "Captured and not yet fully handed out: not a draft, not cancelled, and "
    + "less has gone out than was written. Counted across the whole backlog, "
    + "not the rows on this rail.",
  critical:
    "Of what is waiting, the lines where a missed dose matters in hours — the "
    + "medicine or its category is on the time-critical list. Not the drug "
    + "schedule, which is a legal classification rather than an urgency.",
  overdue:
    "A repeat whose collection date has already passed and which still has "
    + "repeats left. The late slice of Due.",
  queue:
    "Everything waiting to be dispensed, most urgent first and oldest first "
    + "within that.",
  asked:
    "What patients have asked for themselves through the app and nobody has "
    + "answered yet — a repeat, a question, or a correction to their own "
    + "record.",
  chronics:
    "The patient's own record names a long-term condition. A fact about the "
    + "person, not about the medicine.",
  due:
    "A repeat falling in the next fortnight, the overdue ones included.",
  drafts:
    "Started and never finished. It holds no Rx number, so the queue cannot "
    + "see it: somebody was served halfway.",
};

/** Does any of this row's text contain what was typed?
 *
 *  A plain case-folded substring over the fields the row already shows, and
 *  nothing cleverer. On a rail where six rows are visible, somebody is
 *  searching for a name they half-remember or half-see, and a fuzzy match
 *  that answers "mut" with three other patients is worse than no search at
 *  all in front of a queue — it returns people who are not there.
 *
 *  An empty box matches everything, so the panels can filter unconditionally. */
const hits = (
  needle: string,
  ...fields: (string | number | null | undefined)[]
): boolean => {
  const want = needle.trim().toLowerCase();
  if (!want) return true;
  return fields.some((f) => String(f ?? "").toLowerCase().includes(want));
};

export default function DispensaryWorklist({
  onPick,
  onPickPast,
  onUndispense,
  onPickDraft,
  onPickRepeat,
  onCancel,
  leaving = [],
  panel: panelProp,
  onPanelChange,
  reloadOn,
  forPatient,
}: {
  /** WHO THE CONSOLE IS ON, so the rail can show their history instead of
   *  the shop's.
   *
   *      "it should show patient prescription history but if the patient
   *       is not selected it should show dispensary history"
   *
   *  Both are the same question with one filter different, so they are the
   *  same request with `patient_id` set or not. */
  forPatient?: { id: number; name: string } | null;
  /** Changes when the page has done something the queue should reflect.
   *  Without it the rail refreshed on a two-minute timer, so dispensing a line
   *  left the count unchanged for up to two minutes — after the one action that
   *  should visibly move it. */
  reloadOn?: number;
  /** Segment to show. Optional: the rail governs itself unless told otherwise,
   *  which is what lets a keyboard shortcut on the page open "Due". */
  panel?: Panel;
  onPanelChange?: (panel: Panel) => void;
  /** Called when a dispenser opens an N-Repeat — a script captured but not
   *  yet finished, so it holds no Rx number. */
  onPickDraft?: (draft: any) => void;
  /** Called when a dispenser clicks a queued line, so the page can open it. */
  onPick?: (row: QueueRow) => void;
  /** A script off the history, opened into the console - its patient, its
   *  prescriber and its lines. Separate from `onPick` because a dispensed
   *  script is not a queued line and bending one type to fit the other is
   *  how a row ends up carrying fields that mean nothing. */
  onPickPast?: (row: { patient_id: number; prescription_id: number }) => void;
  /** Take one handover back. The rail does not own the dialog - the page
   *  does, because that dialog reloads the list behind it. */
  onUndispense?: (dispensingId: number) => void;
  /** Cancel the script a queued line belongs to, without opening it. Absent for
   *  people who may not, and then no control is drawn. `lines` is how many
   *  queued lines that script has, since cancelling takes all of them. */
  onCancel?: (row: QueueRow, lines: number) => void;
  /** Scripts on their way off the rail — cancelled a moment ago, the server
   *  still being told. Shown going rather than vanishing, so the eye follows
   *  what happened and a failure putting one back is not a surprise. */
  leaving?: number[];
  /** Called when a dispenser clicks a repeat that is due. */
  onPickRepeat?: (row: ReminderRow) => void;
}) {
  const schedCode = useScheduleCodes();
  const toast = useToast();
  const [data, setData] = useState<Worklist | null>(null);
  /** Scripts somebody started and did not finish.
   *
   *  Its endpoint says it plainly, oldest first, the stalest is the risk, and
   *  nothing showed them. A draft is a patient who was served halfway: the
   *  medicine is not dispensed, the queue does not know about it because it has
   *  no Rx number yet, and the only person who knows is whoever walked away
   *  from it. */
  const [drafts, setDrafts] = useState<any[]>([]);
  const [draftsUnknown, setDraftsUnknown] = useState(false);
  // HISTORY IS WHAT THE RAIL OPENS ON.
  //
  //     "in the shortlist bar in the right in the dispensary consol, it
  //      should show patient prescription history but if the patient is
  //      not selected it should show dispensary history. those are the
  //      only things we should show"
  //
  // The queue was the default because the rail was built as a worklist.
  // But a dispenser standing at the console is nearly always mid-script,
  // and the question in front of them is "what has this patient had
  // before" - not "what else is outstanding in the shop". The lists that
  // answer the second question are all still here, one press away.
  const [ownPanel, setOwnPanel] = useState<Panel>("history");
  /** Whether the other lists are showing. Shut by default: they are the
   *  exception now, and a rail that opens with seven controls on it is
   *  the thing being complained about. */
  const [moreOpen, setMoreOpen] = useState(false);
  const [past, setPast] = useState<PastLine[] | null>(null);
  const [pastFailed, setPastFailed] = useState("");
  /** The script whose paper is open, if any. Held here rather than on each
   *  row so only one dialog can ever exist. */
  const [papering, setPapering] = useState<PastScript | null>(null);
  /** Bumped when a file is attached or removed, so the history reloads and
   *  the paperclip's mark comes from the server rather than from a guess
   *  made on the client about what the dialog just did. */
  const [pastKey, setPastKey] = useState(0);
  const panel = panelProp ?? ownPanel;
  const setPanel = (next: Panel) => { setOwnPanel(next); onPanelChange?.(next); };
  const [failed, setFailed] = useState("");
  /** What the tile that was pressed narrows its panel to; "" is the whole panel.
   *
   *  This is what makes the three tiles worth their room. Waiting and
   *  Time-critical both used to call `setPanel("queue")` and show the same
   *  unfiltered list, and Time-critical's own highlight read
   *  `panel === "queue" ? "" : ""` — a ternary with one answer either way, so
   *  the tile could never light up and pressing it did nothing anybody could
   *  see. Local, not lifted: the page's keyboard shortcuts choose a panel, and
   *  a shortcut landing on an inherited filter would show a short list for a
   *  reason that is nowhere on the screen. */
  const [only, setOnly] = useState<"" | "critical" | "overdue">("");
  /** What is typed in the search that replaced the heading. */
  const [find, setFind] = useState("");
  /** Which page of the open panel is drawn. Reset whenever the panel or the
   *  search changes: page 4 of a list that has just become eleven rows long
   *  is an empty rail with a working footer, which reads as a fault. */
  const [page, setPage] = useState(0);
  useEffect(() => { setPage(0); }, [panel, find, only]);
  /** Open a panel, optionally narrowed. Every tile and tab goes through here,
   *  so a filter cannot survive a move to a panel it does not apply to. */
  const show = (next: Panel, narrow: "" | "critical" | "overdue" = "") => {
    setOnly(narrow);
    setPanel(next);
  };

  /* Returns the promise rather than dropping it.
     Without the `return` the refresh button had nothing to wait on: it resolved
     the instant it was pressed, so the spin lasted one frame and the control was
     back to looking idle while the request was still in flight. Anything that
     wants to know when a load has finished, a busy control, a test, needs the
     promise handed back, not started and forgotten. */
  const load = useCallback(() => {
    // The drafts are read alongside the queue rather than only when their tab
    // is opened: the count is on the tab, and a tab that says nothing until
    // you press it is a tab nobody presses.
    api.get<any[]>("/api/prescriptions/queue/unfinished?limit=50")
      .then((d) => {
        setDrafts(d); setDraftsUnknown(false);
        remembered = { at: Date.now(), work: remembered?.work as Worklist,
                       drafts: d };
      })
      // A half-captured script is somebody still waiting. Saying every one
      // was finished, on a read that failed, is how they keep waiting.
      .catch(() => { setDrafts([]); setDraftsUnknown(true); });
    return api.get<Worklist>("/api/dispensary/worklist")
      .then((w) => {
        setData(w); setFailed("");
        remembered = { at: Date.now(), work: w,
                       drafts: remembered?.drafts ?? [] };
      })
      .catch((e) => setFailed(errorText(e, "The worklist could not be loaded.")));
  }, []);

  /**
   * Answer one of the app's repeat requests.
   *
   * The reason is asked for ONLY on a refusal, and it is required there. A
   * patient who is told no and not told why rings the shop, which is the call
   * this whole feature exists to save.
   */
  const answer = useCallback(async (row: AskedRow,
                                    verdict: "ready" | "declined") => {
    let reason = "";
    if (verdict === "declined") {
      reason = (window.prompt(
        `Why can ${row.product} not be done for ${row.patient}?`) || "").trim();
      if (!reason) return;
    }
    try {
      await api.post(
        `/api/dispensary/repeat-requests/${row.id}/${verdict}`,
        verdict === "declined" ? { reason } : {});
      // Gone from the list the moment it is answered, so two people working
      // the same rail do not both act on it.
      setData((was) => was && {
        ...was,
        requests: was.requests.filter((r) => r.id !== row.id),
        counts: { ...was.counts,
                  asked: Math.max(0, (was.counts.asked ?? 1) - 1) },
      });
    } catch (e) {
      setFailed(errorText(e, "That answer did not go through."));
    }
  }, []);

  /**
   * Answer a question, or decide a proposed correction.
   *
   * A reply is always asked for, and on a refusal it is required: a patient
   * told nothing is a patient ringing to find out, which is the call these
   * features exist to save. Applying a correction is the ONE path by which
   * the app can change an address or a number, and a person is standing here.
   */
  const answerSaid = useCallback(async (row: SaidRow, accept: boolean) => {
    const asking = row.kind === "detail"
      ? (accept
          ? `Change ${row.patient}'s ${row.field_said.toLowerCase()} to "${row.proposed}"? Add a note if you like.`
          : `Why is ${row.patient}'s ${row.field_said.toLowerCase()} not being changed?`)
      : `Reply to ${row.patient}:`;
    const reply = (window.prompt(asking) || "").trim();
    if (!reply && !(row.kind === "detail" && accept)) return;
    try {
      await api.post(`/api/dispensary/patient-messages/${row.id}/reply`,
                     { reply, accept });
      setData((was) => was && {
        ...was,
        messages: was.messages.filter((m) => m.id !== row.id),
        counts: { ...was.counts,
                  asked: Math.max(0, (was.counts.asked ?? 1) - 1) },
      });
    } catch (e) {
      setFailed(errorText(e, "That reply did not go through."));
    }
  }, []);

  useEffect(() => {
    // PAINT WHAT WE HAD, THEN GO AND ASK. Only if it is fresh enough to be
    // worth looking at - see `STALE_AFTER`. `load()` runs either way, so
    // this never serves an old list instead of a new one, only before it.
    if (remembered && Date.now() - remembered.at < STALE_AFTER) {
      if (remembered.work) setData(remembered.work);
      if (remembered.drafts.length) setDrafts(remembered.drafts);
    }
    load();
    // Refreshed rather than left stale: a queue that was right an hour ago is
    // worse than an empty one, because it reads as current.
    const timer = window.setInterval(load, 120_000);
    return () => window.clearInterval(timer);
  }, [load]);

  // And immediately when the page says something changed.
  useEffect(() => { if (reloadOn) load(); }, [reloadOn, load]);

  // WHAT HAS ALREADY GONE OUT - theirs, or the shop's.
  //
  // One request either way: `/api/dispensing/history` takes `patient_id`,
  // so "this patient's" and "this dispensary's" are the same question with
  // one filter different. Asked only while the history panel is the one
  // showing, so the other lists cost nothing.
  useEffect(() => {
    if (panel !== "history") return;
    let dropped = false;
    setPast(null);
    setPastFailed("");
    // ENOUGH TO PAGE OVER, because these are gathered into scripts before
    // they are shown and a script is several lines. The rail pages what it
    // holds, the same way every other panel here does.
    const params = new URLSearchParams({ page: "1", per_page: "120" });
    if (forPatient?.id) params.set("patient_id", String(forPatient.id));
    api.get<{ items: PastLine[] }>(`/api/dispensing/history?${params}`)
      .then((r) => { if (!dropped) setPast(r.items || []); })
      .catch((e) => {
        if (dropped) return;
        // SAID, NOT SWALLOWED. An empty rail and a rail that could not ask
        // look identical, and one of them is a patient with no history
        // while the other is a fault.
        setPastFailed(errorText(e, "That history could not be read."));
        setPast([]);
      });
    return () => { dropped = true; };
  }, [panel, forPatient?.id, reloadOn, pastKey]);

  /** Throw an unfinished script away.
   *
   *  Only ever a draft - the server refuses anything with an Rx number on it,
   *  because a dispensed script is a record and is cancelled, not deleted.
   *  Asked for before it happens: a half-captured script is somebody's work,
   *  and the row says nothing about how much of it there is beyond an item
   *  count. Gone from the list the moment the server agrees, so two people
   *  working the same rail do not both press it.
   */
  const [binning, setBinning] = useState<number | null>(null);
  const discard = useCallback(async (d: any) => {
    const named = d.draft_ref || "this unfinished script";
    const items = d.items?.length ?? 0;
    if (!window.confirm(
      `Throw ${named} away?\n\n`
      + `${items} item${items === 1 ? "" : "s"} captured`
      + `${d.patient ? ` for ${d.patient.first_name} ${d.patient.last_name}` : ""}.`
      + `\n\nThis cannot be undone.`)) return;
    setBinning(d.id);
    try {
      await api.delete(`/api/prescriptions/${d.id}/draft`);
      setDrafts((was) => was.filter((x) => x.id !== d.id));
      remembered = null;
      toast.ok(`${named} was thrown away`);
    } catch (e) {
      setFailed(errorText(e, "That draft could not be thrown away."));
    } finally {
      setBinning(null);
    }
  }, [toast]);

  if (failed) {
    return (
      <aside className="wl">
        {/* No heading and no search: there is no list to search, and a box
            that takes typing and can answer nothing is worse than none. The
            sentence says what happened, which is the only thing this rail can
            honestly carry right now. */}
        <p className="wl-empty">{failed}</p>
        <BusyButton className="btn ghost small" onClick={load} icon={ArrowsClockwise} busyLabel="Trying…"><ArrowClockwise size={14} weight="bold" /> 
          Try again
        </BusyButton>
      </aside>
    );
  }

  /* SCOPED LOADING.
   *
   * There was a branch here that returned the rail with one word and six grey
   * bars. So on arrival there was no refresh button, no Waiting tile and no
   * tabs: the reader was shown a panel that did not say what it was for, and
   * then a different panel. None of that furniture is fetched. The three tiles
   * are labelled in this file and they are also the panel's filters, so
   * withholding them withheld controls as well as words — and the search in
   * the head is the same argument again: it filters what is already here, so
   * it can be typed in before the first row lands. */
  const counts = data?.counts;

  /* WHAT IS ACTUALLY SHOWN: the tile's narrowing, then the search.
   *
   * Derived here, once, rather than inside each panel, so a row cannot be in
   * one panel's reckoning and out of another's for a reason nobody wrote
   * down. The searched fields are the ones the row prints — searching text a
   * dispenser cannot see returns rows they cannot account for. */
  const queueRows = (data?.queue ?? [])
    .filter((r) => only !== "critical" || r.band === 1)
    .filter((r) => hits(find, r.patient, r.product, r.rx_number, r.band_label));
  const askedRows = (data?.requests ?? [])
    .filter((r) => hits(find, r.patient, r.product, r.note, r.deliver_to));
  const saidRows = (data?.messages ?? [])
    .filter((r) => hits(find, r.patient, r.body, r.proposed, r.field_said,
                        r.current));
  const chronicRows = (data?.chronics ?? [])
    .filter((r) => hits(find, r.patient, r.conditions, r.call, r.state));
  const dueRows = (data?.reminders ?? [])
    .filter((r) => only !== "overdue" || r.overdue)
    .filter((r) => hits(find, r.patient, r.product, r.call));
  const draftRows = drafts.filter((d) => hits(
    find, d.draft_ref,
    d.patient ? `${d.patient.first_name} ${d.patient.last_name}` : ""));

  /* ONE PAGE WINDOW, SHARED BY EVERY PANEL.
     The window is worked out once rather than per list, so two panels can
     never disagree about which page they are on, and `setPage(0)` on a panel
     or search change is the only thing that has to be remembered. */
  const from = page * ROWS_A_PAGE;
  const to = from + ROWS_A_PAGE;
  const pageOf = <T,>(rows: T[]) => rows.slice(from, to);

  /** The footer, drawn only where there is more than one page of anything.
   *
   *  A rail 320px wide cannot carry numbered pages, so it carries the two
   *  arrows and the sentence that stops paging being disorienting: WHICH
   *  rows these are, out of HOW MANY. Without the total, a dispenser who
   *  cannot find a patient does not know whether to search or to press
   *  next, which is the whole reason the rail says how long its lists are
   *  in the first place. */
  const pager = (total: number) => (total <= ROWS_A_PAGE ? null : (
    <div className="wl-pager">
      <button type="button" className="wl-page-go" disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              aria-label="The page before">
        <CaretLeft size={12} weight="bold" />
      </button>
      <span className="wl-page-said">
        {from + 1}&ndash;{Math.min(to, total)} of {total}
      </span>
      <button type="button" className="wl-page-go" disabled={to >= total}
              onClick={() => setPage((p) => p + 1)}
              aria-label="The page after">
        <CaretRight size={12} weight="bold" />
      </button>
    </div>
  ));

  /* THE ASKED PANEL DRAWS TWO LISTS IN ONE BOX, so they page as one
     sequence - messages first, then requests. Paging them separately would
     put page 2 of one beside page 1 of the other in the same scroll, which
     is a list that cannot be read in order. */
  const saidShown = saidRows.slice(from, to);
  const askedFrom = Math.max(0, from - saidRows.length);
  const askedShown = askedRows.slice(
    askedFrom, askedFrom + (ROWS_A_PAGE - saidShown.length));

  return (
    <aside className="wl">
      <div className="wl-head">
        {/* THE SEARCH IS THE HEADING NOW.
            "Worklist" labelled a rail that is unmistakably the worklist: it
            sits inside the dispensary, under three named tiles and four named
            tabs. What the word cost was the only strip of this panel wide
            enough to ask for a name in — so a patient ringing about a script
            forty rows down was found by scrolling, during the call. */}
        {/* A GLASS AND A PLACEHOLDER THAT SAYS WHAT GOES IN IT.
            "Search this list" names the box rather than its contents, and a
            bare bordered box beside three tiles read as an input nobody had
            labelled. The top search sets the pattern this follows. */}
        {/* ONE STRIP, THE WIDTH OF EVERYTHING BELOW IT.
            The refresh used to sit outside the field, so the search ended
            thirty pixels short of the tiles under it and the panel had a
            ragged right edge nothing explained. It belongs to the list the
            field searches, so it goes inside the same frame: magnifier,
            field, refresh, with the frame's own edges lining up with the
            figures strip and the tabs.

            Turns while it is loading. A refresh that looks identical before
            and after the press is why people press it four times. */}
        <span className="wl-find-wrap">
          <MagnifyingGlass size={14} weight="bold" aria-hidden="true" />
          <input
            className="wl-find"
            type="search"
            value={find}
            onChange={(e) => setFind(e.target.value)}
            placeholder="Name, Rx number, medicine…"
            aria-label="Search the worklist panel showing"
          />
          <BusyButton
            className="wl-find-go"
            onClick={load}
            icon={ArrowsClockwise}
            title="Refresh"
            aria-label="Refresh the worklist"
          />
          <button type="button" className="wl-dots"
                  aria-expanded={moreOpen}
                  title={moreOpen
                    ? "Back to what came before"
                    : "Waiting, time-critical, overdue, asked, chronic, due"}
                  onClick={() => {
                    if (moreOpen) show("history");
                    setMoreOpen(!moreOpen);
                  }}>
            <DotsThreeVertical size={16} weight="bold" />
          </button>
        </span>
        {/* WHAT PUTS A ROW ON THE LIST YOU ARE LOOKING AT.
            Each of these words - Waiting, Asked, Chronic, Due - is one
            somebody is sure they already understand, which is why every one
            of them is defined in exactly one place in the backend and
            `MEANS` carries that definition to the screen. It was on the
            TAB'S HOVER, and a definition you have to find by resting a mouse
            on the thing you have already pressed is a definition nobody
            reads: "I only understand drafts" is what that produces.

            So it is a control, in one fixed place, and it answers for
            whichever list is open - including the two narrowed ones, where
            the tab underneath is not even the thing being described. */}
        {/* WHERE THE INFO ICON WAS, AND INSTEAD OF IT.
            The icon explained what puts a row on a list that is no
            longer what the rail opens on - so it was a definition of
            something nobody is looking at, sitting where the control for
            the thing they ARE looking at belongs. Each list still carries
            its own meaning as its title; this is one press away.

            It was briefly a full-width bar under the heading, which made
            a door into a row of the list and put two controls on two
            lines where the rail has room for one. */}
        {/* IT SAT OUTSIDE THE FRAME, WHICH IS WHY THE PANEL LOOKED CROOKED.
            Measured at 1680px: the rows ran 1323..1623 and the search frame
            stopped at 1587, because this button took the last 36px of the
            row as a sibling. So the comment above claiming the frame's
            edges line up with the strip below was true on the left and
            wrong on the right, by exactly the width of this control.
            Inside the frame, beside the refresh, both of them borderless:
            one instrument, two actions, and the frame reaches the same
            right edge as every row under it. */}
      </div>

      {/* The three numbers a dispenser acts on, before any list — and each one
          is the filter that reaches its own number. Waiting is the queue,
          Time-critical is band 1 of it, Overdue is the late end of the repeat
          book: three destinations none of the four tabs below can reach. */}
      {moreOpen && (
      <div className="wl-stats">
        <button
          className={`wl-stat${panel === "queue" && only !== "critical" ? " is-on" : ""}`}
          onClick={() => show("queue")}
          title={MEANS.waiting}
        >
          <b><Figure ready={!!counts} w="3ch">{counts?.waiting}</Figure></b>
          <span>Waiting</span>
        </button>
        <button
          className={`wl-stat${panel === "queue" && only === "critical" ? " is-on" : ""}${counts?.time_critical ? " is-urgent" : ""}`}
          onClick={() => show("queue", "critical")}
          title={MEANS.critical}
        >
          <b><Figure ready={!!counts} w="3ch">{counts?.time_critical}</Figure></b>
          <span>Time-Critical</span>
        </button>
        <button
          className={`wl-stat${panel === "due" && only === "overdue" ? " is-on" : ""}${counts?.overdue_repeats ? " is-urgent" : ""}`}
          onClick={() => show("due", "overdue")}
          title={MEANS.overdue}
        >
          <b><Figure ready={!!counts} w="3ch">{counts?.overdue_repeats}</Figure></b>
          <span>Overdue</span>
        </button>
      </div>

      )}

      {/* Label and count as separate elements rather than one string.
          The count is the half that changes and the half worth reading, and
          keeping them apart lets the number stay legible when the rail is
          narrow enough to clip the word. */}
      {moreOpen && (
      <div className="wl-tabs">
        {/* FOUR, NOT FIVE.
            "Queue" was Waiting under a second name: one filter, one set of
            rows, the same number printed in two places, and two controls that
            did the same thing. Five tabs in a two-column grid also sat 3 + 2,
            so the rail ended on a half-row. The Waiting tile above is the way
            into the queue, and these four are the lists that genuinely differ
            from one another.

            The names are written here and the counts are not, so the names are
            drawn at once and only the figures wait. A tab whose word is a grey
            bar is a tab nobody can decide to press. Each carries its meaning
            as its title, because Asked and Due are the two words on this rail
            that everybody thinks they already understand. */}
        {([// What patients have asked for themselves, first: somebody is
           // waiting on an answer to each one.
           ["asked", "Asked", counts?.asked ?? data?.requests?.length],
           ["chronics", "Chronic", data?.chronics.length],
           // The whole repeat book, not the page of it that was sent.
           ["due", "Due", counts ? counts.due ?? data?.reminders.length : undefined],
           ["drafts", DRAFT_SCRIPT_PLURAL, drafts.length]] as
             [Panel, string, number | undefined][])
          .map(([key, label, n]) => (
          <button
            key={key}
            className={panel === key ? "on" : ""}
            onClick={() => show(key)}
            title={n === undefined ? MEANS[key] : `${label}: ${n}. ${MEANS[key]}`}
          >
            <span>{label}</span>
            <span className="wl-tab-n">
              <Figure ready={n !== undefined} w="2ch">{n}</Figure>
            </span>
          </button>
        ))}
      </div>
      )}

      {/* ONE DIALOG FOR THE WHOLE RAIL, outside the row that opened it, so
          it survives the list redrawing underneath. `onChanged` reloads the
          history rather than patching the row, because the count it would be
          patching is the server's. */}
      {papering?.prescription_id && (
        <ScriptPaper
          script={{ prescriptionId: papering.prescription_id,
                    rxNumber: papering.rx_number,
                    patient: papering.patient }}
          onClose={() => setPapering(null)}
          onChanged={() => setPastKey((n) => n + 1)} />
      )}

      {panel === "history" && (() => {
        const scripts = intoScripts(past || []);
        return (
        <div className="wl-list wl-past">
          {pastFailed && <p data-said className="wl-empty">{pastFailed}</p>}
          {/* THE RAIL'S OWN GHOST ROW, NOT A TABLE'S.
              `GhostRows` renders a <tbody> of <tr>/<td> - it is the
              skeleton for a DATA TABLE. Dropped into this <div> list the
              browser builds anonymous table boxes around it, which is why
              the rail loaded as a grid of lines and boxes instead of
              skeletons. Reported in exactly those words.

              Every other panel here draws `.wl-row.wl-row-ghost` with
              `Block`s shaped like the row that is coming, so the rail does
              not change height when the answer lands. These three blocks
              are the patient, the medicines and the script number. */}
          {past === null && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost"
                 aria-hidden="true">
              <Block w="58%" h={13} />
              <Block w="80%" h={11} />
              <Block w="34%" h={10} />
            </div>
          ))}
          {past !== null && !pastFailed && scripts.length === 0 && (
            <p data-said className="wl-empty">
              {forPatient
                ? `Nothing has been dispensed to ${forPatient.name} here yet.`
                : "Nothing has been dispensed here yet today."}
            </p>
          )}
          {pageOf(scripts).map((rx) => (
            <div
              key={rx.prescription_id ?? `one-${rx.rx_number}-${rx.when}`}
              /* AND THE SAME MARK THE DISPENSING HISTORY DRAWS.
                 This list and that page show the same dispensings, and only
                 one of them said that a claim had been refused. Asked for:
                 "the default history in the shortlist there and the patient
                 history as well we should be able to see the items color
                 coded to the left ... like in the dispensary history page".
                 `claimVerdict.rowTone` is the one definition all three read,
                 so they cannot come to disagree about what a shortfall is.
                 A script with no claim behind it gets no mark, which is
                 itself the answer to "was there a claim on this one". */
              className={`wl-row wl-past-row `
                + rowTone(rx.claim_status, rx.patient_liable,
                          !!(rx as { recorded_by_hand?: boolean })
                            .recorded_by_hand)}
            >
            <button
              type="button"
              className="wl-past-open"
              // PRESSING IT OPENS THE SCRIPT, which is the point of the
              // rail: the patient, the prescriber and the lines go into
              // the console, the same way a queued script does.
              //
              // A counter supply has no script to open, so it is not a
              // button that does nothing - the handler is simply absent
              // and the row is inert.
              disabled={!rx.prescription_id || !rx.patient_id}
              onClick={() => {
                if (!rx.prescription_id || !rx.patient_id) return;
                onPickPast?.({ patient_id: rx.patient_id,
                               prescription_id: rx.prescription_id });
              }}
            >
              {/* THE PATIENT IS THE HEADLINE. Asked for that way, and it
                  is what a dispenser is looking for: a script is found by
                  remembering who it was for. Blue, because that is the
                  colour a person wears everywhere else here. */}
              <span className="wl-past-what ent-person">
                {rx.patient || "no patient recorded"}
              </span>
              <span className="wl-past-when">
                {new Date(rx.when).toLocaleDateString()}
              </span>
              {/* The medicines, in the medicine colour. Named rather than
                  counted: "3 items" tells a dispenser nothing they can
                  recognise a script by. */}
              <span className="wl-past-who ent-medicine">
                {rx.medicines.join(", ")}
              </span>
              <span className="wl-past-rx">{rx.rx_number}</span>
            </button>

            {/* WHOSE MONEY IT WAS, AND THE ONE CORRECTION THAT FITS IT.
                Asked for as "a tag that shows if it was a claim or not and
                if so there can be a reverse icon just like in the
                dispensary history and if no you can just put the non
                dispense button".

                They are not two halves of one control: reversing a claim
                is a conversation with a funder and taking a line back is
                an entry on a till slip. Showing the wrong one is how a
                dispenser undoes the wrong thing. */}
            <div className="wl-past-foot">
              {/* WHETHER IT WAS A REPEAT, where the funder's name used to be.
                  Asked for: "labels that say whether is a repeat or not that
                  can be the button that replaces Cash / the aid name".

                  The money did not disappear - it moved to the mark down the
                  left of the row, which now carries grey for cash as well as
                  green for a claim that was paid. That is a better home for
                  it: whose money it was is one of five states the mark
                  already shows at a glance, while whether somebody is back
                  for more of the same is a different question entirely and
                  had nowhere to be said.

                  The funder's name stays in the title, because a dispenser
                  reversing a claim wants to know who they are about to ring
                  and must not have to open the script to find out. */}
              <span className={`wl-tag${rx.is_repeat ? " is-repeat" : " is-quiet"}`}
                    title={(rx.claim_id
                             ? `${rx.claim_number || "A claim"}`
                               + (rx.scheme_name ? ` with ${rx.scheme_name}` : "")
                             : "Paid for at the till, with no funder behind it")
                           + (rx.is_repeat
                              ? ". A repeat of a script already dispensed."
                              : ". Not a repeat.")}>
                {rx.is_repeat ? "Repeat" : "One-off"}
              </span>
              {rx.lines > 1 && (
                <span className="wl-tag is-quiet">{rx.lines} lines</span>
              )}
              <span className="wl-past-spacer" />
              {/* THE LABEL AGAIN, FOR A BAG THAT WENT OUT IN A CAR.
                  Named rather than an icon alone: the two controls beside it
                  undo things, and a third unlabelled glyph on a row about a
                  dispensing somebody is already nervous about is a press
                  nobody risks. "Delivery" says what it is about and the
                  tooltip says what pressing it does.

                  Drawn only where the server called this a delivery - from a
                  waybill against the sale, not from a guess - so the control
                  is absent rather than present-and-failing on a script that
                  was collected at the counter.

                  It does NOT re-open the console. A reprint is one press and
                  a piece of paper; making a dispenser load the whole script
                  to get a sticker is the work this is removing. */}
              {rx.delivered && (
                <BusyButton type="button" className="wl-past-deliver"
                            title={`Print the delivery label for ${
                              rx.rx_number || "this script"} again`
                              + ". It prints the address the bag was sent to,"
                              + " which is not always the patient's own."}
                            onClick={async () => {
                              await printDeliveryLabel(
                                { sale_id: rx.sale_id,
                                  prescription_id: rx.prescription_id },
                                toast);
                            }}>
                  <Truck size={13} weight="bold" />
                  <span>Delivery</span>
                </BusyButton>
              )}
              {/* THE PAPER, TO THE LEFT OF THE TWO CORRECTIONS.
                  Asked for: a link button that opens the attachment dialog,
                  showing whether the script already has paper on it.

                  ALWAYS DRAWN, marked only when there is something on file.
                  246 scripts of 179,372 carry a file - a control that
                  appeared only on those would be invisible on every screen
                  anybody is looking at, and attaching the first file is
                  exactly what somebody is here to do.

                  Absent on a counter supply, which has no script to attach
                  anything to. */}
              {rx.prescription_id && (
                <button type="button"
                        className={`icon-btn is-paper${
                          rx.script_documents > 0 ? " has-paper" : ""}`}
                        onClick={() => setPapering(rx)}
                        aria-label={rx.script_documents > 0
                          ? `${rx.script_documents} file(s) on ${
                              rx.rx_number || "this script"}`
                          : `Attach paper to ${rx.rx_number || "this script"}`}
                        title={rx.script_documents > 0
                          ? `${rx.script_documents} file${
                              rx.script_documents === 1 ? "" : "s"} on this `
                            + "script. Opens them, and takes another."
                          : "Nothing is on file for this script. "
                            + "Opens the dialog to attach it."}>
                  <Paperclip size={13} weight="bold" />
                </button>
              )}
              {rx.claim_id ? (
                <button type="button" className="icon-btn is-reverse"
                        onClick={() => takeItBack({
                          saleId: rx.sale_id ?? 0,
                          saleNumber: rx.sale_number || "",
                          claimId: rx.claim_id as number,
                          funder: rx.scheme_name || "",
                          rxId: rx.prescription_id ?? null,
                        })}
                        aria-label={`Reverse ${rx.claim_number || "this claim"}`}
                        title={`Reverse ${rx.claim_number || "this claim"}`
                               + (rx.scheme_name ? ` with ${rx.scheme_name}` : "")
                               + ". The reason is asked for."}>
                  <ArrowUUpLeft size={13} weight="bold" />
                </button>
              ) : (
                /* AN ICON, THE SIZE AND SHAPE OF THE REVERSE BESIDE IT.
                   These two are the same act in two currencies - undoing
                   a hand-over - and they sat as a 13px glyph and a word
                   in a pill, at two heights, in the same corner of two
                   cards. A cash script and a claim now wear the same
                   control and sit on the same line.

                   The name it acts on stays in the title, because a
                   script can be several hand-overs and this takes back
                   ONE: a control that says "not dispensed" over four
                   lines and reverses one is worse than one that says
                   which. */
                <button type="button" className="icon-btn is-undo"
                        onClick={() => onUndispense?.(rx.last_dispensing_id)}
                        aria-label={`Take back ${rx.last_product}`}
                        title={rx.lines > 1
                          ? `Not dispensed: take back ${rx.last_product}, `
                            + `the last of ${rx.lines} handed over on this script`
                          : `Not dispensed: take back ${rx.last_product}`}>
                  <XCircle size={13} weight="bold" />
                </button>
              )}
            </div>
            </div>
          ))}
          {pager(scripts.length)}
        </div>
        );
      })()}

      {panel === "drafts" && (
        <div className="wl-list">
          {draftsUnknown && (
            <p data-said className="wl-empty">
              What was left half-captured could not be read, so this is not a
              statement that every script was finished.
            </p>
          )}
          {!draftsUnknown && draftRows.length === 0 && (
            <p className="wl-empty">
              {find
                ? `No unfinished script matches “${find}”.`
                : "Nothing was left half-captured. Every script started has "
                  + "been finished or cancelled."}
            </p>
          )}
          {pageOf(draftRows).map((d) => (
            <div key={d.id} className="wl-row-pair">
            <button
              className="wl-row"
              onClick={() => onPickDraft?.(d)}
              title="Started and never finished"
            >
              <span className="wl-row-top">
                <span className="wl-patient tone-person">
                  {d.patient
                    ? `${d.patient.first_name} ${d.patient.last_name}`
                    : "No patient yet"}
                </span>
                <span className="wl-qty">
                  {(d.items?.length ?? 0)} item{(d.items?.length ?? 0) === 1 ? "" : "s"}
                </span>
              </span>
              <span className="wl-row-sub">
                {d.draft_ref || "draft"}
                {d.updated_at && ` · last touched ${new Date(d.updated_at).toLocaleDateString()}`}
              </span>
            </button>
            {/* THE ONE LIST ON THIS RAIL WHOSE ROWS CAN BE THROWN AWAY.
                Everything else here is a thing that has to be DONE - a line
                waiting, a repeat due, a question asked - and none of them
                stop existing because somebody is tired of looking at them.
                A draft is the exception: it is this shop's own half-finished
                typing, it holds no Rx number, nothing has been dispensed
                against it and nobody outside the building knows it exists.
                Left for ever, the list it is on stops being read, and the
                genuinely abandoned capture hides the one somebody meant to
                come back to this afternoon.

                The server refuses anything that is not a draft, so this
                cannot reach a dispensed script even if the rail is wrong
                about what it is holding. */}
            <button
              type="button"
              className="wl-row-bin"
              disabled={binning === d.id}
              onClick={() => void discard(d)}
              aria-label={`Throw ${d.draft_ref || "this unfinished script"} away`}
              title="Throw this unfinished script away">
              <Trash size={13} />
            </button>
            </div>
          ))}
          {pager(draftRows.length)}
        </div>
      )}

      {panel === "queue" && (
        <div className="wl-list">
          {/* The rail's shape while the queue is on its way. Rows are the one
              genuinely fetched thing in this panel, so rows are what pulse,
              at the count the rail usually holds. */}
          {!data && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost" aria-hidden="true">
              <Block w="62%" h={13} />
              <Block w="40%" h={11} />
            </div>
          ))}
          {/* THE THREE WAYS THIS PANEL CAN BE EMPTY ARE THREE DIFFERENT
              FACTS, and one sentence for all of them is how "nothing waiting"
              comes to mean "your search found nobody". */}
          {data && queueRows.length === 0 && (
            <p className="wl-empty">
              {find
                ? `Nothing on the queue matches “${find}”.`
                : only === "critical"
                  ? "Nothing waiting is time-critical."
                  : "Nothing waiting to be dispensed."}
            </p>
          )}
          {pageOf(queueRows).map((row) => (
            // One wrapper per line: the row opens the script, and the cancel
            // control beside it cannot live inside it — a button inside a
            // button is not allowed, and the click would open the script too.
            <div key={row.item_id}
                 className={`wl-row-wrap${onCancel ? " has-cancel" : ""}`
                   + (leaving.includes(row.prescription_id) ? " is-leaving" : "")}>
            <button
              className={`wl-row ${BAND_CLASS[row.band]}`}
              onClick={() => onPick?.(row)}
              title={`${row.reason} · booked ${row.booked_for}`}
            >
              <span className="wl-row-top">
                {/* The name first and the shield hard against the end of it,
                    one unit: a glyph set out on the left edge reads as a
                    column of its own and pushes every name along, and the
                    name is what is being looked for. The pair is one flex
                    child so the free space in the row falls between it and
                    the money, not between the name and its own badge. The
                    same glyph the rest of the product uses for a scheme, so
                    there is nothing to learn. */}
                <span className="wl-who">
                  <span className="wl-patient tone-person">{row.patient}</span>
                  {row.insured && (
                    <ShieldCheck className="wl-insured" size={13} weight="fill"
                                 aria-label="On a medical scheme" />
                  )}
                </span>
                {/* Beside the quantity, where the eye already goes for a
                    number. The rail listed two hundred names and no money, so
                    it could not be worked in the order that pays, which on a
                    short-staffed morning is the only question. */}
                <span className="wl-qty">
                  <RepeatValue value={row.value} size="chip" />
                  {" "}×{row.quantity}
                </span>
              </span>
              <span className="wl-row-mid tone-medicine">{row.product}</span>
              <span className="wl-row-foot">
                {/* First, so a held patient is not called to the counter. */}
                {row.hold && (
                  <span className="wl-tag wl-tag-held" title={`On hold: ${row.hold.reason}`}>
                    on hold
                  </span>
                )}
                <span className="wl-tag">{row.band_label}</span>
                {row.is_repeat && (
                  <span className="wl-tag wl-tag-repeat"
                        title={`Repeat ${row.repeats_used} of ${row.repeats_allowed}`
                               + (row.value_remaining
                                  ? ` · ${row.repeats_left} left, worth `
                                    + row.value_remaining.toFixed(2)
                                  : "")}>
                    repeat {row.repeats_used}/{row.repeats_allowed}
                  </span>
                )}
                {row.schedule >= 5 && <span className="wl-tag wl-tag-sched">{schedCode(row.schedule)}</span>}
                {/* ALREADY TRIED, AND REFUSED. Not a hold - nobody decided
                    this; the dispensing was attempted and the server said no.
                    Worth a tag because the work is different: something has
                    to be put right before it is worth calling this patient to
                    the counter, and the reason is in the dispensing history
                    under "Did not go through". */}
                {!!row.refused && row.refused > 0 && (
                  <span className="wl-tag wl-tag-held"
                        title={`Tried ${row.refused} time`
                               + (row.refused === 1 ? "" : "s")
                               + " and refused. The dispensing history says why."}>
                    refused {row.refused > 1 ? `×${row.refused}` : ""}
                  </span>
                )}
                {/* Days waiting, not the date. "8 days" is actionable; a date
                    means arithmetic. */}
                <span className={`wl-wait${row.waiting_days > 14 ? " is-stale" : ""}`}
                      title={row.waiting_days <= 0
                        ? "Booked in today"
                        : `Waiting ${row.waiting_days} days`}>
                  {row.waiting_days <= 0 ? "today" : `${row.waiting_days}d`}
                </span>
              </span>
            </button>
            {onCancel && (
              <button type="button" className="wl-row-cancel"
                      title={`Cancel ${row.rx_number}`}
                      aria-label={`Cancel ${row.rx_number} for ${row.patient}`}
                      onClick={() => onCancel(row, data!.queue.filter(
                        (q) => q.prescription_id === row.prescription_id).length)}>
                <XCircle size={16} />
              </button>
            )}
            </div>
          ))}
          {counts && counts.showing < counts.waiting && (
            // Said plainly. A list that quietly shows 200 of 258 is the same
            // lie as a total that reports its own cap — and once there is a
            // search box the cap matters more, not less: a name absent from
            // the sixty rows the server sent would otherwise read as a
            // patient who is not on the queue at all.
            <p className="wl-empty">
              {find || only === "critical"
                ? `Looked through the ${counts.showing} most urgent of `
                  + `${counts.waiting}, which is what this rail holds.`
                : `Showing the ${counts.showing} most urgent of ${counts.waiting}.`}
            </p>
          )}
          {/* UNDER the sentence about the backlog, not instead of it: the
              two say different things. That one is how much of the whole
              queue the SERVER sent; this one is where in what it sent you
              currently are. */}
          {pager(queueRows.length)}
        </div>
      )}

      {/* WHAT PATIENTS HAVE ASKED FOR THEMSELVES.
          The app lets somebody tap a repeat that is due. Nothing is dispensed
          by that tap: it writes a request, and this is where a pharmacist
          reads it. Two answers, and a refusal must carry a reason, because a
          "no" with nothing after it is a phone call to the shop to find out
          why. See backend services/repeat_requests.py. */}
      {panel === "asked" && (
        <div className="wl-list">
          {data && askedRows.length === 0 && saidRows.length === 0 && (
            <p className="wl-empty">
              {find
                ? `Nothing anybody has asked matches “${find}”.`
                : "Nobody has asked for anything."}
            </p>
          )}

          {/* QUESTIONS AND CORRECTIONS, above the repeat requests because a
              person is waiting on a reply to each and a reply takes longer
              to write than a repeat takes to answer.

              A correction shows what it would REPLACE beside what is
              proposed. Applying one is the only path in this system by which
              the app can change a patient's address or number, and it is
              reached from here, by a person. */}
          {saidShown.map((row) => (
            <div key={`m${row.id}`} className="wl-row">
              <span className="wl-row-top">
                <span className="wl-patient tone-person">{row.patient}</span>
                <span className="wl-tag">
                  {row.kind === "detail" ? row.field_said : "Question"}
                </span>
              </span>
              {row.kind === "detail" ? (
                <span className="wl-row-mid">
                  {row.current ? `${row.current} → ` : ""}{row.proposed}
                </span>
              ) : (
                <span className="wl-row-mid">{row.body}</span>
              )}
              <span className="wl-row-foot">
                {row.phone
                  ? <a href={`tel:${row.phone}`} className="wl-call">
                      <Phone size={11} weight="fill" /> {row.phone}
                    </a>
                  : null}
                <button className="wl-go" onClick={() => answerSaid(row, true)}>
                  {row.kind === "detail" ? "Change it" : "Reply"}
                </button>
                <button
                  className="wl-go wl-go-quiet"
                  onClick={() => answerSaid(row, false)}
                >
                  {row.kind === "detail" ? "Leave it" : "Cannot answer"}
                </button>
              </span>
            </div>
          ))}
          {askedShown.map((row) => (
            <div key={row.id} className="wl-row">
              <span className="wl-row-top">
                <span className="wl-patient tone-person">{row.patient}</span>
                <span className="wl-tag">
                  {row.want === "deliver" ? "Deliver" : "Collect"}
                </span>
              </span>
              {/* The MEDICINE wears the medicine colour; the quantity and the
                  repeats beside it are facts about the request, not about the
                  drug, so they stay the row's own ink. */}
              <span className="wl-row-mid">
                <span className="tone-medicine">{row.product}</span>
                {row.quantity ? ` · ${row.quantity}` : ""}
                {` · ${row.repeats_left} repeat(s) left`}
              </span>
              {row.want === "deliver" && row.deliver_to && (
                <span className="wl-row-mid">{row.deliver_to}</span>
              )}
              {row.note && <span className="wl-row-mid">{row.note}</span>}
              <span className="wl-row-foot">
                {row.phone
                  ? <a href={`tel:${row.phone}`} className="wl-call">
                      <Phone size={11} weight="fill" /> {row.phone}
                    </a>
                  : null}
                <button className="wl-go" onClick={() => answer(row, "ready")}>
                  It is ready
                </button>
                <button
                  className="wl-go wl-go-quiet"
                  onClick={() => answer(row, "declined")}
                >
                  Cannot do it
                </button>
              </span>
            </div>
          ))}
          {pager(saidRows.length + askedRows.length)}
        </div>
      )}

      {panel === "chronics" && (
        <div className="wl-list">
          {/* The rail's shape while the queue is on its way. Rows are the one
              genuinely fetched thing in this panel, so rows are what pulse,
              at the count the rail usually holds. */}
          {!data && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost" aria-hidden="true">
              <Block w="62%" h={13} />
              <Block w="40%" h={11} />
            </div>
          ))}
          {data && chronicRows.length === 0 && (
            <p className="wl-empty">
              {find
                ? `No chronic patient matches “${find}”.`
                : "No chronic patients on file."}
            </p>
          )}
          {pageOf(chronicRows).map((row) => (
            <div key={row.patient_id} className={`wl-row wl-state-${row.state.replace(/\s+/g, "-")}`}>
              <span className="wl-row-top">
                <span className="wl-patient tone-person">{row.patient}</span>
                {/* A chronic list ordered by name treats a patient worth four
                    dollars a month and one worth ninety exactly alike. */}
                <RepeatValue value={row.value} size="chip" />
                <span className="wl-tag">{row.state}</span>
              </span>
              <span className="wl-row-mid">{row.conditions}</span>
              <span className="wl-row-foot">
                {/* Who to ring, which for a chronic patient is often not them. */}
                {row.phone
                  ? <a href={`tel:${row.phone}`} className="wl-call"><Phone size={11} weight="fill" /> {row.call}</a>
                  : <span className="wl-wait">no number on file</span>}
                {row.next_due && <span className="wl-wait">due {row.next_due}</span>}
              </span>
            </div>
          ))}
          {pager(chronicRows.length)}
        </div>
      )}

      {panel === "due" && (
        <div className="wl-list">
          {/* The rail's shape while the queue is on its way. Rows are the one
              genuinely fetched thing in this panel, so rows are what pulse,
              at the count the rail usually holds. */}
          {!data && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost" aria-hidden="true">
              <Block w="62%" h={13} />
              <Block w="40%" h={11} />
            </div>
          ))}
          {data && dueRows.length === 0 && (
            <p className="wl-empty">
              {find
                ? `No repeat due in the next fortnight matches “${find}”.`
                : only === "overdue"
                  ? "No repeat is overdue."
                  : "No repeats due in the next fortnight."}
            </p>
          )}
          {/* A button, like every other row in this rail. These were <div>s: the
              panel told a dispenser a repeat was due and then gave them no way
              to act on it, so the only route to the work was to go and find the
              patient by hand. Clicking now loads the line into the form, where
              the checking pharmacist's initials are captured, which is why the
              old shortcut button could never have worked. */}
          {pageOf(dueRows).map((row, i) => (
            <button
              key={`${row.patient_id}-${i}`}
              className={`wl-row${row.overdue ? " wl-band-1" : ""}`}
              onClick={() => onPickRepeat?.(row)}
              title={`Open ${row.product} for ${row.patient}`}
            >
              <span className="wl-row-top">
                <span className="wl-patient tone-person">{row.patient}</span>
                {/* What this collection is worth. A call sheet without money
                    cannot be worked in the order that pays, and a
                    short-staffed morning is exactly when that order matters. */}
                <span className="wl-qty">
                  <RepeatValue value={row.value} size="chip" />
                  {" "}{row.repeats_left} left
                </span>
              </span>
              <span className="wl-row-mid tone-medicine">{row.product}</span>
              <span className="wl-row-foot">
                {/* Named with the same word the queue uses. A panel headed "Due"
                    and a tag reading "repeat" are the same thing said twice in
                    two vocabularies; one word, used everywhere, is how somebody
                    learns the screen once. */}
                <span className="wl-tag wl-tag-repeat"
                      title={row.value_remaining
                        ? `${row.repeats_left} repeat(s) left, worth `
                          + row.value_remaining.toFixed(2)
                          + " if this patient keeps coming back"
                        : "A repeat"}>
                  repeat
                </span>
                {row.phone
                  ? (
                    // The row opens the work; the number rings the patient.
                    // Two destinations in one row, so the call must not also
                    // navigate.
                    <a href={`tel:${row.phone}`} className="wl-call"
                       onClick={(e) => e.stopPropagation()}><Phone size={11} weight="fill" /> {row.call}</a>
                  )
                  : <span className="wl-wait">no number on file</span>}
                <span className={row.overdue ? "wl-tag" : "wl-wait"}>
                  {row.overdue ? `${Math.abs(row.days)}d overdue` : `in ${row.days}d`}
                </span>
              </span>
            </button>
          ))}
          {data && counts?.due !== undefined
            && data.reminders.length < counts.due && (
            // THE SAME SENTENCE THE QUEUE HAS CARRIED ALL ALONG, and this
            // panel never did: the tab says 577 and the server sends the
            // sixty soonest, so 517 due repeats were never on the rail and
            // nothing said so. It matters most with a search in the head —
            // asking for a patient whose repeat is four months out and being
            // told nothing matched is a wrong answer, not a short list.
            <p className="wl-empty">
              {find || only === "overdue"
                ? `Looked through the ${data.reminders.length} soonest of `
                  + `${counts.due} due repeats, which is what this rail holds.`
                : `Showing the ${data.reminders.length} soonest of `
                  + `${counts.due} due repeats.`}
            </p>
          )}
          {pager(dueRows.length)}
        </div>
      )}
    </aside>
  );
}
