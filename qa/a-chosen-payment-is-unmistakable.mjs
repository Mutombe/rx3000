/** Which payment method is chosen is unmistakable, and none is chosen for you.
 *
 *  WHAT WENT WRONG, WHICH WAS NOT A STYLING PROBLEM
 *
 *  The collect-payment dialog opened with Cash already selected. Not because
 *  anybody had said cash: every call site on the till passed the string
 *  `"cash"`, hard-coded, from a button labelled "Pay". A cashier pressed the
 *  one green button and a mobile payment went into the ledger as cash. The
 *  dialog was fast because it was answering a question nobody had asked, and
 *  a drawer counted at five o'clock could not be reconciled against a day of
 *  sales that had each agreed with the screen's guess.
 *
 *  So there are two rules here and they hold each other up:
 *
 *    1. NOTHING IS CHOSEN UNTIL SOMEBODY CHOOSES IT. With no method, no
 *       method key carries the chosen treatment - not a faint one, not a
 *       first-child one.
 *    2. ONCE CHOSEN IT IS OBVIOUS, three different ways. A till screen is
 *       read at an angle in daylight, by somebody who may not see the wash,
 *       in a hurry. Colour alone is not an answer; the chosen key differs in
 *       border WIDTH, in border COLOUR, in BACKGROUND, and says the word.
 *
 *  And the keys are the same size as each other. A grid that gives one
 *  method more room recommends it, which is the original fault wearing
 *  better clothes.
 *
 *  WHY THIS DOES NOT LOG IN. The rule lives in the stylesheet, and the
 *  stylesheet is on disk. Driving the real dialog needs a dev API, a dev UI,
 *  a database, a sale waiting to be paid and a password; this runs from a
 *  clean checkout. The markup mirrors what `Tenders` emits in its stacked
 *  layout - see the `pay-method` block there - and the guard below checks
 *  that it still emits it, so the two cannot drift apart silently.
 *
 *  Run:    node qa/a-chosen-payment-is-unmistakable.mjs
 *  Plant:  node qa/a-chosen-payment-is-unmistakable.mjs --plant
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(ROOT, "frontend", "src");
const CSS = join(SRC, "styles.css");
const planting = process.argv.includes("--plant");
/** The source rules get their own plant: the stylesheet plant below cannot
 *  reach them, and a check nothing can break is a check nobody can trust. */
const plantingSource = process.argv.includes("--plant-source");

/** A till screen, a small laptop, and the width the grid falls to one column. */
const WIDTHS = [1100, 760, 520];

/* FOUR, NOT THREE, SINCE 21 DECEMBER 2026. The collect dialog gained
   "Account" - putting the bill on the customer's account instead of
   collecting it - and a fourth key is the whole reason this guard measures
   at 520px: three keys fitted comfortably and four is where a row starts
   making one of them narrower than the rest, which is the recommendation
   this file exists to forbid. Mirrors `Tenders.METHODS` in the order it
   draws them. */
const METHODS = [["cash", "Cash"], ["card", "Card"],
                 ["mobile_money", "Mobile money"], ["account", "Account"]];

function markup(chosen) {
  const keys = METHODS.map(([value, label], n) => {
    const on = value === chosen;
    return `<button type="button" role="radio" aria-checked="${on}"`
      + ` class="pay-method${on ? " on" : ""}">`
      + `<svg width="22" height="22"><circle cx="11" cy="11" r="9" fill="none"`
      + ` stroke="currentColor" stroke-width="2"/></svg>`
      + `<span class="pay-method-name">${label}</span>`
      + `<span class="pay-method-key">${n + 1}</span>`
      + (on ? `<span class="pay-method-on">Selected</span>` : "")
      + `</button>`;
  }).join("");
  return `<div class="modal modal-wide pay-modal">`
    + `<div class="tenders tenders-stacked"><div class="pay-one">`
    + `<div class="pay-ask">How is the patient paying?</div>`
    + `<div class="pay-methods" role="radiogroup">${keys}</div>`
    + `</div></div></div>`;
}

/** The planted fault is the stylesheet as a careless hand would write it:
 *  the chosen key differs by colour and nothing else. Every product this
 *  guard exists for still looks fine on the author's monitor.
 *
 *  THE PLANT HAD NEVER PLANTED ANYTHING, found 21 December 2026. The needle
 *  was written with `\n` and `styles.css` is CRLF on disk - the repository
 *  is LF in git with an autocrlf checkout - so `.replace` matched nothing,
 *  returned the stylesheet untouched, and the harness dutifully reported
 *  that correct source had not been caught. A plant that plants nothing is
 *  the one kind of guard failure that looks exactly like a guard working.
 *
 *  So the needle is tried both ways and the swap is ASSERTED. Silence is
 *  what hid this for the life of the file. */
function planted(source) {
  for (const nl of ["\n", "\r\n"]) {
    const needle =
      ["  border-color: var(--ok);",
       "  border-width: 2px;",
       "  padding: calc(var(--s3) - 1px) calc(var(--s2) - 1px);",
       "  background: var(--ok-soft);",
       "  color: var(--ok);"].join(nl);
    if (source.includes(needle))
      return source.replace(needle, "  color: var(--ok);");
  }
  throw new Error(
    "the stylesheet plant found nothing to plant: `.pay-method.on` has "
    + "moved, so this guard has been reporting on source it never changed.");
}

/* ------------------------------------------------------------------ source
   The stylesheet rule is worth nothing if the component stops emitting the
   class, or starts choosing a method for somebody. Read before the pixels,
   because a false green here would be the most expensive kind. */
const findings = [];

const tenders = readFileSync(join(SRC, "components", "Tenders.tsx"), "utf8");
const settle = readFileSync(join(SRC, "components", "SettleSale.tsx"), "utf8");
const pos = readFileSync(join(SRC, "pages", "POS.tsx"), "utf8");
const call = readFileSync(join(SRC, "components", "TillCall.tsx"), "utf8");

/** A screen that wants a method handy writes one in, and nothing fails. This
 *  is that edit, applied in memory. */
function guessAMethod(text) {
  return text.replace('setSettling({ sale: s, method: "" })',
                      'setSettling({ sale: s, method: "cash" })');
}

if (!planting) {
  if (!/className=\{`pay-method\$\{on \? " on" : ""\}`\}/.test(tenders)) {
    findings.push("Tenders no longer marks the chosen method with `.on`, so "
      + "the stylesheet rule below has nothing to act on");
  }
  if (!/blankLine\(base, method\)/.test(settle)) {
    findings.push("the collect dialog no longer seeds its row from the method "
      + "it was given, so a stated method is being dropped or a guessed one "
      + "invented");
  }
  // THE ONE THAT ACTUALLY REGRESSES.
  //
  // Narrowly on what reaches the DIALOG, which is `setSettling` and the
  // `method=` prop. The till's own inline payment panel keeps its cash
  // default on purpose - there the row is part of a screen somebody is
  // already working down, and the note on `blankLine` says why. A guard
  // that caught those too would be demanding a change nobody asked for and
  // would be switched off within a week.
  for (const [name, raw] of [["POS.tsx", pos], ["TillCall.tsx", call]]) {
    const text = plantingSource ? guessAMethod(raw) : raw;
    const guessed = [
      ...text.matchAll(/setSettling\(\{[^}]*method:\s*"(cash|card|mobile_money)"/g),
      ...text.matchAll(/<SettleSale[\s\S]{0,900}?\bmethod=\{?"(cash|card|mobile_money)"/g),
    ].map((m) => m[1]);
    if (guessed.length) {
      findings.push(`${name} hands the collect dialog a method nobody chose `
        + `(${[...new Set(guessed)].join(", ")}). A method is a statement by a `
        + `person, not a screen's habit`);
    }
  }
  if (!/agreed_payment \|\| ""/.test(call)) {
    findings.push("TillCall no longer falls back to nothing when the "
      + "dispensary made no note of how the patient would pay");
  }
}

/* ------------------------------------------------------------------ pixels */
const css = readFileSync(CSS, "utf8");
const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage();

for (const width of WIDTHS) {
  await page.setViewportSize({ width, height: 900 });

  for (const chosen of ["", "cash", "mobile_money", "card"]) {
    await page.setContent(
      `<!doctype html><html><head><meta charset="utf-8"><style>`
      + (planting ? planted(css) : css)
      + `</style><style>body{padding:24px;background:#fff}</style></head>`
      + `<body>${markup(chosen)}</body></html>`, { waitUntil: "load" });

    const seen = await page.evaluate(() => {
      const keys = [...document.querySelectorAll(".pay-method")];
      const look = (el) => {
        const s = getComputedStyle(el);
        const b = el.getBoundingClientRect();
        return {
          w: Math.round(b.width), h: Math.round(b.height),
          borderWidth: parseFloat(s.borderTopWidth) || 0,
          borderColour: s.borderTopColor,
          background: s.backgroundColor,
          on: el.classList.contains("on"),
          word: !!el.querySelector(".pay-method-on"),
        };
      };
      const row = document.querySelector(".pay-methods");
      return {
        keys: keys.map(look),
        // Nothing may run outside the dialog it is in.
        spills: keys.some((k) =>
          k.getBoundingClientRect().right
            > row.getBoundingClientRect().right + 1),
      };
    });

    const chosenKeys = seen.keys.filter((k) => k.on);
    const plain = seen.keys.filter((k) => !k.on);
    const where = `at ${width}px with ${chosen || "nothing"} chosen`;

    // 1. Nothing chosen means nothing LOOKS chosen.
    if (!chosen) {
      const looks = plain.filter((k) =>
        k.background !== plain[0].background
        || k.borderWidth !== plain[0].borderWidth
        || k.borderColour !== plain[0].borderColour);
      if (looks.length) {
        findings.push(`${where}, ${looks.length} key(s) are drawn differently `
          + `from the others, so the dialog is recommending a method before `
          + `anybody has chosen one`);
      }
      if (seen.keys.some((k) => k.word)) {
        findings.push(`${where}, a key says it is selected`);
      }
    }

    // 2. Chosen is said three ways, not one.
    for (const k of chosenKeys) {
      const other = plain[0];
      if (!other) continue;
      if (k.borderWidth <= other.borderWidth) {
        findings.push(`${where}, the chosen key's border is ${k.borderWidth}px `
          + `against ${other.borderWidth}px on the others - not a difference `
          + `somebody reads at a glance`);
      }
      if (k.borderColour === other.borderColour) {
        findings.push(`${where}, the chosen key's border is the same colour as `
          + `the rest`);
      }
      if (k.background === other.background) {
        findings.push(`${where}, the chosen key has no wash behind it, so the `
          + `only difference is colour`);
      }
      if (!k.word) {
        findings.push(`${where}, the chosen key does not say so in words, so a `
          + `reader who cannot tell the colours apart cannot tell which it is`);
      }
    }

    // 3. Equal weight.
    const widths = seen.keys.map((k) => k.w);
    const heights = seen.keys.map((k) => k.h);
    if (Math.max(...widths) - Math.min(...widths) > 1) {
      findings.push(`${where}, the keys run from ${Math.min(...widths)}px to `
        + `${Math.max(...widths)}px wide, so one method is being recommended `
        + `by the grid`);
    }
    if (Math.max(...heights) - Math.min(...heights) > 1) {
      findings.push(`${where}, the keys run from ${Math.min(...heights)}px to `
        + `${Math.max(...heights)}px tall`);
    }
    // A thumb beside a queue. Two control heights was the decision.
    if (Math.min(...heights) < 64) {
      findings.push(`${where}, a key is only ${Math.min(...heights)}px tall - `
        + `smaller than the target a till is tapped with`);
    }
    if (seen.spills) {
      findings.push(`${where}, a key runs outside its own row`);
    }
  }
}

await browser.close();

if (planting || plantingSource) {
  console.log(findings.length
    ? `ok  planted fault caught: ${findings[0]}`
    : planting
      ? "FAIL  the chosen key was stripped back to a colour change and "
        + "nothing noticed"
      : "FAIL  a method nobody chose was handed to the dialog and nothing "
        + "noticed");
  process.exit(findings.length ? 0 : 1);
}

if (!findings.length) {
  console.log(`ok  the collect dialog chooses nothing for anybody: no method `
    + `is handed to it by POS or the counter call, and with none chosen all `
    + `${METHODS.length} keys at ${WIDTHS.join("px, ")}px are drawn `
    + `identically`);
  console.log(`ok  a chosen method is said four ways - a heavier border, a `
    + `different border colour, a wash and the word "Selected" - at every `
    + `width, with the ${METHODS.length} keys the same size and no `
    + `smaller than a `
    + `thumb`);
  process.exit(0);
}

console.log(`\nFAIL  which payment method is chosen is not unmistakable\n`);
for (const line of findings) console.log("  " + line);
process.exit(1);
