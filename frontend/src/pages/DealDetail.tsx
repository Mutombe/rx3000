import { FormEvent, useEffect, useState } from "react";
import { useAsk } from "../components/Confirm";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "../components/ModalClose";
import { printView } from "../printView";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import RecordPage from "../components/RecordPage";
import { EntityLink } from "../components/Filters";
import { Link, useParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, money, errorText  } from "../api";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import { Highlights, Path } from "../components/record";
import { Deal, Product, Quote, TimelineEntry } from "../types";
import IconButton from "../components/IconButton";
import Select from "../components/Select";
import { ArrowLeft, CalendarBlank, Check, CheckSquare, PencilSimpleLine, PhoneCall, Printer, X } from "@phosphor-icons/react";
import BusyButton from "../components/BusyButton";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import DateField from "../components/DateField";
import { fullName } from "../formulation";

type Tab = "lines" | "quotes" | "activity";

/** The forward path; "lost" is an exit, not a step, so it sits outside the chevrons. */
const PATH_STAGES = [
  { key: "new", label: "New" },
  { key: "qualified", label: "Qualified" },
  { key: "proposal", label: "Proposal" },
  { key: "negotiation", label: "Negotiation" },
  { key: "won", label: "Closed won" },
];

export default function DealDetail() {
  const { id } = useParams();
  const [deal, setDeal] = useState<Deal | null>(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({
    title: "", value: "", expected_close_date: "", probability: "", owner_id: "",
  });
  /** Who a deal can belong to. The roster rather than the admin user list:
   *  naming an owner is an ordinary question and does not need an
   *  administrator to answer it. */
  const [staff, setStaff] = useState<{ id: number; full_name: string }[]>([]);
  /* Nothing, not an empty list. "No quotes issued yet" and "No activity yet"
   * are both findings about an opportunity somebody is being chased on, and
   * an empty array said them before either request had come back. The two
   * flags beside them carry the third answer: the read failed, which is not
   * the same as there being none. */
  const [quotes, setQuotes] = useState<Quote[] | null>(null);
  const [quotesLost, setQuotesLost] = useState(false);
  const [timeline, setTimeline] = useState<TimelineEntry[] | null>(null);
  const [timelineLost, setTimelineLost] = useState(false);
  const [products, setProducts] = useState<Product[]>([]);
  const [productQ, setProductQ] = useState("");
  const [line, setLine] = useState({ product_id: 0, description: "", quantity: 1, unit_price: 0, discount_percent: 0 });
  const [note, setNote] = useState("");
  const [taskSubject, setTaskSubject] = useState("");
  const [taskDue, setTaskDue] = useState("");
  const toast = useToast();
  const run = useOptimistic();

  useEffect(() => {
    api.get<{ id: number; full_name: string }[]>("/api/auth/roster")
      .then(setStaff)
      // Deliberately silent: the picker falls back to nobody, which is what it
      // shows for an unowned deal anyway, and a toast about a staff list is
      // noise on a screen somebody opened to read about a deal.
      .catch(() => setStaff([]));
  }, []);
  const ask = useAsk();

  const TABS: TabDef<Tab>[] = [
    { key: "lines", label: "Line items", count: deal?.items.length ?? null },
    { key: "quotes", label: "Quotations", count: quotes?.length ?? null },
    { key: "activity", label: "Activity", count: timeline?.length ?? null },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "lines");

  function load() {
    api.get<Deal>(`/api/crm/deals/${id}`).then(setDeal).catch((e) => toast.error(errorText(e)));
    api.get<Quote[]>(`/api/crm/deals/${id}/quotes`)
      .then((q) => { setQuotes(q); setQuotesLost(false); })
      .catch(() => { setQuotesLost(true); toast.error(
        "The quotations on this opportunity could not be read, so none are "
        + "shown. That is not the same as none existing."); });
    api.get<TimelineEntry[]>(`/api/crm/timeline?deal_id=${id}`)
      .then((t) => { setTimeline(t); setTimelineLost(false); })
      .catch(() => { setTimelineLost(true); toast.error(
        "The history of this opportunity could not be read. An empty "
        + "timeline here does not mean nothing has happened."); });
  }
  useEffect(load, [id]);

  useEffect(() => {
    if (productQ.length < 2) { setProducts([]); return; }
    api.get<Product[]>(`/api/products?q=${encodeURIComponent(productQ)}&limit=8`)
      .then(setProducts).catch(() => setProducts([]));
  }, [productQ]);

  async function addLine(e: FormEvent) {
    e.preventDefault();
    try {
      const updated = await api.post<Deal>(`/api/crm/deals/${id}/items`, {
        product_id: line.product_id || null, description: line.description,
        quantity: Number(line.quantity) || 1, unit_price: Number(line.unit_price) || 0,
        discount_percent: Number(line.discount_percent) || 0,
      });
      setDeal(updated);
      setLine({ product_id: 0, description: "", quantity: 1, unit_price: 0, discount_percent: 0 });
      setProductQ("");
    } catch (err: any) { toast.error(errorText(err)); }
  }

  async function removeLine(itemId: number) {
    try { setDeal(await api.delete<Deal>(`/api/crm/deals/${id}/items/${itemId}`)); }
    catch (e: any) { toast.error(errorText(e)); }
  }

  /** Write the corrected facts back.
   *
   *  A whole-object PUT, which is what the endpoint takes, so everything the
   *  form does not show has to be carried through untouched — the account,
   *  the contact, the source, the stage. Sending a partial body here would
   *  silently clear four fields nobody was editing.
   */
  async function saveDeal() {
    if (!deal) return;
    run({
      shut: () => setEditing(false),
      // The form is this page's state rather than the dialog's, so putting
      // the dialog back puts every typed value back with it.
      restore: () => setEditing(true),
      failed: "That could not be saved.",
      work: async () => {
      const updated = await api.put<Deal>(`/api/crm/deals/${deal.id}`, {
        title: form.title.trim() || deal.title,
        value: Number(form.value) || 0,
        probability: Number(form.probability) || 0,
        expected_close_date: form.expected_close_date || null,
        owner_id: form.owner_id ? Number(form.owner_id) : null,
        // Carried, not edited. The endpoint replaces the record.
        company_id: deal.company_id,
        contact_id: deal.contact_id,
        stage: deal.stage,
        source: deal.source,
        notes: deal.notes,
      });
      setDeal(updated);
      toast.ok(`${updated.title} saved.`);
      },
    });
  }

  async function moveStage(stage: string) {
    let lost_reason = "";
    if (stage === "lost") {
    // Required. A lost deal with no reason is a loss nobody learns from,
    // and `window.prompt` took Cancel and an empty box as the same answer.
    const answer = await ask({
      title: "Why was this deal lost?",
      body: "Recorded against the deal, and read back in the pipeline "
          + "report as the pattern in what the business does not win.",
      field: "Reason",
      placeholder: "Price, chose a competitor, no longer trading",
      required: true,
      confirmLabel: "Mark it lost",
      destructive: true,
    });
    if (!answer.ok) return;
    lost_reason = answer.value;
    }
    try {
      await api.post(`/api/crm/deals/${id}/stage`, { stage, lost_reason });
      load();
    } catch (e: any) { toast.error(errorText(e)); }
  }

  async function createQuote() {
    try {
      await api.post(`/api/crm/deals/${id}/quotes`, { valid_days: 30 });
      load();
    } catch (e: any) { toast.error(errorText(e)); }
  }

  async function setQuoteStatus(quote: Quote, status: string) {
    try {
      await api.post(`/api/crm/quotes/${quote.id}/status?status=${status}`);
      load();
    } catch (e: any) { toast.error(errorText(e)); }
  }

  async function addNote(e: FormEvent) {
    e.preventDefault();
    if (!note.trim()) return;
    await api.post("/api/crm/activities", {
      activity_type: "note", subject: note, deal_id: Number(id),
      company_id: deal?.company_id ?? null, contact_id: deal?.contact_id ?? null,
    });
    setNote(""); load();
  }

  async function addTask(e: FormEvent) {
    e.preventDefault();
    if (!taskSubject.trim()) return;
    await api.post("/api/crm/activities", {
      activity_type: "task", subject: taskSubject,
      due_at: taskDue ? `${taskDue}T09:00:00` : null, deal_id: Number(id),
      company_id: deal?.company_id ?? null, contact_id: deal?.contact_id ?? null,
    });
    setTaskSubject(""); setTaskDue(""); load();
  }

  function printQuote(quote: Quote) {
    if (!deal) return;
    const rows = deal.items.map((i) =>
      `<tr><td>${i.description}</td><td class="r">${i.quantity}</td><td class="r">${money(i.unit_price)}</td>` +
      `<td class="r">${i.discount_percent ? i.discount_percent + "%" : "none"}</td><td class="r">${money(i.line_total)}</td></tr>`).join("");
    // A window where one is allowed, a hidden frame where it is not. The
    // desktop shell refuses windows, and this used to give up silently.
    printView(`<!doctype html><html><head><title>${quote.quote_number}</title><style>
      body{font-family:Arial,Helvetica,sans-serif;padding:36px;color:#111}
      h1{margin:0 0 4px;font-size:22px} .muted{color:#666;font-size:12px}
      table{width:100%;border-collapse:collapse;margin-top:22px;font-size:13px}
      th{text-align:left;border-bottom:2px solid #111;padding:7px 6px;font-size:11px;text-transform:uppercase}
      td{padding:7px 6px;border-bottom:1px solid #ddd} .r{text-align:right}
      .totals{margin-top:18px;margin-left:auto;width:280px} .totals td{border:none;padding:4px 6px}
      .grand{font-weight:bold;font-size:16px;border-top:2px solid #111}
      .terms{margin-top:26px;font-size:12px;color:#444}</style></head><body>
      <h1>Quotation ${quote.quote_number}</h1>
      <div class="muted">Version ${quote.version} · Issued ${fmtDate(quote.created_at)}${quote.valid_until ? ` · Valid until ${fmtDate(quote.valid_until)}` : ""}</div>
      <div class="muted" style="margin-top:10px">
        <b>${deal.company?.name ?? ""}</b>${deal.contact ? `<br>Attention: ${deal.contact.first_name} ${deal.contact.last_name}` : ""}
      </div>
      <div style="margin-top:16px"><b>Re: ${deal.title}</b></div>
      <table><thead><tr><th>Description</th><th class="r">Qty</th><th class="r">Unit</th><th class="r">Disc.</th><th class="r">Total</th></tr></thead>
      <tbody>${rows}</tbody></table>
      <table class="totals">
        <tr><td>Subtotal (excl. VAT)</td><td class="r">${money(quote.subtotal)}</td></tr>
        <tr><td>VAT</td><td class="r">${money(quote.vat_amount)}</td></tr>
        <tr class="grand"><td>Total</td><td class="r">${money(quote.total)}</td></tr>
      </table>
      <div class="terms">${quote.terms}</div></body></html>`,
      { reader: true, width: 800, height: 900 });
  }

  /* A `DetailSkeleton` used to stand here and take the opportunity away while
   * it loaded. What went with it was the trail, the word Opportunity, the
   * Account, Contact and Owner labels, the five chevrons from New to Closed
   * won, the five figure labels, the three tab names, the Line items and
   * Quotations headings, the two activity forms and the column heads of both
   * tables. Every one of those is written below and is the same on every
   * opportunity in the pipeline, so the frame is drawn at once and only the
   * deal's own figures pulse. */

  return (
    <RecordPage
      loading={!deal}
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Pipeline", to: "/pipeline" },
              { label: deal ? deal.title : "Opening the opportunity" }]}
      eyebrow="Opportunity"
      title={deal ? deal.title : null}
      /* A DEAL COULD BE DRAGGED AND NEVER CORRECTED.
       *
       * `PUT /api/crm/deals/{id}` has existed since deals were written and had
       * no caller anywhere: not the board, not the reports, not this page. So
       * a deal captured at the wrong value, or with the wrong person on it,
       * stayed that way for its whole life, and the only thing anybody could
       * change about it was which column it sat in.
       *
       * The close date is the one that costs something. Revenue Intelligence
       * says, in so many words, "a forecast is built from deals with an
       * expected close date. Give the open ones a date and they will appear
       * here" — and nothing in the product could give one. The forecast was
       * quietly missing every deal somebody had captured in a hurry.
       */
      actions={
        <button className="btn secondary" disabled={!deal} onClick={() => {
          if (!deal) return;
          setForm({
            title: deal.title, value: String(deal.value),
            expected_close_date: deal.expected_close_date ?? "",
            probability: String(deal.probability),
            owner_id: deal.owner_id ? String(deal.owner_id) : "",
          });
          setEditing(true);
        }}>
          <PencilSimpleLine size={15} /> Correct it
        </button>
      }
      /* The Contact label stays up while the deal is on its way. Whether this
         opportunity names a person is an answer; that an opportunity is the
         sort of thing that can name one is not. */
      meta={[
        { label: "Account",
          value: !deal ? ""
            : deal.company
            ? <EntityLink to={`/accounts/${deal.company.id}`}>
                {deal.company.name}
              </EntityLink>
            : <span className="muted">None</span> },
        ...(!deal || deal.contact
          ? [{ label: "Contact",
               value: deal?.contact
                 ? `${deal.contact.first_name} ${deal.contact.last_name}` : "" }]
          : []),
        // Who is chasing this. The roster is already loaded on this page for
        // the full edit form, so naming an owner here costs nothing and saves
        // the trip that form exists for.
        { label: "Owner",
          value: !deal ? ""
            : deal.owner?.full_name
              ?? <span className="muted">Unassigned</span>,
          edit: deal && {
            label: "Owner", kind: "select" as const,
            current: deal.owner?.id ? String(deal.owner.id) : "",
            options: [
              { value: "", label: "Unassigned",
                hint: "Nobody is chasing it yet" },
              ...staff.map((s) => ({ value: String(s.id), label: s.full_name })),
            ],
            save: async (v: string) => {
              // `/api/crm/deals/...`, the same route `saveDeal` above
              // uses. Written without the prefix here, so changing a deal's
              // owner from the header 404d and nobody was assigned anything.
              const saved = await api.put<Deal>(`/api/crm/deals/${deal.id}`,
                { ...deal, owner_id: v === "" ? null : Number(v) });
              setDeal(saved);
            },
          } || undefined },
      ]}
    >

      {editing && deal && (
        <div className="modal-backdrop" onClick={() => setEditing(false)}>
          <form className="modal" onClick={(e) => e.stopPropagation()}
                onSubmit={saveDeal}>
            <ModalClose onClose={() => setEditing(false)} />
            <h2>Correct {deal.title}
              <InfoHint>
                Moving it between stages is on the board. This is for the
                facts: what it is worth, when it is expected, and whose it is.
              </InfoHint>
            </h2>
            <label className="field">
              What it is called
              <input value={form.title} required maxLength={160}
                     onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </label>
            <div className="form-row">
              <label className="field">
                What it is worth
                <input value={form.value} inputMode="decimal"
                       onChange={(e) => setForm({ ...form, value: e.target.value })} />
              </label>
              <label className="field">
                Expected close
                <DateField value={form.expected_close_date}
                       onChange={(e) => setForm({
                         ...form, expected_close_date: e.target.value })} />
                <span className="field-hint">
                  The forecast is built from this. A deal with no date is not
                  in it at all.
                </span>
              </label>
              <label className="field">
                Likelihood
                <input value={form.probability} inputMode="numeric"
                       onChange={(e) => setForm({
                         ...form, probability: e.target.value })} />
                <span className="field-hint">Per cent. What the weighted figure uses.</span>
              </label>
            </div>
            <label className="field">
              Whose it is
              <Select value={form.owner_id} onChange={(v) => setForm({ ...form, owner_id: v })}
                      placeholder="Nobody yet"
                      options={staff.map((u) => ({
                        value: String(u.id), label: u.full_name }))} />
              <span className="field-hint">
                An unowned deal is one nobody chases.
              </span>
            </label>
            <div className="modal-actions">
              <BusyButton className="btn primary" onClick={saveDeal}
                          busyLabel="Saving…"><Check size={14} weight="bold" /> Save it</BusyButton>
            </div>
          </form>
        </div>
      )}

      <div className="card record-hero">
        {/* New through to Closed won is the shape of every opportunity, not a
            fact about this one, so the chevrons are there from the first frame
            with nothing lit yet. */}
        <Path stages={PATH_STAGES} current={deal?.stage ?? ""} lostKey="lost"
              onPick={deal ? moveStage : undefined} />
        {/* The quote count comes from its own request, so that tile waits on
            the quotes and the other four wait on the deal. */}
        <Highlights items={[
          { label: "Deal value",
            value: <Figure ready={!!deal} w="9ch">{deal && money(deal.value)}</Figure>,
            hint: deal ? `${deal.items.length} line item(s)` : undefined },
          { label: "Weighted",
            value: <Figure ready={!!deal} w="9ch">
              {deal && money(deal.value * deal.probability / 100)}</Figure>,
            hint: deal ? `${deal.probability}% probability` : undefined },
          { label: "Expected close",
            value: <Figure ready={!!deal} w="11ch">
              {deal && (deal.expected_close_date ? fmtDate(deal.expected_close_date) : "Not set")}</Figure>,
            hint: !deal ? undefined : deal.source ? `source: ${deal.source}` : "No source" },
          { label: "Quotes",
            value: <Figure ready={!!quotes} w="3ch">{quotes && String(quotes.length)}</Figure>,
            hint: quotes ? quotes[0]?.status ?? "None issued" : undefined },
          { label: "Stage",
            value: <Figure ready={!!deal} w="11ch">{deal?.stage}</Figure>,
            hint: deal ? deal.lost_reason || "none" : undefined },
        ]} />
        {deal && deal.stage !== "lost" && (
          <div className="record-exit">
            <BusyButton className="secondary small" onClick={() => moveStage("lost")}>Mark closed lost</BusyButton>
            <span className="muted">Closing lost asks for a reason and logs it to the timeline</span>
          </div>
        )}
      </div>

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "lines" && (
          <div className="card">
            <h3>Line items</h3>
            <table>
              <thead><tr><Th>Description</Th><Th className="num">Qty</Th><Th className="num">Unit</Th><Th className="num">Disc.</Th><Th className="num">Total</Th><th className="actions" /></tr></thead>
              {!deal ? <GhostRows cols={6} rows={3} /> : (
              <tbody>
                {deal.items.map((i) => (
                  <tr key={i.id}>
                    <td>{i.description}</td>
                    <td className="num">{i.quantity}</td>
                    <td className="num">{money(i.unit_price)}</td>
                    <td className="num">{i.discount_percent ? `${i.discount_percent}%` : "none"}</td>
                    <td className="num"><b>{money(i.line_total)}</b></td>
                    <td className="actions"><IconButton action="remove" danger title="Remove this line" onClick={() => removeLine(i.id)} /></td>
                  </tr>
                ))}
              </tbody>
              )}
            </table>
            {deal?.items.length === 0 && <div className="empty">No line items. The deal value is entered manually</div>}

            <form onSubmit={addLine} className="set-off">
              <div className="field">
                <label>Add a product</label>
                <input type="search" placeholder="Search products…" value={productQ}
                  onChange={(e) => setProductQ(e.target.value)} />
                {products.map((p) => (
                  <div key={p.id} className="product-pick" onClick={() => {
                    setLine({ ...line, product_id: p.id, description: fullName(p), unit_price: p.unit_price });
                    setProductQ(""); setProducts([]);
                  }}>
                    <span>{p.name} {p.strength}</span>
                    <span className="muted">{money(p.unit_price)}</span>
                  </div>
                ))}
              </div>
              <div className="form-row">
                <div className="field"><label>Description</label>
                  <input value={line.description} onChange={(e) => setLine({ ...line, description: e.target.value })} /></div>
                <div className="field" style={{ maxWidth: 90 }}><label>Qty</label>
                  <input type="number" min={1} value={line.quantity}
                    onChange={(e) => setLine({ ...line, quantity: Number(e.target.value) })} /></div>
                <div className="field" style={{ maxWidth: 120 }}><label>Unit price</label>
                  <input type="number" step="0.01" value={line.unit_price}
                    onChange={(e) => setLine({ ...line, unit_price: Number(e.target.value) })} /></div>
                <div className="field" style={{ maxWidth: 100 }}><label>Disc. %</label>
                  <input type="number" min={0} max={100} value={line.discount_percent}
                    onChange={(e) => setLine({ ...line, discount_percent: Number(e.target.value) })} /></div>
              </div>
              <button type="submit" disabled={!line.description}>Add line</button>
            </form>
          </div>
      )}

      {tab === "quotes" && (
          <div className="card">
            <h3>Quotations</h3>
            <div className="toolbar">
              <button onClick={createQuote}
                      disabled={!deal || !quotes || deal.items.length === 0}>
                + Generate quote v{(quotes?.length ?? 0) + 1}
              </button>
              {deal?.items.length === 0 && <span className="muted">Add line items first</span>}
            </div>
            <table>
              <thead><tr><Th>Quote</Th><Th>Version</Th><Th className="num">Total</Th><Th>Valid until</Th><Th>Status</Th><th className="actions" /></tr></thead>
              {!quotes ? (quotesLost ? null : <GhostRows cols={6} rows={3} />) : (
              <tbody>
                {quotes.map((qt) => (
                  <tr key={qt.id}>
                    <td className="mono">{qt.quote_number}</td>
                    <td>v{qt.version}</td>
                    <td className="num">{money(qt.total)}</td>
                    <td className="muted">{fmtDate(qt.valid_until)}</td>
                    <td>
                      <span className={`badge ${qt.status === "accepted" ? "ok"
                        : qt.status === "declined" || qt.status === "expired" ? "danger"
                        : qt.status === "sent" ? "warn" : "muted"}`}>{qt.status}</span>
                    </td>
                    <td className="actions">
                      <button className="ghost small" onClick={() => printQuote(qt)}
                              aria-label="Print this quote"
                              title="Print this quote">
                        <Printer size={14} weight="bold" />
                      </button>
                      {qt.status === "draft" && <BusyButton className="ghost small" onClick={() => setQuoteStatus(qt, "sent")}>Send</BusyButton>}
                      {qt.status === "sent" && (
                        <>
                          <BusyButton className="ghost small" onClick={() => setQuoteStatus(qt, "accepted")}>Accept</BusyButton>
                          <BusyButton className="ghost small" onClick={() => setQuoteStatus(qt, "declined")}>Decline</BusyButton>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              )}
            </table>
            {quotesLost ? (
              <div className="empty">
                The quotations could not be read. That is not the same as none
                having been issued.
              </div>
            ) : quotes?.length === 0 && (
              <div className="empty">No quotes issued yet</div>
            )}
          </div>
      )}

      {tab === "activity" && (
        <>
          <div className="card">
            <h3>Log activity</h3>
            <form onSubmit={addNote} className="set-below">
              <div className="field"><label>Note</label>
                <input value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder="e.g. Called the finance manager, budget confirmed" /></div>
              <button className="secondary small" type="submit">Add note</button>
            </form>
            <form onSubmit={addTask}>
              <div className="form-row">
                <div className="field"><label>Task</label>
                  <input value={taskSubject} onChange={(e) => setTaskSubject(e.target.value)}
                    placeholder="e.g. Send revised pricing" /></div>
                <div className="field" style={{ maxWidth: 170 }}><label>Due</label>
                  <DateField value={taskDue} onChange={(e) => setTaskDue(e.target.value)} /></div>
              </div>
              <button className="secondary small" type="submit">Add task</button>
            </form>
          </div>

          <div className="card">
            <h3>Timeline</h3>
            <table>
              {!timeline ? (timelineLost ? null : <GhostRows cols={2} rows={3} widths={["30%", "80%"]} />) : (
              <tbody>
                {timeline.map((t) => (
                  <tr key={t.id}>
                    <td style={{ width: 30 }}>
                      {t.type === "task" ? <CheckSquare size={14} />
                      : t.type === "call" ? <PhoneCall size={14} />
                      : t.type === "meeting" ? <CalendarBlank size={14} />
                      : <PencilSimpleLine size={14} />}
                    </td>
                    <td>
                      <b>{t.subject}</b>
                      {t.body && <div className="muted small">{t.body}</div>}
                      <div className="muted small">
                        {t.owner ?? "system"} · {fmtDateTime(t.created_at)}
                        {t.due_at && !t.completed_at && ` · due ${fmtDate(t.due_at)}`}
                        {t.completed_at && " · done"}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
              )}
            </table>
            {timelineLost ? (
              <div className="empty">
                The history could not be read, so nothing is shown. It is not a
                statement that nothing has happened.
              </div>
            ) : timeline?.length === 0 && (
              <div className="empty">No activity yet</div>
            )}
          </div>
        </>
      )}
    </RecordPage>
  );
}
