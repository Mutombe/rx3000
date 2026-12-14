/** The receiving screen, as it really draws, beside the transfer screen.
 *
 * WHY THIS NO LONGER RECONSTRUCTS THE PAGE.
 *
 * It used to build both screens out of their own files' class vocabulary and
 * measure the two. Every number came back identical - 16px of card padding,
 * 12px radius, a 12-column row, 40px fields, 12px labels - and the conclusion
 * drawn from that was that the two pages already matched. They did not. What
 * the reconstruction could not show was everything a page is besides its
 * primitives: a head with no icon, a count chip that was an empty grey pill
 * from the moment the screen opened, four fields at four different widths, the
 * one button buried inside the form's own card, a bin a thousand pixels from
 * the thing it undoes, and nothing at all below the fold.
 *
 * So this drives the running app. It needs the dev stack, exactly as
 * qa/label-fits.mjs does:
 *
 *   backend:  python -E -m uvicorn app.main:app --port 8177   (from backend/)
 *   frontend: VITE_API_BASE=http://127.0.0.1:8177 npx vite build && \
 *             npx vite preview --port 5180                    (from frontend/)
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const UI = "http://localhost:5180";

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
const broke = [];
page.on("pageerror", (e) => broke.push(String(e).slice(0, 160)));

await page.goto(`${UI}/login`);
await page.waitForTimeout(1400);
const boxes = await page.locator("input").all();
await boxes[0].fill("kdeshe");
await boxes[1].fill("rx5000staff");
await page.keyboard.press("Enter");
await page.waitForTimeout(2800);

/** The assistant dock floats over the bottom right of every screen. It is not
 *  this page and it covers the foot of it. */
const clear = () => page.evaluate(() => {
  for (const el of document.querySelectorAll("div")) {
    if (el.className && /asst|assistant/i.test(String(el.className))
        && el.getBoundingClientRect().width > 300) { el.style.display = "none"; }
  }
});

await page.goto(`${UI}/receive`);
await page.waitForTimeout(2400);
await clear();

const arrival = await page.evaluate(() => {
  const head = document.querySelector(".page-head, .page > :first-child");
  const h1 = document.querySelector("h1");
  const cards = [...document.querySelectorAll(".card")];
  const row = document.querySelector(".form-row");
  const fields = row ? [...row.querySelectorAll(":scope > .field")] : [];
  // A `Figure` that has not resolved renders `.skel`. On arrival nothing is
  // booked, so a skeleton in the head is one waiting on an ACT, not on a
  // server - which is a permanent grey box beside the title.
  const skeletonsInHead = head ? head.querySelectorAll(".skel").length : 0;
  return {
    titleHasIcon: !!h1?.querySelector("svg"),
    skeletonsInHead,
    cards: cards.length,
    hasFoot: !!document.querySelector(".sheet-foot"),
    footIsLast: cards.length > 0
      && !!cards[cards.length - 1]?.classList.contains("sheet-foot"),
    fieldWidths: fields.map((f) => Math.round(f.getBoundingClientRect().width)),
    primaryButtons: document.querySelectorAll(".btn.primary").length,
    tallestCardBottom: Math.round(Math.max(0,
      ...cards.map((c) => c.getBoundingClientRect().bottom))),
  };
});

await page.screenshot({ path: join(ROOT, "qa", "_real_receive.png"),
                        fullPage: true });

/* --- and the page it is meant to read like ------------------------------- */
await page.goto(`${UI}/branches/transfers/new`);
await page.waitForTimeout(2200);
await clear();
const reference = await page.evaluate(() => {
  const h1 = document.querySelector("h1");
  const cards = [...document.querySelectorAll(".card")];
  return {
    titleHasIcon: !!h1?.querySelector("svg"),
    cards: cards.length,
    hasFoot: !!document.querySelector(".sheet-foot"),
    footIsLast: !!cards[cards.length - 1]?.classList.contains("sheet-foot"),
  };
});

console.log(JSON.stringify({ arrival, reference, broke }, null, 1));

const bad = [];
if (broke.length) bad.push(`the page threw: ${broke[0]}`);

if (!arrival.titleHasIcon)
  bad.push("the receiving title has no icon, and the page it is meant to read "
    + "like does");
if (arrival.skeletonsInHead > 0)
  bad.push(`${arrival.skeletonsInHead} skeleton(s) in the head on a screen `
    + "where nothing has been asked for yet - a grey box waiting on an act "
    + "rather than on a server reads as a component that failed");
if (!arrival.hasFoot || !arrival.footIsLast)
  bad.push("the one act on the screen is not in a foot of its own, so a "
    + "primary button reads as belonging to the form row above it");
if (!reference.hasFoot)
  bad.push("the reference page has lost its foot card, so this harness is "
    + "measuring against something that has itself changed shape");

/* EVEN WIDTHS. Four questions of one kind, in one row. They were 4 / 3 / 3 / 2
   of a twelve-column grid, with a hint under the third making that column
   taller than its neighbours as well. */
const w = arrival.fieldWidths;
if (w.length >= 4) {
  const spread = Math.max(...w) - Math.min(...w);
  if (spread > 8)
    bad.push(`the delivery row's fields are ${w.join(" / ")}px - ${spread}px `
      + "between the widest and the narrowest, with nothing on the screen "
      + "saying why");
}

if (bad.length) {
  bad.forEach((b) => console.log("  BAD: " + b));
  await browser.close();
  process.exit(1);
}
await browser.close();
console.log("shot: " + join(ROOT, "qa", "_real_receive.png"));
