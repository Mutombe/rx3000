/** The payslip, as a sheet of paper somebody is handed.
 *
 *  THE ONLY OUTPUT OF A PAYROLL THAT LEAVES THE BUILDING IN SOMEBODY'S HAND.
 *
 *  Everything else the payroll produces is read by the pharmacy: the run, the
 *  totals, the ZIMRA return. This is read by the person it is about, usually
 *  standing at a counter, often in front of whoever just paid them, and it is
 *  the document they take to a bank or a landlord. So it is built with the
 *  product's own letterhead renderer rather than as a web page somebody
 *  prints, and the figures on it are the STORED ones from the payslip row -
 *  never recomputed, because a payslip reprinted in March must say exactly
 *  what the one handed over in February said.
 *
 *  THREE COLUMNS, NOT TWO, AND IT MATTERS.
 *
 *  Description, earnings, deductions. A single signed column - "Pension
 *  -50.00" - reads as an arithmetic puzzle and gets added up wrong by the
 *  person checking it, which is a conversation nobody wants on pay day. Two
 *  money columns is how every payslip in the country is laid out, and matching
 *  that is not imitation: it is the layout people can already read.
 *
 *  WHAT IS DELIBERATELY ON IT
 *
 *  The taxable figure, beside the gross, because they differ and the
 *  difference is the one thing an employee cannot work out for themselves -
 *  pension comes off before tax and social security does not.
 *
 *  The employer's own contributions, in a line of their own at the foot and
 *  clearly not deducted from anybody. They are part of what the person is
 *  worth to the pharmacy, and leaving them off a payslip is how staff come to
 *  believe the pension is entirely their own money.
 *
 *  Days worked and days of unpaid leave, because a short net with no
 *  explanation is the single commonest payroll complaint.
 *
 *  And a signature line. A payslip nobody signed for proves that somebody
 *  printed, which is what the system already knows.
 */
import { printDocument } from "./document";
import type { Letterhead } from "./document";

/** One payslip as the run serves it. Every figure already stored. */
export interface PayslipRow {
  id: number;
  employee_id: number;
  name: string;
  employee_number: string;
  job_title: string;
  currency_code: string;
  basic: number;
  housing_allowance: number;
  transport_allowance: number;
  other_allowance: number;
  overtime: number;
  bonus: number;
  commission: number;
  extra_earnings: number;
  gross: number;
  taxable: number;
  paye: number;
  aids_levy: number;
  nssa_employee: number;
  pension_employee: number;
  union_dues: number;
  medical_aid_employee: number;
  other_deductions: number;
  net: number;
  nssa_employer: number;
  pension_employer: number;
  days_in_period: number;
  days_worked: number;
  days_unpaid_leave: number;
  bank_name: string;
  account_number: string;
  workings: string;
}

/** The run it belongs to, for the period and the reference. */
export interface PayslipRun {
  reference: string;
  period_start: string;
  period_end: string;
  pay_date: string;
  currency_code: string;
  branch?: string;
}

const two = (n: number | null | undefined) =>
  (Math.round(((n ?? 0) + Number.EPSILON) * 100) / 100)
    .toLocaleString(undefined, { minimumFractionDigits: 2,
                                 maximumFractionDigits: 2 });

/** A money cell, or nothing at all.
 *
 *  BLANK, NOT "0.00". A payslip with a nought against every allowance the
 *  pharmacy has ever paid anybody reads as fourteen things that went wrong.
 *  An absent line is absent; the lines that are there are the ones that
 *  happened. This is the one place in the product where a blank cell is right,
 *  because the row itself is omitted when there is nothing to say - the cell
 *  is only empty on the OTHER side of a line that does exist.
 */
const cell = (n: number) => (Math.abs(n) < 0.005 ? "" : two(n));

function niceDate(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined,
    { day: "2-digit", month: "short", year: "numeric" });
}

/** Earnings then deductions, each line only where there is one. */
function lines(slip: PayslipRow): Record<string, unknown>[] {
  const rows: Record<string, unknown>[] = [];
  const earn = (what: string, amount: number) => {
    if (Math.abs(amount) >= 0.005) {
      rows.push({ what, earned: cell(amount), taken: "" });
    }
  };
  const take = (what: string, amount: number) => {
    if (Math.abs(amount) >= 0.005) {
      rows.push({ what, earned: "", taken: cell(amount) });
    }
  };

  // THE BASIC IS ALWAYS PRINTED, even at nought, because a payslip with no
  // basic on it looks like a payslip that lost a line rather than somebody
  // paid entirely in allowances.
  rows.push({ what: "Basic pay", earned: two(slip.basic), taken: "" });
  earn("Housing allowance", slip.housing_allowance);
  earn("Transport allowance", slip.transport_allowance);
  earn("Other allowance", slip.other_allowance);
  earn("Overtime", slip.overtime);
  earn("Bonus", slip.bonus);
  earn("Commission", slip.commission);
  earn("Other earnings", slip.extra_earnings);

  take("PAYE", slip.paye);
  take("AIDS levy", slip.aids_levy);
  take("NSSA", slip.nssa_employee);
  take("Pension", slip.pension_employee);
  take("Union dues", slip.union_dues);
  take("Medical aid", slip.medical_aid_employee);
  take("Other deductions", slip.other_deductions);
  return rows;
}

export function payslipDoc(slip: PayslipRow, run: PayslipRun) {
  const code = slip.currency_code || run.currency_code || "";
  const deducted = (slip.paye ?? 0) + (slip.aids_levy ?? 0)
    + (slip.nssa_employee ?? 0) + (slip.pension_employee ?? 0)
    + (slip.union_dues ?? 0) + (slip.medical_aid_employee ?? 0)
    + (slip.other_deductions ?? 0);

  const meta = [
    { label: "Period", value:
        `${niceDate(run.period_start)} to ${niceDate(run.period_end)}` },
    { label: "Paid", value: run.pay_date ? niceDate(run.pay_date)
                                         : "no pay date recorded" },
    { label: "Employee", value: slip.employee_number || "no number on file" },
    { label: "Net pay", value: `${code} ${two(slip.net)}`, strong: true },
  ];

  // WHY THE NET IS WHAT IT IS, in the order the figures were worked out. The
  // commonest question a payslip is handed back with is "why is mine less
  // than last month", and the answer is almost always one of these three
  // lines rather than an error.
  const why: string[] = [];
  why.push(`Taxed on ${code} ${two(slip.taxable)} - the gross of `
           + `${code} ${two(slip.gross)}`
           + (slip.pension_employee >= 0.005
               ? ` less ${code} ${two(slip.pension_employee)} pension, which `
                 + `is deductible. NSSA is not deductible and has not been `
                 + `taken off before tax.`
               : `. Nothing is deductible before tax on this payslip.`));
  if (slip.days_unpaid_leave > 0) {
    why.push(`${slip.days_unpaid_leave} day(s) of unpaid leave in a `
             + `${slip.days_in_period}-day period came off the basic. `
             + `Allowances were not reduced.`);
  }
  if ((slip.nssa_employer ?? 0) >= 0.005
      || (slip.pension_employer ?? 0) >= 0.005) {
    why.push(`On top of the above the pharmacy paid `
             + `${code} ${two(slip.nssa_employer)} NSSA and `
             + `${code} ${two(slip.pension_employer)} pension for you. `
             + `Those are not deductions and are not part of your net pay.`);
  }

  return {
    kind: "Payslip",
    to: [
      slip.name,
      slip.job_title || "",
      run.branch && run.branch !== "every branch" ? run.branch : "",
    ].filter(Boolean),
    meta,
    columns: [
      { key: "what", label: "" },
      { key: "earned", label: `Earnings (${code})`, numeric: true,
        width: "28mm" },
      { key: "taken", label: `Deductions (${code})`, numeric: true,
        width: "28mm" },
    ],
    rows: lines(slip),
    totals: {
      what: "Gross pay / total deductions",
      earned: two(slip.gross),
      taken: two(deducted),
    },
    // THE NET, THE DAYS AND WHERE IT WENT, as the labelled strip rather than
    // as another table row - it is the figure the whole sheet is about and a
    // final row of a two-column table is not where anybody looks for it.
    // The summary strip, which the renderer calls "Ageing" by default - a
    // word about how overdue something is, on a document where nothing is.
    ageingLabel: "Summary",
    ageing: [
      { label: "Net pay", value: `${code} ${two(slip.net)}`, strong: true },
      { label: "Days worked",
        value: `${slip.days_worked} of ${slip.days_in_period}` },
      { label: "Paid into", value: slip.account_number
          ? `${slip.bank_name || "bank not named"} ${slip.account_number}`
          : "no bank account on record" },
    ],
    note: why.join(" "),
    signatures: [
      { label: "Received by", value: slip.name },
      { label: "For the pharmacy" },
    ],
  };
}

/** Print one payslip. */
export function printPayslip(head: Letterhead, slip: PayslipRow,
                             run: PayslipRun) {
  printDocument(head, payslipDoc(slip, run));
}
