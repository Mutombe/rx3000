import { FormEvent, useEffect, useMemo, useState } from "react";
import { useAsk } from "../components/Confirm";
import ModalClose from "../components/ModalClose";
import { useToast } from "../components/Toast";
import { useNavigate } from "react-router-dom";
import { api, fmtDate, fmtDateTime, money, errorText  } from "../api";
import { Avatar, Path, ScoreRing } from "../components/record";
import { DuplicateWarning, Lead, LeadScoreExplanation, User } from "../types";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import { Block, Figure, TableSkeleton } from "../components/Skeleton";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import { Plus } from "@phosphor-icons/react";

const SOURCES = [
  ["referral", "Referral"], ["event", "Event / expo"], ["campaign", "Campaign"],
  ["web", "Website"], ["phone", "Phone"], ["walk_in", "Walk-in"],
];

/** Saved list views: the rail down the left, Salesforce-style. */
const VIEWS: { key: string; label: string; match: (l: Lead) => boolean }[] = [
  { key: "open", label: "Open leads", match: (l) => !["converted", "disqualified"].includes(l.status) },
  { key: "hot", label: "Hot & unworked", match: (l) => l.rating === "hot" && l.status === "new" },
  { key: "new", label: "New", match: (l) => l.status === "new" },
  { key: "working", label: "Working", match: (l) => l.status === "working" },
  { key: "nurturing", label: "Nurturing", match: (l) => l.status === "nurturing" },
  { key: "unassigned", label: "Unassigned", match: (l) => !l.owner_id && l.status !== "converted" },
  { key: "converted", label: "Converted", match: (l) => l.status === "converted" },
  { key: "disqualified", label: "Disqualified", match: (l) => l.status === "disqualified" },
  { key: "all", label: "All leads", match: () => true },
];

const PIPE_STAGES = [
  { key: "new", label: "New" },
  { key: "working", label: "Working" },
  { key: "nurturing", label: "Nurturing" },
  { key: "converted", label: "Converted" },
];

const EMPTY = {
  first_name: "", last_name: "", company_name: "", job_title: "", email: "", phone: "",
  source: "referral", interest: "", estimated_value: 0, marketing_opt_in: false,
};

function statusClass(s: string) {
  return s === "converted" ? "ok" : s === "disqualified" ? "danger" : s === "working" ? "warn" : "muted";
}

export default function Leads() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [loading, setLoading] = useState(true);
  const [users, setUsers] = useState<User[]>([]);
  const [view, setView] = useState("open");
  const [q, setQ] = useState("");
  const [mode, setMode] = useState<"list" | "board">("list");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [checked, setChecked] = useState<number[]>([]);
  const [explain, setExplain] = useState<LeadScoreExplanation | null>(null);
  const [showForm, setShowForm] = useState(false);
  /** The lead being corrected, or null when the form is capturing a new one. */
  const [editing, setEditing] = useState<Lead | null>(null);
  const [form, setForm] = useState<any>({ ...EMPTY });
  const [dupes, setDupes] = useState<DuplicateWarning[]>([]);
  const [converting, setConverting] = useState<Lead | null>(null);
  const [convertForm, setConvertForm] = useState({
    create_company: true, create_deal: true, deal_title: "", deal_value: 0, account_type: "business",
  });
  const toast = useToast();
  const ask = useAsk();
  const navigate = useNavigate();

  function load() {
    api.get<Lead[]>("/api/crm/leads?status=").then(setLeads)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(() => {
    load();
    api.get<User[]>("/api/auth/roster").then(setUsers)
      .catch((e) => toast.error(errorText(e, "The list of colleagues could not be loaded.")));
  }, []);

  // live duplicate warning while typing contact details
  useEffect(() => {
    if (!showForm || (!form.email && !form.phone)) { setDupes([]); return; }
    const t = setTimeout(() => {
      api.get<DuplicateWarning[]>(
        `/api/crm/leads/duplicates?email=${encodeURIComponent(form.email)}&phone=${encodeURIComponent(form.phone)}`,
      ).then(setDupes).catch(() => setDupes([]));
    }, 400);
    return () => clearTimeout(t);
  }, [form.email, form.phone, showForm]);

  const rows = useMemo(() => {
    const matcher = VIEWS.find((v) => v.key === view)!.match;
    const needle = q.trim().toLowerCase();
    return leads
      .filter(matcher)
      .filter((l) => !needle || [l.first_name, l.last_name, l.company_name, l.email, l.phone, l.interest]
        .some((f) => (f ?? "").toLowerCase().includes(needle)))
      .sort((a, b) => b.score - a.score || b.id - a.id);
  }, [leads, view, q]);

  const selected = rows.find((l) => l.id === selectedId) ?? rows[0] ?? null;

  useEffect(() => {
    if (!selected) { setExplain(null); return; }
    setExplain(null);
    // Deliberately silent: the score breakdown is an extra beside the score
    // itself, and the panel reads correctly without it.
    api.get<LeadScoreExplanation>(`/api/crm/leads/${selected.id}/score`).then(setExplain).catch(() => {});
  }, [selected?.id]);

  const stats = useMemo(() => {
    const open = leads.filter((l) => !["converted", "disqualified"].includes(l.status));
    const closed = leads.filter((l) => ["converted", "disqualified"].includes(l.status));
    const converted = leads.filter((l) => l.status === "converted");
    return {
      open: open.length,
      value: open.reduce((s, l) => s + l.estimated_value, 0),
      avgScore: open.length ? Math.round(open.reduce((s, l) => s + l.score, 0) / open.length) : 0,
      hot: open.filter((l) => l.rating === "hot").length,
      rate: closed.length ? Math.round((converted.length / closed.length) * 1000) / 10 : 0,
    };
  }, [leads]);

  async function save(e: FormEvent) {
    e.preventDefault();
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setShowForm(false);

      /* CORRECTING ONE, WHICH NOTHING COULD DO.
       *
       * `PUT /api/crm/leads/{id}` has existed since leads were written and had
       * no caller anywhere, so a telephone number taken down wrong at the
       * counter stayed wrong until the lead was converted or thrown away. The
       * score is recalculated by the server on every save, which is the reason
       * to correct one rather than capture a second: an estimated value typed
       * as 400 instead of 4000 puts a hot lead at the bottom of the list.
       *
       * The same form, because the fields are the same fields. A second one
       * for the same nine is a second place for them to drift.
       */
      if (editing) {
        const was = editing;
        setEditing(null);
        const lead = await api.put<Lead>(`/api/crm/leads/${was.id}`, {
          ...form, estimated_value: Number(form.estimated_value) || 0,
        });
        toast.ok(`${lead.first_name} ${lead.last_name} corrected, `
                 + `now scoring ${lead.score}/100 (${lead.rating}).`);
        setForm({ ...EMPTY });
        setDupes([]);
        load();
        return;
      }

      const lead = await api.post<Lead>("/api/crm/leads", {
        ...form, estimated_value: Number(form.estimated_value) || 0,
      });
      toast.ok(`Lead captured, scored ${lead.score}/100 (${lead.rating})${lead.owner ? `, routed to ${lead.owner.full_name}` : ""}.`);
      setForm({ ...EMPTY });
      setDupes([]);
      load();
    } catch (err: any) { toast.error(errorText(err)); }
  }

  async function setStatusOf(lead: Lead, next: string) {
    let reason = "";
    if (next === "disqualified") {
      // Required now. `window.prompt` accepted an empty answer, so a lead
      // could be disqualified for a reason of nothing, and a pipeline whose
      // losses have no reasons cannot be learned from.
      const answer = await ask({
        title: "Why is this lead disqualified?",
        body: "The reason is what makes the loss worth anything later.",
        field: "Reason",
        placeholder: "No budget, went elsewhere, not a pharmacy",
        required: true,
        confirmLabel: "Disqualify",
        destructive: true,
      });
      if (!answer.ok) return;
      reason = answer.value;
    }
    try {
      await api.post(`/api/crm/leads/${lead.id}/status`, { status: next, disqualified_reason: reason });
      load();
    } catch (e: any) { toast.error(errorText(e)); }
  }

  async function bulkAssign(ownerId: number) {
    if (!checked.length) return;
    try {
      await api.post("/api/crm/leads/bulk/assign", { lead_ids: checked, owner_id: ownerId });
      toast.ok(`${checked.length} lead(s) reassigned.`);
      setChecked([]);
      load();
    } catch (e: any) { toast.error(errorText(e)); }
  }

  function openConvert(lead: Lead) {
    setConverting(lead);
    setConvertForm({
      create_company: Boolean(lead.company_name), create_deal: true,
      deal_title: `${lead.company_name || lead.last_name}, new opportunity`,
      deal_value: lead.estimated_value, account_type: "business",
    });
  }

  async function doConvert(e: FormEvent) {
    e.preventDefault();
    if (!converting) return;
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setConverting(null);
      const res = await api.post<{ deal_id: number | null }>(`/api/crm/leads/${converting.id}/convert`, {
        ...convertForm, deal_value: Number(convertForm.deal_value) || 0,
      });
      toast.ok("Lead converted into an account, a contact and an opportunity.");
      load();
      if (res.deal_id) navigate(`/deals/${res.deal_id}`);
    } catch (err: any) { toast.error(errorText(err)); }
  }

  const set = (k: string) => (e: any) =>
    setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const toggleCheck = (id: number) =>
    setChecked((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));

  return (
    <>
      <PageHead
        title="Leads"
        hint="Scored and routed on capture, qualify, then convert into an account, contact and opportunity"
        /* Drawn from the first frame with only the figure waiting. The chip
           used to be absent until the leads arrived and then shoved the title
           along, which is the one thing a placeholder exists to prevent. */
        count={<><Figure ready={!loading} w="3ch">{!loading && stats.open}</Figure>{" "}open</>}
        take={<ExportButton dataset="leads" />}
        primary={
          <button className="btn primary" onClick={() => setShowForm(true)}><Plus size={14} weight="bold" /> 
            New lead
          </button>
        }
      />

      <div className="grid cols-4">
        {/* Every one of these figures is worked out from leads that have not
            arrived yet, so before the answer they are all nought: a screen
            that says there are no hot leads and no intake value, in the
            confident voice it uses when that is true. The labels and the
            hints stay; the four figures wait. */}
        <div className="card stat hero">
          <div className="label">Open intake value</div>
          <div className="value"><Figure ready={!loading} w="9ch">{!loading && money(stats.value)}</Figure></div>
          <div className="hint"><Figure ready={!loading} w="3ch">{!loading && stats.open}</Figure>{" "}open leads</div>
        </div>
        <div className="card stat">
          <div className="label">Hot leads</div>
          <div className="value"><Figure ready={!loading} w="3ch">{!loading && stats.hot}</Figure></div>
          <div className="hint">scoring 60 and above</div>
        </div>
        <div className="card stat">
          <div className="label">Average score</div>
          <div className="value"><Figure ready={!loading} w="3ch">{!loading && stats.avgScore}</Figure></div>
          <div className="hint">across open leads</div>
        </div>
        <div className="card stat">
          <div className="label">Conversion rate</div>
          <div className="value"><Figure ready={!loading} w="5ch">{!loading && `${stats.rate}%`}</Figure></div>
          <div className="hint">of leads worked to a close</div>
        </div>
      </div>

      <div className="console">
        <aside className="console-rail">
          <div className="rail-title">List views</div>
          {VIEWS.map((v) => {
            const n = leads.filter(v.match).length;
            return (
              <button key={v.key} className={`rail-item${view === v.key ? " active" : ""}`}
                onClick={() => { setView(v.key); setChecked([]); }}>
                <span>{v.label}</span>
                <span className="rail-count">{n}</span>
              </button>
            );
          })}
        </aside>

        <section className="console-list">
          <div className="console-bar">
            <input type="search" placeholder="Search name, company, email…" value={q}
              onChange={(e) => setQ(e.target.value)} />
            <div className="seg">
              <button className={mode === "list" ? "on" : ""} onClick={() => setMode("list")}>List</button>
              <button className={mode === "board" ? "on" : ""} onClick={() => setMode("board")}>Board</button>
            </div>
            <span className="muted">{rows.length} record{rows.length === 1 ? "" : "s"}</span>
          </div>

          {checked.length > 0 && (
            <div className="bulk-bar">
              <b>{checked.length} selected</b>
              <Select
                // An action menu, not a field: it does the thing and returns to
                // its prompt, so the next reassignment starts from "Reassign to…"
                // rather than showing whoever was picked last as if it were a
                // current value. The native version relied on `defaultValue`,
                // which is uncontrolled and kept the stale name on screen.
                value=""
                placeholder="Reassign to…"
                searchable
                onChange={(v) => { if (v) bulkAssign(Number(v)); }}
                options={users.map((u) => ({ value: String(u.id), label: u.full_name }))}
              />
              <button className="ghost small" onClick={() => setChecked([])}>Clear</button>
            </div>
          )}

          {mode === "list" ? (
            <div className="lead-rows">
              {rows.map((l) => (
                <div key={l.id}
                  className={`lead-row${selected?.id === l.id ? " active" : ""}`}
                  onClick={() => setSelectedId(l.id)}>
                  <Checkbox checked={checked.includes(l.id)}
                    onClick={(e) => e.stopPropagation()}
                    onChange={() => toggleCheck(l.id)} />
                  <Avatar first={l.first_name} last={l.last_name} />
                  <div className="lead-main">
                    <b>{l.first_name} {l.last_name}</b>
                    <div className="muted">{l.company_name || l.job_title || "none"}</div>
                  </div>
                  <div className="lead-meta">
                    <span className={`badge ${statusClass(l.status)}`}>{l.status}</span>
                    <span className="muted">{l.source.replace("_", " ")}</span>
                  </div>
                  <div className="lead-value">{l.estimated_value ? money(l.estimated_value) : <span className="muted">None</span>}</div>
                  <ScoreRing score={l.score} rating={l.rating} size={40} />
                </div>
              ))}
              {/* Only once it is known to be true. A list that says "no
                  leads" while it is still fetching them is a list somebody
                  acts on. */}
              {loading && rows.length === 0 && (
                <TableSkeleton cols={4}
                  widths={["20ch", "16ch", "10ch", "6ch"]} />
              )}
              {!loading && rows.length === 0 && (
                <div className="empty">
                  <b>No leads in this view</b>
                  <p>Change the filter, or add the first one.</p>
                </div>
              )}
            </div>
          ) : (
            <div className="lead-board">
              {PIPE_STAGES.map((st) => {
                const items = rows.filter((l) => l.status === st.key);
                return (
                  <div key={st.key} className="board-col">
                    <div className="board-head">
                      <span>{st.label}</span><span className="badge muted">{items.length}</span>
                    </div>
                    <div className="board-total">
                      {money(items.reduce((s, l) => s + l.estimated_value, 0))}
                    </div>
                    {items.map((l) => (
                      <div key={l.id} className={`board-card${selected?.id === l.id ? " active" : ""}`}
                        onClick={() => setSelectedId(l.id)}>
                        <div className="board-card-top">
                          <b>{l.first_name} {l.last_name}</b>
                          <ScoreRing score={l.score} rating={l.rating} size={34} />
                        </div>
                        <div className="muted">{l.company_name || "none"}</div>
                        <div className="board-card-foot">
                          <span>{money(l.estimated_value)}</span>
                          <span className="muted">{l.source.replace("_", " ")}</span>
                        </div>
                      </div>
                    ))}
                    {items.length === 0 && <div className="muted" style={{ fontSize: 12, padding: "8px 2px" }}>Empty</div>}
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <aside className="console-detail">
          {loading && !selected ? (
            /* WHAT A LEAD RECORD HOLDS IS NOT ITSELF ONE OF THE ANSWERS.
               This pane used to be a single sentence saying the leads were
               still coming, so the reader learned that a lead carries an
               enquiry and a scoring breakdown only once one had arrived.
               Which lead is shown, and whose name is on it, is fetched.
               Everything around it is written here. */
            <>
              <div className="detail-head">
                <Block w={46} h={46} round="pill" />
                <div>
                  <h3><Figure ready={false} w="18ch">{null}</Figure></h3>
                  <div className="muted">
                    <Figure ready={false} w="22ch">{null}</Figure>
                  </div>
                </div>
              </div>
              <div className="detail-block">
                <h4>Enquiry</h4>
                <p className="muted"><Figure ready={false} w="30ch">{null}</Figure></p>
              </div>
              <div className="detail-block">
                <h4>Why this score</h4>
                <p className="muted">Working it out…</p>
              </div>
            </>
          ) : !selected ? (
            <div className="empty">Select a lead to see the full record</div>
          ) : (
            <>
              <div className="detail-head">
                <Avatar first={selected.first_name} last={selected.last_name} size={46} />
                <div>
                  <h3>{selected.first_name} {selected.last_name}</h3>
                  <div className="muted">
                    {selected.job_title}{selected.job_title && selected.company_name ? " · " : ""}
                    {selected.company_name}
                  </div>
                </div>
              </div>

              <Path stages={PIPE_STAGES} current={selected.status} lostKey="disqualified" />

              <div className="detail-actions">
                {selected.status === "converted" ? (
                  selected.converted_deal_id ? (
                    <button className="small" onClick={() => navigate(`/deals/${selected.converted_deal_id}`)}>
                      Open opportunity
                    </button>
                  ) : <span className="muted">Converted {fmtDate(selected.converted_at)}</span>
                ) : selected.status === "disqualified" ? (
                  <BusyButton className="secondary small" onClick={() => setStatusOf(selected, "working")}>Requalify</BusyButton>
                ) : (
                  <>
                    <button className="small" onClick={() => openConvert(selected)}>Convert</button>
                    <button className="secondary small" onClick={() => {
                      setEditing(selected);
                      setForm({
                        first_name: selected.first_name ?? "",
                        last_name: selected.last_name ?? "",
                        company_name: selected.company_name ?? "",
                        job_title: selected.job_title ?? "",
                        email: selected.email ?? "",
                        phone: selected.phone ?? "",
                        source: selected.source ?? "referral",
                        interest: selected.interest ?? "",
                        estimated_value: selected.estimated_value ?? 0,
                        marketing_opt_in: !!selected.marketing_opt_in,
                      });
                      setShowForm(true);
                    }}>
                      Correct it
                    </button>
                    {selected.status === "new" &&
                      <BusyButton className="secondary small" onClick={() => setStatusOf(selected, "working")}>Start working</BusyButton>}
                    {selected.status !== "nurturing" &&
                      <BusyButton className="secondary small" onClick={() => setStatusOf(selected, "nurturing")}>Nurture</BusyButton>}
                    <BusyButton className="ghost small" onClick={() => setStatusOf(selected, "disqualified")}>Disqualify</BusyButton>
                  </>
                )}
              </div>

              <dl className="detail-fields">
                <div><dt>Email</dt><dd>{selected.email || "none"}</dd></div>
                <div><dt>Phone</dt><dd>{selected.phone || "none"}</dd></div>
                <div><dt>Source</dt><dd>{selected.source.replace("_", " ")}</dd></div>
                <div><dt>Owner</dt><dd>{selected.owner?.full_name ?? "Unassigned"}</dd></div>
                <div><dt>Estimated value</dt><dd>{money(selected.estimated_value)}</dd></div>
                <div><dt>Captured</dt><dd>{fmtDateTime(selected.created_at)}</dd></div>
                <div><dt>Marketing consent</dt>
                  <dd>{selected.marketing_opt_in
                    ? <span className="badge ok">Granted</span>
                    : <span className="badge muted">Not granted</span>}</dd></div>
              </dl>

              {selected.interest && (
                <div className="detail-block">
                  <h4>Enquiry</h4>
                  <p className="muted">{selected.interest}</p>
                </div>
              )}

              {selected.disqualified_reason && (
                <div className="detail-block">
                  <h4>Disqualified because</h4>
                  <p className="muted">{selected.disqualified_reason}</p>
                </div>
              )}

              <div className="detail-block">
                <h4>
                  Why this score
                  <ScoreRing score={selected.score} rating={selected.rating} size={44} />
                </h4>
                {!explain ? (
                  <p className="muted">Working it out…</p>
                ) : (
                  <>
                    {Array.from(new Set(explain.factors.map((f) => f.group))).map((group) => (
                      <div key={group}>
                        <div className="factor-group">{group}</div>
                        {explain.factors.filter((f) => f.group === group).map((f) => (
                          <div key={f.label} className="factor">
                            <div className="factor-top">
                              <span>{f.label}</span>
                              <b className={f.points > 0 ? "" : "muted"}>
                                {f.points > 0 ? `+${f.points}` : "0"}
                              </b>
                            </div>
                            <div className="factor-track">
                              <div className="factor-fill"
                                style={{ width: `${f.max ? (f.points / f.max) * 100 : 0}%` }} />
                            </div>
                          </div>
                        ))}
                      </div>
                    ))}
                    {explain.capped && (
                      <p className="muted" style={{ fontSize: 12 }}>
                        Raw total {explain.raw_score}, capped at 100.
                      </p>
                    )}
                  </>
                )}
              </div>
            </>
          )}
        </aside>
      </div>

      {showForm && (
        <div className="modal-backdrop"
             onClick={() => { setShowForm(false); setEditing(null); }}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setShowForm(false)} />
            <h2>{editing ? "Correct this lead" : "New lead"}</h2>
            {editing && (
              <p className="muted">
                Saving re-scores it. A value typed as 400 instead of 4000 is
                why a hot lead sits at the bottom of the list.
              </p>
            )}
            <form onSubmit={save}>
              <div className="form-row">
                <div className="field"><label>First name</label><input required value={form.first_name} onChange={set("first_name")} /></div>
                <div className="field"><label>Last name</label><input required value={form.last_name} onChange={set("last_name")} /></div>
              </div>
              <div className="form-row">
                <div className="field"><label>Company</label><input value={form.company_name} onChange={set("company_name")} /></div>
                <div className="field"><label>Job title</label><input value={form.job_title} onChange={set("job_title")} /></div>
              </div>
              <div className="form-row">
                <div className="field"><label>Email</label><input type="email" value={form.email} onChange={set("email")} /></div>
                <div className="field"><label>Phone</label><input value={form.phone} onChange={set("phone")} /></div>
              </div>
              {dupes.length > 0 && (
                <div className="error-banner">
                  Possible duplicate:{" "}
                  {dupes.map((d) => `${d.existing_label} (existing ${d.existing_type}, same ${d.field})`).join("; ")}
                </div>
              )}
              <div className="form-row">
                <div className="field">
                  <label>Source</label>
                  <Select
                    value={String(form.source ?? "")}
                    onChange={(__value) => set("source")({ target: { value: __value } } as any)}
                    options={[...SOURCES.map(([v, l]) => ({ value: String(v), label: l }))]}
                  />
                </div>
                <div className="field"><label>Estimated value</label>
                  <input type="number" step="0.01" value={form.estimated_value} onChange={set("estimated_value")} /></div>
              </div>
              <div className="field"><label>What are they interested in?</label>
                <textarea rows={3} value={form.interest} onChange={set("interest")} /></div>
              <Checkbox
                checked={form.marketing_opt_in}
                // The shared setter reads `e.target.type` to decide between
                  // `checked` and `value`; the synthetic event says which it is
                  // rather than relying on the fallback branch happening to be
                  // right for a boolean.
                  onChange={(v) =>
                    set("marketing_opt_in")({ target: { type: "checkbox", checked: v } } as any)}
              >
                Consented to marketing communication (POPIA)
              </Checkbox>
              <div className="modal-actions">
                <button type="button" className="secondary" onClick={() => setShowForm(false)}>Cancel</button>
                <button type="submit">Capture lead</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {converting && (
        <div className="modal-backdrop" onClick={() => setConverting(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 560 }}>
            <ModalClose onClose={() => setConverting(null)} />
            <h2>Convert {converting.first_name} {converting.last_name}</h2>
            <p className="muted">
              Score {converting.score}/100 ({converting.rating}). Converting creates a contact, and
              optionally an account and an opportunity, the lead becomes read-only.
            </p>
            <form onSubmit={doConvert}>
              <Checkbox className="cbx-spaced" checked={convertForm.create_company}
                onChange={(v) => setConvertForm({ ...convertForm, create_company: v })}>
                Create / link account {converting.company_name && <b>&nbsp;{converting.company_name}</b>}
              </Checkbox>
              {convertForm.create_company && (
                <div className="field">
                  <label>Account type</label>
                  <Select
                    value={String(convertForm.account_type ?? "")}
                    onChange={(__value) => setConvertForm({ ...convertForm, account_type: __value })}
                    options={[{ value: "clinic", label: "Clinic / practice" }, { value: "old_age_home", label: "Old-age home" }, { value: "employer", label: "Employer / occupational health" }, { value: "wholesale", label: "Wholesale buyer" }, { value: "business", label: "Other business" }]}
                  />
                </div>
              )}
              <Checkbox className="cbx-spaced" checked={convertForm.create_deal}
                onChange={(v) => setConvertForm({ ...convertForm, create_deal: v })}>
                Create an opportunity
              </Checkbox>
              {convertForm.create_deal && (
                <div className="form-row">
                  <div className="field"><label>Opportunity title</label>
                    <input value={convertForm.deal_title}
                      onChange={(e) => setConvertForm({ ...convertForm, deal_title: e.target.value })} /></div>
                  <div className="field" style={{ maxWidth: 160 }}><label>Value</label>
                    <input type="number" step="0.01" value={convertForm.deal_value}
                      onChange={(e) => setConvertForm({ ...convertForm, deal_value: Number(e.target.value) })} /></div>
                </div>
              )}
              <div className="modal-actions">
                <button type="button" className="secondary" onClick={() => setConverting(null)}>Cancel</button>
                <button type="submit">Convert lead</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
