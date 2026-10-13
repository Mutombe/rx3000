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
 *  is the same gesture made available to every record page and every table,
 *  through the frames they all share.
 *
 *  TWO WAYS TO SAY WHAT A FACT IS, AND ONE OF THEM IS BETTER
 *
 *  `change` names the record and the field and lets the server answer the rest
 *  — what it is called, which control fits, whether this person may change it
 *  at all. That is the one to use. See `editable.ts` for why the browser is
 *  not the place to decide any of those.
 *
 *  `edit` is the older form, where the caller states all of it and provides
 *  the save itself. It stays for the facts that are not plain columns on a
 *  record — a scheme's contact number behind its own endpoint, a value that
 *  three other things have to be recalculated from. A page that can use
 *  `change` should.
 *
 *  WHAT IT WILL NOT DO
 *
 *  Invent an editor. The kind of fact decides the control — a line of text, a
 *  number, a date, a choice from a list, a vocabulary. A fact that needs a
 *  control nobody has written yet is not quietly turned into a text box,
 *  because a text box over a lookup is how "Penicilin" with one L gets saved
 *  against an allergy check.
 *
 *  And it will not pretend. If the save fails the old value stays on screen and
 *  the failure is said out loud, because a value that silently did not save is
 *  one somebody will swear they changed.
 */
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { PencilSimpleLine } from "@phosphor-icons/react";
import { errorText } from "../api";
import { useChange, type Change } from "../editable";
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
  /** What the fact is for, where its name does not say. Added to the hover,
   *  which is where somebody looks when they are not sure what they are about
   *  to change. */
  note?: string;
  /** Keep it. Throwing reports a failure; the old value stays on screen.
   *
   *  A returned sentence is what gets said. The server's own wording names the
   *  record and the new value — "Nomsa Dube: telephone number is now +263 77
   *  911 6611" — where this component can only manage "Telephone number
   *  saved", which is true of every save and says nothing about this one.
   *
   *  Left out where `refuse` is given: a fact that cannot be changed has no
   *  save, and requiring one meant six pages carrying a function written only
   *  to satisfy a type and guaranteed never to run. */
  save?: (value: string) => Promise<void | string>;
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

export default function JitValue({ edit, change, children, mono, cell }: {
  /** The caller states the fact and owns the save. */
  edit?: Editable;
  /** The server states the fact. Preferred — see the note above. */
  change?: Change;
  children: ReactNode;
  mono?: boolean;
  /** Inside a table cell.
   *
   *  The pencil moves out of the text flow and sits over the right edge of the
   *  cell. Inline, it costs every cell in the column fifteen pixels of width
   *  whether or not anybody ever hovers it, and these tables lay out at a
   *  fixed width — fifteen pixels is the difference between a bin location
   *  reading "B12-04" and reading "B12-0…" on every row. */
  cell?: boolean;
}) {
  const toast = useToast();
  const fromServer = useChange(change);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const fact = edit ?? fromServer;

  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus();
  }, [open]);

  if (!fact) return <>{children}</>;

  if (fact.refuse) {
    /* In a table, nothing is drawn on it.
       The dotted underline says "this one is finished, ask why" on a header
       where it is the exception. Down a column of fifty rows it is fifty
       statements of the same rule, and the rule belongs to the column rather
       than to any row in it. The reason is still there on a hover. */
    return cell
      ? <span title={fact.refuse}>{children}</span>
      : <span className="jit-fixed" title={fact.refuse}>{children}</span>;
  }

  async function keep(value: string) {
    setOpen(false);
    if (value === fact!.current) return;
    if (!fact!.save) return;
    setSaving(true);
    try {
      const said = await fact!.save(value);
      toast.ok(typeof said === "string" && said
        ? said : `${fact!.label} saved.`);
    } catch (e) {
      toast.error(errorText(e, `${fact!.label} could not be saved. `
        + `It is unchanged.`));
    } finally {
      setSaving(false);
    }
  }

  function start() {
    fact!.onOpen?.();
    setDraft(fact!.current);
    setOpen(true);
  }

  if (open) {
    if (fact.kind === "select") {
      return (
        <Select value={draft} options={fact.options ?? []} searchable
                ariaLabel={fact.label} openOnMount
                onDismiss={() => setOpen(false)}
                onChange={(v) => void keep(v)} />
      );
    }
    if (fact.kind === "terms") {
      return (
        <TermSelect kind={fact.vocabulary ?? "allergy"} value={draft}
                    onChange={(v) => void keep(v)} />
      );
    }
    return (
      <input ref={inputRef} className="pt-edit" aria-label={fact.label}
             type={fact.kind ?? "text"}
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
    <span className={`pt-typeable jit-value${cell ? " jit-cell" : ""}`
                     + `${mono ? " mono" : ""}`}
          title={`Double-click to change the ${fact.label.toLowerCase()}`
                 + (fact.note ? `. ${fact.note}` : "")}
          onDoubleClick={start}>
      {children}
      {saving
        ? <span className="jit-saving" aria-live="polite"> saving…</span>
        : <button type="button" className="jit-pen" tabIndex={-1}
                  aria-label={`Change the ${fact.label.toLowerCase()}`}
                  /* The pencil carries the sentence as well as the wrapper,
                     because the wrapper's often loses. A table cell clips its
                     text and puts the whole value in a `title` of its own, and
                     the innermost title is the one the browser shows, so on
                     every clipping cell the explanation was being swallowed by
                     a tooltip repeating the value already on screen. */
                  title={`Change the ${fact.label.toLowerCase()}`
                         + (fact.note ? `. ${fact.note}` : "")}
                  onClick={start}>
            <PencilSimpleLine size={11} />
          </button>}
    </span>
  );
}

