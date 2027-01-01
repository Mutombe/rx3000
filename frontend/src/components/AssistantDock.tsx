/** RX-Assistant in the corner, where somebody can ask without leaving the work.
 *
 *  The whole value of an assistant in a dispensary is that the question arrives
 *  mid-script, with a patient at the counter. Sending somebody to a separate
 *  page to ask it means abandoning what they were doing, which is the reason
 *  they will not ask.
 *
 *  So it opens over the screen they are on, and the routes it draws navigate
 *  the page behind it. On a narrow screen it takes the whole width, because a
 *  380px panel on a 400px phone is a panel with no room to read in.
 *
 *  Open by default the first time, and never again once somebody has closed
 *  it. A thing that reappears after being dismissed is not a feature, it is a
 *  pop-up.
 */
import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import ClaudeIcon from "./ClaudeIcon";
import { X, ArrowSquareOut, CornersOut, CornersIn, NotePencil }
  from "@phosphor-icons/react";
import { Link, useLocation } from "react-router-dom";

import { readStored, writeStored } from "../storage";
import { clearThread, getThread, subscribeThread } from "../assistantThread";
import AssistantChat from "./AssistantChat";

const OPEN = "assistant_dock_open";
const SEEN = "assistant_dock_seen";
const BIG = "assistant_dock_big";
//: Where somebody dragged it to, as a distance from the bottom-right corner.
//: Kept per browser, like the size beside it: where a panel should sit
//: depends on what the person is doing and on their screen, and neither is
//: a thing the pharmacy should decide for them.
const SPOT = "assistant_dock_spot";

/** Whether the dock should be showing. Read once at mount and kept here, so
 *  the top bar button and the dock cannot disagree about it. */
/** Screens whose primary action sits where this panel does.
 *
 *  The dock is fixed to the bottom right at 480 by 347. The dispensary's
 *  Finish button is in the same corner, and measuring it at 1500x980 and at
 *  1366x768 showed the button was not reachable at all: on a first sign-in
 *  the panel opened itself straight over it, so a dispenser's first script
 *  could not be completed until they worked out that the chat window had to
 *  be closed. Raising the button above the panel does not work, because the
 *  sticky row is inside an ancestor that traps it in its own stacking
 *  context, and fighting that would be fragile in both directions.
 *
 *  So the panel does not OPEN ITSELF here. It is still one press away on the
 *  top bar, which is where somebody reaches for it deliberately, and it still
 *  opens itself everywhere else, which is what made it discoverable. */
const CROWDED = [/^\/dispense/, /^\/till/, /^\/pos/];

export function useDock() {
  const crowded = CROWDED.some((r) => r.test(window.location.pathname));
  const [open, setOpen] = useState(() => {
    try {
      // On for everybody, the first time. That was the decision, and the
      // reason is that nobody goes looking for an assistant they have not
      // seen. After that it is whatever they last chose.
      //
      // Except where it would land on the work: see CROWDED above. A first
      // run there leaves it closed and unremembered, so the next screen
      // still introduces it.
      if (readStored(SEEN) !== "1") return !crowded;
      return readStored(OPEN) === "1";
    } catch { return !crowded; }
  });
  const set = (next: boolean) => {
    setOpen(next);
    try { writeStored(OPEN, next ? "1" : "0"); writeStored(SEEN, "1"); } catch { /* private window */ }
  };
  // Read inside the handler rather than captured, so the binding below does not
  // have to be torn down and rebuilt every time the dock opens or closes.
  const openRef = useRef(open);
  openRef.current = open;

  // Ctrl with K, which is what every other assistant in the world opens on,
  // so nobody has to be told. Bound once here rather than in the panel,
  // because the point of it is opening the panel when it is not there.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        set(!openRef.current);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return { open, setOpen: set };
}

export default function AssistantDock({ open, onClose }: {
  open: boolean;
  onClose: () => void;
}) {
  const panel = useRef<HTMLDivElement | null>(null);
  // Wide, for an answer with a diagram in it, and remembered. A dock that is
  // the right size for "where is the register" is the wrong size for a claim
  // lifecycle drawn across it.
  const [big, setBig] = useState(() => {
    try { return readStored(BIG) === "1"; } catch { return false; }
  });
  const grow = (next: boolean) => {
    setBig(next);
    try { writeStored(BIG, next ? "1" : "0"); } catch { /* private window */ }
  };
  // Not on top of the page it is a smaller copy of. Two views of one
  // conversation side by side is a choice nobody should have to make about
  // which one to type into.
  const onItsOwnPage = useLocation().pathname.startsWith("/assistant");

  /** WHERE IT SITS, AND THE DRAG THAT MOVES IT.
   *
   *  Asked for: "the RX-Assistant dock should be possible to swerve to
   *  other areas of the interface, sort of drag and move". It is pinned to
   *  the bottom-right, which is the right default and the wrong place when
   *  the thing being read is underneath it.
   *
   *  Held as an offset FROM the bottom-right rather than as a left/top, so
   *  it keeps its corner when the window is resized - a panel stored at
   *  x:1400 is off-screen on a laptop, and a till and an office machine are
   *  not the same width.
   *
   *  Dragged by the header only: a drag anywhere on the panel would take
   *  the conversation with it the moment somebody tried to select a line of
   *  an answer to copy. */
  const [spot, setSpot] = useState<{ dx: number; dy: number }>(() => {
    try {
      const said = JSON.parse(readStored(SPOT) || "null");
      return said && typeof said.dx === "number" && typeof said.dy === "number"
        ? said : { dx: 0, dy: 0 };
    } catch { return { dx: 0, dy: 0 }; }
  });
  const dragFrom = useRef<{ x: number; y: number; dx: number; dy: number } | null>(null);

  /** Keep it on the screen, whatever was stored and wherever it was let go.
   *  A panel dragged half off the edge and left there is one nobody can get
   *  back, because the thing you would grab to move it is the part that is
   *  gone. */
  const holdOn = useCallback((dx: number, dy: number) => {
    const box = panel.current?.getBoundingClientRect();
    const w = box?.width ?? 480;
    const h = box?.height ?? 420;
    const edge = 16;
    return {
      dx: Math.min(Math.max(dx, -(window.innerWidth - w - edge)), 0),
      dy: Math.min(Math.max(dy, -(window.innerHeight - h - edge)), 0),
    };
  }, []);

  function startDrag(e: React.PointerEvent) {
    // Not from a button in the header: those are its controls.
    if ((e.target as HTMLElement)?.closest("button, a")) return;
    dragFrom.current = { x: e.clientX, y: e.clientY, dx: spot.dx, dy: spot.dy };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  }
  function onDrag(e: React.PointerEvent) {
    const from = dragFrom.current;
    if (!from) return;
    setSpot(holdOn(from.dx + (e.clientX - from.x),
                   from.dy + (e.clientY - from.y)));
  }
  function endDrag(e: React.PointerEvent) {
    if (!dragFrom.current) return;
    dragFrom.current = null;
    try { (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId); }
    catch { /* the pointer was already gone */ }
    try { writeStored(SPOT, JSON.stringify(spot)); } catch { /* private */ }
  }

  /** A window that shrank must not leave it outside. */
  useEffect(() => {
    if (!open) return;
    const settle = () => setSpot((was) => holdOn(was.dx, was.dy));
    window.addEventListener("resize", settle);
    return () => window.removeEventListener("resize", settle);
  }, [open, holdOn]);

  // Only to know whether there is anything to put down; the conversation
  // itself is drawn by the chat.
  const thread = useSyncExternalStore(subscribeThread, getThread, getThread);

  /** THE PAGE LEAVES ROOM FOR IT, AND THAT IS NOT DECORATION.
   *
   *  This dock says, a few lines down, that there is no scrim because "the
   *  page behind stays usable on purpose". It is not: it is an opaque panel
   *  thirty rems wide and up to thirty-eight tall, fixed over the
   *  bottom-right corner, and everything under it is unreachable. Measured
   *  on a supplier's record with the dock open - "Record an invoice" sat
   *  behind it and a click on that button resolved to `div.ax-thread`, so
   *  the press never reached the button at all.
   *
   *  Reported from the counter as the buttons themselves being broken:
   *  "it seems the crude buttons are not opening any modals inclusinf the
   *  adding of invoices". Nothing was wrong with the buttons.
   *
   *  So the page is told how tall the dock is and pads its foot by that
   *  much, which means anything the page offers can always be scrolled
   *  clear of it. Measured rather than assumed, because the dock grows with
   *  its conversation and doubles in `is-big`. */
  useEffect(() => {
    const root = document.documentElement;
    if (!open || onItsOwnPage) {
      root.classList.remove("ax-docked");
      root.style.removeProperty("--ax-dock-h");
      return;
    }
    root.classList.add("ax-docked");
    const say = () => {
      const box = panel.current?.getBoundingClientRect();
      if (box) root.style.setProperty("--ax-dock-h", `${Math.ceil(box.height)}px`);
    };
    say();
    const watch = typeof ResizeObserver === "undefined" ? null
      : new ResizeObserver(say);
    if (watch && panel.current) watch.observe(panel.current);
    return () => {
      watch?.disconnect();
      root.classList.remove("ax-docked");
      root.style.removeProperty("--ax-dock-h");
    };
  }, [open, onItsOwnPage, big]);

  // Escape closes it, like every other layer in this product. Bound only while
  // it is open, so it cannot swallow Escape from the script underneath.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      // AND SPENT, so a dialog opened from inside the dock does not go with
      // it. `ModalClose` now carries Escape for every dialog in the product
      // (modalEscape.ts), and the rule it reads is `preventDefault` - so a
      // layer that takes the key has to say that it took it.
      e.preventDefault();
      onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open || onItsOwnPage) return null;

  return (
    // No scrim. The page behind stays usable on purpose: the routes it draws
    // point at that page, and a layer that blocks the thing it is pointing at
    // would be pointing at nothing.
    <aside className={`ax-dock${big ? " is-big" : ""}`} ref={panel}
           aria-label="RX-Assistant"
           style={{ transform: `translate(${spot.dx}px, ${spot.dy}px)` }}>
      {/* THE HEADER IS THE HANDLE. `touch-action: none` on it is what lets a
          pointer drag work on a touchscreen till: without it the browser
          claims the gesture for scrolling and the panel never moves. */}
      <header className="ax-dock-head ax-dock-grab"
              onPointerDown={startDrag}
              onPointerMove={onDrag}
              onPointerUp={endDrag}
              onPointerCancel={endDrag}
              onDoubleClick={() => {
                setSpot({ dx: 0, dy: 0 });
                try { writeStored(SPOT, ""); } catch { /* private */ }
              }}
              title="Drag to move it. Double-click to put it back.">
        <span className="ax-dock-name">
          <ClaudeIcon size={14} /> RX-Assistant
        </span>
        <span className="ax-dock-acts">
          {/* The thread now survives being closed, reopened, made bigger and
              navigated away from, which is the point of it. That makes a way
              to put it down deliberately necessary: without one the only way
              to start a fresh question was to lose the last one by accident,
              which is what this was doing before. */}
          {thread.length > 0 && (
            <button type="button" className="ax-dock-btn" onClick={clearThread}
                    title="Start a new conversation"
                    aria-label="Start a new conversation">
              <NotePencil size={15} />
            </button>
          )}
          <button type="button" className="ax-dock-btn" onClick={() => grow(!big)}
                  title={big ? "Make it smaller" : "Make it bigger"}
                  aria-label={big ? "Make it smaller" : "Make it bigger"}>
            {big ? <CornersIn size={15} /> : <CornersOut size={15} />}
          </button>
          <Link to="/assistant" className="ax-dock-btn" title="Open the full page"
                aria-label="Open the full page">
            <ArrowSquareOut size={15} />
          </Link>
          <button type="button" className="ax-dock-btn" onClick={onClose}
                  title="Close" aria-label="Close">
            <X size={15} />
          </button>
        </span>
      </header>
      <AssistantChat compact />
    </aside>
  );
}
