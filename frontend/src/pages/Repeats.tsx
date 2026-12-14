/** Repeats due, and a quick price.
 *
 *  Two counter jobs that share a screen because they share a moment: the phone
 *  is in the pharmacist's hand either way. One is outbound, who is due and can
 *  be served today. The other is inbound — a patient asking what something will
 *  cost them before they commit to collecting it.
 *
 *  A chronic patient who has not collected is not a missed sale, it is a patient
 *  not taking their medicine. The list is ordered the way somebody would work
 *  down it: overdue first, then soonest, and stock already checked so nobody
 *  telephones a patient they cannot serve.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, fmtDate, money, prefetchRoute, errorText  , sentence} from "../api";
import Churn from "../components/Churn";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import { Bell, ChatCircleText, X } from "@phosphor-icons/react";
import RowLink, { RowActions } from "../components/RowLink";
import RepeatValue from "../components/RepeatValue";
import BulkBar, { SelectAll, SelectRow } from "../components/BulkBar";
import { useSelection } from "../hooks/useSelection";
import { Figure, GhostRows, Refreshable } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import Checkbox from "../components/Checkbox";
import Pagination from "../components/Pagination";
import { useClientPage } from "../hooks/useClientPage";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import { useConfirm } from "../components/Confirm";
import { EntityLink } from "../components/Filters";
import { overdueTone, rateTone } from "../tone";
import { BEFORE_THE_CLAIM, PATIENT_BEFORE_CLAIM } from "../terms";
import Person from "../components/Person";
import { EmptyRow } from "../components/Empty";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";

interface DueItem {
  prescription_id: number; rx_number: string; item_id: number;
  patient_id: number; patient_name: string; patient_phone: string;
  product_id: number; product: string;
  /** Null on a repeat loaded from a pharmacy's previous system: the export
      had no quantity column. Most of this pharmacy's repeat book is like
      this, so it is a state to draw, not an edge case. */
  quantity: number | null; supply_days: number | null;
  repeats_used: number; repeats_allowed: number; repeats_left: number;
  due_on: string; days_overdue: number; overdue: boolean;
  in_stock: number;
  /** THREE ANSWERS, NOT TWO. True holds it, false does not, and **null means
      the line never said how much**, so the shelf cannot be held up against
      it at all. Treating null as false invents a shortage. */
  can_supply: boolean | null; supply_says: string;
  /** What this one repeat is worth if the patient comes in for it. */
  value: number; cost: number;
}
interface Due {
  as_at: string; count: number; overdue: number; items: DueItem[];
  /** Totals over everything due, not over the page shown. */
  total_due: number; due_value: number; overdue_value: number;
  cannot_supply: number; blocked_value: number;
  /** Repeats due that cannot be judged against the shelf, because the line
      does not say how many. Counted apart from `cannot_supply` on purpose. */
  quantity_unknown: number;
}

interface Quote {
  product: string; quantity: number; classification: string; route: string;
  requires_prescription: boolean; cash_price: number; scheme: string;
  scheme_price: number; dispensing_fee: number; scheme_pays: number;
  patient_pays: number; levy: number; in_stock: number; can_supply: boolean;
  note: string;
}

type Tab = "due" | "value" | "churn" | "price";

/** Where a lost repeat went, in the pharmacy's words, and what colour it
 *  earns. Red is reserved for the two that are genuinely gone; a repeat that
 *  is merely due today has done nothing wrong. */
const LOSS_LABEL: Record<string, string> = {
  "still in hand": "Due, not yet late",
  late: "Late, still ours",
  "cannot supply": "Could not be supplied",
  lapsed: "Lapsed",
};
/* The server owns these thresholds and returns them with the figures; these
   are the fallbacks for the due list, which does not carry them. */
const GRACE = 7;
const LAPSED = 45;

/** Keyed on the reason the SERVER sends, so these stay in its spelling. What
 *  a person reads is capitalised where the row is rendered. */
const LOSS_TONE: Record<string, string> = {
  "still in hand": "muted",
  late: "warn",
  "cannot supply": "danger",
  lapsed: "danger",
};

export default function Repeats() {
  const [due, setDue] = useState<Due | null>(null);
  // The endpoint returns the whole call sheet — `count` and `overdue` are over
  // all of it and must stay that way, so only the render is bounded.
  const dueRows = useClientPage<DueItem>(due?.items ?? [], 25);
  // Which rows are ticked. Anything that leaves the list — a filter change,
  // or the send itself — is dropped from the selection, so an action can never
  // reach a row the operator can no longer see.
  const picked = useSelection(dueRows?.items ?? [], (r) => r.item_id);

  const [horizon, setHorizon] = useState(14);
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const toast = useToast();
  const navigate = useNavigate();
  const confirm = useConfirm();
  // What the dispensing record needs before it can be written: who checked it,
  // and whether the script it repeats was actually looked at.

  const [products, setProducts] = useState<any[]>([]);
  const [aids, setAids] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [pick, setPick] = useState<any>(null);
  const [qty, setQty] = useState(1);
  const [aidId, setAidId] = useState<number | "">("");
  const [quote, setQuote] = useState<Quote | null>(null);

  const TABS: TabDef<Tab>[] = [
    { key: "due", label: "Repeats due", count: due?.count,
      hint: "Overdue first. The order somebody would telephone in" },
    { key: "value", label: "What it is worth",
      hint: "How much of its own repeat book this pharmacy keeps" },
    // Beside the value tab, because they are two halves of one question: what
    // the repeat book is worth, and who has quietly walked out of it.
    { key: "churn", label: "Churn",
      hint: "Regulars who stopped coming, and treatments that stopped" },
    { key: "price", label: "Quick price",
      hint: "What will this cost on my scheme?" },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "due");
  /* WHAT THE HISTORY SAYS, as against what anybody typed.
   *
   *  Everything else on this tab is fed by `repeats_allowed`, a number a
   *  dispenser types at the counter - and at the live pharmacy it is typed
   *  on four script lines in every thousand. So the repeat book was
   *  truthfully, permanently empty while a quarter of a million dispensings
   *  sat in the same database saying exactly who collects what, how often,
   *  and who is late.
   *
   *  This reads that. 165 overdue collections across 128 patients, where the
   *  recorded path had none. */
  const [habit, setHabit] = useState<any>(null);
  const [perf, setPerf] = useState<any>(null);
  const [daily, setDaily] = useState<any[]>([]);
  const [weekly, setWeekly] = useState<any[]>([]);
  const [perfDays, setPerfDays] = useState("30");
  const [valueUnknown, setValueUnknown] = useState(false);

  useEffect(() => {
    /* Quiet, and only on the tab that shows it. The screen is useful
     * without it - the recorded list is the one with a Dispense button on
     * it - so a failure here must not put an error over a working page. */
    if (tab !== "due") return;
    let live = true;
    api.quiet<any>("/api/dispensing/repeats/overdue?limit=200")
      .then((got) => { if (live) setHabit(got ?? { rows: [] }); })
      .catch(() => { if (live) setHabit({ rows: [], lines: 0, patients: 0 }); });
    return () => { live = false; };
  }, [tab]);

  useEffect(() => {
    if (tab !== "value") return;
    // `perf` being null is what draws the skeleton, so a failed read left this
    // tab loading for ever. A skeleton that never resolves is the one failure
    // state nobody reports, because it looks like patience is all it needs.
    setValueUnknown(false);
    api.get<any>(`/api/repeats/performance?days=${perfDays}`)
      .then(setPerf).catch(() => { setPerf(null); setValueUnknown(true); });
    api.get<any>("/api/repeats/daily?days=14")
      .then((d) => setDaily(d.days ?? [])).catch(() => { setDaily([]); setValueUnknown(true); });
    api.get<any>("/api/repeats/weekly?weeks=8")
      .then((d) => setWeekly(d.weeks ?? [])).catch(() => { setWeekly([]); setValueUnknown(true); });
  }, [tab, perfDays]);


  function load() {
    setLoading(true);
    api
      .get<Due>(`/api/repeats/call-sheet?within_days=${horizon}` +
                (overdueOnly ? "&overdue_only=true" : ""))
      .then(setDue)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, [horizon, overdueOnly]);
  useEffect(() => { api.get<any[]>("/api/medical-aids").then(setAids).catch(() => undefined); }, []);
  useEffect(() => {
    if (q.length < 2) { setProducts([]); return; }
    api.get<any[]>(`/api/products?q=${encodeURIComponent(q)}&limit=8`)
      .then(setProducts).catch(() => undefined);
  }, [q]);

  async function price(product: any) {
    setPick(product);
    try {
      setQuote(await api.post<Quote>("/api/quick-price", {
        product_id: product.id, quantity: qty,
        medical_aid_id: aidId === "" ? null : Number(aidId),
      }));
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }
  useEffect(() => { if (pick) price(pick); }, [qty, aidId]);

  /** Tell the patient their repeat is due. */
  /** Telephoning two hundred overdue repeats one row at a time telephones
   *  about nine of them. The remind endpoint existed and the only way to reach
   *  it was one button per row, which for the screen this book is worked from
   *  is the same as not having it.
   */
  async function remindAll() {
    const rows = picked.rows.filter((r) => r.patient_phone);
    const without = picked.count - rows.length;
    if (!rows.length) {
      toast.error("None of the selected patients has a telephone number.");
      return;
    }
    const ok = await confirm({
      title: `Remind ${rows.length} patient${rows.length === 1 ? "" : "s"}?`,
      body: (
        <>
          <p>
            A message goes to each of them saying their repeat is due. Worth{" "}
            <b>{money(rows.reduce((n, r) => n + (r.value ?? 0), 0))}</b> if they
            all come in.
          </p>
          {without > 0 && (
            <p className="muted">
              {without} of the selected have no number on file and will be
              skipped. They are still on the list to be rung by hand.
            </p>
          )}
        </>
      ),
      confirmLabel: `Send ${rows.length}`,
    });
    if (!ok) return;

    // Sent one at a time rather than as one call, because there is no bulk
    // endpoint and inventing one to save a round trip would mean a partial
    // failure nobody could see. Counted, so the result is the truth rather
    // than an optimistic "sent".
    let sent = 0;
    const failed: string[] = [];
    for (const r of rows) {
      try {
        await api.post("/api/messages", {
          patient_id: r.patient_id,
          channel: "sms",
          subject: "Your repeat is due",
          body: `Good day ${r.patient_name}. Your ${r.product} is due for `
              + `collection. Please come in when you can.`,
        });
        sent += 1;
      } catch {
        failed.push(r.patient_name);
      }
    }
    picked.clear();
    if (failed.length) {
      toast.warn(`${sent} sent. ${failed.length} did not go: `
                 + `${failed.slice(0, 3).join(", ")}`
                 + (failed.length > 3 ? ` and ${failed.length - 3} more.` : "."));
    } else {
      toast.ok(`${sent} reminder${sent === 1 ? "" : "s"} sent.`);
    }
  }

  async function remind(item: DueItem) {
    try {
      await api.post("/api/messages", {
        patient_id: item.patient_id,
        channel: "sms",
        subject: "Your repeat is due",
        body: `Good day ${item.patient_name}. Your ${item.product} is due for `
            + `collection. Please come in when you can.`,
      });
      toast.ok(`Reminder sent to ${item.patient_name}.`);
    } catch (e) {
      toast.error(errorText(e, "The reminder could not be sent."));
    }
  }

  return (
    <div className="page">
      <PageHead
        title="Repeats"
        sub={due
          ? due.count
            ? `${due.count} due within ${horizon} days` +
              (due.overdue ? `, ${due.overdue} already overdue.` : ".")
            : "Nobody is due."
          : ""}
        /* The chip is there from the first frame and only the money waits. The
           word "due" is the same whatever the book says, so it stands outside
           the ghost; an empty book still says so in words rather than taking
           the chip away, which would move the title sideways at the moment of
           the answer. */
        count={<><Figure ready={!!due} w="8ch">
          {due && (due.count ? money(due.due_value) : "Nothing")}
        </Figure>{" "}due</>}
        /* THE CALL SHEET, OFF THE SCREEN.
           This list is telephoned from, and a person on a telephone is not
           also scrolling a table: they work down a printed sheet and tick it.
           It carries the number, how overdue each one is and whether the shelf
           can serve them, because a call that ends in "we do not have it" is
           worse than no call. */
        take={<ExportButton dataset="repeats-due" />}
        reports={
          <ReportsPicker module="Dispensary" first={[
            "repeats_due", "repeats_lapsed", "script_analysis"
          ]} />
        }
      />

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "due" && (
        <>
          {/* What the fortnight is worth, before the list of names. A call
              sheet without it is a list; with it, it is a list in the order
              worth telephoning.

              This whole strip used to wait behind `due &&`, which withheld
              four labels that are written here and are the same on every
              visit. Two of them carry a count inside the sentence, so the
              count alone pulses and the words around it stay put. */}
          <div className="wc-bands">
            <div className="wl-stat">
              <b><Figure ready={!!due} w="9ch">{due && money(due.due_value ?? 0)}</Figure></b>
              <span>Due, all of it</span>
            </div>
            <div className={`wl-stat${(due?.overdue ?? 0) > 0 ? " wc-stale" : ""}`}>
              <b>
                <Figure ready={!!due} w="9ch">{due && money(due.overdue_value ?? 0)}</Figure>
              </b>
              <span>
                <Figure ready={!!due} w="3ch">{due?.overdue}</Figure> already overdue
              </span>
            </div>
            {/* The one the pharmacy loses by its own doing. */}
            <div className={`wl-stat${(due?.cannot_supply ?? 0) > 0 ? " wc-abandoned" : ""}`}>
              <b>
                <Figure ready={!!due} w="9ch">{due && money(due.blocked_value ?? 0)}</Figure>
              </b>
              <span>
                <Figure ready={!!due} w="3ch">{due?.cannot_supply}</Figure>{" "}
                cannot be filled today
              </span>
            </div>
            <div className="wl-stat">
              <b>
                <Figure ready={!!due} w="3ch">{due && (due.total_due ?? due.count)}</Figure>
              </b>
              <span>Repeats due</span>
            </div>
            {/* SAID, NOT FOLDED INTO EITHER SIDE.
                These are repeats whose line never recorded a quantity, so
                nothing can tell whether the shelf covers them. Counting them
                as "cannot be filled" invents a shortage and a blocked value
                somebody would act on; counting them as fillable invents
                stock. The tile only appears when there are any, and it is the
                one that explains why the figures to its left look small. */}
            {(due?.quantity_unknown ?? 0) > 0 && (
              <div className="wl-stat wc-unknown">
                <b>{due?.quantity_unknown}</b>
                <span>do not say how many</span>
              </div>
            )}
          </div>

          <div className="dt-filters">
            <label>
              Within
              <Select
                value={String(horizon ?? "")}
                onChange={(__value) => setHorizon(Number(__value))}
                options={[{ value: String(7), label: "7 days" }, { value: String(14), label: "14 days" }, { value: String(30), label: "30 days" }, { value: String(60), label: "60 days" }]}
              />
            </label>
            <Checkbox checked={overdueOnly} onChange={setOverdueOnly}>Overdue only</Checkbox>
          </div>

          {/* In a card, like every other list in the product. Without one the
              table, and the skeleton standing in for it, sat directly on the
              page ground and began at the exact pixel the filter bar ended, so
              the controls and the rows read as one undifferentiated block. */}
          <div className="card">
            {/* The head is written down five lines below, so the head is drawn
                and only the rows under it wait on the server. It used to go
                with them: eight column names, every one of them known before
                the request left, replaced by eight grey bars.

                `Refreshable` stays for what it is actually for: changing the
                horizon or ticking "overdue only" refetches, and the sheet
                somebody is reading dims rather than emptying. */}
            <Refreshable loading={loading} hasData skeleton={null}>
            <div className="dt-scroll">
              {/* Eight columns on a laptop card gave each 102px. A patient's
                  name wants 145 and "Tenofovir/Lamivudine/Dolutegravir"
                  wants 240, and those two are what the queue is read by. */}
              <table className="dt">
                <thead>
                  <tr>
                    <SelectAll checked={picked.allChosen} onChange={picked.all} />
                    <Th className="rp-who">Patient</Th>
                    <Th className="rp-what">Medicine</Th><Th className="rp-due">Due</Th>
                    {/* The row already carried this figure and the table never
                        showed it. While the comment below said the question
                        being asked is "what is it worth". A queue without money
                        cannot be worked in the order that pays. */}
                    <Th className="num rp-worth">Worth</Th>
                    <Th className="num rp-left">Repeats left</Th>
                    {/* No "In stock" column. The table's fixed layout had
                        already squeezed it to nothing, so it was rendering a
                        number nobody could see, and the fact it carried is
                        said better on the row's own action: a line that cannot
                        be supplied wears "No stock" where the Dispense button
                        would be, which is where somebody is looking. */}
                    <th className="actions" /></tr>
                </thead>
                {!due ? (
                  /* A patient carries their telephone number underneath and a
                     medicine its quantity and days of supply, so both ghost
                     with a second line and the rows measure what they will
                     measure when they land. */
                  <GhostRows cols={7} rows={8} secondLine={[1, 2]}
                    widths={["1.25rem", "16ch", "20ch", "9ch", "8ch", "9ch",
                             "9ch"]} />
                ) : (
                <tbody>
                  {dueRows.items.map((i) => (
                    // The repeat line, not the person holding it. Clicking a
                    // repeat used to open the patient, which answers a
                    // different question — the one being asked is about this
                    // line: how many are left, what it is worth, and whether
                    // there is stock to fill it this morning.
                    <RowLink key={i.item_id} to={`/repeats/${i.item_id}`}
                      prefetch={prefetchRoute}
                      /* Green until it is late, amber while a telephone call
                         still works, red once the patient has almost certainly
                         been served somewhere else, or once the shelf cannot
                         serve them, which is the same loss for a different
                         reason. Read down the edge without reading the rows. */
                      className={`row-${
                        i.can_supply === false ? "danger"
                          : overdueTone(i.days_overdue,
                                        GRACE, LAPSED)}`}>
                      <SelectRow checked={picked.has(i.item_id)}
                                 onChange={() => picked.toggle(i.item_id)} />
                      <td>
                        <EntityLink kind="patient" id={i.patient_id}>
                          <Person name={i.patient_name}
                                  meta={i.patient_phone || undefined} />
                        </EntityLink>
                      </td>
                      <td title={i.product}>
                        <div className="rp-what-cell">
                          <EntityLink kind="product" id={i.product_id}>{i.product}</EntityLink>
                        </div>
                        {/* It read "null · null days" on every repeat the
                            pharmacy brought over, because neither figure came
                            across. Say which one is missing, in words. */}
                        <div className="muted small">
                          {i.quantity === null
                            ? "Does not say how many"
                            : `${i.quantity}${i.supply_days
                                 ? ` · ${i.supply_days} days` : ""}`}
                        </div>
                      </td>
                      <td>
                        {fmtDate(i.due_on)}
                        {i.overdue && (
                          <div><span className="badge warn">
                            {i.days_overdue} days overdue
                          </span></div>
                        )}
                      </td>
                      <td className="num">
                        <RepeatValue value={i.value}
                          remaining={i.value * i.repeats_left} />
                      </td>
                      <td className="num">{i.repeats_left} of {i.repeats_allowed}</td>
                      <RowActions>
                        {/* DISPENSING OPENS THE DISPENSARY, FILLED IN.
                            This was one press and a small dialog asking for
                            initials, and it sent `payment_method: "cash"`,
                            no lot, no claim and one line of what might be a
                            four-line script. A repeat is not a lesser kind of
                            dispensing - the same medicine goes over the same
                            counter to the same person, and it needs the same
                            batch chosen, the same interactions run and the
                            same funder told.
                            So the press lands in the dispensary with the
                            patient, the prescriber, every line of the script,
                            the directions and the diagnosis already on it.
                            Nothing to key again; everything still reviewable
                            before it goes out. */}
                        {/* One slot, whether it holds the action or the
                            reason there is no action. Without it the rows
                            with stock and the rows without put Alter and
                            Remind in different places, and a column of
                            actions that does not line up reads as broken. */}
                        <span className="act-primary">
                          {i.can_supply === null ? (
                            /* NOT A WALL. The line cannot be dispensed until
                               somebody puts the quantity on it - the
                               dispensary refuses it, because it prices, owes
                               and bills against that number. So the press
                               goes to the same screen as Dispense, and the
                               label says what has to happen there first
                               rather than leaving a badge that reads as a
                               line nobody can do anything about. */
                            <button className="btn sm"
                                    title={i.supply_says}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      navigate(`/dispense?rx=${i.prescription_id}`
                                               + `&item=${i.item_id}`);
                                    }}>
                              Say how many
                            </button>
                          ) : i.can_supply ? (
                            <button className="btn primary sm"
                                    title={i.supply_says}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      navigate(`/dispense?rx=${i.prescription_id}`
                                               + `&item=${i.item_id}`);
                                    }}>
                              Dispense
                              <span className="btn-count">{i.quantity}</span>
                            </button>
                          ) : (
                            <span className="badge warn" title={i.supply_says}>
                              No stock
                            </span>
                          )}
                        </span>
                        {/* "Alter this script" used to live here, opening
                            the dispensary with the script loaded - which is
                            now exactly what Dispense does. Two buttons going
                            to the same screen is a column that asks somebody
                            to tell apart two things that are the same. */}
                        {/* The other half of the job. Half of a repeat queue is
                            people who have not come in, and telephoning them is
                            the work, so the message is here rather than on a
                            screen somebody has to remember to open. */}
                        <BusyButton className="btn ghost sm"
                                    title={i.patient_phone
                                      ? `Send a reminder to ${i.patient_phone}`
                                      : "No telephone number on file"}
                                    aria-label="Send a reminder"
                                    disabled={!i.patient_phone}
                                    onClick={() => remind(i)}>
                          <ChatCircleText size={14} />
                        </BusyButton>
                      </RowActions>
                    </RowLink>
                  ))}
                  {/* Only reachable once the call sheet has actually been
                      read. "Nobody is due" while the request is still out is
                      the screen answering a question it has not been told the
                      answer to. */}
                  {due.items.length === 0 && (
                    <tr><td colSpan={8} className="muted pad">Nobody is due.</td></tr>
                  )}
                </tbody>
                )}
              </table>
              {due && (
                <Pagination meta={dueRows.meta} onPage={dueRows.setPage} noun="repeats" />
              )}
            </div>
            </Refreshable>
          </div>

          {/* READ FROM HISTORY, NOT RECORDED - and it has to look different
              from the table above it, because the table above is a list of
              decisions somebody made and this is a list of guesses. Same
              columns would read as the same kind of thing.

              It sits under the recorded list rather than over it: a repeat
              a pharmacist wrote down outranks one a computer noticed, and
              the one with a Dispense button belongs at the top. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>
                  Looks overdue, going on how they collect
                  <InfoHint label="How this list is worked out">
                    Nobody recorded a repeat for these. They are read from
                    dispensing history: a patient who has collected the same
                    medicine at least three times, at a steady interval, and
                    is now past when the next one was due.
                    <br /><br />
                    It is an observation and not a record. A patient may have
                    been told to stop, changed to another medicine, moved
                    away or died, and none of that is visible from here —
                    which is why nothing on this list is sent automatically
                    and nothing here writes a repeat against a script.
                    <br /><br />
                    Three collections is the minimum, because two give one
                    gap and one gap is a coincidence. Gaps that disagree with
                    each other are treated as somebody collecting when they
                    remember rather than on a cycle, and a gap of more than
                    six months ends a habit instead of extending it.
                  </InfoHint>
                </h3>
                <span className="muted small">
                  {habit?.says
                    ?? "Reading dispensing history…"}
                </span>
              </div>
            </div>

            <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr>
                    <Th className="rp-who">Patient</Th>
                    <Th className="rp-what">Medicine</Th>
                    <Th>Collects</Th>
                    <Th>Last</Th>
                    <Th>Was due</Th>
                    <Th className="num">Late by</Th>
                    <Th>How sure</Th>
                  </tr>
                </thead>
                {!habit ? (
                  <GhostRows cols={7} rows={6} />
                ) : !habit.rows?.length ? (
                  <tbody>
                    <EmptyRow cols={7}
                              title="Nobody looks overdue">
                      No patient with a regular collection pattern is past
                      their usual interval. This reads dispensing history, so
                      it says nothing about repeats nobody has collected yet.
                    </EmptyRow>
                  </tbody>
                ) : (
                  <tbody>
                    {habit.rows.map((r: any) => (
                      <tr key={`${r.patient_id}-${r.product_id}`}>
                        <td className="rp-who">
                          <a href={`/patients/${r.patient_id}`}
                             onClick={(e) => {
                               e.preventDefault();
                               navigate(`/patients/${r.patient_id}`);
                             }}
                             className="tone-person">{r.patient_name}</a>
                          {/* The number is why the list exists: it is
                              telephoned from. Said plainly when it is
                              missing, never a dash. */}
                          <span className="cell-sub">
                            {r.phone || "no telephone number on file"}
                          </span>
                        </td>
                        <td className="rp-what"><span className="tone-medicine">{r.product_name}</span></td>
                        <td>every {r.every_days} days</td>
                        <td>{r.last_on}</td>
                        <td>{r.due_on}</td>
                        <td className="num">{r.days_late} days</td>
                        <td>
                          <span className="muted small">
                            {r.collections} collections, {r.confidence}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                )}
              </table>
            </div>
          </div>
        </>
      )}

      {tab === "value" && (
        <>
          <div className="card">
            <div className="card-head">
              <div>
                <h3>How much of its own repeat book this pharmacy keeps</h3>
                <span className="muted small">
                  A repeat that was not filled leaves no record anywhere. The
                  patient simply goes elsewhere next month and the line stops
                  appearing. This is the one figure a takings report cannot show.
                </span>
              </div>
              <Select value={perfDays} onChange={setPerfDays}
                      options={[{ value: "7", label: "Last 7 days" },
                                { value: "30", label: "Last 30 days" },
                                { value: "90", label: "Last quarter" }]} />
            </div>

            {!perf && valueUnknown ? (
              <p data-said className="hint is-warn">
                What the repeat book is worth could not be read. Nothing here is
                a figure about this pharmacy. Change the period or reload the
                page to ask again.
              </p>
            ) : (
              /* SCOPED LOADING.
               *
               * These seven bands and the breakdown under them used to be a
               * four column table skeleton, which withheld every word: "What
               * one repeat is worth", "Of the value kept", and the head of the
               * table that says where each lost repeat went. None of it is
               * fetched. Only the money and the counts are, and a count sitting
               * inside a sentence pulses on its own so the sentence stays
               * readable while it arrives. */
              <>
                <div className="wc-bands">
                  <div className="wl-stat">
                    <b><Figure ready={!!perf} w="9ch">{perf && money(perf.due_value)}</Figure></b>
                    <span>
                      the book was worth ·{" "}
                      <Figure ready={!!perf} w="3ch">{perf?.due}</Figure> repeats
                    </span>
                  </div>
                  <div className="wl-stat">
                    <b className="tone-ok">
                      <Figure ready={!!perf} w="9ch">{perf && money(perf.captured_value)}</Figure>
                    </b>
                    <span>
                      we filled · <Figure ready={!!perf} w="3ch">{perf?.captured}</Figure>
                      {/* On time is the half that decides whether they come
                          back. A pharmacy filling everything three weeks late
                          has kept the money and is one bad month from losing
                          the patient. */}
                      {perf && perf.on_time_rate !== null && perf.on_time_rate !== undefined
                        && ` · ${Math.round(perf.on_time_rate * 100)}% on time`}
                    </span>
                  </div>
                  {perf && perf.filled_late > 0 && (
                    <div className="wl-stat wc-stale">
                      <b className="tone-warn">{money(perf.filled_late_value)}</b>
                      <span>
                        filled late · {perf.filled_late} · kept, but the patient
                        went without
                      </span>
                    </div>
                  )}
                  {/* The number the whole view exists for, said as money and
                      as a share, because "we lose about ten per cent" is a
                      sentence nobody can act on. */}
                  <div className={`wl-stat${perf && perf.lost_value > 0.005 ? " wc-stale" : ""}`}>
                    <b className={perf ? `tone-${rateTone(
                      100 - (perf.value_loss_rate ?? 0) * 100, 80)}` : undefined}>
                      <Figure ready={!!perf} w="9ch">{perf && money(perf.lost_value)}</Figure>
                    </b>
                    <span>
                      lost · <Figure ready={!!perf} w="3ch">{perf?.lost}</Figure> repeats
                      {perf && perf.value_loss_rate !== null
                        && ` · ${Math.round(perf.value_loss_rate * 100)}% of the value`}
                    </span>
                  </div>
                  <div className="wl-stat">
                    <b className={perf ? `tone-${rateTone(
                      (perf.value_capture_rate ?? 0) * 100, 80)}` : undefined}>
                      <Figure ready={!!perf} w="4ch">
                        {perf && (perf.value_capture_rate === null
                          ? <span className="muted">No repeats due yet</span>
                          : `${Math.round(perf.value_capture_rate * 100)}%`)}
                      </Figure>
                    </b>
                    <span>Of the value kept</span>
                  </div>
                  <div className="wl-stat">
                    <b><Figure ready={!!perf} w="9ch">{perf && money(perf.average_value)}</Figure></b>
                    <span>What one repeat is worth</span>
                  </div>
                  <div className="wl-stat">
                    <b>
                      <Figure ready={!!perf} w="9ch">{perf && money(perf.due_today_value)}</Figure>
                    </b>
                    <span>
                      due today · <Figure ready={!!perf} w="3ch">{perf?.due_today}</Figure>
                    </span>
                  </div>
                </div>

                {/* Three different jobs, so three separate figures. Telling a
                    manager "you lost 39,000" is not actionable; telling them
                    17,000 of it was an empty shelf is. */}
                {/* Every lost repeat lands in exactly one row and the column
                    sums to the loss above. A breakdown that accounts for most
                    of a number and says nothing about the rest is a breakdown
                    nobody trusts. */}
                <table className="dt" style={{ marginTop: "var(--s4)" }}>
                  <thead>
                    <tr>
                      <Th>Where it went</Th><Th className="num">Repeats</Th>
                      <Th className="num rp-worth">Worth</Th>
                      <Th className="num">Share</Th><Th>What fixes it</Th>
                    </tr>
                  </thead>
                  {!perf ? (
                    <GhostRows cols={5} rows={4}
                               widths={["16ch", "4ch", "8ch", "5ch", "30ch"]} />
                  ) : (
                  <tbody>
                    {perf.loss_split.map((r: any) => (
                      <tr key={r.reason}
                          className={`row-${LOSS_TONE[r.reason] ?? "warn"}`}>
                        <td><b>{LOSS_LABEL[r.reason] ?? sentence(r.reason)}</b></td>
                        <td className="num">{r.count}</td>
                        <td className="num">{money(r.value)}</td>
                        <td className={`num tone-${LOSS_TONE[r.reason] ?? "warn"}`}>
                          {Math.round(r.share * 100)}%
                        </td>
                        <td className="muted wrap">{r.fix}</td>
                      </tr>
                    ))}
                  </tbody>
                  )}
                  {/* The total line is words plus two figures, so it is drawn
                      from the first frame and the table does not grow a row
                      when the answer lands. */}
                  <tfoot>
                    <tr>
                      <td><b>Lost altogether</b></td>
                      <td className="num">
                        <b><Figure ready={!!perf} w="3ch">{perf?.lost}</Figure></b>
                      </td>
                      <td className="num">
                        <b><Figure ready={!!perf} w="9ch">{perf && money(perf.lost_value)}</Figure></b>
                      </td>
                      <td className="num"><b>100%</b></td>
                      <td />
                    </tr>
                  </tfoot>
                </table>
              </>
            )}
          </div>

          {/* Day by day, either side of today. A fortnight of this is what
              tells a pharmacy whether Monday is quietly worse than Thursday.
              And the week ahead is what somebody staffs and orders against. */}
          {weekly.length > 0 && (
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>How many repeats we are filling, week by week
                    <InfoHint>
                      This is what was filled, not what fell due. A repeat's
                      due date moves forward every time it is handed over, so
                      the book does not remember what was outstanding in July.
                      How much of the book is being kept is the capture rate
                      above, which is worked out line by line.
                    </InfoHint>
                  </h3>
                  <span className="muted small">
                    What actually went out, counted and priced. A week is the
                    unit a pharmacy orders in and staffs to.
                  </span>
                </div>
              </div>
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Week</Th>
                    <Th className="num">Repeats filled</Th>
                    <Th className="num rp-worth">Worth</Th>
                    <Th className="num">Average</Th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {weekly.map((w: any) => {
                    // Against the best full week, so the bar is a comparison
                    // rather than decoration.
                    const peak = Math.max(...weekly.filter((x: any) => !x.current)
                                           .map((x: any) => x.value), 1);
                    return (
                      <tr key={w.from} className={w.current ? "row-ok" : undefined}>
                        <td>
                          {fmtDate(w.from)} to {fmtDate(w.to)}
                          {w.current && (
                            <div className="muted small">
                              this week · {w.days_so_far} day
                              {w.days_so_far === 1 ? "" : "s"} so far
                            </div>
                          )}
                        </td>
                        <td className="num">{w.filled}</td>
                        <td className="num"><b>{money(w.value)}</b></td>
                        <td className="num">{money(w.average)}</td>
                        <td style={{ width: "14rem" }}>
                          <span className="rw-bar"
                                style={{ width: `${Math.min(100, (w.value / peak) * 100)}%` }} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {daily.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>What is due, day by day</h3>
                <span className="muted small">
                  A fortnight either side of today. The bar is what that day is
                  worth.
                </span>
              </div>
              <div className="rp-days">
                {daily.map((d: any) => {
                  const peak = Math.max(...daily.map((x: any) => x.value), 1);
                  return (
                    <div key={d.date}
                         className={`rp-day${d.today ? " is-today" : ""}${d.past ? " is-past" : ""}`}
                         title={`${d.due} repeats · ${money(d.value)}`}>
                      <span className="rp-bar"
                            style={{ height: `${Math.max(2, (d.value / peak) * 100)}%` }} />
                      <span className="rp-date">{fmtDate(d.date).slice(0, 6)}</span>
                      <span className="rp-value">{d.due || ""}</span>
                    </div>
                  );
                })}
              </div>
              <div className="wc-bands" style={{ marginTop: "var(--s3)" }}>
                <div className="wl-stat">
                  <b>{money(daily.filter((d: any) => d.past || d.today)
                        .reduce((n: number, d: any) => n + d.value, 0))}</b>
                  <span>The fortnight behind</span>
                </div>
                <div className="wl-stat">
                  <b>{money(daily.filter((d: any) => !d.past && !d.today)
                        .reduce((n: number, d: any) => n + d.value, 0))}</b>
                  <span>The fortnight ahead</span>
                </div>
                <div className="wl-stat">
                  <b>{money(daily.find((d: any) => d.today)?.value ?? 0)}</b>
                  <span>Due today</span>
                </div>
              </div>
            </div>
          )}

          {perf?.at_risk?.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>Worth ringing first</h3>
                <span className="muted small">
                  {perf.at_risk_total} overdue, the most valuable at the top
                </span>
              </div>
              <div className="dt-scroll">
                <table className="dt dt-wider">
                  <thead>
                    <tr>
                      <Th className="rp-who">Patient</Th>
                    <Th className="rp-what">Medicine</Th><Th className="rp-due">Due</Th>
                      <Th className="num rp-worth">Worth</Th><Th>State</Th>
                      <th className="actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {perf.at_risk.map((r: any) => (
                      <tr key={r.item_id}
                          className={`row-${r.state === "cannot supply" ? "danger"
                            : r.state === "lapsed" ? "danger" : "warn"}`}>
                        <td>
                          <EntityLink kind="patient" id={r.patient_id}>
                            <b>{r.patient}</b>
                          </EntityLink>
                          {r.phone && <div className="muted small">{r.phone}</div>}
                        </td>
                        <td><span className="tone-medicine">{r.product}</span></td>
                        <td>
                          {fmtDate(r.due_on)}
                          <div className="muted small">{r.days_overdue} days ago</div>
                        </td>
                        <td className="num"><b>{money(r.value)}</b></td>
                        <td>
                          <span className={`badge ${r.state === "cannot supply" ? "danger"
                            : r.state === "lapsed" ? "warn" : "muted"}`}>
                            {r.state}
                          </span>
                        </td>
                        <td className="actions">
                          {r.phone && (
                            <a className="btn small secondary" href={`tel:${r.phone}`}>
                              Call
                            </a>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      {tab === "churn" && <Churn />}

      {/* WHAT WILL THIS COST ME?
          A patient telephones, or stands at the counter, and asks the price of
          something on their scheme before they commit to collecting it. That
          is the whole of this tab, and it did not say so: three bare fields in
          a card a third of the screen wide, floating in white space, with
          nothing to tell anybody what it was for or what would appear.

          It answers in the order the question is asked: the medicine, then the
          one figure the patient wants, then the working behind it. */}
      {tab === "price" && (
        <div className="qp">
          <div className="card qp-ask">
            <h3>What will it cost?
              <InfoHint>
                For a patient asking before they collect. Pick the medicine,
                say how many, and choose their scheme.
              </InfoHint>
            </h3>

            <label className="field-label" htmlFor="qp-medicine">Medicine</label>
            <input id="qp-medicine" className="st-control" value={q} autoFocus
                   onChange={(e) => setQ(e.target.value)}
                   placeholder="Start typing a product name" />
            {products.length > 0 && (
              <ul className="pick-list">
                {products.map((p) => (
                  <li key={p.id}>
                    <BusyButton className="btn ghost sm" onClick={() => price(p)}>
                      {p.name} {p.strength}
                    </BusyButton>
                  </li>
                ))}
              </ul>
            )}

            <div className="qp-two">
              <div>
                <label className="field-label" htmlFor="qp-qty">Quantity</label>
                <input id="qp-qty" className="st-control" type="number" min={1}
                       value={qty}
                       onChange={(e) => setQty(Math.max(1, Number(e.target.value)))} />
              </div>
              <div>
                <label className="field-label" htmlFor="qp-scheme">Scheme</label>
                <Select
                  value={String(aidId ?? "")}
                  ariaLabel="Scheme"
                  onChange={(__value) => setAidId(__value === "" ? "" : Number(__value))}
                  options={[{ value: "", label: "Cash" },
                            ...aids.map((a) => ({ value: String(a.id), label: a.name }))]}
                />
              </div>
            </div>
          </div>

          {/* The answer half. It holds its shape before anything is picked, so
              the tab reads as a tool with two sides rather than a form beside
              an empty half-screen. */}
          {!quote ? (
            <div className="card qp-answer qp-waiting">
              <div className="empty">
                <b>Pick a medicine to price it</b>
                <p>
                  The answer appears here: what the patient pays, what their
                  scheme pays, and whether there is enough on the shelf to
                  supply it today.
                </p>
              </div>
            </div>
          ) : (
            <div className="card qp-answer">
              <div className="qp-head">
                <div>
                  <div className="eyebrow tone-medicine">Quoted</div>
                  <h3>{quote.product}</h3>
                  <p className="muted small">
                    {quote.quantity} × {quote.classification} · {quote.route}
                    {quote.requires_prescription && (
                      <> · <span className="badge warn">prescription required</span></>
                    )}
                  </p>
                </div>
                <div className={`qp-stock ${quote.can_supply ? "is-ok" : "is-short"}`}>
                  <b>{quote.in_stock}</b>
                  <span>{quote.can_supply ? "on the shelf" : "only, cannot supply in full"}</span>
                </div>
              </div>

              {/* THE FIGURE THEY ASKED FOR, IN THE LARGEST TYPE ON THE SCREEN.
                  Everything else here is the working that produces it. */}
              <div className="qp-owes">
                {/* NOT "Shortfall": nothing has been claimed for a quote, and
                    a scheme that has not been asked cannot have left a
                    shortfall behind. Same figure, named for what is known. */}
                <span className="qp-owes-label" title={quote.scheme ? BEFORE_THE_CLAIM : undefined}>
                  {PATIENT_BEFORE_CLAIM}</span>
                <b className="qp-owes-n">{money(quote.patient_pays)}</b>
              </div>

              <dl className="qp-work">
                <div><dt>Cash price</dt><dd>{money(quote.cash_price)}</dd></div>
                {quote.scheme && (
                  <>
                    <div><dt>On {quote.scheme}</dt><dd>{money(quote.scheme_price)}</dd></div>
                    <div><dt>The scheme pays</dt><dd>{money(quote.scheme_pays)}</dd></div>
                    <div><dt>Levy</dt><dd>{money(quote.levy)}</dd></div>
                  </>
                )}
              </dl>

              {!quote.can_supply && (
                <p className="alert warn">
                  Only {quote.in_stock} in stock. This cannot be supplied in
                  full today.
                </p>
              )}
              {quote.note && <p className="muted small">{quote.note}</p>}
            </div>
          )}
        </div>
      )}

      <BulkBar count={picked.count} noun="repeat" onClear={picked.clear}>
        <BusyButton className="btn primary sm" onClick={remindAll}
                    busyLabel="Sending…"><Bell size={14} weight="bold" /> 
          Remind them all
        </BusyButton>
        {/* What the selection is worth, beside the action that chases it.
            So the decision to spend a morning on it is made on the money. */}
        <span className="bulk-count">
          worth <b>{money(picked.rows.reduce((n, r) => n + (r.value ?? 0), 0))}</b>
        </span>
      </BulkBar>
    </div>
  );
}
