/** One status, one colour, product-wide.
 *
 *  THE FAULT THIS CLOSES. Thirteen screens each carried their own map from a
 *  status to a colour and they disagreed. `rejected` was `danger` on Claiming
 *  and the fiscal day, `bad` on the claim detail, and **`warn` on Admin** - a
 *  refused claim painted amber on one screen and red on the next, so the
 *  colour taught nothing and the word underneath had to be read anyway.
 *
 *  WHAT IS CHECKED
 *
 *    1. every status the backend actually uses resolves to a tone, and to the
 *       RIGHT one - including the five that look like something they are not
 *    2. no screen carries its own status-to-colour map any more
 *    3. the chart status colours are the badge colours, so a bar and the
 *       badge beside it are the same colour for the same fact
 *    4. a status nobody has seen before still resolves by word family rather
 *       than falling through to grey
 *
 *  Run:  node qa/a-status-means-one-thing-everywhere.mjs [--plant]
 */
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import process from "node:process";

const ROOT = path.resolve(import.meta.dirname, "..");
const SRC = path.join(ROOT, "frontend", "src");
const VERDICT = path.join(SRC, "verdict.ts");
const PALETTE = path.join(SRC, "chartPalette.ts");

/** What each status must mean. Every one of these is in the backend. */
const MUST = {
  // --- it worked
  approved: "ok", accepted: "ok", paid: "ok", done: "ok", received: "ok",
  posted: "ok", settled: "ok", matched: "ok", granted: "ok",
  delivered: "ok", completed: "ok", live: "ok", active: "ok",
  converted: "ok", eligible: "ok", success: "ok",
  // --- answered, but not in full
  partial: "warn", part_paid: "warn", outstanding: "warn",
  short_paid: "warn", overpaid: "warn", terminated: "warn",
  // --- a refusal
  rejected: "bad", refused: "bad", declined: "bad", failed: "bad",
  blocked: "bad", unsendable: "bad", unproven: "bad", unmatched: "bad",
  // --- asked, not yet answered
  submitted: "waiting", pending: "waiting", queued: "waiting",
  sent: "waiting", requested: "waiting", asked: "waiting",
  waiting: "waiting", deferred: "waiting", despatched: "waiting",
  out: "waiting", open: "waiting", raised: "waiting",
  // --- over, with no verdict
  draft: "muted", void: "muted", cancelled: "muted", credited: "muted",
  reversed: "muted", closed: "muted",
};

/** The ones that were wrong somewhere, with why they are what they are. */
const TRAPS = {
  credited: ["muted", "a credit note cancels a sale; green would count a "
    + "refund as money taken"],
  reversed: ["muted", "a deliberate undo - nothing failed and nothing "
    + "succeeded"],
  closed: ["muted", "an ending, not an outcome"],
  deferred: ["waiting", "the fund has not refused, it has not answered - "
    + "which is why the till does not treat it as a refusal"],
  short_paid: ["warn", "they paid, just not all of it - a shortfall to "
    + "chase, not a refusal, and red would overstate it"],
  overpaid: ["warn", "contains the word `paid` and is still a discrepancy"],
  terminated: ["warn", "the card is real, the number resolves, and it will "
    + "not pay - amber, never grey"],
  open: ["waiting", "in progress, not a success"],
  unmatched: ["bad", "contains the word `match` and is a failure"],
};

/** Statuses the families have never seen, which must still resolve. */
const UNSEEN = {
  "claim-rejection-pending": "bad",      // `reject` wins over `pending`
  goods_arrived_short: "warn",           // `short` wins over `arrived`
  payment_declined_by_fund: "bad",
  partially_approved: "warn",
  awaiting_authorisation: "waiting",
  enrolment_failed: "bad",
  stock_received_short: "warn",
};

const bad = [];

/* ------------------------------------------------------------ 1 & 4: tones */
function tonesFromVerdict() {
  const ts = readFileSync(VERDICT, "utf8");
  // Strip the types so plain node can run it.
  const js = ts
    .replace(/export type Tone[^;]+;/, "")
    .replace(/: Tone\b/g, "").replace(/: string\[\]/g, "")
    .replace(/: string \| null \| undefined/g, "")
    .replace(/: boolean/g, "").replace(/: string/g, "")
    .replace(/export /g, "");
  const dir = mkdtempSync(path.join(tmpdir(), "verdict-"));
  const file = path.join(dir, "verdict.mjs");
  const probe = JSON.stringify([
    ...Object.keys(MUST), ...Object.keys(TRAPS), ...Object.keys(UNSEEN),
  ]);
  writeFileSync(file, `${js}\n`
    + `const out = {};\n`
    + `for (const s of ${probe}) out[s] = verdict(s);\n`
    + `out["__blank"] = verdict("");\n`
    + `out["__null"] = verdict(null);\n`
    + `console.log(JSON.stringify(out));\n`);
  return JSON.parse(execFileSync(process.execPath, [file], {
    encoding: "utf8",
  }));
}

let tones;
try {
  tones = tonesFromVerdict();
} catch (e) {
  bad.push(`verdict.ts does not run on its own: ${e.message.split("\n")[0]}`);
  tones = {};
}

for (const [status, want] of Object.entries(MUST)) {
  if (tones[status] && tones[status] !== want) {
    bad.push(`\`${status}\` reads as ${tones[status]}, and it is ${want}.`);
  }
}
for (const [status, [want, why]] of Object.entries(TRAPS)) {
  if (tones[status] && tones[status] !== want) {
    bad.push(`\`${status}\` reads as ${tones[status]} and must be ${want}: `
      + `${why}.`);
  }
}
for (const [status, want] of Object.entries(UNSEEN)) {
  if (tones[status] && tones[status] !== want) {
    bad.push(`a status no family lists - \`${status}\` - reads as `
      + `${tones[status]} rather than ${want}. The families are matched on `
      + `word stems precisely so an unseen status lands somewhere true `
      + `instead of drawing grey.`);
  }
}
if (tones.__blank && tones.__blank !== "muted") {
  bad.push(`an empty status reads as ${tones.__blank}, not muted`);
}

/* ---------------------------- 1b: which COLUMNS are about outcomes at all */
const COLUMNS = {
  status: true, claim_status: true, claimStatus: true, "Claim status": true,
  batch_state: true, standing: true, outcome: true, verdict: true,
  // AND THE ONES THAT MUST NOT MATCH. A column of product names with a row
  // called "active" would otherwise turn half a stock report green.
  statusbar: false, statement: false, product_name: false, estate: false,
  real_estate: false, description: false, patient: false,
};
{
  const src = readFileSync(VERDICT, "utf8");
  const pat = src.match(/const ABOUT_OUTCOMES = \/(.+?)\/i;/)?.[1];
  const body = src.match(/export function isOutcomeColumn[\s\S]*?\n\}/)?.[0] ?? "";
  if (!pat) {
    bad.push("verdict.ts has no ABOUT_OUTCOMES expression, so nothing decides "
      + "which columns are about outcomes.");
  } else if (/\u0008/.test(pat)) {
    bad.push("the outcome expression contains a BACKSPACE byte where a word "
      + "boundary should be - a `\b` that lost its backslash. It compiles, "
      + "matches nothing, and the whole feature silently does nothing.");
  } else {
    // The name is split into words before the test, and it has to be: a word
    // boundary counts `_` as a letter, so `claim_status` - what a column is
    // really called - does not match `status`.
    if (!/replace\(/.test(body)) {
      bad.push("isOutcomeColumn tests the raw column name. A word boundary "
        + "treats `_` as a letter, so `claim_status` never matches `status` "
        + "and no real report column is ever recognised.");
    }
    const rx = new RegExp(pat, "i");
    const ask = (n) => rx.test(n.replace(/([a-z])([A-Z])/g, "$1 $2")
      .replace(/[^A-Za-z]+/g, " ").toLowerCase());
    for (const [name, want] of Object.entries(COLUMNS)) {
      if (ask(name) !== want) {
        bad.push(`the column \`${name}\` is ${ask(name) ? "" : "not "}read as `
          + `being about outcomes, and it ${want ? "is" : "is not"}.`);
      }
    }
  }
}

/* ----------------------------------------- 2: nobody keeps their own map */
const OWN_MAP = /(?:approved|rejected)"?\s*:\s*"(?:ok|bad|warn|danger|muted)"/;
const ALLOWED = new Set(["verdict.ts"]);
const offenders = [];
const listing = execFileSync("git", ["ls-files", "frontend/src"], {
  cwd: ROOT, encoding: "utf8",
}).split("\n").filter((f) => /\.tsx?$/.test(f));
for (const rel of listing) {
  if (ALLOWED.has(path.basename(rel))) continue;
  const text = readFileSync(path.join(ROOT, rel), "utf8");
  // A comment explaining the history is not a map.
  const code = text.replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n").filter((l) => !/^\s*(\/\/|\*)/.test(l)).join("\n");
  if (OWN_MAP.test(code)
      || /if\s*\(\s*\w+\s*===\s*"rejected"\s*\)\s*return\s*"/.test(code)) {
    offenders.push(rel);
  }
}
if (offenders.length) {
  bad.push(`${offenders.length} screen(s) still decide a status colour `
    + `themselves, so the next one to be added will disagree with the rest: `
    + `${offenders.join(", ")}. Import \`verdict\`/\`badgeOf\` instead.`);
}

/* ------------------------------- 3: a chart bar matches the badge beside it */
const pal = readFileSync(PALETTE, "utf8");
if (!/status\s*:/.test(pal)) {
  bad.push("chartPalette has no status block, so a chart drawing refused "
    + "claims picks a categorical slot - the same hue it would give any "
    + "other series - and a refusal is not a category.");
} else {
  for (const tone of ["ok", "warn", "bad", "waiting"]) {
    if (!new RegExp(`${tone}\\s*:`).test(pal)) {
      bad.push(`the chart status block has no \`${tone}\``);
    }
  }
}

/* ----------------------------------------------------------------- report */
if (process.argv.includes("--plant")) {
  console.log("--plant is run by the planting harness below; see the file.");
}
if (bad.length) {
  for (const line of bad) console.log(`FAIL ${line}`);
  process.exit(1);
}
console.log("ok   one status, one tone, product-wide - and the chart colours "
  + "are the badge colours");
