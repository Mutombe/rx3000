/** Open a document, wherever this app happens to be running.
 *
 *  WHY THIS EXISTS
 *
 *      "the sheet button does nothing when i click it in the [cash office]
 *      page"
 *
 *  It did nothing because it was this:
 *
 *      const url = URL.createObjectURL(file.body);
 *      window.open(url, "_blank", "noopener");
 *
 *  which is correct in a browser tab and inert in the desktop shell. A WebView
 *  has no tabs, so there is nowhere for a new one to go: `window.open` returns
 *  null and the press lands on nothing. Nothing failed — the request went out,
 *  the server built the PDF, the bytes arrived — so there was no error to
 *  report and no toast to explain the silence. The cashier presses it again.
 *
 *  This is the same fault, and the same shape of fault, as the anchor-click
 *  download that `downloads.tsx` was written to replace: a browser trick the
 *  shell silently declines. Six places did that one. SEVEN did this one, and
 *  the answer had already been worked out properly in exactly one of them —
 *  `components/PaperFile.tsx`, for a claim's supporting documents — where it
 *  sat inlined in a component nobody else could call. So it is here now, once.
 *
 *  WHERE THE SEVEN WERE
 *
 *    the cash office's Sheet button, twice (the page and the CashUp panel)
 *    a compliance certificate, twice (the register and a document's own page)
 *    the dosage code sheet
 *    a claim form and a claim copy, on the branch taken when no printer is
 *      routed for claims — so a till with no claim printer could neither
 *      print the form nor see it
 *
 *  WHAT IT DOES, IN EACH OF THE THREE PLACES THIS APP RUNS
 *
 *    the desktop shell   asks the machine to save the file and then asks the
 *                        machine to open it, so every kind of file opens with
 *                        whatever opens that kind of file — not only the two
 *                        a WebView can draw itself. The machine's viewer is
 *                        also its print dialogue, which is what the callers
 *                        reaching for a tab actually wanted.
 *    a browser tab       a blob URL in a tab claimed before the fetch, which
 *                        is what makes it a click and not a pop-up
 *    a browser that      says so and downloads it instead, because a blocked
 *    blocks the tab      pop-up and a broken button look identical
 */
import { useCallback } from "react";

import { api } from "./api";
import { canPrintDirect, openSaved, saveToDownloads } from "./shellPrinter";
import { useToast } from "./components/Toast";

/** What happened, in enough detail for a caller to say so.
 *
 *  `saved` is not a failure: the file is on the machine and the only thing
 *  that did not happen is the viewer opening. A caller that reports it as an
 *  error sends somebody looking for a problem that is not there, which is why
 *  this is a separate answer rather than folded into `failed`.
 */
export type Opened =
  | { how: "opened" }
  | { how: "downloaded"; why: string }
  | { how: "saved"; filename: string; folder: string }
  | { how: "failed"; why: string };

/** A tab claimed while the press is still live.
 *
 *  MUST BE CALLED SYNCHRONOUSLY FROM THE CLICK, before anything is awaited.
 *  A tab opened after an await is a pop-up as far as the browser is concerned
 *  and is blocked — which is the fault PaperFile's comment describes: "the
 *  click that would have allowed a pop-up has expired, so it was blocked and
 *  silently turned into a download".
 *
 *  Null in the desktop shell, where there is no tab to claim.
 */
export function claimATab(): Window | null {
  return canPrintDirect() ? null : window.open("", "_blank");
}

/**
 * Open bytes this code already holds.
 *
 * A plain function rather than a hook, because two of the seven callers are
 * modules and not components — `claimFormPrint.ts` has no React in it at all
 * and hands its words back for the caller to say.
 */
export async function openTheBytes(
  body: Blob, name: string, tab: Window | null, mime?: string,
): Promise<Opened> {
  /* THE TYPE IS PUT BACK ON THE BLOB WHERE THE CALLER KNOWS IT.
     A response with no content type becomes an `application/octet-stream`
     blob, which every browser downloads rather than renders — so a PDF that
     opens perfectly well arrives as a file in the downloads tray instead.
     Learnt in components/PaperFile.tsx. */
  const bytes = mime && body.type !== mime
    ? new Blob([body], { type: mime })
    : body;

  if (canPrintDirect()) {
    const saved = await saveToDownloads(name, bytes).catch(() => null);
    if (!saved) {
      return { how: "failed", why: "it could not be saved on this machine" };
    }
    if (await openSaved(saved.path).catch(() => false)) return { how: "opened" };
    return { how: "saved", filename: saved.filename, folder: saved.folder };
  }

  const url = URL.createObjectURL(bytes);
  let how: Opened;
  if (tab) {
    tab.location.href = url;
    how = { how: "opened" };
  } else {
    /* A blocked pop-up is indistinguishable from a broken link unless
       somebody says so, and the file is in hand either way — so it is
       offered as a download rather than lost, and said out loud. */
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    how = { how: "downloaded",
            why: "this browser would not open a new tab for it" };
  }
  /* Long enough for the tab to have read it, then let go: a dialog opened
     twenty times in a morning holds twenty files otherwise. And not at once —
     released immediately, Safari cancels the load it has not started. */
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return how;
}

/**
 * Fetch a document from the API and open it, saying so when it has to.
 *
 * `path` is an API path, because the API needs the session's own header and a
 * bare `href` carries none — which is why every one of these call sites was
 * fetching the bytes itself rather than linking to them.
 *
 * `said` is what to call it, in the words the person pressed the button in:
 * "that sheet", "that certificate", "the code sheet".
 */
export function useOpenDocument() {
  const toast = useToast();

  return useCallback(async (
    path: string, said: string, name?: string, mime?: string,
  ): Promise<Opened> => {
    const tab = claimATab();
    try {
      const file = await api.blob(path);
      const named = file.filename || name
        || `${said.replace(/[^\w.-]+/g, "-")}.pdf`;
      const done = await openTheBytes(file.body, named, tab, mime);
      if (done.how === "saved") {
        toast.warn(`This machine would not open ${said}, so it is in `
                   + `${done.folder} as ${done.filename}.`);
      } else if (done.how === "downloaded") {
        toast.warn(`${done.why[0].toUpperCase()}${done.why.slice(1)}, so `
                   + `${said} has been downloaded instead.`);
      } else if (done.how === "failed") {
        toast.error(`${said} could not be opened: ${done.why}.`);
      }
      return done;
    } catch (e) {
      /* THE CLAIMED TAB IS SHUT AGAIN. Left open it is a blank window with no
         address, which reads as the document having opened to nothing. */
      if (tab) tab.close();
      const why = e instanceof Error && e.message ? e.message : "";
      toast.error(why || `${said} could not be opened.`);
      return { how: "failed", why: why || "the server could not build it" };
    }
  }, [toast]);
}
