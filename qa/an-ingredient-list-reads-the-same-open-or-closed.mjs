/** A line's ingredients are drawn the same whether its row is selected or not.
 *
 * WHY THIS ONE
 *
 * The dispensing table puts the open row's EDITOR in a sunk well, indented,
 * via `.rx-item.is-open > *:not(.rx-item-head)` - a selector that reaches
 * every child of an open row. The ingredients panel is such a child, so
 * without being exempted it would take the well's background and a second
 * indent the moment somebody clicked the row, and lose both when they clicked
 * another one.
 *
 * That is not a cosmetic wobble. "What this line is billed to the aid as" is
 * the same fact whichever row happens to be selected, and a thing drawn two
 * ways is a thing a dispenser has to work out is one thing. It is also
 * invisible to anybody testing with a single row on screen, because the first
 * row is open by default - which is how it would have shipped.
 *
 * Also checks the arrangement that makes the panel readable at all: the
 * heading sits over the column it heads, and the ingredients are indented
 * under the medicine rather than under the caret.
 *
 * Run: node qa/an-ingredient-list-reads-the-same-open-or-closed.mjs [--plant]
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const CSSFILE = join(ROOT, "frontend/src/styles.css");
const CHROME = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";

const ICON = `<svg width="16" height="16"><circle cx="8" cy="8" r="5"/></svg>`;
const row = (name, open, parts) => `
<div class="rx-item${open ? " is-open" : ""}">
  <div class="rx-item-head">
    <span class="rx-item-name tone-medicine"><span class="cell-text">${name}</span></span>
    <span class="rx-item-qty">30</span><span class="rx-item-sig">One at night</span>
    <span class="rx-item-dx">I10</span><span class="rx-item-rpt">0</span>
    <span class="rx-item-days">30</span><span class="rx-item-auto"></span>
    <span class="rx-item-money">33.33</span><span class="rx-item-margin">24%</span>
    <span class="rx-item-actions"><button class="rx-icon is-split">${ICON}</button></span>
  </div>
  ${parts ? `<div class="rx-parts">
    <div class="rx-parts-head">
      <span>Billed to the aid as<span class="rx-parts-why">${ICON}</span></span>
      <span class="rx-parts-h">Qty</span>
      <span class="rx-parts-h rx-parts-total">Share of 33.33</span>
    </div>
    <ul class="rx-parts-list">
      <li><span class="rx-parts-name tone-medicine">AMLODIPINE 5MG</span>
          <input class="rx-parts-qty" value="30"><input class="rx-parts-amt" value="12">
          <button class="rx-icon is-remove">${ICON}</button></li>
      <li><span class="rx-parts-name tone-medicine">TELMISARTAN 40MG</span>
          <input class="rx-parts-qty" value="30"><input class="rx-parts-amt" value="24">
          <button class="rx-icon is-remove">${ICON}</button></li>
    </ul>
  </div>` : ""}
</div>`;

async function measure() {
  const CSS = readFileSync(CSSFILE, "utf8");
  const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;padding:12px;background:#fff}.disp-grid{padding:8px 12px}</style>
</head><body class="disp-dense"><div class="disp-grid">
  ${row("AMLOTEL 5/40MG", true, true)}
  ${row("CO-DIOVAN 160/12.5MG", false, true)}
</div></body></html>`;
  const f = join(HERE, "_parts-guard.html");
  writeFileSync(f, html, "utf8");
  const b = await chromium.launch({ executablePath: CHROME });
  const p = await b.newPage({ viewport: { width: 1180, height: 700 } });
  await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
  const m = await p.evaluate(() => {
    const r = (e) => e.getBoundingClientRect();
    const look = (el) => {
      const panel = el.querySelector(".rx-parts");
      const head = panel.querySelector(".rx-parts-head");
      const total = panel.querySelector(".rx-parts-total");
      const rows = [...panel.querySelectorAll(".rx-parts-list > li")];
      const name = el.querySelector(".rx-item-name");
      return {
        indent: Math.round(r(panel).left - r(el).left),
        // WHERE THE WORDS ACTUALLY LAND, not where the box starts.
        // The open row's well is applied as PADDING, which moves the
        // contents without moving the element's border box - so a check on
        // the box alone watched the one measurement the fault does not
        // touch, and called it fixed.
        contentIndent: Math.round(
          r(panel.querySelector(".rx-parts-name")).left - r(el).left),
        paint: getComputedStyle(panel).backgroundColor,
        rule: getComputedStyle(panel).borderLeftWidth,
        // SQUARE AT BOTH ENDS, read off the computed style rather than the
        // declaration. The panel sets `border-radius: 0` on itself and was
        // STILL curved: `.rx-item.is-open > *:not(.rx-item-head):last-child`
        // rounds the bottom of the open row's well, the panel is that last
        // child whenever a line is split, and that selector is the more
        // specific one. Two rules had been exempted and this was the third.
        // Nothing but the computed value would have caught it.
        radius: getComputedStyle(panel).borderRadius,
        totalRight: Math.round(r(total).right),
        amtRight: Math.round(r(rows[0].querySelector(".rx-parts-amt")).right),
        headBottom: Math.round(r(head).bottom),
        firstRowTop: Math.round(r(rows[0]).top),
        nameLeft: Math.round(r(rows[0].querySelector(".rx-parts-name")).left),
        medicineLeft: Math.round(r(name).left),
        rowRight: Math.round(r(el).right),
        panelRight: Math.round(r(panel.querySelector(".rx-parts-list")).right),
      };
    };
    const items = [...document.querySelectorAll(".rx-item")];
    return { open: look(items[0]), shut: look(items[1]) };
  });
  await b.close();
  try { unlinkSync(f); } catch {}
  return m;
}

function faults(m) {
  const bad = [];
  const { open, shut } = m;

  // 1. THE HEADLINE: one fact, drawn one way.
  if (open.indent !== shut.indent || open.contentIndent !== shut.contentIndent) {
    bad.push(`the ingredients sit ${open.contentIndent}px in on the selected `
      + `row and ${shut.contentIndent}px in on the others, so the same fact `
      + `moves when somebody clicks elsewhere`);
  }
  for (const [where, got] of [["the selected row", open], ["the others", shut]]) {
    if (!/^0px$/.test(got.radius)) {
      bad.push(`the rule down the side of the ingredients is rounded on `
        + `${where} - border-radius ${got.radius}. A 2px line that curves at `
        + `the end reads as a shape somebody drew rather than an edge.`);
    }
  }
  if (open.paint !== shut.paint) {
    bad.push(`the ingredients are painted ${open.paint} on the selected row `
      + `and ${shut.paint} on the others`);
  }

  for (const [which, g] of [["selected", open], ["unselected", shut]]) {
    // 2. A rule, not a box.
    if (parseFloat(g.rule) < 1) {
      bad.push(`the ${which} row's ingredients have no left rule, so nothing `
        + `says they belong to the line above`);
    }
    // 3. The heading sits over the column it heads.
    if (Math.abs(g.totalRight - g.amtRight) > 2) {
      bad.push(`"Share of" is ${Math.abs(g.totalRight - g.amtRight)}px off `
        + `the column of shares it is the total of (${which} row)`);
    }
    // 4. Under the medicine, not under the whole row.
    if (g.indent <= 0) {
      bad.push(`the ${which} row's ingredients start at the row's own left `
        + `edge, so they read as the next line rather than part of this one`);
    }
    if (g.nameLeft < g.medicineLeft) {
      bad.push(`an ingredient (${g.nameLeft}px) sits left of the medicine it `
        + `belongs to (${g.medicineLeft}px) on the ${which} row`);
    }
    // 5. Nothing escapes.
    if (g.panelRight > g.rowRight + 1) {
      bad.push(`the ingredients run ${g.panelRight - g.rowRight}px past the `
        + `row (${which})`);
    }
    if (g.firstRowTop < g.headBottom - 1) {
      bad.push(`the first ingredient overlaps the heading (${which} row)`);
    }
  }
  return bad;
}

async function report() {
  const bad = faults(await measure());
  if (bad.length) {
    console.log(`FAIL  ${bad.length} fault(s):`);
    for (const b of bad) console.log("   -", b);
    return 1;
  }
  console.log("ok  a line's ingredients read the same whether its row is "
    + "selected or not, indented under the medicine behind one rule");
  return 0;
}

async function plant() {
  const src = readFileSync(CSSFILE, "utf8");
  const anchor = ":not(.rx-item-head):not(.rx-parts)";
  if (!src.includes(anchor)) {
    console.log("FAIL  could not plant: the ingredients are no longer exempt "
      + "from the open row's well, so plant mode is testing nothing");
    return 1;
  }
  writeFileSync(CSSFILE, src.split(anchor).join(":not(.rx-item-head)"), "utf8");
  let caught = false, said = "";
  try {
    said = execFileSync(process.execPath, [fileURLToPath(import.meta.url)],
      { encoding: "utf8", cwd: ROOT });
  } catch (e) {
    caught = true; said = (e.stdout || "") + (e.stderr || "");
  } finally {
    writeFileSync(CSSFILE, src, "utf8");
  }
  if (caught) {
    console.log("ok  planted fault caught: the ingredients changed appearance "
      + "according to which row was selected");
    for (const l of said.split("\n")) {
      if (l.trim().startsWith("-")) console.log("     ", l.trim().slice(0, 150));
    }
    return 0;
  }
  console.log("FAIL  planted fault NOT caught. It said:\n" + said.slice(0, 600));
  return 1;
}

process.exit(process.argv.includes("--plant") ? await plant() : await report());
