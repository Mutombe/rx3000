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

interface Offer {
  figure: number;
  move: number;
  way: "up" | "down";
  step: number;
}

interface Asked {
  exact: number;
  limit: number;
  nearest: number | null;
  already_round: boolean;
  choices: Offer[];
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
  /** The figure to ask the till for, or null to ask for the exact one. */
  onDone: (to: number | null) => void;
  /** Backed out of the dispensing altogether. */
  onCancel: () => void;
}

/** Two decimals, as money, with nothing clever about it. */
const to2 = (n: number) => Math.round(n * 100) / 100;

export default function RoundToTill({ exact, who = "", offAid = 0,
                                      answered = true,
                                      onDone, onCancel }: Props) {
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
  const chosen = Number(typed);
  const valid = Number.isFinite(chosen) && chosen >= 0
    && Math.abs(to2(chosen) - to2(exact)) <= cap + 0.005;
  const moved = to2((Number.isFinite(chosen) ? chosen : exact) - exact);

  function send(figure: number | null) {
    if (figure !== null && Math.abs(to2(figure) - to2(exact)) > cap + 0.005) {
      setSaid(`${money(figure)} is ${money(Math.abs(to2(figure) - to2(exact)))} `
              + `away from the ${money(exact)} this claim left, and this `
              + `pharmacy rounds by at most ${money(cap)}. Anything further is `
              + `a price change rather than a rounding.`);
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
            ? `The counter will ask for the exact ${money(exact)}.`
            : moved > 0
              ? `${money(moved)} more than the claim left. The patient pays it.`
              : `${money(Math.abs(moved))} less than the claim left. The `
                + `pharmacy carries it, and it is recorded against your name.`}
        </p>

        {said && <p className="alert error">{said}</p>}

        {cap <= 0 && (
          <p className="alert warn">
            This pharmacy does not round what goes to the till, so the counter
            will ask for the exact figure. Somebody with the settings screen
            can allow a rounding.
          </p>
        )}

        <div className="modal-actions">
          <button type="button" className="btn secondary"
                  onClick={() => send(null)}>
            Ask for the exact figure
          </button>
          <button type="submit" className="btn primary" disabled={!valid}>
            Send {money(Number.isFinite(chosen) ? chosen : exact)} to the till
          </button>
        </div>
      </form>
    </div>
  );
}
