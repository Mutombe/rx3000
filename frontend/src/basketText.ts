/** A script's lines as text somebody can take away and bring back.
 *
 *  WHY THIS EXISTS
 *
 *  A dispensing console is a scratchpad that clears. New script clears it,
 *  Escape clears it, a claim result replaces it, and a failed dispensing can
 *  leave somebody looking at an empty table with six medicines, six sets of
 *  directions, six diagnoses and six hand-authorised prices behind them. The
 *  only way back was to type the lot again, and the people doing that are
 *  testing a funder's integration, where the same basket is sent four or five
 *  times in an afternoon.
 *
 *  So the lines go on the clipboard as a block of text, and a block of text
 *  that was on the clipboard comes back as lines. The same shape is written by
 *  the console and by the claim result, which is the other place a basket is
 *  visible after the console has moved on.
 *
 *  WHY TAB SEPARATED AND NOT JSON
 *
 *  Because of where it gets pasted. A pharmacist pastes this into WhatsApp, a
 *  spreadsheet, an email to a funder, and a notes file, and only sometimes back
 *  into this product. Tabs land in Excel as columns and read as a table
 *  everywhere else; JSON reads as nothing anywhere and is the only format the
 *  parser could not have forgiven a stray space in.
 *
 *  WHY THE COLUMNS ARE READ BY NAME
 *
 *  The claim result has four things to say about a line that the console has
 *  never heard of — the funder's own code for the medicine, its verdict, what
 *  it paid, what is left for the patient. Writing those in a fixed position
 *  would mean one parser that counts cells and two screens that have to agree
 *  for ever. The header row names them, the parser reads the ones it knows, and
 *  a screen can add a column without anything else being told.
 *
 *  WHAT IT DELIBERATELY DOES NOT CARRY
 *
 *  Authorisation. A price set by hand exists because somebody put a code in,
 *  and the figure travels here only so a person can read it: pasting it back
 *  puts the number in front of the dispenser and still asks for the code. A
 *  clipboard that could re-apply an approved price is a clipboard that is an
 *  approval, and this one is a piece of paper.
 *
 *  NOTHING HERE IS A DASH. An empty cell in a spreadsheet is a cell nobody
 *  filled in; this says `not set` in words, like every other screen, and reads
 *  it back as nothing.
 */

/** The figure a column holds where nothing was set. Never a dash. */
export const NOT_SET = "not set";

/** One line of a basket, as it travels. */
export interface BasketLine {
  /** The catalogue row. The one field that makes a pasted block re-usable:
   *  a name can be typed two ways and matched to two products, and a
   *  dispensing that went out against the wrong strength is the worst
   *  possible outcome of a convenience. */
  productId: number;
  name: string;
  quantity: number;
  /** What ONE unit is charged at on this line — the hand-set price where
   *  there is one and the catalogue's otherwise. Not only the overrides: a
   *  block carrying the two prices somebody authorised and nothing against
   *  the other four would read as a script where four medicines were free.
   *  Which of them was set by hand is answered on the way back in, by
   *  comparing it against what the catalogue says today. */
  each?: number;
  /** What the scheme is asked for on this line, where that was set by hand. */
  claim?: number;
  icd10?: string;
  directions?: string;
  /** Anything the screen writing the block wants to say that the console has
   *  no field for — the funder's code, its verdict, its figures. Written out,
   *  read back, and ignored when the block is turned into a script. */
  extra?: { header: string; value: string }[];
}

/** The columns every block carries, in the order they are written. */
const CORE = ["Medicine", "Qty", "Each", "Line", "Scheme asked",
              "ICD-10", "Directions"] as const;

/** The last column on every block, and the one the parser cannot do without. */
const KEY = "Item";

/** A cell with nothing in it that could be mistaken for a column boundary. */
function cell(value: unknown): string {
  const text = value === null || value === undefined ? "" : String(value);
  return text.replace(/[\t\r\n]+/g, " ").trim();
}

/** A money figure as it is read back: plain, unsigned, and not rounded away.
 *
 *  Four places, because a tablet out of a tub of a thousand is a twentieth of
 *  a cent and two places would write it as nought.
 */
function figure(amount: number | undefined): string {
  if (amount === undefined || amount === null || !Number.isFinite(amount)) {
    return NOT_SET;
  }
  return amount.toFixed(4).replace(/0+$/, "").replace(/\.$/, ".00");
}

/** The lines as a block of text, under a title line naming what they are.
 *
 *  The title has no tab in it, which is how the parser tells it from a row.
 */
export function writeBasket(title: string, lines: BasketLine[]): string {
  const extras: string[] = [];
  for (const line of lines) {
    for (const e of line.extra ?? []) {
      if (!extras.includes(e.header) && !CORE.includes(e.header as never)
          && e.header !== KEY) {
        extras.push(e.header);
      }
    }
  }
  const headers = [...CORE, ...extras, KEY];
  const rows = [headers.join("\t")];
  for (const line of lines) {
    const by = new Map((line.extra ?? []).map((e) => [e.header, e.value]));
    const each = line.each;
    const total = each === undefined ? undefined
      : Math.round(each * Math.max(1, line.quantity || 1) * 100) / 100;
    const core: Record<string, string> = {
      Medicine: cell(line.name),
      Qty: String(Math.max(1, line.quantity || 1)),
      Each: figure(each),
      Line: figure(total),
      "Scheme asked": figure(line.claim),
      "ICD-10": cell(line.icd10) || NOT_SET,
      Directions: cell(line.directions) || NOT_SET,
    };
    rows.push(headers.map((h) => (
      // A line whose catalogue row could not be established says so in words
      // and comes back as nothing. A funder's reply names the medicine in the
      // funder's vocabulary, so this is a real case and not a defensive one.
      h === KEY ? (line.productId ? String(line.productId) : NOT_SET)
        : core[h] !== undefined ? core[h] : cell(by.get(h)) || NOT_SET
    )).join("\t"));
  }
  return [cell(title), ...rows].join("\n");
}

/** A figure read off a pasted cell, or undefined where nobody set one. */
function amountOf(text: string | undefined): number | undefined {
  const raw = (text ?? "").trim();
  if (!raw || raw.toLowerCase() === NOT_SET) return undefined;
  // A block that has been through a spreadsheet comes back with the currency
  // and the thousands separators the spreadsheet added.
  const n = Number(raw.replace(/[^0-9.\-]/g, ""));
  return Number.isFinite(n) ? n : undefined;
}

/** Lines read back out of a block that was on the clipboard.
 *
 *  Forgiving about everything except the one thing it cannot guess. A title
 *  line, blank lines, a block pasted twice, a spreadsheet's quotation marks and
 *  its currency symbols are all absorbed; a row with no `Item` is dropped,
 *  because the alternative is matching a product by name and dispensing the
 *  wrong strength.
 *
 *  Returns an empty list for text that is not one of these blocks at all, which
 *  is how a caller tells an ordinary paste from this one.
 */
export function readBasket(text: string): BasketLine[] {
  const rows = String(text || "").split(/\r?\n/)
    .map((r) => r.replace(/ /g, " "))
    .filter((r) => r.includes("\t"));
  let headers: string[] = [];
  const out: BasketLine[] = [];
  const seen = new Set<number>();
  for (const row of rows) {
    const cells = row.split("\t").map((c) => c.trim().replace(/^"|"$/g, ""));
    if (cells.includes("Medicine") && cells.includes(KEY)) {
      headers = cells;
      continue;
    }
    if (!headers.length) continue;
    const at = (header: string) => {
      const i = headers.indexOf(header);
      return i < 0 ? undefined : cells[i];
    };
    const productId = Number((at(KEY) ?? "").replace(/[^0-9]/g, ""));
    if (!productId || seen.has(productId)) continue;
    seen.add(productId);
    const quantity = Math.max(1, Math.round(amountOf(at("Qty")) ?? 1));
    const icd10 = (at("ICD-10") ?? "").trim();
    const directions = (at("Directions") ?? "").trim();
    out.push({
      productId,
      name: (at("Medicine") ?? "").trim(),
      quantity,
      each: amountOf(at("Each")),
      claim: amountOf(at("Scheme asked")),
      icd10: icd10.toLowerCase() === NOT_SET ? "" : icd10,
      directions: directions.toLowerCase() === NOT_SET ? "" : directions,
    });
  }
  return out;
}

/** Whether a piece of text is one of these blocks.
 *
 *  Asked before anything is done with a paste, so an ordinary paste into an
 *  ordinary box is never intercepted.
 */
export function looksLikeABasket(text: string): boolean {
  return readBasket(text).length > 0;
}
