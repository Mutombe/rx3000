/** The file behind a filed document: looked at, or taken away.
 *
 *  WHY THIS EXISTS
 *
 *  Four screens drew the same link — `<a href="/api/claiming/documents/3/file">`
 *  — and not one of them could ever have worked. Two reasons, either of them
 *  fatal:
 *
 *    the address is relative, so it resolves against whatever is serving the
 *    page. In the till that is the desktop shell and in development it is the
 *    preview server on 5180; the API is somewhere else entirely, and the
 *    browser asks a host that has never heard of the claim;
 *
 *    and an `<a href>` carries no Authorization header. The request arrives
 *    with no bearer token, so `TenancyMiddleware` has no pharmacy to put the
 *    request in, every query is narrowed to rows belonging to nobody, and the
 *    endpoint answers "That document is not on file" about a document that is
 *    on file. The scan is there; the link is a dead end.
 *
 *  `api.blob` is the thing that was wanted all along: an ordinary authenticated
 *  fetch that happens to return bytes. The file comes back, becomes an object
 *  URL, and is either shown or saved.
 *
 *  WHY A THUMBNAIL AND NOT A LINK
 *
 *  The question a dispenser has about a filed prescription is "is that the
 *  right page" — asked while a funder is on the telephone. A filename cannot
 *  answer it. A photograph of the page answers it in the time it takes to look
 *  at it, which is why an image is drawn where there is one and a PDF offers to
 *  open itself rather than pretending to be a picture.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowSquareOut, DownloadSimple, FilePdf, FileText, Image as ImageIcon }
  from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { useDownloads } from "../downloads";
import { canPrintDirect, openSaved, saveToDownloads } from "../shellPrinter";
import { Block } from "./Skeleton";
import { useToast } from "./Toast";
import { useOpenDocument } from "../openDocument";

export type FiledFile = {
  id: number;
  file_name: string;
  mime_type?: string;
  bytes?: number;
  /** Where the bytes are, when they are not a claiming document.
   *
   *  THE SAME ARGUMENT THIS FILE OPENS WITH, MADE ABOUT A SECOND STORE.
   *  Everything above is about `/api/claiming/documents/{id}/file`, because
   *  that is the only place this was first asked to read from. A creditor's
   *  paperwork lives behind `/api/payables/invoices/{id}/paper` and
   *  `/api/payables/payments/{id}/receipt`, and `SupplierDetail` drew exactly
   *  the dead `<a href>` described above for both of them - an absolute URL
   *  with no Authorization header on it. Measured against the running API:
   *  401 without a bearer token, 200 with one. The scan was on file and the
   *  only control offering it could never have fetched it.
   *
   *  So the path is a property of the file rather than a constant in here,
   *  and every screen that files paper gets the authenticated fetch, the
   *  shell's save-then-open and the thumbnail, instead of re-deriving a link
   *  that cannot work. Left out, it is the claiming path as before. */
  path?: string;
};

/** Where to fetch a filed document's bytes from. */
function where(file: FiledFile): string {
  return file.path || `/api/claiming/documents/${file.id}/file`;
}

const AN_IMAGE = /^image\//i;
const A_PDF = /pdf/i;

/** How big a thumbnail is worth fetching. A scan of a prescription is a
 *  photograph from a phone and runs to a few megabytes; above this the file is
 *  offered rather than drawn, because the dispenser is on a Zimbabwean mobile
 *  connection and a thumbnail that takes nine seconds has answered nothing. */
const THUMB_LIMIT = 6 * 1024 * 1024;

export function isImage(file: FiledFile): boolean {
  return AN_IMAGE.test(file.mime_type || "")
    || /\.(jpe?g|png|gif|webp|bmp|heic)$/i.test(file.file_name || "");
}

export function isPdf(file: FiledFile): boolean {
  return A_PDF.test(file.mime_type || "")
    || /\.pdf$/i.test(file.file_name || "");
}

/** What a filename says its type is, for when the server did not say.
 *
 *  A blob with no type is `application/octet-stream`, and every browser
 *  downloads one of those rather than drawing it - so a scan that would have
 *  opened perfectly well lands in the downloads tray instead. The extension is
 *  the only other evidence there is.
 *
 *  Deliberately short. These are the kinds a pharmacy is actually handed; a
 *  type this does not know is not a failure, it is handled by the machine's
 *  own idea of what opens it.
 */
const BY_EXTENSION: Record<string, string> = {
  pdf: "application/pdf",
  jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif",
  webp: "image/webp", bmp: "image/bmp", heic: "image/heic", tif: "image/tiff",
  tiff: "image/tiff",
  txt: "text/plain", csv: "text/csv", html: "text/html",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xls: "application/vnd.ms-excel",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
};

export function typeFromName(name?: string): string {
  const end = (name || "").split(".").pop()?.toLowerCase() || "";
  return BY_EXTENSION[end] || "";
}

/** Open it and save it, both with the session's credentials attached. */
export function usePaperFile() {
  const toast = useToast();
  const openDocument = useOpenDocument();
  const { fetchFile } = useDownloads();

  /** Open it, whatever it is, wherever this is running.
   *
   *  THE OLD ONE COULD NOT WORK IN EITHER PLACE, for two different reasons.
   *
   *  In the desktop shell there is no second tab: `window.open` returns null
   *  and the press did nothing at all, which is what "the open button does
   *  not work" was. So the shell writes the file down and asks the machine to
   *  open it, which also means every kind of file opens - a Word document in
   *  Word, a photograph in the picture viewer - instead of only the two a
   *  WebView can draw. A pharmacy files whatever the patient handed over.
   *
   *  In a browser the fetch has to finish before there is anything to open,
   *  and by then the click that would have allowed a pop-up has expired, so
   *  it was blocked and silently turned into a download. The tab is now
   *  claimed first, while the press is still live, and the bytes are put into
   *  it when they arrive.
   *
   *  AND THE TYPE IS PUT BACK ON THE BLOB. A response with no content type
   *  becomes an `application/octet-stream` blob, which every browser downloads
   *  rather than renders - so a PDF that opens perfectly well arrives as a
   *  file in the downloads tray. Where the server did not say, the filename
   *  does.
   */
  const open = useCallback((file: FiledFile) => {
    /* ALL OF THIS NOW LIVES IN openDocument.ts, which is where it should have
       been: the claimed tab, the shell's save-then-open, the type put back on
       the blob and the blocked-pop-up fallback were worked out here and then
       inlined here, so four other places in the product went on calling
       `window.open` on a blob URL and quietly doing nothing in the desktop
       shell. One of them was the cash office's Sheet button. */
    return openDocument(
      where(file),
      "that file",
      file.file_name || "document",
      file.mime_type || typeFromName(file.file_name) || undefined,
    );
  }, [openDocument]);

  const save = useCallback(async (file: FiledFile) => {
    try {
      await fetchFile(`${where(file)}${where(file).includes("?") ? "&" : "?"}download=1`,
                      file.file_name || "document", file.file_name);
    } catch (e) {
      toast.error(errorText(e, "That file could not be saved."));
    }
  }, [fetchFile, toast]);

  return { open, save };
}

/** The page itself, where it can be drawn; what it is and why not, where it
 *  cannot.
 *
 *  A PDF IS DRAWN TOO. A scanned prescription arrives as a PDF about as often
 *  as it arrives as a photograph, and this used to answer both with a grey
 *  icon reading "A PDF" - which looks exactly like a picture that failed to
 *  load, next to a picture that failed to load, with nothing to tell them
 *  apart. The browser here renders PDFs natively, so the first page is shown
 *  the same way a photograph is and the question "is that the right page" is
 *  answered by looking.
 *
 *  AND EVERY WAY OF NOT HAVING A PICTURE SAYS WHICH ONE IT IS. Fetching,
 *  fetched-but-unreadable, too large to be worth fetching, and a kind nothing
 *  can draw are four different facts, and the only one that used to be
 *  distinguishable was the last. An `<img>` whose bytes will not decode fails
 *  silently and draws the browser's own broken-image mark; `onError` is what
 *  turns that into a sentence.
 */
export function PaperThumb({ file, onOpen }:
                           { file: FiledFile; onOpen?: () => void }) {
  const [url, setUrl] = useState("");
  const [state, setState] =
    useState<"waiting" | "loading" | "shown" | "failed">("waiting");
  const held = useRef("");

  const picture = isImage(file);
  const pdf = isPdf(file);
  const tooBig = (file.bytes ?? 0) > THUMB_LIMIT;
  const drawable = (picture || pdf) && !tooBig;

  useEffect(() => {
    let alive = true;
    if (!drawable) {
      setState("waiting");
      return;
    }
    setState("loading");
    (async () => {
      try {
        const got = await api.blob(where(file));
        if (!alive) return;
        const made = URL.createObjectURL(got.body);
        held.current = made;
        setUrl(made);
        setState("shown");
      } catch {
        // A thumbnail that cannot be fetched is not an error worth a toast:
        // the buttons beside it still work and say what they do.
        if (alive) setState("failed");
      }
    })();
    return () => {
      alive = false;
      if (held.current) {
        URL.revokeObjectURL(held.current);
        held.current = "";
      }
    };
    /* `file.path` is in the list because two documents can share an id across
       two stores: invoice 4's paper and claiming document 4 are different
       files. Keyed on the id alone, moving between them would have shown the
       first one's thumbnail against the second one's name. */
  }, [file.id, file.path, drawable]);

  const Icon = pdf ? FilePdf : picture ? ImageIcon : FileText;
  const what = state === "failed" ? "Will not open here"
    : tooBig ? "Too large to show"
    : pdf ? "A PDF"
    : picture ? "A photograph"
    : "A file";

  const drawn = state === "shown" && url;

  return (
    <button type="button" className="pf-thumb" onClick={onOpen}
            title={`Open ${file.file_name}`}
            aria-label={`Open ${file.file_name}`}>
      {drawn && picture && (
        <img src={url} alt={file.file_name}
             onError={() => setState("failed")} />
      )}
      {/* THE EMBED TAKES NO CLICKS - see `.pf-thumb embed` in the stylesheet.
          A PDF viewer inside a button swallows the press otherwise, and the
          one thing anybody wants to do with a thumbnail is open it. */}
      {drawn && !picture && pdf && (
        <embed className="pf-thumb-pdf" type="application/pdf"
               src={`${url}#toolbar=0&navpanes=0&scrollbar=0&view=FitH`} />
      )}
      {/* THE PAGE ARRIVING, DRAWN AS THE PAGE. It said "Loading…" in grey
          type in the middle of a 132x164 box, which is a label where a
          picture is about to be - and the box then filled edge to edge and
          the words vanished. The ghost is the same box, so the only thing
          that changes when the scan arrives is what is in it. */}
      {!drawn && state === "loading" && (
        <Block w="100%" h="100%" round="sm" className="pf-thumb-ghost" />
      )}
      {!drawn && state !== "loading" && (
        <span className="pf-thumb-kind"><Icon size={20} />{what}</span>
      )}
    </button>
  );
}

/** A filed document's name, with the two things anybody wants to do to it. */
export function PaperFileRow({ file }: { file: FiledFile }) {
  const { open, save } = usePaperFile();
  return (
    <span className="pf-row">
      <button type="button" className="pf-name" onClick={() => open(file)}
              title={file.file_name}>
        {file.file_name}
      </button>
      <span className="pf-acts">
        <button type="button" className="icon-btn" title="Open it"
                aria-label={`Open ${file.file_name}`} onClick={() => open(file)}>
          <ArrowSquareOut size={14} />
        </button>
        <button type="button" className="icon-btn" title="Save a copy"
                aria-label={`Save ${file.file_name}`} onClick={() => save(file)}>
          <DownloadSimple size={14} />
        </button>
      </span>
    </span>
  );
}
