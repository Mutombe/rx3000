/** Charging a figure for a whole script, by moving the lines under it.
 *
 *  WHY A TOTAL IS NOT A FIELD ON ANYTHING.
 *
 *  A script is its lines. The till charges per line, the claim is built per
 *  line, the margin is read per line and the dispensing record is per line. A
 *  gross stored beside all that would be a second opinion about the same
 *  money, and the first screen to add the lines up instead would quietly
 *  disagree with the figure the patient was quoted. That is the fault the
 *  script's bill panel was built to remove, and it must not come back in
 *  through the footer.
 *
 *  So a typed total is spread over the lines in proportion to what each one
 *  already charges, and written as ordinary price overrides. Afterwards every
 *  figure on the screen is arithmetic on the lines again, and the total is
 *  true because the lines make it true.
 *
 *  IT HAS TO BE EXACT. Not close: exact. A script that says 15.00 and adds up
 *  to 14.99 is worse than one that was never touched - the patient is quoted
 *  one figure and charged another, and the penny turns up in a cash-up as a
 *  variance nobody can explain.
 *
 *  Per-unit prices are held to four decimal places, which is fine enough that
 *  on an ordinary script the proportional shares already add to the figure
 *  typed: the guard drives fifty-nine shapes and the remainder is under half
 *  a penny in every one. The step that places it is therefore defensive, and
 *  it is kept because the thing it defends against - a quoted figure the
 *  lines do not make - is the whole reason this file exists, and because
 *  prices do not have to stay at four places for ever. It goes onto the
 *  LARGEST line, where it is the smallest proportion of what that line
 *  charges and so the least visible as a change of price.
 *
 *  Its own module, away from the screen, because it is the arithmetic that
 *  the money depends on and a guard has to be able to run it on its own.
 */

/** One line of the script, as this arithmetic needs it. */
export interface LineNow {
  /** What one unit of it charges now. */
  each: number;
  /** How many units. At least one; a zero would make the line weightless. */
  quantity: number;
}

/** One line of the script, as it has to charge for the total to be true. */
export interface LineNext {
  each: number;
  quantity: number;
}

/** Round to the four places a per-unit price is held to. */
function per(value: number): number {
  return Math.round(value * 10000) / 10000;
}

/** What each line must charge for the script to come to `target`.
 *
 *  Returns null where the question cannot be answered: no lines, a target
 *  that is not a number or is negative, or lines that carry no price at all -
 *  there is then nothing to be proportional TO, and dividing the figure
 *  equally would be this software deciding what each medicine costs.
 */
export function spreadOverLines(
  lines: LineNow[], target: number,
): LineNext[] | null {
  if (!lines.length) return null;
  if (!Number.isFinite(target) || target < 0) return null;

  const safe = lines.map((l) => ({
    each: Number(l.each) || 0,
    quantity: Math.max(1, Math.floor(l.quantity) || 1),
  }));
  const now = safe.reduce((sum, l) => sum + l.each * l.quantity, 0);
  if (now <= 0.005) return null;

  const scale = target / now;
  const out: LineNext[] = safe.map((l) => ({
    each: per(l.each * scale), quantity: l.quantity,
  }));

  // THE REMAINDER, ONTO THE LARGEST LINE.
  const sum = out.reduce((n, l) => n + l.each * l.quantity, 0);
  const left = Math.round((target - sum) * 100) / 100;
  if (Math.abs(left) >= 0.005) {
    let biggest = 0;
    out.forEach((l, i) => {
      if (l.each * l.quantity > out[biggest].each * out[biggest].quantity) {
        biggest = i;
      }
    });
    const line = out[biggest];
    line.each = Math.max(0, per(line.each + left / line.quantity));
  }
  return out;
}

/** What a set of lines comes to, to the penny. */
export function linesComeTo(lines: LineNext[]): number {
  return Math.round(
    lines.reduce((sum, l) => sum + l.each * l.quantity, 0) * 100) / 100;
}
