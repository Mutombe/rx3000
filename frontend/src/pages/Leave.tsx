/** Who has asked for time off, and who has had an answer.
 *
 *  AN UNANSWERED REQUEST IS A REFUSAL NOBODY TOOK RESPONSIBILITY FOR.
 *
 *  That is the whole reason this screen is ordered by when the leave STARTS
 *  rather than by when it was asked for. A request for next March can sit
 *  there; one for Monday cannot, and a request answered on Tuesday for a
 *  Monday has been refused in practice while everybody involved believes it
 *  is still open.
 *
 *  AND WHO DECIDED IS WRITTEN DOWN. Leave is the commonest source of a labour
 *  dispute in a small business, and "she said I could" against "I never
 *  agreed to that" is unanswerable a month later unless the system recorded
 *  it at the time. So a decision carries a person and a note, and the note is
 *  offered rather than demanded - a required justification is a field that
 *  gets filled with a full stop.
 */
import { useEffect, useState } from "react";
import Pagination, { Paged } from "../components/Pagination";
import { useNavigate } from "react-router-dom";
import { Check, Plus, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate } from "../api";
import { Figure, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import { EmptyRow } from "../components/Empty";
import Field, { FormRow } from "../components/Field";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import ModalClose from "../components/ModalClose";
import { useCan } from "../session";
import DateField from "../components/DateField";

interface Ask {
  id: number; employee_id: number; name: string; leave_type: string;
  paid: boolean | null; from_date: string; to_date: string; days: number;
  reason: string; status: string;
  decided_by: string; decided_at: string; decision_note: string;
}
interface Kind {
  id: number; name: string; code: string; days_per_year: number;
  days_per_month: number; paid: boolean; half_pay_days: number;
  accrues_monthly: boolean; carry_over_days: number;
  needs_evidence: boolean; note: string;
}
interface Person { id: number; name: string }

const STANDING: Record<string, { label: string; cls: string }> = {
  requested: { label: "Waiting on a decision", cls: "tone-warn" },
  approved: { label: "Approved", cls: "tone-ok" },
  declined: { label: "Declined", cls: "tone-danger" },
  cancelled: { label: "Cancelled", cls: "muted" },
  taken: { label: "Taken", cls: "muted" },
};

export default function Leave() {
  /** WHETHER THE WRITE CONTROLS ARE DRAWN AT ALL.
   *
   *  This screen opens on `hr.view`, which the client's
   *  accountants hold so they can read the HR numbers. They may
   *  not record a leave request, and the server refuses it whatever is on
   *  screen - so the button is not offered. A control that always
   *  says no is read as the software being broken.
   */
  const mayChange = useCan("hr.manage");
  const [asks, setAsks] = useState<Ask[] | null>(null);
  const [meta, setMeta] = useState<Paged<Ask> | null>(null);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [people, setPeople] = useState<Person[]>([]);
  const [status, setStatus] = useState("requested");
  const [loading, setLoading] = useState(true);
  const [asking, setAsking] = useState(false);
  const [deciding, setDeciding] = useState<Ask | null>(null);
  const toast = useToast();
  const go = useNavigate();

  function load() {
    setLoading(true);
    const p = new URLSearchParams();
    if (status) p.set("status", status);
    p.set("page", String(page));
    p.set("per_page", String(perPage));
    api.get<Paged<Ask>>(`/api/hr/leave?${p.toString()}`)
      .then((a) => { setAsks(a.items); setMeta(a); })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, [status, page, perPage]);

  /* BACK TO PAGE ONE WHEN THE FILTER CHANGES. Switching to "declined" while
     standing on page three asks for page three of the declined requests,
     which is usually empty - and an empty screen reads as "none of those". */
  useEffect(() => { setPage(1); }, [status]);

  useEffect(() => {
    api.get<{ types: Kind[] }>("/api/hr/leave-types")
      .then((a) => setKinds(a.types)).catch(() => setKinds([]));
    api.get<{ items: Person[] }>("/api/hr/employees?per_page=500")
      .then((a) => setPeople(a.items)).catch(() => setPeople([]));
  }, []);

  const rows = asks ?? [];
  const today = new Date().toISOString().slice(0, 10);
  const started = rows.filter(
    (a) => a.status === "requested" && a.from_date <= today);

  return (
    <>
      <PageHead
        title="Leave"
        hint={<>
          Ordered by when the leave starts, not by when it was asked for. A
          request for next March can wait; one for Monday cannot, and a
          request answered after the day it was for has been refused in
          practice without anybody saying so. Who decided is recorded against
          the request, because "she said I could" is unanswerable a month
          later otherwise.
        </>}
        count={<Figure ready={!loading} w="8ch">
          {asks && `${rows.length} request(s)`}
        </Figure>}
        primary={mayChange ? (
          <button className="btn primary" onClick={() => setAsking(true)}>
            <Plus size={14} weight="bold" /> Record a request
          </button>
        ) : undefined}
      />
      <SectionNav tabs={HR_TABS} end="/people" />

      {kinds.length === 0 && (
        <p className="alert warn">
          No kinds of leave have been set up, so nothing can be accrued or
          counted against a balance. Zimbabwe's statutory minima are a
          starting point rather than the answer — one month's annual leave,
          ninety days' sick on full pay and ninety on half, and ninety-eight
          days' maternity — because a pharmacy's own contracts sit on top of
          them. Add them below as this pharmacy actually grants them.
        </p>
      )}

      {/* LEAVE THAT HAS ALREADY STARTED AND IS STILL UNANSWERED. The person
          is either at work when they expected not to be, or absent without
          an approval. Both are worse than a decision either way. */}
      {started.length > 0 && (
        <p className="alert danger">
          {started.length === 1
            ? `${started[0].name}'s leave has already started`
            : `${started.length} people's leave has already started`}
          {" "}and nobody has answered. They are either at work when they
          expected not to be, or away without an approval on record.
        </p>
      )}

      <div className="dt-filters">
        <span className="filter-dim">
          <Select
            value={status}
            onChange={setStatus}
            ariaLabel="Which requests"
            clearable
            placeholder="Everything"
            options={[
              { value: "requested", label: "Waiting on a decision" },
              { value: "approved", label: "Approved" },
              { value: "declined", label: "Declined" },
              { value: "taken", label: "Taken" },
              { value: "", label: "Everything" },
            ]}
          />
        </span>
        <span className="muted dt-count">
          Soonest first
          {" "}
          <InfoHint label="How the days are counted">
            The number of days is stored on the request rather than worked out
            from the dates, because which days a pharmacy treats as working
            days is a local fact and a public holiday here is sometimes
            declared at a week's notice. The span is offered as a starting
            figure and can be corrected.
          </InfoHint>
        </span>
      </div>

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Who</Th>
              <Th>Kind</Th>
              <Th>When</Th>
              <Th className="num">Days</Th>
              <Th>Why</Th>
              <Th>Standing</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {loading && !asks && <GhostTableRows cols={7} rows={6} />}
            {!loading && rows.length === 0 && (
              <EmptyRow
                cols={7}
                title={status === "requested"
                  ? "Nothing is waiting on a decision"
                  : "No requests match that"}
              >
                {status === "requested"
                  ? "Every request on file has had an answer, which is the "
                    + "state this screen exists to keep it in."
                  : "The filter above narrows by what was decided."}
              </EmptyRow>
            )}
            {rows.map((a) => (
              <tr key={a.id}>
                <td>
                  <button className="btn-link"
                          onClick={() => go(`/people/${a.employee_id}`)}>
                    <b>{a.name}</b>
                  </button>
                </td>
                <td>
                  {a.leave_type}
                  {a.paid === false && (
                    <div className="tone-warn sub">
                      unpaid — comes off the basic on the payroll
                    </div>
                  )}
                </td>
                <td>
                  {fmtDate(a.from_date)} to {fmtDate(a.to_date)}
                  {a.status === "requested" && a.from_date <= today && (
                    <div className="tone-danger sub">already started</div>
                  )}
                </td>
                <td className="num">{a.days.toFixed(1)}</td>
                <td>
                  {a.reason || <span className="muted">no reason given</span>}
                </td>
                <td>
                  <span className={STANDING[a.status]?.cls ?? ""}>
                    {STANDING[a.status]?.label ?? a.status}
                  </span>
                  {a.decided_by && (
                    <div className="muted sub">
                      by {a.decided_by}
                      {a.decision_note && <> — {a.decision_note}</>}
                    </div>
                  )}
                </td>
                <td className="actions">
                  {a.status === "requested" && (
                    <button className="btn small"
                            onClick={() => setDeciding(a)}>
                      Answer it
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {meta && (
        <Pagination
          meta={meta}
          noun="request"
          onPage={setPage}
          onPerPage={(n) => { setPerPage(n); setPage(1); }}
        />
      )}

      {/* ---- the kinds of leave this pharmacy grants -------------------- */}
      <section className="dec-group">
        <h3>
          Kinds of leave ({kinds.length})
          {" "}
          <InfoHint label="Why these are not built in">
            Statutory minima are a floor, and a pharmacy's own contracts sit
            on top of them — study leave, compassionate leave, a longer annual
            entitlement for senior staff. Shipping a fixed list would mean
            every pharmacy with its own terms could not record them.
          </InfoHint>
          <LeaveTypeButton onSaved={(says) => {
            toast.ok(says);
            api.get<{ types: Kind[] }>("/api/hr/leave-types")
              .then((r) => setKinds(r.types));
          }} />
        </h3>
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <Th>Name</Th>
                <Th className="num">Days a year</Th>
                <Th>Paid</Th>
                <Th>How it builds up</Th>
                <Th className="num">Carried over</Th>
              </tr>
            </thead>
            <tbody>
              {kinds.length === 0 && (
                <EmptyRow cols={5} title="None set up yet">
                  Add annual, sick, maternity and whatever else this pharmacy
                  grants, as it actually grants them.
                </EmptyRow>
              )}
              {kinds.map((k) => (
                <tr key={k.id}>
                  <td>
                    <b>{k.name}</b>
                    {k.needs_evidence && (
                      <div className="muted sub">
                        needs a note or certificate
                      </div>
                    )}
                  </td>
                  <td className="num">{k.days_per_year}</td>
                  <td>
                    {k.paid ? "Full pay" : "Unpaid"}
                    {k.half_pay_days > 0 && (
                      <div className="muted sub">
                        then {k.half_pay_days} days at half pay
                      </div>
                    )}
                  </td>
                  <td>
                    {k.accrues_monthly
                      ? `${k.days_per_month.toFixed(2)} days a month from the `
                        + "start date"
                      : "granted in full"}
                  </td>
                  <td className="num">
                    {k.carry_over_days > 0
                      ? k.carry_over_days
                      : <span className="muted">nothing carries over</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {asking && (
        <AskForm
          people={people}
          kinds={kinds}
          onClose={() => setAsking(false)}
          onSaved={(says) => {
            setAsking(false);
            toast.ok(says);
            load();
          }}
        />
      )}
      {deciding && (
        <DecideForm
          ask={deciding}
          onClose={() => setDeciding(null)}
          /* THE ROW ANSWERS BEFORE THE SERVER DOES.
           *
           * Approving leave is done in a sitting: a manager opens this on a
           * Monday with eleven requests waiting and answers all eleven. A
           * round trip between each one turns that into a minute of watching
           * a dialog close and a table redraw - and on the default filter
           * every answered row is leaving the screen anyway.
           *
           * So the row goes now. If the server refuses - and it does, for a
           * request somebody else decided in another window - `load()` puts
           * the real list back and the toast says what happened. The screen
           * is never quietly wrong: it is showing an intention, and then an
           * outcome. */
          onDeciding={(decision) => {
            setDeciding(null);
            setAsks((was) => was && (status === "requested"
              ? was.filter((a) => a.id !== deciding.id)
              : was.map((a) => (a.id === deciding.id
                  ? { ...a, status: decision } : a))));
            setMeta((was) => (was && status === "requested"
              ? { ...was, total: Math.max(0, was.total - 1) } : was));
          }}
          onSaved={(says) => toast.ok(says)}
          onFailed={load}
        />
      )}
    </>
  );
}

function AskForm({ people, kinds, onClose, onSaved }: {
  people: Person[]; kinds: Kind[];
  onClose: () => void; onSaved: (says: string) => void;
}) {
  const today = new Date().toISOString().slice(0, 10);
  const [f, setF] = useState({
    employee_id: "", leave_type_id: "",
    from_date: today, to_date: today, days: "", reason: "",
  });
  const toast = useToast();

  /* The span is OFFERED, not imposed. It counts weekends, and which days a
     pharmacy works is a local fact - so the figure is editable and says
     where it came from. */
  const span = f.from_date && f.to_date
    ? Math.max(0, Math.round(
        (new Date(f.to_date).getTime() - new Date(f.from_date).getTime())
        / 86400000) + 1)
    : 0;

  async function save() {
    try {
      const res = await api.post<{ says: string }>("/api/hr/leave", {
        employee_id: Number(f.employee_id),
        leave_type_id: f.leave_type_id ? Number(f.leave_type_id) : null,
        from_date: f.from_date,
        to_date: f.to_date,
        days: Number(f.days || span),
        reason: f.reason,
      });
      onSaved(res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="ask-title" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <div>
            <h2 id="ask-title">Record a leave request</h2>
            <p className="muted">
              It is logged as waiting on a decision, and stays in the diary
              until somebody answers it.
            </p>
          </div>
        </div>
        <div>
          <FormRow>
            <Field label="Who" span={6} required>
              <Select
                value={f.employee_id}
                onChange={(v) => setF({ ...f, employee_id: v })}
                ariaLabel="Which employee"
                searchable
                placeholder="Pick a person"
                options={people.map((p) =>
                  ({ value: String(p.id), label: p.name }))}
              />
            </Field>
            <Field label="Kind of leave" span={6}>
              <Select
                value={f.leave_type_id}
                onChange={(v) => setF({ ...f, leave_type_id: v })}
                ariaLabel="Kind of leave"
                clearable
                placeholder={kinds.length ? "Pick one" : "None set up yet"}
                options={kinds.map((k) =>
                  ({ value: String(k.id), label: k.name }))}
              />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="From" span={4} required>
              <DateField value={f.from_date}
                     onChange={(e) =>
                       setF({ ...f, from_date: e.target.value })} />
            </Field>
            <Field label="To" span={4} required>
              <DateField value={f.to_date}
                     onChange={(e) => setF({ ...f, to_date: e.target.value })} />
            </Field>
            <Field
              label="Working days"
              span={4}
              hint={span
                ? `That span is ${span} day(s) including weekends — correct it `
                  + "to the days actually worked"
                : "The days this costs the pharmacy"}
            >
              <input type="number" step="0.5" className="num"
                     value={f.days}
                     placeholder={span ? String(span) : ""}
                     onChange={(e) => setF({ ...f, days: e.target.value })} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Why" span={12}>
              <input value={f.reason}
                     onChange={(e) => setF({ ...f, reason: e.target.value })} />
            </Field>
          </FormRow>
        </div>
        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Recording…"
                      disabled={!f.employee_id} onClick={save}>
            Record it
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** Approving or declining, with who decided it kept.
 *
 *  TWO BUTTONS, NOT A DROPDOWN AND A SAVE. The decision is the whole dialog
 *  and burying it in a select means somebody can press Save having chosen
 *  nothing.
 */
function DecideForm({ ask, onClose, onDeciding, onSaved, onFailed }: {
  ask: Ask;
  onClose: () => void;
  /** Called the instant the decision is made, before the request goes.
   *  The list acts on this; the two callbacks below report what became
   *  of it. */
  onDeciding: (decision: string) => void;
  onSaved: (says: string) => void;
  /** The server refused. Whatever the list did on `onDeciding` has to be
   *  undone, and the only honest way to undo it is to ask again. */
  onFailed: () => void;
}) {
  const [note, setNote] = useState("");
  const toast = useToast();

  async function decide(decision: string) {
    // The screen moves first. See the note at the call site.
    onDeciding(decision);
    try {
      const res = await api.post<{ says: string }>(
        `/api/hr/leave/${ask.id}/decide`, { decision, note });
      onSaved(res.says);
    } catch (e) {
      toast.error(errorText(e, `${ask.name}'s leave was not ${decision}.`));
      onFailed();
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="dec-title" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <div>
            <h2 id="dec-title">{ask.name}: {ask.days.toFixed(1)} day(s)</h2>
            <p className="muted">
              {ask.leave_type}, {fmtDate(ask.from_date)} to
              {" "}{fmtDate(ask.to_date)}
              {ask.reason && <> — {ask.reason}</>}
            </p>
          </div>
        </div>
        <div>
          {ask.paid === false && (
            <p className="alert warn">
              This is unpaid leave, so the days come off the basic on the next
              payroll. Allowances are not pro-rated.
            </p>
          )}
          <FormRow>
            <Field label="A note, if there is one" span={12}
                   hint="Kept against the request with your name and the time.
                         Leave is the commonest source of a labour dispute and
                         this is the record of it.">
              <input value={note} onChange={(e) => setNote(e.target.value)}
                     placeholder="Cover arranged with the Friday locum" />
            </Field>
          </FormRow>
        </div>
        <div className="modal-actions">
          <BusyButton className="btn ghost" busyLabel="Saving…"
                      onClick={() => decide("declined")}>
            <X size={14} weight="bold" /> Decline it
          </BusyButton>
          <BusyButton className="btn primary" busyLabel="Saving…"
                      onClick={() => decide("approved")}>
            <Check size={14} weight="bold" /> Approve it
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** Adding a kind of leave, from the heading it belongs under. */
function LeaveTypeButton({ onSaved }: { onSaved: (says: string) => void }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({
    name: "", code: "", days_per_year: "", paid: true,
    half_pay_days: "", accrues_monthly: true, carry_over_days: "",
    needs_evidence: false, note: "",
  });
  const toast = useToast();

  async function save() {
    try {
      const res = await api.post<{ says: string }>("/api/hr/leave-types", {
        name: f.name, code: f.code,
        days_per_year: Number(f.days_per_year || 0),
        paid: f.paid,
        half_pay_days: Number(f.half_pay_days || 0),
        accrues_monthly: f.accrues_monthly,
        carry_over_days: Number(f.carry_over_days || 0),
        needs_evidence: f.needs_evidence,
        note: f.note,
      });
      setOpen(false);
      onSaved(res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <>
      <button className="btn small" onClick={() => setOpen(true)}>
        <Plus size={12} weight="bold" /> Add a kind
      </button>
      {open && (
        <div className="modal-backdrop" role="dialog" aria-modal="true"
             onClick={() => setOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setOpen(false)} />
            <div className="attach-head">
              <div>
                <h2>A kind of leave</h2>
                <p className="muted">
                  As this pharmacy actually grants it, not as the statute
                  floor says.
                </p>
              </div>
            </div>
            <div>
              <FormRow>
                <Field label="Name" span={8} required>
                  <input value={f.name}
                         onChange={(e) => setF({ ...f, name: e.target.value })}
                         placeholder="Annual leave, sick leave, compassionate" />
                </Field>
                <Field label="Short code" span={4}>
                  <input value={f.code}
                         onChange={(e) => setF({ ...f, code: e.target.value })}
                         placeholder="ANN" />
                </Field>
              </FormRow>
              <FormRow>
                <Field label="Days a year" span={4} required>
                  <input type="number" step="0.5" className="num"
                         value={f.days_per_year}
                         onChange={(e) =>
                           setF({ ...f, days_per_year: e.target.value })} />
                </Field>
                <Field label="Days at half pay after that" span={4}
                       hint="Sick leave here is ninety full then ninety half">
                  <input type="number" step="1" className="num"
                         value={f.half_pay_days}
                         onChange={(e) =>
                           setF({ ...f, half_pay_days: e.target.value })} />
                </Field>
                <Field label="Days that carry over" span={4}>
                  <input type="number" step="0.5" className="num"
                         value={f.carry_over_days}
                         onChange={(e) =>
                           setF({ ...f, carry_over_days: e.target.value })} />
                </Field>
              </FormRow>
              <div className="check-stack">
                <label className="check-row">
                  <input type="checkbox" checked={f.paid}
                         onChange={(e) =>
                           setF({ ...f, paid: e.target.checked })} />
                  <span>Paid at full pay</span>
                </label>
                <label className="check-row">
                  <input type="checkbox" checked={f.accrues_monthly}
                         onChange={(e) =>
                           setF({ ...f, accrues_monthly: e.target.checked })} />
                  <span>
                    Builds up month by month from the start date, rather than
                    being granted in full
                  </span>
                </label>
                <label className="check-row">
                  <input type="checkbox" checked={f.needs_evidence}
                         onChange={(e) =>
                           setF({ ...f, needs_evidence: e.target.checked })} />
                  <span>Needs a note or certificate</span>
                </label>
              </div>
            </div>
            <div className="modal-actions">
              <button className="btn ghost" onClick={() => setOpen(false)}>
                Cancel
              </button>
              <BusyButton className="btn primary" busyLabel="Saving…"
                          disabled={!f.name.trim()} onClick={save}>
                Add it
              </BusyButton>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
