/**
 * A placeholder is the shape of the thing it is standing in for, and as much
 * of it.
 *
 * WHAT WENT WRONG, AND IT WAS TWO THINGS
 *
 * THE WRONG SHAPE. The payments-to-match screen and the before-sending screen
 * each render a `<section className="card">` per row — a figure, a quieter
 * line of detail, a link — and each put a four column TABLE skeleton in front
 * of it. Not a close shape: a different one. The page spent its whole wait
 * showing a grid and then replaced it with a stack, so the skeleton told the
 * reader nothing true about what was coming.
 *
 * AND NOT ENOUGH OF IT. Every skeleton in this product asked for five or six
 * rows, because five or six looks right in a screenshot. These lists come back
 * with fifty, so the page tripled in height the moment the answer landed and
 * the reader looking at the top half had a block of data dropped on them — the
 * exact surprise a skeleton exists to prevent, caused by the skeleton.
 *
 * WHAT THIS CHECKS
 *
 * Two rules, read from the source because neither throws:
 *
 *   A page that draws a table while loading must draw a table when loaded, and
 *   a page that draws cards must draw cards.
 *
 *   A skeleton standing in for a list that can be long must take its row count
 *   from the space it has — `useFillRows` — rather than a number somebody
 *   liked. A fixed count is allowed where the list cannot exceed it, and that
 *   has to be said out loud in the call.
 *
 * WHAT IT WAS, MEASURED, AND WHAT IT IS NOW
 *
 * Document height while waiting against document height once loaded, at
 * 1600x900 against the real dev data (3,481 waiting payments, 47 claims to
 * check, 11 schemes). The jump is what gets dropped on the reader:
 *
 *   payments to match   +3564px  ->  -420px
 *   before sending      +6095px  ->  +632px
 *   claim recovery       +728px  ->  +543px
 *   unpaid scripts        +14px  ->   +14px
 *   what was paid short  -242px  ->  -242px
 *   scheme calendar         0px  ->     0px
 *
 * A negative jump is the harmless direction: nobody is surprised by a screen
 * getting quieter. The two that still grow do so because content appears that
 * no placeholder could predict — a caveat line, a remainder sentence — rather
 * than because the list is longer than the placeholder.
 *
 * Run: node qa/a-skeleton-is-the-shape-of-its-answer.mjs [--plant]
 */
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const PAGES = join(HERE, "..", "frontend", "src", "pages");

/** Pages whose list is bounded by something other than the data.
 *
 *  Each one says why, because "it is short" is a claim about the data and the
 *  data changes. A page added here without a reason is a page nobody checked. */
const BOUNDED = {
  // One card per currency the pharmacy trades in: two, or three at a stretch.
  "ClaimRecovery.tsx": "one card per currency, and there are two",
};

/** THE PAGES THAT STILL ASK FOR A NUMBER SOMEBODY LIKED.
 *
 *  47 of them, which is the honest size of this. The claims screens are
 *  fixed and out of this list; every other screen in the product still puts
 *  five or six placeholder rows in front of a list the data decides the length
 *  of, and the page grows under the reader when the answer lands.
 *
 *  A number here rather than a silence, because a guard that passes while a
 *  known fault stands teaches everybody to ignore it. This list only ever gets
 *  shorter: a page removed from it is a page fixed, and a page added to it has
 *  to come with the reason its list cannot be long, in BOUNDED above. */
const BACKLOG = new Set([
  "AccountLedger.tsx",
  "Admin.tsx",
  "Authorisations.tsx",
  "BinsUnassigned.tsx",
  "BranchDetail.tsx",
  "Branches.tsx",
  "CardReconciliation.tsx",
  "ClaimMatching.tsx",
  "Claiming.tsx",
  "Compliance.tsx",
  "Compounding.tsx",
  "DeferredClaims.tsx",
  "Deliveries.tsx",
  "DispensingHistory.tsx",
  "DriverDetail.tsx",
  "Drivers.tsx",
  "Fiscal.tsx",
  "HeadOffice.tsx",
  "JournalDetail.tsx",
  "LayBys.tsx",
  "Leads.tsx",
  "Ledger.tsx",
  "Marketing.tsx",
  "Orders.tsx",
  "POS.tsx",
  "Patients.tsx",
  "Periods.tsx",
  "Pharmacies.tsx",
  "Recall.tsx",
  "Register.tsx",
  "Reminders.tsx",
  "Remittances.tsx",
  "Reports.tsx",
  "Rfqs.tsx",
  "Samples.tsx",
  "SchemeDetail.tsx",
  "Scripts.tsx",
  "Seasons.tsx",
  "Settlements.tsx",
  "Shifts.tsx",
  "StockCategories.tsx",
  "StockPerformance.tsx",
  "StockTake.tsx",
  "Suppliers.tsx",
  "System.tsx",
  "ToFollows.tsx",
  "WillCall.tsx",
]);

function sources() {
  return readdirSync(PAGES, { withFileTypes: true })
    .filter((e) => e.isFile() && e.name.endsWith(".tsx"))
    .map((e) => join(PAGES, e.name));
}

function faults(extra) {
  const bad = [];
  for (const file of sources()) {
    let src = readSource(file);
    const name = file.split(/[\\/]/).pop();
    if (name === "ClaimQueries.tsx" && extra) src += extra;

    const drawsTableSkeleton = /<TableSkeleton[\s>]/.test(src);
    const drawsCardSkeleton = /<CardListSkeleton[\s>]/.test(src);
    if (!drawsTableSkeleton && !drawsCardSkeleton) continue;

    // What the loaded page actually draws for each row of its answer. A
    // `<tr>` in a map is a table; a `<section className="card">` in a map is
    // a stack of cards.
    const realRows = /\.map\(\([^)]*\)\s*=>\s*\(?\s*<tr[\s>]/.test(src)
      || /<tbody>[\s\S]{0,400}\.map\(/.test(src);
    const realCards = /\.map\(\([^)]*\)\s*=>\s*\(?\s*<section[^>]*className=\{?[`"][^`"]*\bcard\b/.test(src);

    if (drawsTableSkeleton && realCards && !realRows) {
      bad.push(`${name}  waits as a TABLE and loads as a STACK OF CARDS. The `
        + `reader spends the wait looking at a grid and is then handed a `
        + `stack, so the placeholder said nothing true about what was coming. `
        + `Use <CardListSkeleton>`);
    }
    if (drawsCardSkeleton && realRows && !realCards) {
      bad.push(`${name}  waits as CARDS and loads as a TABLE. Use `
        + `<TableSkeleton>, which draws the whole table`);
    }

    // And enough of it to reach the bottom of the screen.
    const fixedRows = [...src.matchAll(
      /<(TableSkeleton|CardListSkeleton)[^>]*\browsNaN?=\{(\d+)\}/g)];
    const literal = [...src.matchAll(
      /<(TableSkeleton|CardListSkeleton)[^>]*\brows=\{(\d+)\}/g)];
    if (literal.length && !BOUNDED[name] && !BACKLOG.has(name)) {
      const counts = literal.map((m) => m[2]).join(", ");
      bad.push(`${name}  asks for a fixed ${counts} placeholder row(s) in `
        + `front of a list whose length comes from the data. When the answer `
        + `is longer the page grows under the reader, which is the surprise `
        + `the placeholder exists to prevent. Take the count from the space `
        + `with useFillRows(rowHeight), or add the page to BOUNDED here with `
        + `the reason its list cannot be long`);
    }
    void fixedRows;
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const planted = `
{data === null && (
  <div className="card"><TableSkeleton cols={4} rows={5} /></div>
)}
`;
  const bad = faults(planted);
  const caught = bad.some((b) => b.startsWith("ClaimQueries.tsx")
    && b.includes("fixed"));
  console.log(caught
    ? "ok  planted fault caught: five placeholder rows in front of a list "
      + "the data decides the length of"
    : "FAIL  a placeholder that cannot cover its answer went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  every placeholder is the shape of its answer; "
    + BACKLOG.size + " page(s) still ask for a fixed row count and are "
    + "listed in BACKLOG, which only ever gets shorter");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} placeholder(s) that misdescribe their answer\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
