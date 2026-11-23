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
import { useScheduleCodes } from "../schedules";
import { ArrowClockwise, ArrowUUpLeft, Basket, CircleNotch, Paperclip,
  ChartLineUp,
  PencilSimpleLine, Pill, Printer, Prohibit, Warning, X }
  from "@phosphor-icons/react";
import { prefetchRoute, api, errorText, fmtDate, fmtDateTime, money,
  sentence } from "../api";
import { EntityLink } from "../components/Filters";
import AlterScript from "../components/AlterScript";
/* THE PAPER BEHIND A CAPTURED CLAIM, opened from the row it is about. This
   list is where a capture is read back weeks later, which is when a funder
   has written asking to see the doctor's own writing — so the answer is
   given here rather than on a screen somebody has to go and find. */
import ClaimPaper, { paperWords } from "../components/ClaimPaper";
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
import PageTabs, { usePageTabs } from "../components/PageTabs";
import ExportButton from "../components/ExportButton";
import { Link } from "react-router-dom";
import Th from "../components/Th";
import Proportions from "../components/Proportions";
import { useRowPicker } from "../hooks/useRowPicker";
import ClaimFormButton from "../components/ClaimFormButton";
import NotDispensed from "../components/NotDispensed";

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
const DISPENSED = ["4rem", "13ch", "14ch", "16ch", "18ch", "4ch", "12ch",
                   "9ch", "11ch", "7ch"];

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
  claim_status: string;
  scheme_pays: number;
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
function callWords(c: Capture): string {
  const said = (c.calls_said || "").trim();
  if (!c.calls) return "No call to a switch was recorded against it.";
  if (c.calls_worst === "NOT_SENT")
    return said ? `Never sent to a switch: ${said}` : "Never sent to a switch.";
  if (c.calls_worst === "FAILED")
    return said ? `A switch could not be reached: ${said}`
                : "A switch could not be reached.";
  if (c.calls_worst === "REJECTED")
    return said ? `A call was refused: ${said}` : "A call was refused.";
  return c.calls === 1
    ? "One call to a switch, which went through."
    : `${c.calls} calls to a switch, all of which went through.`;
}

type Capture = {
  claim_id: number;
  claim_number: string;
  at: string;
  patient: string;
  patient_id: number | null;
  scheme: string;
  sale_number: string;
  currency: string;
  claimed: number;
  approved: number;
  patient_pays: number;
  status: string;
  said: string;
  /** Their leading message and how many followed it, which is what a row has
   *  room for. `said` is the whole joined answer and stays for an older
   *  server. See `claim_capture.points_of`. */
  point?: string;
  point_kind?: string;
  point_code?: string;
  points_more?: number;
  rehearsal?: boolean;
  /** How many documents stand against it today. Removed links do not count:
   *  what this says is what the funder would actually be sent. */
  documents: number;
  /** How many calls to a switch stand behind it, and the worst of them.
   *  A claim's own status cannot say this: "they refused it" and "nobody was
   *  ever asked" both arrive here as a status on the row, and only the calls
   *  tell them apart. Optional for an older server. */
  calls?: number;
  calls_worst?: string;
  calls_said?: string;
  has_capture: boolean;
  reversed_at: string | null;
  reversal_reason: string;
  /** Whether the sale behind it was voided or credited here, and whether a
   *  funder is still holding the claim. Two facts rather than one, because
   *  the pair of them together is a pharmacy billing a scheme for medicine
   *  it has taken back — which is the row somebody needs to find. Optional
   *  for an older server. */
  sale_withdrawn?: boolean;
  funder_holds_it?: boolean;
};

interface Attempt {
  id: number;
  attempted_at: string;
  prescription_id: number | null;
  rx_number: string;
  patient_id: number | null;
  patient: string;
  tried_by: string;
  reason: string;
  status_code: number;
  /** "refused" where a rule said no, "fault" where this software broke. The
   *  two are read by different people and fixed in different places. */
  kind: string;
  item_ids: number[];
  lines: string;
  settled_at: string;
  settled_sale: string;
}

type Tab = "out" | "refused" | "captures";

const TABS = [
  { key: "out" as Tab, label: "Went out",
    hint: "What has actually left the shelf" },
  /* WHAT WAS TRIED AND REFUSED, which this screen could not show because
     nothing kept it. A dispenser pressed Pay & dispense, read a red notice
     and the script went back on the worklist looking untouched; the next
     person tried the same thing. Here with the words they were shown, and a
     door back into the dispensary with the same lines ticked. */
  { key: "refused" as Tab, label: "Did not go through",
    hint: "Dispensings that were refused, and can be picked up again" },
  /* WHAT THE FUNDERS ANSWERED, and what was taken back. The capture result
     lives on the console for as long as the dispenser is standing there and
     then it is gone; this is where it is found afterwards. Reversals are in
     the same list rather than in one of their own, because "was this claim
     reversed" is asked about a claim, not about reversals. */
  { key: "captures" as Tab, label: "Claims captured",
    hint: "What each funder answered, and what was taken back" },
];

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
  has_paper_filter: boolean;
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

/** What may sit UNDER a view rather than beside it.
 *
 *  Only the claim views have one. "Is the paper on file" is a question about
 *  a claim and nonsense about a cash sale, and a control that is nonsense
 *  where it is shown teaches people to stop reading the controls. */
const PAPER: [string, string][] = [
  ["", "Paper, either way"],
  ["linked", "Paper on file"],
  ["missing", "No paper on file"],
];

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

export default function DispensingHistory() {
  const sched = useScheduleCodes();
  const [tab, setTab] = usePageTabs<Tab>(TABS, "out");
  const [attempts, setAttempts] = useState<Attempt[] | null>(null);
  const [captures, setCaptures] = useState<Capture[] | null>(null);
  /* The claim whose paper is being looked at. One at a time, because the
     dialog is about one claim and the row behind it is what was clicked. */
  const [paperOn, setPaperOn] = useState<Capture | null>(null);
  /** Only what was taken back, which is what somebody is usually
   *  looking for when they come here: a reversal is rare and is the
   *  thing a funder or an owner asks about by name. */
  const [reversedOnly, setReversedOnly] = useState(false);
  /** Closed ones too: "it failed twice at eleven and went out at noon" is the
   *  sentence somebody needs when a scheme asks why a claim is late. */
  const [settledToo, setSettledToo] = useState(false);
  const [data, setData] = useState<Paged<Row> | null>(null);
  /** The named views and their counts. Asked for separately from the rows so
   *  the list - the thing somebody is waiting to read - is never held up
   *  behind eight counts. */
  const [views, setViews] = useState<View[] | null>(null);
  const [view, setView] = useState("all");
  const [paper, setPaper] = useState("");
  /** The never-dispensed lines, and their own page. Their own state because
   *  they are their own table over their own rows. */
  const [undispensed, setUndispensed] =
    useState<Paged<Undispensed> | null>(null);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [days, setDays] = useState("30");
  const [schedule, setSchedule] = useState("-1");
  const [unpaid, setUnpaid] = useState(false);
  const [uncollected, setUncollected] = useState(false);
  const [supply, setSupply] = useState("");
  const [payment, setPayment] = useState("");
  const [unhappy, setUnhappy] = useState(false);
  const [failed, setFailed] = useState("");
  const [spinning, setSpinning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [reprint, setReprint] = useState<number | null>(null);
  /** The script of the dispensing being corrected.
   *
   *  "That one went out with the wrong directions" is noticed here, on this
   *  screen, by somebody reading this row — and the only route to a correction
   *  was the dispensary, where the dialog asked them to find the script again
   *  by number. The script is on the row already. */
  const [altering, setAltering] = useState<number | null>(null);
  /** The bag being withdrawn, if any. See components/NotDispensed. */
  const [withdrawing, setWithdrawing] = useState<number | null>(null);
  const toast = useToast();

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
  const label = useLabelPrinter(setReprint);

  const load = useCallback(() => {
    // Not while the other tab is up. The dispensed list is the page's main
    // query and asking for it behind a tab nobody is looking at is a page of
    // rows nobody reads, on a counter's connection.
    if (tab !== "out") return;
    setSpinning(true);
    const params = new URLSearchParams({
      page: String(page), per_page: "25", days, schedule,
      ...(q.trim() ? { q: q.trim() } : {}),
      ...(unpaid ? { unpaid_only: "true" } : {}),
      ...(uncollected ? { uncollected_only: "true" } : {}),
      ...(supply ? { supply } : {}),
      ...(payment ? { payment } : {}),
      ...(unhappy ? { rated: "unhappy" } : {}),
    });
    // THE ONE VIEW THAT IS NOT A DISPENSING. A line that was never dispensed
    // has no dispensing row to ask about, so it is its own request over its
    // own table - shown beside the others because somebody asking "what
    // happened to that script" does not care which table the answer is in.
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
    if (paper) params.set("paper", paper);
    api.get<Paged<Row>>(`/api/dispensing/history?${params}`)
      .then((r) => { setData(r); setFailed(""); })
      .catch((e) => setFailed(errorText(e, "The history could not be loaded.")))
      // Held briefly so the turn is visible: a spinner that stops on the frame
      // it started reads as a button that did nothing.
      .finally(() => {
        setLoading(false);
        window.setTimeout(() => setSpinning(false), 400);
      });
  }, [tab, page, q, days, schedule, unpaid, uncollected, supply, payment,
      unhappy, view, paper]);

  /** The tab counts, under whatever filters are set.
   *
   *  Its own request, and deliberately NOT keyed on the page: turning to
   *  page four does not change how many rejected claims there are, and
   *  re-counting eight views to find that out is eight counts nobody asked
   *  for. */
  const loadViews = useCallback(() => {
    if (tab !== "out") return;
    const params = new URLSearchParams({
      days, schedule,
      ...(q.trim() ? { q: q.trim() } : {}),
      ...(unpaid ? { unpaid_only: "true" } : {}),
      ...(uncollected ? { uncollected_only: "true" } : {}),
      ...(supply ? { supply } : {}),
      ...(payment ? { payment } : {}),
      ...(unhappy ? { rated: "unhappy" } : {}),
      ...(paper ? { paper } : {}),
    });
    api.get<{ views: View[] }>(`/api/dispensing/history/views?${params}`)
      .then((r) => setViews(r.views))
      // A COUNT THAT DID NOT ARRIVE IS NOT A ZERO. The tabs stay as they
      // were and say nothing rather than claiming there is nothing there.
      .catch(() => setViews(null));
  }, [tab, q, days, schedule, unpaid, uncollected, supply, payment, unhappy,
      paper]);

  const loadAttempts = useCallback(() => {
    setAttempts(null);
    const params = new URLSearchParams({
      days, limit: "200",
      outstanding_only: settledToo ? "false" : "true",
    });
    api.get<{ rows: Attempt[] }>(`/api/dispensing/attempts?${params}`)
      .then((r) => { setAttempts(r.rows); setFailed(""); })
      .catch((e) => {
        setAttempts([]);
        setFailed(errorText(e, "The refused dispensings could not be loaded."));
      });
  }, [days, settledToo]);

  const loadCaptures = useCallback(() => {
    setCaptures(null);
    const params = new URLSearchParams({
      days, limit: "200", ...(reversedOnly ? { only: "reversed" } : {}),
      ...(q.trim() ? { q: q.trim() } : {}),
    });
    api.get<{ rows: Capture[] }>(`/api/dispensing/captures?${params}`)
      .then((r) => { setCaptures(r.rows); setFailed(""); })
      .catch((e) => {
        setCaptures([]);
        setFailed(errorText(e, "The captured claims could not be loaded."));
      });
  }, [days, reversedOnly, q]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { loadViews(); }, [loadViews]);
  useEffect(() => { if (tab === "refused") loadAttempts(); },
    [tab, loadAttempts]);
  useEffect(() => { if (tab === "captures") loadCaptures(); },
    [tab, loadCaptures]);
  // Any filter change starts again at the first page — page 4 of a different
  // question is not a page anybody asked for.
  useEffect(() => { setPage(1); },
    [q, days, schedule, unpaid, uncollected, supply, payment, unhappy,
     view, paper]);
  // A sub-filter belongs to the view above it, so it is dropped when that
  // view is left. Carried along it would silently narrow the next view - a
  // list short by half with no visible reason why.
  useEffect(() => {
    const here = views?.find((v) => v.name === view);
    if (paper && here && !here.has_paper_filter) setPaper("");
  }, [view, views, paper]);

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
      { header: "Schedule", value: (r) => r.schedule },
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
        title="Dispensing history"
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
            <button className="btn secondary" onClick={load}>
              <ArrowClockwise size={15} className={spinning ? "spin" : ""} />
              Refresh
            </button>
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

      <PageTabs tabs={TABS.map((t) => (
        t.key === "refused"
          ? { ...t, count: attempts ? attempts.length : undefined }
          : t.key === "captures"
            ? { ...t, count: captures ? captures.length : undefined }
            : t))} tab={tab} setTab={setTab} />

      {tab === "captures" && (
        <div className="card">
          <div className="filter-bar">
            <input type="search" className="filter-search"
                   placeholder="Claim number, sale number or patient…"
                   value={q} onChange={(e) => setQ(e.target.value)} />
            <span className="filter-dim">
              <Select value={days} onChange={setDays} ariaLabel="Period"
                      options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
            </span>
            <button className={`btn small ${reversedOnly ? "" : "ghost"}`}
                    onClick={() => setReversedOnly(!reversedOnly)}>
              Only the ones taken back
            </button>
            <button className="btn small ghost" onClick={loadCaptures}>
              <ArrowClockwise size={14} /> Refresh
            </button>
          </div>

          {failed && <div className="alert error">{failed}</div>}

          {captures === null && (
            <TableSkeleton cols={CAPTURED.length} rowHeight={60}
              headers={["When", "Claim", "Patient", "What the funder said",
                        "Money", "Paper", ""]}
              widths={CAPTURED}
              secondLine={[1, 3]} />
          )}

          {captures !== null && captures.length === 0 && (
            <div className="empty">
              <b>No claims were captured in this period.</b>
              <p>
                Every claim this dispensary sends is kept here with the
                funder's own answer, so a capture can be read again long
                after the console has cleared.
              </p>
            </div>
          )}

          {captures !== null && captures.length > 0 && (
            <div className="dt-scroll">
              <table className="dt">
                <Proportions widths={CAPTURED} />
                <thead>
                  <tr>
                    <Th>When</Th><Th>Claim</Th><Th>Patient</Th>
                    <Th>What the funder said</Th><Th>Money</Th>
                    <Th>Paper</Th><Th> </Th>
                  </tr>
                </thead>
                <tbody>
                  {captures.map((c) => (
                    <tr key={c.claim_id}
                        className={c.reversed_at ? "row-warn" : ""}>
                      <td>
                        {fmtDateTime(c.at)}
                        <div className="muted small">{c.scheme
                          || "The scheme was not recorded"}</div>
                      </td>
                      <td className="mono">
                        <EntityLink kind="claim" id={c.claim_id}>
                          {c.claim_number || `Claim ${c.claim_id}`}
                        </EntityLink>
                        <div className="muted small">{c.sale_number
                          || "No sale number"}</div>
                      </td>
                      <td>
                        <EntityLink kind="patient" id={c.patient_id ?? 0}>
                          <Person name={c.patient}
                                  absent="No patient on the claim" />
                        </EntityLink>
                      </td>
                      <td>
                        {/* The status in a word, then the funder's own
                            sentence under it. A claim that was taken back
                            says so first: that is the fact somebody came
                            looking for. */}
                        {c.reversed_at ? (
                          <span className="neg">
                            <ArrowUUpLeft size={13} weight="bold" /> Reversed
                            {" "}{fmtDateTime(c.reversed_at)}
                          </span>
                        ) : (
                          <b>{CAPTURE_WORDS[c.status] || c.status
                            || "Not recorded"}</b>
                        )}
                        {/* THE SALE GONE AND THE CLAIM STILL THEIRS, which
                            is neither of the two words above. Voiding a sale
                            cancels its claim in this pharmacy and speaks to
                            nobody; where the funder is holding that claim,
                            this is the pharmacy billing a scheme for
                            medicine it has taken back, and the row has to
                            say so or nobody goes looking. */}
                        {!c.reversed_at && c.sale_withdrawn
                          && c.funder_holds_it && (
                          <div className="neg small">
                            The sale was taken back here and the funder has
                            not been told, so they are still holding this
                            claim.
                          </div>
                        )}
                        {/* THE POINT THAT DECIDED IT, and a count of the
                            rest. The whole joined answer was printed here
                            and ran past the edge of the cell inside its
                            first message, which on this claim was a warning
                            the funder had acted around anyway. */}
                        <div className={`small ${c.point_kind === "refused"
                          ? "neg" : "muted"}`}>
                          {c.reversed_at
                            ? (c.reversal_reason || "No reason was recorded")
                            : (c.point || c.said || (c.has_capture
                                ? "The funder answered without a message"
                                : "Nothing came back from a funder"))}
                          {!c.reversed_at && !!c.points_more && (
                            <span className="muted">
                              {` and ${c.points_more} more `}
                              {c.points_more === 1 ? "point" : "points"}
                              {", on the claim"}
                            </span>
                          )}
                        </div>
                        {/* AND WHETHER A SWITCH WAS REACHED AT ALL. The
                            sentence above is the claim's; this one is the
                            wire's, and they are not the same thing. The
                            calls themselves open on the dispensing. */}
                        <div className={c.calls_worst ? "neg small" : "muted small"}>
                          {callWords(c)}
                        </div>
                      </td>
                      <td>
                        {money(c.approved, c.currency || undefined)}
                        <div className="muted small">
                          {money(c.claimed, c.currency || undefined)} claimed
                          {c.patient_pays > 0.005
                            && `, ${money(c.patient_pays, c.currency || undefined)} to the patient`}
                        </div>
                      </td>
                      {/* WHAT IS FILED AGAINST IT, which is the question a
                          funder asks about a claim it is holding back. Said
                          in words on every row rather than drawn only where
                          there is something: "nothing attached" is the
                          answer somebody came here for. */}
                      {/* NOTHING IS DUE ON A CLAIM NOBODY IS HOLDING. The
                          red "nothing attached" is about the hour the switch
                          gives before an undocumented claim is reversed, and
                          that clock only runs on a claim a funder has taken.
                          On a refused, held or reversed one it was a warning
                          about a deadline that does not exist, on the row
                          where somebody is trying to find out why the claim
                          failed. */}
                      <td>
                        {c.documents ? (
                          <span className="cp-have">
                            <Paperclip size={13} weight="bold" />
                            {" "}{paperWords(c.documents)}
                          </span>
                        ) : THEY_HOLD_IT.includes(c.status) && !c.reversed_at ? (
                          <span className="neg">
                            <Warning size={13} weight="bold" />
                            {" "}{paperWords(0)}
                          </span>
                        ) : (
                          <span className="muted small">
                            No document is due on this one
                          </span>
                        )}
                      </td>
                      <td className="right">
                        {/* AND THE BUTTON SAYS WHICH OF THE TWO IT IS. On a
                            claim the funder holds, linking the script to it
                            is the thing to do from this row. On a refused
                            one there is nothing to link it to, and what the
                            row is being read for is the reason - which is on
                            the claim, point by point. */}
                        {THEY_HOLD_IT.includes(c.status) && !c.reversed_at ? (
                          <button className="btn small"
                                  onClick={() => setPaperOn(c)}>
                            View and link
                          </button>
                        ) : (
                          <EntityLink kind="claim" id={c.claim_id}>
                            Why it failed
                          </EntityLink>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "refused" && (
        <div className="card">
          <div className="filter-bar">
            <span className="filter-dim">
              <Select value={days} onChange={setDays} ariaLabel="Period"
                      options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
            </span>
            <button className={`btn small ${settledToo ? "" : "ghost"}`}
                    onClick={() => setSettledToo(!settledToo)}>
              Include the ones that went out later
            </button>
            <button className="btn small ghost" onClick={loadAttempts}>
              <ArrowClockwise size={14} /> Refresh
            </button>
          </div>

          {failed && <div className="alert error">{failed}</div>}

          {attempts === null && (
            <TableSkeleton cols={REFUSED.length} rowHeight={64}
              headers={["When", "Script", "Patient", "What it said", ""]}
              widths={REFUSED}
              secondLine={[1, 3]} />
          )}

          {attempts !== null && attempts.length === 0 && (
            <div className="empty">
              <b>Nothing has been refused in this period.</b>
              <p>
                A dispensing that the counter could not finish is kept here
                with the words the dispenser was shown, so somebody can pick
                it up rather than start again.
              </p>
            </div>
          )}

          {attempts !== null && attempts.length > 0 && (
            <div className="dt-scroll">
              <table className="dt">
                <Proportions widths={REFUSED} />
                <thead>
                  <tr>
                    <Th>When</Th><Th>Script</Th><Th>Patient</Th>
                    <Th>What it said</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {attempts.map((a) => (
                    <tr key={a.id} className={a.settled_at ? "" : "row-warn"}>
                      <td>
                        {fmtDateTime(a.attempted_at)}
                        <div className="muted small">
                          {a.tried_by
                            ? `Tried by ${a.tried_by}`
                            : "The dispenser was not recorded"}
                        </div>
                      </td>
                      <td className="mono">
                        <CopyNumber value={a.rx_number} what="Rx number" />
                        <EntityLink kind="prescription" id={a.prescription_id}>
                          {a.rx_number || "No number yet"}
                        </EntityLink>
                        <div className="muted small">{a.lines
                          || "The lines were not recorded"}</div>
                      </td>
                      <td>
                        <EntityLink kind="patient" id={a.patient_id}>
                          <Person name={a.patient}
                                  absent="No patient on the script" />
                        </EntityLink>
                      </td>
                      <td>
                        {/* THE WORDS, NOT A CODE. The sentence the dispenser
                            read is the record: the rule behind it may well
                            have been changed by the time anybody reads this,
                            and "409" tells the person who has to finish the
                            job nothing at all. */}
                        <span className={a.kind === "fault" ? "neg" : undefined}>
                          {a.kind === "fault" && (
                            <Warning size={13} weight="fill" aria-hidden="true" />
                          )}{" "}
                          {sentence(a.reason) || "No reason was recorded"}
                        </span>
                        {a.settled_at && (
                          <div className="muted small">
                            Went out {fmtDateTime(a.settled_at)}
                            {a.settled_sale ? ` on ${a.settled_sale}` : ""}
                          </div>
                        )}
                      </td>
                      <td className="actions">
                        {/* BACK INTO THE DISPENSARY, with the script open.
                            The point of keeping the row is that somebody can
                            finish the work, and a list that only reports
                            failures is a complaint rather than a worklist. */}
                        {a.prescription_id && !a.settled_at ? (
                          <Link className="btn small secondary"
                                to={`/dispense?rx=${a.prescription_id}`}>
                            <ArrowUUpLeft size={13} /> Pick it up
                          </Link>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <div className="card" hidden={tab !== "out"}>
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
              className={`view-chip ${view === v.name ? "on" : ""}`}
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

        {/* UNDER the view, not beside it, and only where it means
            something. */}
        {views?.find((v) => v.name === view)?.has_paper_filter && (
          <div className="view-under">
            {PAPER.map(([value, label]) => (
              <button
                key={value || "any"}
                className={`btn small ${paper === value ? "" : "ghost"}`}
                onClick={() => setPaper(value)}
              >
                <Paperclip size={13} /> {label}
              </button>
            ))}
          </div>
        )}

        <div className="filter-bar">
          <input
            type="search" className="filter-search" autoFocus
            data-hk="search"
                       placeholder="Script number, patient or medicine…"
            value={q} onChange={(e) => setQ(e.target.value)}
          />
          <span className="filter-dim">
            <Select value={days} onChange={setDays} ariaLabel="Period"
                    options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
          </span>
          {/* A CONTROL THAT CANNOT DO ANYTHING HERE IS NOT SHOWN.
              A line that was never dispensed has no schedule recorded
              against it, no way it was supplied, no payment and nothing to
              collect - and a control shown where it does nothing teaches
              people to stop reading the controls. The search and the period
              apply to both, so they stay. */}
          {view !== "not_dispensed" && (<>
          <span className="filter-dim">
            <Select
              value={schedule} onChange={setSchedule} ariaLabel="Schedule"
              options={[
                { value: "-1", label: "Any schedule" },
                ...[0, 1, 2, 3, 4, 5, 6].map((n) => ({ value: String(n), label: sched(n) })),
              ]}
            />
          </span>
          <button className={`btn small ${unpaid ? "" : "ghost"}`}
                  onClick={() => setUnpaid(!unpaid)}><X size={14} weight="bold" /> 
            Not paid for
          </button>
          <span className="filter-dim">
            <Select value={supply} onChange={setSupply} ariaLabel="How it was supplied"
                    options={SUPPLIES.map(([v, l]) => ({ value: v, label: l }))} />
          </span>
          <span className="filter-dim">
            <Select value={payment} onChange={setPayment} ariaLabel="How it was paid"
                    options={PAYMENTS.map(([v, l]) => ({ value: v, label: l }))} />
          </span>
          <button className={`btn small ${uncollected ? "" : "ghost"}`}
                  onClick={() => setUncollected(!uncollected)}><X size={14} weight="bold" /> 
            Not collected
          </button>
          {/* Three out of five or worse. The ones worth a telephone call,
              which is the only reason to collect a rating at all. */}
          <button className={`btn small ${unhappy ? "" : "ghost"}`}
                  onClick={() => setUnhappy(!unhappy)}>
            Unhappy
          </button>
          </>)}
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
            skeleton={<TableSkeleton cols={UNDISPENSED.length} rowHeight={56}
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

        {view !== "not_dispensed" && (<>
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
              // TEN COLUMNS, BECAUSE THE TABLE HAS TEN. It claimed seven,
              // then nine, and the row of ticks down the left-hand side was
              // never counted either time — so the ghost was a column short
              // of the thing it stood in for and every cell in it sat one
              // column to the left of where its data was about to arrive.
              skeleton={<TableSkeleton cols={DISPENSED.length} rowHeight={72}
                className="dt-widest"
                headers={["", "When", "Script", "Patient", "Medicine", "Qty",
                          "Checked by", "Money", "Collected", ""]}
                widths={DISPENSED}
                // Script, Patient, Money and Collected each carry a second
                // line on a real row. One further along than they were, for
                // the same reason.
                secondLine={[2, 3, 7, 8]} />}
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
                  <Th>Money</Th><Th>Collected</Th><th className="actions" />
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <RowLink key={r.id} to={`/dispensings/${r.id}`}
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
                    {/* Paid, part paid, or owed, and by whom. The commonest
                        reason for opening this screen at all. */}
                    <td>
                      <EntityLink kind="sale" id={r.sale_id}>
                        {r.sale_number || "none"}
                      </EntityLink>
                      <span className="muted small"> · {r.outstanding > 0.005
                          ? <b>{money(r.outstanding)} owed</b>
                          : r.payment_said
                            || (r.sale_status ? sentence(r.sale_status) : "No sale")}
                        {r.claim_id ? (
                          <> · <EntityLink kind="claim" id={r.claim_id}>
                            scheme {money(r.scheme_pays)}
                          </EntityLink></>
                        ) : null}
                      </span>
                    </td>
                    <td>
                      {r.collected_at
                        ? <>{fmtDate(r.collected_at)}
                            {/* No tenth column: the four facts belong with
                                the collection they describe, and this table
                                already scrolls sideways at nine. */}
                            <div className="muted small">
                              {[r.supply_said, r.collected_name,
                                r.signed ? "Signed for" : ""]
                                .filter(Boolean).join(" · ")}
                            </div>
                            {r.rating > 0 && (
                              <div className={`dh-rating${r.rating <= 3 ? " is-poor" : ""}`}
                                   title={r.review_note || undefined}>
                                {"★".repeat(r.rating)}
                                {"☆".repeat(5 - r.rating)}
                              </div>
                            )}</>
                        : <span className="badge warn">On the shelf</span>}
                    </td>
                    <td className="actions">
                      {/* THE WATER IN THEIR OTHER HAND.
                          A patient picking up a script with a shortfall to
                          pay often has something else to buy, and until now
                          that was a second sale with a second receipt. This
                          opens the till on the bag that is already waiting,
                          so both go on one bill. Drawn only while the bill is
                          still owed for: a settled sale cannot be added to,
                          and the server refuses the same states. */}
                      {r.sale_id
                        && ["pending", "held", "parked", "part_paid"]
                             .includes(r.sale_status || "") && (
                        <Link className="btn small secondary"
                              to={`/pos?add=${r.sale_id}`}
                              aria-label={`Add items to ${r.sale_number || "this bill"}`}
                              title={`Add something else to ${r.sale_number || "this bill"} at the till`}>
                          <Basket size={13} />
                        </Link>
                      )}
                      {/* WHERE IT GOES IS ON THE BUTTON, not discovered after
                          pressing it. One sentence, and it is the difference
                          between a button somebody trusts and a button
                          somebody opens a dialog from to check. */}
                      <button
                        className="btn small secondary"
                        disabled={!r.prescription_id || label.busy(r.prescription_id)}
                        onClick={() => r.prescription_id
                          && void label.print(r.prescription_id)}
                        aria-label={label.says}
                        title={label.says}>
                        {r.prescription_id && label.busy(r.prescription_id)
                          ? <CircleNotch size={13} className="spin" />
                          : <Printer size={13} />}
                      </button>
                      {/* BESIDE THE PRINTER, because they are the two things
                          anybody does to a row on this screen: print it
                          again, or put right what it says.

                          The line on THIS row has gone out and cannot be
                          altered — a dispensed line records something that
                          physically happened. The rest of its script usually
                          has not, and that is what this opens. The dialog
                          names every line and says which of them are closed,
                          so nothing has to be promised here. */}
                      <button
                        className="btn small secondary"
                        disabled={!r.prescription_id}
                        onClick={() => r.prescription_id
                          && setAltering(r.prescription_id)}
                        aria-label={`Alter ${r.rx_number || "this script"}`}
                        title={r.prescription_id
                          ? `Correct what is still outstanding on ${r.rx_number || "this script"}`
                          : "This dispensing has no script behind it"}>
                        <PencilSimpleLine size={13} />
                      </button>
                      {/* THE CLAIM FORM, WHERE THE SCHEME LEFT A SHORTFALL.
                          It existed in one place only - the print menu beside
                          Dispense, in the minute after the medicine went out -
                          so a shortfall noticed an hour later meant a blank
                          form and a pen. This is the screen a pharmacy
                          notices one on.

                          Drawn only where there IS a shortfall: a claim that
                          covered the whole bill needs nothing filling in, and
                          a sale with no claim behind it is not a shortfall at
                          all, it is a cash sale. Which sheet prints is the
                          pharmacy's setting, not this button's. */}
                      {r.prescription_id && r.claim_id
                        && (r.sale_total - r.scheme_pays) > 0.005 && (
                        <ClaimFormButton
                          rxId={r.prescription_id}
                          className="btn small secondary"
                          label=""
                          said={r.rx_number || "this script"} />
                      )}
                      {/* THE PATIENT WHO SAID NO.
                          Almost always the shortfall: the figure comes back
                          larger than they expected and they walk away. The
                          bag is still on this side of the counter, nothing
                          was paid, and until now the sale sat in Awaiting
                          payment for ever while the stock stayed off the
                          shelf.

                          Drawn only where nothing has been collected and
                          nothing has been paid. Once either is true this is
                          a return or a refund, both of which have their own
                          route, and the server refuses the same states with
                          a sentence saying which. */}
                      {r.sale_id && !r.collected_at
                        && ["pending", "held", "parked"]
                             .includes(r.sale_status || "") && (
                        <button
                          className="btn small secondary"
                          onClick={() => setWithdrawing(r.id)}
                          aria-label={`Not dispensed: ${r.sale_number || "this bag"}`}
                          title={`The patient did not go through with `
                            + `${r.sale_number || "this bag"}`}>
                          <Prohibit size={13} />
                        </button>
                      )}
                    </td>
                  </RowLink>
                ))}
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
        <LabelSheet rxId={reprint} onClose={() => setReprint(null)} />
      )}
      {withdrawing !== null && (
        <NotDispensed
          dispensingId={withdrawing}
          onClose={() => setWithdrawing(null)}
          onDone={(said) => { setWithdrawing(null); toast.ok(said); load(); }} />
      )}
      {/* The list is reloaded on every change rather than on close, because
          the count on the row behind it is the whole point of the column and
          a dialog left open for a minute should not be sitting over a stale
          one. */}
      {paperOn && (
        <ClaimPaper
          claim={{ claimId: paperOn.claim_id,
                   claimNumber: paperOn.claim_number,
                   patient: paperOn.patient,
                   scheme: paperOn.scheme,
                   at: paperOn.at }}
          onClose={() => setPaperOn(null)}
          onChanged={loadCaptures} />
      )}
      {/* Reloaded after a correction: the quantity and the directions on these
          rows come off the script, so leaving the table as it was would show
          the old figure beside a toast saying it had been changed. */}
      {altering !== null && (
        <AlterScript rxId={altering} onClose={() => setAltering(null)}
                     onAltered={load} />
      )}
    </>
  );
}
