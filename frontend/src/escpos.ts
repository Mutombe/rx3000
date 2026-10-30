/** Turning a label into the bytes a thermal printer understands.
 *
 *  A thermal printer does not render HTML. It takes a stream of text with
 *  control codes in it, ESC/POS, and prints as it reads. Sending those bytes
 *  straight to the spooler is what makes a label appear the instant a sale
 *  completes, with no print dialog in the way, which is the difference between
 *  a till and a web page.
 *
 *  This mirrors `device-agent/printing.py` deliberately, byte for byte. Two
 *  renderers of the same document that drift apart produce labels that differ
 *  depending on which path printed them, and the label is a legal record.
 */

export interface Line {
  text: string;
  align?: "left" | "centre" | "right";
  bold?: boolean;
  /** Double height and width. Used for the directions, which are read at
   *  arm's length by somebody who may not have their glasses on. */
  double?: boolean;
  /** Double height at ORDINARY width, which is the useful one on a receipt.
   *
   *  `double` doubles both, so a 28-character line becomes a 14-character
   *  line and "TAX INVOICE (CASH)" no longer fits. This makes a line tall
   *  without taking anything away: the whole width is still there, the line
   *  is simply twice as high, and that is enough to make a total read as a
   *  total from across a counter.
   *
   *  It is the one effect a thermal printer gives away free, and the slip had
   *  never used it. */
  tall?: boolean;
  /** A ruled line under the text, drawn by the printer rather than by a row
   *  of hyphens. Used for a column heading, where hyphens underneath would be
   *  a second line of their own on paper that is sold by the metre. */
  underline?: boolean;
  /** Blank lines after this one. */
  feed?: number;
  /** A picture instead of text, as one-bit rows.
   *
   *  A thermal head is a row of heating elements and a raster is the honest
   *  way to speak to it: one bit per dot, set means burn. Anything subtler —
   *  a grey, an anti-aliased edge — has nowhere to go on paper that is either
   *  marked or not, which is why `rasterise` thresholds rather than dithers.
   */
  image?: Raster;
}

/** A one-bit picture, packed the way ESC/POS wants it.
 *
 *  `bytes` is row-major, eight dots to a byte, most significant bit leftmost,
 *  and every row starts on a byte boundary — so a width of 180 dots occupies
 *  23 bytes a row and wastes the last four bits. That padding is the format's,
 *  not a choice made here.
 */
export interface Raster {
  /** Dots across. Rounded up to a multiple of eight when packed. */
  width: number;
  height: number;
  bytes: Uint8Array;
}

const ESC = 0x1b;
const GS = 0x1d;

const INIT = [ESC, 0x40];
const BOLD_ON = [ESC, 0x45, 0x01];
const BOLD_OFF = [ESC, 0x45, 0x00];
const ALIGN_LEFT = [ESC, 0x61, 0x00];
const ALIGN_CENTRE = [ESC, 0x61, 0x01];
const DOUBLE_ON = [GS, 0x21, 0x11];
const DOUBLE_OFF = [GS, 0x21, 0x00];
//: GS ! — the character size byte, high nibble width and low nibble height.
//: 0x11 is both doubled, 0x01 is height alone. See `Line.tall`.
const TALL_ON = [GS, 0x21, 0x01];
//: ESC - 1 — underline, one dot. Turned off with the same command and 0.
const UNDER_ON = [ESC, 0x2d, 0x01];
const UNDER_OFF = [ESC, 0x2d, 0x00];
const CUT = [GS, 0x56, 0x42, 0x00];
//: GS v 0 — print a raster bit image. The one command in this file that is not
//: universal: a printer that does not know it prints nothing for it, which is
//: the right way to fail. The alternative, ESC *, is a column format that has
//: to be fed line by line and is worse in every other respect.
const RASTER = [GS, 0x76, 0x30, 0x00];
//: GS L — set the left margin, in dots. GS W — set the printable width.
//: Together they are the only way a thermal slip gets a margin: the head has
//: no page box, so without these every line starts hard against the paper's
//: edge and the slip reads like a dot-matrix listing rather than a receipt.
//: Centring is measured inside the area these two describe, so setting them is
//: what keeps a centred name centred between the margins and not on the paper.
const LEFT_MARGIN = [GS, 0x4c];
const PRINT_WIDTH = [GS, 0x57];

/** Fire the cash drawer's solenoid. ESC p m t1 t2.
 *
 *  THE DRAWER IS NOT A DEVICE. It is a coil of wire on the end of a telephone
 *  cable plugged into the back of the receipt printer, on the socket marked
 *  DK. Windows cannot see it, there is no driver for it and nothing will ever
 *  list it among the printers: the only way to open it is to send the printer
 *  a command and let the printer put twenty-four volts down the cable. So a
 *  drawer kick travels the same route a receipt does, which is why it lives
 *  in this file beside the receipt's own bytes.
 *
 *  `m` picks the pin — 0 for pin 2, 1 for pin 5 — and the two times that
 *  follow are the on and off pulse widths in 2ms units, so 25 and 250 is 50ms
 *  of current and then leave it alone. Fifty milliseconds throws the bolt;
 *  much longer cooks the coil, and on a till that opens three hundred times a
 *  day that is a real thing and not a theoretical one.
 *
 *  Mirrors `device-agent/printing.py:drawer_pulse` byte for byte. Two routes
 *  that open the same drawer differently is one route that will stop working
 *  and nobody will know which.
 */
export function drawerPulse(pin: 2 | 5 = 2): Uint8Array {
  return Uint8Array.from([ESC, 0x70, pin === 2 ? 0 : 1, 25, 250]);
}

/** How much white is left down each side, in characters.
 *
 *  Two is enough to read as deliberate and cheap enough that a 58mm roll still
 *  holds a sensible line: it costs four of thirty-two characters there, and
 *  four of forty-eight on 80mm. Printers that do not know GS L ignore it and
 *  print as they did before, which is the right way for this to fail.
 */
export const MARGIN_CHARS = 2;

/** Code page 437, which is what these printers default to.
 *
 *  Anything outside it becomes '?' rather than throwing: a patient named
 *  Müller must still get a label, and a printer that refuses the job because
 *  of one character is worse than one that prints "Muller".
 */
function encode(text: string): number[] {
  const out: number[] = [];
  for (const ch of text) {
    const code = ch.codePointAt(0) ?? 63;
    if (code < 0x80) {
      out.push(code);
      continue;
    }
    // The handful that actually turn up on a Zimbabwean counter.
    const swap: Record<string, number> = {
      "é": 130, "è": 138, "ü": 129, "ö": 148, "ä": 132, "ç": 135,
      "£": 156, "°": 248, "·": 250, "–": 45, "—": 45, "’": 39, "‘": 39,
      "“": 34, "”": 34, "…": 46,
    };
    out.push(swap[ch] ?? 63);
  }
  return out;
}

/** Lay lines out as ESC/POS. `width` is characters per line for this roll. */
export function render(lines: Line[], width = 32, cut = true,
                       margin = MARGIN_CHARS): Uint8Array {
  const out: number[] = [...INIT];
  // THE MARGINS, SET ONCE AT THE TOP. `width` is the characters a line may
  // use, so the paper is that plus a margin on each side, and the printable
  // area is pulled in from both.
  const left = Math.max(0, margin) * 12;
  const across = width * 12;
  if (left > 0) {
    out.push(...LEFT_MARGIN, left & 0xff, (left >> 8) & 0xff);
    out.push(...PRINT_WIDTH, across & 0xff, (across >> 8) & 0xff);
  }
  for (const line of lines) {
    const align = line.align ?? "left";
    let text = line.text ?? "";
    if (align === "centre") {
      out.push(...ALIGN_CENTRE);
    } else {
      out.push(...ALIGN_LEFT);
      // Right alignment by padding rather than by the printer's own mode: a
      // double-height line is also double-width, so the printer's idea of the
      // right margin and ours disagree exactly when it matters.
      if (align === "right") {
        // `tall` is not in this sum on purpose: it doubles the height and
        // leaves the width alone, so a tall line still holds `width`
        // characters. `double` holds half of them.
        const room = line.double ? Math.floor(width / 2) : width;
        text = text.padStart(room);
      }
    }
    // A PICTURE INSTEAD OF A LINE OF TEXT. Sent before any style is set,
    // because bold and double-height mean nothing to a raster and some
    // printers carry the mode over into it.
    if (line.image) {
      const bytesAcross = Math.ceil(line.image.width / 8);
      out.push(...RASTER,
               bytesAcross & 0xff, (bytesAcross >> 8) & 0xff,
               line.image.height & 0xff, (line.image.height >> 8) & 0xff,
               ...line.image.bytes);
      for (let n = 0; n < (line.feed ?? 0); n += 1) out.push(0x0a);
      continue;
    }

    // Size first, then the attributes that do not change the metrics. Both
    // sizes come off with the same command, so only one of them is sent.
    if (line.double) out.push(...DOUBLE_ON);
    else if (line.tall) out.push(...TALL_ON);
    if (line.bold) out.push(...BOLD_ON);
    if (line.underline) out.push(...UNDER_ON);
    out.push(...encode(text), 0x0a);
    if (line.underline) out.push(...UNDER_OFF);
    if (line.bold) out.push(...BOLD_OFF);
    if (line.double || line.tall) out.push(...DOUBLE_OFF);
    for (let i = 0; i < (line.feed ?? 0); i += 1) out.push(0x0a);
  }
  if (cut) out.push(0x0a, 0x0a, 0x0a, ...CUT);
  return Uint8Array.from(out);
}

/** What the roll will actually say, for showing on screen.
 *
 *  The preview has to be the same document as the print or it is a lie, and
 *  this one cannot be shown as HTML, so it is shown as the text the printer
 *  receives, wrapped at the roll's own width.
 */
export function asText(lines: Line[], width = 32): string {
  return lines.map((line) => {
    const room = line.double ? Math.floor(width / 2) : width;
    const text = (line.text ?? "").slice(0, room);
    if (line.align === "centre") {
      const pad = Math.max(0, Math.floor((room - text.length) / 2));
      return " ".repeat(pad) + text;
    }
    if (line.align === "right") return text.padStart(room);
    return text;
  }).join("\n");
}

/** Turn a picture into the one-bit raster a thermal head can actually print.
 *
 *  WHY THERE IS A THRESHOLD AND NOT A DITHER
 *
 *  Thermal paper is marked or it is not. There is no grey, so every tone has to
 *  become black or white somewhere, and the only question is where. Dithering
 *  scatters the choice into a pattern, which on a 203dpi head and a logo
 *  fifteen millimetres across turns clean lettering into gravel. A threshold
 *  keeps edges hard, which is what a wordmark needs and what a photograph
 *  would hate — and a pharmacy's logo is a wordmark.
 *
 *  Transparency counts as white. A logo saved with a transparent background
 *  would otherwise come out as a solid black rectangle, because unset pixels
 *  read as black once the alpha is discarded.
 */
export async function rasterise(
  source: string, widthDots: number, cutoff = 0.6,
): Promise<Raster | null> {
  const img = new Image();
  img.decoding = "sync";
  const loaded = await new Promise<boolean>((done) => {
    img.onload = () => done(true);
    img.onerror = () => done(false);
    img.src = source;
  });
  if (!loaded || !img.width || !img.height) return null;

  // Whole bytes across, because every raster row starts on a byte boundary and
  // scaling to a width that does not divide by eight only moves the padding.
  const across = Math.max(1, Math.floor(widthDots / 8));
  const dots = across * 8;
  const high = Math.max(1, Math.round((img.height / img.width) * dots));

  const canvas = document.createElement("canvas");
  canvas.width = dots;
  canvas.height = high;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  // White underneath, so transparency reads as paper rather than as ink.
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, dots, high);
  ctx.drawImage(img, 0, 0, dots, high);

  let pixels: Uint8ClampedArray;
  try {
    pixels = ctx.getImageData(0, 0, dots, high).data;
  } catch {
    // A logo served from somewhere else taints the canvas and the pixels
    // cannot be read back. Nothing is printed rather than something wrong.
    return null;
  }

  const bytes = new Uint8Array(across * high);
  for (let y = 0; y < high; y += 1) {
    for (let x = 0; x < dots; x += 1) {
      const at = (y * dots + x) * 4;
      // Perceived brightness, not a flat average: a mid green and a mid blue
      // are the same number to an average and nothing like it to an eye.
      const light = (0.299 * pixels[at] + 0.587 * pixels[at + 1]
                     + 0.114 * pixels[at + 2]) / 255;
      if (light < cutoff) {
        bytes[y * across + (x >> 3)] |= 0x80 >> (x & 7);
      }
    }
  }
  return { width: dots, height: high, bytes };
}

/** How many dots across this roll is.
 *
 *  Character counts are what the rest of this file works in; the head works in
 *  dots. Font A is twelve dots wide on every receipt printer this will meet,
 *  so the two are one multiplication apart — 32 characters is a 384-dot 58mm
 *  head and 48 is a 576-dot 80mm one.
 */
export function dotsAcross(characters: number): number {
  return Math.max(8, Math.round(characters * 12));
}
