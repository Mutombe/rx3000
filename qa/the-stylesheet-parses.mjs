/**
 * The stylesheet is a stylesheet. Checked in a second, not in a deploy.
 *
 * WHY THIS EXISTS
 *
 * I pasted an explanation into styles.css at a point where the comment above
 * it had already closed with a star-slash, so eleven lines of English went in
 * as CSS. postcss refused the file and the site's build failed:
 *
 *     styles.css:11420  Unknown word FOURTH
 *
 * Nothing in this repository caught it. `tsc` does not read the stylesheet.
 * qa/dead-classes.py reads class NAMES out of it with a regex and never parses
 * a declaration, so it passed on a file no browser could use. The first thing
 * to find out was the deploy.
 *
 * It was worse than a failed build. A browser does not refuse a broken
 * stylesheet: it drops what it cannot parse and renders the rest. So in
 * development the page still came up, with ONE RULE MISSING — the rule that
 * sized the dispensing lane — and the screen simply looked wrong in a way that
 * had been reported twice and answered twice by reading the source, which is
 * exactly what reading the source cannot tell you.
 *
 * WHAT IT CHECKS
 *
 * That postcss can parse every stylesheet in the frontend, which is the same
 * parser the build uses, so a pass here is a build that will not fail on CSS.
 * It takes about a second against a minute for `vite build`.
 *
 * Run: node qa/the-stylesheet-parses.mjs [--plant]
 */
import { readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");

//: The build's own parser, so a pass here means the build passes.
const postcss = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "postcss", "lib",
                     "postcss.mjs")).href);

function sheets(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const at = join(dir, name);
    if (statSync(at).isDirectory()) out.push(...sheets(at));
    else if (name.endsWith(".css")) out.push(at);
  }
  return out;
}

async function check(overrides = {}) {
  const bad = [];
  for (const file of sheets(SRC)) {
    const text = overrides[file] ?? readSource(file);
    try {
      // `parse` throws on the first thing it cannot read, which is what the
      // build does and is the only answer that matters.
      (postcss.default ?? postcss).parse(text, { from: file });
    } catch (e) {
      const where = e.line ? `:${e.line}:${e.column}` : "";
      bad.push(`${relative(ROOT, file)}${where}  ${e.reason ?? e.message}\n`
               + `      A browser does not refuse a stylesheet it cannot `
               + `parse. It drops what it cannot read and renders the rest, so `
               + `this shows up as one rule mysteriously not applying.`);
    }
  }
  return bad;
}

const planting = process.argv.includes("--plant");
const target = join(SRC, "styles.css");

if (planting) {
  // The mistake exactly: prose where a DECLARATION belongs.
  //
  // It has to go INSIDE a block. At the top level postcss reads anything up
  // to the next brace as a selector, however little it looks like one, so
  // prose dropped between two rules parses without complaint. The first
  // attempt at this plant did that and caught nothing, which would have left
  // a guard that passes on exactly the file that broke the build.
  const text = readSource(target);
  const at = text.indexOf("\n.disp-dense {");
  if (at === -1) {
    console.log("FAIL  could not plant: no anchor to break in styles.css");
    process.exit(1);
  }
  const open = text.indexOf("{", at) + 1;
  const broken = text.slice(0, open)
    + "\n     THE FOURTH COLUMN ONLY EXISTS WHEN THE FOURTH FIELD DOES." + "\n"
    + text.slice(open);
  const bad = await check({ [target]: broken });
  if (!bad.length) {
    console.log("FAIL  English went into the stylesheet and this said nothing");
    process.exit(1);
  }
  console.log(`ok  planted fault caught: ${bad[0].split("\n")[0]}`);
  process.exit(0);
}

const bad = await check();
if (!bad.length) {
  console.log(`ok  all ${sheets(SRC).length} stylesheet(s) parse with the `
              + `build's own parser`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} stylesheet(s) the build will refuse\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
