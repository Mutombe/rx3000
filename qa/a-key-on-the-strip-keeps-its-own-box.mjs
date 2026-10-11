/** Every key on the dispensary's foot strip stays inside its own box, shows
 *  its whole word, and comes in key order.
 *
 *      node qa/a-key-on-the-strip-keeps-its-own-box.mjs   (needs 5180)
 *
 *  THE FAULT THIS EXISTS FOR
 *
 *  The strip gave every key an equal share of its width (`flex: 1 1 0`), which
 *  is right while the words are a similar length and wrong the moment they are
 *  not. "Mix" and "Hold this script" were handed the same 57px box. The word
 *  is `white-space: nowrap` and had nothing telling it to clip, so it simply
 *  carried on past the end of its button and printed over the key beside it:
 *  "Add line" across F4, and F7, F10 and F11 drawn one on top of another at
 *  the right-hand end. On a 1366 laptop seven of the twelve keys collided.
 *
 *  WHY NOTHING CAUGHT IT. Not one box overflowed its container. The buttons
 *  were exactly the width the strip gave them and the strip was exactly the
 *  width of the column, so every `scrollHeight > clientHeight` and every
 *  "does the page scroll" test was true and stayed true. The overlap was
 *  between SIBLINGS, which nothing was looking at. It is the same blindness
 *  the sign-in card had, where the notice rode over the tagline inside a card
 *  that never overflowed.
 *
 *  So this does the only thing that can see it: it takes the painted edges of
 *  the keys and requires each one to finish before the next one starts.
 *
 *  AND IT CHECKS THE WORD IS WHOLE, separately. A word clipped to an ellipsis
 *  is not a collision and is still a strip nobody can read at a glance: the
 *  one-row arrangement that replaced the overlap showed eight pixels of
 *  "Mix". Both questions, because fixing either one alone looks fixed.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = process.env.RX_BASE || "http://localhost:5180";

/** The screens this is actually opened on. 1366 is the tightest real case —
 *  a laptop at a counter with the sidebar and the worklist both out. */
const SCREENS = [[1280, 720], [1366, 768], [1440, 900], [1536, 864],
                 [1600, 900], [1920, 1080]];

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });

await page.goto(`${BASE}/login`);
await page.waitForTimeout(1200);
const inputs = await page.locator("input").all();
if (inputs.length < 2) {
  console.log("cannot run: the sign-in page did not come up on " + BASE);
  process.exit(2);
}
await inputs[0].fill(process.env.RX_USER || "admin");
await inputs[1].fill(process.env.RX_PASS || "admin123");
await page.keyboard.press("Enter");
await page.waitForTimeout(2600);

await page.goto(`${BASE}/dispense`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(2800);

if (!(await page.locator(".keybar").count())) {
  console.log("cannot run: the dispensary came up without its key strip");
  process.exit(2);
}

/** What the strip looks like at the size the window is now. */
async function strip() {
  return page.evaluate(() => {
    const bar = document.querySelector(".keybar");
    const box = bar.getBoundingClientRect();
    const keys = [...bar.querySelectorAll(".keybar-item")].map((b) => {
      const r = b.getBoundingClientRect();
      const word = b.querySelector(".keybar-label");
      const cap = b.querySelector(".keycap");
      // WHERE THE LETTERS ARE ACTUALLY PAINTED, which is the only edge that
      // can run over the neighbour. Not the label's own box: a word that is
      // allowed to shrink has a box narrower than its letters, and that is
      // exactly the state the strip was in. A range over the text gives the
      // letters' own extent whether or not the box holds them. Where the
      // label clips, painting stops at the box, so the box is the edge.
      const range = document.createRange();
      let ink = r;
      if (word) {
        range.selectNodeContents(word);
        const letters = range.getBoundingClientRect();
        const hidden = /hidden|clip/.test(getComputedStyle(word).overflowX);
        const wordBox = word.getBoundingClientRect();
        ink = hidden ? wordBox
          : { right: Math.max(wordBox.right, letters.right) };
      }
      return {
        combo: cap ? cap.textContent.trim() : "",
        says: word ? word.textContent.trim() : "",
        left: Math.round(r.left), right: Math.round(r.right),
        row: Math.round(r.top),
        inkRight: Math.round(ink.right),
        // Clipped, rather than merely tight: the word is wider than the room
        // the button leaves it.
        cut: word ? word.scrollWidth > word.clientWidth + 1 : false,
        shown: word ? Math.round(word.clientWidth) : 0,
        wants: word ? Math.round(word.scrollWidth) : 0,
      };
    });
    return {
      bottom: Math.round(box.bottom), window: window.innerHeight,
      rows: new Set(keys.map((k) => k.row)).size,
      keys,
    };
  });
}

/** Everything wrong with the strip as it stands, in words. */
function faults(s, where) {
  const bad = [];
  for (let i = 0; i < s.keys.length; i++) {
    const k = s.keys[i];
    const next = s.keys[i + 1];
    if (next && next.row === k.row && k.inkRight > next.left) {
      bad.push(`${where}: ${k.combo} "${k.says}" is drawn ${k.inkRight - next.left}px `
        + `into ${next.combo} "${next.says}" beside it`);
    }
    if (k.cut) {
      bad.push(`${where}: ${k.combo} shows ${k.shown}px of a ${k.wants}px word, `
        + `so "${k.says}" is cut off`);
    }
  }
  const numbers = s.keys.map((k) => Number(k.combo.replace(/\D/g, "")));
  const ordered = [...numbers].sort((a, b) => a - b);
  if (numbers.join() !== ordered.join()) {
    bad.push(`${where}: the keys read ${numbers.join(" ")}, not in key order. `
      + `The strip is worth having because a key is always in the same place`);
  }
  if (s.bottom > s.window) {
    bad.push(`${where}: the strip ends ${s.bottom - s.window}px below the bottom `
      + `of the window, so the thing whose whole job is being glanced at is off `
      + `the screen`);
  }
  return bad;
}

const bad = [];
for (const [w, h] of SCREENS) {
  await page.setViewportSize({ width: w, height: h });
  await page.waitForTimeout(700);
  const s = await strip();
  const here = faults(s, `${w}x${h}`);
  bad.push(...here);
  console.log(`  ${here.length ? "FAIL" : "ok  "} ${String(w).padStart(4)}x${h}  `
    + `${s.keys.length} keys on ${s.rows} row${s.rows === 1 ? "" : "s"}, `
    + `${s.window - s.bottom}px clear of the bottom`);
}

// THE CHECK IS NOT VACUOUS. Put the equal share back at runtime and it must
// report the collisions it was written for. A guard for an invisible fault
// has to prove it can see the fault.
await page.setViewportSize({ width: 1366, height: 768 });
await page.waitForTimeout(600);
await page.addStyleTag({ content:
  ".disp-dense .keybar { display: flex !important; flex-wrap: nowrap !important; }"
  + ".disp-dense .keybar .keybar-item { flex: 1 1 0 !important; }"
  + ".keybar-label { overflow: visible !important; text-overflow: clip !important; "
  + "min-width: auto !important; }" });
await page.waitForTimeout(400);
const planted = faults(await strip(), "planted");
if (!planted.some((f) => f.includes("is drawn"))) {
  console.log("\nFAIL  the equal share was put back and this reported no collision, "
    + "so it cannot see the fault it exists for");
  process.exit(1);
}
console.log(`  ok   planted fault caught: ${planted.find((f) => f.includes("is drawn"))}`);

await browser.close();

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} thing(s) wrong with the key strip\n`);
  for (const line of bad) console.log("  " + line);
  process.exit(1);
}
console.log("\nok    every key keeps its own box and its whole word, at every "
  + "screen a counter has");
