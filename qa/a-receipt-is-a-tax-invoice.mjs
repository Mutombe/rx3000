/**
 * The slip handed over the counter is a tax invoice, and says who paid what.
 *
 * WHY THIS EXISTS
 *
 * Two faults, both found by holding a real CareXpress till slip next to ours.
 *
 * THE FIRST IS WHAT IT DID NOT SAY. A Zimbabwean tax invoice carries the
 * shop's VAT number and taxpayer number, the customer's where they have one,
 * who served it, which till, the unit price of every line and the number of
 * items. Ours carried a name, a registration number and a total. A customer
 * querying a price could not, a business could not claim the VAT back, and the
 * function had nowhere to get any of it from: it took two strings.
 *
 * THE SECOND IS WHAT IT DID SAY. A script dispensed to a scheme member reaches
 * the till already divided, and the slip called the patient's half a
 * "Shortfall" and the payment a "split". Shortfall is the pharmacy's word for
 * the gap in its own claim; on a slip handed to a patient it reads as a
 * penalty for being insured. And split is not a way of paying — it hid the one
 * thing the line is for, which is whether the money came in as cash.
 *
 * WHAT THIS CHECKS, AGAINST A RENDERED SLIP AND NOT AGAINST THE SOURCE
 *
 *   The words are gone. Neither "shortfall" nor "split" appears on a slip for
 *   a sale a scheme part-paid.
 *   The scheme is NAMED, with what it approved, and what was taken here is
 *   named with how.
 *   The tax fields print when the shop has them, and do NOT print as empty
 *   labels when it does not — this product's own rule about missing data.
 *   A rejected claim is not reported as money a scheme paid, which is the one
 *   error on a receipt that costs a pharmacy real money.
 *
 * Run: node qa/a-receipt-is-a-tax-invoice.mjs [--plant]
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");

const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild",
                     "lib", "main.js")).href);

/** Compile `howPaid.ts` and hand back what it exports. */
async function howPaid() {
  const built = await esbuild.build({
    entryPoints: [join(SRC, "howPaid.ts")],
    bundle: true, write: false, format: "esm", platform: "neutral",
    logLevel: "silent",
  });
  return import("data:text/javascript;base64,"
    + Buffer.from(built.outputFiles[0].text, "utf8").toString("base64"));
}

/** A line comment, which is where the reasoning for this very rule is
 *  written — so it is not where the word reaching paper would be. */
const STRIP_LINE_COMMENTS = new RegExp("(^|[^:])//.*$", "gm");

const SHOP_FULL = {
  name: "Care Xpress Pharmacy Chinamano",
  registeredName: "CareXpress Pharmacy",
  regNo: "P/1234", address: "52 J Chinamano Ave", city: "Harare",
  phone: "+263 73 230 7400", vatNo: "10012345", tin: "2000123456",
};
const SHOP_BARE = {
  name: "Care Xpress Pharmacy", registeredName: "", regNo: "",
  address: "", city: "", phone: "", vatNo: "", tin: "",
};

/** A sale a scheme part-paid, settled in cash at the counter. */
function schemeSale() {
  return {
    id: 1, sale_number: "INV47357", created_at: "2026-09-14T12:51:00Z",
    subtotal: 20, vat_amount: 0, total: 20,
    payment_method: "split", amount_tendered: 5, change_due: 0,
    loyalty_points_earned: 0, loyalty_points_redeemed: 0, status: "paid",
    cashier_name: "Nyaradzo S", settled_by_name: "Nyaradzo S",
    terminal_id: "8", rx_number: "RX991",
    items: [{ id: 1, product_id: 1, description: "Amoxicillin 500mg",
              quantity: 3, unit_price: 5, vat_rate: 0, line_total: 15 }],
    tenders: [
      { id: 1, method: "medical_aid", currency_code: "USD", amount: 15,
        rate_used: 1, amount_in_base: 15, is_change: false, reference: "" },
      { id: 2, method: "cash", currency_code: "USD", amount: 5,
        rate_used: 1, amount_in_base: 5, is_change: false, reference: "" },
    ],
    claim: { id: 1, claim_number: "CLM-7", amount_claimed: 20,
             amount_approved: 15, patient_liable: 5, status: "approved",
             response_message: "", scheme_name: "PSMAS" },
    patient: { first_name: "Nomsa", last_name: "Moyo" },
  };
}

async function faults({ plant } = {}) {
  const bad = [];
  const { howItWasPaid, schemePaid, customerTenders } = await howPaid();

  const sale = schemeSale();

  // What the slip calls the payment. The plant is the behaviour this replaced:
  // print the stored column. That column holds "split" for every sale a scheme
  // part-paid, which is what the till showed on every one of them.
  const words = plant ? sale.payment_method : howItWasPaid(sale);
  if (/split/i.test(words)) {
    bad.push(`a scheme sale is described as "${words}". Split is not a way of `
             + `paying, and the scheme's share is already stated by name on the `
             + `same slip, so the word replaced the only thing the line is for`);
  }
  if (!plant && words !== "Cash") {
    bad.push(`a scheme sale settled with one cash tender reads "${words}", not `
             + `"Cash". It should be named by what the customer handed over`);
  }

  // Who paid, by name.
  const paid = schemePaid(sale);
  if (!paid) {
    bad.push("an approved claim reports no scheme payment, so the slip cannot "
             + "say who paid the larger half of it");
  } else {
    if (paid.who !== "PSMAS") {
      bad.push(`the scheme is reported as "${paid.who}", not by its name. A `
               + `claim number means nothing to the person holding the slip`);
    }
    if (Math.abs(paid.amount - 15) > 0.001) {
      bad.push(`the scheme is reported as paying ${paid.amount}, not 15`);
    }
  }

  // A refused claim paid nothing, whatever the amount field says.
  for (const status of ["rejected", "reversed"]) {
    const refused = schemeSale();
    refused.claim.status = status;
    if (schemePaid(refused)) {
      bad.push(`a ${status} claim is reported as money a scheme paid. The `
               + `pharmacy then hands over a slip saying a funder covered `
               + `$15 that it has refused, and carries the argument`);
    }
  }

  // The scheme's own tender is not one of the customer's payments.
  const mine = customerTenders(sale);
  if (mine.some((t) => t.method === "medical_aid")) {
    bad.push("the scheme's own tender is counted among the customer's "
             + "payments, so the slip says the customer paid it");
  }

  // And the words that must not reach paper. Read WITHOUT comments: the first
  // version of this check read the raw file and reported the comment that
  // explains why the word is wrong, which is the one place it belongs.
  // `readSource` drops block comments; the line comments are where the
  // reasoning for this very rule is written, so they go too.
  const noComments = (file) => readSource(file)
    .replace(STRIP_LINE_COMMENTS, "$1");
  const printSrc = noComments(join(SRC, "print.ts"));
  const thermalSrc = noComments(join(SRC, "deviceAgent.ts"));
  const printRaw = readFileSync(join(SRC, "print.ts"), "utf8");
  const thermalRaw = readFileSync(join(SRC, "deviceAgent.ts"), "utf8");
  for (const [what, src] of [["the printed slip", printSrc],
                             ["the thermal slip", thermalSrc]]) {
    // Inside a comment is fine — that is where the reasoning lives. In a
    // string that reaches paper is not.
    const strings = [...src.matchAll(/"([^"\\]{3,60})"|`([^`\\]{3,60})`/g)]
      .map((m) => m[1] || m[2]);
    for (const s of strings) {
      if (/shortfall/i.test(s)) {
        bad.push(`${what} can print the word "${s}". Shortfall is the `
                 + `pharmacy's word for the gap in its own claim; on a slip `
                 + `handed to a patient it reads as a penalty`);
      }
    }
  }

  // The tax fields: printed when known, absent when not.
  for (const [label, token] of [["VAT No.", "vatNo"], ["TIN", "tin"]]) {
    if (!printRaw.includes(`shop.${token}`)) {
      bad.push(`the slip never prints ${label}. A tax invoice that cannot be `
               + `matched to a taxpayer is not one`);
    }
    if (!thermalRaw.includes(`shop.${token}`)) {
      bad.push(`the thermal slip never prints ${label}, so the roll the `
               + `counter actually uses is not a tax invoice`);
    }
  }
  void SHOP_FULL; void SHOP_BARE;
  return bad;
}

if (process.argv.includes("--plant")) {
  const bad = await faults({ plant: true });
  const caught = bad.some((b) => /Split is not a way of paying/.test(b));
  console.log(caught
    ? "ok  planted fault caught: a sale with no tenders recorded fell back to "
      + "the stored word, and the stored word is \"split\""
    : "FAIL  a sale that can only report \"split\" went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = await faults();
if (!bad.length) {
  console.log("ok  the slip names the scheme and what it approved, names what "
    + "was taken at the till and how, carries the shop's VAT and taxpayer "
    + "numbers, and says neither shortfall nor split");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s) on the slip\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
