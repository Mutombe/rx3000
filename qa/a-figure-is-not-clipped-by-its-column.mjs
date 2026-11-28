/*  A FIGURE IS NOT CLIPPED BY THE COLUMN IT SITS IN
 *
 *  The bill in Pay & Dispense has totals that OPEN on the lines they are made
 *  of, so each one is a button where a plain figure used to be. To read as
 *  that figure rather than as a button parked in a definition list, the button
 *  cancels its own padding with a negative margin:
 *
 *      .fin-figure { padding: 1px 4px; margin: -1px -4px; }
 *
 *  Its `dd` is right-aligned and the column it is in is `overflow-x: clip`,
 *  because each column of that dialog scrolls on its own. So the button's box
 *  ended 4px past the column's content edge and those 4px - the right-hand
 *  border and the rounded corner - were cut off. Reported from the counter:
 *  "why is the far right end of [The bill / Lines / Gross / On the aid /
 *  PSMAS pays] cut/clipped".
 *
 *  "Lines" is plain text and bleeds nothing, so it was never clipped, which is
 *  how the report named exactly the rows that are buttons.
 *
 *  MEASURED ON THE REAL DIALOG, not in a harness. A harness built from the
 *  same stylesheet would have agreed with whatever I believed about the
 *  ancestor chain, and the chain is the whole of this bug: the clip comes from
 *  a rule on the GRANDPARENT. So this logs in, loads a script, opens Finish,
 *  and compares each figure's own right edge against the clipping box's.
 *
 *  Needs the app on 5180 and an API it can reach.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const WEB = process.env.RX_WEB ?? "http://localhost:5180";
const API = process.env.RX_API ?? "http://localhost:8177";
const WIDTH = Number(process.env.RX_WIDTH ?? 1366);
const HEIGHT = 768;

/*  Sub-pixel is not a finding; a border that is cut is. The border is 1px, so
 *  anything reaching a whole pixel past the clip edge loses something real. */
const SLACK = 0.75;

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const ctx = await browser.newContext({ viewport: { width: WIDTH, height: HEIGHT } });
await ctx.addInitScript((api) => { window.__RX5000_SERVER__ = api; }, API);
const page = await ctx.newPage();

const token = await fetch(`${API}/api/auth/login`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ username: "admin", password: "admin123" }),
}).then((r) => r.json()).then((d) => d.access_token).catch(() => null);

const say = (s = "") => console.log(s);

if (!token) {
  say("a figure is not clipped by its column");
  say();
  say(`  the API at ${API} did not answer a login, so nothing was measured.`);
  say("  Start it and run this again.");
  await browser.close();
  process.exit(2);
}

/*  A script to open. Asked of the API rather than written down here, because
 *  a hard-coded id is a guard that stops running the day that row goes. */
const scripts = await fetch(`${API}/api/prescriptions?limit=60`, {
  headers: { Authorization: `Bearer ${token}` },
}).then((r) => r.json()).catch(() => []);
const open = (Array.isArray(scripts) ? scripts : []).filter(
  (r) => ["pending", "active", "partially_dispensed"].includes(r.status)
         && (r.items || []).length);

if (!open.length) {
  say("a figure is not clipped by its column");
  say();
  say("  no script on this API can be opened in the console, so the dialog");
  say("  this measures cannot be reached. Nothing was measured.");
  await browser.close();
  process.exit(2);
}

await page.goto(WEB, { waitUntil: "domcontentloaded" });
await page.evaluate((t) => {
  localStorage.setItem("rx5000_token", t);
  localStorage.setItem("rx5000_assistant_dock_seen", "1");
}, token);

say(`a figure is not clipped by its column   (at ${WIDTH}x${HEIGHT})`);
say();

const wrong = [];
let measured = 0;
let reached = 0;

for (const script of open.slice(0, 6)) {
  await page.goto(`${WEB}/dispense?rx=${script.id}`,
                  { waitUntil: "networkidle", timeout: 25000 });

  /*  Finish is behind a button on the console. Found by its accessible name
   *  rather than a class, so a restyle does not silently stop this running. */
  const finish = page.getByRole("button", { name: /pay\s*&\s*dispense|finish/i });
  if (!(await finish.count())) continue;
  try {
    await finish.first().click({ timeout: 4000 });
  } catch { continue; }

  const bill = page.locator(".disp-finish .fin-figure");
  try {
    await bill.first().waitFor({ state: "visible", timeout: 6000 });
  } catch { continue; }
  reached += 1;

  /*  THE CLIPPING BOX IS THE NEAREST ANCESTOR THAT CLIPS, and it has to be
   *  found by asking the browser rather than by naming a selector - that is
   *  the part of this bug a harness cannot reproduce. `overflow-x: clip`
   *  clips at the PADDING box, so that is the edge compared against. */
  const found = await page.evaluate((slack) => {
    const out = [];
    for (const el of document.querySelectorAll(".disp-finish .fin-figure")) {
      let box = el.parentElement;
      while (box && box !== document.body) {
        const ov = getComputedStyle(box).overflowX;
        if (ov === "clip" || ov === "hidden" || ov === "auto"
            || ov === "scroll") break;
        box = box.parentElement;
      }
      if (!box || box === document.body) continue;
      const style = getComputedStyle(box);
      const edge = box.getBoundingClientRect().right
                   - parseFloat(style.borderRightWidth || "0");
      const over = el.getBoundingClientRect().right - edge;
      out.push({
        label: (el.closest("dd")?.previousElementSibling?.textContent
                || el.textContent || "").trim().slice(0, 28),
        box: box.className || box.tagName.toLowerCase(),
        over: Math.round(over * 100) / 100,
        bad: over > slack,
      });
    }
    return out;
  }, SLACK);

  for (const f of found) {
    measured += 1;
    if (f.bad) {
      wrong.push(`${f.label || "a figure"} reaches ${f.over}px past the right `
                 + `edge of .${String(f.box).split(" ")[0]}, which clips it. `
                 + `The border and the rounded corner are cut off.`);
    }
  }
  say(`  ok   rx ${script.id}`.padEnd(24)
      + `${found.length} figure(s), worst ${
        found.reduce((m, f) => Math.max(m, f.over), -99)}px`);
  if (wrong.length) break;
}

await browser.close();

if (!reached) {
  say();
  say("  Pay & Dispense did not open on any script tried, so nothing was");
  say("  measured. That is not a pass.");
  process.exit(2);
}

if (wrong.length) {
  say();
  say(`FAIL  ${wrong.length} figure(s) cut off by the column they sit in`);
  say();
  for (const w of wrong) say("  " + w);
  say();
  process.exit(1);
}

say();
say(`ok  every figure sits inside the box that clips it. `
    + `${measured} measured on ${reached} script(s).`);
