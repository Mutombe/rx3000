/**
 * Leaving the directions field does not rewrite what was typed in it.
 *
 * THE FAULT THIS EXISTS FOR, AND WHY NOTHING CAUGHT IT.
 *
 * The space bar was reported broken four times and rewritten three times, and
 * every fix was in the right place for the wrong fault. Driving the real
 * component in a browser on 20 November 2026 showed every case typing
 * CORRECTLY - `td` + space took the suggestion, `F` + four spaces + `APPLY`
 * kept all four, free text kept its spaces - and then the field was left:
 *
 *     "F    APPLY"   ->   "AS PRESCRIBED APPLY."
 *
 * `commit` ran `expandLocal` on blur, which did `trim().split(/\s+/)` and
 * joined back with ONE space. Everything typed survived until somebody looked
 * away. Reported as "right now its so restrictive, WTF MAN, how many times do
 * we have to discuss something for you actually do it".
 *
 * NO GUARD COULD SEE IT. `expandLocal` sat in `SigInput.tsx`, which imports
 * React, and a guard cannot bundle a component - the exact wall `spaceApproves`
 * hit, with the exact same answer: the rule moved to `sigSpace.ts`, which
 * imports nothing, and is interrogated here.
 *
 * Run: node qa/a-direction-survives-the-field.mjs [--plant]
 */
import { build } from "esbuild";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..");
const RULE = resolve(ROOT, "frontend/src/sigSpace.ts");

/** The real CareXpress book, the entries this file actually turns on. */
const BOOK = new Map(Object.entries({
  f: "as prescribed",
  tds: "three times a day",
  "1t": "take ONE tablet",
  "2t": "take TWO tablet",
  od: "once a day",
  pc: "after food",
  nocte: "at night",
  an: "ANTIBIOTIC",
  the: "the",
}));

const wrong = [];

async function load() {
  const out = await build({
    entryPoints: [RULE], bundle: true, write: false, format: "esm",
    platform: "neutral",
  });
  const code = out.outputFiles[0].text;
  return import("data:text/javascript;base64,"
    + Buffer.from(code).toString("base64"));
}

function check(said) {
  const { expandLocal } = said;

  // ---- 1. THE GAP IS THE TYPIST'S -----------------------------------
  const wide = expandLocal("f    apply", BOOK);
  if (!wide.includes("    ")) {
    wrong.push(
      `"f    apply" came back "${wide}". Those four spaces are four `
      + `keystrokes somebody made on purpose. Collapsing them is the field `
      + `rewriting itself the moment anybody looks away - which is what was `
      + `reported four times, each time as the space bar being broken.`);
  }
  if (!wide.startsWith("AS PRESCRIBED")) {
    wrong.push(
      `"f" did not expand in "${wide}". Keeping the spacing must not cost `
      + `the book: a code is still a code wherever it sits in the line.`);
  }

  // ---- 2. two spaces mid-direction ----------------------------------
  const mid = expandLocal("1t  tds", BOOK);
  if (!mid.includes("TABLET  THREE")) {
    wrong.push(
      `"1t  tds" came back "${mid}". The double space between two codes is `
      + `still a double space after both have expanded.`);
  }

  // ---- 3. a trailing space survives, and the full stop goes BEFORE it -
  //
  // Mid-sentence, a full stop landing after the trailing space is one
  // appearing beyond the dispenser's caret the moment they tab away.
  const tail = expandLocal("take two ", BOOK);
  if (!tail.endsWith(" ")) {
    wrong.push(
      `"take two " came back "${tail}" - the trailing space was eaten. `
      + `Somebody mid-sentence who tabs out and back finds their caret `
      + `moved.`);
  }
  if (tail.trimEnd().slice(-1) !== ".") {
    wrong.push(`"${tail}" has no full stop after its last word.`);
  }

  // ---- 4. plain English, untouched but for the house capitals -------
  const plain = expandLocal("spray  across   the spine", BOOK);
  if (plain !== "SPRAY  ACROSS   THE SPINE.") {
    wrong.push(
      `"spray  across   the spine" came back "${plain}". Ordinary English is `
      + `a valid direction: it passes through as typed but for the capitals `
      + `and the full stop, and its spacing is the typist's.`);
  }

  // ---- 5. the plural still reaches across a wide gap ----------------
  const many = expandLocal("2    tablet", BOOK);
  if (!many.includes("TABLETS")) {
    wrong.push(
      `"2    tablet" came back "${many}" - singular. The word before `
      + `"tablet" is "2", not the gap: splitting on a single space leaves `
      + `empty strings between the halves of a wide gap, and they read as `
      + `the preceding word, which switches the plural off.`);
  }

  // ---- 6. AND IT IS STILL CAPITALS, which is the other half of the ask
  const shout = expandLocal("1t od pc", BOOK);
  if (shout !== shout.toUpperCase()) {
    wrong.push(
      `"${shout}" is not in capitals. "all directions should be in `
      + `CAPS(CAPITAL LETTERS)" - it reads at arm's length, in a kitchen, `
      + `by somebody who may not have their glasses.`);
  }
}

async function plant() {
  const was = readFileSync(RULE, "utf8");
  const good = "const parts = text.split(/(\\s+)/);";
  if (!was.includes(good)) {
    console.log("PLANT CANNOT BE SET - the line it edits has moved:");
    console.log("  " + good);
    return 1;
  }
  writeFileSync(RULE, was.replace(
    good, "const parts = text.trim().split(/(\\s+)/);"));
  try {
    const said = await load();
    check(said);
    if (!wrong.length) {
      console.log("PLANT NOT CAUGHT - the spacing was trimmed again and this "
                  + "guard passed.");
      return 1;
    }
    console.log("plant caught:");
    console.log("  " + wrong[0].slice(0, 170));
    return 0;
  } finally {
    writeFileSync(RULE, was);
  }
}

if (process.argv.includes("--plant")) {
  process.exit(await plant());
}
check(await load());
if (wrong.length) {
  console.log(`\nFAIL  ${wrong.length} thing(s) the field does not keep\n`);
  for (const w of wrong) console.log("  " + w);
  console.log();
  process.exit(1);
}
console.log("ok   the spacing somebody typed is the spacing that prints, and "
            + "the book still expands inside it");
