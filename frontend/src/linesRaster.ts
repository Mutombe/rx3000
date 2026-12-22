/** A list of text lines, drawn as a picture for a label roll.
 *
 *  WHY THIS EXISTS, AND WHAT IT COST TO LEARN.
 *
 *  `shellPrinter.printLines` renders a `Line[]` as ESC/POS and sends it RAW.
 *  That is right for a receipt printer, which is what it was written for. It
 *  is wrong for a label roll, and `printerFor` already says so in as many
 *  words: "a receipt sent to a Zebra as ESC/POS is a job the printer takes and
 *  discards: nothing comes out, nothing says so".
 *
 *  The dispensing label was never affected, because `printLabelsDirect` asks
 *  `resolvedLabelMode` first and sends ZPL or a raster accordingly. But the
 *  PRICE, DELIVERY and BARCODE stickers all went through `printLines`, which
 *  asks nothing — it always sends ESC/POS. On a roll driven as ZPL those
 *  stickers were accepted and binned, and an unterminated escape sequence can
 *  leave the printer waiting for the rest of a command it will never get, with
 *  every job behind it — the dispensing label included — queued behind the one
 *  that is stuck. A pharmacy sees a success message, no paper, and a
 *  dispensary that has stopped printing for no reason it can see.
 *
 *  So a sticker kind now follows the roll's own language, and this draws the
 *  lines when that language is not ESC/POS.
 *
 *  WHY MONOSPACE, AND NOT A NICER FACE.
 *
 *  Every builder that produces these lines lays its columns out with `padEnd`
 *  and `padStart` — counted characters, because that is what a character
 *  printer gives you. Drawn in a proportional face those columns stop lining
 *  up, and a priced quote with its figures out of column is worse than no
 *  quote. The paper is a grid, so the drawing is a grid.
 */
import { Said } from "./api";
import type { Line } from "./escpos";
// `escpos.Raster` is packed bytes; this is the row-per-scanline shape the
// ZPL graphic field and the shell's `print_raster` both take.
import type { Raster } from "./labelZpl";

/** Anything darker than this becomes a black dot. The same threshold
 *  `labelZpl.rasterise` uses, and for the same reason: a thermal head has no
 *  grey, and the canvas antialiases the edges of small type. */
const INK = 160;

/** The white margin round the drawing, in millimetres.
 *
 *  A thermal head cannot print to the edge of the liner and a die-cut sticker
 *  is never quite where the roll thinks it is.
 *
 *  THIS WAS ONE MILLIMETRE, described here as "the smallest margin that
 *  survives both without eating a character column". It did not survive: a
 *  delivery label off a live roll came back with the first character of every
 *  line cut off by the edge of the sticker - `Script` read as `cript`,
 *  `DELIVERY` as `ELIVERY`, and the patient's own name missing its first
 *  letter. The registration error on a die-cut roll is a millimetre or two on
 *  its own, so a one-millimetre margin absorbs none of it.
 *
 *  Two and a half is the smallest that absorbs the error measured on that
 *  roll with a margin left over, and it costs nothing a reader notices: the
 *  type is sized FROM the drawable width, so a wider margin makes the
 *  characters slightly smaller rather than pushing any of them off. On a
 *  58mm sticker that is 54mm of drawing instead of 56mm. */
const EDGE_MM = 2.5;

/** Advance of one character in a monospace face, as a fraction of its size.
 *
 *  0.6 for every monospace face a Windows machine has — Consolas, Courier New,
 *  Lucida Console and DejaVu Sans Mono are all 0.6 or within a hair of it. The
 *  size is derived FROM this rather than guessed and then checked, so a
 *  `textWidth()` of 40 columns really is 40 columns of paper. */
const ADVANCE = 0.6;

/** Line pitch, as a multiple of the character size.
 *
 *  1.25 rather than 1.0: at 1.0 the descenders of one line touch the capitals
 *  of the next, which on a 203dpi head reads as a smear rather than as two
 *  lines. A character printer at 6 lpi with 10 cpi type is 1.27, so this is
 *  also what the paper these builders were written for actually did. */
const PITCH = 1.25;

export interface StickerMm {
  wide: number;
  tall: number;
}

/** How many of these lines fit on one sticker.
 *
 *  Exported so a caller can say "this will take three labels" before sending
 *  anything, and so the splitting can be checked without a canvas.
 *
 *  `double` and `tall` lines take two rows, and `feed` adds blank ones, so
 *  this counts ROWS rather than entries — a six-entry page with two tall lines
 *  is eight rows and does not fit where six would.
 */
export function rowsOf(line: Line): number {
  return (line.double || line.tall ? 2 : 1) + Math.max(0, line.feed ?? 0);
}

/** How the drawing is laid out on one sticker: the type size, the line
 *  pitch, and - the number every caller actually wants - how many rows fit.
 *
 *  Lifted out of `rasteriseLines` so a BUILDER can ask the question before
 *  it decides what to put on the label. It was only ever answered inside the
 *  drawing, which meant a builder had no way to know it had written more
 *  than a sticker holds: the delivery label is seventeen rows and the roll it
 *  was printed on holds nine, so the patient's name and address went on one
 *  sticker and the script number on the next. A driver sticks one of those on
 *  the bag.
 */
export function layoutOn(sticker: StickerMm, columns: number,
                         dpi: number): {
                           width: number; height: number; edge: number;
                           charW: number; size: number; pitch: number;
                           rows: number;
                         } {
  const perMm = dpi / 25.4;
  const width = Math.max(8, Math.round(sticker.wide * perMm));
  const height = Math.max(8, Math.round(sticker.tall * perMm));
  const edge = Math.round(EDGE_MM * perMm);
  const usable = Math.max(8, width - edge * 2);
  const charW = usable / Math.max(1, columns);
  const size = charW / ADVANCE;
  const pitch = Math.max(1, Math.round(size * PITCH));
  return {
    width, height, edge, charW, size, pitch,
    rows: Math.max(1, Math.floor((height - edge * 2) / pitch)),
  };
}

/** Split the lines into stickers, at most `perSticker` rows each.
 *
 *  A line is never split across two stickers. Where one entry is taller than
 *  a whole sticker it gets a sticker of its own and overflows it, because
 *  dropping it would be worse: the paper is at least evidence of the fault.
 */
export function pagesOf(lines: Line[], perSticker: number): Line[][] {
  const pages: Line[][] = [];
  let page: Line[] = [];
  let rows = 0;
  for (const line of lines) {
    const needs = rowsOf(line);
    if (page.length && rows + needs > perSticker) {
      pages.push(page);
      page = [];
      rows = 0;
    }
    page.push(line);
    rows += needs;
  }
  if (page.length) pages.push(page);
  return pages;
}

/** The lines as one picture per sticker, at the printer's own resolution.
 *
 *  Throws where there is no canvas, which is a build script or a test rather
 *  than a till — the caller falls back to another route rather than lose the
 *  sticker.
 */
export function rasteriseLines(lines: Line[], sticker: StickerMm,
                               columns: number, dpi: number): Raster[] {
  // THE TYPE SIZE COMES FROM THE COLUMN COUNT, not the other way round.
  //
  // These builders pad to `columns` characters because they were written for a
  // character printer. Choosing a size and then hoping the columns fit is how
  // a quote's price column ends up half a character off the right edge on one
  // till and not another. So: fit `columns` characters across the drawable
  // width, exactly, and take whatever size that is.
  //
  // Worked out by `layoutOn`, which is also what a builder asks when it needs
  // to know how much room it has. Two copies of this arithmetic is how a
  // label comes to be built for a sticker it is not drawn on.
  const { width, height, edge, charW, pitch, size,
          rows: perSticker } = layoutOn(sticker, columns, dpi);
  const usable = Math.max(8, width - edge * 2);

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Said("This machine cannot draw a label to send to the roll.");

  const out: Raster[] = [];
  for (const page of pagesOf(lines, perSticker)) {
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = "#000";
    ctx.textBaseline = "alphabetic";

    let y = edge;
    for (const line of page) {
      const twice = Boolean(line.double || line.tall);
      const high = twice ? size * 2 : size;
      // `double` is twice the width as well, which halves the columns — the
      // same thing the printer itself does with ESC ! and the reason a builder
      // uses it for two or three words and never for a padded row.
      const wide = line.double ? charW * 2 : charW;
      ctx.font = `${line.bold ? "bold " : ""}${Math.max(4, high)}px `
        + `Consolas, "Courier New", monospace`;
      const text = line.text ?? "";
      const drawn = text.length * wide;
      const x = line.align === "centre"
        ? edge + Math.max(0, (usable - drawn) / 2)
        : line.align === "right"
          ? edge + Math.max(0, usable - drawn)
          : edge;
      // Drawn character by character at the pitch the padding assumed, rather
      // than as a string: a monospace face that is missing a glyph substitutes
      // from a proportional one, and one substituted character shifts the rest
      // of the row. At a fixed advance it cannot.
      for (let i = 0; i < text.length; i += 1) {
        ctx.fillText(text[i], x + i * wide, y + high * 0.8);
      }
      if (line.underline) {
        ctx.fillRect(Math.round(x), Math.round(y + high * 0.95),
                     Math.max(1, Math.round(drawn || usable)),
                     Math.max(1, Math.round(dpi / 203)));
      }
      y += pitch * rowsOf(line);
    }

    const pixels = ctx.getImageData(0, 0, width, height).data;
    const rowBytes = Math.ceil(width / 8);
    const rows: Uint8Array[] = [];
    for (let row = 0; row < height; row += 1) {
      const bits = new Uint8Array(rowBytes);
      for (let col = 0; col < width; col += 1) {
        const i = (row * width + col) * 4;
        const lum = 0.299 * pixels[i] + 0.587 * pixels[i + 1]
          + 0.114 * pixels[i + 2];
        if (lum < INK) bits[col >> 3] |= 0x80 >> (col & 7);
      }
      rows.push(bits);
    }
    out.push({ width, height, rows });
  }
  return out;
}
