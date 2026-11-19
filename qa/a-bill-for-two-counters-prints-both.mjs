/** A script and a toothbrush on one bill print as a script and a toothbrush.
 *
 *  WHY THIS EXISTS
 *
 *  The till can now put a waiting dispensary bag on the counter and ring shop
 *  goods onto the same bill, which is what a pharmacy has always done with one
 *  customer in one queue. The slip could not describe it.
 *
 *  `isDispensing` answers one question - did this sale come off a script - and
 *  for years that was the whole question, because a sale was dispensary or it
 *  was front shop. Both printers collapse a dispensing into a single
 *  "Script charge: RX..." row and name no medicine, which is right: a slip
 *  listing somebody's prescription is a diagnosis in a stranger's hand the
 *  moment the paper is dropped in a car park.
 *
 *  On a mixed bill that rule swallowed the toothbrush. One row, no names, and
 *  the figure beside the script number was the medicines PLUS the shop goods.
 *  The customer held a tax invoice for $19.00 that itemised nothing - not even
 *  the $4 of it that is nobody's business but their own - and a price query had
 *  nowhere to start.
 *
 *  WHAT IS CHECKED, AGAINST RENDERED SLIPS AND NOT AGAINST THE SOURCE
 *
 *    1. THE HALVES ARE HALVES. On a mixed bill the script collapses at the
 *       SCRIPT's own figure and the shop lines print by name.
 *    2. NO MEDICINE IS EVER NAMED. Not on a mixed bill, not on a pure
 *       dispensing, not on a sale somebody marked discreet by hand.
 *    3. AN ABSENCE PROVES NOTHING. Sales imported from Care Xpress's old
 *       system carry a script number and not one linked line - 7,381 of them.
 *       Reading "no prescription_item_id" as "front shop" on those would
 *       itemise a patient's prescription in a shop queue, which is the worst
 *       thing in this file and the reason `billingMix` returns `identified`
 *       rather than a bare boolean. This is the planted fault.
 *    4. BOTH PRINTERS AGREE. The browser slip and the thermal roll are two
 *       encoders of one document; a slip that differs by which till printed it
 *       is a tax record that differs by which till printed it.
 *
 *  Run: node qa/a-bill-for-two-counters-prints-both.mjs [--plant]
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

/** Compile one module of the front end and hand back what it exports.
 *
 *  Bundled rather than transformed: `print.ts` and `deviceAgent.ts` both reach
 *  howPaid, the money formatter and each other. Nothing in either touches the
 *  DOM until something calls a printer, and nothing here does.
 */
async function load(file) {
  const built = await esbuild.build({
    entryPoints: [join(SRC, file)],
    bundle: true, write: false, format: "esm", platform: "neutral",
    loader: { ".tsx": "tsx" }, jsx: "automatic", logLevel: "silent",
    define: {
      "process.env.NODE_ENV": '"production"',
      "import.meta.env": '{"DEV":false,"PROD":true,"MODE":"production"}',
    },
  });
  return import("data:text/javascript;base64,"
    + Buffer.from(built.outputFiles[0].text, "utf8").toString("base64"));
}

const SHOP = {
  name: "Care Xpress Pharmacy Chinamano", registeredName: "CareXpress Pharmacy",
  regNo: "P/1234", address: "52 J Chinamano Ave", city: "Harare",
  phone: "+263 73 230 7400", vatNo: "10012345", tin: "2000123456",
};

const MEDICINE = "Amoxicillin 500mg";
const SHOPGOOD = "Colgate toothbrush";

/** A bag dispensed against a script, with shop goods rung onto the same bill.
 *
 *  Three medicines at $5 is the dispensary's $15; one toothbrush at $4 is the
 *  front shop's $4. Nineteen dollars, one customer, one payment.
 */
function mixedBill() {
  return {
    id: 1, sale_number: "INV47357", created_at: "2026-11-19T12:51:00Z",
    subtotal: 19, vat_amount: 0, total: 19,
    payment_method: "cash", amount_tendered: 20, change_due: 1,
    loyalty_points_earned: 0, loyalty_points_redeemed: 0, status: "paid",
    cashier_name: "Nyaradzo S", settled_by_name: "Nyaradzo S",
    terminal_id: "8", rx_number: "RX991",
    items: [
      { id: 1, product_id: 1, description: MEDICINE, quantity: 3,
        unit_price: 5, vat_rate: 0, line_total: 15, prescription_item_id: 77 },
      { id: 2, product_id: 2, description: SHOPGOOD, quantity: 1,
        unit_price: 4, vat_rate: 0, line_total: 4, prescription_item_id: null },
    ],
    tenders: [], patient: { first_name: "Nomsa", last_name: "Moyo" },
  };
}

/** The same sale as Care Xpress's old system handed it over: a script number,
 *  and not one line linked to a script line. */
function importedBill() {
  const sale = mixedBill();
  sale.items = sale.items.map((i) => ({ ...i, prescription_item_id: null }));
  sale.items[1].description = MEDICINE.replace("500", "250");
  sale.total = 19;
  return sale;
}

/** An ordinary basket of shop goods, off no script at all. */
function shopBill() {
  const sale = mixedBill();
  sale.rx_number = "";
  sale.items = [{ id: 2, product_id: 2, description: SHOPGOOD, quantity: 1,
                  unit_price: 4, vat_rate: 0, line_total: 4,
                  prescription_item_id: null }];
  sale.total = 4;
  return sale;
}

/** Every amount on a slip, as numbers, so a figure can be looked for. */
const figures = (text) =>
  [...text.matchAll(/([0-9]+\.[0-9]{2})/g)].map((m) => Number(m[1]));

async function faults() {
  const bad = [];
  const { billingMix } = await load("howPaid.ts");
  const { receiptItemRows } = await load("print.ts");
  const { receiptLines } = await load("deviceAgent.ts");

  // ---------------------------------------------------------------- 1. the mix
  const mixed = billingMix(mixedBill());
  if (!mixed.aggregated) {
    bad.push("a bill carrying three dispensed lines and a toothbrush is not "
      + "reported as one bill for two counters, so nothing downstream can "
      + "treat it as one");
  }
  if (Math.abs(mixed.rxTotal - 15) > 0.001 || Math.abs(mixed.shopTotal - 4) > 0.001) {
    bad.push(`the halves of a 15 + 4 bill come out as ${mixed.rxTotal} and `
      + `${mixed.shopTotal}`);
  }
  if (mixed.rxUnits !== 3 || mixed.shopUnits !== 1) {
    bad.push(`the halves count ${mixed.rxUnits} dispensed units and `
      + `${mixed.shopUnits} shop units, not 3 and 1`);
  }

  const imported = billingMix(importedBill());
  if (imported.identified) {
    bad.push("a sale with no linked line claims its dispensed half can be "
      + "identified");
  }
  if (imported.aggregated) {
    bad.push("AN IMPORTED SALE IS CALLED A MIXED BILL. Nothing on it says "
      + "which lines came off the script, so every medicine on it would be "
      + "printed by name on a slip handed over in a shop queue");
  }

  // ------------------------------------------------------- 2. the browser slip
  const printed = receiptItemRows(mixedBill()).lines;
  if (!printed.includes("Script charge: RX991")) {
    bad.push("the printed slip for a mixed bill does not carry the script "
      + "number, which is the only way the dispensed half can be traced");
  }
  if (!printed.includes(SHOPGOOD)) {
    bad.push("the printed slip for a mixed bill does not name the shop goods. "
      + "The customer is holding a tax invoice for money they cannot account "
      + "for, and a price query has nowhere to start");
  }
  if (printed.includes(MEDICINE)) {
    bad.push("THE PRINTED SLIP NAMES A MEDICINE. A dispensing slip is a "
      + "health record and it is read in a queue");
  }
  const onPaper = figures(printed);
  if (!onPaper.includes(15)) {
    bad.push(`the script row is priced at ${onPaper.join(", ")} and not at the `
      + "script's own 15.00");
  }
  if (onPaper.includes(19)) {
    bad.push("the script row is priced at the whole bill, 19.00, so the slip "
      + "says the scheme's script cost what the toothbrush cost as well");
  }

  // Collapsed whole where nothing may be concluded, and where somebody chose.
  for (const [what, sale] of [["an imported sale", importedBill()],
                              ["a sale marked discreet by hand",
                               { ...mixedBill(), receipt_private: true }]]) {
    const rows = receiptItemRows(sale).lines;
    if (rows.includes(MEDICINE) || rows.includes(MEDICINE.replace("500", "250"))) {
      bad.push(`${what} is itemised on the printed slip, naming a medicine`);
    }
  }
  // And an ordinary basket still prints in full. Nobody is exposed by a
  // receipt for a toothbrush.
  if (!receiptItemRows(shopBill()).lines.includes(SHOPGOOD)) {
    bad.push("an ordinary shop sale is no longer itemised at all");
  }

  // ------------------------------------------------------- 3. the thermal roll
  const roll = receiptLines(mixedBill(), SHOP, 42)
    .map((l) => l.text || "").join("\n");
  if (!roll.includes("Script charge: RX991")) {
    bad.push("the thermal roll for a mixed bill does not carry the script "
      + "number");
  }
  if (!roll.includes(SHOPGOOD.slice(0, 12))) {
    bad.push("the thermal roll for a mixed bill does not name the shop goods, "
      + "so the roll the counter actually uses withholds the one line the "
      + "customer may freely see");
  }
  if (roll.includes(MEDICINE.slice(0, 11))) {
    bad.push("THE THERMAL ROLL NAMES A MEDICINE");
  }
  // 4. The two printers agree about what the script half cost.
  const rollScript = roll.split("\n")
    .find((l) => /^\s+3 items/.test(l)) || "";
  if (!figures(rollScript).includes(15)) {
    bad.push(`the roll prices the script half at "${rollScript.trim()}", `
      + "which is not the 15.00 the browser slip prints. Two encoders of one "
      + "tax record have to agree");
  }
  return bad;
}

// The plant edits `howPaid.ts` and re-runs this file as a FRESH PROCESS. A
// module this process has already imported stays imported, and an in-process
// re-check would grade the old code and always pass. See
// `a-plant-needs-a-fresh-process`.
if (process.argv.includes("--plant")) {
  const was = readFileSync(HOWPAID, "utf8");
  const broken = was.replace(
    "aggregated: rx.length > 0 && shop.length > 0,",
    "aggregated: shop.length > 0,");
  if (broken === was) {
    console.log("FAIL  could not plant: `aggregated` is not where it was");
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
  const caught = /IMPORTED SALE IS CALLED A MIXED BILL/.test(said);
  console.log(caught
    ? "ok  planted fault caught: with `identified` dropped from the test, a "
      + "Care Xpress sale with no linked lines is treated as a mixed bill and "
      + "its medicines are itemised on paper"
    : "FAIL  the planted fault went unreported\n" + said);
  process.exit(caught ? 0 : 1);
}

const bad = await faults();
if (bad.length === 0) {
  console.log("ok  a mixed bill prints the script as one line at its own "
    + "figure and the shop goods by name, on both printers; a dispensing and "
    + "an imported sale still name nothing");
} else {
  for (const b of bad) console.log("FAIL  " + b);
  process.exit(1);
}
