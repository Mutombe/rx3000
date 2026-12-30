/** A month's pay: worked out, checked, approved.
 *
 *  THREE STATES AND THE MIDDLE ONE IS WHERE THE WORK HAPPENS.
 *
 *    draft      computed and still wrong. Built, read, corrected, built
 *               again - somebody's overtime was missed, an advance was
 *               recovered twice. Nothing has left the building.
 *    approved   the figures are fixed and the payslips are what people are
 *               told they earned. Behind a password, because it is the
 *               largest single payment the pharmacy makes each month.
 *    paid       the money has gone. What was withheld still has to be
 *               remitted, and the diary says when.
 *
 *  WHAT THIS SCREEN SHOWS THAT A PAYSLIP DOES NOT: what the month costs. The
 *  gross is what the staff are told; the cost is the gross plus the
 *  pharmacy's own social security and pension, and a payroll reporting only
 *  the gross understates the wage bill by a tenth or more, every month. It is
 *  the figure a proprietor plans around, so it is a column here and a total
 *  on the run.
 */
import { useEffect, useState } from "react";
import Pagination, { Paged } from "../components/Pagination";
import { useNavigate } from "react-router-dom";
import { Plus } from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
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

export interface Run {
  id: number; reference: string;
  period_start: string; period_end: string; pay_date: string;
  currency_code: string; frequency: string; branch: string;
  status: string; tax_table: string; employees: number;
  gross: number; paye: number; aids_levy: number;
  nssa_employee: number; nssa_employer: number;
  pension_employee: number; pension_employer: number;
  other_deductions: number; net: number;
  cost_to_employer: number; to_zimra: number; to_nssa: number;
  notes: string; created_by: string; approved_by: string;
  approved_at: string; paid_at: string;
}
/** The paging envelope the endpoint has always returned. Without it the
 *  screen showed the most recent 25 runs and said nothing about the rest -
 *  which on a monthly payroll is two years, and the year before that
 *  silently absent. */
type Answer = Paged<Run>;

/** What each state means, said rather than coloured.
 *
 *  A chip that is only a colour tells somebody who has not been shown the
 *  legend nothing at all, and payroll is used once a month by whoever is in.
 */
export const STATE: Record<string, { label: string; cls: string }> = {
  draft: { label: "Draft — nothing paid", cls: "tone-warn" },
  approved: { label: "Approved — figures fixed", cls: "" },
  paid: { label: "Paid", cls: "tone-ok" },
  cancelled: { label: "Cancelled", cls: "muted" },
};

export default function Payroll() {
  /** WHETHER THE WRITE CONTROLS ARE DRAWN AT ALL.
   *
   *  This screen opens on `hr.view`, which the client's
   *  accountants hold so they can read the HR numbers. They may
   *  not open a payroll run, and the server refuses it whatever is on
   *  screen - so the button is not offered. A control that always
   *  says no is read as the software being broken.
   */
  const mayChange = useCan("hr.payroll");
  const [data, setData] = useState<Answer | null>(null);
  const [loading, setLoading] = useState(true);
  const [opening, setOpening] = useState(false);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(25);
  const toast = useToast();
  const go = useNavigate();

  function load() {
    setLoading(true);
    api.get<Answer>(`/api/hr/payroll?page=${page}&per_page=${perPage}`)
      .then(setData)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, [page, perPage]);

  const runs = data?.items ?? [];
  const unpaid = runs.filter((r) => r.status === "approved");

  return (
    <>
      <PageHead
        title="Payroll"
        hint={<>
          A run is built, read, corrected and built again — nothing leaves the
          building until it is approved, and approving it needs a password
          because it is the largest single payment the pharmacy makes each
          month. The cost column is the gross plus the pharmacy's own social
          security and pension, which is what the month actually costs.
        </>}
        count={<Figure ready={!loading} w="8ch">
          {data && `${data.total} run(s)`}
        </Figure>}
        primary={mayChange ? (
          <button className="btn primary" onClick={() => setOpening(true)}>
            <Plus size={14} weight="bold" /> Start a run
          </button>
        ) : undefined}
      />
      <SectionNav tabs={HR_TABS} end="/payroll" />

      {/* APPROVED BUT NOT MARKED PAID. Either the transfer has not gone out
          or somebody forgot to say it had, and those are very different
          situations to be in on the 28th. */}
      {unpaid.length > 0 && (
        <p className="alert warn">
          {unpaid.length === 1
            ? `${unpaid[0].reference} is approved and not marked paid.`
            : `${unpaid.length} runs are approved and not marked paid.`}
          {" "}Either the transfer has not gone out or nobody said it had, and
          on the 28th those are very different situations.
        </p>
      )}

      <div className="dt-filters">
        <span className="muted dt-count">
          Newest period first
          {" "}
          <InfoHint label="Why one currency per run">
            The tax table, the bank transfer and the ZIMRA return are all per
            currency, so a run covers one. Staff paid in ZWG need their own
            run for the same month, and the person building it is told so by
            name rather than finding them missing afterwards.
          </InfoHint>
        </span>
      </div>

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Run</Th>
              <Th>Period</Th>
              <Th className="num">People</Th>
              <Th className="num">Gross</Th>
              <Th className="num">To pay out</Th>
              <Th className="num">To ZIMRA</Th>
              <Th className="num">Costs the pharmacy</Th>
              <Th>Standing</Th>
            </tr>
          </thead>
          <tbody>
            {loading && !data && <GhostTableRows cols={8} rows={6} />}
            {!loading && runs.length === 0 && (
              <EmptyRow cols={8} title="No payroll has been run yet">
                That is not a wage bill of nothing — it means nothing has been
                computed, so nothing has been paid and nothing can be
                remitted. Start a run for the month that has just ended.
              </EmptyRow>
            )}
            {runs.map((r) => (
              <tr key={r.id} className="clickable"
                  onClick={() => go(`/payroll/${r.id}`)}>
                <td>
                  <b>{r.reference}</b>
                  <div className="muted sub">
                    {r.currency_code}
                    {r.branch !== "every branch" && <> · {r.branch}</>}
                  </div>
                </td>
                <td>
                  {fmtDate(r.period_start)} to {fmtDate(r.period_end)}
                  <div className="muted sub">
                    {r.pay_date
                      ? <>paid {fmtDate(r.pay_date)}</>
                      : "no pay date set"}
                  </div>
                </td>
                <td className="num">
                  {r.employees || <span className="muted">none yet</span>}
                </td>
                <td className="num">{money(r.gross, r.currency_code)}</td>
                <td className="num"><b>{money(r.net, r.currency_code)}</b></td>
                <td className="num">
                  {money(r.to_zimra, r.currency_code)}
                  {r.to_nssa > 0 && (
                    <div className="muted sub">
                      {money(r.to_nssa, r.currency_code)} NSSA
                    </div>
                  )}
                </td>
                {/* THE FIGURE A PROPRIETOR PLANS AROUND, and the one no
                    payslip shows. */}
                <td className="num">
                  {money(r.cost_to_employer, r.currency_code)}
                </td>
                <td>
                  <span className={STATE[r.status]?.cls ?? ""}>
                    {STATE[r.status]?.label ?? r.status}
                  </span>
                  {r.status === "approved" && r.approved_by && (
                    <div className="muted sub">
                      by <span className="tone-person">{r.approved_by}</span>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && (
        <Pagination
          meta={data}
          noun="payroll run"
          onPage={setPage}
          onPerPage={(n) => { setPerPage(n); setPage(1); }}
        />
      )}

      {opening && (
        <OpenRun
          onClose={() => setOpening(false)}
          onOpened={(made, says) => {
            setOpening(false);
            toast.ok(says);
            go(`/payroll/${made.id}`);
          }}
        />
      )}
    </>
  );
}

/** Starting a run. Nothing is computed and nothing is paid.
 *
 *  THE PERIOD DEFAULTS TO LAST MONTH, because that is the one being paid. A
 *  form that opens on the current month invites somebody to run a payroll for
 *  a period that has not finished, and every figure on it would be short.
 */
function OpenRun({ onClose, onOpened }: {
  onClose: () => void;
  onOpened: (made: { id: number }, says: string) => void;
}) {
  const now = new Date();
  const lastEnd = new Date(now.getFullYear(), now.getMonth(), 0);
  const lastStart = new Date(lastEnd.getFullYear(), lastEnd.getMonth(), 1);
  const iso = (d: Date) => d.toISOString().slice(0, 10);

  const [f, setF] = useState({
    period_start: iso(lastStart),
    period_end: iso(lastEnd),
    pay_date: iso(lastEnd),
    currency_code: "USD",
    frequency: "monthly",
    notes: "",
  });
  const toast = useToast();

  async function open() {
    try {
      const res = await api.post<{ id: number; says: string }>(
        "/api/hr/payroll", f);
      onOpened(res, res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="run-title" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <div>
            <h2 id="run-title">Start a payroll run</h2>
            <p className="muted">
              Opening it computes nothing. The period below is last month,
              because that is the one being paid.
            </p>
          </div>
        </div>
        <div>
          <FormRow>
            <Field label="Period from" span={4} required>
              <DateField value={f.period_start}
                     onChange={(e) =>
                       setF({ ...f, period_start: e.target.value })} />
            </Field>
            <Field label="Period to" span={4} required
                   hint="Salaries in force on this date are the ones used">
              <DateField value={f.period_end}
                     onChange={(e) =>
                       setF({ ...f, period_end: e.target.value })} />
            </Field>
            <Field label="Pay day" span={4}>
              <DateField value={f.pay_date}
                     onChange={(e) =>
                       setF({ ...f, pay_date: e.target.value })} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Currency" span={6}
                   hint="One per run — the tax table, the transfer and the
                         ZIMRA return are all per currency">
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
            <Field label="How often these people are paid" span={6}>
              <Select
                value={f.frequency}
                onChange={(v) => setF({ ...f, frequency: v })}
                ariaLabel="Frequency"
                options={[
                  { value: "monthly", label: "Monthly" },
                  { value: "fortnightly", label: "Fortnightly" },
                  { value: "weekly", label: "Weekly" },
                ]}
              />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Anything worth noting" span={12}>
              <input value={f.notes}
                     onChange={(e) => setF({ ...f, notes: e.target.value })} />
            </Field>
          </FormRow>
        </div>
        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Opening…"
                      onClick={open}>
            Open it as a draft
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
