/**
 * The dispensing lane fills its width. Measured, not read.
 *
 * WHY THIS IS MEASURED AND NOT INSPECTED
 *
 * This was reported three times. Twice I answered by reading the stylesheet
 * and twice I was wrong, because the stylesheet is not the question. EIGHT
 * rules set `grid-template-columns` on this band and the one that wins is
 * decided by specificity, not by where it sits in the file; and even the right
 * rule only works if `.disp-aid` is a DIRECT child, because the selector that
 * grows the band uses `:has(> .disp-aid)`, and if the markup ever nests it one
 * level deeper the rule silently stops matching.
 *
 * None of that is visible by reading. All of it is visible by putting the real
 * stylesheet and the real markup in a real browser and measuring what comes
 * out, which is what this does.
 *
 * WHAT IT ASSERTS
 *
 *   With no patient chosen the band holds patient, prescriber and medicine,
 *   and those three plus their gaps account for the WHOLE width. Any
 *   meaningful remainder is the empty fourth column that was reported.
 *
 *   With a patient chosen the medical aid field appears, the band becomes four
 *   columns, and it still accounts for the whole width: the three narrow to
 *   make room rather than the fourth being squeezed in beside them.
 *
 * Run: node qa/the-lane-fills-its-width.mjs [--plant]
 */
// The same resolved path qa/label-barcode-reads.mjs uses. Playwright is not a
// dependency of this repository; it is here because another tool on this
// machine brought it, so it is imported by the path it actually lives at
// rather than by a bare specifier that resolves to nothing.
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const CSS = join(ROOT, "frontend", "src", "styles.css");

const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
  + "chrome-headless-shell-win64/chrome-headless-shell.exe";

/** The width the band gets on the laptop this product is used on. */
const BAND = 1100;
/** Anything under this is rounding and a gap; anything over is a held column. */
const SLACK = 24;

/** The band as the app writes it. Only the structure matters here: the classes
 *  that place things, and the nesting the `:has` depends on. */
function markup(withAid) {
  const field = (cls, label) => `
    <div class="field lane-field ${cls}">
      <input placeholder="${label}" />
    </div>`;
  return `
    <div class="disp-dense">
      <div class="card sec sec-patient">
        ${field("disp-patient-field", "Patient")}
        ${field("disp-doctor", "Prescriber")}
        ${field("disp-medicine", "Medicine")}
        ${withAid ? field("disp-aid is-picked", "Scheme") : ""}
      </div>
    </div>`;
}

async function measure(page, css, withAid) {
  await page.setContent(
    `<!doctype html><meta charset="utf-8"><style>${css}</style>`
    + `<div style="width:${BAND}px">${markup(withAid)}</div>`);
  return page.evaluate(() => {
    const band = document.querySelector(".sec-patient");
    const style = getComputedStyle(band);
    const fields = [...band.querySelectorAll(":scope > .lane-field")];
    const box = band.getBoundingClientRect();
    const pad = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
    const last = fields[fields.length - 1].getBoundingClientRect();
    return {
      columns: style.gridTemplateColumns.split(/\s+/).filter(Boolean).length,
      template: style.gridTemplateColumns,
      inner: box.width - pad,
      // How much of the band is left over to the RIGHT of the last field.
      // This is the number the screenshot was pointing at.
      leftover: box.right - parseFloat(style.paddingRight) - last.right,
      fields: fields.length,
      widths: fields.map((f) => Math.round(f.getBoundingClientRect().width)),
    };
  });
}

async function check(css) {
  const browser = await chromium.launch({ executablePath: SHELL });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const bad = [];
  try {
    const three = await measure(page, css, false);
    const four = await measure(page, css, true);

    if (three.fields !== 3) {
      bad.push(`the band drew ${three.fields} fields with no patient chosen, `
               + `not 3; this guard is measuring the wrong thing`);
    }
    if (three.columns !== 3) {
      bad.push(`with no patient chosen the band resolves to ${three.columns} `
               + `columns, not 3: ${three.template}`);
    }
    if (three.leftover > SLACK) {
      bad.push(`${Math.round(three.leftover)}px of the band is left empty to `
               + `the right of the medicine field. That is a column being held `
               + `open for the medical aid, which is not on screen until a `
               + `patient is chosen. Widths: ${three.widths.join(", ")} in `
               + `${Math.round(three.inner)}px`);
    }

    if (four.columns !== 4) {
      bad.push(`once the scheme field is there the band resolves to `
               + `${four.columns} columns, not 4: ${four.template}. The `
               + `fourth field then lands in an implicit column sized to its `
               + `content, which is the same fault the other way round`);
    }
    if (four.leftover > SLACK) {
      bad.push(`${Math.round(four.leftover)}px left empty with all four `
               + `fields present. Widths: ${four.widths.join(", ")}`);
    }
    // The three must GIVE UP width rather than the fourth being added beside
    // them, which is the behaviour that was actually asked for.
    if (four.widths[0] >= three.widths[0]) {
      bad.push(`the patient field did not narrow when the scheme field `
               + `appeared: ${three.widths[0]}px then ${four.widths[0]}px. The `
               + `three are meant to make room for the fourth`);
    }
    return { bad, three, four };
  } finally {
    await browser.close();
  }
}

const css = readSource(CSS);
const planting = process.argv.includes("--plant");

if (planting) {
  // The fault as reported: a fourth column declared whether or not there is a
  // fourth field.
  const broken = css.replace(
    "grid-template-columns: minmax(0, 1.78fr) minmax(0, 1.02fr) minmax(0, .97fr);",
    "grid-template-columns: minmax(0, 1.78fr) minmax(0, 1.02fr) "
    + "minmax(0, .97fr) minmax(0, 1.2fr);");
  if (broken === css) {
    console.log("FAIL  could not plant: the lane's base rule has moved");
    process.exit(1);
  }
  const { bad } = await check(broken);
  if (!bad.length) {
    console.log("FAIL  a column was held open for a field that is not on "
                + "screen and this said nothing");
    process.exit(1);
  }
  console.log(`ok  planted fault caught: ${bad[0]}`);
  process.exit(0);
}

const { bad, three, four } = await check(css);
if (!bad.length) {
  console.log(
    `ok  measured in a browser at ${BAND}px: three fields fill the band `
    + `(${three.widths.join(" + ")} = ${Math.round(three.inner)}px, `
    + `${Math.round(three.leftover)}px over), and adding the scheme field `
    + `makes four that still fill it (${four.widths.join(" + ")})`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} thing(s) wrong with how the lane fills its width\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
