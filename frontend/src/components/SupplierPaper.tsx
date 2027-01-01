/** The paper behind a creditor's row: the page itself, openable and savable.
 *
 *  WHY THIS EXISTS, AND WHAT IT REPLACES
 *
 *  The supplier record could already say whether a document was on file, and
 *  offered two controls for it: the word "Open", drawn as
 *  `<a href="{apiBase}/api/payables/invoices/4/paper">`, and a paperclip that
 *  replaced it.
 *
 *  THE OPEN LINK HAD NEVER WORKED. An `<a href>` carries no Authorization
 *  header, so the request arrived with no bearer token and the endpoint
 *  answered 401 — measured against the running API: 401 bare, 200 with a
 *  token. The scan was on file, the row said so, and the only control
 *  offering it could not fetch it. Nobody reported it because a document that
 *  will not fetch and a document that is not there look identical from the
 *  outside. `PaperFile.tsx` opens with this exact argument about four claiming
 *  screens; the creditor side was the fifth and was never swept up.
 *
 *  So this is the claim-linking dialog's shape applied to a creditor's file,
 *  asked for in those words: "the attached invoice file should be downloadable
 *  and they should have an attached modal in the suppler detail page just like
 *  how we have it in the claim linking".
 *
 *  WHAT IT IS, NOT ONLY THAT IT EXISTS. The page is drawn beside the bill it
 *  bills for, because the question a buyer has with a wholesaler on the
 *  telephone is "is that the right invoice", and a filename has never once
 *  answered it. The same `PaperThumb` the claims side uses, fetched
 *  authenticated, so a PDF renders its first page and a photograph draws
 *  itself.
 *
 *  ONE DOCUMENT, NOT A LIST. A claim can carry several pages and this carries
 *  exactly one — `supplier_invoices.document_id` is a single column. Replacing
 *  it is normal (a better scan, the right page) and the old row stays in the
 *  store with its digest and its uploader, so what was replaced is still
 *  answerable for. The dialog says that rather than implying the old one is
 *  gone.
 */
import { useState } from "react";
import { FileArrowUp, Paperclip } from "@phosphor-icons/react";

import { api, errorText, fmtDateTime } from "../api";
import BusyButton from "./BusyButton";
import FileDrop from "./FileDrop";
import ModalClose from "./ModalClose";
import { PaperFileRow, PaperThumb, usePaperFile } from "./PaperFile";
import { useToast } from "./Toast";

export type SupplierPaperFile = {
  id: number;
  file_name: string;
  mime_type?: string;
  bytes?: number;
  at?: string | null;
  note?: string;
};

/** How big a file says it is, in the words a person uses. */
function sizeOf(bytes?: number): string {
  if (!bytes) return "size not recorded";
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function SupplierPaper({
  what, reference, path, uploadTo, paper, mayFile, onFiled, onClose,
}: {
  /** "invoice" or "receipt", in the words every sentence in here uses. */
  what: string;
  /** The invoice number or payment reference, for the dialog's own title. */
  reference: string;
  /** Where the bytes are. */
  path: string;
  /** Where a new one is posted. */
  uploadTo: string;
  /** What is on file, where anything is. */
  paper: SupplierPaperFile | null;
  mayFile: boolean;
  onFiled: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const { open, save } = usePaperFile();
  const [chosen, setChosen] = useState<File | null>(null);
  /* Bumped after a successful upload so `FileDrop` forgets the file it is
     showing. Without it the drop zone still names the page that has just been
     filed, which reads as the upload not having happened. */
  const [slot, setSlot] = useState(0);
  const [note, setNote] = useState("");

  /* The thumbnail and the two buttons both want this shape, and `path` is
     what takes them to the creditor's store rather than the claiming one. */
  const file = paper && { ...paper, path };

  async function upload() {
    if (!chosen) return;
    try {
      const form = new FormData();
      form.append("file", chosen);
      if (note.trim()) form.append("note", note.trim());
      // `api.post` sends a FormData as multipart and leaves the
      // Content-Type to the browser, which has to generate the boundary.
      await api.post(uploadTo, form);
      toast.ok(`The ${what} is on file.`);
      setChosen(null);
      setNote("");
      setSlot((n) => n + 1);
      onFiled();
    } catch (e) {
      toast.error(errorText(e, `That ${what} could not be filed.`));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide sp-modal"
           role="dialog" aria-modal="true"
           aria-label={`The paper behind ${reference}`}
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        {/* The same header band as every other dialog: what this is on the
            left, which record it is about on the right, and the corner
            control level with both. */}
        <h2 className="sp-head">
          <span className="sp-eyebrow">
            <Paperclip size={13} weight="bold" /> The {what} as they issued it
          </span>
          <span className="sp-no">{reference}</span>
        </h2>

        <div className="sp-grid">
          <section className="sp-side">
            <h4>{paper ? "Replace it" : "Put one on file"}</h4>
            <FileDrop
              key={slot}
              raw
              accept=""
              label="photograph or scan"
              hint={"A photograph, a scan, a PDF \u2014 whatever came in the "
                + "envelope."}
              maxMb={16}
              onFile={(_text, _name, file) => setChosen(file || null)}
            />
            <label className="field">
              <span>A note, if it needs one</span>
              <input value={note} maxLength={300}
                     onChange={(e) => setNote(e.target.value)}
                     placeholder="Page 2 of 2, or who handed it in" />
            </label>
            <BusyButton className="btn primary" icon={FileArrowUp}
                        onClick={upload} busyLabel={"Filing\u2026"}
                        disabled={!chosen || !mayFile}>
              File it against this {what}
            </BusyButton>
            {!mayFile && (
              <p className="muted small">
                Filing paper against a creditor is a manager's to do. You can
                open and save what is already here.
              </p>
            )}
            {paper && mayFile && (
              /* NOT A WARNING, AND NOT SILENCE EITHER. Replacing is the
                 ordinary case and the old row is kept, so this says what
                 happens rather than asking somebody to be careful. */
              <p className="muted small">
                Filing another one puts it in front. The one here now stays in
                the store with its digest and who uploaded it.
              </p>
            )}
          </section>

          <section className="sp-doc">
            {!file ? (
              <div className="empty small">
                <b>Nothing is filed against this {what}.</b>
                <p>
                  {"A query from them weeks later \u2014 \"ours says 1,240 "
                   + "and yours says 1,204\" \u2014 is settled by opening "
                   + "the page, not by re-reading the keying."}
                </p>
              </div>
            ) : (
              <article className="sp-filed">
                <PaperThumb file={file} onOpen={() => void open(file)} />
                <div className="sp-filed-body">
                  <PaperFileRow file={file} />
                  <p className="muted small">
                    {sizeOf(file.bytes)}
                    {file.at ? ` \u00b7 filed ${fmtDateTime(file.at)}` : ""}
                  </p>
                  {file.note && <p className="sp-filed-note">{file.note}</p>}
                  {/* THE DOWNLOAD, SAID AS A BUTTON AND NOT ONLY AS AN ICON.
                      `PaperFileRow` carries both as icon buttons, which is
                      right inside a dense list and not findable enough in a
                      dialog whose whole purpose is this file. */}
                  <div className="sp-filed-acts">
                    <button type="button" className="btn secondary small"
                            onClick={() => void open(file)}>
                      Open it
                    </button>
                    <button type="button" className="btn secondary small"
                            onClick={() => void save(file)}>
                      Download a copy
                    </button>
                  </div>
                </div>
              </article>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
