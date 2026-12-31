/** Record what a supplier has billed, from the supplier's own page.
 *
 *  WHY THIS EXISTS. The Invoices panel on a creditor's record could list
 *  invoices and file the paper against one that was already there, and it
 *  had no way at all to PUT one there. The only route in was a goods
 *  receipt, which is the right route for a delivery and the wrong one for
 *  the half of a wholesaler's billing that arrives without one: a monthly
 *  account, a credit note, a delivery somebody else booked in last week.
 *
 *  Reported from the counter on 31 December 2026: "in the suppliers detail
 *  page there are no CRUD buttons to add invoices".
 *
 *  A DRAFT IS NOT A DEBT, and that is the whole reason the switch is here
 *  rather than implied. `create_invoice` has taken `draft` since the
 *  creditors work shipped: a drafted invoice stays out of the ageing and
 *  cannot be settled until somebody confirms it against the delivery. That
 *  is exactly what a keyed-but-unchecked invoice is, and keying it as a
 *  real debt is how a pharmacy pays an invoice twice.
 */
import { useState } from "react";
import { FilePlus } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { useToast } from "./Toast";
import Checkbox from "./Checkbox";
import DateField from "./DateField";
import BusyButton from "./BusyButton";

export default function SupplierInvoiceNew({
  supplierId, onAdded, onClose,
}: {
  supplierId: number | string;
  onAdded: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const [number, setNumber] = useState("");
  const [total, setTotal] = useState("");
  const [vat, setVat] = useState("");
  const [dated, setDated] = useState("");
  const [due, setDue] = useState("");
  const [notes, setNotes] = useState("");
  /** Keyed and not yet agreed. The safe default: an invoice somebody has
   *  just typed off a piece of paper has not been checked against anything
   *  yet, and a debt that appears in the ageing before it has been checked
   *  is a debt somebody pays. */
  const [draft, setDraft] = useState(true);
  /** The paper itself, filed with the invoice rather than after it.
   *
   *  Uploaded as a second step because the document store keys on the
   *  invoice's id, which does not exist until it is created. */
  const [paper, setPaper] = useState<File | null>(null);

  async function save() {
    const amount = Number(total);
    if (!number.trim()) {
      toast.warn("Their invoice number, as written on it.");
      return;
    }
    if (!Number.isFinite(amount) || amount <= 0) {
      toast.warn("What the invoice totals, as a number greater than nought.");
      return;
    }
    try {
      const made = await api.post<any>("/api/payables/invoices", {
        supplier_id: Number(supplierId),
        invoice_number: number.trim(),
        total: Number(amount.toFixed(2)),
        vat_total: Number(vat) || 0,
        invoice_date: dated || null,
        due_date: due || null,
        notes: notes.trim(),
        draft,
      });
      // THE PAPER, ONCE THERE IS SOMETHING TO FILE IT AGAINST. A failure
      // here does not undo the invoice - it exists and is correct - so it
      // says which half did not happen rather than reporting the lot as
      // failed and leaving somebody to key it again.
      if (paper && made?.id) {
        try {
          const form = new FormData();
          form.append("file", paper);
          await api.post(`/api/payables/invoices/${made.id}/paper`, form);
        } catch (err) {
          toast.warn(`${number.trim()} was recorded, but the paper could not `
                     + `be filed: ${errorText(err, "it was refused")}`);
        }
      }
      toast.ok(draft
        ? `${number.trim()} keyed as a draft. It stays out of the ageing `
          + `until it is confirmed.`
        : `${number.trim()} recorded.`);
      onAdded();
      onClose();
    } catch (err) {
      toast.error(errorText(err, "That invoice could not be recorded."));
    }
  }

  return (
    <div className="si-new">
      <div className="form-row">
        <div className="field span-4">
          <label htmlFor="si-no">Their invoice number</label>
          <input id="si-no" value={number} maxLength={40}
                 placeholder="As written on it"
                 onChange={(e) => setNumber(e.target.value)} />
        </div>
        <div className="field span-4">
          <label htmlFor="si-total">What it totals</label>
          <input id="si-total" type="number" step="0.01" min={0}
                 value={total} placeholder="0.00"
                 onChange={(e) => setTotal(e.target.value)} />
        </div>
        <div className="field span-4">
          <label htmlFor="si-vat">Of which VAT</label>
          <input id="si-vat" type="number" step="0.01" min={0} value={vat}
                 placeholder="0.00"
                 onChange={(e) => setVat(e.target.value)} />
        </div>
      </div>
      <div className="form-row">
        <div className="field span-4">
          <label>Dated</label>
          <DateField value={dated} onChange={(e) => setDated(e.target.value)}
                     ariaLabel="The date on the invoice" />
        </div>
        <div className="field span-4">
          <label>Due</label>
          <DateField value={due} onChange={(e) => setDue(e.target.value)}
                     ariaLabel="When it falls due" />
        </div>
        <div className="field span-4">
          <label htmlFor="si-paper">The paper</label>
          {/* The same gesture `FiledPaper` uses on a row, for an invoice
              that does not exist yet. */}
          <input id="si-paper" type="file"
                 accept="application/pdf,image/*"
                 onChange={(e) => setPaper(e.target.files?.[0] ?? null)} />
          <span className="field-hint">
            {paper ? paper.name
                   : "A scan or a photograph, filed with the invoice."}
          </span>
        </div>
      </div>
      <div className="field">
        <label htmlFor="si-note">Note</label>
        <input id="si-note" value={notes} maxLength={200}
               placeholder="Anything the figures do not say"
               onChange={(e) => setNotes(e.target.value)} />
      </div>
      <div className="si-new-foot">
        <Checkbox checked={draft} onChange={setDraft} id="si-draft">
          Keep it as a draft
        </Checkbox>
        <span className="field-hint si-draft-said">
          {draft
            ? "It stays out of what the pharmacy owes until somebody "
              + "confirms it against the delivery."
            : "It goes straight into the creditors ageing as a debt."}
        </span>
        <span className="si-new-acts">
          <button type="button" className="btn ghost" onClick={onClose}>
            Cancel
          </button>
          <BusyButton className="btn primary" onClick={save}
                      busyLabel="Recording…">
            <FilePlus size={14} weight="bold" /> Record it
          </BusyButton>
        </span>
      </div>
    </div>
  );
}
