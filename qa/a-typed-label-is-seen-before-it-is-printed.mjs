/** Somebody typing a label can see the sticker they are typing.
 *
 *  WHAT WAS REPORTED
 *
 *  "I don't understand the Freetype label modal, it's not done well and looks
 *  confusing, how does it even work, does it even work?"
 *
 *  It did work. Everything behind it worked: the labels were kept, the
 *  pharmacy's details went on, the roll printed. What the screen showed was
 *  sixteen identical empty boxes, ten of them below the last one anybody would
 *  ever use, a dialog that scrolled on a 1366x768 counter screen so Print was
 *  under the fold, and nowhere on it any representation of the sticker. The
 *  one question a person typing a label has is what will come off the roll,
 *  and the dialog did not answer it.
 *
 *  A feature that works and cannot be understood is not a feature that works.
 *
 *  WHAT THIS CHECKS, in the real dialog:
 *
 *    * the sticker is on screen, and carries the lines that were typed, in
 *      order;
 *    * the first line is shown bold, because it prints bold. It was not:
 *      `.ft-line:first-child` never matched anything, since the first child of
 *      the lines column is the Called field, so line one was drawn at weight
 *      400 and printed at 700 and nobody could see the difference until it was
 *      on a box;
 *    * the dialog does not scroll at the size a counter screen is, with a
 *      short label AND with all sixteen lines of the sticker typed;
 *    * and no more empty boxes are drawn than there is reason to draw.
 *
 *  Run:  node qa/a-typed-label-is-seen-before-it-is-printed.mjs [--plant]
 *        (needs the app built and served on 5180, and the API on 8000)
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync } from "node:fs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
  + "chrome-headless-shell-win64/chrome-headless-shell.exe";
const WEB = process.env.RX_BASE || "http://localhost:5180";
const API = process.env.RX_API || "http://localhost:8000";
const plant = process.argv.includes("--plant");

const TYPED = [
  "AMOXICILLIN 500mg CAPS",
  "Take ONE capsule three times a day",
  "Complete the course",
];

const token = readFileSync("C:/Users/PC/AppData/Local/Temp/tok.txt", "utf8").trim();
const faults = [];

const browser = await chromium.launch({ executablePath: EXE });
// The counter's screen, not a development monitor. The dialog fitted on mine.
const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } });
await ctx.addInitScript((h) => { window.__RX5000_SERVER__ = h; }, API);
const page = await ctx.newPage();
const broke = [];
page.on("pageerror", (e) => broke.push(String(e).slice(0, 160)));

await page.goto(`${WEB}/`, { waitUntil: "domcontentloaded" });
await page.evaluate((t) => {
  localStorage.setItem("rx5000_token", t);
  localStorage.setItem("rx5000_assistant_dock_seen", "1");
}, token);
await page.goto(`${WEB}/dispense`, { waitUntil: "networkidle" });
await page.locator(".keybar").waitFor({ timeout: 25000 });
await page.waitForTimeout(1200);

await page.evaluate(() => document.activeElement?.blur?.());
await page.keyboard.press("F11");                 // Type a label
await page.locator(".ft-modal").waitFor({ timeout: 15000 });
await page.waitForTimeout(800);

if (plant) {
  // THE DIALOG AS IT WAS: no sticker on it anywhere, and the first line drawn
  // at the weight everything else is drawn at.
  await page.addStyleTag({ content:
    ".ft-sticker { display: none !important; }"
    + ".ft-line:first-of-type input { font-weight: 400 !important; }" });
  await page.waitForTimeout(200);
}

const boxes = page.locator(".ft-line input");
for (let i = 0; i < TYPED.length; i += 1) await boxes.nth(i).fill(TYPED[i]);
await page.waitForTimeout(600);

// ---- the sticker is on screen and says what was typed ----------------
const sticker = await page.evaluate(() => {
  const frame = document.querySelector(".ft-frame");
  // No size is no sticker, whether the element is absent or merely hidden:
  // what matters is whether a person can see one, not whether the markup
  // mentions one.
  const r = frame?.getBoundingClientRect();
  if (!frame || !r.width || !r.height) return { there: false };
  const doc = frame.contentDocument;
  const lines = [...(doc?.querySelectorAll(".tl-line") ?? [])]
    .map((n) => ({ text: n.textContent.trim(),
                   weight: frame.contentWindow.getComputedStyle(n).fontWeight }));
  return {
    there: true,
    onScreen: r.width > 40 && r.height > 40 && r.top >= 0
      && r.bottom <= innerHeight + 1,
    lines,
  };
});
if (!sticker.there) {
  faults.push("nothing on the dialog shows the sticker. Sixteen boxes and a "
    + "Print button do not answer the only question somebody typing a label "
    + "has, which is what will come off the roll.");
} else {
  if (!sticker.onScreen) {
    faults.push("the sticker is on the dialog but not on the screen: it has "
      + "no size, or it is past the edge.");
  }
  const got = sticker.lines.map((l) => l.text);
  for (let i = 0; i < TYPED.length; i += 1) {
    if (got[i] !== TYPED[i]) {
      faults.push(`line ${i + 1} was typed as "${TYPED[i]}" and the sticker `
        + `shows "${got[i] ?? "nothing"}". A preview that disagrees with what `
        + `prints is worse than no preview, because somebody signs the screen `
        + `off and the roll does something else.`);
    }
  }
  if (sticker.lines[0] && Number(sticker.lines[0].weight) < 600) {
    faults.push(`the sticker draws its first line at weight `
      + `${sticker.lines[0].weight}, where the printed label sets it bold.`);
  }
}

// ---- the editor says what the print says ------------------------------
const editor = await page.evaluate(() => {
  const inputs = [...document.querySelectorAll(".ft-line input")];
  return {
    rows: inputs.length,
    firstWeight: inputs[0] ? getComputedStyle(inputs[0]).fontWeight : "none",
  };
});
if (Number(editor.firstWeight) < 600) {
  faults.push(`line one is drawn at weight ${editor.firstWeight} in the `
    + `editor and prints at 700. The dispenser cannot see which line is the `
    + `heading of the label they are composing.`);
}
if (editor.rows > 8) {
  faults.push(`${editor.rows} line boxes are drawn for a label with three `
    + `lines on it. The empty ones say nothing, push Print below the fold, and `
    + `are the reason the dialog reads as a form rather than as a label.`);
}

// ---- and it fits on the screen it is used on -------------------------
//
// Twice: with a short label, and with the longest label this dialog can hold.
// Sixteen lines is not a hypothetical worst case, it is the fixed size of the
// sticker, so a dialog that fits three lines and not sixteen fits nothing.
const measure = () => page.evaluate(() => {
  const m = document.querySelector(".ft-modal");
  const r = m.getBoundingClientRect();
  return { over: m.scrollHeight - m.clientHeight,
           top: Math.round(r.top), bottom: Math.round(r.bottom),
           screen: innerHeight };
});
const short = await measure();
if (short.over > 1) {
  faults.push(`with three lines typed the dialog scrolls by ${short.over}px at `
    + `1366x768, which is the screen at the counter. Scrolling a dialog to `
    + `reach Print is the thing the sticky actions row exists to prevent.`);
}

const FULL = 16;
for (let i = 0; i < FULL; i += 1) {
  const n = await boxes.count();
  await boxes.nth(Math.min(i, n - 1)).fill(`Line ${i + 1} of a full label`);
}
await page.waitForTimeout(500);
const filled = await page.locator(".ft-line input").count();
const full = await measure();
if (filled < FULL) {
  faults.push(`a sixteen line label only ever offered ${filled} boxes, so the `
    + `last ${FULL - filled} lines of the sticker cannot be typed at all.`);
}
if (full.over > 1) {
  faults.push(`with all ${FULL} lines typed the dialog scrolls by `
    + `${full.over}px at 1366x768. Sixteen lines is the size of the sticker, `
    + `not an unusual case, so this is the dialog's ordinary height.`);
}
if (full.top < -1 || full.bottom > full.screen + 1) {
  faults.push(`with all ${FULL} lines typed the dialog runs from ${full.top} `
    + `to ${full.bottom} on a screen ${full.screen} high, so an edge of it is `
    + `off the display.`);
}

// AND ON THE SHORTER SCREENS THIS ALSO RUNS ON. 1280x720 was over by 34
// pixels when 1366x768 was exactly right, which is the whole reason a second
// size is measured rather than assumed to follow from the first.
for (const size of [{ width: 1280, height: 720 }, { width: 1366, height: 900 },
                    { width: 1600, height: 900 }]) {
  await page.setViewportSize(size);
  await page.waitForTimeout(400);
  const here = await measure();
  if (here.over > 1) {
    faults.push(`at ${size.width}x${size.height} a full label makes the `
      + `dialog scroll by ${here.over}px.`);
  }
}
await page.setViewportSize({ width: 1366, height: 768 });

await browser.close();

if (broke.length) faults.push(`page errors: ${broke.slice(0, 3).join(" | ")}`);

if (plant) {
  if (faults.length) {
    console.log("ok  planted fault caught: " + faults[0]);
    process.exit(0);
  }
  console.log("FAIL  a dialog with no sticker on it anywhere went unreported");
  process.exit(1);
}

if (!faults.length) {
  console.log("ok  the sticker is on screen and carries what was typed, line "
    + "one is bold where it prints bold, and the dialog fits a 1366x768 "
    + "counter screen");
  process.exit(0);
}

console.log(`\nFAIL  ${faults.length} fault(s) in the typed-label dialog\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
