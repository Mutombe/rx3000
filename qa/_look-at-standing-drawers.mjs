/** The standing-drawers warning on the shifts page, shut and open.
 *
 * Read off Shifts.tsx: the banner is `.st-note.is-bad.st-standing`, the
 * sentence is a `.st-standing-toggle` button where there is a list to open,
 * and the list is `.st-standing-list` rendered as a SIBLING AFTER it - which
 * is what `.st-standing:has(+ .st-standing-list)` keys the joined-box
 * geometry on. Drawing the list inside the banner would make that rule miss
 * and the harness would show square corners the product never has.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

const WARN = `<svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><path d="M8 1L15 14H1z"/></svg>`;
const CARET = `<svg width="11" height="11" viewBox="0 0 16 16"><path d="M3 6l5 5 5-5" stroke="currentColor" stroke-width="2.5" fill="none"/></svg>`;

/* The real sentence, from `_standing_says` on the server. */
const SAYS = "5 drawers have been open since earlier days, the oldest for "
  + "19.2 days, so the takings below span all of them.";

const drawers = [
  ["Ethel Bare", "1", 17, "24 Nov 2026, 18:08"],
  ["Vanessa Tokonyai", "1", 37, "11 Dec 2026, 15:09"],
  ["Nyaradzo Sandalamu", "1", 38, "11 Dec 2026, 15:44"],
  ["Takudzwa Mahachi", "1", 40, "13 Dec 2026, 18:32"],
  ["Plaxedes Ndhlalambi", "1", 41, "13 Dec 2026, 22:31"],
];

const banner = (open) => `
<div class="st-note is-bad st-standing">
  ${WARN}
  <span class="st-standing-says">
    <button type="button" class="st-standing-toggle" aria-expanded="${open}">
      ${SAYS}${CARET}
    </button>
    <span class="hint-dot" aria-hidden="true">i</span>
  </span>
</div>
${open ? `<div class="st-standing-list" id="st-standing-list">
  ${drawers.map(([who, till, run, when]) => `<div class="st-standing-row">
    <span><b>${who}</b> · till ${till} · run ${run}</span>
    <span class="muted">open since ${when}</span>
    <button class="btn ghost sm">Count it</button>
  </div>`).join("")}
</div>` : ""}`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:var(--bg,#eceef1);padding:20px;font-family:system-ui,sans-serif}
.wrap{width:760px}
.after{padding:10px 0;color:#667;font-size:13px}</style>
</head><body><div class="wrap">
  <div id="shut">${banner(false)}<div class="after">Takings for the day would start here.</div></div>
  <div id="open">${banner(true)}<div class="after">Takings for the day would start here.</div></div>
</div></body></html>`;

const out = join(ROOT, "qa", "_standing.html");
writeFileSync(out, html);

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage({ viewport: { width: 820, height: 620 } });
await page.goto("file:///" + out.replace(/\\/g, "/"));

const measured = await page.evaluate(() => {
  const read = (id) => {
    const scope = document.getElementById(id);
    const banner = scope.querySelector(".st-standing");
    const list = scope.querySelector(".st-standing-list");
    const toggle = scope.querySelector(".st-standing-toggle");
    const cs = getComputedStyle(banner);
    const ts = getComputedStyle(toggle);
    return {
      listRows: list ? list.querySelectorAll(".st-standing-row").length : 0,
      bannerRadius: cs.borderBottomLeftRadius,
      bannerMarginBottom: cs.marginBottom,
      toggleBorder: ts.borderBottomWidth,
      toggleBackground: ts.backgroundColor,
      toggleFontSize: ts.fontSize,
      sentenceFontSize: getComputedStyle(
        scope.querySelector(".st-standing-says")).fontSize,
      bannerHeight: Math.round(banner.getBoundingClientRect().height),
      wholeHeight: Math.round(
        (list ? list.getBoundingClientRect().bottom
              : banner.getBoundingClientRect().bottom)
        - banner.getBoundingClientRect().top),
    };
  };
  return { shut: read("shut"), open: read("open") };
});

console.log(JSON.stringify(measured, null, 1));

const bad = [];
if (measured.shut.listRows !== 0) bad.push("the list is drawn while shut");
if (measured.open.listRows !== 5) bad.push("the open list lost rows");
// Shut, the banner is a box on its own and keeps all four corners.
if (measured.shut.bannerRadius === "0px")
  bad.push("shut, the banner still has the squared-off bottom it only wants "
           + "when a list is joined to it");
// Open, it joins the list, so the bottom corners square off.
if (measured.open.bannerRadius !== "0px")
  bad.push("open, the banner keeps its rounded bottom and does not join the list");
// The handle must not look like a button inside the banner.
if (measured.open.toggleBorder !== "0px") bad.push("the handle has a border");
if (!/rgba\(0, 0, 0, 0\)|transparent/.test(measured.open.toggleBackground))
  bad.push("the handle has a background of its own");
if (measured.open.toggleFontSize !== measured.open.sentenceFontSize)
  bad.push("the handle does not read at the sentence's own size");

/* CLOSED BY DEFAULT, which no rendering can show.
 *
 * The harness draws both states from its own constants, so it would look
 * exactly like this whichever way the page starts. The requirement was
 * "closed by default", and the only place that fact exists is the initial
 * state in Shifts.tsx - so that is what is read. */
const SRC = readFileSync(join(ROOT, "frontend/src/pages/Shifts.tsx"), "utf8");
if (!/const \[standingOpen, setStandingOpen\] = useState\(false\)/.test(SRC))
  bad.push("the standing list no longer starts closed");
if (!/standing\.drawers\.length > 1 && standingOpen/.test(SRC))
  bad.push("the list is no longer gated on the accordion being open");
/* The hint must stay OUT of the handle: a button inside a button cannot be
   reached by keyboard and the outer one eats the click. */
/* Written first as "no InfoHint within 400 characters of the toggle", which
   fired on the CORRECT code: the hint is a sibling and sits right after the
   button's closing tag. A proxy for the rule is not the rule. What is being
   asserted is that the button CLOSES before the hint opens, so that is what
   is measured. */
const toggleAt = SRC.indexOf("st-standing-toggle");
const closesAt = SRC.indexOf("</button>", toggleAt);
const hintAt = SRC.indexOf("<InfoHint", toggleAt);
if (toggleAt >= 0 && hintAt >= 0 && closesAt >= 0 && hintAt < closesAt)
  bad.push("the hint has moved inside the toggle button, where it cannot be "
           + "reached by keyboard and the outer button eats its click");

await page.screenshot({ path: join(ROOT, "qa", "_standing.png"), fullPage: true });
await browser.close();

if (bad.length) { bad.forEach((b) => console.log("  BAD: " + b)); process.exit(1); }
console.log("shot: " + join(ROOT, "qa", "_standing.png"));
