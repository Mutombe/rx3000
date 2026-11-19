/**
 * Four ways the dispensary console fought the person using it.
 *
 * All four were reported from the counter on 19 November 2026, under the
 * heading "here are useful nudges for PRODUCTIVITY". They are unrelated bugs
 * with one shape: the screen knew something and the dispenser had to tell it
 * again, or the screen decided something the dispenser had not asked for.
 *
 * 1. A CORRECTED SHELF FIGURE DID NOT RE-ASK THE STOCK QUESTION.
 *
 *    "Sometimes when we overide the stock in the dispensary console table,
 *    and go to the 'PAY & DISPENSE', that modal usually is saying that so and
 *    so medicine does not have enough stock to fullfil the dispensing, and
 *    yet we'd have already overidden the stock in the table"
 *
 *    `stockKey` - the effect key behind `/api/dispensing/stock-check` - was
 *    the product ids and the quantities. Correcting the stock changes
 *    neither, so the key did not move, the check never re-ran, and Finish
 *    went on refusing a line whose stock had just been fixed, with the table
 *    beside it showing the new figure.
 *
 * 2. THE DIRECTIONS FIELD REWROTE WORDS WHILE THEY WERE BEING TYPED.
 *
 *    "it should be flexible enought to let them put a space and type whats no
 *    in the codes, OKAY ?"
 *
 *    `SigInput` expanded a word the instant it was a complete code with
 *    nothing longer beginning with it - mid-keystroke, on `onChange`. A word
 *    the book has never heard of whose first letters happen to spell a code
 *    was rewritten underneath the typist. It also swallowed a space.
 *
 * 3. THE CODE FIELD WAS BEHIND A BUTTON.
 *
 *    "stop putting 'FIX CODE' on top of the code field ... we dont have to
 *    double click to use that field"
 *
 * 4. PASTING A COPIED SCRIPT FETCHED THE MEDICINES ONE AT A TIME.
 *
 *    "it takes too long for them to paste"
 *
 * WHAT THIS CHECKS, AND WHY IT IS A SOURCE GUARD. Three of the four are
 * decisions made by a React hook's dependency list and by which handler a
 * rewrite hangs off. There is no DOM here to press a key into, so what is
 * asserted is the shape that decides the behaviour - named exactly, so a
 * rename breaks the guard loudly rather than passing it quietly.
 *
 * Run: node qa/the-console-does-not-fight-the-typist.mjs [--plant]
 */
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");

const DISPENSE = join(SRC, "pages", "Dispense.tsx");
const SIG = join(SRC, "components", "SigInput.tsx");
const CODE = join(SRC, "components", "SchemeCode.tsx");

/** Source with its comments taken out, block comments included.
 *
 *  Every one of these faults is explained in a comment beside the fix, and
 *  those comments quote the old code and the old wording verbatim - "add
 *  code", `doubtful`, `advance(`. Matching on the file as written finds the
 *  explanation and reports the bug as still present, which is a guard that
 *  fails for writing down why it exists.
 *
 *  Dropping whole lines that LOOK like comment lines is not enough: a block
 *  comment's middle lines need not start with a star, and one of them in
 *  SchemeCode.tsx quotes "add code" at the start of a line. So the block
 *  comments go first, as blocks, and the line comments after.
 */
function codeOnly(path) {
  return readSource(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n")
    .filter((line) => !line.trimStart().startsWith("//"))
    .join("\n");
}

function faults({ plantStock = false, plantSig = false,
                  plantCode = false } = {}) {
  const bad = [];
  const dispense = plantStock
    ? codeOnly(DISPENSE).replace(
        /const stockKey = [\s\S]*?\.join\(","\);/,
        'const stockKey = items.map((i) => `${i.product.id}:${i.quantity}`).join(",");')
    : codeOnly(DISPENSE);
  const sig = plantSig
    ? codeOnly(SIG).replace("onChange(text);\n            track(text, caret);",
        "if (typed && atWordEnd && word && settled(word)) { advance(text, caret, word); return; }\n"
        + "            onChange(text);\n            track(text, caret);")
    : codeOnly(SIG);
  const code = plantCode
    ? codeOnly(CODE).replace("autoFocus={autoFocus}", "")
    : codeOnly(CODE);

  // ---- 1. the shelf figure is part of the stock question ----------------
  const key = dispense.match(/const stockKey = [\s\S]*?\.join\(","\);/);
  if (!key) {
    bad.push("`stockKey` has gone or been renamed in Dispense.tsx, so the "
      + "rule that a corrected shelf figure re-asks the stock check cannot "
      + "be checked at all");
  } else if (!/here|quantity_on_hand/.test(key[0])) {
    bad.push("`stockKey` does not include what the branch holds, so "
      + "correcting the stock on a line does not re-run the stock check. "
      + "Pay & dispense then refuses a line the dispenser has already fixed, "
      + "with the table beside it showing the new figure");
  }

  // ---- 2. nothing is rewritten while a word is being typed --------------
  //
  // The rule is about WHERE the rewrite hangs, so it is matched inside the
  // field's `onChange` and nowhere else: expanding on space, on Enter and on
  // blur is the behaviour being kept.
  const onChange = sig.match(/onChange=\{\(e\) => \{[\s\S]*?\n {10}\}\}/);
  if (!onChange) {
    bad.push("the directions field's `onChange` has moved in SigInput.tsx, "
      + "so the rule that nothing is rewritten mid-word cannot be checked");
  } else if (/advance\(/.test(onChange[0])) {
    bad.push("the directions field still expands a word from `onChange`, "
      + "which is while it is being typed. A word the book has never heard "
      + "of - spray, inhaler - is rewritten underneath the typist the moment "
      + "its first letters spell a code. It expands on space, Enter and blur");
  }
  if (/spaced\.current === caret/.test(sig)) {
    bad.push("the directions field still swallows a space. A text box that "
      + "eats a keystroke is one nobody trusts, and a doubled space costs a "
      + "label nothing");
  }

  // ---- 3. the code field is a field -------------------------------------
  if (/add code|fix code/i.test(code)) {
    bad.push("the scheme-code field still draws a button to be clicked "
      + "before anything can be typed. The box shows the number, or it is "
      + "empty");
  }
  // The prop being DECLARED is not the rule - the input has to wear it.
  if (!/autoFocus=\{autoFocus\}/.test(code)) {
    bad.push("the scheme-code field cannot take the cursor, so a dialog that "
      + "opens with a code to type opens with nothing focused");
  }
  if (!/goToTheNextEmptyOne/.test(code)) {
    bad.push("Enter on a scheme code does not walk to the next empty one, so "
      + "a dialog with three codes to type needs three clicks");
  }
  if (/doubtful/.test(code)) {
    bad.push("the scheme-code field still reads `doubtful`. The length rule "
      + "behind it marked 5,875 of this catalogue's entries while four-digit "
      + "codes are approved MORE often than six-digit ones on the production "
      + "estate");
  }

  // ---- 4. a pasted script is fetched in one go --------------------------
  const paste = dispense.match(/async function pasteLines\([\s\S]*?\n  \}/);
  if (!paste) {
    bad.push("`pasteLines` has gone or been renamed, so the rule that a "
      + "pasted script is fetched in one go cannot be checked");
  } else {
    if (!/Promise\.all/.test(paste[0])) {
      bad.push("pasting a copied script still fetches the medicines one at a "
        + "time, so six lines is six round trips one after another with the "
        + "console still behind them");
    }
    if (!/authoriseThePastedPrices/.test(paste[0])) {
      bad.push("a pasted script no longer puts its hand-set prices up for "
        + "authorisation, so either the prices are silently dropped - which "
        + "is the bug - or they are applied without a code, which is worse");
    }
  }
  // The approval itself is not optional, and it is what makes putting the
  // prices back honest rather than a clipboard that can approve a discount.
  if (!/guarded<[\s\S]{0,400}?"script\.price_set"/.test(dispense)
      && !/"script\.price_set"/.test(dispense)) {
    bad.push("nothing asks for `script.price_set` any more, so a hand-set "
      + "price is being applied without anybody's code");
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const checks = [
    ["plantStock", /does not include what the branch holds/],
    ["plantSig", /expands a word from `onChange`/],
    ["plantCode", /cannot take the cursor/],
  ];
  let allCaught = true;
  for (const [flag, want] of checks) {
    const bad = faults({ [flag]: true });
    const caught = bad.some((b) => want.test(b));
    console.log(caught ? `ok  planted fault caught: ${flag}`
                       : `FAIL  ${flag} went unreported`);
    if (!caught) allCaught = false;
  }
  process.exit(allCaught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  a corrected shelf figure re-asks the stock check, the "
    + "directions field lets somebody type, the code field is a field, and a "
    + "pasted script comes back in one go with its prices put up for one code");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s)\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
