/** Look at the labels before they go on the boxes.
 *
 *  The straight-through path after dispensing prints immediately — at a counter
 *  with a queue, a confirmation step is just a key to press. This screen is for
 *  the other case: a reprint, where somebody is deciding how many stickers they
 *  need and for which item, usually because the first attempt smudged or a
 *  repeat came in three boxes.
 *
 *  The preview is a preview, not a second implementation. `printLabels` owns the
 *  printed layout and the millimetre sizing; this only shows what it will
 *  produce. The first version of this file drew its own stickers, which meant
 *  two label designs that would drift apart at the first change, and it typed
 *  its own copy of the label fields, which is how it ended up reading a
 *  `pharmacist` field that does not exist while TypeScript stayed quiet.
 */
import { useEffect, useRef, useState } from "react";
import { api, errorText } from "../api";
import ModalClose from "./ModalClose";
import { labelPreviewDoc, refusedSummary, splitPrintable } from "../print";
import { asText } from "../escpos";
import * as roll from "../shellPrinter";
import * as labelRun from "../labelRun";
import { labelLines } from "../deviceAgent";
import type { Label } from "../types";
import { useToast } from "./Toast";
import IconButton from "./IconButton";
import { X } from "@phosphor-icons/react";
import Select from "./Select";

export default function LabelSheet({
  rxId, saleId = null, dispensingId = null, onClose,
}: {
  rxId: number;
  /** WHICH BAG. A label belongs to a dispensing, and a script can have been
   *  dispensed more than once - a repeat, a further supply, or a claim
   *  reversed and the script dispensed again with two of the three medicines
   *  taken off the screen. Without this the dialog previewed every line the
   *  script had ever carried. Null means the newest bag. */
  saleId?: number | null;
  dispensingId?: number | null;
  onClose: () => void;
}) {
  const bag = labelRun.scope({ saleId, dispensingId });
  const toast = useToast();
  const [labels, setLabels] = useState<Label[] | null>(null);
  const [copies, setCopies] = useState(1);
  const [reason, setReason] = useState("");
  /** How many times these labels have already been printed. */
  const [before, setBefore] = useState(0);

  // The fetch depends on the script and nothing else. Holding the callbacks in a
  // ref rather than in the dependency list means a caller that passes an inline
  // arrow, the normal way to write this, cannot cause a refetch on every
  // render, which with a state update in the handler is an endless request loop.
  // What hardware this till has. Asked once when the dialog opens rather than
  // at print time, so the button can say where the labels are going before
  // somebody presses it.
  //
  // One question now — "where would a label go from here" — because this
  // dialog had its own copy of the answer and the copies disagreed: it read
  // the SETTING, so a till that had never opened the settings screen was told
  // the print dialog would open while the dispensary was printing to a roll
  // the machine had worked out for itself.
  const [route, setRoute] = useState<{ how: string; where: string } | null>(null);
  useEffect(() => {
    let live = true;
    labelRun.labelRoute()
      .then((r) => { if (live) setRoute(r); })
      .catch(() => { if (live) setRoute({ how: "dialog", where: "" }); });
    return () => { live = false; };
  }, []);

  // Which printers this machine has, and which one this till uses for labels.
  // A per-machine choice, not a per-pharmacy one: the roll is plugged in here
  // and called whatever Windows calls it here, so it is kept on the machine.
  const [printers, setPrinters] = useState<string[]>([]);
  const [picked, setPicked] = useState(roll.chosenPrinter());
  /* "No printers on this machine" and "the list could not be read" look the
     same to somebody who has opened this to print a label, and the second is
     the one where pressing again works. */
  const [printersUnknown, setPrintersUnknown] = useState(false);
  /** Held while the printer is being talked to, so the button cannot be
   *  pressed twice. Two presses on a reprint is two stickers and two lines in
   *  the reprint trail, which is exactly the thing the trail exists to make
   *  somebody explain. */
  const [sending, setSending] = useState(false);
  useEffect(() => {
    roll.listPrinters()
      .then((ps) => { setPrinters(ps); setPrintersUnknown(false); })
      .catch(() => { setPrinters([]); setPrintersUnknown(true); });
  }, []);

  const cb = useRef({ onClose, toast });
  cb.current = { onClose, toast };

  useEffect(() => {
    let live = true;
    api.get<Label[]>(`/api/prescriptions/${rxId}/labels${bag}`)
      .then((l) => { if (live) setLabels(l); })
      .catch((e) => {
        if (!live) return;
        cb.current.toast.error(errorText(e, "Those labels could not be prepared."));
        cb.current.onClose();
      });
    // How often this script's labels have been run before. A second label for
    // a controlled substance is the easiest way to make one dispensing look
    // like two, so the count is put in front of whoever is about to print
    // another one rather than left in a log nobody opens.
    api.get<{ id: number }[]>(`/api/reprints?prescription_id=${rxId}&kind=label`)
      .then((rows) => { if (live) setBefore(rows.length); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [rxId, bag]);

  if (!labels) {
    return (
      <div className="modal-backdrop" role="presentation">
        <div className="modal">
        <ModalClose onClose={onClose} />
<p className="muted">Preparing labels…</p></div>
      </div>
    );
  }

  if (labels.length === 0) {
    return (
      <div className="modal-backdrop" onClick={onClose}>
        <div className="modal" onClick={(e) => e.stopPropagation()}>
          <ModalClose onClose={onClose} />
          <h2>Nothing to print</h2>
          <p className="muted" data-said>
            {saleId || dispensingId
              ? "Nothing in this bag can be labelled. Either it was taken "
                + "back, or the medicine was never booked out against it."
              : "This script has no dispensed items, so there are no labels "
                + "for it yet."}
          </p>
          <div className="modal-actions">
          </div>
        </div>
      </div>
    );
  }

  const onRoll = Boolean(route && route.how !== "dialog");
  // Only an ESC/POS roll is given lines of text. A Zebra is sent the designed
  // sticker as a picture, and a driver is sent it as a PDF, so for both of
  // those the preview below is the sticker itself.
  const asLinesOfText = route?.how === "agent"
    || (route?.how === "shell" && roll.resolvedLabelMode(route.where) === "raw");
  const rollName = route?.where ?? "";

  /** The label roll if this till has one, the browser dialog otherwise.
   *
   *  A failed roll falls back to the dialog rather than losing the label: the
   *  medicine is already in the bag, and a sticker that did not print is a
   *  bag that cannot go out.
   */
  /** The lines this label becomes on a thermal roll. */
  function rollLines(l: Label) {
    return labelLines(l, roll.printerWidth());
  }

  async function send() {
    // Guarded here rather than relying on where this sits in the file: the
    // dialog renders an empty state while the labels are still loading, and
    // the button is only reachable after they arrive.
    if (!labels || labels.length === 0) { onClose(); return; }
    setSending(true);
    try {
      // THE SAME ROUTE THE DISPENSARY TAKES, decided in one place.
      //
      // This screen used to decide for itself, and it decided differently: it
      // sent ESC/POS bytes whatever the till was set to, which on a Zebra is a
      // job the printer accepts and discards. The toast said the labels had
      // printed and the roll never moved — on the one screen where that is
      // hardest to spot, because somebody is already reprinting something that
      // did not come out the first time.
      //
      // The labels are handed over rather than fetched again: they are on
      // screen in the preview, and asking twice invites the preview and the
      // print to be two different documents.
      const sent = await labelRun.sendLabels(rxId, {
        labels, copies, reason, record: true, saleId, dispensingId,
      });
      if (sent.refused.length) toast.warn(refusedSummary(sent.refused));
      // Nothing printed, and the dialog stays open: the printer is chosen on
      // this dialog, so closing it would take away the thing to do about it.
      if (sent.how === "none") {
        if (sent.said) toast.warn(sent.said);
        return;
      }
      if (sent.trouble) toast.warn(sent.trouble);
      else toast.ok(sent.said);
      onClose();
    } catch (e) {
      toast.error(errorText(e, "Those labels could not be printed."));
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal lbl-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>Reprint labels</h2>
        {(() => {
          const { printable: ready, refused: held } = splitPrintable(labels);
          return (
            <>
              <p className="muted">
                {labels.length} item{labels.length === 1 ? "" : "s"} on {labels[0].rx_number}
                {" · "}{ready.length * copies} sticker
                {ready.length * copies === 1 ? "" : "s"} will print.
              </p>
              {/* Said before anybody presses Print, not discovered on the roll:
                  which box will be left without a sticker, and why. */}
              {held.length > 0 && (
                <div className="alert warn">
                  <b>{held.length === 1 ? "One label won't print." : `${held.length} labels won't print.`}</b>
                  <ul>
                    {held.map((h) => (
                      <li key={`${h.label.item_number}-${h.label.product_name}`}>
                        {h.label.product_name}{h.label.strength ? ` ${h.label.strength}` : ""}: {h.why}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          );
        })()}

        {before > 0 && (
          <div className="alert warn">
            These labels have been printed {before === 1 ? "once" : `${before} times`}{" "}
            before. Say why this one is needed. A second label is how one
            dispensing comes to look like two.
          </div>
        )}
        {/* OPTIONAL, AND IT SAYS SO EVERY TIME.
            This dropped the word "(optional)" once a script had been
            reprinted before, so from the second reprint on it read as a
            demand - while `send` has never blocked on it and the button is
            only ever disabled while sending. A field that looks required and
            is not costs a dispenser a pause at a counter and buys nothing;
            if the reason ever does become required, the button has to say no,
            not the caption. */}
        <label className="field">
          Why this reprint (optional)
          <input value={reason} onChange={(e) => setReason(e.target.value)}
                 placeholder="e.g. the first one smudged" />
        </label>

        {/* The printed markup, in an iframe, at the printed size.

            This drew its own stickers until now. A `.lbl-*` layout beside the
            `.label` one the printer gets. The file's own note at the top warned
            that two designs "would drift apart at the first change", and they
            did: the sticker on screen stopped matching the sticker on the roll,
            which somebody only found by printing one in a pharmacy.

            An iframe rather than an inline fragment because the print
            stylesheet sets rules on `body`, and those would otherwise leak into
            the application. Isolated, this is exactly the document the printer
            is handed. */}
        {/* Two printers, two documents, and the preview shows whichever is
            about to be used.

            A thermal roll cannot print the HTML sticker. It takes text with
            control codes. Showing the designed sticker and then printing lines
            of text is the same lie as before, in the other direction, so when
            the roll is the destination the preview is the text the roll gets,
            in a monospaced block at the roll's own width. */}
        {asLinesOfText ? (
          <div className="lbl-preview">
            {labels.map((l, i) => (
              <pre key={i} className="lbl-roll">{asText(rollLines(l), roll.printerWidth())}</pre>
            ))}
          </div>
        ) : (
          <div className="lbl-preview">
            <iframe
              title="Label preview"
              className="lbl-frame"
              srcDoc={labelPreviewDoc(labels)}
              style={{ height: `${Math.min(labels.length, 6) * 48 + 8}mm` }}
            />
          </div>
        )}

        {/* Only where it can be acted on. A browser tab cannot print without
            a dialog whatever is chosen here, and offering the choice there
            would be a setting that quietly does nothing. */}
        {roll.canPrintDirect() && printers.length > 0 && (
          <label className="lbl-copies">
            Label printer
            <Select
              value={picked}
              ariaLabel="Which printer the labels go to"
              onChange={(v) => {
                setPicked(v);
                roll.choosePrinter(v, roll.printerWidth());
              }}
              options={[
                /* Empty is no longer "ask me": where Windows can say which
                   printer is the label roll, the labels go to it with nothing
                   set. Said as what will happen rather than as a blank. */
                {
                  value: "",
                  label: roll.adoptedPrinter()
                    ? `Whichever Windows says is the roll (${roll.adoptedPrinter()})`
                    : "Ask me each time (print dialog)",
                },
                ...printers.map((name) => ({ value: name, label: name })),
              ]}
            />
          </label>
        )}

        {/* HOW WIDE THE ROLL IS, which had no control at all and so was never
            anything but the fallback. A receipt built for thirty-two
            characters on an eighty-millimetre roll prints across two thirds of
            the paper and leaves a third of it blank down the right-hand side —
            which is what "badly positioned, not centred" turned out to be.

            Asked in millimetres because that is what is written on the box the
            roll came in. Nobody buys a printer by its character count. */}
        {roll.canPrintDirect() && (
          <label className="lbl-copies">
            Roll width
            <Select
              value={String(roll.printerWidth())}
              ariaLabel="How wide the roll in this printer is"
              onChange={(v) => roll.choosePrinter(roll.chosenPrinter(),
                                                  Number(v))}
              options={[
                { value: "32", label: "58mm paper", hint: "32 characters" },
                { value: "48", label: "80mm paper", hint: "48 characters" },
                { value: "42", label: "80mm paper, wide margins",
                  hint: "42 characters" },
              ]}
            />
          </label>
        )}
        {/* The picker hides itself when the list is empty, which is right for
            a machine with no printers and wrong for a list that could not be
            read: on a till that prints labels every few minutes, the control
            simply vanishing is the least helpful thing this dialog can do. */}
        {roll.canPrintDirect() && printersUnknown && (
          <p data-said className="muted small">
            The printers on this machine could not be listed, so there is
            nothing to choose from. Printing still works through the dialog.
          </p>
        )}

        <label className="lbl-copies">
          Copies of each
          <input
            type="number" min={1} max={9} value={copies}
            onChange={(e) =>
              setCopies(Math.max(1, Math.min(9, Number(e.target.value) || 1)))}
          />
        </label>

        <div className="modal-actions">
          {/* Said before the button is pressed, not after. A dispenser who
              expects the label roll and gets a Windows dialog has already
              turned to the printer. */}
          <span className="muted small">
            {onRoll
              ? `To the label roll on this till${rollName ? ` (${rollName})` : ""}`
              : route?.how === "dialog"
                ? "A browser cannot print without asking, so the print dialog "
                  + "will open"
                : "No printer is set for labels on this till. Choose one above, "
                  + "or nothing will print"}
          </span>
          <IconButton action="print" onClick={send} disabled={sending} />
        </div>
      </div>
    </div>
  );
}
