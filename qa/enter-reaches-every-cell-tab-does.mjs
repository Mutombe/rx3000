/** Enter walks the same cells Tab does.
 *
 * WHAT WAS REPORTED
 *
 *   "remember when we fill infor in the dispensary table and we press enter
 *    and it goes to the next field, i'm seeing that we are skipping the
 *    price field for overide, after the price thats when we go back to the
 *    medicing search"
 *
 * THE FAULT WAS THE SECOND LIST, NOT THE MISSING ENTRY.
 *
 * A row's cells were written out twice. `CELL_ORDER` is what Tab walks and
 * ends "days", "money", so the price override has always been reachable
 * sideways. `captureChain` is what ENTER walks, and it was a separate array
 * typed by hand: ["qty", "sig", repeats?, "days"]. "money" was never added
 * to it.
 *
 * So the one key a dispenser holds down to capture a whole script - the
 * reason the chain exists at all, "hold Enter down from the patient field
 * and the whole capture walks itself" - was the only way of moving that
 * could not reach the override. Adding "money" to the second list would
 * have fixed this column and left the next one to be forgotten the same
 * way, so the chain is DERIVED from `CELL_ORDER` instead.
 *
 * `medicine` is excluded because the chain ends by returning to the search
 * box, which is that cell by another name. `repeats` stays conditional on
 * the script being able to have any.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const FILE = join(ROOT, "frontend/src/pages/Dispense.tsx");

const PLANTS = {
  secondlist: [
    "    return CELL_ORDER.filter(\n" +
    "      (col) => col !== \"medicine\"\n" +
    "        && (col !== \"repeats\" || maxRepeatsFor(it) > 0));",
    "    const chain = [\"qty\", \"sig\"];\n" +
    "    if (maxRepeatsFor(it) > 0) chain.push(\"repeats\");\n" +
    "    chain.push(\"days\");\n" +
    "    return chain as CellCol[];",
  ],
  dropmoney: [
    "const CELL_ORDER = [\"medicine\", \"qty\", \"sig\", \"repeats\", " +
    "\"days\", \"money\"] as const;",
    "const CELL_ORDER = [\"medicine\", \"qty\", \"sig\", \"repeats\", " +
    "\"days\"] as const;",
  ],
};

function chainOf(src) {
  // The two declarations, read out of the source as written.
  const order = src.match(/const CELL_ORDER = \[([^\]]*)\]/);
  if (!order) return { order: null, chain: null };
  const cells = [...order[1].matchAll(/"([a-z]+)"/g)].map((m) => m[1]);

  const at = src.indexOf("function captureChain(");
  if (at < 0) return { order: cells, chain: null };
  const body = src.slice(at, src.indexOf("\n  }\n", at));

  // Derived from CELL_ORDER, or a list of its own?
  if (/return CELL_ORDER\s*\n?\s*\.filter|return CELL_ORDER\.filter/.test(body)) {
    // A CONDITIONAL EXCLUSION IS NOT AN EXCLUSION. `repeats` is written
    // `col !== "repeats" || maxRepeatsFor(it) > 0` - it is in the chain
    // whenever the script can have repeats at all. Only a test with no
    // `||` after it drops a cell outright, which is `medicine`.
    // WHAT COMES IMMEDIATELY AFTER THE TEST, not the rest of the line.
    // `col !== "repeats" || maxRepeatsFor(...)` keeps the cell whenever
    // the script can have repeats; `col !== "medicine" && (...)` drops it
    // outright. The difference is the very next operator, so that is all
    // this reads - a wider match swallows the next term's `||` and calls
    // every exclusion conditional.
    const drops = [...body.matchAll(/col !== "([a-z]+)"\s*(\|\||&&|\))/g)]
      .filter((m) => m[2] !== "||")
      .map((m) => m[1]);
    return { order: cells, chain: cells.filter((c) => !drops.includes(c)),
             derived: true };
  }
  const listed = [...body.matchAll(/"([a-z]+)"/g)].map((m) => m[1]);
  return { order: cells, chain: [...new Set(listed)], derived: false };
}

function checks() {
  const wrong = [];
  const say = (ok, what) => {
    console.log((ok ? "  OK   " : "   X   ") + what);
    if (!ok) wrong.push(what);
  };

  const src = readFileSync(FILE, "utf8");
  const { order, chain, derived } = chainOf(src);

  say(Array.isArray(order) && order.includes("money"),
      `the row's cell order still has a price cell (${order?.join(", ")})`);
  say(derived === true,
      "Enter's chain is derived from the cell order, not written out a "
      + "second time where a new column can be forgotten");

  const missed = (order || []).filter(
    (c) => c !== "medicine" && !(chain || []).includes(c));
  say(missed.length === 0,
      `every cell Tab reaches, Enter reaches too (skipped: ${
        missed.join(", ") || "none"})`);
  say((chain || []).includes("money"),
      "including the price override, which was the one reported");
  say(!(chain || []).includes("medicine"),
      "and the chain does not walk into the medicine cell, because it "
      + "ends by returning to the search box");

  return wrong;
}

function plant(which) {
  const [before, after] = PLANTS[which] || [];
  if (!before) { console.log(`PLANT NOT KNOWN: ${which}`); return 1; }
  const raw = readFileSync(FILE);
  const flat = raw.toString("utf8").replace(/\r\n/g, "\n");
  if (!flat.includes(before)) {
    console.log(`PLANT NOT APPLIED - what "${which}" plants against has moved`);
    return 1;
  }
  writeFileSync(FILE, flat.replace(before, after));
  let out = "", code = 0;
  try {
    out = execFileSync(process.execPath, [fileURLToPath(import.meta.url)],
                       { encoding: "utf8" });
  } catch (ran) { out = ran.stdout || ""; code = ran.status || 1; }
  finally { writeFileSync(FILE, raw); }
  if (code === 0) {
    console.log(`PLANT NOT CAUGHT - "${which}" changed nothing this measures`);
    return 1;
  }
  const said = out.split("\n").filter((l) => l.startsWith("   X"));
  console.log(`plant "${which}" caught:`);
  console.log("  " + (said[0] || "").trim());
  return 0;
}

const at = process.argv.indexOf("--plant");
if (at >= 0) {
  process.exit(plant(process.argv[at + 1]));
} else {
  const wrong = checks();
  if (wrong.length) {
    console.log(`\nFAIL Enter skips a cell Tab can reach (${wrong.length} wrong)`);
    process.exit(1);
  }
  console.log("\nok   Enter walks every cell of a line, the price included");
}
