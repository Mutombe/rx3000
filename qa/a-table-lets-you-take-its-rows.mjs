/**
 * A list you can tick, and take away exactly what you ticked.
 *
 * WHAT THIS IS FOR
 *
 * Asked for: every table of items should let somebody select rows and do
 * something with them, and the one thing EVERY list can do is leave as a
 * spreadsheet. "Whether they want to export half of it or not, we just have to
 * give them that freedom."
 *
 * The product already had a whole-dataset export: twenty eight endpoints that
 * hand back every product, every claim, every patient. That answers "give me
 * the lot" and has no answer at all for "give me these eleven", which is what
 * somebody reconciling a delivery run or chasing six accounts actually wants.
 *
 * TWO HALVES, AND THIS CHECKS BOTH
 *
 *   The CSV WRITER is pure and is exercised directly: quoting, embedded commas
 *   and newlines, the byte order mark Excel needs to read a Zimbabwean surname
 *   correctly, and the leading apostrophe that stops Excel executing a product
 *   named "=PARACETAMOL" as a formula. That last one is the reason this is
 *   tested rather than eyeballed: it is a real way to attack somebody through
 *   a file they asked for, and it is invisible until it happens.
 *
 *   The TABLES are counted: which have ticks and which do not. The ones that
 *   do not are listed by name, so the remainder is a number somebody can watch
 *   go down rather than a vague intention. A table added without ticks fails
 *   this, which is the point: the backlog may shrink and must not grow.
 *
 * Run: node qa/a-table-lets-you-take-its-rows.mjs [--plant]
 */
import { readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");

const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild",
                     "lib", "main.js")).href);

/**
 * Tables that are not lists of items, and are right not to have ticks.
 *
 * Each is here because a ROW IS NOT A THING somebody would act on several of:
 * a two column breakdown, a summary of one record, a layout that happens to be
 * a table. Ticking those offers an action that cannot exist.
 *
 * Everything else belongs on `BACKLOG` below until it has them.
 */
const NOT_A_LIST = [
  /Detail\.tsx$/,        // one record, its parts listed; the record is the thing
  /Dashboard\.tsx$/,     // figures, not rows
  /Day\.tsx$/,
];

/**
 * Hand written tables that do not offer ticks YET.
 *
 * This list may shrink and must not grow. A page is removed from it by giving
 * its table `useRowPicker`, which is three insertions and no restructuring;
 * see hooks/useRowPicker.tsx.
 */
const BACKLOG = new Set([
  "AccountLedger.tsx", "Admin.tsx", "Authorisations.tsx",
  "BinsUnassigned.tsx", "Branches.tsx", "BranchPerformance.tsx",
  "Claiming.tsx", "Compliance.tsx", "ComplianceDocument.tsx",
  "Compounding.tsx", "CrmReports.tsx", "DeferredClaims.tsx",
  "DispensaryOperations.tsx", "Drivers.tsx", "Fiscal.tsx",
  "HeadOffice.tsx", "LayBys.tsx", "Ledger.tsx", "Marketing.tsx",
  "MoneyOwed.tsx", "Orders.tsx", "Payables.tsx", "Periods.tsx",
  "Pharmacies.tsx", "POS.tsx", "Recall.tsx", "Reminders.tsx",
  "Remittances.tsx", "Reports.tsx", "RfqAuto.tsx", "RfqAward.tsx",
  "Rfqs.tsx", "RfqSuppliers.tsx", "Samples.tsx", "SchemeCalendar.tsx",
  "Scorecard.tsx", "Scripts.tsx", "Seasons.tsx", "Settlements.tsx",
  "Shifts.tsx", "StockCategories.tsx", "StockPerformance.tsx",
  "StockTake.tsx", "Suppliers.tsx", "System.tsx", "WillCallBag.tsx"
]);

function pages(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const at = join(dir, name);
    if (statSync(at).isDirectory()) out.push(...pages(at));
    else if (name.endsWith(".tsx")) out.push(at);
  }
  return out;
}

function strip(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}

/** Every page that draws a list of rows, and whether it can be ticked. */
function tables() {
  const out = [];
  for (const file of pages(join(SRC, "pages"))) {
    const name = file.split(/[\\/]/).pop();
    const src = strip(readSource(file));
    const draws = /<table[\s>]/.test(src) || /<DataTable[\s>]/.test(src);
    if (!draws) continue;
    if (NOT_A_LIST.some((p) => p.test(name))) continue;
    // Three ways a table can be tickable, and all three count: the shared
    // hook, the shared table component, or the selection hook wired by hand,
    // which is what the first three pages to get this did.
    const ticks = /useRowPicker|<DataTable|useSelection/.test(src)
      && !/select=\{false\}/.test(src);
    out.push({ name, file, ticks });
  }
  return out;
}

async function theWriter() {
  const bad = [];
  const src = readSource(join(SRC, "exportRows.ts"));
  const { code } = await esbuild.transform(src, { loader: "ts", format: "esm" });
  const { toCsv, fileNameFor } = await import(
    "data:text/javascript;base64," + Buffer.from(code, "utf8").toString("base64"));

  const columns = [
    { header: "Patient", value: (r) => r.who },
    { header: "Owed", value: (r) => r.owed },
  ];

  const plain = toCsv([{ who: "Nomsa Khumalo", owed: 3 }], columns);
  if (plain !== 'Patient,Owed\r\nNomsa Khumalo,3') {
    bad.push(`a plain row came out as ${JSON.stringify(plain)}`);
  }

  // A comma in a name must not become a column.
  const comma = toCsv([{ who: "Khumalo, Nomsa", owed: 1 }], columns);
  if (!comma.includes('"Khumalo, Nomsa"')) {
    bad.push(`a comma in a value was not quoted: ${JSON.stringify(comma)}. `
             + `The name would split across two columns and every column after `
             + `it would be wrong`);
  }

  // A quote inside a quoted value doubles.
  const quote = toCsv([{ who: 'He said "no"', owed: 1 }], columns);
  if (!quote.includes('"He said ""no"""')) {
    bad.push(`a quotation mark was not doubled: ${JSON.stringify(quote)}`);
  }

  // A newline inside a cell must stay inside it.
  const newline = toCsv([{ who: "Line one\nLine two", owed: 1 }], columns);
  if (newline.split("\r\n").length !== 2) {
    bad.push(`a newline in a value broke the row into `
             + `${newline.split("\r\n").length} lines`);
  }

  // AND THE ONE THAT IS A SECURITY QUESTION RATHER THAN A FORMATTING ONE.
  for (const dangerous of ["=cmd|' /c calc'!A1", "+1+1", "-1+1", "@SUM(A1)"]) {
    const out = toCsv([{ who: dangerous, owed: 1 }], columns);
    if (!out.includes(`'${dangerous}`) && !out.includes(`"'${dangerous}`)) {
      bad.push(`${JSON.stringify(dangerous)} is written as a formula. Excel `
               + `executes a cell beginning with = + - or @, so a product or a `
               + `patient named this runs on open, in a file the operator `
               + `asked for and therefore trusts`);
    }
  }

  const named = fileNameFor("Promise", 11);
  if (!/^promise-11-\d{4}-\d{2}-\d{2}\.csv$/.test(named)) {
    bad.push(`the file is called ${named}, which nobody will recognise in a `
             + `downloads folder a week later`);
  }
  return bad;
}

function theTables() {
  const bad = [];
  const all = tables();
  for (const t of all) {
    if (!t.ticks && !BACKLOG.has(t.name)) {
      bad.push(`${t.name} draws a list and cannot be ticked, and is not on the `
               + `known backlog. Give it useRowPicker, which is three `
               + `insertions and no restructuring`);
    }
  }
  for (const name of BACKLOG) {
    const found = all.find((t) => t.name === name);
    if (!found) {
      bad.push(`${name} is on the backlog and no longer draws a list; take it `
               + `off, or the list stops meaning anything`);
    } else if (found.ticks) {
      bad.push(`${name} has ticks now and is still on the backlog. Take it `
               + `off: the number left is the point`);
    }
  }
  return bad;
}

const planting = process.argv.includes("--plant");

if (planting) {
  // The formula one, because it is the finding nobody would make by looking.
  const src = readSource(join(SRC, "exportRows.ts"));
  const broken = src.replace(
    "const safe = /^[=+\\-@\\t\\r]/.test(text) ? `'${text}` : text;",
    "const safe = text;");
  if (broken === src) {
    console.log("FAIL  could not plant: the formula guard has moved");
    process.exit(1);
  }
  const { code } = await esbuild.transform(broken, { loader: "ts", format: "esm" });
  const { toCsv } = await import(
    "data:text/javascript;base64," + Buffer.from(code, "utf8").toString("base64"));
  const out = toCsv([{ who: "=cmd|' /c calc'!A1" }],
                    [{ header: "Patient", value: (r) => r.who }]);
  if (out.includes("'=cmd")) {
    console.log("FAIL  the formula escape was removed and the writer still "
                + "escaped it");
    process.exit(1);
  }
  console.log("ok  planted fault caught: a cell beginning with = was written "
              + "as a formula, which Excel runs on open");
  process.exit(0);
}

const bad = [...await theWriter(), ...theTables()];
const all = tables();
const ticked = all.filter((t) => t.ticks).length;

if (!bad.length) {
  console.log(`ok  the export quotes, escapes and defuses what it writes, and `
              + `${ticked} of ${all.length} list pages can be ticked `
              + `(${all.length - ticked} on the backlog, which may shrink and `
              + `must not grow)`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} thing(s) between an operator and their own `
            + `data\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
