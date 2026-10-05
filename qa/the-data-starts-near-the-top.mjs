/**
 * A list screen shows its list, not its title.
 *
 * WHAT THIS IS ABOUT
 *
 * Everything above the first row is the cost of finding out what the page is
 * before you can read what is on it — and on a list screen that question was
 * already answered by the sidebar before the page opened. Measured, the head
 * cost 89px and put the first patient 177px down a 900px screen: a fifth of
 * the view spent confirming something somebody already knew. It is 127px now,
 * from trimming the head and then the card around the table.
 *
 * Nothing was removed. The title, the count and the sentence under it all
 * still say what they said; they sit closer together, and the title is a
 * confirmation rather than an announcement.
 *
 * WHAT THIS CHECKS
 *
 *   How far down the first row of data sits, on a realistic list page, at a
 *   realistic window size. A ceiling rather than an exact number, because
 *   somebody adding a filter bar should be able to, and somebody adding
 *   twenty pixels of air to a shared head should have to argue for it.
 *
 *   AND THAT THE DETAIL PAGE'S ACTIONS STILL SIT LEVEL WITH THE NAME. That
 *   alignment was tuned by hand against a 28px title; the first trim moved
 *   the title and left the buttons 13px low, which nobody would have reported
 *   and everybody would have seen.
 *
 * Run: node qa/the-data-starts-near-the-top.mjs [--plant]
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const CSS = readFileSync(
  join(HERE, "..", "frontend", "src", "styles.css"), "utf8");
const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/"
  + "chromium_headless_shell-1228/chrome-headless-shell-win64/"
  + "chrome-headless-shell.exe";

/** The furthest down the page the first row may begin, at 1440x900. */
const CEILING = 132;

const LIST = `<main class="main" style="padding:24px">
  <header class="page-head tone-person">
    <div class="page-head-said">
      <h1>Patients<span class="page-count">1,284</span></h1>
      <div class="sub">Everyone this pharmacy has dispensed to, and who they
        are covered by</div>
    </div>
    <div class="page-actions">
      <button class="btn secondary">Import</button>
      <button class="btn secondary">Export</button>
      <button class="btn primary">New patient</button>
    </div>
  </header>
  <div class="card"><table class="dt">
    <thead><tr><th>Name</th><th>Cover</th></tr></thead>
    <tbody><tr id="first"><td>Nomsa Moyo</td><td>PSMAS</td></tr></tbody>
  </table></div></main>`;

const RECORD = `<main class="main" style="padding:24px">
  <div class="page-head rp-head">
    <div class="rp-ident">
      <div class="eyebrow tone-person">Patient</div>
      <h1 id="name">Nomsa Moyo</h1>
      <div class="sub">Dispensed to 14 times</div>
      <dl class="rp-meta"><div><dt>Profile</dt><dd class="mono">PT26090073</dd></div></dl>
    </div>
    <div class="page-actions"><button class="btn secondary" id="act">New script</button></div>
  </div></main>`;

async function faults({ plant } = {}) {
  const bad = [];
  const browser = await chromium.launch({ executablePath: SHELL });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const extra = plant
    // What a generous shared head costs, which is how it got there the first
    // time: nobody adds eighty pixels, everybody adds eight.
    ? "<style>.page-head { padding-bottom: 28px; margin-bottom: 28px; }"
      + ".page-head h1 { font-size: 28px; }</style>"
    : "";
  try {
    await page.setContent(
      `<!doctype html><meta charset=utf-8><style>${CSS}</style>${extra}${LIST}`);
    const top = await page.evaluate(() =>
      Math.round(document.getElementById("first").getBoundingClientRect().top));
    if (top > CEILING) {
      bad.push(`the first row of a list sits ${top}px down a 900px screen, `
        + `past the ${CEILING}px this product holds itself to. Everything above `
        + `it is the cost of confirming what the page is, and the sidebar `
        + `already said`);
    }

    await page.setContent(
      `<!doctype html><meta charset=utf-8><style>${CSS}</style>${extra}${RECORD}`);
    const drift = await page.evaluate(() => {
      const mid = (id) => {
        const r = document.getElementById(id).getBoundingClientRect();
        return r.top + r.height / 2;
      };
      return Math.round(mid("act") - mid("name"));
    });
    if (Math.abs(drift) > 2) {
      bad.push(`on a record page the actions sit ${drift}px off the centre of `
        + `the name. That padding is tuned against the title's size, so it has `
        + `to move when the title does`);
    }
  } finally {
    await browser.close();
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const bad = await faults({ plant: true });
  const caught = bad.some((b) => /first row of a list sits/.test(b));
  console.log(caught
    ? "ok  planted fault caught: a head given back the air it used to carry, "
      + "which pushes the first row below the line this product holds"
    : "FAIL  a head that buries the data went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = await faults();
if (!bad.length) {
  console.log(`ok  the first row of a list sits within ${CEILING}px of the top `
    + `of the page, and a record page's actions sit level with its name`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s)\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
