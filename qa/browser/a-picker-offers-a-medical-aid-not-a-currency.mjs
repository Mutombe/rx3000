/** A medical aid picker offers societies, and loses nothing by it.
 *
 *    cd frontend
 *    npx esbuild src/schemeLabel.ts --bundle --format=esm  *      --outfile=../qa/browser/.sl.mjs --log-level=error
 *    node ../qa/browser/a-picker-offers-a-medical-aid-not-a-currency.mjs
 *
 *  WHAT IT PROTECTS. Thirty-eight rows in the live register are about
 *  fourteen societies, split by currency and mechanism - and both of those
 *  are the funder's answer:
 *
 *      "i'm tired of seeing the users asking patient if they use USD OR ZIG,
 *       and yet they have the patient's medical aid card"
 *
 *  The risk in collapsing them is that something becomes unfindable, so the
 *  search assertions below matter more than the grouping ones. Every row a
 *  society stands for must still find it by its own name, its scheme code
 *  and its fund's name.
 *
 *  AND THE FUNDER ROWS ARE NOT TOUCHED: "dont kill our funders because in
 *  the background they are the ones we will use to get the right funder".
 *  All thirty-eight still exist and still route; this is about what a person
 *  is offered.
 */
import { societyOptions } from "./.sl.mjs";

// The real register's shape, taken from the loaded dev database.
const aids = [
  { id: 5,  name: "CIMAS Medical Aid",            scheme_code: "CIMAS",        society: "Cimas Medical Aid" },
  { id: 16, name: "Cimas Usd Manual",             scheme_code: "CIMAS USD",    society: "Cimas Medical Aid" },
  { id: 28, name: "Cimas Zwl Manual",             scheme_code: "CIMAS ZWL",    society: "Cimas Medical Aid" },
  { id: 27, name: "Cimas Healthguard Biometric",  scheme_code: "CIHGZWA",      society: "Cimas Medical Aid" },
  { id: 6,  name: "First Mutual Health",          scheme_code: "FMH",          society: "First Mutual Health" },
  { id: 18, name: "Fmh Usd Manual",               scheme_code: "FMH USD",      society: "First Mutual Health" },
  { id: 20, name: "Cellmed Usd Manual",           scheme_code: "CELLMED USD",  society: "Cellmed" },
  { id: 29, name: "Cellmed Zwl Manual",           scheme_code: "CELLMED ZWL",  society: "Cellmed" },
  { id: 30, name: "Cellmed Cmed Biometric",       scheme_code: "CMEDZWA",      society: "Cellmed",
    fund_name: "Cellmed CMED", fund_currency: "ZWG" },
  // Deliberately ungrouped, which is the live state for any row nobody has
  // filed yet. It must still be offered.
  { id: 99, name: "Some New Aid",                 scheme_code: "NEW",          society: "" },
];

const o = societyOptions(aids);
const find = (label) => o.find((x) => x.label === label);
const fails = [];
const check = (what, got, want) => {
  const ok = String(got) === String(want);
  if (!ok) fails.push(`${what}: got ${got}, wanted ${want}`);
  console.log(`  ${ok ? "PASS" : "FAIL"}  ${what}  (${got})`);
};

console.log(`${aids.length} rows -> ${o.length} options\n`);
check("ten rows collapse to four societies", o.length, 4);
check("Cimas is one entry", find("Cimas Medical Aid") ? 1 : 0, 1);
check("Cimas stands for its oldest row", find("Cimas Medical Aid").value, "5");
check("First Mutual stands for its oldest row", find("First Mutual Health").value, "6");
check("Cellmed, all-variant, takes its lowest id not the alphabet",
      find("Cellmed").value, "20");
check("an ungrouped row is still offered", find("Some New Aid") ? 1 : 0, 1);
check("a multi-row entry says the aid decides",
      /the medical aid decides which/.test(find("Cimas Medical Aid").hint), true);

// THE SEARCH, which is the thing that stops this being a regression.
const s = find("Cellmed").search.toLowerCase();
check("searchable by a row's own name", s.includes("cellmed zwl manual"), true);
check("searchable by a row's scheme code", s.includes("cellmed zwl"), true);
check("searchable by the fund's own name", s.includes("cellmed cmed"), true);
const fm = find("First Mutual Health").search.toLowerCase();
check("the abbreviation finds the society", fm.includes("fmh usd manual"), true);
check("options are sorted by name", o.map(x => x.label).join("|"),
      [...o].map(x => x.label).sort((a, b) => a.localeCompare(b)).join("|"));

console.log(fails.length ? `\n${fails.length} FAILED` : "\nall checks passed");
// NO process.exit HERE. A file that exits in the middle is a file whose
// later assertions never run, and the block below is the one that matters
// most. It ran exactly once that way before this comment existed: the
// output said 'all checks passed' and stopped. See
// `a-test-after-the-runner-never-runs`. The tally is carried instead.

// ---------------------------------------------------------------------------
// A PATIENT ALREADY LINKED STAYS LINKED, AND READS AS HER SOCIETY.
//
//   "the patients that were linked correctly should stay automatically
//    linked to their funder in the BG an visually we will just see the main
//    medical aid name"
//
// This is the regression that collapsing the list nearly shipped. `Select`
// finds what to display with `options.find(o => o.value === value)`, so a
// patient on a row that is not her society's oldest matched nothing and the
// control read as "no medical aid". Twenty-four of thirty-eight rows are not
// their society's oldest.
// ---------------------------------------------------------------------------
console.log("\na patient already on a funder row:\n");
const more = [];
const check2 = (what, got, want) => {
  const ok = String(got) === String(want);
  if (!ok) more.push(`${what}: got ${got}, wanted ${want}`);
  console.log(`  ${ok ? "PASS" : "FAIL"}  ${what}  (${got})`);
};

// She is on "Fmh Usd Manual" (#18), not First Mutual Health (#6).
const onHers = societyOptions(aids, 18);
const fmh = onHers.find((x) => x.label === "First Mutual Health");
check2("her society's entry carries HER row, not the oldest", fmh.value, "18");
check2("so the control resolves her value and shows the society",
       onHers.some((x) => x.value === "18"), true);
check2("and she reads as the society, not the funder row", fmh.label,
       "First Mutual Health");
// Every other society is unaffected and still starts on its oldest row.
check2("another society still offers its oldest row",
       onHers.find((x) => x.label === "Cimas Medical Aid").value, "5");
check2("the list is still one entry per society", onHers.length, 4);
// And on a deep row of a bigger society, the same.
const onCimas = societyOptions(aids, 27);   // Cimas Healthguard Biometric
check2("a Healthguard patient reads as Cimas and keeps #27",
       `${onCimas.find((x) => x.label === "Cimas Medical Aid").value}`, "27");
// A value belonging to nothing must not corrupt the list.
const onJunk = societyOptions(aids, 99999);
check2("an unknown stored value leaves every entry on its oldest row",
       onJunk.find((x) => x.label === "First Mutual Health").value, "6");
// No value at all - adding a brand new patient.
const fresh = societyOptions(aids, "");
check2("a new patient gets the oldest row",
       fresh.find((x) => x.label === "First Mutual Health").value, "6");

// ---------------------------------------------------------------------------
// A SOCIETY STANDS FOR A ROW THAT CAN ACTUALLY CLAIM.
//
// Reported from the counter, on a patient added minutes after the picker was
// collapsed:
//
//   "FIRST MUTUAL HEALTH has no NH263 fund code. FIRST MUTUAL HEALTH ZWG
//    reaches First Mutual Health as FIRST MUTUAL HEALTH, but that fund
//    cannot carry a claim either, so this was worked out here."
//
// "The oldest row" put every new First Mutual patient on #6, which has no
// funder and no fund code at all. The pharmacy's tidiest NAME is routinely
// the row with no route behind it, because those rows predate the switch.
// ---------------------------------------------------------------------------
console.log("\nthe row a society stands for:\n");
const live = [
  { id: 6,  name: "First Mutual Health",     society: "First Mutual Health", fund_code: "" },
  { id: 7,  name: "First Mutual Health ZWG", society: "First Mutual Health", fund_code: "FMHZW" },
  { id: 18, name: "Fmh Usd Manual",          society: "First Mutual Health", fund_code: "" },
  { id: 31, name: "Fmh Gold Usd Biometric",  society: "First Mutual Health", fund_code: "FMGUZW" },
  // A wholly manual society: nothing routes, so the oldest must still stand.
  { id: 23, name: "Maisha Health Manual",    society: "Maisha Health", fund_code: "" },
  { id: 44, name: "Maisha Zwl Manual",       society: "Maisha Health", fund_code: "" },
];
const picked = societyOptions(live);
const fm2 = picked.find((x) => x.label === "First Mutual Health");
check2("a society stands for a row that can reach NH263", fm2.value, "7");
check2("and not merely the oldest, which here cannot claim",
       fm2.value !== "6", true);
check2("the oldest ROUTABLE one, not the newest", fm2.value !== "31", true);
check2("where nothing in a society routes, the oldest still stands",
       picked.find((x) => x.label === "Maisha Health").value, "23");
// And her own row still wins over both, which is the previous fix.
check2("a patient already on the unroutable row keeps it and reads as hers",
       societyOptions(live, 6).find((x) => x.label === "First Mutual Health").value,
       "6");

const total = fails.length + more.length;
console.log(total ? `\n${total} FAILED` : "\nevery check passed");
process.exit(total ? 1 : 0);
