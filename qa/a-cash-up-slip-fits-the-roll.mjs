/** The cash-up slip is a document somebody is handed with a bag of money.
 *
 *  WHAT THIS GUARD IS FOR
 *
 *  A thermal printer does not warn. Hand it a line wider than the roll and it
 *  fills the row and carries on, so "Taken at this till   US$1,204.50"
 *  becomes "Taken at this till   US$1,20" and "4.50" on a line of its own -
 *  and a figure split across two lines on a slip that is checked against
 *  cash is worse than no slip. `receiptLines` learned this the hard way
 *  ("Served by System Administrat" / "or") and the fix lives in a `fit` that
 *  nothing was holding to its promise.
 *
 *  So this builds the real slip from the real builder - no mock of the layout,
 *  which would only prove the mock - and measures every line against the roll.
 *
 *  AND THE FOUR RULES THAT ARE NOT ABOUT WIDTH
 *
 *  1. EVERY TENDER PRINTS, INCLUDING THE ZEROES. A missing "Card" line reads
 *     as a tender nobody thought about rather than one that took nothing, and
 *     this is the list a teller checks their own counting against. The sale
 *     receipt's `say()` drops zero lines, which is right there and wrong here.
 *
 *  2. A MISSING FIGURE IS SAID IN WORDS. Mid-shift nothing has been counted,
 *     so there is no variance - and a dash in its place is read as zero,
 *     which is the one wrong answer. See `never-a-dash-for-missing-data`.
 *
 *  3. CURRENCIES ARE NEVER SUMMED. Both sit in one drawer and are counted,
 *     banked and reconciled separately. Each gets its own block and no line
 *     adds them together.
 *
 *  4. THE OWED FIGURE SURVIVES. Measured on a real shift: 104 sales invoiced
 *     USD 5,344.61 while the tenders came to 3,981.94. The 1,362.67 is the
 *     schemes' share and never passed through the drawer. A slip that loses
 *     it holds a cashier to a figure that does not add up.
 *
 *      node qa/a-cash-up-slip-fits-the-roll.mjs
 *      node qa/a-cash-up-slip-fits-the-roll.mjs --plant
 */
import { build } from "esbuild";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const SRC = join(ROOT, "frontend", "src", "cashUpSlip.ts");

/** The roll. 42 characters is what `receiptLines` defaults to and what the
 *  58mm and 80mm rolls in these pharmacies come out at through `textWidth`. */
const WIDTH = 42;

/** A SHIFT WITH EVERYTHING AWKWARD IN IT AT ONCE.
 *
 *  Two currencies, because one currency can never catch a slip that sums
 *  them. A zero tender, because the rule is that it still prints. Figures
 *  wide enough that a label and an amount together exceed the roll, because
 *  that is the case the printer silently wraps. And the real shift's numbers
 *  for the owed line, so the guard is measuring something that happened.
 */
const READ = {
  kind: "z",
  shift_id: 184,
  till_no: "3",
  cashier: "Kudzai Mutasa-Nyamayaro",
  opened_at: "2026-11-23T07:14:00",
  closed_at: null,
  taken_at: "2026-11-23T17:42:00",
  status: "open",
  books: [
    { currency: "USD", cash: 1204.5, card: 890, mobile_money: 55,
      medical_aid: 1362.67, account: 0, other: 0,
      invoiced: 5344.61, tendered: 3981.94, owed: 1362.67,
      sales: 104, items: 231, ex_vat: 4647.49, vat: 697.12 },
    /** ZWG IN THE HUNDREDS OF MILLIONS, WHICH IS WHAT ZWG LOOKS LIKE.
     *
     *  And it is the only reason the width rule is tested at all. With
     *  tidy four-figure amounts the widest line on the slip came to exactly
     *  42 characters, nothing ever reached `fit`, and the plant that breaks
     *  the cutting could not be caught - the guard passed on a layout it had
     *  never exercised. "Owed (schemes, accounts)" is 24 characters and
     *  "ZWG 123,456,789.01" is 18, so that pair is 43 on a 42 roll and the
     *  builder has to shorten the label. */
    { currency: "ZWG", cash: 124500.75, card: 0, mobile_money: 88000,
      medical_aid: 0, account: 3400, other: 0,
      invoiced: 339357498, tendered: 215900.75, owed: 123456789.01,
      sales: 61, items: 140, ex_vat: 187739.78, vat: 28160.97 },
  ],
  voided: { count: 3, value: 45 },
  refunded: { count: 1, value: -12 },
  opening_float: 200,
  counted: null,
  expected: null,
  variance: null,
  says: "This is a reading, not a close. Nothing is final until the shift is "
      + "closed and the drawer counted.",
};

/** A closed shift that came up short, which is the slip's whole reason. */
const SHORT = {
  ...READ,
  closed_at: "2026-11-23T18:02:00",
  status: "closed",
  counted: 1400,
  expected: 1404.5,
  variance: -4.5,
  says: "The drawer is short by US$4.50.",
};

const SHOP = {
  name: "Care Xpress Pharmacy Central Avenue",
  registeredName: "Care Xpress Pharmacy (Private) Limited",
  branch: "Central Avenue",
  regNo: "12345/2019",
  address: "57 Central Avenue",
  city: "Harare",
  phone: "0732 307 400",
  vatNo: "", tin: "", logo: "",
};

/** Load the builder, optionally with a line of its source replaced.
 *
 *  THE PLANT GOES INTO THE TYPESCRIPT, NOT THE BUILT OUTPUT.
 *
 *  The first cut of this guard planted strings into esbuild's result, and
 *  three of six plants could not be placed at all: the compiler had already
 *  removed the `as number` the plant was anchored on and re-wrapped the
 *  lines the others matched. A plant that cannot be placed reports itself,
 *  which is the only reason that was caught rather than shipped as four
 *  passing plants over an untested guard.
 *
 *  So the source is read, patched as text, written beside the original - so
 *  its own imports still resolve - and built from there. The temp file is
 *  removed in a `finally`; it is named loudly in case one ever survives a
 *  crash, because a stray .ts in `src` would break the real typecheck.
 *
 *  A FRESH FILE EVERY TIME, because a module this process has already
 *  imported is cached and a plant into it would prove nothing - the trap
 *  `a-plant-needs-a-fresh-process` records.
 */
async function load(plant = null) {
  const dir = await mkdtemp(join(tmpdir(), "cashup-"));
  const out = join(dir, `slip-${Math.random().toString(36).slice(2)}.mjs`);
  let entry = SRC;
  let planted = null;
  if (plant) {
    // LINE ENDINGS NORMALISED BEFORE MATCHING. Git checks this repo out
    // with CRLF, so a plant anchored on two source lines joined by a
    // newline matches nothing on disk - which is how three plants here
    // reported "the source has moved" when it had not moved at all.
    const source = (await readFile(SRC, "utf8"))
      .split("\r\n").join("\n");
    if (!source.includes(plant.from)) {
      await rm(dir, { recursive: true, force: true });
      throw new Error(`could not plant: ${plant.from.slice(0, 60)}`);
    }
    planted = join(ROOT, "frontend", "src",
                   `DELETE-ME-planted-cashUpSlip-${process.pid}.ts`);
    await writeFile(planted, source.replace(plant.from, plant.to), "utf8");
    entry = planted;
  }
  let result;
  try {
    result = await build({
      entryPoints: [entry], bundle: true, format: "esm", write: false,
      platform: "neutral", logLevel: "silent",
      // The slip imports the printer, the pharmacy hook and the money helper.
      // Only `inCurrency` is wanted here; the other two reach Tauri and
      // React, which have no business in a measurement of a document.
      external: ["./shellPrinter", "./hooks/usePharmacy"],
    });
  } finally {
    if (planted) await rm(planted, { force: true });
  }
  let code = result.outputFiles[0].text;
  // The externals are never called by `cashUpLines`, so they can be stubbed
  // rather than loaded. `printCashUpSlip` is the only thing that wants them.
  code = code.replace(/^import .*$/gm, "");
  // `money.ts` is pure and esbuild bundles it, so `inCurrency` is already
  // here and must NOT be stubbed - the first cut of this guard declared it
  // twice and the module would not load at all. Only the two that reach
  // Tauri are stubbed, and `cashUpLines` never calls either of them.
  code = 'const printLines = () => 0; const textWidth = () => 42;\n' + code;
  // The plant was applied to the TypeScript above; nothing is patched here.
  await writeFile(out, code, "utf8");
  const mod = await import(pathToFileURL(out).href);
  return { mod, clean: () => rm(dir, { recursive: true, force: true }) };
}

/** How wide a line really is on paper.
 *
 *  A DOUBLE-WIDTH CHARACTER IS TWO CHARACTERS ACROSS, which is the thing the
 *  roll cares about and the string length does not say. `tall` is height only
 *  and costs nothing in width - that is why the builder prefers it.
 */
function onPaper(line) {
  const text = line.text || "";
  return line.double ? text.length * 2 : text.length;
}

function faults(lines, { width = WIDTH, said = "" } = {}) {
  const found = [];
  const text = lines.map((l) => l.text || "");

  // ---------------------------------------------------------------- the roll
  for (const line of lines) {
    const wide = onPaper(line);
    if (wide > width) {
      found.push(`${said}a line is ${wide} characters on a ${width} character `
        + `roll, so the printer will wrap it and split whatever is at the `
        + `end: "${(line.text || "").slice(0, 60)}"`);
    }
  }

  // ------------------------------------------- a figure is never truncated
  //
  // THE RULE THIS GUARD WAS MISSING, AND THE BUG IT LET THROUGH.
  //
  // The first version measured width only. Every line fitted the roll, the
  // guard was green, and the slip was printing
  //
  //     Owed (schemes, accounts) ZWG 123,456,789.…
  //
  // because the layout decided which side to shorten by sniffing the
  // right-hand side with a regex that cannot get past the letters in "ZWG".
  // A dollar amount was shortened correctly and a ZWG amount had its CENTS
  // replaced with an ellipsis, on a document checked against cash. Width was
  // never the whole rule: the rule is that a figure arrives whole.
  for (const t of text) {
    if (/[\d][…]|[…]\s*$/.test(t) && /\d/.test(t)) {
      if (/[\d.,][…]/.test(t)) {
        found.push(`${said}an amount is truncated - "${t.trim()}". "$13.5" is `
          + `a different number from "$13.50", and this slip is checked `
          + `against a bag of cash. Shorten the label instead`);
      }
    }
  }

  // ------------------------------- a folded sentence stays one sentence
  //
  // A centred block longer than the roll folds between words, and the blank
  // lines after it belong to the BLOCK. Applied to every row instead, a
  // three-line sentence printed with a gap between each line - reading as
  // three unrelated fragments, and costing three centimetres of a roll sold
  // by the metre. Caught by looking for a feed on a row that is not the last
  // of its run of centred rows.
  for (let i = 0; i < lines.length - 1; i += 1) {
    const here = lines[i];
    const next = lines[i + 1];
    if (here.align === "centre" && next.align === "centre"
        && (here.feed || 0) > 0) {
      found.push(`${said}a folded sentence has a blank line inside it, after `
        + `"${(here.text || "").trim().slice(0, 40)}". The feed belongs to `
        + `the block, not to each line of it`);
    }
  }

  // ------------------------------------------------- every tender, zeroes too
  for (const label of ["Cash", "Card", "Mobile money", "Medical aid",
                       "On account", "Other"]) {
    const rows = text.filter((t) => t.startsWith(label));
    if (rows.length === 0) {
      found.push(`${said}the slip does not carry a "${label}" line. A tender `
        + `that took nothing still prints: a missing line reads as one `
        + `nobody thought about, and this is the list a teller checks their `
        + `own counting against`);
    }
  }

  // --------------------------------------------------------- never a dash
  for (const t of text) {
    if (/\s[-–—]\s*$/.test(t) || /:\s*[-–—]\s*$/.test(t)) {
      found.push(`${said}a line ends in a dash where a figure was missing - `
        + `"${t.trim()}". A dash there is read as zero, which is the one `
        + `wrong answer. Say what is missing in words`);
    }
  }

  // ------------------------------------------------ the owed share survives
  if (!text.some((t) => /^Owed/.test(t))) {
    found.push(`${said}the slip has no "Owed" line. On a real shift that is `
      + `USD 1,362.67 of schemes' money that never reached the drawer; a `
      + `slip without it holds a cashier to a figure that does not add up`);
  }

  return found;
}

function currencyFaults(lines) {
  const found = [];
  const text = lines.map((l) => l.text || "");
  // EACH CURRENCY ITS OWN BLOCK, and no line that adds them.
  for (const code of ["USD", "ZWG"]) {
    if (!text.some((t) => t.trim() === code)) {
      found.push(`the slip has no block headed ${code}, so one of the two `
        + `currencies in this drawer is not on the document`);
    }
  }
  // A line carrying both currency marks is a line that summed them.
  for (const t of text) {
    if (t.includes("US$") && t.includes("ZWG")) {
      found.push(`a line names both currencies - "${t.trim()}". They are `
        + `counted, banked and reconciled separately and must never meet on `
        + `one line`);
    }
  }
  return found;
}

async function report() {
  const { mod, clean } = await load();
  try {
    const open = mod.cashUpLines(READ, SHOP, WIDTH, "K Mutasa");
    const closed = mod.cashUpLines(SHORT, SHOP, WIDTH, "K Mutasa");
    const found = [
      ...faults(open, { said: "on an open shift's slip, " }),
      ...faults(closed, { said: "on a closed shift's slip, " }),
      ...currencyFaults(open),
    ];

    // THE SHORT DRAWER IS THE POINT OF THE DOCUMENT, so it is named and it is
    // big. A variance printed in body type on a slip of sixty lines is a
    // figure nobody finds.
    const shortLine = closed.find((l) => /SHORT by/.test(l.text || ""));
    if (!shortLine) {
      found.push("a closed shift that came up short does not say so. The "
        + "variance is the one figure this slip exists for");
    } else if (!shortLine.tall) {
      found.push("the shortage is printed in body type. It is read across a "
        + "counter by somebody holding a bag of cash in the other hand");
    }

    // AND THE OPEN SHIFT MUST NOT CLAIM ONE.
    if (open.some((l) => /SHORT by|OVER by|exact/.test(l.text || ""))) {
      found.push("an uncounted drawer is given a variance. A variance of zero "
        + "against a drawer nobody counted is a lie, and so is a shortage");
    }

    console.log(`measured ${open.length} lines (open) and ${closed.length} `
      + `(closed) against a ${WIDTH} character roll`);
    const widest = Math.max(...open.concat(closed).map(onPaper));
    console.log(`         widest line: ${widest} characters`);
    if (!found.length) {
      console.log("ok  the cash-up slip fits the roll, prints every tender, "
        + "says what is missing in words and never sums two currencies");
      return 0;
    }
    for (const said of found) console.log(`FAIL  ${said}`);
    return 1;
  } finally {
    await clean();
  }
}

/** Each plant is a real way to get this wrong, not a typo. */
const PLANTS = [
  {
    says: "a money line shortens the figure instead of the label",
    from: "extra: Partial<Line> = {}): Line => row(left, right, true, extra);",
    to: "extra: Partial<Line> = {}): Line => row(left, right, false, extra);",
    catches: (f) => f.some((s) => /checked\s+against a bag of cash/.test(s)),
  },
  {
    says: "nothing is shortened at all, so the printer wraps the line",
    // THE WHOLE TEST, not just the money branch: disabling that one alone
    // falls through to the words branch and truncates the figure instead,
    // which is a different fault and is caught by a different rule.
    from: "if (l.length + r.length + 1 > width) {",
    to: "if (false) {",
    catches: (f) => f.some((s) => /characters on a/.test(s)),
  },
  {
    says: "a folded sentence gets a blank line after every line of it",
    from: "      ...(i === rows.length - 1 && feed ? { feed } : {}),",
    to: "      ...(feed ? { feed } : {}),",
    catches: (f) => f.some((s) => /blank line inside it/.test(s)),
  },
  {
    says: "a tender that took nothing is dropped, as the sale receipt does",
    from: "lines.push(pair(label, money(book.currency, book[key] as number)));",
    to: "if (book[key]) lines.push(pair(label, money(book.currency, book[key] as number)));",
    catches: (f) => f.some((s) => /still prints/.test(s)),
  },
  {
    says: "a missing figure becomes a dash instead of a sentence",
    from: '? says("Counted", "drawer not counted")',
    to: '? says("Counted", "-")',
    catches: (f) => f.some((s) => /read as zero/.test(s)),
  },
  {
    says: "the schemes' share is left off the slip",
    from: 'lines.push(pair("Owed (schemes, accounts)",\n'
      + "                    money(book.currency, book.owed)));",
    to: "// planted: the owed line taken off the slip",
    catches: (f) => f.some((s) => /does not add up/.test(s)),
  },
  {
    says: "the two currencies are totalled onto one line",
    from: "for (const book of read.books) {",
    to: 'lines.push({ text: "Total  US$5,344.61 + ZWG 215,900.75" });\n'
      + "  for (const book of read.books) {",
    catches: (f) => f.some((s) => /must never meet on/.test(s)),
  },
  {
    says: "the shortage prints in body type",
    // ANCHORED ON THE VARIANCE LINE, not on the option object: the same
    // `{ bold: true, tall: true, feed: 1 }` appears on the "exact" line
    // four rows above, and planting the first occurrence would have tested
    // the wrong one.
    from: "money(drawerCurrency, Math.abs(read.variance)),\n"
      + "                    { bold: true, tall: true, feed: 1 }));",
    to: "money(drawerCurrency, Math.abs(read.variance)),\n"
      + "                    { bold: true, feed: 1 }));",
    catches: (f) => f.some((s) => /across a\s+counter/.test(s)),
  },
];

async function plant() {
  let worst = 0;
  for (const p of PLANTS) {
    let loaded;
    try {
      loaded = await load(p);
    } catch (e) {
      console.log(`FAIL  ${p.says}: could not be planted (${e.message}). The `
        + `source has moved and this plant no longer tests anything`);
      worst = 1;
      continue;
    }
    try {
      const open = loaded.mod.cashUpLines(READ, SHOP, WIDTH, "K Mutasa");
      const closed = loaded.mod.cashUpLines(SHORT, SHOP, WIDTH, "K Mutasa");
      const found = [
        ...faults(open), ...faults(closed), ...currencyFaults(open),
      ];
      const shortLine = closed.find((l) => /SHORT by/.test(l.text || ""));
      if (shortLine && !shortLine.tall) {
        found.push("the shortage is printed in body type. It is read across a "
          + "counter by somebody holding a bag of cash in the other hand");
      }
      if (p.catches(found)) {
        console.log(`ok  planted fault caught - ${p.says}`);
      } else {
        console.log(`FAIL  planted "${p.says}" and the guard did not notice`);
        worst = 1;
      }
    } finally {
      await loaded.clean();
    }
  }
  return worst;
}

/** The slip as it comes off the roll, for a human to look at. */
async function show() {
  const { mod, clean } = await load();
  try {
    for (const [name, read] of [["OPEN SHIFT", READ], ["CLOSED, SHORT", SHORT]]) {
      console.log(`\n${"=".repeat(WIDTH)}\n${name}\n${"=".repeat(WIDTH)}`);
      for (const line of mod.cashUpLines(read, SHOP, WIDTH, "K Mutasa")) {
        const text = line.text || "";
        const shown = line.align === "centre"
          ? " ".repeat(Math.max(0, Math.floor((WIDTH - text.length) / 2))) + text
          : text;
        const mark = line.double ? " [double]" : line.tall ? " [tall]" : "";
        console.log(shown + mark);
        for (let i = 0; i < (line.feed || 0); i += 1) console.log("");
      }
    }
  } finally {
    await clean();
  }
  return 0;
}

const mode = process.argv.includes("--plant") ? plant
  : process.argv.includes("--show") ? show : report;
process.exit(await mode());
