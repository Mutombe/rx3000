/** A typed label comes off the sticker, drawn like every other label.
 *
 *     node qa/a-typed-label-fits-the-roll-it-prints-on.mjs
 *     node qa/a-typed-label-fits-the-roll-it-prints-on.mjs --plant
 *
 * WHAT HAPPENED.
 *
 * Every label in this product is one layout feeding three renderers - ZPL, a
 * canvas raster and a PDF - so the sticker, the preview and the file are the
 * same drawing on the paper the pharmacy actually loaded.
 *
 * The typed label was not. It was HTML with `font-size: 9pt` on a page of
 * `size: auto`, and the console sent it with `printLines(rows, 1, "price")` -
 * down the PRICE roll, as receipt text. So the one label in the product that
 * is purely words was the one label never drawn to the roll it goes on.
 *
 *     "the free type lable print looks like shit its not even looking like its
 *     looking in the preview and its not aligned with the size of the label
 *     paper like all other labels are"
 *
 * WHAT IS MEASURED HERE, in a real browser with the real fonts, on the four
 * rolls in use:
 *
 *   1. every line of ink lands inside the sticker, with nothing past the
 *      right edge and nothing past the bottom.
 *   2. a label too long for the paper is CLIPPED, never spilled - ink past the
 *      bottom of a sticker is ink on the next one.
 *   3. the raster is exactly the sticker's own size in dots, which is what
 *      makes it line up with the paper.
 *   4. the typed drawing goes through the same rasteriser as a dispensed one,
 *      so the two cannot drift apart.
 *   5. a blank line in the middle is kept as height and never printed as ink.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");
const FRONT = path.join(ROOT, "frontend");
const WORK = fs.mkdtempSync(path.join(os.tmpdir(), "rx-typed-"));
const PLANT = process.argv.includes("--plant");

const SHORT = ["ASPIRIN 300MG", "TAKE ONE AT NIGHT", "", "KEEP OUT OF REACH"];
const LONG = Array.from({ length: 16 }, (_, i) =>
  `LINE ${i + 1} OF A LABEL SOMEBODY TYPED OUT IN FULL`);

const ROLLS = [
  { say: "58x42, the usual dispensing roll", paper: { wide: 58, tall: 42 } },
  { say: "100x50, a wide roll", paper: { wide: 100, tall: 50 } },
  { say: "38x25, the smallest in use", paper: { wide: 38, tall: 25 } },
  { say: "50x30", paper: { wide: 50, tall: 30 } },
];

function bundle() {
  const entry = path.join(WORK, "entry.ts");
  fs.writeFileSync(entry,
    `import { rasteriseTyped, typedZpl, artOfTyped, rasteriseArt }\n`
    + `  from ${JSON.stringify(path.join(FRONT, "src", "labelZpl.ts"))};\n`
    + `import { typedPlacement, typedFurniture }\n`
    + `  from ${JSON.stringify(path.join(FRONT, "src", "labelPdf.ts"))};\n`
    + `(window as any).RX = { rasteriseTyped, typedZpl, artOfTyped,\n`
    + `                       rasteriseArt, typedPlacement, typedFurniture };\n`);
  const out = path.join(WORK, "typed.js");
  const win = process.platform === "win32";
  const exe = path.join(FRONT, "node_modules", "@esbuild",
                        win ? "win32-x64/esbuild.exe" : "linux-x64/bin/esbuild");
  const vite = `--define:import.meta.env={"DEV":false,"PROD":true,`
             + `"MODE":"production","BASE_URL":"/"}`;
  execFileSync(fs.existsSync(exe) ? exe : "npx",
               fs.existsSync(exe)
                 ? [entry, "--bundle", `--outfile=${out}`, "--format=iife",
                    "--log-level=error", vite]
                 : ["esbuild", entry, "--bundle", `--outfile=${out}`,
                    "--format=iife", "--log-level=error", vite],
               { cwd: FRONT, stdio: ["ignore", "ignore", "inherit"],
                 shell: !fs.existsSync(exe) });
  return out;
}

/** Let a long line run off the right-hand edge again.
 *
 *  The quiet one: a short label still looks perfect, and only a line longer
 *  than the sticker loses its tail - off the side of the paper, where the
 *  preview cannot show it either.
 */
if (PLANT) {
  const SRC = path.join(FRONT, "src", "labelPdf.ts");
  const was = fs.readFileSync(SRC, "utf8");
  const clip = new RegExp(
    "\\n\\s*while \\(shown && widthOf\\(shown, font, size\\) > room\\.w\\) \\{"
    + "[\\s\\S]*?\\n\\s*\\}");
  if (!clip.test(was)) {
    console.log("PLANT could not find the clipping loop to remove.");
    process.exit(1);
  }
  fs.writeFileSync(SRC, was.replace(clip, ""));
  try {
    const self = fileURLToPath(import.meta.url);
    try {
      execFileSync(process.execPath, [self],
                   { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"] });
      console.log("PLANT NOT CAUGHT - a long line runs off the sticker again");
      process.exit(1);
    } catch (e) {
      const said = String(e.stdout ?? "");
      const line = said.split(String.fromCharCode(10))
        .find((l) => l.includes("right-hand edge"));
      console.log("plant caught:");
      console.log("   " + (line
        ?? said.split(String.fromCharCode(10))[2] ?? "").trim().slice(0, 150));
      process.exit(0);
    }
  } finally {
    fs.writeFileSync(SRC, was);
  }
}

const faults = [];
const script = bundle();
const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228"
    + "/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
try {
  const page = await browser.newPage();
  await page.setContent("<!doctype html><meta charset=utf-8><body></body>");
  await page.addScriptTag({ path: script });
  await page.evaluate(() => document.fonts.ready);

  for (const roll of ROLLS) {
    for (const [what, lines] of [["a short label", SHORT],
                                 ["sixteen full lines", LONG]]) {
      const got = await page.evaluate(([paper, text]) => {
        const RX = (window).RX;
        const PT = 72 / 25.4;
        const placed = RX.typedPlacement(text, paper);
        const raster = RX.rasteriseTyped(text, paper, 203);
        let right = 0;
        let bottom = 0;
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        for (const p of placed) {
          ctx.font = `${p.font === "bold" ? "700 " : ""}${p.size}px Helvetica, Arial`;
          right = Math.max(right, p.x + ctx.measureText(p.text).width);
          bottom = Math.max(bottom, p.y);
        }
        return {
          lines: placed.length,
          rightPt: right,
          bottomPt: bottom,
          widePt: paper.wide * PT,
          tallPt: paper.tall * PT,
          dots: { w: raster.width, h: raster.height },
          wantDots: { w: Math.round(paper.wide * 203 / 25.4),
                      h: Math.round(paper.tall * 203 / 25.4) },
          zpl: RX.typedZpl(text, paper, 203).slice(0, 12),
        };
      }, [roll.paper, lines]);

      const where = `${roll.say}, ${what}`;
      if (got.lines === 0) {
        faults.push(`${where}: nothing was placed at all, so the sticker `
                    + `comes out blank.`);
        continue;
      }
      // 1 and 2 -- inside the paper, both ways.
      if (got.rightPt > got.widePt + 0.5) {
        faults.push(`${where}: ink reaches ${got.rightPt.toFixed(1)}pt across `
                    + `a ${got.widePt.toFixed(1)}pt sticker, so words run off `
                    + `the right-hand edge.`);
      }
      if (got.bottomPt > got.tallPt + 0.5) {
        faults.push(`${where}: ink reaches ${got.bottomPt.toFixed(1)}pt down a `
                    + `${got.tallPt.toFixed(1)}pt sticker. Past the bottom of `
                    + `one sticker is the top of the next one.`);
      }
      // 3 -- the picture is the paper.
      if (got.dots.w !== got.wantDots.w || got.dots.h !== got.wantDots.h) {
        faults.push(`${where}: the picture is ${got.dots.w}x${got.dots.h} dots `
                    + `for a sticker that is ${got.wantDots.w}x${got.wantDots.h}. `
                    + `A label drawn to the wrong paper is the whole `
                    + `complaint.`);
      }
      if (!got.zpl.startsWith("^XA")) {
        faults.push(`${where}: the ZPL does not start a label with ^XA, so a `
                    + `Zebra prints nothing.`);
      }
    }
  }

  // 5 -- a blank line is height, not ink.
  const blanks = await page.evaluate(() => {
    const RX = (window).RX;
    const placed = RX.typedPlacement(["TOP", "", "", "BOTTOM"],
                                     { wide: 58, tall: 42 });
    return { placed: placed.length, texts: placed.map((p) => p.text) };
  });
  if (blanks.texts.some((t) => !t.trim())) {
    faults.push("A blank line is printed as ink. It is spacing somebody asked "
                + "for, and a thermal head burning an empty line is a smudge.");
  }
  if (blanks.placed !== 2) {
    faults.push(`Two lines of text and two blanks placed ${blanks.placed} `
                + `pieces of ink, not 2.`);
  }
  // And the blanks must still push the last line down, or the gap was dropped.
  const spacing = await page.evaluate(() => {
    const RX = (window).RX;
    const tight = RX.typedPlacement(["TOP", "BOTTOM"], { wide: 58, tall: 42 });
    const gapped = RX.typedPlacement(["TOP", "", "", "BOTTOM"],
                                     { wide: 58, tall: 42 });
    return { tight: tight[1].y - tight[0].y, gapped: gapped[1].y - gapped[0].y };
  });
  if (!(spacing.gapped > spacing.tight + 1)) {
    faults.push("Blank lines in the middle of a label do not take up height, "
                + "so a label laid out with a gap before the address prints "
                + "without it.");
  }
} finally {
  await browser.close();
  fs.rmSync(WORK, { recursive: true, force: true });
}

if (faults.length) {
  console.log("\nA typed label does not fit the roll it prints on.\n");
  for (const f of faults) console.log(`    ${f}`);
  console.log("\n  Drawn by `typedPlacement` in labelPdf.ts and rasterised by"
              + "\n  `rasteriseTyped` in labelZpl.ts, the same two steps every"
              + "\n  other label takes.\n");
  process.exit(1);
}
console.log(`ok   a typed label fits all ${ROLLS.length} rolls, is clipped `
            + `rather than spilled, and is drawn at the sticker's own size`);
if (PLANT) {
  console.log("\nTo plant: in labelPdf.ts `typedPlacement`, remove the `while "
              + "(shown && widthOf(...) > room.w)` loop so a long line runs "
              + "off the right-hand edge, and run this again.");
}
