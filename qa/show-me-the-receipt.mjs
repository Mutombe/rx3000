/** Draw the till receipt exactly as the printer will burn it.
 *
 *  NOT A MOCK-UP, WHICH IS THE WHOLE POINT
 *
 *  It runs the real `receiptLines`, puts the result through the real ESC/POS
 *  encoder, and then decodes those bytes back into dots and paints them. The
 *  paper is one pixel per dot and the text twelve pixels per character, which
 *  is what Font A measures on these printers, so a full line fills the column
 *  between the two rules exactly.
 *
 *  THE FIRST VERSION OF THIS LIED, AND SOMEBODY ACTED ON IT
 *
 *  It drew the paper to scale and the text at an arbitrary eleven pixels, about
 *  six and a half to a character. A thirty-two character line therefore filled
 *  two thirds of the roll, a third of the paper looked empty, and the fault
 *  that was reported from it did not exist. A preview that misreports the
 *  width is worse than no preview: it sends somebody looking for something
 *  that is not there, and it hides what is — the shop name running off a 58mm
 *  roll was invisible until the scale was honest.
 *
 *  So this is kept, and run whenever the slip changes, rather than being a
 *  thing rebuilt from memory each time somebody asks what the receipt looks
 *  like.
 *
 *  Run: node qa/show-me-the-receipt.mjs <out.pdf> [out.png]
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const root = "C:/Users/PC/documents/rx3000";
const esbuild = await import(pathToFileURL(
  join(root, "frontend", "node_modules", "esbuild", "lib", "main.js")).href);
mkdtempSync(join(tmpdir(), "receipt-"));

async function load(name) {
  const src = readFileSync(join(root, "frontend", "src", name + ".ts"), "utf8");
  const out = await esbuild.transform(src, { loader: "ts", target: "es2020" });
  return out.code.replace(/^export /gm, "");
}
const escpos = await load("escpos");
// deviceAgent imports only types from its neighbours, so the two compile apart.
const howPaid = (await load("howPaid")).replace(/^import[^;]*;$/gm, "");
const helpers = [
  "function money(n, currency) {",
  "  const symbol = currency ?? '$';",
  "  try {",
  "    return symbol + (n ?? 0).toLocaleString('en-ZW',",
  "      { minimumFractionDigits: 2, maximumFractionDigits: 2 });",
  "  } catch { return symbol + (n ?? 0).toFixed(2); }",
  "}",
  "function splitPrintable(labels) { return { printable: labels, refused: [] }; }",
].join(String.fromCharCode(10));
const agent = (await load("deviceAgent")).replace(/^import[^;]*;$/gm, "");

const b = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const p = await b.newPage();
await p.setContent("<!doctype html><html><body></body></html>");
await p.addScriptTag({ content: escpos });
await p.addScriptTag({ content: helpers });
await p.addScriptTag({ content: howPaid });
await p.addScriptTag({ content: agent });

const WIDTHS = [
  { chars: 32, says: "58mm roll (32 characters)" },
  { chars: 48, says: "80mm roll (48 characters)" },
];

const html = await p.evaluate(async ({ widths }) => {
  const shop = {
    name: "RX5000 Pharmacy Central",
    registeredName: "RX5000 Health (Private) Limited",
    regNo: "MCAZ-RP-2026-0417",
    address: "114 Samora Machel Avenue",
    city: "Harare",
    phone: "0242 704 118",
    vatNo: "10215487",
    tin: "2000415872",
  };
  const sale = {
    id: 7,
    reference: "INV261000007",
    created_at: "2026-10-08T12:50:54",
    served_by: "System Administrator",
    customer_name: "Collet Apple",
    rx_number: "RX261000003",
    payment_method: "cash",
    subtotal: 7.83,
    vat: 1.17,
    total: 9.0,
    tendered: 10.0,
    change: 1.0,
    items: [{
      code: "PAR500", quantity: 1, description: "Paracetamol 500mg",
      unit_price: 9.0, line_total: 9.0,
    }],
  };

  // A stand-in wordmark drawn here, so the picture in the PDF is a real
  // raster rather than a promise that one would work.
  const c = document.createElement("canvas");
  c.width = 240;
  c.height = 120;
  const g = c.getContext("2d");
  g.fillStyle = "#fff";
  g.fillRect(0, 0, 240, 120);
  g.fillStyle = "#000";
  g.font = "bold 92px Georgia";
  g.textAlign = "center";
  g.fillText("Rx", 120, 92);
  g.lineWidth = 7;
  g.strokeStyle = "#000";
  g.strokeRect(5, 5, 230, 110);
  const wordmark = c.toDataURL("image/png");

  const sheets = [];
  for (const w of widths) {
    const paper = dotsAcross(w.chars);
    const usable = w.chars - MARGIN_CHARS * 2;
    const dots = dotsAcross(usable);
    const logo = await rasterise(wordmark, Math.round(dots / 4));
    const lines = receiptLines(sale, shop, usable, logo);
    const bytes = render(lines, usable, false);

    // ---- read the bytes back the way the printer reads them ----------
    const rows = [];
    let bold = false;
    let dbl = false;
    let align = "left";
    let text = "";
    let i = 0;
    const flush = () => {
      rows.push({ kind: "text", text, bold, dbl, align });
      text = "";
    };
    while (i < bytes.length) {
      const byte = bytes[i];
      if (byte === 0x1b && bytes[i + 1] === 0x40) { i += 2; continue; }
      if (byte === 0x1b && bytes[i + 1] === 0x45) {
        bold = bytes[i + 2] === 1; i += 3; continue;
      }
      if (byte === 0x1b && bytes[i + 1] === 0x61) {
        align = ["left", "centre", "right"][bytes[i + 2]] || "left";
        i += 3; continue;
      }
      if (byte === 0x1d && bytes[i + 1] === 0x21) {
        dbl = bytes[i + 2] !== 0; i += 3; continue;
      }
      // GS L and GS W — the margins. Consumed rather than printed: the first
      // version of this decoder did not know them and painted "L WP" across
      // the top of the slip, which is the command bytes read as characters.
      if (byte === 0x1d && (bytes[i + 1] === 0x4c || bytes[i + 1] === 0x57)) {
        i += 4; continue;
      }
      if (byte === 0x1d && bytes[i + 1] === 0x76 && bytes[i + 2] === 0x30) {
        const across = bytes[i + 4] | (bytes[i + 5] << 8);
        const high = bytes[i + 6] | (bytes[i + 7] << 8);
        const data = bytes.slice(i + 8, i + 8 + across * high);
        rows.push({ kind: "image", across, high, data: Array.from(data), align });
        i += 8 + across * high;
        continue;
      }
      if (byte === 0x0a) { flush(); i += 1; continue; }
      text += String.fromCharCode(byte);
      i += 1;
    }
    if (text) flush();

    const body = rows.map((r) => {
      if (r.kind === "image") {
        const ic = document.createElement("canvas");
        ic.width = r.across * 8;
        ic.height = r.high;
        const ig = ic.getContext("2d");
        const pic = ig.createImageData(ic.width, ic.height);
        for (let y = 0; y < r.high; y += 1) {
          for (let x = 0; x < ic.width; x += 1) {
            const on = (r.data[y * r.across + (x >> 3)] >> (7 - (x & 7))) & 1;
            const at = (y * ic.width + x) * 4;
            pic.data[at] = on ? 0 : 255;
            pic.data[at + 1] = on ? 0 : 255;
            pic.data[at + 2] = on ? 0 : 255;
            pic.data[at + 3] = 255;
          }
        }
        ig.putImageData(pic, 0, 0);
        return '<div class="row img"><img src="' + ic.toDataURL()
          + '" style="width:' + ic.width + 'px"></div>';
      }
      const cls = ["row", r.align, r.bold ? "b" : "", r.dbl ? "d" : ""].join(" ");
      const safe = r.text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
      return '<div class="' + cls + '">' + (safe || "&nbsp;") + "</div>";
    }).join("");

    sheets.push("<section><h2>" + w.says + "</h2>"
      + '<p class="note">' + paper + " dots of paper, " + dots
      + " used &middot; " + MARGIN_CHARS + " characters of margin each side"
      + " &middot; " + bytes.length
      + " bytes to the printer &middot; logo "
      + (logo ? logo.width + "&times;" + logo.height + " dots" : "none")
      + '</p><div class="scale"><div class="roll edge" style="width:'
      + paper + 'px;padding-left:' + (MARGIN_CHARS * 12) + 'px;padding-right:'
      + (MARGIN_CHARS * 12) + 'px">' + body + "</div></div></section>");
  }
  return sheets.join("");
}, { widths: WIDTHS });

const page = '<!doctype html><html><head><meta charset="utf-8"><style>'
  + "body { font-family: Georgia, serif; margin: 14mm 12mm; color: #111; }"
  + "h1 { font-size: 19pt; margin: 0 0 4px; }"
  + ".lede { color: #555; font-size: 9.5pt; margin: 0 0 14px; line-height: 1.55; }"
  + "section { page-break-inside: avoid; margin-bottom: 16px; }"
  + "h2 { font-size: 11.5pt; margin: 0 0 2px; }"
  + ".note { font-size: 8.5pt; color: #666; margin: 0 0 8px; }"
  /* THE PAPER AT ONE PIXEL PER DOT, and the text at twelve pixels per
     character, which is what Font A actually measures on every receipt
     printer this will meet. The first version of this preview drew the paper
     to scale and the text at an arbitrary eleven pixels — about six and a half
     to a character — so a third of the roll looked empty when on paper the
     line reaches both edges. A preview that misreports the width is worse than
     no preview, because it sends somebody looking for a fault that is not
     there. */
  + ".scale { zoom: .62; }"
  + ".roll { background: #fff; border: 1px solid #bbb;"
  + "        box-shadow: 0 1px 4px rgba(0,0,0,.14); padding: 14px 0 20px; }"
  + '.row { font-family: "Courier New", monospace; font-size: 20px;'
  + "       line-height: 30px; white-space: pre; padding: 0; }"
  + ".row.centre { text-align: center; }"
  + ".row.right { text-align: right; }"
  + ".row.b { font-weight: 700; }"
  /* Double height and width: twenty-four dots a character, which is what
     GS ! 0x11 asks the printer for. */
  + ".row.d { font-size: 40px; line-height: 52px; font-weight: 700; }"
  + ".row.img { text-align: center; padding: 0 0 10px; }"
  + ".row.img img { image-rendering: pixelated; }"
  + ".edge { position: relative; }"
  /* Hairlines down both edges of the paper, so the eye can see the line
     reaching them rather than taking it on trust. */
  + ".edge::before, .edge::after { content: ''; position: absolute; top: 0;"
  + "   bottom: 0; width: 1px; background: #e3342f; opacity: .55; }"
  + ".edge::before { left: " + (2 * 12) + "px; } .edge::after { right: " + (2 * 12) + "px; }"
  + "</style></head><body>"
  + "<h1>The till receipt, as the printer will burn it</h1>"
  + '<p class="lede">Not a mock-up. The real <code>receiptLines</code> builds '
  + "these, the real ESC/POS encoder turns them into bytes, and those bytes are "
  + "decoded back into dots and painted here. The paper is one pixel per dot "
  + "and the text is twelve pixels per character, which is what Font A measures "
  + "on these printers &mdash; so a full line reaches both red edges exactly, "
  + "which is the printable area GS L and GS W describe. The white "
  + "outside them is the margin the head is told to leave.</p>"
  + html + "</body></html>";

await p.setContent(page);
await p.waitForTimeout(400);
await p.pdf({ path: process.argv[2], format: "A4", printBackground: true });
if (process.argv[3]) await p.screenshot({ path: process.argv[3], fullPage: true });
await b.close();
console.log("  written to " + process.argv[2]);
