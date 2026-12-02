/** Make the thing somebody searched for and did not find, without leaving.
 *
 *  WHAT THIS IS FOR
 *
 *  A pharmacy is halfway through a form with somebody waiting at the counter.
 *  They type the name of the wholesaler on the delivery note in their hand,
 *  the list says "No matches", and the answer the software gave was: abandon
 *  this form, go and find the screen that maintains wholesalers, add it there,
 *  come back, and start again. Every reference list in the product worked that
 *  way except allergies and chronic conditions, which have had the other
 *  answer since `TermSelect` was written, and departments and suppliers on the
 *  one product form where somebody had done it by hand.
 *
 *  A SEARCH THAT FINDS NOTHING IS THE START OF A PIECE OF WORK, and this is
 *  the piece of work, done where the search happened.
 *
 *  THE THREE THINGS THAT MAKE IT WORTH HAVING
 *
 *  1. It asks for what the record cannot be written without, and nothing else.
 *     A driver needs a name and a telephone number, because half of what a
 *     driver record is for is ringing them; it does not need a licence number
 *     to exist. Whatever else that record carries is added later on its own
 *     screen, which still exists and is still where the full form lives.
 *
 *  2. The modal shuts on the press. Not when the server answers — on the
 *     press. The focus goes back to the field it was searched in and that
 *     field already reads as though the choice were made, which is `Select`'s
 *     half of this and is written up there. The write runs behind it while
 *     the next three fields are being filled in.
 *
 *  3. The new row is held here until the caller's own list catches up. A page
 *     that reloads its suppliers after a write would, for the second between
 *     the two, show a field settled on an id that is not in its options —
 *     which draws as the placeholder, so the field somebody just filled in
 *     appears to empty itself. `with()` is what prevents that.
 *
 *  ONE PROMISE, NOT TWO
 *
 *  `Select` awaits exactly one thing and shows what was typed until it
 *  settles. So the promise this hands back is resolved by the WRITE — by the
 *  new row's value when it lands, by nothing when it fails, and by nothing
 *  when the modal is cancelled. The modal closing is not what settles it,
 *  which is the whole reason the field can go on saying "adding" after the
 *  modal has gone.
 *
 *  WHAT IT WILL NOT DO
 *
 *  Invent a record that has to be right. A funder's scheme code, a chart of
 *  accounts entry, a user and the permissions behind them: each of those is a
 *  decision with consequences somewhere else, and a half-made one is worse
 *  than the walk to the screen that makes it properly. The rule is that this
 *  is for lists a pharmacy owns and can safely extend by naming a thing.
 */
import { useCallback, useRef, useState } from "react";
import type { ReactNode } from "react";

import { api, errorText } from "../api";
import ModalClose from "../components/ModalClose";
import { useToast } from "../components/Toast";
import type { Option } from "../components/Select";
import InfoHint from "../components/InfoHint";

/** One thing asked for in the modal. The first is prefilled with what was
 *  typed into the search box, because that is what the person already said. */
export interface JitField {
  key: string;
  label: string;
  /** Refused, in words, when it is left empty. */
  required?: boolean;
  kind?: "text" | "tel" | "email" | "number";
  placeholder?: string;
  /** Under the box, where the reason it is asked for is not obvious. */
  hint?: string;
  /** What it starts as, for a field that is not the one that was typed. */
  value?: string;
}

export interface JitAdd {
  /** Hand to `Select` as `onCreate`. */
  onCreate: (typed: string) => Promise<string | void>;
  /** Hand to `Select` as `createLabel`. */
  label: (typed: string) => string;
  /** Wrap the caller's own options, so a row made a second ago is in the list
   *  even if the caller has not reloaded yet. */
  with: (options: Option[]) => Option[];
  /** Render once, anywhere in the caller's tree. */
  modal: ReactNode;
}

export function useJitAdd<T>({
  noun, path, fields, option, body, after, article = "a",
}: {
  /** What the thing is called, in the words the person would use:
   *  "wholesaler", "department", "driver". It is used in the offer, in the
   *  heading and in what is said afterwards, so one word gets all three
   *  right and they cannot drift apart. */
  noun: string;
  /** Where it is written. */
  path: string;
  /** What has to be asked for. The first takes what was typed. */
  fields: JitField[];
  /** The new row as the list shows it. */
  option: (made: T) => Option;
  /** The request body, from what was filled in. Defaults to the fields as
   *  they stand, which is right for a list whose create takes exactly them. */
  body?: (values: Record<string, string>) => unknown;
  /** The caller's own reload, so the rest of its screen catches up. Not
   *  awaited: the field has already settled and a list refreshing behind it
   *  is not something anybody is waiting for. */
  /** WIDENED TO CARRY WHAT WAS MADE. It took no argument, so a caller could
   *  only reload a list - fine for a screen whose supplier picker is just a
   *  picker, and not enough for goods receiving, where creating the supplier
   *  is the same request that OPENS the delivery and the reply carries the
   *  receipt and its standing. Every existing caller passes `() => …`, which
   *  is assignable to this, so none of the ten had to change. */
  after?: (made: T) => void;
  /** "a" or "an", for the offer. One word, said once. */
  article?: string;
}): JitAdd {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [failed, setFailed] = useState("");
  /** Rows made in this session. See `with`. */
  const [made, setMade] = useState<Option[]>([]);
  /** Settles the one promise `Select` is waiting on. Held in a ref because
   *  what settles it happens in a later render than the one that made it. */
  const settle = useRef<((value: string | void) => void) | null>(null);

  const first = fields[0]?.key ?? "name";

  function finish(answer?: string) {
    const done = settle.current;
    settle.current = null;
    done?.(answer);
  }

  function cancel() {
    setOpen(false);
    finish();
  }

  /** The action button. Shuts first, writes second — the order is the point. */
  function make() {
    const missing = fields.find(
      (f) => f.required && !(values[f.key] || "").trim());
    if (missing) {
      setFailed(`${missing.label} is needed before this can be saved.`);
      return;
    }
    const filled = Object.fromEntries(
      Object.entries(values).map(([k, v]) => [k, v.trim()]));
    const named = filled[first] || "";

    // GONE. Everything below happens while the person is already typing into
    // the next field, and the field they came from is showing `named`.
    setOpen(false);

    api.post<T>(path, body ? body(filled) : filled)
      .then((row) => {
        const fresh = option(row);
        setMade((all) => (all.some((o) => o.value === fresh.value)
          ? all : [...all, fresh]));
        toast.ok(`${fresh.label} is on the ${noun} list now.`);
        after?.(row);
        finish(fresh.value);
      })
      .catch((err) => {
        // The field goes back to what it was. Said out loud, because a value
        // that silently did not save is one somebody will swear they entered.
        toast.error(errorText(
          err, `${named} could not be added as ${article} ${noun}.`));
        finish();
      });
  }

  const onCreate = useCallback((typed: string) => {
    setFailed("");
    setValues(Object.fromEntries(fields.map((f, at) => [
      f.key, at === 0 ? typed : (f.value ?? ""),
    ])));
    setOpen(true);
    return new Promise<string | void>((resolve) => {
      // A second offer while one is still running would strand the first
      // field on "adding" for ever, so the older one is let go first.
      settle.current?.();
      settle.current = resolve;
    });
  }, [fields]);

  const label = useCallback(
    (typed: string) => `Add "${typed}" as ${article} ${noun}`,
    [article, noun]);

  const merge = useCallback((options: Option[]) => {
    if (!made.length) return options;
    const known = new Set(options.map((o) => o.value));
    return [...options, ...made.filter((o) => !known.has(o.value))];
  }, [made]);

  /* The first box worth typing in: the first required one still empty, or
     else the name itself. A driver searched by name opens with the cursor in
     the telephone box, which is the only thing still being asked for; a list
     that needs nothing but a name opens on the name already typed, so Enter
     saves without anything being touched. */
  const focusAt = Math.max(0, fields.findIndex(
    (f) => f.required && !(values[f.key] || "").trim()));

  const modal: ReactNode = !open ? null : (
    /* The press on the backdrop is stopped here as well as handled. This is
       rendered inside whatever was already on screen, and several of those
       are themselves dialogs that close when their own backdrop is pressed -
       a cancel of this one must not also throw away the form behind it. */
    <div className="modal-backdrop"
         onClick={(e) => { e.stopPropagation(); cancel(); }}>
      <div className="modal modal-narrow jit-modal" role="dialog" aria-modal="true"
           aria-label={`Add ${article} ${noun}`}
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={cancel} />
        {/* An h2 because that is the dialog heading this product
            draws: sticky, bled to the edges, with the sentence
            under it belonging to the header. See styles.css. */}
        <h2>Add {article} {noun}
          <InfoHint>
            Only what the record cannot be written without. The rest is on its
            own screen whenever you get to it.
          </InfoHint>
        </h2>
        {failed && <div className="alert error">{failed}</div>}
        {fields.map((f, at) => (
          <label className="field" key={f.key}>
            <span>
              {f.label}
              {f.required && <em className="jit-must">needed</em>}
            </span>
            <input
              autoFocus={at === focusAt}
              type={f.kind || "text"}
              value={values[f.key] ?? ""}
              placeholder={f.placeholder}
              onChange={(e) => setValues(
                (v) => ({ ...v, [f.key]: e.target.value }))}
              onKeyDown={(e) => {
                // Stopped as well as handled, for the same reason the
                // backdrop is: Escape must close this and not the dialog
                // this one was opened from.
                if (e.key === "Enter") {
                  e.preventDefault(); e.stopPropagation(); make();
                }
                if (e.key === "Escape") {
                  e.preventDefault(); e.stopPropagation(); cancel();
                }
              }}
            />
            {f.hint && <small className="muted">{f.hint}</small>}
          </label>
        ))}
        <div className="modal-actions">
          <button type="button" className="btn primary" onClick={make}>
            Add {noun}
          </button>
        </div>
      </div>
    </div>
  );

  return { onCreate, label, with: merge, modal };
}

export default useJitAdd;
