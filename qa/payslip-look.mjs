/** Print a payslip through chromium and write a PNG of every page.
 *
 *  WHY LOOKING AT IT IS THE ONLY CHECK THAT COUNTS HERE.
 *
 *  A payslip is the one thing a payroll produces that leaves the building in
 *  somebody's hand, and the failures that matter on it are not failures a
 *  typecheck or an assertion can see: a column that wraps, a total that lands
 *  under the wrong heading, a note that runs off the page, two money columns
 *  that do not line up. `document-look.mjs` established this approach for
 *  statements - render it, print it, look at the paper - and this is the same
 *  thing for the payslip.
 *
 *  THE FIGURES ARE THE GUARD'S OWN, worked out by hand in
 *  a-payslip-taxes-what-is-taxable.py: a gross of 1,300, taxed on 1,250,
 *  215.00 of PAYE and 6.45 of levy. So the sheet can be read against known
 *  numbers rather than admired.
 *
 *  Run: node qa/payslip-look.mjs
 *  Writes: qa/out/payslip.html, payslip.pdf, payslip-1.png
 */
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const OUT = join(ROOT, "qa", "out");
mkdirSync(OUT, { recursive: true });
const PDF = join(OUT, "payslip.pdf");

const HEAD = {
  display_name: "Care Xpress Pharmacy",
  // `address`, not `address_lines`: the fixture had the wrong key, so the
  // letterhead quietly rendered with no address on it at all.
  address: ["14 Central Avenue", "Harare"],
  ahfoz_number: "270822",
  phone: "+263 242 700 100",
  email: "dispensary@carexpress.co.zw",
};

/** The payslip the arithmetic guard produces, to the cent. */
const SLIP = {
  id: 1,
  employee_id: 1,
  name: "Grace Mutasa",
  employee_number: "EMP261100001",
  job_title: "Pharmacist",
  currency_code: "USD",
  basic: 1000,
  housing_allowance: 150,
  transport_allowance: 50,
  other_allowance: 0,
  overtime: 100,
  bonus: 0,
  commission: 0,
  extra_earnings: 0,
  gross: 1300,
  taxable: 1250,
  paye: 215,
  aids_levy: 6.45,
  nssa_employee: 31.5,
  pension_employee: 50,
  union_dues: 0,
  medical_aid_employee: 0,
  other_deductions: 0,
  net: 997.05,
  nssa_employer: 31.5,
  pension_employer: 50,
  days_in_period: 30,
  days_worked: 30,
  days_unpaid_leave: 0,
  bank_name: "CBZ",
  account_number: "01234567890",
  workings: "",
};

const RUN = {
  reference: "PAY261100001",
  period_start: "2026-11-01",
  period_end: "2026-11-30",
  pay_date: "2026-11-28",
  currency_code: "USD",
  branch: "Central Avenue",
};

const dir = mkdtempSync(join(tmpdir(), "payslip-"));
const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild", "lib",
                     "main.js")).href);

/** The payslip builder and the renderer, bundled together.
 *
 *  `payslipDoc.ts` imports `printDocument`, which claims a window - so it is
 *  bundled but never called. Only `payslipDoc()`, the pure function that
 *  turns a payslip row into the renderer's options, is used here.
 */
const bundle = join(dir, "payslip.mjs");
await (esbuild.default ?? esbuild).build({
  entryPoints: [join(ROOT, "frontend", "src", "payslipDoc.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: bundle,
  logLevel: "silent",
});
const docBundle = join(dir, "document.mjs");
await (esbuild.default ?? esbuild).build({
  entryPoints: [join(ROOT, "frontend", "src", "document.ts")],
  bundle: true, format: "esm", platform: "browser", outfile: docBundle,
  logLevel: "silent",
});
// Its own module so a session that never prints never loads it, which also
// means it is not in the bundles above. Rendering without it would be looking
// at the fallback stack and calling it Manrope.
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

const { html, options } = await page.evaluate(async (payload) => {
  const as = (s) =>
    `data:text/javascript;base64,${btoa(unescape(encodeURIComponent(s)))}`;
  const slipMod = await import(as(payload.slipSrc));
  const docMod = await import(as(payload.docSrc));
  const font = await import(as(payload.fontSrc));
  const opts = slipMod.payslipDoc(payload.slip, payload.run);
  return {
    html: docMod.renderDocument(payload.head, opts, font.DOC_FONT),
    options: opts,
  };
}, {
  slipSrc: readFileSync(bundle, "utf8"),
  docSrc: readFileSync(docBundle, "utf8"),
  fontSrc: readFileSync(fontBundle, "utf8"),
  head: HEAD, slip: SLIP, run: RUN,
});

writeFileSync(join(OUT, "payslip.html"), html);
await page.setContent(html, { waitUntil: "load" });
// The @page rule carries the size and the margins. Letting playwright set
// them would be testing playwright's numbers rather than the document's.
await page.pdf({ path: PDF, preferCSSPageSize: true, printBackground: true });
await browser.close();

// ---- what the sheet has to say, checked before anybody looks at it ------
//
// A PNG is for the things only an eye catches. These are the things an eye
// would NOT catch reliably - a figure quietly absent, or the wrong one in a
// column that still lines up beautifully.
const text = html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const must = [
  ["Payslip", "the document says what it is"],
  ["Grace Mutasa", "the person it is about"],
  ["EMP261100001", "their employee number"],
  ["1,300.00", "the gross"],
  ["1,250.00", "the taxable figure, which is not the gross"],
  ["215.00", "the PAYE"],
  ["6.45", "the AIDS levy, on the tax and not on income"],
  ["997.05", "the net"],
  ["31.50", "NSSA"],
  ["not deductible", "that NSSA is not deductible, in words"],
  ["01234567890", "where it was paid"],
  ["Received by", "a line to sign for it"],
];
const missing = must.filter(([needle]) => !text.includes(needle));

// A payslip that fits on one page is the whole design. Two pages means one of
// them has no letterhead and gets separated from the other.
const pages = execFileSync("python", ["-E", "-c", `
import pypdfium2 as p, sys
doc = p.PdfDocument(sys.argv[1])
print(len(doc))
for i, page in enumerate(doc):
    page.render(scale=2).to_pil().save(sys.argv[2] % (i + 1))
`, PDF, join(OUT, "payslip-%d.png")], { encoding: "utf8" }).trim();

console.log(`pages      ${pages}`);
console.log(`html       ${join(OUT, "payslip.html")}`);
console.log(`png        ${join(OUT, "payslip-1.png")}`);
if (Number(pages) !== 1) {
  console.log(`FAIL       a payslip ran to ${pages} pages. One of them `
              + `carries no letterhead and is the one that gets separated.`);
}
if (missing.length) {
  console.log(`FAIL       ${missing.length} thing(s) missing from the sheet:`);
  for (const [needle, why] of missing) {
    console.log(`             ${why} (${needle})`);
  }
} else {
  console.log("ok         every figure that has to be on it is on it");
}
process.exit(missing.length || Number(pages) !== 1 ? 1 : 0);
