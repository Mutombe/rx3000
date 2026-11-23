/** Print the medical aid claim form for a script, filled in.
 *
 *  WHY THIS IS A COMPONENT AND NOT A LINE OF CODE ON FOUR SCREENS
 *
 *  A pharmacy needs this sheet the moment it discovers a shortfall, and that
 *  discovery happens in four places: the dispensing register, a dispensing's
 *  own page, the script list and a script's own page. It used to exist on one
 *  — the print menu beside Dispense, in the minute after the medicine went
 *  out — so a shortfall noticed an hour later meant finding a blank form and
 *  a pen.
 *
 *  All four would have carried the same twelve lines: fetch the blob, hand it
 *  to the roll printer if the pharmacy has one routed for claims, otherwise
 *  open it in a tab, revoke the URL later, and say something useful if it
 *  fails. Four copies of that is three places for the fallback to be missed.
 *
 *  WHICH SHEET COMES OUT IS THE PHARMACY'S CHOICE, NOT THIS BUTTON'S. The
 *  server reads `claimform.paper` — the whole form on plain A4 unless the
 *  pharmacy has said it buys the pre-printed stationery. So nothing here
 *  names a paper, and a pharmacy that changes its mind changes one setting
 *  rather than four buttons.
 */
import { useState } from "react";
import { FileText } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { sendClaimForm } from "../claimFormPrint";
import { toast } from "./Toast";

interface Props {
  /** The script the claim is for. */
  rxId: number;
  /** What it says. The register's rows want a word; a detail page wants the
   *  whole phrase. */
  label?: string;
  /** Button weight, so a row's version recedes and a page's does not. */
  className?: string;
  /** Said on the toast so somebody with four tabs open knows which printed. */
  said?: string;
}

/** The printing itself, for callers that are not a button.
 *
 *  A ROW'S OVERFLOW MENU IS NOT A BUTTON. `RowMenu` takes a `run`, not a
 *  component, so the register's claim-form action cannot render this one -
 *  and the alternative was a second copy of the twelve lines this file was
 *  written to stop there being four of. Exported instead, and the button
 *  below calls it too, so there is still one of them.
 */
export async function printClaimForm(rxId: number, said = "") {
  try {
    const file = await api.blob(`/api/prescriptions/${rxId}/claim-form.pdf`);
    // ONE DECISION, ASKED FROM BOTH SCREENS. `sendClaimForm` chooses between
    // a page and a raw character stream from what came back, and the
    // dispensary's own button asks the same function - which it did not,
    // and that is how the dispensary came to hand a PDF to a driver on a
    // till set up for the pad.
    const sent = await sendClaimForm(file, said);
    if (sent.needsPrinter) toast.warn(sent.said);
    else if (sent.printed) toast.ok(sent.said);
  } catch (e) {
    toast.error(errorText(e, "The claim form could not be produced."));
  }
}

export default function ClaimFormButton({
  rxId, label = "Claim form", className = "btn secondary small", said = "",
}: Props) {
  const [busy, setBusy] = useState(false);

  async function print() {
    setBusy(true);
    try {
      await printClaimForm(rxId, said);
    } finally {
      setBusy(false);
    }
  }

  return (
    <button type="button" className={className} disabled={busy}
            title="The medical aid claim form for this script, filled in"
            onClick={(e) => { e.preventDefault(); e.stopPropagation(); void print(); }}>
      <FileText size={14} weight="bold" />
      {busy ? "Printing…" : label}
    </button>
  );
}
