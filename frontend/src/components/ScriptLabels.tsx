/** The script's labels, typed on directly and printed one at a time.
 *
 *  WHY THIS SITS INSIDE THE ALTER DIALOG.
 *
 *  Correcting a script and correcting what goes on the box are the same
 *  errand. A dosage typed wrong is noticed when somebody reads the sticker,
 *  and until now the only way to put it right was to alter the line, close
 *  the dialog, find the script again and reprint the whole set - which prints
 *  five stickers to fix one.
 *
 *  THE PREVIEW IS THE REAL STICKER, AND IT IS WHAT YOU TYPE ON.
 *
 *  `labelPreviewDoc` is the same renderer the printed label comes out of, so
 *  what is on screen is what the roll produces, down to the millimetre. The
 *  first version of `LabelSheet` drew its own stickers and the comment it
 *  left behind is the reason this one does not: two label designs drift apart
 *  at the first change, and the one that drifts is always the one nobody
 *  prints from.
 *
 *  So there is no form beside the paper. Every place the sticker says
 *  something is a spot you click and type into - the medicine, the directions,
 *  the warnings, the batch, the patient, the shop's telephone - and what you
 *  typed is what the printer is handed. The fields that used to sit under the
 *  sticker are gone: they were a second, smaller, less honest label, and the
 *  three things they could reach were the three things they happened to be
 *  built for.
 *
 *  WHY IT IS AN IFRAME, AND WHY THE IFRAME IS WRITTEN ONCE.
 *
 *  An iframe because the label's stylesheet owns bare class names - `.name`,
 *  `.price`, `.foot`, `.warn` - that the application's own stylesheet also
 *  owns. Rendered inline, either the sticker or the screen around it would be
 *  wrong, and the only fix would be a second stylesheet, which is the drift
 *  this module exists to avoid.
 *
 *  Written once because a `contenteditable` region rebuilt from React state on
 *  every keystroke loses the caret on every keystroke. So while a card is being
 *  typed on, the sticker's own document is where the words live; this component
 *  reads them out on each `input` and keeps them for printing. A card is only
 *  re-rendered when it is deliberately put back, or when a spot is added.
 *
 *  NOTHING TYPED HERE IS WRITTEN TO THE RECORD. The sticker can be made to read
 *  differently from the dispensing - that is what correcting one means - and the
 *  dispensing stays the thing that is true. The reprint is recorded as having
 *  had its text edited, so the trail says a human changed what the box says.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { onTheLabel } from "../formulation";
import { api, errorText } from "../api";
import {
  ALWAYS_DRAWN, LABEL_SPOTS, labelPreviewDoc, refusedSummary, splitPrintable,
  spoken,
} from "../print";
import * as labelRun from "../labelRun";
import { sticker } from "../shellPrinter";
import type { Label, LabelSpot } from "../types";
import { useToast } from "./Toast";
import { ArrowCounterClockwise, Plus, Printer } from "@phosphor-icons/react";

/** What has been typed over each label, kept beside the label it belongs to.
 *
 *  Keyed by the label's position rather than by a line id, because a label
 *  object carries `item_number` and not the id of the line it came from, and
 *  inventing a key from the medicine's name would collapse two stickers for
 *  the same medicine in different strengths onto one edit. */
type Said = Record<number, Partial<Record<LabelSpot, string>>>;

/** Spots the editor has been asked to draw on a sticker that has none.
 *
 *  An empty spot is OFF the sticker, because a label with no warnings must not
 *  print an empty warning band and the height it would take is height the
 *  directions need. So adding words where there were none is an explicit act,
 *  and the paper stays exactly what the printer will produce until it is asked
 *  for. */
type Shown = Record<number, LabelSpot[]>;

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
  const [said, setSaid] = useState<Said>({});
  const [shown, setShown] = useState<Shown>({});
  /** Bumped to throw a card's sticker away and draw it again. The sticker's own
   *  document is the live copy while somebody types on it, so putting a label
   *  back - or adding a spot to it - means a new document, not a re-render. */
  const [redraw, setRedraw] = useState<Record<number, number>>({});
  /** Which cards have more words than the sticker can hold. Measured in the
   *  sticker's own document after every keystroke, because the label clips what
   *  does not fit: a label that is too tall does not look broken, it looks
   *  finished with the bottom missing. */
  const [spilling, setSpilling] = useState<Record<number, boolean>>({});
  const [copies, setCopies] = useState(1);
  /** Which single card is printing, or "all", or nothing. One flag rather
   *  than a boolean per card: two labels cannot be sent at once anyway, and a
   *  shared flag is what stops a second press queueing a duplicate sticker. */
  const [sending, setSending] = useState<number | "all" | null>(null);
  /** THE SIZE OF THE PAPER THIS SHOP ACTUALLY PRINTS ON.
   *
   *  The preview was 54mm by 34mm, written into the stylesheet, and the sticker
   *  is 58 by 42 - or whatever the shop set in its printer settings. Four
   *  millimetres the wrong way is not a cosmetic difference on a label: the
   *  smaller canvas made the sticker clip and squeeze things that have room on
   *  the real roll, so the preview showed a fault the printer does not have.
   *  Asked here, every time, so the roll decides and the stylesheet does not. */
  const paper = sticker();
  const asked = useRef(false);
  /** The sticker's document, per card, built once and kept.
   *
   *  THIS IS THE WHOLE OF WHY TYPING WORKS. Rebuilt from state on every
   *  keystroke, the iframe reloads and the caret is gone - so the document is
   *  made for a card once and only thrown away when the card is deliberately
   *  put back or gains a spot. While somebody types, the sticker's own DOM is
   *  where the words live and `readBack` mirrors them here for printing. */
  const papers = useRef<Record<string, string>>({});

  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    api.get<Label[]>(`/api/prescriptions/${rxId}/labels${bag}`)
      .then(setLabels)
      .catch((e) => setFailed(errorText(e, "Those labels could not be read.")));
  }, [rxId, bag]);

  /** The labels as they will print: the record, with what was typed over it.
   *  Computed in one place so the paper, the per-label print and the print-all
   *  cannot each apply the edits slightly differently. */
  const asWillPrint = useMemo<Label[]>(
    () => (labels || []).map((l, i) => (
      said[i] ? { ...l, said: said[i] } : l)),
    [labels, said]);

  const touched = Object.keys(said).length > 0;

  /** Take what was typed out of the sticker's own document.
   *
   *  `innerText` and not `textContent`, because a spot drawn empty carries its
   *  placeholder in a `::before` and `textContent` would read the placeholder
   *  back in as if somebody had typed it. Whitespace is collapsed: the label's
   *  stylesheet collapses it too, so keeping a line break here would be keeping
   *  a difference between the paper and the print. */
  function readBack(i: number, frame: HTMLIFrameElement | null) {
    const doc = frame?.contentDocument;
    if (!doc) return;
    const got: Partial<Record<LabelSpot, string>> = {};
    doc.querySelectorAll<HTMLElement>("[data-spot]").forEach((el) => {
      const key = el.dataset.spot as LabelSpot | undefined;
      if (!key) return;
      const text = (el.innerText || "").replace(/\s+/g, " ").trim();
      // ONLY WHAT DIFFERS from what was on the paper when it was drawn. Keeping
      // every spot would mark a label as edited the moment its iframe loaded,
      // and "edited" is a claim about a person, not about a render.
      const drawn = el.dataset.drawn;
      if (drawn !== undefined && text !== drawn) got[key] = text;
    });
    setSaid((was) => {
      const next = { ...was };
      if (Object.keys(got).length) next[i] = got;
      else delete next[i];
      return next;
    });
    measure(i, frame);
  }

  /** Does this sticker still hold its own words? */
  function measure(i: number, frame: HTMLIFrameElement | null) {
    const doc = frame?.contentDocument;
    if (!doc) return;
    // Sideways as well as down. The shop's name, the street and the audit
    // lines are `nowrap` with an ellipsis, so a telephone number one digit too
    // long does not push the sticker taller - it quietly loses its last digit,
    // which is the failure this notice exists for.
    const over = Array.from(doc.querySelectorAll<HTMLElement>(".label, [data-spot]"))
      .some((el) => el.clientHeight > 0
                    && (el.scrollHeight > el.clientHeight + 1
                        || el.scrollWidth > el.clientWidth + 1));
    setSpilling((was) => (was[i] === over ? was : { ...was, [i]: over }));
  }

  /** Mark every spot with what the record drew there, so a read-back can tell a
   *  typed word from an untouched one without re-rendering anything. */
  function wire(i: number, frame: HTMLIFrameElement | null) {
    const doc = frame?.contentDocument;
    if (!doc) return;
    doc.querySelectorAll<HTMLElement>("[data-spot]").forEach((el) => {
      el.dataset.drawn = (el.innerText || "").replace(/\s+/g, " ").trim();
    });
    // A dispensing label is one line of text per spot. Enter inside a spot puts
    // a break the stylesheet then collapses, so the paper would show a new line
    // and the printer would not - the one thing this whole module refuses.
    doc.addEventListener("keydown", (e) => {
      if ((e as KeyboardEvent).key === "Enter") e.preventDefault();
    });
    doc.addEventListener("input", () => readBack(i, frame));
    measure(i, frame);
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
      // time invites the paper and the print to be two different documents.
      // Here it matters more, because what was typed exists only on this screen.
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
              <div className="sl-paper"><span className="skel" style={{ height: "100%" }} /></div>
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
        {labels.map((base, i) => {
          const mine = said[i] || {};
          const changed = Object.keys(mine).length > 0;
          const extra = shown[i] || [];
          const sticker = asWillPrint[i];
          // Which spots this sticker says nothing at. Offered as somewhere to
          // add words, because a spot with nothing in it is not on the paper to
          // be clicked at all. The three that are always drawn are never
          // offered: they are on the paper, empty, with their name showing.
          const blank = LABEL_SPOTS.filter(
            (s) => !ALWAYS_DRAWN.includes(s.key)
                   && !extra.includes(s.key)
                   && !spoken(sticker, s.key, drawnAt(base, s.key)));
          const paperKey = `${i}-${redraw[i] || 0}-${extra.join(",")}`;
          if (!papers.current[paperKey]) {
            papers.current[paperKey] =
              labelPreviewDoc([sticker], { editable: true, show: extra });
          }
          return (
            <div className={`sl-card${changed ? " is-edited" : ""}`} key={i}>
              {/* THE STICKER ITSELF, drawn by the renderer that prints it, and
                  typed on in place. */}
              <div className="sl-paper"
                   style={{ width: `calc(${paper.wide}mm * var(--sl-zoom))`,
                            height: `calc(${paper.tall}mm * var(--sl-zoom))` }}>
                <iframe
                  style={{ width: `${paper.wide}mm`, height: `${paper.tall}mm` }}
                  key={paperKey}
                  title={`Label ${i + 1}: ${base.product_name}`}
                  srcDoc={papers.current[paperKey]}
                  onLoad={(e) => wire(i, e.currentTarget)} />
              </div>

              <div className="sl-fields">
                <div className="sl-name">
                  <b className="tone-medicine">{base.product_name}</b>
                  <span className="muted">
                    {base.item_number} of {base.item_count}
                  </span>
                </div>

                <p className="sl-how muted small">
                  {changed
                    ? "The record is unchanged. Only this sticker reads differently."
                    : "Click any line on the sticker and type."}
                </p>

                {/* WHAT WAS TYPED OVER, NAMED, and each one undoable on its
                    own. The sticker in front of somebody shows the words it
                    says; it cannot show which of them are the record's and
                    which are a person's, and that is the question asked just
                    before pressing print. Putting one line back without
                    throwing away the other four is the same question
                    answered. */}
                {changed && (
                  <div className="sl-changed">
                    {LABEL_SPOTS.filter((sp) => sp.key in mine).map((sp) => (
                      <button type="button" className="sl-undo-one" key={sp.key}
                              title={`Put ${sp.says.toLowerCase()} back`}
                              onClick={() => {
                                setSaid((was) => {
                                  const rest = { ...(was[i] || {}) };
                                  delete rest[sp.key];
                                  const next = { ...was };
                                  if (Object.keys(rest).length) next[i] = rest;
                                  else delete next[i];
                                  return next;
                                });
                                setRedraw((was) => (
                                  { ...was, [i]: (was[i] || 0) + 1 }));
                              }}>
                        {sp.says}
                        <ArrowCounterClockwise size={10} weight="bold"
                                               aria-hidden="true" />
                      </button>
                    ))}
                  </div>
                )}

                {/* WHAT THIS STICKER DOES NOT SAY, as somewhere to start saying
                    it. A medicine that should carry a warning and never has one
                    has no warning band to click. */}
                {!!blank.length && (
                  <div className="sl-add">
                    {blank.map((s) => (
                      <button type="button" className="sl-add-one" key={s.key}
                              onClick={() => setShown((was) => ({
                                ...was, [i]: [...(was[i] || []), s.key] }))}>
                        <Plus size={10} weight="bold" aria-hidden="true" />
                        {s.says}
                      </button>
                    ))}
                  </div>
                )}

                {spilling[i] && (
                  <p className="sl-spill small">
                    More words than the sticker holds. What is past the edge
                    will not print.
                  </p>
                )}

                <div className="sl-card-actions">
                  {(changed || extra.length > 0) && (
                    <button type="button" className="btn ghost sm"
                            onClick={() => {
                              setSaid((was) => {
                                const next = { ...was };
                                delete next[i];
                                return next;
                              });
                              setShown((was) => {
                                const next = { ...was };
                                delete next[i];
                                return next;
                              });
                              setSpilling((was) => ({ ...was, [i]: false }));
                              setRedraw((was) => ({ ...was, [i]: (was[i] || 0) + 1 }));
                            }}>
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
    </div>
  );
}

/** What the record draws at a spot, with nothing typed over it.
 *
 *  Only ever asked in order to tell an empty spot from a filled one, so it is
 *  allowed to be rough where the renderer is exact: it needs to know whether
 *  there are words, not what they are. */
function drawnAt(l: Label, spot: LabelSpot): string {
  switch (spot) {
    // The preview has to show what the roll will print, or a dispenser
    // proof-reads one sentence and a patient gets another.
    case "name": return onTheLabel(l);
    /* Nothing: the distribution category is off the sticker, and this
       preview has to show what the roll will actually print. */
    case "sched": return "";
    case "qty": return l.quantity ? String(l.quantity) : "";
    case "dose": return l.dosage_instructions || "";
    case "warn": return l.warnings || "";
    case "batch": return l.batch_number || l.batch_note || l.expiry_date
                      || l.expiry_note || "";
    case "mfr": return l.manufacturer || "";
    case "patient": return l.patient_name || "";
    case "when": return l.dispensed_at || "";
    case "by": return l.dispensed_by || "";
    case "doc": return l.doctor_name || "";
    case "ref": return l.rx_number || l.branch_code || "";
    case "shop": return l.branch_name || l.pharmacy_name || "";
    case "where": return l.branch_address || l.pharmacy_address || "";
    case "tel": return l.branch_phone || l.pharmacy_phone || "";
    default: return "";
  }
}
