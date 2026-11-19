/** The space key puts a space in the directions field. Every single press.
 *
 *  THIS KEY HAS BEEN WRONG THREE TIMES AND GUARDED WRONG ONCE.
 *
 *  1. IT SWALLOWED. If the word before the caret was a code, space expanded
 *     it and the space never arrived - so there was no key that would produce
 *     one and "30 MINUTES" could not be typed:
 *
 *         "THEY STILL STRUGGLING TO MAKE SPACES IN THE DIRECTIONS, SOMETIMES
 *         THEY JUST WANT TO WRITE 30 MINUTES, why is this so hard"
 *
 *  2. THEN IT DID NOTHING. The swallow was removed and so was the expansion,
 *     and the guard written at the time asserted that NOTHING was bound to
 *     the space key at all. That is the wrong rule, and it froze the wrong
 *     behaviour in place: a dispenser who typed a code and pressed space got
 *     a space and no expansion, and had to press Enter to approve the thing
 *     they had just finished typing.
 *
 *         "you're not permitting the usre to make space with a space button,
 *         you're onlu give space after they press Enter, which is wrong ...
 *         spacing='approve what is currently matched'"
 *
 *  3. SO IT DOES BOTH, and the rule being guarded is the INVARIANT rather
 *     than the absence of a key handler: however `spaceApproves` decides, a
 *     space arrives. Either it declines (null) and the browser inserts one,
 *     or it returns text that already contains it. There is no third answer,
 *     and a guard that reads for `e.key === " "` cannot tell the difference
 *     between the three versions above.
 *
 *  Run: node qa/a-space-arrives-every-time.mjs [--plant]
 */
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { spawnSync } from "node:child_process";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const FIELD = join(ROOT, "frontend", "src", "components", "SigInput.tsx");
//: The rule itself, in its own file so this can import it without React.
const RULE = join(ROOT, "frontend", "src", "sigSpace.ts");

//: Line endings, named rather than written as an escape: this file
//: is edited through shells that eat backslashes.
const NEWLINE = new RegExp(String.fromCharCode(13) + "?"
                          + String.fromCharCode(10));

const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild",
                     "lib", "main.js")).href);

async function load() {
  const built = await esbuild.build({
    entryPoints: [RULE],
    bundle: true, write: false, format: "esm", platform: "neutral",
    logLevel: "silent",
  });
  return import("data:text/javascript;base64,"
    + Buffer.from(built.outputFiles[0].text, "utf8").toString("base64"));
}

/** The book, as the field holds it: code -> what it prints. */
//: A line comment is where this rule's reasoning is written,
//: so it is not where the code being checked would be.
const COMMENTS = new RegExp("(^|[^:])//.*$", "gm");

const BOOK = new Map(Object.entries({
  "1t": "take ONE tablet",
  "tds": "three times a day",
  "pc": "after food",
  "0": "apply",
  "1": "ONE",
  "5": "take 5ml",
  "12": "take 1-2 tablet(s)",
  // THE CLASH, taken from CareXpress's real book rather than invented, because
  // the whole mechanism turns on what the expansions happen to say.
  //
  // `the` prefixes `then` - the comma's meaning, added in the same session
  // that broke this - and `an` is BOTH a code and ordinary English, expanding
  // to ANTIBIOTIC.
  //
  // `zinn` is why `an` is caught: nothing in `an`'s OWN expansion contains the
  // word, so the set only holds it because seven other expansions say "half an
  // hour...". That dependency is real and is asserted below, because a book
  // that stopped using the word would quietly re-break "take an hour".
  "then": "then",
  "tn": "then",
  "an": "ANTIBIOTIC",
  "zinn": "half an hour after food",
  "mega": "half an hour before meals",
  "top": "apply to the affected area",
  "lefteye": "into the LEFT eye",
  "nocte": "at night",
}));

const wrong = [];
const { spaceApproves, ordinaryWords } = await load();

if (typeof spaceApproves !== "function"
    || typeof ordinaryWords !== "function") {
  wrong.push("`spaceApproves` is not exported from SigInput.tsx. The rule has "
             + "to live somewhere a test can call it: the two previous "
             + "versions of this key were both defended by a comment.");
} else {
  /** What the field holds after the press, whichever way it was decided.
   *
   *  This is the whole point: the caller has exactly two options and both of
   *  them end with a space in the box, so the test can model both and assert
   *  one thing.
   */
  const press = (value, at) => {
    const said = spaceApproves(value, at, at, BOOK);
    return said
      ? { text: said.value, caret: said.caret, approved: said.word }
      // The browser's own insertion, which is what null asks for.
      : { text: value.slice(0, at) + " " + value.slice(at), caret: at + 1,
          approved: "" };
  };

  // ---- 1. THE INVARIANT, over everything somebody might be typing --------
  const typed = [
    ["1t", 2], ["1t tds", 6], ["30", 2], ["30 min", 6], ["", 0],
    ["take ONE tablet", 15], ["pc", 2], ["x", 1], ["1t ", 3],
    ["WITH WARM WATER", 15], ["5", 1], ["12", 2], ["1", 1],
    ["q", 1], ["1t tds pc", 9], ["nocte", 5],
  ];
  for (const [value, at] of typed) {
    const out = press(value, at);
    if (!/ $/.test(out.text.slice(0, out.caret))) {
      wrong.push(`pressing space on ${JSON.stringify(value)} at ${at} left `
                 + `${JSON.stringify(out.text)} with the caret at ${out.caret}`
                 + `, and no space before it. A space has to arrive on every `
                 + `press - that is the fault that was reported twice.`);
    }
  }

  // ---- 2. AND IT APPROVES WHAT WAS TYPED --------------------------------
  const one = press("1t", 2);
  if (one.approved !== "1t" || !one.text.startsWith("TAKE ONE TABLET ")) {
    wrong.push(`typing "1t" and pressing space gave `
               + `${JSON.stringify(one.text)}. Space approves what is matched: `
               + `the code was finished, and the dispenser should not have to `
               + `press Enter to say so.`);
  }
  const two = press("1t tds", 6);
  if (!two.text.endsWith("THREE TIMES A DAY ") || two.approved !== "tds") {
    wrong.push(`"1t tds" + space gave ${JSON.stringify(two.text)}; only the `
               + `word the caret is on should be approved.`);
  }

  // ---- 3. A WORD THE BOOK DOES NOT KNOW IS LEFT ALONE -------------------
  //
  // The case the counter reported by name. `30` is not a code - the book's
  // numeric codes are 0, 00, 1, 2, 3, 4, 5, 10, 12, 122, 223, 324 - so the
  // space simply lands and "MINUTES" can follow.
  const thirty = press("30", 2);
  if (thirty.text !== "30 " || thirty.approved !== "") {
    wrong.push(`"30" + space gave ${JSON.stringify(thirty.text)} and should `
               + `give "30 " untouched. "30 MINUTES" is the sentence this was `
               + `reported over, twice.`);
  }
  if (spaceApproves("30", 2, 2, BOOK) !== null) {
    wrong.push("`spaceApproves` claimed a word the book does not hold. It has "
               + "to decline so the browser inserts the space.");
  }

  // ---- 4. EDITING IS NOT APPROVING --------------------------------------
  if (spaceApproves("1t tds", 2, 2, BOOK) !== null) {
    wrong.push("a caret in the middle of \"1t tds\" approved something. "
               + "Somebody editing mid-sentence must not have their text "
               + "rewritten under them.");
  }
  if (spaceApproves("1t", 0, 2, BOOK) !== null) {
    wrong.push("a selection being replaced approved something. The browser "
               + "replaces a selection with the space, which is correct.");
  }

  // ---- 5. AND WHAT ARRIVES IS CAPITALS ----------------------------------
  //
  //     "also all directions should be in CAPS(CAPITAL LETTERS)"
  if (one.text !== one.text.toUpperCase()) {
    wrong.push(`the field came back ${JSON.stringify(one.text)}, which is not `
               + `capitals. The label and the preview have to agree.`);
  }

  // ---- 6. SPACE TAKES THE HIGHLIGHTED MATCH -----------------------------
  //
  // THE CASE THE LAST TWO VERSIONS BOTH MISSED, and the reason this was
  // reported a third time. `spaceApproves` only ever expands a word that is
  // ALREADY a whole code - so a dispenser typing `td`, with `tds` sitting
  // highlighted in the completion list, pressed space and got a space. The
  // match on screen was never what got approved.
  //
  //     "the spacing button/[as a selection criteria is still not working"
  //
  // That selection happens in the component, against its own suggestion list,
  // so it cannot be reached from here the way `spaceApproves` can. What is
  // checked is that the branch exists, that it is keyed on the HIGHLIGHTED
  // suggestion rather than on the typed word, and that it is guarded by a
  // genuine prefix test - because `suggestions` falls back to matching the
  // EXPANSION text, so `30` can raise a list by matching some expansion that
  // mentions 30, and taking that would be the old swallow in a new hat.
  const field = readFileSync(FIELD, "utf8");
  const bare = field.replace(COMMENTS, "$1");
  // THE SPACE BRANCH ALONE, sliced out rather than matched with a regex that
  // can wander. A first attempt used `e.key === " "[^}]*?take(...)` and it
  // reached the ENTER branch's own `take` a few lines further down, so
  // deleting the space branch entirely left this guard green. Bounded on both
  // sides instead.
  const from = bare.indexOf('e.key === " "');
  const to = bare.indexOf('e.key === "Enter"', from);
  const branch = from >= 0 && to > from ? bare.slice(from, to) : "";
  if (!branch) {
    wrong.push("there is no space-key branch above the Enter branch in "
               + "SigInput.tsx, so space cannot be taking the highlighted "
               + "suggestion.");
  } else {
    if (!/take\(suggestions\[cursor\]\)/.test(branch)) {
      wrong.push("space does not take the highlighted suggestion. Typing "
                 + "`td` with `tds` highlighted and pressing space has to "
                 + "approve `tds` - that is what \"approve what is currently "
                 + "matched\" means, and expanding only whole codes is not "
                 + "it. Reported three times.");
    }
    if (!/startsWith\(word\)/.test(branch)) {
      wrong.push("space takes the highlighted suggestion without checking "
                 + "the typed word is a PREFIX of it. The suggestion list "
                 + "falls back to matching expansion text, so `30` can raise "
                 + "a list and this would swallow the space in \"30 "
                 + "MINUTES\" again.");
    }
  }

  // ---- 7. A WORD SOMEBODY IS USING AS A WORD IS LEFT ALONE --------------
  //
  //     "if the user types something thats not in the code list like 'comma'
  //     and 'spray acrros the spine', they need to do a space after that too"
  //
  // EIGHTEEN ordinary words prefix a code in CareXpress's 446: the->then,
  // to->top, no->nocte, in->inh, left->lefteye, right->righteye,
  // both->botheyes, at->atc, a->a1, c->c1, s->s1, be->bear, do->doc,
  // or->orel, an->ant, cap->caps, half->halft, week->weekly. So free text
  // walks into a code constantly, and `then` - added in the same session
  // that broke this - made the commonest word in English one of them.
  const ordinary = ordinaryWords(BOOK);
  for (const word of ["the", "an", "to", "left"]) {
    if (!ordinary.has(word)) {
      wrong.push(`\`ordinaryWords\` does not hold ${JSON.stringify(word)}, `
                 + `which the book's own expansions use. The set has to come `
                 + `from the expansions, not from a list written by hand.`);
    }
  }
  // `an` is a code AND a word, and it expands to ANTIBIOTIC. "take an hour
  // before food" must not become "take ANTIBIOTIC hour before food".
  if (spaceApproves("TAKE AN", 7, 7, BOOK, ordinary) !== null) {
    wrong.push("pressing space after \"TAKE AN\" expanded `an`. It is a code, "
               + "but it is also a word, and it expands to ANTIBIOTIC - so "
               + "\"take an hour before food\" came out as a prescription for "
               + "an antibiotic. Enter still expands it for somebody who "
               + "means the code.");
  }
  // And the whole sentence that was reported, word by word.
  for (const phrase of ["SPRAY ACROSS THE SPINE", "COMMA", "TAKE AN HOUR",
                        "APPLY TO THE BACK", "NO MORE THAN TWO"]) {
    let built = "";
    for (const word of phrase.split(" ")) {
      built += word;
      const said = spaceApproves(built, built.length, built.length, BOOK,
                                 ordinary);
      const out = said ? said.value : built + " ";
      if (!out.startsWith(built.slice(0, built.length))) {
        wrong.push(`typing ${JSON.stringify(phrase)} was rewritten at `
                   + `${JSON.stringify(word)}: ${JSON.stringify(out)}.`);
      }
      built = out;
    }
    if (built.trim() !== phrase) {
      wrong.push(`typing ${JSON.stringify(phrase)} word by word, pressing `
                 + `space after each, produced ${JSON.stringify(built.trim())}`
                 + `. Free text has to survive the space bar untouched.`);
    }
  }

  // ---- 8. THE GUARD THAT WAS WRONG MUST NOT COME BACK -------------------
  //
  // Asserting that nothing is bound to the space key is how version 2 was
  // frozen in place. Said out loud here so the next reader does not "restore"
  // it on finding a handler.
  const source = readFileSync(FIELD, "utf8");
  if (!/spaceApproves\(/.test(source)) {
    wrong.push("SigInput.tsx does not call `spaceApproves`, so the space key "
               + "is back to doing nothing and a code has to be approved with "
               + "Enter.");
  }
}

function plant() {
  const was = readFileSync(RULE, "utf8");
  // VERSION 1, THE SWALLOW: the matched code expands and the space it was
  // typed with never arrives. This is the exact fault reported from the
  // counter twice, and the shape a well-meaning edit reintroduces.
  const good = 'said + " " + value.slice(at)';
  if (was.split(good).length - 1 !== 1) {
    console.log("PLANT CANNOT BE SET - the line it edits has moved:");
    console.log("  " + good);
    return 1;
  }
  const broken = was.replace(good, "said + value.slice(at)")
                    .replace("caret: from + said.length + 1",
                             "caret: from + said.length");
  try {
    writeFileSync(RULE, broken);
    const done = spawnSync(process.execPath, [fileURLToPath(import.meta.url)],
                           { cwd: ROOT, encoding: "utf8" });
    if (!/FAIL/.test(done.stdout || "")) {
      console.log("PLANT NOT CAUGHT - the space was swallowed again and this "
                  + "guard passed:");
      console.log((done.stdout || done.stderr || "").slice(-700));
      return 1;
    }
    console.log("plant caught:");
    for (const line of (done.stdout || "").split(NEWLINE)) {
      if (/^ {2}\S/.test(line)) { console.log(line.slice(0, 170)); break; }
    }
    return 0;
  } finally {
    writeFileSync(RULE, was);
  }
}

if (process.argv.includes("--plant")) {
  process.exit(plant());
}
if (wrong.length) {
  console.log(`\nFAIL  ${wrong.length} thing(s) wrong with the space key\n`);
  for (const w of wrong) console.log("  " + w);
  console.log();
  process.exit(1);
}
console.log("ok   a space arrives on every press, and what was typed is "
            + "approved on the way in");
