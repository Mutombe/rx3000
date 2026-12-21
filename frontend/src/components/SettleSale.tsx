/** Collect what is owed on a sale.
 *
 *  WHAT THIS IS FOR, WHICH IS NOT WHAT IT USED TO BE FOR
 *
 *  It began as a confirmation. The awaiting-payment list had three buttons -
 *  Cash, Card, Mobile - that settled the invoice the instant they were
 *  pressed, which was fast and unreconcilable: "cash" does not say USD or
 *  ZiG, "mobile" does not say EcoCash or Omari, and a drawer counted at five
 *  o'clock cannot be matched to a day of sales that each recorded one word.
 *  So this opened with the method already chosen and the amount already
 *  filled, and the common case stayed one press.
 *
 *  THE PRE-SELECTION WAS A LIE THE WHOLE TIME. Every caller on the till
 *  passed `"cash"`, hard-coded, from a button labelled "Pay" - not from
 *  anything anybody had chosen. The dialog opened saying the patient was
 *  paying cash, a cashier pressed the one green button, and a mobile payment
 *  went into the ledger as cash. The fast path was fast because it was
 *  answering a question nobody had asked.
 *
 *  So the method is now asked, from blank, as the first question - UNLESS
 *  somebody really did say. `method` is the dispensary's note of what the
 *  patient agreed to, and where there is one the dialog opens on it and says
 *  on screen where it came from. A pre-selection that can name its source is
 *  a help; one that cannot is a guess wearing a green border.
 *
 *  COLLECTING IS NOT THE SAME AS BEING PAID. Cash in a hand and a card
 *  approval are money the pharmacy has. A mobile payment is money the
 *  customer SAYS they have sent, and between the two sits a confirmation
 *  message that has not arrived yet. The dialog asks for that separately
 *  rather than folding it into the amount, because a cashier who has not
 *  seen the message and a cashier who has are in different positions and the
 *  ledger should be able to tell them apart.
 *
 *  It reuses the same tender rows as the till and the dispensary - in their
 *  stacked layout - rather than asking a fourth, shallower version of the
 *  same question. Change is worked out and shown, because handing back the
 *  wrong change is the error a till makes most often.
 */
import { ReactNode, useEffect, useMemo, useState } from "react";
import { money } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import Tenders, { TenderLine, blankLine, inBase, METHOD_FACE } from "./Tenders";
import { HandArrowDown, Notebook, Warning } from "@phosphor-icons/react";
import { useAccountSearch, CreditAccount } from "../hooks/useAccountSearch";

export interface SettleChoice {
  tenders: { method: string; currency_code: string; amount: number; reference: string }[];
  /** What was taken, in base currency. */
  taken: number;
  change: number;
}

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
  sale, owed, alongside = "", method = "", methodFrom = "", patientId,
  currencies, base, rates,
  aidCovers = 0, extra = [], onCancel, onConfirm, onPart, onAccount,
}: {
  /** The invoice number, so the person can see they are settling the right one. */
  sale: string;
  /** WHAT ELSE IS IN PLAY, where anything is.
   *
   *  This dialog is about ONE invoice and must stay that way - a card is
   *  authorised per invoice, and a part payment is a balance against one
   *  patient's account. But it is reached from screens where several bags are
   *  in hand, and a dialog that says nothing about them lets somebody take
   *  the money for one bag believing they have taken it for all of the ones
   *  they ticked.
   *
   *  So the dialog is TOLD, and says so, rather than being made to handle
   *  several. One sentence, under the figure, where the figure is being read.
   */
  alongside?: string;
  owed: number;
  /** What somebody actually said the patient would pay with.
   *
   *  EMPTY IS THE RIGHT ANSWER AND THE COMMON ONE. Pass a method only where
   *  a person stated it - the dispensary's `agreed_payment` is the only such
   *  source today. A screen's own habit, a button's label, or "most of them
   *  are cash" is not a statement by anybody and must not arrive here: the
   *  dialog records what it is told, and it is told on every sale. */
  method?: string;
  /** Who said so, in words, shown beside the pre-selection. A chosen method
   *  the screen cannot account for is indistinguishable from a default. */
  methodFrom?: string;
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
  /** PUT IT ON THE CUSTOMER'S ACCOUNT INSTEAD OF COLLECTING IT.
   *
   *  A third honest answer to "how is the patient paying?", and the one the
   *  dialog had no way of giving. The customer is a regular, or the company
   *  settles monthly, or they have come without their wallet - and the
   *  cashier's only routes were to take money nobody has handed over or to
   *  send them away with the bag unpaid and no record of the debt.
   *
   *  IT IS NOT A TENDER AND THIS DIALOG MUST NOT PRETEND IT IS. Nothing
   *  goes into the drawer, nothing comes out of it, and the sale does not
   *  become `paid` - the pharmacy is simply owed, and the money arrives
   *  later against the account. `pos_router.HOW_PAID` has said exactly this
   *  all along, and `transfer-to-account` is the act. So there is no
   *  amount, no currency, no change and no part: the whole outstanding
   *  figure moves or none of it does.
   *
   *  Passed only where the server will accept it - a sale still awaiting
   *  payment with a customer on it. Absent, the key is not offered, because
   *  a key that fails on press is worse than one that is not there. */
  onAccount?: (accountId: number) => Promise<void>;
}) {
  /* OPENS BLANK UNLESS SOMEBODY SAID. The amount is still filled to what is
     owed, because that figure is the invoice's and not a guess about the
     customer; the method is not, because that one is entirely a guess about
     the customer. */
  const [lines, setLines] = useState<TenderLine[]>([
    { ...blankLine(base, method), amount: owed ? owed.toFixed(2) : "" },
  ]);
  /** Whether the cashier has confirmed an unverified payment really arrived. */
  const [seen, setSeen] = useState(false);

  /* WHOSE ACCOUNT, ASKED RATHER THAN WORKED OUT.
     A patient is not an account. There are 416 accounts at Care Xpress and
     exactly ONE names a patient as its holder, so inferring "their account"
     from the person in front of the cashier would find nobody - and where
     it did find somebody it would be a guess about whose bill this is. The
     till has always picked the account by name and so does this. */
  const [account, setAccount] = useState<CreditAccount | null>(null);
  const accounts = useAccountSearch();

  /* THE WHOLE SALE, OR NOTHING. One row, method `account`, is the only
     shape this can take - `Tenders` refuses a second row beside it for the
     same reason. Read once here because the tally, the faults, the button
     and what the button does all turn on it. */
  const onAccountNow = !!onAccount && lines.length === 1
                       && lines[0].method === "account";
  /* A CLOSED ACCOUNT IS A CHOICE THE SERVER WILL REFUSE, so it is refused
     here with the reason rather than on press. `usable` is the account's own
     word for "anything may be charged to it today". */
  const accountReady = !!account && account.usable;

  const taken = useMemo(
    () => Math.round(lines.reduce((n, l) => n + inBase(l, rates, base), 0) * 100) / 100,
    [lines, rates, base]);
  const change = Math.round((taken - owed) * 100) / 100;
  const short = Math.round((owed - taken) * 100) / 100;
  const share = owed > 0.005
    ? Math.max(0, Math.min(1, taken / owed)) : (taken > 0.005 ? 1 : 0);

  /* GREEN SETTLES, AMBER IS STILL OUTSTANDING, RED CANNOT BE RECORDED.
     Red is NOT "they have handed over too much" - change is an ordinary
     thing a till gives back, and colouring it as an error teaches people to
     press through red. Red is kept for a payment this screen cannot write
     down truthfully. */
  const tone = taken <= 0.005 ? "idle"
    : short > 0.005 ? "part"
    : "settled";

  /* ---------------------------------------------------------------- faults
     Each one is a sentence somebody can act on, in the order a cashier
     would hit them. `blocking` decides the button; everything here is shown
     either way, because a disabled button that does not say why is the
     thing people ring the office about. */
  const faults: { say: string; blocking: boolean; quiet?: boolean }[] = [];
  for (const l of lines) {
    if (!l.method) {
      /* QUIET, BECAUSE IT IS NOT A MISTAKE YET. The amount opens prefilled
         to what is owed, so without this the dialog would throw a warning
         the instant it appeared - before the cashier had done anything at
         all, about the very question it is asking them. It stops the
         button, and the row itself already says what to do. An alert that
         is up before you have touched anything is an alert people learn to
         read past. */
      faults.push({ say: "Choose how the money is coming in.",
                    blocking: true, quiet: true });
    }
    /* AN ACCOUNT LINE HAS NO AMOUNT TO CHECK, by design: the figure is
       the invoice's and is not typed. Everything below here is about money
       being handed over, and none of it is happening. */
    if (l.method === "account") continue;
    if (Number(l.amount) <= 0) continue;
    if (l.method === "mobile_money" && !l.wallet) {
      faults.push({
        say: "Say which wallet it came from. A drawer that says only "
           + "“mobile money” cannot be matched to EcoCash, Omari or "
           + "InnBucks at cash-up.", blocking: true });
    }
    if (l.currency_code !== base && !rates[l.currency_code]) {
      faults.push({
        say: `There is no exchange rate on file for ${l.currency_code}, so `
           + "this cannot be converted.", blocking: true });
    }
  }
  /* TWO ROWS THAT SAY THE SAME THING ARE USUALLY ONE PAYMENT TWICE.
     A cashier adds a row, types the amount, is interrupted, comes back and
     adds it again - and the sale is settled for double what came in, which
     is found at cash-up if it is found at all. Not blocked: a customer can
     genuinely hand over two twenties, and a screen that refuses a true
     thing is a screen people learn to work around. Said, and left to
     them. */
  const same = new Map<string, number>();
  for (const l of lines) {
    if (Number(l.amount) <= 0) continue;
    const key = [l.method, l.wallet ?? "", l.currency_code, l.amount].join("|");
    same.set(key, (same.get(key) ?? 0) + 1);
  }
  const doubled = [...same.values()].some((n) => n > 1);

  /* A PAYMENT THE PHARMACY HAS, AGAINST ONE IT HAS BEEN TOLD ABOUT.
     Cash is in the drawer and a card has been approved by the machine. A
     mobile payment is a message that may not have arrived, and the gap
     between "they sent it" and "it is here" is where a counter loses
     money. */
  const unverified = lines.filter(
    (l) => l.method === "mobile_money" && Number(l.amount) > 0);
  const owing = unverified.reduce((n, l) => n + inBase(l, rates, base), 0);
  const mustSee = unverified.length > 0;

  const blocked = faults.some((f) => f.blocking)
    /* NOUGHT TAKEN IS THE WHOLE POINT OF AN ACCOUNT TRANSFER, so the test
       that stops an empty payment must not stop this one. Every other
       condition below is about money arriving and none of them apply. */
    || (onAccountNow && !accountReady)
    || (!onAccountNow && taken <= 0.005)
    || (!onAccountNow && short > 0.005 && !onPart)
    || (mustSee && !seen);

  /* ONE KEY PER METHOD, AND ENTER TO TAKE THE MONEY.
     A counter runs the same dialog three hundred times a day and the mouse
     is the slow part. Only while the dialog is open, only when nothing is
     being typed into, and never when the button itself is refusing. */
  useEffect(() => {
    function key(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null;
      const typing = el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA"
                            || el.isContentEditable);
      /* ESCAPE IS NOT HANDLED HERE ANY MORE. `ModalClose` carries it for
         every dialog in the product now (modalEscape.ts), and a second copy
         in this file would be a second answer to one question — the kind
         that drifts the first time either is touched. The X above calls
         `onCancel`, and so does the key. */
      if (typing) return;
      /* The keys follow the row, and the row's order is cash, card,
         mobile money, account - so these were wrong for two of the three
         before the fourth was added. Read off `METHODS` order. */
      const pick = ({ "1": "cash", "2": "card", "3": "mobile_money",
                      ...(onAccount ? { "4": "account" } : {}) } as
                    Record<string, string>)[e.key];
      if (pick && lines.length === 1) {
        e.preventDefault();
        setLines([{ ...lines[0], method: pick, wallet: undefined,
                    phone: undefined, scheme: undefined, last4: undefined,
                    auth: undefined }]);
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [lines, onCancel]);

  function choice(): SettleChoice {
    return {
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
    };
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal modal-wide pay-modal"
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onCancel} />
        <h2>Collect payment</h2>

        {/* WHAT IS OWED, AT THE SIZE OF THE DECISION.
            It was a line of muted small print sharing a row with the invoice
            number. It is the one figure on this dialog that must not be
            misread: everything else can be corrected afterwards and this
            cannot, because the money has gone into a drawer or out of
            somebody's wallet by then. */}
        <div className="pay-due">
          <span className="pay-due-of">Invoice <span className="mono">{sale}</span></span>
          <span className="pay-due-fig">{money(owed)}</span>
          <span className="pay-due-say">
            Outstanding on this sale
            {aidCovers > 0.005 && <> · {money(aidCovers)} is on the scheme</>}
          </span>
          {/* AND WHAT ELSE IS IN HAND. See `alongside`: the figure above is
              one invoice's, and the screen this was opened from may have
              several in play. */}
          {alongside && <span className="pay-due-also">{alongside}</span>}
        </div>

        {/* A PRE-SELECTION THAT NAMES ITS SOURCE. Without this the dialog
            cannot be told apart from one that guessed, and a cashier who
            learns it guesses stops reading it. */}
        {method && methodFrom && (
          <div className="muted small pay-told">
            {methodFrom} · {METHOD_FACE[method]?.label ?? method} is chosen
            below. Change it if that is not what is happening.
          </div>
        )}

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
          allowAccount={!!onAccount}
          aidCovers={aidCovers}
          stacked
          showTotal={false}
        />

        {/* WHOSE BILL THIS BECOMES.
            Asked only once Account is the answer, because until then it is
            a question about nothing. Searched by name and number through
            the same hook the till uses - one lookup, one set of rules about
            a lookup that could not be run, rather than a fourth shallower
            copy of a question this product already asks well. */}
        {onAccountNow && (
          <div className="settle-account">
            <label htmlFor="settle-account-q">Whose account?</label>
            {account ? (
              <div className="settle-account-on">
                <span className="settle-account-name">
                  <b>{account.name}</b>
                  {account.account_number && (
                    <span className="mono muted"> · {account.account_number}</span>
                  )}
                </span>
                {/* WHAT IS ALREADY ON IT, because adding to a balance is
                    the decision, not opening one. A cashier who cannot see
                    it is charging blind. */}
                <span className="settle-account-bal">
                  {money(account.balance)} owing
                  {account.over_limit && <> · over its limit</>}
                </span>
                <button type="button" className="btn ghost small"
                        onClick={() => { setAccount(null); accounts.clear(); }}>
                  Change
                </button>
              </div>
            ) : (
              <>
                <input
                  id="settle-account-q"
                  className="settle-account-q"
                  value={accounts.q}
                  onChange={(e) => accounts.setQ(e.target.value)}
                  placeholder="Account name or number"
                  autoComplete="off"
                />
                {/* A LOOKUP THAT COULD NOT RUN IS NOT AN EMPTY ANSWER, and
                    the difference decides whether a cashier takes cash from
                    somebody who is meant to be billed. */}
                {accounts.failed ? (
                  <div className="alert warn">
                    The accounts could not be looked up, so this is not an
                    answer about anybody. Try again.
                  </div>
                ) : accounts.hits.length > 0 ? (
                  <div className="settle-account-hits">
                    {accounts.hits.map((a) => (
                      <button key={a.id} type="button"
                              className="settle-account-hit"
                              disabled={!a.usable}
                              onClick={() => { setAccount(a); accounts.clear(); }}>
                        <span className="settle-account-name">
                          <b>{a.name}</b>
                          {a.account_number && (
                            <span className="mono muted"> · {a.account_number}</span>
                          )}
                        </span>
                        <span className="settle-account-bal">
                          {a.usable ? <>{money(a.balance)} owing</> : <>closed</>}
                        </span>
                      </button>
                    ))}
                  </div>
                ) : accounts.q.trim().length >= 2 ? (
                  <div className="muted small">
                    No account matches that. The name is the account's, which
                    may be a company rather than the patient.
                  </div>
                ) : (
                  <div className="muted small">
                    Type two letters of the account's name or number. Nothing
                    goes on an account until one is chosen.
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* WHERE THE MONEY IS UP TO, AS ONE THING.
            Three separate alerts used to say this - change here, shortfall
            there, the running total inside the rows - and a cashier had to
            assemble "am I done" out of all three.

            NOT DRAWN FOR AN ACCOUNT TRANSFER. There is no allocation to
            report: nothing is being collected, so a bar reading "$0.00 of
            $3.90" with "Still to collect $3.90" under it would describe
            the transfer as a failure to pay rather than as the decision it
            is. What happens instead is said in its own words below. */}
        {onAccountNow ? (
          <div className="pay-tally onaccount">
            <div className="pay-tally-head">
              <span>Going on account</span>
              <span className="pay-tally-of"><b>{money(owed)}</b></span>
            </div>
            <div className="pay-tally-foot">
              <span>Nothing is collected at the till</span>
              <b>{money(0)}</b>
            </div>
          </div>
        ) : (
        <div className={`pay-tally ${tone}`}>
          <div className="pay-tally-head">
            <span>Payment allocation</span>
            <span className="pay-tally-of">
              <b>{money(taken)}</b> of {money(owed)}
            </span>
          </div>
          <div className="pay-bar" role="img"
               aria-label={`${Math.round(share * 100)} per cent allocated`}>
            <span style={{ width: `${share * 100}%` }} />
          </div>
          <div className="pay-tally-foot">
            {taken <= 0.005 ? (
              <>
                <span>Still to collect</span>
                <b>{money(owed)}</b>
              </>
            ) : short > 0.005 ? (
              <>
                <span>Still to collect</span>
                <b>{money(short)}</b>
              </>
            ) : change > 0.005 ? (
              <>
                <span>Change to give back</span>
                <b>{money(change)}</b>
              </>
            ) : (
              <>
                <span>Settles this sale exactly</span>
                <b>{money(0)}</b>
              </>
            )}
          </div>
        </div>
        )}

        {/* RECORDING A PAYMENT IS NOT THE SAME AS HAVING BEEN PAID.
            Asked as its own act, not as a tick folded into the amount: the
            cashier is being asked to say they have SEEN it, and that is a
            different claim from "the customer told me". */}
        {mustSee && (
          <label className={`cbx pay-seen${seen ? " on" : ""}`}>
            <input type="checkbox" checked={seen}
                   onChange={(e) => setSeen(e.target.checked)} />
            <span>
              <b>The {money(owing)} has arrived.</b> I have seen the
              confirmation on the till's phone or the merchant line, not only
              the customer's screen.
            </span>
          </label>
        )}

        {faults.filter((f) => !f.quiet).map((f, n) => (
          <div className="alert warn" key={n}>{f.say}</div>
        ))}

        {doubled && (
          <div className="alert warn">
            <Warning size={14} weight="bold" /> Two of these payments are
            identical — same method, same wallet, same amount. If that is
            really two separate payments, take it. If it is one entered
            twice, remove the second.
          </div>
        )}

        {!onAccountNow && short > 0.005 && taken > 0.005 && (
          <div className="alert warn">
            {onPart ? (
              <>
                <b>{money(short)}</b> of this stays owing. The sale stays open
                and the balance is on the account until it is paid.
              </>
            ) : (
              /* A DISABLED BUTTON MUST SAY WHY. Where this dialog cannot
                 leave a balance owing, a short amount stops Confirm, and
                 without this line the screen just refuses silently - which
                 is the thing people ring the office about. */
              <>That is <b>{money(short)}</b> short of what is owed, and this
                sale cannot be left part paid from here.</>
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
            className="btn primary pay-confirm"
            disabled={blocked}
            busyLabel="Taking…"
            /* `onAccountNow` already carries "there is an `onAccount`",
               so repeating the test here reads to the compiler as a check
               that cannot fail. The account is the one thing still worth
               asking about, and `blocked` has already refused without
               one. */
            onClick={() => (onAccountNow && account
              ? onAccount!(account.id)
              : (short > 0.005 && onPart ? onPart : onConfirm)(choice()))}
          >{onAccountNow ? <Notebook size={14} weight="bold" />
                         : <HandArrowDown size={14} weight="bold" />}{" "}
            {/* THE BUTTON SAYS WHAT PRESSING IT DOES, and a short payment is
                a different thing to do - the sale stays open and somebody is
                left owing. A button reading "Take $40.00" on a $60.00 bill
                tells a cashier the truth about the money and nothing about
                the consequence. */}
            {/* THE BUTTON SAYS WHOSE MONEY MOVES AND WHOSE DOES NOT.
                "Confirm payment" over an account transfer would be the one
                sentence on this dialog that is simply untrue - nobody has
                paid anything. */}
            {onAccountNow
              ? (account ? `Put ${money(owed)} on ${account.name}`
                         : `Put ${money(owed)} on account`)
              : short > 0.005 && onPart
              ? `Take ${money(taken)}, leave ${money(short)} owing`
              : `Confirm payment · ${money(taken || owed)}`}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
