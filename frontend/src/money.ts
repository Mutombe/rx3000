/** Money, written the way it is written in Zimbabwe.
 *
 *  WHY THIS IS ITS OWN FILE
 *
 *  Four claims pages had each written the same five lines, and a fifth was
 *  about to. That is how a product ends up printing US$14.70 on one screen and
 *  USD 14.70 on the next — not through anybody deciding to, but through five
 *  copies drifting a word apart.
 *
 *  THE SHAPE OF THE PROBLEM THIS SOLVES
 *
 *  A pharmacy here claims in more than one currency and the figures must never
 *  be summed, so every amount has to carry its currency wherever it is shown.
 *  An amount without one is worse than useless: it looks authoritative and
 *  cannot be acted on.
 */

/**
 * An amount with its currency, as somebody here would write it.
 *
 * The US dollar gets its symbol because that is how it is written on a till
 * slip and a statement. Everything else is named, because a symbol nobody
 * recognises is a worse label than the code.
 */
export function inCurrency(code: string, n: number): string {
  const amount = n.toLocaleString("en-ZW", { minimumFractionDigits: 2,
                                             maximumFractionDigits: 2 });
  return code === "USD" ? `US$${amount}` : `${code} ${amount}`;
}
