/**
 * The printed account statement.
 *
 * WHY AN ACCOUNT NEEDS PAPER AND A SALE DOES NOT.
 *
 * A receipt settles an argument at the counter, in person, in a minute. A
 * statement is sent to somebody who is not here, read by somebody in a
 * hospital's accounts office who has never seen this pharmacy's screens, and
 * then either paid or queried weeks later. It is the only artefact in this
 * whole feature that leaves the building, and it is the one the money
 * actually depends on: a hospital pays against a statement, and a statement
 * that cannot be reconciled to their own ledger does not get paid - it gets
 * put in a pile.
 *
 * So three things are deliberate here.
 *
 * EVERY BILL IS LISTED, never a single closing figure. "You owe 4,312.80" is
 * unanswerable: the office cannot tick it against their own records, so the
 * query comes back as "send us the detail" and a month goes by. The detail is
 * the document.
 *
 * THE AGEING IS PRINTED, because it is the sentence the pharmacy needs to be
 * able to say out loud and be right about. "This is ninety days old" is a
 * different conversation from "this is outstanding", and the difference is
 * worth the strip across the page.
 *
 * MONEY PAID IN ADVANCE IS PRINTED AS ITS OWN LINE, not netted into the
 * balance. A payer who has handed over more than they owed is entitled to see
 * the pharmacy admitting it holds their money. Netting it silently is how a
 * statement becomes something people distrust - and a reader who cannot see
 * why your figure differs from theirs assumes the difference is in your
 * favour, because it usually is.
 */
import { printDocument, type DocOptions, type Letterhead } from "./document";

/** One unpaid bill, as the statement endpoint reports it. */
export interface PaperBill {
  sale_number: string;
  created_at: string;
  total: number;
  owed: number;
  days: number;
  overdue?: boolean;
  patient: string;
}

/** One payment taken against the account. */
export interface PaperPayment {
  reference_no: string;
  taken_at: string;
  amount: number;
  currency_code: string;
  amount_in_base: number;
  reference: string;
  unallocated: number;
  cleared: number;
}

export interface PaperStatement {
  name: string;
  account_number: string;
  contact_name?: string;
  address?: string;
  terms_days: number;
  items: PaperBill[];
  owed: number;
  credit: number;
  net: number;
  overdue: number;
  buckets: Record<string, number>;
  payments: PaperPayment[];
}

const when = (iso?: string | null) =>
  iso
    ? new Date(iso.endsWith("Z") ? iso : iso + "Z").toLocaleDateString(
        undefined, { day: "2-digit", month: "short", year: "numeric" })
    : "";

/**
 * A figure this document does not have.
 *
 * NEVER A DASH. A dash in a money column reads as nought to everybody who has
 * ever seen a ledger, and a nought where the truth is "nobody recorded this"
 * is a statement making a claim it cannot support. On a document somebody
 * pays against, that is the expensive kind of wrong.
 */
const notSaid = (what: string) => `no ${what} recorded`;

/** The five ageing bands, in the order a credit controller reads them. */
const BANDS: [string, string][] = [
  ["current", "Under 30 days"],
  ["30", "30 to 59 days"],
  ["60", "60 to 89 days"],
  ["90", "90 to 119 days"],
  ["older", "120 days and over"],
];

/**
 * The statement itself: every outstanding bill, aged, with what has been paid.
 *
 * SPLIT FROM THE PRINTING DELIBERATELY. `printDocument` opens a window, so a
 * harness cannot call it; a harness that rebuilt these options itself would
 * be checking its own copy of the mapping and would agree with it whatever
 * the real one did. qa/account-statement-look.mjs calls THIS, so what it
 * photographs is the document a pharmacy prints.
 */
export function statementOptions(
  s: PaperStatement, money: (v: number) => string,
): DocOptions {
  const addressed = [s.name];
  if (s.contact_name) addressed.push(s.contact_name);
  // Their address as they gave it, a line per line. A statement posted to a
  // hospital goes to a department, not to a building.
  if (s.address) addressed.push(...s.address.split("\n").filter(Boolean));

  const meta = [
    { label: "Account", value: s.account_number || notSaid("account number") },
    { label: "Date", value: when(new Date().toISOString()) },
    {
      label: "Terms",
      value: s.terms_days > 0
        ? `${s.terms_days} days`
        // NOT "0 days", which reads as "payable instantly" and is a term
        // nobody agreed to. An account with nothing recorded has no terms,
        // and the statement says that rather than inventing one.
        : notSaid("payment terms"),
    },
    { label: "Balance due", value: money(s.net), strong: true },
  ];
  if (s.overdue > 0.005) {
    meta.splice(3, 0, { label: "Of which overdue", value: money(s.overdue) });
  }

  return {
    kind: "Statement of account",
    to: addressed,
    meta,
    columns: [
      { key: "ref", label: "Reference", width: "28mm" },
      { key: "date", label: "Date", width: "24mm" },
      { key: "who", label: "Dispensed to" },
      { key: "total", label: "Invoiced", numeric: true, width: "26mm" },
      { key: "age", label: "Age", numeric: true, width: "22mm" },
      { key: "owed", label: "Outstanding", numeric: true, width: "28mm" },
    ],
    rows: s.items.map((b) => ({
      ref: b.sale_number,
      date: when(b.created_at) || notSaid("date"),
      who: b.patient || notSaid("name"),
      total: money(b.total),
      // Days, not a date arithmetic puzzle for the reader. The word "overdue"
      // is printed where it is true, because a reader scanning for what to
      // pay first should not have to hold the terms in their head.
      age: b.overdue ? `${b.days} days, overdue` : `${b.days} days`,
      owed: money(b.owed),
    })),
    totals: { who: "Total outstanding", owed: money(s.owed) },
    ageing: [
      ...BANDS.map(([key, label]) => ({
        label,
        // Written in words where there is nothing in the band, for the same
        // reason the ledger columns are: a blank band and an unfilled band
        // look identical, and one of them is a fact.
        value: (s.buckets[key] || 0) > 0.005
          ? money(s.buckets[key]) : "nothing",
      })),
      { label: "Total", value: money(s.owed), strong: true },
    ],
    note: statementNote(s, money),
    // A STATEMENT IS NOT A CUSTODY DOCUMENT, so it carries no signature
    // block. Nobody signs for having read one, and a ruled line nobody is
    // meant to sign is furniture that makes the page look like a form.
  };
}

/** Print it. */
export async function printAccountStatement(
  head: Letterhead, s: PaperStatement, money: (v: number) => string,
) {
  printDocument(head, statementOptions(s, money));
}

/**
 * The sentence under the table.
 *
 * It has one job: tell the reader what to do, and tell them anything that
 * would otherwise make their figure disagree with ours. Credit held is
 * exactly that - the commonest reason an accounts office writes back instead
 * of paying is a balance they cannot reproduce.
 */
function statementNote(s: PaperStatement, money: (v: number) => string) {
  const said: string[] = [];
  if (s.items.length === 0 && s.credit <= 0.005) {
    return "This account is settled in full. Nothing is outstanding and "
      + "nothing is held on it.";
  }
  if (s.credit > 0.005) {
    said.push(
      `${money(s.credit)} has been paid on this account in advance of any `
      + `bill and is held against the next one, which is why the balance due `
      + `above is less than the total outstanding.`);
  }
  if (s.overdue > 0.005) {
    said.push(
      `${money(s.overdue)} is past the agreed terms. Payment of that amount `
      + `is requested now; the remainder falls due as it ages.`);
  } else if (s.items.length > 0) {
    said.push("Nothing on this account is yet past the agreed terms.");
  }
  const last = s.payments[0];
  if (last) {
    said.push(
      `The last payment received was ${money(last.amount)}`
      + `${last.currency_code && last.currency_code !== "USD"
          ? ` ${last.currency_code}` : ""}`
      + ` on ${when(last.taken_at)}`
      + `${last.reference ? `, reference ${last.reference}` : ""}.`);
  }
  said.push("Please quote the account number above when paying.");
  return said.join(" ");
}
