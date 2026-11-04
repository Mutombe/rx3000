/**
 * The paper a transfer travels on, and the paper that settles it.
 *
 * WHY THERE IS PAPER AT ALL
 *
 * Because stock moves through a gate, in a van, past a guard, and none of
 * those people have a screen. The pharmacies' own form - an IBT CREDIT NOTE
 * from Care Xpress Central to Care Xpress Lobengula - has a block at the foot
 * for Driver Name, Vehicle Registration Nr, Driver Signature, Security
 * Signature, Original Invoice Nr, Company Reference Nr and Reason For Send
 * Back, and the copy this was modelled on carries a security stamp over the
 * signature. That block is the document: everything above it is a list the
 * system already knows, and the signatures are the only part that is evidence
 * of anything.
 *
 * So the layout follows theirs closely rather than being improved. Somebody
 * at a gate who has checked these for years should be able to read ours
 * without being taught it, and the columns are in their order for the same
 * reason.
 *
 * THREE DOCUMENTS, ONE RENDERER
 *
 *   the transfer note     goods out: what is being sent, and who had custody
 *   the receipt note      goods in: sent and counted side by side
 *   the settlement note   which count stood, and where the difference went
 *
 * All three go through `renderDocument`, which already does the letterhead,
 * the addressee block, the meta strip, the table and the totals. The only
 * thing it was missing was somewhere to sign.
 */
import { printDocument, type Letterhead } from "./document";

export type PaperLine = {
  stock_code: string;
  product: string;
  pack_size: number;
  sent: number;
  counted: number | null;
  cost?: number;
  retail?: number;
};

export type PaperNote = {
  reference: string;
  status: string;
  from_branch: string;
  to_branch: string;
  station_no: string;
  order_no: string;
  company_reference: string;
  notes: string;
  driver_name: string;
  vehicle_registration: string;
  security_signed_by: string;
  despatched_at?: string | null;
  counted_at?: string | null;
  raised_by?: string;
  counted_by?: string;
  lines: PaperLine[];
};

const when = (iso?: string | null) =>
  iso
    ? new Date(iso.endsWith("Z") ? iso : iso + "Z").toLocaleDateString(
        undefined, { day: "2-digit", month: "short", year: "numeric" })
    : "";

/**
 * A figure this document does not have.
 *
 * Never a dash. A dash in a money column reads as nought to everybody who has
 * ever seen a ledger, and a nought where the truth is "nobody has said" is
 * the quietest way for a document to be wrong. The words cost a few
 * millimetres and say exactly what is the case.
 */
const notSaid = (what: string) => `no ${what} recorded`;

const amount = (n: number | undefined, money: (v: number) => string) =>
  typeof n === "number" && Number.isFinite(n) ? money(n) : notSaid("price");

/** The custody block, which is the point of the paper. */
function custody(note: PaperNote) {
  return [
    { label: "Driver name", value: note.driver_name },
    { label: "Vehicle registration nr", value: note.vehicle_registration },
    { label: "Driver signature" },
    // BLANK, deliberately. On their form this names the invoice a send-back
    // is returning against, not this note's own number - and printing our
    // own reference here would have the document assert that every transfer
    // is a return of itself.
    { label: "Original invoice nr" },
    { label: "Security signature", value: note.security_signed_by },
    { label: "Company reference nr", value: note.company_reference },
    { label: "Reason for send back", wide: true },
  ];
}

/**
 * Goods out. Printed when the van is loaded, and it travels with the van.
 *
 * Deliberately shows the SENT quantity alone and no space to write a count
 * on. The count is a separate act on a separate sheet - a figure pencilled
 * onto the sender's own note, in the sender's own column, is how a count
 * becomes a correction to somebody else's paperwork instead of a record in
 * its own right.
 */
export async function printTransferNote(
  head: Letterhead, note: PaperNote, money: (v: number) => string,
) {
  const lines = note.lines;
  const nett = lines.reduce(
    (sum, l) => sum + (typeof l.cost === "number" ? l.cost * l.sent : 0), 0);
  const anyPriced = lines.some((l) => typeof l.cost === "number");

  printDocument(head, {
    kind: "Inter-branch transfer note",
    to: [note.to_branch],
    meta: [
      { label: "Doc no", value: note.reference },
      { label: "Date", value: when(note.despatched_at) || when(new Date().toISOString()) },
      { label: "Order no", value: note.order_no || notSaid("order number") },
      { label: "From", value: note.from_branch },
      { label: "Lines", value: String(lines.length), strong: true },
    ],
    // Their column order, not a tidier one. See the note at the top.
    columns: [
      { key: "code", label: "Stock code", width: "24mm" },
      { key: "desc", label: "Description" },
      { key: "pack", label: "P/Size", numeric: true, width: "16mm" },
      { key: "qty", label: "Qty", numeric: true, width: "18mm" },
      { key: "cost", label: "Cost", numeric: true, width: "24mm" },
      { key: "retail", label: "Retail", numeric: true, width: "24mm" },
      { key: "nett", label: "Nett", numeric: true, width: "26mm" },
    ],
    rows: lines.map((l) => ({
      code: l.stock_code || notSaid("stock code"),
      desc: l.product,
      pack: l.pack_size,
      qty: l.sent,
      cost: amount(l.cost, money),
      retail: amount(l.retail, money),
      nett: typeof l.cost === "number"
        ? money(l.cost * l.sent)
        : notSaid("price"),
    })),
    totals: anyPriced
      ? { desc: "Total", qty: lines.reduce((s, l) => s + l.sent, 0),
          nett: money(nett) }
      : { desc: "Total", qty: lines.reduce((s, l) => s + l.sent, 0) },
    note: note.notes || undefined,
    signatures: [
      { label: "Assistant", value: note.raised_by || "" },
      { label: "Station no", value: note.station_no || "" },
      ...custody(note),
    ],
  });
}

/**
 * Goods in. Sent and counted side by side, which is the whole document.
 *
 * Both numbers print whether or not they agree, and the right-hand column
 * says so in words rather than leaving the reader to subtract. A receipt that
 * prints only the figure that was accepted is a receipt that cannot be used
 * to argue, which is the one thing the people holding it need it for.
 */
export async function printReceiptNote(
  head: Letterhead, note: PaperNote,
) {
  const lines = note.lines;
  const differing = lines.filter(
    (l) => l.counted !== null && l.counted !== l.sent).length;
  // A line NOBODY counted is not a line that agrees. Counting it as one made
  // the summary read "6 of 8" on a note where five agreed, two disagreed and
  // one had never been looked at - on the document whose entire job is
  // keeping those three apart.
  const uncounted = lines.filter((l) => l.counted === null).length;
  const agreeing = lines.length - differing - uncounted;

  printDocument(head, {
    kind: "Transfer received",
    to: [note.from_branch],
    meta: [
      { label: "Doc no", value: note.reference },
      { label: "Received at", value: note.to_branch },
      { label: "Counted", value: when(note.counted_at) },
      { label: "Lines", value: String(lines.length) },
      {
        label: "Agreeing",
        value: `${agreeing} of ${lines.length}`,
        strong: true,
      },
    ],
    columns: [
      { key: "code", label: "Stock code", width: "24mm" },
      { key: "desc", label: "Description" },
      { key: "sent", label: "Sent", numeric: true, width: "18mm" },
      { key: "counted", label: "Counted", numeric: true, width: "20mm" },
      { key: "says", label: "", width: "46mm" },
    ],
    rows: lines.map((l) => ({
      code: l.stock_code || notSaid("stock code"),
      desc: l.product,
      sent: l.sent,
      // Never nought for a line nobody counted: nought is a count, and it
      // means somebody looked and found none.
      counted: l.counted === null ? "not counted" : l.counted,
      says: l.counted === null
        ? "Nobody counted this line"
        : l.counted === l.sent
          ? "Agrees"
          : "Two counts of this line disagree",
    })),
    totals: {
      desc: "Total",
      sent: lines.reduce((s, l) => s + l.sent, 0),
      counted: lines.reduce((s, l) => s + (l.counted ?? 0), 0),
    },
    note: [
      differing
        ? `${differing} line${differing === 1 ? "" : "s"} on this note `
          + `${differing === 1 ? "was" : "were"} counted differently from `
          + `what was recorded as sent. Both figures are shown above, both `
          + `branches can see them, and the difference is open until `
          + `somebody settles it. Nothing is filed against anybody.`
        : uncounted
          ? "Every line that was counted agreed with what was sent."
          : "Every line on this note was counted and agreed with what was "
            + "sent.",
      // Said explicitly, because the two totals above do not say it. A reader
      // subtracting 153 from 180 reads 27 as missing, when 25 of those are a
      // line nobody looked at - and the branch holding this piece of paper is
      // the one that gets asked about the 27.
      uncounted
        ? `${uncounted} line${uncounted === 1 ? "" : "s"} `
          + `${uncounted === 1 ? "was" : "were"} not counted at all, so the `
          + `counted total above is lower than the sent total by that much `
          + `as well. Those lines are not a shortage; nobody has looked at `
          + `them yet.`
        : "",
    ].filter(Boolean).join(" "),
    signatures: [
      { label: "Counted by", value: note.counted_by || "" },
      { label: "Signature" },
      { label: "Date", value: when(note.counted_at) },
    ],
  });
}

export type PaperSettlement = {
  reference: string;
  product: string;
  from_branch: string;
  to_branch: string;
  sent: number;
  counted: number;
  difference: number;
  counted_note: string;
  answer: string;
  settlement: string;
  carried_by: string;
  settled_by: string;
  settled_at?: string | null;
  worth: number;
};

/**
 * How a disagreement ended.
 *
 * It prints BOTH accounts - what the receiving branch wrote down and what the
 * sending branch said about it - above the decision, and names who decided.
 * A settlement that prints only the outcome is a stock adjustment with a
 * letterhead on it, and the reason this whole piece of work exists is that an
 * unexplained adjustment is what the branch carrying it gets blamed for.
 */
export async function printSettlementNote(
  head: Letterhead, row: PaperSettlement, money: (v: number) => string,
) {
  printDocument(head, {
    kind: "Transfer difference settled",
    to: [row.carried_by],
    meta: [
      { label: "Doc no", value: row.reference },
      { label: "Sent from", value: row.from_branch },
      { label: "Counted at", value: row.to_branch },
      { label: "Settled", value: when(row.settled_at) },
      { label: "Carried by", value: row.carried_by, strong: true },
    ],
    columns: [
      { key: "what", label: "" , width: "52mm" },
      { key: "value", label: "" },
    ],
    rows: [
      { what: "Product", value: row.product },
      { what: `Recorded as sent by ${row.from_branch}`, value: row.sent },
      { what: `Counted at ${row.to_branch}`, value: row.counted },
      {
        what: "Difference",
        value: `${row.difference > 0 ? "+" : ""}${row.difference} `
             + `(${money(row.worth)})`,
      },
      {
        what: "What the counter noted",
        value: row.counted_note || "nothing written down",
      },
      {
        what: `What ${row.from_branch} said`,
        value: row.answer || "nothing written down",
      },
      { what: "Decision", value: row.settlement || "no reason recorded" },
      { what: "Stock difference carried by", value: row.carried_by },
    ],
    note:
      "The stock figures for both branches have been corrected by this "
      + "amount, as one recorded movement against the branch named above.",
    signatures: [
      { label: "Settled by", value: row.settled_by || "" },
      { label: "Signature" },
      { label: "Date", value: when(row.settled_at) },
    ],
  });
}
