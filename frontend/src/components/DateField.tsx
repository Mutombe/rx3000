/** A date, chosen from a calendar this product drew.
 *
 *  WHY THIS EXISTS
 *
 *  `<input type="date">` is three different controls. Chrome draws a grey
 *  dd/mm/yyyy with a tiny calendar glyph at the right; Firefox draws another;
 *  a Windows WebView draws a third, in the operating system's own colours,
 *  ignoring the design system entirely. Forty-six of them were scattered
 *  through this product, standing next to `Select`s that had been built
 *  precisely so a dropdown would look the same on every machine. A date was
 *  the last native widget left, and it is the one a pharmacy touches most:
 *  an expiry off a pack, a date of birth, the day an invoice falls due.
 *
 *  A DROP-IN, ON PURPOSE
 *
 *  `onChange` is handed `{ target: { value } }` rather than a bare string.
 *  That is not laziness - it is what let every one of those forty-six call
 *  sites keep the handler it already had, whether it was written
 *  `(e) => setX(e.target.value)` or `set("date_of_birth")`. A sweep that
 *  rewrites forty-six handlers is a sweep with forty-six chances to put the
 *  wrong field's setter on the wrong field.
 *
 *  THE VALUE IS STILL `YYYY-MM-DD`, always, because that is what the server
 *  reads and what every caller already stores. What is SHOWN is the local
 *  spelling. Typing is still allowed - somebody with a date of birth to enter
 *  does not want to page back ninety years through a calendar - so the field
 *  is a text box that accepts what people actually type, with the calendar as
 *  the other way in rather than the only one.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CalendarBlank, CaretLeft, CaretRight, X } from "@phosphor-icons/react";

/** What a handler written for a native input expects to be given. */
type Fired = { target: { value: string } };

const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December"];
/** Monday first: a pharmacy's week starts when it opens. */
const DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];

/** `YYYY-MM-DD` for a local date, never `toISOString`, which is UTC and is a
 *  day out for half the world for half the day. */
export function isoOf(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`
       + `-${String(d.getDate()).padStart(2, "0")}`;
}

function parseIso(v: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((v ?? "").trim());
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return Number.isNaN(d.getTime()) ? null : d;
}

/** How a date is written on screen, in the locale the browser is set to. */
function spell(v: string): string {
  const d = parseIso(v);
  if (!d) return "";
  return d.toLocaleDateString(undefined,
    { day: "2-digit", month: "short", year: "numeric" });
}

/** WHAT SOMEBODY ACTUALLY TYPES.
 *
 *  Not a parser for every date in the world - a parser for the four shapes a
 *  person types into a box that is already showing them a date: the ISO one
 *  back again, and day-first with any of three separators. Day-first because
 *  that is what this jurisdiction writes; a four-digit year disambiguates the
 *  ISO case, so `2026-03-04` is never read as the fourth of March in reverse. */
function readTyped(text: string): string | null {
  const t = text.trim();
  if (!t) return "";
  const iso = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(t);
  if (iso) return build(+iso[1], +iso[2], +iso[3]);
  const dmy = /^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{2,4})$/.exec(t);
  if (dmy) {
    let y = +dmy[3];
    // A two-digit year is this century unless that would be absurd for an
    // expiry, which is the commonest use. 70 and over reads as the 1900s.
    if (y < 100) y += y >= 70 ? 1900 : 2000;
    return build(y, +dmy[2], +dmy[1]);
  }
  return null;
}

function build(y: number, m: number, d: number): string | null {
  if (m < 1 || m > 12 || d < 1 || d > 31) return null;
  const made = new Date(y, m - 1, d);
  if (made.getMonth() !== m - 1 || made.getDate() !== d) return null;
  return isoOf(made);
}

export default function DateField({
  value, onChange, id, disabled, min, max, required, invalid,
  placeholder = "dd mmm yyyy", ariaLabel, title, className = "", autoFocus,
  onBlur,
}: {
  /** `YYYY-MM-DD`, or empty. */
  value: string;
  /** Given the same shape a native input's handler was written for. */
  onChange: (e: Fired) => void;
  id?: string;
  disabled?: boolean;
  min?: string;
  max?: string;
  required?: boolean;
  invalid?: boolean;
  placeholder?: string;
  ariaLabel?: string;
  title?: string;
  className?: string;
  autoFocus?: boolean;
  onBlur?: () => void;
}) {
  const [open, setOpen] = useState(false);
  /** What is in the box while somebody is typing in it. Empty string is a
   *  real state - it means they have cleared it - so `null` is "not typing". */
  const [typing, setTyping] = useState<string | null>(null);
  const [month, setMonth] = useState(() => parseIso(value) ?? new Date());
  const [rect, setRect] = useState<
    { top: number; left: number; above: boolean } | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const chosen = parseIso(value);

  useEffect(() => {
    if (chosen) setMonth(chosen);
  }, [value]);

  function fire(next: string) { onChange({ target: { value: next } }); }

  /** Position the calendar against the field, flipping up with no room. */
  useLayoutEffect(() => {
    if (!open || !boxRef.current) return;
    const measure = () => {
      const r = boxRef.current!.getBoundingClientRect();
      const below = window.innerHeight - r.bottom;
      const above = below < 330 && r.top > below;
      setRect({ top: above ? r.top : r.bottom + 4, left: r.left, above });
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
    function away(e: MouseEvent) {
      const t = e.target as Node;
      if (!boxRef.current?.contains(t) && !panelRef.current?.contains(t)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  /** The six weeks a month grid holds, Monday first. */
  const weeks = useMemo(() => {
    const first = new Date(month.getFullYear(), month.getMonth(), 1);
    const lead = (first.getDay() + 6) % 7;              // Monday = 0
    const start = new Date(first);
    start.setDate(first.getDate() - lead);
    const out: Date[][] = [];
    for (let w = 0; w < 6; w++) {
      const row: Date[] = [];
      for (let d = 0; d < 7; d++) {
        const cell = new Date(start);
        cell.setDate(start.getDate() + w * 7 + d);
        row.push(cell);
      }
      out.push(row);
    }
    return out;
  }, [month]);

  const today = isoOf(new Date());
  function barred(iso: string) {
    return (!!min && iso < min) || (!!max && iso > max);
  }

  function choose(d: Date) {
    const iso = isoOf(d);
    if (barred(iso)) return;
    setTyping(null);
    fire(iso);
    setOpen(false);
    inputRef.current?.focus();
  }

  /** What leaves the box: whatever was typed, read if it can be. A date that
   *  cannot be read is NOT silently dropped - it is put back to what was
   *  there, so nobody saves a record believing a half-typed date took. */
  function settle() {
    if (typing === null) { onBlur?.(); return; }
    const read = readTyped(typing);
    setTyping(null);
    if (read !== null && read !== value) fire(read);
    onBlur?.();
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape" && open) { e.preventDefault(); setOpen(false); return; }
    if (e.key === "Enter") { e.preventDefault(); settle(); setOpen(false); return; }
    if (e.key === "ArrowDown" && !open && !e.altKey) { e.preventDefault(); setOpen(true); }
  }

  const shown = typing !== null ? typing : spell(value);

  return (
    <div
      className={`df${open ? " open" : ""}${invalid ? " invalid" : ""} ${className}`.trim()}
      ref={boxRef}
    >
      <input
        ref={inputRef}
        id={id}
        className="df-text"
        type="text"
        inputMode="numeric"
        autoComplete="off"
        spellCheck={false}
        value={shown}
        placeholder={placeholder}
        disabled={disabled}
        required={required}
        aria-label={ariaLabel}
        title={title}
        autoFocus={autoFocus}
        onChange={(e) => setTyping(e.target.value)}
        onBlur={settle}
        onKeyDown={onKeyDown}
      />
      {value && !disabled && !required && (
        <button type="button" className="df-clear" aria-label="Clear the date"
                tabIndex={-1}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => { setTyping(null); fire(""); }}>
          <X size={12} weight="bold" />
        </button>
      )}
      <button
        type="button"
        className="df-open"
        aria-label="Choose from a calendar"
        aria-expanded={open}
        disabled={disabled}
        tabIndex={-1}
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => setOpen((o) => !o)}
      >
        <CalendarBlank size={15} />
      </button>

      {open && rect && createPortal(
        <div
          ref={panelRef}
          className="df-panel"
          style={{
            top: rect.top, left: rect.left,
            transform: rect.above ? "translateY(-100%) translateY(-4px)" : undefined,
          }}
        >
          <div className="df-head">
            <button type="button" className="df-step" aria-label="Previous month"
                    onClick={() => setMonth(new Date(month.getFullYear(),
                                                     month.getMonth() - 1, 1))}>
              <CaretLeft size={14} weight="bold" />
            </button>
            <span className="df-month">
              {MONTHS[month.getMonth()]} {month.getFullYear()}
            </span>
            <button type="button" className="df-step" aria-label="Next month"
                    onClick={() => setMonth(new Date(month.getFullYear(),
                                                     month.getMonth() + 1, 1))}>
              <CaretRight size={14} weight="bold" />
            </button>
          </div>

          <div className="df-grid" role="grid">
            {DAYS.map((d) => <span key={d} className="df-dow">{d}</span>)}
            {weeks.flat().map((d) => {
              const iso = isoOf(d);
              const other = d.getMonth() !== month.getMonth();
              return (
                <button
                  key={iso}
                  type="button"
                  className={"df-day"
                    + (other ? " is-other" : "")
                    + (iso === value ? " is-chosen" : "")
                    + (iso === today ? " is-today" : "")}
                  disabled={barred(iso)}
                  aria-current={iso === today ? "date" : undefined}
                  onClick={() => choose(d)}
                >{d.getDate()}</button>
              );
            })}
          </div>

          <div className="df-foot">
            <button type="button" className="df-quick"
                    disabled={barred(today)}
                    onClick={() => choose(new Date())}>Today</button>
            {value && !required && (
              <button type="button" className="df-quick"
                      onClick={() => { setTyping(null); fire(""); setOpen(false); }}>
                Clear
              </button>
            )}
          </div>
        </div>,
        document.body)}
    </div>
  );
}
