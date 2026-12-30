import { lazy, Suspense, useEffect } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";

import { watchEscape } from "./escape";
import { adoptPrinter } from "./shellPrinter";
import { watchClippedCells } from "./clippedTitles";
import Layout from "./components/Layout";
// 645 KB, and it used to be imported by `main.tsx`, which every
// portal loads too. A patient opening a link from an SMS on a
// Zimbabwean mobile connection downloaded the whole dispensary to
// find out whether their tablets were ready. It belongs to the
// staff application, so it is imported by the staff application.
import "./styles.css";

const WillCall = lazy(() => import("./pages/WillCall"));
const Samples = lazy(() => import("./pages/Samples"));
const Recall = lazy(() => import("./pages/Recall"));
const Payables = lazy(() => import("./pages/Payables"));
const ClaimBatchDetail = lazy(() => import("./pages/ClaimBatchDetail"));
const WaybillDetail = lazy(() => import("./pages/WaybillDetail"));
const DispensingHistory = lazy(() => import("./pages/DispensingHistory"));
const Performance = lazy(() => import("./pages/Performance"));
const Targets = lazy(() => import("./pages/Targets"));
const Expenses = lazy(() => import("./pages/Expenses"));
const DispensaryPerformance = lazy(() => import("./pages/DispensaryPerformance"));
const MoneyOwed = lazy(() => import("./pages/MoneyOwed"));
const WillCallBag = lazy(() => import("./pages/WillCallBag"));
const ToFollowDetail = lazy(() => import("./pages/ToFollowDetail"));
const SchemeCalendar = lazy(() => import("./pages/SchemeCalendar"));
const SupplierDetail = lazy(() => import("./pages/SupplierDetail"));
const ClaimDetail = lazy(() => import("./pages/ClaimDetail"));
const ClaimRecovery = lazy(() => import("./pages/ClaimRecovery"));
const ClaimCheck = lazy(() => import("./pages/ClaimCheck"));
const ClaimMatching = lazy(() => import("./pages/ClaimMatching"));
const ClaimPrescriptions = lazy(() => import("./pages/ClaimPrescriptions"));
const ClaimQueries = lazy(() => import("./pages/ClaimQueries"));
const ClaimAssessment = lazy(() => import("./pages/ClaimAssessment"));
const ClaimsRouting = lazy(() => import("./pages/ClaimsRouting"));
const SchemeDetail = lazy(() => import("./pages/SchemeDetail"));
const PriceRules = lazy(() => import("./pages/PriceRules"));
const ClaimReceivables = lazy(() => import("./pages/ClaimReceivables"));
const ClaimReceivableDetail = lazy(
  () => import("./pages/ClaimReceivableDetail"));
const PayOfficeDetail = lazy(() => import("./pages/PayOfficeDetail"));
const MyCodes = lazy(() => import("./pages/MyCodes"));
const CodesToDecide = lazy(() => import("./pages/CodesToDecide"));
const BatchDetail = lazy(() => import("./pages/BatchDetail"));
const MovementDetail = lazy(() => import("./pages/MovementDetail"));
const GoodsReceiptDetail = lazy(() => import("./pages/GoodsReceiptDetail"));
const ReceiveStock = lazy(() => import("./pages/ReceiveStock"));
const Quotations = lazy(() => import("./pages/Quotations"));
const StaffPeople = lazy(() => import("./pages/Staff"));
const QuotationDetail = lazy(() => import("./pages/QuotationDetail"));
const SupplierReturnDetail = lazy(() => import("./pages/SupplierReturnDetail"));
const StockTakeDetail = lazy(() => import("./pages/StockTakeDetail"));
const AuditDetail = lazy(() => import("./pages/AuditDetail"));
const Suppliers = lazy(() => import("./pages/Suppliers"));
const Rfqs = lazy(() => import("./pages/Rfqs"));
const RfqDetail = lazy(() => import("./pages/RfqDetail"));
const PrescriptionDetail = lazy(() => import("./pages/PrescriptionDetail"));
const StaffDetail = lazy(() => import("./pages/StaffDetail"));
const PrescriberDetail = lazy(() => import("./pages/PrescriberDetail"));
const ShiftDetail = lazy(() => import("./pages/ShiftDetail"));
const MessageDetail = lazy(() => import("./pages/MessageDetail"));
const CampaignDetail = lazy(() => import("./pages/CampaignDetail"));
const InvoiceDetail = lazy(() => import("./pages/InvoiceDetail"));
const LeadDetail = lazy(() => import("./pages/LeadDetail"));
const Welcome = lazy(() => import("./pages/Welcome"));
const Training = lazy(() => import("./pages/Training"));
import { getToken } from "./api";
import Login from "./pages/Login";
import { PageSkeleton } from "./components/Skeleton";
import { DownloadProvider } from "./downloads";
import { ToastProvider } from "./components/Toast";
import { DoingProvider } from "./components/Doing";
import { ConfirmProvider } from "./components/Confirm";
import { ConnectionProvider } from "./components/Connection";
import { ScannerProvider } from "./components/ScannerHub";
import { TakeItBackHost } from "./components/TakeItBack";
import { watchForNames } from "./lib/caps";
import { SessionProvider, landingFor, useSession } from "./session";
import { useFieldFlow } from "./hooks/useFieldFlow";

/* Every page is split out of the initial bundle. A till on a mobile
 * connection pays for the whole application on first load otherwise, and
 * a pharmacist only ever opens three or four screens. Login stays eager:
 * it is the first thing a signed-out user sees and must not wait on a
 * second round trip. */
const AccountDetail = lazy(() => import("./pages/AccountDetail"));
const Profile = lazy(() => import("./pages/Profile"));
const PhoneScanner = lazy(() => import("./pages/PhoneScanner"));
const Accounts = lazy(() => import("./pages/Accounts"));
const CreditAccounts = lazy(() => import("./pages/CreditAccounts"));
const CreditAccountDetail = lazy(() => import("./pages/CreditAccountDetail"));
const Admin = lazy(() => import("./pages/Admin"));
const Assistant = lazy(() => import("./pages/Assistant"));
const CardReconciliation = lazy(() => import("./pages/CardReconciliation"));
const StockTakeCoverage = lazy(() => import("./pages/StockTakeCoverage"));
// EMPLOYING PEOPLE, which is not the same module as who may sign in. Six
// screens on one strip: the staff file, the dates that bite, the payroll and
// its runs, leave, and the PAYE tables the payroll reads from.
const People = lazy(() => import("./pages/People"));
const EmployeeRecord = lazy(() => import("./pages/EmployeeRecord"));
const HrDiary = lazy(() => import("./pages/HrDiary"));
const Payroll = lazy(() => import("./pages/Payroll"));
const PayrollRun = lazy(() => import("./pages/PayrollRun"));
const Leave = lazy(() => import("./pages/Leave"));
const TaxTables = lazy(() => import("./pages/TaxTables"));
const Holidays = lazy(() => import("./pages/Holidays"));
const ClaimNh263 = lazy(() => import("./pages/ClaimNh263"));
const ClaimDecisions = lazy(() => import("./pages/ClaimDecisions"));
const ClaimAging = lazy(() => import("./pages/ClaimAging"));
const CaseDetail = lazy(() => import("./pages/CaseDetail"));
const ContactDetail = lazy(() => import("./pages/ContactDetail"));
const CrmReports = lazy(() => import("./pages/CrmReports"));
const Dashboard = lazy(() => import("./pages/Dashboard"));

/** The root, which is not everybody's home.
 *
 *  THE SIGN-IN ALREADY KNEW THIS AND NOTHING ELSE DID.
 *
 *  `landingFor` sends a pharmacist to the dispensary and a cashier to the
 *  till, and it was consulted in exactly one place: the moment somebody
 *  signed in. Every later arrival at "/" - a reload with the root in the
 *  address bar, a bookmark, the browser's back button, any `navigate("/")` -
 *  rendered the Command Centre regardless of whose screen it is.
 *
 *  That was survivable while the Command Centre answered everybody. It
 *  stopped being survivable when it was gated on `reports.money`, which is
 *  right - it is the whole business's takings, margin and profit - because
 *  the page then loads and the server refuses it, and a pharmacist is told
 *  "A pharmacist may not do this. It belongs to: admin, manager,
 *  accountant." on a screen they did not ask for.
 *
 *  Reported exactly that way from the counter. So the root asks the same
 *  question the sign-in asks, and sends them where they work instead.
 *
 *  `replace` so the refused screen never enters the history: a Back press
 *  that returns you to a refusal is its own small trap.
 */
function Home() {
  const { can, role, loading, known } = useSession();
  // WAIT FOR THE ANSWER. Before the session lands `can` refuses everything,
  // so deciding now would bounce the owner off their own first screen.
  if (loading || !known) return <PageSkeleton />;
  const where = landingFor(can, role);
  return where === "/" ? <Dashboard /> : <Navigate to={where} replace />;
}
const DealDetail = lazy(() => import("./pages/DealDetail"));
const DeferredClaims = lazy(() => import("./pages/DeferredClaims"));
const Scorecard = lazy(() => import("./pages/Scorecard"));
const BranchPerformance = lazy(() => import("./pages/BranchPerformance"));
const BinDetail = lazy(() => import("./pages/BinDetail"));
const BinsUnassigned = lazy(() => import("./pages/BinsUnassigned"));
const StockCategories = lazy(() => import("./pages/StockCategories"));
const Pharmacies = lazy(() => import("./pages/Pharmacies"));
const RemittanceDetail = lazy(() => import("./pages/RemittanceDetail"));
const Deliveries = lazy(() => import("./pages/Deliveries"));
const Drivers = lazy(() => import("./pages/Drivers"));
const Reconciliation = lazy(() => import("./pages/Reconciliation"));
const Seasons = lazy(() => import("./pages/Seasons"));
const Compliance = lazy(() => import("./pages/Compliance"));
const ComplianceDocument = lazy(() => import("./pages/ComplianceDocument"));
const HeadOffice = lazy(() => import("./pages/HeadOffice"));
const Settlements = lazy(() => import("./pages/Settlements"));
const StockPerformance = lazy(() => import("./pages/StockPerformance"));
const DispensingDetail = lazy(() => import("./pages/DispensingDetail"));
const DispensaryOperations = lazy(() => import("./pages/DispensaryOperations"));
const Scripts = lazy(() => import("./pages/Scripts"));
const RepeatDetail = lazy(() => import("./pages/RepeatDetail"));
const BankReconciliation = lazy(() => import("./pages/BankReconciliation"));
const DriverDetail = lazy(() => import("./pages/DriverDetail"));
const Dispense = lazy(() => import("./pages/Dispense"));
const HelpDesk = lazy(() => import("./pages/HelpDesk"));
const AccountLedger = lazy(() => import("./pages/AccountLedger"));
const JournalDetail = lazy(() => import("./pages/JournalDetail"));
const Leads = lazy(() => import("./pages/Leads"));
const Ledger = lazy(() => import("./pages/Ledger"));
const Marketing = lazy(() => import("./pages/Marketing"));
const OrderDetail = lazy(() => import("./pages/OrderDetail"));
const Orders = lazy(() => import("./pages/Orders"));
const POS = lazy(() => import("./pages/POS"));
const PatientDetail = lazy(() => import("./pages/PatientDetail"));
const Patients = lazy(() => import("./pages/Patients"));
const Periods = lazy(() => import("./pages/Periods"));
const Pipeline = lazy(() => import("./pages/Pipeline"));
const ProductDetail = lazy(() => import("./pages/ProductDetail"));
const BranchDetail = lazy(() => import("./pages/BranchDetail"));
const Register = lazy(() => import("./pages/Register"));
const Reminders = lazy(() => import("./pages/Reminders"));
const Repeats = lazy(() => import("./pages/Repeats"));
const Reports = lazy(() => import("./pages/Reports"));
const SaleDetail = lazy(() => import("./pages/SaleDetail"));
const Shifts = lazy(() => import("./pages/Shifts"));
const Cashbook = lazy(() => import("./pages/Cashbook"));
const TillExpenses = lazy(() => import("./pages/TillExpenses"));
const Claiming = lazy(() => import("./pages/Claiming"));
const StockTake = lazy(() => import("./pages/StockTake"));
const Remittances = lazy(() => import("./pages/Remittances"));
const Authorisations = lazy(() => import("./pages/Authorisations"));
const Compounding = lazy(() => import("./pages/Compounding"));
const Branches = lazy(() => import("./pages/Branches"));
const CountTransferIn = lazy(() => import("./pages/CountTransferIn"));
const RaiseTransferNote = lazy(() => import("./pages/RaiseTransferNote"));
const TransferDifferences = lazy(() => import("./pages/TransferDifferences"));
const TransferFeed = lazy(() => import("./pages/TransferFeed"));
const Notifications = lazy(() => import("./pages/Notifications"));
const Stock = lazy(() => import("./pages/Stock"));
const System = lazy(() => import("./pages/System"));
const ToFollows = lazy(() => import("./pages/ToFollows"));


function Protected({ children }: { children: JSX.Element }) {
  if (!getToken()) return <Navigate to="/login" replace />;
  // Who they are and what they may do, fetched once and read by every screen
  // inside. Mounted here rather than at the top so the login page does not ask
  // the server about a session that does not exist yet.
  return <SessionProvider>{children}</SessionProvider>;
}

/** Escape takes back one step, wherever somebody is.
 *
 *  Mounted once, inside the router, because the last step back — when no
 *  dialog or menu is open — is the screen itself. Everything above that is
 *  handled in `escape.ts`, which knows nothing about routing.
 */
/** Enter walks the fields and the arrows steer between them, everywhere.
 *
 *  Mounted once, here, rather than written into each screen: thirty-four
 *  files already handle Enter for their own reasons, and the way to keep
 *  them from disagreeing is for the general rule to live in one place and
 *  stand aside wherever a particular one has already answered. */
function FieldsFlow() {
  useFieldFlow();
  return null;
}

function EscapeGoesBack() {
  const navigate = useNavigate();
  useEffect(() => watchEscape(() => navigate(-1)), [navigate]);
  return null;
}

/** ASK THE MACHINE WHAT IS PLUGGED INTO IT, ONCE, ON THE WAY IN.
 *
 *  Nothing on a till should have to wait for this, and nothing does: it is one
 *  question to the shell, answered in a millisecond, and its only purpose is
 *  that the screens which have to SAY where a label is going have an answer
 *  before somebody presses the button rather than after.
 *
 *  The printing itself does not depend on it — `labelRun` asks for itself if
 *  nobody has — so a failure here costs a tooltip and not a label.
 *
 *  A browser tab returns immediately with nothing, which is correct: a browser
 *  cannot choose a printer, and this must not make it look as though it can.
 */
function LearnThePrinters() {
  useEffect(() => { void adoptPrinter(); }, []);
  return null;
}

/** Every table in the staff application gains a hover for the values it had to
 *  cut off. One delegated listener; see `clippedTitles.ts` for why it is here
 *  and not in a table component.
 *
 *  Staff-side rather than in `App`, so a patient opening a link from an SMS
 *  does not install a listener for tables they will never be shown. */
function ReadTheCellsThatDidNotFit() {
  useEffect(watchClippedCells, []);
  // Names show capitals as they are typed, so the field agrees with what the
  // server will store. The server is what makes it true - see `app/caps.py`.
  useEffect(watchForNames, []);
  return null;
}

export default function Staff() {
  return (
    <ToastProvider>
      <DownloadProvider>
    {/* Work the counter started and need not wait for. */}
    <DoingProvider>
    <ConfirmProvider>
    <ConnectionProvider>
      <ScannerProvider>
    <EscapeGoesBack />
    <FieldsFlow />
    {/* The reverse dialog the work chip opens. Here and not on the console,
        because the console is the one screen that is gone by the time
        somebody wants it. */}
    <TakeItBackHost />
    <LearnThePrinters />
    <ReadTheCellsThatDidNotFit />
    <Routes>
      <Route path="/login" element={<Login />} />
      {/* Public, because the person reading either of these has no account yet.
          Lazily loaded: neither is on the path of anybody who works here, and a
          till on a slow branch line should not pay for them at startup. */}
      <Route path="/welcome" element={<Suspense fallback={null}><Welcome /></Suspense>} />
      <Route path="/training" element={<Suspense fallback={null}><Training /></Suspense>} />
      {/* A phone borrowed as a scanner. Public for the same reason the portal
          is: nobody signs in here. The pairing code shown on the counter's
          screen is the credential, and a member of staff typing their password
          into a phone at a counter in front of a queue is a worse trade than a
          code that dies in three minutes. */}
      <Route
        path="/scanner"
        element={<Suspense fallback={null}><PhoneScanner /></Suspense>}
      />
      <Route
        path="/*"
        element={
          <Protected>
            <Layout>
              {/* Inside Layout on purpose: the chrome stays put and only
                  the page area waits. A boundary above this would blank
                  the whole application on every navigation. */}
              <Suspense fallback={<PageSkeleton />}>
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/patients" element={<Patients />} />
                <Route path="/patients/:id" element={<PatientDetail />} />
                <Route path="/dispense" element={
                  <Dispense />} />
                <Route path="/to-follows" element={<ToFollows />} />
                <Route path="/will-call" element={<WillCall />} />
                <Route path="/samples" element={<Samples />} />
                <Route path="/recall" element={<Recall />} />
                <Route path="/payables" element={<Payables />} />
                <Route path="/dispensing-history" element={<DispensingHistory />} />
                <Route path="/performance" element={<Performance />} />
                <Route path="/targets" element={<Targets />} />
                <Route path="/expenses" element={<Expenses />} />
                <Route path="/dispensary-performance" element={<DispensaryPerformance />} />
                <Route path="/dispensary/operations" element={<DispensaryOperations />} />
                <Route path="/dispensings/:id" element={<DispensingDetail />} />
                <Route path="/scripts" element={<Scripts />} />
                <Route path="/money-owed" element={<MoneyOwed />} />
                <Route path="/will-call/:id" element={<WillCallBag />} />
                <Route path="/to-follows/:id" element={<ToFollowDetail />} />
                <Route path="/claiming-calendar" element={<SchemeCalendar />} />
                {/* There was no supplier list at all: create, edit and
                    retire had existed with no caller anywhere, so a
                    wholesaler could only be reached from an order. */}
                {/* Asking several wholesalers before buying, which had
                    no model, no endpoint and no screen. */}
                <Route path="/rfqs" element={<Rfqs />} />
                <Route path="/rfqs/:id" element={<RfqDetail />} />
                <Route path="/suppliers" element={<Suppliers />} />
                <Route path="/suppliers/:id" element={<SupplierDetail />} />
                <Route path="/claims/:id" element={<ClaimDetail />} />
                <Route path="/claim-batches/:id" element={<ClaimBatchDetail />} />
                <Route path="/batches/:id" element={<BatchDetail />} />
                {/* A movement had no page of its own: clicking a row went to
                    the product, which is what the reader was already looking
                    at. */}
                <Route path="/movements/:id" element={<MovementDetail />} />
                {/* Both endpoints have existed since the documents were
                    built and nothing reached them, so a delivery and a
                    return could be listed and never opened. */}
                <Route path="/deliveries/:id" element={<GoodsReceiptDetail />} />
                {/* A delivery with no purchase order behind it. */}
                <Route path="/receive" element={<ReceiveStock />} />
                <Route path="/staff" element={<StaffPeople />} />
                <Route path="/quotations" element={<Quotations />} />
                <Route path="/quotations/:id" element={<QuotationDetail />} />
                <Route path="/returns/:id" element={<SupplierReturnDetail />} />
                {/* Past counts were unreachable: the screen loaded the open
                    one and no endpoint listed the rest. */}
                <Route path="/stock-takes/:id" element={<StockTakeDetail />} />
                {/* Audit rows were not even clickable, and there was no
                    endpoint behind them. */}
                <Route path="/audit/:id" element={<AuditDetail />} />
                <Route path="/prescriptions/:id" element={<PrescriptionDetail />} />
                <Route path="/staff/:id" element={<StaffDetail />} />
                <Route path="/prescribers/:id" element={<PrescriberDetail />} />
                <Route path="/shifts/:id" element={<ShiftDetail />} />
                <Route path="/messages/:id" element={<MessageDetail />} />
                <Route path="/campaigns/:id" element={<CampaignDetail />} />
                <Route path="/payables/invoices/:id" element={<InvoiceDetail />} />
                <Route path="/leads/:id" element={<LeadDetail />} />
                <Route path="/periods" element={<Periods />} />
                <Route path="/system" element={<System />} />
                <Route path="/claims-held" element={<DeferredClaims />} />
                <Route path="/scorecard" element={<Scorecard />} />
                <Route path="/branches/transfers/new" element={<RaiseTransferNote />} />
                <Route path="/branches/differences" element={<TransferDifferences />} />
                {/* Registered ABOVE "/branches/transfers/:id", or "feed"
                    would be read as a note id and the page would ask the
                    server for note "feed". */}
                <Route path="/branches/transfers" element={<TransferFeed />} />
                <Route path="/branches/transfers/:id" element={<CountTransferIn />} />
                <Route path="/notifications" element={<Notifications />} />
                <Route path="/branches/:id" element={<BranchDetail />} />
                <Route path="/branches/:id/performance" element={<BranchPerformance />} />
                {/* A shelf is a place somebody walks to, so it gets an
                    address that can be sent to them. */}
                {/* Above /bins/:bin, or "unassigned" is read as the name
                    of a shelf and opens an empty one. */}
                <Route path="/bins/unassigned" element={<BinsUnassigned />} />
                <Route path="/bins/:bin" element={<BinDetail />} />
                <Route path="/stock-categories" element={<StockCategories />} />
                <Route path="/pharmacies" element={<Pharmacies />} />
                <Route path="/remittances/:id" element={<RemittanceDetail />} />
                <Route path="/deliveries" element={<Deliveries />} />
                <Route path="/waybills/:id" element={<WaybillDetail />} />
                <Route path="/drivers" element={<Drivers />} />
                <Route path="/drivers/:id" element={<DriverDetail />} />
                <Route path="/repeats" element={<Repeats />} />
                <Route path="/repeats/:id" element={<RepeatDetail />} />
                <Route path="/ledger" element={<Ledger />} />
                <Route path="/ledger/entries/:id" element={<JournalDetail />} />
                <Route path="/ledger/accounts/:code" element={<AccountLedger />} />
                <Route path="/pos" element={<POS />} />
                <Route path="/sales/:id" element={<SaleDetail />} />
                <Route path="/stock" element={<Stock />} />
                <Route path="/products/:id" element={<ProductDetail />} />
                <Route path="/orders" element={<Orders />} />
                <Route path="/orders/:id" element={<OrderDetail />} />
                <Route path="/register" element={
                  <Register />} />
                <Route path="/reminders" element={<Reminders />} />
                <Route path="/shifts" element={<Shifts />} />
                <Route path="/till-expenses" element={<TillExpenses />} />
                <Route path="/cashbook" element={<Cashbook />} />
                <Route path="/claim-recovery" element={<ClaimRecovery />} />
                <Route path="/claim-check" element={<ClaimCheck />} />
                <Route path="/codes-to-decide" element={<CodesToDecide />} />
                <Route path="/claim-matching" element={<ClaimMatching />} />
                {/* The paper behind the claim, which is what a
                    funder asks for when it holds one back. */}
                <Route path="/claim-prescriptions"
                       element={<ClaimPrescriptions />} />
                <Route path="/claim-queries" element={<ClaimQueries />} />
                {/* Whether a claim reaches a funder at all, which nothing in
                    the product could say. The endpoint behind it had been
                    answering since it was written and had no caller. */}
                <Route path="/claims-routing" element={<ClaimsRouting />} />
                <Route path="/claim-assessment" element={<ClaimAssessment />} />
                {/* The funder's own page. Every claims screen named a scheme
                    and none of them could open one. */}
                <Route path="/schemes/:id" element={<SchemeDetail />} />
                {/* The standing agreements about price, as against the
                    one-off override at the counter. */}
                <Route path="/price-rules" element={<PriceRules />} />
                {/* What the funders owe, by age. Reached from Claims and from
                    Accounts: the same screen, because two screens showing one
                    thing is how they start to disagree. */}
                <Route path="/claim-receivables" element={<ClaimReceivables />} />
                {/* The claims behind one funder's figure. Without it the
                    total is something to believe rather than to check. */}
                <Route path="/claim-receivables/:id"
                       element={<ClaimReceivableDetail />} />
                {/* Where a claim is SENT, as against who owes the money. The
                    claiming screen is organised by these and the office was
                    the only thing on it that opened nothing. */}
                <Route path="/pay-offices/:id" element={<PayOfficeDetail />} />
                <Route path="/my-codes" element={<MyCodes />} />
                <Route path="/claiming" element={<Claiming />} />
                <Route path="/stock-take" element={<StockTake />} />
                {/* WHICH PARTS OF THE SHOP HAVE NOT BEEN COUNTED.
                    Under /stock-take rather than /stock-takes: the plural is
                    the detail route for one past count, and splitting the
                    counting screens across both spellings is how a tab strip
                    comes to point at a page that is not there. */}
                <Route path="/stock-take/coverage" element={<StockTakeCoverage />} />
                {/* /people/diary and /people/leave sit above /people/:id
                    because that is the reading order; the router ranks a
                    static segment above a dynamic one itself, so "diary" is
                    never matched as an employee id either way. */}
                <Route path="/people" element={<People />} />
                <Route path="/people/diary" element={<HrDiary />} />
                <Route path="/people/leave" element={<Leave />} />
                <Route path="/people/holidays" element={<Holidays />} />
                <Route path="/people/:id" element={<EmployeeRecord />} />
                <Route path="/payroll" element={<Payroll />} />
                <Route path="/payroll/tax-tables" element={<TaxTables />} />
                <Route path="/payroll/:id" element={<PayrollRun />} />
                <Route path="/remittances" element={<Remittances />} />
                <Route path="/authorisations" element={<Authorisations />} />
                <Route path="/compounding" element={<Compounding />} />
                <Route path="/branches" element={<Branches />} />
                {/* The hub, then the two that need a file uploaded. Cash,
                    claims and stock keep the screens they already had and
                    are reached from the same strip. */}
                <Route path="/seasons" element={<Seasons />} />
                <Route path="/stock-performance" element={<StockPerformance />} />
                <Route path="/compliance" element={<Compliance />} />
                <Route path="/compliance/documents/:id" element={<ComplianceDocument />} />
                <Route path="/head-office" element={<HeadOffice />} />
                <Route path="/reconciliation/settlements" element={<Settlements />} />
                <Route path="/reconciliation" element={<Reconciliation />} />
                <Route path="/reconciliation/card" element={<CardReconciliation />} />
                <Route path="/reconciliation/bank" element={<BankReconciliation />} />
                <Route path="/reconciliation/nh263" element={<ClaimNh263 />} />
                <Route path="/reconciliation/decisions" element={<ClaimDecisions />} />
                <Route path="/reconciliation/aging" element={<ClaimAging />} />
                <Route path="/leads" element={<Leads />} />
                <Route path="/pipeline" element={<Pipeline />} />
                <Route path="/deals/:id" element={<DealDetail />} />
                <Route path="/crm-reports" element={<CrmReports />} />
                <Route path="/profile" element={<Profile />} />
                <Route path="/accounts" element={<Accounts />} />
                <Route path="/credit-accounts" element={<CreditAccounts />} />
                {/* THE ACCOUNT'S OWN PAGE. It used to be the list screen
                    with a statement dialog over it, which could not hold
                    the credit history asked for next: a timeline of two
                    years of bills is not a thing to read in a box over a
                    table. Every `credit_account` EntityLink in the product
                    already pointed here, so nothing had to be rewired. */}
                <Route path="/credit-accounts/:id" element={<CreditAccountDetail />} />
                <Route path="/accounts/:id" element={<AccountDetail />} />
                <Route path="/contacts/:id" element={<ContactDetail />} />
                <Route path="/marketing" element={<Marketing />} />
                <Route path="/helpdesk" element={<HelpDesk />} />
                <Route path="/cases/:id" element={<CaseDetail />} />
                <Route path="/reports" element={<Reports />} />
                <Route path="/assistant" element={<Assistant />} />
                <Route path="/admin" element={<Admin />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
              </Suspense>
            </Layout>
          </Protected>
        }
      />
    </Routes>
      </ScannerProvider>
    </ConnectionProvider>
    </ConfirmProvider>
    </DoingProvider>
      </DownloadProvider>
    </ToastProvider>
  );
}
