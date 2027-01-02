/* THE CONSOLE KEEPS ONE EDGE AND ONE HEIGHT, AND THE CURSOR STARTS AT THE WORK.
 *
 *    node qa/the-console-keeps-one-edge-and-one-height.mjs         (needs 5180)
 *    node qa/the-console-keeps-one-edge-and-one-height.mjs --plant
 *
 * THE REFERENCE IS ON THE SCREEN, NOT IN THIS FILE.
 *
 * The top row of the dispensary console - Patient, Prescriber, Medicine -
 * is what the counter points at when it says a thing looks right: three
 * fields of one height, sitting 3px inside the card that holds them, on all
 * four sides, with 2px between them. Every other bar on this screen is
 * measured AGAINST IT rather than against a number written here, so the day
 * the reference moves the rest are required to move with it and this guard
 * says which ones did not.
 *
 * WHAT WAS WRONG, MEASURED BEFORE IT WAS FIXED
 *
 * The bar along the foot held four controls at three heights - the delivery
 * checkbox 19, the initials field 32, Hold 26, Finish 26 - inside a 38px
 * bar, so Finish stood 6px off the top and bottom while the fields directly
 * above it stood 3px off theirs.
 *
 * The worklist's search frame ran 1323..1587 where its own rows ran
 * 1323..1623, because the options button was a SIBLING of the frame and took
 * the last 36px of the row. Left edge right, right edge 36px short, on the
 * one panel a dispenser reads down all day.
 *
 * And the cursor did not start in the patient box. The effect that puts it
 * there bailed on "is anything focused?", and arriving by clicking Dispensary
 * in the rail leaves the focus on the link, while New script leaves it on the
 * button. Both are focus. Both bailed. See `startTheCursor`.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = "http://localhost:5180";
const PLANT = process.argv.includes("--plant");

let bad = 0;
const say = (ok, line, detail) => {
  if (!ok) bad++;
  console.log(`  ${ok ? "ok  " : "FAIL"} ${line}`);
  if (!ok && detail) for (const d of [].concat(detail)) console.log(`         ${d}`);
};

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1680, height: 1100 } });

await page.goto(`${BASE}/login`);
await page.waitForTimeout(1300);
const inputs = await page.locator("input").all();
if (inputs.length < 2) {
  console.log("cannot run: the sign-in page did not come up on " + BASE);
  await browser.close();
  process.exit(2);
}
await inputs[0].fill(process.env.RX_USER || "admin");
await inputs[1].fill(process.env.RX_PASS || "admin123");
await page.keyboard.press("Enter");
await page.waitForTimeout(2600);

/* ARRIVE THE WAY A DISPENSER ARRIVES. Not page.goto - clicking the rail is
   the case that was broken, and a direct navigation hides it because nothing
   else is focused when the screen mounts. */
await page.locator('.nav a[href$="/dispense"]').first().click();
await page.waitForTimeout(4200);

if (PLANT) {
  /* The guard is only as good as its reference, so the plant moves the
     thing everything is measured against: Finish goes back to the 26px it
     shipped at. If the bar still reports one height, nothing is measured. */
  await page.addStyleTag({ content:
    ".disp-dense .disp-bar .disp-commit-row > .btn.primary { height: 26px !important }" });
  await page.waitForTimeout(250);
}

const read = await page.evaluate(() => {
  const B = (el) => {
    const b = el.getBoundingClientRect();
    return { l: Math.round(b.left), r: Math.round(b.right), t: Math.round(b.top),
             bot: Math.round(b.bottom), h: Math.round(b.height),
             cls: (el.className || "").toString().split(/\s+/).slice(0, 2).join(" "),
             txt: (el.innerText || "").trim().replace(/\s+/g, " ").slice(0, 16) };
  };
  const o = { focus: null, reference: null, bar: null, worklist: null };
  const a = document.activeElement;
  o.focus = a ? { tag: a.tagName, hk: a.getAttribute("data-hk") } : null;

  const pat = document.querySelector(".sec-patient");
  if (pat) o.reference = { self: B(pat), kids: [...pat.children].map(B) };
  const go = document.querySelector(".sec-go");
  const cr = document.querySelector(".disp-commit-row");
  if (go && cr) o.bar = { self: B(go), kids: [...cr.children].map(B) };
  const fw = document.querySelector(".wl-find-wrap");
  const head = fw && fw.closest(".wl-head");
  if (fw && head) {
    /* THE HEAD'S CONTENT BOX, NOT THE ROWS.
       The rows are not a fixed edge: the list reserves ten pixels for a
       scrollbar only while it has one, so a short worklist and a long one
       give two different right edges and a guard that compares against them
       passes or fails on how much work is on the counter that morning. The
       head already carries that gutter as its own padding, so its content
       box is the edge the frame is supposed to fill, at any length of list. */
    const cs = getComputedStyle(head);
    const hb = head.getBoundingClientRect();
    o.worklist = {
      frame: B(fw),
      head: { l: Math.round(hb.left + (parseFloat(cs.paddingLeft) || 0)),
              r: Math.round(hb.right - (parseFloat(cs.paddingRight) || 0)) },
      inside: [...fw.children].map(B),
    };
  }
  return o;
});

console.log(`\nthe console keeps one edge and one height${PLANT ? "  [--plant]" : ""}\n`);

/* NON-VACUITY. Every one of these has turned a real run into an empty one
   somewhere in this folder's history. */
say(!!read.reference && read.reference.kids.length >= 3,
    `the reference row is on screen (${read.reference ? read.reference.kids.length : 0} fields)`);
say(!!read.bar && read.bar.kids.length >= 3,
    `the action bar is on screen (${read.bar ? read.bar.kids.length : 0} controls)`);
say(!!read.worklist, "the worklist panel is on screen");
if (!read.reference || !read.bar || !read.worklist) {
  await browser.close();
  console.log(`\n  ${bad} failed`);
  process.exit(1);
}

/* THE CURSOR. */
say(read.focus && read.focus.hk === "patient",
    "arriving by the rail puts the cursor in the first empty field",
    `the focus is on ${read.focus ? read.focus.tag + (read.focus.hk ? ` [data-hk=${read.focus.hk}]` : "") : "nothing"}`);

/* THE REFERENCE, read off the screen so the rest can be held to it. */
const ref = read.reference;
const inset = ref.kids[0].l - ref.self.l;
const refH = [...new Set(ref.kids.map((k) => k.h))];
say(refH.length === 1, `the reference row is one height (${refH.join(", ")}px)`);
say(inset >= 1 && inset <= 6, `the reference keeps a small inset (${inset}px)`);
say(ref.self.r - ref.kids[ref.kids.length - 1].r === inset,
    `and the same inset at its other end`);

/* THE ACTION BAR, against it. */
const barH = [...new Set(read.bar.kids.map((k) => k.h))];
say(barH.length === 1,
    `every control in the action bar is one height (${barH.join(", ")}px)`,
    read.bar.kids.map((k) => `${k.h}px  ${k.cls} | ${k.txt}`));

const last = read.bar.kids[read.bar.kids.length - 1];
say(read.bar.self.r - last.r === inset,
    `the last control keeps the reference's ${inset}px from the bar's edge`,
    `"${last.txt}" is ${read.bar.self.r - last.r}px in`);
const tops = [...new Set(read.bar.kids.map((k) => k.t - read.bar.self.t))];
say(tops.length === 1 && tops[0] === inset,
    `and the bar's controls keep it above and below too (${tops.join(", ")}px)`);

/* THE WORKLIST FRAME. */
const wl = read.worklist;
say(wl.frame.l === wl.head.l && wl.frame.r === wl.head.r,
    "the worklist search frame fills its row, edge to edge",
    `frame ${wl.frame.l}..${wl.frame.r}, room ${wl.head.l}..${wl.head.r}`);
const hasRefresh = wl.inside.some((k) => k.cls.includes("wl-find-go"));
const hasDots = wl.inside.some((k) => k.cls.includes("wl-dots"));
say(hasRefresh && hasDots,
    "the refresh and the options button are both inside that frame",
    wl.inside.map((k) => `${k.cls || "(svg)"} ${k.l}..${k.r}`));

await browser.close();
console.log(`\n  ${bad ? bad + " failed" : "all ok"}`);
process.exit(bad ? 1 : 0);
