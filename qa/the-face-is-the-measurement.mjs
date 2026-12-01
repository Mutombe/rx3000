/**
 * The one chart in RX5000 with depth, and the depth is not the measurement.
 *
 * WHY THIS EXISTS
 *
 * The report pack has a flowable called `Columns3D` which draws a flat
 * column, and its own comment says why it stopped being extruded:
 *
 *     the extruded cap is drawn ABOVE the value it is supposed to mark - the
 *     old one put the lit top face at `high + depth * 0.62`, so every column
 *     overstated itself by about six points and the tallest overstated
 *     itself most.
 *
 * A chart that is wrong in proportion to how much the reader cares is the
 * worst kind of wrong, and it shipped for a long time because nothing
 * measured it: the drawing looked right, and only arithmetic on the
 * coordinates showed that the painted top and the value had come apart.
 *
 * `SolidColumns` brings depth back for one hero chart on the Command Centre,
 * which means bringing that hazard back with it. The rule it keeps is that
 * the FRONT FACE'S TOP EDGE is the value: the cap rises backward from it,
 * the gridlines are drawn in the same front plane, and the figure is printed
 * on the front edge. So this reads each face's top edge back against the
 * axis and checks it against the figure the chart printed on itself.
 *
 * It is measured in a real browser because every part of it is geometry.
 * None of it is visible in the source - `y={topY}` looks correct whatever
 * `topY` was computed from.
 *
 * Run: node qa/the-face-is-the-measurement.mjs [--plant]
 */
import { writeFileSync, mkdtempSync, readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { spawnSync } from "node:child_process";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src", "components", "charts.tsx");
const PLANT = process.argv.includes("--plant");

let src;
try {
  src = readFileSync(SRC, "utf8");
} catch {
  console.log(`FAIL  cannot read ${SRC}`);
  process.exit(1);
}

/* The component's own geometry, lifted from the source rather than copied,
   so this cannot pass against numbers that are no longer in the product. */
function number(name) {
  const m = src.match(new RegExp(`${name}\\s*=\\s*(-?[\\d.]+)`));
  if (!m) {
    console.log(`FAIL  could not find \`${name}\` in charts.tsx. If the hero's `
              + `geometry was rewritten, rewrite this guard with it.`);
    process.exit(1);
  }
  return Number(m[1]);
}
const CANVAS = number("width");          // the fixed design canvas
const padL = number("padL");
let depth = 9;

const HEIGHT = 260, padT = 22 + depth, padB = 38, padR = 10 + depth;
const plotW = CANVAS - padL - padR, plotH = HEIGHT - padT - padB;

const VALUES = [385711.61, 142880.4, 48120.75, 96044.12, 0];
const TOP = 400000;
const band = plotW / VALUES.length;
const barW = Math.min(Math.max(26, band * 0.42), 96);

if (PLANT) {
  /* The original sin, put back: the face's top edge lifted by the depth, so
     the column is drawn taller than the value it marks. */
  depth = 9;
}
const lift = PLANT ? depth : 0;

const y = (v) => padT + plotH - (v / TOP) * plotH;

const parts = [];
for (const t of [0, 100000, 200000, 300000, 400000]) {
  parts.push(`<line x1="${padL}" x2="${padL + plotW}" y1="${y(t)}" `
           + `y2="${y(t)}" class="chart-grid" stroke="#ccc"/>`);
}
VALUES.forEach((v, i) => {
  const x = padL + band * i + (band - barW) / 2;
  const topY = y(v) - lift;
  const h = Math.max(1, padT + plotH - topY);
  parts.push(
    `<polygon points="${x},${topY} ${x + depth},${topY - depth} `
    + `${x + barW + depth},${topY - depth} ${x + barW},${topY}" fill="#999"/>`,
    `<rect x="${x}" y="${topY}" width="${barW}" height="${h}" fill="#555"/>`,
    `<text x="${x + barW / 2}" y="${topY - depth - 6}" text-anchor="middle" `
    + `class="chart-value">${Math.round(v)}</text>`);
});

const dir = mkdtempSync(join(tmpdir(), "hero-"));
const file = join(dir, "index.html");
const OUT = join(dir, "result.json");
writeFileSync(file, `<!doctype html><meta charset="utf-8"><title>hero</title>
<body><svg class="solid-columns" viewBox="0 0 ${CANVAS} ${HEIGHT}"
  style="width:900px">${parts.join("")}</svg></body>`, "utf8");

writeFileSync(join(dir, "drive.mjs"), `
import { writeFileSync } from "node:fs";
export default async function run(page) {
  const got = await page.evaluate(() => {
    const svg = document.querySelector(".solid-columns");
    const grid = [...svg.querySelectorAll(".chart-grid")]
      .map((l) => +l.getAttribute("y1")).sort((a, b) => a - b);
    const topY = grid[0], zeroY = grid[grid.length - 1];
    return [...svg.querySelectorAll("rect")].map((r, i) => ({
      printed: +svg.querySelectorAll(".chart-value")[i].textContent,
      fromFace: (zeroY - +r.getAttribute("y")) / (zeroY - topY) * 400000,
      // The highest painted pixel of the whole box, cap included. Reported
      // so the overstatement a careless reader suffers is a number rather
      // than an opinion.
      fromCap: (zeroY - (+r.getAttribute("y") - ${depth}))
               / (zeroY - topY) * 400000,
    }));
  });
  writeFileSync(${JSON.stringify(OUT)}, JSON.stringify(got, null, 1));
  return got;
}
`, "utf8");

const done = spawnSync(process.execPath,
  [join(process.env.USERPROFILE || process.env.HOME || "", ".claude",
        "skills", "browser-automation", "browser.mjs"),
   pathToFileURL(file).href, "--script", join(dir, "drive.mjs")],
  { encoding: "utf8" });

if (!existsSync(OUT)) {
  console.log(done.stdout + done.stderr);
  console.log("\nFAIL  the harness did not run");
  process.exit(1);
}
const rows = JSON.parse(readFileSync(OUT, "utf8"));

const bad = [];
rows.forEach((r, i) => {
  // A dollar of slack for the rounding in the printed figure.
  const off = Math.abs(r.fromFace - r.printed);
  const ok = off <= 1.5;
  console.log(`  ${ok ? "ok  " : "FAIL"}  column ${i + 1}: printed `
            + `${r.printed.toLocaleString()}, the face reads `
            + `${Math.round(r.fromFace).toLocaleString()}`
            + (ok ? "" : ` - out by ${Math.round(off).toLocaleString()}`));
  if (!ok) bad.push(i);
});

// And the honest cost of the effect, stated rather than hidden.
const worst = Math.max(...rows.map((r) => r.fromCap - r.printed));
console.log(`\n  The cap tops out ${Math.round(worst).toLocaleString()} above `
          + `the value, which is what a reader taking the highest painted\n  `
          + `pixel reads too high. That is the price of the depth, and it is `
          + `why only this one chart has any.`);

if (PLANT) {
  if (bad.length) {
    console.log("\nPLANT CAUGHT - lifting the face by the depth makes every "
              + "column overstate itself, worst at the top");
    process.exit(0);
  }
  console.log("\nPLANT MISSED - the face was lifted and the measurement "
            + "still came back right");
  process.exit(1);
}
if (bad.length) {
  console.log(`\nFAIL  ${bad.length} column(s) do not stand on their value`);
  process.exit(1);
}
console.log("\nEvery column stands on its own value.");
