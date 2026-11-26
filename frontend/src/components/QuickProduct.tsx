/** A front-shop line created where the scan failed, by somebody holding it.
 *
 *  WHY THIS IS NOT THE CATALOGUE FORM.
 *
 *  `AttachBarcode` argues, and it is right, that "a catalogue line invented to
 *  get a customer served is one nobody prices or reorders", and on that
 *  reasoning the till was given no way to create a product at all. The cost of
 *  that is a queue: a pharmacy sells bottled water, somebody scans a bottle,
 *  nothing is stocked under that code, and the sale stops until a person with
 *  the inventory screen open can be found.
 *
 *  Both things are true, so this answers both. The door is drawn only for
 *  somebody who may create stock - a cashier without the capability never sees
 *  it, which is the original objection met exactly - and what it creates is
 *  deliberately the minimum a person at a till can state as fact: what it is,
 *  what it sells for, what the barcode says. It does not ask for a cost price,
 *  a department, a supplier, a bin or reorder levels, because somebody at a
 *  till does not know them and a form that asks gets them invented.
 *
 *  So the line it makes is honestly incomplete, and says so on the way out.
 *  The alternative to an incomplete line is not a complete one; it is no line
 *  and a customer standing there.
 *
 *  FRONT SHOP, AND NOT A CHOICE. A medicine has a strength, a dosage form, a
 *  schedule and a code a funder adjudicates on, and none of those can be
 *  established at a till by somebody holding a bottle. If what was scanned is
 *  a medicine, it belongs on the inventory screen where those can be entered -
 *  so this creates the one kind of line that genuinely has nothing else to it.
 */
import { FormEvent, useState } from "react";
import { Plus, Warning } from "@phosphor-icons/react";
import AlreadyInTheCatalogue from "./AlreadyInTheCatalogue";
import ModalClose from "./ModalClose";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";

/** What a person at a till can state as fact about a pack in their hand. */
export interface QuickDraft { name: string; price: number; pack: string; }

export default function QuickProduct({
  code, draft, seedName, onClose, onSubmit,
}: {
  /** The barcode that found nothing. Carried in so the next scan of this pack
   *  is answered, which is the whole point of creating it here. Empty where
   *  this was opened from a typed search rather than a scan: there is no
   *  barcode to attach then, and the pack can be scanned onto the line later
   *  from the inventory screen. */
  code: string;
  /** What was typed into the search that found nothing, so the name is not
   *  typed twice. Only the name: a price is never suggested, because a figure
   *  the system offers is one somebody accepts without reading, and this one
   *  is what the shop charges. */
  seedName?: string;
  /** What was typed last time, where a write failed and this came back. The
   *  modal closes the moment the button is pressed, so a failure that lost
   *  the typing would be a worse trade than waiting. */
  draft?: QuickDraft;
  onClose: () => void;
  /** THE WRITE BELONGS TO THE SCREEN, NOT TO THIS DIALOG.
   *
   *  This closes on the press, which is the whole point - the person is
   *  holding a bottle with a customer in front of them and wants to sell it,
   *  or to add the next one. A dialog cannot both close and own the request
   *  that outlives it: unmounted, it has no toast to report with and no state
   *  to put the typing back into. So it hands the values over and the till
   *  does the rest. */
  onSubmit: (values: QuickDraft) => void;
}) {
  const toast = useToast();
  const [name, setName] = useState(draft?.name ?? seedName ?? "");
  const [price, setPrice] = useState(draft ? String(draft.price) : "");
  const [pack, setPack] = useState(draft?.pack ?? "");

  function save(e: FormEvent) {
    e.preventDefault();
    const selling = Number(price);
    if (!name.trim()) return;
    if (!Number.isFinite(selling) || selling <= 0) {
      toast.error("A selling price is needed, or the till has nothing to charge.");
      return;
    }
    // Validated here and handed over. Nothing is awaited: see `onSubmit`.
    onSubmit({ name: name.trim(), price: selling, pack: pack.trim() });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal is-narrow" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>Add a front-shop line
          <InfoHint>
            For something sold off the shelf. A medicine is added on the stock
            screen, where its strength and schedule can be entered.
          </InfoHint>
        </h2>
        <form onSubmit={save}>
          <div className="field">
            <label htmlFor="qp-name">What is it?</label>
            <input data-caps id="qp-name" value={name} autoFocus required maxLength={120}
                   placeholder="As it should read on a receipt"
                   onChange={(e) => setName(e.target.value)} />
            {/* THE TILL IS WHERE DUPLICATES ACTUALLY COME FROM.
                A cashier with a customer waiting types a name and presses
                add; the line already exists under a slightly different
                spelling, and now the shop has two. No `onOpen`: a cashier
                mid-sale has nowhere to be sent and no business editing the
                catalogue, so this tells them and they close it. */}
            <AlreadyInTheCatalogue name={name} />
          </div>
          <div className="form-row">
            <div className="field">
              <label htmlFor="qp-price">Selling price (incl. VAT)</label>
              <input id="qp-price" type="number" step="0.01" min="0" required
                     value={price} onChange={(e) => setPrice(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="qp-pack">Size</label>
              <input id="qp-pack" value={pack} maxLength={40}
                     placeholder="e.g. 500ml"
                     onChange={(e) => setPack(e.target.value)} />
            </div>
          </div>
          {/* Shown only where there is one. Opened from a typed search there
              is no barcode to show, and an empty read-only box reads as a
              field somebody forgot to fill rather than as a question that was
              never asked. */}
          {code ? (
            <div className="field">
              <label>Barcode</label>
              <input className="mono" value={code} readOnly />
              <span className="hint">The next scan of this pack is recognised.</span>
            </div>
          ) : (
            <p data-said className="hint">
              No barcode attached — scan the pack onto this line later from
              the stock screen.
            </p>
          )}
          <p className="qp-note">
            <Warning size={13} weight="fill" />
            <span>
              Sellable now, but with no cost price or department until
              somebody finishes it on the stock screen.
            </span>
          </p>
          <div className="modal-actions">
            <button type="submit">
              <Plus size={14} weight="bold" /> Add and sell
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
