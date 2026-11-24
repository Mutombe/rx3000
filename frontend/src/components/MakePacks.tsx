/** Breaking a drum of a thousand into packs somebody can buy.
 *
 *  WHAT THIS IS FOR
 *
 *      "most of the medicine that is done for Free Type labels is the medicine
 *      that comes prepacked from the manufacturer eg. paracetamol comes in
 *      packs of 1000 tins... the system should be able in the inventory to
 *      calculate how many packs we can make out of the pack size we have given
 *      it... and be able to make those packs and be able to print a label"
 *
 *  Until this existed, a counter counted twenty paracetamol into a bag, typed
 *  a sticker by hand, and the drum stayed at a thousand on the shelf figure
 *  until a stocktake found it short. Nothing recorded that the medicine had
 *  moved, so the shortfall read as shrinkage.
 *
 *  ONE QUESTION, AND THE REST IS ARITHMETIC. The pharmacy knows how big a pack
 *  they want. How many of those the shelf will make, what is left in the
 *  bottom of the tin, what the pack cost, which batch it came out of and what
 *  goes on the sticker all follow from that one number and from stock the
 *  system already holds - so they are worked out and shown rather than asked
 *  for. See `least-ui-most-abstraction`.
 *
 *  THE PLAN IS READ-ONLY AND IS ASKED AGAIN ON EVERY CHANGE. Nothing is
 *  committed until the button: somebody can try twenty, then thirty, then
 *  twenty-eight, and see what each leaves over before choosing.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Package, Printer, Warning } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import BusyButton from "./BusyButton";
import ModalClose from "./ModalClose";
import { useToast } from "./Toast";
import * as labelRun from "../labelRun";
import type { Label, Product } from "../types";

interface PackLine {
  id: number;
  name: string;
  strength: string;
  pack_size: string;
  units_per_pack: number;
  quantity_on_hand: number;
  unit_price: number;
}

interface Plan {
  product: PackLine;
  pack_size: number;
  on_hand: number;
  packs: number;
  left_over: number;
  cost_per_pack: number;
  price_per_pack: number;
  batches: { id: number; batch_number: string; expiry_date: string | null;
             quantity_remaining: number }[];
  suggestions: PackLine[];
  says: string;
}

export default function MakePacks({ product, onClose, onMade }: {
  product: Product;
  onClose: () => void;
  /** The drum's new figure, so the page behind can move without reloading. */
  onMade: (leftOnHand: number) => void;
}) {
  const toast = useToast();
  const [size, setSize] = useState("");
  const [packs, setPacks] = useState("");
  /** Which existing line the packs go on to, or 0 for a new one. */
  const [onto, setOnto] = useState(0);
  const [newName, setNewName] = useState("");
  const [directions, setDirections] = useState("As directed");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [failed, setFailed] = useState("");
  /** Printing is offered again after the packs are made, from here, so a
   *  jammed roll does not mean counting them out a second time. */
  const [made, setMade] = useState<{ label: Label; packs: number } | null>(null);

  const asked = useRef(0);
  const ask = useCallback((howBig: number) => {
    const mine = ++asked.current;
    api.get<Plan>(`/api/repack/plan?product_id=${product.id}`
                  + `&pack_size=${howBig}`)
      .then((got) => {
        if (mine !== asked.current) return;   // an older answer, overtaken
        setPlan(got);
        setFailed("");
        /* THE WHOLE SHELF, BY DEFAULT. A pharmacy breaking a drum open is
           normally emptying it - that is why it was bought in a drum - and
           somebody who wants fewer types a smaller number over the top. */
        setPacks(got.packs > 0 ? String(got.packs) : "");
      })
      .catch((e) => {
        if (mine !== asked.current) return;
        setFailed(errorText(e, "The shelf could not be read just now, so how "
                             + "many packs this makes is not known."));
      });
  }, [product.id]);

  useEffect(() => {
    const howBig = parseInt(size, 10);
    if (!Number.isFinite(howBig) || howBig < 1) { setPlan(null); return; }
    /* A SHORT WAIT, because this runs on a number somebody is still typing:
       "20" passes through "2", and asking for packs of two is an answer
       nobody wanted and a round trip nobody needed. */
    const timer = window.setTimeout(() => ask(howBig), 250);
    return () => window.clearTimeout(timer);
  }, [size, ask]);

  const howBig = parseInt(size, 10) || 0;
  const making = parseInt(packs, 10) || 0;
  const most = plan?.packs ?? 0;
  const tooMany = making > most;
  const ready = howBig >= 1 && making >= 1 && !tooMany;

  async function print(label: Label, copies: number) {
    try {
      /* NOT RECORDED AS A REPRINT. The reprint trail is per script, and this
         sticker belongs to no script - the repack row is its record. */
      const sent = await labelRun.sendLabels(0, { labels: [label], copies,
                                                  record: false });
      if (sent.how === "none") toast.warn(sent.said || labelRun.NO_PRINTER);
      else if (sent.trouble) toast.warn(sent.trouble);
      else toast.ok(sent.said);
    } catch (e) {
      toast.error(errorText(e, "That label could not be printed."));
    }
  }

  async function make() {
    try {
      const done = await api.post<{
        label: Label; says: string; from_on_hand: number; made_line: boolean;
      }>("/api/repack", {
        from_product_id: product.id,
        pack_size: howBig,
        packs: making,
        to_product_id: onto || null,
        new_name: onto ? "" : newName,
        directions,
      });
      toast.ok(done.says);
      onMade(done.from_on_hand);
      setMade({ label: done.label, packs: making });
      /* ONE STICKER PER PACK, straight away. Counting them out and then
         having to ask for the labels is the step somebody forgets, and a
         pack on a shelf with no sticker is a pack with no expiry on it. */
      await print(done.label, making);
    } catch (e) {
      toast.error(errorText(e, "Those packs could not be made."));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label={`Make packs out of ${product.name}`}
         onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal mp-modal">
        <ModalClose onClose={onClose} />
        <h3><Package size={18} weight="bold" /> Make packs</h3>
        <p className="muted">
          Count {product.name} out of its own pack and on to a line of its
          own. The stock moves across; nothing is created and nothing is lost.
        </p>

        {made ? (
          /* AFTER THE EVENT, THE ONLY THING LEFT IS THE ROLL. The packs are
             made and the shelf has moved; offering the form again here is
             offering to make them twice. */
          <>
            <p className="mp-done">
              {made.packs} pack{made.packs === 1 ? "" : "s"} made.
            </p>
            <div className="modal-actions">
              <button type="button" className="btn secondary"
                      onClick={() => void print(made.label, made.packs)}>
                <Printer size={14} weight="bold" /> Print the labels again
              </button>
              <button type="button" className="btn primary" onClick={onClose}>
                Done
              </button>
            </div>
          </>
        ) : (<>
          <label className="field">
            <span>How many go in a pack</span>
            <input id="mp-size" type="number" min={1} inputMode="numeric"
                   value={size} autoFocus
                   placeholder="20"
                   onChange={(e) => setSize(e.target.value)} />
          </label>

          {/* WHAT THE SHELF MAKES, IN WORDS. The figure on its own invites
              the arithmetic to be checked by hand, which is the work this
              is here to remove. */}
          {failed && <p className="mp-warn"><Warning size={14} /> {failed}</p>}
          {plan && !failed && (
            <p className="mp-sum">{plan.says}</p>
          )}

          {plan && plan.packs > 0 && !failed && (<>
            <label className="field">
              <span>How many packs to make</span>
              <input id="mp-packs" type="number" min={1} max={plan.packs}
                     inputMode="numeric" value={packs}
                     onChange={(e) => setPacks(e.target.value)} />
            </label>
            {tooMany && (
              <p className="mp-warn">
                <Warning size={14} /> There is only enough on the shelf for
                {" "}{plan.packs}.
              </p>
            )}

            <div className="field">
              <span>The line these packs go on to</span>
              {/* THE PHARMACY'S OWN NAME FOR IT, where they already have
                  one. Two lines for one pack of twenty is how a catalogue
                  rots, and only this pharmacy knows which of their lines
                  this is. */}
              {plan.suggestions.map((s) => (
                <button type="button" key={s.id}
                        className={`product-pick${onto === s.id ? " is-current" : ""}`}
                        onClick={() => setOnto(s.id)}>
                  <b>{s.name}</b>
                  <span className="muted small">
                    {" "}· {s.units_per_pack} per pack ·{" "}
                    {s.quantity_on_hand} on hand · {money(s.unit_price)}
                  </span>
                </button>
              ))}
              <button type="button"
                      className={`product-pick${onto === 0 ? " is-current" : ""}`}
                      onClick={() => setOnto(0)}>
                <b>A new line</b>
                <span className="muted small"> · named below</span>
              </button>
            </div>

            {onto === 0 && (
              <label className="field">
                <span>What to call it</span>
                <input id="mp-name" value={newName}
                       placeholder={`${product.name} ${plan.pack_size}S`}
                       onChange={(e) => setNewName(e.target.value)} />
                {/* SAID BEFORE IT HAPPENS. A line created by accident is a
                    line somebody has to find and retire. */}
                <span className="muted small">
                  It carries this medicine's schedule, ingredient and
                  manufacturer, priced at {money(plan.price_per_pack)} a pack
                  to start with. Left empty it is called
                  {" "}{product.name} {plan.pack_size}S.
                </span>
              </label>
            )}

            <label className="field">
              <span>What goes on the sticker</span>
              <input id="mp-dir" value={directions}
                     onChange={(e) => setDirections(e.target.value)} />
              {/* No patient and no script number on this label: these packs
                  go over the counter. Everything else a dispensing label
                  carries - the medicine, the quantity, the batch, the
                  expiry, the pharmacy - is on it. */}
              <span className="muted small">
                The label carries the medicine, the quantity, the batch, the
                expiry and this pharmacy's details. No patient name: these go
                over the counter.
              </span>
            </label>

            {plan.batches.length > 0 && (
              <p className="muted small">
                Drawn soonest-to-expire first, starting with batch{" "}
                {plan.batches[0].batch_number || "not numbered"}
                {plan.batches[0].expiry_date
                  ? `, expiring ${new Date(plan.batches[0].expiry_date)
                      .toLocaleDateString("en-GB")}`
                  : ", with no expiry on file"}
                . That is what goes on the sticker.
              </p>
            )}
          </>)}

          <div className="modal-actions">
            <button type="button" className="btn secondary" onClick={onClose}>
              Cancel
            </button>
            <BusyButton className="btn primary" disabled={!ready}
                        icon={Package} onClick={make}
                        busyLabel="Counting them out"
                        title={ready
                          ? `Take ${making * howBig} off ${product.name}`
                          : "Say how big a pack and how many to make"}>
              Make {making > 0 ? making : ""} pack{making === 1 ? "" : "s"}
            </BusyButton>
          </div>
        </>)}
      </div>
    </div>
  );
}
