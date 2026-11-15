/**
 * A script total somebody types is true, to the penny, on the lines.
 *
 * WHAT WENT WRONG BEFORE THIS EXISTED
 *
 * The figures along the foot of the script table were read-only, and the
 * pharmacy asked for the Gross to be typed into: a round figure for a
 * regular, a total matched to what somebody has in their hand. The dangerous
 * way to grant that is to store the typed figure as the script's total. A
 * script is its LINES - the till charges per line, the claim is built per
 * line, the margin is read per line - so a stored total is a second opinion
 * about the same money, and the first screen to add the lines up instead
 * quietly disagrees with the figure the patient was quoted.
 *
 * So the typed figure is spread back over the lines, and the only thing that
 * matters about the spreading is that it is EXACT. A script that says 15.00
 * and adds up to 14.99 is worse than one nobody touched: the patient is
 * quoted one figure and charged another, and the penny reaches a cash-up as a
 * variance nobody can explain. A proportional share of a total almost never
 * lands on a round figure, so the remainder is real and has to land
 * somewhere deliberately.
 *
 * WHAT THIS MEASURES
 *
 * `spreadOverLines` itself, compiled out of the front end and run - not a
 * copy of its arithmetic written here, which would only prove that two
 * copies agree. For a few hundred shapes of script: the lines add up to the
 * typed figure exactly, no line is made negative, every line keeps its
 * quantity, and a question it cannot answer is refused rather than guessed.
 *
 * Run:   node qa/a-total-is-made-of-its-lines.mjs [--plant]
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src", "spreadTotal.ts");
const PLANT = process.argv.includes("--plant");

const out = join(HERE, ".spread");
mkdirSync(out, { recursive: true });
const built = join(out, "spreadTotal.mjs");

let source = readFileSync(SRC, "utf8");
if (PLANT) {
  // THE PLANT: the typed figure never reaches the lines.
  //
  // It was the rounding step first, and that plant was not caught - because
  // with prices held to four decimal places the remainder is under half a
  // penny on every shape of script this drives, so the branch is defensive
  // rather than load-bearing and removing it changes nothing. Saying so is
  // the point of a plant: it is the test of the test.
  //
  // What IS load-bearing is the proportion. A scale of 1 leaves every line
  // exactly as it was, which on screen looks like a total that was accepted
  // and quietly was not, with the patient charged the old figure.
  const was = source;
  source = source.replace(
    "  const scale = target / now;", "  const scale = 1;");
  if (source === was) {
    console.log("FAIL  the plant found nothing to break: the rounding step "
      + "has been rewritten, so this guard no longer describes the code");
    process.exit(1);
  }
}
const planted = join(out, "spreadTotal.ts");
writeFileSync(planted, source);

// Compiled with the front end's own esbuild, through its library rather than
// its command: a `.cmd` shim cannot be spawned directly on Windows, and a
// guard that cannot run the real function is a guard that checks a
// transcription of it.
const esbuild = await import(pathToFileURL(
  join(ROOT, "frontend", "node_modules", "esbuild", "lib", "main.js")).href);
const compiled = await esbuild.transform(source, {
  loader: "ts", format: "esm",
});
writeFileSync(built, compiled.code);
const { spreadOverLines, linesComeTo } = await import(
  pathToFileURL(built).href + `?v=${Date.now()}`);

const faults = [];
const money = (n) => `$${n.toFixed(2)}`;

/** A spread that has to be exact, and everything else that must stay true. */
function check(lines, target, what) {
  const next = spreadOverLines(lines, target);
  if (!next) {
    faults.push(`${what}: refused to spread ${money(target)} over `
      + `${lines.length} line(s) that do carry a price`);
    return;
  }
  const came = linesComeTo(next);
  if (Math.abs(came - target) >= 0.005) {
    faults.push(`${what}: typed ${money(target)} and the lines come to `
      + `${money(came)}. The patient is quoted one figure and charged `
      + `another, and the difference reaches a cash-up as a variance nobody `
      + `can explain`);
  }
  // AND IT IS PROPORTIONAL. Two lines that were 2:1 before are 2:1 after:
  // spreading a total may not decide that one medicine should carry more of a
  // discount than another, which is a pricing decision nobody made.
  const before = lines.map((l) => (Number(l.each) || 0) * Math.max(1, l.quantity || 1));
  const after = next.map((l) => l.each * l.quantity);
  const total = before.reduce((a, b) => a + b, 0);
  if (total > 0.005 && target > 0.005) {
    next.forEach((_, i) => {
      const want = (before[i] / total) * target;
      // A penny of slack, which is where the remainder lands.
      if (Math.abs(after[i] - want) > 0.011) {
        faults.push(`${what}: line ${i + 1} should carry ${money(want)} of `
          + `${money(target)} to stay in proportion and carries `
          + `${money(after[i])}. The typed figure did not reach the lines in `
          + `proportion, so one medicine is discounted more than another and `
          + `nobody chose that`);
      }
    });
  }
  next.forEach((l, i) => {
    if (l.each < 0) {
      faults.push(`${what}: line ${i + 1} was given a negative price `
        + `(${l.each}), which is a refund wearing a price's clothes`);
    }
    if (l.quantity !== Math.max(1, Math.floor(lines[i].quantity) || 1)) {
      faults.push(`${what}: line ${i + 1} came back with quantity `
        + `${l.quantity} instead of ${lines[i].quantity}. Spreading a total `
        + `may change what a line charges and never how much was dispensed`);
    }
  });
}

// THE REAL SHAPES. A single cheap line, the $0.19 script the pharmacy was
// looking at when they asked for this, a long multi-line script, awkward
// quantities, and a total that divides into nothing round.
check([{ each: 0.19, quantity: 1 }], 0.15, "one line down to 15c");
check([{ each: 0.11, quantity: 1 }, { each: 0.08, quantity: 1 }], 0.19,
      "two pennies to the figure they already make");
check([{ each: 2.5, quantity: 3 }, { each: 1.25, quantity: 7 }], 20,
      "two lines to a round twenty");
check([{ each: 1 / 3, quantity: 3 }], 10, "a third, times three, to ten");
check([{ each: 12.34, quantity: 1 }], 0, "a line down to nothing");

for (let n = 1; n <= 9; n += 1) {
  const lines = [];
  for (let i = 0; i < n; i += 1) {
    lines.push({ each: 0.07 + i * 1.379, quantity: 1 + (i % 4) });
  }
  // Targets chosen to be awkward: thirds, sevenths and a penny over.
  for (const target of [0.01, 1, 9.99, 10 / 3, 100 / 7, 1234.56]) {
    check(lines, target, `${n} line(s) to ${money(target)}`);
  }
}

// AND THE QUESTIONS IT MUST NOT ANSWER. A guess here is this software
// deciding what a medicine costs.
const refusals = [
  [[], 10, "no lines at all"],
  [[{ each: 0, quantity: 2 }], 10, "lines with no price to be proportional to"],
  [[{ each: 1, quantity: 1 }], -5, "a negative total"],
  [[{ each: 1, quantity: 1 }], Number.NaN, "a total that is not a number"],
];
for (const [lines, target, what] of refusals) {
  if (spreadOverLines(lines, target) !== null) {
    faults.push(`${what}: answered instead of refusing, so the figures were `
      + `invented rather than worked out`);
  }
}

if (PLANT) {
  const caught = faults.some(
    (f) => /the lines come to|did not reach the lines in/.test(f));
  console.log(caught
    ? `ok  planted fault caught: ${faults[0]}`
    : "FAIL  the lines added up to a penny short of the figure somebody was "
      + "quoted and nothing noticed");
  process.exit(caught ? 0 : 1);
}
if (!faults.length) {
  console.log("ok  a typed total is true on the lines: 59 script shapes, "
    + "exact to the penny, nothing negative, no quantity moved, and four "
    + "questions refused rather than guessed.");
  process.exit(0);
}
console.log(`\nFAIL  ${faults.length} fault(s) in spreading a typed total\n`);
for (const f of faults.slice(0, 12)) console.log("  " + f);
process.exit(1);
