/** Opening a drawer: one form, wherever somebody needs one open.
 *
 *  WHY THIS IS A COMPONENT AND NOT A SCREEN
 *
 *  It was a screen, and the till sent people to it. A cashier scanning a $6
 *  teether with a customer at the counter was refused at the payment and told
 *  to go to Cash Office, type a till number, a drawer number and a float, and
 *  come back. That is three questions and a journey at the one moment nobody
 *  has either to spare, and it is the moment a new branch meets the idea of a
 *  "shift" for the first time — nobody has mentioned it to them, because until
 *  the first sale there was nothing to mention it on.
 *
 *  So the form goes to where the person is standing. Cash Office keeps it,
 *  because opening a drawer at the start of a run is a real thing to do
 *  deliberately; the till gets the same form in a dialog, and the basket is
 *  still there afterwards.
 *
 *  WHY IT STILL ASKS A PERSON
 *
 *  The obvious way to end the complaint is to open a drawer automatically on
 *  the first sale. It would work, and it would quietly assert that the drawer
 *  started empty — on every till in the shop, every morning. Then every count
 *  is wrong in the same direction, the real shortage is the same shape as the
 *  rest, and the one control that stands between a pharmacy and an invisible
 *  hand in the till has been replaced by a formality. A drawer is opened by
 *  somebody, and that somebody is on the record. What this does is reduce that
 *  to a single button where it used to be a journey.
 */
import { FormEvent, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { readStored, writeStored } from "../storage";
import { useToast } from "./Toast";
import type { Shift } from "../types";
import { HintedHeading } from "./InfoHint";

/** THE TILL REMEMBERS WHICH TILL IT IS.
 *
 *  The till number was typed afresh every morning, and the run number is
 *  allocated per till — so `1`, `01` and `Till 1` start three separate run
 *  sequences on one physical counter, and a cash-up quoting run 12 can mean
 *  any of three runs. It is a property of the machine, so it is kept on the
 *  machine: this is a browser or a desktop till sitting on one counter, and
 *  the thing it is least likely to be wrong about is which counter that is.
 *
 *  Offered, never imposed: it fills the box and the cashier can change it,
 *  and whatever they settle on is what is remembered next time.
 */
const TILL_KEY = "till_no";
const DRAW_KEY = "draw_no";

export default function OpenDrawer(
  { onOpened, compact }: {
    /** Handed the shift that was opened, so the caller can carry on. */
    onOpened?: (shift: Shift) => void | Promise<void>;
    /** Inside a dialog at the till, where the heading is already overhead. */
    compact?: boolean;
  },
) {
  const toast = useToast();
  const [till, setTill] = useState("");
  const [draw, setDraw] = useState("");
  /* NEITHER ANSWER IS THE DEFAULT, and that is the whole point of the control.
     This field used to arrive pre-filled with 500 — a figure nobody counted,
     on a form most people submit without reading, at a branch whose drawer may
     hold forty. Tonight's count is then measured against it and reports a $460
     shortage that looks exactly like a theft. A float is either counted or it
     is not; both are true answers and the system is entitled to neither until
     somebody says which. */
  const [counted, setCounted] = useState<"" | "yes" | "no">("");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setTill(readStored(TILL_KEY) ?? "");
    setDraw(readStored(DRAW_KEY) ?? "");
  }, []);

  const ready = counted === "no"
    || (counted === "yes" && amount.trim() !== "" && Number.isFinite(Number(amount)));

  async function open(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    try {
      const shift = await api.post<Shift>("/api/shifts/open", {
        // null, not 0: "nobody counted it" and "it was empty" are different
        // facts and the drawer's whole history turns on which one this is.
        opening_float: counted === "yes" ? Number(amount) : null,
        till_no: till.trim(),
        draw_no: draw.trim(),
      });
      writeStored(TILL_KEY, till.trim() || null);
      writeStored(DRAW_KEY, draw.trim() || null);
      toast.ok(counted === "yes"
        ? "Drawer open. Every sale you take is now on this run."
        : "Drawer open, float not counted. Tonight's count will say it could "
          + "not be checked.");
      await onOpened?.(shift);
    } catch (err: any) {
      toast.error(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={open} className="open-drawer">
      {/* THE REASON, BEHIND THE ICON, AND THE HEADING SAID OUT LOUD.
          This panel had no heading at all — it opened with its own
          justification, which is the one sentence somebody reads once and
          then scrolls past every morning for a year. */}
      {!compact && (
        <HintedHeading hint="A drawer has to be open before money can be taken, so that what you take belongs to your count and not to somebody else's.">
          Open a drawer
        </HintedHeading>
      )}

      <fieldset className="field od-float">
        <legend>What was in the drawer when you started</legend>
        <label className="od-choice">
          <input type="radio" name="float-counted" checked={counted === "yes"}
                 onChange={() => setCounted("yes")} />
          <span>I counted it</span>
        </label>
        {counted === "yes" && (
          <input type="number" step="0.01" autoFocus className="od-amount"
                 value={amount} onChange={(e) => setAmount(e.target.value)}
                 placeholder="0.00" aria-label="Opening float" />
        )}
        <label className="od-choice">
          <input type="radio" name="float-counted" checked={counted === "no"}
                 onChange={() => setCounted("no")} />
          <span>I have not counted it</span>
        </label>
        {counted === "no" && (
          /* Said here rather than discovered at eight in the evening. The
             drawer still opens; what changes is that the count tonight reports
             what it can and admits what it cannot, instead of printing a
             variance measured against nothing. */
          <p data-said className="muted small od-note">
            The drawer opens either way. Tonight's cash-up will report what you
            counted and say the variance could not be checked, because there is
            nothing recorded to check it against.
          </p>
        )}
      </fieldset>

      <div className="od-where">
        <div className="field">
          <label>Till</label>
          <input value={till} onChange={(e) => setTill(e.target.value)}
                 placeholder="e.g. 1" />
        </div>
        <div className="field">
          <label>Drawer <span className="muted">(optional)</span></label>
          <input value={draw} onChange={(e) => setDraw(e.target.value)} />
        </div>
      </div>

      <button disabled={busy || !ready}>
        {busy ? "Opening…" : "Open the drawer"}
      </button>
      {!ready && (
        <p className="muted small od-note">
          Say whether you have counted the float. Nothing is assumed, because a
          figure nobody counted is what tonight would be judged against.
        </p>
      )}
    </form>
  );
}
