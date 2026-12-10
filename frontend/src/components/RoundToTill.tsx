/** What the counter should ask for, when the claim leaves a figure nobody can take.
 *
 *  WHY THIS DIALOG EXISTS
 *
 *  A scheme settles a shortfall to the cent. A fee model steps by price band,
 *  a levy is a percentage of a discounted gross, a reference price is divided
 *  by a pack size — put through each other, three tablets of something come
 *  out at 7.37. There are no coins in circulation here: the smallest thing
 *  anybody is carrying is a note, so the cashier's real choice is to ask for
 *  7.40 and have no change, ask for 7.00 and lose the rest, or argue with
 *  somebody who is unwell.
 *
 *  That choice belongs to the dispensing pharmacist, who is looking at the
 *  whole transaction and at the person in front of them, and not to the
 *  cashier, who is looking at a figure on a screen. So it is asked here, once,
 *  at the moment the shortfall becomes a fact.
 *
 *  ONE KEY IN THE ORDINARY CASE. It opens on the obvious figure with the box
 *  selected, so Enter sends it; the alternatives are one tap each. A dialog in
 *  the middle of a dispensing earns its place by costing a keystroke, not a
 *  decision, and the dispenser who wants the exact figure has a button that
 *  says so.
 *
 *  WHAT IT CANNOT DO, which is what makes it a rounding
 *
 *  Every figure it offers, and every figure it will accept, is within the
 *  pharmacy's own `till.rounding_limit` of the real one — the server decides
 *  that and this asks it rather than working it out again. Beyond that it is
 *  not a rounding but a price change, and it is refused in words. Nothing
 *  here touches the invoice or the claim: the funder is asked for exactly what
 *  it was asked for and the sale is worth exactly what it is worth. See
 *  services/rounding.py.
 */
import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Coins } from "@phosphor-icons/react";
import { api, money } from "../api";
import ModalClose from "./ModalClose";
import InfoHint from "./InfoHint";

interface Offer {
  figure: number;
  move: number;
  way: "up" | "down";
  step: number;
}

interface Asked {
  exact: number;
  /** How far DOWN the figure may go: the pharmacy giving money away. */
  limit: number;
  /** And how far UP, which is a different risk and may be a good deal
   *  wider - asking for more happens in front of the patient. */
  limit_up?: number;
  nearest: number | null;
  already_round: boolean;
  choices: Offer[];
  /** Figures a larger `till.rounding_limit` would allow, and this one does
   *  not. Reported so a step on the list that never appears does not read as
   *  a broken feature - the five-unit step is reachable from 4.10 and not
   *  from 2.30 on a one-unit limit. Never selectable. */
  beyond_limit?: Offer[];
}

interface Props {
  /** The figure the till is owed, before anybody rounds it. */
  exact: number;
  /** What of it is medicines the dispenser kept off the medical aid.
   *
   *  A MIXED SCRIPT'S FIGURE IS NOT A SHORTFALL. Two medicines can go on the
   *  aid and the other two to the till, so the amount at the counter is the
   *  ones that came off the claim PLUS whatever the scheme left on the ones
   *  that stayed. The pharmacist is about to read this number to the patient,
   *  who will ask why it is not the shortfall they expected, and the answer
   *  belongs on the screen rather than in the pharmacist's head.
   *
   *  Zero or absent on every ordinary script, where the whole figure is what
   *  the claim left and the line above says exactly that. */
  offAid?: number;
  /** Whether the funder settled anything, which decides what the REST of the
   *  figure may be called. A claim nobody has answered leaves the whole bill
   *  with the patient; calling that a shortfall names a decision no funder has
   *  made. */
  answered?: boolean;
  /** Who is paying it, for the one line of context the dispenser needs. */
  who?: string;
  /** WHICH OF SEVERAL THIS IS, where it is one of several.
   *
   *  A bag can be rounded while it sits on a till holding two others. The
   *  figure in this dialog is THAT bag's, and the figure the customer is
   *  about to be read is the sum of all of them - so a cashier rounding the
   *  middle row of three needs to be told which row they are in and that the
   *  others are untouched. Without it the dialog looks exactly the same
   *  whether the counter holds one bag or five.
   */
  alongside?: string;
  /** The claim is still WITH THE FUNDER, and so nothing has been promised.
   *
   *  `claims_engine` leaves the whole bill with the patient until a funder
   *  answers, which is the right default and is why the counter is asked for
   *  all of it. But a pharmacy rings the funder, and is told: we are paying
   *  44 of the 54. That decides what the patient hands over, it is known at
   *  the counter with the patient standing there, and there was nowhere to
   *  put it - the only lever was this dialog, which is bounded at the
   *  pharmacy's rounding limit and refuses 44, correctly.
   *
   *  So when the claim is unanswered this dialog offers the other thing as
   *  well: record what the funder said. That is an answer about the CLAIM
   *  and goes to its own endpoint; the till's figure then follows from it,
   *  and this dialog reopens on the shortfall to round THAT if it needs it.
   *  Absent or false on an answered claim, where it would be a control for a
   *  decision the funder has already made. */
  unanswered?: boolean;
  /** Who has not answered, so the dialog can name them. */
  funder?: string;
  /** WHAT THE WHOLE SALE CAME TO, which is not what the till is owed.
   *
   *  The funder's two figures add up to the BILL, and  is only what
   *  is left on it - the two are the same number until somebody records an
   *  answer and different for ever after. Reading the funder's side off
   *   meant that re-opening the dialog on a 54.00 bill that had been
   *  recorded wrongly as 44.00 to the patient offered to put the funder on
   *  34.00: the mistake compounding itself every time it was corrected. */
  billTotal?: number;
  /** Record what the funder said the patient owes. */
  onFunderSaid?: (shortfall: number, note: string) => void;
  /** The figure to ask the till for, or null to ask for the exact one. */
  onDone: (to: number | null) => void;
  /** Backed out of the dispensing altogether. */
  onCancel: () => void;
}

/** Two decimals, as money, with nothing clever about it. */
const to2 = (n: number) => Math.round(n * 100) / 100;

export default function RoundToTill({ exact, who = "", alongside = "",
                                      offAid = 0,
                                      answered = true, unanswered = false,
                                      funder = "", billTotal, onFunderSaid,
                                      onDone, onCancel }: Props) {
  /** What the funder was said to have left with the patient.
   *
   *  TWO FIELDS THAT MIRROR EACH OTHER, because one was got the wrong way
   *  round on the first day:
   *
   *      "i was supposed to click that the medical aid owes 44 and the
   *       patient pays 10, but i did the opposite"
   *
   *  A single box labelled "the patient owes" is read at a counter as "the
   *  figure off the telephone call", and the figure off the telephone call
   *  is whichever one the funder happened to say. So both are on the screen,
   *  either can be typed, and the other moves as you type - the two always
   *  add to the bill, so a swap is visible before it is sent rather than
   *  discovered afterwards.
   */
  const [heard, setHeard] = useState("");
  const [note, setNote] = useState("");
  const canRecord = unanswered && !!onFunderSaid;
  const heardNum = Number(heard);
  const heardOk = Number.isFinite(heardNum) && heardNum >= 0
    && heardNum <= to2(billTotal ?? exact) + 0.005;
  /** The other side of the same fact, as it is being typed. */
  const whole = to2(billTotal ?? exact);
  /** Two figures a person has typed into the funder panel and not yet sent.
   *  See the comment on the dialog's actions: the button underneath them
   *  used to discard them. */
  const unsent = canRecord && !!heard.trim() && heardOk;
  const schemeSide = heardOk && heard.trim()
    ? to2(whole - heardNum) : null;

  /** Typing into the funder's side instead, which sets the patient's. */
  function schemeTyped(value: string) {
    if (!value.trim()) { setHeard(""); return; }
    const n = Number(value);
    if (!Number.isFinite(n)) return;
    setHeard(to2(Math.max(0, to2(billTotal ?? exact) - n)).toFixed(2));
  }
  /** Whether this figure is two things rather than one. */
  const mixed = offAid > 0.005 && exact - offAid > 0.005;
  const [asked, setAsked] = useState<Asked | null>(null);
  const [typed, setTyped] = useState("");
  const [said, setSaid] = useState("");
  const box = useRef<HTMLInputElement>(null);

  // THE FIGURES COME FROM THE SERVER, from the one rule the settlement also
  // reads. Working them out here would be a second arrangement of the same
  // arithmetic, and the day the two disagreed this dialog would offer a figure
  // the till would then refuse.
  useEffect(() => {
    let live = true;
    api.get<Asked>(`/api/pos/rounding?amount=${encodeURIComponent(to2(exact))}`)
      .then((d) => {
        if (!live) return;
        setAsked(d);
        setTyped((d.nearest ?? to2(exact)).toFixed(2));
      })
      // A dialog that cannot reach the server must not hold up a dispensing.
      // The exact figure is a correct bill, so that is what happens.
      .catch(() => { if (live) onDone(null); });
    return () => { live = false; };
  }, [exact]);

  // Selected, not merely focused: the whole point is that the dispenser either
  // presses Enter or types over it.
  useEffect(() => {
    if (!asked) return;
    const input = box.current;
    if (!input) return;
    input.focus();
    input.select();
  }, [asked]);

  const cap = asked?.limit ?? 0;
  const capUp = Math.max(cap, asked?.limit_up ?? cap);
  // AN EMPTY BOX IS NOT A ZERO, IT IS THE FIGURE UNTOUCHED.
  //
  // Number("") is 0, so clearing the field asked to send nothing to the
  // till - 44.00 below what the claim left, outside any rounding limit, so
  // the button died. And the line that explains a refusal needs text in the
  // field to have something to name, so it stayed silent too: a dead button
  // and no reason, from the most ordinary thing a person can do to a box.
  // Reported from the counter: "when i put nothing in that filde the send
  // to till button is mute, how the f. is this thing working?"
  //
  // Blank means the counter is asked for exactly what is owed, which is
  // also what the dialog opens on and what the other button does.
  const chosen = typed.trim() === "" ? to2(exact) : Number(typed);
  /** The bound that applies is the one for the direction being moved. */
  const bound = (figure: number) =>
    to2(figure) > to2(exact) ? capUp : cap;
  const valid = Number.isFinite(chosen) && chosen >= 0
    && Math.abs(to2(chosen) - to2(exact)) <= bound(chosen) + 0.005;
  const moved = to2((Number.isFinite(chosen) ? chosen : exact) - exact);

  function send(figure: number | null) {
    if (figure !== null
        && Math.abs(to2(figure) - to2(exact)) > bound(figure) + 0.005) {
      const up = to2(figure) > to2(exact);
      setSaid(`${money(figure)} is ${money(Math.abs(to2(figure) - to2(exact)))} `
              + `${up ? "above" : "below"} the ${money(exact)} this claim `
              + `left, and this pharmacy rounds ${up ? "up" : "down"} by at `
              + `most ${money(bound(figure))}. Anything further is a price `
              + `change rather than a rounding.`);
      return;
    }
    onDone(figure === null || Math.abs(to2(figure) - to2(exact)) < 0.005
      ? null : to2(figure));
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label="What the till should ask for"
         onClick={(e) => { if (e.target === e.currentTarget) onCancel(); }}>
      <form className="modal modal-narrow rtt"
            onSubmit={(e) => { e.preventDefault(); if (valid) send(chosen); }}>
        <ModalClose onClose={onCancel} />
        <h2><Coins size={18} /> What the till asks for</h2>

        {/* THE FIGURE THAT CAME OUT, FIRST. The dispenser is deciding how far
            to move it, and they cannot do that without seeing it. */}
        <p className="rtt-exact">
          {/* WHAT THIS FIGURE IS, NAMED FOR WHAT IT IS. "The claim leaves" is
              true of an ordinary script and wrong of a mixed one, where part
              of the amount was never on the claim at all - and a dispenser
              reading a wrong label out loud is how a patient is told the
              wrong thing about their own medical aid. */}
          <span className="muted small">
            {mixed ? "The till is owed" : "The claim leaves"}
          </span>
          <b>{money(exact)}</b>
          {who && <span className="muted small">for {who}</span>}
        </p>
        {/* ONE OF SEVERAL, where it is. See `alongside`. */}
        {alongside && <p className="rtt-also muted small">{alongside}</p>}

        {/* THE TWO PARTS, because the next question at the counter is always
            which is which. */}
        {mixed && (
          <ul className="rtt-made-of">
            <li>
              <span>Not on the aid</span>
              <b>{money(offAid)}</b>
            </li>
            <li>
              <span>{answered ? "Shortfall on the claim"
                              : "Still with the claim, unanswered"}</span>
              <b>{money(to2(exact - offAid))}</b>
            </li>
          </ul>
        )}

        {/* WHAT THE FUNDER SAID, WHICH IS A DIFFERENT QUESTION FROM ROUNDING.
            Above the rounding field deliberately: on an unanswered claim it
            is the question that actually applies, and rounding 54.00 is
            rounding a figure the patient was never going to pay. */}
        {canRecord && (
          <div className="rtt-heard">
            {/* THE STANDING EXPLANATION GOES BEHIND THE ICON. What is left
                is the fact a cashier needs every time - this claim has not
                been answered - and the paragraph about what recording it
                means is read once. See components/InfoHint. */}
            <p className="rtt-heard-head" data-said>
              <b>{funder || "The funder"} has not answered this claim</b>
              <InfoHint label="What recording their answer does">
                Until they answer, the whole {money(whole)} is the patient's
                and the counter asks for all of it. Put in what you were
                told and the till asks for that instead. It is recorded
                against the claim as something a person was told, and the
                claim stays with the funder until they pay — so when the
                advice comes in it is matched against this.
              </InfoHint>
            </p>
            {/* BOTH SIDES, EITHER ONE TYPED. They always add to the bill, so
                whichever figure came off the telephone can go in the box it
                belongs in and the other is filled in - which is the whole
                defence against putting them the wrong way round. */}
            <div className="rtt-sides">
              <label className="rtt-field" htmlFor="rtt-heard-scheme">
                <span>{funder || "The funder"} pays</span>
                <input id="rtt-heard-scheme" type="number" step="0.01" min="0"
                       max={whole} inputMode="decimal"
                       value={schemeSide === null ? "" : schemeSide.toFixed(2)}
                       placeholder="0.00"
                       onChange={(e) => schemeTyped(e.target.value)} />
              </label>
              <label className="rtt-field" htmlFor="rtt-heard">
                <span>The patient owes</span>
                <input id="rtt-heard" type="number" step="0.01" min="0"
                       max={whole} inputMode="decimal" value={heard}
                       placeholder="0.00"
                       onChange={(e) => setHeard(e.target.value)} />
              </label>
            </div>
            {/* SAID BACK IN A SENTENCE BEFORE IT IS SENT. Two boxes of
                figures can still be filled in the wrong order; a sentence
                naming who pays what is read, not scanned. */}
            {heardOk && !!heard.trim() && (
              <p className="muted small" data-said>
                So {funder || "the funder"} pays{" "}
                <b>{money(schemeSide ?? 0)}</b> and the counter asks the
                patient for <b>{money(heardNum)}</b> of the {money(whole)}.
              </p>
            )}
            <label className="rtt-field" htmlFor="rtt-heard-note">
              <span>Who told you</span>
              <input id="rtt-heard-note" value={note} maxLength={120}
                     placeholder="A name, a reference, or how you were told"
                     onChange={(e) => setNote(e.target.value)} />
            </label>
            <button type="button" className="btn secondary"
                    disabled={!heard.trim() || !heardOk}
                    onClick={() => onFunderSaid?.(to2(heardNum), note.trim())}>
              Record what {funder || "they"} said
            </button>
            {!!heard.trim() && !heardOk && (
              <p className="muted small" data-said>
                That is more than the {money(whole)} this sale came to. A
                funder cannot leave the patient owing more than the bill.
              </p>
            )}
          </div>
        )}

        <label className="rtt-field" htmlFor="rtt-figure">
          <span>Ask the counter for</span>
          <input id="rtt-figure" ref={box} type="number" step="0.01" min="0"
                 inputMode="decimal" value={typed}
                 onChange={(e) => { setTyped(e.target.value); setSaid(""); }} />
        </label>

        {/* The obvious answers, one tap each. Nearest first, which is the
            order somebody reaches for them in. */}
        {!!asked?.choices.length && (
          <div className="rtt-offers">
            {asked.choices.slice(0, 4).map((o) => (
              <button type="button" key={o.figure}
                      className={`btn ghost sm${to2(chosen) === o.figure ? " is-on" : ""}`}
                      onClick={() => { setTyped(o.figure.toFixed(2)); setSaid(""); }}>
                {o.way === "up"
                  ? <ArrowUp size={12} weight="bold" />
                  : <ArrowDown size={12} weight="bold" />}
                {money(o.figure)}
              </button>
            ))}
          </div>
        )}

        {/* WHICH WAY, AND BY HOW MUCH, IN WORDS. A dispenser rounding down is
            giving money away and is entitled to be told so plainly, in the
            one second before they press Enter. */}
        <p className="muted small rtt-move" data-said>
          {!moved
            ? `Exactly ${money(exact)}.`
            : moved > 0
              ? `${money(moved)} more. The patient pays it.`
              : `${money(Math.abs(moved))} less, carried by the pharmacy and `
                + `recorded against your name.`}
        </p>

        {/* WHAT THE LIMIT IS THE ONLY THING STOPPING, said rather than
            silently dropped. A pharmacy that put the five on the list and
            never saw it offered would reasonably conclude it did not work;
            what is actually true is that this figure is further from the
            bill than this pharmacy allows, and that is a setting with a
            screen. It names the figure and it is not a button. */}
        {!!asked?.beyond_limit?.length && cap > 0 && (
          <p className="muted small" data-said>
            {money(asked.beyond_limit[0].figure)} is past this pharmacy&rsquo;s{" "}
            {asked.beyond_limit[0].way === "up" ? money(capUp) : money(cap)}{" "}
            {asked.beyond_limit[0].way} limit, so it is not offered.
          </p>
        )}

        {/* WHY THE BUTTON IS DEAD, SAID WITHOUT PRESSING IT.
            The refusal below is written by `send`, and `send` can only run
            when the figure is already allowed - so a figure outside the
            bound disabled the button and explained nothing. Reported from
            the counter: "when i try to round and put the amout to go to the
            till as 10, the button at the bottom mutes and i cant execute".
            A control that refuses in silence is a control that is broken as
            far as anybody using it can tell. */}
        {!said && !!typed.trim() && !valid && Number.isFinite(chosen)
         && chosen >= 0 && (
          <p className="alert warn" data-said>
            {money(chosen)} is {money(Math.abs(to2(chosen) - to2(exact)))}{" "}
            {to2(chosen) > to2(exact) ? "above" : "below"} the {money(exact)}{" "}
            owed, past the {money(bound(chosen))}{" "}
            {to2(chosen) > to2(exact) ? "up" : "down"} limit.
            {canRecord && to2(chosen) < to2(exact) && (
              <>
                {" "}
                <b>If the funder told you this, use the boxes above</b> —
                that is an answer about the claim, and it is not bounded.
              </>
            )}
          </p>
        )}

        {said && <p className="alert error">{said}</p>}

        {cap <= 0 && capUp <= 0 && (
          <p className="alert warn">
            This pharmacy does not round, so the counter asks for the exact
            figure. The settings screen can allow one.
          </p>
        )}

        {/* FIGURES TYPED AND NOT YET SENT ARE NOT THROWN AWAY BY THE
            BUTTON THAT LOOKS LIKE CONFIRM.

            Asked at the counter, holding 44 and 10 in the two boxes: "what
            should i put in the Ask the Counter for field". The honest
            answer was nothing - but the big dark button underneath read
            "Send $44.00 to the till", because 44 was still what the claim
            left, and pressing it would have discarded both figures and
            asked the patient for the whole bill. It is the button a person
            presses to mean "yes, that", and it meant the opposite.

            So while there are unsent figures it IS that button: it records
            them. The dialog then reloads on the new amount and the same
            button goes back to being the rounding. Nothing is disabled and
            nothing is taken away - the press just means what it looked
            like it meant. */}
        <div className="modal-actions">
          <button type="button" className="btn secondary"
                  onClick={() => send(null)}>
            {unsent ? "Leave the claim alone" : "Ask for the exact figure"}
          </button>
          {unsent ? (
            /* NO FUNDER NAME IN THIS ONE. The panel's own button names
               them, which is where a person reads it back; down here the
               name is somebody else's data in a fixed-width bar - "Fmh Usd
               Manual" already pushed the pair off the edge of the dialog,
               and a longer scheme would push any width off. */
            <button type="button" className="btn primary"
                    onClick={() => onFunderSaid?.(to2(heardNum), note.trim())}>
              Record what you were told
            </button>
          ) : (
            <button type="submit" className="btn primary" disabled={!valid}>
              Send {money(Number.isFinite(chosen) ? chosen : exact)} to the till
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
