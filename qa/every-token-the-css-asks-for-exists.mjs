/** Every custom property the stylesheet reads has somewhere been written.
 *
 *  WHY THIS IS WORTH A GUARD
 *
 *  `var(--r2)` where nothing defines `--r2` is not an error. The declaration is
 *  simply dropped, the box gets its initial value, and the page renders — a
 *  little squarer, a little flatter, with nothing anywhere to say so. It is the
 *  same silent shape as a <button> with no `color`, which rendered a medicine's
 *  name in near black on a dark dialog and was only ever going to be found by
 *  somebody looking at the screen.
 *
 *  Two were found the day this was written: `--r2` in the mixture dialog, which
 *  had been giving that box no radius since it was written, and `--r1`, added
 *  the same morning. The real tokens are `--radius` and `--radius-sm`. Nothing
 *  failed, nothing logged, and the only symptom was a corner.
 *
 *  WHAT COUNTS AS DEFINED
 *
 *  Anywhere in the sheet, under any selector or media query. This deliberately
 *  does not try to work out whether a token is in scope at the point it is
 *  read: that needs the cascade, and the bug worth catching is the one where it
 *  is not defined at all. A fallback — `var(--x, 8px)` — is a deliberate
 *  default and is left alone.
 *
 *  Run: node qa/every-token-the-css-asks-for-exists.mjs [--plant]
 */
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "frontend", "src");
const plant = process.argv.includes("--plant");

const sheets = readdirSync(root).filter((f) => f.endsWith(".css"));
const defined = new Set();
const asked = new Map();   // token -> the sheet and line that reads it

for (const file of sheets) {
  let text = readFileSync(join(root, file), "utf8");
  if (plant && file === sheets[0]) {
    // THE FAULT AS IT WAS: a token nobody ever defines, read as though it were
    // part of the scale.
    text += "\n.planted-fault { border-radius: var(--r2); }\n";
  }
  text.split("\n").forEach((line, n) => {
    // Written: `--name:` at the start of a declaration.
    for (const m of line.matchAll(/(--[a-z0-9-]+)\s*:/gi)) defined.add(m[1]);
    // Read: `var(--name)` with no fallback. A fallback is a deliberate default.
    for (const m of line.matchAll(/var\(\s*(--[a-z0-9-]+)\s*\)/gi)) {
      if (!asked.has(m[1])) asked.set(m[1], `${file}:${n + 1}`);
    }
  });
}

const missing = [...asked].filter(([token]) => !defined.has(token));

if (plant) {
  if (missing.length) {
    console.log("ok  planted fault caught: a custom property is read and never "
      + "defined, which CSS drops in silence");
    process.exit(0);
  }
  console.log("FAIL  an undefined custom property went unreported");
  process.exit(1);
}

if (!missing.length) {
  console.log(`ok  all ${asked.size} custom properties the stylesheets read `
    + `are defined somewhere in them`);
  process.exit(0);
}

console.log(`\nFAIL  ${missing.length} custom propert`
  + `${missing.length === 1 ? "y is" : "ies are"} read and never defined\n`);
for (const [token, where] of missing) {
  console.log(`  ${token}`);
  console.log(`    read at ${where}, defined nowhere. CSS drops the whole `
    + `declaration without a word, so the rule simply does not apply.`);
}
process.exit(1);
