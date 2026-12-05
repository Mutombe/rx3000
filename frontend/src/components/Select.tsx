/** Folding dropdown.
 *
 *  A native <select> cannot be styled consistently across browsers, cannot show
 *  a description under an option, and on Windows renders a system list that
 *  ignores the design system entirely. This replaces it.
 *
 *  It is deliberately guarded: the trigger is exactly one control height, the
 *  panel matches the trigger width, and long lists become searchable rather
 *  than growing without bound. Pages choose options — never sizes.
 *
 *  Keyboard: ↑/↓ move, Enter/Space select, Esc closes, Home/End jump, typing
 *  filters once the list is searchable.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  CaretDown,
  Check,
  Plus,
  X,
} from "@phosphor-icons/react";

export interface Option {
  value: string;
  label: string;
  /** Secondary line, e.g. a role or a code. */
  hint?: string;
  disabled?: boolean;
  /** Optional grouping header this option sits under. */
  group?: string;
  /** The mark this option's own thing carries — a wallet's logo, a card
   *  network's. Drawn beside the label, and beside the chosen value once the
   *  list is closed, so the mark is wherever the thing it names is.
   *
   *  Deliberately a plain `{src, name}` and not the payment type: a generic
   *  control that imports a payment module is a generic control no longer.
   */
  mark?: { src: string; name: string };
  /** Words this option should be FOUND by without them being shown.
   *
   *  A medical aid picker offers one entry per society, and a society stands
   *  for several of the pharmacy's own scheme rows - "Cellmed" covers
   *  "Cellmed Usd Manual", "Cellmed Zwl Manual" and "Cellmed Cmed
   *  Biometric", whose fund is their Cellmed Zesa Group. A dispenser who has
   *  typed "Zesa" for two years must still land on it, and was reported
   *  failing to:
   *
   *      "I was looking for CellMed Zesa and i couldnt see it in the
   *      dropdown ... we dont want to mislead the pharmacists"
   *
   *  Putting those names in `hint` would find them and print six rows of
   *  noise under every entry. This is matched and never drawn.
   */
  search?: string;
}

const SEARCH_THRESHOLD = 8;

export default function Select({
  value, onChange, options, placeholder = "Select…", disabled,
  searchable, clearable, id, invalid, ariaLabel, openOnMount, onDismiss,
  onCreate, createLabel,
}: {
  value: string;
  onChange: (value: string) => void;
  options: Option[];
  placeholder?: string;
  disabled?: boolean;
  searchable?: boolean;
  clearable?: boolean;
  id?: string;
  invalid?: boolean;
  ariaLabel?: string;
  /** Open the list as soon as this appears.
   *
   *  For a chooser that was summoned rather than filled in. Double-clicking a
   *  value to change it put a CLOSED select where the value had been, so the
   *  one gesture became two: open the editor, then open the editor's list. A
   *  control that is on a form from the start must stay shut -- a page of
   *  seven selects all hanging open is not a form. */
  openOnMount?: boolean;
  /** The list was closed without a choice being made.
   *
   *  Only meaningful with `openOnMount`: a chooser that was summoned to change
   *  one value has nowhere to go once it is dismissed, and leaving a closed
   *  select sitting where the value used to be is a screen that cannot get
   *  back to what it was showing a moment ago. */
  onDismiss?: () => void;
  /** Make the thing somebody searched for and did not find.
   *
   *  A SEARCH THAT FINDS NOTHING IS THE START OF A PIECE OF WORK.
   *
   *  "No matches" is the end of the road on a list a pharmacy is supposed to
   *  own. A supplier that is not on it, a department nobody has created yet:
   *  the person is holding the delivery note, they know what it is called,
   *  and the answer was to abandon the form they were halfway through, find
   *  the screen that maintains that list, add it there, come back and start
   *  again. `TermSelect` has offered the other answer for allergies and
   *  conditions since it was written; every other list offered the dead end.
   *
   *  Given this, the panel's last row offers to add what was typed. The
   *  caller does the writing and decides what "add" means; this asks the
   *  question at the one moment it is worth asking.
   *
   *  Return the new option's value and the field settles on it. Return
   *  nothing and the field is left as it was - the caller has already said
   *  why, and a select that quietly chose something would be worse. */
  onCreate?: (typed: string) => Promise<string | void> | string | void;
  /** What the offer says, where "Add …" is not the word for it. */
  createLabel?: (typed: string) => string;
}) {
  const [open, setOpen] = useState(Boolean(openOnMount));
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  /** Which press is the current one, and what this field last put there
   *  itself. Both are refs: they are read after an await, where the closure's
   *  copy is the one from before it. */
  const made = useRef(0);
  const ours = useRef("");
  /** What is being added right now, shown on the trigger while it is being
   *  written. See `make` — this is the whole of the optimistic half. */
  const [pending, setPending] = useState("");
  const [rect, setRect] = useState<{
    top: number; left: number; width: number; above: boolean;
    /** How much room there is to the right before the window edge. */
    room: number;
  } | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  /** The value as it stands now, for `make` to read after its await. Read
   *  through a ref because the closure captured the value as it was when the
   *  row was pressed, and the point is to notice that it has moved. */
  const valueRef = useRef(value);
  valueRef.current = value;
  const panelRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const showSearch = searchable ?? options.length >= SEARCH_THRESHOLD;
  const selected = options.find((o) => o.value === value) ?? null;

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter((o) =>
      o.label.toLowerCase().includes(q)
      || (o.hint ?? "").toLowerCase().includes(q)
      // The names an option stands for, which are not on screen.
      || (o.search ?? "").toLowerCase().includes(q));
  }, [options, query]);

  /** What the search found nothing for, where this list can be added to.
   *
   *  Offered only when the list is searchable, something was typed, nothing
   *  matched it, and nothing on the list is already called that - an "Add
   *  Cipla" under a row that says Cipla is a way to end up with two. */
  const typed = query.trim();
  const offer = (onCreate && showSearch && typed && visible.length === 0
                 && !options.some((o) => o.label.trim().toLowerCase()
                                          === typed.toLowerCase()))
    ? typed : "";

  /** Make it, close, and settle on it when the server names it.
   *
   *  THE LIST CLOSES ON THE PRESS AND THE FIELD ALREADY READS AS DONE. The
   *  person is halfway through a form with somebody waiting; the wholesaler
   *  they just added is not the thing they came here to think about. So the
   *  panel shuts, the focus goes back to the field they were in, the field
   *  shows what they typed as though it were already chosen, and the writing
   *  happens behind that while they fill in the next three fields.
   *
   *  NOTHING IS DISABLED WHILE IT RUNS. Disabling the field would make the
   *  optimistic half pointless: the reason to show the answer early is to let
   *  somebody carry on, and a form that greys out as a reward for using it
   *  teaches people to wait.
   *
   *  AND IT DOES NOT PRETEND. If the write fails, the pending label goes and
   *  the field is left exactly as it was, with the caller saying why — a
   *  value that silently did not save is one somebody will swear they
   *  entered. If the person chose something else in the meantime, their
   *  choice wins: they were looking at the screen and this was not.
   */
  async function make(text: string) {
    // THE LATEST PRESS IS THE ONE THAT COUNTS. This was a flat "already
    // making, do nothing" guard, which meant that adding a second thing into
    // the same field while the first was still being written was a press that
    // did nothing at all and said nothing either. Rare, and a dead press is
    // never acceptable: the person pressed it, so it answers.
    const mine = ++made.current;
    setPending(text);
    setOpen(false);
    setQuery("");
    // Back into the field it was searched in, before the write starts.
    triggerRef.current?.focus();
    const was = value;
    try {
      const fresh = await onCreate?.(text);
      if (typeof fresh !== "string" || !fresh || mine !== made.current) return;
      // Their choice wins if they made one meanwhile - they were looking at
      // the screen and this was not. What this field put there itself is not
      // their choice, so a first row landing after a second was asked for
      // does not block the second.
      if (valueRef.current === was || valueRef.current === ours.current) {
        ours.current = fresh;
        onChange(fresh);
      }
    } finally {
      // Only the latest press clears the mark; an earlier one landing must
      // not take the newer one's label off the field.
      if (mine === made.current) setPending("");
    }
  }

  /** Position against the trigger, flipping up when there is no room below. */
  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const measure = () => {
      const r = triggerRef.current!.getBoundingClientRect();
      const spaceBelow = window.innerHeight - r.bottom;
      const above = spaceBelow < 240 && r.top > spaceBelow;
      setRect({
        top: above ? r.top : r.bottom + 4,
        left: r.left,
        width: r.width,
        above,
        room: window.innerWidth - r.left - 8,
      });
    };
    measure();
    window.addEventListener("scroll", measure, true);
    window.addEventListener("resize", measure);
    return () => {
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("resize", measure);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    setActive(Math.max(0, visible.findIndex((o) => o.value === value)));
    if (showSearch) requestAnimationFrame(() => searchRef.current?.focus());

    function onPointer(e: MouseEvent) {
      const t = e.target as Node;
      if (!triggerRef.current?.contains(t) && !panelRef.current?.contains(t)) close();
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, [open]);

  function close(chose = false) {
    setOpen(false);
    setQuery("");
    if (!chose) onDismiss?.();
  }

  function pick(option: Option) {
    if (option.disabled) return;
    onChange(option.value);
    close(true);
    triggerRef.current?.focus();
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (!open) {
      if (["Enter", " ", "ArrowDown"].includes(e.key)) { e.preventDefault(); setOpen(true); }
      return;
    }
    if (e.key === "Escape") { e.preventDefault(); close(); triggerRef.current?.focus(); return; }
    if (e.key === "Tab") { close(); return; }
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(i + 1, visible.length - 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
    if (e.key === "Home") { e.preventDefault(); setActive(0); }
    if (e.key === "End") { e.preventDefault(); setActive(visible.length - 1); }
    if (e.key === "Enter" || (e.key === " " && !showSearch)) {
      e.preventDefault();
      if (visible[active]) pick(visible[active]);
    }
  }

  // Keep the highlighted row in view while arrowing through a long list.
  useEffect(() => {
    if (!open || !panelRef.current) return;
    panelRef.current.querySelector<HTMLElement>(`[data-idx="${active}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [active, open]);

  let lastGroup: string | undefined;

  return (
    <>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-label={ariaLabel}
        disabled={disabled}
        /* `unset`, not `empty`. A bare `empty` class is the application's
           EMPTY STATE block, which carries `min-height: 14rem`. A combobox
           with nothing chosen wore it and stood 224 pixels tall, and 14rem
           is exactly 224. The stock reports picker is a jump menu that is
           never selected, so it was the only one that showed it, and it was
           blamed on the page header's cascade for months. */
        className={`sel-trigger${open ? " open" : ""}${invalid ? " invalid" : ""}`
          + `${selected || pending ? "" : " unset"}${pending ? " making" : ""}`}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={onKeyDown}
      >
        {/* The chosen option's mark stays on the closed field. A mark that is
            only visible while the list is open has answered the question at
            the moment it was being asked and then left the answer looking
            like every other field on the panel. `alt=""` throughout: the
            label is read out beside it, and "Visa Visa" is worse than Visa. */}
        {selected?.mark && (
          <span className="sel-value-mark">
            <img src={selected.mark.src} alt="" />
          </span>
        )}
        <span className="sel-value">
          {selected ? selected.label : pending || placeholder}
        </span>
        {/* Said rather than spun. "Adding" is what is happening and it is the
            word somebody would use; a bare spinner beside a value that reads
            as chosen is a field that looks broken. */}
        {pending && !selected && <span className="sel-making-mark">adding</span>}
        {clearable && selected && !disabled && (
          <span
            className="sel-clear"
            role="button"
            aria-label="Clear"
            onClick={(e) => { e.stopPropagation(); onChange(""); }}
          ><X size={12} weight="bold" aria-hidden="true" /></span>
        )}
        {/* A DRAWN CARET, NOT A TYPED ONE. This was the character "▾" set in
            --t-xs (10.5px) and --ink-faint, and at that size in that colour it
            does not read as a triangle - it reads as a hyphen. On the till's
            register, where the control stretched the width of the filter bar,
            it sat alone at the far right of an otherwise empty row and looked
            exactly like a dash standing in for a missing value, which is the
            one thing this product never does. Every other affordance in this
            component is already a real icon; this was the last typed one. */}
        <span className="sel-caret" aria-hidden="true">
          <CaretDown size={12} weight="bold" />
        </span>
      </button>

      {open && rect && createPortal(
        <div
          ref={panelRef}
          className="sel-panel"
          role="listbox"
          /* AS WIDE AS THE NAMES IN IT.
             This was `width: rect.width` - the panel took the trigger's
             width exactly, so a narrow control got a narrow list, and
             `.sel-option-label` then ellipsised every entry that did not
             fit. On the prescriber picker in the dispensing dialog, a 16rem
             box, that meant choosing a doctor from a column of cut-off names
             with the practice number under them cut off too. Reported as "the
             dropup ... is too thin so we cant see the names of the people we
             are selecting".

             The trigger's width is now the MINIMUM, not the width: the panel
             grows to its content and stops at the window. A dropdown narrower
             than its own contents is a list you cannot read, and the whole
             reason to tap a list rather than type a name is that reading it
             is faster. */
          style={{
            top: rect.above ? undefined : rect.top,
            bottom: rect.above ? window.innerHeight - rect.top + 4 : undefined,
            left: rect.left,
            minWidth: rect.width,
            width: "max-content",
            // Never past the edge of the window, and never so wide that a
            // list of short words turns into a banner.
            maxWidth: Math.max(rect.width, Math.min(rect.room, 560)),
          }}
          onKeyDown={onKeyDown}
        >
          {showSearch && (
            <div className="sel-search">
              <input
                ref={searchRef}
                value={query}
                placeholder="Search…"
                onChange={(e) => { setQuery(e.target.value); setActive(0); }}
                onKeyDown={onKeyDown}
              />
            </div>
          )}
          <div className="sel-list">
            {visible.length === 0 && !offer && (
              <div className="sel-empty">No matches</div>
            )}
            {offer && (
              <button
                type="button"
                className="sel-new"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => { void make(offer); }}
              >
                <Plus size={13} weight="bold" />
                <span>{createLabel ? createLabel(offer) : `Add "${offer}"`}</span>
              </button>
            )}
            {visible.map((o, i) => {
              const header = o.group && o.group !== lastGroup ? o.group : null;
              lastGroup = o.group;
              return (
                <div key={o.value || `__${i}`}>
                  {header && <div className="sel-group">{header}</div>}
                  <div
                    data-idx={i}
                    role="option"
                    aria-selected={o.value === value}
                    className={`sel-option${i === active ? " active" : ""}`
                      + `${o.value === value ? " selected" : ""}${o.disabled ? " disabled" : ""}`}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => pick(o)}
                  >
                    {o.mark && (
                      <span className="sel-option-mark">
                        <img src={o.mark.src} alt="" />
                      </span>
                    )}
                    <span className="sel-option-main">
                      <span className="sel-option-label">{o.label}</span>
                      {o.hint && <span className="sel-option-hint">{o.hint}</span>}
                    </span>
                    {o.value === value && <span className="sel-tick" aria-hidden><Check size={12} weight="bold" /></span>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
