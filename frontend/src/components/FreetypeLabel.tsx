/** A label typed out and printed, with nothing dispensed behind it.
 *
 *  WHY THIS EXISTS AT ALL
 *
 *  Plenty of what a pharmacy sticks a label on was never dispensed: a bottle
 *  already on the shelf, something handed over the counter and paid at the
 *  till, a pack that needs directions and has no claim behind it. Making
 *  somebody raise a script to get a sticker means either a false dispensing in
 *  the record or a label written by hand, and both are worse than this.
 *
 *  WHAT THE SOFTWARE CONTRIBUTES, WHICH IS DELIBERATELY NOT MUCH
 *
 *  The lines are free text because the whole point is that it does not know
 *  what is going on the label. It is a typewriter with a memory. What it adds
 *  is that the same label prints again next week without being retyped, and
 *  that the pharmacy's own details go on without anybody copying them out of a
 *  letterhead and getting a digit wrong.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Buildings, FloppyDisk, MagnifyingGlass, Printer, Trash, X }
  from "@phosphor-icons/react";

import { api, errorText } from "../api";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";

/** What fits on the roll these print on. */
const LINES = 16;

interface Kept {
  id: number;
  description: string;
  lines: string[];
  last_copies: number;
  times_printed: number;
}

export default function FreetypeLabel(
  { open, onClose, onPrint }: {
    open: boolean;
    onClose: () => void;
    /** Hands the finished lines to whatever prints them. */
    onPrint: (lines: string[], copies: number) => Promise<void> | void;
  },
) {
  const toast = useToast();
  const [kept, setKept] = useState<Kept[]>([]);
  const [says, setSays] = useState("");
  const [find, setFind] = useState("");
  const [description, setDescription] = useState("");
  const [lines, setLines] = useState<string[]>(Array(LINES).fill(""));
  const [copies, setCopies] = useState("1");
  const [chosen, setChosen] = useState<number | null>(null);
  const [printing, setPrinting] = useState(false);
  const first = useRef<HTMLInputElement | null>(null);

  const load = useCallback((q: string) => {
    api.get<{ labels: Kept[]; says: string }>(
      `/api/labels/freetype${q ? `?q=${encodeURIComponent(q)}` : ""}`)
      .then((r) => { setKept(r.labels); setSays(r.says); })
      .catch(() => { setKept([]); setSays("The kept labels could not be read."); });
  }, []);

  useEffect(() => {
    if (!open) return;
    setDescription(""); setLines(Array(LINES).fill("")); setCopies("1");
    setChosen(null); setFind("");
    load("");
    window.setTimeout(() => first.current?.focus(), 60);
  }, [open, load]);

  // Searching the kept list, debounced the way every other search here is.
  useEffect(() => {
    if (!open) return;
    const t = window.setTimeout(() => load(find.trim()), 200);
    return () => window.clearTimeout(t);
  }, [find, open, load]);

  function pick(label: Kept) {
    setChosen(label.id);
    setDescription(label.description);
    setLines([...label.lines, ...Array(LINES).fill("")].slice(0, LINES));
    setCopies(String(label.last_copies || 1));
  }

  /** The pharmacy's own details, on the first free lines rather than the last.
   *
   *  Appended where there is room instead of at a fixed position: a label with
   *  nine lines of its own should not have the address pushed to line fourteen
   *  with four blanks above it, and one with fourteen should not have it
   *  silently dropped. */
  function addCompany() {
    api.get<{ lines: string[]; says: string }>("/api/labels/freetype/company")
      .then((r) => {
        setLines((was) => {
          const next = [...was];
          let at = 0;
          for (let i = next.length - 1; i >= 0; i -= 1) {
            if (next[i].trim() !== "") { at = i + 1; break; }
          }
          // One blank between the label and the letterhead, where there is
          // room for it.
          if (at > 0 && at < LINES) at += 1;
          let dropped = 0;
          for (const line of r.lines) {
            if (at >= LINES) { dropped += 1; continue; }
            next[at] = line;
            at += 1;
          }
          if (dropped) {
            toast.warn(`The label is full, so ${dropped} of the pharmacy's `
              + `${r.lines.length} lines did not fit.`);
          } else if (r.says && !r.says.startsWith("The pharmacy's name,")) {
            toast.warn(r.says);
          }
          return next;
        });
      })
      .catch((e) => toast.error(errorText(
        e, "The pharmacy's details could not be read.")));
  }

  function keep() {
    api.post<{ says: string }>("/api/labels/freetype", { description, lines })
      .then((r) => { toast.ok(r.says); load(find.trim()); })
      .catch((e) => toast.error(errorText(e, "That label was not kept.")));
  }

  function forget(label: Kept) {
    api.delete<{ says: string }>(`/api/labels/freetype/${label.id}`)
      .then((r) => {
        toast.ok(r.says);
        if (chosen === label.id) setChosen(null);
        load(find.trim());
      })
      .catch((e) => toast.error(errorText(e, "That label is still in the list.")));
  }

  async function print() {
    const printable = lines.map((l) => l.trimEnd());
    if (!printable.some((l) => l.trim())) {
      toast.warn("A label with nothing on it prints a blank sticker.");
      return;
    }
    setPrinting(true);
    try {
      await onPrint(printable, Math.max(1, Math.min(Number(copies) || 1, 99)));
      if (chosen !== null) {
        // Only so the list can put what is used most at the top.
        api.post(`/api/labels/freetype/${chosen}/printed`,
                 { copies: Number(copies) || 1 }).catch(() => {});
      }
    } catch (e) {
      toast.error(errorText(e, "Nothing came off the roll."));
    } finally {
      setPrinting(false);
    }
  }

  if (!open) return null;

  const used = lines.filter((l) => l.trim()).length;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="ft-title" onClick={onClose}>
      <div className="modal ft-modal" onClick={(e) => e.stopPropagation()}>
        <h2 id="ft-title">Type a label</h2>
        <p className="muted">
          For something already on the shelf, or handed over the counter and
          paid at the till. Nothing is dispensed and nothing is claimed: this
          prints a sticker and that is all it does.
        </p>

        <div className="ft-body">
          {/* KEPT LABELS, on the left and always visible. The list is the
              reason this is better than a typewriter, so it is not behind a
              tab. */}
          <div className="ft-kept">
            <div className="ft-find">
              <MagnifyingGlass size={14} />
              <input value={find} onChange={(e) => setFind(e.target.value)}
                     placeholder="Find a kept label"
                     aria-label="Find a kept label" />
            </div>
            <div className="ft-list">
              {kept.map((label) => (
                <div key={label.id}
                     className={`ft-item${chosen === label.id ? " is-chosen" : ""}`}>
                  <button type="button" onClick={() => pick(label)}>
                    <span>{label.description}</span>
                    {label.times_printed > 0 && (
                      <small>printed {label.times_printed}×</small>
                    )}
                  </button>
                  <button type="button" className="ft-forget"
                          title={`Take ${label.description} out of the list`}
                          aria-label={`Take ${label.description} out of the list`}
                          onClick={() => forget(label)}>
                    <Trash size={12} />
                  </button>
                </div>
              ))}
              {kept.length === 0 && <p className="muted ft-none">{says}</p>}
            </div>
          </div>

          {/* THE LABEL ITSELF. Sixteen lines, numbered, because a pharmacist
              composing one is counting down the sticker as they go. */}
          <div className="ft-lines">
            <div className="field">
              <label htmlFor="ft-desc">Called</label>
              <input id="ft-desc" ref={first} value={description}
                     onChange={(e) => setDescription(e.target.value)}
                     placeholder="How to find it again, e.g. ASPIRIN TABS" />
            </div>

            {lines.map((line, i) => (
              <div className="ft-line" key={i}>
                <span className="ft-no">{i + 1}</span>
                <input value={line}
                       aria-label={`Line ${i + 1}`}
                       maxLength={60}
                       onChange={(e) => setLines(lines.map(
                         (l, n) => (n === i ? e.target.value : l)))}
                       onKeyDown={(e) => {
                         // Enter walks down the label rather than submitting
                         // it: somebody typing sixteen lines presses it
                         // fifteen times on the way.
                         if (e.key === "Enter" && i < LINES - 1) {
                           e.preventDefault();
                           const next = e.currentTarget.closest(".ft-line")
                             ?.nextElementSibling?.querySelector("input");
                           (next as HTMLInputElement | null)?.focus();
                         }
                       }} />
              </div>
            ))}
          </div>
        </div>

        <div className="ft-foot">
          <button type="button" className="btn secondary" onClick={addCompany}>
            <Buildings size={14} /> Add the pharmacy's details
          </button>
          <button type="button" className="btn secondary"
                  disabled={description.trim().length < 2 || used === 0}
                  title={description.trim().length < 2
                    ? "Give it a name first, so it can be found again"
                    : "Keep it for next time"}
                  onClick={keep}>
            <FloppyDisk size={14} /> Keep for next time
          </button>
          <span className="spacer" />
          <label className="ft-copies">
            Copies
            <input type="number" min="1" max="99" value={copies}
                   aria-label="How many labels to print"
                   onChange={(e) => setCopies(e.target.value)} />
          </label>
        </div>

        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose}>
            <X size={14} weight="bold" /> Never mind
          </button>
          <BusyButton className="btn primary" busyLabel="Printing…"
                      disabled={printing || used === 0}
                      onClick={print}>
            <Printer size={14} /> Print
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
