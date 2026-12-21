/** The counter, called when money arrives at it.
 *
 *  THE PROBLEM THIS EXISTS FOR
 *
 *  No money is taken at a dispensary. A dispenser hands the bag over, the
 *  scheme takes its share there and then, and whatever it leaves is the
 *  patient's to pay at the front — so the moment Finish is pressed, money has
 *  been SENT to the till. The till's half of that was a tab somebody had to
 *  remember to go and look at.
 *
 *  The list was never the gap. The gap was that the only person who can
 *  collect the money is the one person nothing ever told. A cashier facing a
 *  customer does not refresh another tab, so the patient walks to the front
 *  and queues at a counter that does not know they are coming, and the cashier
 *  finds out by being asked.
 *
 *  So the counter is CALLED: a short sound, a bar that says what arrived and
 *  what it is worth, and the payment dialog itself — the same one the till's
 *  own list opens, not a fourth shallower copy of it.
 *
 *  WHY IT IS MOUNTED ON EVERY SCREEN
 *
 *  Because that is the requirement. A cashier checking a price, looking up a
 *  patient or reading yesterday's takings is still the person the customer is
 *  walking towards, and a prompt that only works on the till screen is a
 *  prompt for somebody who was already looking at the till.
 *
 *  WHO IS INTERRUPTED, AND WHO IS NOT
 *
 *  The server decides, in `services/till.py`: a drawer open in your name, or
 *  the counter being your post. Nobody else is called at all — a dispenser
 *  mid-script is not interrupted by the money they themselves just sent, and
 *  there is no setting anybody has to remember to tick.
 *
 *  AND ONE MORE LINE, WHICH WAS REPORTED FROM THE COUNTER
 *
 *  A pharmacist halfway through a script was being prompted to take payment
 *  for the very bag she had just dispensed, over the claim buttons she needed
 *  next. She had a drawer open — she had covered the till earlier — so she
 *  was at a counter by the only test there was, and this component duly
 *  interrupted her wherever she stood.
 *
 *  So the server now also says whether the counter is this person's POST.
 *  When it is, nothing changes: they are called wherever they are, which is
 *  the whole argument above. When it is not — a pharmacist covering a till
 *  while a cashier is on duty — there is no sound, no bar and no dialog
 *  anywhere except the till screen itself, where everything waiting is shown
 *  the moment they arrive. They still take the money; they are no longer
 *  handed the counter's queue in the middle of a script.
 *
 *  The one case that keeps its interruption is the one that needs it: with
 *  nobody else on a counter, a drawer open in your name makes you the
 *  counter, and the server says so.
 *
 *  AND WHEN THE DIALOG OPENS BY ITSELF
 *
 *  Always. Two moments are wrong for it — somebody mid-word in a field, and a
 *  basket with lines in it at the till — and in both the sound still plays and
 *  the bar still appears, so nothing is missed. A dialog that eats a half-typed
 *  quantity is one people close without reading.
 *
 *  BUT A WRONG MOMENT IS A WAIT, NOT A REFUSAL, and that was the hole. The
 *  dialog was decided on the single tick the bag arrived; the arrival then
 *  joined the set of calls already known about, so the next tick found nothing
 *  new and returned. A cashier who happened to be typing at that second got
 *  the sound and the bar and then no dialog at all, for that bag, ever. The
 *  one person the prompt exists to interrupt is the one who is busy.
 *
 *  So the pop is owed until it is made, and the wait ends by itself — about a
 *  second after the last keystroke, or the moment the basket is cleared. What
 *  somebody was doing is interrupted; it is never destroyed. The page
 *  underneath keeps its state, the dialog comes and goes over it, and a bag
 *  nobody is ready for can still be put off from inside it.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CaretRight, Clock, HandCoins, Plus, X } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import { somethingArrived } from "../chime";
import { usePharmacy } from "../hooks/usePharmacy";
import * as labelRun from "../labelRun";
import * as tillCalls from "../tillCalls";
import { useToast } from "./Toast";
import SettleSale from "./SettleSale";
import { currencyWorld } from "./Tenders";
import type { Sale } from "../types";

/** One bag waiting at the counter, as `GET /api/pos/till-call` describes it. */
export interface Call {
  id: number;
  sale_number: string;
  rx_number: string;
  who: string;
  patient_id: number | null;
  owed: number;
  total: number;
  covered: number;
  collected: number;
  scheme: string;
  claim_status: string;
  status: string;
  since: string;
  currency_code: string;
  agreed_payment: string;
}

interface Answer {
  mine: boolean;
  why: string;
  /** Whether the counter is this person's post, as against a till they are
   *  covering. See the note at the top: it decides who is interrupted. */
  post: boolean;
  calls: Call[];
  owed: number;
  as_at: string;
}

/** How often the counter asks. The till's own list uses the same interval, so
 *  the two never disagree by more than one tick. */
const EVERY = 20_000;

/* THERE IS NO DEFAULT PAYMENT METHOD, AND THAT IS THE POINT.
   `BY_DEFAULT = "cash"` used to live here and was handed to the collect
   dialog whenever the dispensary had made no note. It meant a sale paid by
   EcoCash went into the ledger as cash whenever the cashier pressed the one
   green button, which is most of the time. Where nobody said, nothing is
   chosen and the dialog asks. */

/** How long after the last keystroke somebody still counts as typing.
 *
 *  FOCUS ALONE IS NOT TYPING, and reading it as though it were is what made
 *  "wait" mean "never". A cashier who clicks a search box, types nothing and
 *  looks up at the queue leaves focus parked in that box for the rest of the
 *  afternoon; a prompt that waits for the field to be left waits for
 *  something that is not going to happen.
 *
 *  So the question is whether a key has been pressed lately. Two and a half
 *  seconds: longer than the gap between two characters of the same word, and
 *  short enough that a bag is called about while the patient is still
 *  walking to the front.
 */
const QUIET_FOR = 2_500;

/** How often a withheld prompt asks whether the moment has come. No network:
 *  it is one look at the focused element and two numbers in session storage,
 *  so it can afford to be much quicker than the poll. */
const ASK_AGAIN = 1_200;

/** When a key was last pressed anywhere on this screen. Module level because
 *  it is a property of the keyboard rather than of any one render. */
let lastKey = 0;

/** Is somebody actually typing? Then the dialog waits.
 *
 *  Deliberately about the ELEMENT and not about a flag anybody has to set: a
 *  quantity box on a stock take, a search field, a note on a claim — none of
 *  them know this component exists, and none of them should have to.
 *
 *  AND ABOUT THE KEYBOARD AS WELL AS THE FOCUS. See `QUIET_FOR`: a field with
 *  the cursor in it and nobody at the keys is not work in progress, and the
 *  text in it survives a dialog opening over it either way.
 */
function stillTyping(): boolean {
  const el = document.activeElement as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName.toLowerCase();
  const inAField = el.isContentEditable || tag === "input"
    || tag === "textarea" || tag === "select";
  return inAField && Date.now() - lastKey < QUIET_FOR;
}

/** The fingerprint of a call: which bag, and for how much.
 *
 *  THE AMOUNT IS PART OF IT, and that is the whole reason this is not a set of
 *  ids. A claim answered after the bag reached the counter MOVES what the
 *  patient owes — a held claim finally sent, a funder paying short, a
 *  rejection — and that is money arriving at the till just as surely as a new
 *  bag is. On ids alone the figure would change in silence under a row
 *  somebody had already looked at and decided about.
 */
function fingerprint(call: Call): string {
  return `${call.id}:${call.owed.toFixed(2)}`;
}

export default function TillCall() {
  const toast = useToast();
  const pharmacy = usePharmacy();
  const navigate = useNavigate();
  const where = useLocation();

  const [answer, setAnswer] = useState<Answer | null>(null);
  /** Standing at the till, for somebody whose post it is not. Held in a ref
   *  as well because `look` runs on a timer and would otherwise poll with the
   *  screen it was on when the timer was set. */
  const atTheTill = where.pathname.startsWith("/pos");
  const onTill = useRef(atTheTill);
  onTill.current = atTheTill;
  const [currencyState, setCurrencyState] = useState<any>(null);
  /** The bag being prompted about, if any. */
  const [calling, setCalling] = useState<Call | null>(null);
  /** And whether the dialog itself is up, as against just the bar. */
  const [dialog, setDialog] = useState(false);
  /** A pop that is owed and has not happened yet, because the moment was
   *  wrong when the bag arrived.
   *
   *  IT USED TO BE SKIPPED RATHER THAN PUT OFF, and that is a different thing.
   *  The dialog was opened or not opened on the one tick the bag arrived; the
   *  arrival then joined `known`, so the next tick found nothing new and
   *  returned. A cashier who happened to be typing at that second got the
   *  sound and the bar and no dialog, ever - and the one person who needed
   *  interrupting was the one who was busy.
   *
   *  So the pop is now owed until it is made. Nothing about the guards
   *  changes: a half-typed quantity is still not interrupted, a basket in
   *  progress is still not interrupted. They are now reasons to WAIT rather
   *  than reasons to give up, and the wait ends by itself.
   */
  const [owedAPop, setOwedAPop] = useState(false);
  const [taking, setTaking] = useState(false);
  /** Re-render when somebody puts a bag off, or clears the basket. The store
   *  is four numbers in session storage rather than a context, so this is how
   *  a change over there reaches the memos below. */
  const [tick, bump] = useState(0);

  /** What the counter already knew about, by fingerprint. Only what is NEW
   *  rings: everything is new to a page that has just opened, and a till that
   *  chimes five times on load is a till whose speakers get turned off. */
  const known = useRef<Set<string> | null>(null);

  useEffect(() => tillCalls.subscribe(() => bump((n) => n + 1)), []);

  // The currencies, once. Needed before any money can be taken, and fetched
  // here rather than passed in because this mounts above every screen and has
  // no page to get it from.
  useEffect(() => {
    api.get("/api/currency").then(setCurrencyState).catch(() => setCurrencyState(null));
  }, []);

  const look = useCallback(() => {
    api.get<Answer>("/api/pos/till-call")
      .then((next) => {
        setAnswer(next);
        // Not their post and not at the till: this is somebody else's queue
        // and they are in the middle of something. Nothing is remembered, so
        // when they do walk to the counter the bar draws silently from a
        // clean sheet rather than ringing about an hour of arrivals.
        if (!next.mine || (!next.post && !onTill.current)) {
          // Not this person's counter. Nothing is remembered, so somebody who
          // opens a drawer later starts from a clean sheet rather than being
          // rung at about everything that arrived while they were elsewhere.
          known.current = null;
          setCalling(null);
          setDialog(false);
          setOwedAPop(false);
          return;
        }
        // Anything settled, voided or paid elsewhere stops being put off.
        tillCalls.keepOnly(next.calls.map((c) => c.id));

        const now = new Set(next.calls.map(fingerprint));
        const before = known.current;
        known.current = now;

        // THE FIRST ANSWER IS STATE, NOT AN ARRIVAL.
        //
        // Everything is new to a page that has just opened, so nothing here
        // rings and nothing opens by itself: a till that chimes four times on
        // load is a till whose speakers get turned off, and a payment dialog
        // that appears the instant somebody signs in is one they close before
        // reading.
        //
        // But it is not nothing either, and this is the correction. It used to
        // return here, so a cashier who sat down at a counter with four bags
        // already waiting was never told about any of them - the prompt only
        // worked for somebody who happened to be signed in at the moment the
        // dispenser pressed Finish. The bar is drawn, silently, saying what is
        // there. State on the screen; sound and dialog for what arrives next.
        if (!before) {
          const already = next.calls.filter((c) => !tillCalls.isPutOff(c.id));
          if (already.length) setCalling((open) => open ?? already[0]);
          return;
        }

        const arrived = next.calls.filter((c) => !before.has(fingerprint(c)));
        if (!arrived.length) return;

        // A bag whose AMOUNT changed is a fresh call, so whatever was decided
        // about the old figure no longer applies.
        arrived.forEach((c) => {
          const was = tillCalls.owedWhenPutOff(c.id);
          if (was !== null && Math.abs(was - c.owed) > 0.005) tillCalls.forget(c.id);
        });

        const waiting = arrived.filter((c) => !tillCalls.isPutOff(c.id));
        if (!waiting.length) return;

        // Out loud, once per arrival. Not an alarm: a sound that repeats until
        // somebody acknowledges it is a sound they silence the speakers to
        // escape, and then they hear nothing for the rest of the day.
        somethingArrived();
        // Oldest first — whoever has been waiting longest is served first.
        const first = waiting[0];
        setCalling((open) => open ?? first);
        // Now if the moment allows it, and otherwise owed: see `owedAPop`.
        const rightNow = !stillTyping() && !tillCalls.busyAtCounter();
        setDialog(rightNow);
        setOwedAPop(!rightNow);
      })
      // Silent on purpose, and the only silence in here. This runs every
      // twenty seconds on every screen; a toast for each failed poll would
      // bury the counter in messages about a network it can see is down, and
      // the till's own list says so where it matters.
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    look();
    const id = window.setInterval(look, EVERY);
    return () => window.clearInterval(id);
  }, [look]);

  /* WHEN THE LAST KEY WAS PRESSED, which is how `stillTyping` tells a cursor
     parked in a search box from somebody actually mid-word. Capture, so it is
     seen whether or not the screen underneath stops the event; passive, so it
     cannot delay a keystroke on a till. */
  useEffect(() => {
    const noted = () => { lastKey = Date.now(); };
    window.addEventListener("keydown", noted, { capture: true, passive: true });
    return () => window.removeEventListener("keydown", noted,
                                            { capture: true });
  }, []);

  /* THE POP THAT WAS OWED, MADE AS SOON AS IT CAN BE MADE.
     Asked often and cheaply - no request, just the focused element and the
     basket - because the whole value of deferring it is that the wait is
     short. A cashier finishing a word gets the dialog about a second later;
     one halfway through a basket gets it when the basket is cleared, which is
     the first moment taking somebody else's money is not a mistake.

     Nothing is lost while it waits: the bar is on screen saying what has
     arrived and for how much, and the sound has already played. */
  useEffect(() => {
    if (!owedAPop || dialog || taking || !calling) return;
    const id = window.setInterval(() => {
      if (stillTyping() || tillCalls.busyAtCounter()) return;
      setDialog(true);
      setOwedAPop(false);
    }, ASK_AGAIN);
    return () => window.clearInterval(id);
  }, [owedAPop, dialog, taking, calling]);

  /** Everything still waiting that nobody has put off. */
  const queue = useMemo(
    () => (answer?.calls ?? []).filter((c) => !tillCalls.isPutOff(c.id)),
    [answer, tick]);

  // The bag being called about, kept in step with the server: if it was
  // settled at another till its row disappears, and so must the prompt.
  const live = useMemo(
    () => (calling ? (answer?.calls ?? []).find((c) => c.id === calling.id) ?? null : null),
    [answer, calling]);

  useEffect(() => {
    if (calling && !live) {
      setCalling(null);
      setDialog(false);
      setOwedAPop(false);
    }
  }, [calling, live]);

  async function take(tenders: { method: string; currency_code: string;
                                amount: number; reference: string }[]) {
    const call = live;
    if (!call) return;
    // The dialog closes on the keystroke. A cashier with a customer in front
    // of them should not watch a spinner to find out whether the thing they
    // just pressed was pressed.
    setDialog(false);
    setOwedAPop(false);
    setTaking(true);
    try {
      const paid = await api.post<Sale>(`/api/pos/sales/${call.id}/pay`, {
        payment_method: "split",
        tenders,
      });
      tillCalls.forget(call.id);
      setCalling(null);
      toast.ok(call.covered > 0.005
        ? `${money(call.owed)} taken, ${money(call.covered)} on `
          + `${call.scheme || "the scheme"}. ${call.sale_number} is settled.`
        : `${money(call.owed)} taken. ${call.sale_number} is settled.`);
      // The till's own roll, then the agent, then the browser — decided in
      // `labelRun`, so a receipt taken from a prompt prints exactly as one
      // taken from the till screen does.
      void labelRun.sendReceipt(paid, pharmacy)
        .then((complaint) => { if (complaint) toast.warn(complaint); });
      look();
    } catch (e: any) {
      // The bag is exactly where it was, so say that rather than leaving a
      // cashier wondering whether the money went through.
      toast.error(errorText(
        e, `${call.sale_number} was not settled. It is still waiting to be `
         + "paid for, so it can be tried again."));
      setDialog(true);
    } finally {
      setTaking(false);
    }
  }

  /** Put the bag on the customer's account instead of taking the money.
   *
   *  The same act the awaiting-payment list already offers, reached from the
   *  dialog that is asking the question. Nothing goes in the drawer: the
   *  sale stays unpaid and the debt moves onto the account, where the aged
   *  analysis can see it.
   */
  async function onAccount(accountId: number) {
    const call = live;
    if (!call) return;
    setDialog(false);
    setOwedAPop(false);
    setTaking(true);
    try {
      await api.post(`/api/pos/sales/${call.id}/transfer-to-account`,
                     { account_id: accountId });
      tillCalls.forget(call.id);
      setCalling(null);
      toast.ok(`${money(call.owed)} is on ${call.who || "the customer"}'s `
        + `account. ${call.sale_number} is not paid, and it will show in `
        + "the aged analysis until it is.");
      look();
    } catch (e: any) {
      // The bag has not moved, so say so rather than leaving a cashier
      // wondering whether the debt was recorded twice.
      toast.error(errorText(
        e, `${call.sale_number} was not put on account. It is still waiting `
         + "to be paid for, so it can be tried again."));
      setDialog(true);
    } finally {
      setTaking(false);
    }
  }

  /** Come back to it. Stays at the top of Awaiting payment, marked fresh. */
  function later() {
    if (!live) return;
    tillCalls.putItOff(live.id, live.owed);
    setDialog(false);
    setOwedAPop(false);
    setCalling(null);
    toast.ok(`${live.sale_number} is at the top of Awaiting payment, marked `
      + "fresh. Nothing has been taken.");
  }

  /** Put more on the same receipt.
   *
   *  One customer, one queue, one payment — and on a card, one bank charge
   *  rather than two. The till opens with the bag already on it and the
   *  scanner ready, which is where the goods in their hand have to be rung up
   *  anyway.
   */
  function addMore() {
    if (!live) return;
    const id = live.id;
    setDialog(false);
    setOwedAPop(false);
    setCalling(null);
    // Put off as well, so if they wander off mid-basket the bag is still at
    // the top of the list rather than ringing again in twenty seconds.
    tillCalls.putItOff(id, live.owed);
    navigate(`/pos?add=${id}`);
  }

  if (!answer?.mine || (!answer.post && !atTheTill)) return null;
  const world = currencyWorld(currencyState);

  return (
    <>
      {/* THE BAR, WHICH IS THE PART THAT CANNOT BE MISSED.
          It is here even when the dialog is not, which is the whole point of
          separating them: somebody mid-keystroke still sees that money has
          arrived and what it is worth, and reaches it when they are ready. */}
      {live && !dialog && !taking && (
        <div className="tc-bar" role="status">
          <span className="tc-ring" aria-hidden="true">
            <HandCoins size={16} weight="fill" />
          </span>
          <span className="tc-what">
            <b>{money(live.owed)}</b> to collect
            <span className="tc-which">
              {" · "}{live.rx_number || live.sale_number}{" · "}{live.who}
            </span>
            {live.covered > 0.005 && (
              <span className="tc-which">
                {" · "}{money(live.covered)} on {live.scheme || "the scheme"}
              </span>
            )}
          </span>
          {queue.length > 1 && (
            <span className="tc-more">
              and {queue.length - 1} more waiting
            </span>
          )}
          <button type="button" className="tc-go" onClick={() => setDialog(true)}>
            Take payment <CaretRight size={12} weight="bold" />
          </button>
          <button type="button" className="tc-later" onClick={later}
                  title="Keep it at the top of Awaiting payment and deal with it later">
            <Clock size={13} weight="bold" /> Later
          </button>
          <button type="button" className="tc-close" onClick={() => setCalling(null)}
                  aria-label="Hide this until something else arrives">
            <X size={13} weight="bold" />
          </button>
        </div>
      )}

      {live && dialog && (
        <SettleSale
          sale={live.rx_number ? `${live.sale_number} · ${live.rx_number}`
                               : live.sale_number}
          owed={live.owed}
          // WHAT THE DISPENSER WAS TOLD, so the common case is one press. The
          // patient said card at the dispensary; the machine is ready and the
          // dialog opens on card. Still changeable, because what somebody says
          // in one room and does in another are different things.
          //
          // AND NOTHING WHERE NOBODY SAID. This used to fall back to cash,
          // which meant a dialog that could not tell "the patient said cash"
          // from "the dispensary made no note", and recorded both as cash.
          // The dialog opens blank instead and asks.
          method={live.agreed_payment || ""}
          methodFrom={live.agreed_payment ? "The dispensary noted" : ""}
          patientId={live.patient_id ?? null}
          aidCovers={live.covered}
          {...world}
          // AND THE DEBT IS CLEARED, or the X loses an argument it should
          // win. A second bag arriving while this dialog is open records
          // another pop as owed - rightly, there is more at the counter - and
          // without this line closing the dialog would reopen it a second
          // later. The bar stays up saying what is waiting, which is the
          // honest way to keep asking.
          onCancel={() => { setDialog(false); setOwedAPop(false); }}
          onConfirm={(choice) => take(choice.tenders)}
          /* ONLY WHERE THE SERVER WILL TAKE IT. `transfer-to-account`
             refuses a sale with no customer on it - rightly: a balance
             with nobody attached cannot be collected, and that is exactly
             the unattributed debt the aged analysis keeps reporting. A key
             that fails on press is worse than a key that is not there. */
          onAccount={live.patient_id ? onAccount : undefined}
          extra={[
            { key: "add", label: "Add more goods",
              hint: "Put shop items on this same receipt",
              icon: <Plus size={14} weight="bold" />, run: addMore },
            { key: "later", label: "Deal with it later",
              hint: "Stays at the top of Awaiting payment, marked fresh",
              icon: <Clock size={14} weight="bold" />, run: later },
          ]}
        />
      )}
      {taking && <span className="tc-taking" role="status">Taking the money…</span>}
    </>
  );
}
