/** A sentence beside an icon stays inside the row it was put in.
 *
 *  THE BUG, WHICH IS THE SAME BUG EVERY TIME
 *
 *  These rows are an icon and a sentence. Each one already carries
 *  `min-width: 0`, because somebody met this once and widened the outer box.
 *  But in none of them is the sentence a text node: it is a <div>, a <b>, a
 *  link or a button holding the words. THAT element is the flex item. It
 *  starts at `min-width: auto`, and a flex item will not go narrower than its
 *  own content — so the row shrank and the thing inside it did not, and the
 *  sentence painted straight out past the right-hand edge of the panel.
 *
 *  On Pay & dispense that was the funder's refusal: "Cimas Usd Manual hold a
 *  fingerprint for this member and refused this one wit—" running off into the
 *  dialog's border with no ellipsis, beside an identical row two states away
 *  that truncated perfectly. The difference was never the message.
 *
 *  WHY THIS IS MEASURED AND NOT READ
 *
 *  A first pass at this was reasoned about and reported as fixed, and the
 *  harness showed it made no difference — the metric was wrong, not the fix.
 *  `scrollWidth` and the row's own rect do not move when a child overflows,
 *  because a flex container's box is its box whatever paints outside it. Only
 *  comparing the right edge of what actually paints against the right edge of
 *  the panel finds this. So that is what runs here, in a real browser, against
 *  the real stylesheet.
 */
import {
  mkdtempSync, copyFileSync, writeFileSync, readFileSync, readdirSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { createRequire } from "node:module";

/** The browser this machine actually has one of.
 *
 *  `playwright-core` is installed here with no browser downloaded, so asking
 *  it for chromium fails with an install banner. patchright, which the
 *  browser-automation skill resolves out of an installed extension, has one.
 *  Tried in order so this keeps working if either moves.
 */
function theBrowser() {
  // SCANNED, not hardcoded. This named dscodegpt-3.24.84, which has since
  // been updated three times - so it fell through to `playwright-core`,
  // which is installed here with no browser downloaded, and the guard died
  // on an install banner instead of running. A guard that cannot start is a
  // guard that passes by never running.
  const roots = [];
  for (const base of ["C:/Users/PC/.vscode-server/extensions",
                      "C:/Users/PC/.vscode/extensions"]) {
    let dirs = [];
    try { dirs = readdirSync(base); } catch { continue; }
    dirs = dirs.filter((d) => d.startsWith("danielsanmedium.dscodegpt-"))
      .sort((a, b) => a.localeCompare(b, undefined,
        { numeric: true, sensitivity: "base" }));
    if (dirs.length) {
      roots.push(base + "/" + dirs[dirs.length - 1] + "/standalone/");
    }
  }
  roots.push("C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/");
  for (const root of roots) {
    try {
      return createRequire(root)("patchright").chromium;
    } catch { /* try the next */ }
  }
  for (const root of roots) {
    try {
      return createRequire(root)("playwright-core").chromium;
    } catch { /* try the next */ }
  }
  throw new Error("No chromium on this machine. Checked: " + roots.join(", "));
}
const chromium = theBrowser();

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const CSS = join(ROOT, "frontend", "src", "styles.css");

const LONG = "Cimas Usd Manual hold a fingerprint for this member and refused "
  + "this one without giving a score or a reason. Try the other index finger, "
  + "and wipe the sensor. The claim can still go on their bypass.";

/** Each row as it is actually written, with a sentence too long for it. */
const ROWS = [
  ["fin-verify is-refused / fin-verify-said",
   `<div class="fin-verify is-refused"><span class="fin-verify-said">
      <svg width="13" height="13"><rect width="13" height="13"/></svg>
      <span><button type="button" class="fin-said-more">${LONG}</button></span>
    </span><button class="btn small secondary">Take it again</button></div>`],
  ["fin-verify is-unchecked",
   `<div class="fin-verify is-unchecked"><span class="fin-verify-said">
      <svg width="13" height="13"><rect width="13" height="13"/></svg>
      <span>${LONG}</span></span></div>`],
  ["cr-loose-said",
   `<div class="cr-loose-said"><svg width="18" height="18"><rect width="18" height="18"/></svg>
      <div><b>${LONG}</b></div></div>`],
  ["cc-said",
   `<div class="cc-said"><svg width="17" height="17"><rect width="17" height="17"/></svg>
      <a href="#">${LONG}</a></div>`],
  ["ca-finding-said",
   `<div class="ca-finding-said"><svg width="18" height="18"><rect width="18" height="18"/></svg>
      <div>${LONG}</div></div>`],
  ["cm-said",
   `<div class="cm-said"><b class="cm-amount">$30.00</b><a href="#">${LONG}</a></div>`],
  ["dl-said", `<span class="dl-said"><span>${LONG}</span></span>`],
  ["sig-does", `<div class="sig-does"><div>${LONG}</div></div>`],
  ["bpd-fact", `<div class="bpd-fact"><div>${LONG}</div></div>`],
  ["note-main", `<div class="note-main"><div>${LONG}</div></div>`],
  ["dupe-what", `<div class="dupe-what"><div>${LONG}</div></div>`],
];

/** The panel widths these are read at: a counter screen and a laptop. */
const WIDTHS = [380, 520];

function page(css) {
  const probes = ROWS.flatMap(([what, html]) =>
    WIDTHS.map((w) =>
      `<div class="probe" style="width:${w}px" data-what="${what} @${w}">${html}</div>`))
    .join("\n");
  return `<!doctype html><html><head><meta charset="utf-8"><style>${css}</style>
    <style>body{margin:0;padding:8px}.probe{border:1px solid #888;padding:8px;margin:8px 0}</style>
    </head><body>${probes}</body></html>`;
}

async function measure(css) {
  const dir = mkdtempSync(join(tmpdir(), "rx-trunc-"));
  const file = join(dir, "harness.html");
  writeFileSync(file, page(css), "utf8");
  // `channel: "chromium"` - the bundled headless shell is not downloaded on
  // this machine, which is the other half of why this could not start.
  const browser = await chromium.launch({
    headless: true, channel: "chromium",
    args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  try {
    const tab = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    await tab.goto(pathToFileURL(file).href, { waitUntil: "load" });
    return await tab.evaluate(() => {
      const out = [];
      for (const probe of document.querySelectorAll(".probe")) {
        const box = probe.getBoundingClientRect();
        let worst = -9999, by = "", widest = 0, fat = "";
        for (const el of probe.querySelectorAll("*")) {
          const r = el.getBoundingClientRect();
          if (r.width === 0) continue;
          const past = Math.round(r.right - box.right);
          if (past > worst) { worst = past; by = el.className || el.tagName; }
          // AND NOTHING MAY BE WIDER THAN THE PANEL, which is the check that
          // tells a truncation from a hard cut. An ancestor with
          // `overflow: hidden` hides a sentence that is still 1104px wide in
          // a 498px row — nothing paints outside, and the words are sliced
          // mid-letter with no ellipsis, because the element that carries the
          // ellipsis never reached a width where it had anything to do. That
          // is the exact thing that was reported, and measuring only what
          // paints outside would call it fixed.
          if (r.width > widest) {
            widest = Math.round(r.width);
            fat = el.className || el.tagName;
          }
        }
        // AND WHATEVER IS BEING CUT MUST BE THE THING THAT SHOWS AN ELLIPSIS.
        //
        // This is the check that matches what was reported. An ancestor with
        // `overflow: hidden` and no `text-overflow` hides the spill, so
        // nothing paints outside and nothing is wider than the panel - and
        // the sentence is still sliced mid-letter, "refused this one wit",
        // because the element that would have drawn the ellipsis never got
        // narrow enough to draw one. Both of the cheaper measurements above
        // call that fixed. This one does not.
        const cutWithoutEllipsis = [];
        for (const el of probe.querySelectorAll("*")) {
          if (el.scrollWidth <= el.clientWidth + 1 || el.clientWidth === 0) continue;
          const style = getComputedStyle(el);
          if (style.textOverflow !== "ellipsis") {
            cutWithoutEllipsis.push({
              el: el.className || el.tagName,
              shows: Math.round(el.clientWidth),
              holds: Math.round(el.scrollWidth),
            });
          }
        }
        out.push({ what: probe.dataset.what, past: worst, by,
                   panel: Math.round(box.width), widest, fat,
                   cutWithoutEllipsis });
      }
      return out;
    });
  } finally {
    await browser.close();
  }
}

/** Past the panel's own padding is fine; past its edge is the bug. */
const ALLOWED = 0;

async function faults(css) {
  const bad = [];
  for (const r of await measure(css)) {
    if (r.past > ALLOWED) {
      bad.push(`${r.what}: paints ${r.past}px past the right edge of its `
             + `panel, by <${r.by}>. The sentence runs into the border.`);
    }
    if (r.widest > r.panel) {
      bad.push(`${r.what}: <${r.fat}> is ${r.widest}px inside a ${r.panel}px `
             + `panel. Even where an ancestor clips it, the words are cut `
             + `mid-letter with no ellipsis - the element carrying the `
             + `ellipsis never reaches a width where it has anything to do.`);
    }
    for (const cut of r.cutWithoutEllipsis) {
      bad.push(`${r.what}: <${cut.el}> shows ${cut.shows}px of ${cut.holds}px `
             + `and has no text-overflow, so the sentence is cut mid-letter `
             + `with nothing to say it continues.`);
    }
  }
  return bad;
}

const css = readFileSync(CSS, "utf8");

if (process.argv.includes("--plant")) {
  // Take the child-shrink away and prove this notices. Both rules go: the
  // family one, and the one on the row that was actually reported, whose
  // child is `white-space: nowrap` and so cannot wrap its way out of trouble.
  const broken = css
    .replace(/^\.cr-loose-said > \*,[\s\S]*?\{ min-width: 0; \}$/m,
             "/* the family fix removed */")
    .replace(".fin-verify-said > span { min-width: 0; overflow: hidden; }",
             "/* the reported fix removed */");
  if (broken === css) {
    console.log("PLANT NOT APPLIED - the rule this plants against has moved");
    process.exit(1);
  }
  const bad = await faults(broken);
  if (!bad.length) {
    console.log("PLANT NOT CAUGHT - every row stayed inside without the fix");
    process.exit(1);
  }
  console.log("plant caught:");
  console.log("   " + bad[0]);
  process.exit(0);
}

const bad = await faults(css);
if (!bad.length) {
  console.log(`ok   ${ROWS.length} sentence rows stay inside their panel at `
            + `${WIDTHS.join("px and ")}px`);
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
