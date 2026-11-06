/** Granting one person one bounded authority.
 *
 *  "May void a sale" is not how anybody in a pharmacy delegates. It is "may
 *  void a sale under twenty dollars, at Avondale, until the locum leaves, and
 *  anything larger needs me", and a system that can only say yes or no forces
 *  every one of those into a yes.
 *
 *  What follows from that is not stricter practice. It is that somebody hands
 *  out an administrator's login because it is the only thing that works, and
 *  from then on the audit trail says "admin" for everything and the controlled
 *  register cannot say who checked what. **A permission model that is too
 *  coarse does not make a pharmacy tighter; it makes its records false.**
 *
 *  So every grant carries its bounds on the same row: the capability, where,
 *  how much, how much in a day, whether a second signature is needed, which
 *  hours and days, and when it dies.
 */
import { useCallback, useEffect, useState } from "react";
import { Check, Info, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import Checkbox from "./Checkbox";
import Select from "./Select";
import { Figure, GhostRows } from "./Skeleton";
import { useConfirm } from "./Confirm";
import { EmptyRow } from "./Empty";
import { useToast } from "./Toast";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import Th from "./Th";
import DateField from "./DateField";

interface Capability {
  capability: string; name: string; roles: string[];
  /** What a figure would MEAN for this one, or empty where none would mean
   *  anything. See `permissions.BOUNDED`: a grant will store a ceiling
   *  against any capability, and only four acts have a figure in hand at the
   *  moment they happen. A ceiling typed against the others was saved, shown
   *  back, and weighed against nothing - so the fields are only offered
   *  where the server says a figure is real. */
  bounded_by?: string;
}
interface Grant {
  id: number; capability: string; allow: boolean;
  branch_id: number | null; branch: string;
  limit_value: number; daily_limit: number;
  escalates: boolean; dual_approval: boolean;
  hours: string; days: string; reason: string;
  expires_on: string | null; granted_by: string;
}
interface Standing {
  capability: string; name: string; allowed: boolean; why: string;
  role_grants_it: boolean; granted_by_name: boolean; denied_by_name: boolean;
}
interface Detail {
  user: { id: number; full_name: string; role: string; active: boolean };
  capabilities: Standing[]; grants: Grant[];
}
interface Person { id: number; full_name: string; role: string }
interface Branch { id: number; name: string }

const DAYS = ["M", "T", "W", "T", "F", "S", "S"];

export default function HqPermissions() {
  const [people, setPeople] = useState<Person[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [caps, setCaps] = useState<Capability[]>([]);
  const [who, setWho] = useState<number | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [adding, setAdding] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  useEffect(() => {
    Promise.all([
      api.get<Person[]>("/api/auth/users"),
      api.get<Branch[]>("/api/branches"),
      api.get<Capability[]>("/api/hq/capabilities"),
    ])
      .then(([p, b, c]) => {
        setPeople(p); setBranches(b); setCaps(c);
        if (p.length) setWho(p[0].id);
      })
      .catch((e) => toast.error(errorText(e)));
  }, []);

  /* The grants, as a list that can be added to before the server agrees.
   *
   * `detail` still holds the standing capabilities and whose record this is;
   * the hook holds the grants, which is the only part of it that gets rows
   * added and taken away. */
  const grantList = useOptimisticList<Grant>({
    enabled: !!who,
    load: async () => {
      if (!who) return [];
      const d = await api.get<Detail>(`/api/hq/users/${who}/permissions`);
      setDetail(d);
      return d.grants ?? [];
    },
    key: (g) => g.id,
  });
  const load = grantList.reload;

  useEffect(() => {
    if (!who) { setDetail(null); return; }
    grantList.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [who]);

  async function revoke(g: Grant) {
    const ok = await confirm({
      title: `Withdraw ${g.capability}?`,
      body: "The record of it stays. It was true while it stood, and an audit "
          + "asks about periods rather than about today.",
      confirmLabel: "Withdraw it",
      destructive: true,
    });
    if (!ok) return;
    // The row goes at once and comes back if the server refuses, which is what
    // the snapshot inside `remove` is for.
    await grantList.remove(g.id,
                           () => api.delete(`/api/hq/permissions/${g.id}`),
                           `${g.capability} withdrawn.`);
  }

  return (
    <>
      <div className="form-row">
        <div className="field span-6">
          <label>Whose authority</label>
          <Select value={String(who ?? "")} onChange={(v) => setWho(Number(v))}
            options={people.map((p) => ({
              value: String(p.id), label: `${p.full_name}: ${p.role}` }))} />
        </div>
        <div className="field span-6" style={{ alignSelf: "end" }}>
          <button className="btn primary" onClick={() => setAdding(true)}
                  disabled={!who}><Check size={14} weight="bold" /> 
            Grant something
          </button>
        </div>
      </div>

      {/* SCOPED LOADING.
          Both section headings, the sentence about what a permission check is
          for, and every column head in both tables are written here and read
          the same for whoever is picked in the box above. They used to be
          replaced wholesale by a grey table, so switching person blanked the
          page and rebuilt it. Now only the grants and the answers pulse. */}
      <>
          {(!detail || grantList.items.length > 0) && (
            <>
              <h4 className="cu-section">Granted by name</h4>
              <div className="dt-scroll">
                <table className="dt">
                  <thead>
                    <tr>
                      <Th>Capability</Th><Th>Where</Th>
                      <Th className="num">Ceiling</Th>
                      <Th>When</Th><Th>Until</Th><Th>Why</Th>
                      <th className="actions" />
                    </tr>
                  </thead>
                  {!detail ? (
                    <GhostRows cols={7} rows={3}
                               widths={["70%", "60%", "50%", "60%", "50%", "80%", "40%"]} />
                  ) : (
                  <tbody>
                    {grantList.items.map((g) => (
                      <tr key={g.id}
                          className={`${g.allow ? "" : "row-danger"} ${rowClass(grantList.stateOf(g))}`.trim() || undefined}>
                        <td>
                          <b>{g.capability}</b>
                          {!g.allow && (
                            <div><span className="badge bad">
                              Prevented. Beats any grant
                            </span></div>
                          )}
                          {g.dual_approval && (
                            <div><span className="badge warn">
                              Never alone
                            </span></div>
                          )}
                        </td>
                        <td>{g.branch || <span className="muted">Anywhere</span>}</td>
                        <td className="num mono">
                          {g.limit_value ? money(g.limit_value)
                            : <span className="muted">None</span>}
                          {g.daily_limit > 0 && (
                            <div className="muted small">
                              {money(g.daily_limit)}/day
                            </div>
                          )}
                          {g.limit_value > 0 && !g.escalates && (
                            <div className="muted small">cannot be approved up</div>
                          )}
                          {/* A FIGURE ALREADY SAVED AGAINST AN ACT THAT
                              CANNOT WEIGH IT. New grants are refused one,
                              but a pharmacy may have set these before the
                              server knew the difference, and the figure
                              beside them has been read as a bound that was
                              holding. Said here rather than hidden: the
                              number is real, what it does is nothing. */}
                          {(g.limit_value > 0 || g.daily_limit > 0)
                            && !caps.find((c) => c.capability === g.capability)
                                    ?.bounded_by && (
                            <div><span className="badge warn">
                              Not weighed. This act has no amount
                            </span></div>
                          )}
                        </td>
                        <td className="small">
                          {g.days || g.hours
                            ? <>{g.days}{g.days && g.hours && " · "}{g.hours}</>
                            : <span className="muted">Any time</span>}
                        </td>
                        <td>
                          {g.expires_on ? fmtDate(g.expires_on)
                            : <span className="muted">Standing</span>}
                        </td>
                        <td className="wrap muted small">
                          {g.reason}
                          {g.granted_by && (
                            <div>by {g.granted_by}</div>
                          )}
                        </td>
                        <td className="actions">
                          <button className="btn ghost sm"
                                  onClick={() => revoke(g)}>Withdraw</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  )}
                </table>
              </div>
            </>
          )}

          <h4 className="cu-section">
            Everything <Figure ready={!!detail} w="16ch">{detail?.user.full_name}</Figure>{" "}
            may and may not do
          </h4>
          <p className="muted small">
            <Info size={13} /> A permission check that can only say no is one
            nobody can administer. The question asked at a counter is never
            "am I allowed". It is "who do I ask, and why not".
          </p>
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr><Th>Can they</Th><Th>Answer</Th><Th>Why</Th></tr>
              </thead>
              {!detail ? (
                <GhostRows cols={3} rows={6} secondLine={[0]}
                           widths={["70%", "30%", "80%"]} />
              ) : (
              <tbody>
                {detail.capabilities.length === 0 && (
                  <EmptyRow cols={3} title="No capabilities are defined here">
                    This answers what a person may do by listing every capability and
                    the reason for each answer. With none defined there is nothing to
                    answer, which is a setup matter rather than a person with no
                    access.
                  </EmptyRow>
                )}
                {detail.capabilities.map((c) => (
                  <tr key={c.capability}>
                    <td>
                      <b>{c.name}</b>
                      <div className="muted small mono">{c.capability}</div>
                    </td>
                    <td>
                      <span className={`badge ${c.allowed ? "ok" : "muted"}`}>
                        {c.allowed ? "yes" : "no"}
                      </span>
                      {c.denied_by_name && (
                        <div><span className="badge bad">By name</span></div>
                      )}
                      {c.granted_by_name && !c.role_grants_it && (
                        <div><span className="badge warn">By name</span></div>
                      )}
                    </td>
                    <td className="wrap muted small">{c.why}</td>
                  </tr>
                ))}
              </tbody>
              )}
            </table>
          </div>
      </>

      {adding && who && (
        <GrantForm userId={who} caps={caps} branches={branches}
          onClose={() => setAdding(false)}
          onSubmit={async (body) => {
            // Closed here, and the row is in the table before the request
            // leaves. The form only knows what was typed; the list is what can
            // show it and take it back.
            setAdding(false);
            const named = caps.find((c) => c.capability === body.capability);
            const draft = {
              ...body,
              branch: branches.find((b) => b.id === body.branch_id)?.name ?? "",
              granted_by: "",
            } as unknown as Grant;
            const ok = await grantList.create(
              draft,
              () => api.post<Grant>(`/api/hq/users/${who}/permissions`, body),
              `${named?.name ?? body.capability} granted.`);
            if (!ok) setAdding(true);
          }} />
      )}
    </>
  );
}

function GrantForm({ userId, caps, branches, onClose, onSubmit }: {
  userId: number; caps: Capability[]; branches: Branch[];
  onClose: () => void;
  /** Hands the body to whoever owns the list. See the note on the mount. */
  onSubmit: (body: Record<string, unknown>) => void | Promise<void>;
}) {
  const [f, setF] = useState({
    capability: caps[0]?.capability ?? "", allow: true,
    branch_id: "", limit_value: "", daily_limit: "",
    escalates: true, dual_approval: false,
    hours: "", days: "", reason: "", expires_on: "",
  });
  const [days, setDays] = useState<boolean[]>(Array(7).fill(true));
  const toast = useToast();
  const chosen = caps.find((c) => c.capability === f.capability);
  /** What a figure means for the chosen capability, or empty where none
   *  would. Drives whether a ceiling is asked for at all. */
  const bound = chosen?.bounded_by ?? "";

  async function save() {
    await onSubmit({
      ...f,
      branch_id: f.branch_id ? Number(f.branch_id) : null,
      // Nought where the capability has no figure. The inputs are hidden
      // there, but a figure typed before the capability was changed would
      // otherwise be saved against an act that can never weigh it.
      limit_value: bound ? Number(f.limit_value) || 0 : 0,
      daily_limit: bound ? Number(f.daily_limit) || 0 : 0,
      // "MTWTFSS" with a dash for a day off, which is what the server
      // reads. Every day on is sent as blank — a grant with no day
      // restriction should not carry one.
      days: days.every(Boolean) ? ""
        : days.map((on, i) => (on ? DAYS[i] : "-")).join(""),
      expires_on: f.expires_on || null,
    });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>{f.allow ? "Grant an authority" : "Prevent something"}</h2>
        {chosen && (
          <p className="muted">
            {chosen.name}. Held already by: {chosen.roles.join(", ")}.
          </p>
        )}

        <div className="form-row">
          <div className="field span-8">
            <label>What</label>
            <Select value={f.capability}
              onChange={(v) => setF((x) => ({ ...x, capability: v }))}
              options={caps.map((c) => ({
                value: c.capability, label: `${c.name} (${c.capability})` }))} />
          </div>
          <div className="field span-4">
            <label>Direction</label>
            <Select value={f.allow ? "allow" : "deny"}
              onChange={(v) => setF((x) => ({ ...x, allow: v === "allow" }))}
              options={[
                { value: "allow", label: "Allow them to" },
                { value: "deny", label: "Prevent them from" },
              ]} />
            <span className="hint">
              A denial beats every grant, including the one their role gives.
              Or nobody could rely on a denial meaning anything.
            </span>
          </div>

          <div className="field span-6">
            <label>Where</label>
            <Select value={f.branch_id}
              onChange={(v) => setF((x) => ({ ...x, branch_id: v }))}
              options={[{ value: "", label: "Every branch" },
                        ...branches.map((b) => ({
                          value: String(b.id), label: b.name }))]} />
            <span className="hint">
              A manager who may authorise a write-off at Avondale should not
              thereby authorise one in Bulawayo.
            </span>
          </div>
          {bound ? (
            <>
              <div className="field span-3">
                <label>Ceiling <span className="muted">optional</span></label>
                <input type="number" step="0.01" value={f.limit_value}
                  disabled={!f.allow}
                  onChange={(e) => setF((x) => ({ ...x, limit_value: e.target.value }))}
                  placeholder="0.00" />
                <span className="hint">
                  Weighed against {bound}. Nought means no ceiling.
                </span>
              </div>
              <div className="field span-3">
                <label>In a day <span className="muted">optional</span></label>
                <input type="number" step="0.01" value={f.daily_limit}
                  disabled={!f.allow}
                  onChange={(e) => setF((x) => ({ ...x, daily_limit: e.target.value }))}
                  placeholder="0.00" />
                <span className="hint">
                  Four small voids in an afternoon is a pattern a per-act
                  ceiling cannot see.
                </span>
              </div>
            </>
          ) : f.capability ? (
            <div className="field span-6">
              <label>Ceiling</label>
              {/* SAID, RATHER THAN AN INPUT THAT GOES NOWHERE. There is no
                  figure in hand when this act happens, so a ceiling could
                  never be weighed against anything - and a field that saves
                  a number and then ignores it is worse than no field. */}
              <span className="hint">
                This one has no amount to weigh, so it cannot be capped. It is
                held or it is not. Hours, days, a branch and an expiry all
                still apply.
              </span>
            </div>
          ) : null}

          <div className="field span-6">
            <label>Hours <span className="muted">optional</span></label>
            <input value={f.hours} disabled={!f.allow} maxLength={20}
              onChange={(e) => setF((x) => ({ ...x, hours: e.target.value }))}
              placeholder="08:00-17:00" />
            <span className="hint">
              An authority that only exists during a shift cannot be used with
              somebody's card after they have gone home.
            </span>
          </div>
          <div className="field span-6">
            <label>Days</label>
            <div className="bulk-actions">
              {DAYS.map((d, i) => (
                <button key={i} type="button" disabled={!f.allow}
                  className={`btn sm ${days[i] ? "primary" : "ghost"}`}
                  onClick={() => setDays((cur) =>
                    cur.map((on, n) => (n === i ? !on : on)))}>
                  {d}
                </button>
              ))}
            </div>
          </div>

          <div className="field span-12">
            <Checkbox checked={f.dual_approval} onChange={(v) =>
              setF((x) => ({ ...x, dual_approval: v }))}>
              Never alone. A second named person every time, whatever the
              amount.
            </Checkbox>
            <Checkbox checked={f.escalates} onChange={(v) =>
              setF((x) => ({ ...x, escalates: v }))}>
              Over the ceiling, somebody senior may approve it.{" "}
              <span className="muted">
                Off means it cannot be approved up at all. A refusal that
                cannot be escalated is one people work around.
              </span>
            </Checkbox>
          </div>

          <div className="field span-6">
            <label>Until <span className="muted">optional</span></label>
            <DateField value={f.expires_on}
              onChange={(e) => setF((x) => ({ ...x, expires_on: e.target.value }))} />
            <span className="hint">A locum's authority should die with the locum.</span>
          </div>
          <div className="field span-6">
            <label>Why</label>
            <input value={f.reason} maxLength={300}
              onChange={(e) => setF((x) => ({ ...x, reason: e.target.value }))}
              placeholder="Covers the till on Saturdays" />
            <span className="hint">
              These are reviewed exactly when something has gone wrong.
            </span>
          </div>
        </div>

        <div className="modal-actions">
          <BusyButton className={`btn ${f.allow ? "primary" : "danger"}`}
            onClick={save} disabled={!f.capability || !f.reason.trim()}
            busyLabel="Saving…">
            {f.allow ? "Grant it" : "Prevent it"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
