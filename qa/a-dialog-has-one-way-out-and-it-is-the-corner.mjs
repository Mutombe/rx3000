/** Every dialog's X is in the top right corner, in every shape of dialog.
 *
 *  WHAT WAS REPORTED
 *
 *  "IN THE MODAL THAT APEARS AFTER I SELECT A MECIDINE, the 'X' close is
 *  misplace its actually clustered the left instead of being in a good
 *  position in the top right corner... some modals still dont have the 'X'
 *  button... in things like [Enrol fingerprints] the 'X' is duplicated. why
 *  cant you just do something right consistently accross the interface"
 *
 *  Three complaints, three different faults, one habit behind them: a change
 *  made across 113 dialogs by pattern-matching source, with nothing afterwards
 *  that looked at the result.
 *
 *  WHY THE CORNER MOVED, WHICH NO AMOUNT OF READING THE SOURCE WOULD FIND
 *
 *  `.modal-shut` reached the corner with `float: right`. Float is ignored
 *  outright inside a flex or grid container, and six of this product's
 *  biggest dialogs are flex columns:
 *
 *      .disp-finish, .disp-edit, .disp-check,
 *      .disp-lane-modal, .pt-history, .pt-card { display: flex; … }
 *
 *  Pay & dispense, the line editor, the line check, the lane panel, the
 *  patient history, the patient card. In those the X stopped being a float
 *  and became the first item in the column: top LEFT, above the heading. The
 *  markup was identical in all 113 dialogs and correct in all of them; the
 *  rule two thousand lines further down the stylesheet decided which ones
 *  worked. Neither rule is wrong on its own.
 *
 *  That is the shape worth guarding. It is not about one dialog, and it
 *  cannot be checked by reading either file.
 *
 *  SO EVERY SHAPE IS MOUNTED AND MEASURED
 *
 *  The class lists are read out of the product's own source at run time, so a
 *  dialog shape added next month is measured without this file being touched
 *  — a guard with a hand-written list of shapes goes stale on the first new
 *  dialog and then passes for ever.
 *
 *  The markup mounted is the contract `ModalClose` emits, not a copy of any
 *  one dialog: the question asked is whether the stylesheet puts that element
 *  in the corner inside that box, and that depends on the box's classes and
 *  nothing else.
 *
 *  AND THE SOURCE IS COUNTED, because placement is only one of the three
 *  faults. A dialog with no X and a dialog with two both render perfectly.
 *
 *  THE PLANT
 *
 *  `PLANT=1` puts `float: right` back on `.modal-shut`. That is the original
 *  fault exactly, it looks right in the six ordinary dialogs, and it must
 *  make this file fail on the flex ones.
 */
import fs from "node:fs";
import path from "node:path";

/** How far the X may sit from the dialog's top right corner, in pixels.
 *  It is drawn at -6px into the padding, so the corner is a few px, and a
 *  left-aligned one in a 660px dialog is six hundred out. Nothing lands in
 *  between by accident. */
const CORNER = 48;

const SRC = path.resolve("frontend/src");
const PLANT = !!process.env.PLANT;

/** Walk the product's dialogs out of its own source.
 *
 *  Returns the distinct class lists, and the counts needed for the two
 *  faults a rendered measurement cannot see.
 */
function readTheDialogs() {
  const files = [];
  (function walk(dir) {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.name.endsWith(".tsx")) files.push(p);
    }
  })(SRC);

  const shapes = new Map();
  const noCorner = [];
  const doubled = [];

  for (const file of files) {
    const t = fs.readFileSync(file, "utf8");
    if (!t.includes("modal")) continue;
    // A box is a div, form or section whose class list contains `modal`.
    // Both spellings: a quoted list, and the one template literal in the
    // product — `{`modal disp-finish is-${stage}`}`, which is Pay &
    // dispense, and which every source sweep so far has missed because they
    // all matched a quoted attribute.
    const open = /<(?:div|form|section)\s+className=(?:"([^"]*)"|\{`([^`]*)`\})/g;
    let m;
    while ((m = open.exec(t))) {
      const raw = (m[1] ?? m[2] ?? "");
      const cls = raw.replace(/\$\{[^}]*\}/g, " ").split(/\s+/).filter(Boolean);
      if (!cls.includes("modal")) continue;
      const end = closeOf(t, m.index);
      const body = t.slice(m.index, end);
      const corners = (body.match(/<ModalClose\b/g) || []).length;
      const where = `${path.basename(file)}:${lineAt(t, m.index)}`;
      if (corners === 0) noCorner.push(where);
      if (corners > 1) doubled.push(`${where} (${corners})`);
      // A second way out that is not a ModalClose: an icon-only button, which
      // is how thirteen dialogs ended up with two Xs side by side.
      const alsoIcon = body.match(
        /<button\b[^]{0,200}?>\s*(?:<X\b[^>]*\/>|Close|Cancel|×)\s*<\/button>/g);
      if (corners >= 1 && alsoIcon) doubled.push(`${where} (and a hand-rolled one)`);
      const key = cls.join(" ");
      if (!shapes.has(key)) shapes.set(key, where);
    }
  }
  return { shapes, noCorner, doubled };
}

function lineAt(s, i) { return s.slice(0, i).split("\n").length; }

/** The end of an element, braces and quotes tracked, because a JSX attribute
 *  holds arrow functions and `[^>]` cannot survive the `>` in one. */
function closeOf(s, start) {
  const name = /^<(\w+)/.exec(s.slice(start))[1];
  let i = endOfTag(s, start);
  if (s[i - 2] === "/") return i;
  let depth = 1;
  const pat = new RegExp(`</?${name}\\b`, "g");
  pat.lastIndex = i;
  let m;
  while (depth && (m = pat.exec(s))) {
    depth += s[m.index + 1] === "/" ? -1 : 1;
    i = endOfTag(s, m.index);
    pat.lastIndex = i;
  }
  return i;
}

function endOfTag(s, i) {
  let depth = 0, quote = "";
  for (; i < s.length; i++) {
    const c = s[i];
    if (quote) { if (c === quote && s[i - 1] !== "\\") quote = ""; }
    else if (c === '"' || c === "'" || c === "`") quote = c;
    else if (c === "{") depth++;
    else if (c === "}") depth--;
    else if (c === ">" && depth === 0) return i + 1;
  }
  return s.length;
}

export default async function run(page) {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("http://localhost:5180/login", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1200);
  const boxes = await page.locator("input").all();
  await boxes[0].fill("admin");
  await boxes[1].fill("admin123");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(3500);

  const { shapes, noCorner, doubled } = readTheDialogs();
  const out = { shapes: shapes.size, measured: [], failures: [] };

  for (const w of noCorner) out.failures.push(`${w}: no way out at all`);
  for (const w of doubled) out.failures.push(`${w}: two ways out`);

  if (shapes.size < 20) {
    // The source walk found almost nothing, which means it is broken rather
    // than the product being clean. A guard that reports green because it
    // measured nothing is the failure mode this product has met before.
    out.failures.push(`only ${shapes.size} dialog shapes found in source; `
                      + `the walk is wrong, not the product`);
    out.ok = false;
    return out;
  }

  if (PLANT) {
    await page.addStyleTag({
      content: ".modal-shut { float: right !important;"
             + " margin-left: 0 !important; align-self: auto !important; }",
    }).catch(() => {});
  }

  // Mount each shape in turn and ask where the corner landed. The dialog is
  // built from the same pieces `ModalClose` and the dialogs emit: the box,
  // the button, a sticky heading and enough body to have a height.
  const results = await page.evaluate((lists) => {
    const host = document.createElement("div");
    host.className = "modal-backdrop";
    host.style.visibility = "hidden";
    document.body.appendChild(host);
    const seen = [];
    for (const cls of lists) {
      host.innerHTML =
        `<div class="${cls}">`
        + `<button type="button" class="modal-shut" aria-label="Close">x</button>`
        + `<h2>A dialog</h2><p>Some body text, so the box has a height.</p>`
        + `<div class="modal-actions"><button class="btn">Do it</button></div>`
        + `</div>`;
      const box = host.firstElementChild;
      const shut = box.querySelector(".modal-shut");
      const b = box.getBoundingClientRect();
      const s = shut.getBoundingClientRect();
      seen.push({
        cls,
        fromRight: Math.round(b.right - s.right),
        fromTop: Math.round(s.top - b.top),
        boxDisplay: getComputedStyle(box).display,
      });
    }
    host.remove();
    return seen;
  }, [...shapes.keys()]);

  for (const r of results) {
    const where = shapes.get(r.cls);
    const wrong = r.fromRight > CORNER || r.fromTop > CORNER
      || r.fromRight < -CORNER || r.fromTop < -CORNER;
    out.measured.push({ ...r, where, ok: !wrong });
    if (wrong) {
      out.failures.push(
        `${where}  .${r.cls.split(" ").join(".")} (${r.boxDisplay}): `
        + `the X is ${r.fromRight}px from the right and ${r.fromTop}px from `
        + `the top of the dialog`);
    }
  }

  out.ok = out.failures.length === 0;
  // Only the ones that failed are printed in full; a hundred good rows is
  // noise that hides the one bad one.
  out.measured = out.measured.filter((r) => !r.ok);
  return out;
}
