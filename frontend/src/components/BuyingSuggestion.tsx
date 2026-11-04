/** What the forecast says is worth buying, before any of it is bought.
 *
 *  THIS SCREEN IS THE DIFFERENCE BETWEEN A FORECAST AND A REORDER LEVEL.
 *
 *  The sweep used to raise real purchase orders on one press and report a
 *  count. The buyer's first sight of what had been decided was a list of
 *  drafts already in the database, and the only way to disagree with a line
 *  was to go and cancel an order. So they took all of it or none of it, and
 *  none of it is what happens.
 *
 *  Every line here says why it is on the list, in the numbers it was decided
 *  from. A buyer who cannot see the reasoning cannot tell a good suggestion
 *  from an arithmetic error, and the first thing any buyer does with a
 *  suggested order is look for the line they think is wrong.
 *
 *  THE THREE THINGS IT COULD NOT DECIDE ARE SHOWN, NOT DROPPED. A line with
 *  no supplier on record, a count that has drifted below nothing, and a
 *  maximum level set below what a line actually sells are each a decision
 *  somebody has to make, and each is invisible everywhere else in the
 *  product. The last one in particular is the stale min-max table this whole
 *  sweep exists to replace: cut quietly, the shelf runs out and the forecast
 *  takes the blame.
 */
import { Fragment, useEffect, useState } from "react";
import { Info, Warning, X } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";

interface Line {
  product_id: number;
  product: string;
  quantity: number;
  unit_cost: number;
  line_total: number;
  on_hand: number;
  on_order: number;
  window_days: number;
  why: string;
}

interface SupplierBlock {
  supplier_id: number;
  supplier: string;
  lines: Line[];
  total: number;
}

export interface Suggestion {
  suppliers: SupplierBlock[];
  lines: number;
  worth: number;
  needs_a_supplier: { product_id: number; product: string; quantity: number; why: string }[];
  counts_below_nothing: { product_id: number; product: string; counted: number }[];
  held_back_by_a_maximum: {
    product_id: number; product: string; wanted: number; allowed: number;
    max_level: number; on_hand: number; on_order: number;
  }[];
  assumptions: {
    history_days: number;
    review_days: number;
    default_lead_days: number;
    seasonal_lines: number;
    seasonal_note: string;
  };
  message: string;
}

export default function BuyingSuggestion({ onClose, onRaised }: {
  onClose: () => void;
  /** Drafts exist now; the page behind this reloads. */
  onRaised: (said: string) => void;
}) {
  const [said, setSaid] = useState<Suggestion | null>(null);
  const [failed, setFailed] = useState("");
  /** Lines the buyer has dropped, by product. Everything starts taken: the
   *  proposal is the recommendation, and a screen that starts with nothing
   *  ticked is a screen that asks somebody to do the work twice. */
  const [dropped, setDropped] = useState<Set<number>>(new Set());
  /** Quantities the buyer has changed. A suggestion is a number to argue
   *  with, so it has to be editable here rather than after the order exists. */
  const [amended, setAmended] = useState<Record<number, number>>({});
  const [open, setOpen] = useState<number | null>(null);
  const toast = useToast();
  const run = useOptimistic();

  useEffect(() => {
    let live = true;
    api.get<Suggestion>("/api/orders/suggest")
      // EVERY LIST DEFAULTED, BECAUSE A MISSING ONE IS A WHITE SCREEN.
      //
      // An api deployed before one of these fields existed answers without
      // it, and `.length` on a field that is not there takes the whole page
      // down rather than hiding one panel. This caught me the first time I
      // opened this screen, against an api running code five minutes older
      // than the component.
      .then((d) => {
        if (!live) return;
        setSaid({
          ...d,
          suppliers: d.suppliers ?? [],
          needs_a_supplier: d.needs_a_supplier ?? [],
          counts_below_nothing: d.counts_below_nothing ?? [],
          held_back_by_a_maximum: d.held_back_by_a_maximum ?? [],
          assumptions: d.assumptions ?? {
            history_days: 90, review_days: 7, default_lead_days: 7,
            seasonal_lines: 0, seasonal_note: "",
          },
        });
      })
      .catch((e) => { if (live) setFailed(errorText(e)); });
    return () => { live = false; };
  }, []);

  const quantityOf = (line: Line) =>
    amended[line.product_id] ?? line.quantity;

  const taken = (block: SupplierBlock) =>
    block.lines.filter((l) => !dropped.has(l.product_id));

  const worth = (said?.suppliers ?? []).reduce(
    (sum, block) => sum + taken(block).reduce(
      (n, l) => n + l.unit_cost * quantityOf(l), 0), 0);
  const count = (said?.suppliers ?? []).reduce(
    (n, block) => n + taken(block).length, 0);

  function drop(product_id: number) {
    setDropped((was) => {
      const next = new Set(was);
      if (next.has(product_id)) next.delete(product_id);
      else next.add(product_id);
      return next;
    });
  }

  async function raise() {
    const lines = (said?.suppliers ?? []).flatMap((block) =>
      taken(block)
        .map((l) => ({
          product_id: l.product_id,
          supplier_id: block.supplier_id,
          quantity: quantityOf(l),
        }))
        .filter((l) => l.quantity > 0));
    if (!lines.length) {
      toast.error("Nothing is chosen, so there is nothing to raise.");
      return;
    }
    // No `setBusy` any more: the busy state existed to show something was
    // happening inside a dialog that stayed open, and the dialog no longer
    // does. Raising a dozen orders takes as long as it takes, behind the
    // list the orders will appear on.
    run({
      shut: onClose,
      work: async () => {
        const answer = await api.post<{ message: string }>(
          "/api/orders/suggest", { lines });
        onRaised(answer.message);
      },
    });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal buy-suggest" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="buy-head">
          <div>
            <h2>What is worth buying</h2>
            <p className="muted">
              Nothing has been ordered. Drop a line or change a quantity, then
              raise the drafts.
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}
                  aria-label="Close">
            <X size={16} weight="bold" />
          </button>
        </div>

        {failed && <div className="alert error">{failed}</div>}

        {!said && !failed && <p className="muted pad">Working it out…</p>}

        {said && (
          <>
            {/* What the forecast ran on, once, rather than on every line. */}
            <p className="alert info buy-note">
              <Info size={15} weight="fill" />
              <span>
                Usage over the last {said.assumptions.history_days} days, plus
                repeats already promised to named patients. Cover is wanted
                until the next delivery could arrive: each supplier's own lead
                time, plus {said.assumptions.review_days} days until somebody
                raises an order again. {said.assumptions.seasonal_note}
              </span>
            </p>

            {said.suppliers.length === 0 && (
              <p className="muted pad">{said.message}</p>
            )}

            {said.suppliers.map((block) => (
              <div key={block.supplier_id} className="buy-block">
                <div className="buy-block-head">
                  <b>{block.supplier || "Unnamed supplier"}</b>
                  <span className="muted">
                    {taken(block).length} of {block.lines.length} line(s)
                  </span>
                </div>
                <table className="dt buy-table">
                  <thead>
                    <tr>
                      <th>Medicine</th>
                      <th className="num">On hand</th>
                      <th className="num">On order</th>
                      <th className="num">Buy</th>
                      <th className="num">Cost</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {block.lines.map((line) => {
                      const out = dropped.has(line.product_id);
                      const qty = quantityOf(line);
                      return (
                        <Fragment key={line.product_id}>
                        <tr className={out ? "is-dropped" : undefined}>
                          <td>
                            <button type="button" className="linky"
                                    onClick={() => setOpen(
                                      open === line.product_id ? null : line.product_id)}>
                              {line.product}
                            </button>
                          </td>
                          <td className="num">{line.on_hand}</td>
                          <td className="num">{line.on_order || ""}</td>
                          <td className="num">
                            <input
                              className="buy-qty"
                              type="number"
                              min={0}
                              value={qty}
                              disabled={out}
                              onChange={(e) => setAmended((was) => ({
                                ...was,
                                [line.product_id]: Math.max(0, Number(e.target.value) || 0),
                              }))}
                            />
                          </td>
                          <td className="num">{money(line.unit_cost * qty)}</td>
                          <td className="actions">
                            <button type="button" className="ghost small"
                                    onClick={() => drop(line.product_id)}>
                              {out ? "Put back" : "Drop"}
                            </button>
                          </td>
                        </tr>
                        {/* ACROSS THE WHOLE TABLE, NOT INSIDE THE NAME CELL.
                            The argument for a line is a sentence of about
                            forty words. Put in the medicine column it came
                            out one or two words per line down a 160px
                            gutter, twenty lines tall, which is a sentence
                            nobody finishes reading. */}
                        {open === line.product_id && (
                          <tr className="buy-why-row">
                            <td colSpan={6}>
                              <p className="muted buy-why">{line.why}</p>
                            </td>
                          </tr>
                        )}
                        </Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ))}

            {/* The three decisions it could not make. */}
            {said.held_back_by_a_maximum.length > 0 && (
              <Aside
                tone="warn"
                title={`${said.held_back_by_a_maximum.length} line(s) a maximum level held back`}
                note="The maximum on these is below what they are forecast to sell. That is a level set once and not revisited; raise it, or the shelf runs out whatever this screen suggests."
              >
                {said.held_back_by_a_maximum.map((r) => (
                  <li key={r.product_id}>
                    {r.product} — forecast wants {r.wanted}, the maximum of{" "}
                    {r.max_level} allows {r.allowed}
                  </li>
                ))}
              </Aside>
            )}

            {said.needs_a_supplier.length > 0 && (
              <Aside
                tone="warn"
                title={`${said.needs_a_supplier.length} line(s) have nobody to buy them from`}
                note="Nothing is ordered for these. A line nobody has ever bought has no supplier to address an order to, and guessing produces a real order to a wholesaler who does not sell it."
              >
                {said.needs_a_supplier.map((r) => (
                  <li key={r.product_id}>{r.product} — {r.quantity} wanted</li>
                ))}
              </Aside>
            )}

            {said.counts_below_nothing.length > 0 && (
              <Aside
                tone="danger"
                title={`${said.counts_below_nothing.length} line(s) count below nothing`}
                note="A shelf cannot hold less than nothing. These are treated as empty so the error does not buy stock, and the count is what needs correcting."
              >
                {said.counts_below_nothing.map((r) => (
                  <li key={r.product_id}>{r.product} — the count reads {r.counted}</li>
                ))}
              </Aside>
            )}
          </>
        )}

        <div className="modal-actions buy-foot">
          <span className="muted">
            {count} line(s), {money(worth)}
          </span>
          <BusyButton className="btn primary" busyLabel="Raising them…"
                      disabled={!said || count === 0}
                      onClick={raise}>
            Raise {count} draft line(s)
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** One thing the sweep could not decide, with what to do about it. */
function Aside({ tone, title, note, children }: {
  tone: "warn" | "danger";
  title: string;
  note: string;
  children: React.ReactNode;
}) {
  return (
    <div className={`buy-aside is-${tone}`}>
      <b><Warning size={14} weight="fill" /> {title}</b>
      <p className="muted">{note}</p>
      <ul className="buy-aside-list">{children}</ul>
    </div>
  );
}
