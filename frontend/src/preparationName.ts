/** What is being made, worked out from what it is called.
 *
 *  WHY THIS EXISTS RATHER THAN A SELECT
 *
 *  The mixture dialog asked "What is being made" and offered twenty-five
 *  forms. It asked it directly underneath a Name field into which the
 *  pharmacist had just typed "Calamine lotion". The answer was already on the
 *  screen, in their own words, and we made them say it again from a list.
 *
 *  Every one of the twenty-five forms is a word a pharmacist writes in the
 *  name: cream, ointment, lotion, syrup, suspension, drops. The pairs are too
 *  -- "eye drops" names the form AND where it goes, which is the one
 *  combination that decides whether a bench may make it at all.
 *
 *  So the name is read instead. If the system can work it out, it works it
 *  out.
 *
 *  AND THE VEHICLE NAMES IT WHEN THE TITLE DOES NOT
 *
 *  "Hydrocortisone 1%" says nothing about what it is. But a compounded
 *  preparation has a vehicle -- the ingredient making up the rest, marked
 *  q.s. -- and the vehicle is almost always named for the form: Aqueous Cream
 *  BP, White Soft Paraffin, Syrup BP. So when the title is silent the vehicle
 *  is asked, which is a fact already on the screen rather than a guess.
 *
 *  WHAT THIS DELIBERATELY DOES NOT DO
 *
 *  It does not decide. It proposes, says which words it read, and is
 *  correctable in one press. A preparation whose form is guessed wrong is
 *  measured on the wrong basis, and one per cent of a cream is not one per
 *  cent of a solution -- so the assumption is always on screen with the words
 *  that produced it, where a pharmacist can see it is wrong without going
 *  looking.
 */

/** One form-and-route pair, as `GET /api/compounding/forms` serves it.
 *
 *  Served rather than held here: a second copy of this table in TypeScript is
 *  a second chance for a cream to end up measured by volume.
 */
export interface Combination {
  form: string;
  route: string;
  /** What a pharmacist calls it: "eye drops", not "ophthalmic drops". */
  called: string;
  state: string;
  basis: string;
  unit: string;
  sterile: boolean;
}

export interface Guess {
  /** What it appears to be. */
  is: Combination;
  /** The words that settled it, so the screen can say why. */
  from: string;
  /** Where those words were: the name somebody typed, or the vehicle. */
  where: "the name" | "the vehicle";
}

/** Whether `phrase` appears in `text` as whole words.
 *
 *  Whole words because "cream" is inside "creamy" and inside "ice cream", and
 *  because "spray" is inside "sprayed". A substring match would categorise a
 *  preparation on an accident of spelling.
 */
function saysIt(text: string, phrase: string): boolean {
  const at = text.indexOf(phrase);
  if (at < 0) return false;
  const before = at === 0 ? " " : text[at - 1];
  const after = at + phrase.length >= text.length
    ? " " : text[at + phrase.length];
  return !/[a-z0-9]/.test(before) && !/[a-z0-9]/.test(after);
}

/** The combinations to try, longest name first.
 *
 *  Longest first is what makes the pairs work. "Eye drops" contains "drops",
 *  so matching the shorter one first would get the form right and the route
 *  wrong -- and the route is the half that decides whether a bench may make it
 *  at all, because an eye demands sterile and a counter cannot do sterile.
 *  "Dusting powder" over "powder" is the same rule.
 */
function longestFirst(combinations: Combination[]): Combination[] {
  return [...combinations].sort((a, b) => b.called.length - a.called.length
    || a.called.localeCompare(b.called));
}

/** Every distinct form, longest name first.
 *
 *  Longest first for the same reason as the pairs: "dusting powder" has to be
 *  tried before "powder", or a dusting powder is read as a powder and sent to
 *  be taken by mouth.
 */
function formsLongestFirst(ordered: Combination[]): string[] {
  const seen = new Set<string>();
  for (const is of ordered) seen.add(is.form);
  return [...seen].sort((a, b) => b.length - a.length || a.localeCompare(b));
}

/** Read a name, and say what is being made.
 *
 *  `vehicle` is the name of the ingredient making up the rest, where one has
 *  been marked. Null where nothing has been typed or nothing matched.
 */
export function guessPreparation(
  name: string,
  combinations: Combination[],
  vehicle = "",
): Guess | null {
  if (!combinations.length) return null;
  const ordered = longestFirst(combinations);

  const title = name.toLowerCase();
  for (const is of ordered) {
    if (saysIt(title, is.called)) {
      return { is, from: is.called, where: "the name" };
    }
  }
  // THE TITLE NAMED NO PAIR, SO TRY THE BARE FORM.
  //
  // Matched on the form rather than on what the pair is called, because some
  // forms have no row that is called by their own name: every `drops` row is
  // "eye drops" or "ear drops", and `lozenges` is called "troches". Reading
  // only the called names left a pharmacist who typed "Hydrocortisone drops"
  // with nothing, which the guard found and I had not.
  //
  // The route taken is the form's usual one, which is the first row the table
  // holds for that form -- `preparations.FORMS` lists each form's routes with
  // the usual one first and `combinations()` keeps that order.
  for (const form of formsLongestFirst(ordered)) {
    if (saysIt(title, form)) {
      const usual = combinations.find((c) => c.form === form);
      if (usual) return { is: usual, from: form, where: "the name" };
    }
  }

  // Nothing in the title. The vehicle is the ingredient making the rest up,
  // and it is named for the form far more often than not.
  const base = vehicle.toLowerCase();
  if (base) {
    for (const form of formsLongestFirst(ordered)) {
      if (saysIt(base, form)) {
        const usual = combinations.find((c) => c.form === form);
        if (usual) return { is: usual, from: form, where: "the vehicle" };
      }
    }
  }
  return null;
}

/** The sentence that says what was assumed and where it was read.
 *
 *  An assumption nobody can see is one nobody can correct, and this one
 *  decides the arithmetic.
 */
export function because(guess: Guess): string {
  return `“${guess.from}” in ${guess.where}`;
}

/** What the form, route and basis should be, given a reading.
 *
 *  A function rather than three lines inside an effect, because the case that
 *  matters is the one where there is nothing to read. Entering "Betnovate eye
 *  ointment" and then clearing it back to "Hydrocortisone 1%" left the screen
 *  saying "ophthalmic ointment" about a preparation whose name no longer said
 *  anything: a categorisation belonging to the previous thing, shown as
 *  though it belonged to this one, and deciding every weight underneath it.
 *
 *  Nothing read means nothing known. Expressed here so a guard can hold it,
 *  which an effect could not be made to do.
 */
export function settles(guess: Guess | null):
  { form: string; route: string; basis: string } {
  if (!guess) return { form: "", route: "", basis: "" };
  return { form: guess.is.form, route: guess.is.route, basis: guess.is.basis };
}
