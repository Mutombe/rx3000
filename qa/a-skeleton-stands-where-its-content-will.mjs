/**
 * A placeholder stands where the thing it is standing in for will stand.
 *
 * WHAT WENT WRONG
 *
 * `GhostRows` renders a `<tbody>`. It is meant to go inside the `<table>` it
 * is ghosting, which is what every caller in this product did — except six of
 * mine, which dropped it straight into a `<div className="card">`.
 *
 * A `<tbody>` with no table around it is not a styling problem. The HTML
 * parser has nowhere to put it, React and the browser disagree about what to
 * do, and on the customer's build it threw inside the skeleton while the page
 * was still loading: "Cannot read properties of undefined (reading 'length')".
 * Three screens white-screened, and only while waiting — which is the state
 * nobody tests and everybody sees.
 *
 * WHAT THIS CHECKS
 *
 * That every component which renders a bare table part is used inside the
 * table part that may contain it. Read from the source rather than the DOM,
 * because the fault only appears while a request is in flight and no test
 * that waits for the page to settle will ever see it.
 *
 * Run: node qa/a-skeleton-stands-where-its-content-will.mjs [--plant]
 */
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");

/** Components that render a bare table part, and what has to be above them. */
const INSIDE = {
  GhostRows: "table",
};

/** Every .tsx under src, at any depth. */
function sources(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sources(full));
    else if (entry.name.endsWith(".tsx")) out.push(full);
  }
  return out;
}

/**
 * Whether `<component ...>` at `at` sits inside an open `<table>`.
 *
 * Counted rather than parsed: walk backwards and keep a tally of `<table>`
 * opened against `</table>` closed. Inside one, the tally is positive.
 */
function insideTable(src, at) {
  const before = src.slice(0, at);
  const opened = (before.match(/<table[\s>]/g) || []).length;
  const closed = (before.match(/<\/table>/g) || []).length;
  return opened > closed;
}

function faults(extra) {
  const bad = [];
  for (const file of sources(SRC)) {
    let src = readSource(file);
    if (file.endsWith("ClaimCheck.tsx") && extra) src += extra;
    for (const [component, parent] of Object.entries(INSIDE)) {
      const re = new RegExp("<" + component + "[\\s/>]", "g");
      let m;
      while ((m = re.exec(src))) {
        if (insideTable(src, m.index)) continue;
        const line = src.slice(0, m.index).split("\n").length;
        const where = file.split(/[\\/]src[\\/]/)[1].replace(/\\/g, "/");
        bad.push(`${where}:${line}  <${component}> renders a bare <tbody> and `
          + `is not inside a <${parent}>. The parser has nowhere to put it, and `
          + `on a slow request it throws inside the skeleton while the page is `
          + `still loading — the one state nobody tests and everybody sees. Use `
          + `<TableSkeleton>, which draws the whole table`);
      }
    }
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const bad = faults('\n<div className="card"><GhostRows cols={3} rows={2} /></div>\n');
  const caught = bad.some((b) => b.includes("ClaimCheck.tsx"));
  console.log(caught
    ? "ok  planted fault caught: a GhostRows dropped into a div, which is "
      + "exactly the shape that white-screened three claims pages"
    : "FAIL  a bare <tbody> outside a table went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  every table skeleton stands inside the table it stands in for");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} placeholder(s) with nowhere to stand\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
