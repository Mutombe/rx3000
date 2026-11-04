import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useToast } from "../components/Toast";
import ModalClose from "../components/ModalClose";
import { api, fmtDateTime, errorText  } from "../api";
import { usePatientSearch } from "../hooks/usePatientSearch";
import DraftEditor from "../components/DraftEditor";
import DataTable, { Column, Truncate } from "../components/DataTable";
import { applyFilters, emptyFilters, EntityLink, FilterBar, FilterState } from "../components/Filters";
import { HelpdeskStats, Patient, Ticket, User } from "../types";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import { useJitAdd } from "../hooks/useJitAdd";
import IconButton from "../components/IconButton";
import ClaudeIcon from "../components/ClaudeIcon";
import AiPhase from "../components/AiPhase";
import { useAiDraft } from "../hooks/useAiStream";
import { TabStrip } from "../components/PageTabs";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import { Figure } from "../components/Skeleton";
import { useRowWork } from "../hooks/useRowWork";
import BusyButton from "../components/BusyButton";
import { Plus } from "@phosphor-icons/react";

const CATEGORIES = [
  ["query", "General query"], ["complaint", "Complaint"], ["refund", "Refund"],
  ["script_issue", "Script issue"], ["delivery", "Delivery"], ["stock", "Stock"], ["other", "Other"],
];
const PRIORITIES = [["low", "Low"], ["normal", "Normal"], ["high", "High"], ["urgent", "Urgent"]];

function slaBadge(t: Ticket) {
  if (t.status === "resolved" || t.status === "closed") return <span className="badge ok">Resolved</span>;
  if (!t.due_at) return null;
  const mins = Math.round((new Date(t.due_at).getTime() - Date.now()) / 60000);
  if (mins < 0) return <span className="badge danger">SLA breached</span>;
  if (mins < 120) return <span className="badge warn">due in {mins}m</span>;
  return <span className="badge ok">{Math.round(mins / 60)}h left</span>;
}

export default function HelpDesk() {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState<HelpdeskStats | null>(null);
  const [statsUnknown, setStatsUnknown] = useState(false);
  const [users, setUsers] = useState<User[]>([]);
  const [filter, setFilter] = useState("open");
  const [filters, setFilters] = useState<FilterState>(emptyFilters);

  const shownTickets = useMemo(() => applyFilters(tickets, filters, {
    search: (t) => [t.subject, t.ticket_number, t.patient?.first_name, t.patient?.last_name,
                    t.contact?.first_name, t.contact?.last_name, t.company?.name],
    date: (t) => t.created_at,
    dims: { category: (t) => t.category, priority: (t) => t.priority },
  }), [tickets, filters]);

  const caseCols: Column<Ticket>[] = [
    { key: "subject", header: "Case", sortable: true, value: (t) => t.subject,
      render: (t) => (
        <>
          <EntityLink to={`/cases/${t.id}`}><Truncate text={t.subject} at={54} /></EntityLink>
          <div className="muted mono" style={{ fontSize: 11 }}>
            {t.ticket_number} · {t.channel.replace("_", " ")}
          </div>
        </>
      ) },
    { key: "customer", header: "Customer", sortable: true,
      value: (t) => t.patient ? `${t.patient.last_name}` : t.contact ? `${t.contact.last_name}` : t.company?.name ?? "",
      render: (t) => (
        t.patient ? <EntityLink to={`/patients/${t.patient.id}`} muted>{t.patient.first_name} {t.patient.last_name}</EntityLink>
        : t.contact ? <EntityLink to={`/contacts/${t.contact.id}`} muted>{t.contact.first_name} {t.contact.last_name}</EntityLink>
        : t.company ? <EntityLink to={`/accounts/${t.company.id}`} muted>{t.company.name}</EntityLink>
        : <span className="muted">None</span>
      ) },
    /* Sized to what each one holds. A fixed layout gave all seven 119px,
       so "System Administrator" lost 42px in Assigned while Priority spent
       the same 119 on one short badge. */
    { key: "category", header: "Category", sortable: true, width: 116,
      render: (t) => <span className="badge muted">{t.category.replace(/_/g, " ")}</span> },
    { key: "priority", header: "Priority", sortable: true, width: 96,
      render: (t) => (
        <span className={`badge ${t.priority === "urgent" ? "danger" : t.priority === "high" ? "warn" : "muted"}`}>
          {t.priority}
        </span>
      ) },
    /* 140, not 104. "SLA breached" is the longest thing this column
       ever says and it did not fit: the badge wrapped to two lines and took
       every row on the case desk to 40px. Badges in a cell are allowed to wrap
       rather than be cut off, which is right, but a column whose widest value
       is known should be wide enough not to need it. */
    { key: "sla", header: "SLA", width: 140, render: (t) => slaBadge(t) },
    { key: "assigned", header: "Assigned", sortable: true, width: 156,
      value: (t) => t.assigned_to?.full_name ?? "",
      render: (t) => t.assigned_to?.full_name ?? <span className="muted">Unassigned</span> },
    { key: "status", header: "Status", sortable: true, width: 104,
      render: (t) => (
        <span className={`badge ${t.status === "open" ? "warn" : t.status === "pending" ? "muted" : "ok"}`}>
          {t.status}
        </span>
      ) },
    { key: "created_at", header: "Opened", sortable: true, width: 124,
      value: (t) => t.created_at,
      render: (t) => <span className="muted">{fmtDateTime(t.created_at)}</span> },
  ];
  const [selected, setSelected] = useState<Ticket | null>(null);
  const [reply, setReply] = useState("");
  const [internal, setInternal] = useState(false);
  const [showNew, setShowNew] = useState(false);
  // One hook for all seven screens that look a patient up by name: it
  // catches the failure and drops answers that arrive out of order.
  const { q: patientQ, setQ: setPatientQ, hits: patients,
          failed: patientsFailed, clear: clearPatients } = usePatientSearch();
  const [form, setForm] = useState<any>({
    subject: "", description: "", category: "query", priority: "normal",
    channel: "walk_in", patient_id: null as number | null,
    // Who the case is really for. A pharmacy serving corporate accounts takes
    // cases from the account as often as from a patient — "Delta's invoice is
    // wrong" is not about anybody's medicine, and the endpoint has always
    // accepted both. Without them every such case was filed against nobody.
    company_id: null as number | null,
    contact_id: null as number | null,
  });
  const [companies, setCompanies] = useState<any[]>([]);
  const [contacts, setContacts] = useState<any[]>([]);
  const [crmUnknown, setCrmUnknown] = useState(false);
  const toast = useToast();
  const work = useRowWork();

  function load() {
    const q = filter === "breached" ? "breached=true" : `status=${filter}`;
    api.get<Ticket[]>(`/api/helpdesk/tickets?${q}`).then(setTickets).catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    // No catch here at all, so a failed read was an unhandled rejection and the
    // four tiles simply were not drawn. One of them counts breached response
    // times, which is the number this screen exists to put in front of somebody.
    api.get<HelpdeskStats>("/api/helpdesk/stats")
      .then((s) => { setStats(s); setStatsUnknown(false); })
      .catch(() => { setStats(null); setStatsUnknown(true); });
  }

  useEffect(load, [filter]);
  useEffect(() => { api.get<User[]>("/api/auth/roster").then(setUsers)
    .catch((e) => toast.error(errorText(e, "The list of colleagues could not be loaded."))); }, []);
  const loadCompanies = useCallback(() => {
    api.get<any>("/api/crm/companies?limit=200")
      .then((d) => { setCompanies(d.items ?? d ?? []); setCrmUnknown(false); })
      // The comment below says filing a case against nobody is how it stops
      // being anybody's. An empty picker is exactly how that happens.
      .catch(() => { setCompanies([]); setCrmUnknown(true); });
  }, []);
  useEffect(loadCompanies, [loadCompanies]);

  /* THE CALL IS HAPPENING NOW. Somebody is on the telephone from a clinic
     this directory has never heard of, and the only way to file their case
     against them was to hang up and go to the accounts screen. */
  const newCompany = useJitAdd<{ id: number; name: string }>({
    noun: "account",
    path: "/api/crm/companies",
    option: (c) => ({ value: String(c.id), label: c.name }),
    after: loadCompanies,
    article: "an",
    fields: [
      { key: "name", label: "Name", required: true },
      { key: "phone", label: "Telephone", kind: "tel" },
    ],
  });

  /* And the person at it. Scoped to the account the case is already filed
     against, which is why this one is only offered once there is one. */
  const newContact = useJitAdd<{ id: number; first_name: string;
                                 last_name: string }>({
    noun: "contact",
    path: "/api/crm/contacts",
    option: (c) => ({ value: String(c.id),
                      label: `${c.first_name} ${c.last_name}`.trim() }),
    body: (v) => ({ ...v, company_id: form.company_id }),
    after: () => {
      if (!form.company_id) return;
      api.get<any>(`/api/crm/contacts?company_id=${form.company_id}&limit=100`)
        .then((d) => setContacts(d.items ?? d ?? [])).catch(() => undefined);
    },
    fields: [
      { key: "first_name", label: "First name", required: true },
      { key: "last_name", label: "Surname" },
      { key: "phone", label: "Telephone", kind: "tel" },
    ],
  });
  // The people at the account this case belongs to, so the picker never offers
  // somebody from a different company.
  useEffect(() => {
    if (!form.company_id) { setContacts([]); return; }
    api.get<any>(`/api/crm/contacts?company_id=${form.company_id}&limit=100`)
      .then((d) => setContacts(d.items ?? d ?? [])).catch(() => { setContacts([]); setCrmUnknown(true); });
  }, [form.company_id]);
  async function open(t: Ticket) {
    const full = await api.get<Ticket>(`/api/helpdesk/tickets/${t.id}`);
    setSelected(full); setReply(""); setInternal(false);
  }

  async function sendReply(e: FormEvent) {
    e.preventDefault();
    if (!selected || !reply.trim()) return;
    // The box empties on the keystroke and the thread says a reply is going,
    // rather than the text sitting there while the request is out looking like
    // nothing was pressed. A failure says what was not sent and the words are
    // handed back so nobody retypes them.
    const ticket = selected;
    const body = reply;
    const note = internal;
    setReply(""); setInternal(false);
    const sent = await work.run(ticket.id, "Sending your reply…",
      () => api.post<Ticket>(`/api/helpdesk/tickets/${ticket.id}/messages`,
                             { body, internal_note: note }),
      { failed: "That reply was not sent. Nothing was recorded." });
    if (sent) { setSelected(sent); load(); }
    else setReply(body);
  }

  /** Close several cases at once.
   *
   *  One request each, against the endpoint that already exists, rather than
   *  a bulk route invented for this. Twelve cases is twelve small writes and
   *  the list is reloaded once at the end; a bulk endpoint would be a second
   *  way for a case to be closed and a second place for the rules about
   *  closing one to live.
   *
   *  What failed is named. "Some cases could not be closed" is the message
   *  that makes somebody re-tick all twelve to find out which.
   */
  async function closeMany(ids: (number | string)[], clear: () => void) {
    const failed: (number | string)[] = [];
    for (const id of ids) {
      try {
        await api.put<Ticket>(`/api/helpdesk/tickets/${id}`, { status: "closed" });
      } catch { failed.push(id); }
    }
    clear();
    load();
    if (!failed.length) {
      toast.ok(`${ids.length} case${ids.length === 1 ? "" : "s"} closed.`);
    } else {
      const shut = ids.length - failed.length;
      toast.warn(
        `${shut} closed. ${failed.length} could not be: `
        + `${failed.map((id) => `#${id}`).join(", ")}.`);
    }
  }

  async function patch(patchBody: Record<string, unknown>) {
    if (!selected) return;
    const ticket = selected;
    const updated = await work.run(ticket.id, "Updating the ticket…",
      () => api.put<Ticket>(`/api/helpdesk/tickets/${ticket.id}`, patchBody),
      { failed: "That ticket was not changed." });
    if (updated) { setSelected(updated); load(); }
  }

  const ai = useAiDraft(setReply);
  const draftReply = () => {
    if (!selected) return;
    ai.draft(`/api/ai/ticket-reply/${selected.id}/stream`, undefined);
  };

  async function createTicket(e: FormEvent) {
    e.preventDefault();
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setShowNew(false);
      const t = await api.post<Ticket>("/api/helpdesk/tickets", form);
      setForm({ subject: "", description: "", category: "query", priority: "normal",
                channel: "walk_in", patient_id: null, company_id: null, contact_id: null });
      clearPatients();
      load();
      open(t);
    } catch (err: any) { toast.error(errorText(err)); }
  }

  const set = (k: string) => (e: any) => setForm({ ...form, [k]: e.target.value });

  return (
    <>
      <PageHead
        title="Cases"
        hint="Customer service tickets with SLA targets, threaded replies and CSAT"
        // Drawn from the first frame and only the number pulses. Dropped
        // altogether when the read failed, on the same reasoning as the tiles
        // below: a chip that pulses for ever is a screen asking for patience
        // it has no use for.
        count={statsUnknown ? undefined : (
          // "open" is the same word whatever the count turns out to be.
          <><Figure ready={!!stats} w="4ch">{stats && stats.open}</Figure>{" "}open</>
        )}
        // Response times and satisfaction, which is what a monthly review is
        // argued from.
        take={<ExportButton dataset="tickets" />}
        primary={
          <button className="btn primary" onClick={() => setShowNew(true)}><Plus size={14} weight="bold" /> 
            New case
          </button>
        }
      />

      {statsUnknown && (
        <p className="hint is-warn">
          How many cases are open, and how many have missed their reply time,
          could not be read. The list below is still the real list.
        </p>
      )}

      {/* SCOPED LOADING.
       *
       * The four tiles waited behind `stats &&`. What that withheld was four
       * labels and four hints, every word of them written here: "SLA
       * breached", "awaiting first reply", "due within 2h". A case desk opens
       * on this row and reads it before anything else, and until the stats
       * call came back there was nothing to read and then a row of cards
       * shoved the table down the page.
       *
       * The tiles are drawn at once and only the figures pulse. They are left
       * out entirely when the read failed, because `statsUnknown` above has
       * already said so in words and a tile that pulses for ever is a screen
       * that looks like it merely needs more patience. */}
      {!statsUnknown && (
        <div className="grid cols-4">
          <div className="card stat hero">
            <div className="label">Open tickets</div>
            <div className="value">
              <Figure ready={!!stats} w="3ch">{stats?.open}</Figure>
            </div>
            <div className="hint">
              <Figure ready={!!stats} w="3ch">{stats?.awaiting_first_response}</Figure>
              {" "}awaiting first reply
            </div>
          </div>
          <div className="card stat">
            <div className="label">SLA breached</div>
            {/* The danger red follows the figure. Nothing is painted as a
                breach until something has actually been counted as one. */}
            <div className="value" style={{ color: stats?.sla_breached ? "var(--danger)" : undefined }}>
              <Figure ready={!!stats} w="3ch">{stats?.sla_breached}</Figure>
            </div>
            <div className="hint">
              <Figure ready={!!stats} w="3ch">{stats?.due_within_2h}</Figure> due within 2h
            </div>
          </div>
          <div className="card stat">
            <div className="label">Avg first response</div>
            {/* "none" is a word, not a figure, and at the tile's 28px bold it
                read as the loudest number on the screen. Said quietly, in its
                own words: no case has been answered yet. */}
            <div className="value">
              <Figure ready={!!stats} w="5ch">
                {stats && (stats.avg_first_response_mins === null
                  || stats.avg_first_response_mins === undefined
                  ? <span className="muted">Nothing answered yet</span>
                  : <>{stats.avg_first_response_mins}<span className="unit">m</span></>)}
              </Figure>
            </div>
            <div className="hint">
              resolution{" "}
              <Figure ready={!!stats} w="4ch">
                {stats && (stats.avg_resolution_hours
                  ? `${stats.avg_resolution_hours}h`
                  : "not yet measured")}
              </Figure>
            </div>
          </div>
          <div className="card stat">
            <div className="label">Satisfaction</div>
            <div className="value">
              <Figure ready={!!stats} w="5ch">
                {stats && (stats.csat === null || stats.csat === undefined
                  ? <span className="muted">Nobody has rated a case</span>
                  : <>{stats.csat}<span className="unit"> / 5</span></>)}
              </Figure>
            </div>
            <div className="hint">
              <Figure ready={!!stats} w="3ch">{stats?.resolved_total}</Figure>
              {" "}resolved all-time
            </div>
          </div>
        </div>
      )}

      <TabStrip>
        {[["open", "Open"], ["breached", "SLA breached"], ["pending", "Pending"],
          ["resolved", "Resolved"], ["", "All"]].map(([v, l]) => (
          <button key={v} className={filter === v ? "active" : ""} onClick={() => setFilter(v)}>{l}</button>
        ))}
      </TabStrip>

      <DataTable
          loading={loading}
        columns={caseCols}
        rows={shownTickets}
        rowKey={(t) => t.id}
        rowHref={(t) => `/cases/${t.id}`}
        initialSort={{ key: "created_at", dir: "desc" }}
        empty="No cases in this view"
        // A help desk fills up with cases answered at the counter and never
        // closed. One at a time nobody closes them; they are closed in a batch
        // on a quiet afternoon, or not at all.
        select={{
          id: (c) => c.id,
          noun: "case",
          actions: (ids, clear) => (
            <BusyButton className="small" busyLabel="Closing…"
                        onClick={() => closeMany(ids, clear)}>
              Close {ids.length === 1 ? "it" : "them"}
            </BusyButton>
          ),
        }}
        toolbar={
          <FilterBar
            value={filters} onChange={setFilters} placeholder="Search subject, number, customer…"
            showDates
            dimensions={[
              { key: "category", label: "Category",
                options: CATEGORIES as [string, string][] },
              { key: "priority", label: "Priority",
                options: [["urgent", "Urgent"], ["high", "High"], ["normal", "Normal"], ["low", "Low"]] },
            ]}
          />
        }
      />

      {selected && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 760 }}>
            <ModalClose onClose={() => setSelected(null)} />
            <h2>{selected.subject}</h2>
            <div className="muted mono" style={{ marginTop: -10, marginBottom: 14 }}>
              {selected.ticket_number} · opened {fmtDateTime(selected.created_at)} · {slaBadge(selected)}
            </div>

            <div className="form-row">
              <div className="field">
                <label>Status</label>
                <Select
                  value={String(selected.status ?? "")}
                  onChange={(__value) => patch({ status: __value })}
                  options={[{ value: "open", label: "Open" }, { value: "pending", label: "Pending" }, { value: "resolved", label: "Resolved" }, { value: "closed", label: "Closed" }]}
                />
              </div>
              <div className="field">
                <label>Priority</label>
                <Select
                  value={String(selected.priority ?? "")}
                  onChange={(__value) => patch({ priority: __value })}
                  options={[...PRIORITIES.map(([v, l]) => ({ value: String(v), label: l }))]}
                />
              </div>
              <div className="field">
                <label>Assigned to</label>
                <Select
                  value={String(selected.assigned_to?.id)}
                  onChange={(__value) => patch({ assigned_to_id: __value ? Number(__value) : null })}
                  options={[{ value: "", label: "Unassigned" }, ...users.map((u) => ({ value: String(u.id), label: u.full_name }))]}
                />
              </div>
            </div>

            <div className="thread">
              {selected.messages.map((m) => (
                <div key={m.id} className={`msg ${m.internal_note ? "note" : m.from_customer ? "customer" : "staff"}`}>
                  <div className="who">
                    {m.internal_note ? "Internal note" : m.from_customer ? "Customer" : m.author?.full_name ?? "Staff"}
                    {" · "}{fmtDateTime(m.created_at)}
                  </div>
                  {m.body}
                </div>
              ))}
            </div>

            <form onSubmit={sendReply}>
              <div className="field">
                <label>Reply</label>
                <DraftEditor rows={4} value={reply} onChange={setReply}
                  audience="the customer" placeholder="Type your response to the customer…" />
              </div>
              <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                {ai.streaming && <AiPhase phase={ai.phase} />}
                <button type="button" className="secondary"
                        onClick={ai.streaming ? ai.stop : draftReply}>
                  {ai.streaming ? "Stop" : <><ClaudeIcon size={14} /> Draft reply</>}
                </button>
                <Checkbox checked={internal} onChange={setInternal}>Internal note (not sent to customer)</Checkbox>
                <div className="spacer" />
                {(selected.status === "resolved" || selected.status === "closed") && (
                  <Select
                    value={String(selected.satisfaction)}
                    onChange={(__value) => patch({ satisfaction: Number(__value) })}
                    options={[{ value: "", label: "Rate CSAT…" }, ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: `${n} / 5` }))]}
                  />
                )}
                {/* The reply is already out of the box, so this is the
                    only thing on screen that can say where it went. */}
                {selected && work.busy(selected.id) ? (
                  <span className="row-doing">{work.saidFor(selected.id)}</span>
                ) : (
                  <button type="submit" disabled={!reply.trim()}>Send</button>
                )}
              </div>
            </form>

            <div className="modal-actions">
              <button className="secondary" onClick={() => setSelected(null)}>Close</button>
            </div>
          </div>
        </div>
      )}

      {showNew && (
        <div className="modal-backdrop" onClick={() => setShowNew(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setShowNew(false)} />
            <h2>New ticket</h2>
            <form onSubmit={createTicket}>
              <div className="field"><label>Subject</label>
                <input required value={form.subject} onChange={set("subject")} /></div>
              <div className="field"><label>What happened?</label>
                <textarea rows={3} value={form.description} onChange={set("description")} /></div>
              <div className="form-row">
                <div className="field">
                  <label>Category</label>
                  <Select
                    value={String(form.category ?? "")}
                    onChange={(__value) => set("category")({ target: { value: __value } } as any)}
                    options={[...CATEGORIES.map(([v, l]) => ({ value: String(v), label: l }))]}
                  />
                </div>
                <div className="field">
                  <label>Priority</label>
                  <Select
                    value={String(form.priority ?? "")}
                    onChange={(__value) => set("priority")({ target: { value: __value } } as any)}
                    options={[...PRIORITIES.map(([v, l]) => ({ value: String(v), label: l }))]}
                  />
                </div>
                <div className="field">
                  <label>Channel</label>
                  <Select
                    value={String(form.channel ?? "")}
                    onChange={(__value) => set("channel")({ target: { value: __value } } as any)}
                    options={[{ value: "walk_in", label: "Walk-in" }, { value: "phone", label: "Phone" }, { value: "email", label: "Email" }, { value: "sms", label: "SMS" }, { value: "web", label: "Web" }]}
                  />
                </div>
              </div>
              <div className="field">
                <label>Link a patient (optional)</label>
                {form.patient_id ? (
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <b>{patients.find((p) => p.id === form.patient_id)?.first_name ?? "Patient"} linked</b>
                    <IconButton action="remove" onClick={() => setForm({ ...form, patient_id: null })} type="button" />
                  </div>
                ) : (
                  <>
                    <input type="search" placeholder="Search patient…" value={patientQ}
                      onChange={(e) => setPatientQ(e.target.value)} />
                    {patients.map((p) => (
                      <div key={p.id} className="product-pick"
                        onClick={() => { setForm({ ...form, patient_id: p.id }); clearPatients(); }}>
                        <span>{p.last_name}, {p.first_name}</span>
                        <span className="muted">{p.phone}</span>
                      </div>
                    ))}
                    {patientsFailed && (
                      <p className="hint is-warn">
                        That search could not be run, so this says nothing about
                        whether the patient is on file. File the case and link
                        them later.
                      </p>
                    )}
                  </>
                )}
              </div>

              {/* Or the account it belongs to. A case about an invoice, a
                  delivery or a contract is the account's, not a patient's, and
                  filing it against nobody is how it stops being anybody's. */}
              <div className="field">
                <label>Account (optional)</label>
                <Select
                  value={form.company_id ? String(form.company_id) : ""}
                  onChange={(v) => setForm({
                    ...form,
                    company_id: v ? Number(v) : null,
                    // The contact belonged to the old account.
                    contact_id: null,
                  })}
                  searchable
                  onCreate={newCompany.onCreate}
                  createLabel={newCompany.label}
                  options={newCompany.with([
                    { value: "", label: "Not about an account" },
                    ...companies.map((c: any) => ({
                      value: String(c.id), label: c.name })),
                  ])}
                />
                {crmUnknown && (
                  <p className="hint is-warn">
                    The accounts could not be read, so this list is empty for a
                    reason that has nothing to do with who you deal with. File
                    the case and set the account once it comes back.
                  </p>
                )}
              </div>
              {/* Once there is an account, not once there are people at it:
                  the first contact at a new account has to be addable, and a
                  picker that hides itself until somebody exists can never be
                  the place that somebody is made. */}
              {!!form.company_id && (
                <div className="field">
                  <label>Who raised it</label>
                  <Select
                    value={form.contact_id ? String(form.contact_id) : ""}
                    onChange={(v) => setForm({ ...form, contact_id: v ? Number(v) : null })}
                    searchable
                    onCreate={newContact.onCreate}
                    createLabel={newContact.label}
                    options={newContact.with([
                      { value: "", label: "Nobody in particular" },
                      ...contacts.map((c: any) => ({
                        value: String(c.id),
                        label: `${c.first_name} ${c.last_name}`.trim(),
                        hint: c.job_title || undefined })),
                    ])}
                  />
                </div>
              )}

              <div className="modal-actions">
                <button type="button" className="secondary" onClick={() => setShowNew(false)}>Cancel</button>
                <button type="submit">Create ticket</button>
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
