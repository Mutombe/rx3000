/** The result of a dispensing nobody is claiming for.
 *
 *  WHY THIS SCREEN EXISTS.
 *
 *  A dispensing that raised a claim ends on `ClaimCapture`: the funder's
 *  answer, the money three ways, the lines with their codes, and every act
 *  that belongs to a claim gathered in one place. A dispensing paid for with
 *  cash, a card, mobile money or an account ended on a ONE-LINE BAR - the
 *  sale number, the figure, and four small link-buttons squeezed into a row
 *  that ellipsises.
 *
 *  Reported from the counter:
 *
 *      "you also told me that you'd put a results page for dispensaries done
 *      for any other payment that is not medical aid, i'm still not seeing
 *      it, we even discussed that it will have options to attach the script,
 *      non-dispense, claim form and other options, WHY AM I NOT SEEING IT,
 *      THE DEFAULT RESULT PAGE SEEMS TO BE OF THE RECENT MEDICAL AID CLAIM
 *      RESULT"
 *
 *  Two things were wrong and this file is only half the fix. The other half
 *  is in `prescriptions_router`: the server used to raise a claim whenever the
 *  PATIENT had a medical aid on file, whatever the dispenser had chosen at
 *  Finish - so a cash script came back with a claim on it and the screen
 *  quite correctly drew the claim result. The dispenser's choice is now the
 *  only thing that raises a claim, which is what makes this screen reachable
 *  at all.
 *
 *  IT IS DELIBERATELY A SIBLING, NOT A COUSIN. The same `cap-*` classes, the
 *  same head, the same money block, the same footer. Two results for the two
 *  ways a dispensing can be paid for should differ in what they SAY and not
 *  in how they are built, or the second one looks like a different product.
 *
 *  WHERE THE ACTS LIVE, AND WHY THEY ARE NOT ALL IN HERE.
 *
 *  Asked for from the counter, about the four that matter most:
 *
 *      "do you remember where you put buttons like [Reverse, Attach File] in
 *      the claim result page? that where you should put these buttons too in
 *      the non-medical-aid dispensing result page [Labels, Attach Script,
 *      Claim form, Non-Dispense]"
 *
 *  A claim result does not carry its own Reverse, Attach script or Print
 *  claim - the console's bottom row does, which is where a dispenser's hand
 *  already is and where every other commit on this screen has always been.
 *  So those four are drawn there for this result too, by `Dispense`, and this
 *  file no longer draws them. What is left on the footer here is the three
 *  that are about LEAVING the result rather than acting on it: putting the
 *  same medicines on a new script, taking the payment, and clearing.
 *
 *  WHAT IT CARRIES:
 *    - the money, said in one sentence a till operator can read out loud
 *    - the lines that went into the bag, each saying where it can no longer
 *      be taken back and why, in the server's own words
 *    - the three ways out of the result
 */
import { ArrowRight, Check, HandCoins, Info } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { money } from "../api";
import type { Sale } from "../types";

/** One line of the bag, as the server can act on it.
 *
 *  Read by `Dispense` rather than here, because the console's bottom row
 *  needs the same rows: Not dispensed takes a dispensing id, and the row that
 *  owns the data is the row that can say when the bag cannot be taken back.
 */
export type Line = {
  dispensing_id: number;
  prescription_item_id: number;
  medicine: string;
  strength: string;
  quantity: number;
  collected_at: string | null;
  may_cancel: boolean;
  why_not: string;
  /** What this line cost, in the till's own money.
   *
   *  There is no funder on this path and nothing to convert: a cash
   *  dispensing is priced, billed and paid in one currency. Optional, for a
   *  server that predates it - the column is not ruled where nothing has a
   *  figure, rather than printing a nought on every row. */
  gross?: number;
};

/** How the dispenser said this was being paid for, in the patient's words.
 *
 *  `agreed_payment` is the dispenser's note and `payment_method` is what the
 *  till wrote when money actually moved. Both are read, in that order, and
 *  neither is invented: where there is no word for it the sentence simply
 *  does not claim one. See `never-a-dash-for-missing-data`.
 */
function howPaid(sale: Sale): string {
  const said = (sale.payment_method || sale.agreed_payment || "")
    .trim().toLowerCase();
  if (!said) return "";
  const words: Record<string, string> = {
    cash: "in cash",
    card: "by card",
    swipe: "by card",
    mobile: "by mobile money",
    mobile_money: "by mobile money",
    ecocash: "by EcoCash",
    account: "on the patient's account",
    credit: "on the patient's account",
    medical_aid: "by the scheme",
    split: "across more than one method",
    layby: "on a lay-by",
  };
  return words[said] || "";
}

export default function HandedOver({
  sale, lines, onClear, onAgain,
}: {
  sale: Sale;
  /** The bag's own lines. `null` while they are still being read. */
  lines: Line[] | null;
  onClear: () => void;
  /** Put the same medicines on a fresh script. Absent where there is no script. */
  onAgain?: () => void;
}) {
  const paid = sale.status === "paid";
  const owing = Math.max(0, Number(sale.total || 0));
  const how = howPaid(sale);
  /** The money these lines are counted in: the till's, and there is no other.
   *
   *  No funder was asked, so nothing here is converted and nothing carries a
   *  fund's code. Taken off the sale rather than from a setting, so a result
   *  opened later still says what the sale was taken in. */
  const cashMoney = (sale.currency_code || "").trim().toUpperCase();
  /** Whether to rule the two money columns at all.
   *
   *  A server that predates `gross` sends none, and a column of noughts
   *  under "Price" is a claim about the price rather than the absence of one
   *  - see `never-a-dash-for-missing-data`. With nothing to show, the table
   *  is the medicine and the quantity, exactly as the list was. */
  const anyMoney = (lines ?? []).some((l) => l.gross !== undefined
                                             && l.gross !== null);

  return (
    <div className={`cap ${paid ? "is-ok" : "is-info"} handed`}
         aria-label="Dispensing result">
      <div className="cap-head">
        <div className="cap-head-what">
          <span className={`cap-badge ${paid ? "is-ok" : "is-info"}`}>
            {paid ? "Paid" : "To collect"}
          </span>
          <h3>
            <span className="cap-funder">
              {paid ? "Dispensed and paid for" : "Dispensed, and the till has it"}
            </span>
          </h3>
          <span className="cap-who">
            {sale.sale_number}
            {sale.rx_number ? ` · ${sale.rx_number}` : ""}
          </span>
        </div>
      </div>

      <div className="cap-top">
        <div className="cap-monies">
          <p className="cap-money is-big">
            <span className="cap-money-label">
              {paid ? "Taken" : "The patient pays"}
            </span>
            <span className="cap-money-value">
              {money(owing, sale.currency_code || undefined)}
            </span>
          </p>
        </div>
        {/* ONE SENTENCE SOMEBODY CAN READ OUT. The figures above are for the
            person holding the money; this is for the person holding the bag. */}
        <p className="cap-note">
          <HandCoins size={13} weight="fill" />
          <span>
            {paid
              ? `Settled${how ? " " + how : ""}. Nothing is owing on this one.`
              : `${money(owing, sale.currency_code || undefined)} to be `
                + `collected${how ? " " + how : ""} at the till`
                + `${sale.rx_number ? ` against ${sale.rx_number}` : ""}.`}
            {" No scheme was billed for this dispensing, so there is no claim "}
            {"to wait for and nothing to adjudicate."}
          </span>
        </p>
      </div>

      {/* WHAT WENT INTO THE BAG. The invoice has this too, and the invoice is
          not on this screen.

          NO PER-LINE OFFER ANY MORE, AND THAT IS A CORRECTION RATHER THAN A
          LOSS. Each row used to carry a "Not taken" button titled "The
          patient did not take this one", and `non_dispense.dispensings_on`
          has always withdrawn THE WHOLE BAG - a patient refusing a shortfall
          is refusing the bill, and the bill is the sale, so undoing one of
          four lines would leave a claim and a figure at the till nobody had
          agreed to. The button promised one line and did all of them. It is
          one act on the console's bottom row now, saying what it does. What
          the rows keep is the server's own account of a line that can no
          longer be taken back at all. */}
      {lines === null ? (
        <p className="cap-note" aria-busy="true">
          <span className="skel skel-line" />
        </p>
      ) : lines.length === 0 ? (
        <p className="cap-note">
          <Info size={13} weight="fill" />
          <span>
            This sale has no dispensing lines against it, so there is nothing
            here to take back. It is an over-the-counter sale, or the lines
            were already cancelled.
          </span>
        </p>
      ) : (
        /* A TABLE, AND THE SAME ONE THE CLAIM RESULT DRAWS.
           It was a list of medicine and quantity - which answered what was
           handed over and not the question a patient actually asks at the
           counter, which is what each of them costs. Asked for: "there
           should be a table in the dispensary result page as well listing
           the drugs/medicine and all labelled as cash and the patient in
           full, it should be designed well". `dt cap-lines` is the claim
           result's own table, so the two results line up column for column
           and a dispenser learns one shape rather than two.

           EVERY ROW SAYS CASH, because on this result every row is. It is
           not a column of varying values: it is the fact that makes this
           page the one it is, and the heading alone would leave a row torn
           out of context - printed, or read out - saying nothing. */
        <table className="dt cap-lines is-ours handed-lines">
          <thead>
            <tr>
              <th>Medicine</th>
              <th className="num">Qty</th>
              {anyMoney && <th className="num">Price</th>}
              {anyMoney && <th className="num">Patient pays</th>}
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.dispensing_id} className="is-cash">
                <td>
                  <span className="cap-line-cell">
                    <b className="tone-medicine">
                      {line.medicine}
                      {line.strength ? ` ${line.strength}` : ""}
                    </b>
                    <span className="cap-line-verdict is-cash">Cash</span>
                    {/* WHY IT CANNOT BE TAKEN BACK, kept exactly where it
                        was: it is a fact about this line and the dispenser
                        reads it while deciding what to press. */}
                    {!line.may_cancel && (
                      <span className="handed-why" title={line.why_not}>
                        {line.collected_at ? "Collected"
                          : "Cannot be taken back"}
                      </span>
                    )}
                  </span>
                </td>
                <td className="num">{line.quantity}</td>
                {anyMoney && (
                  <td className="num">
                    {money(line.gross ?? 0, cashMoney || undefined)}
                  </td>
                )}
                {/* "FULL", IN THE COLUMN THAT ASKS WHAT THE PATIENT PAYS.
                    Asked for in those words. No scheme was billed, so the
                    whole of the line is theirs - and the figure is already
                    in the column beside it, so repeating it here would be
                    the same number twice. */}
                {anyMoney && <td className="num"><b>Full</b></td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {/* THE WAYS OUT, AND NOTHING ELSE. Labels, Attach script, Claim form
          and Not dispensed are acts ON this dispensing and sit in the
          console's own bottom row, where Finish was a moment ago. These
          three leave the result. */}
      <p className="cap-clear">
        <Check size={12} weight="bold" />
        <span>New script, or Esc, clears this and starts the next one.</span>
        {!!onAgain && (
          <button type="button" className="linkish" onClick={onAgain}
                  title="The same medicines and quantities on a new script
                         with a number of its own">
            Put these on a new script
          </button>
        )}
        {!paid && (
          <Link to={`/pos?settle=${sale.id}`}>
            Take payment <ArrowRight size={12} weight="bold" />
          </Link>
        )}
        <button type="button" className="linkish" onClick={onClear}>
          Clear now
        </button>
      </p>
    </div>
  );
}
