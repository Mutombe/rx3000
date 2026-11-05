/** What is already in the catalogue under the name being typed.
 *
 *  WHY
 *
 *  A catalogue of sixteen thousand lines gets a seventeen-thousandth that is
 *  the same thing again — "Panado", "Panado 500mg", "PANADO Tabs" — because
 *  the only way to find out was to go and look first, and nobody goes and
 *  looks first. The duplicate is not noticed on the day. It is noticed at a
 *  stocktake, where one line has the stock and the other has the sales, or at
 *  a reorder, where the shop buys something it already has.
 *
 *  The fix is not a validation rule. A rule that refuses a name blocks the
 *  genuine second strength and teaches people to add a character to get past
 *  it, and then the catalogue has "Panado " as well. The fix is to put the
 *  answer where the question is being asked: as the name is typed, show what
 *  the catalogue already holds under it.
 *
 *  SO IT INFORMS AND NEVER BLOCKS.
 *
 *  Three outcomes and the operator chooses between them. It really is the
 *  same line, so open that one instead. It really is a new strength of
 *  something that exists, so carry on. Or it was a mistake to start, so stop.
 *  Nothing here decides for them, because only they know which it is.
 *
 *  AN EXACT MATCH IS SAID DIFFERENTLY. "Panado" when "Panado" exists is
 *  almost certainly the same line; "Pana" while typing "Panadol" is not. The
 *  first is stated as a fact, the second as a list to glance at.
 */
import { ArrowSquareOut, Warning } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { api } from "../api";
import { Product } from "../types";

/** Before this many characters, every name matches half the catalogue. */
const ENOUGH = 3;

/** Loose enough that spacing, case and punctuation do not hide a duplicate -
 *  which is exactly how most of them get in. */
function flatten(name: string): string {
  return (name || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
}

export default function AlreadyInTheCatalogue({
  name, editingId, onOpen,
}: {
  /** What is in the name box right now. */
  name: string;
  /** The line being edited, if any.
   *
   *  Editing Panado and being told Panado already exists is both true and
   *  useless, so an edit is left alone unless the name has been changed into
   *  somebody else's. */
  editingId?: number | null;
  /** Open an existing line instead of adding a new one. Left out and the
   *  rows are shown without the offer, which is right where the caller has
   *  nowhere to send them. */
  onOpen?: (p: Product) => void;
}) {
  const [hits, setHits] = useState<Product[]>([]);
  const [looked, setLooked] = useState(false);

  useEffect(() => {
    const term = name.trim();
    if (term.length < ENOUGH) { setHits([]); setLooked(false); return; }
    let live = true;
    // Longer than a search box's debounce on purpose. This fires while
    // somebody is typing a name they are part way through, and a request per
    // keystroke is a lot of traffic for an answer that is wrong until they
    // stop.
    const t = window.setTimeout(() => {
      api.get<Product[]>(`/api/products?q=${encodeURIComponent(term)}&limit=6`)
        .then((rows) => {
          if (!live) return;
          setHits((rows ?? []).filter((p) => p.id !== editingId));
          setLooked(true);
        })
        .catch(() => { if (live) { setHits([]); setLooked(false); } });
    }, 400);
    return () => { live = false; window.clearTimeout(t); };
  }, [name, editingId]);

  if (!looked || hits.length === 0) return null;

  const flat = flatten(name);
  const same = hits.find((p) => flatten(p.name) === flat);
  const others = hits.filter((p) => p.id !== same?.id).slice(0, 4);
  /** Four rows is as much as belongs under a field somebody is typing in. */
  const shown = hits.slice(0, 4);

  const describe = (p: Product) => {
    const bits = [p.strength, p.dosage_form, p.pack_size].filter(Boolean);
    // Never a dash where a line simply has none of these recorded.
    return bits.length ? bits.join(" · ") : "no strength or pack size recorded";
  };

  return (
    <div className={`dupe${same ? " dupe-exact" : ""}`}>
      {same ? (
        <>
          <p className="dupe-lead">
            <Warning size={14} weight="fill" />
            <span><b>{same.name}</b> is already in the catalogue.</span>
          </p>
          <Row p={same} onOpen={onOpen} describe={describe} />
          {others.length > 0 && (
            <p className="dupe-also">
              Also close: {others.map((p) => p.name).join(", ")}
            </p>
          )}
        </>
      ) : (
        <>
          {/* The number has to be the number of rows BELOW it. Saying "6
              lines" over a list of four is the sort of small lie that makes
              somebody stop trusting the rest of the panel. */}
          <p className="dupe-lead">
            <span>
              {shown.length === 1
                ? "One line already reads like this:"
                : `${shown.length} lines already read like this:`}
            </span>
          </p>
          {shown.map((p) => (
            <Row key={p.id} p={p} onOpen={onOpen} describe={describe} />
          ))}
          {hits.length > shown.length && (
            <p className="dupe-also">
              and {hits.length - shown.length} more — search the catalogue to
              see them all.
            </p>
          )}
        </>
      )}
      <p data-said className="dupe-foot">
        A different strength or pack size is a separate line — carry on. The
        same thing twice is what splits a stocktake.
      </p>
    </div>
  );
}

function Row({ p, onOpen, describe }: {
  p: Product;
  onOpen?: (p: Product) => void;
  describe: (p: Product) => string;
}) {
  return (
    <div className="dupe-row">
      <span className="dupe-what">
        <b>{p.name}</b>
        <span className="muted">{describe(p)}</span>
      </span>
      <span className="dupe-held">
        {/* The stock figure, because "we already have 40 of these" is often
            the whole answer to whether this is a duplicate. */}
        {p.quantity_on_hand ?? 0} in stock
      </span>
      {onOpen && (
        <button type="button" className="linkish" onClick={() => onOpen(p)}>
          <ArrowSquareOut size={13} weight="bold" /> Open this one
        </button>
      )}
    </div>
  );
}
