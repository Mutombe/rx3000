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

export default function CashUpSlipButton({ shiftId, says }: {
  /** The shift to read. Null when there is none to read, which is a sentence
   *  rather than a disabled button with no explanation. */
  shiftId: number | null;
  /** Why there is nothing to print, where there is nothing. Shown as the
   *  button's title so the reason is one hover away instead of nowhere. */
  says?: string;
}) {
  const [busy, setBusy] = useState(false);
  const shop = usePharmacy();
  const toast = useToast();

  async function run() {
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

  return (
    <button className="btn secondary" onClick={run}
            disabled={!shiftId || busy}
            title={shiftId
              ? "Print today's cash-up on the receipt roll"
              : (says || "There is no shift to cash up today")}>
      <Receipt size={16} weight="bold" />
      {busy ? "Printing" : "Cash-up slip"}
    </button>
  );
}
