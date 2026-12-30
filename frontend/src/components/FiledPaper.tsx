/** The document behind a row: open it, or put one there.
 *
 *  ONE CELL FOR BOTH SIDES OF A CREDITOR'S FILE. An invoice carries the
 *  paper the supplier issued; a payment carries the receipt that settled it.
 *  They are the same gesture from the person's point of view - "is it on
 *  file, and if not let me put it there" - so they are one control rather
 *  than two that drift.
 *
 *  WHY THE INPUT IS HIDDEN BEHIND A LABEL. A bare `<input type="file">` is
 *  drawn by the operating system: on Windows a grey "Choose File" button in
 *  a different typeface, which is the same reason `DateField` exists. The
 *  input is still the control - it is focusable and keyboard-operable
 *  through its label - it simply is not what is drawn.
 *
 *  IT SAYS WHAT IS MISSING IN WORDS. A cell that draws nothing where there
 *  is no document looks identical to a cell that has not loaded, and
 *  `never-a-dash-for-missing-data` is the house rule it would be breaking.
 */
import { useRef, useState } from "react";
import { FilePdf, Paperclip } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { useToast } from "./Toast";

export default function FiledPaper({
  filed, href, uploadTo, what, onFiled, disabled,
}: {
  /** Whether something is already on file. */
  filed: boolean;
  /** Where to open it. */
  href: string;
  /** Where to post a new one. */
  uploadTo: string;
  /** What it is, in the words the empty state and the toast use. */
  what: string;
  onFiled?: () => void;
  disabled?: boolean;
}) {
  const toast = useToast();
  const box = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);

  async function send(file: File) {
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      // `api.post` sends a FormData as multipart and leaves the
      // Content-Type to the browser, which has to generate the
      // boundary. See the note in api.ts.
      await api.post(uploadTo, form);
      toast.ok(`The ${what} is on file.`);
      onFiled?.();
    } catch (e) {
      toast.error(errorText(e, `That ${what} could not be filed.`));
    } finally {
      setBusy(false);
      if (box.current) box.current.value = "";
    }
  }

  return (
    <span className="fp">
      {filed ? (
        <a className="fp-open" href={href} target="_blank" rel="noreferrer">
          <FilePdf size={14} weight="fill" /> Open
        </a>
      ) : (
        <span className="muted small">Not on file</span>
      )}
      {!disabled && (
        <>
          <label className="fp-attach" title={`Attach the ${what}`}>
            <Paperclip size={13} />
            {busy ? "Filing…" : filed ? "Replace" : "Attach"}
            <input
              ref={box}
              type="file"
              className="fp-input"
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void send(file);
              }}
            />
          </label>
        </>
      )}
    </span>
  );
}
