/**
 * A record page lets you correct what it is showing you.
 *
 * THE COST THIS IS ABOUT
 *
 * To fix a patient's telephone number: back to the list, search for them
 * again, click Edit, find the field in a form of thirty, save, navigate back
 * to where you already were. Six steps and two page loads to change eleven
 * digits that were on the screen in front of you — and a pharmacy corrects
 * something on nearly every record it opens, because a record page is where
 * somebody reads a number out to the person it belongs to.
 *
 * Every detail page in this product worked that way. The frame they share can
 * take an `edit` on any identifier now, so the fix is per page and small.
 *
 * WHAT THIS CHECKS
 *
 *   The frame still offers it. If `RecordPage` stops rendering `JitValue`,
 *   every page that passes an `edit` goes quietly read-only — the worst kind
 *   of regression, because the code still compiles and still looks right.
 *
 *   A SHRINKING BACKLOG of record pages whose identifiers nobody can change
 *   yet. It is a number rather than an intention, and it must not grow: a new
 *   detail page that ships read-only has to be added here deliberately, which
 *   is the moment somebody asks whether it should be.
 *
 * Run: node qa/a-fact-is-changed-where-it-is-read.mjs [--plant]
 */
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");
const PAGES = join(SRC, "pages");

/**
 * Record pages that cannot yet be corrected in place.
 *
 * Shrinking, not fixed. Each one is a page where somebody reads an identifier
 * out loud and cannot fix it when it turns out to be wrong.
 */
const BACKLOG = new Set([
  // Empty, and that is the point of keeping it: a detail page added tomorrow
  // that ships identifiers nobody can correct has to be written in here on
  // purpose, which is the moment somebody asks whether it should be.
]);

function faults({ plantFrame } = {}) {
  const bad = [];

  // The frame has to still offer it.
  const frame = plantFrame
    ? "// a RecordPage that forgot how to edit"
    : readSource(join(SRC, "components", "RecordPage.tsx"));
  if (!/JitValue/.test(frame)) {
    bad.push("RecordPage no longer renders JitValue, so every page that passes "
      + "an `edit` is silently read-only again. Nothing stops compiling and "
      + "nothing looks wrong, which is why this is checked rather than trusted");
    return bad;
  }
  if (!/edit\?:\s*Editable/.test(frame)) {
    bad.push("the Meta type no longer carries an `edit`, so a page has no way "
      + "to say a fact can be corrected");
  }

  // And the backlog may shrink but not grow.
  const open = [];
  for (const name of readdirSync(PAGES)) {
    if (!name.endsWith(".tsx")) continue;
    const src = readSource(join(PAGES, name));
    if (!/<RecordPage/.test(src)) continue;
    if (!/meta=\{/.test(src)) continue;          // nothing to correct
    if (/\bedit:\s*/.test(src)) continue;        // it can be corrected
    open.push(name);
  }
  const strays = open.filter((n) => !BACKLOG.has(n));
  if (strays.length) {
    bad.push(`${strays.length} record page(s) ship identifiers nobody can `
      + `correct, and are not on the backlog: ${strays.join(", ")}. Either give `
      + `the fact an \`edit\`, or add the page here on purpose`);
  }
  const done = [...BACKLOG].filter((n) => !open.includes(n));
  if (done.length > 0 && !plantFrame) {
    bad.push(`${done.length} page(s) on the backlog can now be corrected in `
      + `place: ${done.join(", ")}. Take them off the list, so the number left `
      + `stays true`);
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const bad = faults({ plantFrame: true });
  const caught = bad.some((b) => /silently read-only/.test(b));
  console.log(caught
    ? "ok  planted fault caught: a frame that stopped rendering the editor, "
      + "which takes every page read-only without breaking a build"
    : "FAIL  a frame with no editor went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log(BACKLOG.size === 0
    ? "ok  the record frame carries its editor, and every record page either "
      + "lets its identifiers be corrected where they are read or says why "
      + "one cannot be"
    : `ok  the record frame carries its editor, and ${BACKLOG.size} page(s) `
      + `remain where an identifier cannot yet be corrected where it is read `
      + `(a number that may shrink and must not grow)`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s)\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
