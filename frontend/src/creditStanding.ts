/** What the money on a credit account is, said in one word and one colour.
 *
 *  ASKED FOR AS "what is due, what has taken too long, what is too much",
 *  which is three different questions a column of figures cannot answer. A
 *  reader scanning forty accounts for the ones to chase today was reading
 *  forty amounts and doing the arithmetic against forty different terms.
 *
 *  The order matters and it is the order of the trouble:
 *
 *    - over the limit comes first, because it is the one that should stop
 *      somebody charging more to it this morning;
 *    - then past terms, with how far past, because that is the sentence
 *      somebody has to say on the telephone and be right about;
 *    - then owing within terms, which is normal and must not look like a
 *      problem - a screen where everything is amber is a screen nobody
 *      reads;
 *    - then nothing owed, which is a state and not an absence.
 *
 *  IT LIVES HERE RATHER THAN ON THE LIST SCREEN because the account's own
 *  page says the same sentence about the same account, and two copies of
 *  this would be two screens that disagree about whether a hospital is
 *  late.
 */
export interface Standing {
  balance: number;
  over_limit?: boolean;
  oldest_days?: number | null;
  past_terms?: boolean;
}

export function standing(a: Standing): { tone: string; says: string } {
  if (a.balance <= 0.005) return { tone: "idle", says: "nothing owed" };
  if (a.over_limit) return { tone: "danger", says: "over the limit" };
  const days = a.oldest_days ?? null;
  if (a.past_terms && days !== null) {
    // Ninety days is the point at which this stops being late and starts
    // being a debt somebody has to decide what to do about.
    return { tone: days >= 90 ? "danger" : "warn", says: `${days} days old` };
  }
  return { tone: "ok", says: "within terms" };
}
