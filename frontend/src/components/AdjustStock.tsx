/** Put the shelf right, from wherever you noticed it was wrong.
 *
 *  A dispenser finds out the count is wrong at the moment they reach for the
 *  box: the screen says two and the shelf has none, or the screen says none and
 *  there are three in their hand. Until now the only way to fix that was to
 *  leave the script, go to Stock, find the medicine again, correct it, and come
 *  back to a form that had forgotten what they were doing.
 *
 *  So it is asked for here, over the script, and hands the dispenser back to
 *  exactly where they were. The same idea as Proppharm's `<F12> Adjust Stock
 *  OH`, which is one key from the item they are already looking at.
 *
 *  WHAT IT ASKS FOR, AND WHY IT IS NOT JUST A NUMBER
 *
 *  Adding stock needs a batch and an expiry. Not as bureaucracy: this pharmacy
 *  dispenses First-Expiry-First-Out, so stock with no date cannot be drawn at
 *  all, and a correction that adds twenty undated units has added twenty units
 *  nobody can sell. The date is on the box in their hand at the moment they are
 *  typing this, and it will never be easier to ask for.
 *
 *  Removing stock does not, because the batch it comes off is decided by expiry
 *  order rather than by whoever is correcting the count.
 */
import { useEffect, useState } from "react";
import { ArrowRight, Warning, X } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "./ModalClose";
import type { Product } from "../types";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";
import { useStepUp, CANCELLED } from "./StepUp";
import { useCan } from "../session";
import { inPacks, packsMatter, perPackOf, saidLong } from "../packs";
import DateField from "./DateField";

/** Why a count is being corrected. The reason is what makes an adjustment an
 *  adjustment rather than an unexplained change, and a list beats free text.
 *
 *  These keys are sent as `reason_code` and stored as themselves. The server
 *  keeps the same list in services/stock_reasons and REFUSES a code that is
 *  not on it, so the two cannot quietly drift into different vocabularies;
 *  `GET /api/stock/reasons` is that list, for anything that would rather ask
 *  than hard-code. Held here as well so the dialog opens without a round
 *  trip, which is the whole point of it. */
const REASONS = [
  { key: "count", label: "Counted the shelf", note: "The count was wrong." },
  // Stock LEAVING the building, which is a write-off and a different
  // capability from correcting a figure. Offered only to somebody who holds
  // it: the server refuses either way, and a chip that always returns
  // "you may not" is a worse answer than a chip that is not there.
  { key: "damaged", label: "Damaged or broken", note: "", writesOff: true },
  { key: "expired", label: "Expired, taken off the shelf", note: "", writesOff: true },
  { key: "recalled", label: "Recalled by the supplier", note: "", writesOff: true },
  { key: "theft", label: "Missing or stolen", note: "", writesOff: true },
  { key: "received", label: "Delivery not booked in", note: "" },
  { key: "returned", label: "Returned by a patient", note: "" },
] as const;

export default function AdjustStock({ product, onClose, onAdjusted, prescriptionId,
                                      adjustThreshold, unitCost }: {
  product: Product;
  onClose: () => void;
  /** The script on screen when this was opened, where there was one.
   *
   *  It turns "was this script's stock corrected while it was being
   *  dispensed" into something the movement records, rather than something a
   *  report has to guess from two timestamps being close together. Null from
   *  the stock screens, and null on a walk in that has not been saved yet,
   *  which is the honest answer in both cases. */
  prescriptionId?: number | null;
  /** The new figure for this branch, so the screen behind can move on without
   *  asking the server again.
   *
   *  Called TWICE: once the moment the dialog closes, with what the shelf is
   *  expected to become, and once when the server has said what it actually
   *  is. `settled` is false on the first and true on the second, so a screen
   *  that wants to re-read something heavier can wait for the second without
   *  every screen having to wait for the first. On a refusal the second call
   *  carries the figure back to what it was.
   */
  onAdjusted: (onHand: number, settled: boolean) => void;
  /** What an adjustment may be worth before a second person is asked, and
   *  what one unit of this line costs, so the dialog can tell beforehand.
   *
   *  It has to be beforehand. This dialog closes on the click and finishes in
   *  the background, which is deliberate, and a dialog that has unmounted has
   *  nowhere to put a password prompt. So a large adjustment is the one case
   *  that waits, and both numbers are needed to know which it is. Zero, the
   *  default, means nobody is ever asked and nothing here changes. */
  adjustThreshold?: number;
  unitCost?: number;
}) {
  const here = Number(product.here ?? product.quantity_on_hand ?? 0);
  const undated = Number(product.here_undated ?? 0);

  const [mode, setMode] = useState<"set" | "add" | "remove">("set");

  /* PACKS OR UNITS, BECAUSE THEY ARE DIFFERENT FIGURES.
   *
   * The shelf is kept in dispensable units, so this dialog only ever asked for
   * units. A delivery of three boxes of thirty is ninety, and somebody typing
   * "3" took three tablets off a shelf they meant to put ninety on. The
   * arithmetic was left to the person doing it, at the one moment the software
   * had every number needed to do it for them.
   *
   * So the figure is typed in whichever the person is holding, and the other
   * is worked out and shown. Units stays the default and the stored value: a
   * pack is a way of counting, not a second kind of stock. */
  /* AND NOW BOTH AT ONCE, BECAUSE THAT IS WHAT A SHELF LOOKS LIKE.
   *
   * The switch above was an improvement on one box and still made somebody
   * do arithmetic: a shelf holding three full boxes of thirty and seven
   * loose tablets is neither "3 packs" nor "97 units" to the person looking
   * at it - it is three boxes and seven loose, and they had to multiply.
   * Asked for from the counter: "it should have an option/field for units
   * and packs separately on quantity".
   *
   * Only CareXpress has part-packs; the demonstration tenant is whole boxes
   * throughout, which is why this was liveable with for so long and is not
   * for the shop that actually counts.
   *
   * UNITS REMAIN THE STORED FIGURE. A pack is a way of counting, not a
   * second kind of stock, and `quantity_on_hand` is units - so the two
   * boxes are added together here and nothing downstream learns a new
   * number. */
  /* THE PACK SIZE, WHICH IS OFTEN NOT RECORDED AND THEN NOTHING CAN SPLIT.
   *
   *  `each` comes off the product and is 1 for anything nobody has told us
   *  about - 8,693 of this pharmacy's active lines, which is why the two
   *  fields below appear on only three lines in ten. Asked for again from
   *  the counter as "an option for packs and units separately on quantity",
   *  when the fields were already there and simply had no divisor.
   *
   *  Held in state rather than read straight off the product, so answering
   *  it splits the boxes immediately instead of after a reload. */
  const [learned, setLearned] = useState<number | null>(null);
  const each = learned ?? perPackOf(product);
  const [saying, setSaying] = useState(false);
  const [perPackSaid, setPerPackSaid] = useState("");
  const [savingPack, setSavingPack] = useState(false);
  const mayPrice = useCan("stock.price");
  const [packs, setPacks] = useState("");
  const [count, setCount] = useState(String(here));
  const [batch, setBatch] = useState("");
  const [expiry, setExpiry] = useState("");
  const mayWriteOff = useCan("stock.write_off");
  const [reason, setReason] = useState<string>(REASONS[0].key);
  const [note, setNote] = useState("");
  const toast = useToast();
  const run = useOptimistic();
  const { guarded, prompt } = useStepUp();

  useEffect(() => {
    // "Set to" starts from what is there, split the way the shelf is: whole
    // packs in one box and the remainder in the other, so somebody checking
    // the figure against the shelf is comparing like with like.
    const split = inPacks(here, each);
    setPacks(mode === "set" && packsMatter(each) ? String(split.packs) : "");
    setCount(mode === "set"
      ? String(packsMatter(each) ? split.loose : here)
      : "");
  }, [mode, each]);

  /** Say how many units are in a pack, and split the boxes from then on.
   *
   *  WHY THE PRICE IS NAMED BEFORE IT IS PRESSED. `per_unit()` on the server
   *  is the pack price over this number, so answering 30 on a line priced at
   *  14.25 moves one tablet from 14.25 to 0.475. That is the right
   *  arithmetic and it is still a price change, which is why the server
   *  gates it on `stock.price` and why the sentence under the field says
   *  what the new figure will be rather than letting somebody find out at a
   *  till.
   */
  async function sayThePack() {
    const n = Math.floor(Number(perPackSaid));
    if (!Number.isFinite(n) || n < 1) return;
    setSavingPack(true);
    try {
      const said = await api.post<{ units_per_pack: number; message: string }>(
        `/api/products/${product.id}/pack-size`, { units_per_pack: n });
      setLearned(said.units_per_pack);
      setSaying(false);
      toast.ok(said.message);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSavingPack(false);
    }
  }

  const looseRaw = count.trim() === "" ? 0 : Number(count);
  const packsRaw = packs.trim() === "" ? 0 : Number(packs);
  /* What was typed, in units, which is the only thing the shelf understands. */
  const typed = (packsMatter(each) ? packsRaw * each : 0) + looseRaw;
  const typedRaw = typed;
  // AT LEAST ONE BOX HAS TO SAY SOMETHING, and whatever they say has to be a
  // whole number that is not negative. Two empty boxes is not a count of
  // nought - it is nobody having typed yet, and treating it as nought would
  // let an empty dialog write the shelf to zero.
  const said = count.trim() !== "" || packs.trim() !== "";
  const valid = said
    && Number.isFinite(looseRaw) && looseRaw >= 0
    && Number.isFinite(packsRaw) && packsRaw >= 0;
  // What the shelf becomes, and what has to move to get there. Shown rather
  // than worked out in somebody's head: "set to 12" and "add 10" are the same
  // act from different directions and the mistake is always the direction.
  const delta = !valid ? 0
    : mode === "set" ? Math.round(typed) - here
    : mode === "add" ? Math.round(typed)
    : -Math.round(typed);
  const after = here + delta;

  /* WHY, NARROWED TO THE REASONS THAT CAN APPLY.
     All seven were offered whichever way the stock was moving, so somebody
     adding ten units was invited to say they were stolen and somebody writing
     off breakage was offered "delivery not booked in". The dialog already
     knows the direction — it uses `delta` two lines down to choose the
     movement type — so the row halves itself and the remaining chips are all
     answers to the question actually being asked.
     Direction is only known once a number is typed; until then the full list
     stands, because an empty row would read as a broken dialog. */
  const reasons = REASONS.filter((r) => {
    if ("writesOff" in r && !mayWriteOff) return false;
    if (!valid || delta === 0) return true;
    if (r.key === "count") return true;          // a correction runs both ways
    const arriving = r.key === "received" || r.key === "returned";
    return delta > 0 ? arriving : !arriving;
  });

  /* A chip that has just been filtered away must not stay selected: the value
     would still post, and the dialog would look like nothing is chosen while
     recording something that is. */
  const offered = reasons.map((r) => r.key).join(",");
  useEffect(() => {
    if (!reasons.some((r) => r.key === reason)) setReason(reasons[0]?.key ?? "count");
    // Keyed on WHICH chips are offered rather than on the array, which is
    // rebuilt every render and would run this on every keystroke.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offered, reason]);

  const needsBatch = delta > 0;
  const past = !!expiry && expiry < new Date().toLocaleDateString("en-CA");
  const problem = !valid ? "Type a number."
    : delta === 0 ? "That is what the shelf already says."
    : after < 0 ? `This branch only holds ${here}.`
    : needsBatch && !expiry ? "Enter the expiry printed on the pack."
    : past ? "That pack has expired."
    : "";

  /** Close first, then do it.
   *
   *  A correction is one number and one reason, and the person making it is
   *  standing at the shelf holding the box. Keeping the dialog open across a
   *  round trip makes them wait on a server to be told what they already know.
   *  So it closes on the click, the shelf behind it moves at once, and the
   *  request runs where it was started. The toast is the receipt.
   *
   *  If the server refuses, the toast says so and the figure goes back: an
   *  optimistic screen that cannot put the number back is not optimistic, it
   *  is wrong.
   */
  async function save() {
    if (problem) return;
    const why = REASONS.find((r) => r.key === reason);
    const body = {
      product_id: product.id,
      quantity_delta: delta,
      // The movement type the ledger files it under. A correction after a
      // count is not the same event as a write-off, and a report that cannot
      // tell them apart cannot tell shrinkage from bad counting.
      movement_type: delta > 0 ? "receive" : reason === "count" ? "adjustment" : "write_off",
      batch_number: batch.trim(),
      expiry_date: needsBatch ? expiry : null,
      // The reason as a CODE, so "how much went to damage last quarter" is a
      // query rather than a search through free text that finds "damaged",
      // misses "broken" and counts "not damaged" as damage.
      reason_code: reason,
      reference: `ADJ ${why?.label ?? ""}`.trim().slice(0, 60),
      notes: [why?.label, note.trim()].filter(Boolean).join(". "),
      prescription_id: prescriptionId ?? null,
    };
    const was = here;
    const expected = after;
    const name = product.name;

    const send = (token?: string) =>
      api.post<{ quantity_on_hand: number; here?: number }>(
        "/api/stock/adjust", body, token);

    // Worth, not act. Under the threshold this closes on the click as it
    // always has; over it, the dialog stays up long enough to ask.
    const worth = Math.abs(delta) * (unitCost ?? 0);
    const willAsk = (adjustThreshold ?? 0) > 0 && worth > (adjustThreshold ?? 0);

    if (willAsk) {
      run({
        shut: onClose,
        work: async () => {
          const said = await guarded("stock.adjust", send,
                                     `${name}, ${money(worth)} of stock`);
          if (said === CANCELLED) return;          // they thought better of it
          // The shelf this dialog is about. `quantity_on_hand` is every branch
          // added up, and announcing it as "on this shelf" made a ten unit
          // correction at one shop read as a jump to the whole group.
          const real = Number((said as any)?.here
                              ?? (said as any)?.quantity_on_hand ?? expected);
          toast.ok(`${name}: ${was} to ${real} on this shelf.`);
          onAdjusted(real, true);
        },
        failed: "That adjustment could not be made.",
      });
      return;
    }

    onAdjusted(expected, false);
    onClose();

    void (async () => {
      try {
        const said = await send();
        const real = Number(said?.here ?? said?.quantity_on_hand ?? expected);
        toast.ok(`${name}: ${was} to ${real} on this shelf.`);
        onAdjusted(real, true);
      } catch (e) {
        toast.error(errorText(e, "That adjustment could not be made."));
        onAdjusted(was, true);
      }
    })();
  }

  const howMany = mode === "set" ? "The count on the shelf"
    : mode === "add" ? "How many to add" : "How many to remove";

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label={`Adjust the stock of ${product.name}`}
         onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      {prompt}
      <div className="modal adj-modal">
        <ModalClose onClose={onClose} />
        <h2>{product.name} {product.strength}</h2>
        <p className="muted adj-sub">
          {/* OF WHICH, NOT AND. This read "holds N in date, and M with
              no expiry recorded", which adds up to the shelf - and it no
              longer does: `here` counts undated stock as available, because
              a branch loaded from a stock export has no dates and its
              medicine is still medicine. */}
          This branch holds <b>{here}</b>
          {undated > 0 && <>, of which {undated} have no expiry date yet</>}.
          Correcting it here writes a stock movement with your name on it.
        </p>

        {/* One question at a time, in the order it is answered: which way, how
            many, what the shelf becomes. It used to be three of those crammed
            onto a single row with the number hanging off the end of it. */}
        <div className="adj-how" role="radiogroup" aria-label="How to correct it">
          {([["set", "Set it to"], ["add", "Add"], ["remove", "Remove"]] as const)
            .map(([key, label]) => (
              <button key={key} type="button" role="radio" aria-checked={mode === key}
                      className={`adj-mode${mode === key ? " is-on" : ""}`}
                      onClick={() => setMode(key)}>{label}</button>
            ))}
        </div>

        <div className="adj-figure">
          <div className="adj-count-field">
            <span>{howMany}</span>
            <div className="adj-two">
              {/* PACKS FIRST, because that is the order a shelf is read in:
                  the boxes, then what is loose beside them. Only where a
                  pack is more than one unit - on a bottle of syrup the two
                  are the same thing and a second box would be a control
                  that does nothing. */}
              {packsMatter(each) && (
                <label className="adj-part">
                  <input className="adj-count" type="number" min={0} autoFocus
                         inputMode="numeric"
                         aria-label={`${howMany}: whole packs of ${each}`}
                         value={packs}
                         onChange={(e) => setPacks(e.target.value)} />
                  <span className="adj-part-what">
                    pack{packsRaw === 1 ? "" : "s"} of {each}
                  </span>
                </label>
              )}
              <label className="adj-part">
                <input className="adj-count" type="number" min={0}
                       autoFocus={!packsMatter(each)}
                       inputMode="numeric"
                       aria-label={packsMatter(each)
                         ? `${howMany}: loose units` : howMany}
                       value={count}
                       onChange={(e) => setCount(e.target.value)} />
                <span className="adj-part-what">
                  {packsMatter(each) ? "loose" : "units"}
                </span>
              </label>
            </div>
          </div>

          {/* NOBODY HAS SAID WHAT A PACK IS, so there is nothing to split by.
              Offered here because this is where somebody is holding the box,
              and the product form - where this field has always lived - is
              not somewhere a person counting a shelf is going to go.

              Only to whoever may change a price, because that is what this
              is: the pack price divided by the number given. */}
          {!packsMatter(each) && mayPrice && (
            saying ? (
              <div className="adj-learn">
                <label className="adj-part">
                  <input className="adj-count" type="number" min={1} autoFocus
                         inputMode="numeric"
                         aria-label="How many units in one pack"
                         value={perPackSaid}
                         onChange={(e) => setPerPackSaid(e.target.value)} />
                  <span className="adj-part-what">units in a pack</span>
                </label>
                <p className="muted small">
                  {Number(perPackSaid) > 1 && product.unit_price
                    ? `One unit would price at `
                      + `${(product.unit_price / Math.floor(Number(perPackSaid)))
                           .toFixed(4)} rather than `
                      + `${Number(product.unit_price).toFixed(4)}, because the `
                      + `price on file is what a whole pack sells for.`
                    : "The price on file is what a whole pack sells for, so "
                      + "this also decides what one unit costs."}
                </p>
                <div className="btn-row">
                  <button type="button" className="btn sm primary"
                          disabled={savingPack || !(Number(perPackSaid) >= 1)}
                          onClick={sayThePack}>
                    {savingPack ? "Saving…" : "Save the pack size"}
                  </button>
                  <button type="button" className="btn sm ghost"
                          onClick={() => setSaying(false)}>
                    Not now
                  </button>
                </div>
              </div>
            ) : (
              <p className="muted small adj-learn-offer">
                No pack size is recorded for this, so it is counted in single
                units.{" "}
                <button type="button" className="linkish"
                        onClick={() => { setPerPackSaid(""); setSaying(true); }}>
                  Say how many are in a pack
                </button>{" "}
                to count it in boxes and loose.
              </p>
            )
          )}

          {/* The other figure, worked out rather than left to be worked out.
              This is the whole point of the switch: a person holding three
              boxes types 3, and the software says what that is on a shelf
              counted in tablets. */}
          {/* THE ONE FIGURE THE SHELF ACTUALLY KEEPS, worked out rather
              than left in somebody's head. Three boxes of thirty and seven
              loose is ninety-seven, and ninety-seven is what is stored. */}
          {packsMatter(each) && valid && typed > 0 && (
            <p className="adj-in-other">
              {packsRaw > 0 && `${packsRaw} pack${packsRaw === 1 ? "" : "s"} of ${each}`}
              {packsRaw > 0 && looseRaw > 0 && " and "}
              {looseRaw > 0 && `${looseRaw} loose`}
              {" is "}{typed} unit{typed === 1 ? "" : "s"}
            </p>
          )}

          {/* What the shelf becomes. The whole reason this is here rather than
              left in somebody's head: "set to 12" and "add 12" are the same act
              from different directions, and the mistake is always the
              direction. Cheap to notice here, expensive afterwards. */}
          <div className={`adj-becomes${valid && delta !== 0 ? " is-live" : ""}`}>
            <span className="adj-was">{here}</span>
            <ArrowRight size={15} className="adj-arrow" aria-hidden="true" />
            <span className={`adj-now${delta > 0 ? " is-up" : delta < 0 ? " is-down" : ""}`}
                  title={saidLong(valid ? after : here, each)}>
              {valid ? after : here}
            </span>
            {valid && delta !== 0 && (
              <span className={`adj-delta${delta > 0 ? " is-up" : " is-down"}`}>
                {delta > 0 ? `+${delta}` : delta}
              </span>
            )}
          </div>
        </div>

        {needsBatch && (
          <div className="adj-block">
            <span className="adj-legend">The pack going on</span>
            <div className="form-row adj-pack">
              <div className="field">
                <label>Batch</label>
                <input value={batch} placeholder="off the box, optional"
                       onChange={(e) => setBatch(e.target.value)} />
              </div>
              <div className="field">
                <label>Expiry</label>
                <DateField value={expiry}
                       onChange={(e) => setExpiry(e.target.value)} />
              </div>
            </div>
            <span className={`hint${past ? " is-bad" : ""}`}>
              {past
                ? <><Warning size={12} weight="fill" /> That pack has expired.</>
                : <>Stock with no expiry cannot be dispensed, so this is asked
                    for while the box is in your hand.</>}
            </span>
          </div>
        )}

        {/* The label above the chips rather than beside them. Beside, it sat
            vertically centred against three ragged rows of buttons and belonged
            to none of them. */}
        <div className="adj-block">
          <span className="adj-legend">Why</span>
          <div className="adj-reasons">
            {reasons.map((r) => (
              <button key={r.key} type="button"
                      className={`adj-reason${reason === r.key ? " is-on" : ""}`}
                      aria-pressed={reason === r.key}
                      onClick={() => setReason(r.key)}>{r.label}</button>
            ))}
          </div>
        </div>

        <div className="adj-block">
          <span className="adj-legend">Note</span>
          <input value={note} placeholder="anything the reason does not cover"
                 onChange={(e) => setNote(e.target.value)} />
        </div>

        <div className="modal-actions adj-actions">
          {/* Why the button is off, said beside it. On the button itself it
              read as a control that had been renamed to an apology. */}
          {problem && <span className="adj-problem">{problem}</span>}
          <BusyButton className="btn primary" disabled={!!problem} onClick={save}
                      busyLabel="Correcting…">
            {delta > 0 ? `Add ${delta}` : delta < 0 ? `Remove ${-delta}`
              : "Correct the shelf"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
