/** What a percentage means when somebody is weighing it out.
 *
 *  WHY THIS EXISTS TWICE
 *
 *  The authoritative sum is `backend/app/services/formulation.py`, and what is
 *  saved is always what the server worked out. This is the same arithmetic in
 *  front of the pharmacist so the quantities move as they type: a dialog that
 *  needs a round trip to tell you what 1% of 50g is has a Calculate button in
 *  it, and a Calculate button is a thing somebody forgets to press.
 *
 *  Two copies of a sum is a real risk and the honest way to carry it is to
 *  check they agree rather than to hope. `qa/both-sides-agree-on-a-formula.mjs`
 *  runs the same formulas through both and fails on any difference.
 *
 *  WHAT A PERCENTAGE MEANS
 *
 *  Nothing, until the basis is known. One per cent is 1g in 100g of a cream and
 *  1g in 100ml of a solution, so the basis is required rather than assumed.
 */

/** The three ways a strength can be expressed: ingredient unit, preparation
 *  unit, and what it measures. */
export const BASES: Record<string, [string, string, string]> = {
  "w/w": ["g", "g", "grams of ingredient in 100 g of preparation"],
  "w/v": ["g", "ml", "grams of ingredient in 100 ml of preparation"],
  "v/v": ["ml", "ml", "millilitres of ingredient in 100 ml of preparation"],
};

export const CALCULATED = "calculated";
export const OVERRIDDEN = "pharmacist's own figure";

/** How far a figure can be out before it is worth saying. A balance reading to
 *  two places cannot settle an argument at the twelfth. */
const TOLERANCE = 0.005;

export interface Ingredient {
  name: string;
  /** The prescribed strength. Null where this line is the base. */
  percent: number | null;
  /** This line takes up whatever the actives leave. */
  qs: boolean;
  /** COUNTED, NOT WEIGHED. A tablet crushed into a syrup is a number of
   *  tablets: no percentage applies to it, and it does not come off the q.s.
   *  base, because a 100ml syrup made from ten tablets still takes 100ml of
   *  base. Subtracting the 10 is what made the remainder wrong. */
  counted?: boolean;
  /** What the sum produced. Never overwritten by an override. */
  calculated: number | null;
  /** What will actually be weighed. */
  final: number | null;
  unit: string;
  productId?: number;
}

export interface Note {
  /** blocking | warning | information */
  level: string;
  code: string;
  says: string;
}

export interface Formula {
  target: number;
  unit: string;
  basis: string;
  ingredients: Ingredient[];
  notes: Note[];
  blocked: boolean;
  weighed: number;
}

/** Whether a line is carrying a figure somebody set rather than one worked out. */
export function overridden(line: Ingredient): boolean {
  if (line.final === null || line.calculated === null) return false;
  return Math.abs(line.final - line.calculated) > TOLERANCE;
}

export function sourceOf(line: Ingredient): string {
  return overridden(line) ? OVERRIDDEN : CALCULATED;
}

const round = (n: number, places = 4) =>
  Math.round(n * 10 ** places) / 10 ** places;

/** Fill in every quantity a formula implies, and say what does not add up. */
export function workOut(target: number, unit: string, basis: string,
                        lines: Ingredient[]): Formula {
  basis = (basis || "").trim().toLowerCase();
  unit = (unit || "").trim().toLowerCase();
  const ingredients = lines.map((l) => ({ ...l }));
  const notes: Note[] = [];
  const give = (): Formula => ({
    target, unit, basis, ingredients, notes,
    blocked: notes.some((n) => n.level === "blocking"),
    // Counted lines are left out: a count and a volume cannot be added,
    // and ten tablets in a 100ml syrup read as 110ml and then reported that
    // a perfectly correct preparation did not reconcile.
    weighed: round(ingredients.reduce(
      (s, i) => s + (i.counted ? 0 : (i.final || 0)), 0)),
  });

  if (!BASES[basis]) {
    notes.push({ level: "blocking", code: "basis-unknown",
      says: "The basis has not been said, so a percentage here does not mean "
          + "anything yet. One per cent is 1g in 100g for a cream and 1g in "
          + "100ml for a solution, and those are different weights." });
    return give();
  }
  const [ingredientUnit, preparationUnit] = BASES[basis];
  if (unit && unit !== preparationUnit) {
    notes.push({ level: "blocking", code: "unit-mismatch",
      says: `This is made up to ${unit}, but ${basis} measures a preparation `
          + `in ${preparationUnit}. One of the two is wrong.` });
    return give();
  }
  if (!(target > 0)) {
    notes.push({ level: "blocking", code: "no-target",
      says: "Nothing can be worked out until it is known how much is being "
          + "made." });
    return give();
  }

  const bases = ingredients.filter((i) => i.qs);
  if (bases.length > 1) {
    notes.push({ level: "blocking", code: "two-bases",
      says: `${bases.length} lines are marked q.s. The remainder would have to `
          + `be split between them and nothing here knows in what proportion, `
          + `so it has to be said outright.` });
    return give();
  }

  let actives = 0;
  let percentTotal = 0;
  for (const line of ingredients) {
    if (line.qs) continue;
    if (line.counted) {
      // A COUNT IS NOT A QUANTITY OF THE PREPARATION, so it is not added to
      // `actives` and the base below still makes the preparation up to its
      // full target. This `continue` is the whole of "the q.s. for tablets is
      // hard to work out on screen".
      if (line.percent !== null && !Number.isNaN(line.percent)) {
        notes.push({ level: "warning", code: "counted-has-percent",
          says: `${line.name} is counted out in whole units, so a strength of `
              + `${line.percent}% cannot be applied to it. Say how many to `
              + `use instead.` });
      }
      if (line.final === null) {
        notes.push({ level: "warning", code: "nothing-said",
          says: `${line.name} has neither a strength nor a quantity, so `
              + `nothing has been worked out for it.` });
        continue;
      }
      line.calculated = line.calculated ?? line.final;
      line.unit = line.unit || "tablets";
      continue;
    }
    if (line.percent === null || Number.isNaN(line.percent)) {
      if (line.final === null) {
        notes.push({ level: "warning", code: "nothing-said",
          says: `${line.name} has neither a strength nor a quantity, so `
              + `nothing has been worked out for it.` });
        continue;
      }
      line.calculated = line.calculated ?? line.final;
    } else {
      line.calculated = round(line.percent / 100 * target);
      percentTotal += line.percent;
      if (line.final === null) line.final = line.calculated;
    }
    line.unit = line.unit || ingredientUnit;
    actives += line.final || 0;
  }

  if (bases.length) {
    const base = bases[0];
    base.calculated = round(target - actives);
    // Q.S. ALWAYS FOLLOWS THE SUM. The base is not a quantity somebody chose,
    // it is whatever is left once the actives are in; keeping a previous
    // figure here makes the preparation stop adding up to its own target.
    base.final = base.calculated;
    base.unit = base.unit || preparationUnit;
    if (base.calculated < 0) {
      notes.push({ level: "blocking", code: "over-full",
        says: `The actives come to ${actives}${preparationUnit} and the `
            + `preparation is only ${target}${preparationUnit}. There is no `
            + `room left for ${base.name}.` });
    }
  }

  if (percentTotal > 100 + TOLERANCE) {
    notes.push({ level: "warning", code: "over-100",
      says: `The strengths add up to ${round(percentTotal, 4)} per cent. That `
          + `is possible in a preparation that is all actives, and it is also `
          + `what a mistyped decimal looks like.` });
  }
  const made = round(ingredients.reduce(
    (s, i) => s + (i.counted ? 0 : (i.final || 0)), 0));
  if (Math.abs(made - target) > Math.max(TOLERANCE, target * 0.0001)) {
    notes.push({ level: "warning", code: "does-not-reconcile",
      says: `The ingredients come to ${made}${preparationUnit} against a `
          + `target of ${target}${preparationUnit}. `
          + (bases.length
            ? "A quantity has been changed by hand since the base was worked out."
            : "Nothing is marked q.s., so there is no line to take up the "
              + "difference.") });
  }
  for (const line of ingredients) {
    if ((line.final || 0) < 0) {
      notes.push({ level: "blocking", code: "negative",
        says: `${line.name} comes to a negative quantity, which cannot be `
            + `weighed.` });
    }
    if (overridden(line)) {
      notes.push({ level: "information", code: "overridden",
        says: `${line.name} was worked out as ${line.calculated}${line.unit} `
            + `and set to ${line.final}${line.unit} by hand.` });
    }
  }
  return give();
}

/** Units that come out of the box whole, and are therefore counted.
 *
 *  Tight on purpose. `\b` on each word keeps CAPTOPRIL out of `cap` and
 *  TABERNACLE out of `tab`, and only genuinely whole dosage units are here -
 *  a sachet of powder is emptied and weighed, so it is not one of them.
 */
const COUNTED_UNIT = new RegExp(
  "\\b(tab|tabs|tablet|tablets|cap|caps|capsule|capsules|lozenge|lozenges|"
  + "pastille|pastilles|pessary|pessaries|suppository|suppositories)\\b", "i");

/** Is this ingredient counted out rather than weighed?
 *
 *  Read from the dosage form first, because that is the field that says so
 *  outright, and from the name second, because the form is only filled in on
 *  the lines somebody has matched to a reference list.
 */
export function countedOut(p: { name?: string | null;
                                dosage_form?: string | null }): boolean {
  return COUNTED_UNIT.test(`${p.dosage_form ?? ""} ${p.name ?? ""}`);
}

/** What to call them on screen: the word the pharmacist would say. */
export function countedUnit(p: { name?: string | null;
                                 dosage_form?: string | null }): string {
  const got = COUNTED_UNIT.exec(`${p.dosage_form ?? ""} ${p.name ?? ""}`);
  const word = (got?.[1] ?? "").toLowerCase();
  if (word.startsWith("cap")) return "capsules";
  if (word.startsWith("lozenge")) return "lozenges";
  if (word.startsWith("pastille")) return "pastilles";
  if (word.startsWith("pessar")) return "pessaries";
  if (word.startsWith("supposit")) return "suppositories";
  return "tablets";
}

/** What to write beside the quantity on a dispensing label.
 *
 *  WHY THIS EXISTS, in the Chinamano pharmacists' own words: tablets with
 *  INJECTION written in front of them, and labels reading "1 TOPICAL".
 *
 *  Three label paths - the ESC/POS sticker, the PDF sticker and the HTML
 *  print - each wrote `${quantity} ${dosage_form}` straight out. But
 *  `dosage_form` is a CLASSIFICATION, not a counting noun: it holds
 *  Topical, Injection, Solution, Cream. Pasting it after a number makes a
 *  unit out of a category, so a tube of cream became "1 TOPICAL" and an
 *  ampoule "1 INJ" - on the sticker that goes on the box a patient takes
 *  home.
 *
 *  It also had no plural. A thirty-day script printed "30 Tablet".
 *
 *  So: a counting noun ONLY where the thing is genuinely counted out, and
 *  the bare number otherwise. "5" beside ADRENALINE INJ 1MG/ML is honest
 *  and says nothing untrue; "5 INJ" claims a unit that does not exist. The
 *  name on the line above already says what the thing is - the quantity's
 *  job is to say how much of it, and nothing more.
 */
export function handedOver(l: { quantity?: number | string | null;
                                name?: string | null;
                                product_name?: string | null;
                                dosage_form?: string | null }): string {
  const n = Number(l.quantity) || 0;
  if (!n) return "";
  // AND NOW IT IS "x7", NOT "7 TABLETS". Asked for from the counter in those
  // words. The reasoning above still holds and is simply answered better: the
  // line above already names the medicine, and a multiplier says how many of
  // it without claiming a counting noun for a cream or an ampoule. It is also
  // three characters instead of ten on a sticker where the width belongs to
  // the medicine's name and the directions.
  //
  // A LOWERCASE LETTER X, NOT THE MULTIPLICATION SIGN. These labels go to a
  // thermal roll through ESC/POS and to a PDF with a bundled font; U+00D7 is
  // outside the character set some rolls accept and would print as a blank or
  // a box on the one line a patient counts their tablets against.
  return `x${n}`;
}

/** A medicine's full name, without saying anything twice.
 *
 *  THE STRENGTH AND THE FORM ARE SEPARATE COLUMNS, and most names here
 *  already contain both: AMOXICILLIN 250MG/5ML SUSP 100ML carries its
 *  strength and its form in the words. Printing the columns beside the
 *  name regardless gave the dispensary
 *
 *      AMOXICILLIN 250MG/5ML SUSP 100ML 250MG
 *      BUDESONIDE INHALER 200MCG 200MCG inhaler
 *
 *  - the same fact twice, on the line somebody checks a box against.
 *  Measured at CareXpress: 7,110 products repeat their strength that way
 *  and 2,093 repeat their form.
 *
 *  So a column is appended only when the name does not already say it.
 *  Matched on the squashed text, because "250 MG" and "250MG" are the
 *  same strength written two ways, and a space must not make a repeat
 *  look like new information.
 */
export function fullName(p: { name?: string | null;
                              strength?: string | null;
                              dosage_form?: string | null },
                         withForm = false): string {
  const name = (p.name ?? "").trim();
  const flat = squash(name);
  const bits = [name];
  const add = (v?: string | null) => {
    const t = (v ?? "").trim();
    if (t && !flat.includes(squash(t))) bits.push(t);
  };
  add(p.strength);
  if (withForm) add(p.dosage_form);
  return bits.join(" ").trim();
}

/** Letters and digits only, for comparing two ways of writing one thing. */
function squash(s: string): string {
  return (s || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
}

/* `ONE_OF` STOOD HERE AND IS GONE. It held the singular of each word
   `countedUnit` can return - "pessaries" loses "ies", not an s - and its only
   reader was `handedOver`, which wrote "1 tablet" against "30 tablets". The
   label says "x1" and "x30" now, so there is no singular to get right.
   `countedUnit` itself stays: `MixAtTheCounter` still names the thing it is
   counting out, on a screen with room for the word. */

/** The other direction: what percentage a weighed quantity represents. */
export function strengthOf(quantity: number, target: number): number | null {
  if (!target) return null;
  return Math.round(quantity / target * 100 * 1e6) / 1e6;
}

/** A label line's medicine, without saying the strength twice.
 *
 *  The label paths carry `product_name` and `strength` as separate fields
 *  rather than a product, so they cannot call `fullName` directly - and all
 *  four of them pasted the two together regardless. This is the same rule
 *  with the shape those callers have.
 */
export function onTheLabel(l: { product_name?: string | null;
                                strength?: string | null;
                                dosage_form?: string | null }): string {
  return fullName({ name: l.product_name ?? "", strength: l.strength ?? "" });
}
