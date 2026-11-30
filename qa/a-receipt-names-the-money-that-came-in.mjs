/** A bill settled in ZiG prints the ZiG figure, on both printers.
 *
 *  WHY THIS EXISTS
 *
 *  Reported from the live client, about a real sale: "IF SOMEONE IS PAYING
 *  WITH ZIG BANK CARD, WHY IS IT PRINTING A RECIENT THAT SAYS [USD], WHY ?"
 *
 *  Sale #59462 at Care Xpress was taken correctly. One card tender, ZWG
 *  1,505.00, rate 35, 43.00 in base, all of it on the record. The money was
 *  right and the database was right; the paper was wrong, and for a reason
 *  worth a guard: both receipt builders printed the per-tender breakdown only
 *  `if (customerTenders(sale).length > 1)`. A customer who settles the whole
 *  bill on one ZiG card has exactly ONE tender, so the breakdown was skipped
 *  and the slip fell through to `Paid at till`, `Tendered` and `Change` -
 *  every one of them a base-currency figure. The single case where naming the
 *  currency matters most was the single case it was left out.
 *
 *  And where the breakdown DID print, it printed `money(amount_in_base)` with
 *  the currency code appended to the label, so a ZiG swipe read "Card ZWG
 *  $43.00" - a base figure wearing another currency's name, which is worse
 *  than silence. The 1,505.00 the customer actually handed over appeared
 *  nowhere.
 *
 *  WHAT IS CHECKED, AGAINST RENDERED SLIPS AND NOT AGAINST THE SOURCE
 *
 *    1. THE FACE AMOUNT IS ON THE PAPER. A lone ZiG tender prints 1,505.00
 *       against the ZWG code. This is the planted fault.
 *    2. SO IS WHAT THE SHOP COUNTS IT AS. The base equivalent and the rate
 *       are both printed, because a receipt showing only 1,505.00 against a
 *       43.00 total is a receipt somebody disputes.
 *    3. A BASE-CURRENCY SALE IS NOT MADE NOISIER. One cash tender in base
 *       still prints one figure: repeating it under itself teaches people to
 *       stop reading the block.
 *    4. BOTH PRINTERS AGREE. The browser slip and the thermal roll are two
 *       encoders of one document, and a tax record that differs by which till
 *       printed it is not a tax record.
 *    5. THE BASE CURRENCY IS NOT HARD-CODED. Both files asked
 *       `currency_code !== "USD"`. A deployment whose base is ZWG would have
 *       suffixed every tender on every receipt. The rule is asked of the
 *       stamped rate instead, so a tender at 1 is base whatever it is called.
 *
 *  Run: node qa/a-receipt-names-the-money-that-came-in.mjs [--plant]
 */
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");
const HOWPAID = join(SRC, "howPaid.ts");

const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild",
                     "lib", "main.js")).href);

async function load(file) {
  const built = await esbuild.build({
    entryPoints: [join(SRC, file)],
    bundle: true, write: false, format: "esm", platform: "neutral",
    loader: { ".tsx": "tsx" }, jsx: "automatic", logLevel: "silent",
    define: {
      "process.env.NODE_ENV": '"production"',
      "import.meta.env": '{"DEV":false,"PROD":true,"MODE":"production"}',
    },
    /* `printView` IS STUBBED, AND THAT IS HOW THE REAL TEMPLATE GETS TESTED.
       `printReceipt` does not return its HTML - it hands a whole document to
       `printView`, which writes it into a hidden frame and prints it.
       Replacing that one module captures the document the product actually
       composed, so this guard reads a rendered slip rather than reasoning
       about the source of a template. Nothing else about the receipt is
       replaced. */
    plugins: [{
      name: "capture-the-slip",
      setup(build) {
        build.onResolve({ filter: /printView$/ },
                        () => ({ path: "printView", namespace: "slipstub" }));
        build.onLoad({ filter: /.*/, namespace: "slipstub" }, () => ({
          contents: "export function printView(doc) {"
            + " globalThis.__slip = doc; return true; }",
          loader: "js",
        }));
      },
    }],
  });
  return import("data:text/javascript;base64,"
    + Buffer.from(built.outputFiles[0].text, "utf8").toString("base64"));
}

const SHOP = {
  name: "Care Xpress Pharmacy Chinamano", registeredName: "CareXpress Pharmacy",
  regNo: "P/1234", address: "52 J Chinamano Ave", city: "Harare",
  phone: "+263 73 230 7400", vatNo: "10012345", tin: "2000123456",
};

/** The sale as production holds it: one card swipe, in ZiG, nothing else.
 *
 *  The figures are #59462's own - 42.54 billed, 1,505.00 ZWG taken at 35,
 *  43.00 in base - so a regression is read against the slip the pharmacy
 *  actually complained about.
 */
function paidInZig() {
  return {
    id: 59462, sale_number: "INV59462", created_at: "2026-11-30T09:12:00Z",
    subtotal: 42.54, vat_amount: 0, total: 42.54,
    payment_method: "card", amount_tendered: 43, change_due: 0,
    loyalty_points_earned: 0, loyalty_points_redeemed: 0, status: "paid",
    cashier_name: "Anesu I", settled_by_name: "Anesu I", terminal_id: "1",
    items: [{ id: 1, product_id: 1, description: "Panado 500mg", quantity: 2,
              unit_price: 21.27, vat_rate: 0, line_total: 42.54,
              prescription_item_id: null }],
    tenders: [{
      id: 1, method: "card", currency_code: "ZWG", amount: 1505,
      rate_used: 35, amount_in_base: 43, is_change: false,
      reference: "", instrument: "swipe", instrument_label: "Swipe (card)",
    }],
    patient: { first_name: "Tsitsi", last_name: "Kusangaya" },
  };
}

/** The ordinary case: one payment, in the currency the shop counts in. */
function paidInBase() {
  const sale = paidInZig();
  sale.tenders = [{
    id: 1, method: "cash", currency_code: "USD", amount: 43,
    rate_used: 1, amount_in_base: 43, is_change: false,
    reference: "", instrument: "cash_usd", instrument_label: "Cash (USD)",
  }];
  return sale;
}

/* A COUNTER'S BROWSER, ENOUGH OF ONE TO COMPOSE PAPER.
 *
 *  `printReceipt` reads the date through the platform and the shell printer
 *  looks for `window`. Neither is a decision about the document, so the
 *  smallest possible stand-in is provided rather than the template being
 *  changed to suit a test - a guard that makes the product testable by
 *  altering the product is testing the alteration. */
globalThis.window = globalThis.window ?? globalThis;
globalThis.location = globalThis.location ?? {
  origin: "http://localhost", href: "http://localhost/", protocol: "http:",
};
if (!globalThis.window.location) globalThis.window.location = globalThis.location;
/* `navigator` is a getter-only global in Node 22, so it is left alone. */
globalThis.document = globalThis.document ?? {
  createElement: () => ({ style: {}, setAttribute() {}, appendChild() {} }),
  body: { appendChild() {}, removeChild() {} },
};

const text = (html) => html.replace(/<[^>]*>/g, " ")
  .replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();

async function faults() {
  const bad = [];
  const print = await load("print.ts");
  const agent = await load("deviceAgent.ts");

  const slipOf = (sale) => {
    globalThis.__slip = "";
    print.printReceipt(sale, SHOP);
    if (!globalThis.__slip) {
      throw new Error("printReceipt composed no document; the printView stub "
        + "was not reached");
    }
    return text(globalThis.__slip);
  };
  const rollOf = (sale) => agent.receiptLines(sale, SHOP)
    .map((l) => (typeof l === "string" ? l
      : [l.text, l.left, l.right, l.value].filter(Boolean).join(" ")))
    .join("\n");

  let slip;
  let roll;
  try {
    slip = slipOf(paidInZig());
    roll = rollOf(paidInZig());
  } catch (e) {
    return ["could not render a slip: " + e.message
      + ". The export names this guard looks for are listed in `slipOf` and "
      + "`rollOf`; fix them there rather than loosening the checks"];
  }

  // 1 and 2. The face amount, its currency, and what the shop counts it as.
  for (const [what, out] of [["browser slip", slip], ["thermal roll", roll]]) {
    if (!/1[,\s]?505/.test(out)) {
      bad.push(`THE ZIG FIGURE IS NOT ON THE PAPER: the ${what} for a sale `
        + "settled with one ZWG 1,505.00 card tender never prints 1,505. "
        + "This is the fault reported from Care Xpress");
    }
    if (!/ZWG/.test(out)) {
      bad.push(`the ${what} never names ZWG, so the customer cannot tell `
        + "which money the receipt is in");
    }
    if (!/43\.00/.test(out)) {
      bad.push(`the ${what} prints the ZiG figure without the base `
        + "equivalent, so it cannot be reconciled against the 42.54 total");
    }
    if (!/35/.test(out)) {
      bad.push(`the ${what} prints both figures and not the rate between `
        + "them, which is the line that joins 1,505.00 to 43.00");
    }
  }

  // 3. A base-currency sale is not made noisier.
  const plain = slipOf(paidInBase());
  const fortyThrees = (plain.match(/43\.00/g) || []).length;
  if (fortyThrees > 3) {
    bad.push("a single base-currency payment is being broken down under "
      + `itself: 43.00 appears ${fortyThrees} times on one slip. One payment `
      + "in the shop's own money is one figure");
  }
  if (/converted at/.test(plain)) {
    bad.push("a base-currency tender is printing a conversion line, which "
      + "converts nothing and reads as though the money was foreign");
  }

  /* 6. AND THE LISTS SAY IT TOO. `howItWasPaid` is what `PaidBadge` prints,
        and `PaidBadge` is the sales history, a patient's history and a
        shift's register. It answered "Swipe (card)" for a ZiG card, so beside
        a total column that is always in base a ZiG sale looked exactly like a
        dollar one: "why is Kusangaya Tsitsi's sale still labelled as USD in
        history". A base-currency payment must NOT gain a suffix, because
        naming the only currency a shop uses is noise on every row. */
  const howPaid = await load("howPaid.ts");
  const zigWords = howPaid.howItWasPaid(paidInZig());
  if (!/ZWG/.test(zigWords)) {
    bad.push("the lists do not name the currency: `howItWasPaid` answers "
      + `"${zigWords}" for a bill settled on a ZiG card, so the sales `
      + "history shows it identically to a dollar sale");
  }
  const baseWords = howPaid.howItWasPaid(paidInBase());
  if (/USD|in\s/.test(baseWords)) {
    bad.push("a base-currency payment is being given a currency suffix: "
      + `\`howItWasPaid\` answers "${baseWords}", which puts the shop's own `
      + "money on every row of every list for no reason");
  }

  // 5. The rule is asked of the rate, not of a hard-coded code.
  for (const file of [join(SRC, "print.ts"), join(SRC, "deviceAgent.ts")]) {
    const src = readFileSync(file, "utf8");
    if (/currency_code\s*!==\s*"USD"/.test(src)) {
      bad.push(`${file.split(/[\\/]/).pop()} still compares the currency `
        + "code against a hard-coded \"USD\". The base currency belongs to "
        + "the jurisdiction config, and a deployment based in ZWG would "
        + "suffix every tender on every receipt");
    }
  }
  return bad;
}

// The plant edits `howPaid.ts` and re-runs this file as a FRESH PROCESS: a
// module this process has imported stays imported, and an in-process re-check
// would grade the old code and always pass. See `a-plant-needs-a-fresh-process`.
if (process.argv.includes("--plant")) {
  const was = readFileSync(HOWPAID, "utf8");
  // Exactly the condition both printers used to carry: break it down only
  // when there are two or more payments.
  // Two faults, one plant: the breakdown gated on more than one payment, AND
  // the lists going back to naming no currency. Both were the shipped
  // behaviour, and either alone leaves a ZiG sale indistinguishable from a
  // dollar one somewhere a person actually looks.
  const broken = was
    .replace("return paid.length > 1 || paid.some(inAnotherCurrency);",
             "return paid.length > 1;")
    .replace("      + (inAnotherCurrency(t) ? ` in ${t.currency_code}` : \"\");",
             "      + \"\";");
  if (broken === was) {
    console.log("FAIL  could not plant: `worthBreakingDown` is not where it "
      + "was");
    process.exit(1);
  }
  writeFileSync(HOWPAID, broken, "utf8");
  let said = "";
  try {
    said = execFileSync(process.execPath, [fileURLToPath(import.meta.url)],
                        { encoding: "utf8" });
  } catch (e) {
    said = (e.stdout || "") + (e.stderr || "");
  } finally {
    writeFileSync(HOWPAID, was, "utf8");
  }
  const caught = /THE ZIG FIGURE IS NOT ON THE PAPER/.test(said);
  console.log(caught
    ? "ok  planted fault caught: with the breakdown gated on more than one "
      + "payment, a bill settled entirely on a ZiG card prints no ZiG figure "
      + "at all"
    : "FAIL  the planted fault went unreported\n" + said);
  process.exit(caught ? 0 : 1);
}

const bad = await faults();
if (bad.length === 0) {
  console.log("ok  a bill settled in ZiG prints the ZiG figure, the base "
    + "equivalent and the rate between them, on both printers; a sale paid "
    + "in the shop's own money still prints one figure");
} else {
  for (const b of bad) console.log("FAIL  " + b);
  process.exit(1);
}
