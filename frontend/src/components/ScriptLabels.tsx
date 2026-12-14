/** The script's labels, one card each, editable and printable on their own.
 *
 *  WHY THIS SITS INSIDE THE ALTER DIALOG.
 *
 *  Correcting a script and correcting what goes on the box are the same
 *  errand. A dosage typed wrong is noticed when somebody reads the sticker,
 *  and until now the only way to put it right was to alter the line, close
 *  the dialog, find the script again and reprint the whole set - which prints
 *  five stickers to fix one.
 *
 *  THE PREVIEW IS THE REAL STICKER, NOT A DRAWING OF ONE.
 *
 *  `labelPreviewDoc` is the same renderer the printed label comes out of, so
 *  what is on screen is what the roll produces, down to the millimetre. The
 *  first version of `LabelSheet` drew its own stickers and the comment it
 *  left behind is the reason this one does not: two label designs drift apart
 *  at the first change, and the one that drifts is always the one nobody
 *  prints from.
 *
 *  So editing here edits the LABEL OBJECT and the renderer redraws it. There
 *  is no second layout, no second set of fields, and no way for the preview
 *  and the print to disagree - `sendLabels` is handed the very object the
 *  preview was drawn from.
 *
 *  WHAT IS EDITABLE, AND WHY NOT EVERYTHING.
 *
 *  The directions, the warnings and the quantity. Those are the label's own
 *  text: a pharmacist rewords "1 tds" to "ONE TABLET THREE TIMES A DAY AFTER
 *  FOOD" without anything about the script changing. The patient, the
 *  medicine, the schedule and the dispenser are facts of the record, and a
 *  label that can disagree with the record is a label that can be made to say
 *  anything. Those are shown on the sticker and are not typed over here; the
 *  Lines tab beside this one is where the record is corrected.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { api, errorText } from "../api";
import { labelPreviewDoc, refusedSummary, splitPrintable } from "../print";
import * as labelRun from "../labelRun";
import type { Label } from "../types";
import { useToast } from "./Toast";
import { Printer } from "@phosphor-icons/react";

/** Everything typed on this screen, kept beside the label it belongs to.
 *
 *  Keyed by the label's position rather than by a line id, because a label
 *  object carries `item_number` and not the id of the line it came from, and
 *  inventing a key from the medicine's name would collapse two stickers for
 *  the same medicine in different strengths onto one edit. */
type Edits = Record<number, Partial<Label>>;

export default function ScriptLabels({
  rxId, saleId = null, dispensingId = null,
}: {
  rxId: number;
  saleId?: number | null;
  dispensingId?: number | null;
}) {
  const toast = useToast();
  const bag = labelRun.scope({ saleId, dispensingId });
  const [labels, setLabels] = useState<Label[] | null>(null);
  const [failed, setFailed] = useState("");
  const [edits, setEdits] = useState<Edits>({});
  const [copies, setCopies] = useState(1);
  /** Which single card is printing, or "all", or nothing. One flag rather
   *  than a boolean per card: two labels cannot be sent at once anyway, and a
   *  shared flag is what stops a second press queueing a duplicate sticker. */
  const [sending, setSending] = useState<number | "all" | null>(null);
  const asked = useRef(false);

  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    api.get<Label[]>(`/api/prescriptions/${rxId}/labels${bag}`)
      .then(setLabels)
      .catch((e) => setFailed(errorText(e, "Those labels could not be read.")));
  }, [rxId, bag]);

  /** The labels as they will print: the record, with this screen's edits over
   *  it. Computed in one place so the preview, the per-label print and the
   *  print-all cannot each apply the edits slightly differently. */
  const asWillPrint = useMemo<Label[]>(
    () => (labels || []).map((l, i) => ({ ...l, ...(edits[i] || {}) })),
    [labels, edits]);

  const touched = Object.keys(edits).length > 0;

  function change(i: number, field: keyof Label, value: string | number) {
    setEdits((was) => ({ ...was, [i]: { ...(was[i] || {}), [field]: value } }));
  }

  async function print(which: number | "all") {
    if (sending !== null) return;
    const chosen = which === "all" ? asWillPrint : [asWillPrint[which]];
    const { printable, refused } = splitPrintable(chosen);
    if (!printable.length) {
      toast.warn(refused.length ? refusedSummary(refused)
                                : "There is nothing on that label to print.");
      return;
    }
    setSending(which);
    try {
      // Handed over rather than fetched again, exactly as the reprint dialog
      // does it: the labels are on screen, and asking the server a second
      // time invites the preview and the print to be two different documents.
      // Here it matters more, because the edits exist only on this screen.
      const sent = await labelRun.sendLabels(rxId, {
        labels: printable, copies, record: true, saleId, dispensingId,
        reason: touched ? "Reprinted from the alter dialog, label text edited"
                        : "Reprinted from the alter dialog",
      });
      if (sent.refused.length) toast.warn(refusedSummary(sent.refused));
      if (sent.how === "none") {
        if (sent.said) toast.warn(sent.said);
        return;
      }
      if (sent.trouble) toast.warn(sent.trouble);
      else toast.ok(sent.said);
    } catch (e) {
      toast.error(errorText(e, "Those labels could not be printed."));
    } finally {
      setSending(null);
    }
  }

  if (failed) {
    return (
      <div className="empty alt-empty">
        <b>Those labels could not be read</b>
        <p>{failed}</p>
      </div>
    );
  }

  if (!labels) {
    /* SCOPED LOADING. The heading and the bar are drawn at once; only the
       cards, which are the thing being fetched, are skeletons. */
    return (
      <div className="sl-wrap">
        <div className="sl-bar">
          <span className="sl-count"><span className="skel" style={{ width: 92 }} /></span>
        </div>
        <div className="sl-list">
          {[0, 1].map((i) => (
            <div className="sl-card" key={i}>
              <div className="sl-paper"><span className="skel" style={{ height: 118 }} /></div>
              <div className="sl-fields">
                <span className="skel" style={{ height: 54 }} />
                <span className="skel" style={{ height: 38 }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (!labels.length) {
    return (
      <div className="empty alt-empty">
        <b>This script has no labels</b>
        <p>
          A label belongs to a dispensing. Nothing has been handed over on this
          script yet, so there is no sticker to print or correct.
        </p>
      </div>
    );
  }

  const { printable: ready } = splitPrintable(asWillPrint);

  return (
    <div className="sl-wrap">
      <div className="sl-bar">
        <span className="sl-count">
          {labels.length} label{labels.length === 1 ? "" : "s"}
          {ready.length !== labels.length && (
            <span className="muted">
              {" · "}{labels.length - ready.length} cannot print
            </span>
          )}
        </span>
        <label className="sl-copies">
          Copies
          <input type="number" min={1} max={9} value={copies}
                 onChange={(e) => setCopies(
                   Math.max(1, Math.min(9, Number(e.target.value) || 1)))} />
        </label>
        <button type="button" className="btn primary sm" disabled={sending !== null}
                onClick={() => print("all")}>
          <Printer size={14} weight="bold" />
          {sending === "all" ? "Printing…" : `Print all ${ready.length}`}
        </button>
      </div>

      {/* SCROLLABLE, BECAUSE A SCRIPT CAN CARRY A DOZEN MEDICINES and each one
          gets its own sticker. The bar above does not scroll with them: "print
          all" is about the whole set and belongs where the set is named. */}
      <div className="sl-list">
        {asWillPrint.map((label, i) => {
          const mine = edits[i] || {};
          const changed = Object.keys(mine).length > 0;
          return (
            <div className={`sl-card${changed ? " is-edited" : ""}`} key={i}>
              {/* THE STICKER ITSELF, drawn by the renderer that prints it. */}
              <div className="sl-paper">
                <iframe title={`Label ${i + 1}: ${label.product_name}`}
                        srcDoc={labelPreviewDoc([label])} />
              </div>

              <div className="sl-fields">
                <div className="sl-name">
                  <b className="tone-medicine">{label.product_name}</b>
                  <span className="muted">
                    {label.item_number} of {label.item_count}
                  </span>
                </div>

                {/* SIDE BY SIDE. Stacked, these two boxes were most of a
                    card 239px tall, which showed one and four fifths of a
                    five-medicine script - and the column they were stacked in
                    is 640px wide. They are both short free text about the
                    same sticker, so they sit together. */}
                <div className="sl-text">
                  <label className="sl-field">
                    <span>Directions</span>
                    <textarea rows={2} value={label.dosage_instructions || ""}
                              placeholder="No directions are recorded"
                              onChange={(e) => change(i, "dosage_instructions",
                                                      e.target.value)} />
                  </label>

                  <label className="sl-field">
                    <span>Warnings</span>
                    <textarea rows={2} value={label.warnings || ""}
                              placeholder="No warnings are recorded"
                              onChange={(e) => change(i, "warnings", e.target.value)} />
                  </label>
                </div>

                {/* QUANTITY SITS WITH THE BUTTONS, not on a row of its own.
                    One short field and two buttons on three separate rows
                    made a card tall enough that a script with five medicines
                    showed one and a half of them. */}
                <div className="sl-card-actions">
                  <label className="sl-field sl-qty">
                    <span>Quantity</span>
                    <input type="number" min={0} value={label.quantity ?? 0}
                           onChange={(e) => change(i, "quantity",
                                                   Number(e.target.value) || 0)} />
                  </label>
                  {changed && (
                    <button type="button" className="btn ghost sm"
                            onClick={() => setEdits((was) => {
                              const next = { ...was };
                              delete next[i];
                              return next;
                            })}>
                      Put it back
                    </button>
                  )}
                  <button type="button" className="btn sm" disabled={sending !== null}
                          onClick={() => print(i)}>
                    <Printer size={14} weight="bold" />
                    {sending === i ? "Printing…" : "Print this one"}
                  </button>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {touched && (
        <p className="sl-said muted">
          Edits here change the sticker only. The script itself is corrected on
          the Lines tab, and nothing typed here is written to the record.
        </p>
      )}
    </div>
  );
}
