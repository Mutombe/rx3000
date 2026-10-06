/**
 * A button that fetches a file says so while it is fetching it.
 *
 * WHAT WENT WRONG
 *
 * Nine places fetched a file and every one of them did it the same way:
 * `await api.blob(...)`, build a link, click it. Awaited in silence.
 *
 * Most of those buttons were `BusyButton`, which holds the promise and turns
 * while it is unresolved, so they were covered without anybody thinking about
 * it. Two were not:
 *
 *   The export dropdown. `download(format)` is called from a plain
 *   `<button role="menuitem">` inside the menu, and the `BusyButton` wrapping
 *   the control wraps the TOGGLE — so choosing Excel started a fetch with no
 *   busy state anywhere on the screen.
 *
 *   The unpaid-scripts download, a plain `<button>` with an icon.
 *
 * A spreadsheet of fourteen thousand patients takes seconds to build on the
 * server. For those seconds nothing moved, so the only reasonable conclusion
 * is that the button is broken and the reasonable response is to press it
 * again — which asks the server to build the whole thing twice.
 *
 * WHAT THIS CHECKS
 *
 * Every `api.blob` call in the product goes through `fetchFile`, which puts it
 * in the downloads list, or sits inside a `BusyButton` that turns while it
 * runs. Read from the source, because the fault is a few seconds of nothing
 * happening and no test that waits for a page to settle will ever see it.
 *
 * Run: node qa/a-download-says-it-is-working.mjs [--plant]
 */
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");

/** The one place allowed to fetch a blob by hand: the thing that does it for
 *  everybody else, and its own fallback for when no provider is above it. */
const ALLOWED = new Set(["downloads.tsx"]);

/** Files whose fetch is covered some other way, with the mechanism named.
 *
 *  These do not DOWNLOAD: they open the file in a tab or send it to a roll
 *  printer, so an entry in the downloads list would be a lie about what
 *  happened. What they owe the reader is a busy state on the control, and each
 *  one carries its own flag — named here, so that removing a flag makes this
 *  exemption false and the guard fails.
 *
 *  I had four more files in this list on the strength of "it probably uses
 *  BusyButton", and when I checked, all four were a plain `<button>` fetching
 *  a file in silence. An exemption nobody verified is worse than no guard: it
 *  reports green over the exact fault it was written to catch. */
const COVERED = {
  "SigInput.tsx": "sheeting, and the label reads Preparing…",
  "Compliance.tsx": "opening, per document id",
  "ComplianceDocument.tsx": "opening",
  "Dispense.tsx": "printing, for the claim copy and the script",
};

function sources(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sources(full));
    else if (/\.tsx?$/.test(entry.name)) out.push(full);
  }
  return out;
}

function faults(extra) {
  const bad = [];
  for (const file of sources(SRC)) {
    const name = file.split(/[\\/]/).pop();
    if (ALLOWED.has(name)) continue;

    let src = readSource(file);
    if (name === "ClaimQueries.tsx" && extra) src += extra;

    const calls = (src.match(/api\.blob\s*\(/g) || []).length;
    if (!calls) continue;
    const where = file.split(/[\\/]src[\\/]/)[1].replace(/\\/g, "/");

    // Exempt only while the flag it claims to use is really there.
    const flag = COVERED[name];
    if (flag) {
      const state = flag.split(",")[0].trim();
      if (src.includes(`const [${state},`)) continue;
      bad.push(`${where}  is exempt here because it uses \`${state}\` to say `
        + `it is working, and that state is gone. Either restore it or drop `
        + `the exemption — an exemption nobody verified reports green over the `
        + `very fault it was written to catch`);
      continue;
    }

    bad.push(`${where}  fetches a file ${calls} time(s) with \`api.blob\` and `
      + `nothing says it is working. A spreadsheet takes seconds to build, so `
      + `the screen does nothing and the button looks broken — and the `
      + `reasonable response to a broken button is to press it again, which `
      + `asks the server to build the whole thing twice. Use \`fetchFile\` `
      + `from downloads.tsx, which puts it in the list, or put the fetch `
      + `inside a BusyButton and record it in BUSY_BUTTON here`);
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const planted = `
async function grab() {
  const file = await api.blob("/api/claiming/query-list/sheet");
  const link = document.createElement("a");
  link.click();
}
`;
  const bad = faults(planted);
  const caught = bad.some((b) => b.includes("ClaimQueries.tsx"));
  console.log(caught
    ? "ok  planted fault caught: a file fetched by hand, with nothing on the "
      + "screen saying so — which is the shape that made the export button "
      + "look broken"
    : "FAIL  a silent download went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  every download either joins the downloads list or sits in "
    + "a button that turns while it runs");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} silent download(s)\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
