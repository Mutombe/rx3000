/** One box at the top of every screen that finds anything you may see.
 *
 *  WHAT IT REPLACES
 *
 *  Eleven search boxes, each on the screen that owns one kind of thing. That
 *  works for somebody who already knows which of sixty screens a thing lives
 *  on, which is exactly the knowledge a new dispenser has not got and a busy
 *  one should not have to use. The question at the counter is "Moyo", or
 *  "021186", or "RX-10428" — never "which screen is this on".
 *
 *  WHY THE SCREENS ARE SEARCHED HERE AND THE RECORDS ARE SEARCHED THERE
 *
 *  The navigation is already in this browser, already filtered to what this
 *  person may open, so searching it costs nothing and answers before the
 *  keystroke has finished. "Where is stock take" is the commonest search in
 *  any system of this size and it should never wait on a network.
 *
 *  Records cannot work that way. Who may see which patient is decided by the
 *  session on the server — tenancy and branch scope, applied inside the
 *  SQLAlchemy session — and the only safe place to ask is there. See
 *  `services/global_search` for why that is also the argument against holding
 *  a search index.
 *
 *  WHAT THE COLOURS SAY
 *
 *  The kind of thing, not the category. Ten categories do not want ten hues:
 *  this sheet has about six distinguishable semantic colours and a stated rule
 *  about them — if everything is loud, nothing is. So five families, each
 *  already meaning this elsewhere in the product: people, medicine, work in
 *  progress, money, and the neutral one for navigation. The heading says which
 *  category; the colour says what sort of thing is under it.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { MagnifyingGlass } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { holdEscape } from "../escape";
import { useToast } from "./Toast";

/** A screen somebody may open, as the navigation already filtered it. */
export interface Screen {
  to: string;
  label: string;
  section: string;
}

interface Hit {
  id: number;
  title: string;
  subtitle: string;
  note: string;
  /** Where it opens. Empty for a thing with no page of its own — a published
   *  drug code, a prescriber on the national register — and those are copied
   *  instead, because for those the value IS the text. */
  to: string;
}

interface Group {
  key: string;
  label: string;
  family: string;
  hits: Hit[];
  /** Whether more matched than are shown. Deliberately a yes/no: the server
   *  asks for one more row than it shows, so it knows there are more and does
   *  not know how many, and inventing a number here would be the
   *  cap-reported-as-a-total mistake in a new place. */
  more: boolean;
}

interface Answer {
  query: string;
  groups: Group[];
  searched: string[];
  said: string;
  /** What the server read the query as: "code", "phone", "script", "sale",
   *  "waybill", or "words" when the shape said nothing. Shown, because a
   *  reordered list is a claim about what somebody meant and a search that
   *  silently decides is one nobody can correct. */
  read_as: string;
  took_ms: number;
}

/** What each shape is called, in words, for the line above the results. */
const READ_AS: Record<string, string> = {
  code: "read as a funder code",
  phone: "read as a telephone number",
  script: "read as a script number",
  sale: "read as a sale number",
  waybill: "read as a waybill number",
};

/** How long to wait after the last keystroke. Long enough that typing a
 *  surname is one request rather than six; short enough that it feels like it
 *  answered while you were still typing. */
const SETTLE = 140;

/** Screens shown at most. The navigation is small and a long list of screens
 *  would push the records — the thing that needed a server — off the panel. */
const SCREENS_AT_MOST = 4;

export default function TopSearch({ screens }: { screens: Screen[] }) {
  const navigate = useNavigate();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const [at, setAt] = useState(0);
  const box = useRef<HTMLInputElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  /** What the newest request was for, so an older answer that arrives late
   *  cannot overwrite a newer one. `api.get` has no abort, and a slow reply
   *  for "mo" landing after the reply for "moyo" would show the wrong list
   *  under the right text. */
  const newest = useRef("");

  const term = q.trim();

  /* THE SCREENS, ANSWERED HERE AND NOW.
     Matched on the label and on the section, so "stock" finds every screen in
     the Stock section as well as the one called Stock. */
  const foundScreens = useMemo(() => {
    const want = term.toLowerCase();
    if (want.length < 2) return [];
    return screens
      .filter((s) => s.label.toLowerCase().includes(want)
        || s.section.toLowerCase().includes(want))
      // A label that STARTS with what was typed is what was meant more often
      // than one that merely contains it: "stock" should offer Stock before
      // Stock take, and "take" should offer Stock take at all.
      .sort((a, b) => {
        const aStarts = a.label.toLowerCase().startsWith(want) ? 0 : 1;
        const bStarts = b.label.toLowerCase().startsWith(want) ? 0 : 1;
        return aStarts - bStarts || a.label.localeCompare(b.label);
      })
      .slice(0, SCREENS_AT_MOST);
  }, [term, screens]);

  /* THE RECORDS, FROM THE SERVER THAT KNOWS WHO IS ASKING. */
  useEffect(() => {
    if (term.length < 2) {
      setAnswer(null);
      setFailed("");
      return undefined;
    }
    const timer = window.setTimeout(() => {
      newest.current = term;
      setBusy(true);
      api.get<Answer>(`/api/search?q=${encodeURIComponent(term)}`)
        .then((a) => {
          if (newest.current !== term) return;
          setAnswer(a);
          setFailed("");
        })
        .catch((e) => {
          if (newest.current !== term) return;
          setAnswer(null);
          setFailed(errorText(e, "The search could not be run."));
        })
        .finally(() => { if (newest.current === term) setBusy(false); });
    }, SETTLE);
    return () => window.clearTimeout(timer);
  }, [term]);

  /* ONE FLAT LIST, so the arrow keys can walk the whole panel rather than one
     group at a time. Screens first: they are instant and they are the
     commonest thing anybody is after. */
  const rows = useMemo(() => {
    const out: { kind: string; family: string; hit: Hit }[] = [];
    for (const s of foundScreens) {
      out.push({
        kind: "Screens", family: "place",
        hit: { id: -1, title: s.label, subtitle: s.section, note: "", to: s.to },
      });
    }
    for (const g of answer?.groups ?? []) {
      for (const hit of g.hits) out.push({ kind: g.label, family: g.family, hit });
    }
    return out;
  }, [foundScreens, answer]);

  // Keep the highlight in range as the list narrows under typing.
  useEffect(() => {
    setAt((i) => Math.min(i, Math.max(0, rows.length - 1)));
  }, [rows.length]);

  const close = useCallback(() => setOpen(false), []);

  // Escape closes this before anything behind it, through the one stack that
  // decides what Escape means.
  useEffect(() => {
    if (!open) return undefined;
    return holdEscape(close, "the search");
  }, [open, close]);

  // Clicking anywhere else closes it. A panel this large left open over the
  // dispensary is in the way of the work.
  useEffect(() => {
    if (!open) return undefined;
    const away = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  /* REACHABLE WITHOUT THE MOUSE, from anywhere.
     Ctrl+K is what every other product of this shape uses, so it is the one
     nobody has to be told. "/" is the other, and it is only taken when the
     cursor is not already in something that accepts typing — stealing "/"
     from somebody entering a dose would be unforgivable. */
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const inField = (() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el) return false;
        return el.tagName === "INPUT" || el.tagName === "TEXTAREA"
          || el.tagName === "SELECT" || el.isContentEditable;
      })();
      if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        box.current?.focus();
        box.current?.select();
        setOpen(true);
      } else if (e.key === "/" && !inField) {
        e.preventDefault();
        box.current?.focus();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  function go(row: { hit: Hit } | undefined) {
    if (!row) return;
    const { to, title } = row.hit;
    if (to) {
      setOpen(false);
      setQ("");
      navigate(to);
      return;
    }
    /* NO PAGE, SO THE VALUE IS THE ANSWER.
       A published drug code and a prescriber on the national register have no
       screen of their own, and what somebody wanted was the text — a code to
       type into the field a funder adjudicates on. Taking them nowhere would
       be a dead row; copying it is the thing they were going to do next. */
    navigator.clipboard?.writeText(title).then(
      () => toast.ok(`${title} copied.`),
      () => toast.warn(`${title} could not be copied. It is ${title}.`),
    );
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setAt((i) => Math.min(i + 1, rows.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setAt((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(rows[at]);
    }
    // Escape is deliberately not handled here: `holdEscape` owns it, so there
    // is one answer to what Escape closes rather than two that can disagree.
  }

  /* The headings, in the order the rows are in, so a group's name is drawn
     once above its first row rather than on every row. */
  let lastKind = "";

  const showPanel = open && term.length >= 2;

  return (
    <div className="gs" ref={wrap}>
      <div className="gs-field">
        <MagnifyingGlass size={14} weight="bold" aria-hidden="true" />
        <input
          ref={box}
          className="gs-box"
          type="search"
          value={q}
          onChange={(e) => { setQ(e.target.value); setAt(0); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKey}
          placeholder="Search patients, medicines, scripts, codes…"
          aria-label="Search everything you have access to"
          aria-expanded={showPanel}
          autoComplete="off"
        />
        {/* IT IS WORKING, SAID WHILE IT WORKS. The screens answer on the
            keystroke and the records a moment later, so without this the
            panel looks finished at the instant it is least complete - and
            somebody reads "no patients" off a list that has not got them
            yet. */}
        {busy && <span className="gs-busy" aria-label="Searching" />}
        {/* Ctrl+K, shown rather than documented elsewhere. Looking at the box
            is how somebody learns the key for it. */}
        {!busy && <kbd className="gs-key" aria-hidden="true">Ctrl K</kbd>}
      </div>

      {showPanel && (
        <div className="gs-panel" role="listbox">
          {failed && <p className="gs-none">{failed}</p>}

          {/* WHY THESE ARE IN THIS ORDER. The server lifts funder codes above
              patients for "021186" and patients above codes for "0772", and
              without a word about it the panel looks as though it ordered
              itself differently on two similar searches. */}
          {!failed && !!rows.length && answer?.read_as
            && READ_AS[answer.read_as] && (
            <p className="gs-shape">{READ_AS[answer.read_as]}</p>
          )}

          {rows.map((row, i) => {
            const heading = row.kind !== lastKind ? row.kind : "";
            lastKind = row.kind;
            const group = answer?.groups.find((g) => g.label === row.kind);
            return (
              <div key={`${row.kind}-${row.hit.id}-${i}`}>
                {heading && (
                  <div className={`gs-head gs-fam-${row.family}`}>
                    <span>{heading}</span>
                    {/* HONEST ABOUT WHAT IS NOT SHOWN. A panel that quietly
                        shows six of two hundred is the same lie as a total
                        reporting its own cap. */}
                    {group?.more && <span className="gs-more">more than these</span>}
                  </div>
                )}
                <div
                  role="option"
                  aria-selected={i === at}
                  className={`gs-row gs-fam-${row.family}${i === at ? " is-at" : ""}`}
                  onMouseEnter={() => setAt(i)}
                  onClick={() => go(row)}
                >
                  <span className="gs-title">{row.hit.title}</span>
                  <span className="gs-sub">{row.hit.subtitle}</span>
                  {row.hit.note && <span className="gs-note">{row.hit.note}</span>}
                </div>
              </div>
            );
          })}

          {!failed && !rows.length && (
            <p className="gs-none">
              {busy
                ? "Looking…"
                : <>
                    Nothing you have access to matches “{term}”.
                    {/* WHAT WAS LOOKED THROUGH, so an empty answer is not read
                        as "no such thing". A cashier who may not see orders
                        gets nothing for a supplier's name, and without this
                        the box has told them the supplier does not exist. */}
                    {answer?.searched?.length
                      ? ` Searched ${answer.searched.length} kinds of record you
                          have access to.`.replace(/\s+/g, " ")
                      : ""}
                  </>}
            </p>
          )}

          {!!rows.length && (
            <div className="gs-foot">
              <span>↑↓ to move · Enter to open · Esc to close</span>
              {/* The real cost, from where it really runs. See the note in
                  services/global_search on why this is measured and sent
                  rather than assumed. */}
              {answer?.took_ms ? <span>{Math.round(answer.took_ms)} ms</span> : null}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
