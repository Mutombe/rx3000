/** Changing what a medicine costs, by price or by margin, once or for good.
 *
 *  Catalogue prices arrive from a supplier file and are wrong often enough that
 *  a dispenser has to be able to change one. Two things about that were missing
 *  and both are the same mistake — assuming the person knows the shape of the
 *  answer the software wants:
 *
 *  **They are often thinking in margin, not in price.** "This is loaded at 12%
 *  and it should be 40%" is the actual sentence, and making somebody work out
 *  what 40% of cost is, on a calculator, at a counter, is how a shop ends up
 *  with a drawer full of hand-written prices. Margin and price are the same
 *  number read two ways, so both are typed here and each moves the other.
 *
 *  **"Just this one" and "from now on" are different decisions.** A margin
 *  loaded wrong on import is wrong on every script until the shelf is fixed; a
 *  price rounded off for the person at the counter is nobody else's business.
 *  Only the dispenser knows which they are doing, so they are asked — and it is
 *  one checkbox, not a second dialog.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Tag, Warning, X } from "@phosphor-icons/react";
import { money } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import Checkbox from "./Checkbox";
import InfoHint from "./InfoHint";

export interface PriceAsked {
  /** Per unit, what the line will charge. */
  each: number;
  /** Also write it to the catalogue, for every script after this one. */
  keep: boolean;
  reason: string;
}

/** Margin on the selling price, the way the rest of this system reads it. */
function marginOf(each: number, cost: number): number | null {
  if (!each) return null;
  return Math.round(((each - cost) / each) * 1000) / 10;
}

/** The price that yields this margin. Inverse of the above, so typing 40 into
 *  the margin box and reading the price back gives 40 again. */
function priceFor(margin: number, cost: number): number | null {
  if (margin >= 100) return null;          // no price divides to 100% margin
  return cost / (1 - margin / 100);
}

export default function SetThePrice({
  name, strength, quantity, shelf, cost, current, busy, onCancel, onSet,
}: {
  name: string;
  strength?: string;
  quantity: number;
  /** What the catalogue says, per unit. */
  shelf: number;
  /** What it cost to buy, per unit. */
  cost: number;
  /** What the line charges now, per unit — the shelf, or an earlier override. */
  current: number;
  busy?: boolean;
  onCancel: () => void;
  /** May return a promise. Where it does, the button holds it and a second
   *  press does nothing - which is the whole reason it is a `BusyButton`. It
   *  was typed `=> void`, so an async handler's promise was dropped, the
   *  button stopped looking busy immediately, and the only thing standing
   *  between a waiting dispenser and a second authorisation was their
   *  patience. */
  onSet: (asked: PriceAsked) => unknown | Promise<unknown>;
}) {
  const [each, setEach] = useState(current.toFixed(2));
  const [margin, setMargin] = useState(String(marginOf(current, cost) ?? ""));
  /** KEPT BY DEFAULT NOW, which reverses a deliberate decision.
   *
   *  The server's own comment argued the other way: "'This one script' or
   *  'from now on' are two different decisions and the dispenser is the only
   *  one who knows which they are making... Guessing either way is how a
   *  catalogue drifts." That reasoning stands, and the pharmacy has answered
   *  the question it was leaving open:
   *
   *    "once the pharmacist overrides the price of an item in the dispensary,
   *     we save it in the database and the next time someone has to dispense
   *     the prices are there ... THIS WILL HELP SO THAT PEOPLE DONT HAVE TO
   *     KEEP OVERIDING THE PRICES ALL THE TIME"
   *
   *  Which is the fault the old default produced: a shelf price wrong on
   *  import is wrong on every script, and a one-script override fixes it for
   *  one patient and leaves the next dispenser to do it again. The drift the
   *  comment feared is real, but it is the smaller of the two - a catalogue
   *  that moves when somebody with the code says so, against a catalogue
   *  that is known to be wrong and never changes.
   *
   *  The choice is not removed. The tick is still there for the genuine
   *  one-off, and the sentence under it still says which one is happening.
   */
  const [keep, setKeep] = useState(true);

  // THE FIRST FIELD TAKES THE CARET WITHOUT ANYBODY REACHING FOR THE MOUSE.
  // `autoFocus` is on the input and is not enough: React applies it while
  // the node is mounting, and a dialog that mounts behind its own backdrop
  // or inside a transition can take the attribute and lose the focus a frame
  // later - which is why this reads as "sometimes" rather than "never".
  // Asked for directly: the field should get focus when the modal opens.
  // Selecting as well as focusing, because the field already holds the
  // current price and the first thing anybody does is replace it.
  const firstField = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const id = requestAnimationFrame(() => {
      firstField.current?.focus();
      firstField.current?.select();
    });
    return () => cancelAnimationFrame(id);
  }, []);
  // NO "WHY". The code says who, and who is the answer.
  //
  // This asked for a free-text reason, optional, and it was the only place in
  // the authorisation flow that asked anybody to explain themselves. The
  // record does not need it: the line, the old price, the new price and the
  // person who authorised it are all kept, and that is the account of what
  // happened. A box that is optional still reads as a question being asked,
  // and at a counter with somebody waiting it is read as an accusation.
  //
  // WHAT THIS REMOVES: the typed note on a price override, which appeared
  // after the price change in the audit trail. The canned reasons the till
  // and the script-total path send are untouched, so the trail still says
  // which of those it was.
  const reason = "";
  /* Which box the person is typing in. Without this the two fields fight: each
     rewrites the other on every keystroke, so a half-typed "4" in the margin
     box becomes a price, which becomes 4%, which overwrites the "40" they were
     in the middle of. */
  const [typing, setTyping] = useState<"price" | "margin" | "line">("price");

  /** THE LINE TOTAL, TYPED RATHER THAN ONLY READ.
   *
   *  Asked for directly: "if the quantity is 2 and the price overridden as
   *  $12, it means each is $6". That is how a counter thinks about it - the
   *  figure being agreed with the person standing there is what they hand
   *  over for the line, not what one tablet of it is worth - and until now
   *  this dialog would only take the per-unit price and showed the total as
   *  a sum underneath.
   *
   *  Held as its own string, like the margin, so a half-typed "1" on the way
   *  to "12" does not become a price of 0.50 and rewrite the box being
   *  typed in. `typing` is what keeps the three fields from fighting.
   */
  const [whole, setWhole] = useState("");

  useEffect(() => {
    setEach(current.toFixed(2));
    setMargin(String(marginOf(current, cost) ?? ""));
    setWhole((current * (quantity || 1)).toFixed(2));
  }, [current, cost, quantity]);

  const asked = Number(each);
  const valid = Number.isFinite(asked) && asked >= 0;
  const line = valid ? asked * (quantity || 0) : 0;
  const belowCost = valid && cost > 0 && asked < cost;
  const changed = valid && Math.abs(asked - current) >= 0.005;

  const wasLine = useMemo(() => shelf * (quantity || 0), [shelf, quantity]);

  /** The other two boxes, from a per-unit price. One place, three callers. */
  function followFrom(n: number) {
    setMargin(Number.isFinite(n) && n > 0 ? String(marginOf(n, cost) ?? "") : "");
    setWhole(Number.isFinite(n) ? (n * (quantity || 1)).toFixed(2) : "");
  }

  function typePrice(value: string) {
    setTyping("price");
    setEach(value);
    followFrom(Number(value));
  }

  function typeMargin(value: string) {
    setTyping("margin");
    setMargin(value);
    const n = Number(value);
    if (!Number.isFinite(n)) return;
    const price = priceFor(n, cost);
    if (price !== null && price >= 0) {
      setEach(price.toFixed(2));
      setWhole((price * (quantity || 1)).toFixed(2));
    }
  }

  /** What the whole line comes to, divided back out to the unit.
   *
   *  NOT ROUNDED TO THE CENT ON THE WAY IN. 10.00 over 3 is 3.3333, and
   *  storing 3.33 would quietly bill 9.99 for a line somebody agreed at ten.
   *  `unit_price_override` is a float and the server rounds to four places,
   *  which is the same precision the catalogue's own per-unit arithmetic
   *  carries - see `Product.per_unit`, which deliberately does not round
   *  "because a capsule out of a tub of a thousand is a twentieth of a cent".
   */
  function typeWhole(value: string) {
    setTyping("line");
    setWhole(value);
    const n = Number(value);
    if (!Number.isFinite(n) || n < 0) return;
    const per = n / (quantity || 1);
    setEach(String(Math.round(per * 10000) / 10000));
    setMargin(per > 0 ? String(marginOf(per, cost) ?? "") : "");
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="price-title" onClick={onCancel}>
      <form className="modal price-modal" onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => {
              e.preventDefault();
              if (valid && changed) onSet({ each: asked, keep, reason: reason.trim() });
            }}>
                <ModalClose onClose={onCancel} />
        <h2 id="price-title"><Tag size={18} weight="fill" /> Set the price
          <InfoHint>
            Setting a price needs your code, and is recorded against you
            either way.
          </InfoHint>
        </h2>
        <p className="muted">
          {name} {strength}. The catalogue says {money(shelf)} each
          {cost > 0 && <>, and it costs {money(cost)} to buy</>}.
        </p>

        <div className="price-pair">
          <div className="field">
            <label htmlFor="price-each">Price each</label>
            <input id="price-each" type="number" min={0} step="0.01" autoFocus
                   ref={firstField}
                   value={each} disabled={busy}
                   onFocus={(e) => e.currentTarget.select()}
                   onChange={(e) => typePrice(e.target.value)} />
          </div>
          <span className="price-or">or</span>
          <div className="field">
            <label htmlFor="price-margin">Margin</label>
            <div className="price-margin">
              <input id="price-margin" type="number" step="0.1" max={99.9}
                     value={margin} disabled={busy || cost <= 0}
                     onFocus={(e) => e.currentTarget.select()}
                     onChange={(e) => typeMargin(e.target.value)} />
              <span>%</span>
            </div>
          </div>
        </div>
        {cost <= 0 && (
          <p data-said className="fin-note">
            Nothing is recorded for what this costs to buy, so a margin cannot be
            worked out. The price can still be set.
          </p>
        )}

        {/* THE WHOLE LINE, TYPED. This was a read-only sum, and the figure a
            counter actually agrees with the person in front of them is this
            one: "the two of them are twelve dollars". Typing it divides by
            the quantity, so each becomes six, which is what the per-unit
            price has to be for the line to come to what was agreed. */}
        {(quantity || 0) > 1 && (
          <div className="field price-whole">
            <label htmlFor="price-line">Or the whole line, for {quantity}</label>
            <input id="price-line" type="number" min={0} step="0.01"
                   value={whole} disabled={busy}
                   onFocus={(e) => e.currentTarget.select()}
                   onChange={(e) => typeWhole(e.target.value)} />
            <span className="hint">
              {valid && (quantity || 0) > 0
                ? <>{money(asked)} each.</>
                : "Divided by the quantity to give the price of one."}
            </span>
          </div>
        )}

        <dl className="price-sums">
          <dt>This line</dt>
          <dd>
            <b>{money(line)}</b> for {quantity}
            {Math.abs(line - wasLine) >= 0.005 && (
              <em className="price-was"> was {money(wasLine)}</em>
            )}
          </dd>
          {cost > 0 && (
            <>
              <dt>Makes</dt>
              <dd className={belowCost ? "is-bad" : ""}>
                {money((asked - cost) * (quantity || 0))}
                {typing === "price" && margin !== "" && <> · {margin}%</>}
              </dd>
            </>
          )}
        </dl>

        {belowCost && (
          <p className="fin-note is-warn">
            <Warning size={13} weight="fill" />
            <span>
              Below the {money(cost)} this costs to buy. Allowed, and recorded as
              a decision somebody made.
            </span>
          </p>
        )}

        {/* One checkbox, not a second dialog. The difference between the two
            answers is large and the question is small. */}
        <div className="price-keep">
          <Checkbox id="price-keep" checked={keep} onChange={setKeep}>
            Keep this price for good
          </Checkbox>
          <p className="muted small">
            {keep
              ? <>The catalogue changes to {money(asked || 0)} each. Every script
                  after this one is priced at it, and the change is recorded
                  against the medicine.</>
              : <>This script only. The shelf price stays at {money(shelf)} and
                  the next script is priced from the catalogue.</>}
          </p>
        </div>


        <div className="modal-actions">
          {/* NOT `type="submit"`, AND THIS IS THE WHOLE BUG.
              It was a submit button WITH an `onClick`, inside a form whose
              `onSubmit` also calls `onSet`. `BusyButton` does not
              preventDefault, so one press ran the handler AND submitted the
              form: TWO `onSet` calls, two `/api/price-override` posts, two
              step-up prompts racing each other. One authorisation was written
              and orphaned, the other came back "already been used", the catch
              showed a toast - and because the error path never runs
              `setPricing(false)`, the dialog just sat there. That is
              "the action button does nothing and the modal will not close".
              The form's own `onSubmit` still handles Enter. */}
          <BusyButton className="btn primary" busyLabel="Authorising…"
                      disabled={!valid || !changed}
                      onClick={() => {
                        if (valid && changed) {
                          return onSet({ each: asked, keep,
                                         reason: reason.trim() });
                        }
                      }}>
            {keep ? "Set it, and keep it" : "Set it for this script"}
          </BusyButton>
        </div>
      </form>
    </div>
  );
}
