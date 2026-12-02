/**
 * EVERY BLOCK IN THE TILL LOCK STANDS ON THE SAME AXIS.
 *
 * WHY THIS GUARD EXISTS
 *
 * Asked for with a screenshot: "can we have some symmetry and alignment in
 * this modal please ... modal should be shorter".
 *
 * Measured on what shipped: the signed-in name, the four code boxes and the
 * two actions all sat dead on the card's centre, and the heading sat 11px to
 * the right of it. Eleven pixels is the kind of asymmetry nobody can name and
 * everybody can see - and it was not a stray margin. The status dot was a
 * flex SIBLING of the text block, so the pair centred as a group and the text
 * inside it carried half the dot's width plus the gap. 10px + 12px, halved,
 * is 11. The cause was structural, so the fix was structural: the dot moved
 * inside the heading. Nothing was nudged.
 *
 * `symmetry-is-a-rule-not-a-polish` is the standing instruction here -
 * measure the offset and guard it, never nudge one screen - so this holds the
 * axis rather than the markup that currently achieves it.
 *
 * IT ALSO HOLDS THE HEIGHT. The card was 409px for a dialog that asks for
 * four digits, because three lines of standing prose sat at its foot. That
 * prose is behind the info icon now and the card is 280. A ceiling here is
 * what stops the next explanation being pasted back in.
 *
 *     node qa/a-dialog-stands-on-one-axis.mjs [--plant]
 */
import { readdirSync, writeFileSync, readFileSync, unlinkSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const PLANT = process.argv.includes("--plant");

const assets = join(ROOT, "frontend", "dist", "assets");
let css;
try {
  const name = readdirSync(assets).find((f) => /^Staff-.*\.css$/.test(f));
  if (!name) throw new Error("no Staff-*.css");
  css = readFileSync(join(assets, name), "utf8");
} catch (e) {
  console.log("  X    the built stylesheet is there to read");
  console.log(`       ${e.message} - run \`npm run build\` in frontend/ first`);
  process.exit(1);
}

// THE PLANT puts the dot back outside the heading, which is exactly the
// structure that shipped. It changes no CSS at all - which is the point: a
// guard that only watched the stylesheet would have passed throughout.
const dot = PLANT ? "" : '<span class="lock-dot"></span>';
const outerDot = PLANT ? '<span class="lock-dot"></span>' : "";

const page = join(ROOT, "qa", ".tmp-dialog-axis.html");
writeFileSync(page, `<!doctype html><meta charset="utf-8"><style>${css}</style>
<body style="margin:0;background:#eee"><div class="lock" role="dialog">
 <div class="lock-card" id="card">
  <div class="lock-head">${outerDot}<div>
    <h2 id="h">${dot}Till locked <span class="ih"><button class="ih-btn">i</button></span></h2>
    <p class="muted">Nothing has been lost. The basket and any open script are still here.</p>
  </div></div>
  <p class="lock-who" id="who"><b>Care Xpress Administrator</b><span class="muted">ADMIN</span>
    <span class="lock-anyone muted small">or any colleague's own code</span></p>
  <div class="pin" id="pin"><input class="pin-box"><input class="pin-box"
    ><input class="pin-box"><input class="pin-box"></div>
  <div class="lock-actions" id="act"><button class="ghost small">Someone else is taking over</button
    ><button class="ghost small">Not now</button></div>
 </div></div></body>`);

const script = join(ROOT, "qa", ".tmp-dialog-axis.mjs");
writeFileSync(script, `export default async function run(page) {
  return await page.evaluate(() => {
    const c = (s) => { const e = document.querySelector(s); if (!e) return null;
      const r = e.getBoundingClientRect();
      return { cx: r.left + r.width / 2, h: r.height }; };
    const card = c("#card");
    const box = document.querySelector(".pin-box").getBoundingClientRect();
    const cs = getComputedStyle(document.querySelector(".pin-box"));
    return {
      cardHeight: Math.round(card.h),
      off: { heading: c("#h").cx - card.cx, who: c("#who").cx - card.cx,
             pin: c("#pin").cx - card.cx, actions: c("#act").cx - card.cx },
      pin: { w: Math.round(box.width), h: Math.round(box.height),
             border: parseFloat(cs.borderTopWidth),
             weight: parseInt(cs.fontWeight, 10) },
    };
  });
}`);

const out = execFileSync("node", [
  join(process.env.USERPROFILE || process.env.HOME, ".claude", "skills",
       "browser-automation", "browser.mjs"),
  "file:///" + page.replace(/\\/g, "/"), "--script", script,
], { encoding: "utf8", maxBuffer: 1 << 24 });

const cut = out.slice(out.indexOf("script     ") + 11);
const got = JSON.parse(cut.slice(0, cut.lastIndexOf("}") + 1));

let passed = 0, failed = 0;
const check = (said, ok, detail) => {
  if (ok) { passed++; console.log(`  ok   ${said}`); }
  else { failed++; console.log(`  X    ${said}`); if (detail) console.log(`       ${detail}`); }
};

for (const [what, off] of Object.entries(got.off)) {
  // Half a pixel, not nought: a centred row of an odd width lands on .5 and
  // that is the browser being right, not the layout being wrong.
  check(`the ${what} stands on the card's axis`, Math.abs(off) <= 0.6,
        `${off.toFixed(1)}px off centre`);
}
check("the card stays short enough to be a question, not a page",
      got.cardHeight <= 320, `${got.cardHeight}px (was 409 with the prose in it)`);
check("the code boxes are the loudest thing on it",
      got.pin.w >= 50 && got.pin.h >= 60 && got.pin.border >= 2
      && got.pin.weight >= 700, JSON.stringify(got.pin));

try { unlinkSync(page); unlinkSync(script); } catch { /* best effort */ }

console.log(`\n  ${passed} passed, ${failed} failed\n`);
if (PLANT) console.log("  (--plant: the status dot put back outside the heading)");
process.exit(failed ? 1 : 0);
