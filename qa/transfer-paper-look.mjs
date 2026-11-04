/** Build the three transfer documents and look at the pages that come out.
 *
 *      node qa/transfer-paper-look.mjs            the transfer note (goods out)
 *      node qa/transfer-paper-look.mjs receipt    goods in, sent beside counted
 *      node qa/transfer-paper-look.mjs settle     how a difference ended
 *
 *  A sibling of document-look.mjs, down the same chromium print pipeline, for
 *  the same reason: what these three add to the renderer is a SIGNATURE
 *  BLOCK, and a signature block is only ever wrong on paper. `break-inside:
 *  avoid` does nothing visible in a window, because a window has no page
 *  breaks — and a custody block split across one is a note whose second half
 *  nobody signs, which is exactly the half that is evidence.
 *
 *  Modelled on the pharmacies' own IBT credit note: Care Xpress Central to
 *  Care Xpress Lobengula, Stock Code / Description / P/Size / Qty / Cost /
 *  Retail / Nett, Assistant and Station No, then Driver Name, Vehicle
 *  Registration Nr, Driver Signature, Security Signature, Original Invoice Nr,
 *  Company Reference Nr and Reason For Send Back.
 *
 *  Writes qa/out/transfer-p1.png and one for each further page.
 */
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const OUT = join(ROOT, "qa", "out");
const PDF = join(OUT, "transfer.pdf");
const WHICH = (process.argv[2] || "note").toLowerCase();
// Enough lines to push the custody block over a page break on the default
// run, because that is the failure this script exists to see.
const LINES = Number(process.argv[3] || 34);

const HEAD = {
  display_name: "Care Xpress Pharmacy Central",
  legal_name: "Care Xpress Health (Private) Limited",
  branch: "Central",
  address: ["57 Central Avenue", "Harare", "Zimbabwe"],
  phone: "0242 762290",
  vat_no: "220198765",
  registration_no: "12345/2019",
  document_footer: "Care Xpress Health (Private) Limited",
};

const money = (n) =>
  "USD " + n.toLocaleString("en-ZW", { minimumFractionDigits: 2,
                                       maximumFractionDigits: 2 });

const CATALOGUE = [
  ["DAT0515", "Stopayne Syrup 100ml", 1, 3.42, 10.0],
  ["DAT0612", "Amoxicillin 500mg caps", 21, 0.18, 0.55],
  ["DAT0733", "Panado Tablets 500mg", 24, 0.09, 0.3],
  ["DAT0801", "Brufen 400mg", 30, 0.14, 0.45],
  ["DAT0914", "Betapyn Tablets", 20, 0.21, 0.7],
  ["", "Salbutamol inhaler 100mcg", 1, 2.9, 8.5],
];

const lines = Array.from({ length: LINES }, (_, i) => {
  const [code, name, pack, cost, retail] = CATALOGUE[i % CATALOGUE.length];
  const sent = 4 + ((i * 7) % 48);
  // Every sixth line is counted differently, and one is never counted at all,
  // so the receipt shows all three states it has words for.
  const counted = i === 3 ? null : i % 6 === 0 ? sent - 1 : sent;
  return {
    stock_code: code, product: `${name}`, pack_size: pack,
    sent, counted, cost, retail,
  };
});

const NOTE = {
  reference: "IBT-0002083",
  status: WHICH === "note" ? "despatched" : "counted",
  from_branch: "Care Xpress Pharmacy Central",
  to_branch: "Care Xpress Lobengula",
  station_no: "3",
  order_no: "CARESTOPPYNE",
  company_reference: "",
  notes: "",
  driver_name: "",
  vehicle_registration: "",
  security_signed_by: "",
  despatched_at: "2026-11-03T08:14:00",
  counted_at: "2026-11-03T15:02:00",
  raised_by: "Kundai Deshe",
  counted_by: "Rudo Mhaka",
  lines,
};

const SETTLEMENT = {
  reference: "IBT-0002083",
  product: "Stopayne Syrup 100ml",
  from_branch: "Care Xpress Pharmacy Central",
  to_branch: "Care Xpress Lobengula",
  sent: 10,
  counted: 9,
  difference: -1,
  counted_note: "Nine bottles in the crate, seal was intact.",
  answer: "Picked from the back shelf, one may not have gone in the crate.",
  settlement: "Picking error at Central. Central carries it.",
  carried_by: "Care Xpress Pharmacy Central",
  settled_by: "Tapiwa Zulu",
  settled_at: "2026-11-04T09:20:00",
  worth: 3.42,
};

mkdirSync(OUT, { recursive: true });
const dir = mkdtempSync(join(tmpdir(), "transfer-paper-"));

const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild", "lib",
                     "main.js")).href);
const build = esbuild.default ?? esbuild;

// transferPaper calls printDocument, which opens a window. Here we want the
// HTML, so the bundle is of the renderer and the options are built the same
// way transferPaper builds them — see the note below the options.
const bundle = join(dir, "document.mjs");
await build.build({
  entryPoints: [join(ROOT, "frontend", "src", "document.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: bundle,
  logLevel: "silent",
});
const fontBundle = join(dir, "docFont.mjs");
await build.build({
  entryPoints: [join(ROOT, "frontend", "src", "docFont.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: fontBundle,
  logLevel: "silent",
});

/* The options, built here rather than imported, because `printTransferNote`
 * ends in `window.open` and there is no window. They are copied from
 * transferPaper.ts and that is a real cost: an option this script gets wrong
 * is an option nobody sees. What it is genuinely proving is the RENDERER and
 * the signature CSS — whether a custody block survives a page break — and
 * those are the same code either way. */
const notSaid = (what) => `no ${what} recorded`;
const when = (iso) =>
  new Date(iso + "Z").toLocaleDateString(undefined,
    { day: "2-digit", month: "short", year: "numeric" });

const custody = [
  { label: "Driver name", value: "" },
  { label: "Vehicle registration nr", value: "" },
  { label: "Driver signature" },
  { label: "Original invoice nr" },
  { label: "Security signature", value: "" },
  { label: "Company reference nr", value: "" },
  { label: "Reason for send back", wide: true },
];

const OPTIONS = {
  note: {
    kind: "Inter-branch transfer note",
    to: [NOTE.to_branch],
    meta: [
      { label: "Doc no", value: NOTE.reference },
      { label: "Date", value: when(NOTE.despatched_at) },
      { label: "Order no", value: NOTE.order_no },
      { label: "From", value: NOTE.from_branch },
      { label: "Lines", value: String(lines.length), strong: true },
    ],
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
      desc: l.product, pack: l.pack_size, qty: l.sent,
      cost: money(l.cost), retail: money(l.retail),
      nett: money(l.cost * l.sent),
    })),
    totals: {
      desc: "Total",
      qty: lines.reduce((s, l) => s + l.sent, 0),
      nett: money(lines.reduce((s, l) => s + l.cost * l.sent, 0)),
    },
    signatures: [
      { label: "Assistant", value: NOTE.raised_by },
      { label: "Station no", value: NOTE.station_no },
      ...custody,
    ],
  },

  receipt: (() => {
    const differing = lines.filter(
      (l) => l.counted !== null && l.counted !== l.sent).length;
    const uncounted = lines.filter((l) => l.counted === null).length;
    const agreeing = lines.length - differing - uncounted;
    return {
      kind: "Transfer received",
      to: [NOTE.from_branch],
      meta: [
        { label: "Doc no", value: NOTE.reference },
        { label: "Received at", value: NOTE.to_branch },
        { label: "Counted", value: when(NOTE.counted_at) },
        { label: "Lines", value: String(lines.length) },
        { label: "Agreeing",
          value: `${agreeing} of ${lines.length}`,
          strong: true },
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
        desc: l.product, sent: l.sent,
        counted: l.counted === null ? "not counted" : l.counted,
        says: l.counted === null ? "Nobody counted this line"
          : l.counted === l.sent ? "Agrees"
            : "Two counts of this line disagree",
      })),
      totals: {
        desc: "Total",
        sent: lines.reduce((s, l) => s + l.sent, 0),
        counted: lines.reduce((s, l) => s + (l.counted ?? 0), 0),
      },
      note: [
        `${differing} line(s) on this note were counted differently from `
        + `what was recorded as sent. Both figures are shown above, both `
        + `branches can see them, and the difference is open until somebody `
        + `settles it. Nothing is filed against anybody.`,
        uncounted
          ? `${uncounted} line(s) were not counted at all, so the counted `
            + `total above is lower than the sent total by that much as `
            + `well. Those lines are not a shortage; nobody has looked at `
            + `them yet.`
          : "",
      ].filter(Boolean).join(" "),
      signatures: [
        { label: "Counted by", value: NOTE.counted_by },
        { label: "Signature" },
        { label: "Date", value: when(NOTE.counted_at) },
      ],
    };
  })(),

  settle: {
    kind: "Transfer difference settled",
    to: [SETTLEMENT.carried_by],
    meta: [
      { label: "Doc no", value: SETTLEMENT.reference },
      { label: "Sent from", value: SETTLEMENT.from_branch },
      { label: "Counted at", value: SETTLEMENT.to_branch },
      { label: "Settled", value: when(SETTLEMENT.settled_at) },
      { label: "Carried by", value: SETTLEMENT.carried_by, strong: true },
    ],
    columns: [
      { key: "what", label: "", width: "52mm" },
      { key: "value", label: "" },
    ],
    rows: [
      { what: "Product", value: SETTLEMENT.product },
      { what: `Recorded as sent by ${SETTLEMENT.from_branch}`,
        value: SETTLEMENT.sent },
      { what: `Counted at ${SETTLEMENT.to_branch}`, value: SETTLEMENT.counted },
      { what: "Difference",
        value: `${SETTLEMENT.difference} (${money(SETTLEMENT.worth)})` },
      { what: "What the counter noted", value: SETTLEMENT.counted_note },
      { what: `What ${SETTLEMENT.from_branch} said`, value: SETTLEMENT.answer },
      { what: "Decision", value: SETTLEMENT.settlement },
      { what: "Stock difference carried by", value: SETTLEMENT.carried_by },
    ],
    note: "The stock figures for both branches have been corrected by this "
        + "amount, as one recorded movement against the branch named above.",
    signatures: [
      { label: "Settled by", value: SETTLEMENT.settled_by },
      { label: "Signature" },
      { label: "Date", value: when(SETTLEMENT.settled_at) },
    ],
  },
};

const options = OPTIONS[WHICH] ?? OPTIONS.note;

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const head = WHICH === "receipt"
  ? { ...HEAD, display_name: "Care Xpress Lobengula", branch: "Lobengula",
      address: ["Harare Hospital", "Harare", "Zimbabwe"] }
  : HEAD;

const page = await browser.newPage();
await page.goto("about:blank");

const html = await page.evaluate(async ({ src, fontSrc, head, opts }) => {
  const as = (s) =>
    `data:text/javascript;base64,${btoa(unescape(encodeURIComponent(s)))}`;
  const mod = await import(as(src));
  const font = await import(as(fontSrc));
  return mod.renderDocument(head, opts, font.DOC_FONT);
}, { src: readFileSync(bundle, "utf8"),
     fontSrc: readFileSync(fontBundle, "utf8"),
     head, opts: options });

writeFileSync(join(OUT, "transfer.html"), html);
await page.setContent(html, { waitUntil: "load" });
await page.pdf({ path: PDF, preferCSSPageSize: true, printBackground: true });
await browser.close();

const pages = execFileSync("python", ["-c", `
import pypdfium2 as p
d = p.PdfDocument(r"${PDF}")
for i in range(len(d)):
    d[i].render(scale=150/72).to_pil().save(r"${join(OUT, "transfer-p")}" + str(i + 1) + ".png")
print(len(d))
`], { encoding: "utf8" }).trim();

console.log(`document  ${options.kind}`);
console.log(`lines     ${WHICH === "settle" ? options.rows.length : LINES}`);
console.log(`pages     ${pages}`);
console.log(`png       ${join(OUT, "transfer-p1.png")} (and one per page)`);
