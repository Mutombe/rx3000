/**
 * A panel says what it is. It does not stand there explaining itself.
 *
 * WHAT WENT WRONG
 *
 * Nearly every card and dialog in this product opened with a heading and then
 * a paragraph underneath it describing what the heading already named. Each
 * sentence was worth writing — they say things somebody genuinely needs once —
 * and sixty of them, always on, are the reason a screen reads as a novel. The
 * complaint, verbatim: "a lot of our pages have too much descriptional text,
 * and truth be told its really boring to read them and they confuse users
 * unless those users are technical... its happening in loads of pages."
 *
 * The till screen was the one pointed at. Three panels on it opened with a
 * paragraph, a fourth closed with one, and six printer settings each carried a
 * sentence under their name — twelve lines of reading wrapped around six
 * dropdowns, every one of them the same on every visit.
 *
 * THE RULE
 *
 * A STANDING explanation — prose that is identical every time the screen is
 * drawn, because no value from the server appears in it — does not occupy the
 * page. It goes behind the info icon on the heading it explains, where it is
 * one hover or one press away. See components/InfoHint.
 *
 * WHAT IS NOT A STANDING EXPLANATION, and so stays exactly where it is:
 *
 *   - anything carrying a figure, a name or a date, because that is the
 *     answer somebody came for and it changes;
 *   - an empty state, because the sentence IS the panel's content — there is
 *     nothing else in it to read;
 *   - a warning, an error or a consequence, which is the one thing that must
 *     never be a hover: `alert`, `warn`, `error` and the `-empty` classes are
 *     all passed over here on purpose.
 *
 * WHAT THIS MEASURES
 *
 * Two shapes, both read from the source rather than the screen, because both
 * are a fact about how the markup is written and neither needs a browser:
 *
 *   1. a heading, and then a paragraph of standing prose directly under it;
 *   2. a paragraph of standing prose as the last thing in a <section>.
 *
 * Run: node qa/a-panel-does-not-explain-itself-out-loud.mjs [--plant]
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");

/** Shorter than this is a label, not a paragraph somebody has to read past. */
const TOO_LONG = 45;

/** THE THREE THINGS THAT ARE NOT A STANDING EXPLANATION.
 *
 *  A tone — `alert`, `warn`, `error`, `blocked` — is the one thing that must
 *  never become a hover, so it is passed over here on purpose.
 *
 *  `data-said` is a claim somebody makes in the markup: this paragraph is what
 *  the panel has to SAY, not a description of it. An empty state wears it, and
 *  so does a consequence that belongs in front of the person reading it. It is
 *  greppable and it is reviewable, which an allowlist buried in this file
 *  would not be. An ATTRIBUTE and not a class, because it says something about
 *  the sentence and nothing about how it looks — a class that styles nothing
 *  is dead weight, and `dead-classes.py` is right to say so.
 *
 *  `empty`, `alert` and `pub-` are read off the BLOCK the paragraph sits in
 *  rather than the paragraph itself, because that is where they are written:
 *  an empty state is a `<div className="empty">` with a heading and a sentence
 *  in it, a warning is a `<div className="alert">` whose second line carries
 *  the reasoning, and the welcome and training pages are `pub-` throughout.
 *  All three are prose somebody is meant to read — the first because there is
 *  nothing else in the card, the second because it is the warning, the third
 *  because reading it is the entire point of the page.
 *
 *  `pp-` is the same argument for the portals a patient, a driver or a
 *  prescriber opens. The whole case for hiding an explanation is that it is
 *  furniture BY THE TENTH VISIT; somebody who looks at their own record twice
 *  a year never reaches the tenth visit, so there is no furniture to clear. */
const NOT_AN_EXPLANATION =
  /\bdata-said\b|alert|warn|error|danger|blocked|\bpub-|\bpp-/;

/** How far back to look for the block a paragraph sits in. Far enough to
 *  clear a heading and an icon, not far enough to reach the panel before. */
const AROUND = 300;
const THE_BLOCK_IS_PROSE =
  /className="[^"]*(\bempty\b|-empty\b|\bpub-|\balert\b|is-warn|is-bad)/;

/** A paragraph that only appears in SOME states is one of those states.
 *
 *  "Every line on this order has already been received" reads exactly like
 *  furniture and is an empty state; the branch it sits in is the tell. This
 *  is read off the markup rather than trusted to a reviewer, because moving
 *  one of these behind an icon hides the answer somebody was waiting for. */
const ONLY_SOMETIMES = /(&&|\?|:)\s*\(\s*$/;

/* Prose, and only prose: no {expression} anywhere inside, which is what makes
   it the same on every visit. A little inline markup is still prose. */
const PROSE = "((?:[^<{}]|<(?:b|i|em|strong|code|br|small)\\b[^<>]*>"
            + "|</(?:b|i|em|strong|code|small)>|&[a-z]+;)+?)";

/** A heading, then a standing paragraph directly under it. */
const UNDER_A_HEADING = new RegExp(
  "<(h[1-4])\\b[^>]*>"
  + "(?:\\s*<[A-Z][\\w.]*[^<>]*/>)?"
  + "\\s*([^<>{}]{2,70}?)\\s*"
  + "</\\1>"
  + "\\s*(?:\\{/\\*(?:(?!\\*/).)*\\*/\\}\\s*)*"
  + "<p\\b([^<>]*)>" + PROSE + "</p>",
  "gs");

/** A standing paragraph as the last thing in a panel. */
const CLOSING_A_PANEL = new RegExp(
  "<p\\b([^<>]*)>" + PROSE + "</p>\\s*</section>",
  "gs");

/** AND ANYWHERE ELSE AT ALL.
 *
 *  The two shapes above are where this starts, because a heading and the
 *  sentence under it is the commonest way a panel talks to itself. They are
 *  not the only way: a paragraph halfway down a form, between two field rows,
 *  or under a table, is the same sentence doing the same thing in a place the
 *  first two patterns do not look. This catches the rest, and it is why the
 *  sweep is the whole product rather than the screens somebody complained
 *  about. */
const ANYWHERE_AT_ALL = new RegExp(
  "<p\\b([^<>]*)>" + PROSE + "</p>",
  "gs");

/** A RECIPE LIFTED INTO A CONSTANT IS STILL A RECIPE.
 *
 *  Everything above reads prose out of the JSX, so it is blind to prose that
 *  was moved into a module constant and mapped back in. The fingerprint
 *  reader's card is how that looks in practice: two paragraphs of what to go
 *  and install, held in `WHAT_IT_TAKES`, rendered as a `<dl>` on the card.
 *  It was reported from a till rather than caught here, which is the reason
 *  this exists.
 *
 *  BOTH HALVES ARE NEEDED, and neither works alone. A standing `<dl>` by
 *  itself is how every detail page in this product lists its facts - 56 of
 *  them, every one carrying values somebody came to read. A mapped CAPITALS
 *  constant by itself is how tabs, segments and suggested questions are
 *  written. It is the PAIR that means reference material: a list, filled from
 *  a constant, whose entries are sentences rather than labels.
 *
 *  Sixty characters rather than the forty-five a paragraph is judged on. A
 *  list entry is a line in a table of contents, so it has to be a good deal
 *  longer than that before it is prose somebody has to read past.
 */
const A_RECIPE_IN_A_CONSTANT =
  /<(dl|ul|ol)\b[^>]*>\s*(?:\{\/\*(?:(?!\*\/)[\s\S])*?\*\/\}\s*)*\{\s*([A-Z][A-Z0-9_]*)\.map\(/g;

/** The longest prose string in a module constant of that name, if it holds
 *  any at all. A constant of short labels answers with nothing and is passed
 *  over, which is what keeps the tab lists out of this. */
function proseIn(whole, name) {
  const decl = new RegExp(
    "const " + name + "\\s*(?::[^=]+)?=\\s*\\[([\\s\\S]*?)\\n\\]", "m").exec(whole);
  if (!decl) return "";
  const longs = [...decl[1].matchAll(/"((?:[^"\\]|\\.){60,})"/g)];
  return longs.length ? longs[0][1] : "";
}

function words(markup) {
  return markup.replace(/<[^>]*>/g, "").replace(/&\w+;/g, "'")
               .replace(/\s+/g, " ").trim();
}

/** What is already behind an icon is not on the screen. Blanked rather than
 *  cut, so every offset and line number still points where it did. */
function hideHints(src) {
  return src.replace(/<InfoHint\b[\s\S]*?<\/InfoHint>/g,
                     (b) => b.replace(/[^\n]/g, " "));
}

/** Every standing explanation in one file's source. */
export function explanations(whole) {
  const src = hideHints(whole);
  const found = [];
  const seen = new Set();
  for (const [re, shape, attrsAt] of [
    [UNDER_A_HEADING, "under a heading", 3],
    [CLOSING_A_PANEL, "closing a panel", 1],
    [ANYWHERE_AT_ALL, "standing in a panel", 1],
  ]) {
    re.lastIndex = 0;
    let m;
    while ((m = re.exec(src))) {
      if (NOT_AN_EXPLANATION.test(m[attrsAt])) continue;
      const before = src.slice(Math.max(0, m.index - AROUND), m.index);
      if (THE_BLOCK_IS_PROSE.test(before)) continue;
      if (ONLY_SOMETIMES.test(before.replace(/\{\/\*[\s\S]*?\*\/\}\s*$/, "")
                                    .replace(/(?:[ \t]*\/\/[^\n]*\n)+\s*$/, "")))
        continue;
      const said = words(m[attrsAt + 1]);
      if (said.length < TOO_LONG) continue;
      // The same paragraph answers to more than one shape. Reported once, by
      // the first and most specific of them.
      if (seen.has(said)) continue;
      seen.add(said);
      found.push({
        shape,
        heading: shape === "under a heading" ? m[2] : "",
        line: src.slice(0, m.index).split("\n").length,
        said,
      });
    }
  }

  // And the same thing written as a list filled from a constant.
  A_RECIPE_IN_A_CONSTANT.lastIndex = 0;
  let r;
  while ((r = A_RECIPE_IN_A_CONSTANT.exec(src))) {
    const said = proseIn(whole, r[2]);
    if (!said || seen.has(said)) continue;
    seen.add(said);
    found.push({
      shape: `a ${r[1]} filled from ${r[2]}`,
      heading: "",
      line: src.slice(0, r.index).split("\n").length,
      said,
    });
  }
  return found;
}

function everyFile(dir, out = []) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) everyFile(p, out);
    else if (e.name.endsWith(".tsx")) out.push(p);
  }
  return out;
}

/* ---- the plant --------------------------------------------------------- *
 *
 * The till panel exactly as it was written before the sweep, and the printer
 * panel's closing paragraph. Nothing on disk is touched: this guard reads
 * source as text, so the fault can be handed to the same function the real
 * files go through. */
const PLANT = `
    <section className="card">
      <h3><Desktop size={18} /> Machines that accept codes</h3>
      <p className="muted">
        A four-digit code is only worth anything at the counter it belongs to.
        Vouch for each till once and the same code typed on a laptop, a phone
        or a browser is refused.
      </p>
      <p className="muted small">
        The claim copy is A4 and goes through its printer's own driver. The
        labels go the way the setting above says, which for all but a receipt
        roll is also the driver.
      </p>
    </section>`;

/* And the reader card's install recipe, exactly as it was written before it
   went behind the icon: the prose in a constant, mapped into a list. */
const PLANT_RECIPE = `
const WHAT_IT_TAKES = [
  ["The reader's own Windows driver", "plug it in and let Windows Update find it, "
    + "or take it from secugen.com/download"],
  ["SecuGen's WebAPI service (SgiBioSrv)", "from webapi.secugen.com; it answers "
    + "on this machine only, on port 8443, or 8000 on an older install"],
] as const;
      <dl className="fpr-needs">
        {WHAT_IT_TAKES.map(([part, how]) => (
          <div key={part}><dt>{part}</dt><dd className="muted">{how}</dd></div>
        ))}
      </dl>`;

function plant() {
  const caught = [...explanations(PLANT), ...explanations(PLANT_RECIPE)];
  const shapes = new Set(caught.map((c) => c.shape));
  const want = ["under a heading", "closing a panel",
                "a dl filled from WHAT_IT_TAKES"];
  const missed = want.filter((w) => !shapes.has(w));
  if (missed.length) {
    console.log(`FAIL  the plant went unnoticed: ${missed.join(", ")}`);
    process.exit(1);
  }
  console.log(`ok  --plant  the old till panel is caught, ${caught.length} ways`);
}

function sweep() {
  const bad = [];
  let read = 0;
  for (const file of everyFile(SRC)) {
    read++;
    for (const e of explanations(readFileSync(file, "utf8"))) {
      bad.push({ file: relative(SRC, file).replace(/\\/g, "/"), ...e });
    }
  }
  if (bad.length) {
    console.log(`FAIL  ${bad.length} panels explain themselves on the screen\n`);
    for (const b of bad) {
      console.log(`  ${b.file}:${b.line}  ${b.shape}`
                + (b.heading ? `  "${b.heading}"` : ""));
      console.log(`      ${b.said.slice(0, 140)}`);
      console.log(`      -> put it in an <InfoHint> on the heading.\n`);
    }
    process.exit(1);
  }
  console.log(`ok  ${read} screens, and every standing explanation is behind `
            + `its heading's icon`);
}

process.argv.includes("--plant") ? plant() : sweep();
