/** The shift's cash-up on the receipt roll, which is where a cash-up belongs.
 *
 *  WHY THIS EXISTS WHEN `TillReading` ALREADY DRAWS THE SAME FIGURES
 *
 *  `TillReading` is the sheet on screen, and its print button calls
 *  `window.print()` - a browser dialog, A4, a page somebody has to walk to a
 *  shared printer and collect. The document it produces is correct and it is
 *  the wrong object: a cash-up is handed over with the bag, at the counter,
 *  by a cashier who is already standing at a thermal printer that has the
 *  shop's name on it. So the same reading goes out as a slip, on the roll
 *  that is already loaded, in the time it takes to tear it off.
 *
 *  Nothing here recomputes anything. The figures come from
 *  `/api/shifts/{id}/z-report` - the same endpoint the sheet reads - because
 *  two renderers that each work out a variance will one day disagree, and the
 *  one in a cashier's hand is the one that gets believed.
 *
 *  WHY THE Z READ AND NOT THE X
 *
 *  A cash-up is the close: the figure the cash in the bag is checked against.
 *  That is the Z read by definition. `shifts_router.z_report` is readable on
 *  an open shift on purpose - its own docstring says so - and the reading
 *  carries a sentence saying in words that nothing is final until the shift
 *  is closed. So a slip taken at four in the afternoon is honest about what
 *  it is, rather than printing a variance against a drawer nobody has counted.
 *
 *  THREE THINGS THIS SLIP DOES DIFFERENTLY FROM THE SALE RECEIPT
 *
 *  A ZERO IS PRINTED. `receiptLines` has a `say()` that drops a line whose
 *  figure is zero, which is right on a customer's receipt - a VAT line of
 *  nothing is noise. On a cash-up it is the opposite: "Card  US$0.00" is the
 *  teller's confirmation that no card went through this till, and a missing
 *  line reads as a tender nobody thought about. Every tender prints, every
 *  time, in the same order.
 *
 *  A MISSING FIGURE IS A SENTENCE, NOT A DASH. Mid-shift there is nothing
 *  counted, so there is no variance - and a dash there would be read as
 *  zero, which is the one wrong answer. The slip says "the drawer has not
 *  been counted", the same words the sheet uses.
 *
 *  CURRENCIES ARE NEVER SUMMED. Both sit in one drawer and are counted,
 *  banked and reconciled separately. A slip with one total across them is a
 *  number nobody can act on.
 */
import { printLines, textWidth } from "./shellPrinter";
import type { Line } from "./escpos";
import type { PharmacyIdentity } from "./hooks/usePharmacy";
import { inCurrency } from "./money";

/** One currency's book, as `till_report.read` returns it. */
export interface CashUpBook {
  currency: string;
  cash: number;
  card: number;
  mobile_money: number;
  medical_aid: number;
  account: number;
  other: number;
  invoiced: number;
  tendered: number;
  owed: number;
  sales: number;
  items: number;
  ex_vat: number;
  vat: number;
}

export interface CashUpRead {
  kind: "x" | "z";
  shift_id: number;
  till_no: string;
  cashier: string;
  opened_at: string | null;
  closed_at: string | null;
  taken_at: string;
  status: string;
  books: CashUpBook[];
  voided: { count: number; value: number };
  refunded: { count: number; value: number };
  opening_float: number | null;
  counted: number | null;
  expected: number | null;
  variance: number | null;
  says: string;
}

/** The tenders, in the order a cashier thinks of them: the one that can be
 *  miscounted first, then the ones a machine or a scheme vouches for.
 *
 *  THE SAME ORDER AS `TillReading.METHODS`, deliberately. A cashier who
 *  checks the slip against the screen is comparing two lists, and two lists
 *  in different orders is how a figure gets read off the wrong row. */
const TENDERS: [keyof CashUpBook, string][] = [
  ["cash", "Cash"],
  ["card", "Card"],
  ["mobile_money", "Mobile money"],
  ["medical_aid", "Medical aid"],
  ["account", "On account"],
  ["other", "Other"],
];

/** When something happened, short enough for a 42-character roll.
 *
 *  `toLocaleString` gives "23/11/2026, 17:42:09" - the seconds are noise on a
 *  shift boundary and the slash form is ambiguous to a reader who is not sure
 *  which field is the month. So the month is named. */
function when(iso: string | null): string {
  if (!iso) return "";
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const day = String(at.getDate()).padStart(2, "0");
  const month = at.toLocaleString("en-ZW", { month: "short" });
  const time = `${String(at.getHours()).padStart(2, "0")}:`
    + String(at.getMinutes()).padStart(2, "0");
  return `${day} ${month} ${at.getFullYear()} ${time}`;
}

/** The layout a fixed-width roll needs.
 *
 *  DELIBERATELY NOT SHARED WITH `receiptLines`, WHICH HAS THE SAME FOUR
 *  HELPERS. That function renders a tax invoice - a legal record that mirrors
 *  `device-agent/printing.py` byte for byte - and lifting its internals out
 *  to be reused here would put a refactor of the sale receipt in the path of
 *  a new internal slip. The duplication is three dozen lines and is the
 *  cheaper risk; `qa/a-cash-up-slip-fits-the-roll.mjs` holds both to the same
 *  width rule so they cannot drift on the thing that matters.
 */
function layout(width: number) {
  const cut = (text: string, room: number) =>
    room <= 1 ? "" : text.slice(0, room - 1) + "…";

  /** WHICH SIDE GIVES WAY IS THE CALLER'S TO SAY, NOT A REGEX'S.
   *
   *  `receiptLines` decides this by sniffing the right-hand side with
   *  `/^[^A-Za-z]*[\d.,]+[^A-Za-z]*$/` - "does it look like a number". That
   *  test fails on every amount this pharmacy's second currency produces,
   *  because `inCurrency` returns "ZWG 123,456,789.01" and the pattern
   *  cannot get past the letters. Measured on this slip before it was
   *  changed: "Owed (schemes, accounts) ZWG 123,456,789.…" - the CENTS were
   *  truncated and an ellipsis printed in their place, on a document that is
   *  checked against a bag of cash. A dollar figure was cut correctly and a
   *  ZWG figure was not, which is the worst version: it works in testing.
   *
   *  The caller always knows whether it is writing money or words. So it
   *  says, and nothing has to be recovered from the string afterwards.
   */
  const row = (left: string, right: string, keepRight: boolean,
               extra: Partial<Line>): Line => {
    let l = left;
    let r = right;
    if (l.length + r.length + 1 > width) {
      // A FIGURE MAY NEVER BE CUT: "$13.5" is a different number from
      // "$13.50". The label gives way instead - "Owed (schemes, account…"
      // still reads as what it is.
      if (keepRight) l = cut(l, width - r.length - 1);
      // WHERE THE RIGHT IS WORDS, THE OPPOSITE IS TRUE. Cutting the label
      // gave "Served… System Administrator" on the sale receipt: it kept the
      // thing that cannot be deduced and lost the one word saying what the
      // line was.
      else r = cut(r, width - l.length - 1);
    }
    return {
      text: l + " ".repeat(Math.max(1, width - l.length - r.length)) + r,
      ...extra,
    };
  };
  /** A label and an amount. The amount survives. */
  const pair = (left: string, right: string,
                extra: Partial<Line> = {}): Line => row(left, right, true, extra);
  /** A label and words - a name, a time, a reason. The words give way. */
  const says = (left: string, right: string,
                extra: Partial<Line> = {}): Line => row(left, right, false, extra);
  /** Folded between words, never cut. An address with its last word missing
   *  is not an address, and the printer's own fold lands mid-word. */
  const fold = (text: string): string[] => {
    const out: string[] = [];
    let row = "";
    for (const word of String(text).split(/\s+/).filter(Boolean)) {
      if (!row) { row = word.slice(0, width); continue; }
      if (row.length + 1 + word.length <= width) { row += " " + word; continue; }
      out.push(row);
      row = word.slice(0, width);
    }
    if (row) out.push(row);
    return out.length ? out : [""];
  };
  const rule = (): Line => ({ text: "-".repeat(width) });
  return { pair, says, fold, rule };
}

/** The cash-up as lines for a thermal printer.
 *
 *  Exported separately from the printing so a guard can measure the document
 *  without a printer, and so the slip can be previewed later without this
 *  function having to know where it is going.
 */
export function cashUpLines(read: CashUpRead, shop: PharmacyIdentity,
                            width = 42, printedBy = ""): Line[] {
  const lines: Line[] = [];
  const { pair, says, fold, rule } = layout(width);
  /** Centred, folded between words, and the trailing blank lines belong to
   *  the BLOCK and not to each row of it.
   *
   *  Applying `extra` to every folded row gave every long sentence on the
   *  slip a blank line after each of its lines:
   *
   *      This is a reading, not a close. Nothing is
   *
   *       final until the shift is closed and the
   *
   *                  drawer counted.
   *
   *  which reads as three unrelated fragments rather than one sentence, and
   *  on paper sold by the metre it is also three centimetres of nothing. The
   *  styling - bold, tall - still applies to every row, because that is
   *  about how the text looks; only the feed is the block's.
   */
  const centred = (text: string, extra: Partial<Line> = {}): void => {
    const { feed, ...look } = extra;
    const rows = fold(text);
    rows.forEach((row, i) => {
      lines.push({
        text: row, align: "centre", ...look,
        ...(i === rows.length - 1 && feed ? { feed } : {}),
      });
    });
  };
  /** The drawer is counted in one currency - the first book's, which is what
   *  the sheet on screen does too. Named on the slip rather than assumed, so
   *  a teller holding two currencies knows which pile the variance is about. */
  const drawerCurrency = read.books[0]?.currency ?? "USD";
  const money = (code: string, n: number) => inCurrency(code, n);

  // -------------------------------------------------------------- letterhead
  // DOUBLE WIDTH ONLY WHERE IT FITS, and tall where it does not: a
  // double-width character is two across, so a 42-character roll holds 21 of
  // them and most pharmacy names are longer. Double height costs no width at
  // all, so the name is always bigger than the body of the slip.
  const roomy = shop.name.length <= Math.floor(width / 2);
  centred(shop.name, { bold: true, double: roomy, tall: !roomy });
  if (shop.registeredName && shop.registeredName !== shop.name) {
    centred(shop.registeredName);
  }
  if (shop.branch) centred(shop.branch, { bold: true });
  if (shop.address) centred(shop.address);
  if (shop.city) centred(shop.city);
  if (shop.phone) centred(shop.phone, { feed: 1 });

  // ------------------------------------------------------------- what it is
  lines.push(rule());
  // TALL, because this is the line that says what the reader is holding, and
  // a cash-up slip and a customer's receipt come off the same roll looking
  // identical from a metre away.
  centred(read.kind === "z" ? "CASH-UP (Z READ)" : "MID-SHIFT READING (X READ)",
          { bold: true, tall: true });
  lines.push(rule());

  lines.push(says("Till", read.till_no || "not numbered"));
  lines.push(says("Cashier", read.cashier || "not recorded"));
  lines.push(says("Shift", `#${read.shift_id}`));
  lines.push(says("Opened", when(read.opened_at) || "not recorded"));
  // NOT A BLANK, AND NOT A DASH. An open shift is the usual case when this
  // slip is taken, and it is a fact about the reading rather than a gap.
  lines.push(says("Closed",
                  read.closed_at ? when(read.closed_at) : "still open"));
  lines.push(says("Read taken", when(read.taken_at), { feed: 1 }));

  // ------------------------------------------------------- the books, per currency
  if (read.books.length === 0) {
    lines.push(rule());
    centred("Nothing went through this till during the shift, "
            + "so there is no reading to take.", { feed: 1 });
  }
  for (const book of read.books) {
    lines.push(rule());
    centred(book.currency, { bold: true, tall: true });
    lines.push(says("Sales", book.sales.toLocaleString()));
    lines.push(says("Items", book.items.toLocaleString(), { feed: 1 }));

    // EVERY TENDER, INCLUDING THE ZEROES. See the note at the top of this
    // file: a missing line reads as a tender nobody thought about, and this
    // is the list a teller checks their own counting against.
    for (const [key, label] of TENDERS) {
      lines.push(pair(label, money(book.currency, book[key] as number)));
    }
    lines.push(rule());
    lines.push(pair("Taken at this till", money(book.currency, book.tendered),
                    { bold: true }));
    // THE SHARE THAT NEVER REACHED THE DRAWER. Measured on a real shift: 104
    // sales invoiced USD 5,344.61 while the tenders came to 3,981.94. A slip
    // that loses the 1,362.67 holds a cashier to a figure that does not add
    // up; one that counts it as takings asks them to find money that was
    // never there.
    lines.push(pair("Owed (schemes, accounts)",
                    money(book.currency, book.owed)));
    lines.push(pair("Invoiced in total", money(book.currency, book.invoiced),
                    { bold: true }));
    lines.push(pair("Of which VAT", money(book.currency, book.vat), { feed: 1 }));
  }

  // ------------------------------------------------------------- the drawer
  lines.push(rule());
  centred("THE DRAWER", { bold: true });
  centred(`counted in ${drawerCurrency}`, { feed: 1 });
  // EACH OF THESE THREE IS EITHER AN AMOUNT OR A SENTENCE, so which side
  // gives way differs line by line. An amount must survive whole; a sentence
  // is better shortened than the label that says what it is about.
  lines.push(read.opening_float === null
    ? says("Opening float", "not counted")
    : pair("Opening float", money(drawerCurrency, read.opening_float)));
  // THE THREE FIGURES THAT ARE NULL MID-SHIFT, EACH SAID IN THE SHEET'S OWN
  // WORDS. A variance of zero against an uncounted drawer is a lie, and a
  // dash in its place is read as zero, which is the same lie more quietly.
  lines.push(read.expected === null
    ? says("Expected", "not yet - this is a reading")
    : pair("Expected", money(drawerCurrency, read.expected)));
  lines.push(read.counted === null
    ? says("Counted", "drawer not counted")
    : pair("Counted", money(drawerCurrency, read.counted)));
  if (read.variance === null) {
    lines.push({ text: "Variance" });
    centred("nothing to compare until the drawer is counted", { feed: 1 });
  } else if (read.variance === 0) {
    lines.push(pair("Variance", "exact", { bold: true, tall: true, feed: 1 }));
  } else {
    // TALL, because this is the number the slip exists for. It is the one
    // figure on the sheet that starts a conversation, and it is read across
    // a counter by somebody holding a bag of cash in the other hand.
    lines.push(pair(read.variance > 0 ? "OVER by" : "SHORT by",
                    money(drawerCurrency, Math.abs(read.variance)),
                    { bold: true, tall: true, feed: 1 }));
  }

  lines.push(rule());
  // COUNTS AND WORDS, NOT AMOUNTS - "3, worth 45" is a sentence about three
  // sales, so it is `says` rather than `pair`.
  lines.push(says("Voided", read.voided.count
    ? `${read.voided.count}, worth ${read.voided.value.toLocaleString()}`
    : "none"));
  if (read.voided.count) centred("not in the totals above");
  lines.push(says("Refunded", read.refunded.count
    ? `${read.refunded.count}, `
      + `${Math.abs(read.refunded.value).toLocaleString()} out`
    : "none", { feed: 1 }));

  // ----------------------------------------------------- the whole thing in a sentence
  // FOR SOMEBODY WHO READS NOTHING ELSE, which at the end of a shift is most
  // people. The server writes this sentence; it is not assembled here.
  if (read.says) {
    lines.push(rule());
    centred(read.says, { feed: 1 });
  }

  // -------------------------------------------------------------- the footer
  lines.push(rule());
  centred(`Printed ${when(new Date().toISOString())}`);
  if (printedBy) centred(`by ${printedBy}`);
  // WHERE A SIGNATURE GOES. This slip is handed over with a bag of money, and
  // the thing that makes it a handover rather than a printout is two people
  // putting their names on it.
  lines.push({ text: "", feed: 1 });
  lines.push({ text: "Counted by ....................." });
  lines.push({ text: "Received by ..................." , feed: 3 });
  return lines;
}

/** Put it on the roll. One copy: a second is a reprint, pressed deliberately. */
export async function printCashUpSlip(read: CashUpRead,
                                      shop: PharmacyIdentity,
                                      printedBy = ""): Promise<number> {
  return printLines(cashUpLines(read, shop, textWidth(), printedBy),
                    1, "receipt");
}
