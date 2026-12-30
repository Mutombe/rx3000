import { billingMix, collectedOn, howItWasPaid, methodWords, patientOwesOn,
  roundedBy } from "../howPaid";
import RoundToTill from "../components/RoundToTill";
import PaidBadge from "../components/PaidBadge";
import ModalClose from "../components/ModalClose";
import { useEffect, useMemo, useRef, useState } from "react";
import { useScheduleCodes } from "../schedules";
import NoSale from "../components/NoSale";
import { useToast } from "../components/Toast";
import QuickProduct, { QuickDraft } from "../components/QuickProduct";
import { fetchProduct } from "../products";
import { closeThenSave } from "../hooks/useOptimisticList";
import { useSession } from "../session";
import { Hotkey } from "../hooks/useHotkeys";
import { actingPersonId, api, dayStart, fmtDate, fmtDateTime, money, errorText,
         Refused, whenWords } from "../api";
import { usePatientSearch } from "../hooks/usePatientSearch";
import { useAccountSearch, CreditAccount } from "../hooks/useAccountSearch";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import { ScanBar, ScanResult } from "../components/Scanner";
import { useLaneList } from "../hooks/useLaneList";
import { useScanFeed } from "../components/ScannerHub";
import { useConnection } from "../components/Connection";
import * as queue from "../offline/queue";
import * as tillCalls from "../tillCalls";
import * as deviceAgent from "../deviceAgent";
import * as labelRun from "../labelRun";
import { usePharmacy } from "../hooks/usePharmacy";
import { CurrencyState, Patient, Product, Sale, Shift } from "../types";
import OpenDrawer from "../components/OpenDrawer";
import AdjustStock from "../components/AdjustStock";
import Select from "../components/Select";
import IconButton from "../components/IconButton";
import MobileMoney from "../components/MobileMoney";
import { ClockCounterClockwise, Coins, Eye, Plus, Printer,
         Stack, Truck, Warning, ArrowUUpLeft } from "@phosphor-icons/react";
import { KeyBar } from "../components/KeyMap";
import { Command } from "../commands";
import { useCommands } from "../hooks/useCommands";
import * as roll from "../shellPrinter";
import BusyButton from "../components/BusyButton";
import DataTable from "../components/DataTable";
import { useDebounced } from "../hooks/useDebounced";
import { Link, useSearchParams } from "react-router-dom";
import { EntityLink } from "../components/Filters";
// The DIALOG is gone from this screen - the payment dialog takes a part
// payment itself now, on the row it was already open over. The SHAPE
// stays, because `takePart` still speaks it to the server, and
// `MoneyOwed` still draws the dialog where a balance is being chased
// rather than a bag being handed over.
import { PartPaymentChoice } from "../components/PartPayment";
import Tenders, { TenderLine, currencyWorld, inBase } from "../components/Tenders";
import { useStepUp, CANCELLED } from "../components/StepUp";
import { useAsk } from "../components/Confirm";
import { REVERSAL_REASONS } from "../reversal";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import SettleSale from "../components/SettleSale";
import { useDoing } from "../components/Doing";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import { looksLikeAPaperNumber } from "../codeShape";
import DateField from "../components/DateField";
import ExportButton from "../components/ExportButton";

type Tab = "till" | "pending" | "history";

/** Which sales a driver is out collecting for, by sale id. */
type OutWithADriver = Record<string, {
  waybill_number: string; driver: string; driver_id: number | null;
  cod_amount: number; status: string;
}>;

/** WHAT THIS TILL IS - `GET /api/pos/opening`, three reads in one request.
 *
 *  `unavailable` names the parts the server could not read, which is not the
 *  same as a part that came back empty. `drawer: null` means nobody has
 *  opened one; `unavailable: ["drawer"]` means we do not know, and the till
 *  behaves differently: it holds the sale back where it knows there is no
 *  drawer and sends it to be judged where it cannot tell.
 */
interface TillOpening {
  currency: CurrencyState | null;
  drawer: Shift | null;
  adjust_threshold: number | null;
  unavailable: string[];
}

/** WHAT IS ON THE COUNTER - `GET /api/pos/counter`, four reads in one.
 *
 *  Re-read on the twenty-second beat. `unavailable` as above: each part keeps
 *  the fallback it had when it was its own request, so a fault in one cannot
 *  empty the list of bags awaiting payment.
 */
interface OnTheCounter {
  pending: Sale[] | null;
  last_paid: Sale | null;
  waiting: { count: number; owed: number } | null;
  out_with: OutWithADriver | null;
  unavailable: string[];
}

/** `currency` SITS WITH THE SLIP BECAUSE IT IS READ OFF THE SLIP.
 *
 *  A card is swiped in whatever the machine is set to, and in a shop trading
 *  in three currencies that is not always the base one. The fast path offered
 *  no way to say so: cash got a tendered box, mobile money got a currency
 *  control of its own, and a card got the slip fields and nothing else - so
 *  every card sale outside the split panel was recorded in base whatever the
 *  machine actually took, and the cash-up could not be reconciled against the
 *  merchant statement.
 *
 *  Blank means the base currency, so an existing till behaves exactly as it
 *  did and nothing is asked of a single-currency shop. It lives inside the
 *  card object rather than beside it because the snapshot `ringItUp` reads
 *  carries `card` whole - a separate state would have had to be added to the
 *  Counter interface, the snapshot and the restore, and the one that was
 *  forgotten would be the bug. */
const EMPTY_CARD = { auth: "", reference: "", last4: "", scheme: "",
                     terminal: "", currency: "" };

/* The local three-field TenderLine used to live here — method, currency,
   amount, which is why the till's own split panel could not say which wallet
   or which bank, while the part-payment modal beside it could. It is the
   shared one now: one definition, one set of questions, wherever money is
   taken. */

const round2 = (n: number) => Math.round(n * 100) / 100;

/** How many waiting sales the till asks for at a time.
 *
 *  Here rather than inside the component so the request and the sentence that
 *  describes its result read the same number. A full page means "at least
 *  this many", not "this many", and the strapline says so. */
const PENDING_PAGE = 20;

/** What a basket line charges for one unit: the hand-set price, or the shelf's.
 *  In one place, because four sites multiply a price by a quantity here and a
 *  price somebody got a code for, honoured in three of them, is a discount that
 *  reappears on the receipt. */
const lineEach = (l: CartLine) => l.price ?? l.product.unit_price;

/** Why a scheme member is being asked for the whole bill, in one sentence.
 *
 *  A SCHEME SHARE THAT IS ZERO LOOKS EXACTLY LIKE NO SCHEME AT ALL.
 *
 *  The amount cell says what the customer owes and, underneath, what the
 *  funder took. On a refused claim the funder took nothing, so the second
 *  line does not appear and the row reads like an ordinary cash sale for a
 *  member who is about to ask why their aid did not pay. The cashier had no
 *  answer: the funder's own sentence is on the claims screen, one navigation
 *  away, and the refusal was not mentioned here at all.
 *
 *  Null where there is nothing to explain - cash, or a claim the funder took.
 */
/** SHORT ENOUGH TO SURVIVE THE COLUMN IT IS DRAWN IN.
 *
 *  These were one long sentence each, in a cell inheriting `white-space:
 *  nowrap` from `main td`, in a column 187 pixels wide. The sentence was 507
 *  pixels long, so three hundred and forty of it were cut off without an
 *  ellipsis: every row read "The scheme refused this claim, so the whole of"
 *  and stopped. The cashier was told half of why they were about to ask for
 *  the full amount.
 *
 *  The first fix was two short sentences that WRAPPED into the column, which
 *  solved the truncation and left three lines of prose under every figure in
 *  a list a cashier reads by scanning down it. Reported:
 *
 *      "i need you to reduce the words in descriptions like [The scheme
 *       refused this. It is all the patient's. -> Scheme refused] ... and
 *       lets try to fit them in a single line as much as possible, and keep
 *       the description line as single as possible"
 *
 *  So each is now TWO WORDS, which fits the column on one line at any width
 *  this product is used at. The long form is still returned and still goes on
 *  the title - and it has to keep being returned rather than the short one
 *  alone, because a tooltip nobody can reach on a touch screen is not where
 *  the meaning belongs. What makes that safe is that the two words are the
 *  verdict itself: "Scheme refused" is not an abbreviation of the reason, it
 *  IS the reason, and the sentence it replaced spent its length restating
 *  what the figure beside it already said.
 */
function wholeBillBecause(sale: Sale): { says: string; why: string } | null {
  const claim = sale.claim;
  if (!claim) return null;
  if (claim.status === "rejected")
    return { says: "Scheme refused",
             why: "The claim was sent and the funder refused it, so the "
                + "whole of this sale is the patient's to pay." };
  if (claim.status === "reversed")
    return { says: "Claim reversed",
             why: "The claim was taken back after it was sent, so the whole "
                + "of this sale is the patient's to pay." };
  if (claim.status === "deferred")
    return { says: "Not claimed yet",
             why: "This claim is being held rather than sent, so nothing has "
                + "been adjudicated. The patient pays the whole of it and is "
                + "refunded when the claim pays." };
  return null;
}

interface CartLine {
  product: Product;
  quantity: number;
  /** A price set by hand at the counter, per unit. Undefined means "whatever
   *  the shelf says", which is almost every line. */
  price?: number;
  /** The authorisation behind it — the record written when a code was
   *  accepted. The sale quotes this id and never the figure. */
  priceOverrideId?: number;
}

/** The agreed method, in the words the till's own tender buttons use, so the
 *  note and the button a cashier presses next say the same thing. */
const AGREED_LABELS: Record<string, string> = {
  cash: "cash", card: "card", mobile_money: "mobile money",
  medical_aid: "medical aid",
};

export default function POS() {
  const sched = useScheduleCodes();
  const pharmacy = usePharmacy();
  const [scan, setScan] = useState("");
  const [results, setResults] = useState<Product[]>([]);
  const [scanFailed, setScanFailed] = useState(false);
  const [cart, setCart] = useState<CartLine[]>([]);
  // One hook for all seven screens that look a patient up by name: it
  // catches the failure and drops answers that arrive out of order.
  const { q: patientQ, setQ: setPatientQ, hits: patients,
          failed: patientsFailed, clear: clearPatients } = usePatientSearch();
  const [patient, setPatient] = useState<Patient | null>(null);
  // WHO IS BEING BILLED, which is not always who is standing there. The same
  // box finds both, because a cashier has one box; the hooks stay separate so
  // the six other screens using the patient search do not gain a debtor list.
  const { hits: accountHits, setQ: setAccountQ, failed: accountsFailed,
          clear: clearAccounts } = useAccountSearch();
  const [account, setAccount] = useState<CreditAccount | null>(null);
  /** TAKING MONEY OFF AN ACCOUNT, AT THE TILL.
   *
   *  A customer settling some of what they owe is standing at a counter, and
   *  until now the only place to take it was the Credit accounts screen -
   *  so a visit where somebody buys something AND pays off part of their
   *  balance meant leaving the till mid-queue, or telling them to come back.
   *
   *  IT IS NOT A TENDER ON THE SALE, deliberately. Money against an old debt
   *  is not what today's goods sold for: put on the sale it would overstate
   *  that sale, and the two would have to be pulled apart again by whoever
   *  reconciles the day. It is its own receipt against the account - the
   *  same `AccountPayment` the accounts screen writes, with its own RCT
   *  number - and because the endpoint already demands an open drawer it
   *  lands in this cashier's cash-up beside everything else they took.
   *
   *  So one visit is one sale and one receipt, which is what actually
   *  happened, rather than one record that is neither.
   */
  const [collectingOn, setCollectingOn] = useState(false);
  const [owedTaking, setOwedTaking] = useState(
    { amount: "", method: "cash", reference: "" });
  const [takingOwed, setTakingOwed] = useState(false);

  /** Take it, and show the balance that resulted rather than guessing it.
   *
   *  The balance is re-read from the server instead of subtracted here,
   *  because what a payment clears is the server's arithmetic - allocation
   *  oldest-first, anything over the balance left as credit - and a till
   *  that did its own subtraction would disagree with the statement the
   *  moment either of those applied.
   */
  async function takeOwed() {
    if (!account || takingOwed) return;
    const amount = Number(owedTaking.amount) || 0;
    if (amount <= 0) return;
    setTakingOwed(true);
    try {
      const said = await api.post<{ message: string }>(
        `/api/accounts/${account.id}/payments`, {
          amount,
          currency_code: "",
          method: owedTaking.method,
          reference: owedTaking.reference.trim(),
          notes: "Taken at the till.",
        });
      toast.ok(said.message);
      setCollectingOn(false);
      const fresh = await api.get<CreditAccount>(`/api/accounts/${account.id}`);
      setAccount(fresh);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setTakingOwed(false);
    }
  }
  const [payMethod, setPayMethod] = useState("cash");
  const [tendered, setTendered] = useState("");
  const [redeem, setRedeem] = useState("0");
  const [receipt, setReceipt] = useState<Sale | null>(null);
  const [pending, setPending] = useState<Sale[]>([]);
  const [pendingUnknown, setPendingUnknown] = useState(false);
  /** THE LAST INVOICE THIS PHARMACY RAISED, so it can be printed again.
   *
   *  A reprint is the single commonest thing asked of a till after the money
   *  is in the drawer: the printer was out of paper, the customer put the slip
   *  down on the counter, the medical aid wants the copy. It was reachable
   *  only by going to the register, finding the row and pressing the little
   *  printer on it - three steps for the thing that is wanted within seconds
   *  of the sale, when the row in question is almost always the newest one in
   *  the pharmacy.
   *
   *  The newest PAID sale, not the newest sale: a bag still waiting to be
   *  settled has no receipt to print. Read from the server rather than
   *  remembered from this session, because the slip somebody is asking about
   *  may have been rung up at the other till by somebody else. */
  const [lastPaid, setLastPaid] = useState<Sale | null>(null);
  /** What the cashier is looking for: a script number, an invoice, or a name. */
  const [pendingQ, setPendingQ] = useState("");
  /** How many bags are waiting IN ALL, and what they come to.
   *
   *  Separate from `pending`, which is a page of twenty. The strapline used
   *  to count and total the page, so a counter owed thousands across nearly
   *  two hundred bags was told "At least 20 ... 413.60 in all" - and the bag
   *  that was twenty-first was not on the screen at all, which is what the
   *  dispensary reported as a sale that "sometimes does not appear". */
  const [waiting, setWaiting] = useState<{ count: number; owed: number } | null>(null);
  /** Show everything rather than the newest twenty. */
  const [showAllPending, setShowAllPending] = useState(false);
  /** Which page of the bags awaiting payment is on screen, from nought.
   *
   *  "Show all" fetched up to two hundred in one go, which is both slow at
   *  the counter and still a wall at two hundred and one - `list_sales` caps
   *  there. The real answer is a page somebody can walk: `what_is_waiting`
   *  has always known the true count, so the screen can say where in it this
   *  page sits and offer the one before and the one after.
   *
   *  Reset by the search box and by Show all below, because a page number
   *  means nothing against a different list. */
  const [pendingPage, setPendingPage] = useState(0);
  /** Bags still owed for that match a script number typed into the till box. */
  const [scriptHits, setScriptHits] = useState<Sale[]>([]);
  const [history, setHistory] = useState<Sale[]>([]);
  const [historyUnknown, setHistoryUnknown] = useState(false);
  const [historyQ, setHistoryQ] = useState("");
  /** WHICH DAYS THE REGISTER IS SHOWING, and why the default is all of them.
   *
   *  A register that opens on "today" looks empty on the morning of a public
   *  holiday, on a new install, and on every evaluation copy whose data stops
   *  at a date in the past — and an empty register is indistinguishable from a
   *  broken one. This product has already been caught by exactly that: the
   *  reports default to the month to date and are routinely read as faulty
   *  when they are merely looking at a week nobody traded in.
   *
   *  So it opens on everything, which is always true, and the day filters are
   *  something somebody applies. */
  const [historyWhen, setHistoryWhen] = useState("");
  /** A PAIR OF DATES, FOR THE QUESTION THE CHIPS CANNOT ASK.
   *
   *  The chips answer "today", "yesterday", "this month" - which is most of
   *  what a till asks about itself. What they cannot answer is the one an
   *  accountant asks: the 3rd to the 17th, because that is the period being
   *  reconciled, or the days somebody worked. Both are kept here and only one
   *  is in force: picking a chip clears these, and typing a date picks the
   *  "Dates" chip. */
  const [historyFrom, setHistoryFrom] = useState("");
  const [historyTo, setHistoryTo] = useState("");
  const [historyMethod, setHistoryMethod] = useState("");
  const [historyPage, setHistoryPage] = useState(1);
  const [historyPer, setHistoryPer] = useState(25);
  /** What the server said about the whole filtered set, as against this page.
   *
   *  Null until the first answer. The count is the part that matters: a
   *  register showing twenty-five rows of three hundred has to say so, or it
   *  reads as a complete record of the day. */
  /** The search term the server is actually asked about.
   *
   *  Debounced, because this one goes over the wire: the old box filtered a
   *  list already in hand, and typing an eleven-character invoice number into
   *  the new one would be eleven requests, the last two of which race. */
  const historySearch = useDebounced(historyQ, 300);
  const [historyMeta, setHistoryMeta] = useState<{
    total: number; page: number; pages: number; per_page: number;
    showing_from: number; showing_to: number; takings: number;
  } | null>(null);
  /** The sale the dispensary sent over, so the till opens on it. */
  const [params, setParams] = useSearchParams();
  const settleId = Number(params.get("settle")) || 0;
  /** A bag the counter was CALLED about, and the customer is holding
   *  something else off a shelf. The prompt sends them here with the bag
   *  named in the address rather than copying the basket into itself: this
   *  screen already has the scanner, the pricing, the pack dates and the
   *  quick-product dialog, and a second basket somewhere else would be a
   *  second place for a prescription-only medicine to be sold. */
  /*  SEVERAL, NOT ONE, and the address carries all of them.
   *
   *  "WHEN I SEARCH AN RX AND ADD IT TO THE TABLE AND THEN SEARCH ANOTHER ONE
   *   RX AND ADD IT TO THE TABLE AS WELL BY CLICKING [ADD TO BILL], it seems
   *   like the first rx in the table is replace by the second one even though
   *   the user may intent to add them all"
   *
   *  It was `Number(params.get("add"))` - one id, so a second press rewrote
   *  the first and the bag left the counter with nothing said. A comma
   *  separated list instead, which keeps the property the single version was
   *  written for: the address is the state, so a reload or a bookmark puts
   *  the same bags back on the till.
   *
   *  De-duplicated and kept in press order. The order is what the slip reads
   *  in and what the first row is, so it is the cashier's order and not the
   *  database's. */
  const addIds = (params.get("add") || "")
    .split(",")
    .map((n) => Number(n.trim()) || 0)
    .filter((n) => n > 0)
    .filter((n, i, all) => all.indexOf(n) === i);
  //: Stable across renders, so the loading effect below does not re-run on
  //: every keystroke elsewhere on the page. An array literal is a new object
  //: each render and `[addIds]` would never settle.
  const addKey = addIds.join(",");
  const session = useSession();
  /** A code that found nothing, held while a line is made for it.
   *
   *  Only ever set by somebody who may create stock - see the door below. */
  const [adding, setAdding] = useState("");
  /** What was typed into that dialog, kept only so a failed write can hand it
   *  back. Cleared the moment the write succeeds. */
  const [addDraft, setAddDraft] = useState<QuickDraft | undefined>(undefined);
  /** The words that found nothing, where this was opened from the search box
   *  rather than from a scan. There is no barcode in that case. */
  const [addNamed, setAddNamed] = useState("");

  /** PUTTING THE SHELF RIGHT FROM THE TILL.
   *
   *  The front shop is the most volatile stock in the building and the least
   *  counted: water, nappies, soap, moved by hand and restocked from a box in
   *  the back. The cashier is the one person looking at both the figure and
   *  the shelf, and until now the figure was the only one of the two they
   *  could not touch — "not enough stock" against a gap they could see was
   *  full, and a customer waiting while somebody with the inventory screen
   *  was found.
   *
   *  The same dialog the dispensary uses, for the same reason and with the
   *  same record: a stock movement with a reason, a branch and a name on it,
   *  and a password above whatever `stock.adjust_threshold` is set to. */
  const [adjusting, setAdjusting] = useState<Product | null>(null);
  /** What an adjustment may be worth here before a second person is asked.
   *
   *  Read once, because the dialog closes on the click and finishes in the
   *  background: it has to know whether to wait for a password BEFORE it
   *  unmounts, and a dialog that has gone has nowhere to put the prompt.
   *  Zero, the default, asks nobody. */
  const [adjustCeiling, setAdjustCeiling] = useState(0);

  /** Create the line, having already closed the dialog.
   *
   *  THE DIALOG GOES ON THE PRESS. The person who opened it is holding a pack
   *  with a customer in front of them, and the next thing they want is the
   *  basket or the next pack - not a spinner on a button over a form they have
   *  finished with. So the modal closes first and the request follows it out,
   *  which is what every other record on this system already does; see the
   *  "Closed before the write" note that appears on a dozen screens.
   *
   *  WHAT CANNOT BE OPTIMISTIC IS THE BASKET LINE. A line needs a product id
   *  and only the server issues one, so the bottle reaches the basket when the
   *  id does, a moment later. Faking a line and reconciling it afterwards is
   *  the one thing worth NOT doing here: a provisional line at a till is a
   *  figure somebody may take money against.
   *
   *  A failure hands the typing back rather than losing it. The house rule is
   *  that a failed create "costs a click", which is fair when the form is two
   *  fields on a quiet screen; at a till with a queue it is worth the few
   *  lines to reopen the dialog with the words still in it. */
  async function makeTheLine(code: string, values: QuickDraft) {
    // `closeThenSave` rather than a hand-written close-then-try, because this
    // was hand-written twice in two days and the house version already knows
    // the three things such a version keeps forgetting: the dialog goes
    // before the request starts, the failure message stands on its own with
    // no form left behind it, and nothing downstream runs on a failure.
    const made = await closeThenSave(
      () => { setAdding(""); setAddNamed(""); setAddDraft(undefined); },
      () => api.post<Product>("/api/products", {
        name: values.name,
        // Only where something was scanned. An empty string is a barcode of
        // its own as far as a lookup is concerned, and the second line
        // created this way would answer the first one's scans.
        ...(code ? { barcode: code } : {}),
        pack_size: values.pack,
        category: "front_shop",
        // Not asked for and not guessed. Zero is what "nobody has said" looks
        // like in a number column, and the margin report reads it as a line
        // needing a cost rather than one that cost nothing.
        cost_price: 0,
        unit_price: values.price,
        schedule: 0,
        vat_rate: 0.15,
        quantity_on_hand: 0,
        reorder_level: 0,
        max_level: 0,
        reorder_quantity: 0,
      }),
      {
        toast,
        ok: (p) => (code
          ? `${p.name} added and ${code} attached. Set its cost and `
            + "reorder levels on the stock screen."
          : `${p.name} added. No barcode is attached, so scan the pack onto `
            + "it on the stock screen, along with its cost and reorder levels."),
        failed: "That line could not be added and nothing was recorded. "
          + "What was typed is still here.",
        // Only on success, which is the point: a basket line needs the id the
        // server issues, and a failed create has none to give.
        after: (p) => addToCart(p),
      });
    // The dialog comes back with the words in it rather than making somebody
    // find the pack and type it again at a till with a queue.
    if (!made) { setAddDraft(values); setAdding(code); }
  }

  /* The three states this page can be in. Kept as a list so the tab lives in
     the address — a cashier who reloads mid-settlement lands back where they
     were — even though the page now switches with a button rather than a tab
     bar. */
  const TABS: TabDef<Tab>[] = [
    { key: "till", label: "Till" },
    { key: "pending", label: "Awaiting payment",
      count: pendingUnknown ? undefined : pending.length },
    { key: "history", label: "History" },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "till");
  const toast = useToast();
  // Scans from whichever scanner this workstation has, phone or wedge.
  useScanFeed("Till", (code, _format, source) => void fromPhone(code, source));
  const doing = useDoing();
  /* SALES BEING SETTLED RIGHT NOW.
     Held as a set of ids rather than a single "busy" flag, because the point
     of settling without waiting is that a cashier can take the money on three
     sales in a row while the first is still going. One flag would make the
     second press look like it did nothing. */
  const [settlingNow, setSettlingNow] = useState<Set<number>>(new Set());
  const markSettling = (id: number, on: boolean) =>
    setSettlingNow((all) => {
      const next = new Set(all);
      if (on) next.add(id); else next.delete(id);
      return next;
    });
  const { guarded, prompt: stepUpPrompt } = useStepUp();
  const askFor = useAsk();

  /** Take a whole sale back off the register.
   *
   *  WHY THIS IS A VOID AND NOT A RETURN, which is a question worth settling
   *  here because the register lists sales that have been PAID.
   *
   *  `pos_router.return_lines` refuses a return where every line is coming
   *  back, in its own words: "Every line is coming back, which is a reversal
   *  of the whole sale. Void it, or issue a credit note if the receipt has
   *  been filed with ZIMRA. Either keeps the claim and the loyalty points
   *  right, which a line-by-line return does not." So the void is the route
   *  this product already says is correct, and it is the one that reverses
   *  the claim and unwinds the points.
   *
   *  THE MONEY IS NOT HANDED BACK BY THIS. The record is what the void puts
   *  right; the drawer is the cashier's own act, and the dialog says the
   *  figure out loud so nobody presses it thinking otherwise.
   *
   *  A SECOND PERSON, ALWAYS. `guarded` sends the request without a code
   *  first and only asks when the server answers 428 - so a manager typing
   *  their own code is the control, and the person who rang the sale up
   *  cannot approve their own reversal. See `pos_router.void_sale`.
   */
  async function reverseSale(sale: Sale) {
    const answer = await askFor({
      title: `Reverse ${sale.sale_number}?`,
      body: `${money(sale.total)} comes off the register, the medicine goes `
        + `back on the shelf and any claim on it is withdrawn. Money already `
        + `taken is not refunded by this \u2014 give it back at the drawer.`,
      field: "Why it is being reversed",
      suggestions: REVERSAL_REASONS,
      placeholder: "Or type the reason",
      required: true,
      maxLength: 200,
      confirmLabel: "Reverse it",
      destructive: true,
    });
    if (!answer.ok) return;
    const said = await guarded<Sale>(
      "sale.void",
      (token) => api.post<Sale>(`/api/pos/sales/${sale.id}/void`,
                                { reason: answer.value }, token),
      `Reverse ${sale.sale_number} \u00b7 ${money(sale.total)}`,
    );
    if (said === CANCELLED) return;
    toast.ok(`${sale.sale_number} reversed.`);
    // The register is what was just changed, and the till's own totals with
    // it: a reversed sale is money the shop no longer has.
    loadHistory();
    loadPending();
  }
  /** The sale a cashier is taking part of, if any. */
  /** What this customer already owes from a previous visit. */
  const [owes, setOwes] = useState<{ balance: number; oldest: string } | null>(null);
  /** Whether what they owe could not be read, as against their owing nothing.
   *  Both were null, and they mean opposite things at a till. */
  const [owesUnknown, setOwesUnknown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [agent, setAgent] = useState<deviceAgent.AgentStatus | null>(null);
  const [terminalState, setTerminalState] = useState("");
  const [card, setCard] = useState(EMPTY_CARD);
  const [currencyState, setCurrencyState] = useState<CurrencyState | null>(null);
  const [splitMode, setSplitMode] = useState(false);
  const [tenderLines, setTenderLines] = useState<TenderLine[]>([{ method: "cash", currency_code: "", amount: "" }]);
  const [changeCurrency, setChangeCurrency] = useState("");
  const [mobilePhone, setMobilePhone] = useState("");
  /* Which wallet, and in which currency. EcoCash first because it is most of
     the traffic; the currency follows whatever that wallet can actually settle
     in, so the till never offers a combination that would be declined. */
  const [wallet, setWallet] = useState("ecocash");
  const [walletCurrency, setWalletCurrency] = useState("USD");
  const [walletReference, setWalletReference] = useState("");
  const [mobileState, setMobileState] = useState("");
  /** The basket line whose price is being typed, and what has been typed. */
  const [priceEdit, setPriceEdit] = useState<number | null>(null);
  const [priceDraft, setPriceDraft] = useState("");
  /** The line whose new price is being authorised. */
  const [tillPricing, setTillPricing] = useState<number | null>(null);
  const scanRef = useRef<HTMLInputElement>(null);
  const { online } = useConnection();

  // THE CARET IS IN THE SCAN BOX WHEN THE TILL OPENS.
  //
  //     "its the same thing in the till, the focus goes into the product
  //     search field"
  //
  // The box was focused after a scan, after a line was taken, after a payment
  // and on F2 - everywhere except on arriving at the screen, which is where a
  // cashier starts. A till whose first pack needs a mouse click before it can
  // be scanned costs that click on every sale.
  //
  // NOT OVER A BASKET THAT IS ALREADY THERE. Lines on the counter are a sale
  // in progress - come back to from the patient lane, or left by the last
  // interruption - and focus belongs wherever the cashier left it. Nor over a
  // dialog: `document.activeElement` already being a control says one is open.
  const landed = useRef(false);
  useEffect(() => {
    if (landed.current) return;
    landed.current = true;
    if (cart.length) return;
    // ACROSS A FEW FRAMES. Focusing a box the browser has not laid out yet
    // does nothing and says nothing, so one frame is a rule that works on a
    // fast machine and silently does not on a slow one. Measured in a
    // browser: on a cold mount the caret landed on the fourth frame. It gives
    // up rather than waiting, so it cannot take the caret off something the
    // cashier has already started typing into.
    let frame = 0;
    let t = 0;
    const settle = () => {
      const box = scanRef.current;
      const busy = document.activeElement;
      if (busy && busy !== document.body && busy !== box) return;
      if (box) { box.focus(); return; }
      if (++frame < 12) t = window.requestAnimationFrame(settle);
    };
    t = window.requestAnimationFrame(settle);
    return () => window.cancelAnimationFrame(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // THE DEBOUNCED EFFECT BELOW ALREADY RUNS ON MOUNT.
  //
  // This one did too, so opening the till asked for the waiting bags twice -
  // the same query, back to back, and on the hosted API that is about 300ms
  // of a cashier's time spent fetching a list it already had. An effect with
  // a dependency still fires on the first render; it is not an "on change"
  // hook. The timeout there is zero when there is nothing typed, so the
  // first load is not delayed by removing this.

  /* THE LIST IS FILLED BY SOMEBODY IN ANOTHER ROOM.
     A dispenser hands medicine over, the scheme leaves a shortfall, and the
     sale is on this list from that moment — while the cashier is facing a
     customer rather than a tab. Nothing told them, because this page only
     loaded once, when it opened.

     Twenty seconds. A patient walking from the dispensary to the front shop
     takes longer than that, which is the only deadline this has to meet, and
     it is three requests a minute rather than the one-second poll that would
     make the till the noisiest thing on the network.

     It stops while a search is being typed: the list is then answering a
     question rather than reporting the shop, and a sale scrolling out of a
     filtered view is not an arrival. */
  useEffect(() => {
    if (pendingQ.trim()) return;
    const id = window.setInterval(loadPending, 20_000);
    return () => window.clearInterval(id);
  }, [pendingQ]);
  // Searched on the server, because the twenty newest is not where a bag from
  // Tuesday is. Debounced, or a scanned number fires a request per character as
  // the wedge types it.
  useEffect(() => {
    const t = window.setTimeout(loadPending, pendingQ ? 300 : 0);
    return () => window.clearTimeout(t);
    // `showAllPending` belongs here too, or pressing "show all" changes the
    // limit and nothing fetches until the next twenty-second tick.
  }, [pendingQ, showAllPending, pendingPage]);

  /* A PAGE NUMBER CANNOT OUTLIVE THE LIST IT COUNTED.
   *
   *  Two ways it would. Typing in the search box makes a different, shorter
   *  list, and the page is not applied while searching - so clearing the box
   *  would drop somebody back onto page nine of a list they had stopped
   *  looking at. And settling the bags on the last page empties it: the
   *  table would be blank with Older disabled and nothing saying why, which
   *  reads as a fault rather than as the end of the list.
   *
   *  Both are answered by stepping back rather than by refusing to go on. */
  useEffect(() => { setPendingPage(0); }, [pendingQ]);
  useEffect(() => {
    if (pendingPage > 0 && !pendingUnknown && pending.length === 0) {
      setPendingPage((n) => Math.max(0, n - 1));
    }
  }, [pending, pendingUnknown, pendingPage]);
  // Optional hardware — absent agent simply means manual capture and browser printing
  useEffect(() => {
    deviceAgent.probe().then(setAgent).catch(() => setAgent(null));
  }, []);
  /** WHAT THIS TILL IS, in one request.
   *
   *  Three separate reads on arrival - the pharmacy's currencies, whose
   *  drawer is open, what an adjustment may be worth - each costing its own
   *  TLS leg, its own six middleware layers, its own signed-in user read and
   *  its own transaction, with the first customer of the morning already at
   *  the counter. Fifteen round trips as three requests, nine as one. See
   *  `pos_router.till_opening`, and `/api/pos/counter` for the other half,
   *  which is the half that is re-read all day.
   *
   *  A part the server could not read is NAMED in `unavailable` rather than
   *  returned empty, so each of the three keeps the fallback it had when it
   *  was its own request. The currencies are the one that is shouted about:
   *  tender lines built on a guess take the wrong money.
   */
  useEffect(() => {
    api.get<TillOpening>("/api/pos/opening").then((o) => {
      const lost = o.unavailable || [];
      if (o.currency && !lost.includes("currency")) {
        setCurrencyState(o.currency);
        setChangeCurrency(o.currency.base);
        setTenderLines([{ method: "cash",
                          currency_code: o.currency.base, amount: "" }]);
      } else {
        toast.error("The till could not read this pharmacy's currencies. "
          + "Reload before taking money, or the tender lines will be wrong.");
      }
      // null means NO DRAWER IS OPEN; named in `unavailable` means we could
      // not find out, and those are different answers. A till that assumed
      // "open" would send a sale to be refused in front of the customer.
      setDrawerOpen(lost.includes("drawer") ? null : !!o.drawer);
      // Read for everybody now rather than only where `stock.adjust` is
      // granted, because it arrives in the same envelope. Nothing is exposed
      // that was not: `GET /api/settings/{key}` has no permission of its own,
      // and the figure is only ever used on a screen the permission opens.
      if (!lost.includes("adjust_threshold")) {
        setAdjustCeiling(Number(o.adjust_threshold) || 0);
      }
    }).catch((e) => toast.error(errorText(e,
      "The till could not read this pharmacy's currencies. Reload before "
      + "taking money, or the tender lines will be wrong.")));
  }, []);

  /* Two lists, two flags. The till's own tab is built from what the cashier
     is typing and has nothing to wait for; these two are fetched, and until
     now they rendered an empty table while the answer was in flight, which on
     the awaiting-payment tab reads as "nobody owes anything", the single most
     misleading thing this screen could say. */
  /** A waiting sale about to be settled, and the button that was pressed. */
  const [settling, setSettling] = useState<{ sale: Sale; method: string } | null>(null);
  const [pendingLoading, setPendingLoading] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(true);

  /** Sales a driver is out with, keyed by sale id.
   *
   *  A sale on a driver's account looks exactly like one where the patient is
   *  standing at the counter, and taking payment for it collects money
   *  somebody else is also collecting: the patient pays twice, or the driver
   *  returns with cash for a sale the books already show as settled.
   *
   *  One request for the whole list rather than a lookup per row.
   */
  const [outWith, setOutWith] = useState<OutWithADriver>({});

  /** WHAT IS ON THE COUNTER, in one request.
   *
   *  THE ONE THAT IS ASKED ALL DAY. This runs when the page opens, whenever a
   *  sale is settled, and on a twenty-second beat - so four requests were
   *  four every twenty seconds, per till, for as long as the shop is open.
   *  Three tills is thirty-six requests a minute to draw one list.
   *  Twenty-four round trips as four requests, fifteen as one.
   *
   *  The four are one picture and they go stale together: the page of bags
   *  awaiting payment, the shape of the whole list behind that page, which of
   *  them a driver is out collecting for, and whatever was settled last for
   *  the reprint button.
   *
   *  Every fallback below is the one that part had when it was its own
   *  request, chosen off `unavailable` rather than off an empty answer - so a
   *  fault in the driver list still cannot empty the list of bags awaiting
   *  payment, which on a till reads as "nobody owes anything" and leaves the
   *  sale unsettled all day. See `pos_router.whats_on_the_counter`.
   */
  function loadPending() {
    // THE PAGE IS NOT APPLIED WHILE SEARCHING OR SHOWING ALL. A search is a
    // different list and "all" is every row of it, so an offset left over
    // from a page of the unfiltered list would silently skip the first
    // twenty answers - which reads as "that sale is not here".
    const paging = !showAllPending && !pendingQ.trim();
    api.get<OnTheCounter>("/api/pos/counter"
      + `?limit=${showAllPending ? 200 : PENDING_PAGE}`
      + (paging && pendingPage > 0
         ? `&offset=${pendingPage * PENDING_PAGE}` : "")
      + (pendingQ.trim() ? `&q=${encodeURIComponent(pendingQ.trim())}` : ""))
      .then((all) => {
        const lost = all.unavailable || [];
        // A reprint that cannot be offered says so on the button. It is never
        // allowed to be the reason a till screen fails to load.
        setLastPaid(lost.includes("last_paid") ? null : (all.last_paid || null));
        // A figure that cannot be read is not allowed to be a figure that is
        // wrong: the strapline falls back to counting the page and says so.
        setWaiting(lost.includes("waiting") ? null : all.waiting);
        // The list still renders. A delivery marker that cannot be fetched
        // must not stop a cashier settling the sales that are genuinely at
        // the counter.
        setOutWith(lost.includes("out_with") ? {} : (all.out_with || {}));
        if (lost.includes("pending")) {
          setPending([]);
          setPendingUnknown(true);
          return;
        }
        const r = all.pending || [];
        // FRESH FIRST. A bag the counter was called about and somebody chose
        // to come back to goes to the top of this list and says so, which is
        // what "deal with it later" has to mean: a decision to defer that
        // leaves the row twentieth in a list of twenty is a decision to lose
        // it. Anything settled meanwhile stops being put off.
        tillCalls.keepOnly(r.map((s) => s.id));
        const fresh = new Set(tillCalls.putOff().map((o) => o.id));
        setPending(fresh.size
          ? [...r].sort((a, b) => Number(fresh.has(b.id)) - Number(fresh.has(a.id)))
          : r);
        setPendingUnknown(false);
        // THE RING IS NOT THIS SCREEN'S ANY MORE, and nor is the set of ids
        // this list used to keep in order to make it.
        //
        // It was made here, which meant it only ever reached somebody who was
        // already looking at the till - and the whole reason for a sound is
        // the person who is NOT looking. It is made by
        // `components/TillCall.tsx`, which is mounted above every screen in
        // the product and polls the same two states this list does.
        //
        // Deliberately not made in both places: two watchers on one arrival
        // is two notes a fifth apart played twice, which sounds like a fault.
      })
      // A `.finally` is not a `.catch`. This one turned the spinner off and
      // left an empty list behind, which on a till reads as "nothing is
      // waiting to be paid for" — and the sale sits unsettled all day.
      .catch(() => {
        setPending([]);
        setPendingUnknown(true);
        setLastPaid(null);
        setWaiting(null);
        setOutWith({});
      })
      .finally(() => setPendingLoading(false));
  }

  /* WHETHER THE PROMPT MAY OPEN ITSELF, answered by the only screen that
     knows. `TillCall` opens the payment dialog wherever somebody is, which is
     the point of it - but not on top of a basket with four things scanned
     into it. There is nothing to store: it is true while there are lines at
     the counter and false the moment there are not. */
  useEffect(() => {
    tillCalls.setBusyAtCounter(cart.length > 0);
    return () => tillCalls.setBusyAtCounter(false);
  }, [cart.length]);

  /** How to finish the sentence "nothing was taken ___".
   *
   *  `methodWords` returns a label for a column — "Mobile money", "On
   *  account" — and lower-casing one into a sentence gave "nothing was taken
   *  at this till by on account", which is the kind of line that makes a
   *  careful screen look careless. The preposition belongs to the phrase, so
   *  the phrase carries it.
   */
  function paidBySays(method: string): string {
    if (method === "medical_aid") return "on a medical aid";
    if (method === "loyalty") return "with points";
    return `in ${methodWords(method).toLowerCase()}`;
  }

  /** The instants a named window of days covers, on THIS machine's clock.
   *
   *  Worked out in the browser and sent to the server as two instants, because
   *  the browser is the only thing here that knows when the operator's day
   *  began: every timestamp the server stores is naive UTC and nothing records
   *  where the pharmacy stands, so a "today" the server worked out for itself
   *  would be two hours wrong in Harare and would drop the first two hours of
   *  trading into the previous day. The same clock writes the words in the
   *  Taken column, so the filter and the column cannot disagree.
   */
  function historyRange(when: string): { since?: string; until?: string } {
    const open = dayStart(new Date()).getTime();
    const day = 86_400_000;
    if (when === "today") return { since: new Date(open).toISOString() };
    if (when === "yesterday") {
      return { since: new Date(open - day).toISOString(),
               until: new Date(open).toISOString() };
    }
    // Inclusive of today, so "last 7 days" is a week of trading and not six
    // days and this morning.
    if (when === "7d") return { since: new Date(open - 6 * day).toISOString() };
    if (when === "30d") return { since: new Date(open - 29 * day).toISOString() };
    // A MONTH IS A CALENDAR MONTH, not thirty days. "Last month" is what a
    // bookkeeper asks for, and answering it with the last thirty days gives
    // them the first days of this one as well - which is exactly the kind of
    // quietly wrong figure a reconciliation is supposed to catch.
    const now = new Date();
    if (when === "month") {
      return { since: new Date(now.getFullYear(), now.getMonth(), 1).toISOString() };
    }
    if (when === "lastmonth") {
      return { since: new Date(now.getFullYear(), now.getMonth() - 1, 1).toISOString(),
               until: new Date(now.getFullYear(), now.getMonth(), 1).toISOString() };
    }
    if (when === "custom") {
      // `until` is exclusive on the server, so the day somebody typed has to
      // be the day AFTER the one they want included or the last day of their
      // own range silently falls out of it.
      const dayAfter = (text: string) => {
        const [y, m, d] = text.split("-").map(Number);
        return new Date(y, (m || 1) - 1, (d || 1) + 1).toISOString();
      };
      return {
        since: historyFrom ? new Date(`${historyFrom}T00:00:00`).toISOString() : undefined,
        until: historyTo ? dayAfter(historyTo) : undefined,
      };
    }
    return {};
  }

  function loadHistory() {
    setHistoryLoading(true);
    const { since, until } = historyRange(historyWhen);
    const query = new URLSearchParams({
      status: "paid",
      page: String(historyPage),
      per_page: String(historyPer),
    });
    if (historySearch.trim()) query.set("q", historySearch.trim());
    if (historyMethod) query.set("method", historyMethod);
    if (since) query.set("since", since);
    if (until) query.set("until", until);
    api.get<{
      items: Sale[]; total: number; page: number; pages: number;
      per_page: number; showing_from: number; showing_to: number;
      takings: number;
    }>(`/api/pos/sales/history?${query.toString()}`)
      .then((r) => {
        setHistory(r.items);
        setHistoryMeta(r);
        setHistoryUnknown(false);
      })
      // "Nothing taken yet" is what a teller checks their float against, so a
      // failure must not be allowed to look like one.
      .catch(() => { setHistory([]); setHistoryMeta(null); setHistoryUnknown(true); })
      .finally(() => setHistoryLoading(false));
  }

  useEffect(() => {
    if (tab === "history") loadHistory();
  }, [tab, historySearch, historyWhen, historyFrom, historyTo, historyMethod,
      historyPage, historyPer]);

  /* Narrowing the register puts you back on its first page.
     Without this, filtering to "today" while reading page nine asks for page
     nine of a set with two pages in it. The server clamps to the last page
     rather than erroring, which is the right answer and still not the page
     anybody wanted. */
  useEffect(() => {
    setHistoryPage(1);
  }, [historySearch, historyWhen, historyFrom, historyTo, historyMethod,
      historyPer]);

  /* Arriving from the dispensary with a sale to settle.
   *
   *  The dispensary handed over with a bare link to /pos, which passed nothing:
   *  the cashier landed on an empty till and had to find the invoice by hand,
   *  with the patient standing there. The sale now travels in the address, the
   *  till opens on the list it is in, and the row says which one it is. */
  useEffect(() => {
    if (!settleId) return;
    setTab("pending");
    loadPending();
  }, [settleId]);

  /** A bag to put more goods on, named in the address by the prompt.
   *
   *  Fetched rather than passed: the prompt carries four facts about the sale
   *  and this screen needs the whole record, and an address somebody has
   *  bookmarked or reloaded has to work the same way.
   */
  /** The bags on the counter, in the order they were put there.
   *
   *  WAS ONE. See `addIds` above for why it is a list: a second Add replaced
   *  the first silently, basket and all. Everything below reads the list -
   *  the rows in the table, the figure owed, the Complete button - so there
   *  is no "the bag" anywhere any more, which is the only way the single-bag
   *  assumption cannot creep back in one place and be wrong there. */
  const [bags, setBags] = useState<Sale[]>([]);
  /** The first bag, where something genuinely needs ONE - the loyalty note,
   *  which is about a scheme member's points on a dispensary bill. Named so
   *  that every such place is findable, rather than `bags[0]` scattered. */
  const firstBag = bags.length ? bags[0] : null;
  /* IS THERE A DRAWER TO PUT THIS MONEY IN.
     Null until asked, because "no drawer" and "not yet known" must not be the
     same thing on a screen that refuses sales over the difference. The till
     had no notion of this at all: it found out at the payment, from a 409, at
     the one moment a customer is standing there holding the money. */
  const [drawerOpen, setDrawerOpen] = useState<boolean | null>(null);
  const [openingDrawer, setOpeningDrawer] = useState(false);
  useEffect(() => {
    if (!addIds.length) { setBags([]); return undefined; }
    setTab("till");
    let stale = false;
    // ALL OF THEM, IN ONE GO, and in the order they were pressed. Loaded
    // together rather than one effect per bag so that the list on screen is
    // either the whole set or unchanged - a half-loaded counter is a figure
    // nobody should be asked to take money against.
    Promise.all(addIds.map((id) =>
      api.get<Sale>(`/api/pos/sales/${id}`)
        .then((bag) => ({ ok: true as const, id, bag }))
        .catch((e) => ({ ok: false as const, id, why: errorText(e, "") }))))
      .then((answers) => {
        if (stale) return;
        const good: Sale[] = [];
        const settled: string[] = [];
        const lost: number[] = [];
        for (const a of answers) {
          if (!a.ok) { lost.push(a.id); continue; }
          if (a.bag.status !== "pending" && a.bag.status !== "part_paid") {
            settled.push(a.bag.sale_number);
            continue;
          }
          good.push(a.bag);
        }
        // Never silently: a cashier sent here by a prompt would otherwise
        // scan a basket into an ordinary sale and settle it separately, which
        // is the two-receipt outcome this exists to avoid.
        if (settled.length) {
          toast.warn(`${settled.join(", ")} ${settled.length === 1
            ? "has already been settled, so it is" : "have already been "
            + "settled, so they are"} not on the till. Ring any goods up as `
            + `their own sale.`);
        }
        if (lost.length) {
          toast.error(`${lost.length === 1 ? "A bag" : `${lost.length} bags`} `
            + "could not be opened, so nothing has been added to "
            + `${lost.length === 1 ? "it" : "them"}. Find `
            + `${lost.length === 1 ? "it" : "them"} in Awaiting payment.`);
        }
        setBags(good);
        // HOW THEY SAID THEY WOULD PAY, ALREADY CHOSEN. The dispenser asked
        // at Finish and the answer travels on the sale, so a cashier about to
        // take the money is not asked the same question a second time. Only
        // the three this till can actually take: an account, a lay-by or a
        // scheme leaves the method exactly where it was, because the till has
        // no option for them and guessing cash would be a wrong default on
        // the one sale where it matters.
        //
        // TAKEN FROM THE FIRST BAG WHERE THEY AGREE, and from none of them
        // where they do not. Three bags that were promised cash, cash and
        // card are not a question this screen can answer by picking one, and
        // pre-choosing a method the customer did not agree to is worse than
        // asking.
        const saids = good
          .map((b) => (b.agreed_payment || "").trim().toLowerCase())
          .filter(Boolean);
        const asMethod: Record<string, string> = {
          cash: "cash", card: "card", swipe: "card",
          mobile: "mobile_money", mobile_money: "mobile_money",
          ecocash: "mobile_money",
        };
        const wanted = [...new Set(saids.map((x) => asMethod[x]).filter(Boolean))];
        if (wanted.length === 1) setPayMethod(wanted[0]);
        window.setTimeout(() => scanRef.current?.focus(), 60);
      });
    return () => { stale = true; };
  }, [addKey]);

  /** Put another waiting bag on the till. They accumulate.
   *
   *  THE WAY IN, WHICH DID NOT EXIST. All of this - the bag on the counter,
   *  `addToWaitingBag` - had been here and was reachable only by somebody
   *  typing `?add=` into the address bar. A cashier with a shortfall to
   *  collect and a chocolate to ring up had no way to say so, and the two went
   *  through as two sales with two slips.
   *
   *  AND THEN IT HELD ONLY ONE, which is what was reported twice. First:
   *  "it doesn't allow me to do that. It actually ends the session." The fix
   *  for that asked before swapping, but only when the BASKET had goods at
   *  risk - so with an empty basket a second bag still replaced the first in
   *  silence, and it was reported again: "it seems like the first rx in the
   *  table is replace by the second one even though the user may intent to
   *  add them all, why is that, we need flexibility".
   *
   *  A confirmation was the wrong answer to the first report. The right one is
   *  that there was nothing to confirm: the counter holds as many bags as the
   *  customer is carrying, each a row with its own figure and its own remove,
   *  and one payment settles them. "in most cases if the cashier is putting
   *  all those items together, 3 rx bags and OTC items like chocolate, it
   *  means the person thats paying is the same".
   *
   *  WHICH BILL A SCANNED CHOCOLATE JOINS - the objection to this when it was
   *  one bag - is answered rather than guessed: the FIRST bag on the counter,
   *  which is the row the cashier put there first and can see. See
   *  `billSeveralBags`.
   *
   *  It goes through the URL rather than straight to `setBags` so that the one
   *  effect that loads them stays the only thing that does - it is what
   *  refuses a bag already settled, and a second path in would be a second
   *  place for that check to be forgotten. Not `replace`, so Back takes a bag
   *  off again rather than leaving the till.
   */
  async function startAdding(sale: Sale) {
    if (bags.some((b) => b.id === sale.id)) {
      // Already there. Said rather than ignored: a cashier who presses Add
      // twice on the same bag and sees nothing happen presses it again.
      toast.warn(`${sale.rx_number || sale.sale_number} is already on the `
        + "till.");
      return;
    }
    const next = new URLSearchParams(params);
    next.set("add", [...addIds, sale.id].join(","));
    setParams(next);
  }

  /** One bag on the counter, read again from the server.
   *
   *  Used after something changes a bag that is already on the till - a
   *  rounding, today. It replaces that row and leaves the others alone, and
   *  it deliberately does NOT go through the `?add=` effect: that one also
   *  chooses the tab, so re-running it to refresh a figure would move
   *  somebody off the screen they were working on.
   *
   *  A failure is silent HERE and loud elsewhere: whatever made the change
   *  has already said whether it worked, and a second complaint about the
   *  same event teaches a counter to dismiss them. The row keeps the figure
   *  it had, which is the figure the server still holds.
   */
  async function refreshBag(id: number) {
    try {
      const fresh = await api.get<Sale>(`/api/pos/sales/${id}`);
      setBags((all) => all.map((b) => (b.id === id ? fresh : b)));
    } catch { /* see above */ }
  }

  /** Several bags onto the counter at once, from the ticks.
   *
   *  THE ACTION THAT WAS MISSING, and it was the obvious one:
   *
   *      "i dont see the add action button in the mutliselected's action
   *       buttons, why is that, i think we should be able to take multile
   *       items and go with them to the till where i can add more otc items
   *       or more rx if i want to and then bill if i want to"
   *
   *  Two things built hours apart that never met. The ticks could settle bags
   *  where they stood, and the till could hold any number of them - so the
   *  one route between the two, which is the one a cashier actually wants,
   *  did not exist.
   *
   *  THE SAME WAY IN AS ONE BAG: the address. `startAdding` goes through the
   *  URL so that the single effect which loads bags stays the only thing that
   *  does - it is what refuses a bag already settled - and this has to obey
   *  the same rule or there are two places for that check to be forgotten.
   *  Already-there ids are dropped rather than refused: ticking a bag that is
   *  on the counter and pressing this is not a mistake worth a sentence.
   */
  function startAddingMany(chosen: Sale[]) {
    const fresh = chosen.map((s) => s.id).filter((id) => !addIds.includes(id));
    if (!fresh.length) {
      toast.warn(chosen.length === 1
        ? "That bag is already on the till."
        : "Those bags are already on the till.");
      return;
    }
    const next = new URLSearchParams(params);
    next.set("add", [...addIds, ...fresh].join(","));
    setParams(next);
  }

  /** Take one bag back off the counter.
   *
   *  THE ROW'S OWN BUTTON, which it did not have. The bag row ended in an
   *  empty cell where every other row carries a remove, so the only way off
   *  the till was the green bar above the table - which is why that bar
   *  existed at all ("what it carries is the one thing a row cannot: the way
   *  out"). A row that can remove itself is the way out, and the bar then has
   *  nothing left to say that the table does not.
   *
   *  Nothing is written. The bag goes back to Awaiting payment exactly as it
   *  was, because it never left: putting it on the till only ever added its
   *  id to the address. */
  function dropBag(id: number) {
    const left = addIds.filter((n) => n !== id);
    const next = new URLSearchParams(params);
    if (left.length) next.set("add", left.join(","));
    else next.delete("add");
    setParams(next, { replace: true });
  }

  /* TYPE ANYWHERE ON THE TILL, AND THE SEARCH TAKES IT.
     Asked for from the counter, against the dispensary, where a row in the
     table takes typing and the search starts on its own: "we also need it in
     the till table rows too".

     The till's basket rows are not fields, so a cashier who clicked one - to
     read a line, to fix a quantity, to see what the customer is pointing at -
     left the keyboard pointing at nothing. The next pack over the scanner
     typed its barcode into the void, and the only sign was that nothing
     happened.

     It stands aside for everything that has its own claim on a key: anything
     being typed into, any button or link where Space and Enter mean press,
     any dialog that is open, and every combination with Ctrl, Alt or Meta,
     which belong to the application and the browser. What is left is a bare
     character typed at a screen with nothing listening - which at a till
     always means the search box. */
  useEffect(() => {
    if (tab !== "till") return undefined;
    function toTheBox(e: KeyboardEvent) {
      if (e.ctrlKey || e.metaKey || e.altKey || e.key.length !== 1) return;
      const from = e.target as HTMLElement | null;
      if (from?.closest?.(
        "input, textarea, select, button, a, [role=button], [contenteditable]")) return;
      // A dialog is a conversation of its own, and the box is behind it.
      if (document.querySelector(".modal-backdrop")) return;
      const box = scanRef.current;
      if (!box || box === document.activeElement) return;
      e.preventDefault();
      box.focus();
      // The character that started it is kept. Focusing and letting the key
      // fall where it may loses the first letter of every word typed this
      // way, which reads as the box dropping keystrokes.
      setScan((was) => was + e.key);
    }
    window.addEventListener("keydown", toTheBox);
    return () => window.removeEventListener("keydown", toTheBox);
  }, [tab]);

  /** Stop adding, and leave the bag exactly as it was. */
  /** Clear the whole counter of bags. Kept for the hotkey and the reset
   *  paths; the row's own remove is `dropBag` above. */
  function stopAdding() {
    setBags([]);
    const next = new URLSearchParams(params);
    next.delete("add");
    setParams(next, { replace: true });
  }

  /** The same, and the dispensary's own `?settle=` with it.
   *
   *  A bag that arrived from the dispensary and was then put on the till
   *  carries both: `settle` from the handover link, `add` from the press.
   *  Dropping only one left a settled sale named in the address, so a reload
   *  reopened it and the pending tab flagged a row that was no longer there.
   */
  function stopBilling() {
    setBags([]);
    const next = new URLSearchParams(params);
    next.delete("add");
    next.delete("settle");
    setParams(next, { replace: true });
  }

  /** SEVERAL bags and whatever else is on the counter, one payment.
   *
   *  "in most cases if the cashier is putting all those items together, 3 rx
   *   bags and OTC items like chocolate, it means the person thats paying is
   *   the same, so they are all in one sale"
   *
   *  WHAT CANNOT BE DONE, SAID FIRST. They cannot be ONE `Sale` row. Each bag
   *  already IS an invoice, raised at the dispensary, with its own claim that
   *  a funder has priced and in some cases already answered. Merging three
   *  into one means voiding two and re-raising their claims, which breaks the
   *  link between a claim number and the medicine it paid for - the one thread
   *  the whole claiming side is strung on. So the records stay separate and
   *  everything a person at the counter experiences is one transaction: one
   *  basket, one figure, one payment, one lot of change.
   *
   *  THE GOODS GO ONTO THE FIRST BAG, which is what this already did when
   *  there was only ever one. Not a new sale of their own, because that is an
   *  extra invoice and an extra slip for a chocolate; and not spread about,
   *  because which bag a chocolate belongs to is not a question with an
   *  answer. The first row is the one the cashier put there first and can see.
   *
   *  THE CHANGE IS COUNTED ONCE, ON THE LAST SETTLEMENT. Every bag before it
   *  is settled at exactly what it owes, so it gives no change; the last one
   *  carries whatever the customer actually handed over, less the others. Its
   *  change is then `tendered - the whole figure`, which is the money going
   *  back across the counter, and it appears on one slip instead of being
   *  divided into three fictions.
   *
   *  IT STOPS AT THE FIRST REFUSAL, unlike the bulk bar on Awaiting payment,
   *  and the difference is the change. There, nothing is handed back and
   *  attempting all nine tells the operator the most. Here, carrying on after
   *  a refusal would mean reaching the last bag and handing over change for a
   *  payment that did not all happen. So it stops, says which bags were paid
   *  for, and says that no change has been given - the rest are still in
   *  Awaiting payment to be taken one at a time.
   *
   *  CARD AND SPLIT ARE REFUSED FOR MORE THAN ONE BAG, deliberately, and this
   *  is a limit rather than an oversight. A card payment is authorised per
   *  sale and the card reconciliation matches a bank statement line to a sale
   *  by its auth code: one swipe against three sales is one statement line
   *  that reconciles to nothing, and three swipes is worse at the counter than
   *  settling them one at a time. Said in words, before anything moves.
   *
   *  EVERYTHING IS READ OFF THE SCREEN BEFORE ANYTHING MOVES, for the reason
   *  `ringItUp` gives: the counter clears on the keystroke, and reading `cart`
   *  or `payMethod` after an await would bill this customer for whatever is on
   *  the screen by then.
   */
  async function billSeveralBags(onCounter: Sale[]) {
    const pack = packProblem();
    if (pack) { toast.warn(pack); return; }
    if (splitMode || payMethod === "card") {
      toast.warn(`${onCounter.length} bags cannot be settled on a card or a `
        + "split in one press: a card is authorised per invoice and the bank "
        + "statement is matched to it by the authorisation code. Take them "
        + "one at a time, or pay in cash or mobile money.");
      return;
    }
    const was = {
      lines: cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity,
                                price_override_id: l.priceOverrideId ?? null })),
      packExpiries: Object.fromEntries(
        packNeeded.filter((l) => packExpiry[l.product_id])
          .map((l) => [l.product_id, packExpiry[l.product_id]])),
      method: payMethod,
      account,
      tendered: Number(tendered) || 0,
      wallet, walletCurrency,
      bags: [...onCounter],
    };
    setBusy(true);

    // 1. THE GOODS, onto the first bag, where there are any.
    let head = was.bags[0];
    try {
      if (was.lines.length > 0) {
        head = await api.post<Sale>(`/api/pos/sales/${head.id}/items`, {
          items: was.lines,
          pack_expiries: was.packExpiries,
        });
      }
    } catch (e: any) {
      // Nothing has moved and no money has been taken.
      toast.error(errorText(e, `Nothing was added to ${head.sale_number}. `
        + "What is on the counter is still here, and no money was taken."));
      setBusy(false);
      return;
    }

    // What each one is owed, read AFTER the goods went on so the first bag's
    // figure includes them.
    const order = [head, ...was.bags.slice(1)];
    const owedEach = order.map((b) => round2(patientOwesOn(b)));
    const wholeFigure = round2(owedEach.reduce((n, x) => n + x, 0));

    // ONE REFERENCE FOR ONE TRANSFER. Asked once, for the whole figure,
    // because that is what the customer actually sent - asking per bag would
    // be three prompts for one EcoCash payment.
    let wallets = "";
    if (was.method === "mobile_money") {
      wallets = await resolveMobileTender(wholeFigure, order
        .map((b) => b.rx_number || b.sale_number).join(", "));
    }

    const paidFor: string[] = [];
    let last: Sale | null = null;
    for (let i = 0; i < order.length; i += 1) {
      const bag = order[i];
      const mine = owedEach[i];
      const isLast = i === order.length - 1;
      // The last one carries what was handed over, less what the others took,
      // so its change is the change for the whole counter.
      const walletCcy = was.walletCurrency || (currencyState?.base ?? "");
      const tenderedHere = isLast
        ? round2(Math.max(mine, (was.tendered || wholeFigure)
                                - round2(wholeFigure - mine)))
        : mine;
      try {
        const paid = await api.post<Sale>(`/api/pos/sales/${bag.id}/pay`, {
          payment_method: was.method,
          account_id: was.account?.id ?? null,
          amount_tendered: was.method === "cash" ? tenderedHere : 0,
          ...(was.method === "mobile_money" ? {
            tenders: [{ method: "mobile_money", wallet: was.wallet,
                        currency_code: walletCcy,
                        // Converted, not relabelled - see `inCurrency`. The
                        // wallet charges in ITS currency; sending the base
                        // figure under a ZiG label had the server divide it
                        // by the rate and call the sale short.
                        amount: inCurrency(mine, walletCcy),
                        reference: wallets }],
          } : {}),
        });
        paidFor.push(bag.rx_number || bag.sale_number);
        last = paid;
        printPaidReceipt(paid);
        tillCalls.forget(bag.id);
      } catch (e: any) {
        // STOPPED, AND SAID EXACTLY WHERE. The ones already settled have had
        // their money taken; no change has gone back, because the change only
        // ever rides on the last one and the last one has not happened.
        toast.error(errorText(e,
          `${bag.rx_number || bag.sale_number} was not settled.`)
          + (paidFor.length
            ? ` ${paidFor.join(", ")} ${paidFor.length === 1 ? "was" : "were"} `
              + "paid for. NO CHANGE HAS BEEN GIVEN - take what is left from "
              + "Awaiting payment, one at a time."
            : " Nothing was paid for and no money was taken."));
        setBusy(false);
        loadPending();
        return;
      }
    }

    if (last) setReceipt(last);
    clearTheCounter();
    stopBilling();
    const change = last ? Number(last.change_due) || 0 : 0;
    toast.ok(`${money(wholeFigure)} taken for ${paidFor.length} bag`
      + `${paidFor.length === 1 ? "" : "s"}`
      + (change > 0.005 ? `. ${money(change)} change.` : ".")
      + ` ${paidFor.join(", ")}`);
    setBusy(false);
    loadPending();
    if (tab === "history") loadHistory();
  }

  /** The goods onto the bag, the money into the drawer, one press.
   *
   *  ONE RECEIPT, BECAUSE THERE IS ONE CUSTOMER. A patient collecting a script
   *  with a shortfall and a toothbrush in their hand is one person in one
   *  queue; rung up separately they are two sales, two receipts, and on a card
   *  two bank charges the pharmacy carries.
   *
   *  The claim is not touched - the funder was asked about the medicine and is
   *  not asked about the toothbrush - so the whole of what is added is the
   *  patient's. The server does that arithmetic; see `add_to_sale`.
   *
   *  IT USED TO STOP HALF WAY AND OPEN A DIALOG. The goods went on, a settle
   *  form came up, and the cashier met the real figure for the first time
   *  there - after the press, on a number they had never tendered against.
   *  Asked for from the counter: "when done she can put the tendered bill,
   *  see change and execute, i thought thats what we were going to do". So the
   *  money is taken here, with the method and the tender the payment panel is
   *  already holding, and the receipt prints itself. Nothing opens.
   *
   *  THE ORDER IS NOT INTERCHANGEABLE. Goods first, money second. A payment
   *  taken before the chocolate went on would settle the bag at the old
   *  figure and leave the chocolate unbilled or on a sale of its own, which is
   *  the two-receipt outcome this path exists to remove. Goods on and the
   *  payment then refused leaves the bag waiting, with the chocolate on it, at
   *  the right figure, on the list it has always been collectable from - and
   *  the message says exactly that, because a cashier told only "payment
   *  failed" scans the basket again onto a bag that already has it. One of
   *  those is recoverable at a counter with a queue; the other is not.
   *
   *  EVERYTHING IS READ OFF THE SCREEN BEFORE ANYTHING MOVES, for the reason
   *  `ringItUp` gives: the counter clears on the keystroke, and reading `cart`
   *  or `payMethod` after the await would bill this customer for whatever is
   *  on the screen by then.
   */
  async function billTheWholeBag(bag: Sale) {
    const pack = packProblem();
    if (pack) {
      toast.warn(pack);
      return;
    }
    const was = {
      lines: cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity,
                                price_override_id: l.priceOverrideId ?? null })),
      packExpiries: Object.fromEntries(
        packNeeded.filter((l) => packExpiry[l.product_id])
          .map((l) => [l.product_id, packExpiry[l.product_id]])),
      method: payMethod,
      account,
      tendered: Number(tendered) || 0,
      splitMode, tenderLines, changeCurrency, card, wallet, walletCurrency,
    };
    setBusy(true);
    let grown = bag;
    try {
      // 1. THE GOODS, where there are any. A cashier settling a bag with
      //    nothing else on the counter is the commonest case of all, and
      //    posting an empty basket to say so is a round trip for nothing.
      if (was.lines.length > 0) {
        grown = await api.post<Sale>(`/api/pos/sales/${bag.id}/items`, {
          items: was.lines,
          pack_expiries: was.packExpiries,
        });
      }
    } catch (e: any) {
      // Nothing has moved. The basket is left exactly as it was, so it can be
      // tried again, and no money has been taken.
      toast.error(errorText(e, `Nothing was added to ${bag.sale_number}. `
        + "What is on the counter is still here, and no money was taken."));
      setBusy(false);
      return;
    }
    const added = Math.max(0, round2((grown.total || 0) - (bag.total || 0)));
    const owed = round2(patientOwesOn(grown));
    try {
      // 2. THE MONEY, with the panel's own method and tender. The mappings
      //    are `ringItUp`'s, because a ZiG swipe and an EcoCash transfer have
      //    to reconcile the same way whichever screen took them.
      const cardTender = !was.splitMode && was.method === "card"
        ? await resolveCardTender(owed, grown.sale_number)
        : {};
      const grownCcy = was.walletCurrency || (currencyState?.base ?? "");
      // Converted, not relabelled - see `inCurrency`. Both figures: the
      // tender the server banks AND the amount pushed to the handset, which
      // must ask the customer for what the screen said it would.
      const grownCharge = inCurrency(owed, grownCcy);
      const mobileTenders = !was.splitMode && was.method === "mobile_money"
        ? [{ method: "mobile_money", wallet: was.wallet,
             currency_code: grownCcy,
             amount: grownCharge,
             reference: await resolveMobileTender(grownCharge,
                                                  grown.sale_number) }]
        : null;
      const base = currencyState?.base ?? "";
      const cardCcy = (was.card.currency || "").toUpperCase();
      const cardTenders = !was.splitMode && was.method === "card"
                          && cardCcy && cardCcy !== base.toUpperCase()
        ? [{ method: "card", currency_code: cardCcy,
             // Converted, not relabelled. See `inCurrency`.
             amount: inCurrency(owed, cardCcy),
             reference: [was.card.scheme, was.card.last4 && `..${was.card.last4}`,
                         was.card.auth].filter(Boolean).join(" ") }]
        : null;
      const paid = await api.post<Sale>(`/api/pos/sales/${grown.id}/pay`, {
        payment_method: was.method,
        // Who is billed, on the path that grows a bag before settling it.
        // The other path says it when the sale is created; this one has to
        // say it here or an account sale taken this way is owed by nobody.
        account_id: was.account?.id ?? null,
        // The figure the cashier actually typed, so the change on the slip is
        // the change they counted out. Nought on anything but cash: a card
        // tender has no "tendered".
        amount_tendered: !was.splitMode && was.method === "cash"
          ? (was.tendered || owed) : 0,
        ...(mobileTenders ? { tenders: mobileTenders } : {}),
        ...(cardTenders ? { tenders: cardTenders } : {}),
        ...(was.splitMode ? {
          tenders: was.tenderLines
            .filter((l) => Number(l.amount) > 0)
            .map((l) => ({
              method: l.method,
              currency_code: l.currency_code,
              amount: Number(l.amount),
              reference: [l.wallet, l.phone, l.scheme,
                          l.last4 && `..${l.last4}`, l.auth]
                .filter(Boolean).join(" "),
            })),
          change_currency: was.changeCurrency,
        } : {}),
        ...cardTender,
      });
      setReceipt(paid);
      printPaidReceipt(paid);
      clearTheCounter();
      stopBilling();
      // Settled, so the counter is not called about it again.
      tillCalls.forget(bag.id);
      // THE CHANGE, ON THE SUCCESS LINE, with the cashier's hand still in the
      // drawer - the same sentence the till's own sales get.
      const change = Number(paid.change_due) || 0;
      const what = added > 0.005
        ? `${money(added)} of shop goods on ${grown.sale_number}. ` : "";
      toast.ok(change > 0.005
        ? `${what}${money(owed)} taken, ${money(change)} change. `
          + "Receipt printing."
        : `${what}${money(owed)} taken. ${grown.sale_number} is settled.`);
      loadPending();
      if (tab === "history") loadHistory();
    } catch (e: any) {
      toast.error(errorText(e, added > 0.005
        ? `${money(added)} is on ${grown.sale_number} and no money was taken. `
          + `It is waiting for ${money(owed)} in Awaiting payment - do not `
          + "scan those goods again."
        : `${grown.sale_number} was not settled. It is still awaiting payment.`));
      clearTheCounter();
      stopBilling();
      loadPending();
    } finally {
      setBusy(false);
    }
  }

  /** Does this look like a script number rather than a medicine?
   *
   *  `RX` and then digits. Read rather than asked of the server on every
   *  keystroke: the till's box is a product search and firing a second lookup
   *  for "parac" against the sales table would be two round trips a character
   *  to answer a question nobody asked.
   *
   *  Deliberately a shape and not a length. Numbers issued by `next_number` are
   *  RX + yymm + five digits, but the portal writes DR-prefixed ones and older
   *  data carries shorter ones, so anything beginning RX with digits after it
   *  is offered and the server decides whether it exists.
   */

  useEffect(() => {
    // AN ANSWER TO A QUESTION NOBODY IS ASKING ANY MORE IS THROWN AWAY.
    //
    // This is the residue a cashier reported: type a few letters, leave the
    // box without picking anything, come back and clear it, and the list of
    // medicines comes back by itself and stays. Clearing sets the results to
    // nothing straight away - but the lookup for the letters that were in the
    // box is still on its way, and when it lands it puts its own answer in,
    // after the clearing. The slower the connection, the more often it
    // happens, which is why it was intermittent.
    //
    // `stale` closes over this run of the effect. React runs the cleanup
    // before the next run, so every keystroke and the clearing itself retire
    // the answer to the keystroke before. The same guard the patient lookup
    // has had; this box never got it.
    let stale = false;
    // A script typed in full, rather than scanned. Offered as soon as it is
    // recognisable, so somebody reading the number off a label gets the bag
    // without having to know that the pending tab is where scripts live.
    //
    // BOTH LOOKUPS RUN. THE SCRIPT BRANCH USED TO SUPPRESS THE MEDICINES, and
    // that was fine only while the test was `^rx\d{3,}$`. Widening it to any
    // short lettered prefix made it catch what a cashier types to find a
    // MEDICINE: AMOX500, ORS200, VIT1000, BP200 are all four letters or fewer
    // and three digits, so the catalogue search was skipped and the box
    // answered "nothing" about a pack on the shelf behind them.
    //
    // There is no version of this that guesses right. "ORS200" is honestly
    // both shapes, and a box that picks one and hides the other is wrong
    // silently - which is the expensive way to be wrong at a counter. So
    // neither is hidden: the scripts show, the medicines show under them, and
    // whoever is holding the thing can see which it is. Two lookups on a
    // keystroke is two round trips; a pack nobody can find is a lost sale.
    if (looksLikeAPaperNumber(scan)) {
      api.get<Sale[]>("/api/pos/sales?status=pending,part_paid&limit=6"
        + `&q=${encodeURIComponent(scan.trim())}`)
        .then((r) => { if (!stale) setScriptHits(r); })
        .catch(() => { if (!stale) setScriptHits([]); });
    } else {
      setScriptHits([]);
    }
    // And the warning goes with the question: "we could not read that" about
    // letters no longer in the box is the same residue in words.
    if (scan.length < 2) { setResults([]); setScanFailed(false); return; }
    // Only what a till may lawfully sell. This searched the whole catalogue,
    // so a cashier could find a prescription medicine, basket it and be
    // refused at the end, or before the server learned to refuse it, not be
    // refused at all. The sale is guarded server-side either way; this is what
    // keeps the medicine out of the basket in the first place.
    api.get<Product[]>(
      `/api/products?q=${encodeURIComponent(scan)}&limit=8&counter_only=true`)
      // Unhandled before this, so a failed lookup at a till was a blank result
      // list: a cashier with a queue behind them reads that as "we do not
      // stock it" and sends the customer away.
      .then((r) => { if (!stale) { setResults(r); setScanFailed(false); } })
      .catch(() => { if (!stale) { setResults([]); setScanFailed(true); } });
    return () => { stale = true; };
  }, [scan]);

  // What they owe, looked up when they are linked.
  //
  // Shown, never enforced. A debt is not a clinical reason to refuse somebody
  // their medicine, and a till that blocks a sale over one turns a cashier
  // into a debt collector at the moment they are least able to be one. The
  // figure is put in front of them and the decision stays theirs.
  useEffect(() => {
    if (!patient) { setOwes(null); return; }
    let dropped = false;
    api.get<{ items: { balance: number; created_at: string }[]; total_owed: number }>(
      `/api/pos/owed?patient_id=${patient.id}`)
      .then((d) => {
        if (dropped) return;
        setOwesUnknown(false);
        setOwes(d.total_owed > 0.005
          ? { balance: d.total_owed,
              oldest: d.items[0]?.created_at ?? "" }
          : null);
      })
      /* NULL IS WHAT "OWES NOTHING" LOOKS LIKE HERE.
       *
       * So a lookup that failed served the next customer as though their
       * account were clear. At a till, on the one screen where somebody is
       * about to be handed medicine and asked for money, that is the wrong
       * answer in the expensive direction: the balance goes unmentioned and
       * unpaid, and nobody finds out until the debtors' list is worked.
       *
       * It does not block the sale. A lookup being down must not stop a
       * pharmacy serving, and the cashier can see the account on the patient's
       * own record. It says that it does not know. */
      .catch(() => { if (!dropped) { setOwes(null); setOwesUnknown(true); } });
    return () => { dropped = true; };
  }, [patient]);

  /** A scan came back resolved. Warnings are already on screen as toasts. */
  /** A code that arrived from a phone rather than from the box in this page.
   *
   *  The phone sends a string; everything below here wants a resolved scan.
   *  So it is resolved the same way the scan box resolves one, through the
   *  same endpoint with the same context, and handed to the same function —
   *  which is why nothing downstream needs to know a phone was involved.
   */
  async function fromPhone(code: string, source?: string) {
    setScan("");
    try {
      const result = await api.post<ScanResult>(
        "/api/scan", { code, context: "pos", source });
      onScanned(result);
    } catch (e) {
      // Said out loud. A scan that vanishes is the complaint this whole
      // feature exists to answer.
      toast.error(errorText(e, "That scan could not be read."));
    }
  }

  function onScanned(result: ScanResult) {
    // A SCRIPT, NOT A PRODUCT.
    //
    // `/api/scan` has always answered with `kind: "prescription"` when the code
    // is an rx number, and the dispensary has always acted on it. The till
    // never looked: a script barcode came back found, with no product and no
    // suggestions, fell through the branch below and returned in silence. So
    // scanning the label stapled to the bag — the one thing a cashier is
    // holding — did nothing at all, and said nothing about doing nothing.
    if (result.found && result.kind === "prescription" && result.prescription) {
      void billScript(result.prescription.rx_number);
      return;
    }
    if (!result.found || !result.product) {
      // Exactly one candidate is not a guess, it is the answer.
      if (result.suggestions.length === 1) {
        fetchProduct(result.suggestions[0].id)
          .then(addToCart)
          // A scan that vanishes is the complaint this feature exists to
          // answer, and this branch was the one place it could still vanish:
          // the code resolved, the product did not load, nothing was said and
          // nothing reached the basket.
          .catch(() => toast.error(
            "That code was recognised but the product could not be loaded. "
            + "Nothing was added. Scan it again."));
      } else {
        // AND THE OTHER BRANCH, WHICH WAS SILENT FROM A PHONE.
        //
        // The scan bar draws its own panel for a code it could not place, so
        // a wedge, the camera and a typed code all said something. A paired
        // phone does not go through the bar: it arrives at `fromPhone` and
        // ends here, and with no suggestions, or several, this returned
        // without a word. The cashier held a pack at a counter, the phone
        // beeped, and the till did nothing visible at all.
        //
        // Said, and no more than said. A cashier mid-sale is not the person
        // who teaches the catalogue or invents a product, which is why the
        // two doors on the stock screen are not here.
        toast.error(result.message
          || "That code is not one this pharmacy stocks. Nothing was added.");
      }
      return;
    }
    // The scan carries what the product page carries; the extra fields the cart
    // never reads are left off rather than fetched again for nothing.
    addToCart(result.product as unknown as Product, result.quantity_multiplier);
  }

  /** Settle a line the till added from its own catalogue, once the server
   *  has answered.
   *
   *  A scan against the hosted API takes over two seconds, so the basket
   *  cannot wait for it: the line goes in on the beep from the catalogue the
   *  browser already syncs. This is the other half of that bargain. Usually
   *  the server agrees and the only thing to settle is a pack size the
   *  catalogue could not know, because alternate barcodes — the outer carton
   *  that means a case of twelve — are not cached. Where it disagrees the
   *  line is taken out again and the right one put in, which is the whole
   *  reason an optimistic line has to be reversible.
   */
  function onCorrected({ was, applied, result, agreed }: {
    was: number; applied: number; result: ScanResult; agreed: boolean;
  }) {
    const real = Math.max(1, result.quantity_multiplier || 1);
    if (agreed) {
      if (real === applied) return;              // nothing to settle
      setCart((prev) => prev.map((l) => (l.product.id === was
        ? { ...l, quantity: l.quantity - applied + real } : l)));
      return;
    }
    // Wrong product, or no product. Remove exactly what was added: the line
    // if this scan put it there, a unit if it was already in the basket.
    setCart((prev) => prev.flatMap((l) => {
      if (l.product.id !== was) return [l];
      const left = l.quantity - applied;
      return left > 0 ? [{ ...l, quantity: left }] : [];
    }));
    if (result.found && result.product) {
      addToCart(result.product as unknown as Product, real);
    }
  }

  /** Where the cursor goes after a line is added.
   *
   *  "scan" is the default and means STAY IN THE BOX, because the next thing
   *  to happen is another barcode and a scanner types wherever the focus is.
   *  "hand" means the cashier chose this row with their fingers, so the next
   *  thing is how many of them - and that is the field that gets the cursor.
   */
  function addToCart(p: Product, units = 1, how: "scan" | "hand" = "scan") {
    // An outer carton scans as one code and means a case. `quantity_multiplier`
    // is where that pack size arrives.
    const step = Math.max(1, units);
    // SAID ON THE BEEP, NOT AT THE PAYMENT BUTTON.
    //
    // The panel beside the money says this too, and in time - but only to
    // somebody who looks down there before pressing the button. The moment
    // this costs a cashier nothing is this one: the pack is still in their
    // hand, no customer is mid-payment, and the queue has not formed. Four
    // baskets were rung up at Chinamano on the morning of going live and
    // declined at the payment button, which is the most expensive place in
    // the shop to learn a number is wrong.
    //
    // Not a block. The figure is what is in doubt, not the sale - the stock
    // is frequently on the shelf in front of them - and the correction lives
    // in the panel beside the money.
    if (p.category !== "airtime") {
      const already = cart.find((l) => l.product.id === p.id)?.quantity ?? 0;
      if (already + step > onShelf(p)) {
        toast.warn(`${p.name}: ${shelfSays(p)}. Put the count right from the `
          + "basket before taking the money, or the sale will be declined.");
      }
    }
    setCart((prev) => {
      const existing = prev.find((l) => l.product.id === p.id);
      if (existing) return prev.map((l) => (l.product.id === p.id ? { ...l, quantity: l.quantity + step } : l));
      return [...prev, { product: p, quantity: step }];
    });
    setScan("");
    setResults([]);
    if (how === "hand") {
      // The line is not on the screen yet - setCart has only just been
      // called - so this waits a tick for React to draw it.
      const id = p.id;
      window.setTimeout(() => {
        const box = document.getElementById(`till-qty-${id}`);
        if (box) (box as HTMLInputElement).focus();
        else scanRef.current?.focus();
      }, 40);
      return;
    }
    scanRef.current?.focus();
  }

  /* ----------------------------------------------------------------------
     EVERYTHING UNDER THE BOX IS ONE LIST.

     The till answers a typed phrase with two kinds of row - scripts waiting
     to be paid for, and products to ring up - drawn one after the other.
     They look like one list to the person reading them, so they are one list
     to the arrows: scripts first, because that is the order they are drawn
     in, and Enter takes whichever row the cursor is on.

     Two lists with two cursors would mean a down arrow that stops dead
     halfway down something that looks continuous, which is worse than no
     arrows at all.
  ---------------------------------------------------------------------- */
  type TillOffer =
    | { kind: "script"; sale: Sale }
    | { kind: "product"; product: Product };
  const offers: TillOffer[] = useMemo(() => [
    ...scriptHits.map((s) => ({ kind: "script" as const, sale: s })),
    ...results.map((p) => ({ kind: "product" as const, product: p })),
  ], [scriptHits, results]);

  const tillList = useLaneList(offers, (offer: TillOffer) => {
    if (offer.kind === "script") {
      setSettling({ sale: offer.sale, method: "" });
      setScan("");
      return;
    }
    addToCart(offer.product, 1, "hand");
  });

  /** How many dispensable units one of these is sold as. 1 means the pack is
   *  the unit, which is most of an OTC shelf. */
  function perPack(p: Product): number {
    return Math.max(1, Number(p.units_per_pack ?? 1));
  }

  /** Loose dispensable units this branch holds. `here` is the branch figure
   *  the search worked out; `quantity_on_hand` is the whole group and a
   *  different question, so it is only the fallback. Airtime has no shelf. */
  function unitsHere(p: Product): number {
    return Number(p.here ?? p.quantity_on_hand ?? 0);
  }

  /** WHAT THIS TILL CAN SELL, COUNTED IN THE THING IT SELLS.
   *
   *  THE TWO UNITS THAT SHUT A LIVE COUNTER FOR A MORNING. The till rings up
   *  PACKS at the pack price and the server consumes stock with in_packs, so
   *  every basket quantity is multiplied by units_per_pack before a batch is
   *  looked at. The shelf figure is in loose dispensable units. This function
   *  used to return that unit figure, and it was compared straight against a
   *  basket quantity in packs - so a basket of 1 passed every check on this
   *  screen and was then declined by the server with a number that looked
   *  like plenty. Prednisolone 5mg at Chinamano holds 969 tablets of a pack
   *  of 1000: the true answer to "how many can I sell" is none, and this
   *  screen said 969. Ninety-one lines on that one shelf read the same way.
   *
   *  Whole packs only, because half a pack is not something a till can hand
   *  over, and the loose remainder is said in words by `shelfSays` rather
   *  than rounded away silently. */
  function onShelf(p: Product): number {
    return Math.floor(unitsHere(p) / perPack(p));
  }

  /** The shelf figure as a sentence, in the unit being sold, with the loose
   *  remainder named. Never a bare number that means two different things,
   *  and never a dash: where there is nothing to sell it says so in words and
   *  says what IS there, because that is the difference between "reorder it"
   *  and "those are the loose ones from dispensing". */
  function shelfSays(p: Product): string {
    const per = perPack(p);
    const units = unitsHere(p);
    const packs = onShelf(p);
    if (per === 1) {
      return units > 0 ? `${units} on file` : "none on file";
    }
    if (packs === 0) {
      return units > 0
        ? `none sellable on file, ${units} loose of a pack of ${per}`
        : "none on file";
    }
    const loose = units - packs * per;
    return loose > 0
      ? `${packs} on file, and ${loose} loose of a pack of ${per}`
      : `${packs} on file`;
  }

  /** The same fact in the width a search row has. The full sentence goes on
   *  the row's title, so the loose remainder is a hover away rather than
   *  gone. */
  function shelfShort(p: Product): string {
    const packs = onShelf(p);
    if (packs > 0) return String(packs);
    return unitsHere(p) > 0 ? "none sellable" : "none";
  }

  /** Basket lines the figure cannot cover, which is what the server will
   *  decline the whole sale over. Both sides are PACKS; see `onShelf`. */
  const shortOnShelf = cart.filter((l) => l.product.category !== "airtime"
    && l.quantity > onShelf(l.product));

  /** WHAT THE SCRIPT ITSELF COSTS, AS A LINE OF THIS BILL.
   *
   *  Asked for from the counter: "the payments and totals should be in
   *  aggregation of the rx and the products, not just the products".
   *
   *  A bag put on the till used to be named in a banner and then left out of
   *  every figure on the screen. The basket added up the chocolate, Due said
   *  the chocolate, the tendered box took change against the chocolate - and
   *  the script's own shortfall appeared for the first time in a dialog that
   *  opened AFTER the cashier had pressed the button. One customer is one
   *  bill, so the bag's outstanding is part of the total from the moment the
   *  bag is put on, and the tender and the change are worked out against the
   *  whole of it.
   *
   *  `patientOwesOn` and not `sale.total`: the scheme's share is not the
   *  patient's to hand over, and a bag part paid last week wants only what is
   *  left on it.
   */
  /* EVERY BAG ON THE COUNTER, ADDED UP. One bag's figure was `bagOwed` and
     is now the sum: the customer is paying once, so the one figure that
     matters is the one they hand over. Each bag is still settled at its own
     amount - see `billEverything`. */
  const bagOwed = round2(bags.reduce((n, b) => n + patientOwesOn(b), 0));
  /** The scanned goods alone.
   *
   *  Named, because two figures on this screen are called "the total" and
   *  they are not the same one: this is what went over the scanner, and
   *  `total` is what the customer pays. Only the camera feed, which says
   *  "Scanned items" above it, wants this one.
   */
  const scanned = cart.reduce((s, l) => s + lineEach(l) * l.quantity, 0);
  const total = round2(scanned + bagOwed);
  /** POINTS ARE NOT REDEEMED AGAINST A BAG THAT IS ALREADY WAITING.
   *
   *  The server redeems against the SALE's own patient (see `_settle_payment`:
   *  "Loyalty redemption requires a linked patient"), and the customer linked
   *  at this till need not be that person - a mother's script collected by her
   *  son, with his own card and his own points. Sending them would either be
   *  refused outright or take one person's points off another person's bill,
   *  so the screen does not count them while a bag is on, and the panel says
   *  so in words rather than making the field vanish.
   */
  const redeemValue = firstBag
    ? 0 : Math.min(Number(redeem) || 0, patient?.loyalty_points ?? 0);
  const payable = Math.max(0, total - redeemValue);

  const rateFor = (code: string) =>
    currencyState?.currencies.find((c) => c.code === code)?.rate ?? 0;

  /** The same money, counted in the currency the machine actually took.
   *
   *  THE FAULT THIS REMOVES, which is the one behind "it resolves as USD".
   *  A ZiG card payment sent the USD figure with a ZWG label tied to it:
   *  83.00 owed went down the wire as `{currency_code: "ZWG", amount: 83}`,
   *  the server converted that back at the rate and got about three dollars,
   *  found the sale eighty dollars short, and asked for a TENDERED AMOUNT and
   *  a part payment - on a card that had already been tapped. The currency
   *  control was added to the panel without the arithmetic behind it, so the
   *  only way past it was to leave the box blank, which records the sale in
   *  base currency: a ZiG swipe in the history and on the receipt as USD, and
   *  a cash-up that cannot see the ZiG column it belongs in.
   *
   *  `rate` is foreign units per base unit, the same direction as the
   *  server's `to_base` (amount / rate), so going out it multiplies.
   */
  const inCurrency = (baseAmount: number, code: string) => {
    const rate = rateFor(code);
    // Unreachable from the panel - `tenderProblem` refuses the press when a
    // currency has no rate - and left honest rather than clever: the base
    // figure in the base currency is the one thing that is never wrong.
    return rate ? round2(baseAmount * rate) : baseAmount;
  };

  // Each line is converted to base at its own rate; a line whose currency has
  // no rate on record contributes nothing rather than a wrong number. Through
  // the shared converter so the till and the modals cannot disagree about what
  // a ZiG line is worth.
  const world = currencyWorld(currencyState);
  const collectedInBase = round2(
    tenderLines.reduce((sum, line) => sum + inBase(line, world.rates, world.base), 0));
  const shortfall = Math.max(0, round2(payable - collectedInBase));
  const changeInBase = Math.max(0, round2(collectedInBase - payable));

  /* updateTender / addTender / removeTender used to live here. The shared
     Tenders component owns adding, removing and patching a line now, so three
     more copies of that logic in the one screen that already had the deepest
     version is exactly the duplication this change removes. */

  /** Card tender: drive the terminal when one is connected, otherwise use the
   *  slip detail the cashier keyed off a standalone machine. Either way the
   *  same fields land on the sale so it can be reconciled. */
  async function resolveCardTender(amount: number, reference: string) {
    if (agent?.terminal.ready) {
      setTerminalState("Waiting for the customer to tap or insert…");
      try {
        const res = await deviceAgent.takePayment(amount, reference);
        if (!res.approved) throw new Refused(res.message || "Card declined");
        setTerminalState("");
        return {
          card_auth_code: res.auth_code ?? "", card_reference: res.reference ?? "",
          card_last4: res.last4 ?? "", card_scheme: res.scheme ?? "",
          terminal_id: res.terminal_id ?? "", card_batch: res.batch ?? "",
        };
      } finally {
        setTerminalState("");
      }
    }
    return {
      card_auth_code: card.auth.trim(), card_reference: card.reference.trim(),
      card_last4: card.last4.trim(), card_scheme: card.scheme,
      terminal_id: card.terminal.trim(), card_batch: "",
    };
  }

  /** Mobile money is a push: send it, then wait for the customer to approve on
   *  their handset. Nothing is settled until the provider confirms. */
  async function resolveMobileTender(amount: number, reference: string) {
    // No gateway on this till: the customer paid on their handset and read the
    // code back, exactly as they do for a card slip off a standalone machine.
    //
    // This used to throw "No mobile money provider is configured on this till"
    // — after the screen had already asked for the confirmation code and
    // promised to keep it with the sale. The card path has always fallen back
    // to keyed slip detail; this one refused the sale outright, so a pharmacy
    // without an integration either rang wallet payments up as cash, which is a
    // hole nobody can close at cash-up, or could not sell at all.
    if (!agent?.mobile_money?.ready) {
      // THE CODE IS WANTED AND IS NOT A GATE.
      //
      // This refused the sale outright without it, which is not the standard
      // the till holds anywhere else: the wallet NUMBER is optional, and a
      // card slip's last four and authorisation code are both optional, for
      // the same reason - they are read off a handset or a slip after the
      // money has moved, with a queue waiting.
      //
      // What makes a wallet payment reconcilable at cash-up is WHICH WALLET,
      // and that is still required and still laid out on the screen. The
      // confirmation code narrows one line of a statement to one sale; its
      // absence costs somebody a minute in a fortnight. Refusing the sale
      // costs the sale, or - worse, and the reason this is being changed -
      // gets it rung up as cash, which is the hole nobody can close later.
      return walletReference.trim();
    }
    if (!mobilePhone.trim()) throw new Refused("Enter the customer's mobile number");
    setMobileState("Sending request to the customer's phone…");
    // The wallet the cashier chose, not a hardcoded one. Sending every payment
    // to EcoCash meant an Omari customer watched a prompt that never arrived.
    const started = await deviceAgent.initiateMobile(amount, mobilePhone.trim(), wallet, reference);
    if (!started.started || !started.poll_ref) {
      throw new Refused(started.message || "Could not start the mobile money request");
    }
    setMobileState(started.message ?? "Waiting for the customer to approve…");
    const result = await deviceAgent.awaitMobilePayment(started.poll_ref, {
      timeoutMs: (agent.mobile_money.timeout_seconds ?? 180) * 1000,
      onTick: (secs) => setMobileState(`Waiting for the customer to approve… ${secs}s`),
    });
    setMobileState("");
    if (result.state !== "paid") {
      throw new Refused(result.message || `Mobile money ${result.state}`);
    }
    return result.reference ?? "";
  }

  /** Lines the till can only sell from stock with no expiry recorded, and the
   *  date the cashier read off each pack.
   *
   *  A shop's opening count says how many boxes are on the shelf, never what is
   *  printed on them, so every batch it creates is undated — and undated stock
   *  cannot be sold, because First-Expiry-First-Out has no way to place it. The
   *  dispensary learned to ask the person holding the box; the till did not, and
   *  a pharmacy whose whole shelf had arrived that way could dispense a script
   *  and not sell a tube of cream.
   *
   *  Asked while the basket is being built rather than at Complete Sale, because
   *  the cashier is holding the box then and there is nobody waiting yet. The
   *  server writes the date onto the stock as the sale draws it, so the shelf
   *  dates itself one customer at a time and nobody is asked twice. */
  const [packNeeded, setPackNeeded] = useState<
    { product_id: number; name: string; needed_units: number;
      dated_units: number; undated_units: number }[]>([]);
  const [packExpiry, setPackExpiry] = useState<Record<number, string>>({});
  const basketKey = cart.map((l) => `${l.product.id}:${l.quantity}`).join(",");
  useEffect(() => {
    if (!cart.length) { setPackNeeded([]); return; }
    const t = window.setTimeout(() => {
      api.post<typeof packNeeded>("/api/pos/expiry-needed", {
        lines: cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity })),
      }).then(setPackNeeded).catch(() => setPackNeeded([]));
    }, 200);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [basketKey]);

  /** The first pack still needing a date, or one whose date has already gone. */
  function packProblem(): string {
    const today = new Date().toLocaleDateString("en-CA");
    const past = packNeeded.find((l) => packExpiry[l.product_id]
      && packExpiry[l.product_id] < today);
    if (past) return `That pack of ${past.name} has expired. Take another off the shelf.`;
    const missing = packNeeded.find((l) => !packExpiry[l.product_id]);
    if (missing) return `Enter the expiry printed on the pack of ${missing.name}.`;
    return "";
  }

  /** What is wrong with the cash on the counter, in words, or nothing.
   *
   *  WHY THIS IS ASKED BEFORE THE PRESS AND NOT AFTER IT.
   *
   *  A cashier who leaves this blank and bills the sale was told so by the
   *  server, which means she found out with the customer in front of her,
   *  after the press, in a sentence about amounts that reads as a refusal of
   *  the sale rather than a note about a field. The screen knew the whole
   *  time. It is the same reasoning as the pack expiry above: held back
   *  rather than sent to be refused.
   *
   *  A BLANK IS NOT NOTHING. Left empty the till sent the exact amount due,
   *  so the sale went through and the drawer recorded that precisely the
   *  right money was handed over - which is the one thing nobody knows. The
   *  till reading then reconciles against a figure the cashier never typed,
   *  and a drawer that is over or short by the change has no explanation in
   *  it anywhere. So it is asked for rather than assumed.
   *
   *  SHORT IS ALSO ASKED ABOUT, because the server refuses it outright on a
   *  new sale: taking twenty of fifty-seven is a part payment, which is a
   *  thing this product does - on a bag that is already waiting, not here.
   *  Saying so at the field is the difference between a cashier who knows
   *  what to do next and one reading an arithmetic error.
   */
  function tenderProblem(): string {
    if (splitMode || payable <= 0) return "";
    /* WHICH MONEY, ANSWERED BEFORE THE PRESS AND NOT AFTER THE TAP.
       Choosing a currency this till has no rate for used to reach the server,
       which refused the whole sale with "No exchange rate on record for ZWG"
       - by which time the customer had already tapped and the cashier had a
       refusal they could do nothing about. The rate is on this screen
       already, so the answer is too, and it names the way out. */
    if (payMethod === "card") {
      const code = (card.currency || "").toUpperCase();
      const home = (currencyState?.base ?? "").toUpperCase();
      if (code && code !== home && !rateFor(code)) {
        return `This till has no ${code} rate on file, so a ${code} card `
          + `payment cannot be converted and would not be counted in the `
          + `${code} column at cash-up. Put today's rate on file, or take `
          + `it in ${home}.`;
      }
      return "";
    }
    if (payMethod !== "cash") return "";
    if (tendered.trim() === "") {
      return "Enter what the customer handed over before billing this.";
    }
    const given = Number(tendered);
    if (!Number.isFinite(given) || given <= 0) {
      return "Enter what the customer handed over before billing this.";
    }
    if (given + 0.005 < payable) {
      return `That is ${money(payable - given)} short of ${money(payable)}. `
        // THE WAY OUT IS NOT THE SAME ONE IN BOTH MODES. There is nothing to
        // ring up when a bag is already on the till: it exists, it is on
        // Awaiting payment, and a part payment against it is authorised
        // there. Sending a cashier to "ring the sale up" would be sending
        // them to make a second sale, which is the thing this mode removes.
        + (firstBag
          ? "Take the full amount, or settle it from Awaiting payment, where "
            + "a part payment can be authorised."
          : "Take the full amount, or ring the sale up and take a part "
            + "payment off the bag it leaves waiting.");
    }
    return "";
  }

  /* Keys at the till.
   *
   * A cashier's hands are on the scanner and the keypad, not the mouse, and a
   * queue forms in the seconds spent reaching for one. These deliberately do
   * not reuse the dispensary's F-keys: F3 means "mark line as cash" on a
   * script, and a cashier who learns it means something else here will
   * eventually press it on the wrong screen.
   */
  const hotkeys: Hotkey[] = [
    {
      combo: "F2",
      label: "Back to the scanner",
      group: "Till",
      run: () => scanRef.current?.focus(),
    },
    {
      combo: "F12",
      label: "Take payment",
      group: "Till",
      // Refused rather than silently ignored when there is nothing to sell:
      // a disabled key that does nothing feels like a broken keyboard. A bag
      // on the till is something to sell, basket or no basket.
      disabled: cart.length === 0 && !bags.length,
      run: () => completeSale(),
    },
    {
      combo: "Escape",
      label: "Clear the sale",
      group: "Till",
      disabled: cart.length === 0 || busy,
      run: () => {
        // No confirm: a cashier clears a mis-scanned basket constantly, and a
        // dialog in that loop is worse than re-scanning three items.
        setCart([]);
        setScan("");
        scanRef.current?.focus();
        toast.ok("Sale cleared.");
      },
    },
  ];

  // THE REST OF THE TILL, as commands.
  //
  // The three keys above are all the keys this screen should have, and the
  // comment above them says why: the dispensary already means something by
  // F3, F4 and F5, and a cashier who learns a second meaning for one of them
  // will eventually press it on the wrong screen. The answer is not to find
  // safer function keys, because there are not enough of them and every one
  // taken here is one the dispensary cannot have.
  //
  // So the till gets commands instead. Reached by name from the palette, where
  // they cannot be confused with a key that means something else elsewhere,
  // and where a cashier finds them by typing what they want rather than by
  // remembering an assignment.
  const flow: Command[] = [
    { id: "till.awaiting", title: "Sales awaiting payment", group: "Till",
      // The one a cashier checks between customers all day, so it earns a key
      // -- and a modifier combo rather than a function key, because nothing in
      // the dispensary means anything by this one.
      keys: "Ctrl+Shift+A",
      run: () => setTab("pending") },
    { id: "till.sell", title: "Back to selling", group: "Till",
      run: () => setTab("till") },
    { id: "till.history", title: "Till history", group: "Till",
      run: () => setTab("history") },
    { id: "till.split", title: "Split or multi-currency payment",
      group: "Payment",
      when: () => cart.length > 0,
      because: "there is nothing in the basket to split",
      run: () => setSplitMode(true) },
    { id: "till.single", title: "Single payment", group: "Payment",
      when: () => cart.length > 0,
      because: "there is nothing in the basket to pay for",
      run: () => setSplitMode(false) },
  ];

  const bindings = useCommands([
    ...hotkeys.map((h) => ({
      id: "till." + h.label.toLowerCase().replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, ""),
      title: h.label,
      short: h.short,
      group: h.group,
      keys: h.combo,
      hidden: h.combo === "Escape",
      when: () => !h.disabled,
      run: h.run,
    })),
    ...flow,
  ]);

  /** Take the sale offline, into the queue.
   *
   *  Narrower than the online path on purpose. Everything refused here needs
   *  the server at the moment of sale and cannot be settled afterwards by
   *  replaying a record: a card has to be authorised by the acquirer, mobile
   *  money has to be confirmed by the customer's handset, a medical aid claim
   *  has to be adjudicated, and loyalty points have to be checked against a
   *  balance we cannot read. Accepting any of them offline would mean handing
   *  over goods against a payment that may never have happened.
   *
   *  Cash is the exception, because cash settles in the drawer rather than on a
   *  network, and that is the whole of what an offline till can honestly do.
   */
  async function checkoutOffline() {
    if (payMethod !== "cash" || splitMode) {
      toast.error(
        "Only cash can be taken while the server is unreachable. A card or "
        + "mobile payment has to be authorised at the time, and cannot be "
        + "settled later from a queued record.",
      );
      return;
    }
    if (patient && redeemValue > 0) {
      toast.error("Loyalty points cannot be redeemed offline. The balance cannot be checked.");
      return;
    }
    const schedules = cart.filter((l) => (l.product.schedule ?? 0) >= 5);
    if (schedules.length) {
      toast.error(
        `${schedules[0].product.name} is a schedule ${schedules[0].product.schedule} `
        + "item and cannot leave the counter without the register.",
      );
      return;
    }

    setBusy(true);
    try {
      const row = await queue.enqueue(queue.namedOnThePayload({
        patient_id: patient?.id ?? null,
        items: cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity })),
        payment_method: "cash",
        amount_tendered: Number(tendered) || payable,
        loyalty_points_redeemed: 0,
        // Held with the sale. The dates were read off the boxes that went over
        // the counter tonight; when the line comes back the server still has to
        // be told them, or the replay is refused for stock with no expiry.
        pack_expiries: Object.fromEntries(
          packNeeded.filter((l) => packExpiry[l.product_id])
            .map((l) => [l.product_id, packExpiry[l.product_id]])),
        // WHO IS STANDING HERE, kept with the sale rather than in a header.
        // A signed confirmation lasts twenty minutes and this row may wait an
        // afternoon, so without it a sale taken at eleven is attributed to
        // whoever is at the counter when the line comes back.
      }, actingPersonId()));
      const held = await queue.pendingCount();
      toast.ok(
        `Sale held on this till (${row.ref.slice(0, 12)}…): ${held} waiting to be `
        + "sent when the line is back. Give the customer their change and goods.",
      );
      setCart([]); setPatient(null); setTendered(""); setRedeem("0");
      scanRef.current?.focus();
    } catch (e: any) {
      // The one failure that must never be quiet: if it did not reach the
      // queue, the sale exists nowhere at all.
      toast.error(
        "This sale could not be saved on the till, so it has NOT been recorded. "
        + "Write it down before continuing. " + (e?.message || ""),
      );
    } finally {
      setBusy(false);
    }
  }

  /** Take the money, and let the next customer start while it is being taken.
   *
   *  A till is a queue. The old flow held the screen — button disabled, basket
   *  frozen, cashier watching a spinner — for as long as a hosted database in
   *  another city took to write a sale, its lines, its tenders and its stock
   *  movements. At a counter with four people in it that is the whole cost of
   *  the software.
   *
   *  So the basket clears on the keystroke and the sale goes into the tray: it
   *  is named while it runs, it says what happened when it lands, and the
   *  receipt prints by itself. A refusal hands the basket back exactly as it
   *  was — every line, the customer, the tender — with the reason and a Try
   *  again, because the one thing worse than a slow till is a till that loses
   *  what somebody just scanned.
   *
   *  Nothing retries itself. A till that quietly re-sends a sale takes the
   *  money twice.
   */
  /* Asked once on arrival and again whenever a drawer is opened or counted,
     which are the only two things that change the answer. A failure is left as
     null rather than guessed at: the server is the authority on this and a
     till that assumed "open" would send a sale to be refused, which is the
     behaviour being removed. */
  async function askAboutDrawer() {
    try {
      const shift = await api.get<Shift | null>("/api/shifts/current");
      setDrawerOpen(!!shift);
    } catch { setDrawerOpen(null); }
  }
  // NOT ON MOUNT ANY MORE: the opening read above carries the drawer, so
  // asking here as well was the same question twice before the first sale.
  // `askAboutDrawer` stays for the two things that change the answer - a
  // drawer opened, a drawer counted - which are rare and are nobody's wait.

  // What an adjustment may be worth before a second person is asked now rides
  // on the opening read above. A failure still leaves it at zero — which asks
  // nobody, exactly as a pharmacy that has never named a figure intends.

  function completeSale() {
    // A BAG ON THE TILL IS SOMETHING TO BILL WITH AN EMPTY BASKET. The
    // commonest press of all is a shortfall collected with nothing else
    // bought, and refusing it here sent the cashier back to the list to do the
    // same thing in two more clicks.
    if (!cart.length && !bags.length) return;
    /* THE REFUSAL NEVER REACHES THE CUSTOMER.
       Where the till already knows there is no drawer, the form comes up
       instead of the sale going out to be declined. The basket is untouched;
       opening the drawer takes the payment straight afterwards. */
    if (drawerOpen === false) { setOpeningDrawer(true); return; }
    // ADDING TO A BAG IS NOT A NEW SALE, so it does not go down the path that
    // makes one. It needs the line, which only the server has, so there is no
    // offline version of it: a bag added to while the line is down would be a
    // second sale against a patient who already owes on the first.
    if (bags.length) {
      if (!online) {
        toast.error("These goods cannot be added to "
          + `${bags.map((b) => b.sale_number).join(", ")} while the server is `
          + "unreachable. Ring them up as their own sale, or wait for the "
          + "line.");
        return;
      }
      // THE CASH IS ASKED ABOUT HERE TOO, AND IT WAS NOT. The tendered box
      // and the change cover the script as well as the basket now, so what is
      // in it is the figure the drawer will be counted against. A blank one
      // used to go through, settle the bag with the amount owed standing in
      // for what was handed over, and print a change of nought for a customer
      // who gave a fifty.
      const short = tenderProblem();
      if (short) {
        toast.warn(short);
        window.setTimeout(
          () => document.getElementById("till-tendered")?.focus(), 40);
        return;
      }
      // ONE BAG GOES DOWN THE PATH IT ALWAYS WENT DOWN, untouched. That
      // function takes the money, resolves a card or a wallet, handles a
      // split and prints - it is the proven path and the commonest press on
      // this screen. Several bags is a different shape (the change can only
      // ride on one of them, and a card cannot be authorised once for three
      // invoices), so it is its own function rather than a branch inside
      // that one. Nothing about settling a single bag changed here.
      if (bags.length === 1) { void billTheWholeBag(bags[0]); return; }
      void billSeveralBags(bags);
      return;
    }
    // THE CASH IS ASKED ABOUT ABOVE THE OFFLINE BRANCH, which is where it
    // matters most. Offline the sale goes into the queue and is replayed
    // later; a blank tendered amount replays as nought, the server refuses
    // the whole sale for being short, and that refusal surfaces minutes or
    // hours after the customer has walked out with the goods. This check
    // needs nothing but the screen, so there is no reason to skip it when
    // the line is down - and every reason not to.
    const cash = tenderProblem();
    if (cash) {
      toast.warn(cash);
      window.setTimeout(
        () => document.getElementById("till-tendered")?.focus(), 40);
      return;
    }
    if (!online) return checkoutOffline();
    // Held back rather than sent to be refused: the server would decline this
    // sale anyway, and the cashier would read "not enough stock" about a shelf
    // they can see is full. Asked here, it is a date away from being sold.
    const pack = packProblem();
    if (pack) {
      toast.warn(pack);
      window.setTimeout(() => {
        const first = packNeeded.find((l) => !packExpiry[l.product_id]) ?? packNeeded[0];
        document.getElementById(`till-pack-${first?.product_id}`)?.focus();
      }, 40);
      return;
    }

    // Everything needed to put the counter back, taken before it is cleared,
    // and everything the sale is built from, taken before the screen moves on.
    const before: Counter = {
      cart, patient, account, payMethod, tendered, redeem, card, splitMode,
      tenderLines, changeCurrency, mobilePhone, wallet, walletCurrency,
      payable, redeemValue,
      // Snapshotted with everything else. The basket clears on the keystroke,
      // so reading these off state when the request runs would send the next
      // customer's dates, or none.
      packExpiries: Object.fromEntries(
        packNeeded.filter((l) => packExpiry[l.product_id])
          .map((l) => [l.product_id, packExpiry[l.product_id]])),
    };
    const lines = cart.reduce((n, l) => n + l.quantity, 0);
    const owed = payable;

    clearTheCounter();
    doing.run({
      label: `${lines} item${lines === 1 ? "" : "s"} · ${money(owed)}`,
      said: "Taking the money…",
      run: () => ringItUp(before),
      done: (sale: Sale) => {
        // THE CHANGE, ON THE SUCCESS LINE. A cashier reads this while their
        // hand is still in the drawer, and "8.00 taken" followed by working
        // out the change from a figure that has already left the screen is
        // the one piece of arithmetic a till should never leave to a person
        // with a queue in front of them. Only where there is change to give:
        // a card sale saying "change 0.00" is noise on every transaction.
        const change = Number(sale.change_due) || 0;
        toast.ok(change > 0.005
          ? `${sale.sale_number} · ${money(owed)} taken, `
            + `${money(change)} change. Receipt printing.`
          : `${sale.sale_number} · ${money(owed)} taken. Receipt printing.`);
      },
      // Offered, not taken. The receipt has already printed; this is for the
      // roll that jammed or the customer who asks at the door.
      next: (sale: Sale) => (sale ? {
        label: "Print the receipt again",
        go: () => printPaidReceipt(sale),
      } : null),
      undo: () => {
        setCart(before.cart);
        // Including the dates read off the packs: a cashier who has already
        // typed four of them should not type them again because the line was
        // down. `packNeeded` refills itself from the restored basket.
        setPackExpiry(before.packExpiries);
        setPatient(before.patient);
        setPayMethod(before.payMethod);
        setTendered(before.tendered);
        setRedeem(before.redeem);
        setCard(before.card);
        setSplitMode(before.splitMode);
        setTenderLines(before.tenderLines);
        setChangeCurrency(before.changeCurrency);
        setMobilePhone(before.mobilePhone);
        setWallet(before.wallet);
        setWalletCurrency(before.walletCurrency);
        window.setTimeout(() => scanRef.current?.focus(), 60);
      },
    });
  }

  /** The counter, ready for the next customer. */
  function startPriceEdit(line: CartLine) {
    setPriceDraft(lineEach(line).toFixed(2));
    setPriceEdit(line.product.id);
  }

  /** Change what this line charges, on somebody's code.
   *
   *  The same action, record and rules as the dispensary's — one decision with
   *  one name, so a cashier and a dispenser are held to the same standard and
   *  both show up in the same report. The price on screen only moves once the
   *  code is accepted: an optimistic figure here would be money a customer had
   *  been quoted that nobody approved.
   */
  async function commitPrice(line: CartLine) {
    const typed = Number(priceDraft);
    const was = lineEach(line);
    setPriceEdit(null);
    setPriceDraft("");
    if (!Number.isFinite(typed) || typed < 0) return;
    if (Math.abs(typed - was) < 0.005) return;

    setTillPricing(line.product.id);
    try {
      const said = await guarded<{ id: number; now: number; below_cost?: boolean;
                                   note?: string; approved_by?: string }>(
        "script.price_set",
        (token) => api.post("/api/price-override", {
          product_id: line.product.id, now: Number(typed.toFixed(4)),
          was: line.product.unit_price, quantity: line.quantity,
          reason: "Changed at the till",
        }, token),
        `${line.product.name} · ${money(was)} → ${money(typed)}`,
      );
      if (said === CANCELLED) return;
      setCart((list) => list.map((c) => (c.product.id === line.product.id
        ? { ...c, price: said.now, priceOverrideId: said.id } : c)));
      toast.ok(`${line.product.name} now ${money(said.now)}`
        + (said.approved_by ? `, approved by ${said.approved_by}.` : "."));
      if (said.below_cost && said.note) toast.warn(said.note);
      // AND BACK TO THE BOX, exactly as the quantity beside it does. A price
      // is the end of a line, and the beginning of the next one is the search
      // - which is also where the scanner has to be pointing before the next
      // pack is passed over it. Not before the await: the authorisation
      // prompt is a field of its own, and stealing focus out of it would make
      // the code untypeable.
      scanRef.current?.focus();
    } catch (e) {
      toast.error(errorText(e, "That price could not be authorised."));
    } finally {
      setTillPricing(null);
    }
  }

  function clearTheCounter() {
    setCart([]);
    setPackNeeded([]);
    setPackExpiry({});
    setPatient(null);
    setTendered("");
    setRedeem("0");
    setCard(EMPTY_CARD);
    setMobilePhone("");
    setResults([]);
    setScan("");
    setTenderLines([{ method: "cash", currency_code: currencyState?.base ?? "", amount: "" }]);
    window.setTimeout(() => scanRef.current?.focus(), 60);
  }

  /** What the counter looked like when the cashier pressed the button. */
  interface Counter {
    cart: CartLine[];
    patient: Patient | null;
    /** Who is billed, where that is not the patient. */
    account: CreditAccount | null;
    payMethod: string;
    tendered: string;
    redeem: string;
    card: typeof EMPTY_CARD;
    splitMode: boolean;
    tenderLines: TenderLine[];
    changeCurrency: string;
    mobilePhone: string;
    wallet: string;
    walletCurrency: string;
    payable: number;
    redeemValue: number;
    /** The expiry read off each pack, by product id, for stock that carries none. */
    packExpiries: Record<number, string>;
  }

  /** Write the sale, from the snapshot rather than from the screen.
   *
   *  Every figure comes off `was`, never off state. By the time this runs the
   *  cashier has cleared the counter and may be half way through the next
   *  customer, so reading `cart` or `payMethod` here would bill this sale for
   *  whatever is on the screen by then — the single worst bug an optimistic
   *  till could have.
   */
  async function ringItUp(was: Counter): Promise<Sale> {
    const cardTender = !was.splitMode && was.payMethod === "card"
      ? await resolveCardTender(was.payable, "POS")
      : {};
    // Mobile money settles as a tender so the provider reference is retained.
    const ringCcy = was.walletCurrency || (currencyState?.base ?? "");
    // Converted, not relabelled - see `inCurrency`.
    const ringCharge = inCurrency(was.payable, ringCcy);
    const mobileTenders = !was.splitMode && was.payMethod === "mobile_money"
      ? [{ method: "mobile_money", wallet: was.wallet,
           currency_code: ringCcy,
           amount: ringCharge,
           reference: await resolveMobileTender(ringCharge, "POS") }]
      : null;
    // A CARD TAKEN IN ANOTHER CURRENCY SETTLES AS A TENDER, for the same
    // reason mobile money does: `payment_method` carries no currency, so a
    // figure sent on its own is a figure recorded in base. The slip detail
    // still travels as `cardTender` either way - this adds the line that
    // says which money it was, and only when it is not the base currency,
    // so an ordinary card sale sends exactly what it sent before.
    const base = currencyState?.base ?? "";
    const cardCcy = (was.card.currency || "").toUpperCase();
    const cardTenders = !was.splitMode && was.payMethod === "card"
                        && cardCcy && cardCcy !== base.toUpperCase()
      ? [{ method: "card", currency_code: cardCcy,
           // Converted, not relabelled. See `inCurrency`.
           amount: inCurrency(was.payable, cardCcy),
           reference: [was.card.scheme, was.card.last4 && `••${was.card.last4}`,
                       was.card.auth].filter(Boolean).join(" ") }]
      : null;
    const sale = await api.post<Sale>("/api/pos/sales", {
      patient_id: was.patient?.id ?? null,
      // WHO IS BILLED. Null on almost every sale, which is why it changes
      // nothing for the counter that never uses an account.
      account_id: was.account?.id ?? null,
      items: was.cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity,
                                    price_override_id: l.priceOverrideId ?? null })),
      payment_method: was.payMethod,
      amount_tendered: Number(was.tendered) || 0,
      loyalty_points_redeemed: was.redeemValue,
      pack_expiries: was.packExpiries,
      ...(mobileTenders ? { tenders: mobileTenders } : {}),
      ...(cardTenders ? { tenders: cardTenders } : {}),
      ...(was.splitMode ? {
        tenders: was.tenderLines
          .filter((l) => Number(l.amount) > 0)
          .map((l) => ({
            method: l.method,
            currency_code: l.currency_code,
            amount: Number(l.amount),
            // Everything needed to match this line against a statement: the
            // wallet and the number, or the bank and the last four.
            reference: [l.wallet, l.phone, l.scheme,
                        l.last4 && `••${l.last4}`, l.auth]
              .filter(Boolean).join(" "),
          })),
        change_currency: was.changeCurrency,
      } : {}),
      ...cardTender,
    });

    // The receipt prints itself. A cashier who has to press Print after every
    // sale prints it late, or not at all, and the customer is already walking.
    printPaidReceipt(sale);
    setReceipt(sale);
    // Points move when a sale lands, so a linked customer is re-read — but only
    // if they are still the one on the counter.
    if (was.patient) {
      // Deliberately silent: a best-effort refresh of a record already on
      // screen after a sale. Nothing is blocked if it does not arrive, and
      // the figures shown are the ones the sale was made against.
      api.get<Patient>(`/api/patients/${was.patient.id}`)
        .then((fresh) => setPatient((now) => (now && now.id === fresh.id ? fresh : now)))
        .catch(() => {});
    }
    return sale;
  }

  /** The bag whose figure is being rounded, if any.
   *
   *  THE SAME DIALOG THE DISPENSARY RAISES, from the other end of the shop.
   *  Most roundings are settled by the dispenser, who can see the whole
   *  transaction - but an over-the-counter sale has no dispenser, and a bag
   *  that arrived exact is still being paid in notes. A cashier who cannot
   *  move the figure asks for 7.37, has no cents, and takes 7.40 with nothing
   *  anywhere saying so. */
  const [roundingSale, setRoundingSale] = useState<Sale | null>(null);

  /** What the customer actually has to hand over on a dispensed sale.
   *
   *  A script dispensed for a scheme member is adjudicated as it is dispensed,
   *  so the sale arrives here already split: the funder's share and the levy.
   *  Asking the customer for the gross is asking them for the scheme's money
   *  as well as their own.
   */
  function patientOwes(sale: Sale): number {
    return patientOwesOn(sale);
  }

  /** What the funder has accepted, which is not the till's to collect.
   *
   *  Worked out by asking `patientOwesOn` the same question with no tenders,
   *  so there is still one rule about what a claim is worth. Needed
   *  separately because "the sale less what the patient owes" stopped being
   *  the scheme's share the moment the patient's figure started coming net of
   *  what they had already paid: on a part-paid sale that difference is the
   *  funder's share PLUS Tuesday's two hundred dollars, and labelling the sum
   *  of those "on the scheme" tells a cashier the medical aid paid money a
   *  patient paid.
   */
  function schemeShare(sale: Sale): number {
    return round2(Math.max(0, sale.total - patientOwesOn(
      { total: sale.total, claim: sale.claim })));
  }

  /** Is there money to take on this row at all?
   *
   *  Not while it is being taken — a second press during the round trip is a
   *  second payment — and not on a bag a driver is out with, where the money
   *  is collected at the door and handed in. Both of those already replace
   *  the buttons with a line of words, and a row that opens a dialog saying
   *  the opposite of the words on it is worse than a row that does nothing.
   */
  function takeable(sale: Sale): boolean {
    return !settlingNow.has(sale.id) && !outWith[String(sale.id)];
  }

  /** Did this click land on something that already does something?
   *
   *  The row carries two links out, a tick and four buttons. Without this,
   *  clicking "Sonia Dumba" to read her record would open the till's payment
   *  dialog over the top of the navigation, and pressing Cash would open it
   *  twice.
   */
  function cameFromAControl(target: EventTarget | null): boolean {
    // Deliberately not `[role=button]`: the ROW carries that, so including it
    // made every click on the row find the row itself and stand aside from
    // itself. Nothing inside these cells is a custom control — the links, the
    // tick and the four buttons are all real elements — so the real tag names
    // are the whole of it.
    return target instanceof Element
      && Boolean(target.closest("a, button, input, select, textarea, label"));
  }

  /** Open the money dialog on a waiting sale.
   *
   *  Cash, because that is what a dispensary shortfall is settled in more
   *  often than everything else together, and the dialog still offers the
   *  other three before anything is taken. The same default the scanner
   *  already uses, so finding a bag by scanning it and finding it by eye end
   *  in the same place.
   */
  function openTake(sale: Sale) {
    if (!takeable(sale)) return;
    setSettling({ sale, method: "" });
  }

  /** Take less than is owed and let the patient carry the balance.
   *
   *  Guarded, so the pharmacist's password is asked for by the same prompt
   *  that guards voids and price overrides rather than a second one invented
   *  here. The server answers 428 when it is missing, which is what `guarded`
   *  watches for.
   */
  /** Ask for a round figure on a bag that is waiting to be paid for.
   *
   *  `to` is a FIGURE, not an amount to move by, and the server works the
   *  difference out against what the adjudication actually produced. Sending
   *  a delta from here would be sending the cashier's arithmetic, and the
   *  cashier is reading a number this screen computed.
   *
   *  `null` clears it: the dialog's other answer is "ask for the exact
   *  figure", and a rounding somebody put on in error has to be removable or
   *  the only way back is a void. */
  async function roundToTill(sale: Sale, to: number | null) {
    // CLOSES ON THE PRESS, and the writing happens behind it.
    //
    // It used to await the round trip with the dialog still up, which holds
    // the whole till hostage: a modal is a trap while it is busy, so a slow
    // link stopped the counter rather than delaying one sale. Reported:
    //
    //     "the rounding modal in till is taking time to close, and yet is
    //     should close instantly once the action button has been clicked,
    //     all processing can be done in the BG, or in the item's line in
    //     'awainting payment' table"
    //
    // The row in that table is exactly where the answer lands: `loadPending`
    // redraws it with the figure, and a refusal says so in a toast over a
    // screen the cashier can already use. This is the same shape
    // `useOptimistic` was written for and that `AdjustStock` has always had.
    await closeThenSave(
      () => setRoundingSale(null),
      () => api.post<Sale>(`/api/pos/sales/${sale.id}/rounding`, { to }),
      {
        ok: to === null
          ? `${sale.sale_number} is back to its exact figure.`
          : `${sale.sale_number} now asks for ${money(to)}.`,
        // True after the fact, because that is when it is read. The sale is
        // untouched, so the exact figure is what the drawer is asked for.
        failed: `${sale.sale_number} was not rounded, so the till still asks `
              + `for the exact figure.`,
        toast,
        // The row carries the figure, and the money-owed totals above it are
        // drawn from the same answer, so the list is what is refreshed.
        //
        // AND THE BAG ON THE COUNTER, where there is one. The till's figure
        // is the sum of the bags it is holding, so a bag rounded while it sat
        // on the counter would have left the counter asking for the figure it
        // had before - which is the one number in this screen a customer is
        // reading off it.
        //
        // One bag refetched rather than the whole `?add=` effect re-run: that
        // effect also sets the tab, so bumping it would yank somebody out of
        // Awaiting payment the moment they rounded a row there.
        after: () => {
          loadPending();
          if (bags.some((b) => b.id === sale.id)) void refreshBag(sale.id);
        },
      },
    );
  }

  /** Record what the funder said on the telephone about an open claim.
   *
   *  It does NOT close the dialog, unlike the rounding beside it. The two
   *  are a sequence rather than alternatives: the funder's word decides what
   *  the counter is owed, and the counter may then still want that figure
   *  rounded. Closing here would put the cashier back on the list to reopen
   *  the same dialog on the new figure, which is the one thing they were
   *  about to do anyway.
   */
  async function recordFunderSaid(sale: Sale, shortfall: number,
                                  note: string) {
    try {
      const fresh = await api.post<Sale>(
        `/api/pos/sales/${sale.id}/funder-said`, { shortfall, note });
      toast.ok(`${sale.sale_number}: the counter now asks for `
               + `${money(shortfall)}, and the claim stays with the funder.`);
      // The dialog reopens on the new figure, which is what it is for: the
      // shortfall is a figure like any other and may want rounding.
      setRoundingSale(fresh);
      loadPending();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function takePart(sale: Sale, choice: PartPaymentChoice) {
    try {
      const res = await guarded(
        "sale.part_payment",
        (token) => api.post<Sale>(`/api/pos/sales/${sale.id}/pay`, {
          payment_method: "split",
          part_payment: true,
          part_payment_note: choice.note,
          // Hold the claim rather than sending it into a switch that is not
          // answering. The server has supported this all along.
          claim_later: choice.claim_later ?? false,
          claim_later_reason: choice.claim_later_reason ?? "",
          // Every payment the cashier actually took, not a single flattened
          // line. A part payment made of ZiG cash and an EcoCash transfer is
          // two tenders, and recording it as one loses which drawer each
          // belongs to, which is the whole of cash-up.
          tenders: choice.tenders,
        }, token),
        `${sale.sale_number}. ${money(choice.amount)} of ${money(patientOwes(sale))}`,
      );
      if (res === CANCELLED) return;
      const owed = Math.round((patientOwes(sale) - choice.amount) * 100) / 100;
      toast.ok(owed > 0.005
        ? `${money(choice.amount)} taken. ${money(owed)} still owed.`
        : `${money(choice.amount)} taken. Settled in full.`);
      // The dialog this was taken on is the payment dialog now.
      setSettling(null);
      setReceipt(res as Sale);
      loadPending();
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }

  /** A script number, scanned or typed, put in front of the cashier to bill.
   *
   *  The bag on the counter carries a label with the script number on it and a
   *  barcode of that same number. Until now the only way to find what it owed
   *  was to recognise the patient's name in the Awaiting payment list, which in
   *  a queue is not a way of finding anything.
   *
   *  It answers in three ways and each is said out loud, because the wrong one
   *  silently is how a patient walks out unbilled:
   *
   *    nothing owed      the script exists and has been paid for, or was taken
   *                      here and settled at the point of dispensing.
   *    one sale          the ordinary case. It opens on the settle dialog with
   *                      the shortfall already in it.
   *    more than one     shown in the list rather than guessed at.
   *
   *  It asks the server rather than filtering `pending`, because that list is
   *  the twenty newest and the bag in somebody's hand may be older than twenty.
   */
  async function billScript(rx: string) {
    const number = (rx || "").trim();
    if (!number) return;
    try {
      const found = await api.get<Sale[]>(
        `/api/pos/sales?status=pending,part_paid&limit=20`
        + `&q=${encodeURIComponent(number)}`);
      const mine = found.filter((s) => (s.rx_number || "") === number);
      const rows = mine.length ? mine : found;
      if (rows.length === 0) {
        toast.warn(`${number} has nothing waiting to be paid for. `
          + "It is either settled already or was never dispensed.");
        setTab("pending");
        setPendingQ(number);
        return;
      }
      if (rows.length > 1) {
        toast.warn(`${number} has ${rows.length} sales still owing. `
          + "Pick the one being collected.");
        setTab("pending");
        setPendingQ(number);
        return;
      }
      const sale = rows[0];
      setTab("pending");
      setPendingQ(number);
      // Straight to the money. Cash, because the shortfall on a dispensary bag
      // is settled in cash at the counter more often than anything else, and
      // the dialog lets it be changed before anything is taken.
      setSettling({ sale, method: "" });
      setScan("");
    } catch (e: any) {
      // Never silently. A cashier who scanned and saw nothing assumes the
      // scanner missed and scans again.
      toast.error(errorText(e, `${number} could not be looked up. Try again.`));
    }
  }

  /** Put a bag awaiting payment on the customer's account.
   *
   *  THE THIRD ANSWER TO "HOW IS THE PATIENT PAYING?", and until now the
   *  dialog could not give it. The customer is a regular, or their company
   *  settles monthly, or they have come without their wallet - and a cashier
   *  had to choose between recording money nobody handed over and sending
   *  them away with no record of the debt. The row behind the dialog could
   *  already do it; the dialog in front of them could not.
   *
   *  Nothing goes in the drawer. The sale stays unpaid and the debt moves
   *  onto the account, where the aged analysis can see it - which is the
   *  whole difference between a debt and a shortfall nobody wrote down.
   */
  async function putOnAccount(sale: Sale, accountId: number) {
    setSettling(null);
    markSettling(sale.id, true);
    try {
      const owed = patientOwes(sale);
      // The server refuses a sale that is not pending and one with no
      // customer attached, and says which. Its wording is shown as written -
      // "attach the customer first" is the instruction.
      const said = await api.post<{ message?: string }>(
        `/api/pos/sales/${sale.id}/transfer-to-account`,
        { account_id: accountId });
      toast.ok(said.message
        || `${money(owed)} is on the customer's account. ${sale.sale_number} `
           + "is not paid, and it will age from today.");
      loadPending();
      if (tab === "history") loadHistory();
    } catch (e: any) {
      // The sale has not moved, so the row is still there to try again.
      toast.error(errorText(
        e, `${sale.sale_number} was not put on account. It is still awaiting `
         + "payment."));
    } finally {
      markSettling(sale.id, false);
    }
  }

  async function settlePending(sale: Sale, method: string,
                              confirmed?: { method: string; currency_code: string;
                                            amount: number; reference: string }[]) {
    // Out of the way first. The dialog used to stay up through the whole round
    // trip, so a cashier who had pressed "Take payment" watched a spinner with
    // a customer in front of them, and the one thing they could be sure of —
    // that they had pressed it — was the one thing the screen did not show.
    //
    // The pending list is what confirms it: the sale leaves it. A failure
    // leaves the sale exactly where it was, so the row is still there to try
    // again, and the message says so rather than assuming a form is still open
    // behind it.
    setSettling(null);
    markSettling(sale.id, true);
    try {
      const owed = patientOwes(sale);
      const claim = sale.claim;
      const covered = round2(sale.total - owed);

      // The confirmation dialog already captured the bank and the last four,
      // so the terminal prompt is only used when something else settles
      // without one.
      const cardTender = method === "card" && !confirmed
        ? await resolveCardTender(owed, sale.sale_number)
        : {};

      // Where the scheme is carrying part of it, the sale is settled as two
      // tenders rather than one. Sent as a split even when the levy is nil, so
      // the funder's share is recorded against the sale either way — a sale
      // marked "paid by medical aid" with no tender behind it reconciles to
      // nothing at cash-up.
      // What the cashier actually confirmed, where they confirmed it. Each
      // piece keeps its own currency and its own reference, so a ZiG swipe and
      // a USD EcoCash transfer on one sale stay two reconcilable lines rather
      // than one figure nobody can match.
      const taken = confirmed?.length
        ? confirmed
        : [{ method, currency_code: currencyState?.base ?? "USD", amount: owed,
             reference: "" }];

      // THE SCHEME'S SHARE IS NOT A TENDER AND NEVER WAS.
      //
      // This put the covered amount in as a payment method called "medical
      // aid", so the sale's arithmetic closed against its full total. Nobody
      // handed that money over at this counter. The server now takes the
      // scheme's share off the amount due instead, so what is left is what
      // the customer pays and the tenders are only what was actually
      // collected here.
      const split = confirmed?.length
          ? { payment_method: "split", tenders: taken }
          : {
              payment_method: method,
              amount_tendered: method === "cash" ? owed : 0,
            };

      const paid = await api.post<Sale>(`/api/pos/sales/${sale.id}/pay`, {
        ...split,
        ...cardTender,
      });
      setReceipt(paid);
      // Said out loud. The receipt opened and nothing else happened, so on a
      // busy counter it read as the row having simply vanished, and once the
      // receipt was dismissed there was nothing on screen saying the money had
      // been taken at all.
      toast.ok(covered > 0.005
        ? `${money(owed)} taken, ${money(covered)} on the scheme. ${sale.sale_number} is settled.`
        : `${money(owed)} taken. ${sale.sale_number} is settled.`);
      loadPending();
      if (tab === "history") loadHistory();
      // The invoice the dispensary sent has been dealt with; drop it from the
      // address so a refresh does not reopen a settled sale.
      if (settleId === sale.id) {
        const next = new URLSearchParams(params);
        next.delete("settle");
        setParams(next, { replace: true });
      }
      printPaidReceipt(paid);
    } catch (e: any) {
      toast.error(errorText(
        e, `${sale.sale_number} was not settled. It is still awaiting payment.`));
    } finally {
      // Whichever way it went, the row stops saying it is working. On success
      // loadPending has already taken it off the list; on failure it is still
      // there, in its ordinary state, ready to be tried again.
      markSettling(sale.id, false);
    }
  }

  /** Print the receipt the moment the money is taken.
   *
   *  It used to print only where a device agent was running, and to do nothing
   *  at all otherwise, so a till without the agent settled the sale, opened a
   *  receipt on screen, and left the customer waiting while somebody found the
   *  print button. The roll is the right destination when there is one; the
   *  browser's dialog is the fallback rather than the absence of one.
   */
  function printPaidReceipt(paid: Sale) {
    // The till's own receipt printer first. The routing has allowed a separate
    // one since the printer settings were written, and nothing used it: a till
    // with a receipt roll chosen still opened the browser's dialog, which is
    // the one thing this function exists to avoid.
    // WHY THE PRINTER'S COMPLAINT IS SAID OUT LOUD.
    //
    // Both of these swallowed the reason and quietly opened the print dialog.
    // From behind the counter that is a till which sometimes prints a receipt
    // and sometimes asks you to, for no reason anybody can see — and the
    // reasons are things a cashier can fix in seconds: out of paper, switched
    // off, paused. The sale is already settled either way, so this is a
    // warning and the dialog still follows.
    // The shell, then the agent, then the dialog, decided in one place. The
    // dispensary asked the same question and had two different answers to it,
    // one of which was to ask nobody and open the dialog.
    void labelRun.sendReceipt(paid, pharmacy)
      .then((complaint) => { if (complaint) toast.warn(complaint); });
  }

  /** Nothing left to collect on this bag: the scheme settled it. */
  function nothingToCollect(s: Sale): boolean {
    return patientOwes(s) <= 0.005;
  }

  /** Hand over a fully covered bag and print the slip.
   *
   *  WHY A PRINT BUTTON AND NOT CASH, CARD, MOBILE AND PART.
   *
   *  A script the funder covers in full arrives at the till adjudicated with
   *  nothing owing. The four buttons on this row each ask a cashier to record
   *  a payment that is not happening, and three of them would first send her
   *  to open a drawer she is going to put nothing in. So the row offered four
   *  wrong answers and no right one, and the bags stayed in the queue - mixed
   *  in with real money waiting to be collected, which makes the one list a
   *  counter has to be able to trust lie about its own size.
   *
   *  What the patient is actually waiting for is the slip. So that is the
   *  button, and handing over is what pressing it does.
   *
   *  The server checks the arithmetic again and refuses if anything is owed,
   *  so this screen's copy of the figure cannot settle a bag by being wrong.
   */
  async function handOverAndPrint(s: Sale) {
    setSettlingNow((busy) => new Set(busy).add(s.id));
    try {
      const done = await api.post<Sale>(`/api/pos/sales/${s.id}/hand-over`, {});
      // Off this list first: it is settled, and a row that stays put after a
      // press reads as a button that did not work.
      loadPending();
      const complaint = await labelRun.sendReceipt(done, pharmacy);
      if (complaint) toast.warn(complaint);
      else toast.ok(`${s.sale_number} handed over. It is in the register now.`);
    } catch (e: any) {
      // Said the way the till says every other failure: what did NOT happen,
      // and where the bag is now.
      toast.error(errorText(e, `${s.sale_number} was not handed over, so it is `
        + "still waiting here and can be tried again."));
    } finally {
      setSettlingNow((busy) => {
        const left = new Set(busy);
        left.delete(s.id);
        return left;
      });
    }
  }

  /** The printer's one complaint, said once however many bags there were.
   *
   *  Five bags on a till with no roll is one fact about the till, not five
   *  facts, and five identical warnings is how a counter learns to dismiss
   *  warnings without reading them. */
  const [receiptTrouble, setReceiptTrouble] = useState("");

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx.

     AND WHAT THE TICKS ARE FOR, which until now was nothing.

     This list has had ticks since the picker was written and never had an
     `actions`, so `BulkBar` drew with the export alone: a cashier could tick
     five bags and be offered a spreadsheet. Reported in those words - "in the
     awaiting payments, we have multi-selectors, why isn't it possible for us
     to select multiple items".

     The hook's own test for whether something belongs here is whether ONE
     decision honestly covers every ticked row. Three things do:

       Take the money   one method, one customer, each bag's own figure. The
                        amounts differ per row and that is not a second
                        decision - nobody is asked how much, they are asked
                        for what is owed.
       Round each       one decision ("ask for round figures"), and the figure
                        is worked out per bag by the server, from the same
                        rule the dialog uses. NOT one round figure for the
                        total: five bags rounded to a total would have to
                        apportion the difference across five claims, and each
                        bag's own record would then carry a share of somebody
                        else's rounding.
       Hand over        for bags the scheme covers in full, where there is no
                        money to take and what the patient is waiting for is
                        the slip.

     A FOURTH DOES NOT, and is deliberately absent: card. A card payment is
     authorised per sale, with its own auth code and its own last four, and
     the card reconciliation matches a statement line to a sale by them. Five
     bags on one swipe is one statement line against five sales, which
     reconciles to nothing; five swipes is worse at the counter than paying
     them one at a time. So card stays on the row, where it works. */
  const pick = useRowPicker(pending ?? [], (s) => s.id, {
    noun: "held sale",
    actions: (chosen, picker) => {
      // Only the rows the action can honestly reach. A bag a driver is out
      // with is collected at the door, and a bag mid-settlement is already
      // being paid for; both already replace their own buttons with a line
      // of words, and a bulk action that ignored that would be the one way
      // left to take the money twice.
      const canTake = chosen.filter((s) => takeable(s) && !nothingToCollect(s));
      const covered = chosen.filter((s) => takeable(s) && nothingToCollect(s));
      const owedNow = round2(canTake.reduce((n, s) => n + patientOwes(s), 0));
      return (
        <>
          {/* ONTO THE TILL, WHICH IS WHERE THE MONEY IS TAKEN.
              This was a bulk payment of its own: a confirmation sheet with a
              cash-or-mobile radio, settling each bag where it stood. It was
              reported, correctly, as a second set of dialogs doing a job the
              product already did better:

                  "why has the pay modal changed and why has the rounding
                   modal changed. it seems as if i use the multiselect's
                   buttons i get different modala even though we already have
                   original modals that were the doing the job very very well"

              There is nothing to defend. `SettleSale` takes tenders in more
              than one currency, offers a part payment against a patient, and
              counts the change; a two-option radio does none of that, so the
              ticks offered the WEAKER way to take money and offered it on the
              screen where several bags are easiest to find.

              So the ticks gather, and the till bills. The counter already
              holds any number of bags, puts scanned goods on the first,
              settles each at its own figure with its own receipt and counts
              the change once - which is what the bulk action was trying to
              be, built properly, with the keypad and the real dialogs. One
              payment path in the product instead of two. */}
          {canTake.length > 0 && (
            <button className="btn primary small"
                    title={`Put ${canTake.length === 1 ? "this bag" : "these "
                            + canTake.length + " bags"} on the till. Scan `
                           + "anything else they are buying, then take the "
                           + `${money(owedNow)} in one payment.`}
                    onClick={() => startAddingMany(canTake)}>
              <Plus size={14} weight="bold" />
              {canTake.length === 1
                ? "Add to the till"
                : `Add ${canTake.length} to the till`}
            </button>
          )}
          {canTake.length > 0 && (
            <BulkAction<Sale>
              rows={canTake}
              label="Round each"
              icon={<Coins size={14} weight="bold" />}
              plan={{
                ask: {
                  title: `Ask for round figures on ${canTake.length} `
                         + `bag${canTake.length === 1 ? "" : "s"}`,
                  body: (
                    <>
                      Each bag moves to its own nearest round figure, inside
                      this pharmacy&rsquo;s rounding limit, and each is recorded
                      as rounded with who asked and when. A bag that is already
                      round, or whose nearest figure is further away than the
                      limit allows, is left alone and named.
                      <br /><br />
                      Five round figures do not add up to a round total. This
                      makes each bag easy to hand over, not the sum.
                      <br /><br />
                      <b>This asks you to confirm rather than to choose a
                      figure</b>, which is the one way it differs from the
                      Round button on a row. There is no single figure to type
                      for {canTake.length} bags owing{" "}
                      {canTake.length === 1 ? "a" : "different"} amount
                      {canTake.length === 1 ? "" : "s"} &mdash; so this applies
                      the same rule the dialog applies, and the dialog itself
                      is still there on every row, in Awaiting payment and on
                      the till, whenever the figure is yours to pick.
                    </>
                  ),
                  confirmLabel: "Round each of them",
                },
                each: (s) => api.post<Sale>(
                  `/api/pos/sales/${s.id}/rounding`, { nearest: true }),
                name: (s) => s.rx_number || s.sale_number,
                ok: (n) => `${n} bag${n === 1 ? "" : "s"} now `
                           + `ask${n === 1 ? "s" : ""} for a round figure.`,
                refused: "were left at their exact figure",
                after: () => loadPending(),
                settle: picker.keepOnly,
              }} />
          )}
          {covered.length > 0 && (
            <BulkAction<Sale>
              rows={covered}
              label={`Hand over ${covered.length}`}
              icon={<Printer size={14} weight="bold" />}
              plan={{
                ask: {
                  title: `Hand over ${covered.length} `
                         + `bag${covered.length === 1 ? "" : "s"}`,
                  body: (
                    <>
                      A scheme covers {covered.length === 1 ? "this one" : "these"}
                      {" "}in full, so there is no money to take and what the
                      patient is waiting for is the slip. Each prints its own.
                      The server checks the arithmetic again and refuses any
                      bag that still owes something.
                    </>
                  ),
                  confirmLabel: "Hand them over",
                },
                each: async (s) => {
                  const done = await api.post<Sale>(
                    `/api/pos/sales/${s.id}/hand-over`, {});
                  const complaint = await labelRun.sendReceipt(
                    done, pharmacy, { noDialog: true });
                  if (complaint) setReceiptTrouble(complaint);
                  return done;
                },
                name: (s) => s.rx_number || s.sale_number,
                ok: (n) => `${n} bag${n === 1 ? "" : "s"} handed over.`,
                refused: "were not handed over and are still waiting here",
                after: () => {
                  loadPending();
                  if (tab === "history") loadHistory();
                },
                settle: picker.keepOnly,
              }} />
          )}
        </>
      );
    },
  });

  /* The printer's complaint, once the batch is over rather than during it.
     Raised from inside the loop it would be five toasts; held in state and
     said here it is one, and it is said AFTER the money, which is the order
     the counter cares about. */
  useEffect(() => {
    if (!receiptTrouble) return;
    toast.warn(`${receiptTrouble} Every receipt can be printed again from `
               + "the register.");
    setReceiptTrouble("");
  }, [receiptTrouble]);

  /* What the shop is waiting on, and whether this is all of it.
     The list asks for the twenty newest, so a full page is not evidence that
     twenty is the number: it is evidence that there are at least twenty, and
     the two read very differently to somebody deciding whether to call for
     help at the counter. */
  const pendingCapped = pending.length >= PENDING_PAGE && !pendingQ.trim();
  const waitingFor = round2(pending.reduce((n, s) => n + patientOwesOn(s), 0));
  return (
    /* A WORKING STATION, NOT A DOCUMENT - so the page is a fixed-height column
       and never the thing that scrolls.
       "WE NEED ALL COMPONENTS OF THE TILL PAGE TO FIT INTO THE HEIGHT OF THE
        SCREEN AND FIT NOMATTER WHAT... WE DONT WANT THE TILL PAGE TO BE
        SCROLLABLE, BECAUSE ITS A WORKIGN STATION CONSOLE LIKE THE DISPENSARY
        CONSOLE"
       The dispensary already works this way (`.disp-dense`) and the till half
       did: `.till-dense.pos-layout` took a definite height of
       `100vh - topbar - 212px`, where 212 was a measured guess at the
       furniture above and below it. A guess is why the page still scrolled.
       Anything conditional - the Adding-to bar, the no-drawer notice - adds
       its height ABOVE that grid while the grid goes on subtracting 212, so
       the page overflowed by exactly the height of whatever happened to be
       showing. Halving the notice would have halved that, not ended it.
       This element owns the height instead. Every bar inside it is
       `flex: 0 0 auto` and takes its own share; the open tab is
       `flex: 1 1 auto; min-height: 0` and gets the remainder, whatever the
       bars took. No number to keep in step with the markup. */
    <div className="pos-page">
      {/* One line, not a masthead. A till is looked at all day by somebody who
          knows what screen they are on; the strapline under the title was
          costing the basket a hundred and thirty pixels to say so again. The
          subtitle stays on the pages you arrive at, not the one you live in. */}
      {/* THE "ADDING TO RX..." BAR IS GONE, and the pharmacy asked for it
          to go: "why is this green component still coming up at the top of
          the till, i dont think its still necessary at this point because
          all rx items can just see them in the the till table".

          They are right, and the bar's own note said why without noticing:
          "the script is the first line of the basket below, with its figure
          in the Total column and in every sum under it, so this bar no longer
          carries the money. What it carries is the one thing a row cannot:
          the way out." That was the last job it had, and the row carries a
          remove button now, so there is nothing left. A standing bar
          repeating what the table already says is furniture - the same
          complaint as `prose-goes-behind-the-icon`, one row higher.

          Worth keeping in mind if a bar is ever wanted here again: with
          several bags on the counter it would have had to name all of them,
          which is a list, and the table is already the list. */}
      {/* SAID ON ARRIVAL, WHERE IT COSTS NOTHING.
          A drawer is a thing a cashier opens at the start of a run, and at a
          branch being onboarded nobody has told them it exists — so the first
          they heard of it was a refusal at the payment, with a queue. Here it
          is one line at the top of an empty till, before anything has been
          scanned, and the button is the whole of what it asks for. */}
      {tab === "till" && drawerOpen === false && (
        <div className="till-nodrawer">
          <div>
            <b>No drawer is open on this till.</b>
            <span>
              {" "}You can scan and price as normal; money cannot be taken until
              a drawer is open, so that what you take belongs to your own count.
            </span>
          </div>
          {/* A LINK, NOT A BUTTON, AND THE PHARMACY CHOSE IT KNOWING WHY.
              Asked for: "THIS CARD IN THE TILL PAGE SHOULD BE 2X THINNER
              WHICH MEANS ITS HEIGHT SHUOLD BE HALF OF WHAT IT IS RIGHT NOW."
              Measured at 1280x720, the card was 66px: 8px of padding either
              side, the sentence on ONE line at 16px, and a 40px button. The
              button was the card. Trimming padding moved it to 58; `small`
              took the button to the system's 32px floor and the card to 42.
              42 is as thin as a card with a tappable control can be -
              `--control-sm` is 32px and controls are sized by the system, not
              the page (`one-control-one-height`).
              So half means the control stops being a control. That is a real
              cost at a counter - a link is a smaller target than a button and
              the till is where that matters most - so it was put to the
              pharmacy rather than decided here, with both heights measured,
              and the thinner one was chosen. The words are untouched: this is
              a warning, and a warning's sentence stays on screen
              (`prose-goes-behind-the-icon` exempts exactly this case).
              The drawer is still openable the ordinary way from Cash Office
              and from the payment dialog, so this is a shortcut rather than
              the only road to it. */}
          <button className="btn-link" onClick={() => setOpeningDrawer(true)}>
            Open the drawer
          </button>
        </div>
      )}
      {collectingOn && account && (
        <div className="modal-backdrop" role="dialog" aria-modal="true"
             aria-label={`Take a payment against ${account.name}`}
             onClick={(e) => {
               if (e.target === e.currentTarget) setCollectingOn(false);
             }}>
          <div className="modal">
            <ModalClose onClose={() => setCollectingOn(false)} />
            <h2>Take a payment</h2>
            <p className="muted">
              Against {account.name}, who owes {money(account.balance)}. This
              is its own receipt and does not go on the sale in the basket.
              It clears the oldest bills first.
            </p>
            <div className="field">
              <label htmlFor="owed-amount">Amount</label>
              <input id="owed-amount" type="number" step="0.01" autoFocus
                     value={owedTaking.amount}
                     onChange={(e) => setOwedTaking(
                       { ...owedTaking, amount: e.target.value })}
                     onKeyDown={(e) => { if (e.key === "Enter") takeOwed(); }} />
              {/* MORE THAN IS OWED IS ALLOWED, and said rather than stopped:
                  the server keeps the difference on the account as credit,
                  and a customer handing over a round note is the ordinary
                  way that happens. */}
              {Number(owedTaking.amount) > account.balance + 0.005 && (
                <div className="muted small">
                  That is more than the {money(account.balance)} owed. The
                  difference stays on the account as credit.
                </div>
              )}
            </div>
            <div className="field">
              <label htmlFor="owed-method">How</label>
              <Select
                id="owed-method" ariaLabel="How the payment was made"
                value={owedTaking.method}
                onChange={(v) => setOwedTaking({ ...owedTaking, method: v })}
                options={[
                  { value: "cash", label: "Cash" },
                  { value: "card", label: "Card" },
                  { value: "mobile_money", label: "Mobile money" },
                  { value: "bank_transfer", label: "Bank transfer" },
                ]} />
            </div>
            <div className="field">
              <label htmlFor="owed-ref">Reference</label>
              <input id="owed-ref" value={owedTaking.reference}
                     placeholder="A confirmation or slip number, if there is one"
                     onChange={(e) => setOwedTaking(
                       { ...owedTaking, reference: e.target.value })}
                     onKeyDown={(e) => { if (e.key === "Enter") takeOwed(); }} />
            </div>
            <div className="modal-actions">
              <button className="btn" onClick={() => setCollectingOn(false)}>
                Cancel
              </button>
              <button className="btn primary"
                      disabled={takingOwed || !(Number(owedTaking.amount) > 0)}
                      onClick={takeOwed}>
                {takingOwed ? "Taking…" : "Take the payment"}
              </button>
            </div>
          </div>
        </div>
      )}
      {openingDrawer && (
        <div className="modal-backdrop" role="dialog" aria-modal="true"
             aria-label="Open the drawer"
             onClick={(e) => {
               if (e.target === e.currentTarget) setOpeningDrawer(false);
             }}>
          <div className="modal od-modal">
               <ModalClose onClose={() => setOpeningDrawer(false)} />
            <h2>Open the drawer</h2>
            <OpenDrawer
              compact
              onOpened={async () => {
                setDrawerOpen(true);
                setOpeningDrawer(false);
                /* Straight on to the payment that was refused. The basket was
                   never touched, so this is the click the cashier meant to
                   make before the till stopped them. */
                if (cart.length) completeSale();
              }} />
          </div>
        </div>
      )}
      <div className={`page-head${tab === "till" ? " till-head" : ""}`}>
        <div>
          {/* THE HEADING SAYS WHICH OF THE THREE SCREENS THIS IS.
              All three said "Front Shop" and then one line about barcode
              scanning and EFTPOS, which is a description of the module rather
              than of the screen: on the register it sat above 4,292 settled
              sales and named four features, none of which is what you came
              there to do. The register is a different thing from the till and
              is now titled as one, with the size of it stated beside the name
              the way every other list in the product states it — that is the
              first question anybody has about a register and it was answered
              four inches further down, inside the pager. */}
          <h1>
            {tab === "history" ? "Till register" : "Front Shop"}
            {tab === "history" && historyMeta && historyMeta.total > 0 && (
              <span className="page-count">
                {historyMeta.total.toLocaleString()}
              </span>
            )}
          </h1>
          {tab === "history" ? (
            <div className="sub">
              Every sale this counter has settled, newest first.
              {" "}Open one to see what was in it and reprint the slip.
            </div>
          ) : tab !== "till" && (
            <div className="sub">Barcode scanning, loyalty, airtime, medical aid claiming &amp; EFTPOS</div>
          )}
        </div>
        <div className="page-actions">
          {/* ON THE TILL AND NOWHERE ELSE, because this is where the person
              who needs it is standing. A cashier wanting the drawer open for
              a reason that is not a sale is at this screen with a customer
              in front of them; a cash office two clicks away is a drawer
              opened with a key. */}
          {tab === "till" && <NoSale className="btn secondary" />}
          {/* History is where you go to look something up, not a place the till
              sits. Same shape as the dispensary's own history button, so the two
              counters behave alike. */}
          <button className="btn secondary"
                  onClick={() => setTab(tab === "history" ? "till" : "history")}>
            <ClockCounterClockwise size={15} />
            {tab === "history" ? "Back to the till" : "History"}
          </button>
        </div>
      </div>

      {/* One switch, not a row of tabs.
          Taking money and settling what the dispensary sent over are the two
          states of a till, and a cashier is always in one of them wanting the
          other. A tab bar makes you read three labels and pick; a switch says
          where you are and what one press does. It carries the count, because
          how many are waiting is the reason to press it. */}
      {tab !== "history" && (
        <div className="till-switch">
          <button className="btn secondary"
                  onClick={() => setTab(tab === "till" ? "pending" : "till")}>
            {tab === "till" ? (
              <>Awaiting payment{pending.length > 0 && <span className="btn-count">{pending.length}</span>}</>
            ) : (
              <>Back to the till</>
            )}
          </button>
          {/* HOW MANY, AND HOW MUCH. The count was here and the money was
              not, so the one question a manager walking past the till asks —
              how much is sitting unpaid — had to be answered by adding up a
              column by eye. And the list is the twenty newest, so on a busy
              afternoon the count was a floor rather than a figure; it says
              "at least" when it is one of those. */}
          {/* THE WHOLE LIST, NOT THE PAGE OF IT.
              This counted and totalled the twenty rows it had fetched and
              ended the sentence "in all", so a counter waiting on 194 bags
              read "At least 20 ... 413.60 in all". Both halves were wrong and
              the second claimed to be complete. `waiting` is answered from
              every unpaid bag this branch can see; the page under it stays
              capped, because fetching four hundred sales with their tenders
              to draw twenty of them is slow when somebody is at the counter.
              Where the summary could not be read it falls back to the page
              and says "at least", rather than printing a figure it cannot
              stand behind. */}
          <span className="muted small">
            {tab === "till"
              ? (pendingUnknown
                  ? "What is waiting to be settled could not be read"
                  : (waiting ? waiting.count : pending.length)
                    ? waiting
                      ? `${waiting.count} dispensary sale`
                        + `${waiting.count === 1 ? "" : "s"} waiting to be `
                        + `settled, ${money(waiting.owed)} in all`
                      : `At least ${pending.length} dispensary sale`
                        + `${pending.length === 1 ? "" : "s"} waiting to be `
                        + `settled, ${money(waitingFor)} on this page`
                    : "Nothing is waiting to be settled")
              : "Ringing up over the counter"}
          </span>
          {/* AND A WAY TO WALK THE REST OF THEM.
              Until now the only route to the twenty-first bag was the search
              box, which needs the name of a bag the cashier cannot see - or
              "Show all", which fetched two hundred sales with their tenders
              to draw twenty, and was still a wall at the two hundred and
              first because that is where `list_sales` caps.

              SAYING WHERE YOU ARE IS HALF OF IT. "21-40 of 194" is the
              sentence that makes the two buttons mean something; without it
              Older and Newer are a pair of arrows into an unknown length,
              and a cashier cannot tell whether the bag they want is one page
              back or nine. The count is `waiting`, which is answered from
              the whole list and not from this page. */}
          {/* THE PAGER STOOD HERE AND IS NOW BESIDE THE LIST.
              This tab carries the summary sentence about what is
              waiting and no rows at all, so controls for walking
              through pages were drawn where there was nothing to
              walk. The table lives on the "pending" tab; the pager
              went with it. */}

          {/* THE LAST SLIP, AGAIN, FROM WHERE THE TILL ALREADY IS.
              Far right of this line, which is the one piece of furniture on
              the screen that is on both of the till's two states - so the
              reprint is in the same place whether somebody is ringing up or
              settling what the dispensary sent over. It names the invoice it
              will print, because a button that prints "the last one" without
              saying which is a button nobody presses twice in a row with any
              confidence. */}
          <BusyButton className="btn secondary small till-reprint"
                      disabled={!lastPaid}
                      title={lastPaid
                        ? `Print ${lastPaid.sale_number} again`
                        : "Nothing has been settled at this till yet, so "
                          + "there is no slip to print"}
                      onClick={() => {
                        if (!lastPaid) return undefined;
                        // The promise is handed back rather than swallowed:
                        // BusyButton spins on it, so the slip being prepared
                        // is visible on the button that was pressed.
                        return labelRun.sendReceipt(lastPaid, pharmacy)
                          .then((complaint) => {
                            if (complaint) toast.warn(complaint);
                          });
                      }}>
            <Printer size={13} weight="bold" /> Print
          </BusyButton>
        </div>
      )}

      {tab === "pending" ? (
        /* `pos-pending` so the page can give this pane the height that is
           left and let its TABLE scroll rather than the page. `card` alone
           is used five times in this file and could not be targeted. */
        <div className="card pos-pending">
          {/* FIND THE BAG, RATHER THAN RECOGNISE IT.
              A dispensary sale arrives here as a bag with a label on it, and
              the label carries the script number. The list was the twenty
              newest with no way to search them, so a cashier holding RX260900015
              had to know which customer it belonged to and spot the name. */}
          <div className="toolbar">
            <input type="search" id="pos-find" value={pendingQ}
                   aria-label="Find a sale by script number, claim number, invoice number or name"
                   placeholder="Scan or type a script, claim or invoice number, or a name…"
                   onChange={(e) => setPendingQ(e.target.value)} />
            {pendingQ.trim() !== "" && (
              <button type="button" className="btn secondary"
                      onClick={() => setPendingQ("")}><Eye size={14} weight="bold" /> Show everything</button>
            )}
            {/* THE PAGER BELONGS BESIDE THE LIST IT PAGES.
                It was built onto the Till tab, which carries the summary
                sentence about what is waiting and no rows at all - so it was
                drawn where there was nothing to page and absent from the one
                screen that lists the bags. The strapline reads `tab ===
                "till"` quite correctly and I copied the condition without
                checking which tab holds the table.
                Only where there is more than a page: a counter with eleven
                bags waiting should not be given controls for a second page
                that does not exist. */}
            {!showAllPending && !pendingQ.trim()
              && waiting && waiting.count > PENDING_PAGE && (
              <span className="till-pager">
                <button type="button" className="linkish small"
                        disabled={pendingPage === 0}
                        title="The bags settled most recently"
                        onClick={() => setPendingPage((n) => Math.max(0, n - 1))}>
                  Newer
                </button>
                <span className="muted small">
                  {pendingPage * PENDING_PAGE + 1}
                  {"\u2013"}
                  {pendingPage * PENDING_PAGE + pending.length} of {waiting.count}
                </span>
                {/* Older stops at the end rather than walking off it onto an
                    empty table, which reads as a fault. */}
                <button type="button" className="linkish small"
                        disabled={(pendingPage + 1) * PENDING_PAGE
                                  >= waiting.count}
                        title="Bags that have been waiting longer"
                        onClick={() => setPendingPage((n) => n + 1)}>
                  Older
                </button>
                <button type="button" className="linkish small"
                        title={"Every bag at once, for settling several "
                               + "together. Slower, and it stops at 200."}
                        onClick={() => { setPendingPage(0);
                                         setShowAllPending(true); }}>
                  Show all {waiting.count}
                </button>
              </span>
            )}
            {showAllPending && !pendingQ.trim() && (
              <button type="button" className="linkish small"
                      onClick={() => { setShowAllPending(false);
                                       setPendingPage(0); }}>
                Show the newest {PENDING_PAGE}
              </button>
            )}
          </div>
          <Refreshable
            loading={pendingLoading}
            hasData={pending.length > 0}
            /* SHAPED, not five bars at five typed widths. The Due column
               holds a figure with the scheme's share and what has already
               been handed over underneath it, so it ghosts as two lines and
               the table no longer lifts when the sales land. See
               `CellShape`. */
            skeleton={<TableSkeleton cols={5}
              headers={["Sale", "Customer", "Raised", "Due", ""]}
              shapes={["code", "text", "when", "money-lines", "actions"]} />}
          >
          <table>
            <thead><tr>
              {pick.head}<Th>Sale</Th><Th>Customer</Th><Th>Raised</Th><Th className="num">Due</Th><th className="actions" /></tr></thead>
            <tbody>
              {pending.map((s) => (
                <tr key={s.id}
                    /* THE ROW IS THE BUTTON.
                       Buttons at the right-hand end of a row, on a screen
                       somebody uses with a customer in front of them - and
                       the whole rest of the row, which is most of the target,
                       did nothing. Pressing it opens the same dialog Pay
                       opens, where the method is chosen, so the mouse goes to
                       the bag's name rather than across the screen to a word.
                       Everything that was already clickable inside the row
                       stays clickable: the links out to the sale and the
                       patient, the tick, and the buttons, which
                       `cameFromAControl` steps aside for. */
                    role={takeable(s) ? "button" : undefined}
                    tabIndex={takeable(s) ? 0 : undefined}
                    aria-label={takeable(s)
                      ? `Take payment on ${s.sale_number}` : undefined}
                    onClick={(e) => { if (!cameFromAControl(e.target)) openTake(s); }}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" && e.key !== " ") return;
                      if (cameFromAControl(e.target)) return;
                      e.preventDefault();
                      openTake(s);
                    }}
                    className={[settlingNow.has(s.id) ? "row-saving" : "",
                                takeable(s) ? "row-link" : "",
                                settleId === s.id ? "row-flag"
                                  : outWith[String(s.id)] ? "row-muted" : ""]
                               .filter(Boolean).join(" ")}>
                {pick.cell(s)}
                  <td className="mono">
                    <EntityLink kind="sale" id={s.id}>{s.sale_number}</EntityLink>
                    {settleId === s.id && <span className="muted small"> · just dispensed</span>}
                    {/* CALLED ABOUT, AND PUT OFF. The counter was rung about
                        this bag and whoever is at it chose to come back to it,
                        so it sits at the top of this list and says why it is
                        there. Without the word the row would simply be out of
                        date order, which reads as the sort being broken. */}
                    {tillCalls.isPutOff(s.id) && (
                      <span className="badge fresh" title={
                        "The counter was called about this one and it was left "
                        + "for later. Nothing has been taken."}>fresh</span>
                    )}
                    {/* Which script this bag is. It is what the cashier just
                        searched for or scanned, and answering in invoice
                        numbers alone is answering in a language they did not
                        ask in. */}
                    {s.rx_number && (
                      <div className="cell-note" title={`Dispensed against ${s.rx_number}`}>
                        {s.rx_number}
                      </div>
                    )}
                    {/* WHAT THE PATIENT TOLD THE DISPENSER, on the row where
                        somebody is about to press Cash.
                        Not a decision and not a restriction: the cashier takes
                        whatever is actually handed over and the till records
                        that. This saves the thirty seconds of finding out that
                        the card machine is needed after the bag is already on
                        the counter. Drawn only when somebody said - most
                        scripts say nothing, and a row that always carries a
                        line is a row nobody reads. */}
                    {/* EXCEPT THE ONE ANSWER THAT IS NOT A WAY OF PAYING
                        HERE. Most of these bags say "medical aid", because
                        that is what the patient told the dispenser — and a
                        claim is not a tender this till accepts. The scheme's
                        share has already come off the figure in the next
                        column, so printing it told a cashier to reach for
                        something that does not exist and said nothing about
                        the money they are actually collecting. See
                        CLAIM_IS_NOT_A_TILL_TENDER. */}
                    {s.agreed_payment && s.agreed_payment !== "medical_aid" && (
                      <div className="cell-note"
                           title="What the patient said at the dispensary. The till still records what is actually paid.">
                        said {AGREED_LABELS[s.agreed_payment] ?? s.agreed_payment}
                      </div>
                    )}
                    {/* On a driver's account. Said on the row, because the row
                        is where somebody is about to press Cash. */}
                    {outWith[String(s.id)] && (
                      <div className="muted small">
                        out with {outWith[String(s.id)].driver} ·{" "}
                        {outWith[String(s.id)].waybill_number}
                      </div>
                    )}
                  </td>
                  <td>
                    <EntityLink kind="patient" id={s.patient?.id}>
                      {s.patient ? `${s.patient.first_name} ${s.patient.last_name}` : "Walk-in"}
                    </EntityLink>
                  </td>
                  <td className="muted">{fmtDateTime(s.created_at)}</td>
                  {/* The gross, and underneath it what the customer actually
                      pays. A cashier reading only the total asks a scheme
                      member for the funder's money as well as their own. */}
                  <td className="num">
                    <b>{money(patientOwes(s))}</b>
                    {schemeShare(s) > 0.005 && (
                      /* THE SCHEME'S SHARE FIRST, AND NAMED.
                         It read "of 13.80 · 12.30 on the scheme", which
                         leads with the figure the cashier must NOT ask for
                         and makes them read to the end of the line to find
                         out which number is which. Asked for the other way
                         round, and it is the right way round: the thing
                         worth knowing is who is covering what.

                         "pays" rather than "paid", which is the one word
                         changed from the request. An accepted claim has been
                         adjudicated and not remitted - the money arrives
                         with a remittance weeks later - and a till that says
                         a scheme has PAID is a till that disagrees with the
                         debtors report. */
                      <div className="muted small">
                        Scheme pays {money(schemeShare(s))} · Claimed{" "}
                        {money(s.total)}
                      </div>
                    )}
                    {/* WHAT THEY ALREADY HANDED OVER, said on the row.
                        This list carries part-paid sales deliberately, and
                        until the figure above came net of them a cashier
                        collecting a balance was shown the whole bill again.
                        Saying the figure without saying why it is smaller
                        than the invoice is the same trap one step along. */}
                    {collectedOn(s) > 0.005 && (
                      <div className="muted small">
                        {money(collectedOn(s))} already paid
                      </div>
                    )}
                    {/* WHY THE FIGURE IS NOT THE ONE ON THE FUNDER'S
                        PAPERWORK. A patient holding a statement that says
                        7.37 beside a till asking for 7.40 queries it, and the
                        cashier is entitled to the answer on the same row
                        rather than in a column somebody has to go and find. */}
                    {Math.abs(roundedBy(s)) > 0.005 && (
                      <div className="muted small">
                        rounded {roundedBy(s) > 0 ? "up" : "down"}{" "}
                        {money(Math.abs(roundedBy(s)))}
                      </div>
                    )}
                    {/* `wrap`, which is this stylesheet's own way of opting a
                        cell's contents back into prose: without it the
                        sentence inherits `white-space: nowrap` from `main td`
                        and is cut off at the column edge with no ellipsis to
                        say so. */}
                    {wholeBillBecause(s) && (
                      <div className="small tone-warn wrap"
                           title={wholeBillBecause(s)!.why}>
                        {wholeBillBecause(s)!.says}
                      </div>
                    )}
                  </td>
                  <td className="actions">
                    {/* No "Claim aid" button: the claim was raised when the
                        script was dispensed. What is left here is collecting
                        the levy, in whatever the customer is paying with. */}
                    {/* One step, not a form. Each opens already set to that
                        method with the amount filled in, so the common case is
                        still one press. The question is only asked where the
                        answer cannot be guessed: which currency, which wallet,
                        which bank. Settling outright recorded one word, and a
                        drawer counted at five o'clock cannot be matched to a
                        day of sales that each said "cash". */}
                    {/* A sale a driver is out with is not settled here. The
                        driver collects at the door and hands it in, and that
                        hand-in is what settles it. A cashier taking it as
                        well collects the same money twice. */}
                    {settlingNow.has(s.id) ? (
                      <span className="row-doing">Taking the money…</span>
                    ) : outWith[String(s.id)] ? (
                      <span className="badge warn" title={
                        `${outWith[String(s.id)].driver} is to collect `
                        + `${money(outWith[String(s.id)].cod_amount)} at the door. `
                        + `It settles when they hand it in.`}>
                        <Truck size={11} weight="fill" /> on{" "}
                        {outWith[String(s.id)].driver}&rsquo;s account
                      </span>
                    ) : nothingToCollect(s) ? (
                      /* THE FUNDER SETTLED IT. There is no money to take, so
                         there is nothing to offer four ways of taking. See
                         `handOverAndPrint`. */
                      <button className="btn secondary small"
                              title="The scheme covers this in full. Hand it over, print the slip, and it moves to the register."
                              onClick={() => void handOverAndPrint(s)}>
                        <Printer size={13} weight="bold" /> Print
                      </button>
                    ) : (
                      <>
                    {/* ONE BUTTON, NOT THREE WAYS OF PAYING.
                        Cash, Card and Mobile each opened the SAME dialog with
                        a different method pre-chosen - and that dialog carries
                        every method as a control of its own, so the row was
                        asking a question the next screen asks again. Three
                        buttons wide enough to read, times three, is what
                        pushed `Round` off the right-hand edge of a 1280 screen
                        and left it rendering as "R". Asked for from the
                        counter: "it was stupid to list them in the awaiting
                        payment list action buttons, we could have just put a
                        'pay' button".

                        Cash stays the method it opens on, because it is what
                        most of these are settled with and the dialog is one
                        tap from the others. */}
                    <button className="btn secondary small"
                            title={`Take the ${money(patientOwes(s))} on `
                                   + `${s.sale_number}`}
                            onClick={() => setSettling({ sale: s, method: "" })}>
                      Pay
                    </button>{" "}
                    {/* ADD MORE TO THIS BILL, FROM THE LIST THE BILL IS IN.
                        The till has always been able to put goods onto a bag
                        that is already waiting - `addingTo`, and the whole
                        "Add to RX…" bar at the top of the till - and the only
                        way in was a URL. So a shortfall and a bar of
                        chocolate could be put on one bill by the software and
                        not by the person at the counter, who searched the
                        script, found it, and was offered only a way to settle
                        it on its own. Asked for in exactly those words.

                        A part-paid bag takes additions too: what is owed goes
                        up by what is added, which is the arithmetic the
                        customer is expecting. */}
                    <button className="btn small secondary"
                            title={"Put this bag on the till and ring more "
                                   + "goods onto the same bill"}
                            onClick={() => void startAdding(s)}>
                      Add
                    </button>{" "}
                    {/* NO "PART" BUTTON. It opened a second dialog that asked
                        the same questions as the payment dialog in a different
                        layout, to do a thing the payment dialog was refusing
                        for no reason - a customer with forty of the sixty is
                        not a different kind of payment, it is this payment for
                        less. `Pay` now takes whatever is actually handed over
                        and says what stays owing. The row's job is to open the
                        dialog; the dialog's job is the money. */}
                    {/* ROUNDING IT HERE TOO. The dispenser settles most of
                        these, but a counter sale has no dispenser and a bag
                        that arrived exact is still paid in notes. Same dialog,
                        same bound, same record. */}
                    <button className="btn small ghost"
                            title="Ask for a round figure instead of this one"
                            onClick={() => setRoundingSale(s)}>
                      Round
                    </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
                {pick.bar}
      </table>
          {pendingUnknown && !pendingLoading && (
            <div className="empty">
              <b>This list could not be read</b>
              <p data-said>
                Nothing here says every invoice has been settled. Reload the
                page before telling anybody their sale is paid for.
              </p>
            </div>
          )}
          {!pendingUnknown && pending.length === 0 && !pendingLoading && (
            <div className="empty">
              <b>Nothing awaiting payment</b>
              <p>
                Every invoice raised at the dispensary has been settled. Sales
                sent here from a dispensing appear the moment they are made.
              </p>
            </div>
          )}
          </Refreshable>
        </div>
      ) : tab === "history" ? (
        /* THE REGISTER.
         *
         * It was a search box, a `limit=50` and five columns, which is a list
         * rather than a register: it could not be narrowed to a day, could not
         * be narrowed to how the money came in, said nothing about how much
         * there was, and showed the newest fifty of however many with nothing
         * admitting it — so on a pharmacy taking two hundred sales a day it
         * covered the last two and a half hours of trading and looked complete.
         *
         * Everything below it is `DataTable` doing what it already does for
         * nine other screens: the density control, the ticking, the export of
         * what was ticked, the skeleton drawn from the column definitions, and
         * the one pager. The page's own job is the three filters above it and
         * the five columns. */
        <div className="pos-history">
          <DataTable<Sale>
            rows={history}
            loading={historyLoading}
            rowKey={(h) => h.id}
            rowHref={(h) => `/sales/${h.id}`}
            exportName="till-register"
            select={{ noun: "sale" }}
            initialSort={{ key: "created_at", dir: "desc" }}
            server={historyMeta ? {
              total: historyMeta.total,
              page: historyMeta.page,
              pages: historyMeta.pages,
              per_page: historyMeta.per_page,
              showing_from: historyMeta.showing_from,
              showing_to: historyMeta.showing_to,
              onPage: setHistoryPage,
              onPerPage: setHistoryPer,
            } : undefined}
            toolbar={
              <>
                <input className="page-search" value={historyQ}
                       onChange={(e) => setHistoryQ(e.target.value)}
                       placeholder="Invoice, script or claim number, or customer" />
                {/* WHICH DAYS. Chips rather than two date boxes: the question
                    a till asks about its own register is almost always one of
                    these five, and a pair of calendars makes somebody pick two
                    dates to ask it. A real date range belongs in the reports,
                    which have one. */}
                <div className="seg" role="group" aria-label="Which days">
                  {[["", "All"], ["today", "Today"], ["yesterday", "Yesterday"],
                    ["7d", "Last 7 days"], ["30d", "Last 30 days"],
                    ["month", "This month"], ["lastmonth", "Last month"],
                    ["custom", "Dates"]].map(
                    ([key, label]) => (
                      <button key={key} type="button"
                              className={historyWhen === key ? "on" : ""}
                              aria-pressed={historyWhen === key}
                              onClick={() => {
                                setHistoryWhen(key);
                                // A chip and a typed range are the same
                                // question asked two ways, so choosing one
                                // puts the other down.
                                if (key !== "custom") {
                                  setHistoryFrom(""); setHistoryTo("");
                                }
                              }}>
                        {label}
                      </button>
                    ))}
                </div>
                {/* THE TWO DATES, ONLY WHEN THEY WERE ASKED FOR. The product's
                    own calendar, not the browser's: a native date box is drawn
                    three different ways and the desktop app draws the fourth.
                    Either end on its own is a real question - everything from
                    the 3rd, everything up to the 17th - so neither is
                    required. */}
                {historyWhen === "custom" && (
                  <span className="pos-history-dates">
                    <DateField value={historyFrom} ariaLabel="Sales from"
                               placeholder="From"
                               onChange={(e) => { setHistoryFrom(e.target.value);
                                                  setHistoryWhen("custom"); }} />
                    <span className="muted small">to</span>
                    <DateField value={historyTo} ariaLabel="Sales up to and including"
                               placeholder="To" min={historyFrom || undefined}
                               onChange={(e) => { setHistoryTo(e.target.value);
                                                  setHistoryWhen("custom"); }} />
                  </span>
                )}
                {/* AND IT LEAVES AS A FILE, for exactly the days on screen.
                    The ticked-rows export in the bar below can only take what
                    is on this page - twenty-five of three hundred - which is
                    not what "export my week" means. This one asks the server
                    the same question the screen asked and hands back the lot,
                    as Excel, PDF or CSV. */}
                <ExportButton
                  dataset="till-register"
                  label="Export"
                  title="Every sale the register is showing, as a file"
                  params={{
                    q: historySearch.trim(),
                    method: historyMethod,
                    since: historyRange(historyWhen).since,
                    until: historyRange(historyWhen).until,
                  }} />
                {/* HOW THE MONEY CAME IN, which is the question asked when the
                    drawer does not balance: show me the cash. Read off the
                    tenders server-side, so it means the same thing the How
                    column says. Deliberately no "split" — see howPaid.ts. */}
                <Select
                  value={historyMethod}
                  onChange={setHistoryMethod}
                  ariaLabel="How it was paid"
                  options={[
                    { value: "", label: "Any payment" },
                    { value: "cash", label: "Cash" },
                    { value: "card", label: "Card" },
                    { value: "mobile_money", label: "Mobile money" },
                    { value: "medical_aid", label: "Medical aid" },
                    { value: "loyalty", label: "Points" },
                    /* NO "ON ACCOUNT" HERE, and it was offered for a day.
                       This register is the sales that have been SETTLED, and a
                       sale put on somebody's account has not been — every one
                       of the 2,512 in the pharmacy this was measured against
                       is `pending` or `credited`, so the option could never
                       match a single row. An option that always answers
                       "nothing" is worse than no option: it reads as a fault
                       in the filter. What is owed on account is Money Owed,
                       which is a different screen because it is a different
                       question. */
                  ]}
                />
                {/* WHAT IT ALL CAME TO. The whole filtered set, not this page:
                    somebody narrowing the register to today and cash is asking
                    how much cash came in today, and summing the page would
                    have answered with a figure that changed when they turned
                    over. */}
                {historyMeta && historyMeta.total > 0 && (
                  <span className="muted small pos-history-sum">
                    <b>{money(historyMeta.takings)}</b> taken
                    {historyWhen || historyMethod || historySearch.trim()
                      ? " on what is shown" : " in all"}
                  </span>
                )}
              </>
            }
            columns={[
              /* ONE BILL FOR TWO COUNTERS, MARKED IN THE REGISTER.
                 Asked for from the till: "in the history logs you could then
                 find a way of showing the history that it was an agregated
                 billing [rx + otc products]".

                 It is a fact about the invoice, so it is on the invoice, and
                 it is read off the lines rather than stored as a flag - the
                 lines are what it means. The hover gives both halves and the
                 row opens on the itemised page, because a badge that says
                 "there are two things in here" and will not say what they are
                 is an invitation to go and count.

                 Never on a sale whose lines are not identified: see
                 `billingMix`. An imported sale is not called a mixed bill on
                 the strength of a column nobody wrote. */
              { key: "sale_number", header: "Invoice", shape: "code",
                sortable: false,
                render: (h) => {
                  const mix = billingMix(h);
                  return (
                    <span className="pos-invoice-cell">
                      <span className="mono">{h.sale_number}</span>
                      {mix.aggregated && (
                        <span className="badge muted"
                              title={`One bill for both: ${money(mix.rxTotal)} `
                                + `dispensed against `
                                + `${h.rx_number || "a script"} and `
                                + `${money(mix.shopTotal)} of shop goods. `
                                + "Open it for every line."}>
                          Rx + shop
                        </span>
                      )}
                    </span>
                  );
                },
                value: (h) => h.sale_number },
              { key: "patient", header: "Customer", shape: "text",
                sortable: false,
                render: (h) => (h.patient
                  ? <span className="tone-person">
                      {h.patient.first_name} {h.patient.last_name}
                    </span>
                  : <span className="muted">Walk-in</span>),
                value: (h) => (h.patient
                  ? `${h.patient.first_name} ${h.patient.last_name}`
                  : "Walk-in") },
              /* WHEN, IN THE WORDS SOMEBODY WOULD SAY.
                 This printed "1 Nov 2026, 09:46" on every row, which is
                 correct, is the same nineteen characters each time, and makes
                 the reader do the subtraction to find where Friday ends and
                 Monday begins. The whole timestamp is on the hover, because a
                 word is better to read and worse to quote. See `whenWords`. */
              { key: "created_at", header: "Taken", shape: "when",
                sortable: false,
                render: (h) => (
                  <span className="muted" title={fmtDateTime(h.created_at)}>
                    {whenWords(h.created_at)}
                  </span>),
                value: (h) => h.created_at ?? "" },
              /* How it was settled, which is the question asked when the
                 drawer does not balance — so it names what the CUSTOMER
                 handed over, never "split". The scheme's share is a fact
                 already stated with the scheme's own name beside it; the word
                 "split" on top of that hid the only thing this column is for.
                 See howPaid.ts. */
              { key: "how", header: "How", shape: "badge", sortable: false,
                render: (h) => <PaidBadge sale={h} />,
                value: (h) => howItWasPaid(h) },
              { key: "total", header: "Total", align: "right", shape: "money",
                sortable: false,
                render: (h) => <b>{money(h.total)}</b>,
                value: (h) => h.total,
                total: (h) => h.total,
                totalRender: (sum) => <b>{money(sum)}</b> },
              /* REPRINTING IS WHAT A REGISTER IS OPENED FOR.
                 A customer comes back for the slip, and the way to give them
                 one was: find the sale, open it, find the printer button on
                 the detail screen, print, go back. Five steps for the single
                 commonest reason anybody looks at this list at all - and the
                 row's own strapline has been promising "open one to reprint
                 the slip" the whole time, which is an instruction rather than
                 an action.
                 `stopPropagation` because the row is a link to the sale: a
                 press here is a reprint, not a navigation, and without it the
                 screen would change underneath the printer. */
              { key: "print", header: "", shape: "actions", sortable: false,
                align: "right", value: () => "",
                render: (h) => (
                  <>
                  <button type="button" className="btn ghost small"
                          title={`Print the slip for ${h.sale_number} again`}
                          aria-label={`Print the slip for ${h.sale_number} again`}
                          onClick={(e) => {
                            e.stopPropagation();
                            e.preventDefault();
                            void labelRun.sendReceipt(h, pharmacy).then((complaint) => {
                              if (complaint) toast.warn(complaint);
                            });
                          }}>
                    <Printer size={13} weight="bold" />
                  </button>
                  {/* TAKING A SALE BACK, FROM THE PAGE IT IS ON.
                      The register is where somebody finds the sale that
                      should not have been rung up, and until now the only
                      route from here was to open the sale and look for it.
                      Not offered on one already reversed: `void` and
                      `credited` are the two words that mean cancelled, and
                      a button that would answer "there is nothing left to
                      reverse" is a button that should not be drawn. */}
                  {h.status !== "void" && h.status !== "credited" && (
                    <button type="button" className="btn ghost small is-danger"
                            title={`Take ${h.sale_number} back off the register`}
                            aria-label={`Reverse ${h.sale_number}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              e.preventDefault();
                              void reverseSale(h);
                            }}>
                      <ArrowUUpLeft size={13} weight="bold" />
                    </button>
                  )}
                  </>) },
            ]}
            empty={
              <>
                <b>{historyUnknown
                  ? "This till's sales could not be read"
                  : historySearch.trim() || historyMethod || historyWhen
                    ? "No sale matches that"
                    : "Nothing taken yet"}</b>
                <p>
                  {historyUnknown
                    ? "Nothing here is a statement about what has been taken. Do "
                      + "not count a float against it."
                    : historySearch.trim() || historyMethod || historyWhen
                      /* NAMES THE FILTERS THAT ARE ON, because the commonest
                         reason a register looks empty is a day filter nobody
                         remembers setting, and a screen that says "no sale
                         matches that" without saying what "that" is sends
                         somebody looking for a fault instead of for the
                         chip they left pressed. */
                      ? `Nothing was taken ${
                          historyWhen === "today" ? "today"
                            : historyWhen === "yesterday" ? "yesterday"
                            : historyWhen === "7d" ? "in the last seven days"
                            : historyWhen === "30d" ? "in the last thirty days"
                            : historyWhen === "month" ? "this month"
                            : historyWhen === "lastmonth" ? "last month"
                            : historyWhen === "custom"
                              ? (historyFrom && historyTo
                                  ? `between ${historyFrom} and ${historyTo}`
                                  : historyFrom ? `from ${historyFrom} onwards`
                                  : historyTo ? `up to ${historyTo}`
                                  : "in the dates picked")
                            : "at this till"}${
                          historyMethod ? ` ${paidBySays(historyMethod)}` : ""}${
                          historySearch.trim() ? ` matching "${historySearch.trim()}"` : ""}. `
                        + "Widen the days, or clear the search."
                      : "Every sale settled at this till appears here, newest first."}
                </p>
              </>
            }
          />
        </div>
      ) : (
      <div className="pos-layout till-dense">
        <div>
          <div className="card">
            {/* NO HEADING OVER THE SCAN BOX. It read "Scan or search" above a
                field whose own placeholder says "Scan a pack or a script, or
                type a product or Rx number" — the heading named two of the
                three things the box takes and the placeholder names all of
                them, so it was a line of chrome restating a worse version of
                the thing directly underneath it.

                The head went with it rather than being left empty: an empty
                `card-head` is still a row of padding above the only control on
                the busiest screen in the shop. */}
            <ScanBar
              context="pos"
              inputRef={scanRef}
              value={scan}
              onValueChange={setScan}
              onResolved={onScanned}
              onCorrect={onCorrected}
              /* A PACK THE CATALOGUE HAS NEVER HEARD OF, at a till, with a
                  customer holding it.
                  `AttachBarcode` records the reasoning for NOT giving the till
                  this: "a cashier mid-sale is not the person who decides what
                  the pharmacy stocks". That is right about a cashier, and the
                  capability is what says whether this is one. A pharmacist
                  working the counter has `stock.create` and gets the door; a
                  cashier does not have it and never sees it, so the rule it
                  was protecting is enforced by the thing that actually knows -
                  rather than by withholding the button from everybody.
                  What the door opens is deliberately not the catalogue form.
                  See QuickProduct. */
              onNew={session.can("stock.create")
                ? (code) => setAdding(code)
                : undefined}
              // It takes a script too, and has since `/api/scan` learned to
              // resolve one; the box just never said so and this screen never
              // acted on it. A placeholder that names two of the three things
              // it accepts is a feature nobody finds.
              placeholder="Scan a pack or a script, or type a product, Rx or claim number…"
              /* THE WHOLE SALE, ON ONE KEY.
                 Down and up walk whatever the box has found; Enter takes it.
                 And an Enter on an EMPTY box is the end of the basket - the
                 cashier has stopped putting things in it and the next thing
                 they were going to do is find the payment button. This is
                 that button. It does nothing on an empty basket, so a stray
                 Enter at an idle till opens nothing. */
              onKeys={(e) => {
                if (tillList.keys(e)) return true;
                if (e.key === "Enter" && !scan.trim()
                    && (cart.length > 0 || bags.length > 0)) {
                  e.preventDefault();
                  completeSale();
                  return true;
                }
                return false;
              }}
              cameraTitle="Scan items"
              // The basket travels with the camera. Scanning a trolley of
              // front-shop items without seeing what has gone in is how you
              // find out at the till that something scanned twice.
              cameraFeed={
                <>
                  <div className="scan-feed-head">
                    <span>Scanned items</span>
                    <span>{money(scanned)}</span>
                  </div>
                  {cart.length === 0 && (
                    <p className="muted" style={{ margin: 0 }}>
                      Point the camera at a barcode to start.
                    </p>
                  )}
                  {cart.map((l) => (
                    <div key={l.product.id} className="scan-feed-row">
                      <span>
                        <span className="tone-medicine">{l.product.name}</span>
                        {l.quantity > 1 && <b> ×{l.quantity}</b>}
                      </span>
                      <span className="mono">{money(lineEach(l) * l.quantity)}</span>
                    </div>
                  ))}
                </>
              }
              autoFocus
            />
            {/* A SCRIPT TYPED INTO THE TILL'S OWN BOX.
                Same place the product results appear, because it is the same
                question — what is this thing in my hand — and a second search
                box for scripts would make the cashier decide which kind of
                thing they are holding before they are allowed to look it up. */}
            {scriptHits.map((s, i) => (
              <div key={`rx${s.id}`}
                   className={`product-pick${tillList.row(i).className}`}
                   onMouseEnter={tillList.row(i).onMouseEnter}
                   onClick={() => { setSettling({ sale: s, method: "" }); setScan(""); }}>
                <span>
                  <b>{s.rx_number || s.sale_number}</b>{" "}
                  <span className="muted">
                    {s.patient ? `${s.patient.first_name} ${s.patient.last_name}` : "Walk-in"}
                    {s.status === "part_paid" ? " · part paid" : ""}
                  </span>
                </span>
                <span className="muted">
                  {money(patientOwes(s))} to pay
                  {/* AND THE OTHER THING A CASHIER WANTS WITH A SCRIPT NUMBER.
                      Finding the script here offered one outcome - settle it,
                      on its own - so somebody holding a shortfall AND a
                      chocolate had found exactly the right bag and could do
                      nothing with it but close it. Reported in those words.

                      `stopPropagation`, because the row itself settles: this
                      is the one place inside it that means something else. */}
                  <button type="button" className="btn small secondary set-beside"
                          title={"Put this bag on the till and ring more goods "
                                 + "onto the same bill"}
                          onClick={(e) => {
                            e.stopPropagation();
                            setScan("");
                            void startAdding(s);
                          }}>
                    Add to the till
                  </button>
                </span>
              </div>
            ))}
            {/* Only when NEITHER list has anything. This sentence over a
                list of packs is a box contradicting itself. */}
            {looksLikeAPaperNumber(scan) && scriptHits.length === 0
             && results.length === 0 && (
              <div className="pick-none">
                <span>
                  Nothing is waiting to be paid for on &ldquo;{scan.trim()}&rdquo;.
                  It is either settled already, or was never dispensed, or that
                  is not a script, invoice or claim number.
                </span>
              </div>
            )}
            {results.map((p, i) => (
              <div key={p.id}
                   className={`product-pick${tillList.row(scriptHits.length + i).className}`
                     + (p.counter_sale === false ? " is-not-for-the-till" : "")}
                   onMouseEnter={tillList.row(scriptHits.length + i).onMouseEnter}
                   /* A LINE THE TILL MAY NOT SELL IS SHOWN AND NOT ADDED.
                      The server used to leave these out of the answer
                      entirely, so typing the full name of a medicine with 9
                      on the shelf read "Nothing on file matches". It is
                      listed now, with what it is and where to take it, and
                      pressing it does nothing rather than basketing
                      something the sale will refuse. */
                   onClick={() => { if (p.counter_sale !== false)
                                      addToCart(p, 1, "hand"); }}>
                <span>
                  <b>{p.name}</b> {p.strength}
                  {p.category === "airtime" && <span className="badge set-beside">airtime</span>}
                  {p.schedule >= 5 && <span className="badge sched set-beside">{sched(p.schedule)}</span>}
                  {p.counter_sale === false && (
                    <span className="cell-note">{p.counter_note}</span>
                  )}
                </span>
                <span className="muted" title={p.category === "airtime" ? "" : shelfSays(p)}>
                  {/* THE BRANCH FIGURE, IN PACKS, BECAUSE THAT IS WHAT THE
                      ROW SELLS. This read `quantity_on_hand` - the whole
                      group, in loose units - so a search row said 3 about a
                      shelf at another branch, or 3 loose tablets of a pack of
                      30, and the till then declined the sale. Two wrong
                      units and the wrong branch, in one number. */}
                  {money(p.unit_price)} · {p.category === "airtime" ? "∞" : shelfShort(p)}
                  {/* THE FIGURE AND THE SHELF, SIDE BY SIDE, WITH A WAY TO
                      MAKE THEM AGREE. This is the moment the disagreement is
                      noticed — the count says none and the pack is in their
                      hand — and it is the only moment at which somebody both
                      knows the right answer and is looking at the wrong one.
                      Stops the row from being added to the basket, because the
                      row's own job is to add it and this is not that. */}
                  {p.category !== "airtime" && session.can("stock.adjust") && (
                    <button type="button" className="btn ghost sm till-fix"
                            title="Correct what the shelf says"
                            onClick={(e) => {
                              e.preventDefault(); e.stopPropagation();
                              setAdjusting(p);
                            }}>
                      <Stack size={13} weight="bold" /> Fix
                    </button>
                  )}
                </span>
              </div>
            ))}
            {/* NOTHING ON FILE UNDER WHAT WAS TYPED.
                The scan path has had this door for a while — see `onNew` on
                the ScanBar — but only a scan opened it, and a cashier who
                types "bottled water" and finds nothing got an empty list and
                no way forward. Same door, same dialog, same capability. */}
            {scan.trim().length >= 2 && results.length === 0
             && !looksLikeAPaperNumber(scan) && scriptHits.length === 0 && (
              <div className="pick-none">
                <span>
                  Nothing on file matches &ldquo;{scan.trim()}&rdquo;.
                </span>
                {session.can("stock.create") && (
                  <button type="button" className="btn secondary small"
                          onClick={() => setAddNamed(scan.trim())}>
                    <Plus size={14} weight="bold" /> Add it
                  </button>
                )}
              </div>
            )}
            {scanFailed && (
              <p data-said className="hint is-warn">
                That lookup could not be run, so this says nothing about whether
                the shop stocks it. Scan again.
              </p>
            )}
          </div>

          {/* The basket, ruled to the floor like the dispensary's script.
              Columns are drawn whether or not anything is in them, so a cashier
              can see where the next scan lands rather than reading an apology in
              the middle of an empty box. It scrolls inside itself, so a trolley
              of forty items never pushes the total off the screen. */}
          <div className="card sec till-basket">
            {/* THE HEAD LIVES INSIDE THE SCROLLER, WITH THE ROWS IT LABELS.
                It used to be a sibling of the list, and the two then measured
                themselves against different widths: the moment the basket had
                enough in it to scroll, the list lost fifteen pixels to the
                scrollbar and the head did not. Every column after the first
                slid left under a head that had not moved — which is why this
                looked right on an empty till and went wrong the instant a
                cashier scanned something.
                Inside, there is one width and one scrollbar for both. It also
                makes `position: sticky` mean something: outside the scroller
                there was nothing for the head to stick to, so the rule was
                inert and the head simply sat where it was put. */}
            <div className="till-lines">
              <div className="till-row till-row-head" aria-hidden="true">
                <span>Item</span>
                <span className="num">Qty</span>
                <span className="num">Price</span>
                <span className="num">Total</span>
                <span />
              </div>
              {/* THE SCRIPT, AS THE FIRST LINE OF THE BILL.
                  Asked for from the counter: "i thought after pressing add
                  you'd put the script on the top of the contents of the till
                  table, it should be the first item, and its cost will be
                  added to the total".

                  ONE LINE, AND NOT ITS MEDICINES, and that part is not a
                  shortcut. A till screen is angled at the shop and a
                  dispensed line discloses a diagnosis to whoever is next in
                  the queue - the same reason the printed slip collapses them
                  (see `isDispensing` in howPaid.ts). The quantity was decided
                  against a script, by a pharmacist, with the register entry
                  written, so there is nothing here for a cashier to edit
                  either. What a cashier needs is which bag, whose it is, and
                  what it wants - and that fits on one row.

                  NO REMOVE BUTTON ON IT, DELIBERATELY. Every other row here
                  can be taken off the basket; this one cannot, because it is
                  not on the basket - it is the bill the basket is being added
                  to. Letting go of it is a change of mode, and it lives with
                  the mode, on "Not this bag" above. */}
              {/* ONE ROW PER BAG, in the order they were put on the till.
                  This was `{addingTo && (...)}` - a single row for a single
                  bag - and the figure in it was `bagOwed`, which is now the
                  sum of all of them. Each row carries ITS OWN figure, because
                  a row showing a total is a row that lies about itself. */}
              {bags.map((bag) => (
                <div key={`bag-${bag.id}`} className="till-row is-rx">
                  <span className="till-name">
                    <span className="cell-text">
                      <span className="tone-script">
                        {bag.rx_number || bag.sale_number}
                      </span>
                      {bag.patient && (
                        <> · <span className="tone-person">
                          {bag.patient.first_name}{" "}
                          {bag.patient.last_name}
                        </span></>
                      )}
                    </span>
                    <span className="badge muted">Dispensary</span>
                  </span>
                  {/* Priced at the dispensary, against the script, so there is
                      no each-price and no count to show. Said in the cell
                      rather than left blank or filled with a dash. */}
                  <span className="num muted small">already</span>
                  <span className="num muted small">priced</span>
                  <span className="num"><b>{money(patientOwesOn(bag))}</b></span>
                  <span className="right">
                    {/* THE REAL ROUNDING DIALOG, on the bag, on the till.
                        `RoundToTill` asks for a figure inside the pharmacy's
                        bound, offers the exact figure back, and carries the
                        funder panel for a claim nobody has answered. The row
                        in Awaiting payment has opened it since it was written;
                        a bag that had been moved to the counter had nothing,
                        so rounding meant taking the bag off the till, going
                        back to the list, rounding it there and fetching it
                        again. Same dialog, same bound, same record. */}
                    <button className="btn small ghost"
                            title={"Ask for a round figure on "
                                   + (bag.rx_number || bag.sale_number)}
                            onClick={() => setRoundingSale(bag)}>
                      Round
                    </button>
                    {/* THE CELL THAT WAS EMPTY. "why do rx items added to the
                        table dont have the remove button ?" - because this
                        was `<span className="right" />`, a blank where every
                        other row carries a remove, and the only way off the
                        till was the bar above the table. Same control as the
                        basket rows, so it is the same gesture.

                        Nothing is written: the bag goes back to Awaiting
                        payment exactly as it was, because it never left. */}
                    <IconButton action="remove" danger
                      title={`Take ${bag.rx_number || bag.sale_number} off `
                             + "the till. It stays in Awaiting payment."}
                      onClick={() => dropBag(bag.id)} />
                  </span>
                </div>
              ))}
              {cart.map((l) => (
                /* A LINE THE SHELF CANNOT COVER IS MARKED ON THE LINE.
                   The panel beside the money lists these and the scan said it
                   out loud, but neither of those points at the row - so on a
                   basket of nine a cashier was told one line was short and
                   had to work out which. */
                <div key={l.product.id}
                     className={`till-row${l.product.category !== "airtime"
                       && l.quantity > onShelf(l.product) ? " is-short" : ""}`}>
                  <span className="till-name">
                    <span className="cell-text">{l.product.name} {l.product.strength}</span>
                    {l.product.schedule >= 3 && (
                      <span className="badge muted">{sched(l.product.schedule)}</span>
                    )}
                  </span>
                  <span className="num">
                    <input className="cell-input is-num" type="number" min={1}
                           id={`till-qty-${l.product.id}`}
                           aria-label={`Quantity of ${l.product.name}`}
                           value={l.quantity}
                           onFocus={(e) => e.currentTarget.select()}
                           /* AND BACK TO THE BOX. This is the end of one
                              line, and the beginning of the next is the scan
                              box - which is also where the scanner has to be
                              pointing before the next pack is passed over
                              it. Escape comes back the same way without
                              waiting for the number to be finished. */
                           onKeyDown={(e) => {
                             if (e.key !== "Enter" && e.key !== "Escape") return;
                             e.preventDefault();
                             scanRef.current?.focus();
                           }}
                           onChange={(e) => setCart(cart.map((c) => c.product.id === l.product.id
                             ? { ...c, quantity: Math.max(1, Number(e.target.value)) } : c))} />
                  </span>
                  {/* The price, edited where it is shown, exactly like the
                      quantity beside it. And it costs a code, because a price
                      changed at a counter with nobody named against it is how a
                      drawer goes short. */}
                  <span className={`num till-price${tillPricing === l.product.id ? " is-busy" : ""}`
                          + (l.price !== undefined ? " is-hand-set" : "")}
                        /* One click, like every other editable figure in
                           this product since the hover boxes came off them.
                           The instruction that used to be here - "Double-
                           click to change this price" - existed only because
                           the gesture was hidden; the asterisk beside a
                           hand-set figure is a FACT and stays. */
                        onClick={() => { if (priceEdit !== l.product.id) startPriceEdit(l); }}
                        onDoubleClick={() => startPriceEdit(l)}
                        title={l.price !== undefined
                          ? `Set by hand. The shelf price is ${money(l.product.unit_price)}.`
                          : undefined}>
                    {priceEdit === l.product.id ? (
                      <input className="cell-input is-num" type="number" min={0} step="0.01"
                             autoFocus
                             aria-label={`Price of ${l.product.name}`}
                             value={priceDraft}
                             onFocus={(e) => e.currentTarget.select()}
                             onChange={(e) => setPriceDraft(e.target.value)}
                             onKeyDown={(e) => {
                               if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); }
                               if (e.key === "Escape") {
                                 e.preventDefault(); setPriceEdit(null); setPriceDraft("");
                               }
                             }}
                             onBlur={() => commitPrice(l)} />
                    ) : (<>
                      {money(lineEach(l))}
                      {l.price !== undefined && <span className="rx-hand-set">*</span>}
                    </>)}
                  </span>
                  <span className="num"><b>{money(lineEach(l) * l.quantity)}</b></span>
                  <span className="right">
                    {/* THE COUNT IS CORRECTED WHERE THE PROBLEM IS NOTICED,
                        AND IT IS NOTICED IN TWO PLACES.
                        The search row has had this button for a while, which
                        covers the cashier who reads the figure before adding
                        the line. It does not cover the commoner case: the
                        basket is already built, the warning says one of the
                        lines will be declined, and the search results have
                        been cleared by the scan that followed. That cashier
                        had to find the medicine again to fix a figure about a
                        pack already on their counter.
                        Same dialog, same permission, same ceiling - a second
                        door onto it, in the place somebody is already
                        looking. */}
                    {l.product.category !== "airtime" && session.can("stock.adjust") && (
                      <button type="button" className="btn ghost sm till-fix"
                              title={`${shelfSays(l.product)}. Click to correct the count.`}
                              aria-label={`Correct the stock count for ${l.product.name}`}
                              onClick={() => setAdjusting(l.product)}>
                        <Stack size={13} weight="bold" />
                      </button>
                    )}
                    <IconButton action="remove" danger title="Remove from the basket"
                      onClick={() => setCart(cart.filter((c) => c.product.id !== l.product.id))} />
                  </span>
                </div>
              ))}
              <div className="till-waiting" aria-hidden="true"
                   onDoubleClick={() => scanRef.current?.focus()}>
                {Array.from({ length: 14 }).map((_, i) => (
                  <div key={`w${i}`} className="till-row till-row-empty">
                    <span>
                      {i === 0 && cart.length === 0 && (
                        <em className="till-hint">Scan an item, or press F2 to search</em>
                      )}
                    </span>
                    <span /><span /><span /><span />
                  </div>
                ))}
                <div className="till-row till-row-empty till-row-fill"><span /><span /><span /><span /><span /></div>
              </div>
            </div>
            {/* The table's own last row: what the columns above add up to. */}
            {(cart.length > 0 || bags.length > 0) && (
              <div className="till-foot">
                <span>{cart.reduce((n, l) => n + l.quantity, 0)} item
                  {cart.reduce((n, l) => n + l.quantity, 0) === 1 ? "" : "s"}
                  {/* The script is counted as what it is - one script - rather
                      than folded into the item count, which is a count of
                      things that went over the scanner. */}
                  {bags.length > 0 && ` + ${bags.length} script`
                    + `${bags.length === 1 ? "" : "s"}`}</span>
                <span className="till-foot-cell"><span>Subtotal</span><b>{money(total)}</b></span>
                {redeemValue > 0 && (
                  <span className="till-foot-cell"><span>Points</span><b>−{money(redeemValue)}</b></span>
                )}
                <span className="till-foot-cell is-lead"><span>Due</span><b>{money(payable)}</b></span>
              </div>
            )}
          </div>
        </div>

        <div>
          <div className="card">
            <h3>Customer / loyalty</h3>
            {/* THE ACCOUNT SITS ABOVE THE PATIENT, NOT INSTEAD OF IT. A
                hospital patient is both: a real person who took the medicine
                and an institution that pays for it, and the till needs to
                show both or somebody will think choosing one replaced the
                other. */}
            {account && (
              <div className="alert ok set-below">
                <div style={{ flex: 1 }}>
                  {/* The name opens the account, like every other name in
                      the product. A cashier who wants to know what else is
                      on it - and whether the last payment landed - should
                      not have to go and find the accounts screen. */}
                  <EntityLink kind="credit_account" id={account.id}>
                    {account.name}
                  </EntityLink>
                  <div className="muted small">
                    Account {account.account_number}
                    {account.balance > 0
                      ? ` · owes ${money(account.balance)}`
                      : " · owes nothing"}
                    {account.credit_limit != null
                      ? ` of ${money(account.credit_limit)}`
                      : ""}
                  </div>
                  {/* A WARNING, NOT A REFUSAL. Said here, where the decision
                      is being made, and said in full - a number on its own
                      leaves the cashier to work out whether it matters. */}
                  {account.credit_limit != null
                    && account.balance + payable > account.credit_limit + 0.005 && (
                    <div className="muted small">
                      This bill of {money(payable)} takes them past the{" "}
                      {money(account.credit_limit)} agreed on this account.
                      It will go through — say so to whoever decides, because
                      nothing here will stop it.
                    </div>
                  )}
                  {!account.usable && (
                    <div className="muted small">
                      This account is closed, so nothing further can go on it.
                      What is already owed can still be collected.
                    </div>
                  )}
                </div>
                {/* ONLY WHERE THERE IS SOMETHING TO PAY. On an account that
                    owes nothing this is a button that can only be refused,
                    and a closed account is still collectable - that is the
                    whole reason it stayed open to collections. */}
                {account.balance > 0.005 && (
                  <button type="button" className="btn ghost"
                          onClick={() => {
                            setOwedTaking({ amount: "", method: "cash",
                                            reference: "" });
                            setCollectingOn(true);
                          }}>
                    Take a payment
                  </button>
                )}
                {/* AND TAKING THE ACCOUNT OFF TAKES THE BILLING OFF WITH
                    IT, or the method would stay on an account that is no
                    longer named and the server would refuse the sale at the
                    one moment a queue is waiting. Only when it was this that
                    put it there: a cashier who chose On account by hand and
                    then changed the customer keeps their own choice. */}
                <IconButton action="remove"
                            onClick={() => { setAccount(null);
                                             if (payMethod === "account") setPayMethod("cash"); }} />
              </div>
            )}
            {patient ? (
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <b>{patient.first_name} {patient.last_name}</b>
                  {/* Loyalty, and not who insures them. A membership is
                      health information, it is on a screen angled at the shop
                      with the next customer behind, and this till cannot act
                      on it: a claim is not a tender here. What the sale is
                      worth to the patient is already on the line above. */}
                  <div className="muted">{patient.loyalty_points} loyalty points</div>
                  {owes && (
                    <div className="muted small">
                      <b>Owes {money(owes.balance)}</b>
                      {owes.oldest ? ` from ${fmtDate(owes.oldest)}` : ""} ·{" "}
                      <Link to="/money-owed">collect it</Link>
                    </div>
                  )}
                  {/* Said rather than assumed. Nothing here is what "owes
                      nothing" looks like, so silence after a failed lookup
                      served the next customer as though their account were
                      clear. */}
                  {owesUnknown && (
                    <div className="muted small">
                      Whether they owe anything could not be read.{" "}
                      <Link to="/money-owed">Check the list</Link> before
                      taking payment.
                    </div>
                  )}
                </div>
                <IconButton action="remove" onClick={() => setPatient(null)} />
              </div>
            ) : (
              <>
                <input type="search" placeholder="Link a patient or an account (optional)…"
                       value={patientQ}
                       onChange={(e) => { setPatientQ(e.target.value); setAccountQ(e.target.value); }} />
                {patients.map((p) => (
                  <div key={p.id} className="product-pick" onClick={() => { setPatient(p); clearPatients(); setPatientQ(""); setAccountQ(""); }}>
                    <span>{p.last_name}, {p.first_name}</span>
                    <span className="muted">{p.loyalty_points} pts</span>
                  </div>
                ))}
                {/* ONE BOX, TWO KINDS OF ANSWER. A hospital is not a patient
                    and will never be found by a patient search, and a second
                    search box for the rarer case is a box that is empty all
                    day. The account's balance comes with it, because what is
                    already owed is the thing worth knowing BEFORE adding to
                    it. */}
                {accountHits.map((a) => (
                  <div key={`acct-${a.id}`} className="product-pick"
                       /* CHOOSING THE ACCOUNT IS THE INSTRUCTION TO BILL IT.
                          It was not. The account was recorded, the payment
                          method stayed on Cash, and Complete Sale rang the
                          bill up as cash against a customer who had just been
                          named as the one being invoiced - reported from the
                          till in exactly those words. Nine sales have gone on
                          account in the life of this product, against 416
                          accounts on file, which is what a feature looks like
                          when it needs a second, unrelated control set before
                          it does anything.

                          `account` exists for one purpose and the field says
                          so: "Who is billed, where that is not the patient."
                          There is no other reason to pick one, so there is
                          nothing for the counter to tell the system that the
                          system cannot already see. It is still a payment
                          method like any other and the cashier can move it
                          back to cash; what it stops being is a silent
                          default that contradicts the choice just made. */
                       onClick={() => { setAccount(a); if (a.usable) setPayMethod("account"); clearAccounts(); clearPatients(); setPatientQ(""); setAccountQ(""); }}>
                    <span><span className="badge">Account</span> {a.name}</span>
                    <span className="muted">
                      {a.balance > 0 ? `owes ${money(a.balance)}` : "owes nothing"}
                    </span>
                  </div>
                ))}
                {patientsFailed && (
                  <p data-said className="hint is-warn">
                    That lookup could not be run, so this says nothing about
                    whether they are on file. Type the name again.
                  </p>
                )}
                {accountsFailed && !patientsFailed && (
                  <p data-said className="hint is-warn">
                    Accounts could not be looked up, so this says nothing about
                    whether they have one. Type the name again rather than
                    taking the money.
                  </p>
                )}
              </>
            )}
          </div>

          <div className="card">
            <h3>Payment</h3>
            <div className="basket-total">{money(payable)}</div>
            {redeemValue > 0 && <div className="muted set-close">after {redeemValue} pts redeemed off {money(total)}</div>}
            {/* A split tender is only worth the extra controls where more than
                one currency actually trades, or when the cashier asks for it. */}
            {currencyState?.multi_currency && (
              <div className="seg set-over">
                <button className={!splitMode ? "on" : ""} onClick={() => setSplitMode(false)}>Single payment</button>
                <button className={splitMode ? "on" : ""} onClick={() => setSplitMode(true)}>Split / multi-currency</button>
              </div>
            )}

            {splitMode ? (
              <>
                {/* The same rows as the part-payment modal and the dispensary.
                    This panel asked for a method, a currency and an amount and
                    nothing else, so a split sale recorded "mobile money 20.00"
                    with no wallet on it. Unreconcilable at cash-up, and the
                    exact fault that was fixed everywhere except here. */}
                <Tenders
                  lines={tenderLines}
                  onChange={setTenderLines}
                  owed={payable}
                  allowAid={false}
                  {...world}
                />


                <div className="tender-summary">
                  <div><span>Collected</span><b>{money(collectedInBase)}</b></div>
                  <div><span>Due</span><b>{money(payable)}</b></div>
                  {shortfall > 0
                    ? <div className="short"><span>Short by</span><b>{money(shortfall)}</b></div>
                    : changeInBase > 0.004 && (
                      <div className="change">
                        <span>Change</span>
                        <b>{money(changeInBase)}</b>
                      </div>
                    )}
                </div>

                {changeInBase > 0.004 && (
                  <div className="field">
                    <label>Give change in</label>
                    <Select
                      value={changeCurrency}
                      onChange={setChangeCurrency}
                      options={(currencyState?.currencies ?? [])
                        .filter((c) => c.rate > 0)
                        .map((c) => ({
                          value: c.code,
                          label: `${c.code} ${(changeInBase * c.rate).toFixed(c.decimals)}`,
                        }))}
                    />
                  </div>
                )}
              </>
            ) : (
            <div className="field">
              <label>Method</label>
              <Select
                value={payMethod}
                onChange={setPayMethod}
                options={[
                  { value: "cash", label: "Cash" },
                  { value: "card", label: "Card (EFTPOS)" },
                  // Always offered, whether or not the device agent is running.
                  // With the agent, a prompt goes to the handset. Without it the
                  // cashier takes the payment the way most Zimbabwean tills
                  // already do, by watching the customer send to the merchant
                  // code and entering the confirmation, and hiding the option
                  // only meant those sales were rung up as cash.
                  { value: "mobile_money", label: "Mobile money" },
                  /* ON ACCOUNT, AND ONLY WHERE THERE IS AN ACCOUNT TO PUT
                     IT ON. Offered with nothing chosen it would be a button
                     that fails, and the server refuses it for exactly that
                     reason: a debt owed by nobody is the unattributed balance
                     the aged analysis keeps reporting. A closed account is
                     dropped too, which is the one hard stop there is - the
                     limit deliberately only warns. */
                  ...(account && account.usable
                    ? [{ value: "account",
                         label: `On account — ${account.name}` }]
                    : []),
                  /* NO "MEDICAL AID CLAIM" HERE.
                     A claim needs the script, the prescriber, the diagnosis
                     and the lines being billed, and all four exist at the
                     dispensary. What reaches this screen is the answer: what
                     the scheme took, and what is left to collect. An
                     over-the-counter medicine a customer wants claimed is a
                     dispensing and goes through the dispensary. The server
                     refuses a claim tender outright, so a button for one
                     would be a button that fails. */
                ]}
              />
            </div>
            )}
            {!splitMode && payMethod === "cash" && (
              <div className="field">
                <label htmlFor="till-tendered">Amount tendered</label>
                <input id="till-tendered" type="number" step="0.01"
                  value={tendered}
                  onChange={(e) => setTendered(e.target.value)}
                  /* THE END OF THE CHAIN. Search, pick, quantity, price, and
                     then the money - and this was the one field in it where
                     Enter did nothing, so a flow that had been entirely
                     keyboard to this point ended with a reach for the mouse.
                     `completeSale` is the same thing F12 and the button call,
                     with the same refusals: a figure short of the bill is
                     still said out loud rather than taken. */
                  onKeyDown={(e) => {
                    if (e.key !== "Enter") return;
                    e.preventDefault();
                    completeSale();
                  }}
                  placeholder="0.00" />
                {Number(tendered) >= payable && payable > 0 ? (
                  <div className="muted set-close">
                    Change: <b>{money(Number(tendered) - payable)}</b>
                  </div>
                ) : (
                  /* THE ANSWER IS HERE BEFORE THE PRESS. Not a red field and
                     not a refusal: a blank one is simply a question nobody
                     has answered yet, and the cashier is mid-sale. It reads
                     as the next thing to do, which is what it is. */
                  tenderProblem() !== "" && (
                    <div className="muted set-close">{tenderProblem()}</div>
                  )
                )}
              </div>
            )}
            {!splitMode && payMethod === "mobile_money" && (
              <>
                <MobileMoney
                  wallet={wallet}
                  onWallet={setWallet}
                  currency={walletCurrency}
                  onCurrency={setWalletCurrency}
                  phone={mobilePhone}
                  onPhone={setMobilePhone}
                  amountDue={payable}
                  base={currencyState?.base ?? "USD"}
                  rates={Object.fromEntries(
                    (currencyState?.currencies ?? []).map((c) => [c.code, c.rate]))}
                  agentReady={!!agent?.mobile_money?.ready}
                  reference={walletReference}
                  onReference={setWalletReference}
                />
                {mobileState && <div className="device-note">{mobileState}</div>}
              </>
            )}
            {!splitMode && payMethod === "card" && (
              agent?.terminal.ready ? (
                <div className="device-note ok">
                  <b>Terminal connected:</b> {agent.terminal.terminal_id ?? agent.terminal.driver}.
                  The amount is sent to the machine when you complete the sale.
                  {terminalState && <div className="muted">{terminalState}</div>}
                </div>
              ) : (
                <>
                  <div className="device-note">
                    No terminal connected to this till, so key the amount into
                    the card machine. Say which card and which money, so the
                    drawer can be matched to the bank's own statement.
                  </div>
                  {/* ONLY THE TWO THAT DECIDE SOMETHING.
                      The auth code, the last four, the slip reference and the
                      terminal id all came off this panel. Four boxes a
                      cashier tabbed past with a queue behind them, and every
                      one of them recoverable afterwards from the terminal's
                      own batch and from the paper in the customer's hand.
                      What CANNOT be recovered later is which card and which
                      money: a drawer reading "card 83.00" cannot be matched
                      to a bank, and cannot be told from ZiG. So those two
                      stay, side by side, and nothing else is asked.
                      A till DRIVING a machine still records all four - the
                      device agent returns them from the terminal, where they
                      are read off the machine rather than typed by a person
                      with a queue waiting. */}
                  <div className="form-row">
                    <div className="field" style={{ maxWidth: 140 }}><label>Scheme</label>
                      <Select
                        value={card.scheme}
                        onChange={(v) => setCard({ ...card, scheme: v })}
                        placeholder="Not stated"
                        clearable
                        options={[
                          { value: "visa", label: "Visa" },
                          { value: "mastercard", label: "Mastercard" },
                          { value: "amex", label: "Amex" },
                        ]}
                      /></div>
                    {(currencyState?.currencies ?? []).length > 1 && (
                      <div className="field" style={{ maxWidth: 130 }}>
                        <label>Currency</label>
                        <Select
                          value={card.currency}
                          onChange={(v) => setCard({ ...card, currency: v })}
                          placeholder={currencyState?.base ?? ""}
                          clearable
                          options={(currencyState?.currencies ?? []).map((c) => ({
                            value: c.code,
                            label: c.code,
                            hint: c.code === currencyState?.base
                              ? "What the till prices in" : "",
                          }))}
                        /></div>
                    )}
                  </div>
                  {/* THE CURRENCY ANSWER, BESIDE THE CONTROL THAT CAUSED IT.
                      Only the cash panel ever showed this, so a card sale in
                      a currency the till cannot convert said nothing here and
                      failed at the server instead. */}
                  {tenderProblem() !== "" && (
                    <div className="muted set-close">{tenderProblem()}</div>
                  )}
                  {/* WHAT THE MACHINE WILL ACTUALLY BE ASKED FOR.
                      `inCurrency` has always converted this correctly on the
                      way out - it is why a ZiG swipe is recorded as ZWG
                      1,505.00 and not as a relabelled 43.00 - but it ran
                      silently at submit, so the operator chose ZiG and the
                      panel went on showing dollars. They were keying a figure
                      into a card machine that the system already knew and
                      would not say: "when the till operator selects the card
                      and the ZIG currency, why is showing a warning an not
                      the amount in ZIG [I mean dont you already have the
                      conversion rate ?]". We did have it.

                      Behind no icon and in no tooltip: it is the figure
                      somebody is about to type into a terminal, which is the
                      one number on this panel that is not derivable by
                      looking at the basket. */}
                  {(() => {
                    const home = (currencyState?.base ?? "").toUpperCase();
                    const code = (card.currency || "").toUpperCase();
                    if (!code || code === home || payable <= 0) return null;
                    const rate = rateFor(code);
                    if (!rate) return null;
                    return (
                      <div className="set-close">
                        Charge <b>{code} {inCurrency(payable, code)
                          .toLocaleString(undefined, {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}</b>
                        <span className="muted">
                          {" "}on the card, which is {money(payable)} at {rate}
                          {" "}to the {home}.
                        </span>
                      </div>
                    );
                  })()}
                </>
              )
            )}
            {/* MORE THAN ONE THING TO PAY WITH, ONE PRESS AWAY.
                A mixed bill - a script and a basket of shop goods on one
                receipt - is exactly where a customer pays part on a card and
                the rest in cash, and the only way there was a mode toggle
                higher up the panel that starts from a blank cash row: the
                method, the currency and the amount all typed again, which is
                what "why is it asking me for an amount" was really about.
                This carries the panel's own answers across, so the first row
                is already the card payment for the whole bill and the second
                row is the only thing left to say. */}
            {!splitMode && payMethod === "card" && payable > 0 && (
              <button type="button" className="btn ghost small"
                      onClick={() => {
                        const home = (currencyState?.base ?? "").toUpperCase();
                        const code = (card.currency || home).toUpperCase();
                        const amt = code && code !== home
                          ? inCurrency(payable, code) : payable;
                        setTenderLines([{
                          method: "card", currency_code: code,
                          amount: amt ? amt.toFixed(2) : "",
                          scheme: card.scheme || undefined,
                          last4: card.last4 || undefined,
                          auth: card.auth || undefined,
                        }]);
                        setSplitMode(true);
                      }}>
                The customer is paying with more than one thing
              </button>
            )}
            {patient && (patient.loyalty_points ?? 0) > 0 && (firstBag ? (
              /* WHY THE FIELD IS NOT HERE, SAID RATHER THAN HIDDEN. The
                 server redeems against the SALE's own patient, and the
                 customer linked at this till need not be that person - a
                 mother's script collected by her son, with his own card and
                 his own points. Sending them would be refused, or would take
                 one person's points off another person's bill. A field that
                 silently disappears reads as a fault, so it says so. */
              <p className="muted small" data-said>
                The {patient.loyalty_points} points on this customer cannot
                come off {firstBag.rx_number || firstBag.sale_number}. Points
                are redeemed against the bag's own patient, at the dispensary
                or on a sale of their own.
              </p>
            ) : (
              <div className="field">
                <label>Redeem loyalty points (1 pt = {money(1)}), available: {patient.loyalty_points}</label>
                <input type="number" min={0} max={patient.loyalty_points} value={redeem} onChange={(e) => setRedeem(e.target.value)} />
              </div>
            ))}
            {/* THE BASKET WANTS MORE THAN THE FIGURE SAYS IS THERE.
                Said here, beside the money, BEFORE the button is pressed. The
                server declines a sale it cannot cover, and read as a refusal
                at the moment of payment it is the worst version of this: the
                customer is paying, the cashier can see the packs on the
                counter, and the only thing wrong is a number. Said beforehand
                with the correction attached, it is a few seconds.
                Not a block. The figure is what is in doubt, not the sale, and
                a cashier who knows the count is wrong fixes it from here. */}
            {shortOnShelf.length > 0 && session.can("stock.adjust") && (
              <section className="till-packs">
                <h4>The figure says less than this</h4>
                <p className="muted small" data-said>
                  The sale will be declined on these lines. If the stock is on
                  the shelf in front of you, put the figure right and carry on.
                </p>
                <ul>
                  {shortOnShelf.map((l) => (
                    <li key={l.product.id}>
                      <div className="till-pack-what">
                        <b>{l.product.name} {l.product.strength}</b>
                        <span className="muted small">
                          {l.quantity} in the basket, {shelfSays(l.product)}
                        </span>
                      </div>
                      <button type="button" className="btn secondary small"
                              onClick={() => setAdjusting(l.product)}>
                        <Stack size={13} weight="bold" /> Fix the count
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {/* Stock the shelf holds and the till cannot sell until somebody
                reads the date off the box. Shown in the payment column, beside
                the money, because that is where the cashier already is, and
                answered in one keystroke per line. */}
            {packNeeded.length > 0 && (
              <section className="till-packs">
                <h4>Expiry from the pack</h4>
                <p className="muted small" data-said>
                  This stock was counted in without an expiry date. Type the date printed
                  on the box you are selling. It is kept against the stock, so nobody is
                  asked for it again.
                </p>
                <ul>
                  {packNeeded.map((l) => {
                    const value = packExpiry[l.product_id] ?? "";
                    const past = !!value && value < new Date().toLocaleDateString("en-CA");
                    return (
                      <li key={l.product_id} className={past ? "is-bad" : value ? "is-done" : ""}>
                        <div className="till-pack-what">
                          <b>{l.name}</b>
                          <span className="muted small">
                            {l.undated_units} with no date recorded
                            {l.dated_units ? `, ${l.dated_units} dated` : ""}
                          </span>
                          {past && (
                            <span className="till-pack-warn">
                              <Warning size={12} weight="fill" /> That box has expired.
                              Take another off the shelf.
                            </span>
                          )}
                        </div>
                        <DateField id={`till-pack-${l.product_id}`}
                          ariaLabel={`Expiry printed on the pack of ${l.name}`}
                          value={value}
                          onChange={(e) => setPackExpiry((cur) => ({
                            ...cur, [l.product_id]: e.target.value }))} />
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
            {/* Released on the keystroke. It is not disabled while a sale is
                in flight, because the whole point is that the next customer
                can start: the work is in the tray, not on this button. */}
            <button className="btn primary till-take"
              disabled={(cart.length === 0 && !bags.length)
                        || (splitMode && shortfall > 0)}
              onClick={completeSale}>
              {mobileState ? "Waiting for customer…" : terminalState ? "Waiting for card…"
                : bags.length > 0
                  // IT SAYS COMPLETE BECAUSE IT NOW COMPLETES. It used to read
                  // "Add to RX…" and the comment here said "nothing is
                  // completed by this press" - the goods went on and a dialog
                  // opened for the money. One press takes the money now, so
                  // the word matches, and the bag is named because a cashier
                  // about to take a figure is entitled to see whose bill it
                  // is going onto.
                  //
                  // SEVERAL BAGS ARE COUNTED RATHER THAN LISTED. Three script
                  // numbers on a button is a button nobody can read, and they
                  // are all on screen in the table immediately above it -
                  // which is the same reason the green bar went.
                  ? (bags.length === 1
                    ? `Complete · ${bags[0].rx_number || bags[0].sale_number}`
                    : `Complete · ${bags.length} bags`)
                  : payMethod === "medical_aid" ? "Submit claim & complete"
                  // NOTHING IS COLLECTED, SO IT DOES NOT SAY COMPLETE.
                  // "Complete sale" is a cashier's word for money taken: a
                  // figure tendered, change counted, the drawer shut. On
                  // account none of that happens - the goods go out and the
                  // balance goes up - and a button that says the money is
                  // done is the one way a till can quietly stop collecting.
                  // The customer being on an account does not change this
                  // button; choosing to charge it to them does, which is why
                  // it follows the tender and not the name in the panel.
                  : payMethod === "account" ? "Put on account"
                  : "Complete sale"}
              <span className="till-take-key">F12</span>
            </button>
          </div>

        </div>
      </div>
      )}
      {/* Outside the tab conditional, deliberately.
          This lived inside the till's branch, so settling from Awaiting
          payment set the receipt and drew nothing: the row vanished, no
          receipt appeared, and the cashier had no way to tell whether the
          money had been taken. A receipt belongs to the sale, not to the
          screen the sale happened to be settled from. */}
        {/* Not on the till itself. There the receipt prints by itself and the
            tray says what was taken, so this card only repeated it. And being
            an ordinary block it pushed the key strip off the bottom of the
            screen, which is how F12 disappeared after every sale. It stays for
            a sale settled from Awaiting payment, where it is the only thing
            that says the money was taken. */}
        {receipt && tab !== "till" && (
          <div className="card">
            <h3>Receipt {receipt.sale_number}</h3>
            <table>
              <tbody>
                {receipt.items.map((i) => (
                  <tr key={i.id}><td>{i.description} ×{i.quantity}</td><td className="num">{money(i.line_total)}</td></tr>
                ))}
                <tr><td><b>Total (incl. VAT {money(receipt.vat_amount)})</b></td><td className="num"><b>{money(receipt.total)}</b></td></tr>
                {receipt.payment_method === "cash" && receipt.change_due > 0 && (
                  <tr><td>Change</td><td className="num">{money(receipt.change_due)}</td></tr>
                )}
                {receipt.loyalty_points_earned > 0 && (
                  <tr><td>Loyalty earned</td><td className="num">{receipt.loyalty_points_earned} pts</td></tr>
                )}
              </tbody>
            </table>
            {receipt.claim && (
              <div className={`${receipt.claim.status === "approved" ? "success-banner" : "error-banner"} set-below`}>
                Claim {receipt.claim.claim_number}: <b>{receipt.claim.status.toUpperCase()}</b>. {receipt.claim.response_message}
                {receipt.claim.patient_liable > 0 && <> Shortfall <b>{money(receipt.claim.patient_liable)}</b> to settle here.</>}
              </div>
            )}
            <div className="set-row set-below">
              {/* A second copy of a receipt is still a receipt, so it takes
                  the roll like the first one did. This opened the browser's
                  dialog on a till whose receipt printer had just printed the
                  original without one. */}
              <button className="small"
                  onClick={() => void labelRun.sendReceipt(receipt, pharmacy)
                    .then((complaint) => { if (complaint) toast.warn(complaint); })}
                  aria-label="Print the receipt" title="Print the receipt"><Printer size={14} /></button>
              <button className="secondary small" onClick={() => setReceipt(null)}>Dismiss</button>
            </div>
          </div>
        )}
      {settling && (
        <SettleSale
          sale={settling.sale.sale_number}
          owed={patientOwes(settling.sale)}
          method={settling.method}
          patientId={settling.sale.patient_id ?? null}
          aidCovers={schemeShare(settling.sale)}
          /* HOW MANY ARE TICKED BEHIND IT, where more than this one is.
             This dialog is one invoice's and must stay so - a card is
             authorised per invoice and a part payment is a balance against
             one patient - but it is pressed from a list where several rows
             can be ticked, and somebody who has ticked three and pressed Pay
             on one of them should not find out afterwards that they took the
             money for one. It names the way to do all three rather than
             merely warning. */
          alongside={pick.count > 1
                     && pick.rows.some((r) => r.id === settling.sale.id)
            ? `${pick.count} bags are ticked. This takes the money for this `
              + "one only - use Add to the till to take them together."
            : ""}
          {...currencyWorld(currencyState)}
          onCancel={() => setSettling(null)}
          onConfirm={(choice) =>
            settlePending(settling.sale, settling.method, choice.tenders)}
          /* ONLY WHERE THE SERVER WILL TAKE IT, on the same rule as "Part"
             above: `transfer-to-account` refuses a sale with nobody on it,
             because a balance with no customer attached cannot be
             collected. That is the unattributed debt the aged analysis
             keeps reporting, and this is where it would come from. */
          onAccount={(id) => putOnAccount(settling.sale, id)}
          /* WHERE "PART" WENT. The same act, through the same permission and
             the same server call it always used - `sale.part_payment`, which
             is what makes a balance somebody's to chase. Offered only where
             there is somebody to owe it: the server refuses a balance on a
             walk-in, and a button that fails on press is worse than one that
             is not there. */
          onPart={settling.sale.patient_id
            ? (choice) => takePart(settling.sale, {
                amount: choice.taken,
                method: settling.method,
                note: "",
                tenders: choice.tenders,
              })
            : undefined}
        />
      )}


      {/* THE EXACT FIGURE, not the one on the row. A bag that has already
          been rounded shows the rounded figure everywhere, and handing that
          back to the dialog would round the rounding. */}
      {roundingSale && (
        <RoundToTill
          exact={Math.round(
            (patientOwes(roundingSale) - roundedBy(roundingSale)) * 100) / 100}
          who={roundingSale.patient
            ? `${roundingSale.patient.first_name} `
              + `${roundingSale.patient.last_name}`
            : "this customer"}
          /* WITH THE FUNDER AND UNANSWERED, which is a different question
             from rounding and is asked in the same dialog because it is the
             same moment: the counter is looking at a figure it is about to
             read out, and the reason that figure is the whole bill is that
             nobody has answered. "approved" of nothing with the claim still
             open is exactly the state in the photograph - 54.00 claimed,
             0.00 approved, 54.00 at the counter. */
          /* STILL WITH THE FUNDER, which is the status and nothing else.
             This first also required `amount_approved` to be nothing, which
             locked somebody out of their own correction: recording the
             answer SETS `amount_approved`, so the one person who most needed
             this panel - the one who had just put the two figures the wrong
             way round - could no longer see it. Reported on the first day
             it shipped.
             `submitted` is the only status that means sent and unanswered;
             a funder who has actually replied moves it to partial, paid,
             rejected or reversed, and then this is not a question anybody
             at a counter may answer. */
          unanswered={roundingSale.claim?.status === "submitted"}
          funder={roundingSale.claim?.scheme_name || ""}
          /* THE WHOLE BILL, NOT WHAT IS LEFT ON IT. The funder's two
             figures add up to the sale, and `exact` is only the remainder -
             the same number until an answer is recorded and different ever
             after. Read off `exact`, correcting a 54.00 bill wrongly
             recorded as 44.00 to the patient offered to put the funder on
             34.00, so the mistake compounded every time somebody fixed it. */
          billTotal={roundingSale.total}
          /* WHICH OF THE BAGS ON THE COUNTER THIS IS.
             "even our original modals should be aware that we are working
             with multiple items when we are working with multiple items" -
             and this is the dialog where it matters most, because the figure
             in it is ONE bag's while the figure the customer is about to be
             read is the sum of all of them. Said only when there is more
             than one: on a single bag, or opened from the row in Awaiting
             payment, there is nothing to disambiguate and a line saying so
             would be furniture. */
          alongside={(() => {
            const at = bags.findIndex((b) => b.id === roundingSale.id);
            if (at < 0 || bags.length < 2) return "";
            return `Bag ${at + 1} of ${bags.length} on the till. The other `
              + `${bags.length - 1 === 1 ? "one is" : `${bags.length - 1} are`} `
              + `not touched, and the till asks for ${money(bagOwed)} in all.`;
          })()}
          onFunderSaid={(shortfall, note) =>
            void recordFunderSaid(roundingSale, shortfall, note)}
          onDone={(to) => void roundToTill(roundingSale, to)}
          onCancel={() => setRoundingSale(null)}
        />
      )}
      {/* The line made for a pack nothing was stocked under, and then sold.
          Straight into the basket, because the reason anybody opened this was
          that a customer is holding the bottle. */}
      {(adding || addNamed) && (
        <QuickProduct
          code={adding}
          seedName={addNamed}
          draft={addDraft}
          onClose={() => { setAdding(""); setAddNamed(""); setAddDraft(undefined); }}
          onSubmit={(values) => void makeTheLine(adding, values)}
        />
      )}

      {/* Correcting the shelf from the counter. The new figure is written back
          into the search results and the basket, both of which hold their own
          copy of the product, so the cashier carries on with the pack in their
          hand rather than searching for it again. */}
      {adjusting && (
        <AdjustStock
          product={adjusting}
          adjustThreshold={adjustCeiling}
          unitCost={adjusting.cost_price ?? 0}
          onClose={() => setAdjusting(null)}
          onAdjusted={(onHand) => {
            const id = adjusting.id;
            const put = (q: Product): Product =>
              q.id === id ? { ...q, quantity_on_hand: onHand, here: onHand } : q;
            setResults((all) => all.map(put));
            setCart((all) => all.map((l) =>
              (l.product.id === id ? { ...l, product: put(l.product) } : l)));
          }}
        />
      )}
      {stepUpPrompt}
      {/* The keys this screen answers to, said out loud. The till had them all
          along and showed none of them, so every cashier used the mouse. */}
      {tab === "till" && <KeyBar keys={bindings} />}
    </div>
  );
}
