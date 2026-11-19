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
