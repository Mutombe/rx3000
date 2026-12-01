/** Send a claim form to whatever the pharmacy prints claim forms on.
 *
 *  WHY THIS IS NOT TWO LINES ON TWO SCREENS
 *
 *  It was, and they disagreed. `ClaimFormButton` read the content type that
 *  came back and chose between a page and a raw character stream;
 *  `Dispense.printClaimForm` always sent a page - and it asked the server for
 *  `?paper=form`, overriding `claimform.paper` on the way, so a pharmacy that
 *  had set itself up for its dot-matrix pad still got a PDF handed to the
 *  Windows driver from the dispensary. Which is the one path the whole
 *  character-stream route exists to avoid: a driver is entitled to scale, and
 *  a form printed at 97% has every figure in the wrong box while looking
 *  entirely normal.
 *
 *  So the decision lives once, here, and both screens ask it.
 *
 *  WHAT DECIDES. The server does, from `claimform.paper`, and this reads only
 *  what came back. Asking the setting on this side as well would be a second
 *  reader of one decision, and the day they disagreed this would hand ESC/P to
 *  a laser - which prints the escape codes as text and ejects a page each.
 */
import * as roll from "./shellPrinter";
import { claimATab, openTheBytes } from "./openDocument";

export interface Sent {
  /** What to tell the person who pressed the button. */
  said: string;
  /** Whether it reached a printer, as against a tab or nothing at all. */
  printed: boolean;
  /** True where the pharmacy is set up for the pad and this till is not. */
  needsPrinter: boolean;
}

/** Print it, or open it, or say why neither happened.
 *
 *  `what` names the script or patient so somebody with four tabs open knows
 *  which one printed.
 */
export async function sendClaimForm(file: { body: Blob; filename?: string },
                                    what = ""): Promise<Sent> {
  /* BEST EFFORT, AND SAID SO. A tab has to be claimed inside the press that
     allowed it, and by the time this is called the caller has already awaited
     the fetch — so in a browser it is already too late and the fallback
     below (a download, announced) is what happens. Which is no worse than
     before; the branch this fixes is the desktop shell, where there is no tab
     to claim and the machine is asked instead. */
  const tab = claimATab();
  const bytes = new Uint8Array(await file.body.arrayBuffer());
  const page = (file.body.type || "").includes("pdf");

  if (await roll.willPrintDirectly("claim")) {
    /* THE CLAIMED TAB IS GIVEN BACK. It is only ever opened in a browser, and
       a blank window with no address left behind reads as the form having
       printed to nothing. */
    if (tab) tab.close();
    // Raw for a character stream, with nothing in the path that can scale it.
    if (page) await roll.printPage(bytes, "claim");
    else await roll.printRawBytes(bytes, "claim");
    return {
      printed: true,
      needsPrinter: false,
      said: page
        ? (what ? `Claim form printed for ${what}.` : "Claim form printed.")
        // The pad is the one that wants checking: the paper is pre-printed and
        // the alignment is the pharmacy's own calibration, not ours.
        : (what
            ? `Claim form sent to the pad for ${what}. Check the first one `
              + `against the boxes.`
            : "Claim form sent to the pad. Check the first one against the "
              + "boxes."),
    };
  }

  if (page) {
    // NO PRINTER ROUTED FOR CLAIMS: the machine's own dialog, with the sheet
    // on screen first so somebody can see what they are printing.
    //
    // Through openTheBytes, because `window.open` on a blob URL — which this
    // was — returns null in the desktop shell and the press did nothing. On a
    // till with no claim printer that was the whole of the feature: no print
    // and no sheet either. The shell saves it and asks the machine to open
    // it, and the machine's viewer IS its print dialogue.
    const done = await openTheBytes(file.body, file.filename || "claim-form.pdf",
                                    tab);
    return {
      printed: false,
      needsPrinter: false,
      said: done.how === "opened"
        ? "The claim form is open, ready to print."
        : done.how === "saved"
          ? `The claim form is in ${done.folder} as ${done.filename}.`
          : done.how === "downloaded"
            ? "The claim form has been downloaded."
            : `The claim form could not be opened: ${done.why}.`,
    };
  }

  // A CHARACTER STREAM HAS NO VIEWER AND MUST NOT BE OPENED IN A TAB, and
  // downloading it silently explains nothing to the person who pressed the
  // button - a .prn in Downloads is not a claim form.
  if (tab) tab.close();
  return {
    printed: false,
    needsPrinter: true,
    said: "This pharmacy's claim form is set to print on a dot-matrix "
        + "printer, and no printer is routed for claims on this till. "
        + "Settings > Printers.",
  };
}

/** The same form as a FILE, for a machine that cannot print it.
 *
 *  WHY THIS EXISTS AT ALL. Everything above routes a claim form to a printer,
 *  and the printer is the one thing in a pharmacy that is broken. A shortfall
 *  found on a Saturday with the pad printer dead, a form a funder asks to be
 *  emailed, a counter whose till has no printer routed at all - in every one
 *  of those the sheet is already built on the server and there was no way to
 *  get hold of it.
 *
 *  ALWAYS THE WHOLE FORM. `paper=blank` overrides `claimform.paper`
 *  deliberately, and it is the only place in the product that does.
 *
 *  The other two answers are not files anybody can use. The overlay is the
 *  figures alone on an empty page - open it away from the pre-printed
 *  stationery and it is a scatter of numbers with no captions, which is worse
 *  than nothing because it looks like a corrupted form rather than an
 *  overlay. And `matrix` is not a document: it is ESC/P characters, and a
 *  `.prn` in Downloads cannot be read, emailed or printed anywhere but that
 *  one machine. Downloading is asked for precisely when that machine is the
 *  problem.
 *
 *  So a download is the drawn A4 form, boxes, captions and values, which
 *  opens on any computer, attaches to any mail and prints on any printer.
 */
export function claimFormFile(rxId: number, said = ""): {
  path: string; name: string; what: string;
} {
  const named = (said || String(rxId)).replace(/[^\w.-]+/g, "-");
  return {
    path: `/api/prescriptions/${rxId}/claim-form.pdf?paper=blank`,
    // The server names it; this is the fallback, and it has to carry the
    // extension - a file called "claim-form-RX2611" is one Windows will not
    // open.
    name: `claim-form-${named}.pdf`,
    what: said ? `Claim form for ${said}` : "Claim form",
  };
}
