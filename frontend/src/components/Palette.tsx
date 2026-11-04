/** The command palette: everything the system can do, by typing its name.
 *
 *  WHY THIS IS THE IMPORTANT HALF
 *
 *  There are twelve function keys. A pharmacy system has hundreds of actions
 *  worth reaching. Those two facts mean a shortcut scheme built only on keys
 *  can never cover the work, and the shortcuts that do exist are the ones that
 *  happened to be added first rather than the ones used most.
 *
 *  This removes the budget. Every registered command is reachable by typing
 *  part of its name, whether or not it has a key, so the question stops being
 *  "which key is free" and becomes "what should this be called". Somebody
 *  adding a feature next year registers a command beside it and it is
 *  immediately here, with no key to claim and nobody to ask.
 *
 *  Keys and the palette are not alternatives. A key is for the six things
 *  somebody does three hundred times a day and has in their fingers. The
 *  palette is for the other three hundred things, and for finding out that the
 *  six exist in the first place: the key is shown next to the name, so looking
 *  something up is how people learn the key for it.
 *
 *  WHY A COMMAND THAT CANNOT RUN IS SHOWN ANYWAY
 *
 *  Dimmed, with the reason beside it. A command that disappears when
 *  unavailable teaches nothing: somebody searching for "Finish" with an empty
 *  script finds nothing and concludes the system cannot do it. Shown and
 *  dimmed, they find it and read why — no patient on the script yet — which is
 *  the answer they actually wanted.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import { Command, all, available, search, watch } from "../commands";
import ModalClose from "./ModalClose";
import { holdEscape } from "../escape";
import { KeyCap } from "./KeyMap";

/** How many to draw. Searching narrows fast and a list longer than this is
 *  one nobody reads to the bottom of; the count below says what was left out
 *  so the list never silently lies about how much it found. */
const MOST = 40;

export default function Palette({ open, onClose }: {
  open: boolean;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  // The registry changes as screens mount, so the list is rebuilt when it does
  // rather than captured once when the palette opened.
  const [version, setVersion] = useState(0);
  const box = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => watch(() => setVersion((v) => v + 1)), []);

  // Opening clears what was typed last time. A palette that remembers is a
  // palette that runs the wrong thing on a fast double press.
  useEffect(() => {
    if (!open) return;
    setQuery("");
    setAt(0);
    // After paint, or the field is not there to take the cursor yet.
    const t = window.setTimeout(() => box.current?.focus(), 0);
    return () => window.clearTimeout(t);
  }, [open]);

  // Escape closes this before anything behind it. Registered rather than
  // handled locally so it joins the one stack that decides what Escape means,
  // and a dialog underneath is not closed as well on a single press.
  useEffect(() => {
    if (!open) return undefined;
    return holdEscape(onClose, "the command palette");
  }, [open, onClose]);

  const hits = useMemo(
    // `version` is what makes this recompute when a screen registers.
    () => search(query, all()),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [query, version, open],
  );

  // Keep the highlighted row in range as the list narrows under typing.
  useEffect(() => {
    setAt((i) => Math.min(i, Math.max(0, hits.length - 1)));
  }, [hits.length]);

  // And in view, for a list longer than the box.
  useEffect(() => {
    if (!open) return;
    list.current?.querySelector<HTMLElement>(".pal-row.is-at")
      ?.scrollIntoView({ block: "nearest" });
  }, [at, open]);

  if (!open) return null;

  function go(command: Command | undefined) {
    if (!command || !available(command)) return;
    // Closed first. A command that opens a dialog would otherwise open it
    // behind this one, and the palette would be the thing on top.
    onClose();
    command.run();
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown" || (e.key === "n" && e.ctrlKey)) {
      e.preventDefault();
      setAt((i) => Math.min(i + 1, hits.length - 1));
    } else if (e.key === "ArrowUp" || (e.key === "p" && e.ctrlKey)) {
      e.preventDefault();
      setAt((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(hits[at]);
    }
    // Escape is deliberately not handled here. `holdEscape` above owns it, so
    // there is one answer to what Escape closes and not two that can disagree.
  }

  const shown = hits.slice(0, MOST);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal palette" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <input
          ref={box}
          className="pal-box"
          value={query}
          onChange={(e) => { setQuery(e.target.value); setAt(0); }}
          onKeyDown={onKey}
          placeholder="What do you want to do?"
          aria-label="Search for a command"
          autoComplete="off"
        />
        <div className="pal-list" ref={list} role="listbox">
          {shown.map((command, i) => {
            const can = available(command);
            return (
              <div
                key={command.id}
                role="option"
                aria-selected={i === at}
                aria-disabled={!can}
                className={`pal-row${i === at ? " is-at" : ""}`
                  + `${can ? "" : " is-off"}`}
                onMouseEnter={() => setAt(i)}
                onClick={() => go(command)}
              >
                <span className="pal-title">{command.title}</span>
                {/* Why it cannot run, rather than a dimmed row that says
                    nothing. This is the answer somebody was looking for when
                    they searched for a command that is not available. */}
                {!can && command.because && (
                  <span className="pal-because">{command.because}</span>
                )}
                {command.group && <span className="pal-group">{command.group}</span>}
                {/* The key, where there is one. Looking a command up is how
                    anybody learns the key for it. */}
                {command.keys && <KeyCap combo={command.keys} />}
              </div>
            );
          })}
          {!shown.length && (
            <div className="pal-none">
              Nothing here matches “{query}”. Commands are named for what they
              do, so try the verb: find, add, print, finish.
            </div>
          )}
        </div>
        <div className="pal-foot">
          {hits.length > MOST
            ? `${shown.length} of ${hits.length} shown. Keep typing to narrow it.`
            : `${hits.length} command${hits.length === 1 ? "" : "s"} here`}
          <span className="pal-hint">
            <KeyCap combo="Enter" /> run
            <KeyCap combo="Esc" /> close
          </span>
        </div>
      </div>
    </div>
  );
}
