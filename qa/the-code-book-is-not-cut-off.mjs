/** The dosage code book is whole, wherever the field that opens it sits.
 *
 *  WHAT WAS REPORTED
 *
 *  A screenshot of the mixture dialog with the code book running off the
 *  bottom of it, half the codes gone, and the "Make these codes yours" card
 *  cut off above the top of the dialog with its heading missing.
 *
 *  WHY IT HAPPENED AND WHY IT WAS NOT OBVIOUS
 *
 *  The book was `position: absolute; top: calc(100% + 4px)` under its field,
 *  which is right only while there is room under the field. On the screen the
 *  counter actually has -- 1366x768 -- the Directions field in the mixture
 *  dialog sits 44 pixels above the bottom of the dialog and the book wants
 *  256. The dialog clips what leaves it, so the codes were not scrolled off,
 *  they were gone.
 *
 *  Nobody saw it on a development monitor, because on a tall screen there is
 *  room and the book behaves. It is a fault you can only find at the size the
 *  software is used at, which is why this measures three of them.
 *
 *  WHAT THIS CHECKS, in the real dialog in a real browser:
 *
 *    * the book is wholly inside the viewport, at 768, 900 and 1050 high;
 *    * it is not clipped by the dialog it was opened from;
 *    * enough of it is actually readable to be a book rather than a sliver;
 *    * and the card it opens -- a dialog over a dialog -- covers the screen
 *      rather than being laid out inside the dialog underneath it.
 *
 *  Run:  node qa/the-code-book-is-not-cut-off.mjs [--plant]
 *        (needs the app built and served on 5180, and the API on 8000)
 *
 *  --plant puts the previous implementation back in the live DOM: the book
 *  re-parented under its field and positioned absolutely beneath it. That is
 *  not an invented fault, it is the code this replaced.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync } from "node:fs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
  + "chrome-headless-shell-win64/chrome-headless-shell.exe";
const WEB = process.env.RX_BASE || "http://localhost:5180";
const API = process.env.RX_API || "http://localhost:8000";
const plant = process.argv.includes("--plant");
const HEIGHTS = [768, 900, 1050];

const token = readFileSync("C:/Users/PC/AppData/Local/Temp/tok.txt", "utf8").trim();
const faults = [];

const browser = await chromium.launch({ executablePath: EXE });

for (const height of HEIGHTS) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height } });
  await ctx.addInitScript((h) => { window.__RX5000_SERVER__ = h; }, API);
  const page = await ctx.newPage();
  await page.goto(`${WEB}/`, { waitUntil: "domcontentloaded" });
  await page.evaluate((t) => {
    localStorage.setItem("rx5000_token", t);
    localStorage.setItem("rx5000_assistant_dock_seen", "1");
  }, token);
  await page.goto(`${WEB}/dispense`, { waitUntil: "networkidle" });
  await page.locator(".keybar").waitFor({ timeout: 25000 });
  await page.waitForTimeout(1200);

  await page.evaluate(() => document.activeElement?.blur?.());
  await page.keyboard.press("F1");               // Mix at the counter
  await page.locator(".mix-modal").waitFor({ timeout: 15000 });
  await page.waitForTimeout(800);

  await page.locator(".mix-side .sig button.btn.ghost.small").first().click();
  await page.locator(".sig-book").waitFor({ timeout: 8000 });
  await page.waitForTimeout(400);

  if (plant) {
    // THE PREVIOUS IMPLEMENTATION, restored in place: the book as an
    // absolutely positioned child of the field it belongs to.
    await page.evaluate(() => {
      const book = document.querySelector(".sig-book");
      document.querySelector(".mix-side .sig").appendChild(book);
      Object.assign(book.style, {
        position: "absolute", top: "calc(100% + 4px)", bottom: "auto",
        left: "0", right: "0", width: "auto", maxHeight: "16rem",
      });
    });
    await page.waitForTimeout(250);
  }

  const seen = await page.evaluate(() => {
    const book = document.querySelector(".sig-book");
    const dialog = document.querySelector(".mix-modal");
    const b = book.getBoundingClientRect();
    const d = dialog.getBoundingClientRect();
    // What a person can actually see of the book: its own rectangle,
    // narrowed by every ancestor that clips what leaves it.
    let top = b.top, bottom = b.bottom, left = b.left, right = b.right;
    for (let el = book.parentElement; el && el !== document.body; el = el.parentElement) {
      const cs = getComputedStyle(el);
      if (cs.overflow === "visible" && cs.overflowY === "visible") continue;
      const r = el.getBoundingClientRect();
      top = Math.max(top, r.top); bottom = Math.min(bottom, r.bottom);
      left = Math.max(left, r.left); right = Math.min(right, r.right);
    }
    top = Math.max(top, 0); left = Math.max(left, 0);
    bottom = Math.min(bottom, innerHeight); right = Math.min(right, innerWidth);
    return {
      wanted: { h: Math.round(b.height), w: Math.round(b.width) },
      visible: { h: Math.round(Math.max(0, bottom - top)),
                 w: Math.round(Math.max(0, right - left)) },
      dialog: { top: Math.round(d.top), bottom: Math.round(d.bottom) },
      codes: document.querySelectorAll(".sig-book li button").length,
      // A code is readable when its own box is inside what is visible.
      readable: [...document.querySelectorAll(".sig-book li button")]
        .filter((n) => {
          const r = n.getBoundingClientRect();
          return r.top >= top - 1 && r.bottom <= bottom + 1 && r.height > 0;
        }).length,
    };
  });

  const lost = seen.wanted.h - seen.visible.h;
  if (lost > 1) {
    faults.push(`at ${height} high, ${lost}px of the code book is cut off `
      + `(it is ${seen.wanted.h}px tall and ${seen.visible.h}px of it can be `
      + `seen). A dispenser scrolls the panel and the codes below the cut are `
      + `not there to scroll to.`);
  }
  if (seen.readable < 6) {
    faults.push(`at ${height} high, only ${seen.readable} of ${seen.codes} `
      + `codes are on screen. A book nobody can read is a button that does `
      + `nothing.`);
  }

  // THE TWO THINGS THE BOOK CAN DO SIT SIDE BY SIDE.
  //
  // Asked for in those words. They were one wrapping sentence, so Personalise
  // dropped under Print and read as a remark about it; made a flex row, the
  // pair wanted 530 pixels in a 512-pixel panel and wrapped to exactly the
  // same place. Two faults with one appearance, which is why this measures
  // where they are rather than what they are made of.
  const pair = await page.evaluate(() => {
    const print = document.querySelector(".sig-sheet .linkish:not(.sig-mine)");
    const mine = document.querySelector(".sig-mine");
    if (!print || !mine) return null;
    const a = print.getBoundingClientRect();
    const b = mine.getBoundingClientRect();
    return { printTop: Math.round(a.top), printRight: Math.round(a.right),
             mineTop: Math.round(b.top), mineLeft: Math.round(b.left) };
  });
  if (!pair) {
    faults.push("the code book does not offer both the printed sheet and "
      + "Personalise my codes.");
  } else if (pair.mineTop > pair.printTop + 4 || pair.mineLeft < pair.printRight) {
    faults.push(`at ${height} high, Personalise my codes is at `
      + `${pair.mineLeft},${pair.mineTop} where the printed sheet ends at `
      + `${pair.printRight},${pair.printTop}. It belongs beside the sheet; `
      + `under it, it reads as a remark about it rather than a thing to press.`);
  }

  // A DIALOG OVER A DIALOG COVERS THE SCREEN.
  await page.locator(".sig-mine").click();
  await page.waitForTimeout(400);
  const over = await page.evaluate(() => {
    const backs = [...document.querySelectorAll(".modal-backdrop")];
    const inner = backs[backs.length - 1];
    const card = inner.querySelector(".modal");
    const r = inner.getBoundingClientRect();
    const c = card.getBoundingClientRect();
    return {
      backdrop: { x: Math.round(r.x), y: Math.round(r.y),
                  w: Math.round(r.width), h: Math.round(r.height) },
      screen: { w: innerWidth, h: innerHeight },
      cardTop: Math.round(c.top), cardBottom: Math.round(c.bottom),
      heading: Math.round(
        card.querySelector("h3, h2")?.getBoundingClientRect().top ?? -1),
    };
  });
  const off = Math.abs(over.backdrop.x) + Math.abs(over.backdrop.y)
    + Math.abs(over.backdrop.w - over.screen.w)
    + Math.abs(over.backdrop.h - over.screen.h);
  if (off > 4) {
    faults.push(`at ${height} high, the card opened from the code book is laid `
      + `out at ${over.backdrop.x},${over.backdrop.y} ${over.backdrop.w}x`
      + `${over.backdrop.h} where the screen is 0,0 ${over.screen.w}x`
      + `${over.screen.h}. A dialog opened over a dialog is fixed to the `
      + `dialog underneath it, and clipped by it.`);
  }
  if (over.cardTop < -1 || over.heading < -1
      || over.cardBottom > over.screen.h + 1) {
    faults.push(`at ${height} high, the card opened from the code book runs `
      + `from ${over.cardTop} to ${over.cardBottom} on a screen `
      + `${over.screen.h} high, so part of it -- the heading among it -- is `
      + `off the edge.`);
  }

  await ctx.close();
}

await browser.close();

if (plant) {
  if (faults.length) {
    console.log("ok  planted fault caught: " + faults[0]);
    process.exit(0);
  }
  console.log("FAIL  the book positioned under its field inside a dialog that "
    + "clips what leaves it went unreported");
  process.exit(1);
}

if (!faults.length) {
  console.log(`ok  the code book is whole at ${HEIGHTS.join(", ")} high, and `
    + `the card it opens covers the screen`);
  process.exit(0);
}

console.log(`\nFAIL  ${faults.length} fault(s) in the code book\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
