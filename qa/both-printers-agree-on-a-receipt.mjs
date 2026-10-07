/** The browser and the agent send a printer the same bytes.
 *
 *  WHY THERE ARE TWO ENCODERS AT ALL
 *
 *  A till with the desktop shell writes ESC/POS straight to the spooler from
 *  the browser. A till running the device agent has the agent do it. Both
 *  print the same receipt, and `escpos.ts` says in its own header that it
 *  mirrors `device-agent/printing.py` byte for byte, because two renderers of
 *  one document that drift produce slips that differ depending on which path
 *  printed them — and the slip is a tax record.
 *
 *  Nothing enforced that. It was a comment and an intention.
 *
 *  The raster is where it would have gone first: the logo is the only thing on
 *  a receipt that is not characters, its header packs a width in bytes and a
 *  height in dots across four little-endian fields, and getting the order
 *  wrong in one encoder and not the other prints a band of noise on half the
 *  tills in the estate and a clean logo on the rest.
 *
 *  Run: node qa/both-printers-agree-on-a-receipt.mjs
 */
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const root = "C:/Users/PC/documents/rx3000";

const esbuild = await import(pathToFileURL(
  join(root, "frontend", "node_modules", "esbuild", "lib", "main.js")).href);
const src = readFileSync(join(root, "frontend", "src", "escpos.ts"), "utf8");
const out = await esbuild.transform(src, { loader: "ts", target: "es2020" });
const dir = mkdtempSync(join(tmpdir(), "escpos-"));
writeFileSync(join(dir, "m.mjs"), out.code, "utf8");
const m = await import(pathToFileURL(join(dir, "m.mjs")).href);

// A small picture with a recognisable bit pattern, and the lines around it.
const image = { width: 16, height: 3,
                bytes: new Uint8Array([0b10101010, 0b11001100,
                                       0b11110000, 0b00001111,
                                       0b00000001, 0b10000000]) };
const lines = [
  { text: "RX5000", align: "centre", bold: true },
  { image, align: "centre", feed: 1 },
  { text: "TOTAL", align: "right" },
];
const ours = Array.from(m.render(lines, 32, false));

const PY = `
import json, sys
sys.path.insert(0, ${JSON.stringify(join(root, "device-agent"))})
from printing import ReceiptPrinter
lines = json.load(sys.stdin)
for l in lines:
    if "image" in l and l["image"]:
        l["image"]["bytes"] = list(l["image"]["bytes"])
p = ReceiptPrinter.__new__(ReceiptPrinter)
p.width = 32
print(json.dumps(list(p._render(lines))))
`;
const script = join(dir, "ask.py");
writeFileSync(script, PY, "utf8");
const theirs = JSON.parse(execFileSync("python", ["-I", script], {
  input: JSON.stringify(lines.map((l) => (l.image
    ? { ...l, image: { ...l.image, bytes: Array.from(l.image.bytes) } } : l))),
  encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" },
}));

const same = ours.length === theirs.length
  && ours.every((b, i) => b === theirs[i]);
console.log(`  browser: ${ours.length} bytes, agent: ${theirs.length} bytes`);
if (same) {
  console.log("  the two encoders emit identical bytes for the same receipt");
} else {
  const at = ours.findIndex((b, i) => b !== theirs[i]);
  console.log(`  THEY DIFFER from byte ${at}:`);
  console.log(`    browser ${ours.slice(at, at + 10)}`);
  console.log(`    agent   ${theirs.slice(at, at + 10)}`);
  console.log("  A slip that differs by which till printed it is a tax record "
    + "that differs by which till printed it.");
  process.exit(1);
}
// And the raster header itself, read back.
const gs = ours.indexOf(0x1d);
console.log(`  raster command: ${ours.slice(ours.indexOf(0x76) - 1, ours.indexOf(0x76) + 7)}`);
