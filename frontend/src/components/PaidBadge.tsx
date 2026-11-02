/** How a sale was paid, drawn as what it is: one of a few named things.
 *
 *  WHY A PILL AND NOT A WORD
 *
 *  "Cash", "Card", "EcoCash", "On account" are a closed set, and a column of a
 *  closed set is read by SHAPE before it is read by letter — the eye counts the
 *  cash rows down a register without spelling any of them. Set as plain text it
 *  is indistinguishable from the customer's name two columns left, so a reader
 *  scanning for card sales has to read every row to find out which rows are
 *  even candidates. A pill ends that at a glance, and it is the treatment every
 *  other categorical column in this product already has.
 *
 *  WHY IT IS NOT COLOURED
 *
 *  `.badge` has `ok`, `warn` and `danger`, and a payment method is none of
 *  them: cash is not better than a card and a card is not a warning. Colouring
 *  this column would invent a judgement the data does not carry, and the first
 *  person to ask what the amber one means would be right to ask. So it is the
 *  muted pill — categorical, legible, and making no claim.
 *
 *  Three screens printed this as bare text and would have drifted apart the
 *  first time one of them was touched, so the decision lives here. See
 *  `howItWasPaid` for the words, which are a separate question with their own
 *  long answer.
 */
import { howItWasPaid, type Paid } from "../howPaid";

export default function PaidBadge({ sale }: { sale: Paid }) {
  const words = howItWasPaid(sale);
  /* A sale nobody has settled yet is not a method, so it is not dressed as
     one. It reads as the absence it is, in words, never as a dash. */
  if (!words || /not yet paid/i.test(words)) {
    return <span className="muted">Not yet paid</span>;
  }
  return <span className="badge muted" title={words}>{words}</span>;
}
