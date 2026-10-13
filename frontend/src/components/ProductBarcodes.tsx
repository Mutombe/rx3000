/** Every code that finds this product.
 *
 *  One medicine answers to several barcodes and always has: the box, the
 *  outer, the same drug from a second importer, and whatever the wholesaler
 *  printed on the shipper. The till learns them as they are scanned — that
 *  part worked, but nothing could ever show which codes a product had
 *  acquired, or take one off.
 *
 *  Taking one off is the point. A code learned against the wrong product is
 *  silent and permanent: every future scan of that box rings up the wrong
 *  medicine, and the only sign is a stock count that will not reconcile
 *  months later. It is the sort of mistake that takes two seconds to make at
 *  a busy counter and, until now, could not be undone at all.
 *
 *  The removal is optimistic — the row goes the instant it is pressed, and
 *  comes back if the server refuses. A barcode list is short and the person
 *  looking at it is usually holding the box.
 */
import { useCallback } from "react";
import { Barcode, Trash } from "@phosphor-icons/react";
import { api, fmtDate } from "../api";
import BusyButton from "./BusyButton";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import Th from "./Th";
import { Figure } from "./Skeleton";

interface Code {
  id: number; code: string; pack_size: number | null;
  label: string; source: string;
  /** This row is the code the product is also wearing as its main barcode,
   *  lent to it when it had none. Removing the row takes that with it. */
  is_primary: boolean;
  times_seen: number;
  last_seen: string | null;
}

/** Where a code came from, in words. "epos" tells nobody anything. */
const SOURCE: Record<string, string> = {
  epos: "learned at the till",
  learned: "taught when a scan missed",
  manual: "entered by hand",
  import: "from a price file",
  receive: "scanned on a delivery",
};

export default function ProductBarcodes({ productId, onChanged }: {
  productId: number;
  /** Called when removing a code also took the product's main barcode with
   *  it. The field is printed by the page above this card, and a screen that
   *  still shows a barcode the product no longer has is the same lie this
   *  whole change was about, one level up. */
  onChanged?: () => void;
}) {
  const list = useOptimisticList<Code>({
    load: useCallback(async () => {
      const d = await api.get<{ primary: string; codes: Code[] }>(
        `/api/scan/codes/${productId}`);
      return d.codes ?? [];
    }, [productId]),
    key: (c) => c.id,
  });

  /* THE HEADING IS NOT A LOADING STATE.
     This returned null until the codes arrived, so the card appeared out of
     nowhere and pushed everything below it down. Its heading is written here
     and is the same on every visit; only the codes are fetched. The sentence
     beside it DOES wait, because "none yet" is a claim about the answer and
     saying it before the answer is in is how a till gets taught a code it
     already knows. */
  const counting = list.loading && list.items.length === 0;

  return (
    <div className="card">
      <div className="card-head">
        <h3><Barcode size={16} /> Codes that find this</h3>
        <span className="muted small">
          {counting
            ? <Figure ready={false} w="18ch">{null}</Figure>
            : list.items.length === 0
              ? "None yet. The till learns them as they are scanned"
              : `${list.items.length} scanned or entered`}
        </span>
      </div>

      {list.items.length === 0 ? (
        <div className="empty">
          <b>No extra barcodes</b>
          <p>
            When somebody scans a box this system does not recognise and points
            it at this product, the code is remembered here.
          </p>
        </div>
      ) : (
        <table className="dt">
          <thead>
            <tr>
              <Th>Code</Th><Th>Pack</Th><Th>Label</Th>
              <Th className="pb-source">Where it came from</Th>
              <Th className="pb-read">How often it is read</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {list.items.map((c) => (
              <tr key={c.id} className={rowClass(list.stateOf(c))}>
                <td className="mono"><b>{c.code}</b></td>
                <td>{c.pack_size || <span className="muted">None</span>}</td>
                <td>{c.label || <span className="muted">None</span>}</td>
                <td className="muted small">
                  {SOURCE[c.source] ?? c.source}
                  {/* THE ONE FACT THAT DECIDES WHETHER THIS ROW IS A MISTAKE.
                      A code taught against the wrong product is read once, by
                      whoever taught it, and never again; the pack's real code
                      is read every week. Nobody can tell those apart by
                      looking at thirteen digits. */}
                  {/* `cell-note`, not a badge. A `.badge.muted` inside a cell
                      is flattened onto the line above it by the house rule, so
                      it read "taught when a scan missedalso its main
                      barcode" — two facts with nothing between them. */}
                  {c.is_primary && (
                    <div className="cell-note">also its main barcode</div>
                  )}
                </td>
                <td className="small">
                  {c.times_seen === 0
                    ? <span className="muted">Never read yet</span>
                    : <>
                        {c.times_seen.toLocaleString()}
                        {c.times_seen === 1 ? " time" : " times"}
                        {c.last_seen && (
                          <div className="muted">last {fmtDate(c.last_seen)}</div>
                        )}
                      </>}
                </td>
                <td className="actions">
                  <BusyButton
                    className="btn small ghost"
                    title={c.is_primary
                      ? "This code will no longer find this product, and it "
                        + "comes off as the main barcode too"
                      : "This code will no longer find this product"}
                    onClick={() => list.remove(
                      c.id,
                      async () => {
                        const r = await api.delete<{ released_primary?: boolean }>(
                          `/api/scan/codes/${c.id}`);
                        if (r?.released_primary) onChanged?.();
                        return r;
                      },
                      c.is_primary
                        ? `${c.code} will no longer find this product, and it is `
                          + "off as the main barcode too."
                        : `${c.code} will no longer find this product.`,
                    )}
                  >
                    <Trash size={13} />
                  </BusyButton>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
