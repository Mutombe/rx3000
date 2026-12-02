// A branch holding undated stock must not report a bare zero.
//
// WHAT THIS IS ABOUT
//
// `branches.on_hand_many(sellable_only=True)` counts only what can be handed
// over, and the dispensing path refuses a batch it cannot show is in date -
// "N unit(s) have no expiry date recorded. Enter the expiry printed on the
// pack to dispense them." That refusal is correct and it is also the last
// thing anybody sees, because the search above it already said "0 in stock".
//
// CareXpress's own stock export has no expiry column at all - StockCd, Descr,
// Pack Size, StockOH, TP0Retail, TP0Cost - so opening stock lands as one
// undated OPENING batch per product on purpose. Measured on the live estate
// the day this was written:
//
//   CX-CHI   738,988 sellable        0 undated   (trading since September)
//   CX-CEN    75,830 sellable  236,474 undated
//   CX-LOB       234 sellable  287,935 undated
//
// Lobengula therefore read "0 in stock" against 287,935 units on its shelf,
// which is not a shortage - it is a shelf waiting for somebody to read a
// carton. A zero there sends a manager to reorder what is already there.
//
// WHAT IS ASSERTED, in source rather than in a browser, because the fault is
// a value the server sends and no screen reads:
//
//   the sentence exists           `packs.needsADate` says what is waiting,
//                                 in words, with no dash and no bare number
//   it is read where the figure   every screen that renders `here` for a
//   is shown                      branch must also render `here_undated`
//   the server sends it           the product search sets it, not just the
//                                 dispensary search and the scanner
//   it stays quiet when empty     a product with nothing undated must add
//                                 no note at all
//
//     node qa/a-shelf-that-needs-a-date-does-not-read-as-empty.mjs [--plant]

import { readFileSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");

//: The screens the user named, plus the search that feeds them. Each renders
//: a branch figure, so each has to be able to say what is waiting for a date.
const MUST_SAY = [
  "frontend/src/components/CellMedicineSearch.tsx",
  "frontend/src/pages/Stock.tsx",
];

function faults() {
  const bad = [];

  // ----------------------------------------------- the sentence itself
  const packs = read("frontend/src/packs.ts");
  if (!/export function needsADate/.test(packs)) {
    bad.push("packs.ts has no `needsADate`: the sentence that turns a false "
           + "zero into an instruction does not exist");
  } else {
    if (!/expiry date off the pack/.test(packs)) {
      bad.push("`needsADate` does not say where the date comes from - off "
             + "the pack - which is the only action it can prompt");
    }
    // It must go quiet rather than say "0 units need a date".
    if (!/return ""/.test(packs)) {
      bad.push("`needsADate` has no empty answer, so a product with nothing "
             + "undated would carry a note saying so");
    }
  }

  // ----------------------------- read where the branch figure is drawn
  for (const file of MUST_SAY) {
    let body;
    try {
      body = read(file);
    } catch {
      bad.push(`${file} is missing`);
      continue;
    }
    const showsHere = /\.here\b/.test(body);
    if (!showsHere) continue;          // not a branch-figure screen any more
    // COUNTED, NOT MERELY MENTIONED. The first version tested that the
    // identifier appeared, and a plant that wrapped the call in `false &&`
    // passed it twice over: the name was still there. A live note calls it
    // where the figure is rendered, so the test is that the call survives
    // AND that nothing has switched it off in front of it.
    // A RENDER SITE, NOT A CALL SITE. Both screens call it twice - once to
    // decide whether to draw and once to draw - so planting over one call
    // left the other and the count still passed. What has to be true is that
    // the sentence reaches the OUTPUT: as a JSX child `>{needsADate(` or
    // interpolated into a string `${needsADate(`. Nothing else puts words on
    // a screen, so nothing else is worth asserting.
    const uses = (body.match(/(?:>\{|\$\{)needsADate\(/g) || []).length;
    if (/(?:false|null)\s*&&\s*needsADate/.test(body)
        || /needsADate\([^)]*\)\s*&&\s*false/.test(body)) {
      bad.push(`${file} calls \`needsADate\` behind something that is never `
             + `true, so the note cannot draw`);
    }
    if (!uses) {
      bad.push(`${file} renders a branch stock figure and never DRAWS `
             + `what is waiting for a date: on the live estate that is `
             + `287,935 units reading as 0`);
    }
    if (!/here_undated/.test(body)) {
      bad.push(`${file} does not read \`here_undated\`, which the server `
             + `has been sending all along`);
    }
  }

  // --------------------------------------- and the server has to send it
  const stock = read("backend/app/routers/stock_router.py");
  const search = stock.split("def ")
    .find((chunk) => /row\.here = here\.get/.test(chunk));
  if (!search) {
    bad.push("the product search no longer sets `row.here`; this guard "
           + "cannot tell whether it sets the undated figure either");
  } else if (!/row\.here_undated/.test(search)) {
    bad.push("the product search sets `here` and not `here_undated`, so the "
           + "stock list cannot say what is waiting for a date - which is "
           + "where somebody decides whether to reorder");
  }

  return bad;
}

function report(bad) {
  console.log("\n  a shelf that needs a date does not read as empty\n");
  if (!bad.length) {
    console.log("  ok   the sentence exists, says where the date comes from, "
              + "and goes quiet when\n       there is nothing waiting");
    console.log("  ok   both branch-figure screens read it, and the search "
              + "sends it\n");
    console.log("  1 passed, 0 failed\n");
    return 0;
  }
  for (const line of bad) console.log(`  X    ${line}`);
  console.log(`\n  0 passed, ${bad.length} failed\n`);
  return 1;
}

const PLANTS = {
  // DELETION, NOT A DISABLED BRANCH. The first version of this guard planted
  // `false && needsADate(...)` and both plants survived, because the check
  // looked for the identifier and the identifier was still there. That is the
  // `a-guard-on-a-proxy-is-not-a-guard` fault exactly. A note is lost by
  // somebody removing it during a tidy-up, which is what these now do.
  "the stock list goes back to showing a bare zero": [
    "frontend/src/pages/Stock.tsx",
    'needsADate(p.here_undated)}</span>',
    "0}</span>",
  ],
  "the dispensary search stops saying it": [
    "frontend/src/components/CellMedicineSearch.tsx",
    '&& ` · ${needsADate(p.here_undated)}`}',
    "}",
  ],
  "the search stops sending the undated figure": [
    "backend/app/routers/stock_router.py",
    "            row.here_undated = max(",
    "            row.nothing_undated = max(",
  ],
  "the sentence loses the one action it can prompt": [
    "frontend/src/packs.ts",
    "an expiry date off the pack",
    "a date",
  ],
};

function plant() {
  const missed = [];
  for (const [name, [rel, from, to]] of Object.entries(PLANTS)) {
    const path = join(ROOT, rel);
    const was = readFileSync(path, "utf8");
    if (!was.includes(from)) {
      console.log(`  ??   could not plant: ${name}`);
      missed.push(name);
      continue;
    }
    writeFileSync(path, was.replace(from, to), "utf8");
    try {
      execFileSync(process.execPath, [fileURLToPath(import.meta.url)],
                   { cwd: ROOT, stdio: "pipe" });
      console.log(`  X    NOT CAUGHT: ${name}`);
      missed.push(name);
    } catch {
      console.log(`  ok   caught: ${name}`);
    } finally {
      writeFileSync(path, was, "utf8");
    }
  }
  console.log(`\n  ${Object.keys(PLANTS).length - missed.length}/`
            + `${Object.keys(PLANTS).length} plants caught\n`);
  return missed.length ? 1 : 0;
}

process.exit(process.argv.includes("--plant") ? plant() : report(faults()));
