/** One line of a script, and everything about it that can be corrected.
 *
 *  WHY THIS EXISTS. The alter dialog had the four fields - quantity, days,
 *  directions, and a button that opened the price dialog - laid out under the
 *  list, belonging to whichever line happened to be chosen. That works when
 *  there is one line and reads as a guess when there are four: the fields are
 *  nowhere near the row they are about, and nothing on the row says it has
 *  anything to edit.
 *
 *  So the row carries its own pencil, and this is what it opens. Everything
 *  that describes the medicine is in one place, including the price, and
 *  pressing Save holds it all for the correction rather than sending four
 *  separate things.
 *
 *  THE PRICE IS A FIELD HERE, NOT A DIALOG. `SetThePrice` is the right screen
 *  for deciding a price - it shows the cost, the margin, what the catalogue
 *  asks, and whether the figure is below what the medicine cost to buy. That
 *  is a decision. This is a correction: the figure that is on the line is in
 *  the box, and somebody who knows what it should say types what it should
 *  say. Asked for directly: "in here it should just be one field that's
 *  filled with the set price and if the people want to edit they can edit".
 *
 *  THE REASON APPEARS ONLY WHEN THE PRICE MOVES. A price costs an
 *  authorisation and leaves a record naming who agreed it, so it has to say
 *  why; nothing else here does. Drawing the field before it is needed asks
 *  every correction to justify itself.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { money } from "../api";
import BusyButton from "./BusyButton";
import ModalClose from "./ModalClose";

export interface LineEditValues {
  quantity: string;
  supplyDays: string;
  dosage: string;
  /** Empty where the price is being left alone. Never `0` for that: nought is
   *  a price of nothing, which is a thing somebody might genuinely mean. */
  priceEach: string;
  priceReason: string;
}

export default function LineEdit({
  medicine, priceNow, priceSaid, initial, onSave, onClose,
}: {
  /** The medicine this is about: the one coming IN where a swap has been
   *  chosen, and the one on the line where none has. Asked for: "they should
   *  always edit the selected/current medicine". */
  medicine: string;
  /** What that medicine is at per unit today, or null where nothing is set. */
  priceNow: number | null;
  /** Where that figure comes from, in words - an agreed price on this script,
   *  or what the catalogue asks. A number with no provenance invites somebody
   *  to argue with it. */
  priceSaid: string;
  initial: { quantity: string; supplyDays: string; dosage: string };
  onSave: (v: LineEditValues) => unknown | Promise<unknown>;
  onClose: () => void;
}) {
  const [quantity, setQuantity] = useState(initial.quantity);
  const [supplyDays, setSupplyDays] = useState(initial.supplyDays);
  const [dosage, setDosage] = useState(initial.dosage);
  const started = useMemo(
    () => (priceNow === null ? "" : priceNow.toFixed(2)), [priceNow]);
  const [priceEach, setPriceEach] = useState(started);
  const [priceReason, setPriceReason] = useState("");
  const first = useRef<HTMLInputElement>(null);

  useEffect(() => { first.current?.focus(); first.current?.select(); }, []);

  /** Has the price actually moved? Compared as money, not as text: "4.50"
   *  and "4.5" are the same price and neither is a correction. */
  const asked = Number(priceEach);
  const priceMoved = priceEach.trim() !== ""
    && Number.isFinite(asked) && asked >= 0
    && (priceNow === null || Math.abs(asked - priceNow) >= 0.005);
  const priceBad = priceEach.trim() !== ""
    && (!Number.isFinite(asked) || asked < 0);
  const needsWhy = priceMoved && priceReason.trim().length < 3;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal line-edit" onClick={(e) => e.stopPropagation()}
           role="dialog" aria-label={`Correct ${medicine}`}>
        {/* THE SAME CLOSE EVERY DIALOG IN THE PRODUCT USES, rather than an
            icon button of this screen's own invention. */}
        <ModalClose onClose={onClose} />
        {/* THE MEDICINE IS THE TITLE. Everything in here is about one
            medicine, and a heading reading "Edit line" would make the
            dispenser check which one they had opened. */}
        <h2>{medicine}</h2>

        <div className="form-row">
          <div className="field span-3">
            <label htmlFor="le-qty">Quantity</label>
            <input id="le-qty" ref={first} type="number" min={1}
                   value={quantity}
                   onChange={(e) => setQuantity(e.target.value)} />
          </div>
          <div className="field span-3">
            <label htmlFor="le-days">Supply days</label>
            <input id="le-days" type="number" min={1} value={supplyDays}
                   onChange={(e) => setSupplyDays(e.target.value)} />
          </div>
          <div className="field span-6">
            <label htmlFor="le-price">Price each</label>
            <input id="le-price" type="number" min={0} step="0.01"
                   value={priceEach}
                   onChange={(e) => setPriceEach(e.target.value)} />
            <span className="field-hint">
              {priceBad
                ? "A price has to be a number, and not a negative one."
                : priceMoved
                  ? `${priceNow === null ? "Nothing is set" : money(priceNow)}`
                    + ` now. Correcting it asks for a code.`
                  : priceSaid}
            </span>
          </div>
        </div>

        <div className="field">
          <label htmlFor="le-sig">Directions</label>
          <input id="le-sig" value={dosage}
                 onChange={(e) => setDosage(e.target.value)} />
        </div>

        {priceMoved && (
          <div className="field">
            <label htmlFor="le-why">Why the price is changing</label>
            <input id="le-why" value={priceReason} maxLength={200}
                   placeholder="The patient was quoted this, a scheme rate…"
                   onChange={(e) => setPriceReason(e.target.value)} />
            <span className="field-hint">
              It goes on the authorisation with your name.
            </span>
          </div>
        )}

        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose}>
            Cancel
          </button>
          {/* THE PRESS IS THE DECISION, and BusyButton holds the promise this
              returns so one press cannot become two. */}
          <BusyButton className="btn primary" busyLabel="Saving…"
                      disabled={priceBad || needsWhy}
                      onClick={() => onSave({
                        quantity, supplyDays, dosage,
                        priceEach: priceMoved ? priceEach : "",
                        priceReason: priceReason.trim(),
                      })}>
            Save it for the correction
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
