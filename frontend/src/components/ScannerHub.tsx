/** One scanner for the whole workstation, however it is plugged in.
 *
 *  WHY THIS REPLACED A BUTTON ON EVERY SCREEN
 *
 *  The phone pairing started life as a control mounted on the dispensing
 *  screen, then the till, then receiving, then inventory, then the stock
 *  count. Five copies, five toolbars getting wider, and the obvious next step
 *  was a sixth. That was the wrong shape and it was wrong for a reason worth
 *  writing down:
 *
 *  **A scanner belongs to the workstation, not to the screen.** Nobody puts a
 *  "connect your USB scanner" button on each page, because the scanner is
 *  plugged into the machine and whatever is on screen receives what it types.
 *  A borrowed phone is the same fact with a different cable. So it is paired
 *  once, from the top bar, beside the branch it belongs to — and every screen
 *  simply listens.
 *
 *  HOW THE TWO KINDS OF SCANNER MEET
 *
 *  A counter scanner is a keyboard: it types the digits and presses Enter. A
 *  phone is a camera on the end of a network connection. Both are reduced to
 *  the same event here — a string arrived — and delivered through one
 *  subscription, so a screen is written once and works with either. Adding a
 *  third kind later means teaching this file about it and changing no screen
 *  at all.
 *
 *  WHO RECEIVES A SCAN
 *
 *  The most recently mounted listener, not all of them. Screens come and go
 *  with the route, and a dialog opened on top of a page is the thing the
 *  operator is looking at, so it takes the scan the way it would take the
 *  keyboard. Anything underneath stays subscribed and gets it back when the
 *  thing above closes.
 */
import {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState,
} from "react";
import { useNavigate } from "react-router-dom";

import { api, apiBase, errorText } from "../api";
import { readStored, writeStored } from "../storage";
import { useToast } from "./Toast";
import { useWedgeScanner } from "./Scanner";

/** The counter's own pairing, so a reload does not drop the phone. */
const HELD = "scanner_link";

export interface Link {
  id: number; code: string; status: string; station: string;
  device: string; expires_at: string;
  /** The address the symbol carries, so a phone's own camera has somewhere to
   *  send the person. Decided by the server, which knows what address this
   *  deployment is reachable on from outside; see `scanner_link.address`. */
  url?: string;
  /** What claimed it, in words, where the phone said enough to tell. */
  device_said?: string;
}

interface Listener {
  id: number;
  /** What this screen calls itself, for the indicator to name. */
  station: string;
  /** `source` is how the code was read: a decoder off the bars, or the
   *  camera off the printed digits. It decides whether the reading may act
   *  on its own, so it must not be dropped on the way through here. */
  handler: (code: string, format?: string, source?: string) => void;
  enabled: boolean;
}

interface Hub {
  link: Link | null;
  live: boolean;
  asking: boolean;
  /** What the scan would currently land in, or "" when nothing is listening. */
  target: string;
  offer: () => Promise<void>;
  /** A fresh code on the same pairing, for a panel somebody is looking at. */
  roll: () => Promise<void>;
  stop: () => Promise<void>;
  subscribe: (l: Listener) => () => void;
  bump: (id: number, patch: Partial<Listener>) => void;
}

const HubContext = createContext<Hub | null>(null);

let nextId = 1;

export function ScannerProvider({ children }: { children: React.ReactNode }) {
  const toast = useToast();
  const navigate = useNavigate();
  const [link, setLink] = useState<Link | null>(null);
  const [live, setLive] = useState(false);
  const [asking, setAsking] = useState(false);
  /** Bumped whenever the listener stack changes, so the indicator re-reads the
   *  target. The stack itself is a ref because a scan arriving must reach the
   *  listener that is mounted NOW, not the one captured at subscribe time. */
  const [, setRevision] = useState(0);
  const listeners = useRef<Listener[]>([]);

  const topMost = useCallback(() => {
    for (let i = listeners.current.length - 1; i >= 0; i--) {
      if (listeners.current[i].enabled) return listeners.current[i];
    }
    return null;
  }, []);

  const deliver = useCallback((code: string, format?: string,
                               source?: string) => {
    const who = topMost();
    if (who) {
      who.handler(code, format, source);
      return;
    }
    // Nothing is listening. Said rather than dropped: a scan that disappears
    // is the single most confusing thing a scanner can do, and "you are on a
    // screen that does not take scans" is a complete answer.
    toast.error("Nothing on this screen takes a scan. Open the till, "
                + "dispensing, inventory, a stock count or a delivery.");
  }, [topMost, toast]);

  const subscribe = useCallback((l: Listener) => {
    listeners.current = [...listeners.current, l];
    setRevision((n) => n + 1);
    return () => {
      listeners.current = listeners.current.filter((x) => x.id !== l.id);
      setRevision((n) => n + 1);
    };
  }, []);

  const bump = useCallback((id: number, patch: Partial<Listener>) => {
    let changed = false;
    listeners.current = listeners.current.map((x) => {
      if (x.id !== id) return x;
      if (patch.enabled !== undefined && patch.enabled !== x.enabled) changed = true;
      return { ...x, ...patch };
    });
    if (changed) setRevision((n) => n + 1);
  }, []);

  // THE COUNTER SCANNER, ONCE, HERE.
  //
  // It was mounted on the dispensing screen alone, so a USB scanner did
  // nothing at the till or in the stock room. Listening at the workstation
  // means it reaches whatever is on screen, which is what the hardware
  // already does and what everybody expects of it.
  // A USB laser on the counter is a decoder: it either reads the bars or
  // does nothing at all.
  useWedgeScanner({ onScan: (code) => deliver(code, "wedge", "barcode") });

  /** Ask for a code to show. */
  const offer = useCallback(async () => {
    setAsking(true);
    try {
      const said = await api.post<Link>(
        "/api/scanner/pair", { station: topMost()?.station || "This counter" });
      setLink(said);
      writeStored(HELD, String(said.id));
    } catch (e) {
      toast.error(errorText(e, "A pairing code could not be made."));
    } finally {
      setAsking(false);
    }
  }, [topMost, toast]);

  /** Replace the code on an unclaimed pairing.
   *
   *  The id does not change, so the open event stream and the stored pairing
   *  both survive it — which is the whole reason the server mutates the row
   *  rather than issuing a new one.
   *
   *  Silent on failure, deliberately. This runs on a timer behind a panel
   *  somebody is reading, and the code already on screen stays valid for its
   *  full three minutes, so a dropped rotation costs nothing and a toast for
   *  it would interrupt the one thing the person is trying to do. The one
   *  case worth acting on is a pairing that has been claimed while the panel
   *  was open, and the stream says so.
   */
  const roll = useCallback(async () => {
    const id = link?.id;
    if (!id || link?.status !== "pending") return;
    try {
      const said = await api.post<Link>(`/api/scanner/roll/${id}`, {});
      setLink((was) => (was && was.id === id ? said : was));
    } catch { /* the code on screen is still good */ }
  }, [link?.id, link?.status]);

  const stop = useCallback(async () => {
    const id = link?.id;
    setLink(null);
    setLive(false);
    writeStored(HELD, null);
    if (id) {
      try { await api.post(`/api/scanner/close/${id}`, {}); } catch { /* going anyway */ }
    }
  }, [link?.id]);

  // Pick the phone back up after a reload. The server is asked what is still
  // live rather than trusting the stored id: the pairing may have been closed
  // from the phone, timed out, or ended elsewhere while this tab was shut.
  useEffect(() => {
    const held = readStored(HELD);
    if (!held) return;
    let dropped = false;
    api.get<{ links: Link[] }>("/api/scanner/links")
      .then(({ links }) => {
        if (dropped) return;
        const mine = links.find((l) => String(l.id) === held);
        if (mine) { setLink(mine); setLive(mine.status === "live"); }
        else writeStored(HELD, null);
      })
      .catch(() => {
        // Deliberately silent: a best-effort resume on mount. Pairing again
        // is one tap away and the control says so.
      });
    return () => { dropped = true; };
  }, []);

  // The live deliverer, reached through a ref by the stream below.
  //
  // Not in the stream's dependency list, and that is the whole point. Listed
  // there, any change of identity tore the connection down and opened a new
  // one — and `paired` is emitted once, at the moment the phone claims the
  // code, so a stream that reconnects a second later never sees it. The
  // desktop sat on "Pair a phone" while the phone said it was paired, which
  // is the most confusing possible disagreement between two screens.
  const deliverRef = useRef(deliver);
  deliverRef.current = deliver;

  // A PHOTOGRAPH MOVES THIS SCREEN. Held through a ref for exactly the reason
  // the deliverer above is: `navigate` changes identity, and listing it in the
  // stream's dependencies would tear the connection down and rebuild it, which
  // is how the `paired` frame was missed for a fortnight.
  //
  // This is the whole of "it works from whatever page the counter is on": the
  // provider sits at the app root rather than on a page, so it is listening
  // whether the dispenser is in reports, the till or a patient's file.
  const goToRef = useRef<(id: number) => void>(() => {});
  goToRef.current = (id: number) => {
    // Said before it moves. Somebody's screen changing under them with no
    // explanation is alarming even when it is what they asked for, and the
    // person who pressed Capture is holding a phone, not looking here.
    toast.ok("A script was photographed. Reading it now.");
    navigate(`/dispense?capture=${id}`);
  };

  // The stream. `fetch` rather than `EventSource`, which cannot carry an
  // Authorization header; moving the credential into the URL would put a
  // bearer token into every proxy log between here and the server.
  useEffect(() => {
    if (!link?.id) return;
    const abort = new AbortController();
    let shut = false;

    (async () => {
      try {
        const token = readStored("token");
        const r = await fetch(`${apiBase}/api/scanner/stream/${link.id}`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          signal: abort.signal,
        });
        if (!r.ok || !r.body) return;
        const reader = r.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        while (!shut) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let cut;
          // THE KIND IS ON THE SSE `event:` LINE, NOT INSIDE THE JSON.
          //
          // Rewriting this from the original, it read `said.event` out of the
          // parsed data, where there is no such field. Every frame parsed
          // cleanly and matched nothing, so the stream sat there open, healthy
          // and silent: the phone reported itself paired while the counter
          // went on showing "Pair a phone" for ever. A bug that looks like
          // nothing happening is the expensive kind.
          //
          // Frames are separated by a blank line. Anything short of one is
          // half a frame and waits for the rest, which is what makes this safe
          // against a chunk boundary landing mid-message.
          while ((cut = buffer.indexOf("\n\n")) >= 0) {
            const frame = buffer.slice(0, cut);
            buffer = buffer.slice(cut + 2);
            const kind = /^event: (.*)$/m.exec(frame)?.[1] ?? "";
            const data = /^data: (.*)$/m.exec(frame)?.[1] ?? "";
            // `open` only means the stream is up, which is true while the code
            // still sits unclaimed on screen. Only `paired` means a phone
            // actually took it.
            if (kind === "paired") {
              setLive(true);
              // What took it, for the counter to name. Folded into the link
              // rather than held separately: it is a fact about the pairing,
              // and the panel already has the link in hand.
              try {
                const said = JSON.parse(data) as { device_said?: string };
                if (said.device_said) {
                  setLink((was) => (was
                    ? { ...was, device_said: said.device_said } : was));
                }
              } catch { /* being told it paired is the part that matters */ }
            }
            if (kind === "closed") { setLive(false); setLink(null); writeStored(HELD, null); }
            if (kind === "capture") {
              try {
                const said = JSON.parse(data) as { id?: number };
                // Only the id. The reading is still happening when this
                // arrives, which is the point of it arriving now: the console
                // goes and waits on skeletons rather than the counter learning
                // nothing for two seconds. It fetches the capture itself, on
                // the signed-in dispenser's own authority - the phone's token
                // never buys a look at a patient.
                if (said.id) goToRef.current(said.id);
              } catch { /* a frame we cannot read is not worth a crash */ }
            }
            if (kind === "scan") {
              try {
                const said = JSON.parse(data) as
                  { code?: string; source?: string };
                // The source travels with the code. A phone that read the
                // printed digits rather than the bars says so, and a station
                // that loses that has to treat a guess as a decode.
                if (said.code) {
                  deliverRef.current(said.code, "phone",
                                     said.source || "barcode");
                }
              } catch { /* a frame we cannot read is not worth a crash */ }
            }
          }
        }
      } catch { /* aborted, or the connection went; the control says so */ }
    })();

    return () => { shut = true; abort.abort(); };
  }, [link?.id]);

  const value = useMemo<Hub>(() => ({
    link, live, asking, target: topMost()?.station ?? "",
    offer, roll, stop, subscribe, bump,
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [link, live, asking, offer, roll, stop, subscribe, bump, topMost, listeners.current.length]);

  return <HubContext.Provider value={value}>{children}</HubContext.Provider>;
}

export function useScannerHub(): Hub | null {
  return useContext(HubContext);
}

/** Take scans on this screen, from whichever scanner the workstation has.
 *
 *  The whole contract a screen needs. It does not learn whether the string
 *  came off a phone, a USB scanner or somebody typing into the box, which is
 *  the point: one handler, written once.
 */
export function useScanFeed(
  station: string,
  handler: (code: string, format?: string, source?: string) => void,
  enabled = true,
): void {
  const hub = useScannerHub();
  const id = useRef(nextId++).current;
  // The live handler, so a subscription made on mount still calls the current
  // closure rather than the one that existed then.
  const current = useRef(handler);
  current.current = handler;

  // The hub through a ref, so this subscribes ONCE.
  //
  // Depending on `hub` looked right and was not: the context value is rebuilt
  // whenever the listener stack changes, so subscribing caused a new value,
  // which re-ran this effect, which unsubscribed and subscribed again. The
  // stack was empty at unpredictable moments — which is why a pairing made on
  // the dispensing screen came out named "This counter" instead of
  // "Dispensing": `offer` read the stack mid-churn and found nothing in it.
  //
  // `subscribe` and `bump` are stable by construction, so capturing them once
  // is safe. `enabled` and `station` are pushed through `bump` below rather
  // than re-subscribing, which would reorder the stack and hand the scan to
  // the wrong screen every time a dialog toggled.
  const hubRef = useRef(hub);
  hubRef.current = hub;

  useEffect(() => {
    const h = hubRef.current;
    if (!h) return;
    return h.subscribe({
      id, station,
      handler: (code, format) => current.current(code, format),
      enabled,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    hubRef.current?.bump(id, { enabled, station });
  }, [id, enabled, station]);
}
