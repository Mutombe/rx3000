/** A pack the catalogue does not recognise, taught to it at the counter.
 *
 *  Only 4,883 of CareXpress's 16,407 lines carry a barcode, because that is all
 *  their old system had. So a dispenser scanning a real pack is told "nothing is
 *  stocked under that code" several times an hour — true, useless, and the end
 *  of the road.
 *
 *  A miss is the start of a piece of work, not the end of one. They are holding
 *  the pack and they know what it is: they pick the medicine, the code is
 *  attached to it, and the next person to scan that pack is answered. A pharmacy
 *  teaches its own catalogue in about a week of ordinary work, with nobody
 *  sitting down to do data entry.
 *
 *  The till has done this since the scan path was written. This is the same
 *  thing on the screen where packs are actually handled.
 *
 *  AND THE OTHER ANSWER, WHICH IS THAT IT IS NOT IN THERE AT ALL.
 *
 *  Linking assumes the medicine is in the catalogue and only the code is
 *  missing, which is the common case on a catalogue of sixteen thousand
 *  lines. It is not the only case. A line nobody has ever bought before, a
 *  new strength, a first delivery from a new wholesaler: the honest answer is
 *  "none of these, it is new", and without it the operator is sent to find a
 *  New product button and type a barcode they are holding a machine for.
 *
 *  So `onNew` is the second door, and a screen that cannot create a product
 *  simply does not pass it. The till does not: a cashier mid-sale is not the
 *  person who decides what the pharmacy stocks, and a catalogue line invented
 *  to get a customer served is one nobody prices or reorders.
 */
import { useEffect, useRef, useState } from "react";
import { Barcode, Check, MagnifyingGlass, Plus, Warning, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate } from "../api";
import { useScheduleCodes } from "../schedules";
import ModalClose from "./ModalClose";
import useOptimistic from "../hooks/useOptimistic";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";
import { Product } from "../types";
import InfoHint from "./InfoHint";

export default function AttachBarcode({
  code, route, scope = "dispensing", carried, onClose, onAttached, onNew,
}: {
  /** What was scanned and not recognised. */
  code: string;
  /** Which medicines this screen may offer, so a scan cannot go round the tab. */
  route?: string;
  /** Which catalogue to search.
   *
   *  The dispensary asks its own endpoint, which answers with what may be
   *  dispensed on the route in hand and nothing else. Inventory has to ask
   *  the whole catalogue: the pack being scanned there is as likely to be
   *  nappies as amoxicillin, and a search that quietly leaves out everything
   *  that is not a medicine makes a stockroom look empty. */
  scope?: "dispensing" | "catalogue";
  /** What the code itself carried besides the article number.
   *
   *  A GS1 DataMatrix on a secondary pack holds the batch and the expiry, and
   *  the scan already read them. Shown because it is the proof that the
   *  machine read the pack rather than a number, and passed on to whatever
   *  this leads to so nobody retypes what is already known. */
  carried?: { batch?: string; expiry?: string | null };
  onClose: () => void;
  /** The product the code now belongs to, ready to go on the script. */
  onAttached: (product: Product) => void;
  /** Offered only where this screen can actually create a catalogue line.
   *  Left out and the second door is not drawn at all, rather than drawn and
   *  refused, which is the version that wastes somebody's time. */
  onNew?: () => void;
}) {
  const toast = useToast();
  const run = useOptimistic();
  /* The code this country writes, not the ordinal the database stores.
     A picker that says which schedule is about to be attached has to
     say the one printed on the box. */
  const sched = useScheduleCodes();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Product[]>([]);
  const [picked, setPicked] = useState<Product | null>(null);
  const first = useRef<HTMLInputElement | null>(null);

  useEffect(() => { window.setTimeout(() => first.current?.focus(), 60); }, []);

  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) { setHits([]); return; }
    let live = true;
    const t = window.setTimeout(() => {
      api.get<Product[]>(scope === "catalogue"
        ? `/api/products?q=${encodeURIComponent(term)}&limit=8`
        : `/api/dispensing/products?${route ? `route=${route}&` : ""}`
          + `q=${encodeURIComponent(term)}&limit=8`)
        .then((r) => { if (live) setHits(r); })
        .catch(() => { if (live) setHits([]); });
    }, 180);
    return () => { live = false; window.clearTimeout(t); };
  }, [query, route, scope]);

  function attach() {
    if (!picked) return;
    const product = picked;
    // SHUT ON THE PRESS. A counter has a box in one hand and a queue in the
    // other; the decision was made when they chose the product, and what they
    // want next is the scanner back, not a dialog waiting on a shop link.
    run({
      shut: onClose,
      work: async () => {
        const said = await api.post<{ message?: string }>("/api/scan/link", {
          code, product_id: product.id,
        });
        toast.ok(said?.message || `${product.name} now answers to that code.`);
        onAttached(product);
      },
      // Deliberately no fallback: already another product's code is the
      // server's own sentence and is worth reading as written.
    });
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="attach-title" onClick={onClose}>
      <div className="modal attach-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        {/* THE CODE IS THE SUBJECT, so it is the thing you see first.
            It used to be a span inside the third line of a paragraph, which
            is where you put a detail, not where you put the one fact the
            whole dialog is about. */}
        <div className="attach-head">
          <span className="attach-chip"><Barcode size={15} weight="bold" /></span>
          <div>
            <h2 id="attach-title">
              {scope === "catalogue"
                ? "Which product is this?"
                : "Which medicine is this?"}
              <InfoHint>
                Not in the catalogue under that code yet. Find it below and
                the code is kept.
              </InfoHint>
            </h2>
            {/* And not "medicine" on the stock screen, where the pack being
                scanned is as likely to be nappies. */}
            <p className="attach-code mono">{code}</p>
          </div>
        </div>


        {(carried?.batch || carried?.expiry) && (
          /* Not decoration. It tells the operator the scan worked and only
             the catalogue is behind, and it is the two fields the first
             goods receipt against this line would otherwise be typed by
             hand at the end of a delivery. */
          <p className="attach-carried">
            Also read off the pack:
            {carried.batch ? <> batch <b className="mono">{carried.batch}</b></> : null}
            {carried.batch && carried.expiry ? "," : null}
            {carried.expiry ? <> expiry <b>{fmtDate(carried.expiry)}</b></> : null}
          </p>
        )}

        <div className="attach-find">
          <MagnifyingGlass size={15} />
          <input id="attach-find" ref={first} value={query}
                 aria-label="Search for the product on the pack"
                 placeholder={scope === "catalogue"
                   ? "Type the product name"
                   : "Type the medicine name"}
                 onChange={(e) => { setQuery(e.target.value); setPicked(null); }} />
        </div>

        {picked ? (
          <div className="attach-picked">
            <Check size={16} weight="bold" />
            <span>
              <b>{picked.name}</b>{picked.strength ? ` ${picked.strength}` : ""}
            </span>
            <button type="button" className="linkish" onClick={() => setPicked(null)}>
              Change
            </button>
          </div>
        ) : (
          <div className="attach-hits">
            {hits.map((p) => (
              <button key={p.id} type="button" className="product-pick"
                      onClick={() => setPicked(p)}>
                <span><b>{p.name}</b>{p.strength ? ` ${p.strength}` : ""}</span>
                <span className="muted">
                  {p.here ?? p.quantity_on_hand ?? 0} in stock
                  {p.schedule ? ` · ${sched(p.schedule)}` : ""}
                </span>
              </button>
            ))}
            {query.trim().length >= 2 && hits.length === 0 && (
              <p className="attach-none">
                {scope === "catalogue"
                  ? "Nothing matches that name."
                  : "Nothing matches on this tab. It may belong to another "
                    + "route."}
              </p>
            )}
            {/* The second door, and quiet. It used to be a full-width block
                with a bold heading sitting above the actions, where it drew
                more eye than the button somebody is actually here to press -
                and "it is new" is the rarer answer on a catalogue of sixteen
                thousand lines. */}
            {onNew && (
              <button type="button" className="attach-new" onClick={onNew}>
                <Plus size={13} weight="bold" /> Not here — add it as new
              </button>
            )}
          </div>
        )}

        {/* Shown only once something is picked, which is the moment it is
            about: the caution is against keeping the code on the wrong line,
            and before anything is chosen there is no wrong line to warn
            about. A warning that is always on screen is one nobody reads. */}
        {picked && (
          <p className="attach-warn">
            <Warning size={13} weight="fill" />
            <span>
              Scan the pack in your hand, not one off the shelf — this code
              is kept against {picked.name} for everybody.
            </span>
          </p>
        )}

        <div className="modal-actions">
          <BusyButton className="btn primary" busyLabel="Saving…"
                      disabled={!picked} onClick={attach}>
            <Check size={14} weight="bold" />{" "}
            {picked ? `Add code to ${shortName(picked.name)}` : "Add this code"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** A name short enough to sit inside a button without wrapping it to two
 *  lines. The button says what it will do to WHICH line, which is the thing
 *  worth confirming, and a forty-character medicine name defeats that by
 *  making the button unreadable. */
function shortName(name: string): string {
  const clean = (name || "").trim();
  return clean.length > 22 ? clean.slice(0, 21).trimEnd() + "…" : clean;
}
