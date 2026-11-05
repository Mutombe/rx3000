/** To follows: the medicine the pharmacy owes, and who can be telephoned today.
 *
 *  The incumbent has this list. What it cannot do is tell you which of these
 *  can be honoured *now*, because it does not connect a delivery arriving to a
 *  patient waiting. That is what the "Ready to dispatch" tab is, and it is the
 *  reason to open this screen in the morning rather than when somebody
 *  complains.
 *
 *  The settle button updates optimistically. Handing over stock that is already
 *  on the shelf is not a request that meaningfully fails, and a pharmacist with
 *  a patient at the counter should not watch a spinner to find that out. If the
 *  server does refuse, the row snaps back and says why.
 */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtDateTime, prefetchRoute, errorText  , sentence} from "../api";
import ModalClose from "../components/ModalClose";
import { EntityLink , TableSearch, useSearch } from "../components/Filters";
import { useToast } from "../components/Toast";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import ExportButton from "../components/ExportButton";
import RowLink, { RowActions } from "../components/RowLink";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import Pagination from "../components/Pagination";
import { useClientPage } from "../hooks/useClientPage";
import NewToFollow from "../components/NewToFollow";
import MessageThese from "../components/MessageThese";
import { Check, PencilSimple, Phone, Plus, X } from "@phosphor-icons/react";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import Proportions from "../components/Proportions";

/** The columns, and how much each of them holds.
 *
 *  Owed and In stock are single figures, and the last column is three buttons.
 *
 *  ONE LIST, READ BY BOTH THE GHOST AND THE TABLE. These figures were here
 *  already and only the placeholder could see them, so it was drawn in this
 *  shape and the table beside it divided itself into equal columns — the
 *  shape change a reader sees as the screen settling. The leading figure is
 *  the column of ticks, which is a column whether or not it has a heading,
 *  and which nothing was counting.
 */
const COLUMNS = ["4rem", "10ch", "14ch", "18ch", "5ch", "5ch", "10ch",
                 "11rem"];

interface Owed {
  id: number;
  reference: string;
  status: string;
  patient_id: number | null;
  patient_name: string;
  patient_phone: string;
  product_id: number;
  product_name: string;
  quantity_owed: number;
  quantity_settled: number;
  quantity_outstanding: number;
  quantity_on_hand: number;
  can_settle_now: boolean;
  can_settle_partially: boolean;
  promised_for: string | null;
  overdue: boolean;
  notes: string;
  created_at: string;
}

interface Totals {
  outstanding_items: number;
  outstanding_units: number;
  ready_to_hand_over: number;
  overdue: number;
}

type Tab = "ready" | "all" | "settled";

export default function ToFollows() {
  const [ready, setReady] = useState<Owed[]>([]);
  const [promising, setPromising] = useState(false);
  const [telling, setTelling] = useState(false);
  const [all, setAll] = useState<Owed[]>([]);
  const [settled, setSettled] = useState<Owed[]>([]);
  const [totals, setTotals] = useState<Totals | null>(null);
  const [sideUnknown, setSideUnknown] = useState(false);
  const toast = useToast();
  const [cancelling, setCancelling] = useState<Owed | null>(null);
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  // Rows the server has not confirmed yet. They are dimmed and made
  // non-interactive, because acting on one could only fail.
  const [saving, setSaving] = useState<Set<number>>(new Set());

  const TABS: TabDef<Tab>[] = [
    {
      key: "ready",
      label: "Ready to dispatch",
      count: ready.length,
      hint: "Owed, and now in stock, the patients to telephone",
    },
    // Undefined rather than nought when the read failed, so the tab carries no
    // badge instead of a figure that says the pharmacy owes nobody anything.
    { key: "all", label: "Everything owed",
      count: sideUnknown ? undefined : all.length },
    { key: "settled", label: "Settled",
      count: sideUnknown ? undefined : settled.length },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "ready");

  function load() {
    setLoading(true);
    api
      .get<Owed[]>("/api/to-follows/ready")
      .then(setReady)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    // Three quiet reads that each fill a tab. They were silent, and their tabs
    // then said "Nothing here." about debts to patients that do exist.
    setSideUnknown(false);
    api.get<Owed[]>("/api/to-follows")
      .then(setAll).catch(() => setSideUnknown(true));
    api.get<Owed[]>("/api/to-follows?status=settled")
      .then(setSettled).catch(() => setSideUnknown(true));
    api.get<Totals>("/api/to-follows/summary")
      .then(setTotals).catch(() => setSideUnknown(true));
  }

  useEffect(load, []);

  const rows = tab === "ready" ? ready : tab === "settled" ? settled : all;
  /* Paged in the browser. The endpoint returns everything on purpose — the
     totals above this table are the pharmacy's whole outstanding debt, and a
     page at a time would either make them wrong or cost a second round trip.
     The data stays whole; only the render is bounded. */
  /* A to-follow is chased by name: somebody rings to ask whether theirs has
     come in. The list is every outstanding promise in the shop, so without a
     search the answer is to read all of them. Search first, then page, so
     paging walks the matches rather than the whole list. */
  const { q, setQ, shown } = useSearch(rows, (o) =>
    [o.patient_name, o.patient_phone, o.product_name, o.reference]);
  const page = useClientPage(shown, 25);
  /* THE ROWS ON SCREEN, so a tab change or a search drops the ticks for
     anything that left. The columns are what the table shows, as plain facts:
     a promise is chased in a spreadsheet against a supplier's delivery note,
     so what leaves here has to be the reference, the person and the count. */
  /* THE BAR OFFERS WHAT THE STOCK ALLOWS, NOT WHAT WAS TICKED.
     A delivery lands and somebody ticks the whole overdue list, but only the
     promises with stock behind them can be handed over. `can_settle_now` is
     already on every row and is what the row's own button reads, so the bar
     counts them and says "Hand over 9" against twenty five ticks rather than
     attempting sixteen writes the server will refuse one at a time.

     Handing over settles the whole outstanding quantity. A part hand over is a
     number somebody types while looking at one patient, so it stays on the row
     where that number belongs. */
  const pick = useRowPicker(page.items, (o) => o.id, {
    noun: "promise",
    actions: (picked, picker) => {
      const ready = picked.filter((o) => o.can_settle_now);
      return (
        <>
          {ready.length > 0 && (
            <BulkAction rows={ready} label={`Hand over ${ready.length}`}
                        icon={<Check size={14} weight="bold" />}
                        plan={{
                          ask: ready.length === picked.length ? undefined : {
                            title: `Hand over ${ready.length} of `
                                 + `${picked.length}?`,
                            body: `The other `
                                + `${picked.length - ready.length} have no `
                                + `stock behind them yet and are left exactly `
                                + `as they are.`,
                            confirmLabel: `Hand over ${ready.length}`,
                          },
                          each: (o) => api.post(
                            `/api/to-follows/${o.id}/settle`,
                            { quantity: o.quantity_outstanding }),
                          name: (o) => o.reference,
                          ok: (n) => `${n} promise${n === 1 ? "" : "s"} `
                                   + `handed over.`,
                          refused: "could not be handed over",
                          after: load, settle: picker.keepOnly,
                        }} />
          )}
          <BulkAction rows={picked} label="Write off" tone="danger"
                      icon={<X size={14} weight="bold" />}
                      plan={{
                        ask: {
                          title: `Write off ${picked.length} promise`
                               + `${picked.length === 1 ? "" : "s"}?`,
                          body: "The pharmacy stops owing these. The patients "
                              + "are not told by this, so anybody still "
                              + "expecting their medicine needs a telephone "
                              + "call as well.",
                          confirmLabel: "Write them off",
                          destructive: true,
                          field: "Why",
                          placeholder: "Never came back for it",
                          required: true,
                          maxLength: 120,
                        },
                        each: (o, why) => api.post(
                          `/api/to-follows/${o.id}/cancel`, { reason: why }),
                        name: (o) => o.reference,
                        ok: (n) => `${n} promise${n === 1 ? "" : "s"} written off.`,
                        refused: "could not be written off",
                        after: load, settle: picker.keepOnly,
                      }} />
        </>
      );
    },
    columns: [
      { header: "Reference", value: (o) => o.reference },
      { header: "Patient", value: (o) => o.patient_name },
      { header: "Phone", value: (o) => o.patient_phone },
      { header: "Medicine", value: (o) => o.product_name },
      { header: "Owed", value: (o) => o.quantity_outstanding },
      { header: "In stock", value: (o) => o.quantity_on_hand },
      { header: "Promised", value: (o) => o.promised_for ?? "" },
      { header: "Overdue", value: (o) => (o.overdue ? "yes" : "no") },
      { header: "Status", value: (o) => o.status },
    ],
  });

  async function settle(owed: Owed, quantity?: number) {
    const amount = quantity ?? owed.quantity_outstanding;
    // Optimistic: the stock is on the shelf and the patient is at the counter.
    const before = { ready, all };
    const apply = (list: Owed[]) =>
      list
        .map((o) =>
          o.id === owed.id
            ? {
                ...o,
                quantity_settled: o.quantity_settled + amount,
                quantity_outstanding: o.quantity_outstanding - amount,
                status: o.quantity_outstanding - amount <= 0 ? "settled" : o.status,
              }
            : o,
        )
        .filter((o) => o.status !== "settled" || tab === "settled");
    setReady(apply(ready));
    setAll(apply(all));
    setSaving(new Set([...saving, owed.id]));
        try {
      await api.post(`/api/to-follows/${owed.id}/settle`, { quantity: amount });
      toast.ok(`${amount} ${owed.product_name} handed over`);
      load();
    } catch (e: any) {
      // Snap back and say why, rather than leaving a lie on the screen.
      setReady(before.ready);
      setAll(before.all);
      toast.error(errorText(e));
    } finally {
      const next = new Set(saving);
      next.delete(owed.id);
      setSaving(next);
    }
  }

  async function cancel() {
    if (!cancelling) return;
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setCancelling(null);
      await api.post(`/api/to-follows/${cancelling.id}/cancel`, { reason });
      toast.ok(`${cancelling.reference} written off.`);
      setReason("");
      load();
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }

  const headline = useMemo(() => {
    if (sideUnknown && !totals) return "What is owed could not be read.";
    if (!totals) return "";
    if (!totals.outstanding_items) return "Nothing is owed.";
    const parts = [
      `${totals.outstanding_items} owed (${totals.outstanding_units} units)`,
    ];
    if (totals.ready_to_hand_over) parts.push(`${totals.ready_to_hand_over} ready now`);
    if (totals.overdue) parts.push(`${totals.overdue} past the promised date`);
    return parts.join(" · ");
  }, [totals, sideUnknown]);

  return (
    <div className="page">
      <PageHead
        title="To follows"
        sub={headline}
        // What is owed, as the sheet the counter keeps beside the telephone.
        take={<ExportButton dataset="to-follows" />}
        /* THE WHOLE PREMISE OF THIS SCREEN, AND IT HAD NO CONTROL.
           The default tab's own hint reads "Owed, and now in stock, the
           patients to telephone", and the docstring says this list is "the
           reason to open this screen in the morning rather than when somebody
           complains". It then showed the telephone number as grey text and
           offered nothing to do with it. Will call, Repeats, Money owed and
           Recall can all tell a list of people something; the one screen that
           IS a list of people to tell could not. */
        also={tab === "ready" && ready.length > 0 ? (
          <button className="btn secondary" onClick={() => setTelling(true)}>
            <Phone size={14} /> Tell {ready.filter((o) => o.patient_phone).length} it is in
          </button>
        ) : undefined}
        // Most of these are raised by a dispensing that came up short. This is
        // the other half: asked for at the counter, promised for Friday, and
        // until now written on whatever was to hand, which is the paper list
        // this feature exists to replace.
        primary={
          <button className="btn primary" onClick={() => setPromising(true)}>
            <Plus size={14} weight="bold" /> Owe something
          </button>
        }
      />

      {promising && (
        <NewToFollow onClose={() => setPromising(false)} onPromised={load} />
      )}

      {telling && (
        <MessageThese
          people={ready
            .filter((o) => o.patient_id && o.patient_phone)
            .map((o) => ({
              id: o.patient_id as number,
              name: o.patient_name,
              phone: o.patient_phone,
            }))}
          onClose={() => setTelling(false)}
        />
      )}

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "ready" && !ready.length && (
        <p data-said className="muted pad">
          Nothing owed is currently in stock. This list fills itself when a delivery
          arrives.
        </p>
      )}

      <Refreshable
        loading={loading}
        hasData={rows.length > 0}
        skeleton={
          /* Seven columns, six rows — the same footprint the real table takes,
             so nothing moves when the data lands. */
          <TableSkeleton cols={COLUMNS.length} rowHeight={69}
            headers={["", "Reference", "Patient", "Medicine", "Owed",
                      "In stock", "Promised", ""]}
            widths={COLUMNS} />
        }
      >
      <TableSearch value={q} onChange={setQ}
                   placeholder="Find a patient, a phone number or a medicine…"
                   shown={shown.length} total={rows.length} />
      <div className="dt-scroll">
        <table className="dt dt-wider">
          <Proportions widths={COLUMNS} />
          <thead>
            <tr>
              {pick.head}
              <Th>Reference</Th>
              <Th className="col-name">Patient</Th>
              <Th className="col-med">Medicine</Th>
              <Th className="num">Owed</Th>
              <Th className="num">In stock</Th>
              <Th className="col-when">Promised</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {page.items.map((o) => (
              <RowLink
                key={o.id}
                /* A walk-in has no patient record, so the row leads to the
                   medicine instead. Fabricating /patients/ for a missing id
                   would land on a page that cannot exist. */
                // The to-follow, not the patient. Its own page has
                // existed since to-follows did and only the reference cell
                // reached it, so clicking the row you were reading took you
                // somewhere else, and the promise date, the stock position and
                // the settle button were behind a link the width of a word.
                to={`/to-follows/${o.id}`}
                prefetch={prefetchRoute}
                className={[o.overdue ? "row-flag" : "",
                            saving.has(o.id) ? "row-saving" : ""].filter(Boolean).join(" ")}
              >
                {pick.cell(o)}
                <td className="mono"><Link to={`/to-follows/${o.id}`}>{o.reference}</Link></td>
                <td>
                  {o.patient_id ? (
                    <EntityLink to={`/patients/${o.patient_id}`}>
                      <Person name={o.patient_name} />
                    </EntityLink>
                  ) : (
                    <span className="muted">Walk-in</span>
                  )}
                  {o.patient_phone && <div className="muted small">{o.patient_phone}</div>}
                </td>
                <td>
                  <EntityLink to={`/products/${o.product_id}`}>{o.product_name}</EntityLink>
                </td>
                <td className="num">{o.quantity_outstanding}</td>
                <td className="num">{o.quantity_on_hand}</td>
                <td>
                  {o.promised_for ? fmtDate(o.promised_for) : <span className="muted">No date</span>}
                  {o.overdue && <span className="badge warn">Overdue</span>}
                </td>
                <RowActions>
                  {/* The verb is constant and the quantity is a chip beside it.
                      Written as one sentence, "Hand over 2", the label changed
                      width on every row, so the column read as a ragged
                      paragraph and the number, which is the part being checked
                      against what is in your hand, was the least distinct thing
                      in it. */}
                  {o.status === "outstanding" && o.can_settle_now && (
                    <BusyButton className="btn primary sm" onClick={() => settle(o)}>
                      Give the rest
                      <span className="btn-count">{o.quantity_outstanding}</span>
                    </BusyButton>
                  )}
                  {o.status === "outstanding" && o.can_settle_partially && (
                    <BusyButton className="btn secondary sm" onClick={() => settle(o, o.quantity_on_hand)}>
                      Give what came in
                      {/* A part-settlement says what it is against what is owed,
                          which is the whole reason to offer it. */}
                      <span className="btn-count">
                        {o.quantity_on_hand}<i>of</i>{o.quantity_outstanding}
                      </span>
                    </BusyButton>
                  )}
                  {o.status === "outstanding" && (
                    <button className="btn ghost sm" onClick={() => setCancelling(o)}><X size={14} weight="bold" /> 
                      Cancel. Not coming
                    </button>
                  )}
                  {o.status !== "outstanding" && (
                    <span className="badge">{sentence(o.status)}</span>
                  )}
                </RowActions>
              </RowLink>
            ))}
            {!rows.length && tab !== "ready" && (
              <tr>
                <td colSpan={8} className="muted pad">
                  {sideUnknown
                    ? "This list could not be read, so it is not a statement "
                      + "that nobody is owed anything. Reload the page."
                    : tab === "settled"
                      ? "Nothing has been handed over yet. What is settled "
                        + "moves here as soon as the patient collects."
                      : "Nobody is waiting on medicine. A short supply at the "
                        + "counter puts a line here."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <Pagination meta={page.meta} onPage={page.setPage} />
      </div>
      {pick.bar}
      </Refreshable>

      {cancelling && (
        <div className="modal-backdrop" onClick={() => setCancelling(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setCancelling(null)} />
            <h2>Write off {cancelling.reference}</h2>
            <p className="muted">
              {cancelling.quantity_outstanding} × {cancelling.product_name} owed to{" "}
              {cancelling.patient_name || "a walk-in customer"}. Writing it off says the
              pharmacy no longer owes it. The patient got it elsewhere, or no longer
              needs it.
            </p>
            <label>
              Reason
              <input
                value={reason}
                autoFocus
                onChange={(e) => setReason(e.target.value)}
                placeholder="Patient sourced it elsewhere"
              />
            </label>
            <div className="modal-actions">
              <button className="btn ghost" onClick={() => setCancelling(null)}><Check size={14} weight="bold" /> 
                Keep it
              </button>
              <button className="btn danger" disabled={!reason.trim()} onClick={cancel}><PencilSimple size={14} weight="bold" /> 
                Write off
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
