/** Opening the cash drawer when there is no sale.
 *
 *  WHY A BUTTON FOR THIS IS A CONTROL AND NOT A HOLE IN ONE.
 *
 *  A drawer opens twenty times a shift for reasons that are not a sale.
 *  Somebody wants a fifty broken. A coin went on the floor. The drawer was
 *  nudged shut and never latched. The float has to go in at eight o'clock. A
 *  cashier with no way to open it from the software is handed the drawer key,
 *  and from then on the drawer has no lock, nobody knows who opened it, and
 *  the only record of the busiest thing that happens at a till is nothing at
 *  all.
 *
 *  So the key stays in the safe and this does the job instead: the drawer
 *  opens, and the opening carries a name, a time and a sentence saying why.
 *  Those lines come out again on the cash-up sheet beside the voids, where a
 *  manager reading a short drawer can see that it came open eleven times for
 *  no sale and ask about each one.
 *
 *  THE RECORD IS WRITTEN FIRST. The server is asked before the drawer is
 *  kicked, and a refusal stops the kick. A drawer that opened without a
 *  record is the hole this exists to close; a record with no drawer behind it
 *  is merely untidy, and the cashier is told which happened.
 */
import { useState } from "react";
import { LockKeyOpen } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { openTheDrawer } from "../labelRun";
import { useCan } from "../session";
import { useAsk } from "./Confirm";
import { useToast } from "./Toast";

interface Said {
  id: number;
  reason: string;
  note: string;
  message: string;
}

export default function NoSale({ className = "btn secondary" }: { className?: string }) {
  const may = useCan("cash.nosale");
  const ask = useAsk();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  // Not merely hidden where somebody may not: a till is a shared screen and a
  // control nobody at it may use is a control somebody will try, once, and be
  // refused in front of a customer.
  if (!may) return null;

  async function press() {
    const { ok, value } = await ask({
      title: "Open the drawer",
      body: <>
        This is written down with your name on it and shows on the cash-up
        beside the voids, so say what it is for in the words you would use to
        a manager.
      </>,
      field: "Why does the drawer have to come open?",
      placeholder: "Broke a 50 for a customer",
      required: true,
      maxLength: 200,
      confirmLabel: "Open the drawer",
    });
    if (!ok) return;
    setBusy(true);
    try {
      const said = await api.post<Said>("/api/shifts/drawer/open",
                                        { reason: "no_sale", note: value });
      // The drawer second, and its failure reported separately. The record is
      // written either way: a printer that is off does not make the opening
      // unrecorded, it makes it an opening somebody did with a key, and that
      // is exactly the thing worth having on the sheet.
      const trouble = await openTheDrawer();
      if (trouble) toast.error(`${said.message} The drawer did not open: ${trouble}`);
      else toast.ok(said.message);
    } catch (e) {
      toast.error(errorText(e, "The opening could not be recorded, so the "
                             + "drawer was left shut."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <button type="button" className={className} disabled={busy} onClick={press}>
      <LockKeyOpen size={15} />
      {busy ? "Opening…" : "No sale"}
    </button>
  );
}
