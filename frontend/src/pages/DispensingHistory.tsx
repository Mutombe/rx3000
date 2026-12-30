/** Everything that has been dispensed, and what happened to it afterwards.
 *
 *  There was no such screen. The controlled register covers S5 and S6, the
 *  counter log covers over-the-counter sales, and everything in between — the
 *  ordinary prescription dispensed an hour ago — could only be found by
 *  knowing the patient and opening their record.
 *
 *  The three questions a pharmacy actually asks of it are "what went out this
 *  morning", "did that one get paid for" and "has she collected it", so the
 *  money and the collection sit on the row beside the medicine rather than a
 *  click away. Every name on the row opens the thing it names.
 */
import { useCallback, useEffect, useState } from "react";
import RefreshButton from "../components/RefreshButton";
import { scheduleCode, useScheduleCodes } from "../schedules";
import { ArrowClockwise, ArrowUUpLeft, Basket, DownloadSimple, Paperclip,
  ChartLineUp,
  FileText, LinkSimple, PencilSimpleLine, Pill, Printer, Prohibit,
  Warning, X }
  from "@phosphor-icons/react";
import { prefetchRoute, api, errorText, fmtDate, fmtDateTime, money,
  sentence } from "../api";
import { Verdict, verdict } from "../claimVerdict";
import { EntityLink } from "../components/Filters";
import AlterScript from "../components/AlterScript";
/* THE PAPER BEHIND A CAPTURED CLAIM, opened from the row it is about. This
   list is where a capture is read back weeks later, which is when a funder
   has written asking to see the doctor's own writing — so the answer is
   given here rather than on a screen somebody has to go and find. */
import CopyNumber from "../components/CopyNumber";
import RowLink from "../components/RowLink";
import LabelSheet from "../components/LabelSheet";
import { useLabelPrinter } from "../hooks/useLabelPrinter";
import Pagination, { Paged } from "../components/Pagination";
import Select from "../components/Select";
import { useToast } from "../components/Toast";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import ExportButton from "../components/ExportButton";
import { Link, useNavigate } from "react-router-dom";
import Th from "../components/Th";
import Proportions from "../components/Proportions";
import { useRowPicker } from "../hooks/useRowPicker";
/* The printing, not the button: a menu item takes a `run`. The button is
   still used on the other three screens that offer this. */
import { printClaimForm, useClaimFormDownload }
  from "../components/ClaimFormButton";
import ClaimPaper from "../components/ClaimPaper";
import ScriptPaper, { type ScriptFacts } from "../components/ScriptPaper";
import RowMenu from "../components/RowMenu";
import NotDispensed from "../components/NotDispensed";
import { useDoing } from "../components/Doing";
import { useSession } from "../session";
import { bagName, takeItBack } from "../components/TakeItBack";

/** How much each column of each of this screen's three tables holds.
 *
 *  Up here, and counted against the header rows a few hundred lines below,
 *  because all three were wrong in the same quiet way: the figures existed,
 *  only the placeholder could see them, and the real tables divided
 *  themselves into equal columns. So a timestamp and a four-character
 *  quantity were given the same room as "What the funder said", the long
 *  sentence clipped, and the whole table changed shape as the rows landed.
 *
 *  The leading empty string on DISPENSED is the column of ticks, which is a
 *  column whether or not it has a heading.
 */
const CAPTURED = ["13ch", "14ch", "16ch", "28ch", "14ch", "15ch", "11ch"];
const REFUSED = ["13ch", "11ch", "16ch", "40ch", "8ch"];
/* NINE, NOT TEN. "Collected" has gone - "i dont think the [Collected] column
   is neccesary, its actually better to make sure the 3 buttons at the right
   end are visible". The two were one problem: the table was over-subscribed,
   and the column that lost its last pixels was the one holding the controls.
   The last figure is a FLOOR the stylesheet overrides through `--actions-w`,
   not a guess - see `buttonColumns` in Proportions. */
/* WHERE THE WIDTH GOES, AND WHY IT MOVED.
 *
 *   mark · when · script · patient · medicine · qty · checked by · money · do
 *
 * The date and the script number were each given room for text neither ever
 * holds: a dispensing date prints as "3 Dec 26, 08:41" and an RX number is
 * RX plus eight digits, so thirteen and fourteen characters were both about
 * three too many on every row of every page.
 *
 * That room went to the last column, which is the one a dispenser actually
 * uses - it now carries a reversal beside the filing, the label and the dots,
 * and at 8rem the icons were being pushed into each other. A column of
 * controls that shifts or crowds cannot be hit without looking at it, which
 * is the same fault `.dh-actions` was written to fix. */
// THE MONEY COLUMN HAS GONE, AND ITS WIDTH WITH IT. These are positional:
// pick, When, Script, Patient, Medicine, Qty, Checked by, actions. Leaving
// the 9ch behind would have put every cell from Qty rightwards one column
// away from its own heading, silently, because a table draws perfectly well
// with the wrong thing under each head.
const DISPENSED = ["4rem", "10ch", "11ch", "16ch", "18ch", "4ch", "12ch",
                   "11rem"];

interface Row {
  id: number;
  dispensed_at: string;
  quantity: number;
  schedule: number;
  is_repeat: boolean;
  prescription_id: number | null;
  rx_number: string;
  patient_id: number | null;
  patient: string;
  product_id: number | null;
  product: string;
  prescriber_id: number | null;
  prescriber: string;
  dispensed_by_id: number | null;
  dispensed_by: string;
  pharmacist_initial: string;
  collected_at: string | null;
  collected_name: string;
  sale_id: number | null;
  sale_number: string;
  sale_status: string;
  sale_total: number;
  claim_id: number | null;
  claim_number: string;
  claim_status: string;
  /** Keyed by hand off a printed advice rather than answered by the switch.
   *  The figure is ours, not theirs, which is a different fact from the
   *  status beside it. */
  recorded_by_hand?: boolean;
  scheme_name: string;
  /** How many pages are filed against this claim. Nought ON A CLAIM is a row
   *  somebody has to act on; nought on a cash sale is nothing at all, so the
   *  screen never reads this without reading `claim_id` beside it. */
  documents: number;
  /** How many times this script was corrected after it was captured.
   *
   *  Shown on every row, claim or cash. A correction is the same event
   *  whoever is paying, and a dispenser looking back at what went out needs
   *  to see that the script was changed - the medicine, the shelf and the
   *  funder's record all move with it. */
  alterations: number;
  /** And how many are filed against the SCRIPT. The other half of the same
   *  question, and the only half a cash row has: paper on a claim hangs off
   *  `ClaimDocumentLink`, paper on a script off `ScriptDocument`. A script
   *  that raised a claim has both, and they are different numbers. */
  script_documents: number;
  scheme_pays: number;
  /** What the funder left on the patient. Not `outstanding`: that is what
   *  the till is still owed, and a shortfall somebody has already paid is
   *  nil there while remaining a shortfall. This is the column the
   *  "Shortfalls" tab counts, so the row and the tab agree. */
  patient_liable: number;
  outstanding: number;
  /** How it reached them, how it was paid, whether somebody signed at the
   *  door, and what the patient thought. Four facts a dispensing record
   *  could not answer before. The raw value travels with the sentence: the
   *  screen prints one and filters on the other. */
  supply_type: string;
  supply_said: string;
  payment_type: string;
  payment_said: string;
  signed: boolean;
  rating: number;
  review_note: string;
  /** What somebody decided about this script rather than the system computing
   *  it: a price set by hand, a shelf corrected while it was being dispensed.
   *  Absent on almost every row, which is the point of showing it. */
  price_adjusted?: boolean;
  stock_adjusted?: boolean;
  summary?: string;
}

/** A dispensing that was tried and refused. See `services/dispense_attempts`. */
/** WHETHER A SWITCH WAS REACHED, which the claim's status does not say.
 *
 *  A claim adjudicated in this pharmacy and a claim a funder looked at and
 *  refused both read as a status on this row. The difference is in the calls
 *  behind it, and "nobody was ever asked" is the one somebody scanning this
 *  list for trouble is looking for. Said in words on every row, including the
 *  rows where there is nothing to say.
 */
/* THE THREE TABS ARE GONE, and with them the two screens behind them.
   "Went out", "Did not go through" and "Claims captured" sat above a second
   strip of views - rejected, shortfall, claimed, reversed - so the page
   carried two rows of navigation, and the outer one was mostly duplicating
   the inner. What a funder answered is read off the claim views below;
   what was refused and never dispensed is no longer kept on this screen.

   The server still serves `/api/dispensing/attempts` and the capture list;
   nothing in the product calls them now. Left standing rather than removed
   in the same change, because deleting a route is a separate decision from
   taking a screen off. */

/** How it reached the patient. Keys are the server's own spelling — a lookup
 *  keyed on a capitalised value silently misses, which has cost this codebase
 *  three broken badge maps already. */
const SUPPLIES: [string, string][] = [
  ["", "Any way"],
  ["counter", "Over the counter"],
  ["will_call", "Collected later"],
  ["delivery", "Delivered"],
];

const PAYMENTS: [string, string][] = [
  ["", "Any payment"],
  ["cash", "Cash"],
  ["card", "Card"],
  ["mobile_money", "Mobile money"],
  ["medical_aid", "Medical aid"],
  ["account", "On account"],
  // The stored value is still "split" — that is what the column holds when two
  // things paid for one sale — but nobody at a till thinks in splits. They
  // think "the patient paid part of it", which is what this filter finds.
  ["split", "Part paid by the patient"],
  ["unpaid", "Not yet paid"],
];

const WINDOWS: [string, string][] = [
  ["0", "Everything"],
  ["1", "Today"],
  ["7", "Last 7 days"],
  ["30", "Last 30 days"],
  ["90", "Last 90 days"],
];

/** How much each column of the never-dispensed table holds.
 *
 *  Declared rather than taken from the data, for the reason the dispensed
 *  table declares its own: a width that comes from whichever row sorts first
 *  changes shape as the page loads. */
/** A claim that was taken back.
 *
 *  ITS OWN SHAPE BECAUSE IT IS ITS OWN THING. A reversal is a fact about a
 *  CLAIM - what was asked for, what the funder had agreed, when it went
 *  back and why - and twenty of CareXpress's twenty reversed claims have no
 *  dispensing behind them at all. Rendered through the dispensing table it
 *  was an empty list; rendered through the dispensing COLUMNS it would be a
 *  row of blank cells where the medicine, the quantity and the dispenser
 *  should be. */
type Reversed = {
  id: number;
  claim_id: number;
  claim_number: string;
  scheme_name: string;
  status: string;
  patient_id: number | null;
  patient: string;
  membership_no: string;
  sent_at: string;
  reversed_at: string | null;
  reason: string;
  amount_claimed: number;
  amount_approved: number;
  patient_liable: number;
  currency_code: string;
  documents: number;
};

const REVERSED_W = ["15ch", "20ch", "22ch", "12ch", "12ch", "26ch", "10ch"];

const UNDISPENSED = ["12ch", "11ch", "20ch", "26ch", "5ch", "30ch", "12ch"];

/** ONE NAMED QUESTION, not a combination of switches.
 *
 *  This screen had eleven independent filters, every one of them added for a
 *  real question, and together they made the real questions hard to ask:
 *  finding the rejected claims meant knowing which three to set and which
 *  eight to leave alone. A view IS the question. What remains beside it
 *  narrows an answer rather than defining one, which is the whole difference.
 *
 *  The names and the counts come from the server, so the screen cannot drift
 *  from what the server will actually return for them.
 */
type View = {
  name: string;
  label: string;
  about: string;
  count: number;
  /* STILL SERVED, AND NOTHING READS IT. The paper sub-filter it gated is
     gone - the question is two chips of its own now - but the server still
     sends the flag, so this records that the field is dead rather than
     letting the next person wonder why nothing uses it. */
  has_paper_filter?: boolean;
};

/** A script line that was never dispensed. A different shape from a
 *  dispensing because it IS a different thing - there is no dispensing - and
 *  pretending otherwise would mean a table of empty cells. */
type Undispensed = {
  id: number;
  prescription_id: number | null;
  rx_number: string;
  date_prescribed: string | null;
  patient_id: number | null;
  patient: string;
  product_id: number | null;
  product: string;
  quantity: number;
  reason: string;
};

/* THE PAPER SUB-FILTER IS GONE.
   It was a second row of buttons under the chips - "paper, either way",
   "paper on file", "no paper on file" - live on four chips and dead on the
   other three, with nothing to tell you which from looking. The question
   it answered is now two chips of its own in the row above, where it can
   be asked across every claim at once instead of one status at a time.

/** WHICH CONTROLS MEAN ANYTHING ON WHICH VIEW.
 *
 *  The bar carried seven controls on every view. On "Fully claimed" that
 *  included "Not paid for", which by the definition of the view can never
 *  match a row; on "Reversed", which is a list of claims and not of
 *  dispensings, it included the schedule, how it was supplied, how it was
 *  paid, whether it was collected and whether the patient was unhappy -
 *  five controls over a table that has none of those columns.
 *
 *  A control that cannot do anything where it is shown is worse than a
 *  missing one: somebody sets it, nothing changes, and they stop trusting
 *  the whole bar. So each view says what it can be narrowed by, in one
 *  place, rather than the bar guessing.
 *
 *  The search and the period are on every view and are not listed.
 */
const NARROWS: Record<string, string[]> = {
  // A list of claims. It has no shelf, no till and no door.
  reversed: [],
  // A line that was never dispensed has no schedule recorded against it, no
  // way it was supplied, no payment and nothing to collect.
  not_dispensed: [],
  // The funder covered all of it and left nothing on the patient, so
  // "not paid for" is a filter that is false by construction.
  // NO "UNHAPPY" HERE, AND NOWHERE ELSE EITHER.
  //
  // It narrowed to `rating`, which a patient sets from the review link - so
  // a dispensary that has never sent one has no unhappy rows to find, and the
  // button sat above every search doing nothing but taking width the action
  // icons needed. The rating is still on the row and still exported; what
  // has gone is the tab for filtering to it.
  claimed: ["schedule", "supply", "payment", "dispenser"],
};

/** Everything, for the views that are plain lists of dispensings. */
const ALL_NARROWS = ["schedule", "unpaid", "supply", "payment",
                     "dispenser"];

/** The claim statuses in the words a dispenser uses for them.
 *
 *  The column holds the switch's vocabulary - submitted, partial, deferred -
 *  and "partial" on its own does not say which way it went. */
/** The claims a funder is actually holding, which is what decides whether a
 *  document is due on one. The same three statuses `claim_capture` amends
 *  rather than refiles, and for the same reason: the funder has it. */
const THEY_HOLD_IT = ["approved", "partial", "submitted"];

const CAPTURE_WORDS: Record<string, string> = {
  approved: "Accepted in full",
  partial: "Accepted in part",
  rejected: "Rejected",
  deferred: "Held here, not sent",
  submitted: "With the funder",
  reversed: "Reversed",
  settled: "Settled",
};

/** WHAT THE FUNDER DID WITH THIS LINE, said three ways at once.
 *
 *  "we need color codign in our histoty to show rejected, accepted, etc, and
 *  we need that look we had when we had filters that showed a refused medical
 *  claim in its line in the table".
 *
 *  The claim's status was already on every row of this table and was drawn
 *  nowhere: a rejection looked exactly like a payment, and the only way to
 *  find one was to press the Rejected tab and lose the rest of the morning
 *  from the screen. A tab that filters is not the same thing as a list you
 *  can read down.
 *
 *  THREE WAYS AT ONCE AND NOT ONE, deliberately. The word is the answer; the
 *  badge's colour makes it findable while scrolling; the mark down the left
 *  of the row is what carries at arm's length, and is the same two-pixel
 *  inset the capture screen already uses for a refused line, so the two
 *  screens do not teach a dispenser two different reds. Colour is never
 *  alone - every one of these carries its word.
 */
/* `Verdict` AND `verdict()` MOVED TO `../claimVerdict`.
   They were defined here and used only here, on the one page that had the
   colour coding - while the worklist's history and the patient's history
   listed the same dispensings and showed nothing. Three screens read the one
   function now; a second copy is how two of them come to disagree about what
   a shortfall is. The long comment above this block went with them. */

export default function DispensingHistory() {
  const sched = useScheduleCodes();
  /* The claim form as a file. A hook, so it cannot be called from the row's
     menu directly - the menu takes a `run`, and this is what that run calls. */
  const saveClaimForm = useClaimFormDownload();
  /* Which claim's paper is open. The dialog fetches everything from the
     claim id; the header facts come off the row that was clicked, because
     the row already has them. */
  const [reversed, setReversed] = useState<Paged<Reversed> | null>(null);
  const [papering, setPapering] = useState<{
    claimId: number; claimNumber: string; patient: string;
    scheme: string; at: string } | null>(null);
  /* THE SAME INTENTION ON A CASH ROW, WHICH HAS NO CLAIM TO HANG IT FROM.
     `ClaimPaper` is built on a claim id and files through
     `ClaimDocumentLink`, so this column was blank on every cash row - and a
     cash script is exactly the one a patient comes back for eighteen months
     later to claim it themselves. `ScriptPaper` already existed for this and
     was reachable only from the console and the script's own page, which are
     not where anybody realises the page is missing. This screen is. */
  const [scriptPaper, setScriptPaper] = useState<ScriptFacts | null>(null);

  /* The claim whose paper is being looked at. One at a time, because the
     dialog is about one claim and the row behind it is what was clicked. */
  /** Only what was taken back, which is what somebody is usually
   *  looking for when they come here: a reversal is rare and is the
   *  thing a funder or an owner asks about by name. */
  /** Closed ones too: "it failed twice at eleven and went out at noon" is the
   *  sentence somebody needs when a scheme asks why a claim is late. */
  const [data, setData] = useState<Paged<Row> | null>(null);
  /** The named views and their counts. Asked for separately from the rows so
   *  the list - the thing somebody is waiting to read - is never held up
   *  behind eight counts. */
  const [views, setViews] = useState<View[] | null>(null);
  const [view, setView] = useState("all");
  /** The never-dispensed lines, and their own page. Their own state because
   *  they are their own table over their own rows. */
  const [undispensed, setUndispensed] =
    useState<Paged<Undispensed> | null>(null);
  const [page, setPage] = useState(1);
  /** WHICH SHOP'S WORK THIS IS, AND IT IS THE FIRST FILTER.
   *
   *  Asked for in these words: "it should be the first filter before they
   *  even show the items on the screen in their page."
   *
   *  So it is not a narrowing applied to a list that has already been
   *  fetched whole - it is part of the first request, and it starts on the
   *  shop the person is standing in rather than on the group. A dispenser
   *  at Central Avenue opening this screen is asking about Central Avenue;
   *  being shown four shops' work and left to narrow it is how somebody
   *  comes to read another town's scripts without meaning to.
   *
   *  The server refuses a branch this person may not read, so the control
   *  is a convenience over a rule rather than the rule itself.
   */
  const session = useSession();
  const [branch, setBranch] = useState<string>("");
  const mine = session.me?.branch?.id;
  // Set once the session has actually arrived; `me` is null on the first
  // render and defaulting to "" then would stick on "every branch".
  const [branchSet, setBranchSet] = useState(false);
  useEffect(() => {
    if (branchSet || !session.known) return;
    if (mine) setBranch(String(mine));
    setBranchSet(true);
  }, [branchSet, session.known, mine]);
  const canSee = session.me?.branches ?? [];
  const [q, setQ] = useState("");
  const [days, setDays] = useState("30");
  const [schedule, setSchedule] = useState("-1");
  const [unpaid, setUnpaid] = useState(false);
  /* WHO HANDED IT OVER.
   *
   * This was a "Not collected" toggle. A bag nobody came for is a real
   * thing, but it has its own screen - Will Call - which is where somebody
   * goes to chase one, and on this page it was one more narrow nobody asked
   * for. What IS asked for here is whose work a row is: a supervisor
   * checking a pharmacist's day, a query about who signed for a controlled
   * medicine, a locum's fortnight.
   *
   * `dispensed_by` has been a parameter on the endpoint the whole time
   * (`dispensing_router`, `Dispensing.dispensed_by_id`); nothing on the
   * screen ever sent it. */
  const [dispenser, setDispenser] = useState("");
  const [roster, setRoster] = useState<
    { id: number; full_name: string; role: string }[] | null>(null);
  const [supply, setSupply] = useState("");
  const [payment, setPayment] = useState("");
  const [failed, setFailed] = useState("");
  const [spinning, setSpinning] = useState(false);
  const [loading, setLoading] = useState(true);
  /** The bag the reprint dialog is about, where the dialog is where this
   *  till ends up. Kept beside the script because a label belongs to a
   *  dispensing: a script dispensed twice would otherwise preview the lines
   *  from both bags. */
  const [reprint, setReprint] = useState<
    { rxId: number; saleId: number | null; dispensingId: number | null } | null
  >(null);
  /** The script of the dispensing being corrected.
   *
   *  "That one went out with the wrong directions" is noticed here, on this
   *  screen, by somebody reading this row — and the only route to a correction
   *  was the dispensary, where the dialog asked them to find the script again
   *  by number. The script is on the row already. */
  const [altering, setAltering] = useState<number | null>(null);
  /** The bag being withdrawn, if any. See components/NotDispensed. */
  const [withdrawing, setWithdrawing] = useState<number | null>(null);
  /** For the one menu action that leaves this page: the reversal
   *  lives on the dispensing's own screen, which already holds the
   *  whole of it. */
  const go = useNavigate();
  const toast = useToast();
  const doing = useDoing();
  // Only for the invoice number in the money cell - see the comment there.
  // Not a permission check: nothing on this screen is withheld, the number is
  // simply furniture to everybody but the person reconciling the till.
  // The same session object read above for the branch picker; calling
  // the hook twice in one component works and reads as two sessions.
  const { role } = session;

  /** ONE CLICK, AND THE LABEL COMES OFF THE ROLL.
   *
   *  This button opened the reprint dialog, which is right where somebody is
   *  deciding how many stickers they need for which item — and wrong for what
   *  people actually do on this screen, which is print the label for a script
   *  that went out this morning. That was a dialog, a preview nobody read and
   *  a Print button, to produce exactly what the row's printer button had
   *  already described.
   *
   *  The dialog is still where a till with no printer lands, because the
   *  dialog is also where the printer gets chosen.
   */
  const label = useLabelPrinter((rxId, saleId, dispensingId) =>
    setReprint({ rxId, saleId: saleId ?? null,
                 dispensingId: dispensingId ?? null }));

  /** Whether a control can narrow the view that is open.
   *
   *  AND IT CLEARS WHAT IT HIDES. A filter left set behind a control that
   *  is no longer on screen is the worst of both: the list is narrowed and
   *  nothing says by what. See the effect below.
   */
  const can = useCallback(
    (control: string) => (NARROWS[view] ?? ALL_NARROWS).includes(control),
    [view]);

  /* A FILTER THE SCREEN NO LONGER SHOWS IS A FILTER THAT STOPS APPLYING.
     Switching from "Everything" with "Not collected" set to "Reversed",
     which has no door to collect anything at, would otherwise leave the
     list silently narrowed by a control nobody can see or unset. */
  /* WHO CAN BE PICKED, ASKED ONCE.
   *
   * `/auth/roster` and not `/auth/users`: naming a colleague inside one
   * pharmacy is not a privilege, and `/users` wants an administrator - so
   * every pharmacist would have been handed an empty dropdown and a
   * swallowed 403, which is the exact failure that endpoint was written to
   * end.
   *
   * Narrowed to the roles that may dispense, because a list of everybody
   * who works here offers a cashier as the answer to "which pharmacist".
   * `auth.REGISTERED_TO_DISPENSE` is the server's own word for this set.
   *
   * A dispenser who has LEFT will not be here - the roster is the people
   * who still work here - so their past work is found through search rather
   * than this dropdown. Said out loud because a filter that silently cannot
   * name somebody is worse than one that never offered to. */
  useEffect(() => {
    let gone = false;
    api.get<{ id: number; full_name: string; role: string }[]>(
      "/api/auth/roster")
      .then((all) => {
        if (gone) return;
        setRoster((all ?? []).filter(
          (r) => ["pharmacist", "manager", "admin"].includes(r.role)));
      })
      .catch(() => { if (!gone) setRoster([]); });
    return () => { gone = true; };
  }, []);

  useEffect(() => {
    const may = NARROWS[view] ?? ALL_NARROWS;
    if (!may.includes("schedule") && schedule !== "-1") setSchedule("-1");
    if (!may.includes("unpaid") && unpaid) setUnpaid(false);
    if (!may.includes("supply") && supply) setSupply("");
    if (!may.includes("payment") && payment) setPayment("");
    if (!may.includes("dispenser") && dispenser) setDispenser("");
  }, [view, schedule, unpaid, supply, payment, dispenser]);

  const load = useCallback(() => {
    setSpinning(true);
    const params = new URLSearchParams({
      page: String(page), per_page: "25", days, schedule,
      ...(q.trim() ? { q: q.trim() } : {}),
      ...(unpaid ? { unpaid_only: "true" } : {}),
      ...(dispenser ? { dispensed_by: dispenser } : {}),
      ...(supply ? { supply } : {}),
      ...(payment ? { payment } : {}),
      // Part of the first request, not a filter over rows already fetched.
      ...(branch ? { branch_id: branch } : {}),
    });
    // THE ONE VIEW THAT IS NOT A DISPENSING. A line that was never dispensed
    // has no dispensing row to ask about, so it is its own request over its
    // own table - shown beside the others because somebody asking "what
    // happened to that script" does not care which table the answer is in.
    if (view === "reversed") {
      const own = new URLSearchParams({
        page: String(page), per_page: "25", days,
        ...(q.trim() ? { q: q.trim() } : {}),
      });
      api.get<Paged<Reversed>>(`/api/dispensing/history/reversed?${own}`)
        .then((r) => { setReversed(r); setFailed(""); })
        .catch((e) => setFailed(errorText(
          e, "The reversed claims could not be loaded.")))
        .finally(() => {
          setLoading(false);
          window.setTimeout(() => setSpinning(false), 400);
        });
      return;
    }
    if (view === "not_dispensed") {
      const own = new URLSearchParams({
        page: String(page), per_page: "25", days,
        ...(q.trim() ? { q: q.trim() } : {}),
      });
      api.get<Paged<Undispensed>>(
        `/api/dispensing/history/not-dispensed?${own}`)
        .then((r) => { setUndispensed(r); setFailed(""); })
        .catch((e) => setFailed(errorText(
          e, "The lines that were not dispensed could not be loaded.")))
        .finally(() => {
          setLoading(false);
          window.setTimeout(() => setSpinning(false), 400);
        });
      return;
    }
    if (view !== "all") params.set("view", view);
    api.get<Paged<Row>>(`/api/dispensing/history?${params}`)
      .then((r) => { setData(r); setFailed(""); })
      .catch((e) => setFailed(errorText(e, "The history could not be loaded.")))
      // Held briefly so the turn is visible: a spinner that stops on the frame
      // it started reads as a button that did nothing.
      .finally(() => {
        setLoading(false);
        window.setTimeout(() => setSpinning(false), 400);
      });
  }, [page, q, days, schedule, unpaid, dispenser, supply, payment,
      view, branch]);

  /** The counts on the view chips, under whatever filters are set.
   *
   *  Its own request, and deliberately NOT keyed on the page: turning to
   *  page four does not change how many rejected claims there are, and
   *  re-counting eight views to find that out is eight counts nobody asked
   *  for. */
  const loadViews = useCallback(() => {
    const params = new URLSearchParams({
      days, schedule,
      ...(q.trim() ? { q: q.trim() } : {}),
      ...(unpaid ? { unpaid_only: "true" } : {}),
      ...(dispenser ? { dispensed_by: dispenser } : {}),
      ...(supply ? { supply } : {}),
      ...(payment ? { payment } : {}),
      // The chips count the same shop the list shows, or a tab promises
      // rows that are not there when it is opened.
      ...(branch ? { branch_id: branch } : {}),
    });
    api.get<{ views: View[] }>(`/api/dispensing/history/views?${params}`)
      .then((r) => setViews(r.views))
      // A COUNT THAT DID NOT ARRIVE IS NOT A ZERO. The chips stay as they
      // were and say nothing rather than claiming there is nothing there.
      .catch(() => setViews(null));
  }, [q, days, schedule, unpaid, dispenser, supply, payment, branch,
    ]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { loadViews(); }, [loadViews]);
  // Any filter change starts again at the first page — page 4 of a different
  // question is not a page anybody asked for.
  useEffect(() => { setPage(1); },
    [q, days, schedule, unpaid, dispenser, supply, payment,
     view, branch]);
  // A sub-filter belongs to the view above it, so it is dropped when that
  // view is left. Carried along it would silently narrow the next view - a
  // list short by half with no visible reason why.

  const rows = data?.items ?? [];
  const owing = rows.reduce((sum, r) => sum + r.outstanding, 0);
  /* THE DISPENSING LOG IS WHAT A CLAIM, AN AUDIT OR A QUERY IS ARGUED FROM,
     and each of those is about a window, a scheme or one patient rather than
     the whole history. Ticking the lines that answer the question and taking
     those is the difference between an answer and a database. */
  const pick = useRowPicker(rows, (r) => r.id, {
    noun: "dispensing",
    columns: [
      { header: "When", value: (r) => r.dispensed_at },
      { header: "Script", value: (r) => r.rx_number },
      { header: "Repeat", value: (r) => (r.is_repeat ? "yes" : "no") },
      { header: "Patient", value: (r) => r.patient },
      { header: "Medicine", value: (r) => r.product },
      /* The code this country writes. See Register.tsx: the badge was
         corrected everywhere and every export still carried the raw
         ordinal. */
      { header: "Schedule", value: (r) => scheduleCode(r.schedule) },
      { header: "Qty", value: (r) => r.quantity },
      { header: "Prescriber", value: (r) => r.prescriber },
      { header: "Dispensed by", value: (r) => r.dispensed_by },
      { header: "Checked by", value: (r) => r.pharmacist_initial },
      { header: "Sale", value: (r) => r.sale_number },
      { header: "Sale status", value: (r) => r.sale_status },
      { header: "Collected", value: (r) => r.collected_at ?? "" },
      { header: "Collected by", value: (r) => r.collected_name },
    ],
  });

  return (
    <>
      <PageHead
        title="Dispensing History"
        hint="What has gone out, who checked it, whether it was paid for and whether it has been collected"
        // The chip holds its place from the first frame; only the tally waits.
        count={<><Figure ready={!!data} w="6ch">{data && data.total.toLocaleString()}</Figure>{" "}dispensings</>}
        // THE FILE A SCHEME AUDIT IS ANSWERED FROM.
        // A funder asks what a patient was given in March and expects it in a
        // sheet, not a screenshot. It carries who checked each one, because
        // that is the question after the first one.
        take={<ExportButton dataset="dispensings" />}
        also={
          <>
            {/* THE QUESTION THIS LIST CANNOT ANSWER. This page says what went
                out; the next one says whether that was a normal week. They
                belong a click apart, because the second question is nearly
                always asked from here. */}
            <Link className="btn secondary" to="/dispensary-performance">
              <ChartLineUp size={15} weight="bold" /> Reports
            </Link>
            <RefreshButton onRefresh={load}
                           what="the dispensing history" />
          </>
        }
        reports={
          <ReportsPicker module="Dispensary" first={[
            "script_book", "dispenser_activity", "drug_usage",
            "schedule_register"
          ]} />
        }
        // Somebody reading history is usually about to dispense: they came to
        // check what this patient had last time.
        primary={<Link className="btn primary" to="/dispense"><Pill size={14} weight="bold" /> Dispense a script</Link>}
      />

      <div className="card">
        {/* THE QUESTION, ABOVE THE NARROWING.
            A view is picked here and everything below narrows the answer to
            it. The two were one undifferentiated row of controls, which is
            why nobody could find the rejected claims. */}
        <div className="view-strip" role="tablist"
             aria-label="What to look at">
          {(views ?? []).map((v) => (
            <button
              key={v.name} role="tab" aria-selected={view === v.name}
              title={v.about}
              /* The verdict views carry their verdict's colour; see
                 `.view-chip--rejected` and the note beside it. Every other
                 view - the paper ones, "Everything" - takes no modifier and
                 stays grey, which is correct: they are not verdicts. */
              className={`view-chip view-chip--${v.name}`
                         + (view === v.name ? " on" : "")}
              onClick={() => setView(v.name)}
            >
              {v.label}
              {/* THE COUNT IS THE POINT OF THE TAB. Without it a tab has to
                  be opened to be ruled out, and ruling things out is most of
                  what this screen is for. */}
              <b className="view-count">{v.count.toLocaleString()}</b>
            </button>
          ))}
          {views === null && (
            <span className="muted small">
              The counts could not be loaded, so the views are not listed.
              The list below is unaffected.
            </span>
          )}
        </div>

        <div className="filter-bar">
          <input
            type="search" className="filter-search" autoFocus
            data-hk="search"
            /* WHAT IT ACTUALLY SEARCHES, SAID ON THE BOX. It read "Script
               number, patient or medicine", which was true and incomplete:
               a funder rings quoting a CLAIM number, a patient brings a
               till slip with a SALE number on it, and a question about a
               doctor starts with the doctor's name. All three now match,
               and a box that does not say so is a box nobody tries them
               in. */
            placeholder="Script, claim or invoice number, patient, prescriber or medicine…"
            value={q} onChange={(e) => setQ(e.target.value)}
          />
          {/* FIRST, because it decides what the rest of the filters are
              even about. Drawn only where there is a choice: at a pharmacy
              with one shop, or for somebody who may read only their own, a
              picker with a single option is furniture. */}
          {canSee.length > 1 && (
            <span className="filter-dim">
              <Select value={branch} onChange={setBranch} ariaLabel="Branch"
                      options={[
                        { value: "", label: "Every branch I can see" },
                        ...canSee.map((b) => ({ value: String(b.id),
                                                label: b.name })),
                      ]} />
            </span>
          )}
          <span className="filter-dim">
            <Select value={days} onChange={setDays} ariaLabel="Period"
                    options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
          </span>
          {can("schedule") && (
            <span className="filter-dim">
              <Select
                value={schedule} onChange={setSchedule} ariaLabel="Schedule"
                options={[
                  { value: "-1", label: "Any schedule" },
                  ...[0, 1, 2, 3, 4, 5, 6].map((n) => ({ value: String(n), label: sched(n) })),
                ]}
              />
            </span>
          )}
          {can("unpaid") && (
            <button className={`btn small ${unpaid ? "" : "ghost"}`}
                    onClick={() => setUnpaid(!unpaid)}>
              <X size={14} weight="bold" /> Not paid for
            </button>
          )}
          {can("supply") && (
            <span className="filter-dim">
              <Select value={supply} onChange={setSupply} ariaLabel="How it was supplied"
                      options={SUPPLIES.map(([v, l]) => ({ value: v, label: l }))} />
            </span>
          )}
          {can("payment") && (
            <span className="filter-dim">
              <Select value={payment} onChange={setPayment} ariaLabel="How it was paid"
                      options={PAYMENTS.map(([v, l]) => ({ value: v, label: l }))} />
            </span>
          )}
          {can("dispenser") && (
            <span className="filter-dim">
              <Select
                value={dispenser} onChange={setDispenser}
                ariaLabel="Dispensed by"
                placeholder="Dispensed by"
                searchable clearable
                options={(roster ?? []).map((r) => ({
                  value: String(r.id), label: r.full_name }))}
              />
            </span>
          )}
          {/* Three out of five or worse. The ones worth a telephone call,
              which is the only reason to collect a rating at all. */}
        </div>

        {failed && <div className="alert error">{failed}</div>}

        {/* THE LINES THAT NEVER LEFT THE SHELF.
            Its own table because it is its own thing: there is no dispensing,
            so there is no time, no dispenser, no money and no collection. The
            alternative was a row of eight empty cells, which says "we have
            lost this" rather than "this was not supplied". */}
        {view === "not_dispensed" && (
          <Refreshable
            loading={loading}
            hasData={!!undispensed?.items?.length}
            skeleton={<TableSkeleton cols={UNDISPENSED.length}
              headers={["Script", "When", "Patient", "Medicine", "Qty",
                        "Why not", ""]}
              widths={UNDISPENSED} />}
          >
            <div className="dt-scroll">
              <table className="dt">
                <Proportions widths={UNDISPENSED} />
                <thead>
                  <tr>
                    <Th>Script</Th>
                    <Th>Prescribed</Th>
                    <Th>Patient</Th>
                    <Th>Medicine</Th>
                    <Th className="num">Qty</Th>
                    <Th>Why it was not supplied</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody>
                  {(undispensed?.items ?? []).map((r) => (
                    <tr key={r.id}>
                      <td>
                        {r.prescription_id ? (
                          <EntityLink kind="prescription" id={r.prescription_id}>
                            {r.rx_number}
                          </EntityLink>
                        ) : r.rx_number}
                      </td>
                      <td>{r.date_prescribed
                        ? fmtDate(r.date_prescribed)
                        : "No date on the script"}</td>
                      <td>
                        {r.patient_id ? (
                          <EntityLink kind="patient" id={r.patient_id}>
                            {r.patient}
                          </EntityLink>
                        ) : r.patient}
                      </td>
                      <td>
                        {r.product_id ? (
                          <EntityLink kind="product" id={r.product_id}>
                            {r.product}
                          </EntityLink>
                        ) : r.product}
                      </td>
                      <td className="num">{r.quantity}</td>
                      <td className="muted">{sentence(r.reason)}</td>
                      <td className="right">
                        {/* BACK TO THE SCRIPT, because the reason somebody is
                            on this list is to supply the line now. */}
                        {r.prescription_id && (
                          <Link className="btn small secondary"
                                to={`/dispense?rx=${r.prescription_id}`}>
                            <ArrowUUpLeft size={13} /> Pick it up
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {undispensed && undispensed.total === 0 && (
              <div className="empty">
                <b>Every line on every script in this period was supplied.</b>
                <p>
                  A line appears here when a dispenser marked it as not
                  dispensed - out of stock, the patient declined it, or the
                  prescriber is being queried.
                </p>
              </div>
            )}
            {undispensed && (
              <Pagination meta={undispensed} onPage={setPage}
                          noun="script lines" />
            )}
          </Refreshable>
        )}

        {/* THE REVERSED LIST, which is a list of CLAIMS.
            Its own table because a reversal is its own thing: what was asked
            for, what the funder had agreed, when it went back and in whose
            words. Rendered through the dispensing columns it would be a row
            of blank cells where the medicine, the quantity and the dispenser
            should be - and on CareXpress it would be no rows at all, because
            not one of the twenty reversed claims has a dispensing behind it.
            See `Reversed` above. */}
        {view === "reversed" && (
          <Refreshable
            loading={loading}
            hasData={!!reversed?.items?.length}
            skeleton={<TableSkeleton cols={REVERSED_W.length}
              headers={["Claim", "Medical aid", "Patient", "Asked for",
                        "They agreed", "Why it went back", "Paper"]}
              widths={REVERSED_W} />}
          >
            {!failed && !loading && !reversed?.items?.length ? (
              <div className="empty">
                <b>Nothing has been taken back in this period.</b>
                <p>
                  A reversal is a claim withdrawn after it was sent. Try a
                  wider period above.
                </p>
              </div>
            ) : (
              <div className="dt-scroll">
                <table className="dt">
                  <Proportions widths={REVERSED_W} />
                  <thead>
                    <tr>
                      <Th>Claim</Th>
                      <Th>Medical aid</Th>
                      <Th>Patient</Th>
                      <Th className="num">Asked for</Th>
                      <Th className="num">They agreed</Th>
                      <Th>Why it went back</Th>
                      <Th>Paper</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {(reversed?.items ?? []).map((r) => (
                      <tr key={r.id}>
                        <td>
                          <div className="cell-strong">
                            {r.claim_number || "No claim number recorded"}
                          </div>
                          <div className="cell-sub">
                            went back {r.reversed_at
                              ? fmtDateTime(r.reversed_at)
                              : "at a time nobody recorded"}
                          </div>
                        </td>
                        <td>
                          <div>{r.scheme_name || "No medical aid named"}</div>
                          {r.membership_no && (
                            <div className="cell-sub">{r.membership_no}</div>
                          )}
                        </td>
                        <td>
                          {r.patient_id ? (
                            <EntityLink kind="patient" id={r.patient_id}>
                              {r.patient || "Name not recorded"}
                            </EntityLink>
                          ) : (r.patient || "No patient on the claim")}
                        </td>
                        <td className="num">
                          {money(r.amount_claimed, r.currency_code)}
                        </td>
                        <td className="num">
                          {money(r.amount_approved, r.currency_code)}
                          {r.patient_liable > 0.005 && (
                            <div className="cell-sub">
                              {money(r.patient_liable, r.currency_code)} on the
                              patient
                            </div>
                          )}
                        </td>
                        {/* THEIR WORDS, not ours. A funder's reason is the
                            only account of why a claim went back, and the
                            dispensary is the one who has to repeat it to the
                            patient. */}
                        <td>{sentence(r.reason)}</td>
                        <td>
                          <button
                            className={`btn small ${r.documents ? "secondary" : "primary"}`}
                            title={r.documents
                              ? `${r.documents} on file - look at them`
                              : "Nothing on file - put the prescription on it"}
                            onClick={() => setPapering({
                              claimId: r.claim_id,
                              claimNumber: r.claim_number,
                              patient: r.patient,
                              scheme: r.scheme_name,
                              at: r.sent_at,
                            })}
                          >
                            {r.documents
                              ? <><Paperclip size={13} /> {r.documents}</>
                              : <LinkSimple size={13} />}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {reversed && (
              <Pagination meta={reversed} onPage={setPage}
                          noun="reversed claims" />
            )}
          </Refreshable>
        )}

        {view !== "not_dispensed" && view !== "reversed" && (<>
        {/* "Nothing matches that" is a finding, and it can only be reported
            once the server has answered. It used to be rendered on the first
            paint, before anything had been asked, so the screen told the
            counter there were no dispensings and then produced them. */}
        {!failed && !loading && rows.length === 0 && (
          <div className="empty">
            <b>Nothing matches that.</b>
            <p>
              Try a wider period, or clear the filters. A script captured but
              not yet dispensed is on the worklist rather than here. This is
              what has actually left the shelf.
            </p>
          </div>
        )}

        {/* The skeleton used to sit inside `rows.length > 0`, where it could
            never run: by the time there were rows there was nothing to stand
            in for. It wraps the table itself now, which is the only place it
            was ever any use. */}
        {(loading || rows.length > 0) && (
          <>
            {owing > 0.005 && (
              <p className="muted">
                <b>{money(owing)}</b> outstanding on this page.
              </p>
            )}
            <Refreshable
              loading={loading}
              hasData={!!data?.items?.length}
              // NINE COLUMNS, BECAUSE THE TABLE HAS NINE. It claimed
              // seven, then nine when there were ten, and the row of ticks
              // down the left-hand side was never counted either time - so
              // the ghost was a column short of the thing it stood in for
              // and every cell in it sat one column to the left of where its
              // data was about to arrive. Taken from `DISPENSED.length`
              // rather than typed, so losing Collected could not reopen it.
              skeleton={<TableSkeleton cols={DISPENSED.length}
                className="dt-widest"
                headers={["", "When", "Script", "Patient", "Medicine", "Qty",
                          "Checked by", ""]}
                widths={DISPENSED}
                // Script and Patient each carry a second line on a real row.
                // Money carried the third and has gone, so its index goes
                // with it - a ghost line standing where no content will
                // arrive is the same fault as a ghost column.
                secondLine={[2, 3]} />}
            >
            {/* Nine columns do not fit a laptop card. Each was given 103px,
                which cut the timestamp, the patient, the medicine, the
                dispenser and the invoice number. It scrolls inside its own
                card instead, and the floor is declared rather than taken
                from the data so the table is the same width whichever row
                sorts first. */}
            <div className="dt-scroll">
            <table className="dt dt-widest">
              <Proportions widths={DISPENSED} />
              <thead>
                <tr>
                  {pick.head}
                  <Th>When</Th><Th>Script</Th><Th>Patient</Th><Th>Medicine</Th>
                  <Th className="num">Qty</Th><Th>Checked by</Th>
                  <th className="actions" />
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  /* Read once per row and used in two places - the mark down
                     the left and the word in the money cell - so the two can
                     never say different things about the same claim. */
                  const said = r.claim_id
                    ? verdict(r.claim_status, r.patient_liable,
                              !!r.recorded_by_hand)
                    : null;
                  return (
                  <RowLink key={r.id} to={`/dispensings/${r.id}`}
                           className={`dh-row${said?.row ? ` ${said.row}` : ""}`}
                           prefetch={prefetchRoute}>
                    {pick.cell(r)}
                    <td>{fmtDateTime(r.dispensed_at)}</td>
                    <td className="mono">
                      {/* "Did that one get paid for", "has she collected it",
                          "read me the number" — this is the screen those are
                          asked of, and the number was the one thing on it
                          that had to be retyped. */}
                      <CopyNumber value={r.rx_number} what="Rx number" />
                      <EntityLink kind="prescription" id={r.prescription_id}>
                        {r.rx_number || "none"}
                      </EntityLink>
                      {r.is_repeat && <span className="muted small"> · repeat</span>}
                      {/* THE SAME WORD THE SCRIPTS LIST USES, and the same
                          badge, so one thing is called one thing in both
                          places. */}
                      {r.alterations > 0 && (
                        <div>
                          <span className="badge warn">
                            <PencilSimpleLine size={10} weight="fill" />{" "}
                            {r.alterations === 1
                              ? "altered" : `${r.alterations} alterations`}
                          </span>
                        </div>
                      )}
                    </td>
                    <td>
                      <EntityLink kind="patient" id={r.patient_id}>
                        <Person name={r.patient} />
                      </EntityLink>
                    </td>
                    <td>
                      <EntityLink kind="product" id={r.product_id}>{r.product}</EntityLink>
                      {r.schedule >= 3 && (
                        <span className="badge sched">{sched(r.schedule)}</span>
                      )}
                      {/* TOUCHED BY HAND.
                          Marked on the row rather than buried in a report,
                          because the person who needs to notice is the one
                          already looking at this screen. The whole sentence is
                          on the hover: a badge with a number on it explains
                          nothing, and this is the kind of thing somebody will
                          be asked about weeks later. */}
                      {(r.price_adjusted || r.stock_adjusted) && (
                        <span className="disp-touched" title={r.summary || ""}>
                          {r.price_adjusted && (
                            <span className="badge warn">Price set by hand</span>
                          )}
                          {r.stock_adjusted && (
                            <span className="badge warn">Shelf corrected</span>
                          )}
                        </span>
                      )}
                    </td>
                    <td className="num">{r.quantity}</td>
                    <td>
                      <EntityLink kind="staff" id={r.dispensed_by_id}>
                        <Person name={r.dispensed_by || r.pharmacist_initial}
                                absent="Dispenser not recorded" />
                      </EntityLink>
                    </td>
                    {/* THE MONEY COLUMN STOOD HERE AND HAS BEEN TAKEN OUT.
                        It held four things in one cell: the invoice number
                        (drawn for an administrator only), what was owed or
                        how it was paid, what the scheme pays, and the claim's
                        verdict badge. Asked for by the counter, and it takes
                        the verdict badge with it - a row no longer says on
                        its face whether a claim was refused or simply not
                        answered yet. That reading is still on the row's own
                        page and in the reversals tab; it is no longer on the
                        list. "Go to the till" remains on the row's menu, so
                        the sale is not hidden from anybody. */}
                    {/* THE COLLECTION COLUMN STOOD HERE AND HAS BEEN TAKEN
                        OUT, with the collection date, the taker, the signature
                        and the star rating that were in it.
                        "i dont think the [Collected] column is neccesary, its
                        actually better to make sure the 3 buttons at the right
                        end are visible and not sunk".
                        Where those facts are now: all five are on the
                        dispensing's own page, which is one click down the row
                        - see DispensingDetail's Collected highlight and its
                        definition list. And the question this screen is
                        worked for is still answerable from the screen: the
                        "Collected later" view and the "Not collected" tick
                        both filter on exactly this, and the CSV export still
                        carries Collected and Collected by.
                        What is genuinely gone is reading it down a column on
                        rows nobody has asked about. */}
                    {/* THREE SLOTS, ALWAYS, WHETHER OR NOT ALL THREE ARE
                        USED. "the dispensary history buttons should be
                        horicontally aligned from top to bottom, nomatter how
                        much few other are in their cells" - the cell was
                        right-aligned over a variable number of buttons, so
                        the printer moved left on every cash row and the dots
                        moved with it. A column of controls that shifts
                        between rows cannot be hit without looking at it, and
                        this is a screen worked down. See `.dh-actions`. */}
                    <td className="actions dh-actions">
                      {/* A REVERSED CLAIM IS FINISHED, SO THE CELL SAYS SO
                          AND OFFERS NOTHING.

                              "did you make sure in the dispensary history
                               that a reversed item, has no other action
                               buttons except a label that says 'Reversed',
                               dont break out UI alignment"

                          Only the Reverse icon was withheld. The paperclip,
                          the printer and the dots stayed, so a row that had
                          been taken back still offered to file a script
                          against a withdrawn claim, reprint its label, add it
                          to a bill or withdraw it again - four controls whose
                          endpoints either refuse or do something nobody meant.
                          A control that cannot honestly be pressed is worse
                          than no control, because somebody presses it.

                          ALIGNMENT, WHICH IS THE OTHER HALF OF THE ASK. The
                          label spans all four tracks of `.dh-actions` rather
                          than sitting in one of them, so the cell keeps its
                          width and its single line and every icon on every
                          other row stays in its track. The column itself is a
                          fixed 11rem from `DISPENSED` and does not move.
                          See `.dh-reversed`. */}
                      {said?.word === "Reversed" ? (
                        <span className="dh-reversed"
                              title={"This claim was reversed"
                                     + (r.scheme_name ? ` with ${r.scheme_name}` : "")
                                     + ". Nothing further can be done to it here; "
                                     + "the reversal is on the Reversed tab."}>
                          Reversed
                        </span>
                      ) : (<>
                      {/* WHAT THIS SCREEN IS FOR, AND WHAT IT MERELY ALLOWS.
                          There were six icon squares here in an order
                          nobody chose. Two of them are what a dispensary
                          actually does to a finished dispensing - put the
                          script on file against the claim, and print the
                          label again - and the other four are occasional.
                          The two stay out; the rest moved behind the dots. */}

                      {/* THE PAPER, AND WHETHER THERE IS ANY.
                          The button says LINK or VIEW before it is pressed.
                          "Attach the script" and "look at the script" are
                          different intentions, and a button that only
                          reveals which one it was after it opens is a
                          button people stop trusting. Drawn only where
                          there is a claim: a cash sale has no paper either
                          and nobody will ever ask it for one. */}
                      {/* TAKING IT BACK, FROM THE LIST RATHER THAN FROM
                          THE CONSOLE.

                          The work chip in the corner carries a Reverse for
                          about as long as the dispenser stays on the screen,
                          and it is now ONE chip for the script just done.
                          Everything older is reached here, which is the
                          screen somebody opens when they want a dispensing
                          from this morning.

                          ON CLAIM ROWS ONLY, and not on one already gone
                          back: there is no funder to tell about a cash sale
                          - a cash bag is withdrawn from the console, which is
                          a different act with a different endpoint - and a
                          claim cannot be reversed twice.

                          `takeItBack` is the same door the chip uses, so this
                          opens the same reason dialog, posts the same
                          reversal and retires the chip if the chip happened
                          to be about this sale. One act, one implementation:
                          a second copy here would be the one that drifts. */}
                      {/* The reversed case never reaches here - it is answered
                          at the top of this cell - so this is the cash/claim
                          question only. `claim_status !== "reversed"` used to
                          be tested here as well and is not a second guard
                          worth keeping: two places deciding the same thing is
                          how they come to disagree. */}
                      {r.claim_id ? (
                        <button
                          className="icon-btn is-reverse"
                          onClick={() => takeItBack({
                            saleId: r.sale_id ?? 0,
                            saleNumber: r.sale_number || "",
                            claimId: r.claim_id as number,
                            funder: r.scheme_name || "",
                            rxId: r.prescription_id ?? null,
                          })}
                          aria-label={`Reverse ${r.claim_number || "this claim"}`}
                          title={`Reverse ${r.claim_number || "this claim"}`
                                 + (r.scheme_name ? ` with ${r.scheme_name}` : "")
                                 + ". The reason is asked for."}>
                          <ArrowUUpLeft size={13} weight="bold" />
                        </button>
                      ) : (
                        /* A SLOT, NOT A GAP. The column is worked down and
                           the icons must stay in their tracks - see
                           `.dh-actions` above and the fault it records. */
                        <span className="icon-btn is-gap" aria-hidden="true" />
                      )}

                      {/* NOT ON A CLAIM THAT WAS REFUSED, WHERE THERE IS
                          NOTHING ON FILE YET.

                          The pile this button serves is "Rx unlinked
                          (claims)", and that chip excludes refused claims
                          for a reason it states: nobody rings up asking for
                          the prescription behind a claim they declined. A
                          button offering to file one against a refusal is
                          work the screen itself says is not work.

                          WHERE PAPER IS ALREADY ON FILE IT STAYS. Opening
                          what is there is a different act from adding to
                          it, and a rejected claim is exactly the one
                          somebody goes back to when they appeal it.

                          Reversed never reaches here - the whole cell is
                          answered above - so this is the refused case
                          alone. */}
                      {r.claim_id && (said?.word !== "Rejected" || r.documents) ? (
                        <button
                          /* QUIET AT REST, like every other action icon in
                             the app. `.icon-btn`'s own comment says why: a
                             row of filled boxes "reads as a row of coloured
                             furniture", and this column carries three of
                             them on every row.

                             NOT a dark fill when nothing is on file, which
                             is what a call-to-action would normally get.
                             114 of CareXpress's 159 claims have no paper,
                             so that would put a black button on seven rows
                             in ten and be exactly the furniture the class
                             exists to avoid. The glyph takes the warning
                             colour instead: visible down a column, silent
                             in a row. */
                          className={`icon-btn${r.documents ? " has-count" : " wants"}`}
                          onClick={() => setPapering({
                            claimId: r.claim_id as number,
                            claimNumber: r.claim_number || "",
                            patient: r.patient,
                            scheme: r.scheme_name || "",
                            at: r.dispensed_at,
                          })}
                          aria-label={r.documents
                            ? `View the ${r.documents} file(s) on ${r.claim_number || "this claim"}`
                            : `Put the script on file against ${r.claim_number || "this claim"}`}
                          title={r.documents
                            ? `${r.documents} on file. Open them, add another, or send one to the funder`
                            : `Nothing on file. The funder can ask for the script at any time`}>
                          {r.documents
                            ? <><Paperclip size={13} /> {r.documents}</>
                            : <LinkSimple size={13} />}
                        </button>
                      ) : (
                        /* THE SAME BUTTON, FILING SOMEWHERE ELSE.
                           It used to be a blank slot, on the reasoning that
                           "a cash sale has no paper and never will". The
                           first half is a fact about the CLAIM table and the
                           second half was wrong: a pharmacy keeps the
                           doctor's writing because an inspector can ask for
                           it, because a dispute about what was handed over is
                           settled by the writing and not by our typing, and
                           because a cash patient claims it back themselves
                           and comes to us for the paperwork a year later.
                           None of those involve a funder.

                           So the row files against the SCRIPT, which is where
                           `ScriptDocument.prescription_id` has pointed all
                           along and what the two cash chips above this table
                           already count. The slot stays a slot where there is
                           no script behind the dispensing - an over-the-
                           counter sale - because there is then nothing to
                           file it against. */
                        r.prescription_id ? (
                          <button
                            className={`icon-btn${r.script_documents
                              ? " has-count" : " wants"}`}
                            onClick={() => setScriptPaper({
                              prescriptionId: r.prescription_id as number,
                              rxNumber: r.rx_number || "",
                              patient: r.patient,
                            })}
                            aria-label={r.script_documents
                              ? `View the ${r.script_documents} file(s) on ${r.rx_number || "this script"}`
                              : `Put the script on file against ${r.rx_number || "this dispensing"}`}
                            title={r.script_documents
                              ? `${r.script_documents} on file against this script. Kept here; nothing is sent to a funder`
                              : "Nothing on file. Paid for in cash, so this is the pharmacy's own record of what was written"}>
                            {r.script_documents
                              ? <><Paperclip size={13} /> {r.script_documents}</>
                              : <LinkSimple size={13} />}
                          </button>
                        ) : (
                        <span className="icon-btn is-gap" aria-hidden="true" />
                        )
                      )}

                      {/* WHERE IT GOES IS ON THE BUTTON, not discovered after
                          pressing it. One sentence, and it is the difference
                          between a button somebody trusts and a button
                          somebody opens a dialog from to check. */}
                      <button
                        className="icon-btn"
                        disabled={!r.prescription_id || label.busy(r.prescription_id)}
                        onClick={() => r.prescription_id
                          && void label.print(r.prescription_id,
                                              r.sale_id ?? null, r.id)}
                        aria-label={label.says}
                        aria-busy={(r.prescription_id
                          && label.busy(r.prescription_id)) || undefined}
                        title={label.says}>
                        <Printer size={13} />
                      </button>

                      <RowMenu
                        label={`More to do with ${r.rx_number || r.product}`}
                        actions={[
                          {
                            key: "alter",
                            /* TWO OR THREE WORDS. The sentence that used
                               to be the label, and the one that used to sit
                               under it, are both on the hover now: a menu
                               read at the counter is scanned, not read. */
                            label: "Alter script",
                            /* The line on THIS row has gone out and cannot
                               be altered - a dispensed line records
                               something that physically happened. The rest
                               of its script usually has not, and that is
                               what this opens. */
                            hint: "The line already dispensed cannot change; "
                                + "the rest of the script can",
                            icon: <PencilSimpleLine size={14} />,
                            unavailable: r.prescription_id ? undefined
                              : "This dispensing has no script behind it",
                            run: () => r.prescription_id
                              && setAltering(r.prescription_id),
                          },
                          {
                            key: "add",
                            label: "Add to bill",
                            /* A patient picking up a script with a shortfall
                               to pay often has something else to buy, and
                               that used to be a second sale with a second
                               receipt. A settled sale cannot be added to,
                               and the server refuses the same states. */
                            hint: `Opens the till on ${r.sale_number
                                || "the bag"}, already waiting, so both go `
                                + "on one receipt",
                            icon: <Basket size={14} />,
                            unavailable: (r.sale_id
                              && ["pending", "held", "parked", "part_paid"]
                                   .includes(r.sale_status || ""))
                              ? undefined
                              : "This bill is settled, so nothing can be added",
                            run: () => { window.location.href = `/pos?add=${r.sale_id}`; },
                          },
                          {
                            key: "claimform",
                            /* "Claim form" beside "Download the claim
                               form" read as a thing and an action, so the
                               pair looked like two different sheets. It is
                               one sheet and two ways of getting it out of
                               the building, and the labels now say which. */
                            label: "Print Claim",
                            /* IT WAS ONE OF THE SIX SQUARES AND IT IS STILL
                               HERE. Moving the occasional actions behind the
                               dots was meant to stop the column being a
                               wall, not to take anything away: a pharmacy
                               needs this sheet the moment it finds a
                               shortfall, and this screen is where shortfalls
                               are found. */
                            hint: "Filled in, on whichever paper this "
                                + "pharmacy has said it buys",
                            icon: <FileText size={14} />,
                            unavailable: r.prescription_id ? undefined
                              : "This dispensing has no script behind it",
                            run: () => r.prescription_id
                              && void printClaimForm(
                                r.prescription_id,
                                r.rx_number ? `Rx ${r.rx_number}` : ""),
                          },
                          {
                            key: "claim-form-file",
                            label: "Download Claim",
                            /* THE PRINTER IS THE BROKEN THING. A shortfall is
                               found on this screen and the pad printer is
                               dead, or the form has to be emailed to the
                               funder, or this till has no printer routed for
                               claims at all. The sheet was already built on
                               the server and there was no way to get hold of
                               it. Always the drawn A4 form - see
                               claimFormFile for why never the overlay. */
                            hint: "The whole form as a PDF, saved to "
                                + "Downloads. For a dead printer, or to email",
                            icon: <DownloadSimple size={14} />,
                            unavailable: r.prescription_id ? undefined
                              : "This dispensing has no script behind it",
                            run: () => r.prescription_id
                              && void saveClaimForm(
                                r.prescription_id,
                                r.rx_number ? `Rx ${r.rx_number}` : ""),
                          },
                          {
                            key: "withdraw",
                            label: "Not taken",
                            /* Almost always the shortfall: the figure comes
                               back larger than expected and they walk away.
                               Once anything is collected or paid this is a
                               return or a refund, both of which have their
                               own route. */
                            hint: "The patient did not go through with it. "
                                + "Puts the stock back and closes the sale",
                            icon: <Prohibit size={14} />,
                            separated: true,
                            unavailable: (r.sale_id && !r.collected_at
                              && ["pending", "held", "parked"]
                                   .includes(r.sale_status || ""))
                              ? undefined
                              : r.collected_at
                                ? "This was collected, so it is a return — "
                                  + "use Reverse a supply below"
                                : "Something has been paid, so it is a "
                                  + "refund — use Reverse a supply below",
                            run: () => setWithdrawing(r.id),
                          },
                          {
                            /* THE ONE THE REFUSAL ABOVE NAMES.
                               Reported as "when i try to 'non dispense'
                               historical claims in the dispensary history,
                               it say 'already dispensed' ... we should be
                               able to non dispense anything we want to".

                               There is no time window anywhere in this - see
                               `non_dispense`, which refuses on three states
                               and never on age. What a historical bag runs
                               into is that it was COLLECTED: the medicine
                               left the building, so putting it back is a
                               return and not a cancellation. The register
                               has to show that it went out and came back,
                               which is the whole difference between the two.

                               That distinction is right. What was wrong is
                               that this menu named the remedy and did not
                               offer it: "This was collected, so it is a
                               return" with nothing to press. A notice has to
                               open a page that can act, and the page that
                               can act has existed all along. */
                            key: "reverse",
                            label: "Reverse a supply",
                            hint: "It went out and is coming back. Keeps the "
                                + "dispensing, restocks it and credits the "
                                + "bill",
                            icon: <ArrowUUpLeft size={14} />,
                            /* ALWAYS OFFERED, because opening a page is
                               always safe and the page is the authority on
                               whether this one can still be taken back. The
                               row does not carry `reversed_at` and widening
                               the feed to grey out a link would be a second
                               copy of a rule the detail screen already
                               states - and the two would disagree the day
                               one of them changed. */
                            run: () => go(`/dispensings/${r.id}`),
                          },
                        ]}
                      />
                      </>)}
                    </td>
                  </RowLink>
                  );
                })}
              </tbody>
            </table>
            </div>
            {data && data.total === 0 && (
              <div className="empty">Nothing was dispensed in this period</div>
            )}
            {data && <Pagination meta={data} onPage={setPage} noun="dispensings" />}
            {/* The bar the ticks act through. It was missing, and a tick with
                nowhere to act is worse than no tick at all: the operator does
                the work of choosing eleven rows and the screen answers with
                nothing, which reads as the page being broken rather than as a
                feature that is absent. */}
            {pick.bar}
            </Refreshable>
        </>)}
          </>
        )}
      </div>

      {reprint !== null && (
        <LabelSheet rxId={reprint.rxId} saleId={reprint.saleId}
                    dispensingId={reprint.dispensingId}
                    onClose={() => setReprint(null)} />
      )}
      {withdrawing !== null && (
        <NotDispensed
          dispensingId={withdrawing}
          onClose={() => setWithdrawing(null)}
          onDone={(said, saleId) => {
            setWithdrawing(null); toast.ok(said);
            doing.retire(bagName(saleId));
            load();
          }} />
      )}
      {/* The list is reloaded on every change rather than on close, because
          the count on the row behind it is the whole point of the column and
          a dialog left open for a minute should not be sitting over a stale
          one. */}
      {/* Reloaded after a correction: the quantity and the directions on these
          rows come off the script, so leaving the table as it was would show
          the old figure beside a toast saying it had been changed. */}
      {altering !== null && (
        <AlterScript rxId={altering} onClose={() => setAltering(null)}
                     onAltered={load} />
      )}
      {/* THE SCRIPT AGAINST THE CLAIM.
          Reloaded on every change rather than on close, because the count on
          the button behind it is the whole point of the column and a dialog
          left open for a minute should not be sitting over a stale one. */}
      {papering && (
        <ClaimPaper
          claim={papering}
          onClose={() => setPapering(null)}
          onChanged={load} />
      )}
      {/* THE SCRIPT ITSELF, for a dispensing with no claim behind it.
          Reloaded on change for the same reason: the count on the button is
          the whole point of the column. */}
      {scriptPaper && (
        <ScriptPaper
          script={scriptPaper}
          onClose={() => setScriptPaper(null)}
          onChanged={load} />
      )}
    </>
  );
}
