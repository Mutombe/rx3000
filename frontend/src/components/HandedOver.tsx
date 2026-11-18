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
 *  WHAT IT CARRIES, and every one of these was asked for by name:
 *    - the money, said in one sentence a till operator can read out loud
 *    - the lines that went into the bag
 *    - the script, photographed while the doctor's paper is still in hand
 *    - the claim form - the one the PATIENT submits to their own society,
 *      at the price they actually paid
 *    - the labels again
 *    - not dispensed, per line, for the one the patient left on the counter
 *    - take payment, which is where this sale is going next
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, Check, HandCoins, Info, Paperclip, Printer, Receipt, XCircle,
} from "@phosphor-icons/react";

import { api, money } from "../api";
import NotDispensed from "./NotDispensed";
import type { Sale } from "../types";

/** One line of the bag, as the server can act on it. */
type Line = {
  dispensing_id: number;
  prescription_item_id: number;
  medicine: string;
  strength: string;
  quantity: number;
  collected_at: string | null;
  may_cancel: boolean;
  why_not: string;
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
  sale, rxId, paperCount, onPaper, onLabels, onClaimForm, onClear, onAgain,
}: {
  sale: Sale;
  /** The script, where this came off one. A counter sale has none. */
  rxId: number | null;
  paperCount: number;
  onPaper: () => void;
  onLabels: () => void;
  onClaimForm: () => void;
  onClear: () => void;
  /** Put the same medicines on a fresh script. Absent where there is no script. */
  onAgain?: () => void;
}) {
  const [lines, setLines] = useState<Line[] | null>(null);
  const [cancelling, setCancelling] = useState<Line | null>(null);
  const paid = sale.status === "paid";
  const owing = Math.max(0, Number(sale.total || 0));
  const how = howPaid(sale);

  /** The bag's own lines, each with the id the cancel route needs.
   *
   *  Only the spot the lines land in is a skeleton; the heading, the money and
   *  the footer are drawn at once, because they are already known from the
   *  sale. See `scoped-loading-is-the-rule`.
   */
  useEffect(() => {
    let alive = true;
    api.get<{ lines: Line[] }>(`/api/dispensing/for-sale/${sale.id}`)
      .then((got) => { if (alive) setLines(got.lines || []); })
      // Silent: the money, the paper and the payment link are all still here
      // and all still work. A toast over a result that is already on screen
      // tells the dispenser about a list they can see is not there.
      .catch(() => { if (alive) setLines([]); });
    return () => { alive = false; };
  }, [sale.id]);

  function cancelled() {
    setCancelling(null);
    // The sale and the bag have both changed underneath this screen, so it
    // steps out of the way rather than showing figures that were true a
    // moment ago.
    onClear();
  }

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
          not on this screen - and the one act that needs a line, "the patient
          did not take this", needs the line's own dispensing. */}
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
        <ul className="handed-lines">
          {lines.map((line) => (
            <li key={line.dispensing_id}>
              <span className="handed-med">
                {line.medicine}
                {line.strength ? ` ${line.strength}` : ""}
              </span>
              <span className="handed-qty">{line.quantity}</span>
              {/* THE ONE THE PATIENT LOOKED AT AND LEFT.
                  `non_dispense` removes the dispensing rather than flagging
                  it, puts the stock back on the shelf, takes the line off the
                  bill and writes a ScriptChange saying who did it and why -
                  and the script line goes back to outstanding, so the next
                  visit still shows it owing.

                  The offer is drawn from the server's own answer, never from
                  a guess here: a bag somebody has collected, or a sale money
                  has been taken against, cannot be cancelled and says so in
                  its own words. */}
              {line.may_cancel ? (
                <button type="button" className="linkish is-danger"
                        onClick={() => setCancelling(line)}
                        title="The patient did not take this one">
                  <XCircle size={13} /> Not taken
                </button>
              ) : (
                <span className="handed-why" title={line.why_not}>
                  {line.collected_at ? "Collected" : "Cannot be cancelled"}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      <p className="cap-clear">
        <Check size={12} weight="bold" />
        <span>New script, or Esc, clears this and starts the next one.</span>
        {rxId !== null && (
          <button type="button" className="linkish" onClick={onLabels}
                  title="Print these labels again">
            <Printer size={13} /> Labels
          </button>
        )}
        {rxId !== null && (
          <button type="button" className="linkish" onClick={onPaper}
                  title={paperCount
                    ? "What is already on file for this script"
                    : "Photograph or upload the prescription while it is "
                      + "still in your hand"}>
            <Paperclip size={13} />{" "}
            {paperCount
              ? (paperCount === 1 ? "Script attached" : `${paperCount} attached`)
              : "Attach script"}
          </button>
        )}
        {/* THE FORM THE PATIENT SUBMITS THEMSELVES. Not this pharmacy's claim
            - there is none - but the sheet somebody who paid cash takes to
            their own society to be paid back. `claim-form.pdf` falls back to
            the sale total where no claim was raised, which is exactly the
            figure they paid. */}
        {rxId !== null && (
          <button type="button" className="linkish" onClick={onClaimForm}
                  title="The form the patient submits to their own society, at
                         the price they paid">
            <Receipt size={13} /> Claim form
          </button>
        )}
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

      {cancelling && (
        <NotDispensed dispensingId={cancelling.dispensing_id}
                      onClose={() => setCancelling(null)}
                      onDone={cancelled} />
      )}
    </div>
  );
}
