/** Taking the bag back, from wherever the dispenser has got to.
 *
 *  WHY THIS IS NOT A FUNCTION ON THE CONSOLE
 *
 *  The dispensing result — the bar with Reverse claim and Not dispensed on it
 *  — lives inside `Dispense.tsx` and dies with the route. A dispenser who
 *  dispensed, walked to the shelf, checked a patient's history and then found
 *  the medical aid had been given a wrong code had nowhere left to press. The
 *  work chip in the corner outlives the route change, so the offer now rides
 *  on that; but a chip cannot open a dialog belonging to a page that has
 *  unmounted. So the dialog lives here, at the root, where it can be opened
 *  from the chip no matter which screen is on.
 *
 *  WHAT IT DECIDES, AND WHAT IT ASKS THE SERVER
 *
 *  Two different acts wear two different words, because they are two different
 *  things and a dispenser knows the difference:
 *
 *    **Reverse**        a claim was raised, so the funder is told to take it
 *                       back, the sale is withdrawn and the stock returns.
 *    **Non-Dispense**   nobody was billed, so there is no claim to reverse;
 *                       the bag is withdrawn and the bill with it.
 *
 *  Which one a bag gets is read off the sale's own claim, by the chip that
 *  offers it. Whether the act may go at all is the SERVER'S answer, not this
 *  module's: the reversal is attempted and the funder's own refusal stands,
 *  and the withdrawal asks `/api/dispensing/for-sale` which line may still be
 *  cancelled and shows the server's sentence where none may. Nothing here
 *  works out whether a bag can come back.
 *
 *  AND IT RETIRES THE CHIP ITSELF. The offer in the corner is an offer to
 *  reverse something; once it is reversed the offer is a lie, so the chip goes
 *  — here, and from every other screen that reverses, through `doing.retire`.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { useAsk } from "./Confirm";
import { useDoing } from "./Doing";
import { useToast } from "./Toast";
import NotDispensed from "./NotDispensed";
import { REVERSAL_REASONS } from "../reversal";

/** One bag, as much of it as taking it back needs to know. */
export interface Bag {
  saleId: number;
  saleNumber: string;
  /** The claim raised on it, where one was. Null is a cash dispensing, and
   *  the act is a withdrawal rather than a reversal. */
  claimId: number | null;
  /** Whose claim it is, for the question. */
  funder: string;
  /** The script, so the console can be given it back to correct and send
   *  again — which is what a reversal is FOR. */
  rxId: number | null;
}

/** The name a chip uses for the bag it is about, so a reversal anywhere can
 *  retire it. One sale, one name, written in one place. */
export function bagName(saleId: number | null | undefined): string {
  return saleId ? `sale:${saleId}` : "";
}

/** Set by the host below, exactly as `Toast` does it: a chip in the work tray
 *  is rendered by a provider that sits ABOVE the confirm dialog, so it cannot
 *  hold the hook that opens one. Silently does nothing before the host mounts,
 *  which is right — there is no chip to press either. */
let open: ((bag: Bag) => void) | null = null;

export function takeItBack(bag: Bag) { open?.(bag); }

export function TakeItBackHost() {
  const ask = useAsk();
  const toast = useToast();
  const doing = useDoing();
  const navigate = useNavigate();
  /** The bag whose withdrawal dialog is open, and the dispensing it is being
   *  asked about. `NotDispensed` withdraws the whole bag whichever line it is
   *  handed, so any line that may still be cancelled will do. */
  const [withdraw, setWithdraw] =
    useState<{ bag: Bag; dispensingId: number } | null>(null);

  useEffect(() => {
    /** Reverse the claim, in the same words and against the same endpoint the
     *  console and the claim's own page use. The reason is required and goes
     *  to the funder: "reversed" with nothing beside it is the state a
     *  pharmacy argues with a funder from six months later. */
    async function reverse(bag: Bag) {
      const answer = await ask({
        title: `Reverse this claim with ${bag.funder || "the scheme"}?`,
        body: `${bag.saleNumber} is withdrawn, the stock goes back, and `
          + "the script returns to the dispensing console to correct and "
          + "send again.",
        field: "Why it is being reversed",
        suggestions: REVERSAL_REASONS,
        placeholder: "Or type the reason",
        required: true,
        maxLength: 200,
        confirmLabel: "Reverse it",
        destructive: true,
      });
      if (!answer.ok) return;
      try {
        const said = await api.post<{ prescription_id: number | null;
                                      sale_number: string; said: string }>(
          `/api/claiming/capture/${bag.claimId}/reverse`,
          { reason: answer.value });
        toast.ok(`${said.sale_number} reversed. ${said.said}`);
        doing.retire(bagName(bag.saleId));
        // BACK TO THE SCRIPT, BECAUSE THAT IS WHAT A REVERSAL IS FOR. The
        // lines are outstanding again and the next thing anybody does with
        // them is correct them and send them again. `?rx=` is the console's
        // own loader and opens a queued script exactly as the worklist does,
        // so this is the same landing the console's own Reverse button gives.
        const rxId = said.prescription_id ?? bag.rxId;
        if (rxId) navigate(`/dispense?rx=${rxId}`);
      } catch (e) {
        toast.error(errorText(e, "That claim could not be reversed."));
      }
    }

    /** No claim, so nothing to reverse: the bag is withdrawn instead. Which
     *  dispensing to hand the dialog is the server's answer, and so is the
     *  reason where none of them may be withdrawn. */
    async function withdrawBag(bag: Bag) {
      try {
        const got = await api.get<{ lines: { dispensing_id: number;
                                             may_cancel: boolean;
                                             why_not?: string }[] }>(
          `/api/dispensing/for-sale/${bag.saleId}`);
        const lines = got.lines || [];
        const line = lines.find((l) => l.may_cancel);
        if (!line) {
          toast.error(lines.find((l) => l.why_not)?.why_not
            || "There is nothing on this sale to take back.");
          return;
        }
        setWithdraw({ bag, dispensingId: line.dispensing_id });
      } catch (e) {
        toast.error(errorText(e, "That bag could not be read."));
      }
    }

    open = (bag: Bag) => {
      void (bag.claimId ? reverse(bag) : withdrawBag(bag));
    };
    return () => { open = null; };
  }, [ask, toast, doing, navigate]);

  if (!withdraw) return null;
  return (
    <NotDispensed
      dispensingId={withdraw.dispensingId}
      onClose={() => setWithdraw(null)}
      onDone={(said) => {
        toast.ok(said || "The bag was withdrawn.");
        doing.retire(bagName(withdraw.bag.saleId));
        setWithdraw(null);
      }} />
  );
}
