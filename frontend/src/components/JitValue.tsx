/** Change a fact where you are reading it, instead of going to find a form.
 *
 *  WHY THIS EXISTS
 *
 *  To correct a patient's telephone number you went: back to the list, search
 *  for them again, click Edit, find the field in a form of thirty, save, and
 *  navigate back to where you already were. Six steps and two page loads to
 *  change eleven digits that the person was reading on the screen in front of
 *  them. Every detail page in this product worked that way, and a pharmacy
 *  corrects something on nearly every record it opens.
 *
 *  So: double-click the value, change it, Enter. The dispensary's patient card
 *  already worked like this and it was the fastest screen in the product; this
 *  is the same gesture made available to every record page, through the frame
 *  they all share.
 *
 *  WHAT IT WILL NOT DO
 *
 *  Invent an editor. The caller says what KIND of fact it is and this renders
 *  the control that fits — a line of text, a number, a date, a choice from a
 *  list, a vocabulary. A fact that needs a control nobody has written yet is
 *  not quietly turned into a text box, because a text box over a lookup is how
 *  "Penicilin" with one L gets saved against an allergy check.
 *
 *  And it will not pretend. If the save fails the old value stays on screen and
 *  the failure is said out loud, because a value that silently did not save is
 *  one somebody will swear they changed.
 */
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { PencilSimpleLine } from "@phosphor-icons/react";
import { errorText } from "../api";
import Select, { type Option } from "./Select";
import TermSelect from "./TermSelect";
import { useToast } from "./Toast";

/** How a fact is changed. The caller picks; this never guesses. */
export interface Editable {
  /** What to call it when reporting that it saved. */
  label: string;
  /** The value as the editor should receive it, which is not always the value
   *  as it is SHOWN: a date shows as "14 Mar 1984" and edits as "1984-03-14",
   *  a scheme shows as a name and edits as an id. */
  current: string;
  kind?: "text" | "tel" | "email" | "date" | "number" | "select" | "terms";
  /** For `select`. */
  options?: Option[];
  /** For `terms` — "allergy", "condition". */
  vocabulary?: string;
  /** Keep it. Throwing reports a failure; the old value stays on screen.
   *
   *  Left out where `refuse` is given: a fact that cannot be changed has no
   *  save, and requiring one meant six pages carrying a function written only
   *  to satisfy a type and guaranteed never to run. */
  save?: (value: string) => Promise<void>;
  /** Called the moment somebody starts editing, before the control is shown.
   *
   *  For the lists that back a choice. A scheme list, a prescriber list, a
   *  branch list: fetching those when the PAGE loads makes every visit pay for
   *  a control most visits never open, and fetching them inside the control
   *  means writing the same effect into every caller. */
  onOpen?: () => void;
  /** Say no, with a reason somebody can act on.
   *
   *  A dispensed script's quantity is not editable because it has left the
   *  building, and the useful thing to say is that — not to leave a value
   *  looking editable and refuse on save, and not to leave it looking dead
   *  with no explanation of which of the two it is. */
  refuse?: string;
}

export default function JitValue({ edit, children, mono }: {
  edit?: Editable;
  children: ReactNode;
  mono?: boolean;
}) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus();
  }, [open]);

  if (!edit) return <>{children}</>;

  if (edit.refuse) {
    return (
      <span className="jit-fixed" title={edit.refuse}>{children}</span>
    );
  }

  async function keep(value: string) {
    setOpen(false);
    if (value === edit!.current) return;
    if (!edit!.save) return;
    setSaving(true);
    try {
      await edit!.save(value);
      toast.ok(`${edit!.label} saved.`);
    } catch (e) {
      toast.error(errorText(e, `${edit!.label} could not be saved. `
        + `It is unchanged.`));
    } finally {
      setSaving(false);
    }
  }

  function start() {
    edit!.onOpen?.();
    setDraft(edit!.current);
    setOpen(true);
  }

  if (open) {
    if (edit.kind === "select") {
      return (
        <Select value={draft} options={edit.options ?? []} searchable
                ariaLabel={edit.label}
                onChange={(v) => void keep(v)} />
      );
    }
    if (edit.kind === "terms") {
      return (
        <TermSelect kind={edit.vocabulary ?? "allergy"} value={draft}
                    onChange={(v) => void keep(v)} />
      );
    }
    return (
      <input ref={inputRef} className="pt-edit" aria-label={edit.label}
             type={edit.kind ?? "text"}
             value={draft}
             onChange={(e) => setDraft(e.target.value)}
             onBlur={() => void keep(draft.trim())}
             onKeyDown={(e) => {
               if (e.key === "Enter") { e.preventDefault(); void keep(draft.trim()); }
               if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
             }} />
    );
  }

  return (
    <span className={`pt-typeable jit-value${mono ? " mono" : ""}`}
          title={`Double-click to change the ${edit.label.toLowerCase()}`}
          onDoubleClick={start}>
      {children}
      {saving
        ? <span className="jit-saving" aria-live="polite"> saving…</span>
        : <button type="button" className="jit-pen" tabIndex={-1}
                  aria-label={`Change the ${edit.label.toLowerCase()}`}
                  onClick={start}>
            <PencilSimpleLine size={11} />
          </button>}
    </span>
  );
}
