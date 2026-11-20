/** Confirm how a waiting sale is actually being settled.
 *
 *  The awaiting-payment list had three buttons, Cash, Card, Mobile, that
 *  settled the invoice the moment they were pressed. Fast, and unreconcilable:
 *  "cash" does not say USD or ZiG, "mobile" does not say EcoCash or Omari, and
 *  a drawer counted at five o'clock cannot be matched to a day of sales that
 *  each recorded one word.
 *
 *  So this is one step, not a form. It opens with the method already chosen and
 *  the amount already filled to what is owed, which means the common case is
 *  still a single press — the question is only asked where the answer cannot be
 *  guessed: which currency, which wallet, which bank.
 *
 *  It reuses the same tender rows as the till and the dispensary rather than
 *  asking a fourth, shallower version of the same question. Change is worked
 *  out and shown, because handing back the wrong change is the error a till
 *  makes most often.
 */
import { ReactNode, useMemo, useState } from "react";
import { money } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import Tenders, { TenderLine, blankLine, inBase } from "./Tenders";
import { HandArrowDown, X } from "@phosphor-icons/react";

export interface SettleChoice {
  tenders: { method: string; currency_code: string; amount: number; reference: string }[];
  /** What was taken, in base currency. */
  taken: number;
  change: number;
}

const TITLE: Record<string, string> = {
  cash: "Take cash",
  card: "Take a card payment",
  mobile_money: "Take a mobile payment",
};

/** Something else to do with this sale, offered beside taking the money.
 *
 *  WHY THE DIALOG TAKES THESE RATHER THAN OWNING THEM
 *
 *  When the counter is CALLED about a bag rather than a cashier going to look
 *  for it, taking the money is not the only honest answer. The customer is
 *  holding a toothbrush, which belongs on this same receipt; or the cashier is
 *  halfway through something else and will come back to it. Both are decisions
 *  about the sale, so they belong on the dialog that is asking about the sale
 *  — and neither is this dialog's business to carry out, because what "come
 *  back to it" means is a fact about the counter, not about the money.
 *
 *  Absent when the dialog is opened from the till's own list, where the row is
 *  still on screen behind it and both answers are already a click away.
 */
export interface SettleExtra {
  key: string;
  label: string;
  hint?: string;
  icon?: ReactNode;
  run: () => void;
}

export default function SettleSale({
  sale, owed, method, patientId, currencies, base, rates, aidCovers = 0,
  extra = [], onCancel, onConfirm, onPart,
}: {
  /** The invoice number, so the person can see they are settling the right one. */
  sale: string;
  owed: number;
  /** Which button was pressed. Pre-selected, still changeable. */
  method: string;
  patientId?: number | null;
  currencies: string[];
  base: string;
  rates: Record<string, number>;
  aidCovers?: number;
  /** Other answers to "what about this sale", where there are any. */
  extra?: SettleExtra[];
  onCancel: () => void;
  onConfirm: (choice: SettleChoice) => Promise<void>;
  /** TAKING SOME OF IT, ON THE DIALOG THAT IS ALREADY ASKING ABOUT THE MONEY.
   *
   *  This used to refuse. Anything short of the full figure disabled the
   *  button and the dialog said "Use Part" - a button on the row BEHIND this
   *  one, which meant closing the dialog, finding the row again, and typing
   *  the same amount into a second dialog that asks the same questions with a
   *  different layout.
   *
   *  A customer who has forty of the sixty is not a different kind of
   *  payment. It is this payment, for less, and the person at the counter
   *  finds that out while the amount is being typed - which is here. */
  onPart?: (choice: SettleChoice) => Promise<void>;
}) {
  // Pre-filled to what is owed, in the base currency, with the method already
  // chosen. Everything the cashier would have typed to reach the old
  // behaviour, so pressing Confirm is the same one press it used to be.
  const [lines, setLines] = useState<TenderLine[]>([
    { ...blankLine(base), method, amount: owed ? owed.toFixed(2) : "" },
  ]);

  const taken = useMemo(
    () => Math.round(lines.reduce((n, l) => n + inBase(l, rates, base), 0) * 100) / 100,
    [lines, rates, base]);
  const change = Math.round((taken - owed) * 100) / 100;
  const short = Math.round((owed - taken) * 100) / 100;

  // The same rule the rest of the product uses: a line nobody can match to a
  // statement is a line somebody has to chase.
  const incomplete = lines.find((l) =>
    Number(l.amount) > 0 && (
      (l.method === "mobile_money" && !l.wallet) ||
      // NOT THE CARD SCHEME ANY MORE. Naming the bank is what makes a
      // card line matchable against a statement, and it is still asked
      // for on the till panel - but asked is not the same as REQUIRED.
      // Blocking Confirm on it stopped a counter settling a card payment
      // that had already gone through the machine, which is a worse
      // record than one with no bank on it: the money is taken either
      // way, and the only question is whether the sale says so.
      (l.currency_code !== base && !rates[l.currency_code])
    ));

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onCancel} />
        <h2>{TITLE[method] ?? "Take payment"}</h2>
        <p className="muted">
          <span className="mono">{sale}</span> · <b>{money(owed)}</b> to collect
          {aidCovers > 0.005 && (
            <> · {money(aidCovers)} is on the scheme</>
          )}
        </p>

        {/* NO SCHEME PANEL HERE, AND THAT IS THE POINT.
            This drew the member's scheme, their membership number, how far
            behind on payment they were and across how many claims - at a till,
            in front of whoever is next in the queue, on a screen angled at the
            shop. None of it is the till's business and none of it can be acted
            on here: a claim is not a tender this screen accepts, so the
            scheme's standing changes nothing about the money being collected.
            What a cashier needs is the line above - the invoice, what to
            collect, and what the scheme already took. Credit control has its
            own banner on the till, built from what the customer owes this
            pharmacy, which is a fact about the account and not about their
            health. */}
        <Tenders
          lines={lines}
          onChange={setLines}
          owed={owed}
          currencies={currencies}
          base={base}
          rates={rates}
          allowAid={false}
          aidCovers={aidCovers}
        />

        {incomplete && (
          <div className="alert warn">
            {incomplete.method === "mobile_money"
              ? "Say which wallet it came from. A drawer that says only “mobile money” cannot be matched to EcoCash, Omari or InnBucks at cash-up."
              : `There is no exchange rate on file for ${incomplete.currency_code}, so this cannot be converted.`}
          </div>
        )}

        {/* Change, worked out and stated. Handing back the wrong change is the
            error a till makes most often, and it is the one a screen can
            simply prevent. */}
        {change > 0.005 && (
          <div className="alert ok">
            Give <b>{money(change)}</b> change.
          </div>
        )}
        {short > 0.005 && taken > 0.005 && (
          <div className="alert warn">
            {onPart ? (
              <>
                <b>{money(short)}</b> of this stays owing. The sale stays open
                and the balance is on the account until it is paid.
              </>
            ) : (
              <>That is <b>{money(short)}</b> short of what is owed.</>
            )}
          </div>
        )}

        {/* THE OTHER TWO ANSWERS, above the money and not beside it.
            Putting them in the action row would put "deal with it later" next
            to "take four dollars", one keystroke apart, on a dialog that opens
            by itself while somebody is doing something else. They are their
            own row, named in full, with what each one does written next to
            it. */}
        {extra.length > 0 && (
          <div className="settle-else">
            {extra.map((item) => (
              <button key={item.key} type="button" className="settle-else-one"
                      onClick={item.run}>
                {item.icon}
                <span className="settle-else-name">{item.label}</span>
                {item.hint && <span className="settle-else-hint">{item.hint}</span>}
              </button>
            ))}
          </div>
        )}

        <div className="modal-actions">
          <BusyButton
            className="btn primary"
            disabled={taken <= 0.005 || (short > 0.005 && !onPart) || !!incomplete}
            busyLabel="Taking…"
            onClick={() => (short > 0.005 && onPart ? onPart : onConfirm)({
              taken,
              change: Math.max(0, change),
              tenders: lines
                .filter((l) => Number(l.amount) > 0)
                .map((l) => ({
                  method: l.method,
                  currency_code: l.currency_code || base,
                  amount: Number(l.amount),
                  reference: [l.wallet, l.phone, l.scheme,
                              l.last4 && `••${l.last4}`, l.auth]
                    .filter(Boolean).join(" "),
                })),
            })}
          ><HandArrowDown size={14} weight="bold" /> 
            {/* THE BUTTON SAYS WHAT PRESSING IT DOES, and a short payment is
                a different thing to do - the sale stays open and somebody is
                left owing. A button reading "Take $40.00" on a $60.00 bill
                tells a cashier the truth about the money and nothing about
                the consequence. */}
            {short > 0.005 && onPart
              ? `Take ${money(taken)}, leave ${money(short)} owing`
              : `Take ${money(taken || owed)}`}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
