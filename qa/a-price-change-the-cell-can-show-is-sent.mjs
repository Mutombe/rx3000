/**
 * A price change big enough to see on the cell reaches the server.
 *
 * THE BUG. `setLinePrice` refused to send anything where the PER-UNIT price
 * had moved less than half a cent — and the counter does not type a unit
 * price, they type what the line comes to. On a 30-tablet line half a cent
 * a unit is FIFTEEN CENTS on the line, so every change smaller than that
 * was dropped on the floor. Silently: the function returns false, the cell
 * closes, the old figure comes back and nothing is said.
 *
 * $2.88 typed up to $3.00 vanished. So did $2.91 to $3.00. Both were
 * reported as "the system will not let us change the price", from every
 * branch, and both looked like a permissions fault for a day.
 *
 * The cell shows two decimals of the LINE. Anything it can display a
 * difference in has to be sent; anything it cannot is the no-op the guard
 * is for.
 */
import fs from "node:fs";
import path from "node:path";
import url from "node:url";

const HERE = path.dirname(url.fileURLToPath(import.meta.url));
const FILE = path.join(HERE, "..", "frontend", "src", "pages", "Dispense.tsx");
const PLANT = process.argv.includes("--plant");

/** The guard, lifted out of the source so the test runs the real rule. */
function readRule(source) {
  // The line that decides whether a typed price is worth sending.
  const m = source.match(
    /if \(Math\.abs\(each - before\)([^)]*)\) return false;/);
  if (!m) return null;
  return m[0];
}

function wouldSend(rule, { lineWas, lineNow, qty }) {
  const each = lineNow / qty;
  const before = lineWas / qty;
  const it = { quantity: qty };
  const perLine = Math.max(1, it.quantity || 1);
  // eslint-disable-next-line no-new-func
  const drops = new Function("each", "before", "perLine",
    `return ${rule.replace(/^if \(/, "").replace(/\) return false;$/, "")};`
  )(each, before, perLine);
  return !drops;
}

const CASES = [
  { name: "doxycycline $2.88 -> $3.00, 30 tablets",
    lineWas: 2.88, lineNow: 3.00, qty: 30, send: true },
  { name: "nifedipine $2.91 -> $3.00, 30 tablets",
    lineWas: 2.91, lineNow: 3.00, qty: 30, send: true },
  { name: "a penny on a 100-pack",
    lineWas: 9.69, lineNow: 9.70, qty: 100, send: true },
  { name: "one item, no change at all",
    lineWas: 10.00, lineNow: 10.00, qty: 1, send: false },
  { name: "a 30-line typed back to itself",
    lineWas: 2.88, lineNow: 2.88, qty: 30, send: false },
];

let source = fs.readFileSync(FILE, "utf8");
if (PLANT) {
  source = source.replace(
    "if (Math.abs(each - before) * perLine < 0.005) return false;",
    "if (Math.abs(each - before) < 0.005) return false;");
}

const rule = readRule(source);
if (!rule) {
  console.log("  CANNOT FIND THE GUARD in setLinePrice. If it moved, this "
            + "test is not checking anything — point it at the new one.");
  process.exit(PLANT ? 1 : 1);
}
console.log(`  the rule in force: ${rule.trim()}\n`);

const wrong = [];
for (const c of CASES) {
  const sent = wouldSend(rule, c);
  const ok = sent === c.send;
  if (!ok) wrong.push(c);
  console.log(`    ${ok ? "ok  " : "WRONG"}  ${c.name.padEnd(42)} `
            + `${sent ? "sent" : "discarded"} (wanted ${c.send ? "sent" : "discarded"})`);
}

if (PLANT) {
  if (wrong.length) {
    console.log(`\n  plant caught: the per-unit tolerance threw away `
              + `${wrong.length} change(s) the cell can plainly show.`);
    process.exit(0);
  }
  console.log("\n  PLANT NOT CAUGHT.");
  process.exit(1);
}
if (wrong.length) {
  console.log(`\n  ${wrong.length} CASE(S) WRONG. A price the counter can see `
            + `change must reach the server, and one it cannot must not ask `
            + `for a code.`);
  process.exit(1);
}
console.log("\n  ok: every change the cell can show is sent, and no-ops are not");
