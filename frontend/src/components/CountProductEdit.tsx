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
  { productId, name, takeId, counted, onClose, onSaved }: {
    productId: number; name: string;
    /** The open count, so a price can ride its commit. */
    takeId: number;
    /** Whether this line has been counted yet, which decides where a price
     *  change goes: onto the count, or straight onto the product. */
    counted: boolean;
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

  /* THE PRICES RIDE THE COUNT; THE SHELF DOES NOT.
   *
   * A price that moved in the middle of a count nobody had signed off would
   * be a till charging one figure while the sheet in somebody's hand says
   * another - so a proposed cost or price is recorded against the count's
   * line and applied when the count is committed, beside the stock it was
   * found with.
   *
   * A SHELF LOCATION IS NOT MONEY. Nothing is charged from it, nobody signs
   * it off, and the entire use of writing it down is that the NEXT person
   * walking the shelf can find the thing. Holding it until the count closes
   * would help nobody and would lose it if the count were abandoned.
   *
   * On a line nobody has counted yet there is no line to hang a proposal
   * on, so the prices go straight to the product as they always did - which
   * is also what Inventory does, and is said on the dialog rather than left
   * to be discovered. */
  async function save() {
    if (!whole) return;
    setBusy(true);
    try {
      const movedBin = bin.trim() !== ((whole.bin_location as string) || "");
      if (movedBin) {
        await api.put(`/api/stock/products/${productId}`,
                      { ...whole, bin_location: bin.trim() });
      }
      const wantsCost = cost.trim() !== ""
        && Number(cost) !== Number(whole.cost_price ?? 0);
      const wantsPrice = price.trim() !== ""
        && Number(price) !== Number(whole.unit_price ?? 0);
      if (wantsCost || wantsPrice) {
        if (counted) {
          const said = await api.post<{ says: string }>(
            `/api/stock-takes/${takeId}/price`, {
              product_id: productId,
              cost_price: wantsCost ? Number(cost) : null,
              unit_price: wantsPrice ? Number(price) : null,
            });
          toast.ok(said.says);
        } else {
          await api.put(`/api/stock/products/${productId}`, {
            ...whole,
            bin_location: bin.trim(),
            cost_price: wantsCost ? Number(cost) : whole.cost_price,
            unit_price: wantsPrice ? Number(price) : whole.unit_price,
          });
          toast.ok(`${name} updated.`);
        }
      } else if (movedBin) {
        toast.ok(`${name} is on shelf ${bin.trim() || "nowhere recorded"}.`);
      }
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
      {/* SAID BEFORE IT IS DONE, not discovered at the next sale. */}
      {whole && (
        <p className="muted small cpe-when">
          {counted
            ? "The cost and price are applied when this count is committed, "
              + "beside the stock they were found with. The shelf is saved "
              + "at once."
            : "This line has not been counted yet, so the cost and price are "
              + "saved at once, the same as Inventory. Count it first to "
              + "have them ride the count instead."}
        </p>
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
