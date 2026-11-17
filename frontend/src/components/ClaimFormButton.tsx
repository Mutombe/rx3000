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
import * as roll from "../shellPrinter";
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

export default function ClaimFormButton({
  rxId, label = "Claim form", className = "btn secondary small", said = "",
}: Props) {
  const [busy, setBusy] = useState(false);

  async function print() {
    setBusy(true);
    try {
      const file = await api.blob(`/api/prescriptions/${rxId}/claim-form.pdf`);
      const bytes = new Uint8Array(await file.body.arrayBuffer());
      if (await roll.willPrintDirectly("claim")) {
        await roll.printPage(bytes, "claim");
        toast.ok(said ? `Claim form printed for ${said}.`
                      : "Claim form printed.");
      } else {
        // No printer routed for claims: the browser's own dialog, with the
        // sheet on screen first so somebody can see what they are printing.
        const url = URL.createObjectURL(file.body);
        window.open(url, "_blank", "noopener");
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
      }
    } catch (e) {
      toast.error(errorText(e, "The claim form could not be produced."));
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
