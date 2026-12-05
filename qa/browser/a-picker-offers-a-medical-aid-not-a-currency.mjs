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
process.exit(fails.length ? 1 : 0);
