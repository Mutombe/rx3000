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
import { useToast } from "./Toast";

export type FiledFile = {
  id: number;
  file_name: string;
  mime_type?: string;
  bytes?: number;
};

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

/** Open it and save it, both with the session's credentials attached. */
export function usePaperFile() {
  const toast = useToast();
  const { fetchFile } = useDownloads();

  const open = useCallback(async (file: FiledFile) => {
    try {
      const got = await api.blob(`/api/claiming/documents/${file.id}/file`);
      const url = URL.createObjectURL(got.body);
      const tab = window.open(url, "_blank", "noopener,noreferrer");
      if (!tab) {
        // A blocked pop-up is indistinguishable from a broken link unless
        // somebody says so, and the file is in hand either way - so it is
        // offered as a download rather than lost.
        const link = document.createElement("a");
        link.href = url;
        link.download = file.file_name || "document";
        document.body.appendChild(link);
        link.click();
        link.remove();
      }
      // Long enough for the new tab to have read it, and then let go: a
      // modal opened twenty times in a morning holds twenty scans otherwise.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      toast.error(errorText(e, "That file could not be opened."));
    }
  }, [toast]);

  const save = useCallback(async (file: FiledFile) => {
    try {
      await fetchFile(`/api/claiming/documents/${file.id}/file?download=1`,
                      file.file_name || "document", file.file_name);
    } catch (e) {
      toast.error(errorText(e, "That file could not be saved."));
    }
  }, [fetchFile, toast]);

  return { open, save };
}

/** The page itself, where it is a photograph; its kind, where it is not. */
export function PaperThumb({ file, onOpen }:
                           { file: FiledFile; onOpen?: () => void }) {
  const [url, setUrl] = useState("");
  const [failed, setFailed] = useState(false);
  const held = useRef("");

  const drawable = isImage(file) && (file.bytes ?? 0) <= THUMB_LIMIT;

  useEffect(() => {
    let alive = true;
    if (!drawable) return;
    (async () => {
      try {
        const got = await api.blob(`/api/claiming/documents/${file.id}/file`);
        if (!alive) return;
        const made = URL.createObjectURL(got.body);
        held.current = made;
        setUrl(made);
      } catch {
        // A thumbnail that cannot be fetched is not an error worth a toast:
        // the buttons beside it still work and say what they do.
        if (alive) setFailed(true);
      }
    })();
    return () => {
      alive = false;
      if (held.current) {
        URL.revokeObjectURL(held.current);
        held.current = "";
      }
    };
  }, [file.id, drawable]);

  const Icon = isPdf(file) ? FilePdf : isImage(file) ? ImageIcon : FileText;
  const what = isPdf(file) ? "A PDF"
    : isImage(file) ? (failed ? "A photograph" : "Loading the page…")
    : "A file";

  return (
    <button type="button" className="pf-thumb" onClick={onOpen}
            aria-label={`Open ${file.file_name}`}>
      {url ? <img src={url} alt={file.file_name} />
           : <span className="pf-thumb-kind"><Icon size={20} />{what}</span>}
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
