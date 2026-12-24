/** The dispensing label as a PDF, at the exact size of the sticker.
 *
 *  WHY A PDF, AND NOT A PRINTER LANGUAGE.
 *
 *  There is no shortage of label printer languages. Zebra speaks ZPL, TSC and
 *  most of the cheap brands speak TSPL, older Zebras speak EPL, receipt heads
 *  speak ESC/POS. Writing a renderer for each is writing a text-layout engine
 *  per vendor — font metrics, wrapping, positioning, all of it again — and the
 *  same label then looks subtly different depending on which printer it came
 *  off. That does not scale past the second pharmacy.
 *
 *  Every one of those printers has a Windows driver, and every Windows driver
 *  can print a page. So the label is laid out once, here, as a PDF at the
 *  sticker's real size, and handed to the driver by name. The driver does the
 *  rasterising, at whatever resolution its printer has. A pharmacy that buys a
 *  different printer changes nothing: if Windows can see it, it prints, and it
 *  prints the identical label.
 *
 *  WHY IT IS WRITTEN BY HAND.
 *
 *  A PDF carrying text in the standard fonts needs no font embedding, no
 *  compression and no object streams — it is a few hundred bytes of plain
 *  structure. Pulling in a PDF library for that would be a megabyte of
 *  dependency to draw nine lines of text, in an application that is deliberate
 *  about carrying ten.
 *
 *  WHY IT IS VECTOR AND NOT A BITMAP.
 *
 *  A bitmap has to be rendered at one resolution and every printer has its own:
 *  203dpi on a ZD421, 300 on the model above it. Text in a PDF is resolution
 *  free, so the same file is crisp on both, and a 58mm sticker is small enough
 *  that a bitmap at the wrong density is visibly soft.
 */
import { Said } from "./api";
import { code128Rects, code128Width } from "./code128";
import type { Label } from "./types";
import { handedOver, onTheLabel } from "./formulation";

/** A PDF point is 1/72 inch; a millimetre is 72/25.4 of one. */
export const PT = 72 / 25.4;

/** Millimetres from the paper's edge to the BORDER, and from the border to the
 *  text. The printer's own unprintable edge is usually under 1mm.
 *
 *  WHY THERE ARE NOW TWO OF THEM.
 *
 *  A dispensing label printed beside a competitor's was the whole of the
 *  complaint, and the difference was not the data - ours carries more of it -
 *  it was that theirs sat in a ruled box with air around the words and ours
 *  began at the edge of the paper and ran to the other edge. One reads as a
 *  document and the other as a receipt somebody cut up.
 *
 *  So EDGE is paper to border and PAD is border to text. They are small
 *  because a 58x42 sticker has no space to waste: together they take 2.2mm off
 *  each side, which is about one character of the body type, and the label
 *  shrinks to fit as it always did.
 */
/*  THE TWO AXES ARE NOT THE SAME PROBLEM, so they do not get the same number.
 *
 *  Side margin is nearly free: the label is 58mm wide and the longest line on
 *  it is an address, so taking 2mm off each side costs a wrapped line on
 *  perhaps one script in twenty. Top and bottom margin is expensive: the
 *  sticker is 42mm tall, the content wants most of that, and every millimetre
 *  spent on air is taken out of the type size by `fitScale`. Spending the same
 *  on both would buy a tidy label nobody over forty can read.
 *
 *  Measured on the busiest real label in the fixtures: at 0.9mm all round the
 *  type came out at 88% of full size, and at these numbers it is back to
 *  100% with the box and the rules still there.
 */
const EDGE_X = 1.1;
/** 0.9, not 0.7. A gap sensor has a tolerance and a roll walks on the
 *  spindle, and what sits at the very bottom of a dispensed label is the
 *  barcode an inspector scans. Two tenths of a millimetre at each end is
 *  paid for several times over by the shop block now taking one line
 *  instead of two. */
const EDGE_Y = 0.9;
const PAD_X = 1.4;
const PAD_Y = 0.65;

/** The box, and the hairlines inside it. One dot at 203dpi is 0.125mm; this is
 *  drawn a shade heavier so that it survives a head with a weak element and
 *  still reads as a line rather than a smudge. */
const RULE_MM = 0.18;
/** A section rule and the air around it, in points. The same
 *  breathing room the dispensing label gives its rules: without
 *  it the line touches the text above and reads as an underline. */
const RULE_AIR_PT = 7;

/** Air above and below a section rule, in millimetres. Without it the rule
 *  touches the descenders of the line above, which looks like an underline on
 *  the wrong word. */
const RULE_GAP = 0.32;

/** How much of the label is decoration, where there is room for any.
 *
 *  DECORATION YIELDS TO DATA, ALWAYS AND IN THAT ORDER.
 *
 *  The box and the rules cost about 2.7mm of a 42mm sticker, and the busiest
 *  real label in the fixtures fitted with 0.5mm to spare before they existed -
 *  so adding them unconditionally pushed it 2.45mm off the bottom of the
 *  paper, and what falls off the bottom is the pharmacy's own name and the
 *  barcode. A prettier label that loses the audit trail is not a better label,
 *  it is a worse one that photographs well.
 *
 *  So a label is laid out in the best dressing it can afford:
 *
 *    RULED  the box and the lines across it - a normal script
 *    BOXED  the box alone - a busy one
 *    BARE   neither, and the old tight margins back - a very busy one
 *
 *  It shrinks the type first, as it always did, and only drops a tier when
 *  shrinking would take it near the legibility floor. Nothing is ever dropped
 *  that a patient, a pharmacist or an inspector reads.
 */
export type Dressing = "ruled" | "boxed" | "bare";

/** Edge and padding in millimetres for a dressing. BARE restores the margins
 *  this label had before there was a box, because without a border to sit
 *  inside, air at the edge is just paper nobody used. */
function insets(d: Dressing) {
  return d === "bare"
    ? { ex: 0, ey: 0, px: 2, py: 1.0 }
    : { ex: EDGE_X, ey: EDGE_Y, px: PAD_X, py: PAD_Y };
}

/** Below this, give up a tier of dressing rather than go on shrinking. Set
 *  above FLOOR so there is somewhere to fall back to: at FLOOR itself the
 *  label is already as small as it is allowed to be and the only thing left
 *  to give is the decoration. */
const DRESSED_FLOOR = 0.86;

/** Leading, as a multiple of the point size. */
const LEAD = 1.1;

export interface Sticker {
  /** Millimetres. The roll the pharmacy actually loaded. */
  wide: number;
  tall: number;
}

// THE ROLL THAT IS ACTUALLY ON THE MACHINE. Measured at the counter:
// 56 x 49. The old default of 58 x 42 was both too wide and 7mm too
// short, so every label was laid out for paper nobody had - which is
// most of "the text does not fit".
export const DEFAULT_STICKER: Sticker = { wide: 56, tall: 49 };

/** The three fonts a label needs, and nothing more.
 *
 *  All three are standard PDF fonts, so the file names them and every reader
 *  and driver already has them. Courier for the directions because that is
 *  what a dispensed label uses, and because a monospace face at the same point
 *  size fits more characters on a 58mm line.
 */
const FONTS = { plain: "F1", bold: "F2", mono: "F3" } as const;
export type FontName = keyof typeof FONTS;

/** The CSS for a font, so a canvas can measure and draw what the PDF will.
 *
 *  `unit` exists for the one caller that works in printer dots rather than
 *  points: rasterising a label for a Zebra means drawing at 203 to the inch,
 *  where a size in points would come out a third too small. It is a parameter
 *  rather than a second copy of these three faces, because two lists of font
 *  names is two labels that look slightly different depending on how they were
 *  printed, and that is the drift this file exists to prevent.
 */
export function cssFontFor(font: FontName, size: number, unit: "pt" | "px" = "pt"): string {
  return font === "plain" ? `${size}${unit} Helvetica, Arial, sans-serif`
    : font === "bold" ? `bold ${size}${unit} Helvetica, Arial, sans-serif`
    : `bold ${size}${unit} "Courier New", Courier, monospace`;
}

/** How wide a string is, in points, in the font the PDF will use.
 *
 *  Measured with a canvas rather than from a table of font metrics: the canvas
 *  has the real face and gives the real advance widths, and a wrapping rule
 *  that disagrees with the renderer by a few per cent is a rule that overflows
 *  the sticker on exactly the long names that matter.
 *
 *  Falls back to a flat estimate where there is no canvas rather than refusing
 *  to produce a label.
 */
let ruler: CanvasRenderingContext2D | null | undefined;
/** Exported so a guard can measure a label the way the label was measured.
 *  A check that asks a second ruler whether the first one was right is not a
 *  check - it is two rulers, and the day they disagree the guard is green and
 *  the sticker is wrong. */
export function widthOf(text: string, font: FontName, size: number): number {
  if (ruler === undefined) {
    try { ruler = document.createElement("canvas").getContext("2d"); }
    catch { ruler = null; }
  }
  if (!ruler) {
    // No canvas: a build script, a test, a server. Estimated from the widths
    // these faces actually have, and deliberately on the generous side —
    // Courier is exactly 0.6em, and Helvetica averages near 0.5em in mixed
    // case but closer to 0.62em in the bold capitals a medicine name is set
    // in. An estimate that runs narrow reports a label as fitting when it does
    // not, which is the one answer worth never giving.
    const em = font === "mono" ? 0.6 : font === "bold" ? 0.62 : 0.55;
    return text.length * size * em;
  }
  ruler.font = cssFontFor(font, size);
  return ruler.measureText(text).width;
}

/** Break text to a width, on spaces where it can and mid-word where it must.
 *
 *  A medicine name is one long token often enough — AMOXYCILLIN/CLAVULANATE —
 *  that breaking only on spaces puts it past the edge of the sticker, where the
 *  driver clips it without saying so.
 */
function wrap(text: string, font: FontName, size: number, limit: number,
              firstLimit = limit): string[] {
  const out: string[] = [];
  // The first line is often narrower than the rest, because something sits
  // beside it. Only that line pays for it: the quantity and the classification
  // occupy the top right corner and nothing below it, so wrapping every line of
  // a medicine name to the width left over turned a two-line name into four.
  const widthAt = () => (out.length === 0 ? firstLimit : limit);
  for (const paragraph of String(text ?? "").split(/\n+/)) {
    let line = "";
    for (const word of paragraph.split(/\s+/).filter(Boolean)) {
      const next = line ? `${line} ${word}` : word;
      if (widthOf(next, font, size) <= widthAt()) { line = next; continue; }
      if (line) { out.push(line); line = ""; }
      let rest = word;
      while (widthOf(rest, font, size) > widthAt() && rest.length > 1) {
        let cut = rest.length;
        while (cut > 1 && widthOf(rest.slice(0, cut), font, size) > widthAt()) cut -= 1;
        out.push(rest.slice(0, cut));
        rest = rest.slice(cut);
      }
      line = rest;
    }
    if (line) out.push(line);
  }
  return out;
}

/** Text inside a PDF string. Three characters end the string or escape it. */
function pdfText(s: string): string {
  return String(s ?? "")
    // WinAnsi is a single-byte encoding and the standard fonts use it. A
    // character outside it would be written as a byte meaning something else,
    // so anything beyond Latin-1 is dropped rather than mistranslated.
    .replace(/[^\x20-\x7E\xA0-\xFF]/g, "")
    .replace(/\\/g, "\\\\")
    .replace(/\(/g, "\\(")
    .replace(/\)/g, "\\)");
}

interface Block {
  at: number;                       // points from the top
  lines: string[];
  font: FontName;
  size: number;
  align: "left" | "right";
}

/** How tall the barcode's bars are, in millimetres, before any shrinking.
 *
 *  Small for a barcode and deliberately so: this is a 42mm sticker that was
 *  already full. Four millimetres of bar reads reliably on a handheld at the
 *  distance somebody actually scans a dispensed pack, and every tenth of a
 *  millimetre beyond that is taken from the directions. */
const BAR_MM = 4.0;
/** Between the last line of text and the bars. */
const BAR_GAP_MM = 0.9;

/** Everything on the sticker, in the order it is read, measured before it is
 *  drawn so the whole thing can be checked against the paper.
 *
 *  `scale` shrinks every size and every gap together. See `fitScale` below for
 *  why that exists: a label with warnings on it did not fit this sticker and
 *  never had. */
function layout(l: Label, sticker: Sticker, scale = 1, dress: Dressing = "ruled"):
    { blocks: Block[]; usedMm: number; bars: boolean; rules: number[] } {
  const { ex, ey, px, py } = insets(dress);
  const inner = (sticker.wide - (ex + px) * 2) * PT;
  const blocks: Block[] = []; 
  const s = (n: number) => n * scale;
  const rules: number[] = [];
  let y = 0;

  /** A hairline across the label, with air either side of it.
   *
   *  Where the sections are divided is a judgement about who reads what. The
   *  first section is the patient's - the medicine, how to take it, what to
   *  watch for - and it is the only part most people will ever read. The
   *  second is the audit trail, which matters to a pharmacist, an inspector
   *  and a funder. The third is whose pharmacy dispensed it. Three readers,
   *  two lines.
   */
  const rule = () => {
    if (dress !== "ruled") return;
    y += s(RULE_GAP) * PT;
    rules.push(y);
    y += s(RULE_GAP) * PT;
  };

  const put = (text: string, font: FontName, size: number, gap = 1.5,
               firstLimit = inner) => {
    const lines = wrap(text, font, s(size), inner, firstLimit);
    if (!lines.length) return;
    blocks.push({ at: y, lines, font, size: s(size), align: "left" });
    y += lines.length * s(size) * LEAD + s(gap);
  };

  // The medicine, with the quantity and the classification beside it. The name
  // gets the width left over after them, so it wraps rather than runs under.
  /* WHAT IS IN THE BOX, AND NOT HOW IT MAY BE SOLD.

     Asked for: "remove the Categories for Distribution in the drug label
     [HR, PM etc], they are not necessary to put there". HR, P and PIM say
     how a medicine may be DISTRIBUTED - who may sell it, and whether a
     pharmacist must be involved. That decision is taken before the box
     reaches the counter, so by the time a sticker prints it tells the
     patient nothing and costs the medicine's name its width. */
  const badge = [handedOver(l)].filter(Boolean).join("   ");
  const badgeW = badge ? widthOf(badge, "bold", s(7.0)) + 6 : 0;
  // THE NAME WITHOUT SAYING THE STRENGTH TWICE.
  //
  // This pasted the strength column after the name regardless, and most of
  // this catalogue's names already carry it: PROCEDYL LINCTUS 100ML with a
  // strength of 100ML printed "PROCEDYL LINCTUS 100ML 100ML" on the bottle.
  // Measured at CareXpress, 7,110 products repeat their strength that way.
  // `fullName` has appended a column only where the name does not already
  // say it since the day it was written; the three label paths were the ones
  // not asking it.
  put(onTheLabel(l), "bold", 7.4, 0.9,
      inner - badgeW);
  if (badge) {
    blocks.push({ at: 0, lines: [badge], font: "bold", size: s(7.0),
                  align: "right" });
  }

  put(String(l.dosage_instructions ?? "").toUpperCase(), "mono", 6.8, 1.2);
  if (l.warnings) put(String(l.warnings).toUpperCase(), "bold", 6.0, 2);

  // Between what the patient reads and what the record keeps.
  rule();

  const batch = [
    l.batch_number ? `Batch. ${l.batch_number}` : "",
    l.expiry_date ? `Exp. ${new Date(l.expiry_date).toLocaleDateString("en-GB")}` : "",
  ].filter(Boolean).join("  ");
  if (batch) put(batch, "plain", 5.0, 0.35);
  if (l.manufacturer) put(`Mfr. ${l.manufacturer}`, "plain", 5.0, 0.35);
  // The patient, then when it was handed over on the line under it. They shared
  // a line once and it read as a name running into a date.
  if (l.patient_name) put(l.patient_name, "bold", 6.4, 0.25);
  if (l.dispensed_at) {
    put(new Date(l.dispensed_at).toLocaleString("en-GB", { hour12: false }),
        "plain", 5.0, 0.35);
  }
  if (l.dispensed_by) put(`Dispensed by. ${l.dispensed_by}`, "plain", 5.0, 0.25);
  if (l.doctor_name) put(`Doc. ${l.doctor_name}`, "plain", 5.0, 0.35);

  const ref = [
    l.rx_number ? `RxNo. ${l.rx_number}` : "",
    (l.item_count ?? 0) > 1 ? `Item. ${l.item_number} of ${l.item_count}` : "",
    l.doctor_practice_no ? `Prof# ${l.doctor_practice_no}` : "",
    l.branch_code ? `[${l.branch_code}]` : "",
  ].filter(Boolean).join("  ");
  if (ref) put(ref, "plain", 5.0, 0.9);

  // Between the record and whose pharmacy kept it.
  rule();

  // Whose pharmacy dispensed it, and how to reach them.
  const who = l.branch_name || l.pharmacy_name;
  const where = l.branch_address || l.pharmacy_address;
  const phone = l.branch_phone || l.pharmacy_phone;
  // THE TELEPHONE RIDES ON THE SHOP'S NAME, which is where the space for
  // bigger directions comes from.
  //
  // These were three stacked lines and the telephone was the largest type on
  // the label after the medicine itself - larger than the directions the
  // patient is supposed to follow. A name on the left and a number on the
  // right is one line instead of two, it reads as a letterhead rather than a
  // list, and it gives about 2.5mm back to the top of the label where it is
  // actually read.
  const tel = phone ? `Tel: ${phone}` : "";
  const telW = tel ? widthOf(tel, "bold", s(6.0)) + 6 : 0;
  const shopAt = y;
  if (who) put(who, "bold", 6.0, 0.2, inner - telW);
  if (tel) {
    blocks.push({ at: shopAt, lines: [tel], font: "bold", size: s(6.0),
                  align: "right" });
  }
  if (where) put(where, "plain", 5.0, 0.2);

  // NO BARS ON THIS STICKER ANY MORE.
  //
  // Asked for from the dispensary: "Lets remove the barcode and the label
  // and make sure our text is very visible". The bars and the gap above
  // them took 4.9mm off a sticker that the directions were already being
  // shrunk to fit, and every tenth of that was coming out of the one part
  // of the label a patient actually reads.
  //
  // SAID PLAINLY, BECAUSE IT IS A REAL COST: the note that was here
  // recorded that MCAZ expect a dispensed script to carry a barcode. The
  // Script barcode sticker is still a document this product prints - see
  // `DOC_KINDS` - so a pack that needs the number carries it on a second
  // sticker, which is how it worked before the bars were put on this one.
  // The decision is the pharmacy's; the consequence is written here so it
  // is not rediscovered during an inspection.
  const bars = false;

  return { blocks, usedMm: y / PT + (ey + py) * 2, bars, rules };
}

/** The largest scale at which this label fits the paper it is going on.
 *
 *  THE LABEL DID NOT FIT, AND NEVER HAD.
 *
 *  A plain label measured 40.5mm of a 42mm sticker, which is where everybody
 *  stopped looking. Put warnings on it, a long generic name and directions for
 *  a course of antibiotics, and the same layout wants 54mm. Twelve millimetres
 *  fall off the bottom of the sticker, and what falls off is the pharmacy's
 *  own name, address and telephone number. Nothing anywhere said so, because a
 *  printer driver clips in silence.
 *
 *  So the label is measured and shrunk until it fits, rather than laid out at
 *  fixed sizes and hoped over. Text loses a little size on a busy script; on a
 *  quiet one nothing changes at all.
 *
 *  THE FLOOR IS A LEGIBILITY FLOOR, NOT A SAFETY VALVE.
 *
 *  Directions are set at 5.9pt, so 0.78 puts them at 4.6pt, which is about as
 *  small as a 203dpi thermal head renders something a patient has to read
 *  standing in their own kitchen. Shrinking further would make every label
 *  "fit" and some of them unreadable, which is worse than overflowing: an
 *  overflowing label is at least visibly wrong. At the floor the label is laid
 *  out at the floor and `labelHeightMm` reports the overflow honestly, so the
 *  checks can still fail.
 */
const FLOOR = 0.78;

/** How far the text may be enlarged to fill a sticker it does not fill.
 *
 *  `fitScale` only ever shrank - it returned 1 the moment the label fitted
 *  and stopped. On a bigger roll that left the words at their smallest
 *  legible size with a third of the paper blank, which is the whole of
 *  "make sure our text is very visible". A ceiling because a label is
 *  still a label - but the first ceiling chosen here, 1.5, was timid: it
 *  left 17.5mm of a 49mm sticker blank on an ordinary script, which is
 *  the "not utilizing space at the bottom" this was meant to fix.
 *
 *  2.4 FILLED THE PAPER AND WAS THE WRONG WAY TO DO IT. Set that large,
 *  a two-line script came out at 15pt - legible from across the shop and
 *  nothing like a dispensing label. Asked for plainly: "perfectly visible
 *  and NORMALLY SIZED but also perfectly positioned".
 *
 *  Those are two jobs and only one of them is the type size. The size
 *  rises to a sane reading size and stops; what is left over is handled
 *  by `spread` below, which pushes the sections apart so the label is
 *  filled by POSITION rather than by inflating the words.
 */
const CEILING = 1.6;

/** Slack shared out between the sections, so a short label sits on the
 *  whole sticker instead of bunching into the top corner.
 *
 *  A label is three sections - what the patient reads, the audit trail,
 *  whose pharmacy dispensed it - divided by rules. With the type at a
 *  normal size a short script leaves millimetres over, and every one of
 *  them fell at the bottom: the words crowded into the top left and a
 *  third of the paper sat blank under them. Reported with a photograph of
 *  the roll, three stickers in a row, all the same shape.
 *
 *  The gaps take the slack, not the leading: lines inside a section stay
 *  exactly as tight as they were set, which is what keeps a sig readable.
 *  So the shop block ends up at the foot of the sticker, where it is on
 *  the one label nobody complained about.
 */
/** The rules that have something BELOW them, which are the only ones a
 *  share of the slack can push anything apart at.
 *
 *  A label with a medicine, a direction and a warning and nothing else
 *  still draws a divider - the section below it is simply empty. Counting
 *  that as a gap sent the whole slack into it: the rule slid to the foot
 *  of the sticker and the words did not move at all, which is precisely
 *  the label in the photograph. Measured: text ending at 24.1mm on a 49mm
 *  sticker with the slack "distributed".
 */
function movingGaps(blocks: Block[], rules: number[]): number[] {
  return rules.filter((r) => blocks.some((b) => b.at >= r));
}

function spread(usedMm: number, sticker: Sticker, gaps: number):
    { per: number; top: number } {
  const slack = sticker.tall - usedMm;
  // A hair of slack is not worth moving anything for, and a label that
  // did not fit has none to give.
  if (slack <= 0.6) return { per: 0, top: 0 };
  // NO RULES MEANS NO GAPS TO SHARE IT BETWEEN, and that is the label
  // that was photographed: a medicine, a direction, a warning and
  // nothing else, so no section divider is drawn and there is nowhere to
  // push anything apart. Spreading by zero left it exactly where it was -
  // 24mm of text at the top of a 49mm sticker.
  //
  // Centred, then. A short label hanging in the middle of its paper is
  // what a human would do with it, and it is the only arrangement that
  // does not read as a misprint.
  if (gaps < 1) return { per: 0, top: (slack * PT) / 2 };
  return { per: (slack * PT) / gaps, top: 0 };
}

function fitScale(l: Label, sticker: Sticker, dress: Dressing = "ruled"): number {
  // IT GROWS AS WELL AS SHRINKS. If the label already fits, find how much
  // bigger it can be set before it stops fitting, rather than stopping at
  // the size it happened to be written in.
  if (layout(l, sticker, 1, dress).usedMm <= sticker.tall) {
    let small = 1, big = CEILING;
    if (layout(l, sticker, big, dress).usedMm <= sticker.tall) return big;
    for (let i = 0; i < 12; i++) {
      const mid = (small + big) / 2;
      if (layout(l, sticker, mid, dress).usedMm <= sticker.tall) small = mid;
      else big = mid;
    }
    return small;
  }
  let low = FLOOR, high = 1;
  for (let i = 0; i < 12; i++) {
    const mid = (low + high) / 2;
    if (layout(l, sticker, mid, dress).usedMm <= sticker.tall) low = mid;
    else high = mid;
  }
  return low;
}

/** The dressing this label can afford, and the scale that goes with it.
 *
 *  ONE DECISION, MADE ONCE. The text placement, the barcode, the box and the
 *  rules are drawn by four different functions and every one of them has to
 *  agree about which dressing it is - a border drawn for a label whose words
 *  were placed for no border is a line through the middle of an address.
 */
export function labelPlan(l: Label, sticker: Sticker = DEFAULT_STICKER):
    { scale: number; dress: Dressing } {
  for (const dress of ["ruled", "boxed"] as Dressing[]) {
    const scale = fitScale(l, sticker, dress);
    if (scale >= DRESSED_FLOOR) return { scale, dress };
  }
  return { scale: fitScale(l, sticker, "bare"), dress: "bare" };
}

/** One line of the label, placed. Points, measured from the TOP left, which is
 *  how a label is read and how a canvas draws.
 *
 *  Exported so that anything showing the label draws exactly what the PDF
 *  contains, from the same numbers. A preview computed separately is a preview
 *  that drifts, and the whole reason this file exists is that nobody could see
 *  a label before it came off a roll.
 */
export interface Placed {
  text: string; x: number; y: number; font: FontName; size: number;
}

/** Where the bars go, in points from the top left, or null for no barcode.
 *
 *  Exported for the same reason `labelPlacement` is: whatever draws a preview
 *  draws these exact rectangles, so nothing can show a barcode the printer
 *  does not produce.
 */
export interface Bars {
  rects: { x: number; y: number; w: number; h: number }[];
  /** The module width in millimetres, which is what decides whether a scanner
   *  can read it at all. */
  moduleMm: number;
  text: string;
}

export function labelBarcode(l: Label, sticker: Sticker = DEFAULT_STICKER): Bars | null {
  // NONE ON THIS STICKER. `layout` stopped reserving room for the bars;
  // this draws them, and the two are separate functions - so leaving this
  // one alone would have printed a barcode over the words that moved up
  // into the space it used to hold. Measured before this line was added:
  // the plan said no bars and this still answered with some.
  //
  // The Script barcode sticker is unaffected: it is its own document and
  // builds its own bars. See `DOC_KINDS`.
  return null;

  // eslint-disable-next-line no-unreachable
  const text = String(l.rx_number ?? "").trim();
  if (!text) return null;
  const modules = code128Width(text);
  if (!modules) return null;

  const { scale, dress } = labelPlan(l, sticker);
  const { usedMm } = layout(l, sticker, scale, dress);
  const { ex, ey, px, py } = insets(dress);
  const inner = (sticker.wide - (ex + px) * 2) * PT;
  const unit = inner / modules;
  // Sitting on the bottom padding rather than directly under the text: on a
  // label that shrank, the spare millimetre belongs between the words and the
  // bars, where it keeps both readable.
  const top = Math.max(
    (usedMm - ey - py - BAR_MM) * PT,
    (sticker.tall - ey - py - BAR_MM) * PT);
  return {
    rects: code128Rects(text).map((r) => ({
      x: (ex + px) * PT + r.x * unit, y: top, w: r.width * unit,
      h: BAR_MM * PT,
    })),
    moduleMm: unit / PT,
    text,
  };
}

export function labelPlacement(l: Label, sticker: Sticker = DEFAULT_STICKER): Placed[] {
  const W = sticker.wide * PT;
  const { scale, dress } = labelPlan(l, sticker);
  const { ex, ey, px, py } = insets(dress);
  const left = (ex + px) * PT;
  const out: Placed[] = [];
  const { blocks, rules, usedMm } = layout(l, sticker, scale, dress);
  // THE SLACK GOES INTO THE GAPS BETWEEN SECTIONS, not under them. A
  // block is pushed down by one share for every rule above it, so the
  // sections separate and the shop block lands at the foot of the
  // sticker. `labelFurniture` moves the rules by the same arithmetic -
  // see the note there; a rule drawn where the text is not is worse than
  // either of them being in the wrong place.
  const moving = movingGaps(blocks, rules);
  const { per, top } = spread(usedMm, sticker, moving.length);
  const shift = (at: number) =>
    top + per * moving.filter((r) => r <= at).length;
  for (const block of blocks) {
    block.lines.forEach((text, i) => {
      const x = block.align === "right"
        ? W - left - widthOf(text, block.font, block.size)
        : left;
      out.push({ text, x,
                 y: (ey + py) * PT + block.at + shift(block.at)
                    + (i + 1) * block.size * LEAD,
                 font: block.font, size: block.size });
    });
  }
  return out;
}

/** The box round the label and the lines across it, as filled rectangles.
 *
 *  Rectangles rather than strokes because all three renderers already draw
 *  filled rectangles for the barcode, and a stroked path would need a fourth
 *  way of saying the same thing in ZPL, in PDF and on a canvas. A hairline IS
 *  a very thin filled rectangle, and this way the PDF, the sticker off the
 *  roll and the preview are the same drawing - which is the rule the rest of
 *  this file is built on.
 *
 *  Exported beside `labelPlacement` and `labelBarcode` for that reason: there
 *  are three renderers and there must not be three layouts.
 */
/** A TYPED LABEL, LAID OUT BY THE SAME RULES AS A DISPENSED ONE.
 *
 *  WHY THIS IS HERE AND NOT A STYLESHEET.
 *
 *  A typed label used to be printed as HTML with `font-size: 9pt` on whatever
 *  paper the printer said it had, and - worse - the console sent it down the
 *  PRICE roll as plain receipt text. So it came off nothing like the preview
 *  beside the typing and nothing like the size of the sticker. Reported from
 *  the counter: "the free type label print looks like shit, its not even
 *  looking like its looking in the preview and its not aligned with the size
 *  of the label paper like all other labels are."
 *
 *  Every other label in this product is one layout feeding three renderers -
 *  ZPL, a canvas raster and a PDF - so that the sticker, the preview and the
 *  file are the same drawing. A typed label is now the same: this returns
 *  `Placed[]` exactly as `labelPlacement` does, so it draws through all three
 *  without any of them knowing it is typed.
 *
 *  IT SHRINKS TO FIT RATHER THAN SPILLING. The sticker is a fixed piece of
 *  paper and sixteen lines of free text have no natural size, so the point
 *  size comes down until the lines fit - to a floor, below which the label is
 *  clipped instead, because a sticker nobody can read is worse than a sticker
 *  missing its last line.
 *
 *  BOTH WAYS, WHICH IT DID NOT DO. The fit was measured down the paper only:
 *  four short lines passed at 9pt however long they were, and the longest ran
 *  straight out through the border and off the die-cut. The comment below
 *  claimed the right edge was "clipped character by character" and no such
 *  code was ever written - `shown` was the whole line. Photographed at the
 *  counter: an ibuprofen label whose directions lost their last word and
 *  whose address crossed the box.
 *
 *  So the widest line is measured too, with `widthOf`, which asks the canvas
 *  for the real advance of the real face - the same measurement the dispensed
 *  label and the quote are laid out with. Shrinking is the right answer
 *  rather than wrapping: a wrap invents a line the person typing never saw,
 *  and this editor shows them sixteen lines and a preview of the sticker.
 */
/** A typed label, laid out the way a dispensing label is.
 *
 *  WHAT IT LOOKED LIKE BEFORE. Six lines of text in the top-left corner of a
 *  56x49 sticker with two thirds of it blank - "right now its just clustered
 *  in the corner". Three faults, and only one of them was the size:
 *
 *  NOTHING WRAPPED, so the longest line governed everything. "9281 Metro
 *  Hypermarket, Kwekwe Township, Kwekwe," does not fit at 16pt, so the walk
 *  came down until THAT line fitted and set every other line at the same
 *  small size - while the paper below stayed empty. A line too long for the
 *  sticker is a line to break, not a reason to shrink the label.
 *
 *  IT HUGGED THE TOP. Rows were laid from the first inset downwards and
 *  whatever was left over stayed blank at the bottom, so a short note sat in
 *  a corner of a large sticker.
 *
 *  AND IT HAD NO STRUCTURE. The dispensing label separates what the medicine
 *  is from who dispensed it with a rule across the sticker. The typed one is
 *  usually the same shape - the counter types the medicine, a blank line,
 *  then the pharmacy - and drew it as one undifferentiated block.
 *
 *  So: wrap first, size to the WRAPPED line count, rule where a blank line
 *  was typed, and spread what is left over the gaps rather than leaving it
 *  all at the bottom.
 */
export function typedPlacement(lines: string[],
                               sticker: Sticker = DEFAULT_STICKER): Placed[] {
  return typedLayout(lines, sticker).text;
}

/** Where the section rules go on a typed label, in points from the top. */
export function typedRules(lines: string[],
                           sticker: Sticker = DEFAULT_STICKER): number[] {
  return typedLayout(lines, sticker).rules;
}

function typedLayout(lines: string[], sticker: Sticker):
    { text: Placed[]; rules: number[] } {
  const rows = lines.map((l) => (l ?? "").trimEnd());
  if (!rows.some((l) => l.trim())) return { text: [], rules: [] };

  const { ex, ey, px, py } = insets("boxed");
  const left = (ex + px) * PT;
  const top = (ey + py) * PT;
  const room = {
    w: (sticker.wide - (ex + px) * 2) * PT,
    h: (sticker.tall - (ey + py) * 2) * PT,
  };

  //: A typed row, once it has been broken to the paper's width.
  type Row = { text: string; font: FontName; rule: boolean; foot: boolean };

  // THE PHARMACY BLOCK IS SET SMALLER, the way it is on a dispensing label.
  // Everything at one size made "SHAKE WELL BEFORE USE" and the telephone
  // number equally loud, and at 16pt the address wrapped three times and
  // the last line sat on the border. What a patient needs to read across
  // the room is the medicine; the address is for when they are already
  // holding the box.
  const FOOT = 0.68;

  /** Break every typed line to the sticker at this size.
   *
   *  The FIRST typed line is the heading and stays bold; its continuations
   *  are bold too, so a medicine name that runs over two lines does not
   *  change weight half way through.
   */
  const broken = (pt: number): Row[] => {
    const out: Row[] = [];
    // Everything after the FIRST blank line is the footer.
    let past = false;
    rows.forEach((text, i) => {
      const font: FontName = i === 0 ? "bold" : "plain";
      const at = past ? pt * FOOT : pt;
      if (!text.trim()) {
        past = true;
        // A BLANK LINE IS A SECTION BREAK, not an empty row. The counter
        // types one between the medicine and the pharmacy; the dispensing
        // label draws a rule in exactly that place, so this one does too.
        // Never the first or last thing on the sticker - a rule with
        // nothing above or below it is a line across blank paper.
        if (out.length) out.push({ text: "", font, rule: true, foot: true });
        return;
      }
      for (const piece of wrap(text, font, at, room.w)) {
        out.push({ text: piece, font, rule: false, foot: past });
      }
    });
    while (out.length && out[out.length - 1].rule) out.pop();
    return out;
  };

  /** What this many rows costs, in points, rules and their air included. */
  const sizeOf = (r: Row, pt: number) => (r.foot ? pt * FOOT : pt);
  const costOf = (list: Row[], pt: number) =>
    list.reduce((sum, r) =>
      sum + (r.rule ? RULE_AIR_PT : sizeOf(r, pt) * LEAD), 0);

  // THE SIZE IS CHOSEN, NOT DECLARED, and it is chosen on the WRAPPED count.
  // A line that is too wide now costs a second row rather than shrinking the
  // whole label, which is the change that lets a short note be set large.
  const FLOOR = 4.5;
  // 16 rather than higher: past that a single word fills the sticker and
  // starts to look like a mistake rather than a label.
  const CEIL = 16;
  let size = CEIL;
  // A DESCENDER'S WORTH IS RESERVED. The walk used to fill to the last
  // available point, so the final baseline landed within a hair of the box
  // and the tail of a "g" or the "593" of a telephone number sat ON the
  // border. A baseline is not the bottom of the text.
  const DESCENDER = 0.3;
  const fits = (pt: number) =>
    costOf(broken(pt), pt) <= room.h - pt * FOOT * DESCENDER;
  while (size > FLOOR && !fits(size)) size -= 0.25;

  const list = broken(size);
  const used = costOf(list, size);

  // SPREAD DOWN THE PAPER. Whatever is left over is shared between the
  // section breaks, so the pharmacy block sits at the foot of the sticker
  // the way it does on a dispensing label, rather than everything bunching
  // under the first line. With no break to share it, the block is centred -
  // a short note in the middle of a sticker reads as deliberate, and the
  // same note in the top corner reads as a misprint.
  const breaks = list.filter((r) => r.rule).length;
  // THE RESERVE COMES OUT OF THE SLACK, not just out of the fit test. The
  // spread exists to push the pharmacy block to the foot of the sticker,
  // and it was doing that so thoroughly that the last baseline landed on
  // the border whatever the fit walk had decided - the slack it shared out
  // put back exactly the room the walk had kept. A descender's worth is
  // withheld here so the block sits at the foot rather than on the line.
  const slack = Math.max(0, room.h - used - size * FOOT * DESCENDER * 2);
  const share = breaks ? slack / breaks : 0;
  let y = top + (breaks ? 0 : slack / 2);

  const text: Placed[] = [];
  const rules: number[] = [];
  for (const row of list) {
    if (row.rule) {
      y += RULE_AIR_PT / 2;
      rules.push(y);
      y += RULE_AIR_PT / 2 + share;
      continue;
    }
    const at = sizeOf(row, size);
    y += at * LEAD;
    // A LINE THAT WOULD CROSS THE BORDER IS NOT DRAWN. No tolerance: the
    // old `+ size * 0.2` let a descender sit on the rule, which is what
    // put "793 593" on the bottom edge of the box.
    if (y > top + room.h) break;
    // Clipped at the right edge character by character. Only reachable at
    // the FLOOR, where there is no room left to give and one line losing
    // its tail beats a line crossing the border.
    let shown = row.text;
    while (shown.length > 1 && widthOf(shown, row.font, at) > room.w) {
      shown = shown.slice(0, -1);
    }
    text.push({ text: shown, x: left, y, font: row.font, size: at });
  }
  return { text, rules };
}

/** WHAT A PRICE QUOTE IS, AND WHY IT IS NOT A RECEIPT.
 *
 *  THE FAULT THIS REPLACES. The quote was built as `Line[]` - a list of
 *  strings padded to a column count with `padEnd` and `padStart` - and drawn
 *  by `linesRaster`, which lays monospace characters on a grid. Three things
 *  went wrong with that, and all three are visible on the photograph that
 *  prompted this:
 *
 *    IT WAS A CHARACTER TOO WIDE, on every single item row. The row is
 *    `nn name qty price` with nameW = width - 3 - 7 - 9, which sums to
 *    width + 1. Not sometimes: always, every row, since the day it was
 *    written. The figures line above it was never truncated at all, so a
 *    four-figure gross ran off the edge on top of that.
 *
 *    THE COLUMN COUNT CAME FROM THE RECEIPT ROLL. `textWidth()` is the
 *    receipt printer's width setting less its margins. A die-cut label is
 *    not the receipt roll and has no reason to share its width, so the
 *    quote was laid out for one piece of paper and printed on another.
 *
 *    IT HAD NO IDEA WHERE THE LABEL ENDED. Characters on a grid have no
 *    page: the shop block ran past the die-cut onto the next sticker, so
 *    one label carried a header with nothing under it and the next carried
 *    a quote with no shop name on it.
 *
 *  So it is drawn here instead, with the machinery the dispensed label has
 *  used all along: real faces, measured advances, a border, hairline rules,
 *  and a height checked against the paper before anything is sent.
 *
 *  MEASURED, NEVER COUNTED. Every column here is positioned with `widthOf`,
 *  which asks the canvas for the real advance width of the real face. A
 *  padded column is a guess that the printer's font is the one the padding
 *  assumed; a measured one is right on any face, at any size, on any roll.
 *  That is what makes "it fits however the label is loaded" a property
 *  rather than a hope.
 *
 *  AND IT FITS BY CONSTRUCTION. The layout is measured, counted against the
 *  paper, and what will not fit moves to a second sticker - after shrinking
 *  the type to a floor first, exactly as `fitScale` does for a dispensed
 *  label. Nothing is ever dropped: a line that cannot be shown is a line
 *  somebody is overcharged for.
 */
export interface Quote {
  lines: { name: string; quantity: number; price: number }[];
  admin: number; gross: number; levy: number;
  scheme?: string;
  patient?: string;
  rx_number?: string;
  quoted_by?: string;
  holds_days?: number;
  pharmacy_name?: string;
  pharmacy_address?: string;
  pharmacy_phone?: string;
  quoted_at?: string;
  stored?: boolean;
}

/** The safety margin on a quote, over and above the border's own inset.
 *
 *  ASKED FOR IN SO MANY WORDS: "make sure our data fits perfectly no matter
 *  how misaligned the label might be". A die-cut roll is never exactly where
 *  the printer thinks it is - the gap sensor has a tolerance, the roll walks
 *  on the spindle, and a label loaded by hand at seven in the morning is a
 *  millimetre out more often than not. Half a millimetre of extra air each
 *  side is cheap on a 58mm sticker, and it is the difference between a quote
 *  that loses its first character and one that does not.
 */
const QUOTE_SLACK_MM = 0.7;

/** How small the quote's type may go before a line moves to a second label.
 *
 *  A quote is read at a counter by somebody deciding whether they can afford
 *  their medicines, and often by somebody who did not bring their glasses.
 *  Below about 5pt that stops being possible, and a second sticker costs a
 *  penny. So this shrinks a little and paginates, rather than shrinking a lot.
 */
const QUOTE_FLOOR_PT = 5.0;

interface QuoteRow {
  text: string; font: FontName; size: number; x: number;
  right?: string; rightFont?: FontName;
}

/** Lay a quote out and say how it breaks across stickers.
 *
 *  Returns one entry per label, each carrying its placed text and the y of
 *  every rule on it, so the text, the border and the rules all come from ONE
 *  layout - `labelFurniture` learned the hard way that four functions each
 *  computing their own positions is a line through the middle of an address.
 */
export function quotePages(q: Quote, sticker: Sticker = DEFAULT_STICKER):
    { text: Placed[]; rules: number[] }[] {
  const { ex, ey, px, py } = insets("boxed");
  // THE SLACK IS SPENT ON ALL FOUR SIDES, not just the two the clipping
  // showed. A roll that walks on the spindle walks along the feed as well as
  // across it, and the bottom line of a quote is the shop block - the one
  // thing on the label that says who to go back to. On a 38x25 roll the
  // design's own 1.35mm bottom inset left it 1.3mm clear of the die-cut.
  const left = (ex + px) * PT + QUOTE_SLACK_MM * PT;
  const top = (ey + py) * PT + QUOTE_SLACK_MM * PT;
  const inner = (sticker.wide - (ex + px) * 2 - QUOTE_SLACK_MM * 2) * PT;
  const room = (sticker.tall - (ey + py) * 2 - QUOTE_SLACK_MM * 2) * PT;

  const when = new Date(q.quoted_at ?? Date.now());
  const stamp = when.toLocaleDateString("en-GB",
    { day: "2-digit", month: "short", year: "numeric" });
  const clock = when.toLocaleTimeString("en-GB",
    { hour: "2-digit", minute: "2-digit" });
  const money = (n: number) => (Number.isFinite(n) ? n : 0).toFixed(2);

  /** Cut a string to a width with an ellipsis, by measurement.
   *
   *  A medicine name is cut rather than wrapped on this label: a quote is a
   *  column of figures, and a name that wrapped would put the next line's
   *  number under the previous line's price. The patient has the medicine in
   *  their hand; the figure is what they came for.
   */
  const fit = (text: string, font: FontName, size: number, limit: number) => {
    const t = String(text ?? "");
    if (widthOf(t, font, size) <= limit) return t;
    let cut = t.length;
    while (cut > 1 && widthOf(t.slice(0, cut) + "…", font, size) > limit) {
      cut -= 1;
    }
    return t.slice(0, cut).trimEnd() + "…";
  };

  /** One attempt, at one type size and one tier of detail.
   *
   *  WHAT A SMALL ROLL GIVES UP, AND IN WHICH ORDER.
   *
   *  On a 38x25 sticker the head and the foot together eat the whole label
   *  before a single medicine is placed, even at the 5pt floor - so either
   *  something goes or the quote does, and a quote that cannot be printed is
   *  a patient told to come back tomorrow.
   *
   *  The order is a judgement about who reads what, and it is made here
   *  rather than by whatever happens to fall off the bottom:
   *
   *    0  everything
   *    1  without the street address - the phone number is how somebody
   *       actually queries a price, and the name still says whose shop it is
   *    2  without the script number and who quoted it - both are on the
   *       record the quote came from, and neither is the patient's question
   *    3  without the date the prices hold to. Last, because it is the one
   *       line that stops a quote being waved back at the counter in March
   *
   *  NOTHING A PATIENT IS BEING ASKED TO PAY IS EVER DROPPED. The medicines,
   *  their prices, what they come to, the scheme and the shop's name and
   *  telephone number are on every tier. `pagesOf` would rather spend a
   *  second sticker than lose a line, and so would this.
   */
  const attempt = (base: number, tier = 0) => {
    const lead = base * LEAD;
    const head: QuoteRow[] = [];
    const foot: QuoteRow[] = [];

    // ---- the head: who it is for, and what it comes to -----------------
    head.push({ text: "Price Quote", font: "bold", size: base * 1.15, x: left,
                right: stamp + "  " + clock, rightFont: "plain" });
    if (q.patient) {
      head.push({ text: fit(q.patient.toUpperCase(), "bold", base, inner),
                  font: "bold", size: base, x: left });
    }
    // SAID EITHER WAY. A blank where the scheme goes reads as a scheme the
    // label failed to print, not as a patient who has none.
    head.push({ text: fit("Medical aid: " + (q.scheme || "none — cash"),
                          "plain", base, inner),
                font: "plain", size: base, x: left });
    if (q.rx_number && tier < 2) {
      head.push({ text: "Script " + q.rx_number, font: "plain", size: base,
                  x: left });
    }
    // The three figures as one measured row: admin and gross on the left, and
    // what the patient actually hands over on the right, where the eye goes
    // last and where the item prices below it already line up.
    head.push({
      text: "Admin " + money(q.admin) + "   Gross " + money(q.gross),
      font: "plain", size: base, x: left,
      right: "PAYS " + money(q.levy), rightFont: "bold",
    });

    // ---- the foot: what is true of the quote, and whose shop -----------
    const holds = q.holds_days && tier < 3
      ? new Date(when.getTime() + q.holds_days * 86400000)
        .toLocaleDateString("en-GB",
          { day: "2-digit", month: "short", year: "numeric" })
      : "";
    foot.push({
      text: q.stored ? "Kept on the patient's record." : "Not stored.",
      font: "plain", size: base * 0.88, x: left,
      right: holds ? "Prices hold to " + holds : "", rightFont: "plain",
    });
    if (q.quoted_by && tier < 2) {
      foot.push({ text: fit("Quoted by " + q.quoted_by, "plain",
                            base * 0.88, inner),
                  font: "plain", size: base * 0.88, x: left });
    }
    if (q.pharmacy_name) {
      foot.push({ text: fit(q.pharmacy_name.toUpperCase(), "bold", base, inner),
                  font: "bold", size: base, x: left });
    }
    if (q.pharmacy_address && tier < 1) {
      foot.push({ text: fit(q.pharmacy_address, "plain", base * 0.88, inner),
                  font: "plain", size: base * 0.88, x: left });
    }
    if (q.pharmacy_phone) {
      foot.push({ text: fit("TEL: " + q.pharmacy_phone, "plain",
                            base * 0.88, inner),
                  font: "plain", size: base * 0.88, x: left });
    }

    const tall = (rows: QuoteRow[]) =>
      rows.reduce((n, r) => n + r.size * LEAD, 0);
    // Two rules, one under the head and one above the foot.
    const furniture = 4 * RULE_GAP * PT;
    const spare = room - tall(head) - tall(foot) - furniture;
    if (spare < lead) return null;        // no room for even one medicine
    return { head, foot, base, lead, perPage: Math.floor(spare / lead) };
  };

  // THE SIZE IS CHOSEN, NOT DECLARED - the rule `typedPlacement` follows.
  // Walk down in quarter points until the fixed blocks plus at least one
  // medicine fit, then stop: below the floor a second sticker is the better
  // trade. Starts from a size derived from THIS roll rather than a constant,
  // so a 38x25 roll is not laid out as though it were 58x42.
  const items = q.lines ?? [];
  // THE SAME CORRECTION AS THE OTHER TWO. This was capped at 8pt however
  // big the paper was, so a two-line quote on a 49mm sticker was set at
  // the size chosen for a 42mm one and the rest of the label was air. The
  // cap rises with the paper and the walk down is unchanged, so a long
  // quote still finds the same size it always did.
  const start = Math.min(13, Math.max(QUOTE_FLOOR_PT, sticker.tall * 0.19));

  // THE BIGGEST TYPE THAT STILL FITS ON THE FEWEST LABELS.
  //
  // Not simply the biggest, which is what this did first and which rendering
  // it caught: at 8pt on a 58x42 sticker the heading and the shop block
  // leave room for TWO medicines, so a ten-line script came off the roll as
  // FIVE stickers. Each one was beautifully set and the patient was handed a
  // fistful of them - which is the exact fault the one-label quote was
  // written to replace, arrived at from the other direction.
  //
  // A label is cheap and legible type is not, but five labels is not a
  // quote, it is a deck of cards. So: find the fewest labels any size can
  // manage, then take the largest size that still manages it. On a short
  // script that is one sticker in the largest type it fits in; on a long one
  // it is the smallest number of stickers, set as large as that allows.
  //
  // A TIER IS STILL GIVEN UP ONLY WHEN SHRINKING HAS RUN OUT, as `labelPlan`
  // does: every size is tried at tier 0 before the address is dropped.
  let laid: NonNullable<ReturnType<typeof attempt>> | null = null;
  let fewest = Infinity;
  for (let tier = 0; tier <= 3; tier += 1) {
    for (let base = start; base >= QUOTE_FLOOR_PT; base -= 0.25) {
      const got = attempt(base, tier);
      if (!got || got.perPage < 1) continue;
      const n = Math.max(1, Math.ceil(items.length / got.perPage));
      // STRICTLY FEWER, which is what makes this prefer the fullest label.
      // The walk starts at tier 0 and at the largest type, so a later tier
      // or a smaller size only wins by actually SAVING A STICKER - it can
      // never win a tie, and detail is never dropped for nothing.
      if (n < fewest) { fewest = n; laid = got; }
    }
  }
  if (!laid) return [];

  const pages = Math.max(1, Math.ceil(items.length / laid.perPage));

  // The columns, measured once. Quantity and price are right-aligned to fixed
  // edges so the figures make a column the eye runs down; the name takes what
  // is left.
  // SIZED FROM THE FIGURES THAT ARE ACTUALLY ON THIS QUOTE, not from the
  // widest a figure could ever be. Reserving room for a four-figure quantity
  // on a script where every quantity is 30 takes that room off the medicine
  // name, and the name is the part somebody checks. Rendered, it was the
  // difference between "TRIOLMESAR 40..." and "TRIOLMESAR 40MG/12...".
  const widest = (xs: string[]) =>
    xs.reduce((n, t) => Math.max(n, widthOf(t, "mono", laid.base)), 0);
  const priceW = widest(items.map((l) => money(l.price)).concat("0.00"));
  const qtyW = widest(items.map((l) => String(Math.round(Number(l.quantity)
    || 0))).concat("00"));
  const numW = widthOf("00 ", "mono", laid.base);
  // A gap either side of the quantity so the three columns do not touch.
  const gap = widthOf("  ", "mono", laid.base);
  const nameW = Math.max(widthOf("MMMM", "mono", laid.base),
                         inner - priceW - qtyW - numW - gap * 2);

  const out: { text: Placed[]; rules: number[] }[] = [];
  for (let page = 0; page < pages; page += 1) {
    const text: Placed[] = [];
    const rules: number[] = [];
    let y = top;

    const row = (r: QuoteRow) => {
      y += r.size * LEAD;
      text.push({ text: r.text, x: r.x, y, font: r.font, size: r.size });
      // A right-hand item is placed by MEASURING it and subtracting, which is
      // the whole difference between this label and the one it replaces.
      if (r.right) {
        const f = r.rightFont ?? "plain";
        text.push({ text: r.right, font: f, size: r.size,
                    x: left + inner - widthOf(r.right, f, r.size), y });
      }
    };

    laid.head.forEach((r, i) => {
      // The page number rides on the title line, as it does on the label this
      // is modelled on, and only where there is more than one label.
      if (i === 0 && pages > 1) {
        const mark = (page + 1) + "/" + pages;
        const markW = widthOf(mark, "bold", r.size * 0.8);
        const tail = r.right ?? "";
        y += r.size * LEAD;
        text.push({ text: r.text, x: r.x, y, font: r.font, size: r.size });
        text.push({ text: mark, font: "bold", size: r.size * 0.8, y,
                    x: left + inner - markW });
        if (tail) {
          text.push({ text: tail, font: r.rightFont ?? "plain", size: r.size, y,
                      x: left + inner - markW - laid.base * 0.6
                         - widthOf(tail, r.rightFont ?? "plain", r.size) });
        }
        return;
      }
      row(r);
    });

    y += RULE_GAP * PT; rules.push(y); y += RULE_GAP * PT;

    const slice = items.slice(page * laid.perPage, (page + 1) * laid.perPage);
    slice.forEach((l, i) => {
      const n = String(page * laid.perPage + i + 1).padStart(2, "0");
      y += laid.lead;
      text.push({ text: n, x: left, y, font: "mono", size: laid.base });
      text.push({ text: fit(String(l.name ?? "").toUpperCase(), "mono",
                            laid.base, nameW),
                  x: left + numW, y, font: "mono", size: laid.base });
      const qty = String(Math.round(Number(l.quantity) || 0));
      text.push({ text: qty, y, font: "mono", size: laid.base,
                  x: left + numW + nameW + gap + qtyW
                     - widthOf(qty, "mono", laid.base) });
      const price = money(l.price);
      text.push({ text: price, y, font: "mono", size: laid.base,
                  x: left + inner - widthOf(price, "mono", laid.base) });
    });

    // Where a page is short the foot still sits at the bottom of the sticker
    // rather than floating under the last medicine: a shop block halfway up a
    // label reads as a label that was cut off.
    const footTall = laid.foot.reduce((n, r) => n + r.size * LEAD, 0);
    y = Math.max(y, top + room - footTall - RULE_GAP * 2 * PT);
    y += RULE_GAP * PT; rules.push(y); y += RULE_GAP * PT;
    laid.foot.forEach((r) => row(r));

    out.push({ text, rules });
  }
  return out;
}

/** The border and the rules for one page of a quote, as bars. */
export function quoteFurniture(rules: number[],
                               sticker: Sticker = DEFAULT_STICKER):
    Bars["rects"] {
  const out = typedFurniture(sticker);
  const { ex, px } = insets("boxed");
  const x0 = ex * PT;
  const w = sticker.wide * PT - ex * 2 * PT;
  const inset = px * PT;
  const t = RULE_MM * PT;
  for (const y of rules) {
    out.push({ x: x0 + inset, y, w: w - inset * 2, h: t });
  }
  return out;
}

/** The box round a typed label. The same four bars a dispensed label gets, so
 *  the two come off the roll looking like the same product. */
export function typedFurniture(sticker: Sticker = DEFAULT_STICKER,
                               lines: string[] = []): Bars["rects"] {
  const W = sticker.wide * PT;
  const H = sticker.tall * PT;
  const t = RULE_MM * PT;
  const { ex, ey } = insets("boxed");
  const x0 = ex * PT;
  const y0 = ey * PT;
  const w = W - ex * 2 * PT;
  const h = H - ey * 2 * PT;
  const out: Bars["rects"] = [
    { x: x0, y: y0, w, h: t },
    { x: x0, y: y0 + h - t, w, h: t },
    { x: x0, y: y0, w: t, h },
    { x: x0 + w - t, y: y0, w: t, h },
  ];
  // THE SECTION RULES, which this never drew. A dispensing label separates
  // the medicine from the pharmacy with a line across the sticker; a typed
  // label with a blank line in the middle of it means the same thing and
  // now looks the same. Inset to the box rather than drawn to the paper, so
  // the rule meets the border instead of crossing it.
  for (const y of typedRules(lines, sticker)) {
    out.push({ x: x0 + t, y, w: w - t * 2, h: t });
  }
  return out;
}

export function labelFurniture(l: Label, sticker: Sticker = DEFAULT_STICKER): Bars["rects"] {
  const { scale, dress } = labelPlan(l, sticker);
  if (dress === "bare") return [];
  const W = sticker.wide * PT;
  const H = sticker.tall * PT;
  const t = RULE_MM * PT;
  const { ex, ey, px, py } = insets(dress);
  const x0 = ex * PT;
  const y0 = ey * PT;
  const w = W - ex * 2 * PT;
  const h = H - ey * 2 * PT;

  // The border, as four bars. Drawn to the paper rather than to the content:
  // a box that stopped where the words did would be a different shape on every
  // script, and the thing being fixed is that the label has no consistent
  // outline at all.
  const out: Bars["rects"] = [
    { x: x0, y: y0, w, h: t },
    { x: x0, y: y0 + h - t, w, h: t },
    { x: x0, y: y0, w: t, h },
    { x: x0 + w - t, y: y0, w: t, h },
  ];

  // The section rules, inset from the border so they read as dividers inside a
  // box rather than as the box being in three pieces.
  const inset = px * PT;
  // THE SAME ARITHMETIC AS `labelPlacement`, and it has to be: the text
  // is pushed down by one share of the slack for every rule above it, so
  // a rule that did not move with it would be drawn through a line of
  // the address.
  const { blocks, rules, usedMm } = layout(l, sticker, scale, dress);
  const moving = movingGaps(blocks, rules);
  const { per, top } = spread(usedMm, sticker, moving.length);
  for (const at of rules) {
    // A rule carries one share for every MOVING gap at or above it - the
    // same count `labelPlacement` gives the text beneath it, so the two
    // cannot part company. A rule with nothing under it does not earn a
    // share, which is what stopped it sliding to the foot of an
    // otherwise untouched label.
    const n = moving.filter((r) => r <= at).length;
    // `n` shares of the slack: a rule has every rule above it, itself
    // included, pushing it down - which is what puts the section below
    // it against the foot of the sticker.
    const y = (ey + py) * PT + at + top + per * n;
    if (y <= y0 + t || y >= y0 + h - t) continue;
    out.push({ x: x0 + inset, y, w: w - inset * 2, h: t });
  }
  return out;
}

/** The label as a PDF file, ready to hand to a printer by name. */
export function labelPdf(l: Label, sticker: Sticker = DEFAULT_STICKER): Uint8Array {
  const W = sticker.wide * PT;
  const H = sticker.tall * PT;

  const text = labelPlacement(l, sticker)
    // PDF's origin is the bottom left and the placement is from the top, which
    // is how a label is read. The nudge is the descender.
    .map((line) => `BT /${FONTS[line.font]} ${line.size} Tf `
      + `${line.x.toFixed(2)} ${(H - line.y + line.size * 0.24).toFixed(2)} Td `
      + `(${pdfText(line.text)}) Tj ET`)
    .join("\n");

  // The bars, as filled rectangles, in the same content stream. Flipped the
  // same way the text is.
  // The border, the section rules and the bars are one list of filled
  // rectangles, flipped the same way the text is.
  const bars = labelBarcode(l, sticker);
  const rects = [...labelFurniture(l, sticker), ...(bars ? bars.rects : [])];
  const drawn = rects.length
    ? "0 g\n" + rects
        .map((r) => `${r.x.toFixed(2)} ${(H - r.y - r.h).toFixed(2)} `
                  + `${r.w.toFixed(3)} ${r.h.toFixed(2)} re f`)
        .join("\n")
    : "";
  const content = drawn ? `${text}\n${drawn}` : text;

  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W.toFixed(2)} ${H.toFixed(2)}] `
      + "/Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>",
  ];

  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => {
    offsets.push(pdf.length);
    pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const at of offsets) pdf += `${String(at).padStart(10, "0")} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\n`
    + `startxref\n${xref}\n%%EOF\n`;

  // Latin-1, because the fonts are declared WinAnsiEncoding and `pdfText` has
  // already dropped anything that cannot be written as one byte.
  const bytes = new Uint8Array(pdf.length);
  for (let i = 0; i < pdf.length; i += 1) bytes[i] = pdf.charCodeAt(i) & 0xff;
  return bytes;
}

/** How much of the sticker the content needs, in millimetres.
 *
 *  A label that wants more than the paper has is clipped by the driver without
 *  complaint, which is the failure worth catching before a roll of them is
 *  printed.
 */
export function labelHeightMm(l: Label, sticker: Sticker = DEFAULT_STICKER): number {
  // At the scale it will actually be printed at, which is the only figure
  // worth reporting. Measuring the unshrunk layout answered a question nobody
  // was asking and said a label overflowed when it was about to fit.
  const { scale, dress } = labelPlan(l, sticker);
  return layout(l, sticker, scale, dress).usedMm;
}

/** How much the label had to give up to fit this sticker. 1 is untouched.
 *
 *  Reported so the check scripts can say when a label is being squeezed hard,
 *  which is a sign the content is too long rather than the paper too small. */
export function labelFitScale(l: Label, sticker: Sticker = DEFAULT_STICKER): number {
  return labelPlan(l, sticker).scale;
}

/** A script's barcode, as its own small label.
 *
 *  MCAZ expects a dispensed script to carry a barcode, and what it encodes is
 *  the Rx number — the identity this system already issues and already treats
 *  as the script's name. Printed as its own sticker rather than squeezed onto
 *  the dispensing label, because a barcode that is too short or too dense does
 *  not read, and the dispensing label has no room to spare: it fits at 40.5mm
 *  of 42, measured.
 *
 *  Drawn as filled rectangles at whatever the paper is, so the same call is
 *  correct on a 203dpi roll and a 300dpi one.
 */
export function barcodePdf(text: string, below: string,
                           sticker: Sticker = DEFAULT_STICKER): Uint8Array {
  const W = sticker.wide * PT;
  const H = sticker.tall * PT;
  const modules = code128Width(text);
  if (!modules) throw new Said("There is nothing to encode in that barcode.");

  // The module width is what decides whether it scans. A hand scanner wants
  // about 0.25mm and will not read much under 0.19; a symbol wider than the
  // sticker is worse than a small one, so the paper caps it and the caller is
  // told when the number simply will not fit.
  const usable = (sticker.wide - PAD_X * 2) * PT;
  const module = usable / modules;
  if (module * (25.4 / 72) < 0.19) {
    throw new Said(
      `"${text}" needs a wider sticker to scan: at ${sticker.wide}mm its bars `
      + "come out under 0.19mm and most scanners will not read them.");
  }

  // Text under the bars, because a barcode that will not scan is still a script
  // number somebody can type, and the label is the only copy the patient has.
  const caption = below || text;
  const capSize = 6.5;
  const barsTop = PAD_Y * PT;
  const barsHigh = Math.max(H * 0.42, H - PAD_Y * 2 * PT - capSize * 2.4);
  const left = PAD_X * PT;

  const ops = code128Rects(text).map(({ x, width }) =>
    `${(left + x * module).toFixed(2)} ${(H - barsTop - barsHigh).toFixed(2)} `
    + `${(width * module).toFixed(2)} ${barsHigh.toFixed(2)} re f`);

  const capW = widthOf(caption, "plain", capSize);
  ops.push("BT /F1 " + capSize + " Tf "
    + `${((W - capW) / 2).toFixed(2)} `
    + `${(H - barsTop - barsHigh - capSize * 1.25).toFixed(2)} Td `
    + `(${pdfText(caption)}) Tj ET`);

  const content = ops.join("\n");
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W.toFixed(2)} ${H.toFixed(2)}] `
      + "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
  ];

  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => {
    offsets.push(pdf.length);
    pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const at of offsets) pdf += `${String(at).padStart(10, "0")} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\n`
    + `startxref\n${xref}\n%%EOF\n`;

  const bytes = new Uint8Array(pdf.length);
  for (let i = 0; i < pdf.length; i += 1) bytes[i] = pdf.charCodeAt(i) & 0xff;
  return bytes;
}
