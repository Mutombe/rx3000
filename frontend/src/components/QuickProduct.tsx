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
import { api, errorText } from "../api";
import { useToast } from "./Toast";
import { Product } from "../types";

export default function QuickProduct({
  code, onClose, onMade,
}: {
  /** The barcode that found nothing. Carried in so the next scan of this pack
   *  is answered, which is the whole point of creating it here. */
  code: string;
  onClose: () => void;
  onMade: (p: Product) => void;
}) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [pack, setPack] = useState("");
  const [saving, setSaving] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    const selling = Number(price);
    if (!name.trim()) return;
    if (!Number.isFinite(selling) || selling <= 0) {
      toast.error("A selling price is needed, or the till has nothing to charge.");
      return;
    }
    setSaving(true);
    try {
      const made = await api.post<Product>("/api/products", {
        name: name.trim(),
        barcode: code,
        pack_size: pack.trim(),
        category: "front_shop",
        // Not asked for and not guessed. Zero is what "nobody has said" looks
        // like in a number column, and the margin report reads it as the
        // line needing a cost rather than as a line that cost nothing.
        cost_price: 0,
        unit_price: selling,
        schedule: 0,
        vat_rate: 0.15,
        quantity_on_hand: 0,
        reorder_level: 0,
        max_level: 0,
        reorder_quantity: 0,
      });
      toast.ok(`${made.name} added and ${code} attached. Set its cost and `
        + "reorder levels on the stock screen.");
      onMade(made);
    } catch (err) {
      toast.error(errorText(err, "That product could not be added."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal is-narrow" onClick={(e) => e.stopPropagation()}>
        <h2>Add a front-shop line</h2>
        <p className="muted small">
          For something sold off the shelf. A medicine needs a strength, a
          schedule and a code a funder can read, so it is added on the stock
          screen instead.
        </p>
        <form onSubmit={save}>
          <div className="field">
            <label htmlFor="qp-name">What is it?</label>
            <input id="qp-name" value={name} autoFocus required maxLength={120}
                   placeholder="As it should read on a receipt"
                   onChange={(e) => setName(e.target.value)} />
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
          <div className="field">
            <label>Barcode</label>
            <input className="mono" value={code} readOnly />
            <span className="hint">
              From the pack just scanned. The next one is recognised.
            </span>
          </div>
          <p className="qp-note">
            <Warning size={13} weight="fill" />
            <span>
              This line will have no cost price, no department and no reorder
              levels. It can be sold now; somebody has to finish it on the
              stock screen before it is reordered or its margin means anything.
            </span>
          </p>
          <div className="modal-actions">
            <button type="button" className="secondary" onClick={onClose}>Cancel</button>
            <button type="submit" disabled={saving}>
              <Plus size={14} weight="bold" /> Add and sell
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
