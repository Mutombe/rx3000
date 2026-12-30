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
/** Three letters is what fits a cell in the month grid and is what everybody
 *  reads a month as anyway. */
const SHORT = MONTHS.map((m) => m.slice(0, 3));
/** How many years a page of the year grid holds. Twelve, so it is the same
 *  grid as the months and a page is a decade plus a little, which is how far
 *  somebody overshoots when they are looking for a year. */
const YEAR_PAGE = 12;
/** Monday first: a pharmacy's week starts when it opens. */
const DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];

/** `YYYY-MM-DD` for a local date, never `toISOString`, which is UTC and is a
 *  day out for half the world for half the day. */
/** Every hour of the clock, for the two time pickers.
 *
 *  ON THE HOUR AND NOT TO THE MINUTE, deliberately. The question behind "a
 *  time filter" is a shift or a rush - the morning, the afternoon, the late
 *  one - and a manager picking 08:00 does not want to page past 08:01. The
 *  API takes HH:MM and will honour any minute, so nothing is lost by the
 *  picker being the short list.
 *
 *  NOT `<input type="time">`: that is a fourth native widget drawn
 *  differently by Chrome, Firefox and a Windows WebView, which is the whole
 *  reason `DateField` exists. */
export const HOURS: { value: string; label: string }[] =
  Array.from({ length: 24 }, (_, h) => {
    const at = `${String(h).padStart(2, "0")}:00`;
    return { value: at, label: at };
  });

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

/** A two-digit year, read the way a pharmacy means it.
 *
 *  This century unless that would be absurd for an expiry, which is the
 *  commonest use of a date in this product. 70 and over reads as the 1900s,
 *  which is where a date of birth lives. */
function fullYear(y: number): number {
  return y >= 100 ? y : y + (y >= 70 ? 1900 : 2000);
}

/** A month written in words, by any prefix of its name that is unambiguous.
 *
 *  "Dec", "DEC", "december" and "Decem" are all December. Three letters is
 *  what people type; the whole word is what they type when they are being
 *  careful. Returns 0 when it is not a month at all. */
function monthFromWord(word: string): number {
  const w = word.toLowerCase();
  if (w.length < 3) return 0;
  const hits = MONTHS
    .map((m, i) => (m.toLowerCase().startsWith(w) ? i + 1 : 0))
    .filter(Boolean);
  return hits.length === 1 ? hits[0] : 0;
}

/** WHAT SOMEBODY ACTUALLY TYPES.
 *
 *  Asked for as: "if someone puts 12/12/2027 it should work, or even if they
 *  put with spacings like 12 12 2027 or 12 12 27 - that field should be very
 *  flexible and intuitional."
 *
 *  The three shapes named already worked. What did NOT, and is the whole
 *  point of widening it, is everything a real hand does on the way to them:
 *  a double space, a stray space beside the slash, the separators left out
 *  altogether because the keypad is faster, and the month written in words
 *  off the pack - an expiry is printed "DEC 2027" far more often than it is
 *  printed 12/2027.
 *
 *  DAY FIRST, because that is what this jurisdiction writes. A four-digit
 *  year leading disambiguates the ISO case, so `2026-03-04` is never read as
 *  the fourth of March in reverse.
 *
 *  AMBIGUITY IS REFUSED, NOT GUESSED. `12/12` has no year and 31/02 is not a
 *  day; both come back null, and the caller puts the box back to what it
 *  held rather than saving a date nobody typed. A wrong expiry is a pack
 *  dispensed out of date. */
// Exported so a guard can hold the table of shapes it accepts. The
// component is the only caller.
export function readTyped(text: string): string | null {
  const t = text.trim();
  if (!t) return "";

  // Year first, four digits: the ISO shape, and what the field itself emits.
  const iso = /^(\d{4})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})$/.exec(t);
  if (iso) return build(+iso[1], +iso[2], +iso[3]);

  // A month in words, with or without separators: 12 Dec 2027, 12-DEC-27,
  // 12Dec2027. Read off a pack as often as it is typed from memory.
  const worded = /^(\d{1,2})\s*[-/.\s]?\s*([A-Za-z]{3,})\s*[-/.\s]?\s*(\d{2,4})$/
    .exec(t);
  if (worded) {
    const m = monthFromWord(worded[2]);
    if (m) return build(fullYear(+worded[3]), m, +worded[1]);
    return null;
  }

  // Day first, with ANY run of non-digits between the parts. One space or
  // three, a slash with spaces around it, a dot, a dash - all the same date.
  const dmy = /^(\d{1,2})\D+(\d{1,2})\D+(\d{2,4})$/.exec(t);
  if (dmy) return build(fullYear(+dmy[3]), +dmy[2], +dmy[1]);

  // No separators at all, because a keypad is faster than reaching for the
  // slash. Six digits is ddmmyy. Eight is ddmmyyyy, and where that is not a
  // real date it is tried as yyyymmdd before being refused - 20271212 can
  // only be the one, and somebody who pasted it should not be told no.
  const bare = /^(\d{6}|\d{8})$/.exec(t);
  if (bare) {
    const n = bare[1];
    const d = +n.slice(0, 2), m = +n.slice(2, 4), y = +n.slice(4);
    const asDmy = build(fullYear(y), m, d);
    if (asDmy) return asDmy;
    if (n.length === 8) {
      return build(+n.slice(0, 4), +n.slice(4, 6), +n.slice(6));
    }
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
  /** WHICH GRID THE PANEL IS SHOWING.
   *
   *  A calendar that only steps a month at a time is not a calendar, it is a
   *  month. A date of birth in 1958 was eight hundred clicks away, and an
   *  expiry two years out was twenty-four - which is why a pharmacist types
   *  the date instead, and why the calendar may as well not have been drawn.
   *
   *  The heading is the way up: the month name opens the months, the year
   *  opens the years, and the arrows step whatever is on screen. Three taps
   *  reaches any date in a lifetime. */
  const [level, setLevel] = useState<"day" | "month" | "year">("day");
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

  /** The first year on the page of years the shown month falls in. Anchored
   *  to a multiple of the page so paging back and forward lands on the same
   *  twelve each time rather than sliding. */
  const yearPageFrom = Math.floor(month.getFullYear() / YEAR_PAGE) * YEAR_PAGE;

  /** A whole month, or a whole year, is out of reach when every day in it is.
   *  Checked at both ends rather than on the first of the month: a `min` of
   *  the 15th does not put the month beyond reach, only the fortnight before
   *  it. */
  function monthBarred(year: number, m: number) {
    const last = new Date(year, m + 1, 0).getDate();
    return barred(isoOf(new Date(year, m, 1)))
        && barred(isoOf(new Date(year, m, last)));
  }
  function yearBarred(year: number) {
    return barred(isoOf(new Date(year, 0, 1)))
        && barred(isoOf(new Date(year, 11, 31)));
  }

  const heading = level === "day"
    ? `${MONTHS[month.getMonth()]} ${month.getFullYear()}`
    : level === "month" ? String(month.getFullYear())
    : `${yearPageFrom} to ${yearPageFrom + YEAR_PAGE - 1}`;
  const stepBack = level === "day" ? "The month before"
    : level === "month" ? "The year before" : "Earlier years";
  const stepOn = level === "day" ? "The month after"
    : level === "month" ? "The year after" : "Later years";

  /** One press of an arrow, meaning whatever is on screen. */
  function step(by: number) {
    const y = month.getFullYear();
    if (level === "day") setMonth(new Date(y, month.getMonth() + by, 1));
    else if (level === "month") setMonth(new Date(y + by, month.getMonth(), 1));
    else setMonth(new Date(y + by * YEAR_PAGE, month.getMonth(), 1));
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
    if (e.key === "Escape" && open) {
      // Out of the grid before out of the panel: somebody who opened the
      // years to reach 1958 and changed their mind wants the days back, not
      // the field shut.
      e.preventDefault();
      if (level !== "day") setLevel("day"); else setOpen(false);
      return;
    }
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
        onClick={() => { setLevel("day"); setOpen((o) => !o); }}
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
            <button type="button" className="df-step" aria-label={stepBack}
                    onClick={() => step(-1)}>
              <CaretLeft size={15} weight="bold" />
            </button>
            {/* The heading is the way up out of the grid. A span said the
                month and did nothing; this says it and climbs. */}
            <button type="button" className="df-month"
                    disabled={level === "year"}
                    aria-label={level === "day" ? "Choose a month"
                                : level === "month" ? "Choose a year" : undefined}
                    onClick={() => setLevel(level === "day" ? "month" : "year")}>
              {heading}
            </button>
            <button type="button" className="df-step" aria-label={stepOn}
                    onClick={() => step(1)}>
              <CaretRight size={15} weight="bold" />
            </button>
          </div>

          {level === "year" && (
            <div className="df-span" role="grid">
              {Array.from({ length: YEAR_PAGE }, (_, i) => yearPageFrom + i)
                .map((y) => (
                  <button key={y} type="button"
                    className={"df-cell"
                      + (y === month.getFullYear() ? " is-chosen" : "")
                      + (chosen && y === chosen.getFullYear() ? " is-held" : "")}
                    disabled={yearBarred(y)}
                    onClick={() => {
                      setMonth(new Date(y, month.getMonth(), 1));
                      setLevel("month");
                    }}>{y}</button>
                ))}
            </div>
          )}

          {level === "month" && (
            <div className="df-span" role="grid">
              {SHORT.map((label, m) => (
                <button key={label} type="button"
                  className={"df-cell"
                    + (m === month.getMonth() ? " is-chosen" : "")
                    + (chosen && m === chosen.getMonth()
                       && month.getFullYear() === chosen.getFullYear()
                       ? " is-held" : "")}
                  disabled={monthBarred(month.getFullYear(), m)}
                  onClick={() => {
                    setMonth(new Date(month.getFullYear(), m, 1));
                    setLevel("day");
                  }}>{label}</button>
              ))}
            </div>
          )}

          <div className="df-grid" role="grid" hidden={level !== "day"}>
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
