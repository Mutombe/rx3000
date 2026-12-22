/** Reprinting the sticker on a bag that has already been driven out.
 *
 *  WHY THIS EXISTS AT ALL. The label is printed once, when the bag is made
 *  up, and it is the one part of a delivery that routinely does not survive:
 *  it comes off in the rain, it is on the bag somebody already sent back, or
 *  the roll ran out and nobody noticed until the driver was at the door. The
 *  dispenser looking at the script in the history is then holding the only
 *  record of where it was meant to go.
 *
 *  WHY IT ASKS THE SERVER INSTEAD OF BUILDING THE LABEL FROM THE ROW.
 *
 *  The history row knows the patient and the Rx number, and that is enough to
 *  print a label that is WRONG. A delivery goes where the patient asked it to
 *  go that day - a workplace, a relative's house, a gate on the main road -
 *  and the address on the patient record is where they live. A label built
 *  from the row would send the second bag somewhere the first one never went.
 *  The waybill is the only thing that knows, so the waybill is asked.
 *
 *  It is deliberately NOT a second implementation of the label. `deviceAgent
 *  .deliveryLabelLines` owns what a delivery label says - including that it
 *  names no medicine, because the label is read by whoever opens the gate -
 *  and this module only finds the facts and hands them over.
 */
import { api, errorText } from "../api";
import { deliveryLabelLines } from "../deviceAgent";
import { letterhead } from "../letterhead";
import * as roll from "../shellPrinter";

export type DeliveryLabelFacts = {
  found: boolean;
  waybill_id?: number;
  waybill_number?: string;
  status?: string;
  patient_name?: string;
  address?: string;
  phone?: string;
  rx_number?: string;
  items?: number;
  dispensed_by?: string;
  when?: string;
};

/** Print the delivery label for a script that was driven out.
 *
 *  `say` is the caller's toast. Passed in rather than imported so this can be
 *  used from a component that already has one and from one that does not,
 *  without two toasts answering the same press.
 *
 *  Returns true only when the bytes reached a printer, so a caller can leave
 *  its button busy until something has actually happened.
 */
export async function printDeliveryLabel(
  what: { sale_id?: number | null; prescription_id?: number | null },
  say: { ok: (m: string) => void; warn: (m: string) => void;
         error: (m: string) => void },
): Promise<boolean> {
  const query = what.sale_id
    ? `sale_id=${what.sale_id}`
    : `prescription_id=${what.prescription_id ?? 0}`;
  if (!what.sale_id && !what.prescription_id) {
    say.warn("There is nothing on this row to look the delivery up by.");
    return false;
  }
  try {
    const facts = await api.get<DeliveryLabelFacts>(
      `/api/deliveries/label?${query}`);
    if (!facts.found) {
      /* SAID, NOT SHRUGGED AT. The button is only drawn on a row the history
         already calls a delivery, so reaching this means the two disagree -
         usually a waybill cancelled after the fact. Telling the dispenser
         that is more use than a label that silently does not come out. */
      say.warn("No waybill is on file for this script, so there is no "
               + "address to print. It may have been cancelled.");
      return false;
    }
    /* ASKED OF THE MACHINE, NOT OF WHAT THIS TILL HAS ALREADY READ.
       On a fresh launch the synchronous answer is "no printer" on every till
       that has not opened the settings screen. Dispense.tsx learned this the
       hard way and the note there says so. */
    if (!await roll.willPrintDirectly("delivery")) {
      say.warn("No delivery printer is set on this till. "
               + "This till > Printers.");
      return false;
    }
    const head = await letterhead().catch(() => null);
    await roll.printLines(deliveryLabelLines({
      patient_name: facts.patient_name || "",
      address: facts.address || "",
      phone: facts.phone || "",
      rx_number: facts.rx_number || "",
      items: facts.items || 0,
      dispensed_by: facts.dispensed_by || "",
      when: facts.when ? new Date(facts.when).toLocaleString() : "",
      // THE SAME RETURN ADDRESS THE FIRST LABEL CARRIED. A reprint that
      // says less than the sticker it replaces is a reprint somebody has
      // to apologise for, and the endpoint does not send the pharmacy's
      // own details - the letterhead is a front-end fetch either way.
      pharmacy_name: head?.display_name || head?.legal_name || "",
      pharmacy_address: (head?.address ?? []).join(", "),
      pharmacy_phone: head?.phone ?? "",
      // WHAT THIS TILL'S STICKER HOLDS. Without it the builder writes a
      // label for a sticker it has never seen and the drawing silently
      // splits it: see `deliveryLabelLines`.
    }, roll.textWidth(), roll.stickerRows()), 1, "delivery");
    /* WHICH PRINTER, NOT "Printed." The shell returns success when the
       SPOOLER accepts the job, which is not the same as paper coming out. */
    const where = await roll.routedName("delivery");
    say.ok(where ? `Delivery label sent to ${where}.`
                 : "Delivery label sent to the printer.");
    return true;
  } catch (e) {
    say.error(errorText(e, "That delivery label could not be printed."));
    return false;
  }
}
