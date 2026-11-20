/** Print a real account statement and look at the pages that come out.
 *
 *      node qa/account-statement-look.mjs          a statement over 3 pages
 *      node qa/account-statement-look.mjs 6        one that fits on a page
 *      node qa/account-statement-look.mjs 0        a settled account
 *
 *  WHY THIS IS NOT COVERED BY document-look.mjs. That harness builds its own
 *  DocOptions and checks the RENDERER - the letterhead that only appears on
 *  page one, the band a printing engine moves. This one checks the MAPPING: it
 *  calls `statementOptions` out of frontend/src/accountPaper.ts, the same
 *  function the Print statement button calls, so what comes out is the paper a
 *  hospital's accounts office receives and not a reconstruction of it.
 *
 *  A statement is the only artefact in account billing that leaves the
 *  building, and the one the money depends on. The three things to look for on
 *  the PNGs, none of which is visible in a window:
 *
 *    * The ageing strip across the page, with "nothing" written in an empty
 *      band rather than a dash - a dash in a money column reads as nought.
 *    * "Balance due" differing from "Total outstanding" where credit is held,
 *      and the note under the table explaining exactly why. A reader who
 *      cannot reproduce your figure assumes the difference favours you.
 *    * The letterhead on page three, which is the page that gets separated
 *      from the others and lost.
 *
 *  It writes qa/out/statement-p1.png and one for each further page.
 */
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const OUT = join(ROOT, "qa", "out");
const PDF = join(OUT, "statement.pdf");
const BILLS = process.argv[2] === undefined ? 58 : Number(process.argv[2]);

const HEAD = {
  display_name: "CareXpress Pharmacy",
  legal_name: "CareXpress Health (Private) Limited",
  address: ["114 Samora Machel Avenue", "Harare", "Zimbabwe"],
  phone: "0242 704 118",
  email: "accounts@carexpress.co.zw",
  registration_no: "12345/2019",
  vat_no: "220198765",
  bank_name: "CBZ Bank",
  bank_account: "02114 7789 0031",
  bank_branch: "Kwame Nkrumah",
  document_footer: "CareXpress Health (Private) Limited",
};

const WARD = ["Mavis Chikuku", "Tendai Moyo", "Grace Nyamhunga", "Peter Dube",
              "Rudo Chari", "Blessing Mutasa", "Sarah Ncube", "Farai Zulu"];

/** Bills spread across the five ageing bands, oldest first. */
const items = Array.from({ length: Math.max(0, BILLS) }, (_, i) => {
  // Oldest first, the order the statement prints and the order money is
  // offered to them in.
  const days = 170 - Math.floor((i * 168) / Math.max(1, BILLS));
  const total = 40 + ((i * 317) % 1960) + 0.5;
  // Most bills are whole; a few are part paid, which is what a part payment
  // against an account produces and has to print correctly.
  const owed = i % 7 === 3 ? Math.round(total * 0.4 * 100) / 100 : total;
  const when = new Date(2026, 10, 20);
  when.setDate(when.getDate() - days);
  return {
    sale_number: `INV2611${String(100 + i).padStart(5, "0")}`,
    created_at: when.toISOString(),
    total,
    owed,
    days,
    overdue: days > 30,
    patient: WARD[i % WARD.length],
  };
});

const owed = Math.round(items.reduce((s, b) => s + b.owed, 0) * 100) / 100;
const overdue = Math.round(
  items.filter((b) => b.overdue).reduce((s, b) => s + b.owed, 0) * 100) / 100;
const band = (lo, hi) => Math.round(items
  .filter((b) => b.days >= lo && b.days < hi)
  .reduce((s, b) => s + b.owed, 0) * 100) / 100;

// Credit held on purpose, because it is the case that makes "Balance due"
// differ from "Total outstanding" and the one a reader queries.
const credit = BILLS === 0 ? 0 : 184.25;

const STATEMENT = {
  name: "Parirenyatwa Group of Hospitals",
  account_number: "ACC-0042",
  contact_name: "Accounts Payable",
  address: "Mazowe Street\nAvondale\nHarare",
  terms_days: 30,
  items,
  owed,
  credit,
  net: Math.round((owed - credit) * 100) / 100,
  overdue,
  buckets: {
    current: band(0, 30), 30: band(30, 60), 60: band(60, 90),
    90: band(90, 120), older: band(120, 100000),
  },
  payments: BILLS === 0 ? [] : [{
    reference_no: "RCT261100014",
    taken_at: new Date(2026, 10, 12).toISOString(),
    amount: 3200,
    currency_code: "USD",
    amount_in_base: 3200,
    reference: "CBZ transfer 884120",
    unallocated: credit,
    cleared: 6,
  }],
};

mkdirSync(OUT, { recursive: true });
const dir = mkdtempSync(join(tmpdir(), "statement-"));
const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild", "lib",
                     "main.js")).href);

// THE REAL MAPPING, bundled from the page's own module. A harness that built
// these options itself would agree with its own copy whatever the shipped one
// did, which is the failure mode this whole file exists to avoid.
const paperBundle = join(dir, "accountPaper.mjs");
await (esbuild.default ?? esbuild).build({
  entryPoints: [join(ROOT, "frontend", "src", "accountPaper.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: paperBundle,
  logLevel: "silent",
});
const fontBundle = join(dir, "docFont.mjs");
await (esbuild.default ?? esbuild).build({
  entryPoints: [join(ROOT, "frontend", "src", "docFont.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: fontBundle,
  logLevel: "silent",
});

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage();
await page.goto("about:blank");

// PASS ONE: the real mapping. Only the options come back, because that is
// what this harness is checking - the document a pharmacy actually sends.
const options = await page.evaluate(async ({ src, statement }) => {
  const as = (s) =>
    `data:text/javascript;base64,${btoa(unescape(encodeURIComponent(s)))}`;
  const mod = await import(as(src));
  const money = (n) => "$" + n.toLocaleString("en-ZW", {
    minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return mod.statementOptions(statement, money);
}, { src: readFileSync(paperBundle, "utf8"), statement: STATEMENT });

// PASS TWO: the renderer, handed the options the real mapping built.
const docBundle = join(dir, "document.mjs");
await (esbuild.default ?? esbuild).build({
  entryPoints: [join(ROOT, "frontend", "src", "document.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: docBundle,
  logLevel: "silent",
});
const html = await page.evaluate(async ({ src, fontSrc, head, options }) => {
  const as = (s) =>
    `data:text/javascript;base64,${btoa(unescape(encodeURIComponent(s)))}`;
  const mod = await import(as(src));
  const font = await import(as(fontSrc));
  return mod.renderDocument(head, options, font.DOC_FONT);
}, { src: readFileSync(docBundle, "utf8"),
     fontSrc: readFileSync(fontBundle, "utf8"),
     head: HEAD, options });

writeFileSync(join(OUT, "statement.html"), html);
await page.setContent(html, { waitUntil: "load" });
await page.pdf({ path: PDF, preferCSSPageSize: true, printBackground: true });
await browser.close();

const shot = execFileSync("python", ["-c", `
import pypdfium2 as p
d = p.PdfDocument(r"${PDF}")
for i in range(len(d)):
    d[i].render(scale=150/72).to_pil().save(r"${join(OUT, "statement-p")}" + str(i + 1) + ".png")
print(len(d))
`], { encoding: "utf8" }).trim();

console.log(`bills       ${BILLS}`);
console.log(`outstanding ${owed.toFixed(2)}, credit held ${credit.toFixed(2)}`);
console.log(`balance due ${STATEMENT.net.toFixed(2)}  <- must differ from `
  + `outstanding where credit is held`);
console.log(`bands       ${JSON.stringify(STATEMENT.buckets)}`);
console.log(`note        ${String(options.note).slice(0, 150)}`);
console.log(`signatures  ${options.signatures ? "PRESENT - a statement is not signed for" : "none, correct"}`);
console.log(`pages       ${shot}`);
console.log(`png         ${join(OUT, "statement-p1.png")} (and one per page)`);
