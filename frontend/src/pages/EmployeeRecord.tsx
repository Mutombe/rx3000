/** One person's whole employment record.
 *
 *  THE SALARY IS THE PART THAT NEEDED THINKING ABOUT.
 *
 *  Two audiences reach this screen. A manager renewing a certificate or
 *  recording a sick note has `hr.manage` and must not see what anybody earns;
 *  whoever runs payroll has `hr.payroll` and must. One screen, and the
 *  difference cannot be a blank space - a salary card that renders empty
 *  reads as an employee nobody has got round to paying, and somebody will
 *  "fix" it by entering a figure.
 *
 *  So the server withholds the figures and SAYS it withheld them, and this
 *  screen prints that sentence where the money would have been.
 *
 *  AND THE HISTORY IS NOT AN AUDIT LOG, IT IS THE FEATURE. A salary is never
 *  edited here; a new row is added with a date it starts from. Asked in March
 *  why February's payslip said what it said, "the field currently reads 900"
 *  is not an answer - and a back-dated payroll is then right by construction
 *  rather than by somebody remembering to put the old figure back first.
 */
import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { CurrencyDollar, PencilSimple, Plus, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import { Block, Figure } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import Field, { FormRow } from "../components/Field";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import ModalClose from "../components/ModalClose";
import EmployeeForm, { BLANK, Draft } from "../components/EmployeeForm";
import DateField from "../components/DateField";

interface Pay {
  id: number; effective_from: string; currency_code: string;
  frequency: string; basic: number; housing_allowance: number;
  transport_allowance: number; other_allowance: number;
  other_allowance_label: string;
  pension_employee_pct: number; pension_employer_pct: number;
  union_dues: number; medical_aid_employee: number;
  medical_aid_employer: number; gross: number;
  reason: string; set_by: string; set_at: string;
}
interface Balance {
  leave_type_id: number; leave_type: string; paid: boolean;
  earned: number; taken: number; left: number; how: string;
}
interface Record_ extends Draft {
  id: number; employee_number: string; name: string; legal_name: string;
  branch: string; reports_to: string; username: string;
  how_long: string; certificate_says: string;
  certificate_state: "none" | "lapsed" | "expiring" | "valid";
  contract_says: string;
  pay: Pay | null; pay_history?: Pay[];
  pay_withheld?: string;
}

export default function EmployeeRecord() {
  const { id } = useParams();
  const [r, setR] = useState<Record_ | null>(null);
  const [balances, setBalances] = useState<Balance[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [raising, setRaising] = useState(false);
  const toast = useToast();
  const go = useNavigate();

  function load() {
    setLoading(true);
    api.get<Record_>(`/api/hr/employees/${id}`)
      .then(setR)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    api.get<{ balances: Balance[] }>(`/api/hr/employees/${id}/leave-balance`)
      .then((a) => setBalances(a.balances))
      .catch(() => setBalances([]));
  }

  useEffect(load, [id]);

  const maySeePay = !!r && r.pay_withheld === undefined;

  return (
    <>
      <PageHead
        eyebrow="Staff file"
        title={<Figure ready={!loading} w="18ch">{r?.name}</Figure>}
        sub={r ? <>{r.job_title || "no job title recorded"}
          {r.branch && <> · {r.branch}</>} · {r.how_long}</> : undefined}
        count={<Figure ready={!loading} w="10ch">{r?.employee_number}</Figure>}
        primary={r && (
          <button className="btn" onClick={() => setEditing(true)}>
            <PencilSimple size={14} weight="bold" /> Edit the record
          </button>
        )}
      />
      <SectionNav tabs={HR_TABS} end="/people" />

      {/* THE CERTIFICATE, AT THE TOP, WHEN IT IS WRONG. A lapsed certificate
          is not a detail on a record; it is a person who must not be behind
          the counter this morning. */}
      {r && r.certificate_state === "lapsed" && (
        <p className="alert danger">
          <Warning size={16} weight="fill" />
          <span>
            {r.name}'s {r.registration_body || "practising"} certificate
            {" "}{r.certificate_says.toLowerCase()}. They may not dispense
            until it is renewed, and the regulator acts against the pharmacy
            rather than the individual.
          </span>
        </p>
      )}
      {r && r.contract_says.startsWith("RAN OUT") && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            {r.contract_says}, and they are still recorded as working.
            Letting a fixed term lapse is itself a decision, and usually not
            the one anybody meant to take.
          </span>
        </p>
      )}

      <div className="rec-grid">
        {/* ---- who they are --------------------------------------------- */}
        <section className="rec-card">
          <h3>Who they are</h3>
          <dl className="rec-dl">
            <Line label="Full legal name" value={r?.legal_name}
                  ready={!loading}
                  missing="only a first and last name on file" />
            <Line label="National ID" value={r?.national_id} ready={!loading}
                  missing="no ID number recorded" />
            <Line label="Date of birth"
                  value={r?.date_of_birth ? fmtDate(r.date_of_birth) : ""}
                  ready={!loading} missing="no date of birth recorded" />
            <Line label="Phone" value={r?.phone} ready={!loading}
                  missing="no number on file" />
            <Line label="Email" value={r?.email} ready={!loading}
                  missing="no email on file" />
            <Line label="Where they live"
                  value={[r?.address, r?.town].filter(Boolean).join(", ")}
                  ready={!loading} missing="no address recorded" />
            <Line label="Signs in as" value={r?.username} ready={!loading}
                  missing="no login — they do not use the system" />
          </dl>
        </section>

        {/* ---- the job -------------------------------------------------- */}
        <section className="rec-card">
          <h3>The job</h3>
          <dl className="rec-dl">
            <Line label="Job title" value={r?.job_title} ready={!loading}
                  missing="no job title recorded" />
            <Line label="Department" value={r?.department} ready={!loading}
                  missing="not assigned to a department" />
            <Line label="Reports to" value={r?.reports_to} ready={!loading}
                  missing="nobody recorded above them" />
            <Line label="Engagement" value={r?.employment_type}
                  ready={!loading} missing="not recorded" />
            <Line label="Started"
                  value={r?.engaged_on ? fmtDate(r.engaged_on) : ""}
                  ready={!loading}
                  missing="no start date — leave cannot accrue without one" />
            <Line label="Probation"
                  value={r?.probation_ends_on
                    ? `ends ${fmtDate(r.probation_ends_on)}` : ""}
                  ready={!loading} missing="no probation recorded" />
            <Line label="Contract" value={r?.contract_says} ready={!loading}
                  tone={r?.contract_says.startsWith("RAN OUT")
                    ? "tone-danger" : ""} />
            <Line label="Standing" value={r?.status} ready={!loading} />
          </dl>
        </section>

        {/* ---- registration -------------------------------------------- */}
        <section className="rec-card">
          <h3>
            Professional registration
            {" "}
            <InfoHint label="Why this matters more than it looks">
              A pharmacist on a lapsed certificate may not dispense, and the
              regulator acts against the pharmacy, not the individual.
              Certificates here run to the calendar year, so they all expire
              on the same day — the whole dispensary can lapse at once.
            </InfoHint>
          </h3>
          <dl className="rec-dl">
            <Line label="Body" value={r?.registration_body} ready={!loading}
                  missing="not professionally registered" />
            <Line label="Number" value={r?.registration_number}
                  ready={!loading} missing="no registration number on file" />
            <Line label="Certificate" value={r?.certificate_says}
                  ready={!loading}
                  tone={r?.certificate_state === "lapsed" ? "tone-danger"
                    : r?.certificate_state === "expiring" ? "tone-warn" : ""} />
            <Line label="Qualifications" value={r?.qualifications}
                  ready={!loading} missing="none recorded" />
          </dl>
        </section>

        {/* ---- next of kin --------------------------------------------- */}
        <section className="rec-card">
          <h3>Next of kin</h3>
          <dl className="rec-dl">
            <Line label="Name" value={r?.next_of_kin} ready={!loading}
                  missing="NOT RECORDED — asked once, needed on the worst day"
                  tone={r && !r.next_of_kin ? "tone-warn" : ""} />
            <Line label="Phone" value={r?.next_of_kin_phone} ready={!loading}
                  missing="no number for them" />
            <Line label="Relationship" value={r?.next_of_kin_relationship}
                  ready={!loading} missing="not said" />
          </dl>
        </section>

        {/* ---- the money ----------------------------------------------- */}
        <section className="rec-card rec-wide">
          <h3>
            <CurrencyDollar size={15} weight="bold" /> What they are paid
            {" "}
            <InfoHint label="Why a salary is never edited">
              A new row is added with the date it starts from, and the old one
              is kept. A payroll has to be reproducible: asked in March why
              February's payslip said what it said, "the field currently reads
              900" is not an answer. It also makes a back-dated payroll right
              by construction instead of by somebody remembering to put the
              old figure back first.
            </InfoHint>
            {maySeePay && (
              <button className="btn small" onClick={() => setRaising(true)}>
                <Plus size={12} weight="bold" /> Set a new salary
              </button>
            )}
          </h3>

          {/* WITHHELD IS SAID, NOT LEFT BLANK. A blank salary card reads as
              an employee nobody has paid, and somebody would then enter a
              figure to "fix" it. */}
          {r?.pay_withheld && (
            <p className="alert">{r.pay_withheld}</p>
          )}

          {maySeePay && !r?.pay && (
            <p className="alert warn">
              <Warning size={16} weight="fill" />
              <span>
                No salary on record, so {r?.name} will not appear on a payroll.
                The run will name them and say why rather than leaving them
                off quietly — but they still will not be paid until a salary
                is set here.
              </span>
            </p>
          )}

          {maySeePay && r?.pay && (
            <>
              <div className="stat-row">
                <Stat label="Gross a month"
                      value={money(r.pay.gross, r.pay.currency_code)} big />
                <Stat label="Basic"
                      value={money(r.pay.basic, r.pay.currency_code)} />
                <Stat label="Allowances"
                      value={money(r.pay.housing_allowance
                        + r.pay.transport_allowance
                        + r.pay.other_allowance, r.pay.currency_code)} />
                <Stat label="Their pension"
                      value={r.pay.pension_employee_pct
                        ? `${r.pay.pension_employee_pct}% of basic`
                        : "none"} />
                <Stat label="In force since"
                      value={fmtDate(r.pay.effective_from)} />
              </div>

              {(r.pay_history?.length ?? 0) > 1 && (
                <div className="dt-scroll">
                  <table className="dt">
                    <thead>
                      <tr>
                        <Th>From</Th>
                        <Th className="num">Basic</Th>
                        <Th className="num">Allowances</Th>
                        <Th className="num">Gross</Th>
                        <Th>Why it changed</Th>
                        <Th>Set by</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {r.pay_history!.map((p, i) => (
                        <tr key={p.id} className={i === 0 ? "" : "is-off"}>
                          <td>
                            {fmtDate(p.effective_from)}
                            {i === 0 && <div className="muted sub">in force now</div>}
                          </td>
                          <td className="num">{money(p.basic, p.currency_code)}</td>
                          <td className="num">
                            {money(p.housing_allowance + p.transport_allowance
                              + p.other_allowance, p.currency_code)}
                          </td>
                          <td className="num"><b>{money(p.gross, p.currency_code)}</b></td>
                          <td>
                            {p.reason
                              || <span className="muted">no reason recorded</span>}
                          </td>
                          <td>
                            {p.set_by
                              || <span className="muted">not recorded</span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>

        {/* ---- leave --------------------------------------------------- */}
        <section className="rec-card rec-wide">
          <h3>
            Leave
            {" "}
            <InfoHint label="How this is worked out">
              Accrued from the start date rather than granted in full on the
              first of January. Somebody who started in October has not earned
              a month off by Christmas, and a system that says they have will
              be quoted back at the pharmacy.
            </InfoHint>
          </h3>
          {balances === null && <Block h={72} round="md" />}
          {balances?.length === 0 && (
            <p className="alert">
              No kinds of leave have been set up yet, so nothing can be
              accrued or counted. Zimbabwe's statutory minima are a starting
              point rather than the answer, because a pharmacy's own contracts
              sit on top of them.
            </p>
          )}
          {!!balances?.length && (
            <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Kind</Th>
                    <Th className="num">Earned</Th>
                    <Th className="num">Taken</Th>
                    <Th className="num">Left</Th>
                    <Th>How it accrues</Th>
                  </tr>
                </thead>
                <tbody>
                  {balances.map((b) => (
                    <tr key={b.leave_type_id}>
                      <td>
                        <b>{b.leave_type}</b>
                        {!b.paid && <div className="muted sub">unpaid</div>}
                      </td>
                      <td className="num">{b.earned.toFixed(1)}</td>
                      <td className="num">{b.taken.toFixed(1)}</td>
                      <td className="num">
                        <b className={b.left < 0 ? "tone-danger" : ""}>
                          {b.left.toFixed(1)}
                        </b>
                        {b.left < 0 && (
                          <div className="tone-danger sub">
                            more taken than earned
                          </div>
                        )}
                      </td>
                      <td className="muted">{b.how}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {editing && r && (
        <EmployeeForm
          employeeId={r.id}
          existing={{ ...BLANK, ...r } as Draft}
          onClose={() => setEditing(false)}
          onSaved={(_m, says) => {
            setEditing(false);
            toast.ok(says);
            load();
          }}
        />
      )}
      {raising && r && (
        <SalaryForm
          employeeId={r.id}
          name={r.name}
          current={r.pay}
          onClose={() => setRaising(false)}
          onSaved={(says) => {
            setRaising(false);
            toast.ok(says);
            load();
          }}
        />
      )}
    </>
  );
}

/** One label and one value, where "missing" is a sentence and never a dash.
 *
 *  A dash says the same thing for "we never asked" and "they told us there
 *  isn't one", and the reader cannot tell which. Saying it in words costs a
 *  line and answers the question the dash raises.
 */
function Line({ label, value, ready, missing = "not recorded", tone = "" }: {
  label: string; value?: string; ready: boolean;
  missing?: string; tone?: string;
}) {
  return (
    <>
      <dt>{label}</dt>
      <dd className={tone}>
        <Figure ready={ready} w="14ch">
          {value || <span className="muted">{missing}</span>}
        </Figure>
      </dd>
    </>
  );
}

function Stat({ label, value, big }: {
  label: string; value: string; big?: boolean;
}) {
  return (
    <div className={`stat${big ? " stat-big" : ""}`}>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
    </div>
  );
}

/** Setting a salary. A NEW ROW, with the date it takes effect.
 *
 *  Pre-filled from the figure in force, because a rise is almost always a
 *  change to one line of an existing package and retyping the other six is
 *  how an allowance gets dropped by accident.
 */
function SalaryForm({ employeeId, name, current, onClose, onSaved }: {
  employeeId: number; name: string; current: Pay | null;
  onClose: () => void; onSaved: (says: string) => void;
}) {
  const today = new Date().toISOString().slice(0, 10);
  const [f, setF] = useState({
    effective_from: today,
    currency_code: current?.currency_code || "USD",
    frequency: current?.frequency || "monthly",
    basic: String(current?.basic ?? ""),
    housing_allowance: String(current?.housing_allowance ?? ""),
    transport_allowance: String(current?.transport_allowance ?? ""),
    other_allowance: String(current?.other_allowance ?? ""),
    other_allowance_label: current?.other_allowance_label || "",
    pension_employee_pct: String(current?.pension_employee_pct ?? ""),
    pension_employer_pct: String(current?.pension_employer_pct ?? ""),
    union_dues: String(current?.union_dues ?? ""),
    medical_aid_employee: String(current?.medical_aid_employee ?? ""),
    medical_aid_employer: String(current?.medical_aid_employer ?? ""),
    reason: "",
  });
  const toast = useToast();
  const num = (s: string) => Number(s || 0) || 0;

  const gross = num(f.basic) + num(f.housing_allowance)
    + num(f.transport_allowance) + num(f.other_allowance);

  async function save() {
    try {
      const res = await api.post<{ says: string }>(
        `/api/hr/employees/${employeeId}/pay`, {
          effective_from: f.effective_from,
          currency_code: f.currency_code,
          frequency: f.frequency,
          basic: num(f.basic),
          housing_allowance: num(f.housing_allowance),
          transport_allowance: num(f.transport_allowance),
          other_allowance: num(f.other_allowance),
          other_allowance_label: f.other_allowance_label,
          pension_employee_pct: num(f.pension_employee_pct),
          pension_employer_pct: num(f.pension_employer_pct),
          union_dues: num(f.union_dues),
          medical_aid_employee: num(f.medical_aid_employee),
          medical_aid_employer: num(f.medical_aid_employer),
          reason: f.reason,
        });
      onSaved(res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="sal-title" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <span className="attach-chip">
            <CurrencyDollar size={15} weight="bold" />
          </span>
          <div>
            <h2 id="sal-title">What {name} is paid</h2>
            <p className="muted">
              {current
                ? `The figure in force is ${money(current.gross,
                    current.currency_code)} a month. This adds a new one from `
                  + "the date below and keeps the old one."
                : "Their first salary on record."}
            </p>
          </div>
        </div>

        <div>
          <FormRow>
            <Field label="In force from" span={4} required
                   hint="A payroll reads the figure in force on the period end">
              <DateField value={f.effective_from}
                     onChange={(e) =>
                       setF({ ...f, effective_from: e.target.value })} />
            </Field>
            <Field label="Paid in" span={4}
                   hint="One currency per payroll run">
              <Select
                value={f.currency_code}
                onChange={(v) => setF({ ...f, currency_code: v })}
                ariaLabel="Currency"
                options={[
                  { value: "USD", label: "USD" },
                  { value: "ZWG", label: "ZWG" },
                ]}
              />
            </Field>
            <Field label="How often" span={4}>
              <Select
                value={f.frequency}
                onChange={(v) => setF({ ...f, frequency: v })}
                ariaLabel="Pay frequency"
                options={[
                  { value: "monthly", label: "Monthly" },
                  { value: "fortnightly", label: "Fortnightly" },
                  { value: "weekly", label: "Weekly" },
                ]}
              />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Basic" span={3} required
                   hint="Pension and unpaid leave come off this, not the gross">
              <input type="number" step="0.01" className="num" value={f.basic}
                     onChange={(e) => setF({ ...f, basic: e.target.value })} />
            </Field>
            <Field label="Housing" span={3}>
              <input type="number" step="0.01" className="num"
                     value={f.housing_allowance}
                     onChange={(e) =>
                       setF({ ...f, housing_allowance: e.target.value })} />
            </Field>
            <Field label="Transport" span={3}>
              <input type="number" step="0.01" className="num"
                     value={f.transport_allowance}
                     onChange={(e) =>
                       setF({ ...f, transport_allowance: e.target.value })} />
            </Field>
            <Field label="Other" span={3}>
              <input type="number" step="0.01" className="num"
                     value={f.other_allowance}
                     onChange={(e) =>
                       setF({ ...f, other_allowance: e.target.value })} />
            </Field>
          </FormRow>
          {num(f.other_allowance) > 0 && (
            <FormRow>
              <Field label="What the other allowance is for" span={12}>
                <input value={f.other_allowance_label}
                       onChange={(e) =>
                         setF({ ...f, other_allowance_label: e.target.value })}
                       placeholder="Shown on the payslip" />
              </Field>
            </FormRow>
          )}
          <FormRow>
            <Field label="Their pension %" span={3}
                   hint="Deductible before tax">
              <input type="number" step="0.1" className="num"
                     value={f.pension_employee_pct}
                     onChange={(e) =>
                       setF({ ...f, pension_employee_pct: e.target.value })} />
            </Field>
            <Field label="Pharmacy's pension %" span={3}
                   hint="A cost, not a deduction">
              <input type="number" step="0.1" className="num"
                     value={f.pension_employer_pct}
                     onChange={(e) =>
                       setF({ ...f, pension_employer_pct: e.target.value })} />
            </Field>
            <Field label="Union dues" span={3}>
              <input type="number" step="0.01" className="num"
                     value={f.union_dues}
                     onChange={(e) =>
                       setF({ ...f, union_dues: e.target.value })} />
            </Field>
            <Field label="Medical aid, theirs" span={3}>
              <input type="number" step="0.01" className="num"
                     value={f.medical_aid_employee}
                     onChange={(e) =>
                       setF({ ...f, medical_aid_employee: e.target.value })} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Why it is changing" span={12}
                   hint="Read back off the salary history later, when nobody
                         remembers">
              <input value={f.reason}
                     onChange={(e) => setF({ ...f, reason: e.target.value })}
                     placeholder="Annual review; promoted to senior dispenser" />
            </Field>
          </FormRow>

          {/* THE GROSS, WORKED OUT AS THEY TYPE. The figure everybody
              negotiates is the gross, and making somebody add four boxes in
              their head is how a salary gets set a hundred dollars out. */}
          <p className="alert">
            That comes to <b>{money(gross, f.currency_code)}</b> gross
            {" "}{f.frequency === "monthly" ? "a month" : `per ${f.frequency}`}.
            {num(f.pension_employee_pct) > 0 && <>
              {" "}Tax will be worked out on{" "}
              {money(gross - num(f.basic) * num(f.pension_employee_pct) / 100,
                f.currency_code)}, after their pension comes off.
            </>}
          </p>
        </div>

        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Saving…"
                      disabled={!num(f.basic)} onClick={save}>
            Set this salary
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
