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
import ModalClose from "./ModalClose";
import { linesForTheRoll, typedLabelPreviewDoc } from "../print";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";
// `sticker` is taken in this file: it is the trimmed lines of the label.
import { sticker as labelPaper } from "../shellPrinter";

/** What fits on the roll these print on. */
const LINES = 16;

/** How many of the sixteen are offered before anything is typed.
 *
 *  Sixteen were, and ten of them were empty. A dialog that opens as a wall of
 *  identical blank boxes says nothing about what goes in them, scrolled on a
 *  1366x768 screen, and pushed Print below the fold. The boxes grow as they
 *  are filled; the count of what is left is said in words instead. */
const SHOWN_AT_FIRST = 6;
/** Empty lines kept below the last written one, so there is always somewhere
 *  to type next without pressing anything to get it. */
const SPARE = 2;

interface Kept {
  id: number;
  description: string;
  lines: string[];
  last_copies: number;
  times_printed: number;
}

/** A label the product ships, which this pharmacy has not kept.
 *
 *  Deliberately NOT a `Kept` with a null id. It has never been printed, it
 *  cannot be forgotten, and the moment the two share a type every piece of
 *  the list below has to ask which one it is holding. They are two lists
 *  because they are two things; picking one is the only thing they share.
 */
interface Starter {
  description: string;
  lines: string[];
}

export default function FreetypeLabel(
  { open, onClose, onPrint, inline = false }: {
    open: boolean;
    onClose: () => void;
    /** Hands the finished lines to whatever prints them. */
    onPrint: (lines: string[], copies: number) => Promise<void> | void;
    /** DRAWN AS A PANEL ON THE DISPENSARY CONSOLE RATHER THAN AS A DIALOG.
     *
     *  This was a modal over the console, and a modal is the wrong shape for
     *  it: typing a sixteen-line label is not a question to answer and get
     *  out of, it is work - and the console is where the person doing it
     *  already is, with the roll already chosen and the printer already
     *  routed. A quote is handled as a MODE of that screen for the same
     *  reason, with a banner saying what is going on and the bottom actions
     *  changed to suit, and this now matches it.
     *
     *  The state stays here: nothing outside needs the lines, and lifting
     *  them into a ten-thousand-line page to no purpose would be the worse
     *  change. What inline drops is the backdrop, the close button and the
     *  heading, because the console supplies all three. */
    inline?: boolean;
  },
) {
  const toast = useToast();
  const [kept, setKept] = useState<Kept[]>([]);
  const [starters, setStarters] = useState<Starter[]>([]);
  const [says, setSays] = useState("");
  const [find, setFind] = useState("");
  const [description, setDescription] = useState("");
  const [lines, setLines] = useState<string[]>(Array(LINES).fill(""));
  const [copies, setCopies] = useState("1");
  const [chosen, setChosen] = useState<number | null>(null);
  const [printing, setPrinting] = useState(false);
  const first = useRef<HTMLInputElement | null>(null);

  const load = useCallback((q: string) => {
    api.get<{ labels: Kept[]; starters?: Starter[]; says: string }>(
      `/api/labels/freetype${q ? `?q=${encodeURIComponent(q)}` : ""}`)
      .then((r) => {
        setKept(r.labels); setStarters(r.starters ?? []); setSays(r.says);
      })
      .catch(() => {
        setKept([]); setStarters([]);
        setSays("The kept labels could not be read.");
      });
  }, []);

  useEffect(() => {
    if (!open) return;
    setDescription(""); setLines(Array(LINES).fill("")); setCopies("1");
    setChosen(null); setFind(""); setShopLines([]); setStarters([]);
    load("");
    window.setTimeout(() => first.current?.focus(), 60);
  }, [open, load]);

  // Searching the kept list, debounced the way every other search here is.
  useEffect(() => {
    if (!open) return;
    const t = window.setTimeout(() => load(find.trim()), 200);
    return () => window.clearTimeout(t);
  }, [find, open, load]);

  /** A ready-made label into the editor, as a draft of this pharmacy's own.
   *
   *  `chosen` stays null on purpose, and it is the whole difference between
   *  this and `pick`. `chosen` means "this kept row is on screen", and it is
   *  what the print counts against and what the highlight follows. A starter
   *  is not a kept row: printing it must not credit a row that does not
   *  exist, and Keep must write a new one rather than edit nothing.
   */
  function start(label: Starter) {
    setChosen(null);
    setDescription(label.description);
    setLines([...label.lines, ...Array(LINES).fill("")].slice(0, LINES));
    setCopies("1");
    setShopLines([]);
  }

  function pick(label: Kept) {
    setChosen(label.id);
    setDescription(label.description);
    setLines([...label.lines, ...Array(LINES).fill("")].slice(0, LINES));
    setCopies(String(label.last_copies || 1));
    // The lines are replaced wholesale, so whatever the letterhead had put on
    // them is gone and the tick must not go on claiming otherwise.
    setShopLines([]);
  }

  /** The pharmacy's own details, on the first free lines rather than the last.
   *
   *  Appended where there is room instead of at a fixed position: a label with
   *  nine lines of its own should not have the address pushed to line fourteen
   *  with four blanks above it, and one with fourteen should not have it
   *  silently dropped. */
  /** Which lines the letterhead put on, so unticking takes those away.
   *
   *  A CHECKBOX HAS TO BE REVERSIBLE. This was a button - press it and the
   *  address is on the label for ever, or until you clear the lines by hand
   *  and retype the directions. A tick box says "this is on or off", so it
   *  has to be both, and that means remembering exactly what was added rather
   *  than guessing at the bottom few lines. */
  const [shopLines, setShopLines] = useState<string[]>([]);

  function removeCompany() {
    setLines((was) => {
      const drop = new Set(shopLines.map((l) => l.trim()).filter(Boolean));
      const kept = was.filter((l) => !drop.has(l.trim()));
      // The blank this put between the label and the letterhead goes with it.
      while (kept.length && kept[kept.length - 1].trim() === "") kept.pop();
      return [...kept, ...Array(LINES).fill("")].slice(0, LINES);
    });
    setShopLines([]);
  }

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
          setShopLines(r.lines.slice(0, Math.max(0, r.lines.length - dropped)));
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

  // THIS TILL'S LABEL PAPER, read where the preview is drawn so the
  // sticker on screen is the sticker in the printer.
  const paper = labelPaper();
  const used = lines.filter((l) => l.trim()).length;

  /** What the printer will be handed, built by the function that builds it
   *  for the printer. The preview is the print, not a drawing of it. */
  const sticker = linesForTheRoll(lines);
  /** How many boxes to draw: every line of the sticker, a couple spare to type
   *  into, and never fewer than the handful the dialog opens with. */
  const rows = Math.min(LINES, Math.max(SHOWN_AT_FIRST, sticker.length + SPARE));
  const left = LINES - sticker.length;

  /* THE SAME EDITOR, IN WHICHEVER SHELL IT IS BEING USED IN.
     Written once and wrapped, rather than two copies of a sixteen-line
     editor that would drift apart at the first change - which is the lesson
     the label preview already taught this product once. */
  const body = (
    <>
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
              {kept.length === 0 && starters.length === 0 && (
                <p className="muted ft-none">{says}</p>
              )}

              {/* WHAT THE PRODUCT SHIPS, BELOW WHAT THIS PHARMACY HAS KEPT
                  AND HEADED SO THAT THE TWO ARE NEVER MISTAKEN. A pharmacy's
                  own label is the one it trusts and must stay at the top of
                  its own list; these are an offer. Picking one is the same
                  act either way - it lands in the editor and can be changed
                  before anything comes off the roll. */}
              {starters.length > 0 && (
                <>
                  <div className="ft-group">Ready to use</div>
                  {starters.map((label) => (
                    <div key={`s:${label.description}`} className="ft-item">
                      <button type="button" onClick={() => start(label)}>
                        <span>{label.description}</span>
                      </button>
                    </div>
                  ))}
                </>
              )}
            </div>
          </div>

          {/* THE LABEL ITSELF. Numbered lines, because a pharmacist composing
              one is counting down the sticker as they go — but only as many as
              are being used, plus somewhere to type next. */}
          <div className="ft-lines">
            <div className="field">
              <label htmlFor="ft-desc">Called</label>
              <input id="ft-desc" ref={first} value={description}
                     onChange={(e) => setDescription(e.target.value)}
                     placeholder="How to find it again, e.g. ASPIRIN TABS" />
              {/* SAID, BECAUSE IT IS THE FIRST FIELD AND IT IS THE ONE THING
                  HERE THAT DOES NOT PRINT. Typed into without this, it is read
                  as the label's heading, and the sticker comes out with
                  nothing on top of it. */}
              <small className="ft-why">
                Only for finding it again in the list. It is not printed.
              </small>
            </div>

            {lines.slice(0, rows).map((line, i) => (
              <div className={`ft-line${i === 0 ? " is-first" : ""}`} key={i}>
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
            {/* WHAT IS LEFT, in words rather than in ten empty boxes.
                "More" only once there is something to be more than: on an
                empty label it said "16 more lines will fit", which implies
                somebody has already used some. */}
            <p className="ft-room">
              {left === 0
                ? "The sticker is full. Nothing else will fit on it."
                : sticker.length === 0
                  ? `The sticker holds ${left} lines.`
                  : `${left} more line${left === 1 ? "" : "s"} will fit.`}
            </p>
          </div>

          {/* WHAT COMES OFF THE ROLL, at the size it comes off at.
              The dialog without this is sixteen boxes and a Print button, and
              the one question somebody typing a label has — what will the
              sticker look like — had no answer on the screen at all.

              An iframe carrying the print stylesheet, so this is the document
              the printer is handed rather than a drawing of it. */}
          <div className="ft-sticker">
            <h5>What will print</h5>
            {/* THE FRAME IS THE PAPER'S HEIGHT, not a fixed 46mm. The sticker
                inside is drawn at its real millimetres, so a till on a 56x49
                roll had the bottom 3mm of its own preview cut off by the
                frame - and the bottom of a label is where the telephone
                number goes. */}
            {sticker.length === 0 ? (
              <p data-said className="muted ft-blank">
                Nothing typed yet. Whatever goes in the lines beside this shows
                here as it will come off the roll, with the first line bold.
              </p>
            ) : (
              <iframe title="What will print" className="ft-frame"
                      style={{ height: `${paper.tall + 1}mm` }}
                      srcDoc={typedLabelPreviewDoc(
                        sticker, { w: paper.wide, h: paper.tall })} />
            )}
            {/* THE PHARMACY'S OWN ROLL, NOT A GUESS AT IT. It said 58 x 42
                unconditionally while the sticker size is a setting on this
                till, so a pharmacy on a smaller roll was shown a label that
                fitted and handed one that did not. */}
            <small className="muted">
              Shown at {paper.wide} × {paper.tall} mm, this till's label paper.
              Change it under Settings · Printers.
            </small>
            {/* WHERE A PREPACK BELONGS, said once, here, because here is
                where it was being typed instead.

                "most of the medicine that is done for Free Type labels is
                the medicine that comes prepacked from the manufacturer eg.
                paracetamol comes in packs of 1000 tins" - and a sticker
                typed out here moves no stock, carries no batch and carries
                no expiry, so the drum stays at a thousand until a stocktake
                finds it short. Make packs does all three and prints this
                same roll. Not a refusal: a free-type label is still the
                right answer for a bottle already on the shelf. */}
            <small className="muted ft-prepack">
              Counting a bulk pack down into smaller ones? Do it from the
              medicine's own page, under Make packs — the stock moves across
              and the sticker carries its batch and expiry.
            </small>
          </div>
        </div>

        {/* EVERY BUTTON IN ONE ROW.
            The two tools had a band of their own above the actions, with its
            own rule and its own margins: about seventy pixels of dialog spent
            on separating buttons from buttons. On a full sixteen line label
            that band was part of what pushed the dialog past the bottom of a
            1366x768 counter screen. */}
        <div className="modal-actions">
          <div className="ft-tools">
            {/* A TICK, NOT A PRESS. Asked for by name: it reads as a
                property of the label rather than an action done to it, and
                unticking takes the letterhead off again - which the button
                could not do. */}
            <label className="ft-shop">
              <input type="checkbox" checked={shopLines.length > 0}
                     onChange={(e) => (e.target.checked
                       ? addCompany() : removeCompany())} />
              {/* Four words shorter. It shares a row with Keep, Copies and
                  Print, and the sentence was the reason that row did not
                  fit. The icon and the tick already say it is an addition
                  and that it is on. */}
              <Buildings size={14} /> Pharmacy details
            </label>
            <button type="button" className="btn secondary"
                    disabled={description.trim().length < 2 || used === 0}
                    title={description.trim().length < 2
                      ? "Give it a name first, so it can be found again"
                      : "Keep it for next time"}
                    onClick={keep}>
              <FloppyDisk size={14} /> Keep for next time
            </button>
          </div>
          {/* HOW MANY, BESIDE PRINT. It sat at the far end of the row above,
              which is the one place on the dialog somebody about to press
              Print is not looking. */}
          <label className="ft-copies">
            Copies
            <input type="number" min="1" max="99" value={copies}
                   aria-label="How many labels to print"
                   onChange={(e) => setCopies(e.target.value)} />
          </label>
          <BusyButton className="btn primary" busyLabel="Printing…"
                      disabled={printing || used === 0}
                      onClick={print}>
            <Printer size={14} /> Print
          </BusyButton>
        </div>
    </>
  );

  // ON THE CONSOLE: no backdrop, no close button, no heading. The console's
  // own banner says what is going on and its own control turns it off, which
  // is how the quote mode beside it works.
  if (inline) return <div className="ft-inline">{body}</div>;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="ft-title" onClick={onClose}>
      <div className="modal ft-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2 id="ft-title">Type a label
          <InfoHint>
            For something already on the shelf, or handed over the counter and
            paid at the till. Nothing is dispensed and nothing is claimed:
            this prints a sticker and that is all it does.
          </InfoHint>
        </h2>
        {body}
      </div>
    </div>
  );
}
