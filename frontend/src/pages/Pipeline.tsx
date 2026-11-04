import { FormEvent, useEffect, useState } from "react";
import { useAsk } from "../components/Confirm";
import ModalClose from "../components/ModalClose";
import { useToast } from "../components/Toast";
import { useNavigate } from "react-router-dom";
import { api, fmtDate, money, currentCurrency, errorText  } from "../api";
import { Avatar } from "../components/record";
import { Company, Contact, CrmDashboard, Deal } from "../types";
import Select from "../components/Select";
import { useJitAdd } from "../hooks/useJitAdd";
import { Plus, XCircle } from "@phosphor-icons/react";
import { Block, Figure } from "../components/Skeleton";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";

/** Days since a date, used to flag deals going stale in a stage. */
function ageDays(iso: string) {
  return Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000));
}

const STAGES = [
  { key: "new", label: "New" },
  { key: "qualified", label: "Qualified" },
  { key: "proposal", label: "Proposal" },
  { key: "negotiation", label: "Negotiation" },
  { key: "won", label: "Won" },
  { key: "lost", label: "Lost" },
];

const EMPTY = {
  title: "", company_id: "" as string | number, contact_id: "" as string | number,
  value: 0, stage: "new", expected_close_date: "", source: "", notes: "",
};

export default function Pipeline() {
  const [deals, setDeals] = useState<Deal[]>([]);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [contacts, setContacts] = useState<Contact[]>([]);

  /* A DEAL IS USUALLY THE FIRST TIME EITHER OF THESE IS WRITTEN DOWN. The
     clinic rang this morning and is not on any list yet; naming it here beats
     filing the deal under "None", which is how a pipeline ends up full of
     opportunities nobody can ring. */
  const newCompany = useJitAdd<Company>({
    noun: "company",
    path: "/api/crm/companies",
    option: (c) => ({ value: String(c.id), label: c.name }),
    after: () => { api.get<Company[]>("/api/crm/companies")
      .then(setCompanies).catch(() => undefined); },
    fields: [
      { key: "name", label: "Name", required: true },
      { key: "phone", label: "Telephone", kind: "tel" },
    ],
  });
  const newContact = useJitAdd<Contact>({
    noun: "contact",
    path: "/api/crm/contacts",
    option: (c) => ({ value: String(c.id),
                      label: `${c.first_name} ${c.last_name}`.trim() }),
    after: () => { api.get<Contact[]>("/api/crm/contacts")
      .then(setContacts).catch(() => undefined); },
    /* The search box holds whatever was typed, which is usually the whole
       name, so it fills the first box and the surname is separated by hand.
       Splitting it here would guess wrong on every double-barrelled name in
       Zimbabwe, and a contact filed under the wrong surname is one nobody
       finds again. */
    fields: [
      { key: "first_name", label: "First name", required: true },
      { key: "last_name", label: "Surname" },
      { key: "phone", label: "Telephone", kind: "tel" },
    ],
  });
  const [stats, setStats] = useState<CrmDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [dragging, setDragging] = useState<number | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<any>({ ...EMPTY });
  const toast = useToast();
  const ask = useAsk();
  const navigate = useNavigate();

  function load() {
    api.get<Deal[]>("/api/crm/deals").then(setDeals)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    api.get<CrmDashboard>("/api/crm/dashboard")
      .then(setStats)
      // The board below still loads, and it is the real answer. The figures
      // above it simply were not there, which looked like a quiet month.
      .catch(() => setStats(null));
  }

  useEffect(() => {
    load();
    api.get<Company[]>("/api/crm/companies")
      .then(setCompanies).catch(() => setCompanies([]));
    api.get<Contact[]>("/api/crm/contacts")
      .then(setContacts).catch(() => setContacts([]));
  }, []);

  async function moveDeal(dealId: number, stage: string) {
    const deal = deals.find((d) => d.id === dealId);
    if (!deal || deal.stage === stage) return;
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
    // optimistic
    setDeals((ds) => ds.map((d) => (d.id === dealId ? { ...d, stage } : d)));
    try {
      await api.post(`/api/crm/deals/${dealId}/stage`, { stage, lost_reason });
      load();
    } catch (e: any) {
      toast.error(errorText(e));
      load();
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setShowForm(false);
      await api.post("/api/crm/deals", {
        ...form,
        value: Number(form.value) || 0,
        company_id: form.company_id === "" ? null : Number(form.company_id),
        contact_id: form.contact_id === "" ? null : Number(form.contact_id),
        expected_close_date: form.expected_close_date || null,
      });
      setForm({ ...EMPTY });
      load();
    } catch (err: any) { toast.error(errorText(err)); }
  }

  const set = (k: string) => (e: any) => setForm({ ...form, [k]: e.target.value });
  const byStage = (s: string) => deals.filter((d) => d.stage === s);
  const grandTotal = deals.reduce((s, d) => s + d.value, 0);
  /* Whether the board is showing an answer or waiting for one. A stage total
     of nought is a fact about the pipeline once the deals are in hand and a
     guess before that, and the two must not look alike. */
  const arrived = !loading;

  return (
    <>
      <PageHead
        title="Opportunities"
        hint="Supply contracts, wellness programmes and corporate opportunities. Drag cards to move a deal"
        count={<><Figure ready={!!stats} w="3ch">{stats && stats.open_deals}</Figure>{" "}open</>}
        // The forecast, in the spreadsheet it is actually argued over.
        take={<ExportButton dataset="deals" />}
        primary={
          <button className="btn primary" onClick={() => setShowForm(true)}><Plus size={14} weight="bold" /> 
            New deal
          </button>
        }
      />

      {/* SCOPED LOADING.
       *
       * The four tiles waited behind `stats &&`, so opening this page showed
       * no "Open pipeline", no "Weighted forecast" and no "Win rate" until the
       * dashboard call came back, and then dropped a 96px row of cards on top
       * of the board somebody had already started reading. Those four labels
       * and three of the four hints are written here and never change.
       *
       * They are drawn at once and only the money, the counts and the rate
       * pulse. The `catch` on the dashboard sets `stats` back to null, so a
       * failed read leaves the labels standing with nothing claimed under
       * them, which is the truthful reading of it. */}
      <div className="grid cols-4">
        <div className="card stat hero">
          <div className="label">Open pipeline</div>
          <div className="value">
            <Figure ready={!!stats} w="9ch">{stats && money(stats.pipeline_value)}</Figure>
          </div>
          <div className="hint">
            <Figure ready={!!stats} w="3ch">{stats?.open_deals}</Figure> open deals
          </div>
        </div>
        <div className="card stat">
          <div className="label">Weighted forecast</div>
          <div className="value">
            <Figure ready={!!stats} w="9ch">{stats && money(stats.weighted_value)}</Figure>
          </div>
          <div className="hint">by stage probability</div>
        </div>
        <div className="card stat">
          <div className="label">Won</div>
          <div className="value">
            <Figure ready={!!stats} w="9ch">{stats && money(stats.won_value)}</Figure>
          </div>
          <div className="hint">
            <Figure ready={!!stats} w="3ch">{stats?.won_count}</Figure> deals
          </div>
        </div>
        <div className="card stat">
          <div className="label">Win rate</div>
          <div className="value">
            <Figure ready={!!stats} w="4ch">{stats && `${stats.win_rate}%`}</Figure>
          </div>
          <div className="hint">of closed deals</div>
        </div>
      </div>

      {/* A board of empty columns is what an opportunity pipeline with no deals
          looks like, so while it loads the columns carry ghosts rather than
          nothing. Otherwise the page says "no pipeline" for as long as the
          request takes.

          There is one board now rather than two. The ghost board used to be a
          separate copy of the columns, which meant the stage names were the
          only thing it could show and the count, the stage total and the share
          bar all appeared from nowhere when the deals landed. The real board
          is always the board; the deals are what pulse, and "Drop deals here"
          waits until the pipeline has actually been counted. */}
      <div className="kanban">
        {STAGES.map((stage) => {
          const items = byStage(stage.key);
          const total = items.reduce((s, d) => s + d.value, 0);
          return (
            <div
              key={stage.key}
              className={`kanban-col${hover === stage.key ? " over" : ""}`}
              onDragOver={(e) => { e.preventDefault(); setHover(stage.key); }}
              onDragLeave={() => setHover(null)}
              onDrop={(e) => {
                e.preventDefault();
                setHover(null);
                if (dragging !== null) moveDeal(dragging, stage.key);
                setDragging(null);
              }}
            >
              <div className="kanban-head">
                <span>{stage.label}</span>
                <span className="badge muted">
                  <Figure ready={arrived} w="2ch">{items.length}</Figure>
                </span>
              </div>
              <div className="kanban-total">
                <Figure ready={arrived} w="8ch">{money(total)}</Figure>
              </div>
              <div className="kanban-share">
                <div style={{ width: `${arrived && grandTotal ? (total / grandTotal) * 100 : 0}%` }} />
              </div>
              {!arrived && (
                <>
                  <Block w="100%" h={64} round="md" />
                  <Block w="100%" h={64} round="md" />
                </>
              )}
              {items.map((d) => {
                const age = ageDays(d.created_at);
                const stale = age > 30 && !["won", "lost"].includes(d.stage);
                return (
                  <div
                    key={d.id}
                    className={`deal-card${stale ? " stale" : ""}`}
                    draggable
                    onDragStart={() => setDragging(d.id)}
                    onDragEnd={() => { setDragging(null); setHover(null); }}
                    onDoubleClick={() => navigate(`/deals/${d.id}`)}
                    title="Double-click to open the opportunity"
                  >
                    <b>{d.title}</b>
                    <div className="deal-value">{money(d.value)}</div>
                    <div className="muted" style={{ fontSize: 11.5 }}>
                      {d.company?.name ?? (d.contact ? `${d.contact.first_name} ${d.contact.last_name}` : "none")}
                    </div>
                    <div className="deal-prob">
                      <div style={{ width: `${d.probability}%` }} />
                    </div>
                    <div className="deal-meta">
                      <span>{d.probability}% · {age}d old</span>
                      <span>{d.expected_close_date ? fmtDate(d.expected_close_date) : "No date"}</span>
                    </div>
                    <div className="deal-foot">
                      {d.owner
                        ? <Avatar first={d.owner.full_name.split(" ")[0]} last={d.owner.full_name.split(" ").slice(-1)[0]}
                            size={22} label={d.owner.full_name} />
                        : <span className="badge muted">Unassigned</span>}
                      {stale && <span className="badge warn">Stale</span>}
                    </div>
                    {d.lost_reason && <div className="muted lost-reason" style={{ fontSize: 11 }}><XCircle size={11} weight="fill" /> {d.lost_reason}</div>}
                  </div>
                );
              })}
              {arrived && items.length === 0 && (
                <div className="muted" style={{ fontSize: 12, padding: "10px 2px" }}>
                  Drop deals here
                </div>
              )}
            </div>
          );
        })}
      </div>

      {showForm && (
        <div className="modal-backdrop" onClick={() => setShowForm(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setShowForm(false)} />
            <h2>New Deal</h2>
            <form onSubmit={save}>
              <div className="field"><label>Title</label>
                <input required value={form.title} onChange={set("title")}
                  placeholder="e.g. Sunrise, monthly blister-pack supply" /></div>
              <div className="form-row">
                <div className="field">
                  <label>Company</label>
                  <Select
                    value={String(form.company_id ?? "")}
                    onChange={(__value) => set("company_id")({ target: { value: __value } } as any)}
                    searchable
                    onCreate={newCompany.onCreate}
                    createLabel={newCompany.label}
                    options={newCompany.with([
                      { value: "", label: "None" },
                      ...companies.map((c) => ({ value: String(c.id), label: c.name })),
                    ])}
                  />
                </div>
                <div className="field">
                  <label>Contact</label>
                  <Select
                    value={String(form.contact_id ?? "")}
                    onChange={(__value) => set("contact_id")({ target: { value: __value } } as any)}
                    searchable
                    onCreate={newContact.onCreate}
                    createLabel={newContact.label}
                    options={newContact.with([
                      { value: "", label: "None" },
                      ...contacts.map((c) => ({ value: String(c.id),
                        label: `${c.first_name} ${c.last_name}` })),
                    ])}
                  />
                </div>
              </div>
              <div className="form-row">
                <div className="field"><label>Value ({currentCurrency().symbol})</label>
                  <input type="number" step="0.01" value={form.value} onChange={set("value")} /></div>
                <div className="field">
                  <label>Stage</label>
                  <Select
                    value={String(form.stage ?? "")}
                    onChange={(__value) => set("stage")({ target: { value: __value } } as any)}
                    options={[...STAGES.filter((s) => s.key !== "won" && s.key !== "lost").map((s) => ({ value: String(s.key), label: s.label }))]}
                  />
                </div>
                <div className="field"><label>Expected close</label>
                  <input type="date" value={form.expected_close_date} onChange={set("expected_close_date")} /></div>
              </div>
              <div className="field"><label>Source</label>
                <input value={form.source} onChange={set("source")} placeholder="referral, tender, website…" /></div>
              <div className="field"><label>Notes</label>
                <textarea rows={3} value={form.notes} onChange={set("notes")} /></div>
              <div className="modal-actions">
                <button type="button" className="secondary" onClick={() => setShowForm(false)}>Cancel</button>
                <button type="submit">Create deal</button>
              </div>
            </form>
          </div>
        </div>
      )}
      {newCompany.modal}
      {newContact.modal}
    </>
  );
}
