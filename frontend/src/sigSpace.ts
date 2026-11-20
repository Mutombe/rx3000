/** What the space key does in the directions field.
 *
 *  ITS OWN FILE, because this rule has been got wrong three times and
 *  the guard that is meant to catch that cannot import a React
 *  component without pulling in half the application. A pure function
 *  in a file of its own can be asked the question directly - see
 *  `qa/a-space-arrives-every-time.mjs`.
 */
/** What the space key should do, given the field and where the caret is.
 *
 *  SPACE APPROVES WHAT IS MATCHED, AND A SPACE ALWAYS ARRIVES.
 *
 *  Three versions of this key, so the reasoning is worth keeping.
 *
 *  IT USED TO SWALLOW. If the word before the caret was a code, space expanded
 *  it and the space never arrived - so there was no key that produced one and
 *  "30 MINUTES" could not be typed. Reported twice from the counter.
 *
 *  THEN IT DID NOTHING. That fixed the swallow and broke the habit: a
 *  dispenser who typed a code and pressed space got a space and no expansion,
 *  and had to press Enter to approve what they had just typed.
 *
 *      "after typing the stored direction its okay for the use to use space,
 *      once the user presses space it means the've selected waht they had
 *      typed, spacing='approve what is currently matched'"
 *
 *  SO IT DOES BOTH. Returning `null` means "let the browser insert the space",
 *  and returning text means that text ALREADY HAS THE SPACE IN IT. There is no
 *  third answer, which is the invariant the guard checks: a space arrives on
 *  every single press, however this function decides.
 *
 *  "30 MINUTES" survives because `30` is not a code. The book's numeric codes
 *  are 0, 00, 1, 2, 3, 4, 5, 10, 12, 122, 223 and 324; a word the book does
 *  not know is left exactly as typed and the space lands after it.
 *
 *  `at` and `to` are the caret, or the ends of a selection. A selection being
 *  replaced, or a caret inside a word rather than at the end of one, is
 *  somebody editing - approving a match there would rewrite text they are in
 *  the middle of - so those are the browser's.
 */
export function ordinaryWords(codes: Map<string, string>): Set<string> {
  // EVERY STANDALONE WORD THE BOOK'S OWN EXPANSIONS USE, taken from the book
  // rather than written out by hand.
  //
  // A dispenser typing a word that appears in ordinary directions could mean
  // it literally, so the space key must not read it as a code or as the start
  // of one. Reported from the counter:
  //
  //     "if the user types something thats not in the code list like 'comma'
  //     and 'spray acrros the spine', they need to do a space after that too"
  //
  // At CareXpress's 446 codes, EIGHTEEN ordinary words prefix a code:
  //
  //     the -> then      to -> top        no -> nocte     in -> inh
  //     left -> lefteye  right -> righteye both -> botheyes
  //     at -> atc        a -> a1          c -> c1         s -> s1
  //     be -> bear       do -> doc        or -> orel      an -> ant
  //     cap -> caps      half -> halft    week -> weekly
  //
  // So "SPRAY ACROSS THE SPINE" lost its space after "the" and took `then`,
  // and "TAKE AN HOUR BEFORE FOOD" turned "an" into ANTIBIOTIC - `an` is the
  // one word here that is a code in its own right.
  //
  // Enter and leaving the field still expand everything, so nothing becomes
  // unreachable. What changes is that the SPACE BAR stops guessing on a word
  // somebody is plainly using as a word.
  const words = new Set<string>();
  for (const expansion of codes.values()) {
    for (const word of expansion.toLowerCase().split(/[^a-z]+/)) {
      if (word) words.add(word);
    }
  }
  return words;
}

export function spaceApproves(
  value: string, at: number, to: number, codes: Map<string, string>,
  ordinary?: Set<string>,
): { value: string; caret: number; word: string } | null {
  if (at !== to) return null;
  // ONLY AT THE END OF WHAT HAS BEEN TYPED.
  //
  // "approve what is currently matched" is about the word just finished, and
  // that is the last one. A caret with text after it is somebody who has gone
  // back to edit - approving there rewrites a word they are not looking at
  // and shifts everything after it, which is a worse surprise than having to
  // press Enter. Enter and leaving the field still expand the whole line.
  if (value.slice(at).trim() !== "") return null;
  const from = value.lastIndexOf(" ", Math.max(0, at - 1)) + 1;
  const word = value.slice(from, at).replace(/[.,;]+$/, "");
  if (!word) return null;
  // A WORD SOMEBODY IS USING AS A WORD IS LEFT ALONE. See `ordinaryWords`:
  // `an` is both a code and ordinary English, and it expands to ANTIBIOTIC.
  if (ordinary?.has(word.toLowerCase())) return null;
  const said = codes.get(word.toLowerCase());
  if (!said) return null;
  // The expansion, then THE SPACE, then whatever followed the caret.
  const next = (value.slice(0, from) + said + " " + value.slice(at))
    .toUpperCase();
  return { value: next, caret: from + said.length + 1, word };
}

const PLURALS: Record<string, string> = {
  tablet: "tablets", capsule: "capsules", drop: "drops", puff: "puffs",
  spoon: "spoons", sachet: "sachets", suppository: "suppositories",
  pessary: "pessaries", spray: "sprays", patch: "patches",
  lozenge: "lozenges",
};
const MANY = new Set(["two", "three", "four", "five", "six", "seven", "eight",
  "nine", "ten"]);

/** The same expansion the server does, done here so it is instant.
 *
 *  Unknown tokens pass through untouched rather than being dropped: a label
 *  missing part of its instruction is worse than one that reads awkwardly,
 *  because nothing on the box shows the omission.
 */
/** The book, with the transposed quantity spellings added. Mirrors `sig.table`. */
export function withFlipped(codes: Map<string, string>): Map<string, string> {
  const all = new Map(codes);
  for (const [code, expansion] of codes) {
    if (!/^\d[a-z]+$/.test(code)) continue;
    const other = code.slice(1) + code[0];
    if (!all.has(other)) all.set(other, expansion);
  }
  return all;
}

export function expandLocal(shorthand: string, codes: Map<string, string>): string {
  const text = shorthand || "";
  if (!text.trim()) return "";
  // THE SPACING IS THE TYPIST'S AND IS NOT OURS TO TIDY.
  //
  // This used to be `text.trim().split(/\s+/)` joined back with one space,
  // which quietly rewrote the field the moment anybody left it: every run of
  // spaces collapsed to one. Reported from the counter, after four rounds of
  // me looking at the space KEY, which was never the problem:
  //
  //     "i should even be able to do more spaces after that 'F    APPLY', we
  //     need that fredom ... the freedom to type whatever i want and it still
  //     allows me to do spaces after that, right now its so restrictive"
  //
  // Everything they typed survived until blur, and `commit` then put it
  // through here and handed back a different sentence. A field that accepts a
  // keystroke and discards it when you look away is worse than one that
  // refuses it, because the dispenser does not find out until the label.
  //
  // So the split CAPTURES the whitespace and puts it back exactly: a code is
  // still a code wherever it sits, and the gaps between them are left alone.
  const parts = text.split(/(\s+)/);
  const words = parts.map((token) => {
    if (/^\s+$/.test(token)) return token;      // the typist's spacing, kept
    // Trailing punctuation stays attached to whatever it followed. Hyphens are
    // left alone: `r-eye` is a code, not two words.
    const bare = token.replace(/[.,;]+$/, "").toLowerCase();
    const said = codes.get(bare);
    if (!said) return token;
    // AND THE PUNCTUATION GOES BACK ON, WHICH IT DID NOT.
    //
    // The comment above has always claimed trailing punctuation stays
    // attached, and it only did for a word the book does not hold: a token
    // that MATCHED a code was replaced by the expansion alone and its
    // punctuation left with the original. "1t, tds" previewed as TAKE ONE
    // TABLET THREE TIMES A DAY and the comma was gone.
    //
    // A comma is the one piece of punctuation in a direction that carries
    // meaning - it separates one phase of a course from the next, "TAKE TWO
    // DAILY FOR FIVE DAYS, THEN ONE DAILY" - so a taper with its commas
    // dropped is a different instruction.
    return said + token.slice(token.replace(/[.,;]+$/, "").length);
  });

  // THE PLURAL PASS, OVER THE WORDS ONLY. It reads each word's predecessor -
  // "2 tablet" has to become "2 tablets" - so the whitespace runs are stepped
  // over rather than counted as words, and they stay where they were.
  const out = words.join("").split(/(\s+)/);
  let previous = "";
  for (let i = 0; i < out.length; i++) {
    if (/^\s+$/.test(out[i])) continue;
    const before = previous.replace(/[.,;]+$/, "").toLowerCase();
    previous = out[i];
    const many = MANY.has(before) || (/^\d+$/.test(before) && Number(before) !== 1);
    if (!many) continue;
    const bare = out[i].replace(/[.,;]+$/, "").toLowerCase();
    if (PLURALS[bare]) out[i] = out[i].toLowerCase().replace(bare, PLURALS[bare]);
  }

  // Trailing space kept, leading space kept: both are keystrokes somebody
  // made on purpose, and a caret that jumps backwards when you look away is
  // the same complaint in a smaller hat.
  let sentence = out.join("");
  if (!sentence.trim()) return "";
  // CAPITALS, because that is what goes on the box. Asked for from the
  // counter - "all directions should be in CAPS(CAPITAL LETTERS)" - and it
  // is also the one case a pharmacy label has always been set in: it reads
  // at arm's length, in a kitchen, by somebody who may not have their
  // glasses. The server's `sig.expand` does the same thing, so the preview
  // and the printed label cannot disagree.
  // The full stop goes on the END OF THE WORDS, not after the typist's
  // trailing space - otherwise a dispenser mid-sentence watches a full stop
  // appear beyond their caret the moment they tab away.
  const tail = sentence.length - sentence.trimEnd().length;
  const body = sentence.trimEnd();
  if (!".!".includes(body[body.length - 1])) {
    sentence = body + "." + sentence.slice(sentence.length - tail);
  }
  return sentence.toUpperCase();
}
