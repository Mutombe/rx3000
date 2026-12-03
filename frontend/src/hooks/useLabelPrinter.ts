/** A button that prints a script's labels, on any screen that has one.
 *
 *  Three screens carry that button — the dispensing history, a will-call bag,
 *  and a dispensing's own record — and all three want the same behaviour: one
 *  click prints, the button says beforehand where the label is going, it
 *  cannot be pressed twice, and a till with nothing set up lands in the dialog
 *  where the printer gets chosen rather than being told off for not having
 *  one.
 *
 *  Written as a hook rather than copied three times because the first copy was
 *  already wrong in a way nobody would notice: it opened a dialog with a
 *  preview and a Print button to produce exactly the label the button it was
 *  opened from had already described.
 *
 *  WHAT IT DOES NOT DO: decide how a label reaches paper. That is `labelRun`,
 *  which is also what the dispensary itself goes through, so a label printed
 *  from a list and a label printed the moment a script is finished cannot come
 *  out differently.
 */
import { useCallback, useEffect, useState } from "react";

import { errorText } from "../api";
import { useToast } from "../components/Toast";
import * as labelRun from "../labelRun";
import { refusedSummary } from "../print";

export interface LabelPrinter {
  /** Where a label would go from this machine. Null while it is being asked,
   *  which is the first few milliseconds and never blocks a screen. */
  route: { how: string; where: string } | null;
  /** True while this script's labels are on their way. */
  busy: (rxId: number) => boolean;
  /** What the button promises, in the words of what will happen. */
  says: string;
  /** Print the labels for one BAG, or hand over to `onDialog` where this
   *  till has no printer to print them on.
   *
   *  THE BAG, AND NOT THE SCRIPT. The button reads "Print the labels for
   *  this dispensing" and used to pass only the prescription, so a script
   *  dispensed twice reprinted the lines from both - including medicine that
   *  went back on the shelf when the first claim was reversed. A screen
   *  sitting on a dispensing row names its sale; one that has only the script
   *  passes nothing and gets the newest bag. */
  print: (rxId: number, saleId?: number | null,
          dispensingId?: number | null) => Promise<void>;
}

export function useLabelPrinter(
  /** Called instead of printing where nothing is set up on this machine. The
   *  reprint dialog is where a printer gets chosen, so that is the right place
   *  to land — not an error message about a printer somebody never set. */
  onDialog: (rxId: number, saleId?: number | null,
             dispensingId?: number | null) => void,
): LabelPrinter {
  const toast = useToast();
  const [route, setRoute] = useState<{ how: string; where: string } | null>(null);
  const [sending, setSending] = useState<number | null>(null);

  useEffect(() => {
    let live = true;
    labelRun.labelRoute()
      .then((r) => { if (live) setRoute(r); })
      .catch(() => { if (live) setRoute({ how: "dialog", where: "" }); });
    return () => { live = false; };
  }, []);

  const print = useCallback(async (rxId: number, saleId?: number | null,
                                   dispensingId?: number | null) => {
    // NOTHING SET MEANS A SENTENCE, NOT A DIALOG.
    //
    // Said without asking the server for labels nobody can print, and said in
    // the same words the button was already carrying.
    if (route && route.how === "none") { toast.warn(labelRun.NO_PRINTER); return; }
    // A browser tab has no printer to set, so the reprint dialog is where it
    // goes: that is where the preview and the copies are.
    if (route && route.how === "dialog") {
      onDialog(rxId, saleId ?? null, dispensingId ?? null);
      return;
    }
    setSending(rxId);
    try {
      // Recorded, always. A label printed a second time is how one dispensing
      // comes to look like two, and a convenience must not cost the trail.
      const sent = await labelRun.sendLabels(rxId, {
        record: true, saleId: saleId ?? null,
        dispensingId: dispensingId ?? null,
      });
      // Said first: which box is going out without a sticker is the part
      // somebody has to do something about.
      if (sent.refused.length) toast.warn(refusedSummary(sent.refused));
      if (sent.how === "none") {
        if (sent.said) toast.warn(sent.said);
        return;
      }
      if (sent.trouble) toast.warn(sent.trouble);
      else toast.ok(sent.said);
    } catch (e) {
      toast.error(errorText(e, "Those labels could not be prepared."));
    } finally {
      setSending(null);
    }
  }, [route, onDialog, toast]);

  return {
    route,
    busy: (rxId: number) => sending === rxId,
    says: says(route),
    print,
  };
}

/** WHERE IT GOES IS ON THE BUTTON, not discovered after pressing it.
 *
 *  Three outcomes, and they are not the same thing to the person holding the
 *  box: a label off a named roll, a label off a roll the pharmacy's own agent
 *  owns, and a dialog that has to be answered. Only the third is a warning,
 *  and it names what to do about it.
 */
function says(route: { how: string; where: string } | null): string {
  if (!route) return "Print the labels for this dispensing";
  if (route.how === "none") {
    return "No printer is set for labels on this till, so nothing will print. "
      + "Choose one under This till, Printers";
  }
  if (route.how === "dialog") {
    return "Print the labels. This is a browser, which cannot print without "
      + "asking, so the print dialog will open";
  }
  return route.where
    ? `Print the labels straight to ${route.where}`
    : "Print the labels straight to the roll on this till";
}
