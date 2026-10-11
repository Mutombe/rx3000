/** The screen lock for a shared till.
 *
 *  A pharmacy till is signed in when the shop opens and used by whoever is
 *  standing at it. That is not a policy failure, it is how the counter works,
 *  and software that pretends otherwise gets switched off: log a pharmacist out
 *  between customers and they lose the basket and the open script, so the
 *  timeout gets disabled and the machine then sits signed in all day with every
 *  action attributed to whoever opened the shop.
 *
 *  So this locks rather than logs out. The session, the basket and the open
 *  script all survive; the only question asked is who is back at the keyboard.
 *  Someone else can take the till over by naming themselves, and what happens
 *  next is recorded against them.
 *
 *  Deliberately not a security boundary. It stops the person behind you in the
 *  queue reading a patient record over the counter, and it makes the audit trail
 *  mean something. It does not stop somebody who knows a colleague's PIN, and
 *  the log exists to make that visible rather than impossible.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { Key } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import ChooseACode from "./ChooseACode";
import PinInput from "./PinInput";
import { useSession } from "../session";
import type { User } from "../types";
import { lockGate } from "../lockGate";

/** Long enough not to interrupt a slow transaction, short enough that a till
 *  left alone while somebody walks to the dispensary is not readable. */
const DEFAULT_IDLE_MS = 5 * 60 * 1000;

/** `?lockAfter=2000` shortens the wait.
 *
 *  For showing somebody the lock without asking them to sit still for five
 *  minutes, and for testing it at all. It can only ever make the till lock
 *  sooner, so there is nothing to gain by setting it. */
function idleMs(): number {
  const asked = Number(new URLSearchParams(window.location.search).get("lockAfter"));
  return Number.isFinite(asked) && asked >= 500 ? asked : DEFAULT_IDLE_MS;
}
const ACTIVITY = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

/** Where a shared machine is genuinely shared.
 *
 *  The lock used to arm on every screen in the product, which is why an
 *  administrator reading a report got a PIN prompt every five minutes for a
 *  machine nobody else touches. That is how a lock gets switched off, and then
 *  the till it was written for is unlocked all day too.
 *
 *  These are the screens where somebody hands the keyboard over mid-shift and
 *  where what happens next has to be attributable: the till, the dispensary,
 *  the cash drawer, the controlled register. Everywhere else the session simply
 *  stays open: the same session, on the same machine, doing office work.
 *
 *  A pharmacy whose back-office machine IS a shared counter turns
 *  `lock_everywhere` on in settings and gets the old behaviour deliberately. */
const SHARED_ROUTES = [
  "/register", "/pos", "/dispense", "/shifts", "/laybys",
  "/compounding", "/to-follows", "/will-call",
];

function isSharedScreen(pathname: string): boolean {
  return SHARED_ROUTES.some((r) => pathname === r || pathname.startsWith(`${r}/`));
}

export default function TillLock({
  user, onActorChange,
}: {
  user: User | null;
  /** Someone else took the till. The page records what follows against them. */
  onActorChange?: (u: User) => void;
}) {
  /* Locked is held in the gate, not here, because the API layer needs to know
     it too: a write attempted from anywhere brings this prompt back. */
  const [, force] = useState(0);
  useEffect(() => {
    // Braced so the effect returns the unsubscribe function rather than the
    // Set#delete boolean an arrow body would hand back.
    const off = lockGate.subscribe(() => force((n) => n + 1));
    return () => { off(); };
  }, []);
  const locked = lockGate.isLocked();
  const prompting = lockGate.isPrompting();
  const [pin, setPin] = useState("");
  const [takingOver, setTakingOver] = useState(false);
  const [username, setUsername] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [everywhere, setEverywhere] = useState(false);
  /** THE PROMPT KNOWS WHO IT IS ASKING.
   *
   *  Three different people arrive at this dialog and only one of them should
   *  be shown four empty boxes and nothing else.
   *
   *  A visitor on the demonstration has a code — every demo account is issued
   *  one, which is why the lock arms for them at all — and nobody has ever
   *  told them what it is. They were asked for a code that exists, that they
   *  cannot guess, and that they cannot change, on a tenant built to be looked
   *  around. The step-up dialog has said the demonstration code on itself
   *  since the demo could not get past that prompt either; this is the same
   *  answer for the same reason.
   *
   *  Somebody taking the till over who has never set a code is told so by the
   *  server, in those words, and used to be left holding the sentence. They
   *  are offered the maker, which is what the step-up prompt does.
   *
   *  Everybody else is asked for their code, which is the whole point.
   *
   *  Empty for every real session: the server answers nothing to one, so a
   *  live till can never quote a code at anybody. */
  const [demo, setDemo] = useState<{ pin: string } | null>(null);
  const [making, setMaking] = useState(false);
  const [madeFor, setMadeFor] = useState("");
  const { me } = useSession();
  const timer = useRef(0);
  const { pathname } = useLocation();

  /* Armed only where the keyboard is actually shared, unless the pharmacy has
     said its machines are shared everywhere. An already-locked till stays
     locked wherever you navigate to: walking to the reports screen is not a
     way out of it. */
  const armHere = everywhere || isSharedScreen(pathname);

  // Only lock a till whose user can unlock it. Somebody with no PIN set would be
  // locked out of their own session with no way back except signing in again,
  // which is the very thing this exists to avoid.
  useEffect(() => {
    // Whether this pharmacy treats every machine as a shared counter. Off by
    // default: most back offices are one person's desk.
    api.get<{ value: string }>("/api/settings/till.lock_everywhere")
      .then((s) => setEverywhere(s.value === "1" || s.value === "true"))
      .catch(() => setEverywhere(false));
  }, []);

  useEffect(() => {
    if (!me?.is_demo) { setDemo(null); return; }
    let live = true;
    api.get<{ pin: string }>("/api/auth/demo/state")
      .then((said) => { if (live && said.pin) setDemo({ pin: said.pin }); })
      // A hint that will not load must never stand between somebody and their
      // own till.
      .catch(() => { /* nothing */ });
    return () => { live = false; };
  }, [me?.is_demo]);

  useEffect(() => {
    let live = true;
    api.get<{ pin_set: boolean }>("/api/auth/pin")
      .then((s) => { if (live) setEnabled(s.pin_set); })
      .catch(() => { if (live) setEnabled(false); });
    return () => { live = false; };
  }, [user?.id]);

  const arm = useCallback(() => {
    window.clearTimeout(timer.current);
    if (!enabled || locked || !armHere) return;
    timer.current = window.setTimeout(() => lockGate.lock(), idleMs());
  }, [enabled, locked, armHere]);

  useEffect(() => {
    if (!enabled || !armHere) {
      // Leaving a till screen disarms the timer but never unlocks a till that is
      // already locked: navigating away must not be a way past the PIN.
      window.clearTimeout(timer.current);
      return;
    }
    arm();
    for (const e of ACTIVITY) window.addEventListener(e, arm, { passive: true });
    return () => {
      window.clearTimeout(timer.current);
      for (const e of ACTIVITY) window.removeEventListener(e, arm);
    };
  }, [arm, enabled, armHere]);

  async function unlock(code: string) {
    setBusy(true);
    setError("");
    try {
      const res = await api.post<{ user: User; took_over: boolean }>(
        "/api/auth/unlock",
        { pin: code, username: takingOver ? username.trim() : "" },
      );
      lockGate.unlock();
      setPin("");
      setTakingOver(false);
      setUsername("");
      if (res.took_over) onActorChange?.(res.user);
    } catch (e) {
      setError(errorText(e, "That PIN was not accepted."));
      setPin("");
    } finally {
      setBusy(false);
    }
  }

  // Dismissed, but still locked: a quiet banner rather than nothing, so the
  // state is never a surprise when the next action stops.
  if (locked && !prompting) {
    return (
      <button
        type="button"
        className="lock-bar"
        onClick={() => lockGate.prompt()}
      >
        <span className="lock-dot" aria-hidden="true" />
        Till locked. You can read, but anything that changes data will ask for a PIN.
        <b>Unlock</b>
      </button>
    );
  }

  if (!prompting) return null;

  /* The server's own words for "this person has no code", so the offer to make
     one appears exactly when it is the answer rather than on every refusal. It
     is only ever reached by somebody taking the till over: the lock does not
     arm for an account with no code, because locking somebody out of their own
     session with no way back is the thing this exists to avoid. */
  const noCodeYet = /no pin is set/i.test(error);

  if (making) {
    return (
      <ChooseACode
        who={(takingOver ? username.trim() : "") || user?.username || ""}
        comingBackTo="the till"
        onBack={() => { setMaking(false); setError(""); }}
        onMade={(said, typed) => {
          setMaking(false);
          setMadeFor(said.full_name || said.username || typed);
          setPin("");
          if (said.username && said.username !== user?.username) {
            setTakingOver(true);
            setUsername(said.username);
          }
        }}
      />
    );
  }

  return (
    // Dismissible, but the till stays locked underneath: see "Not now" below.
    <div className="lock" role="dialog" aria-modal="true" aria-label="Till locked">
      <div className="lock-card">
        <div className="lock-head">
          <span className="lock-dot" aria-hidden="true" />
          <div>
            <h2>Till locked</h2>
            <p className="muted">
              Nothing has been lost. The basket and any open script are still here.
            </p>
          </div>
        </div>

        {takingOver ? (
          <label className="lock-field">
            Who is taking over
            <input
              value={username}
              autoFocus
              autoComplete="off"
              placeholder="username"
              onChange={(e) => setUsername(e.target.value)}
            />
          </label>
        ) : (
          <p className="lock-who">
            <b>{user?.full_name ?? "Signed in"}</b>
            <span className="muted">{user?.role}</span>
          </p>
        )}

        {error && <div className="alert error">{error}</div>}

        {madeFor && (
          <div className="alert ok">Code set for {madeFor}. Type it below.</div>
        )}

        {/* The demonstration's own code, said on the dialog that asks for it.
            Only a demo session ever gets one: the server answers "" to a real
            one, so this cannot appear on a live till. */}
        {demo && (
          <p className="alert ok su-demo">
            This is a demonstration. The code is <b>{demo.pin}</b>.
          </p>
        )}

        <PinInput
          value={pin}
          onChange={(v) => { setPin(v); setError(""); }}
          onComplete={unlock}
          invalid={!!error}
          disabled={busy}
          checking={busy}
        />

        <div className="lock-actions">
          <button
            type="button"
            className="ghost small"
            onClick={() => { setTakingOver((t) => !t); setPin(""); setError(""); }}
          >
            {takingOver ? "It is still me" : "Someone else is taking over"}
          </button>
          {/* ONLY WHEN THERE IS NO CODE, and only once the server has said so.
              Offered on every prompt it would put "set a code" in front of
              whoever is standing at the till whether or not the account has
              one, and changing an existing code belongs on the owner's own
              profile, where it asks for the code being replaced. */}
          {noCodeYet && (
            <button
              type="button"
              className="ghost small su-make-offer is-needed"
              onClick={() => { setMaking(true); setError(""); }}
            >
              <Key size={13} weight="fill" />
              Set a code now
            </button>
          )}
          {/* A way out. The till stays locked and reading continues; the next
              thing that would change data brings this back. Anything that was
              already waiting on the gate is let go rather than left pending. */}
          <button
            type="button"
            className="ghost small"
            onClick={() => { lockGate.abandon(); lockGate.dismiss(); setPin(""); setError(""); }}
          >
            Not now
          </button>
        </div>

        <p className="muted small lock-note">
          {/* Said plainly, because an operator who does not know this will fight
              the lock rather than use it. */}
          The till locks after five quiet minutes. Unlocking does not start a new
          session, and whatever happens next is recorded against whoever unlocked it.
        </p>
      </div>
    </div>
  );
}
