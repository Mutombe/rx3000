/** Why a claim gets reversed, as the counter actually says it.
 *
 *  Here rather than in a page because three screens offer the same
 *  action - the console, the claim and the dispensing - and three copies
 *  of a list is three lists the day somebody edits one.
 */
/* THE SIX THINGS PEOPLE ACTUALLY MEAN, worded once.
   Taken from the thirty-one reversals in production rather than invented:
   "WRONG CODE" six times; one meaning spelled six ways across RECAPTURE,
   RETRY, retry, retrry, "try again" and redo; another spelled three ways
   including one with a double space; two membership numbers typed into the
   reason box; and three answers that were a palm on the keyboard.

   They FILL the field rather than replacing it, because "wrong code" is the
   common half of the answer and which code is the half that matters. */
export const REVERSAL_REASONS = [
  "Wrong code",
  "Sending it again",
  "Claim did not go through",
  "Scheme did not cover it",
  "Wrong price",
  "Patient changed their mind",
];

/* Why a whole bag is withdrawn. A third act and a third list: a reversal
   undoes something that was SENT, a removal takes off something that should
   never have been captured, and this is medicine that was made up, billed
   and then not taken.

   The words are the counter's. "The patient did not go through with it" is
   the sentence the trail already writes where nobody typed anything, so it
   leads - the commonest answer should be one tap. */
export const WITHDRAWN_REASONS = [
  "The patient did not go through with it",
  "They could not pay the shortfall",
  "Wrong patient",
  "Wrong medicine made up",
  "They will come back for it",
];

/* Why a line comes off a captured script. Shorter than the reversal list and
   about a different act: a reversal undoes something that was sent, a removal
   takes off something that should never have been captured. */
export const REMOVAL_REASONS = [
  "Captured twice",
  "Wrong medicine",
  "Not on the prescription",
  "Patient declined it",
  "Out of stock, not owed",
];
