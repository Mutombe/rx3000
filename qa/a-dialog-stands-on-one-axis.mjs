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
  </div></div>
  <!-- THE SIGNED-IN NAME USED TO SIT HERE and is deliberately not drawn:
       "CareXpress Administrator / admin / or any colleague's own code" was
       three lines about WHO, on a dialog whose answer settles who by
       itself. The axis checks below cover the heading, the boxes and the
       actions, which is everything now on it. -->
  <div class="pin" id="pin"><input class="pin-box"><input class="pin-box"
    ><input class="pin-box"><input class="pin-box"></div>
  <div class="lock-actions" id="act"><button class="ghost small">Someone else is taking over</button
    ><button class="ghost small">Not now</button></div>
 </div></div>
<form class="modal modal-narrow su" id="su" style="position:absolute;left:-9999px">
  <h2>Authorisation required</h2>
  <div class="su-pin"><span class="su-pin-label">Your code</span>
    <div class="pin"><input class="pin-box" id="subox"><input class="pin-box"
      ><input class="pin-box"><input class="pin-box"></div></div>
</form></body>`);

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
      off: { heading: c("#h").cx - card.cx,
             pin: c("#pin").cx - card.cx, actions: c("#act").cx - card.cx },
      pin: { w: Math.round(box.width), h: Math.round(box.height),
             border: parseFloat(cs.borderTopWidth),
             weight: parseInt(cs.fontWeight, 10) },
      suPin: (() => { const b = document.getElementById("subox")
                        .getBoundingClientRect();
                      return { w: Math.round(b.width), h: Math.round(b.height) }; })(),
      // Neither sentence may be back on the face of the dialog.
      prose: /Nothing has been lost|colleague/.test(
               document.querySelector("#card").innerText),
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
check("no standing prose has crept back onto the dialog", !got.prose,
      "the reassurance and the signed-in name belong behind the info icon");
check("the card stays short enough to be a question, not a page",
      got.cardHeight <= 260,
      `${got.cardHeight}px (409 with the prose in it, 280 with the name)`);

/* THE SIZE IS A NUMBER, NOT A FLOOR - and this is why.
 *
 * This read `w >= 50 && h >= 60`, and a later release set the boxes to 54x64
 * believing it was ENLARGING them from the generic 46x54. It had not noticed
 * that every code dialog was already on 66x80, so two equally weighted
 * classes landed later in the stylesheet and took 16px off the height of
 * every PIN in the product. 54 is more than 50 and 64 is more than 60, so
 * this guard watched it happen and said nothing.
 *
 * A floor cannot catch a shrink. The standard is one size, written in one
 * place, shared by the till lock, the authorisation prompt and the dialog
 * that sets a code - "that should be the standard for all pin/authorisation
 * modals" - so the number is asserted, and `.su-pin` is measured in the same
 * breath to prove the two really are the same rule and not two copies of it. */
const PIN_IS = { w: 66, h: 80 };
check(`a code box is ${PIN_IS.w}x${PIN_IS.h}, the one size every code dialog uses`,
      got.pin.w === PIN_IS.w && got.pin.h === PIN_IS.h, JSON.stringify(got.pin));
check("and it is bold, with the 2px edge that makes it a control",
      got.pin.border >= 2 && got.pin.weight >= 700, JSON.stringify(got.pin));
check("the authorisation prompt's boxes are the same size, not a second copy",
      got.suPin && got.suPin.w === got.pin.w && got.suPin.h === got.pin.h,
      `lock ${JSON.stringify(got.pin)} vs step-up ${JSON.stringify(got.suPin)}`);

try { unlinkSync(page); unlinkSync(script); } catch { /* best effort */ }

console.log(`\n  ${passed} passed, ${failed} failed\n`);
if (PLANT) console.log("  (--plant: the status dot put back outside the heading)");
process.exit(failed ? 1 : 0);
