/** The workstation's scanner, in the top bar beside the branch it belongs to.
 *
 *  It sits where it does because that row already answers "where am I and as
 *  whom" — the shop, the theme, the account. What this machine can scan with
 *  is the same kind of fact, and it is true of the whole session rather than
 *  of whatever page happens to be open.
 *
 *  THREE STATES, AND THEY HAD TO BE TELLABLE APART AT A GLANCE
 *
 *  Idle is a quiet outline icon and nothing else: a pharmacy that has a USB
 *  scanner plugged in never needs this and should not be nagged by it.
 *
 *  Waiting shows the code, because that is a thing somebody is actively doing
 *  and has walked to the counter for.
 *
 *  Live is the one that mattered. It used to be a green pill reading "Phone
 *  scanning for Dispensing  Stop", which is eleven words and about a fifth of
 *  the toolbar, permanently, for a fact nobody needs restated. It is now the
 *  icon filled, in the accent colour, with a slow pulse — the universal "this
 *  is on" of every device in a pharmacy — and the words live in the popover
 *  and the tooltip, one tap away.
 */
import { useEffect, useRef, useState } from "react";
import { DeviceMobileCamera, Prohibit, X } from "@phosphor-icons/react";

import { qrSvg } from "../qr";

import { useScannerHub } from "./ScannerHub";

/** Where a member of staff is told to point their phone.
 *
 *  Said as the product's own address rather than read off `location.host`,
 *  which in production is the deployment's hostname — a string nobody in a
 *  pharmacy recognises, would not think to type, and would mistype if they
 *  did. This is the one instruction the product gives out loud to somebody
 *  holding a phone, so it is the product's name.
 *
 *  The address serves the scanner itself, not a redirect, so what loads is a
 *  viewfinder and not the whole application.
 *
 *  THE TRAILING SLASH IS LOAD BEARING, FOR NOW
 *
 *  The static site answers any path it does not recognise with a 301 to
 *  /index.html, and "/scanner" without the slash is one of those: it lands on
 *  the marketing home page, which is exactly what a member of staff does not
 *  want at a counter. "/scanner/" resolves to the directory's own index and
 *  works. The slash comes off the day a redirect rule from /scanner to
 *  /scanner/ is added ahead of that catch-all, which lives in the hosting
 *  dashboard rather than in this repository.
 *
 *  MEASURED, 24 Sept 2026, because it was reported as a phone problem.
 *
 *  It is not one. Both addresses behave identically on a desktop and on a
 *  phone; what differs is that a desktop browser has the address in history
 *  WITH the slash and completes it, while somebody typing it fresh on a
 *  handset does not. So the failure follows whoever is typing, which on a
 *  counter is always the phone.
 *
 *  A file cannot fix it from here. landing/scanner.html was tried on the
 *  reasoning that the host resolves an extensionless address to the .html of
 *  the same name; it does not. With /scanner.html deployed and answering 200,
 *  /scanner still redirected to /index.html, because the catch-all is reached
 *  first. The file was removed rather than left pretending. The landing page
 *  now at least carries a link to the scanner, so somebody who lands there is
 *  one tap away instead of stuck.
 *
 *  THE RULE NOW EXISTS, AND THE SLASH STAYS ANYWAY.
 *
 *  A redirect from /scanner to /scanner/ was added ahead of the catch-all on
 *  24 Sept 2026, and /scanner now answers 301 to /scanner/ and opens the
 *  camera. The slash is no longer required.
 *
 *  It is still printed here, deliberately, and this is the reason: the old
 *  catch-all answered with a 301, which means PERMANENT, and a browser caches
 *  a permanent redirect for as long as it likes without asking again. Every
 *  phone that typed /scanner before that rule existed still holds
 *  "/scanner goes to /index.html" in its own cache, and no change on the
 *  server reaches it. Those handsets are fixed by clearing site data, which is
 *  not an instruction to put in front of somebody at a counter.
 *
 *  /scanner/ has always answered 200 and has never been cached as a redirect
 *  by anything. So the address with the slash is the one that works on every
 *  phone, including the poisoned ones, and it costs a keystroke that the
 *  person is reading off the screen anyway.
 */
const SCANNER_ADDRESS = "rx5000.com/scanner/";

/** How often the code on an open panel is replaced.
 *
 *  Kept in step with `ROLL_SECONDS` in `services/scanner_link.py`, which is
 *  where the reasoning lives. Rotating faster than the server's grace window
 *  would be the only way to get this wrong, and `qa/a-pairing-code-does-not-
 *  go-stale-while-it-is-watched.py` checks the two against each other.
 */
const ROLL_SECONDS = 30;

/** How long a code is offered for, from the server's `PAIRING_SECONDS`.
 *
 *  Used to work out the AGE of the code the server just handed over, which is
 *  not otherwise knowable: `offer` returns an existing unclaimed offer rather
 *  than making a new one — press the button twice and you get the same code,
 *  which is right — so a panel opened an hour later would show a code that
 *  died 57 minutes ago. The remaining life says which case this is.
 */
const PAIRING_SECONDS = 180;

/** How long an offered code has left, from the server's naive UTC stamp.
 *
 *  THE Z IS NOT DECORATION, AND LEAVING IT OFF COST A ROTATION PER OPEN.
 *
 *  The server sends `2026-10-12T08:47:44.573554` with no zone, and a browser
 *  reads that as LOCAL time. In Harare, which is UTC+2, a code offered a
 *  second ago therefore appeared to have expired two hours before it was
 *  made. Every open of the panel read its own fresh code as stale and
 *  replaced it immediately — harmless, because the one it replaced goes on
 *  working, and wrong, and invisible without measuring it. Caught by
 *  `qa/a-camera-is-pointed-at-a-link-not-a-code.mjs` noticing that the
 *  characters on screen and the ones inside the symbol disagreed.
 *
 *  `DemoBar.tsx` already carried this exact lesson about this exact field
 *  shape. Two places now; a third should become a helper.
 */
function secondsLeft(expires: string): number {
  const at = Date.parse(expires.endsWith("Z") ? expires : `${expires}Z`);
  if (Number.isNaN(at)) return 0;
  return Math.max(0, Math.round((at - Date.now()) / 1000));
}

export default function ScannerChip() {
  const hub = useScannerHub();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  // Opened by the act of asking for a code, so nobody presses the button and
  // wonders where the code went.
  const wasAsking = useRef(false);
  useEffect(() => {
    if (hub?.link && !wasAsking.current) setOpen(true);
    wasAsking.current = Boolean(hub?.link);
  }, [hub?.link]);

  useEffect(() => {
    if (!open) return;
    function away(e: MouseEvent) {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    }
    function esc(e: KeyboardEvent) {
      // SPENT, so the dialog this may be inside does not close too.
      if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    }
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  // A FRESH CODE FOR AS LONG AS SOMEBODY IS LOOKING AT IT.
  //
  // Two problems, one answer. A code handed back from an earlier offer can be
  // minutes old, and somebody scanning it is told it expired — which reads as
  // the feature being broken rather than as a code having a life. And a code
  // that sits still on a dispensary screen for three minutes can be
  // photographed and carried off; one that changes every half minute cannot.
  //
  // Only while the panel is open. A closed panel has nothing on screen to go
  // stale and nothing to photograph, so rotating behind it would be a request
  // a minute, every minute, for nobody.
  const rollRef = useRef(hub?.roll);
  rollRef.current = hub?.roll;
  const leftOnOpen = hub?.link?.expires_at
    ? secondsLeft(hub.link.expires_at) * 1000 : 0;
  const pendingNow = Boolean(hub?.link && !hub.live);
  useEffect(() => {
    if (!open || !pendingNow) return;
    // Already older than one rotation when the panel opened, so it is
    // replaced before anybody has had time to raise a phone at it.
    if (leftOnOpen < (PAIRING_SECONDS - ROLL_SECONDS) * 1000) {
      void rollRef.current?.();
    }
    const timer = window.setInterval(() => { void rollRef.current?.(); },
                                     ROLL_SECONDS * 1000);
    return () => window.clearInterval(timer);
    // `leftOnOpen` is read at the moment the panel opens and must not
    // re-arm the interval every time the link changes, which rotation itself
    // causes — that would reset the clock on every tick and never fire.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, pendingNow]);

  if (!hub) return null;

  const { link, live, asking, target, offer, stop } = hub;
  const pending = Boolean(link && !live);
  // THE SYMBOL CARRIES THE LINK, NOT THE CODE.
  //
  // A phone's own camera app acts on a URL and on nothing else: six
  // characters are not somewhere to go, so a camera that read them perfectly
  // offered the person nothing and they had to find the scanner page first.
  // That was the whole step this removes.
  //
  // The code alone is the fallback for a server too old to send an address.
  // It still pairs — the scanner page reads it through its own viewfinder,
  // which is what every phone did before this — so an old API degrades to the
  // previous behaviour instead of showing nothing.
  const symbol = pending && link
    ? qrSvg(link.url || link.code || "") : "";

  const label = live
    ? `A phone is scanning into ${target || "this workstation"}. Click to stop it.`
    : pending
      ? "Waiting for a phone to scan the code"
      : "Use a phone as a scanner for this workstation";

  return (
    <div className="sc-chip" ref={box}>
      <button
        type="button"
        className={"sc-chip-btn"
          + (live ? " is-live" : "")
          + (pending ? " is-waiting" : "")}
        aria-label={label}
        title={label}
        aria-expanded={open}
        aria-haspopup="dialog"
        disabled={asking}
        onClick={() => {
          if (!link && !asking) { void offer(); return; }
          setOpen((o) => !o);
        }}
      >
        <DeviceMobileCamera size={17} weight={live || pending ? "fill" : "regular"} />
        {/* The pulse is the whole signal at a glance. Stopped for anybody who
            has asked their system not to animate things. */}
        {live && <span className="sc-pulse" aria-hidden="true" />}
        {pending && <span className="sc-wait" aria-hidden="true" />}
      </button>

      {open && link && (
        <div className="sc-pop" role="dialog" aria-label="Phone scanner">
          <div className="sc-pop-head">
            <b>{live ? "Phone scanning" : "Pair a phone"}</b>
            <button type="button" className="sc-pop-x" onClick={() => setOpen(false)}
                    aria-label="Close">
              <X size={15} />
            </button>
          </div>

          {live ? (
            <>
              <p className="muted small">
                {/* WHAT TOOK IT, WHERE THE PHONE SAID ENOUGH TO TELL.
                    A pairing code sits on a screen other people can see, so
                    the one question worth answering here is whether the phone
                    that took it is the one in this person's hand. "an iPhone"
                    answers that for somebody holding an Android, and Stop is
                    directly underneath. Left unsaid rather than guessed when
                    the phone named nothing known. */}
                {link?.device_said
                  ? <>Paired to {link.device_said}. </>
                  : null}
                Scans land in <b>{target || "whatever is open"}</b>. Move to
                another screen and they follow, the same as the scanner plugged
                into this machine.
              </p>
              <button type="button" className="btn secondary sc-pop-go"
                      onClick={() => { void stop(); setOpen(false); }}><Prohibit size={14} weight="bold" /> 
                Stop using the phone
              </button>
            </>
          ) : (
            <>
              <p data-said className="muted small">
                Point the phone's camera at this. It opens the scanner already
                paired to this counter.
              </p>
              <div className="sc-pop-symbol"
                   aria-label={`Pairing code ${link.code}`}
                   dangerouslySetInnerHTML={{ __html: symbol }} />
              <p className="sc-pop-code">{link.code}</p>
              {/* THE CODE IS NOT DEAD WEIGHT UNDER THE SYMBOL.
                  It is what somebody uses when the camera will not focus on a
                  glossy monitor, or the lens is cracked, or the shop is dim —
                  all of which happen, and all of which leave a person holding
                  a code they can read perfectly well. So the second route is
                  said rather than left to be worked out.

                  The rotation is mentioned because a code that changes while
                  somebody is reading it, with nothing said, reads as a fault.
                  One line, in words, and no control: nobody needs to ask for
                  a new one, which is the point of it refreshing itself. */}
              <p className="muted small sc-pop-or">
                or open <b>{SCANNER_ADDRESS}</b> and type that code. It
                refreshes itself, so whatever is on screen will work.
              </p>
              <button type="button" className="btn ghost sc-pop-go"
                      onClick={() => { void stop(); setOpen(false); }}><X size={14} weight="bold" /> 
                Cancel
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
