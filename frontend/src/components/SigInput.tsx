/** Dosage directions, typed as shorthand and printed as a sentence.
 *
 *  "the propharm software had it", and it is the single biggest saving of
 *  keystrokes in the dispensary. A dispenser types `1t tds pc` and the label
 *  says "Take ONE tablet three times a day after food."
 *
 *  WHY THE EXPANSION IS DONE HERE AND NOT ON THE SERVER
 *
 *  It used to POST the shorthand and wait. The book was already in the browser
 *  — the same book, fetched once for the session, so the round trip bought
 *  nothing and cost the one thing that matters at a counter: the answer was not
 *  there when the dispenser looked up. On a Zimbabwean connection with the
 *  server in another city that is a visible pause on every script line, dozens
 *  of times a day, for a substitution the browser could have done in a
 *  microsecond.
 *
 *  So it expands locally and immediately. The rule is applied in one place —
 *  `expandLocal` below mirrors `sig.expand` on the server, including the
 *  pluralisation, and the server remains the authority for what actually
 *  prints, because the label is rendered there. If the two ever disagree, the
 *  label is right and this was only ever a preview.
 *
 *  WHAT IS SHOWN WHILE TYPING
 *
 *  The sentence that will print, live, under the field. That is the thing the
 *  dispenser is actually deciding about, and having it on screen removes most
 *  of the reason to open the code book at all. Words the book does not know are
 *  named beneath it — not as an error, because ordinary English is a perfectly
 *  good direction and passes straight through, but so that `stst` is visibly
 *  not `stat`.
 *
 *  The field itself is never rewritten while somebody is typing in it. Text
 *  that changes under the cursor is the behaviour that makes people fight an
 *  input. The shorthand stays; the sentence appears beside it.
 *
 *  THE PICKER OPENS AS YOU TYPE, BECAUSE THAT IS WHERE THE MUSCLE MEMORY IS
 *
 *  Proppharm — the system most Zimbabwean dispensaries are coming off — put a
 *  dialog on screen the moment you touched the Directions field: "Possible
 *  Descriptions (Press <Enter> to Select)", every code beginning with what you
 *  had typed, arrow keys to move, Enter to take one. A dispenser who has done
 *  that for fifteen years types `q` and then looks down, without deciding to.
 *
 *  This does the same thing. It matches on the word under the cursor, not the
 *  whole field, because directions are built from several codes in a row and
 *  the second one has to complete as readily as the first.
 *
 *  Enter is overloaded on purpose and in one direction only: while the list is
 *  open it takes the highlighted code, and otherwise it expands the field as it
 *  always did. Nothing is ever inserted without a keystroke that means it —
 *  there is no completion-on-blur and no first-match-wins, because a code
 *  quietly substituted into a direction is a label nobody chose.
 *
 *  A CODE TYPED IN FULL IS ALREADY CHOSEN
 *
 *  `1t tds pc` is three codes, and asking for Enter between them made the
 *  dispenser stop and confirm something they had just spelt out in full. So a
 *  word that IS a code takes its own space: type `1t` and the caret is waiting
 *  after it, ready for `tds`. The list closes, because there is nothing left to
 *  choose.
 *
 *  This is not first-match-wins. It fires only on an exact code that no longer
 *  code begins with, so every character was typed by the person: `tds` advances
 *  because nothing else starts with it, `i` never does because `ii` and `iii`
 *  do, and the list stays open to be chosen from. Five of the seventy-five
 *  codes are prefixes of another; the rest all advance.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MagnifyingGlass, Warning, X } from "@phosphor-icons/react";
import { api } from "../api";
import { ordinaryWords, spaceApproves } from "../sigSpace";
import ModalClose from "./ModalClose";
import InfoHint from "./InfoHint";
import { Link } from "react-router-dom";

interface Entry {
  code: string;
  expansion: string;
  meaning: string;
  caution?: string;
}
interface Book {
  count: number;
  groups: Record<string, Entry[]>;
  /** The book was asked for and did not arrive. An empty book and an unread
   *  one behave identically — nothing expands — so without this the field
   *  cannot tell "this deployment has no abbreviations" from "nobody
   *  looked", and it is the second one that puts "1 t od" on a label. */
  unread?: boolean;
}

/** Fetched once for the whole session and shared: the book changes perhaps
 *  yearly, and every script line would otherwise ask for it. */
let bookPromise: Promise<Book> | null = null;
function loadBook(): Promise<Book> {
  if (!bookPromise) {
    // Still never rejects — every script line calls this, and a rejected
    // shared promise would have each of them handling the same failure. It
    // says so in the book instead.
    bookPromise = api.get<Book>("/api/dosage-abbreviations")
      .catch(() => ({ count: 0, groups: {}, unread: true }));
  }
  return bookPromise;
}

const GROUP_TITLES: Record<string, string> = {
  quantity: "How much",
  frequency: "How often",
  timing: "When",
  route: "Where it goes",
  form: "What it is",
  // Carried over with the Proppharm vocabulary.
  indication: "What it is for",
  caution: "Warnings",
  dispensary: "For the dispensary",
  greeting: "Greetings",
};

/** Nouns a numeral in front of has to agree with. Mirrors `sig.PLURALS`. */
const PLURALS: Record<string, string> = {
  tablet: "tablets", capsule: "capsules", drop: "drops", puff: "puffs",
  spoon: "spoons", sachet: "sachets", suppository: "suppositories",
  pessary: "pessaries", spray: "sprays", patch: "patches",
  lozenge: "lozenges",
};
const MANY = new Set(["two", "three", "four", "five", "six", "seven", "eight",
  "nine", "ten"]);

/** The same expansion the server does, done here so it is instant.
 *
 *  Unknown tokens pass through untouched rather than being dropped: a label
 *  missing part of its instruction is worse than one that reads awkwardly,
 *  because nothing on the box shows the omission.
 */
/** The book, with the transposed quantity spellings added. Mirrors `sig.table`. */
export function withFlipped(codes: Map<string, string>): Map<string, string> {
  const all = new Map(codes);
  for (const [code, expansion] of codes) {
    if (!/^\d[a-z]+$/.test(code)) continue;
    const other = code.slice(1) + code[0];
    if (!all.has(other)) all.set(other, expansion);
  }
  return all;
}

export function expandLocal(shorthand: string, codes: Map<string, string>): string {
  const text = (shorthand || "").trim();
  if (!text) return "";
  const words = text.split(/\s+/).map((token) => {
    // Trailing punctuation stays attached to whatever it followed. Hyphens are
    // left alone: `r-eye` is a code, not two words.
    const bare = token.replace(/[.,;]+$/, "").toLowerCase();
    const said = codes.get(bare);
    if (!said) return token;
    // AND THE PUNCTUATION GOES BACK ON, WHICH IT DID NOT.
    //
    // The comment above has always claimed trailing punctuation stays
    // attached, and it only did for a word the book does not hold: a token
    // that MATCHED a code was replaced by the expansion alone and its
    // punctuation left with the original. "1t, tds" previewed as TAKE ONE
    // TABLET THREE TIMES A DAY and the comma was gone.
    //
    // A comma is the one piece of punctuation in a direction that carries
    // meaning - it separates one phase of a course from the next, "TAKE TWO
    // DAILY FOR FIVE DAYS, THEN ONE DAILY" - so a taper with its commas
    // dropped is a different instruction.
    return said + token.slice(token.replace(/[.,;]+$/, "").length);
  });

  const out = words.join(" ").split(" ");
  for (let i = 1; i < out.length; i++) {
    const before = out[i - 1].replace(/[.,;]+$/, "").toLowerCase();
    const many = MANY.has(before) || (/^\d+$/.test(before) && Number(before) !== 1);
    if (!many) continue;
    const bare = out[i].replace(/[.,;]+$/, "").toLowerCase();
    if (PLURALS[bare]) out[i] = out[i].toLowerCase().replace(bare, PLURALS[bare]);
  }

  let sentence = out.join(" ").trim();
  if (!sentence) return "";
  // CAPITALS, because that is what goes on the box. Asked for from the
  // counter - "all directions should be in CAPS(CAPITAL LETTERS)" - and it
  // is also the one case a pharmacy label has always been set in: it reads
  // at arm's length, in a kitchen, by somebody who may not have their
  // glasses. The server's `sig.expand` does the same thing, so the preview
  // and the printed label cannot disagree.
  if (!".!".includes(sentence[sentence.length - 1])) sentence += ".";
  return sentence.toUpperCase();
}

export default function SigInput({
  value, onChange, placeholder, id, compact = false, autoFocus, onKeyDown, onBlur,
}: {
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
  id?: string;
  /** For a table cell: the field and its suggestions, without the Codes button,
   *  the label preview or the expansion note, and with the suggestions floated
   *  on the viewport so a scrolling table cannot clip them. */
  compact?: boolean;
  autoFocus?: boolean;
  /** Called for keys the suggestion list did not use. */
  onKeyDown?: (e: React.KeyboardEvent<HTMLInputElement>) => void;
  /** Called after the field's own blur has committed the expansion. */
  onBlur?: () => void;
}) {
  const [book, setBook] = useState<Book | null>(null);
  const [bookUnknown, setBookUnknown] = useState(false);
  const [showBook, setShowBook] = useState(false);
  const [filter, setFilter] = useState("");
  const [expandedFrom, setExpandedFrom] = useState("");
  const [sheeting, setSheeting] = useState(false);
  /** Whether the personalise dialog is open over the picker. */
  const [personalising, setPersonalising] = useState(false);
  /** The word under the cursor, and where in the field it sits. Empty when the
   *  suggestion list should not be on screen at all. */
  const [typing, setTyping] = useState<{ word: string; from: number; to: number } | null>(null);
  const [cursor, setCursor] = useState(0);
  const live = useRef(true);
  const panel = useRef<HTMLDivElement | null>(null);
  const field = useRef<HTMLInputElement | null>(null);
  const list = useRef<HTMLUListElement | null>(null);
  /** The book itself, which is drawn outside this component's tree. */
  const bookPanel = useRef<HTMLDivElement | null>(null);
  /** Where the book goes, in viewport coordinates, and how tall it may be.
   *
   *  Measured rather than declared. The book used to be an absolutely
   *  positioned child sitting `top: 100%` under the field, which is correct
   *  only while there is room under the field. In the mixture dialog there is
   *  44 pixels of room on a 1366x768 screen and the book wants 256, so it hung
   *  out of the bottom of a dialog that clips what leaves it — and the codes
   *  were simply not there. Flipped up and capped to the room there actually
   *  is, which is what every other floated panel in this product does. */
  const [where, setWhere] = useState<
    { left: number; width: number; top?: number; bottom?: number; tall: number } | null>(null);

  useEffect(() => {
    // Set true on every mount, not just at creation. React's development mode
    // mounts, unmounts and mounts again; the cleanup below set this false, and
    // without resetting it the second mount threw away the answer it had asked
    // for. The panel opened onto nothing, the request having plainly returned
    // 200 — a bug that only exists in development, which is where the panel was
    // being looked at.
    live.current = true;
    loadBook()
      .then((b) => {
        if (!live.current) return;
        setBook(b);
        setBookUnknown(!!b.unread);
      })
      // Without the book nothing expands, so "1 t od" stays "1 t od" and the
      // line that shows what the label will read never appears. Silent, and
      // the label is the one thing in this product a patient reads at home.
      .catch(() => { if (live.current) setBookUnknown(true); });
    return () => { live.current = false; };
  }, []);

  const entries = useMemo(
    () => Object.values(book?.groups ?? {}).flat(), [book]);
  const codes = useMemo(
    () => new Map(entries.map((e) => [e.code.toLowerCase(), e.expansion])),
    [entries]);

  /** `t1` for `1t`, and the rest of the transposed quantity codes.
   *
   *  The quantities are a numeral then the thing — 1t, 2c, 1supp — and a hand
   *  coming off another system reaches for `t1` just as readily. Typed that way
   *  the field did nothing at all: not a code, so no completion, no space, and
   *  a dispenser left wondering what they had done wrong. None of the flipped
   *  spellings collides with a real code, so each one is taken as the code it
   *  plainly means, and the field is corrected to the book's own spelling so
   *  the record and the label agree with each other.
   */
  const alias = useMemo(() => {
    const map = new Map<string, string>();
    for (const e of entries) {
      const code = e.code.toLowerCase();
      if (!/^\d[a-z]+$/.test(code)) continue;
      const other = code.slice(1) + code[0];
      if (!codes.has(other)) map.set(other, e.code);
    }
    return map;
  }, [entries, codes]);

  /** What the label will say, right now. */
  const preview = useMemo(
    () => (codes.size ? expandLocal(value, withFlipped(codes)) : ""), [value, codes]);

  /** Words the book does not recognise. Not an error — see the note above. */
  const unknown = useMemo(() => {
    if (!codes.size) return [];
    const known = withFlipped(codes);
    return (value || "").trim().split(/\s+/)
      .filter((t) => t && !known.has(t.replace(/[.,;]+$/, "").toLowerCase()));
  }, [value, codes]);

  /** The codes that could complete the word being typed.
   *
   *  Prefix first, which is what Proppharm did and therefore what a hand coming
   *  off it expects: typing `q` listed Q, Q12, Q6H, QH, QID, QQH, QW and
   *  nothing else. Where a prefix finds nothing the words are searched instead,
   *  so somebody who knows what they mean but not what it is called still gets
   *  an answer rather than an empty box — that tier never fires while the
   *  familiar one is producing results, so it cannot surprise anybody.
   *
   *  Capped, because a list longer than the screen is one nobody reads, and
   *  because `1` alone matches thirty-odd codes.
   */
  const suggestions = useMemo(() => {
    const q = (typing?.word ?? "").toLowerCase();
    if (!q || !entries.length) return [];
    const prefix = entries.filter((e) => e.code.toLowerCase().startsWith(q));
    // `t1` means `1t`; offer it rather than an empty box.
    const flipped = entries.filter((e) => {
      const code = e.code.toLowerCase();
      return /^\d[a-z]+$/.test(code) && (code.slice(1) + code[0]).startsWith(q);
    });
    const pool = prefix.length ? prefix
      : flipped.length ? flipped
        : entries.filter((e) => e.expansion.toLowerCase().includes(q));
    return pool
      .sort((a, b) => a.code.length - b.code.length
        || a.code.toLowerCase().localeCompare(b.code.toLowerCase()))
      .slice(0, 12);
  }, [typing, entries]);

  const picking = suggestions.length > 0;

  /** Words the book's own expansions use, so the space bar leaves them be. */
  const ordinary = useMemo(() => ordinaryWords(codes), [codes]);

  /** Whether a word is a code that nothing longer begins with.
   *
   *  `i` is a code and so are `ii` and `iii`, so typing `i` cannot mean the
   *  dispenser has finished — they may be on their way to `iii`. Those wait to
   *  be chosen, as they always did.
   */
  /* `settled` was here - whether a word is a code with nothing longer
     starting with it - and it existed to decide whether to expand a word
     MID-TYPING. Nothing expands mid-typing any more (see the field's
     `onChange`), so the question has no asker. `longerThan` below is still
     read, by the completion list. */

  /** Whether some code carries on where this word stops — `t1` into `t12`. */
  const longerThan = (word: string) =>
    entries.some((e) => e.code.length > word.length
      && e.code.toLowerCase().startsWith(word.toLowerCase()));

  // Back to the top whenever the list changes under the highlight, so Enter
  // never takes a row that scrolled away while somebody was still typing.
  useEffect(() => { setCursor(0); }, [typing?.word]);

  // Keep the highlighted row in view when it is moved with the keyboard, which
  // is the only way it moves — the list is taller than the box it sits in.
  useEffect(() => {
    const el = list.current?.children[cursor] as HTMLElement | undefined;
    el?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  /** Nothing was recognised at all, so the preview is only an echo. */
  const recognised = preview && unknown.length
    < (value.trim() ? value.trim().split(/\s+/).length : 0);

  function commit() {
    const shorthand = value.trim();
    if (!shorthand || !codes.size) return;
    const next = expandLocal(shorthand, withFlipped(codes));
    if (next && next !== value) {
      // Kept so the dispenser can see what their shorthand became, and undo it
      // if the book expanded something they meant literally.
      setExpandedFrom(shorthand);
      onChange(next);
    }
  }

  /** The book, narrowed to what is being looked for.
   *
   *  Opening onto seventy-five codes and asking somebody to read is the panel
   *  they close again. The filter matches the code, the words it prints and its
   *  Latin origin, so "night" finds `nocte` and `on` — a dispenser who knows
   *  what they mean but not what it is called is the person this is for.
   */
  const shown = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const groups: [string, Entry[]][] = Object.entries(book?.groups ?? {});
    if (!q) return groups;
    return groups
      .map(([g, list]) => [g, list.filter((e) =>
        e.code.toLowerCase().includes(q)
        || e.expansion.toLowerCase().includes(q)
        || (e.meaning || "").toLowerCase().includes(q))] as [string, Entry[]])
      .filter(([, list]) => list.length > 0);
  }, [book, filter]);

  const hits = shown.reduce((n, [, list]) => n + list.length, 0);

  /** Put the book against the field, flipping up when there is no room below.
   *
   *  The same measurement `Select` makes for its dropdown, for the same
   *  reason. Three numbers come out of it:
   *
   *    where   under the field while there is room under it, and resting on
   *            top of it when there is not;
   *    how tall it may be, which is the room there is less a margin, so the
   *            book is never taller than the screen it is on;
   *    how wide, which is at least the field and at most a sensible reading
   *            width. Pinned to the field's width it was one column of four
   *            hundred codes in the mixture dialog's 304-pixel side panel.
   *
   *  Re-measured on scroll and resize because both move the field under it.
   */
  useLayoutEffect(() => {
    if (!showBook || !field.current) return;
    const measure = () => {
      const f = field.current;
      if (!f) return;
      const r = f.getBoundingClientRect();
      const GAP = 4;
      const EDGE = 12;
      const below = window.innerHeight - r.bottom - GAP - EDGE;
      const above = r.top - GAP - EDGE;
      // Up only when below is genuinely too shallow AND above is roomier:
      // a book that jumps over the field for the sake of twenty pixels is
      // more surprising than a slightly shorter one.
      const up = below < 200 && above > below;
      const width = Math.min(
        Math.max(r.width, 34 * 16), window.innerWidth - EDGE * 2);
      setWhere({
        // Nudged back inside where the field sits near the right-hand edge.
        left: Math.max(EDGE, Math.min(r.left, window.innerWidth - EDGE - width)),
        width,
        top: up ? undefined : r.bottom + GAP,
        bottom: up ? window.innerHeight - r.top + GAP : undefined,
        tall: Math.max(140, up ? above : below),
      });
    };
    measure();
    window.addEventListener("scroll", measure, true);
    window.addEventListener("resize", measure);
    return () => {
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("resize", measure);
    };
  }, [showBook]);

  // Close on Escape and on a click outside — the two ways a person expects a
  // panel to go away. Without them the only way out was the button that opened
  // it, which is behind the panel on a narrow screen.
  //
  // The book counts as inside even though it is drawn at the end of the
  // document: it is no longer a descendant of `panel`, so testing that alone
  // would close the book the moment somebody pressed a code in it.
  useEffect(() => {
    if (!showBook) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setShowBook(false); };
    const away = (e: MouseEvent) => {
      const t = e.target as Node;
      if (bookPanel.current?.contains(t)) return;
      if (panel.current && !panel.current.contains(t)) {
        setShowBook(false);
      }
    };
    document.addEventListener("keydown", key);
    document.addEventListener("mousedown", away);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("mousedown", away);
    };
  }, [showBook]);

  return (
    <div className={`sig${compact ? " is-compact" : ""}`} ref={panel}>
      <div className="sig-row">
        <input
          id={id}
          ref={field}
          autoFocus={autoFocus}
          value={value}
          autoComplete="off"
          placeholder={placeholder ?? "e.g. 1t tds pc"}
          aria-expanded={picking}
          onChange={(e) => {
            setExpandedFrom("");
            const text = e.target.value;
            const caret = e.target.selectionStart ?? text.length;
            // One character further on than a moment ago, so this is somebody
            // typing rather than deleting or pasting a line in.
            const typed = text.length === value.length + 1;
            const from = text.lastIndexOf(" ", Math.max(0, caret - 1)) + 1;
            const word = text.slice(from, caret);
            const atWordEnd = caret === text.length || text[caret] === " ";

            // NOTHING EXPANDS WHILE A WORD IS STILL BEING TYPED.
            //
            // This used to expand the moment a word was a complete code with
            // nothing longer beginning with it - so a dispenser typing a word
            // the book has never heard of had it rewritten underneath them as
            // soon as its first letters happened to spell a code. "inhaler"
            // and "spray" begin that way. Reported from the counter:
            //
            //     "the directions fields in dispensary console should allow
            //     for putting spaces and typing time, spray, inhaler ... it
            //     should be flexible enought to let them put a space and type
            //     whats no in the codes, OKAY ?"
            //
            // A code still expands - on SPACE, on Enter and on leaving the
            // field, all below - which is every moment the word is actually
            // finished and not one moment before it. `1t tds pc` is unchanged;
            // "2 puffs of the inhaler" is now typeable.
            // Capitals on the way out: see `expandLocal`. Done here as
            // well as there so the box shows capitals AS IT IS TYPED,
            // rather than changing under the dispenser at the end.
            onChange(text.toUpperCase());
            track(text, caret);
          }}
          // Moving the caret changes which word is being completed, so the list
          // has to follow it. Without this, clicking back into `1t tds` to fix
          // the `1t` went on offering completions for `tds`.
          onClick={(e) => track(value, e.currentTarget.selectionStart ?? 0)}
          onKeyUp={(e) => {
            if (e.key.startsWith("Arrow") || e.key === "Home" || e.key === "End") {
              track(value, e.currentTarget.selectionStart ?? 0);
            }
          }}
          onBlur={() => {
            // The list closes, and nothing is taken from it. A completion that
            // happens because somebody clicked elsewhere is a word they did not
            // choose, printed on a label they will not re-read.
            setTyping(null);
            commit();
            onBlur?.();
          }}
          onKeyDown={(e) => {
            if (picking) {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setCursor((c) => (c + 1) % suggestions.length);
                return;
              }
              if (e.key === "ArrowUp") {
                e.preventDefault();
                setCursor((c) => (c - 1 + suggestions.length) % suggestions.length);
                return;
              }
              // SPACE TAKES THE HIGHLIGHTED SUGGESTION, which is what
              // "approve what is currently matched" asks for and is the part
              // the last fix missed entirely.
              //
              // The last version only expanded a word that was ALREADY a
              // whole code, so a dispenser typing `td` with `tds` sitting
              // highlighted in the list pressed space and got a space. The
              // match on screen was never the thing being approved. Reported
              // a third time, as "the spacing button as a selection criteria
              // is still not working".
              //
              // ONLY ON A GENUINE PREFIX, and this is what keeps "30 MINUTES"
              // typeable. `suggestions` falls back to matching the EXPANSION
              // text when no code starts with what was typed, so `30` can put
              // a list on screen by matching some expansion that mentions 30.
              // Taking that would be the old swallow wearing a new hat. A
              // dispenser is only on their way to a code if the code starts
              // with what they have typed.
              if (e.key === " " && !e.ctrlKey && !e.altKey && !e.metaKey) {
                const word = (typing?.word ?? "").toLowerCase();
                const code = suggestions[cursor]?.code?.toLowerCase() ?? "";
                // AND NOT A WORD SOMEBODY IS USING AS A WORD. `the` prefixes
                // `then`, so "SPRAY ACROSS THE SPINE" lost its space and
                // took the code. See `ordinaryWords` - eighteen of them do
                // this at CareXpress.
                if (word && code.startsWith(word) && !ordinary.has(word)) {
                  e.preventDefault();
                  // `take` puts the code in and a space after it, so the
                  // space the dispenser pressed is still there.
                  take(suggestions[cursor]);
                  return;
                }
                // Not a code being typed, so the space is the typist's.
              }
              if (e.key === "Enter" || e.key === "Tab") {
                e.preventDefault();
                take(suggestions[cursor]);
                return;
              }
              if (e.key === "Escape") {
                // Dismiss the list, keep the field. Escape twice does not clear
                // anything — this is the only thing it closes.
                e.preventDefault();
                setTyping(null);
                return;
              }
            }
            // SPACE APPROVES WHAT IS MATCHED, AND A SPACE ALWAYS ARRIVES.
            // The rule itself is `spaceApproves`, above, where it can be
            // tested - this key has been got wrong twice and the second time
            // was a comment defending the wrong behaviour. A null answer
            // means the browser inserts the space; a non-null one already has
            // the space in it.
            if (e.key === " " && !e.ctrlKey && !e.altKey && !e.metaKey) {
              const said = spaceApproves(
                value, e.currentTarget.selectionStart ?? value.length,
                e.currentTarget.selectionEnd ?? value.length,
                withFlipped(codes), ordinary);
              if (said) {
                e.preventDefault();
                setExpandedFrom(said.word);
                setTyping(null);
                onChange(said.value);
                requestAnimationFrame(() => {
                  field.current?.focus();
                  field.current?.setSelectionRange(said.caret, said.caret);
                });
                return;
              }
            }
            if (e.key === "Enter") { e.preventDefault(); commit(); }
            onKeyDown?.(e);
          }}
        />
        {!compact && (
        <button
          type="button"
          className="btn ghost small"
          aria-expanded={showBook}
          onClick={() => { setShowBook((s) => !s); setFilter(""); }}
          title="Show the dosage shorthand"
        >
          {showBook ? "Hide codes" : "Codes"}
        </button>
        )}
      </div>

      {/* "Possible Descriptions (Press <Enter> to Select)". The dialog a
          dispenser coming off Proppharm has typed into for years, in the place
          they expect it: under the field, on the first keystroke.

          Rendered as a listbox rather than buttons so a screen reader announces
          the highlighted row as the arrow keys move it, which the code book
          panel below cannot do because it is a grid of categories. */}
      {picking && (
        <div className="sig-suggest"
             style={compact && field.current ? (() => {
               const r = field.current!.getBoundingClientRect();
               return { position: "fixed" as const, left: r.left, top: r.bottom + 4,
                        right: "auto", width: Math.max(r.width, 420), zIndex: 500 };
             })() : undefined}>
          <div className="sig-suggest-head">
            Possible descriptions
            <span className="muted"> · Enter to select, Esc to dismiss</span>
          </div>
          <ul ref={list} role="listbox" aria-label="Possible descriptions">
            {suggestions.map((c, i) => (
              <li
                key={c.code}
                role="option"
                aria-selected={i === cursor}
                className={i === cursor ? "on" : undefined}
                // Taken on mousedown, not click: the field's own blur fires
                // first on a click and closes the list out from under it.
                onMouseDown={(e) => { e.preventDefault(); take(c); }}
                onMouseEnter={() => setCursor(i)}
              >
                <b>{c.code}</b>
                <span>{c.expansion}</span>
                {c.caution && (
                  <span className="sig-caution">
                    <Warning size={11} weight="fill" /> {c.caution}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* What the box will say. Shown while typing, not after committing, so
          the decision is made against the sentence rather than the shorthand. */}
      {!compact && recognised && !expandedFrom && (
        <p className="sig-preview">
          <span className="sig-preview-label">The label will read</span>
          <b>{preview}</b>
          {unknown.length > 0 && (
            <span className="sig-unknown">
              Not in the book, printed as typed: {unknown.join(", ")}
            </span>
          )}
        </p>
      )}

      {/* The book never arrived, so nothing on this field expands and the
          preview above cannot be shown. Said out loud, because the directions
          are what gets printed on a label somebody reads at home.
          Shown in the compact form too, unlike the preview: the compact one is
          the line editor, which is where a dispenser actually types directions,
          and "1 t od" staying "1 t od" all the way onto the label is the whole
          failure. Everything else this component hides when compact is a
          convenience; this is the one thing that is not. */}
      {bookUnknown && (
        <p data-said className="sig-note">
          The abbreviation book could not be read, so nothing typed here will be
          expanded. Write the directions out in full.
        </p>
      )}

      {!compact && expandedFrom && (
        <p className="sig-note">
          <b>{expandedFrom}</b> expanded.{" "}
          <button type="button" className="linkish"
            onClick={() => { onChange(expandedFrom.toUpperCase());
                             setExpandedFrom(""); }}>
            Undo
          </button>
        </p>
      )}

      {/* DRAWN AT THE END OF THE DOCUMENT, not under the field.
          A dialog that clips what leaves it clipped this: in the mixture
          dialog the Directions field sits 44 pixels above the bottom of the
          box and the book needs 256, so most of the codes were simply cut
          off. Nothing a dialog does to its own overflow can reach it here. */}
      {showBook && book && where && createPortal(
        <div className="sig-book" ref={bookPanel}
             style={{
               position: "fixed",
               left: where.left, width: where.width,
               top: where.top, bottom: where.bottom,
               maxHeight: where.tall,
             }}>
          <div className="sig-find">
            <MagnifyingGlass size={14} />
            <input
              autoFocus
              value={filter}
              placeholder="Find a code, or the words it prints…"
              onChange={(e) => setFilter(e.target.value)}
              onKeyDown={(e) => {
                // One match and Enter takes it: the fast path for somebody who
                // knows what they want and is only here to spell it.
                if (e.key === "Enter" && hits === 1) {
                  e.preventDefault();
                  const only = shown[0][1][0];
                  append(only.code);
                }
              }}
            />
            {filter && (
              <button type="button" className="sig-clear"
                      onClick={() => setFilter("")} aria-label="Clear">
                <X size={13} />
              </button>
            )}
          </div>

          {/* The same book as a sheet, because an inspector asks for one on
              paper and a new dispenser is handed one on their first morning.
              Generated from this same list, so the printed copy and the
              software cannot disagree.

              Fetched rather than linked: an `<a href>` cannot carry the
              session's Authorization header, and the usual workaround puts the
              token in the query string, where it lands in every access log the
              request passes through. */}
          {/* TWO THINGS TO DO WITH THE BOOK, SIDE BY SIDE.
              They were one sentence, the printed sheet first and Personalise
              last after a line of explanation, so in a narrow panel the
              explanation wrapped and pushed Personalise onto a line of its
              own, below and indented, reading like an afterthought of the
              sentence above it. They are two equal choices and now sit as two,
              each with its own line saying what it is for. */}
          <div className="sig-sheet">
            <span className="sig-does">
              <button type="button" className="linkish" onClick={sheet}>
                {sheeting ? "Preparing…" : "Print the code sheet"}
              </button>
              <span className="muted">for the inspection file, or for a new
                dispenser</span>
            </span>
            {/* WHOSE BOOK IT IS. Two dispensers at one counter disagree about
                what `bd` should print and both are right about their own
                habit, so the book is theirs to change. Beside the printed
                sheet because that is where somebody already is when they
                notice a code says the wrong thing. */}
            <span className="sig-does">
              <button type="button" className="linkish sig-mine"
                      onClick={() => setPersonalising(true)}>
                Personalise my codes
              </button>
              <span className="muted">change what one prints, for you and
                nobody else</span>
            </span>
          </div>

          {/* CHANGING A CODE WITHOUT LEAVING THE SCRIPT, for the one-line
              case, and a way through to the whole book for everything else.
              A dispenser who notices `bd` says the wrong thing is mid-script;
              sending them to a settings page to fix one word would cost them
              the script they were on. */}
          {personalising && (
            <div className="modal-backdrop"
                 onClick={() => setPersonalising(false)}>
              <div className="modal modal-narrow"
                   onClick={(e) => e.stopPropagation()}>
                <ModalClose onClose={() => setPersonalising(false)} />
                <h3>Make these codes yours
                  <InfoHint>
                    A code you change prints your wording for you, at this
                    counter, and for nobody else. It stays until you put it
                    back, and putting it back restores exactly what was
                    installed.
                  </InfoHint>
                </h3>
                <ul className="sig-personal-what">
                  <li>Change what any code prints.</li>
                  <li>Stop a code you never use being offered at all.</li>
                  <li>Put any of it back, one code or all of them.</li>
                  <li>
                    An administrator can set a wording for the whole branch or
                    the whole pharmacy.
                  </li>
                </ul>
                <div className="modal-actions">
                  {/* THE WAY THROUGH TO THE REAL PAGE, which is where four
                      hundred codes can actually be read and filtered. */}
                  <Link to="/my-codes" className="btn"
                        onClick={() => setPersonalising(false)}>
                    Open my codes
                  </Link>
                </div>
              </div>
            </div>
          )}

          {hits === 0 ? (
            <p className="sig-none">
              Nothing matches &ldquo;{filter.trim()}&rdquo;. Type it in plain
              words instead. Anything the book does not know prints exactly as
              written.
            </p>
          ) : shown.map(([category, list]) => (
            <div key={category}>
              <h5>{GROUP_TITLES[category] ?? category}</h5>
              <ul>
                {list.map((c) => (
                  <li key={c.code}>
                    {/* Clicking appends rather than replaces: directions are
                        built from several codes, and a picker that overwrote the
                        field would make the second click undo the first. */}
                    <button type="button" onClick={() => append(c.code)}>
                      <b>{c.code}</b> {c.expansion}
                      {c.meaning && <span className="muted"> · {c.meaning}</span>}
                      {c.caution && (
                        <span className="sig-caution">
                          <Warning size={11} weight="fill" /> {c.caution}
                        </span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>, document.body)}
    </div>
  );

  async function sheet() {
    setSheeting(true);
    try {
      const file = await api.blob("/api/dosage-abbreviations/sheet.pdf");
      const url = URL.createObjectURL(file.body);
      // Opened rather than saved: somebody reaching for this is usually
      // checking a code, and printing it is one keystroke from there. The
      // browser's own viewer is also the print dialogue.
      window.open(url, "_blank", "noopener");
      // Revoked on a delay: released immediately, Safari cancels the load it
      // has not started yet.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      // The sheet is a convenience over a book that is already on screen.
      // Failing to fetch it is not worth taking over the dispenser's screen.
    } finally {
      setSheeting(false);
    }
  }

  /** Work out which word the caret is in, and whether to offer completions.
   *
   *  The word, not the field: `1t tds` with the caret at the end is completing
   *  `tds`, and the `1t` in front of it is already decided.
   */
  function track(text: string, caret: number) {
    const before = text.slice(0, caret);
    // A single-line field, so a space is the only thing that starts a word.
    const from = before.lastIndexOf(" ") + 1;
    const rest = text.slice(caret);
    const end = rest.search(/\s/);
    const to = end === -1 ? text.length : caret + end;
    const word = text.slice(from, to).replace(/[.,;]+$/, "");
    setTyping(word ? { word, from, to } : null);
  }

  /** Put the chosen code where the word being typed was.
   *
   *  Replaces that word rather than appending, because the dispenser has
   *  already typed the first letters of it — appending would leave `q qid`.
   */
  function take(entry: Entry) {
    if (!typing) return;
    const next = `${value.slice(0, typing.from)}${entry.code} ${value.slice(typing.to)}`
      .toUpperCase();
    setExpandedFrom("");
    onChange(next);
    setTyping(null);
    // Back into the field, caret after the space this just added, so the next
    // code can be typed without reaching for the mouse.
    const at = typing.from + entry.code.length + 1;
    requestAnimationFrame(() => {
      field.current?.focus();
      field.current?.setSelectionRange(at, at);
    });
  }

  function append(code: string) {
    setExpandedFrom("");
    onChange(`${value}${value && !value.endsWith(" ") ? " " : ""}${code} `
             .toUpperCase());
    setFilter("");
  }
}
