/** One payroll run: every payslip, and the three buttons that matter.
 *
 *  THE JOB THIS SCREEN SUPPORTS IS CHECKING, NOT COMPUTING.
 *
 *  Computing takes a second. Checking is the work, and it is the same work
 *  every month: read down the net column for anybody who looks wrong, find
 *  out why, fix the cause, build again. So the figures are a table that can
 *  be read down rather than a card per person, and every payslip carries the
 *  workings the server wrote - "taxed on 1,150.00: the gross of 1,200.00 less
 *  50.00 pension. Social security is NOT deductible and has not been taken
 *  off first."
 *
 *  A payroll clerk's job is mostly answering "why is mine less than last
 *  month". A system that cannot answer it sends them to a spreadsheet beside
 *  it, and then the spreadsheet is the payroll.
 *
 *  WHO COULD NOT BE PAID IS AT THE TOP, NOT MISSING. Somebody with no salary
 *  on record is the single likeliest way for a person to be left off a
 *  payroll, and they find out on pay day.
 */
import { useDownloads } from "../downloads";
import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import {
  ArrowClockwise, Bank, CheckCircle, Lock, Plus, Printer, Trash, Warning,
} from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import { Figure, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { useStepUp, CANCELLED } from "../components/StepUp";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import { EmptyRow } from "../components/Empty";
import Field, { FormRow, CheckRow } from "../components/Field";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import ModalClose from "../components/ModalClose";
import { Run, STATE } from "./Payroll";
import { letterhead } from "../letterhead";
import { printPayslip } from "../payslipDoc";
import type { PayslipRow } from "../payslipDoc";

interface Slip {
  id: number; employee_id: number; name: string;
  employee_number: string; job_title: string; currency_code: string;
  basic: number; housing_allowance: number; transport_allowance: number;
  other_allowance: number; overtime: number; bonus: number;
  commission: number; extra_earnings: number;
  gross: number; taxable: number; paye: number; aids_levy: number;
  nssa_employee: number; pension_employee: number; union_dues: number;
  medical_aid_employee: number; other_deductions: number; net: number;
  nssa_employer: number; pension_employer: number;
  days_in_period: number; days_worked: number; days_unpaid_leave: number;
  bank_name: string; account_number: string; workings: string;
}
interface Entry {
  id: number; employee_id: number; kind: string; code: string;
  label: string; amount: number; taxable: boolean; note: string;
}
interface Detail extends Run {
  payslips: Slip[]; entries: Entry[]; nothing: string;
}
interface Built {
  employees: number; says: string;
  skipped: { employee_id: number; name: string; why: string }[];
}

export default function PayrollRun() {
  const { id } = useParams();
  const [d, setD] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);
  const [skipped, setSkipped] = useState<Built["skipped"]>([]);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const toast = useToast();
  const { fetchFile } = useDownloads();
  const go = useNavigate();
  const { guarded, prompt } = useStepUp();

  function load() {
    setLoading(true);
    api.get<Detail>(`/api/hr/payroll/${id}`)
      .then(setD)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, [id]);

  async function build() {
    try {
      const res = await api.post<Built>(`/api/hr/payroll/${id}/build`);
      setSkipped(res.skipped ?? []);
      toast.ok(res.says);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function approve() {
    const res = await guarded(
      "payroll.approve",
      (token) => api.post<{ says: string }>(
        `/api/hr/payroll/${id}/approve`, {}, token),
      d?.reference ?? "",
    ).catch((e) => { toast.error(errorText(e)); return CANCELLED; });
    /* Somebody backed out of the password prompt, so the run is still a
       draft. Saying it was approved would be a lie the next person acts on. */
    if (res === CANCELLED) return;
    toast.ok((res as { says: string }).says);
    load();
  }

  async function markPaid() {
    try {
      const res = await api.post<{ says: string }>(
        `/api/hr/payroll/${id}/paid`);
      toast.ok(res.says);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  /** One payslip, on paper, for the person it is about.
   *
   *  THE STORED FIGURES, never recomputed. A payslip reprinted in March has
   *  to say exactly what the one handed over in February said, and the run
   *  already carries every figure for precisely that reason.
   *
   *  The letterhead is fetched rather than assumed: a payslip is the document
   *  an employee takes to a bank or a landlord, and one without the
   *  pharmacy's name on it is not evidence of anything.
   */
  async function printOne(slip: Slip) {
    if (!d) return;
    try {
      const head = await letterhead();
      printPayslip(head, slip as unknown as PayslipRow, {
        reference: d.reference,
        period_start: d.period_start,
        period_end: d.period_end,
        pay_date: d.pay_date,
        currency_code: d.currency_code,
        branch: d.branch,
      });
    } catch (e) {
      toast.error(errorText(e, "That payslip could not be printed."));
    }
  }

  /** Every payslip on the run, one after another.
   *
   *  SEQUENTIAL AND AWAITED, not a loop of fire-and-forget prints. Each one
   *  claims a print view, and forty claimed at once is forty windows the
   *  browser refuses as pop-ups - which looks exactly like a button that does
   *  nothing.
   */
  async function printAll() {
    if (!d) return;
    const head = await letterhead();
    for (const slip of d.payslips) {
      printPayslip(head, slip as unknown as PayslipRow, {
        reference: d.reference,
        period_start: d.period_start,
        period_end: d.period_end,
        pay_date: d.pay_date,
        currency_code: d.currency_code,
        branch: d.branch,
      });
      await new Promise((done) => setTimeout(done, 350));
    }
    toast.ok(`${d.payslips.length} payslip(s) sent to print.`);
  }

  /** The transfer list, as a file for the bank.
   *
   *  THE COUNT OF WHO IS NOT IN IT IS READ OFF THE RESPONSE AND SAID, before
   *  anybody opens the file. A transfer that silently omits somebody with no
   *  account number is a person not paid, and the file itself is accepted by
   *  the bank with a plausible total - so the screen says it here, where
   *  there is still time.
   */
  async function bankFile() {
    if (!d) return;
    try {
      // Through the shell: an anchor click saves nothing in a WebView,
      // and a bank file that silently never arrives is the worst one of
      // these to lose - payday is a date, not a preference.
      await fetchFile(`/api/hr/payroll/${d.id}/bank-file`,
                      `Bank transfer file ${d.reference}`,
                      `transfer-${d.reference}.csv`);
      /* COUNTED FROM WHAT IS ON THE SCREEN, not from a response header -
         `api.blob` gives back the bytes and the file name and nothing else,
         and widening it for one caller is a change to every download in the
         product. The screen already holds every payslip and its account
         number, so it can say the same thing without being told. The page
         also warns about this above the table, before anybody presses the
         button, which is where it is actually useful. */
      const unpaid = d.payslips.filter(
        (s) => !(s.account_number || "").trim() && s.net > 0.005).length;
      const paid = d.payslips.length - unpaid;
      if (unpaid > 0) {
        toast.warn(`${paid} payment(s) in the file. ${unpaid} person(s) are `
                   + `NOT in it, because they have no bank account on record `
                   + `- they are listed at the foot of the file and this `
                   + `transfer will not pay them.`);
      } else {
        toast.ok(`${paid} payment(s) ready for the bank.`);
      }
    } catch (e) {
      toast.error(errorText(e, "That transfer file could not be produced."));
    }
  }

  const draft = d?.status === "draft";
  const slips = d?.payslips ?? [];
  const negative = slips.filter((s) => s.net < 0);

  return (
    <>
      {prompt}
      <PageHead
        eyebrow="Payroll"
        title={<Figure ready={!loading} w="12ch">{d?.reference}</Figure>}
        sub={d ? <>
          {fmtDate(d.period_start)} to {fmtDate(d.period_end)} · {d.currency_code}
          {" · "}
          <span className={STATE[d.status]?.cls ?? ""}>
            {STATE[d.status]?.label ?? d.status}
          </span>
        </> : undefined}
        count={<Figure ready={!loading} w="10ch">
          {d && (d.employees
            ? `${d.employees} payslip(s)`
            : "nothing computed")}
        </Figure>}
        /* `take` IS NAMED FOR "work leaving: export, print", and these are
           exactly those two - the payslips on paper and the transfer list as
           a file. The payslips first because the slots run quietest to
           loudest and paper stays in the building; the bank file is the one
           that moves money. */
        take={d && d.payslips.length > 0 ? (
          <>
            <button className="btn" onClick={() => void printAll()}>
              <Printer size={14} weight="bold" /> Print all payslips
            </button>
            {/* ONLY ONCE THE FIGURES ARE FIXED. A transfer file off a draft
                is a payment instruction for an amount that changes the next
                time the run is worked out. */}
            {!draft && (
              <button className="btn" onClick={() => void bankFile()}>
                <Bank size={14} weight="bold" /> Bank file
              </button>
            )}
          </>
        ) : undefined}
        also={draft && (
          <button className="btn" onClick={() => setAdding(true)}>
            <Plus size={14} weight="bold" /> Add an earning or deduction
          </button>
        )}
        primary={d && (
          draft ? (
            <BusyButton className="btn primary" busyLabel="Working it out…"
                        onClick={build}>
              <ArrowClockwise size={14} weight="bold" />{" "}
              {slips.length ? "Work it out again" : "Work out the pay"}
            </BusyButton>
          ) : d.status === "approved" ? (
            <BusyButton className="btn primary" busyLabel="Saving…"
                        onClick={markPaid}>
              <CheckCircle size={14} weight="bold" /> Mark it paid
            </BusyButton>
          ) : undefined
        )}
      />
      <SectionNav tabs={HR_TABS} end="/payroll" />

      {/* ---- who could not be paid, and why ----------------------------- */}
      {skipped.length > 0 && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            <b>{skipped.length}</b>
            {skipped.length === 1 ? " person is" : " people are"} not on this
            payroll:
            <ul className="skip-list">
              {skipped.map((s) => (
                <li key={s.employee_id}>
                  <button className="btn-link"
                          onClick={() => go(`/people/${s.employee_id}`)}>
                    {s.name}
                  </button>
                  {" — "}{s.why}
                </li>
              ))}
            </ul>
          </span>
        </p>
      )}

      {/* A NET BELOW NOTHING. Real - an advance being recovered too fast -
          and not something to approve past: nobody can be paid a negative
          amount and a bank file would silently leave them out. */}
      {negative.length > 0 && (
        <p className="alert danger">
          <Warning size={16} weight="fill" />
          <span>
            {negative.length === 1
              ? `${negative[0].name}'s deductions come to more than ${negative[0].name} earns`
              : `${negative.length} people's deductions come to more than they earn`}.
            Reduce a recovery on this run: nobody can be paid a negative
            amount, and a bank file would simply leave them out.
          </span>
        </p>
      )}

      {/* WHO CANNOT BE PAID BY TRANSFER, said before the bank file is
          asked for rather than after it has been handed over. A transfer that
          omits somebody is accepted by the bank with a plausible total, so the
          only moment this is worth saying is while there is still time to put
          an account number on their record. */}
      {d && d.payslips.length > 0 && (() => {
        const none = d.payslips.filter(
          (s) => !(s.account_number || "").trim() && s.net > 0.005);
        if (!none.length) return null;
        return (
          <p className="alert warn">
            <Warning size={16} weight="fill" />
            <span>
              <b>{none.length}</b>
              {none.length === 1 ? " person has" : " people have"} no bank
              account on their record, so a transfer file cannot pay
              {" "}{none.length === 1 ? "them" : "them"}:{" "}
              {none.map((s, i) => (
                <span key={s.id}>
                  {i > 0 && ", "}
                  <button className="btn-link"
                          onClick={() => go(`/people/${s.employee_id}`)}>
                    {s.name}
                  </button>
                </span>
              ))}
              . They are still owed{" "}
              {money(none.reduce((sum, s) => sum + s.net, 0),
                     d.currency_code)} and are listed at the foot of the file
              so the omission is on the record rather than silent.
            </span>
          </p>
        );
      })()}

      {d?.nothing && <p className="alert">{d.nothing}</p>}

      {/* ---- the totals, and what the month costs ----------------------- */}
      {d && d.employees > 0 && (
        <div className="stat-row">
          <div className="stat">
            <span className="stat-label">To pay out</span>
            <span className="stat-value">{money(d.net, d.currency_code)}</span>
          </div>
          <div className="stat">
            <span className="stat-label">Gross</span>
            <span className="stat-value">{money(d.gross, d.currency_code)}</span>
          </div>
          <div className="stat">
            <span className="stat-label">To ZIMRA</span>
            <span className="stat-value">
              {money(d.to_zimra, d.currency_code)}
            </span>
            <span className="hint">
              PAYE {money(d.paye, d.currency_code)} plus the AIDS levy
              {" "}{money(d.aids_levy, d.currency_code)}, which is charged on
              the tax and not on income
            </span>
          </div>
          <div className="stat">
            <span className="stat-label">To NSSA</span>
            <span className="stat-value">
              {money(d.to_nssa, d.currency_code)}
            </span>
            <span className="hint">
              both halves: {money(d.nssa_employee, d.currency_code)} withheld
              and {money(d.nssa_employer, d.currency_code)} matched
            </span>
          </div>
          {/* THE FIGURE NO PAYSLIP SHOWS. */}
          <div className="stat hero">
            <span className="stat-label">Costs the pharmacy</span>
            <span className="stat-value">
              {money(d.cost_to_employer, d.currency_code)}
            </span>
            <span className="hint">
              the gross plus the pharmacy's own social security and pension —
              a payroll reporting only the gross understates the wage bill
              every month
            </span>
          </div>
        </div>
      )}

      <div className="dt-filters">
        <span className="muted dt-count">
          {d?.tax_table
            ? <>Tax worked out from <b>{d.tax_table}</b></>
            : "No tax table pinned to this run yet"}
          {" "}
          <InfoHint label="The order these figures are worked out in">
            Gross, then the pension off the basic, then the taxable figure
            which is the gross LESS the pension, then PAYE from the table,
            then the AIDS levy on that tax — not on income — and then the net.
            Pension is deductible and social security is not; they sit next to
            each other on a payslip and treating them alike is the commonest
            single error in a hand-built payroll.
          </InfoHint>
        </span>
      </div>

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Who</Th>
              <Th className="num">Basic</Th>
              <Th className="num">Allowances</Th>
              <Th className="num">Gross</Th>
              <Th className="num">Taxed on</Th>
              <Th className="num">PAYE + levy</Th>
              <Th className="num">NSSA</Th>
              <Th className="num">Pension</Th>
              <Th className="num">Other</Th>
              <Th className="num">Net</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {loading && !d && <GhostTableRows cols={11} rows={6} />}
            {!loading && slips.length === 0 && (
              <EmptyRow cols={11} title="Nothing has been worked out yet">
                Press “Work out the pay”. It reads each person's salary as it
                stood at the end of the period and the tax table in force
                then, so the figures are reproducible later.
              </EmptyRow>
            )}
            {slips.map((s) => (
              <>
                <tr
                  key={s.id}
                  className="clickable"
                  onClick={() => setOpen(open === s.id ? null : s.id)}
                >
                  <td>
                    <b>{s.name}</b>
                    <div className="muted sub">
                      {s.job_title || "no job title"}
                      {s.days_unpaid_leave > 0 && (
                        <> · {s.days_unpaid_leave} day(s) unpaid</>
                      )}
                    </div>
                  </td>
                  <td className="num">{money(s.basic, s.currency_code)}</td>
                  <td className="num">
                    {money(s.housing_allowance + s.transport_allowance
                      + s.other_allowance, s.currency_code)}
                  </td>
                  <td className="num">{money(s.gross, s.currency_code)}</td>
                  <td className="num">{money(s.taxable, s.currency_code)}</td>
                  <td className="num">
                    {money(s.paye + s.aids_levy, s.currency_code)}
                  </td>
                  <td className="num">
                    {money(s.nssa_employee, s.currency_code)}
                  </td>
                  <td className="num">
                    {money(s.pension_employee, s.currency_code)}
                  </td>
                  <td className="num">
                    {money(s.union_dues + s.medical_aid_employee
                      + s.other_deductions, s.currency_code)}
                  </td>
                  <td className="num">
                    <b className={s.net < 0 ? "tone-danger" : ""}>
                      {money(s.net, s.currency_code)}
                    </b>
                  </td>
                  {/* THE PAYSLIP, FROM THE ROW, because handing somebody
                      their payslip should not require first discovering that
                      the row expands. Icon only: the column heading above it
                      is blank by house convention and the title says what it
                      does, and a word here would cost the net column its
                      width on a ten-column table. */}
                  <td className="actions">
                    <button
                      className="btn ghost sm"
                      title={`Print ${s.name}'s payslip`}
                      aria-label={`Print ${s.name}'s payslip`}
                      onClick={(e) => {
                        e.stopPropagation();
                        void printOne(s);
                      }}
                    >
                      <Printer size={14} weight="bold" />
                    </button>
                  </td>
                </tr>
                {/* THE WORKINGS, one tap away. This is the answer to "why is
                    mine less than last month", which is most of what a
                    payroll clerk is asked. */}
                {open === s.id && (
                  <tr key={`${s.id}-why`} className="sub-row">
                    <td colSpan={11}>
                      <p className="slip-why">{s.workings}</p>
                      <dl className="slip-extra">
                        <dt>Days</dt>
                        <dd>
                          {s.days_worked} worked of {s.days_in_period} in the
                          period
                        </dd>
                        <dt>Paid into</dt>
                        <dd>
                          {s.account_number
                            ? <>{s.bank_name || "a bank not named"}
                                {" "}{s.account_number}</>
                            : <span className="tone-warn">
                                no bank account on their record, so this
                                cannot go out in a transfer file
                              </span>}
                        </dd>
                        <dt>Costs the pharmacy</dt>
                        <dd>
                          {money(s.gross + s.nssa_employer
                            + s.pension_employer, s.currency_code)}
                          {" — "}the gross plus
                          {" "}{money(s.nssa_employer, s.currency_code)} social
                          security and
                          {" "}{money(s.pension_employer, s.currency_code)}
                          {" "}pension the pharmacy pays on top
                        </dd>
                      </dl>
                      <button className="btn small ghost"
                              onClick={(e) => {
                                e.stopPropagation();
                                go(`/people/${s.employee_id}`);
                              }}>
                        Open their record
                      </button>
                    </td>
                  </tr>
                )}
              </>
            ))}
          </tbody>
        </table>
      </div>

      {/* ---- this run's own additions and deductions -------------------- */}
      {!!d?.entries.length && (
        <section className="dec-group">
          <h3>
            Added to this run only ({d.entries.length})
            {" "}
            <InfoHint label="Why nothing recalculates on its own">
              Adding a line does not change the figures until the run is
              worked out again, so the figures somebody approves are the
              figures they looked at.
            </InfoHint>
          </h3>
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
                  <Th>Who</Th>
                  <Th>What</Th>
                  <Th className="num">Amount</Th>
                  <Th>Taxed</Th>
                  {draft && <th className="actions" />}
                </tr>
              </thead>
              <tbody>
                {d.entries.map((e) => {
                  const who = slips.find((s) => s.employee_id === e.employee_id);
                  return (
                    <tr key={e.id}>
                      <td>{who?.name ?? `employee ${e.employee_id}`}</td>
                      <td>
                        {e.label || e.code || "not labelled"}
                        <div className="muted sub">
                          {e.kind === "earning" ? "an earning" : "a deduction"}
                        </div>
                      </td>
                      <td className="num">
                        {money(e.amount, d.currency_code)}
                      </td>
                      <td>
                        {e.kind === "deduction"
                          ? <span className="muted">not applicable</span>
                          : e.taxable ? "yes"
                            : <span className="tone-warn">
                                no — not counted as income
                              </span>}
                      </td>
                      {draft && (
                        <td className="actions">
                          <button
                            className="btn small ghost"
                            onClick={async () => {
                              try {
                                await api.delete(
                                  `/api/hr/payroll/${id}/entries/${e.id}`);
                                toast.ok("Removed. Work the run out "
                                  + "again to take it off the figures.");
                                load();
                              } catch (err) {
                                toast.error(errorText(err));
                              }
                            }}
                          >
                            <Trash size={12} /> Remove
                          </button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* ---- approving it ---------------------------------------------- */}
      {draft && slips.length > 0 && (
        <div className="approve-bar">
          <div>
            <b>Approving fixes every figure on this run.</b>
            <p className="muted">
              The payslips become what {slips.length}
              {slips.length === 1 ? " person is" : " people are"} told they
              earned, and {money(d!.to_zimra, d!.currency_code)} is committed
              to ZIMRA on top. Nothing can be edited afterwards — a
              correction goes on the next run.
            </p>
          </div>
          <BusyButton className="btn primary" busyLabel="Approving…"
                      disabled={negative.length > 0} onClick={approve}>
            <Lock size={14} weight="bold" /> Approve this payroll
          </BusyButton>
        </div>
      )}

      {adding && d && (
        <EntryForm
          runId={d.id}
          currency={d.currency_code}
          people={slips.map((s) => ({ id: s.employee_id, name: s.name }))}
          onClose={() => setAdding(false)}
          onSaved={(says) => {
            setAdding(false);
            toast.ok(says);
            load();
          }}
        />
      )}
    </>
  );
}

/** One line added to one person on this run.
 *
 *  THE TAXABLE SWITCH IS THE POINT OF THIS FORM. Overtime and a bonus are
 *  income; paying somebody back their own bus fare is not, and a payroll that
 *  taxes a reimbursement charges people for being out of pocket.
 */
function EntryForm({ runId, currency, people, onClose, onSaved }: {
  runId: number; currency: string;
  people: { id: number; name: string }[];
  onClose: () => void; onSaved: (says: string) => void;
}) {
  const [f, setF] = useState({
    employee_id: "", kind: "earning", code: "overtime",
    label: "", amount: "", taxable: true, note: "",
  });
  const toast = useToast();

  /* The common lines, named, because typing a code is how one month's
     "Overtime" becomes next month's "overtime " with a trailing space. */
  const CODES = f.kind === "earning"
    ? [
        { value: "overtime", label: "Overtime" },
        { value: "bonus", label: "Bonus" },
        { value: "commission", label: "Commission" },
        { value: "acting", label: "Acting allowance" },
        { value: "reimbursement", label: "Reimbursement — their own money back" },
        { value: "other", label: "Something else" },
      ]
    : [
        { value: "advance", label: "Recovering an advance" },
        { value: "loan", label: "Loan repayment" },
        { value: "shortage", label: "Till shortage" },
        { value: "absence", label: "Unauthorised absence" },
        { value: "other", label: "Something else" },
      ];

  async function save() {
    try {
      const res = await api.post<{ says: string }>(
        `/api/hr/payroll/${runId}/entries`, {
          employee_id: Number(f.employee_id),
          kind: f.kind,
          code: f.code,
          label: f.label || CODES.find((c) => c.value === f.code)?.label || "",
          amount: Number(f.amount || 0),
          taxable: f.kind === "earning" ? f.taxable : true,
          note: f.note,
        });
      onSaved(res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="entry-title" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <div>
            <h2 id="entry-title">Add a line to this run</h2>
            <p className="muted">
              It changes nothing until the run is worked out again.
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
            <Field label="Which way" span={6}>
              <Select
                value={f.kind}
                onChange={(v) => setF({
                  ...f, kind: v,
                  code: v === "earning" ? "overtime" : "advance",
                })}
                ariaLabel="Earning or deduction"
                options={[
                  { value: "earning", label: "Paying them more" },
                  { value: "deduction", label: "Taking something off" },
                ]}
              />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="What for" span={6}>
              <Select
                value={f.code}
                onChange={(v) => setF({
                  ...f, code: v,
                  /* A reimbursement is not income. Pre-set rather than left
                     to be remembered, because the default is the wrong one
                     for exactly this case. */
                  taxable: v !== "reimbursement",
                })}
                ariaLabel="What this line is for"
                options={CODES}
              />
            </Field>
            <Field label={`Amount in ${currency}`} span={6} required>
              <input type="number" step="0.01" className="num"
                     value={f.amount}
                     onChange={(e) => setF({ ...f, amount: e.target.value })} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="How it reads on the payslip" span={12}
                   hint="Left blank it uses the wording above">
              <input value={f.label}
                     onChange={(e) => setF({ ...f, label: e.target.value })} />
            </Field>
          </FormRow>
          {f.kind === "earning" && (
            <>
              <CheckRow checked={f.taxable}
                        onChange={(v) => setF({ ...f, taxable: v })}>
                This counts as income and is taxed
              </CheckRow>
              {!f.taxable && (
                <p className="alert">
                  PAYE will be worked out without this amount. That is right
                  for paying somebody back their own money, and wrong for
                  almost everything else — an untaxed bonus is the pharmacy's
                  liability at the next audit, not the employee's.
                </p>
              )}
            </>
          )}
        </div>
        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Adding…"
                      disabled={!f.employee_id || !Number(f.amount)}
                      onClick={save}>
            Add the line
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
