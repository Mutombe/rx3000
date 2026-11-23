/** A row's overflow menu opens somewhere it can be reached and read.
 *
 *  WHY THIS IS THE ONE TO GUARD
 *
 *  Moving four actions behind a three-dot button is only an improvement if
 *  the menu can be used. Three ways it silently cannot, each of which looks
 *  perfect on the machine it was written on:
 *
 *    1. IT OPENS INTO THE SCROLL. This button is in the LAST column of a
 *       table that scrolls horizontally. Anchored to its left edge, the menu
 *       opens off the right of the scroll container and the items are
 *       unreachable - and on a wide desktop monitor, where the table does
 *       not overflow, nothing looks wrong at all.
 *
 *    2. IT OPENS UNDER THE NEXT ROW. A table row establishes no stacking
 *       context of its own, so without a z-index the menu is painted
 *       beneath the rows below it: the top item is clickable, the rest are
 *       not, and it reads as a menu that is merely cut off.
 *
 *    3. THE ITEMS INHERIT THE CELL. A table cell is laid out for a figure -
 *       `white-space: nowrap`, centred, `text-align` from the column - and
 *       the items in this menu are sentences. Inheriting that, every hint
 *       becomes one line a mile wide and the menu is wider than the screen.
 *
 *  AND A GREYED ITEM KEEPS ITS REASON LEGIBLE. The whole argument for
 *  greying an unavailable action rather than hiding it is that it says why.
 *  At the opacity a disabled button usually gets, the reason is unreadable,
 *  which is the worst of both: the item is there, and it explains nothing.
 *
 *  Run:  node qa/a-row-menu-opens-where-it-can-be-read.mjs
 *        node qa/a-row-menu-opens-where-it-can-be-read.mjs --plant
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const CSS = join(ROOT, "frontend", "src", "styles.css");
const CHROME = "C:/Users/PC/AppData/Local/ms-playwright/"
  + "chromium_headless_shell-1228/chrome-headless-shell-win64/"
  + "chrome-headless-shell.exe";
const PW = "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/"
  + "node_modules/playwright-core/index.mjs";

/** The hint on the longest item, which is what sets the menu's width. */
const LONG_HINT = "The line already dispensed cannot change; the rest of the "
  + "script can";

/** A table built the way the register builds one: a horizontal scroll, the
 *  menu in the last cell, and more rows beneath it to be painted over. */
function page(css) {
  // A WIDE TABLE IN A NARROW CONTAINER, which is the real situation: the
  // action column is the last of eight and sits at the right of something
  // that scrolls sideways.
  //
  // THE LIST IS ON THE BODY, not in the row, because that is where
  // createPortal puts it and the only place it works. Inside the row it is
  // clipped by td.actions (overflow hidden, on purpose) and positioned
  // against the row's own transform, which row-in leaves behind as an
  // identity matrix for ever. See RowMenu.tsx.
  const cols = ["Script", "Patient", "Medicine", "Qty", "Dispenser",
                "Money", "Collected"];
  const head = cols.map((h) => "<th>" + h + "</th>").join("");
  const cells = cols.map((h) => "<td>" + h + " value</td>").join("");
  const plain = cols.map(() => "<td>next row</td>").join("");
  const item = (id, label, hint, extra) =>
    '<button role="menuitem" id="' + id + '" ' + (extra || "") + '>'
    + '<span class="rowmenu-icon">&#9998;</span>'
    + '<span class="rowmenu-words">'
    + '<span class="rowmenu-label">' + label + "</span>"
    + (hint ? '<span class="rowmenu-hint" id="' + id + 'hint">' + hint
              + "</span>" : "")
    + "</span></button>";

  return "<!doctype html><html><head><meta charset=\"utf-8\">"
    + "<style>" + css + "</style>"
    + "<style>body{margin:0;padding:0}#frame{width:900px}</style>"
    + "</head><body>"
    + '<div id="frame"><div class="dt-scroll"><table class="dt">'
    + "<thead><tr>" + head + '<th class="actions"></th></tr></thead><tbody>'
    + "<tr>" + cells + '<td class="actions">'
    + '<div class="rowmenu" id="menu">'
    + '<button class="icon-btn rowmenu-open" id="trig"'
    + ' aria-haspopup="menu">&#8942;</button></div></td></tr>'
    + '<tr id="below">' + plain + '<td class="actions"></td></tr>'
    + "<tr>" + plain + '<td class="actions"></td></tr>'
    + "</tbody></table></div></div>"
    // Placed from the trigger's rect the way place() does.
    + '<div class="rowmenu-list" role="menu" id="list"'
    + ' style="top: 40px; right: 12px;">'
    + item("first", "Correct what is still outstanding", LONG_HINT)
    + item("off", "Add something else to this bill",
           "This bill is settled, so nothing can be added", "disabled")
    + item("last", "The patient did not go through with it", "")
    + "</div></body></html>";
}

function look() {
  const cell = document.querySelector("td.actions");
  const list = document.getElementById("list");
  const trigger = document.getElementById("trig");
  const hint = document.getElementById("firsthint");
  const offHint = document.getElementById("offhint");
  const styleOf = (el) => getComputedStyle(el);
  const l = list.getBoundingClientRect();
  const c = cell.getBoundingClientRect();

  // THE QUESTION THIS GUARD EXISTS FOR. `td.actions` is `overflow: hidden`,
  // so what is actually painted at the menu's bottom item? If the cell has
  // clipped it, nothing of the item is there.
  const last = document.getElementById("last").getBoundingClientRect();
  const atLast = document.elementFromPoint(
    last.left + 12, last.top + last.height / 2);
  const lastEl = document.getElementById("last");

  return {
    position: styleOf(list).position,
    // Does any of the menu hang below the clipping cell? It must, or the
    // test is not asking the question.
    below: Math.round(l.bottom - c.bottom),
    lastItemPainted: !!atLast && lastEl.contains(atLast),
    atLast: atLast ? (atLast.id || atLast.className || atLast.tagName) : "null",
    zIndex: styleOf(list).zIndex,
    onScreen: l.left >= 0 && l.right <= window.innerWidth + 1,
    width: Math.round(l.width),
    hintWhite: styleOf(hint).whiteSpace,
    wordsWhite: styleOf(document.querySelector(".rowmenu-words")).whiteSpace,
    hintLines: Math.round(
      hint.getBoundingClientRect().height
      / parseFloat(styleOf(hint).lineHeight || "16")),
    offHintOpacity: (() => {
      let o = 1;
      for (let el = offHint; el; el = el.parentElement) {
        o *= parseFloat(getComputedStyle(el).opacity || "1");
      }
      return o;
    })(),
    triggerSquare: (() => {
      const t = trigger.getBoundingClientRect();
      return Math.abs(t.width - t.height) <= 2;
    })(),
    trigger: [Math.round(trigger.getBoundingClientRect().width),
              Math.round(trigger.getBoundingClientRect().height)],
    _rect: [Math.round(l.left), Math.round(l.top), Math.round(l.right),
            Math.round(l.bottom)],
    _viewport: [window.innerWidth, window.innerHeight],
    _traps: (() => {
      const out = [];
      for (let el = list.parentElement; el; el = el.parentElement) {
        const c = getComputedStyle(el);
        const why = [];
        if (c.transform !== "none") why.push("transform:" + c.transform);
        if (c.filter !== "none") why.push("filter:" + c.filter);
        if (c.backdropFilter && c.backdropFilter !== "none")
          why.push("backdrop-filter");
        if (c.perspective !== "none") why.push("perspective");
        if (c.contain && c.contain !== "none") why.push("contain:" + c.contain);
        if (c.willChange && c.willChange !== "auto")
          why.push("will-change:" + c.willChange);
        if (c.containerType && c.containerType !== "normal")
          why.push("container-type:" + c.containerType);
        if (why.length) {
          out.push((el.id || el.className || el.tagName) + " -> "
                   + why.join(", "));
        }
      }
      return out.length ? out : ["nothing traps it"];
    })(),
    _opacityChain: (() => {
      const out = [];
      for (let el = offHint; el; el = el.parentElement) {
        out.push((el.id || el.className || el.tagName) + "="
                 + getComputedStyle(el).opacity
                 + " disp:" + getComputedStyle(el).display);
      }
      return out;
    })(),
  };
}

async function measure(css) {
  const { chromium } = await import(PW);
  const browser = await chromium.launch({ executablePath: CHROME });
  try {
    const p = await browser.newPage({ viewport: { width: 1000, height: 700 } });
    await p.setContent(page(css), { waitUntil: "domcontentloaded" });
    /* WAIT FOR THE ROW TO FINISH ARRIVING.
       `.dt tbody tr` animates in with `transform: translateY(-6px)`, and an
       ancestor with a transform IS the containing block for a fixed
       descendant - so measured on the first frame the menu is positioned
       and clipped against the row, and reads as broken when it is not. It
       ends on `transform: none`, which traps nothing.
       (The product is safe either way: a menu cannot be open during the
       animation that brings its own row onto the screen.) */
    await p.evaluate(
      "Promise.all(document.getAnimations().map((a) => a.finished))");
    return await p.evaluate(`(${look.toString()})()`);
  } finally {
    await browser.close();
  }
}

function faults(m) {
  const found = [];
  if (m.below <= 0) {
    found.push("the whole menu fits inside the action cell, so this guard is "
      + "not asking its own question - it exists to prove the menu escapes a "
      + "cell that clips");
  }
  /* NO z-index CHECK. Portalled to the body the list is the last thing in
     the document, so it paints above the table by DOM order and a planted
     `z-index: auto` changes nothing measurable - a check that cannot fail
     is a check that teaches the next person the wrong thing about why the
     rule is there. The declaration stays for the sticky table header and
     anything else positioned, and this note is the reason it is not
     asserted. */
  if (!m.lastItemPainted) {
    found.push(`nothing of the menu's bottom item is painted at it `
      + `(${m.atLast} is) - every item below the first is unreachable, `
      + `which reads as a menu that is merely cut off`);
  }
  if (m.position !== "fixed") {
    found.push(`the menu is \`position: ${m.position}\`; it sits inside two `
      + `clipping ancestors (\`td.actions\` and \`.dt-scroll\`) and only a `
      + `fixed box escapes them`);
  }
  if (!m.onScreen) {
    found.push("the menu is off the side of the viewport; it is the last "
      + "column of the table and must open leftward from its trigger");
  }
  if (m.width > 360) {
    found.push(`the menu is ${m.width}px wide; it holds sentences and is `
      + `meant to cap out around 22rem`);
  }
  if (m.hintWhite === "nowrap" || m.wordsWhite === "nowrap") {
    found.push(`the items inherited \`white-space: nowrap\` from the action `
      + `cell (hint: ${m.hintWhite}, words: ${m.wordsWhite}), so every hint `
      + `is one line as wide as it is long`);
  }
  if (m.hintLines < 2) {
    found.push(`the longest hint rendered on ${m.hintLines} line in a `
      + `${m.width}px menu, so it is not wrapping`);
  }
  if (m.offHintOpacity < 0.6) {
    found.push(`the reason on a greyed item renders at `
      + `${m.offHintOpacity.toFixed(2)} opacity; the whole argument for `
      + `greying an action rather than hiding it is that it says why`);
  }
  if (!m.triggerSquare) {
    found.push(`the three-dot trigger is ${m.trigger[0]}x${m.trigger[1]}; it `
      + `holds one glyph, and a button wider than its contents reads as a `
      + `word that failed to load`);
  }
  return found;
}

const MENU = join(ROOT, "frontend", "src", "components", "RowMenu.tsx");

/** What the component has to keep doing for the pixels above to be real.
 *
 *  The measurement puts the list on the body by hand, because that is where
 *  `createPortal` puts it. If the component stops portalling, every pixel
 *  check above still passes and the menu is clipped to its cell again.
 */
function sourceFaults(src) {
  const found = [];
  if (!/createPortal\(/.test(src) || !/document\.body\)/.test(src)) {
    found.push("RowMenu no longer portals its list to `document.body`; "
      + "inside the row it is clipped by `td.actions` and positioned "
      + "against the row's own identity-matrix transform, and the pixel "
      + "checks here would not notice because they place it by hand");
  }
  // THE CLICK-OUTSIDE HANDLER HAS TO KNOW ABOUT BOTH BOXES. Portalled, the
  // list is not inside the trigger's wrapper, so a handler that checks only
  // the wrapper reads a click on a menu ITEM as a click outside: the menu
  // closes and the action never runs. Nothing on screen says why.
  const away = src.match(/function away[\s\S]*?setOpen\(false\);[\s\S]{0,40}?\}/);
  if (!away) {
    found.push("RowMenu's click-outside handler is no longer shaped the way "
      + "this guard knows, so it cannot be checked");
  } else if (!/box\.current/.test(away[0]) || !/list\.current/.test(away[0])) {
    found.push("RowMenu's click-outside handler does not test both the "
      + "trigger and the portalled list, so a click on a menu item counts "
      + "as a click outside - the menu closes and the action never runs");
  }
  if (!/addEventListener\("scroll", place, true\)/.test(src)) {
    found.push("RowMenu does not re-place the list on scroll (in capture, "
      + "because the scroll happens on `.dt-scroll` rather than the "
      + "window); a fixed box does not travel with the row it points at, so "
      + "it ends up labelling a different row");
  }
  return found;
}

const SOURCE_PLANTS = [
  ["the list rendered in the row instead of portalled out of it",
   /createPortal\(/, "NOT_A_PORTAL(("],
  ["a click on a menu item counted as a click outside",
   /if \(!box\.current\?\.contains\(t\) && !list\.current\?\.contains\(t\)\) \{/,
   "if (!box.current?.contains(t)) {"],
  ["the menu left behind when the table scrolls",
   /window\.addEventListener\("scroll", place, true\);/, ""],
];

const PLANTS = [
  ["the items left to inherit the nowrap of the cell they sit in",
   /\.rowmenu-hint \{ white-space: normal; \}/,
   "/* planted: relied on inheritance */"],
  ["a greyed item's reason faded until it says nothing",
   /(\.rowmenu-list > button:disabled \{[\s\S]*?)opacity: 1;/, "$1opacity: 0.4;"],
  // The trigger is an `.icon-btn`, which is where its square comes from.
  // Planted as the class it used to carry: `.btn.small` is two classes and
  // beats anything `.rowmenu-open` can say, so it rendered 41x32 beside two
  // 39x32 neighbours and nothing in the stylesheet could correct it.
  ["a trigger sized by the full-height control width, not its own height",
   /width: var\(--control-sm\); height: var\(--control-sm\); padding: 0;/,
   "width: var(--control); height: var(--control-sm); padding: 0 12px;"],
];

const css = readFileSync(CSS, "utf-8");

const src = readFileSync(MENU, "utf-8");

if (process.argv.includes("--plant")) {
  let worst = 0;
  for (const [called, pattern, instead] of SOURCE_PLANTS) {
    if (!pattern.test(src)) {
      console.log(`FAIL  could not plant ${called}: the code it rewrites is `
        + `no longer shaped the way this guard knows`);
      worst = 1;
      continue;
    }
    const found = sourceFaults(src.replace(pattern, instead));
    if (found.length) {
      console.log(`ok  planted fault caught - ${called}:`);
      console.log(`      ${found[0].slice(0, 150)}`);
    } else {
      console.log(`FAIL  planted ${called} and nothing was reported`);
      worst = 1;
    }
  }
  for (const [called, pattern, instead] of PLANTS) {
    if (!pattern.test(css)) {
      console.log(`FAIL  could not plant ${called}: the rule it rewrites is `
        + `no longer shaped the way this guard knows`);
      worst = 1;
      continue;
    }
    const found = faults(await measure(css.replace(pattern, instead)));
    if (found.length) {
      console.log(`ok  planted fault caught - ${called}:`);
      console.log(`      ${found[0].slice(0, 150)}`);
    } else {
      console.log(`FAIL  planted ${called} and nothing was reported`);
      worst = 1;
    }
  }
  process.exit(worst);
} else {
  const m = await measure(css);
  if (process.argv.includes("--show")) console.log(JSON.stringify(m, null, 1));
  const found = [...sourceFaults(src), ...faults(m)];
  if (!found.length) {
    console.log(`ok  the row menu is portalled out of the table, placed from its trigger, `
      + `${m.width}px wide with its hints wrapping, above the rows below it, `
      + `greyed item's reason stays legible`);
    process.exit(0);
  }
  for (const said of found) console.log(`FAIL  ${said}`);
  process.exit(1);
}
