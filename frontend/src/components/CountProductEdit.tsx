/* CORRECTING THE RECORD WHILE SOMEBODY IS HOLDING THE BOX.
 *
 * A count is the one occasion anybody looks at every product on a shelf with
 * the carton in their hand. That is the cheapest moment in the year to fix a
 * cost that is wrong, a price that never got updated, or - most of all - a
 * shelf location that was never recorded. 11,836 of 17,407 active products
 * here have no bin on file, which is why the walking list has a pile at the
 * bottom that cannot be walked to.
 *
 * Making somebody leave the count, find the product in Inventory, fix it and
 * find their place again is how that pile stays where it is.
 *
 * THE WHOLE PRODUCT IS READ BEFORE IT IS WRITTEN. The update endpoint takes
 * a full product, so sending only the fields on this form would blank every
 * field that is not. It is fetched, the three are changed, and the rest goes
 * back exactly as it came.
 */
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useToast } from "../components/Toast";
import ModalClose from "./ModalClose";
import { Block } from "../components/Skeleton";

export default function CountProductEdit(
  { productId, name, onClose, onSaved }: {
    productId: number; name: string;
    onClose: () => void; onSaved: () => void;
  }) {
  const [whole, setWhole] = useState<Record<string, unknown> | null>(null);
  const [cost, setCost] = useState("");
  const [price, setPrice] = useState("");
  const [bin, setBin] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    api.get<Record<string, unknown>>(`/api/stock/products/${productId}`)
      .then((p) => {
        setWhole(p);
        setCost(p.cost_price == null ? "" : String(p.cost_price));
        setPrice(p.unit_price == null ? "" : String(p.unit_price));
        setBin((p.bin_location as string) || "");
      })
      .catch((e) => { toast.error(errorText(e)); onClose(); });
  }, [productId]);

  async function save() {
    if (!whole) return;
    setBusy(true);
    try {
      await api.put(`/api/stock/products/${productId}`, {
        ...whole,
        // Blank means "leave it unsaid", not nought. A cost of nought makes
        // every variance on this line worth nothing and the count worthless.
        cost_price: cost.trim() === "" ? whole.cost_price : Number(cost),
        unit_price: price.trim() === "" ? whole.unit_price : Number(price),
        bin_location: bin.trim(),
      });
      toast.ok(`${name} updated.`);
      onSaved();
      onClose();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label={`Correct ${name}`}
         onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal">
        <ModalClose onClose={onClose} />
        <h2>Correct this product</h2>
        <p className="muted small">{name}</p>
      {!whole ? (
        <div className="form-row">
          {[0, 1, 2].map((i) => (
            <div className="field" key={i}>
              <Block w="8ch" h={11} />
              <Block w="100%" h={34} />
            </div>
          ))}
        </div>
      ) : (
        <div className="form-row">
          <div className="field">
            <label htmlFor="cpe-cost">What it costs us</label>
            <input id="cpe-cost" type="number" min={0} step="0.01"
                   value={cost} onChange={(e) => setCost(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="cpe-price">What we sell it for</label>
            <input id="cpe-price" type="number" min={0} step="0.01"
                   value={price} onChange={(e) => setPrice(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="cpe-bin">Shelf</label>
            <input id="cpe-bin" value={bin}
                   placeholder="e.g. 52"
                   onChange={(e) => setBin(e.target.value)} />
          </div>
        </div>
      )}
      <div className="modal-actions">
        <button type="button" className="btn secondary" onClick={onClose}>
          Leave it
        </button>
        <button type="button" className="btn primary"
                disabled={!whole || busy} onClick={save}>
          {busy ? "Saving…" : "Save and carry on counting"}
        </button>
      </div>
      </div>
    </div>
  );
}
