/** Today's cash-up, on the receipt roll, from the cash office header.
 *
 *  WHERE IT SITS AND WHY
 *
 *  Immediately left of the export, in `PageHead`'s `take` slot. That slot's
 *  own contract says "work leaving: export, print" - so a print control is
 *  what it is for, and this is the second of the two things it names. Left of
 *  the export rather than right because the slots run quietest to loudest and
 *  a slip for one shift is the smaller act; the sheet of every cash-up ever
 *  taken is the bigger one.
 *
 *  WHAT IT PRINTS
 *
 *  The Z read for today's shift, fetched at the moment it is pressed - never
 *  from anything this screen is already holding. The cash office keeps a
 *  shift, its takings and a history in state, and all three are as old as the
 *  last load; a slip is handed over with a bag of money and has to be the
 *  figures as they are now, not as they were when somebody opened the tab.
 *
 *  THREE ROUTES, THE SAME THREE A SALE RECEIPT HAS
 *
 *  `labelRun.sendReceipt` established them and the order matters: the desktop
 *  shell's own printer, then the bench agent, then the browser's dialog. A
 *  till with a roll must never be shown a Windows print dialog, and a browser
 *  with no hardware must still be able to produce the document. This follows
 *  that order rather than inventing a fourth answer.
 *
 *  AND THE SAME COMPONENT SITS IN THE SHIFT LIST, which is the second place
 *  anybody wants it and the place it was missing.
 *
 *  The header prints TODAY. The question a cash office actually gets is "send
 *  me Tuesday's", and Tuesday is a row in the history - which had a Z read
 *  button and an A4 sheet and no way to put the slip on the roll. So the row
 *  gets this control too, in `compact` form.
 *
 *  ONE COMPONENT, TWO SHAPES, AND DELIBERATELY NOT TWO COMPONENTS. The three
 *  print routes above are the kind of cascade that gets fixed in one copy and
 *  not the other, and then the row quietly shows a Windows dialog on a till
 *  with a roll. A second button rendering the same function cannot drift from
 *  it; a second implementation would.
 */
import { useState } from "react";
import { Receipt } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { cashUpLines, printCashUpSlip } from "../cashUpSlip";
import type { CashUpRead } from "../cashUpSlip";
import { printLinesOnAgent, probe } from "../deviceAgent";
import { usePharmacy } from "../hooks/usePharmacy";
import { useToast } from "./Toast";
import * as roll from "../shellPrinter";
import { printLinesHtml } from "../print";

export default function CashUpSlipButton({
  shiftId, says, compact, label,
}: {
  /** The shift to read. Null when there is none to read, which is a sentence
   *  rather than a disabled button with no explanation. */
  shiftId: number | null;
  /** Why there is nothing to print, where there is nothing. Shown as the
   *  button's title so the reason is one hover away instead of nowhere. */
  says?: string;
  /** Row-sized, for the shift history.
   *
   *  Quiet rather than solid, because in a row the act worth doing first is
   *  the solid one and a list of eight solid buttons has no first. It also
   *  stops the click reaching the row, which is a link: without that, pressing
   *  print navigates to the shift and prints at the same time. */
  compact?: boolean;
  /** Overrides the wording. A row says "Slip" because the column it sits in
   *  is six characters wide and the heading above it already says what these
   *  are. */
  label?: string;
}) {
  const [busy, setBusy] = useState(false);
  const shop = usePharmacy();
  const toast = useToast();

  async function run(event?: React.MouseEvent) {
    // THE ROW IS A LINK. Without this, printing Tuesday's slip also navigates
    // to Tuesday's shift, so the document is produced on a page nobody asked
    // for and the list position is lost.
    event?.preventDefault();
    event?.stopPropagation();
    if (!shiftId || busy) return;
    setBusy(true);
    try {
      // READ NOW. See the note at the top of this file: the screen's copy is
      // as old as the last load and this slip leaves the building.
      const read = await api.get<CashUpRead>(
        `/api/shifts/${shiftId}/z-report`);

      if (await roll.willPrintDirectly("receipt")) {
        try {
          await printCashUpSlip(read, shop);
          toast.ok("The cash-up has gone to the receipt printer.");
          return;
        } catch (e) {
          // SAID, THEN FALLEN BACK. A slip that will not come off the roll is
          // a warning and not a failure: the figures exist and somebody is
          // waiting to hand over a bag.
          toast.error(`${errorText(e, "The receipt printer did not take it.")} `
                      + "Opening the print dialogue instead.");
          printLinesHtml(cashUpLines(read, shop, 42), "Cash-up");
          return;
        }
      }

      const bench = await probe();
      if (bench?.printer?.ready) {
        try {
          await printLinesOnAgent(cashUpLines(read, shop, 42));
          toast.ok("The cash-up has gone to the receipt printer.");
          return;
        } catch (e) {
          toast.error(`${errorText(e, "The receipt roll did not answer.")} `
                      + "Opening the print dialogue instead.");
          printLinesHtml(cashUpLines(read, shop, 42), "Cash-up");
          return;
        }
      }

      // NO HARDWARE AT ALL, which is every browser tab. The document is still
      // owed, and it is laid out as the roll would lay it out so the two are
      // the same slip.
      printLinesHtml(cashUpLines(read, shop, 42), "Cash-up");
    } catch (e) {
      toast.error(errorText(e, "That cash-up could not be read."));
    } finally {
      setBusy(false);
    }
  }

  const why = shiftId
    ? (compact
        // NOT "today's" IN A ROW. The row is a past shift and saying today
        // would be a plain lie about which figures come off the roll.
        ? "Print this shift's cash-up on the receipt roll"
        : "Print today's cash-up on the receipt roll")
    : (says || "There is no shift to cash up today");

  if (compact) {
    /* ICON ONLY, AND MEASURED RATHER THAN CHOSEN.
       The history table is width:100% of its card and the sum of its declared
       columns IS its min-width, so there is no slack to spend: a third
       labelled button needs 223px in a column that renders 153px, and the
       table then pushes past the card it sits in. Rendered and measured in
       Inter, the words cost 31px that the icon does not, which is the
       difference between fitting at 1280 and not.
       So it carries a real name for a screen reader and for the hover, and
       nothing for the eye but the icon it shares with every other receipt
       control in the product. */
    return (
      <button className="btn ghost sm cu-slip-icon" onClick={run}
              disabled={!shiftId || busy} title={why}
              aria-label={shiftId
                ? "Print this shift's cash-up slip on the receipt roll"
                : (says || "There is no shift to cash up")}>
        <Receipt size={14} weight="bold" />
        {label ? <span>{busy ? "Printing" : label}</span> : null}
      </button>
    );
  }

  return (
    <button className="btn secondary" onClick={run}
            disabled={!shiftId || busy} title={why}>
      <Receipt size={16} weight="bold" />
      {busy ? "Printing" : (label ?? "Cash-up slip")}
    </button>
  );
}
