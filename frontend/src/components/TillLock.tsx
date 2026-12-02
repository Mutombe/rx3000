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
import { api, errorText, setActing } from "../api";
import Blobatar from "./Blobatar";
import ChooseACode from "./ChooseACode";
import InfoHint from "./InfoHint";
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
  "/register", "/pos", "/dispense", "/shifts",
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
  /** CONFIRM, DON'T IDENTIFY.
   *
   *  The name is TAPPED and only then is a code asked for, which is the whole
   *  design rather than a nicety:
   *
   *  A code that has to identify somebody has to be unique across a branch,
   *  so somebody is told their four digits are taken and has to pick others.
   *  A code that only has to CONFIRM a name already chosen need only be
   *  unguessable for one person, and two colleagues may hold the same digits
   *  without any ambiguity to resolve.
   *
   *  It also means the server checks against exactly one account, so the
   *  five-failure lockout counts failures against the person being tried
   *  rather than against the whole staff grid.
   *
   *  And it replaces typing a colleague's username, which is how a
   *  pharmacist's username ends up on a sticky note beside the till. */
  const [roster, setRoster] = useState<User[] | null>(null);
  const [whoIsIt, setWhoIsIt] = useState<User | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [everywhere, setEverywhere] = useState(false);
  /** NOBODY NAMED IS THE RESTING STATE, where a pharmacy asks for it.
   *
   *  The lock arms after five quiet minutes, which is right for a machine
   *  somebody is sitting at. It is not right for a counter where the keyboard
   *  changes hands between customers: four sales by three people inside five
   *  minutes are all recorded against whoever answered the prompt first.
   *
   *  With this on, a till rests with nobody named and asks at the first thing
   *  that writes. Reading is untouched - a price lookup, a patient's history
   *  and a stock figure all answer with nobody there, which is the rule that
   *  keeps a lock from being worked around.
   *
   *  Off by default and behind a setting on purpose. It is one more
   *  interaction per hand-over, and whether that is worth it depends on the
   *  shop: one branch should be able to try it before an estate does. */
  const [everyWrite, setEveryWrite] = useState(false);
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
    api.get<{ value: string }>("/api/settings/till.confirm_every_write")
      .then((s) => setEveryWrite(s.value === "1" || s.value === "true"))
      .catch(() => setEveryWrite(false));
  }, []);

  /* Arriving at a shared counter leaves nobody named, rather than waiting for
     five minutes of quiet to decide the same thing. Only where a code can
     actually be entered: locking an account with no code set would shut
     somebody out of their own session, which is the one failure this whole
     component exists to avoid. */
  useEffect(() => {
    if (everyWrite && enabled && armHere) lockGate.lock();
  }, [everyWrite, enabled, armHere]);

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

  /* Fetched when the grid is opened rather than on every lock: a prompt that
     is usually answered by the person already named has no reason to ask the
     server who else works here. */
  useEffect(() => {
    if (!takingOver || roster) return;
    let live = true;
    api.get<User[]>("/api/auth/roster")
      .then((said) => {
        if (!live) return;
        /* THE ROSTER LEAVES OUT DEMO ACCOUNTS, CORRECTLY, AND THAT BREAKS
           THIS ONE SCREEN.
           `/api/auth/roster` filters `is_demo` because it was written for six
           "assign this to a colleague" boxes, and a visitor on the
           demonstration is not a colleague. But a visitor tapping this grid
           would then be unable to find THEMSELVES, on a tenant built to be
           looked around. So whoever is signed in is appended when the roster
           does not already name them — which is also right for somebody whose
           account was created a minute ago. */
        const mine = me as unknown as User | null;
        const named = mine && !said.some((u) => u.id === mine.id)
          ? [...said, mine] : said;
        setRoster(named);
      })
      .catch(() => { if (live) setRoster([]); });
    return () => { live = false; };
  }, [takingOver, roster, me]);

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
      const res = await api.post<{
        user: User; took_over: boolean; actor_token?: string;
      }>("/api/auth/unlock", {
        pin: code,
        user_id: takingOver && whoIsIt ? whoIsIt.id : 0,
        // The older spelling, for a server that has not been upgraded yet.
        username: takingOver && !whoIsIt ? username.trim() : "",
      });
      /* THE ORDER OF THESE TWO LINES IS THE WHOLE THING.
         `unlock()` releases every request the gate has been holding, and they
         go out immediately with whatever headers the API layer reads at that
         moment. Naming the new person afterwards would send the held basket
         — the one somebody just handed over mid-sale — under the PREVIOUS
         person's name, and the record would be wrong for exactly the writes
         this mechanism exists to attribute. */
      if (res.actor_token) setActing(res.actor_token, res.user?.id);
      lockGate.unlock();
      setPin("");
      setTakingOver(false);
      setUsername("");
      setWhoIsIt(null);
      if (res.took_over) onActorChange?.(res.user);
    } catch (e) {
      // NO AMBIGUITY REFUSAL TO HANDLE ANY MORE.
      //
      // A 409 used to mean "those four digits belong to more than one person
      // here", and this opened the roster. The server settles that case
      // itself now - the earlier holder keeps the code, the duplicate is
      // cleared - so the unlock goes through instead of coming back for a
      // name. The branch is gone rather than kept as insurance: a reaction to
      // a refusal that cannot arrive is a reaction nothing has ever tested.
      setError(errorText(e, "That code was not accepted."));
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
        who={(takingOver ? (whoIsIt?.username || username.trim()) : "")
             || user?.username || ""}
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
          {/* THE DOT BELONGS TO THE HEADING LINE, not beside the block that
              holds it. As a flex sibling of the text it pushed that text off
              the card's centre by half its own width plus the gap - measured
              at exactly 11px, while the name, the boxes and the two actions
              all sat dead on the axis. One element out of four is the kind of
              asymmetry nobody can name and everybody can see. Moving it
              inside the heading makes the whole row centre as one thing. */}
          <div>
            <h2>
              <span className="lock-dot" aria-hidden="true" />
              Till locked
              {/* THE STANDING EXPLANATION GOES BEHIND THE ICON.
                  Three lines of it sat at the foot of this dialog: how long
                  the lock waits, that unlocking does not start a session, and
                  whose permissions the next action runs under. All true, all
                  worth saying once, and furniture by the tenth unlock of a
                  shift - it made the card taller than the thing it is asking
                  for, which is four digits. */}
              <InfoHint label="How the till lock works">
                Any colleague&rsquo;s own code opens this - a code belongs to
                one person, so it answers who is there by itself and nobody
                has to find their name first.{" "}
                {everyWrite
                  ? "This counter asks who is there before anything is written. "
                  : "The till locks after five quiet minutes. "}
                Nothing has been lost: the basket and any open script are
                still here.{" "}
                Unlocking does not start a new session, and whatever happens
                next is recorded against whoever unlocked it — on their own
                permissions, not the ones this machine was signed in with.
              </InfoHint>
            </h2>
            {/* THE REASSURANCE IS GONE. "Nothing has been lost. The basket
                and any open script are still here" was argued for here on
                the grounds that a reassurance you have to press for is not
                one - which is true the first time somebody sees this dialog
                and furniture every time after, and a till locks several
                times a shift. It is in the info icon above with the rest of
                what is true-but-standing. */}
          </div>
        </div>

        {takingOver && !whoIsIt ? (
          <div className="lock-roster">
            <p className="muted small">Who is taking over?</p>
            {roster === null ? (
              /* The names are what this panel IS, so there is nothing to draw
                 around them while they load. Scoped to the one spot the
                 fetched values land. */
              <div className="lock-names">
                {[0, 1, 2, 3, 4, 5].map((i) => (
                  <span key={i} className="lock-name skeleton" aria-hidden="true" />
                ))}
              </div>
            ) : roster.length === 0 ? (
              <p data-said className="muted small">
                The list of colleagues could not be loaded. Type a username
                instead.
              </p>
            ) : (
              <div className="lock-names">
                {roster.map((who) => (
                  <button
                    key={who.id}
                    type="button"
                    className="lock-name"
                    onClick={() => { setWhoIsIt(who); setError(""); setPin(""); }}
                  >
                    <Blobatar seed={who.avatar_seed} name={who.full_name}
                              id={who.id} size={30} />
                    <b>{who.full_name || who.username}</b>
                    <span className="muted">{who.role}</span>
                  </button>
                ))}
              </div>
            )}
            {roster !== null && roster.length === 0 && (
              <label className="lock-field">
                Username
                <input
                  value={username}
                  autoFocus
                  autoComplete="off"
                  placeholder="username"
                  onChange={(e) => setUsername(e.target.value)}
                />
              </label>
            )}
          </div>
        ) : takingOver && whoIsIt ? (
          <p className="lock-who">
            <b>{whoIsIt.full_name || whoIsIt.username}</b>
            <span className="muted">{whoIsIt.role}</span>
            <button type="button" className="ghost small"
                    onClick={() => { setWhoIsIt(null); setPin(""); setError(""); }}>
              Not me
            </button>
          </p>
        ) : null}
        {/* THE SIGNED-IN NAME IS GONE FROM THE FACE OF THE DIALOG.
            It read "CareXpress Administrator / admin / or any colleague's own
            code" - three lines about WHO, on a dialog whose answer settles
            who by itself, because a code belongs to one person and the
            server reads it that way.

            The load-bearing half of it has not been lost, it has moved: that
            any colleague's code also works is now the first thing the info
            icon says. Dropping that fact outright is what once had a
            pharmacist stepping up to a cashier's till press "Someone else is
            taking over" and tap their own name out of a grid before typing
            the code that identifies them anyway - so it is said, just not in
            three lines above the boxes. The roster is still one press away
            for the cases a code cannot settle. */}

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

        {/* Not asked until there is somebody to ask it of. Four empty boxes
            above a grid of names is a prompt with two questions on it, and
            the second one cannot be answered first. */}
        {(!takingOver || whoIsIt || (roster !== null && roster.length === 0)) && (
          <PinInput
            value={pin}
            onChange={(v) => { setPin(v); setError(""); }}
            onComplete={unlock}
            invalid={!!error}
            disabled={busy}
            checking={busy}
          />
        )}

        <div className="lock-actions">
          <button
            type="button"
            className="ghost small"
            onClick={() => {
              setTakingOver((t) => !t);
              setWhoIsIt(null);
              setPin("");
              setError("");
            }}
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

      </div>
    </div>
  );
}
