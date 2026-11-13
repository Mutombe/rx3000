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
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "../components/ModalClose";
import Churn from "../components/Churn";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import { Bell, ChatCircleText, PencilSimpleLine, X } from "@phosphor-icons/react";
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
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";

interface DueItem {
  prescription_id: number; rx_number: string; item_id: number;
  patient_id: number; patient_name: string; patient_phone: string;
  product_id: number; product: string; quantity: number; supply_days: number;
  repeats_used: number; repeats_allowed: number; repeats_left: number;
  due_on: string; days_overdue: number; overdue: boolean;
  in_stock: number; can_supply: boolean;
  /** What this one repeat is worth if the patient comes in for it. */
  value: number; cost: number;
}
interface Due {
  as_at: string; count: number; overdue: number; items: DueItem[];
  /** Totals over everything due, not over the page shown. */
  total_due: number; due_value: number; overdue_value: number;
  cannot_supply: number; blocked_value: number;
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
  const run = useOptimistic();
  const navigate = useNavigate();
  const confirm = useConfirm();
  // What the dispensing record needs before it can be written: who checked it,
  // and whether the script it repeats was actually looked at.
  const [supplying, setSupplying] = useState<DueItem | null>(null);
  const [initials, setInitials] = useState("");
  const [sighted, setSighted] = useState(false);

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
  const [perf, setPerf] = useState<any>(null);
  const [daily, setDaily] = useState<any[]>([]);
  const [weekly, setWeekly] = useState<any[]>([]);
  const [perfDays, setPerfDays] = useState("30");
  const [valueUnknown, setValueUnknown] = useState(false);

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

  /** Supply a due repeat.
   *
   *  This asked for a plain yes and sent empty initials, which the server
   *  refuses, so the button could never once have worked, and said so with a
   *  400 the dispenser could do nothing about. It also asserted that the script
   *  had been sighted, on the dispenser's behalf and without asking. A false
   *  entry in a dispensing record is worse than a missing feature: the record
   *  exists to say who checked what, and one that answers for somebody is not a
   *  record at all.
   *
   *  Both are now asked for, because both are what the dispensing is.
   */
  async function dispenseRepeat() {
    const item = supplying;
    if (!item) return;
    run({
      shut: () => setSupplying(null),
      // The initials and the sighted tick are this page's state, so putting
      // the dialog back puts them back too. Worth saying out loud on this one
      // in particular: a dispensing is medicine going over a counter, and
      // somebody who has to type their initials a second time because the
      // network dropped will type them carelessly.
      restore: () => setSupplying(item),
      failed: "That could not be dispensed.",
      work: async () => {
      const sale = await api.post<{ id: number; total: number }>(
        `/api/prescriptions/${item.prescription_id}/dispense`, {
          item_ids: [item.item_id],
          payment_method: "cash",
          supply: {},
          id_verified: false,
          script_sighted: sighted,
          prescriber_verified: false,
          id_number_seen: "",
          pharmacist_initial: initials.trim(),
          compliance_notes: "",
        });
      setInitials("");
      setSighted(false);

      // Dispensing hands the medicine over and raises a sale that is still
      // waiting to be paid. This screen used to stop here — a toast, and the
      // operator left on the repeats list with a pending sale nobody had told
      // them about. The stock had gone out and the money was collected only if
      // somebody remembered to go and find the invoice.
      //
      // So it goes where the dispensary already goes: the till, with the sale
      // in the address, on the list it is in. The patient is still standing
      // there — this is one movement of work, not two.
      if (sale?.id) {
        toast.ok(`${item.product} dispensed. Taking you to the till to bill `
                 + `${money(sale.total ?? item.value ?? 0)}.`);
        navigate(`/pos?settle=${sale.id}&tab=pending`);
        return;
      }
      toast.ok(`${item.product} dispensed for ${item.patient_name}.`);
      load();
      },
    });
  }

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
                  <GhostRows cols={7} rows={8} rowHeight={69} secondLine={[1, 2]}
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
                        !i.can_supply ? "danger"
                          : overdueTone(i.days_overdue,
                                        GRACE, LAPSED)}`}>
                      <SelectRow checked={picked.has(i.item_id)}
                                 onChange={() => picked.toggle(i.item_id)} />
                      <td>
                        <EntityLink kind="patient" id={i.patient_id}>
                          <Person name={i.patient_name} />
                        </EntityLink>
                        {i.patient_phone && (
                          <div className="muted small">{i.patient_phone}</div>
                        )}
                      </td>
                      <td title={i.product}>
                        <div className="rp-what-cell">
                          <EntityLink kind="product" id={i.product_id}>{i.product}</EntityLink>
                        </div>
                        <div className="muted small">
                          {i.quantity} · {i.supply_days} days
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
                        {/* A queue you can only read is a list, not a work
                            screen. A repeat is re-supplying a line on a script
                            that already exists, so dispensing it is one call.
                            There is nothing to capture again. */}
                        {/* One slot, whether it holds the action or the
                            reason there is no action. Without it the rows
                            with stock and the rows without put Alter and
                            Remind in different places, and a column of
                            actions that does not line up reads as broken. */}
                        <span className="act-primary">
                          {i.can_supply ? (
                            <BusyButton className="btn primary sm"
                                        onClick={() => {
                                          setInitials(""); setSighted(false);
                                          setSupplying(i);
                                        }}>
                              Dispense
                              <span className="btn-count">{i.quantity}</span>
                            </BusyButton>
                          ) : (
                            <span className="badge warn">No stock</span>
                          )}
                        </span>
                        {/* Not every repeat goes out as written. The patient
                            wants a fortnight rather than a month, or something
                            added, or the prescriber has changed the dose. And
                            the one-press supply above cannot express any of
                            that. This opens the dispensary with the script
                            already loaded, so the alteration is made where
                            capture belongs rather than by abandoning the
                            repeat and starting again. */}
                        {/* A mark rather than a word. Three text buttons made
                            this column 352px of a 1,076px table, so the queue
                            scrolled sideways and the figures somebody works it
                            by went off the edge. The one that starts the work
                            keeps its name; these two say theirs on the hover,
                            as the creditors row already does with its
                            statement printer. */}
                        <button className="btn ghost sm"
                          title="Open the script in the dispensary to change it"
                          aria-label="Alter this script"
                          onClick={(e) => {
                            e.stopPropagation();
                            navigate(`/dispense?rx=${i.prescription_id}`
                                     + `&item=${i.item_id}`);
                          }}>
                          <PencilSimpleLine size={14} />
                        </button>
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
                        <td>{r.product}</td>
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
                    <div><dt>Dispensing fee</dt><dd>{money(quote.dispensing_fee)}</dd></div>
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

      {supplying && (
        <div className="modal-backdrop" onClick={() => setSupplying(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setSupplying(null)} />
            <h2>Dispense {supplying.product}?</h2>
            <p className="muted">
              {supplying.quantity} for <b>{supplying.patient_name}</b> against{" "}
              <span className="mono">{supplying.rx_number}</span>. This moves the
              stock, raises the sale and puts the bag on the will-call shelf.
            </p>
            <label className="field">
              Checked by (pharmacist initials)
              <input
                value={initials} maxLength={8} autoFocus
                onChange={(e) => setInitials(e.target.value)}
                placeholder="e.g. TM"
              />
            </label>
            {/* Asked, not assumed. This used to be sent as true on the
                dispenser's behalf, which put a statement in the register that
                nobody had made. */}
            <Checkbox checked={sighted} onChange={setSighted}>
              The script this repeats has been sighted
            </Checkbox>
            <div className="modal-actions">
              <BusyButton
                disabled={!initials.trim() || !sighted}
                onClick={dispenseRepeat}
              >
                Dispense it
              </BusyButton>
            </div>
            {!initials.trim() && (
              <p className="muted small">
                The dispensing record has to say who checked it.
              </p>
            )}
          </div>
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
