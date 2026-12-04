/** Reconcile a committed cash-up again, when the SYSTEM was wrong.
 *
 *  WHY THERE IS NO BOX FOR A FIGURE ON THIS DIALOG.
 *
 *  Counting a drawer twice, once the variance is known, is the one thing a
 *  blind count exists to prevent, and the till refuses a second count for
 *  exactly that reason. Its refusal has always said "ask a manager to record
 *  a correction instead" — and there was nowhere in the product to do it, so
 *  a drawer reconciled against wrong system figures simply stayed wrong.
 *
 *  The case this is for is not a counter who miscounted. It is Isheanesu's
 *  run on 28 November: a 665.00 ZWG swipe recorded as a USD swipe of 19.00,
 *  so the sheet asked her for nineteen dollars nobody had taken in dollars.
 *  Nothing she counted was wrong. The thing she was counted against was.
 *
 *  So this dialog asks for a reason and nothing else. The counted side is
 *  read back out of the committed reconciliation exactly as it was typed,
 *  and only the system side is worked out again — the server has no way to
 *  accept a figure here, which is what keeps this from quietly becoming an
 *  unlimited recount. See `qa/a-corrected-cashup-is-not-a-second-count.py`.
 *
 *  AND THE ORDER MATTERS, which is why the dialog says it. Correcting the
 *  sale comes first; this reads the corrected figures. Run it before the
 *  sale is put right and it will faithfully reproduce the same wrong sheet.
 */
import { useState } from "react";
import { ArrowsClockwise } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import { useToast } from "./Toast";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";

/** What actually happens, in the words it happens in. Pressing one fills the
 *  box rather than replacing it, so the sentence can be finished. */
const USUALLY = [
  "A swipe was charged in ZiG and rung up in USD",
  "The sale was corrected onto the right instrument",
  "A payment was recorded against the wrong wallet",
];

export default function CorrectCashUp({
  shiftId, run, onDone, onCancel,
}: {
  shiftId: number;
  /** The run number, so the person can see they are correcting the right
   *  drawer. A shift id means nothing to anybody in a cash office. */
  run?: number | string;
  onDone: () => void;
  onCancel: () => void;
}) {
  const toast = useToast();
  const [why, setWhy] = useState("");
  const [saving, setSaving] = useState(false);
  const ready = why.trim().length >= 8 && !saving;

  async function save() {
    if (!ready) return;
    setSaving(true);
    try {
      const done = await api.post<{ variance: number; cash_variance: number }>(
        `/api/shifts/${shiftId}/cashup/correct`, { why: why.trim() });
      /* THE NEW VARIANCE, SAID OUT LOUD. The whole reason somebody opened
         this is a figure they are being asked to explain, so the answer is
         the figure — not "saved". */
      toast.ok(
        `Run ${run ?? shiftId} reconciled again: the run is out by `
        + `${money(done.variance)}, the drawer by ${money(done.cash_variance)}.`);
      onDone();
    } catch (wrong: any) {
      // The server's own sentence, which names what it refused and why.
      toast.error(errorText(wrong) || "The correction was refused.");
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onCancel} />
        <h2>Reconcile run {run ?? shiftId} again</h2>

        <p className="muted small">
          For a drawer that was counted against figures the system has since
          had corrected — a swipe charged in ZiG and rung up in USD, a payment
          moved onto the right instrument. <b>Nothing is counted again.</b>{" "}
          What was counted is kept exactly as it was typed; only what it was
          compared against is worked out afresh.
        </p>

        <p className="alert">
          Correct the sale first. This reads the sale as it stands now, so
          run it before the payment has been put right and it will reproduce
          the same sheet.
        </p>

        <label className="field">
          <span>What was corrected</span>
          <input value={why} onChange={(e) => setWhy(e.target.value)}
                 placeholder="A swipe was charged in ZiG and rung up in USD" />
        </label>
        <div className="chip-row">
          {USUALLY.map((said) => (
            <button key={said} type="button" className="btn ghost small"
                    onClick={() => setWhy(said)}>
              {said}
            </button>
          ))}
        </div>

        <p className="muted small">
          The sheet keeps what it said before, with this reason and your name
          against the change, and prints both.
        </p>

        <div className="modal-actions">
          <button className="btn secondary" onClick={onCancel}>
            Leave it as it is
          </button>
          {/* BusyButton owns the pending state — it pulses and refuses a
              second press by itself, so there is nothing here to remember. */}
          <BusyButton className="btn" disabled={!ready}
                      icon={ArrowsClockwise} onClick={save}>
            Reconcile again
          </BusyButton>
        </div>
        {!ready && !saving && (
          /* WHY THE BUTTON IS OFF, rather than a button that refuses after
             it is pressed. */
          <p className="muted small">
            Say what was corrected, in a few words — it is the only thing
            that tells the next person reading this sheet apart from a
            recount.
          </p>
        )}
      </div>
    </div>
  );
}
