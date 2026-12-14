/** The password prompt for actions that need one.
 *
 *  Two different things happen behind this one dialog, and conflating them is
 *  the usual mistake:
 *
 *    re-authentication   "prove you are still you" — the till has been left
 *                        unattended and the action is destructive
 *    supervisor override "get someone senior to approve" — the cashier cannot
 *                        discount, so the manager walks over and types their
 *                        own password on the cashier's till
 *
 *  The second is what actually happens at a counter, so where the action
 *  forbids self-approval the dialog asks *who* is approving before it asks for
 *  a password. A dialog that only ever asked "your password" would force the
 *  manager to log the cashier out, which in practice means the manager's
 *  password ends up known to the whole shop.
 *
 *  The server is the authority on all of this. This component asks it what the
 *  action requires rather than hard-coding it, so protecting a new action never
 *  means editing the UI.
 *
 *  It also sets a code, in place, for somebody who has not got one. That is
 *  `ChooseACode`, which the till lock shows for the same reason, and the note
 *  on why it belongs in a dialog at all is on that file.
 */
import { useEffect, useRef, useState } from "react";
import { Key, Warning, X } from "@phosphor-icons/react";
import { api, setActing } from "../api";
import ModalClose from "./ModalClose";
import { useSession } from "../session";
import BusyButton from "./BusyButton";
import InfoHint from "./InfoHint";
import ChooseACode from "./ChooseACode";
import PinInput from "./PinInput";
import { toast } from "./Toast";

/** From the maker, so "is the code finished" is one fact rather than a 4 typed
 *  in two files that can drift apart. */
import { PIN_LENGTH } from "./ChooseACode";

export interface StepUpAction {
  key: string;
  name: string;
  why: string;
  approvers: string[];
  self_approval: boolean;
  valid_seconds: number;
}

interface Props {
  /** e.g. "sale.void" */
  action: string;
  /** What this is for — shown to the approver and kept in the audit log. */
  context?: string;
  /** Called with a single-use token once authority is granted. */
  onGranted: (token: string) => void;
  onCancel: () => void;
}

export default function StepUp({ action, context = "", onGranted, onCancel }: Props) {
  const [spec, setSpec] = useState<StepUpAction | null>(null);
  const [approver, setApprover] = useState("");
  /** THE APPROVER IS TAPPED, NOT TYPED.
   *
   *  "Approver's username" asked a cashier to know a pharmacist's login, and
   *  a question like that is answered once and then written on a card beside
   *  the till. Choosing the name from a list leaves only the code secret,
   *  which is the whole point of having one.
   *
   *  Narrowed to the roles that may actually approve this action, so the list
   *  is the people worth calling over rather than everybody who works here -
   *  and a refusal reads as "that is not something they may approve" only
   *  when somebody has genuinely been asked for it. */
  const [approverId, setApproverId] = useState(0);
  const [roster, setRoster] = useState<
    { id: number; username: string; full_name: string; role: string }[] | null
  >(null);
  /** What a demo visitor needs to get past this prompt.
   *
   *  A demo account is issued a session rather than credentials, so there was
   *  nothing a visitor could type here and every protected action dead-ended:
   *  the dialog asked them to re-enter a password that had never existed. The
   *  demonstration tenant now has a code, and a pharmacist to call over for
   *  the three actions nobody may approve alone. Saying both here is the
   *  point — a code the visitor has to guess is the same dead end wearing a
   *  different hat.
   *
   *  Empty for every real session, because the server answers nothing to one. */
  const [demo, setDemo] = useState<{ pin: string; approver: string;
                                     approver_name: string } | null>(null);
  const [password, setPassword] = useState("");
  /* PIN first, password as the way out.
     This prompt interrupts a transaction with a patient at the counter. A
     password typed there is a password read over a shoulder, and one long
     enough to be worth having is long enough that people start picking bad
     ones. Four digits, rate limited and locked after five failures, is the
     trade this particular prompt is for. Anyone without a PIN set, and anyone
     who would rather, still uses a password. */
  const [pin, setPin] = useState("");
  const [usePassword, setUsePassword] = useState(false);
  const [pinRefused, setPinRefused] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  /** Sent for checking, so the dialog is off the screen. It stays mounted, and
   *  keeps everything typed into it, because a refusal has to be able to put it
   *  back exactly as it was rather than as a fresh prompt. */
  const [sent, setSent] = useState(false);
  const needsSecondPerson = spec && !spec.self_approval;

  const { me } = useSession();

  useEffect(() => {
    if (!me?.is_demo) return;
    let live = true;
    api.get<{ pin: string; approver: string; approver_name: string }>(
      "/api/auth/demo/state")
      .then((said) => { if (live && said.pin) setDemo(said); })
      .catch(() => { /* a hint that will not load must not block the prompt */ });
    return () => { live = false; };
  }, [me?.is_demo]);

  // The colleague to call over, filled in rather than guessed at. A visitor
  // cannot know the name of a member of staff in a pharmacy they have never
  // seen, and an empty required field is the dead end again.
  useEffect(() => {
    if (demo?.approver && needsSecondPerson && !approver) setApprover(demo.approver);
  }, [demo, needsSecondPerson, approver]);

  /* Making a code, here, without leaving. Everything above stays mounted while
     this is open, so the approver's username, the action and the context are
     still there when it closes — which is the whole point of doing it here. */
  const [making, setMaking] = useState(false);
  const [madeFor, setMadeFor] = useState("");
  const pinBoxes = useRef<HTMLDivElement | null>(null);

  /** Whose code is being set: the approver where a second person is required,
   *  otherwise whoever is signed in. Editable, because the person standing at
   *  the till may not be either. */
  const owner = (needsSecondPerson ? approver.trim() : "") || me?.username || "";
  const [makeAs, setMakeAs] = useState("");
  /* The server's own words for "this person has no code", so the offer to make
     one appears exactly when it is the answer rather than on every refusal. */
  const noCodeYet = /no pin is set/i.test(error);
  /** Whether the person signed in here has a code of their own yet.
   *
   *  Asked about the CURRENT user only, never about a username somebody types:
   *  an endpoint that says whether an arbitrary account has a code is an
   *  endpoint that says which accounts exist. For an approver walking up to
   *  somebody else's till, the offer still waits for the server to say there is
   *  no code, which it only does once a real attempt has been made. */
  const [iHaveCode, setIHaveCode] = useState<boolean | null>(null);
  useEffect(() => {
    api.get<{ pin_set: boolean }>("/api/auth/pin")
      .then((s) => setIHaveCode(!!s.pin_set))
      .catch(() => setIHaveCode(null));
  }, []);

  /* Only when a second person is actually required. The commonest case is
     re-entering your own code, and that needs no list of colleagues. */
  /* THE NAMES ARE ALWAYS THERE, not only where a second person is required.
   *
   *  This was gated on `needsSecondPerson`, so for the sixteen actions that
   *  carry `self_approval` the prompt assumed the person approving was the
   *  one signed in, and sent no name - and the server then checked the typed
   *  code against the SESSION account. A colleague's perfectly good code came
   *  back as "wrong code", because it was being asked of somebody else.
   *
   *  `self_approval` governs whether the person at the till MAY approve their
   *  own act. It was never meant to govern whose code the prompt is allowed
   *  to check. A till is a shared machine: whoever is signed in is a fact
   *  about the morning, not about who is standing there now.
   *
   *  The common case stays one code and no extra tap, because the signed-in
   *  person is preselected below. */
  useEffect(() => {
    // AND ONLY WHERE A NAME IS NEEDED AT ALL.
    //
    // A code says who typed it. The server reads the digits, finds whose they
    // are, and records that person - so asking the screen "who is approving
    // this?" first was asking for an answer it already had, and getting it
    // wrong: the list is of everyone who MAY approve, which at a counter is
    // mostly people who are not in the building.
    //
    // A password says nothing about who is holding it, so that path still has
    // to be told. That is the whole of the remaining need, and it is why this
    // waits for `usePassword` rather than running on open.
    if (!spec || roster || !usePassword) return;
    let live = true;
    const may = new Set([...(spec?.approvers ?? []), "admin"]);
    api.get<{ id: number; username: string; full_name: string; role: string }[]>(
      "/api/auth/roster")
      .then((said) => {
        if (live) setRoster(said.filter((u) => may.has(u.role)
          // Only where a SECOND person is the point is the signed-in one
          // excluded. Otherwise they are a candidate like anybody else, and
          // the usual one.
          && (!needsSecondPerson || u.id !== (me?.id ?? 0))));
      })
      .catch(() => { if (live) setRoster([]); });
    return () => { live = false; };
  }, [needsSecondPerson, roster, spec, me?.id, usePassword]);

  /* NOTHING IS PRE-SELECTED ANY MORE, AND THIS IS WHY.
     It used to put the signed-in person in as the approver the moment the
     roster arrived, so approving your own act cost only the code. The cost
     was that a name was sent on EVERY request without anybody choosing one -
     and the server reads a name as "check the code against this person".

     A pharmacist typing her own code at a colleague's till was therefore told
     "That PIN was not accepted. This was checked against Vanesa Tokonyai, who
     is signed in here", which is precisely the question the code is supposed
     to answer by itself. Reported from the counter, twice.

     So no name goes up unless somebody chooses one. The code names its owner,
     whoever is signed in. "Somebody else" stays for the two cases a code
     cannot cover: authorising with a PASSWORD, which identifies nobody on its
     own, and an act that needs a second person who has not set a code yet.

     The server no longer depends on this either - it identifies by code even
     where a name arrives, so a till running an older build behaves the same.
     Belt and braces, on purpose: this is the braces. */
  const offerToMake = noCodeYet || (!needsSecondPerson && iHaveCode === false);

  function startMaking() {
    setMakeAs(owner);
    setError("");
    setMaking(true);
  }


  useEffect(() => {
    api
      .get<StepUpAction[]>("/api/step-up/actions")
      .then((all) => setSpec(all.find((a) => a.key === action) || null))
      .catch((e) => setError(e.message));
  }, [action]);

  /** Whether there is enough here to send.
   *
   *  This used to be `!password` regardless of which credential was on screen,
   *  so in PIN mode — the default, and the one this dialog was designed around
   *  — the Authorise button was disabled no matter how many digits were typed.
   *  Nothing was wired to submit on the fourth digit either, so a PIN could not
   *  authorise anything at all.
   */
  const complete = usePassword
    ? password.length > 0
    : pin.length === PIN_LENGTH;
  // A CODE NEEDS NOTHING ELSE TYPED FIRST. This held the button until an
  // approver's name had been filled in, which on the code path is a name
  // nobody is asked for any more - so the four digits were complete, correct,
  // and the button stayed dead.
  const ready = complete
    && (!needsSecondPerson || !usePassword || !!approver.trim());

  /** `typed` is the PIN as the boxes have it *now*.
   *
   *  The fourth digit fires this from inside the box's own change handler, one
   *  render before `pin` catches up — so reading state here meant `complete`
   *  was false on the only keystroke that matters, and the dialog sat there
   *  with four dots in it doing nothing. Passed in rather than read.
   */
  async function submit(e?: React.FormEvent, typed?: string) {
    e?.preventDefault();
    const credential = usePassword ? password : (typed ?? pin);
    const enough = usePassword
      ? credential.length > 0
      : credential.length === PIN_LENGTH;
    if (!enough || (needsSecondPerson && !approver.trim()) || busy) return;
    setBusy(true);
    setError("");

    // THE DIALOG GOES NOW, NOT WHEN THE SERVER ANSWERS.
    //
    // Checking a code is a password hash: about a third of a second of
    // deliberate work on the server, before the network. Holding a modal over
    // the screen for that is holding the counter still for it, and the whole
    // point of a four-digit code is that authorising costs four keystrokes.
    //
    // So the last keystroke closes it. The action behind it carries its own
    // waiting mark — the line being priced sits with a spinner and its old
    // figure until the server settles it — which is where somebody is already
    // looking, and it is the honest place to say the work is not finished.
    //
    // Refusal brings the dialog back with what the server said, the boxes
    // empty and shaking. That is the cost of this, and it is the right way
    // round: the common case is a correct code, and it is the common case that
    // should be instant.
    setSent(true);
    try {
      const res = await api.post<{
        token: string; actor_token?: string; actor_name?: string;
      }>("/api/step-up", {
        action,
        ...(usePassword ? { password: credential } : { pin: credential }),
        approver: approver.trim(),
        approver_id: approverId,
        context,
      });
      /* ONE CODE WHERE ONE PERSON IS ENOUGH.
       *
       * Where nobody was named at this till and the code just accepted was
       * the tapped person's own, the server answers both questions at once
       * and sends back a token naming them. Without this the same person is
       * asked twice, thirty seconds apart, for a single act - and two
       * prompts is how a counter arrives at two people sharing one code.
       *
       * Set BEFORE `onGranted`, which is the whole ordering lesson from the
       * hand-over path: `onGranted` releases the protected request, and a
       * request released before the actor is set goes out unattributed and
       * is then refused by `redeem`, because the grant was minted against
       * the person this token names.
       *
       * The server sends this only for an act that permits self-approval. A
       * void asks for a second person and must keep asking: one code
       * standing in for both would be the control removing itself. */
      if (res.actor_token) {
        setActing(res.actor_token, approverId || null);
        if (res.actor_name) toast.ok(`${res.actor_name} is named at this till.`);
      }
      onGranted(res.token);
    } catch (err: any) {
      setSent(false);
      // The server's refusal is the useful message — "not permitted to approve",
      setPinRefused(!usePassword);
      // "needs a second person", "that password was not accepted", so it is
      // shown as written rather than replaced with something generic.
      setError(err.message);
      setPassword("");
      // The boxes shake, then empty themselves. Retyping over a wrong PIN one
      // digit at a time is how the second attempt becomes a third.
      setPin("");
      // Said as well as shown. The dialog was gone, the eye had moved on, and
      // a prompt that silently reappears is one somebody types into twice.
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  /* Making a code. The same dialog, a step deeper: the action, the context and
     the approver's name are all still held above, so closing this returns to a
     prompt that has not lost anything. */
  if (making) {
    return (
      <ChooseACode
        who={makeAs}
        comingBackTo={spec ? spec.name.toLowerCase() : "what you were doing"}
        onBack={() => { setMaking(false); setError(""); }}
        onMade={(said, typed) => {
          // Straight back to what they were doing, with the code they have just
          // chosen ready to type. Nothing that was filled in has moved.
          setMaking(false);
          setMadeFor(said.full_name || said.username || typed);
          setPin("");
          setUsePassword(false);
          if (needsSecondPerson && said.username) setApprover(said.username);
          window.setTimeout(
            () => pinBoxes.current?.querySelector("input")?.focus(), 60);
        }}
      />
    );
  }

  // Away while the code is being checked. Not unmounted: everything typed is
  // still here, ready to be put back if the server refuses it.
  if (sent) return null;

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <form className="modal modal-narrow su" onClick={(e) => e.stopPropagation()}
            onSubmit={submit}>
        <ModalClose onClose={onCancel} />
        {/* THE SENTENCE THAT USED TO SIT AT THE FOOT IS NOW ON THE HEADING.
            "This one action, and it is recorded" is worth reading once and is
            furniture by the twentieth code of a shift - and it was the last
            thing on a dialog whose whole job is four digits, holding the card
            20px taller than the question needs. Same move as the till lock's
            prose, and the same reason: a standing explanation goes behind the
            icon, where this product keeps every other one. */}
        <h2>
          {/* THE NAME AND THE ICON ON ONE LINE. "Open the
              controlled-substances register" is 38 characters and the
              dialog is 26rem, so the heading wrapped and left the icon
              sitting alone on a second line, which reads as a stray
              control rather than a note about the heading above it. The
              name keeps its own title so that where it does have to
              shorten, what is being authorised is still readable - that
              is the one thing on this dialog nobody may be left guessing
              at. */}
          <span className="su-what" title={spec ? spec.name : undefined}>
            {spec ? spec.name : "Authorisation required"}
          </span>
          {spec && (
            <InfoHint label="What authorising this does">
              This one action, and it is recorded against your name - not the
              next one, and not the rest of the shift. The digits are masked as
              they are typed and the code is checked on the server.
            </InfoHint>
          )}
        </h2>

        {madeFor && (
          <div className="alert ok su-made" role="status">
            <Key size={15} weight="fill" />
            <span>Code set for {madeFor}. Type it below.</span>
          </div>
        )}

        {needsSecondPerson ? (
          <p className="alert warn">
            This needs a second person. Ask{" "}
            {/* "an admin", not "a admin". It is the one line somebody reads
                with a customer waiting. */}
            {"aeiou".includes(spec!.approvers.join(" or ")[0]?.toLowerCase()) ? "an" : "a"}{" "}
            {spec!.approvers.join(" or ")} to enter
            their own username and password, not yours.
          </p>
        ) : null
        /* Nothing here. The action is named in the title, the boxes carry
           their own label and are the largest thing on the dialog, and a
           paragraph explaining why the software wants a code is a paragraph
           read once and skipped forever after, with a patient at the counter. */
        }

        {/* The demonstration's own code, said on the dialog that asks for it.
            Only a demo session ever gets one: the server answers "" to a real
            one, so nothing on a live till can quote a code at anybody. */}
        {demo && (
          <p className="alert ok su-demo">
            This is a demonstration. The code is <b>{demo.pin}</b>
            {needsSecondPerson && demo.approver_name
              ? <>, and {demo.approver_name} is the colleague to call over.</>
              : "."}
          </p>
        )}

        {/* A refusal is the most important thing on the dialog the moment it
            happens: it says whether to try again, fetch a manager, or stop.
            role="alert" so it is announced rather than only drawn. */}
        {error && (
          <div className="alert error su-error" role="alert">
            <Warning size={16} weight="fill" />
            <span>{error}</span>
          </div>
        )}

        {/* NO NAMES WHERE A CODE IS BEING TYPED.
            This drew "Who is approving this?" over a list of colleagues on
            every prompt, and the code typed underneath it already answers
            that question - which is the point of a code and the reason the
            server identifies its owner. Reported from the counter twice, the
            second time as "why am i still seeing a [Who is approving this?]
            anywhere in that authorisation modal".

            It was also a list of the wrong people. The roster is everyone
            whose ROLE may approve, which at a counter is mostly colleagues
            who are not in the building, and on a shared demonstration it is
            names a visitor has no business reading.

            A password is a different matter: it identifies nobody by itself,
            so that path is still told whose it is. */}
        {spec && usePassword && (
          roster === null ? (
            /* The names are the control. Nothing else here is drawn as a
               placeholder, because the label and the boxes are known before
               the request is made. */
            <div className="lock-names">
              {[0, 1, 2].map((i) => (
                <span key={i} className="lock-name skeleton" aria-hidden="true" />
              ))}
            </div>
          ) : approverId ? (
            <p className="lock-who">
              <b>{roster.find((u) => u.id === approverId)?.full_name
                  || approver || "Approver"}</b>
              <span className="muted">
                {roster.find((u) => u.id === approverId)?.role}
              </span>
              <button type="button" className="ghost small"
                      onClick={() => { setApproverId(0); setApprover("");
                                       setPassword(""); setPin(""); }}>
                Somebody else
              </button>
            </p>
          ) : roster.length ? (
            <div className="lock-roster">
              <p className="muted small">
                Who is approving this?
              </p>
              <div className="lock-names">
                {roster.map((who) => (
                  <button key={who.id} type="button" className="lock-name"
                          onClick={() => { setApproverId(who.id);
                                           setApprover(who.username);
                                           setError(""); }}>
                    <b>{who.full_name || who.username}</b>
                    <span className="muted">{who.role}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            /* Nobody on the roster may approve this, or the list could not be
               loaded. Typing a username is the fallback rather than a dead
               end: a locum or a head-office pharmacist may not be on this
               branch's list and can still authorise it. */
            <label>
              Approver's username
              <input
                value={approver}
                autoFocus
                autoComplete="off"
                onChange={(e) => setApprover(e.target.value)}
                placeholder={spec!.approvers[0]}
              />
            </label>
          )
        )}

        {usePassword ? (
          /* Given the same weight as the code boxes, and the same width, so
             swapping between them does not resize the dialog under the hand
             that is typing. It was a default height field under a small label:
             the same dialog asking for the same thing, and one of the two
             looked like an afterthought. */
          <div className="su-pin">
            <span className="su-pin-label">
              {needsSecondPerson ? "Approver's password" : "Your password"}
            </span>
            <input
              type="password"
              className="su-pass-box"
              value={password}
              autoFocus={!needsSecondPerson}
              autoComplete="off"
              aria-label={needsSecondPerson ? "Approver's password" : "Your password"}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
        ) : (
          <div className="su-pin" ref={pinBoxes}>
            <span className="su-pin-label">
              {needsSecondPerson ? "Approver's PIN" : "Your PIN"}
            </span>
            <PinInput
              length={PIN_LENGTH}
              value={pin}
              onChange={(v) => { setPin(v); setPinRefused(false); }}
              // Four keystrokes and nothing else, which is what the component
              // was built for and what nobody had connected. Held back while a
              // second person is required: the approver's username has to be
              // filled first, and submitting without it only earns a refusal.
              // The fourth digit submits, full stop. It used to wait for
              // an approver's username, which is no longer asked for on this
              // path - so the dialog sat there with four correct digits in it
              // doing nothing.
              onComplete={(typed) => submit(undefined, typed)}
              autoFocus={!needsSecondPerson}
              invalid={pinRefused}
              disabled={busy}
            />
          </div>
        )}

        <div className="su-ways">
          <button
            type="button"
            className="ghost small su-swap"
            onClick={() => { setUsePassword((p) => !p); setPin(""); setPassword(""); }}
          >
            {usePassword ? "Use a PIN instead" : "Use a password instead"}
          </button>
          {/* ONLY WHEN THERE IS NO CODE.
              Made here rather than sent to a settings page, because the prompt
              is where somebody finds out they have not got one and it is also
              where the work they would lose by going to look is sitting.
              It used to be offered on every prompt, which put "set a code" in
              front of whoever was standing at the till whether or not the
              account already had one. Changing an existing code belongs on the
              owner's own profile, where it asks for the code being replaced. */}
          {offerToMake && (
            <button
              type="button"
              className="ghost small su-make-offer is-needed"
              onClick={startMaking}
            >
              <Key size={13} weight="fill" />
              Set a code now
            </button>
          )}
        </div>

        {/* THE SENTENCE MOVED UP, to the InfoHint on the heading. It was
            kept here "because it is the sentence that makes typing a code
            reasonable rather than a nuisance" - still true, and still
            carried, one press away rather than permanently at the foot of a
            dialog that exists to take four digits. */}

        {/* NO AUTHORISE BUTTON ON THE ORDINARY PATH, because the fourth digit
            already submits - see `onComplete` on the PinInput above. A button
            that is only ever reached by people who did not notice the dialog
            had already acted is not a second way to do the thing; it is a
            second thing to read before doing it, on a dialog whose whole job
            is to take four keystrokes. Asked for directly: "it should not
            have the 'authorise' button too, i think we dont need it."

            IT STAYS WHEN A SECOND PERSON IS REQUIRED, and that is not a
            hedge. On that path the approver's username is typed first, so
            the four digits can be complete BEFORE the name is - and
            `onComplete` fires once, on the fourth keystroke. Without the
            button the dialog would sit there with a correct code in it and
            no way to send it, which is the exact fault the comment above
            `onComplete` records having already been fixed once. */}
        {needsSecondPerson && (
          <div className="modal-actions">
            {/* NOT `type="submit"` AS WELL AS `onClick`. This form's
                `onSubmit` is already `submit`, and `BusyButton` does not
                preventDefault, so one press called it twice - two codes sent
                for one authorisation, on the dialog that spends them. The
                form still handles Enter, which is how most of these are
                sent. See `a-press-is-one-action`. */}
            <BusyButton
              className="btn primary"
              disabled={!ready}
              busyLabel="Checking…"
              onClick={submit}
            >
              Authorise
            </BusyButton>
          </div>
        )}
      </form>
    </div>
  );
}

/** What `guarded` resolves to when the person closed the dialog instead of
 *  authorising. A distinct value rather than `undefined`, because `undefined` is
 *  also what a 204 returns, so a caller could not tell "nothing to send back"
 *  from "nobody approved this", and would report a cancelled action as done.
 */
export const CANCELLED = Symbol("step-up cancelled");

/** Run a request that needs authority, prompting for it only if the server asks.
 *
 *  Deliberately optimistic: it tries without a token first. Most protected
 *  actions are attempted by someone who turns out to be allowed, and a dialog
 *  shown before it is needed trains people to type passwords on reflex — which
 *  is the habit the prompt exists to prevent.
 *
 *  Callers must check the result against CANCELLED before announcing success.
 *  Cancelling is not an error, nothing went wrong and nothing happened, so it
 *  is not thrown; an error toast reading "cancelled" describes a fault that does
 *  not exist.
 */
export function useStepUp() {
  const [pending, setPending] = useState<{
    action: string;
    context: string;
    run: (token: string) => void;
    cancel: () => void;
  } | null>(null);

  async function guarded<T>(
    action: string,
    attempt: (token?: string) => Promise<T>,
    context = "",
  ): Promise<T | typeof CANCELLED> {
    try {
      return await attempt();
    } catch (err: any) {
      // 428 is the server saying 'signed in, but this needs more authority'.
      if (err?.status !== 428) throw err;
      return new Promise<T | typeof CANCELLED>((resolve, reject) => {
        setPending({
          action,
          context,
          run: async (token: string) => {
            setPending(null);
            // The retry can fail on its own account — a wrong password is
            // handled inside the dialog, but the authorised call can still hit
            // a closed period or a stock rule. Rejecting hands that to the
            // caller's catch; resolving would have swallowed it and left the
            // screen claiming the work was done.
            try {
              resolve(await attempt(token));
            } catch (retryErr) {
              reject(retryErr);
            }
          },
          cancel: () => resolve(CANCELLED),
        });
      });
    }
  }

  const prompt = pending ? (
    <StepUp
      action={pending.action}
      context={pending.context}
      onGranted={pending.run}
      // Settles the promise. Without this the awaiting caller hangs forever, so
      // anything it set before calling, a busy flag, a disabled button, stays
      // set and the screen looks stuck mid-save.
      onCancel={() => { const c = pending.cancel; setPending(null); c(); }}
    />
  ) : null;

  return { guarded, prompt };
}
