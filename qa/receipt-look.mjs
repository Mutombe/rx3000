/** Print the receipt to the terminal the way the roll would lay it out.
 *
 *  A slip is 28 characters of usable paper and nothing on the screen says so.
 *  Every fault this was written to catch is a width fault: a label and a
 *  figure that together overrun the roll and wrap mid-word, a town printed
 *  twice because the address already ended in it, a name cut at a guessed
 *  column. None of them look like faults in the source and all of them are
 *  obvious the moment the slip is drawn at its real width.
 *
 *      node qa/receipt-look.mjs            28 characters, the common roll
 *      node qa/receipt-look.mjs 42         a wider one
 *
 *  Drawn from `receiptLines`, which is what both encoders are given, so this
 *  is the slip and not a drawing of one. Double-height lines are shown with a
 *  marker rather than drawn twice as tall, because the fault being hunted is
 *  horizontal.
 */
import { mkdtempSync, writeFileSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const WIDTH = Number(process.argv[2] || 28);

const esbuild = await import(
  pathToFileURL(join(root, "frontend/node_modules/esbuild/lib/main.js")));
const out = join(mkdtempSync(join(tmpdir(), "receipt-")), "bundle.mjs");
await esbuild.build({
  entryPoints: [join(root, "frontend/src/deviceAgent.ts")],
  bundle: true, format: "esm", outfile: out, logLevel: "silent",
  define: { "import.meta.env.DEV": "false", "import.meta.env.VITE_API_BASE": '""' },
  external: ["react", "react-dom", "react/jsx-runtime"],
});
const mod = await import(pathToFileURL(out));

const SALE = {
  sale_number: "INV261000007",
  rx_number: process.env.RX || "",
  created_at: "2026-10-07T12:50:54",
  cashier_name: "System Administrator",
  settled_by_name: "System Administrator",
  terminal_id: "",
  payment_method: "cash", currency_code: "USD",
  subtotal: 7.83, vat_amount: 1.17, total: 9.0,
  amount_tendered: 10.0, change_due: 1.0,
  loyalty_points_earned: 0,
  items: [
    { quantity: 1, description: "Paracetamol", unit_price: 9.0, line_total: 9.0 },
    { quantity: 3, description: "Amoxicillin 500mg capsules 21s", unit_price: 4.5,
      line_total: 13.5 },
  ],
  patient: null, claim: null, tenders: [],
};

const SHOP = {
  name: "RX5000 Pharmacy Central",
  registeredName: "",
  // The town is at the end of the address AND in `city`, which is how the
  // installation actually holds it.
  address: "114 Samora Machel Avenue, Harare",
  city: "Harare",
  phone: "0242 704 118",
  regNo: "MCAZ-RP-2026-0417",
  vatNo: "", tin: "",
};

const lines = mod.receiptLines(SALE, SHOP, WIDTH, null);

const edge = "+" + "-".repeat(WIDTH + 2) + "+";
console.log(`\n  the slip at ${WIDTH} characters\n`);
console.log("  " + edge);
let over = 0;
for (const line of lines) {
  if (line.image) {
    console.log("  |" + " [logo]".padEnd(WIDTH + 2) + "|");
    continue;
  }
  let text = line.text ?? "";
  // Centring is the printer's, so it is applied here to show what comes out.
  const room = line.double ? Math.floor(WIDTH / 2) : WIDTH;
  if (line.align === "centre" && text.length < room) {
    text = " ".repeat(Math.floor((room - text.length) / 2)) + text;
  }
  const marks = [line.double ? "D" : line.tall ? "T" : " ",
                 line.bold ? "B" : " ",
                 line.underline ? "_" : " "].join("");
  const wide = text.length > room;
  if (wide) over += 1;
  console.log("  |" + (wide ? ">" : " ") + text.padEnd(WIDTH + 1) + "| " + marks);
  for (let i = 0; i < (line.feed ?? 0); i += 1) {
    console.log("  |" + " ".repeat(WIDTH + 2) + "|");
  }
}
console.log("  " + edge);
console.log("\n  D double  T tall  B bold  _ underline");
console.log(over
  ? `\n  ${over} line(s) OVERRUN the roll and the head will wrap them.`
  : "\n  every line fits the roll.");
process.exit(over ? 1 : 0);
