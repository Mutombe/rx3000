import {
  ArrowUUpLeft,
  ChartBar,
  ClockCounterClockwise,
  ArrowsClockwise,
  ArrowsLeftRight,
  Bag,
  BellRinging,
  CalendarX,
  Buildings,
  CalendarCheck,
  FileText,
  CaretDown,
  CaretLeft,
  CaretRight,
  ChartLineUp,
  ClipboardText,
  ClockCountdown,
  Coins,
  Desktop,
  Flask,
  Funnel,
  Gear,
  HandCoins,
  Gift,
  Headset,
  Megaphone,
  Keyboard, Notebook,
  Package,
  PaperPlaneTilt,
  Prescription,
  Presentation,
  Question,
  Receipt,
  Scales,
  SignOut,
  Siren,
  SlidersHorizontal,
  SquaresFour,
  Storefront,
  Tag,
  Truck,
  UserCircle,
  UserPlus,
  UsersThree,
  IdentificationBadge,
  Island,
  Money,
  Users,
  Van,
  Vault,
  IdentificationCard,
  List,
  X,
  Basket,
  LinkSimple,
  Paperclip,
  SealCheck,
  ShareNetwork,
  ShieldCheck,
  Barcode,
  Warning,
  TrendUp,
  Gauge,
  Target,
  PushPin,
} from "@phosphor-icons/react";
import React, { ReactNode, useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import ActingAs from "./ActingAs";
import Blobatar from "./Blobatar";
import BranchPicker from "./BranchPicker";
import { routeTone } from "../entityTone";
import { viewBranches, viewingBranches } from "../api";
import { api, configureLocale, fmtDateTime, setToken, takeTheShopSession,
         terminalToken } from "../api";
import { User } from "../types";
import { readStored, writeStored } from "../storage";
import { mostUsed, opened } from "../mostUsed";
import { pinned as readPins, togglePin } from "../pinnedScreens";
import { shortCount, useNavCounts } from "../hooks/useNavCounts";
import { useRailWidth } from "../hooks/useRailWidth";
import { useSession, WORKS_IN } from "../session";
import { lockGate } from "../lockGate";
import DemoBar from "./DemoBar";
import NotificationBell from "./NotificationBell";
import ScannerChip from "./ScannerChip";
import ThemeToggle from "./ThemeToggle";
import Tooltips from "./Tooltips";
import TillCall from "./TillCall";
import TopSearch from "./TopSearch";
import TillLock from "./TillLock";
import UpdateChip from "./UpdateChip";
import Palette from "./Palette";
import KeyMap from "./KeyMap";
import { useCommands } from "../hooks/useCommands";
import { all } from "../commands";
import AssistantDock, { useDock } from "./AssistantDock";
import ClaudeIcon from "./ClaudeIcon";

/** The navigation, ordered by how often a pharmacy actually touches each screen.
 *
 *  Two gradings are at work, and they are deliberate rather than cosmetic.
 *
 *  Sections descend by aggregate frequency: the dispensary is opened hundreds of
 *  times a day, the control panel perhaps monthly. Inside each section the same
 *  rule applies again, so the item a dispenser reaches for most is nearest the
 *  top of its group and the muscle memory that develops is the right one.
 *
 *  `tier: 1` marks the handful of screens someone lives in all day. They carry
 *  slightly more visual weight, so the eye lands on them without having to read
 *  the list. Everything else is even, because a sidebar where nine things shout
 *  is a sidebar where nothing does.
 *
 *  The previous grouping had grown a "Clinical" section holding the ledger, the
 *  trading periods and the station settings — a dumping ground rather than a
 *  category. Those belong to finance and administration, and are filed there.
 */
/** Two letters for the avatar. A single-word name still gets one rather than
 *  falling through to an empty circle. */
function initials(name?: string | null): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
}

/** A navigation entry. Stated rather than inferred: the icons are a mix of
 *  Phosphor components and our own Claude mark, and left to inference the array
 *  collapses into a union where `tier` exists on only some members. */
interface NavLinkDef {
  to: string;
  label: string;
  /** What the PAGE calls itself, when that is not what the rail calls it.
   *
   *  The rail is the only place a route's name exists before the route's code
   *  does, so the Suspense fallback reads the heading from here. For most
   *  screens the two words are the same and there is nothing to say. Twelve
   *  call themselves something longer or more precise than the rail has room
   *  for — the rail says Ledger and the page says General ledger — and on
   *  those the fallback has to use the page's word, or the heading would
   *  change as the code lands.
   *
   *  Recorded rather than reconciled: renaming twelve screens to make a
   *  loading state simpler would be the tail wagging the dog, and the rail is
   *  deliberately terse. `qa/a-heading-is-not-a-loading-state.py` keeps this
   *  column honest against what the pages actually render. */
  page?: string;
  // A component, without pinning its props. Phosphor types `weight` as its own
  // union and returns ReactNode; our Claude mark takes a plain string and
  // returns an Element. Narrowing to either shape excludes the other, and the
  // nav only ever passes a size and a weight through.
  icon: React.ComponentType<any>;
  tier?: number;
  /** A capability from the server's matrix. Absent means everybody sees it.
   *
   *  A LIST MEANS ANY ONE OF THEM, which the dispensary needs and a single
   *  name could not express. Dispensing is three capabilities — a script, an
   *  over-the-counter sale, a controlled medicine — because a pharmacy has
   *  always been able to say "the till staff may sell cough syrup and go
   *  nowhere near a prescription". The screen those people share is the same
   *  screen, so gating it on one of the three would hide it from somebody
   *  entitled to it, and gating it on none left the whole dispensary in a
   *  cashier's sidebar. */
  needs?: string | string[];
  /**
   * A screen about the whole estate rather than one shop. Hidden from somebody
   * scoped to a single branch, because what they would get is not a smaller
   * version of it — it is a comparison with one column, or a head-office
   * control that refuses. An empty screen reads as a broken screen.
   */
  groupWide?: true;
  /**
   * Whoever operates RX5000, not a customer's administrator.
   *
   * Separate from `needs` because it cannot be a capability: `can` is resolved
   * from roles and `admin` passes every role check, so a capability for this
   * would be granted to exactly the people it exists to keep out. The server
   * guards these screens on `is_platform_admin`, and this reads the same flag.
   */
  platform?: true;
}

/** Dispensing at all, by any of the three routes.
 *
 *  Used by the dispensary's own screen, which serves all three. */
const DISPENSES = ["dispense.prescription", "dispense.otc",
                   "dispense.controlled", "dispense.view"];

/** THE SCRIPT SIDE OF THE DISPENSARY, which is what a counter does not need.
 *
 *  "They don't have to see the whole dispensary shenanigans. They just have to
 *  see the till and other necessary tools." A cashier holds `dispense.otc` and
 *  nothing else, so this is the line that divides the two: the screens below
 *  it are about prescriptions — the queue, the repeats, the holds, the
 *  controlled register, the to-follows — and the person at the front counter
 *  does not work any of them.
 *
 *  It is a courtesy and not the rule. Every one of these screens refuses on
 *  its own, and the server is where that is decided; what this prevents is a
 *  cashier reading a sidebar of fifty entries, two thirds of which are
 *  somebody else's job, and concluding the software is for somebody else.
 */
const SCRIPTS = ["dispense.prescription", "dispense.view"];

/** WORKING THE CLAIMS CYCLE, which is thirteen screens and none of them a
 *  counter's. Held by the administrator, the manager, the pharmacist and the
 *  accountant — everybody whose week includes chasing a funder. A cashier has
 *  it in neither direction: they cannot send a claim and are not asked to read
 *  one, and a sidebar that offers them thirteen screens about it is a sidebar
 *  that buries the two they use. */
const CLAIMS = ["claims.submit", "dispense.view"];

/** DOING STOCK AT ALL, which is the widest of the stock capabilities: the
 *  administrator, the manager, the supervisor, the pharmacist and the
 *  assistant. Everybody whose day includes a shelf.
 *
 *  Procurement, suppliers, quotes and the rest stay behind it, because those
 *  are the buying side rather than the shop floor. */
const STOCK = ["stock.count", "stock.view"];

/** LOOKING AT THE SHELF, which is not the same question and had no capability
 *  of its own, so Inventory was gated on counting it.
 *
 *  That hid the stock screen from the cashier, the accountant and the sales
 *  desk, and all three get asked what the shop has — a cashier by the person
 *  in front of them, most of all. The till's own search answers the price and
 *  nothing else: not where the pack is, not what is left, not what is on
 *  order, not when the last lot expires. It is also, with the capabilities
 *  widened, where a cashier goes to finish a line they created at the counter.
 *
 *  Every staff role holds it. A driver is not a staff account — they reach the
 *  system through their own portal — so there is nobody here to withhold it
 *  from. */
const VIEW_STOCK = "stock.view";

/** Signing off what somebody else counted, and the paper a branch trades on.
 *  A narrower set, because these are the manager's half of stock rather than
 *  the floor's. */
const STOCK_SIGNS = ["stock.approve", "stock.view"];

/** THE SELLING SIDE: leads, opportunities, campaigns, accounts and cases.
 *
 *  One capability for six screens because it is one job — the person who
 *  chases a lead raises the quotation and reads back how it went. Held by the
 *  administrator, the manager and the sales role; see `crm.work` in
 *  `services/permissions.py` for why the pharmacist and the accountant are
 *  not in it by default and how a pharmacy says otherwise about one person. */
const CRM = ["crm.work", "crm.view"];

const NAV: { section: string; links: NavLinkDef[] }[] = [
  {
    section: "Dispensary",
    links: [
      // Where a script is captured, priced, checked and handed over. The
      // patient, the prescriber and the medicines go in at the top; the lines
      // build in the table below; F12 finishes it. Everything else in this
      // section is something that happens before or after this screen.
      { to: "/dispense", label: "Dispensary", icon: Prescription, tier: 1,
        needs: DISPENSES },
      { to: "/patients", label: "Patients", icon: Users, tier: 1 },
      { to: "/to-follows", label: "To Follows", icon: ClockCountdown,
        needs: SCRIPTS },
      { to: "/will-call", label: "Will Call", icon: Bag, needs: SCRIPTS },
      // What has already gone out, as against what is still to go. A
      // dispensary is asked about yesterday several times a day.
      { to: "/dispensing-history", label: "History",
        page: "Dispensing History",
        icon: ClockCounterClockwise, needs: SCRIPTS },
      // Today, as it is happening: how much has gone out, what is waiting,
      // how long people wait, what is on hold. History is the ledger; this
      // is the board.
      { to: "/dispensary/operations", label: "Operations",
        page: "Dispensary Operations", icon: Gauge, needs: SCRIPTS },
      // The month rather than the day: what a day normally takes, so one
      // day can be read against it. Operations is the board, history is
      // the ledger, and this is the trend the other two cannot show.
      { to: "/dispensary-performance", label: "Performance",
        page: "Dispensary Performance", icon: ChartLineUp, needs: SCRIPTS },
      // Scripts by their number. The history above lists dispensings —
      // the events, so a script supplied over four visits appears four
      // times there and one never dispensed appears not at all.
      { to: "/scripts", label: "Scripts", icon: Prescription, needs: SCRIPTS },
      { to: "/repeats", label: "Repeats", icon: ArrowsClockwise, needs: SCRIPTS },
      { to: "/compounding", label: "Compounding", icon: Flask, needs: SCRIPTS },
      { to: "/register", label: "Register", page: "Controlled Register",
        icon: Notebook, needs: SCRIPTS },
      { to: "/deliveries", label: "Deliveries", icon: Van, needs: SCRIPTS },
      { to: "/drivers", label: "Drivers", icon: IdentificationCard,
        needs: SCRIPTS },
      { to: "/reminders", label: "Adherence", page: "Patient Adherence",
        icon: BellRinging, needs: SCRIPTS },
      // THE SHORTHAND, AND WHOSE IT IS. Reachable from the picker mid-script
      // too, but a dispenser setting their codes up does it at the start of a
      // shift rather than halfway through somebody's prescription, and a page
      // only reachable from inside a dialog is a page nobody finds.
      { to: "/my-codes", label: "My Codes", icon: Keyboard, needs: SCRIPTS },
    ],
  },
  {
    section: "Front Shop",
    links: [
      { to: "/pos", label: "Till", page: "Front Shop", icon: Storefront, tier: 1 },
      { to: "/shifts", label: "Cash Office", icon: Vault },
      // WHAT LEFT THE DRAWER THAT WAS NOT A SALE, on the counter's own
      // rail rather than inside the cash office. It was a panel in there,
      // which is a screen a till operator has no other reason to open - and
      // `cash.petty` belonged to the manager, so the person spending the
      // money could not record it. Both halves of why the drawer kept
      // coming up short. See `pages/TillExpenses`.
      { to: "/till-expenses", label: "Till Expenses", page: "Till Expenses",
        icon: Receipt, needs: "cash.petty" },
      // The standing agreements about price, as against the one-off override
      // at the counter. Here rather than under Stock because it is a selling
      // decision, and the person who makes it works at this end of the shop.
      { to: "/price-rules", label: "Price Rules", icon: Tag,
        needs: "reports.money" },
      // MEDICINE THAT HAS GONE OUT UNPAID FOR - a patient who paid part
      // and took it. Not the Debtor accounts below, which are the
      // companies and schemes the pharmacy bills rather than charges.
      { to: "/money-owed", label: "Debts", icon: Coins },
      // WHO THE PHARMACY BILLS RATHER THAN CHARGES. Beside Money owed
      // because they are two halves of one question: the accounts are
      // who may run a balance, and Money owed is what is on them now.
      //
      // NOT "/accounts" - that is the CRM's Key Accounts, which is
      // companies and contacts and a different screen entirely.
      //
      // A TILL OPERATOR NEEDS THIS, which `reports.money` denied them:
      // that capability is admin, manager and accountant only, so the one
      // person who is handed a cheque against a hospital's account could
      // not see the accounts at all. Asked for from the counter: "till
      // operators should hhave access to the creditor accounts page".
      //
      // `account.charge` instead - whoever may put a bill on an account may
      // see the accounts. Opening, editing and closing one is still
      // `account.open`, held by the server and now also hidden on the
      // screen, so a cashier reads the list and cannot change it.
      // DEBTOR ACCOUNTS, BECAUSE THAT IS WHAT THEY ARE.
      //
      // "Credit accounts" describes the arrangement and not the balance,
      // and it sat two menus away from "Creditors", which is the opposite
      // thing - a creditor is somebody the pharmacy owes, and every name on
      // this screen owes the pharmacy. Asked for from the counter, and the
      // incumbent's own report agrees: the file these balances came in on
      // is called "Debtors Age Analysis".
      // WHAT WE WILL CHARGE A COMPANY, which is the step before it owes
      // us anything - so it sits beside the debtors rather than under
      // Procurement. The "Quotes" tab in Stock is `/rfqs`: requests sent TO
      // wholesalers asking THEIR price. Same word, opposite direction, and
      // filing one under the other is how a hospital gets emailed a request
      // for its best price on Ringer Lactate.
      { to: "/quotations", label: "Quotations", icon: FileText,
        needs: ["stock.price", "stock.view"] },
      { to: "/credit-accounts", label: "Debtor Accounts", icon: Buildings,
        needs: ["account.charge", "reports.money"] },
    ],
  },
  {
    section: "Stock",
    links: [
      { to: "/stock", label: "Inventory", icon: Package, needs: VIEW_STOCK },
      { to: "/stock-categories", label: "Departments",
        page: "Stock Departments", icon: ChartBar, needs: STOCK },
      // What each line earns against the money it ties up. The buying
      // conversation, which units sold alone cannot have.
      { to: "/stock-performance", label: "Performance",
        page: "Stock Performance", icon: TrendUp,
        needs: "reports.money" },
      { to: "/orders", label: "Procurement", icon: Truck, needs: STOCK },
      // A DELIVERY THAT ARRIVED WITH NO ORDER BEHIND IT, which is ordinary
      // trade here and had no screen. Receiving walked `order.items`, so a
      // rep turning up with six lines and an invoice had to be preceded by a
      // purchase order keyed for goods already on the counter. Its own tab
      // rather than a button inside Procurement, because the person doing it
      // has not come from an order and has somebody waiting for a signature.
      { to: "/receive", label: "Receive Stock", icon: Package,
        needs: ["stock.count_in", "stock.view"] },
      // The wholesalers themselves, which had no screen at all: create, edit
      // and retire existed on the server with no caller, so a supplier could
      // only be reached by following a link off an order.
      // Asking around before buying. Beside Procurement because it is the
      // step before an order, not a separate concern.
      { to: "/rfqs", label: "RFQs", page: "Quotes", icon: Scales,
        needs: STOCK },
      { to: "/suppliers", label: "Suppliers", icon: Buildings, needs: STOCK },
      { to: "/stock-take", label: "Stock Take", page: "Stock Take",
        icon: ClipboardText, needs: STOCK },
      { to: "/samples", label: "Samples", page: "Sample Register", icon: Gift,
        needs: STOCK },
      { to: "/recall", label: "Recall", icon: Siren, needs: STOCK },
      { to: "/branches", label: "Branches", icon: Storefront,
        needs: STOCK_SIGNS },
      // WHAT IS MOVING BETWEEN THE SHOPS, which had no entry at all.
      //
      // Raising a note was a screen, counting one in was a screen, and the
      // differences were a screen - and there was nowhere that listed the
      // transfers themselves. To find out whether anything was in flight you
      // opened Branches and read two tables answering neighbouring
      // questions, so a note somebody asked for and nobody looked at was
      // invisible until it aged into a stocktake.
      //
      // `stock.count_in` rather than the manager's half: the people who need
      // this are the ones counting a van in and the ones being asked for
      // stock, which is the floor.
      // ANY OF THE THREE, NOT JUST THE COUNTER'S.
      //
      // This asked for `stock.count_in` alone, which is the receiving half.
      // The page is now where a transfer is STARTED as well as counted, and
      // the capability written for exactly that - `stock.request_transfer`,
      // "ask another branch to send stock", granted down to cashier and
      // assistant - did not open the door to the only screen that offers it.
      // A list means any one of them, so whoever has any business with a
      // transfer can see the page, and the actions inside it stay gated on
      // the capability each one needs.
      { to: "/branches/transfers", label: "Branch Transfers",
        page: "Stock Between Branches", icon: ArrowsLeftRight,
        needs: ["stock.count_in", "stock.transfer", "stock.view",
                "stock.request_transfer"] },
      // Its own entry rather than a tab inside Branches, because it is the
      // one screen head office opens to ask a question ABOUT the branches
      // rather than to manage one, and a difference nobody can find is a
      // difference that ages into a stocktake.
      { to: "/branches/differences", label: "Differences",
        page: "Differences Between Branches", icon: Scales,
        needs: ["stock.count_in", "stock.view"] },
      // The paper a branch trades on, and when it dies. Three of these
      // lapsing closes the shop.
      { to: "/compliance", label: "Licences", page: "Licences and Compliance",
        icon: SealCheck, needs: STOCK_SIGNS },
    ],
  },
  {
    // CLAIMS ARE THEIR OWN WORK, NOT A CORNER OF THE BOOKS.
    //
    // These sat among the ledger, the creditors and the trading periods,
    // which is where an accountant would file them and not where the person
    // doing them works. On this book the claims cycle is the largest sum of
    // money in the building and the one most often left half finished: a
    // pharmacy that bills well and chases badly is a pharmacy that is poor on
    // paper only.
    //
    // Ordered by the cycle rather than alphabetically — what is owed, then
    // sending, then what came back, then the exceptions — so the top of the
    // section is the question somebody opens it to ask.
    section: "Claims",
    links: [
      // The money question first: how much are we owed, by whom, and what is
      // worth chasing today. Every figure on it existed across six reports
      // and nobody could reach the answer.
      { to: "/claim-recovery", label: "Recovery", page: "Claim Recovery",
        icon: Coins, tier: 1, needs: CLAIMS },
      // READ BEFORE SENDING, so it sits before sending. A rejected claim
      // costs twice — the money does not arrive, and somebody spends an
      // afternoon finding out why and waiting another cycle for it.
      // What the funders owe, by age. The money question the recovery screen
      // does not answer: not who to chase today, but how much is owed and how
      // old it is. The same screen appears under Accounts, because the
      // bookkeeper needs it and should not be reading a different one.
      { to: "/claim-receivables", label: "Funder Claims",
        page: "Claims Receivable", icon: Coins, needs: "reports.money" },
      { to: "/claim-check", label: "Before Sending", page: "Claim Check",
        icon: ShieldCheck, needs: CLAIMS },
      // Beside "Before sending" because it is the same job done once rather
      // than per claim: a medicine no funder can identify refuses the whole
      // script it is on, and the refusal names no product. The backlog is
      // cleared sitting down, not mid-dispense.
      { to: "/codes-to-decide", label: "Codes to Decide",
        page: "Codes to Decide", icon: Barcode, needs: CLAIMS },
      // Batching and sending claims is the weekly round.
      { to: "/claiming", label: "Claiming", icon: PaperPlaneTilt, tier: 1,
        needs: CLAIMS },
      // When each funder wants its claims and when it pays. A cut-off missed
      // costs a whole cycle.
      { to: "/remittances", label: "Remittances", icon: Receipt, needs: CLAIMS },
      // Money that arrived against nothing. It works what remittances
      // brought in, so it sits under them — and it is the only queue
      // here where the money is already the pharmacy's.
      { to: "/claim-matching", label: "Matching",
        page: "Payments to Match", icon: LinkSimple, needs: CLAIMS },
      // The paper each claim was built from. A funder holding a claim back
      // asks to see the doctor's own writing, and the answer used to be a
      // box in a storeroom filed by nothing anybody could search.
      // Named for the VERB. "Scripts on claims" described the list; what
      // somebody comes looking for is the act, and they look for it in the
      // words the funder's own portal uses.
      { to: "/claim-prescriptions", label: "Link Prescriptions",
        page: "Claim Prescriptions", icon: Paperclip, needs: CLAIMS },
      // What a scheme has not paid for, ready to send back and ask about.
      // The list CareXpress already emails funders, with a record of having
      // asked — so a script nobody has chased can be told from one chased
      // three times and still unpaid.
      { to: "/claim-queries", label: "Unpaid Scripts",
        page: "Claim Queries", icon: Question, needs: CLAIMS },
      // Paid, but not in full. The few reasons behind most of it come before
      // the many lines, because seven hundred lines short by a few cents is
      // one tariff disagreement rather than seven hundred problems.
      { to: "/claim-assessment", label: "Paid Short",
        page: "Claim Assessment", icon: Scales, needs: CLAIMS },
      // The exception queue: claims that could not go, and cover that has to
      // be agreed before dispensing. Both were buried inside other screens.
      { to: "/claims-held", label: "Held Claims", page: "Claims Held",
        icon: Warning, needs: CLAIMS },
      { to: "/authorisations", label: "Authorisations", icon: SealCheck,
        needs: CLAIMS },
      // WHETHER A CLAIM LEAVES THE BUILDING AT ALL. A scheme with no fund
      // behind it is adjudicated in this software and filed with nobody,
      // which looks on the console exactly like a funder having answered.
      // Nothing in the product said which schemes those were.
      { to: "/claims-routing", label: "Routing", page: "Claims Routing",
        icon: ShareNetwork, needs: CLAIMS },
      { to: "/claiming-calendar", label: "Scheme Calendar", icon: CalendarCheck,
        needs: CLAIMS },
    ],
  },
  {
    section: "Accounts",
    links: [
      // Everything with two records of one fact: card, bank, claims, cash,
      // stock, and money out with drivers. They were in five places.
      { to: "/reconciliation", label: "Reconciliation", icon: ArrowsLeftRight,
        needs: "cash.reconcile" },
      // Creditors sit beside the ledger rather than under Stock:
      // procurement is about getting the goods, this is about what is owed
      // for them, and the person who reads it is doing the books.
      // `supplier.view`, not `supplier.pay`: a pharmacist signing for
      // a delivery and a cashier on the telephone to a wholesaler are
      // both asked what is outstanding. Paying one is still
      // `supplier.pay`, on the server and on the buttons inside.
      { to: "/payables", label: "Creditors", icon: Receipt,
        needs: "supplier.view" },
      // DEBTORS, WHICH WERE NOT HERE AT ALL. Creditors had a screen and the
      // money owed TO the pharmacy did not, and a pharmacy's largest debtor
      // is always the medical aids.
      // NAMED FOR WHICH debtor, now that the account holders are called
      // debtors too. Both are money owed TO the pharmacy and they are
      // settled in completely different ways - a funder is chased through a
      // claim and a clinic on account is chased with a statement - so one
      // label over both would send somebody to the wrong screen.
      { to: "/claim-receivables", label: "Funder Claims",
        page: "Claims Receivable", icon: Coins, needs: "reports.money" },
      // EVERY MOVEMENT OF CASH, in the order it happened, with the
      // balance after each one - the schedule this pharmacy already
      // keeps by hand. Beside the ledger because it is read with it,
      // and not inside it because a cash book is counted against the
      // notes in a drawer rather than reconciled against a journal.
      { to: "/cashbook", label: "Cash Book", page: "Cash Book",
        icon: Vault, needs: "reports.money" },
      { to: "/ledger", label: "Ledger", page: "General Ledger", icon: Scales,
        needs: "reports.money" },
      { to: "/periods", label: "Periods", page: "Trading Periods",
        icon: CalendarCheck, needs: "cash.reconcile" },
    ],
  },
  {
    section: "Insight",
    links: [
      /* WHOEVER RUNS THE SHOP, which is what this screen is about.
         It carried no `needs`, and the type above says what that means:
         absent means everybody sees it. Every other entry in this section
         is gated on `reports.money` - the receivables, the ledger, the
         trackers - and the one screen that shows all of it at once was
         open to the whole staff. A cashier signed in and found a wall of
         the business's takings, margin and profit in her sidebar.
         The server refuses it now too, which is the half that matters; this
         stops the link being offered and then answering 403. */
      { to: "/", label: "Command Centre", icon: SquaresFour,
        needs: "reports.money" },
      // The owner's view: which shop is working and which is quietly not.
      // It was filed under Stock, between the stock take and the recall,
      // because it reads branch data, but the question it answers is not a
      // stock question and the person asking it is not doing stock. Somebody
      // who owns three shops looks for this beside the analytics, which is
      // where every other "how are we doing" screen already lives.
      // EVERY TRACKER IN ONE PLACE, which is the thing this section did not
      // have. The measurements were real and they were in four unrelated
      // corners of the sidebar - the dispensary's month under Dispensing,
      // stock performance under Stock, the branch scorecard here - so
      // "how are we doing" meant opening a menu and guessing. This page
      // says what is measured, shows each headline, and carries the export
      // for each one; the four screens below and elsewhere are unchanged
      // and are what it opens into.
      { to: "/performance", label: "Performance", page: "Performance",
        icon: Gauge, needs: "reports.money" },
      // THE MONTH END, which is a job rather than a report and belongs beside
      // the trackers it governs. Everything on Performance grades a shop
      // against a figure, and this is where that figure is decided - and
      // where the months before this software are loaded, because a target
      // for December is argued about by reading September.
      { to: "/targets", label: "Month End",
        page: "Targets and Month End",
        icon: Target, needs: "reports.money" },
      // WHAT WAS SPENT. The counter half is recording one; the management
      // half is reading them against the till, which is why it sits here
      // rather than under the ledger.
      // `reports.read`, NOT `reports.money`. A pharmacist was asked for
      // here and `reports.money` gates eleven places including the ledger
      // and head office - far more than "reports and expenses", and it
      // means something worth keeping narrow: margin, cost and profit.
      { to: "/expenses", label: "Expenses", page: "Expenses",
        icon: Receipt, needs: "reports.read" },
      { to: "/scorecard", label: "Branch Performance", page: "Branch Scorecard", icon: ChartBar, tier: 1, groupWide: true },
      { to: "/reports", label: "Reports", icon: ChartLineUp, needs: "reports.read" },
      // What a repeat patient is worth beyond the line, and what to have
      // on the shelf before the month that sells it.
      { to: "/seasons", label: "Basket & Seasons", page: "Basket and Seasons",
        icon: Basket, needs: STOCK },
      // Was "Pulse AI", which asked one question at a time against a fixed
      // snapshot and could not be asked where anything was. Same route, so
      // anybody's bookmark still works.
      { to: "/assistant", label: "RX-Assistant", icon: ClaudeIcon },
    ],
  },
  {
    // THE SELLING SIDE, and who it is for.
    //
    // These six were ungated — in a cashier's sidebar, in a locum's, in
    // everybody's — because no capability existed for them and their routers
    // had none either. `crm.work` is that capability now: the administrator,
    // the manager and the sales role hold it, the four routers behind these
    // screens are gated on it, and anybody else can be granted it by name.
    // The rail and the server agree, which is the only arrangement worth
    // having: hiding a menu entry over an open door is not a permission.
    section: "Business",
    links: [
      { to: "/leads", label: "Leads", icon: UserPlus, tier: 1, needs: CRM },
      { to: "/pipeline", label: "Opportunities", icon: Funnel, needs: CRM },
      { to: "/accounts", label: "Key Accounts", page: "Accounts and Contacts",
        icon: Buildings, needs: CRM },
      { to: "/helpdesk", label: "Cases", icon: Headset, needs: CRM },
      { to: "/marketing", label: "Campaigns", icon: Megaphone, needs: CRM },
      { to: "/crm-reports", label: "Revenue",
        page: "Revenue Intelligence", icon: Presentation,
        needs: CRM },
    ],
  },
  {
    // EMPLOYING PEOPLE IS NOT ADMINISTRATION.
    //
    // These lived under Administration, which is where somebody goes
    // occasionally to change a setting or add a login. Employing people is
    // daily work with its own rhythm - a certificate lapses, somebody asks
    // for a Friday off, the month ends and has to be paid - and filing six
    // screens under the heading for the control panel made all of it look
    // like configuration nobody had to open.
    //
    // Called People, not Staff: `/staff` is already in Administration and is
    // a different question - who may sign in. Two items called Staff in one
    // sidebar is worse than either name alone.
    section: "People",
    // THE READ CAPABILITIES, not the write ones.
    //
    // Every item here asked for `hr.manage` - "Add staff, change roles, stop
    // a login" - so the only way to let the client's accountants READ the
    // staff file was to let them hire from it. `hr.view` and `hr.pay_view`
    // are implied by the write capabilities they replace, so nothing an
    // administrator or a manager could open yesterday closes today; and
    // payroll keeps a capability of its own, because gating salaries on the
    // same word as the holiday list would have shown every manager in the
    // group what everybody earns.
    links: [
      { to: "/people", label: "Staff File", page: "Staff File",
        icon: IdentificationBadge, needs: "hr.view" },
      { to: "/people/diary", label: "Needs Attention", page: "Needs Attention",
        icon: BellRinging, needs: "hr.view" },
      // Its own item rather than a tab inside the staff file, because
      // whoever runs payroll is often the only person who may see salaries
      // and should not have to pass through the staff file to reach it.
      { to: "/payroll", label: "Payroll", icon: Money, needs: "hr.pay_view" },
      { to: "/people/leave", label: "Leave", icon: Island,
        needs: "hr.view" },
      { to: "/people/holidays", label: "Holidays", icon: CalendarX,
        needs: "hr.view" },
    ],
  },
  {
    section: "Administration",
    links: [
      // WHO WORKS HERE. First in Administration because it is the first
      // thing a new pharmacy needs and the last thing anybody could do
      // without a terminal: `POST /api/auth/users` had no caller in the
      // product at all, so a pharmacist who started on Monday could not sign
      // in on Monday, and a leaver could not be switched off.
      { to: "/staff", label: "Logins", page: "Staff Logins",
        icon: UsersThree, needs: "staff.manage" },
      // The staff file and the payroll moved out to their own People
      // section above. `/staff` stays here, because signing in is
      // administration and employing somebody is not.
      { to: "/admin", label: "Control Panel", icon: SlidersHorizontal, needs: "staff.manage" },
      { to: "/system", label: "Settings", page: "Settings", icon: Desktop },
      // Platform-level: creating pharmacies and deciding who belongs to which.
      // It sits in Administration rather than under Stock, where it had no
      // business being at all, and only whoever operates RX5000 is offered it.
      // A pharmacy's own administrator used to be shown it and told, on
      // arrival, that it was not for them — and the screen made two requests
      // on the way to saying so, both refused, one of them landing in the
      // console as a 403 anybody looking would read as a fault. A menu item
      // whose only possible outcome is a refusal is not a menu item.
      // The estate, and the controls above it: freezing a branch, acting
      // as somebody, and bounded authority.
      // `needs`, per the note above about a menu item whose only possible
      // outcome is a refusal. The screen's two opening requests - the estate
      // overview and a branch's people - are gated on `reports.money`, so
      // anybody without it arrived at a page that made two refused requests
      // and then said it was not for them. They were ungated until the till
      // work, which is why this item never needed it before.
      { to: "/head-office", label: "Head Office", icon: Buildings,
        groupWide: true, needs: "reports.money" },
      { to: "/pharmacies", label: "Pharmacies", icon: Buildings, groupWide: true,
        platform: true },
    ],
  },
];

/** What a page is called, without loading the page.
 *
 *  Every route's name is already written down here, for the rail. The Suspense
 *  boundary in Staff.tsx falls back while a route's code arrives, and what it
 *  used to fall back to was two grey blocks where the heading goes — so the
 *  one thing on the screen that was never in doubt, the name of the page you
 *  just clicked, arrived as a loading state.
 *
 *  A page's title is static. It is known before its code, its data, or the
 *  network. So the fallback reads it from here and renders it for real. */
export function pageNameFor(pathname: string): string | null {
  const path = pathname.replace(/\/+$/, "") || "/";
  let best: NavLinkDef | null = null;
  for (const group of NAV) {
    for (const link of group.links) {
      // The longest matching prefix wins, so /stock-take does not answer to
      // /stock and a record page answers to its list.
      if (path === link.to || path.startsWith(link.to + "/")) {
        if (!best || link.to.length > best.to.length) best = link;
      }
    }
  }
  return best ? (best.page ?? best.label) : null;
}

export default function Layout({ children }: { children: ReactNode }) {
  // Live counts of what needs doing, keyed by route.
  const counts = useNavCounts();
  const [user, setUser] = useState<User | null>(null);
  // Who is signed in and what they may do, fetched once by the provider. Layout
  // used to fetch /api/auth/me itself, for the initials in the corner, while
  // nothing else in the application knew the answer existed.
  const session = useSession();
  /** WHOEVER TOOK THE TILL OVER, HELD WHERE THE SESSION CANNOT OVERWRITE IT.
   *
   *  This is the defect that made the hand-over cosmetic for the whole life
   *  of the feature. `TillLock` named the new person, Layout set `user` and
   *  called `session.refresh()`, and the effect below then ran on the fresh
   *  `session.me` and put the signed-in user straight back. One render later
   *  the screen said the wrong name, and nothing anywhere said why.
   *
   *  Two pieces of state rather than one, because they are two facts: the
   *  session is whose machine this is, and this is who is standing at it. A
   *  refresh of the first must not be able to answer the second. */
  const [standingHere, setStandingHere] = useState<User | null>(null);
  useEffect(() => {
    if (session.me) setUser(session.me as unknown as User);
  }, [session.me]);
  /* Named if somebody named themselves, and the session otherwise. The corner
     of the screen then always says who the next thing written will belong to,
     which is the only honest thing it can say on a shared machine. */
  const atTheKeyboard = standingHere ?? user;
  /* SOMEBODY ELSE IS STANDING AT THIS KEYBOARD.
     The session belongs to one person and another has named themselves, so
     the next record carries the second name. Worked out once, because the
     corner has to draw two faces, change the name under them, change what
     the line beneath says and offer the way back - and four copies of one
     test is four places for it to disagree with itself. */
  const handing = Boolean(standingHere && user && standingHere.id !== user.id);
  /* Dropped when the till locks, because then nobody is standing here. Held
     in the gate rather than on a timer of its own, so the name on screen and
     the header the API layer sends can never disagree. */
  useEffect(() => {
    const off = lockGate.subscribe(() => {
      if (lockGate.isLocked()) setStandingHere(null);
    });
    return () => { off(); };
  }, []);

  // Only what this person may reach — but ONLY once the server has said.
  //
  // Hiding is a courtesy and the server is the rule: every one of these screens
  // refuses on its own. What the courtesy prevents is a dispenser looking at a
  // sidebar of fifty entries, a third of which are head-office screens that
  // will not open, and concluding the software is broken rather than that the
  // list is not for her.
  //
  // WHY THE UNKNOWN CASE SHOWS EVERYTHING
  //
  // The first version filtered whatever `can()` returned, and `can()` is false
  // before the answer arrives. On a cold server that is tens of seconds with
  // the Control Panel missing from an administrator's sidebar, permanently if
  // the fetch fails, and for the whole of a deploy window where the app is new
  // and the api is not. It was reported as the software losing features, which
  // is exactly what it looks like.
  //
  // So the two directions are not symmetrical, and that is deliberate. Showing
  // a link that would refuse costs one click and a clear sentence. Hiding a
  // link somebody is entitled to costs their belief that the product works.
  // Filter only on a definite answer.
  //
  // A section that empties disappears with its heading. A lone "Administration"
  // label above nothing is worse than either showing the links or not.
  //
  // AND THEIR OWN SECTION FIRST. The order below descends by how often a
  // pharmacy as a whole touches each section, which is the wrong order for
  // every individual in it: it put fourteen screens of dispensary above the
  // till for the person whose whole job is the till. The section somebody
  // works in is lifted to the top and everything else keeps its order under
  // it. Which section that is lives in `session.WORKS_IN`, beside the screen
  // they land on when they sign in, so the rail and the sign-in cannot send
  // somebody to two different places.
  const visibleNav = React.useMemo(() => {
    const home = WORKS_IN[session.role]?.section;
    const mine = (groups: typeof NAV) => (home
      ? [...groups].sort((a, b) =>
          Number(b.section === home) - Number(a.section === home))
      : groups);
    if (!session.known) return mine(NAV);
    return mine(NAV).map((group) => ({
      ...group,
      links: group.links.filter((l) => {
        // Any one of them is enough. `some` and not `every`: these are
        // alternative routes to the same screen, not a set of requirements.
        if (l.needs) {
          const want = Array.isArray(l.needs) ? l.needs : [l.needs];
          if (!want.some((cap) => session.can(cap))) return false;
        }
        if (l.groupWide && !session.me?.all_branches) return false;
        // Explicitly false, not merely absent. An api deployed before this
        // field existed sends neither true nor false, and treating that as no
        // would hide the estate from the one person who runs it during exactly
        // the window where the app has deployed and the api has not — which is
        // the same trap `session.known` exists for a few lines down.
        if (l.platform && session.me?.is_platform_admin === false) return false;
        return true;
      }),
    })).filter((group) => group.links.length > 0);
  }, [session]);
  /** The screens the search may offer: exactly the ones the rail draws.
   *
   *  Flattened out of `visibleNav` rather than out of `NAV`, so a screen this
   *  person may not open cannot be offered by the search either — one filter,
   *  one answer. `page` where a screen calls itself something longer than the
   *  rail has room for, because that longer name is what somebody searches
   *  for: the rail says Ledger and the page says General ledger. */
  const searchableScreens = React.useMemo(
    () => visibleNav.flatMap((group) => group.links.map((l) => ({
      to: l.to,
      label: l.page || l.label,
      section: group.section,
    }))),
    [visibleNav],
  );
  /** Every path the rail is drawing for this person, which is also every
   *  path `mostUsed` is allowed to offer. One list, one answer: a screen
   *  taken away by the capability matrix stops being counted and stops being
   *  offered at the same moment. */
  const railPaths = React.useMemo(
    () => visibleNav.flatMap((group) => group.links.map((l) => l.to)),
    [visibleNav]);

  const location = useLocation();
  const who = session.me?.id ?? 0;

  // WHAT THIS PERSON OPENS, COUNTED WHERE THEY OPEN IT.
  //
  // Only the screens the rail itself draws, and only on an exact match. A
  // patient's own record is where a lot of a morning goes and there is no
  // version of this that can put `/patients/412` at the top of a sidebar, so
  // counting it would be collecting something nothing can use.
  React.useEffect(() => {
    if (!session.known || !who) return;
    if (!railPaths.includes(location.pathname)) return;
    opened(who, location.pathname);
  }, [session.known, who, railPaths, location.pathname]);

  // AND IT SETTLES ONCE, NOT ON EVERY CLICK.
  //
  // A shortcut is worth having because the hand knows where it is. A list
  // that re-ranked itself as somebody moved around would put a different
  // screen under the cursor every few minutes, which is worse than no list
  // at all - so it is worked out when the session becomes known and then
  // left alone until the next sign-in. Today's clicks show up tomorrow,
  // which is the right pace for a habit.
  const [top, setTop] = useState<string[]>([]);
  const settled = useRef(false);
  React.useEffect(() => {
    if (settled.current || !session.known || !who || !railPaths.length) return;
    settled.current = true;
    setTop(mostUsed(who, railPaths));
  }, [session.known, who, railPaths]);

  /** WHAT THIS PERSON DECIDED TO KEEP AT THE TOP.
   *
   *  Beside "Most used" rather than instead of it, because a habit and a
   *  decision are different facts - see `pinnedScreens.ts`. Unlike the
   *  habits this one moves the moment it is pressed: somebody who has just
   *  pinned a screen is watching to see that it worked. */
  const [pins, setPins] = useState<string[]>([]);
  React.useEffect(() => {
    if (!session.known || !who) return;
    setPins(readPins(who));
  }, [session.known, who]);
  const pin = React.useCallback((path: string) => {
    if (!who) return;
    setPins(togglePin(who, path));
  }, [who]);
  const isPinned = React.useCallback(
    (path: string) => pins.includes(path), [pins]);

  /** The rail's own definition of a path, for the shortcuts above to draw
   *  with. Taken from `visibleNav` so the icon, the label and the colour are
   *  the ones the section below uses - a shortcut that looked different from
   *  the thing it is a shortcut to would have to be read rather than seen. */
  const byPath = React.useMemo(() => {
    const map = new Map<string, NavLinkDef>();
    for (const group of visibleNav) {
      for (const l of group.links) if (!map.has(l.to)) map.set(l.to, l);
    }
    return map;
  }, [visibleNav]);

  const [, setReady] = useState(0);
  const navigate = useNavigate();
  const [palette, setPalette] = useState(false);
  const [keymap, setKeymap] = useState(false);

  // THE COMMANDS THAT WORK WHEREVER SOMEBODY IS.
  //
  // Going somewhere is the commonest thing anybody does and had no shortcut at
  // all: every one of these screens was reachable only by finding it in the
  // sidebar with a mouse. As commands they are searchable by name from any
  // screen, and the handful used all day carry a key as well.
  //
  // Deliberately declared next to nothing in particular. A screen added later
  // adds its own line here, or registers its own command on itself; neither
  // needs this list to be complete, because the palette shows whatever is
  // registered rather than a menu somebody has to remember to update.
  // GATED ON THE SAME CAPABILITIES AS THE RAIL, and that is not a detail.
  // A command is a way into a screen exactly as a sidebar entry is, so a
  // dispensary hidden from the rail and offered by Ctrl+K is not hidden at
  // all — it is hidden from the person who reads and offered to the person who
  // types, which is the wrong way round.
  const where: { id: string; title: string; to: string; keys?: string;
                 group: string; needs?: string | string[] }[] = [
    // ---- the dispensing journey, in the order it happens ---------------
    { id: "go.dispense", title: "Dispense a script", to: "/dispense",
      keys: "Ctrl+D", group: "Dispensing", needs: DISPENSES },
    { id: "go.scripts", title: "Scripts waiting", to: "/scripts",
      group: "Dispensing", needs: SCRIPTS },
    { id: "go.repeats", title: "Repeats due", to: "/repeats",
      group: "Dispensing", needs: SCRIPTS },
    { id: "go.performance", title: "Dispensary performance",
      to: "/dispensary-performance", group: "Dispensing", needs: SCRIPTS },
    { id: "go.history", title: "Dispensing History", to: "/dispensing-history",
      group: "Dispensing", needs: SCRIPTS },
    { id: "go.authorisations", title: "Authorisations", to: "/authorisations",
      group: "Dispensing", needs: CLAIMS },
    // Typed as a verb, because that is how it is asked for. The screen is
    // "Prescriptions on claims"; what somebody wants is to link one.
    { id: "go.claim-paper", title: "Link a prescription to a claim",
      to: "/claim-prescriptions", group: "Dispensing", needs: CLAIMS },
    { id: "go.operations", title: "Dispensary operations",
      to: "/dispensary/operations", group: "Dispensing", needs: SCRIPTS },
    // ---- the till ------------------------------------------------------
    { id: "go.till", title: "Till", to: "/pos", keys: "Ctrl+T", group: "Till" },
    // ---- what somebody checks between scripts --------------------------
    { id: "go.patients", title: "Patients", to: "/patients", group: "People" },
    // The product list is the inventory screen; "/products/:id" is one
    // product and there is no index at "/products".
    { id: "go.stock", title: "Inventory", to: "/stock", group: "Stock",
      needs: VIEW_STOCK },
    { id: "go.reports", title: "Reports", to: "/reports", group: "Reports",
      needs: "reports.money" },
  ];

  const commands = [
    ...where
      // Unknown shows everything, for the reason written out above
      // `visibleNav`: a slow or failed read of the session must look slow
      // rather than look like a smaller product.
      .filter((w) => !w.needs || !session.known
        || (Array.isArray(w.needs) ? w.needs : [w.needs]).some((c) => session.can(c)))
      .map((w) => ({
        id: w.id,
        title: w.title,
        group: w.group,
        keys: w.keys,
        run: () => navigate(w.to),
      })),
    // SEARCH WHATEVER THIS SCREEN SEARCHES.
    //
    // The commonest first act on any list screen, and it had no shortcut on
    // any of them: Scripts, Dispensing history, Repeats and Authorisations all
    // open with the cursor nowhere and a search box a mouse-reach away.
    //
    // Written as a convention rather than as a command per screen, which is
    // the part that matters. A screen marks its search box `data-hk="search"`
    // and inherits this; a screen built next year inherits it by doing the
    // same, without registering anything and without this file knowing that
    // screen exists. The fallback finds an ordinary search input even on a
    // screen that has not been marked at all, so the key is never simply dead.
    { id: "app.search-page", title: "Search this screen", group: "Help",
      keys: "/",
      run: () => {
        const box = document.querySelector<HTMLInputElement>(
          "main [data-hk='search'], main input[type='search']")
          // Nothing marked: the first text box on the screen is, on every
          // list screen in this system, the one that filters it.
          ?? document.querySelector<HTMLInputElement>(
            "main input[type='text']:not([readonly]), main input:not([type])");
        if (!box) return;
        // FOCUSED AFTER THIS KEYSTROKE IS FINISHED WITH, not during it.
        //
        // Focusing inside the handler moves the focus while the browser is
        // still working through the same key press, and the character then
        // arrives at the field that has just taken focus: pressing "/" put a
        // slash in the search box and searched for it. `preventDefault` on the
        // keydown does not help, because the element it was called for is no
        // longer the one receiving the text.
        //
        // Found by pressing the key rather than by reading the code.
        window.setTimeout(() => {
          box.focus();
          box.select();
        }, 0);
      } },
    // The palette's own key, and the key map's. Hidden from the palette: a
    // command to open the thing you already have open is noise in the list.
    { id: "app.palette", title: "Find a command", group: "Help",
      keys: "Ctrl+K", hidden: true, run: () => setPalette(true) },
    { id: "app.keymap", title: "Keyboard shortcuts", group: "Help",
      keys: "Ctrl+/", run: () => setKeymap(true) },
  ];
  useCommands(commands);

  // Everything registered right now, for the key map. Read on each render so
  // that opening it shows the screen somebody is on and not a snapshot from
  // when the shell mounted.
  const mapped = all()
    .filter((c) => c.keys)
    .map((c) => ({
      combo: c.keys as string, label: c.title, short: c.short,
      group: c.group, run: c.run,
      disabled: c.when ? !c.when() : false,
    }));

  // Ask the API whether it is running the code that is on disk. A server left
  // running while the code moves on answers every request happily with
  // yesterday's behaviour, and the symptom is a 404 on an endpoint that plainly
  // exists, which has cost five separate diagnoses here, and once left
  // production serving an API three days older than this front end.
  const [staleApi, setStaleApi] = useState<{ started?: string; written?: string } | null>(null);
  useEffect(() => {
    // `quiet`: this is a check on the SERVER's build, for a banner that warns
    // whoever deploys. Nobody at a counter is waiting for it, so it goes after
    // the screen's own data rather than alongside it.
    api.quiet<{ running_stale_code?: boolean; process_started_at?: string; code_written_at?: string }>(
      "/api/health")
      .then((h) => {
        if (h.running_stale_code) {
          setStaleApi({ started: h.process_started_at, written: h.code_written_at });
        } else if (h.running_stale_code === undefined) {
          // The field is missing, which means the server predates the check
          // itself, so it is older than a version that already knew how to say
          // it was old. The first version of this banner stayed silent in exactly
          // that case, which is the one where it is most needed: a server old
          // enough to lack the field is old enough to be missing endpoints.
          setStaleApi({});
        }
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    // Currency and locale follow the installation's jurisdiction pack.
    api.get<{ locale: string; base_currency: { symbol: string; decimals: number } }>("/api/jurisdiction")
      .then((j) => {
        configureLocale({
          locale: j.locale,
          symbol: j.base_currency.symbol,
          decimals: j.base_currency.decimals,
        });
        setReady((n) => n + 1);   // re-render once formatting is correct
      })
      .catch(() => setReady((n) => n + 1));
  }, []);

  const [collapsed, setCollapsed] = useState(() => {
    // On a phone the sidebar is a drawer, and a drawer that starts open covers
    // the screen you came to look at. The saved preference is a desktop
    // preference; it does not apply where the control means something else.
    if (typeof window !== "undefined" && window.matchMedia("(max-width: 860px)").matches) {
      return true;
    }
    return readStored("rail") === "1";
  });
  useEffect(() => {
    writeStored("rail", collapsed ? "1" : "0");
  }, [collapsed]);

  // A window dragged narrow becomes a phone, and an expanded rail becomes a
  // drawer standing open over the page. It starts closed on a phone already;
  // this is the same decision applied when the viewport changes rather than
  // only when it loads.
  useEffect(() => {
    const phone = window.matchMedia("(max-width: 860px)");
    const shut = (e: MediaQueryListEvent | MediaQueryList) => {
      if (e.matches) setCollapsed(true);
    };
    phone.addEventListener("change", shut);
    return () => phone.removeEventListener("change", shut);
  }, []);

  // Declared after `collapsed`, because a collapsed rail has no width to drag.
  const rail = useRailWidth(collapsed);

  const [menuOpen, setMenuOpen] = useState(false);
  // Held here rather than in the dock, so the chip in the bar and the panel
  // in the corner cannot disagree about whether it is open.
  const dock = useDock();
  const menuRef = useRef<HTMLDivElement>(null);

  // A menu that only closes on its own button is a menu people leave open. Any
  // click elsewhere, and Escape, put it away.
  useEffect(() => {
    if (!menuOpen) return;
    function onDown(e: MouseEvent) {
      if (!menuRef.current?.contains(e.target as Node)) setMenuOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      // SPENT, so a dialog this menu was opened over does not close too.
      // See modalEscape.ts.
      if (e.key === "Escape") { e.preventDefault(); setMenuOpen(false); }
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  /** Signing out. A choice on this machine, and not a choice on the server.
   *
   *  SOMEBODY GOING HOME MAY SIGN OUT OR MAY CLOSE THE LID, and both have to
   *  be fine - a counter is meant to keep working for the next person either
   *  way. What cannot be optional is the system stopping believing they are
   *  standing there, so `stand-down` runs first and runs regardless: it bumps
   *  their counter on the server, and every confirmation naming them stops
   *  verifying on its next use, on this machine and on any other. Clearing
   *  the header here would only convince this browser.
   *
   *  THEN, ON A TILL, THE MACHINE STAYS SIGNED IN AS THE SHOP. The enrolment
   *  is what vouches for it, not the person who just left, so the next person
   *  finds a working counter rather than a password box. On a browser or an
   *  unenrolled machine there is nothing to fall back to, which is the
   *  ordinary sign-out and the door.
   */
  async function logout() {
    try {
      await api.post("/api/auth/stand-down", {});
    } catch {
      /* Going home is not something to be refused. A failure here means the
         counter was not bumped, and the twenty-minute backstop is what
         catches it - which is the behaviour before any of this existed. */
    }
    if (terminalToken() && (await takeTheShopSession())) {
      navigate("/");
      return;
    }
    setToken(null);
    navigate("/login");
  }

  /** ONE LINK, DRAWN ONE WAY.
   *
   *  The shortcuts at the top of the rail and the sections below them are the
   *  same control in two places, so they are the same code in one place: a
   *  shortcut that drew its own icon, its own colour or its own waiting count
   *  would drift from the thing it points at, and the day it did nobody would
   *  know which of the two was right.
   *
   *  `where` only keys the element, because the same screen legitimately
   *  appears twice - once under Most used and once in its own section.
   */
  /** The links that are a PARENT of another link in this rail.
   *
   *  WHY THIS IS COMPUTED AND NOT A FLAG ON EACH ENTRY.
   *
   *  `end` was `l.to === "/"`, so every other link matched on prefix.
   *  Opening Branch Transfers lit up Branch Transfers AND Branches, because
   *  "/branches/transfers" starts with "/branches" - two sections of the
   *  rail claiming to be where you are, which is a rail you stop reading.
   *  Reported as exactly that, and it was true of five screens, not one:
   *  /branches over its transfers and its differences, /people over its
   *  diary, its holidays and its leave.
   *
   *  Derived from NAV itself so it cannot go stale. A flag would have to be
   *  remembered by whoever adds the next nested screen, and the person
   *  adding /stock/whatever next year is not reading this comment.
   */
  const hasChildren = React.useMemo(() => {
    const all = NAV.flatMap((s) => s.links.map((l) => l.to));
    return new Set(all.filter(
      (a) => a !== "/" && all.some((b) => b !== a && b.startsWith(`${a}/`))));
  }, []);

  function navLink(l: NavLinkDef, where = "nav") {
    return (
    <NavLink key={`${where}:${l.to}`} to={l.to}
      /* Exact for the root, and for any link another link sits beneath -
         otherwise a parent stays lit while you are on its child. */
      end={l.to === "/" || hasChildren.has(l.to)}
      // Named whatever the sheet is doing with the label.
      //
      // The visible label is hidden by CSS in two places now: the
      // collapsed desktop rail, and the whole mobile drawer, which
      // is icons only. `display: none` takes text away from a
      // screen reader as well as from the eye, so without this the
      // phone menu would be fifty links called nothing.
      //
      // Stated always rather than conditionally, because the
      // condition is a media query and this is TypeScript: the
      // component cannot see which of the two rules won.
      aria-label={l.label}
      // Collapsed there is no label and no room for a badge, so the
      // count goes into the title — otherwise the rail would say a
      // number belonged to an icon without saying which number.
      title={
        collapsed
          ? counts[l.to] ? `${l.label}. ${counts[l.to].toLocaleString()} need attention` : l.label
          : counts[l.to] ? `${counts[l.to].toLocaleString()} need attention` : undefined
      }
      onClick={() => {
        if (window.matchMedia("(max-width: 860px)").matches) setCollapsed(true);
      }}
      className={({ isActive }) =>
        [isActive ? "active" : "", l.tier === 1 ? "nav-primary" : ""]
          .filter(Boolean).join(" ")}
    >
      {/* The sidebar is the surface somebody looks at every few
          minutes all day, so it is where the four colours are
          actually learnt. The icon carries it; the label stays
          plain, because forty-seven coloured words is a list
          nobody can scan. */}
      <span className={`icon ${routeTone(l.to)}`.trim()}>
        <l.icon size={18} weight={l.tier === 1 ? "fill" : "regular"} />
        {/* Collapsed to a rail there is no room for a number, but
            hiding it entirely would mean the one view that shows
            only icons is also the one that says nothing is waiting.
            A dot keeps the signal without the digits. */}
        {collapsed && counts[l.to] > 0 && <span className="nav-dot" aria-hidden="true" />}
      </span>
      <span className="nav-label">{l.label}</span>
      {!collapsed && counts[l.to] > 0 && (
        <span className="nav-count" aria-hidden="true">
          {shortCount(counts[l.to])}
        </span>
      )}
      {/* THE PIN, AND IT IS NOT A LINK.
          Inside the NavLink so it sits on the row without the row needing a
          second layout, and it stops the press going through - otherwise
          pinning a screen would also navigate to it, which is the one thing
          somebody arranging their rail does not want.
          Hidden until the row is hovered or the screen is already pinned:
          forty-seven pins drawn at rest is a rail of pins. Never in the
          collapsed rail, where there is no room and no label to aim at. */}
      {!collapsed && who > 0 && (
        <span
          role="button"
          tabIndex={0}
          className={`nav-pin${isPinned(l.to) ? " is-on" : ""}`}
          aria-label={isPinned(l.to)
            ? `Unpin ${l.label} from the top`
            : `Pin ${l.label} to the top`}
          aria-pressed={isPinned(l.to)}
          title={isPinned(l.to) ? "Unpin it" : "Pin it to the top"}
          onClick={(e) => { e.preventDefault(); e.stopPropagation(); pin(l.to); }}
          onKeyDown={(e) => {
            if (e.key !== "Enter" && e.key !== " ") return;
            e.preventDefault(); e.stopPropagation(); pin(l.to);
          }}
        >
          <PushPin size={13} weight={isPinned(l.to) ? "fill" : "regular"} />
        </span>
      )}
    </NavLink>
    );
  }

  return (
    /* THE BAR SPANS BOTH COLUMNS, so the two header bands still read as one.
       It used to be the first thing inside `.content`, which pushed only that
       side down: the sidebar's brand row stayed at the top of the screen while
       the top bar beside it began a bar's height lower, and the one horizontal
       line the eye follows across the whole application had a step in it. The
       collapse handle, which is centred on that line, then sat level with the
       countdown instead of with the seam.

       Above the shell it pushes both columns down together. It keeps its own
       sticky top because below 861px the page scrolls normally and the clock
       must not go with it; above that the frame is the viewport and nothing
       scrolls past it anyway. Renders nothing at all for an ordinary account,
       in which case the frame is just the shell. */
    <div className="frame">
    <DemoBar user={user} />
    <div className={`shell${collapsed ? " is-collapsed" : ""}${rail.dragging ? " is-resizing" : ""}`}>
      {/* Behind an open drawer on a phone. Tapping it closes the drawer, which
          is what everybody tries first and what nothing previously answered. */}
      <button type="button" className="nav-scrim" aria-label="Close navigation"
              onClick={() => setCollapsed(true)} />
      {/* One tooltip for the whole application. See the note in Tooltips. */}
      <Tooltips />
      {/* The shared-till lock. It keeps the session and asks who is at the
          keyboard, rather than logging anybody out and losing their work. */}
      {/* Re-reading the session on a hand-over is not a refinement. Without it
          the next person at the keyboard inherits the last one's capabilities,
          which is the exact failure the till lock exists to prevent. */}
      <AssistantDock open={dock.open} onClose={() => dock.setOpen(false)} />
      <TillLock user={atTheKeyboard}
                onActorChange={(u) => { setStandingHere(u); session.refresh(); }} />
      <aside className="sidebar">
        {/* The rail's own edge is the control. `separator` with an orientation
            and a value is what a screen reader needs to announce it as
            something adjustable rather than as a stray button. */}
        <button
          className="rail-resize"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize the navigation. Arrow keys adjust, Home restores the default."
          aria-valuenow={rail.width ?? 248}
          aria-valuemin={rail.min}
          aria-valuemax={rail.max}
          onPointerDown={rail.start}
          onKeyDown={rail.nudge}
          onDoubleClick={() => rail.nudge({ key: "Home", preventDefault() {}, shiftKey: false } as any)}
        />
        <div className="brand">
          {/* The logo as drawn, with its own wordmark and tagline. The mark
              alone takes over when the rail is too narrow for words. Both are
              here and the sheet decides, because the rail's width is a CSS
              state and not something this component knows. */}
          <span className="brand-lockup" role="img"
                aria-label="RX5000, pharmacy operating system" />
          <img className="logo" src="/logo.png" alt="RX5000" />
          <button
            className="rail-toggle"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
            title={collapsed ? "Expand navigation" : "Collapse navigation"}
          >
            {collapsed ? <CaretRight size={14} weight="bold" /> : <CaretLeft size={14} weight="bold" />}
          </button>
        </div>
        <nav className="nav">
          {/* WHAT THIS PERSON KEEPS OPENING, ABOVE EVERYTHING ELSE.
              Asked for from the counter: "the tools that someone is
              constantly using should be the tools that they can constantly
              access, and they are very near and close."

              It earns its place rather than being configured into it. Nobody
              is asked to pin anything, there is nothing to set up and there
              is no screen for it - see `mostUsed.ts` for how a habit is told
              apart from a look, and why the list settles instead of
              reshuffling under the cursor.

              Absent until somebody has a habit, which is the whole of its
              empty state: a heading over nothing would be the product asking
              to be configured. */}
          {/* PINNED FIRST, because it was chosen. "Most used" is earned and
              sits under it; the two are different claims and a rail that
              mixed them could not say which was which. */}
          {pins.length > 0 && (
            <div>
              <div className="nav-section">Pinned</div>
              {pins.map((path) => byPath.get(path))
                   .filter((l): l is NavLinkDef => Boolean(l))
                   .map((l) => navLink(l, "pin"))}
            </div>
          )}
          {top.length > 0 && (
            <div>
              <div className="nav-section">Most used</div>
              {top.map((path) => byPath.get(path))
                  .filter((l): l is NavLinkDef => Boolean(l))
                  .map((l) => navLink(l, "top"))}
            </div>
          )}
          {visibleNav.map((group) => (
            <div key={group.section}>
              <div className="nav-section">{group.section}</div>
              {group.links.map((l) => navLink(l))}
            </div>
          ))}
        </nav>
      </aside>

      <div className="content">
        {/* Who is signed in belongs where people look for it. The top right.
            Rather than at the foot of a rail that collapses to icons. It also
            takes sign-out out of the navigation, where it sat one careless click
            below the last menu item. */}
        <header className="topbar">
          {/* The way into the navigation on a phone.
              It used to be a tab riding on the edge of the drawer itself, so
              once the drawer slid off-screen the handle went most of the way
              with it: about eighteen pixels of a thirty-four pixel button, half
              off the edge of the display, at a height that lined up with
              nothing. Here it sits at the start of the top bar, on the bar's
              own baseline, which is where a phone user reaches for it.
              Desktop keeps the rail's own edge handle and never shows this. */}
          <button
            className="topbar-menu"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Open the menu" : "Close the menu"}
            aria-expanded={!collapsed}
          >
            {collapsed ? <List size={20} weight="bold" /> : <X size={20} weight="bold" />}
          </button>
          {/* THE SEARCH, IN THE SPACE THE BAR WAS ALREADY WASTING.
              The bar is `justify-content: flex-end`, so everything on it sat
              to the right and the whole left half was empty on every screen
              in the product. One box there finds any record this person is
              allowed to see, and the screens as well — the navigation is
              already in this browser and already filtered to them, so "where
              is stock take" answers without a request.

              `visibleNav` is passed rather than imported: it is the list the
              rail itself draws, after the capability, group-wide and platform
              filters, so the search cannot offer a screen the rail would not.
              Importing NAV here instead would be a second filter to keep in
              step with the first. */}
          <TopSearch screens={searchableScreens} />
          {/* Beside the profile, not inside it. Appearance is changed far more
              often than a profile is opened. A till by a window is squinted at
              twice a day, and burying it under a caret makes people live with
              the wrong one. Outside the menu's ref on purpose, so using it also
              closes an open profile menu. */}
          {/* The way in to RX-Assistant, left of both the update chip and the
              branch, because it is the one thing up here somebody reaches for
              on purpose rather than reads in passing. It opens the dock over
              whatever they are doing: the question always arrives mid-script,
              and sending somebody to another page to ask it is the reason they
              would not. */}
          <button
            type="button"
            className={`ax-chip${dock.open ? " is-on" : ""}`}
            onClick={() => dock.setOpen(!dock.open)}
            aria-pressed={dock.open}
            title="Ask RX-Assistant where something is"
          >
            <ClaudeIcon size={14} />
            <span className="ax-chip-name">RX-Assistant</span>
          </button>
          {/* A new version of the till application, when there is one.
              Left of the branch chip, so the two facts about this session.
              What is available and where you are. Sit together, and both are
              read between customers rather than during one. Renders nothing at
              all in a browser tab, which updates by loading the page. */}
          <UpdateChip />
          {/* Which shop you are standing in.
              Every figure below it. The stock on hand, the takings, the
              cash-up. Is that branch's and not the group's, and there was
              nothing on the screen saying so. In a group, the same screen
              showing a different number on a different day is how somebody
              orders against Borrowdale's shelf while standing in Avondale.
              Head office sees "All branches" instead, which is equally a
              fact about what the numbers mean. */}
          {session.me && (() => {
            const me = session.me;
            const choices = me.may_switch ?? [];
            const viewing = viewingBranches();
            // The one-branch case, which is what the chip below the picker
            // and the "you are standing in" fact both want. Several picked
            // is deliberately NOT one of these: see `branchesSaid`.
            const here = viewing.length === 1
              ? choices.find((b) => String(b.id) === viewing[0])
              : undefined;

            /* A choice, for the two people who have one.
               Drawn by this product rather than by the operating system: see
               BranchPicker for why, and for the "add a branch" row a native
               `<select>` had nowhere to put. */
            if (choices.length > 1) {
              return (
                <BranchPicker
                  choices={choices}
                  viewing={viewing}
                  onPick={(value) => {
                    viewBranches(value);
                    /* Reloaded rather than re-rendered. Every figure on
                       screen was fetched under the previous branch, and
                       swapping the header without re-fetching leaves one
                       branch's numbers under another branch's name — which
                       is worse than either of them alone. */
                    window.location.reload();
                  }}
                />
              );
            }

            /* A fact, for everybody else. `branch` first: it is where they
               actually work. `branches[0]` covers the person whose placement
               reaches them through a cover rather than their own record. */
            const mine = me.branch ?? me.branches[0] ?? null;
            if (mine) {
              return (
                <span className="branch-chip"
                      title={`Every figure on screen is ${mine.name}'s`}>
                  <Storefront size={13} weight="fill" aria-hidden="true" />
                  <span className="branch-name">{mine.name}</span>
                </span>
              );
            }

            /* Placed nowhere. This used to render "All branches", which told a
               till operator they were looking at the whole group when what had
               actually happened is that nobody had assigned them a shop. It
               says so instead, because it is a thing an administrator can fix
               in a minute and could not previously see. */
            if (me.all_branches) {
              return (
                <span className="branch-chip is-unplaced"
                      title="Nobody has assigned this account to a branch, so it is seeing every branch's figures. An administrator can set one under Staff.">
                  <Buildings size={13} weight="fill" aria-hidden="true" />
                  <span className="branch-name">No branch set</span>
                </span>
              );
            }
            return null;
          })()}
          {/* WHO THE NEXT THING WRITTEN WILL BELONG TO.
              The corner below names whose SESSION this is, which on a shared
              till is whoever signed the machine in this morning. When
              somebody else has named themselves at the keyboard, that is the
              person every record from here on will carry, and saying so is
              not decoration: a hand-over nobody can see on screen is the same
              invisible mis-attribution this whole mechanism exists to stop,
              only pointing the other way. Clicking it hands the till back. */}
          {/* A CHIP USED TO SAY "VANESSA RECORDING" HERE. It is now the
              second of two half-overlapping faces in the corner below.

              A chip was a third named thing in a bar that already names the
              machine and names the session, and it said in words what two
              faces say at a glance. Asked for from the counter: the avatar
              beside the avatar, "half overlap, like what you do when you
              showcase avatars of happy customers on websites". Nothing is
              lost - the explanation is in the corner's title and the way
              back is in its menu, which is where `prose-goes-behind-the-icon`
              says both belong. */}
          {/* What this machine can scan with. A workstation fact, so it
              sits with the other workstation facts rather than on five
              separate toolbars. */}
          <ScannerChip />
          {/* Beside the profile and before the separator, because it is about
              the person rather than about this machine - everything to the
              left of it is a workstation fact. */}
          <NotificationBell />
          <ThemeToggle />
          <span className="topbar-sep" aria-hidden="true" />
          <div className="topbar-right" ref={menuRef}>
            <button
              className="me"
              title={handing && standingHere
                ? `This is ${user?.full_name ?? "another person"}'s session. `
                  + `Everything from here on is recorded against `
                  + `${standingHere.full_name || standingHere.username}.`
                : undefined}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((o) => !o)}
            >
              {/* WHOSE SESSION, AND WHO IS ACTUALLY AT THE KEYBOARD.
                  Two faces, half overlapping, the way a row of people is
                  always drawn. The session's own face is behind and to the
                  left; the person the next record will be written against is
                  in front and to the right, because that is the one the
                  answer depends on. One face on its own means they are the
                  same person, which is the ordinary case and needs no
                  explaining at all. */}
              <span className={`me-avatar${handing ? " is-shared" : ""}`}>
                <Blobatar seed={user?.avatar_seed} name={user?.full_name}
                          id={user?.id} size={28} />
                {handing && standingHere && (
                  <span className="me-avatar-standing">
                    <Blobatar seed={standingHere.avatar_seed}
                              name={standingHere.full_name}
                              id={standingHere.id} size={28} />
                  </span>
                )}
              </span>
              <span className="me-text">
                <span className="who">
                  {handing && standingHere
                    ? (standingHere.full_name || standingHere.username)
                    : (user?.full_name ?? "…")}
                </span>
                {/* NOT THE ROLE, DURING A HAND-OVER. The role shown under
                    somebody else's name was the session's role rather than
                    theirs, which is the same mis-attribution the two faces
                    are here to prevent. */}
                <span className="role">
                  {handing
                    ? `recording \u00b7 ${user?.full_name ?? "another"}'s session`
                    : user?.role}
                </span>
              </span>
              <CaretDown size={12} weight="bold" className="me-caret" />
            </button>

            {menuOpen && (
              <div className="me-menu" role="menu">
                <div className="me-menu-head">
                  <span className="me-avatar">
                <Blobatar seed={user?.avatar_seed} name={user?.full_name}
                          id={user?.id} size={28} />
              </span>
                  <span className="me-text">
                    <span className="who">{user?.full_name ?? "…"}</span>
                    <span className="role">{user?.role}</span>
                  </span>
                </div>
                <NavLink to="/profile" role="menuitem" onClick={() => setMenuOpen(false)}>
                  <UserCircle size={16} /> Your profile
                </NavLink>
                <NavLink to="/system" role="menuitem" onClick={() => setMenuOpen(false)}>
                  <Gear size={16} /> Settings
                </NavLink>
                {/* THE WAY BACK, WHICH THE CHIP USED TO BE.
                    Clicking the chip called `lockGate.lock()`, which clears
                    the standing person and asks for a code again. Taking the
                    chip away without putting that somewhere would have left
                    a hand-over with no end to it - the exact shape of
                    `a-notice-must-open-a-page-that-can-act`, only worse,
                    because there would be no notice either. */}
                {handing && standingHere && (
                  <>
                    <div className="me-menu-sep" role="separator" />
                    <button role="menuitem"
                            onClick={() => { setMenuOpen(false);
                                             lockGate.lock(); }}>
                      <ArrowUUpLeft size={16} />{" "}
                      Stop recording as{" "}
                      {(standingHere.full_name
                        || standingHere.username).split(" ")[0]}
                    </button>
                  </>
                )}
                <div className="me-menu-sep" role="separator" />
                <button role="menuitem" className="is-leave" onClick={logout}>
                  {/* On a till the machine stays working and only the person
                      leaves, so "Sign out" would overstate it: nothing is
                      being shut and nobody needs a password to carry on. */}
                  <SignOut size={16} />{" "}
                  {terminalToken() ? "Hand the till back" : "Sign out"}
                </button>
              </div>
            )}
          </div>
        </header>

        {/* NOTHING IS ANNOUNCED ABOUT A CODE BEING USED.
            A bar used to sit here listing where the signed-in person's own
            code had been used. Asked for from the counter: "if i use
            vanessa's code while logged in as another person, it should work,
            period, no recording components etc, its should all be happening
            in the background." So it does: every use is still written to the
            activity log, which is where somebody actually investigating one
            should be, and the screen says nothing. */}

        {staleApi && (
          // WRITTEN FOR WHOEVER IS READING IT, WHICH IS NOT A DEVELOPER.
          //
          // It used to open "The server is running older code than is on
          // disk" and close "Restart the API", with a sentence about
          // endpoints answering 404 in between. A pharmacy owner read that
          // and learned nothing they could act on: they cannot restart an
          // API and do not know what one is. All it told them was that
          // something was wrong with the software they had paid for.
          //
          // So the first line now says what it means for them, and the
          // detail that identifies the fault is kept, underneath, for
          // whoever can act on it. Still not dismissible: the alternative is
          // an afternoon lost to a screen that half works.
          <div className="stale-api" role="status">
            <b>Some of this system is out of date.</b>{" "}
            Most of it works normally. A few screens may not load, or may say
            something has gone wrong when it has not. Nothing you do can
            damage anything, and no data is at risk.{" "}
            <span className="stale-who">
              Whoever looks after this installation needs to restart the
              server to put it right.
            </span>
            {staleApi.started && staleApi.written && (
              <span className="stale-detail">
                The server started {fmtDateTime(staleApi.started)} and the
                software was last updated {fmtDateTime(staleApi.written)}.
              </span>
            )}
          </div>
        )}

        {/* Above everything, on every screen, because the whole point is that
            it cannot be missed or navigated away from. */}
        <ActingAs />

        <main className="main">{children}</main>
      </div>

      {/* THE WAY IN TO EVERYTHING, on every authenticated screen.
          Mounted here rather than per page so that a command registered
          anywhere is reachable from anywhere, which is the whole point of a
          registry: the pathways are not ours to enumerate. */}
      <Palette open={palette} onClose={() => setPalette(false)} />
      {/* THE COUNTER, CALLED WHEN MONEY ARRIVES AT IT.
          Mounted here for the same reason as the palette: a cashier checking a
          price or looking up a patient is still the person the customer is
          walking towards, and a prompt that only works on the till screen is a
          prompt for somebody who was already looking at the till. It renders
          nothing at all for anybody who is not at a counter — the server
          decides that, in services/till.py, so there is no setting to tick and
          a dispenser is never interrupted by money they themselves sent. */}
      <TillCall />
      {/* The key map reads the live registry, so it shows the shortcuts of the
          screen somebody is actually on plus the ones that work everywhere. */}
      <KeyMap keys={mapped} open={keymap} onClose={() => setKeymap(false)} />
    </div>
    </div>
  );
}
