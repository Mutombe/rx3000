/** How a payment is actually made up, in a country that pays in pieces.
 *
 *  A Zimbabwean counter does not take "card". It takes eleven US dollars on
 *  EcoCash, forty in ZiG cash, and the rest on a Stanbic card, and the medical
 *  aid has already covered half of it. Three different questions hide inside the
 *  word "payment": which instrument, whose instrument, and in which currency.
 *
 *  This exists because that was asked properly in one place and nowhere else.
 *  The till already knew about EcoCash, Omari and InnBucks, which currencies
 *  each of them can actually settle in, and how to read a wallet off a phone
 *  number — while the part-payment modal offered "Cash / Card / Mobile money"
 *  with no currency at all, and the dispensary offered three buttons. Same
 *  transaction, three different depths of question, and two of them produced a
 *  record nobody can reconcile: "card, 40.00" says nothing about whether that
 *  was forty US dollars or forty ZiG.
 *
 *  So the question is asked once, here, and the places that need it use this
 *  rather than inventing a shallower version.
 */
import { useMemo } from "react";
import { Plus, Trash, Money, DeviceMobile, CreditCard, FirstAidKit,
  Notebook, Check } from "@phosphor-icons/react";
import { money } from "../api";
import Select from "./Select";
import Choice from "./Choice";
import { WALLETS, walletForNumber } from "./MobileMoney";
import { WALLET_LOGO, cardLogo } from "../paymentLogos";

export interface TenderLine {
  /** cash | card | mobile_money | medical_aid */
  method: string;
  currency_code: string;
  amount: string;
  /** Which wallet, for mobile money. */
  wallet?: string;
  /** The payer's number, for mobile money. */
  phone?: string;
  /** Which card scheme or bank. */
  scheme?: string;
  /** Last four digits from the slip, so a card sale can be reconciled. */
  last4?: string;
  /** Authorisation code from the terminal. */
  auth?: string;
  /** The scheme's own reference, for a medical aid line. */
  reference?: string;
  /** Hold this claim rather than sending it now. */
  claimLater?: boolean;
  /** Why it is being held — read by whoever sends it later. */
  claimLaterReason?: string;
}

/** The card schemes and banks a Zimbabwean pharmacy actually sees on a slip.
 *
 *  "Card" on its own cannot be reconciled: the settlement comes from a bank, on
 *  that bank's own timetable, and a drawer that says only "card 40.00" cannot be
 *  matched to any of them.
 */
export const CARD_NETWORKS = ["Visa", "Mastercard", "ZimSwitch"];

/** The banks a Zimbabwean pharmacy holds an account with or is paid through.
 *
 *  Kept apart from the card networks because money going *out* — paying a
 *  wholesaler — is never "Visa". It is a transfer from a named bank, and a
 *  payment record that does not name it cannot be found on the statement.
 */
export const ZIM_BANKS = [
  "CBZ", "Stanbic", "Steward", "FBC", "NMB", "ZB", "Ecobank", "First Capital",
  "CABS", "POSB", "AFC", "Nedbank", "BancABC",
];

export const CARD_SCHEMES = [...CARD_NETWORKS, ...ZIM_BANKS];

/** The currency world, read off whatever /api/currency returned.
 *
 *  Derived in one place because three screens need the same two things — which
 *  codes may be offered, and what each is worth, and each of them deriving it
 *  separately is how one ends up offering a currency it cannot convert.
 */
export function currencyWorld(state: any): {
  base: string; currencies: string[]; rates: Record<string, number>;
} {
  const base = state?.base ?? "USD";
  const list: any[] = state?.currencies ?? [];
  const rates: Record<string, number> = {};
  for (const c of list) {
    if (c?.code) rates[c.code] = c.is_base ? 1 : Number(c.rate) || 0;
  }
  return {
    base,
    currencies: list.map((c) => c.code).filter(Boolean).length
      ? list.map((c) => c.code).filter(Boolean)
      : [base],
    rates: Object.keys(rates).length ? rates : { [base]: 1 },
  };
}


/** A fresh payment row.
 *
 *  `method` DEFAULTS TO CASH AND THAT IS DELIBERATE HERE. At the till panel
 *  and in the dispensary the row is part of a screen somebody is already
 *  working down, cash is what most of them are, and an unselected method
 *  would cost a press on the hottest path in the product.
 *
 *  The collect-payment dialog passes `""` instead, because there the method
 *  is the FIRST question and a guessed answer is a wrong record: see the
 *  note on `method` in `SettleSale`.
 */
export function blankLine(currency: string, method = "cash"): TenderLine {
  return { method, currency_code: currency, amount: "" };
}

/** The last wallet this counter used, remembered across sales.
 *
 *  A pharmacy's customers are mostly on one wallet, and a cashier picking
 *  EcoCash forty times a day is forty presses that carry no information.
 *  Remembered, NOT PRESELECTED AS A METHOD: the question "how are they
 *  paying" is still asked from blank. This only answers "which wallet", and
 *  only once the answer to the first question is already mobile money.
 *
 *  Wrapped because storage throws in a locked-down browser, and a till that
 *  cannot remember a wallet must still take money.
 */
const WALLET_MEMORY = "rx5000.lastWallet";

export function lastWallet(): string {
  try { return localStorage.getItem(WALLET_MEMORY) || ""; } catch { return ""; }
}

export function rememberWallet(id: string) {
  try { if (id) localStorage.setItem(WALLET_MEMORY, id); } catch { /* fine */ }
}

/** The methods, with the face each one shows in the stacked layout. */
export const METHOD_FACE: Record<string, { label: string; Icon: any }> = {
  cash: { label: "Cash", Icon: Money },
  mobile_money: { label: "Mobile", Icon: DeviceMobile },
  card: { label: "Card", Icon: CreditCard },
  medical_aid: { label: "Medical aid", Icon: FirstAidKit },
  // ON ACCOUNT IS NOT A WAY OF PAYING, and the word on the key says so: it
  // is the absence of a payment. `pos_router.HOW_PAID` has always held it -
  // "No tender is ever written for this: the pharmacy is owed, and the money
  // arrives later against the account rather than at the till" - and the
  // whole file's handling of it follows from that one sentence.
  account: { label: "Account", Icon: Notebook },
};

/** What a line is worth in the pharmacy's base currency. */
export function inBase(line: TenderLine, rates: Record<string, number>, base: string): number {
  const n = Number(line.amount) || 0;
  if (!n) return 0;
  const code = (line.currency_code || base).toUpperCase();
  if (code === base.toUpperCase()) return n;
  const rate = rates[code];
  // No rate on file means the figure cannot be converted, and guessing one
  // would quietly understate or overstate what was taken. Nought is wrong too,
  // but it is visibly wrong: the total will not add up and somebody looks.
  return rate ? n / rate : 0;
}

export interface Scheme { id: number; name: string; scheme_code?: string }

export default function Tenders({
  lines, onChange, owed, currencies, base, rates, allowAid = true, aidCovers = 0,
  allowAccount = false,
  scheme = null, schemes = [], onScheme, stacked = false, showTotal = true,
}: {
  /** Lay each payment out as its own card with the method asked first.
   *
   *  THE SAME QUESTIONS, GIVEN ROOM. The inline row is right where a payment
   *  is one part of a screen somebody is already working down - the till
   *  panel, the dispensary - and it is wrong where collecting the money is
   *  the ONLY thing the screen is for. There three methods crammed into a
   *  third of a row, under a heading, is a control somebody mis-taps; given
   *  the whole width with a name and a mark on the chosen one, it is not.
   *
   *  Deliberately a layout switch on ONE component rather than a second
   *  payment control. What a wallet is, which currencies it settles in, what
   *  a card slip carries and what a held claim means are the same facts in
   *  both places, and this file exists because they were once asked three
   *  different ways. */
  stacked?: boolean;
  /** Whether this draws its own running total. The dialog draws a fuller one
   *  of its own and two would disagree in wording while agreeing in figures,
   *  which reads as a bug. */
  showTotal?: boolean;
  /** The funder this claim goes to, where one is already on the patient. */
  scheme?: Scheme | null;
  /** Every scheme on file, for a patient who has none yet. */
  schemes?: Scheme[];
  /** Set the patient's scheme from here. A member who has never been billed on
   *  their aid has to be put on it somewhere, and the counter is where anybody
   *  finds out — sending them back to the patient record to do it loses the
   *  sale in progress. */
  onScheme?: (id: number) => void;
  lines: TenderLine[];
  onChange: (lines: TenderLine[]) => void;
  /** What is being settled, in base currency. */
  owed: number;
  currencies: string[];
  base: string;
  /** Units of each currency per one of the base. */
  rates: Record<string, number>;
  /** Whether a medical aid line makes sense here. */
  allowAid?: boolean;
  /** Whether this sale can go on a customer's account instead of being paid.
   *
   *  Off everywhere by default, because it is only true where three things
   *  hold at once: the sale is still awaiting payment, it has a customer on
   *  it, and the screen can carry out a transfer rather than write a tender.
   *  `SettleSale` is the one caller that can promise all three, and it only
   *  passes this when it has been given something to do about it. */
  allowAccount?: boolean;
  /** What the scheme has already agreed to carry, if anything. */
  aidCovers?: number;
}) {
  const taken = useMemo(
    () => lines.reduce((n, l) => n + inBase(l, rates, base), 0),
    [lines, rates, base]);
  const balance = Math.round((owed - taken) * 100) / 100;

  function set(i: number, patch: Partial<TenderLine>) {
    onChange(lines.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  }

  /** Which currencies this line may actually be paid in. */
  function codesFor(line: TenderLine): string[] {
    const wallet = WALLETS.find((w) => w.id === line.wallet);
    // A wallet can only settle in what it actually supports - offering ZiG
    // on InnBucks produces a payment the customer cannot make.
    return line.method === "mobile_money" && wallet
      ? wallet.currencies : currencies;
  }

  /** Change a row's currency, and carry its figure across with it.
   *
   *  WHY THE FIGURE HAS TO MOVE. A new payment row opens prefilled with the
   *  balance and with the BASE currency on it — both deliberate. Switching
   *  the picker to ZiG then left 42.54 sitting in the box, which no longer
   *  meant forty-two dollars: it meant forty-two ZiG, about a dollar and a
   *  quarter. The row looked right, the conversion line underneath dutifully
   *  agreed with it, and the counter had to work out 42.54 × 35 in their head
   *  to find the figure the system already held. Reported as "why is it not
   *  showing the zig amount at the tendered areas ... I mean dont you already
   *  have the conversion rate ?" — and we did.
   *
   *  ONLY WHERE THE ROW WAS COVERING THE BALANCE, which is the one case the
   *  system can answer without guessing. A figure somebody typed by hand is
   *  theirs: an operator who keys 1505 meaning ZiG and then corrects the
   *  picker must not have it multiplied into 52,675. So the test is not "is
   *  there a number here" but "is this row still settling exactly what is
   *  left" — true of the prefill, and true of nothing a cashier types except
   *  by coincidence, in which case converting it is what they wanted anyway.
   */
  function moveCurrency(line: TenderLine, i: number, next: string) {
    const was = rates[line.currency_code]
      || (line.currency_code === base ? 1 : 0);
    const now = rates[next] || (next === base ? 1 : 0);
    if (!was || !now) return set(i, { currency_code: next });
    const mine = inBase(line, rates, base);
    const owing = Math.round((owed - (taken - mine)) * 100) / 100;
    if (Math.abs(mine - owing) > 0.005 || owing <= 0.005) {
      return set(i, { currency_code: next });
    }
    return set(i, {
      currency_code: next,
      amount: (owing * now).toFixed(2),
    });
  }

  function currencyPick(line: TenderLine, i: number, className: string) {
    return (
      <Choice
        value={line.currency_code}
        onChange={(v) => moveCurrency(line, i, v)}
        options={codesFor(line).map((c) => ({ value: c, label: c }))}
        ariaLabel="Currency"
        disabled={line.method === "medical_aid"}
        className={className}
      />
    );
  }

  /** WHAT THIS PARTICULAR METHOD NEEDS, and nothing another one needs.
   *
   *  Written once and used by both layouts. The file's whole reason for
   *  existing is that this question was being asked three times at three
   *  depths; a second copy of it for a prettier dialog would be the same
   *  mistake with better spacing. */
  function methodFields(line: TenderLine, i: number) {
    const suggested = line.method === "mobile_money"
      ? walletForNumber(line.phone || "") : null;
    return (
      <>
      {/* WHICH WALLET IS LAID OUT, THE NUMBER IS NOT.
          Three wallets, answered on every mobile payment, so they are
          keys in a row like the method above them rather than a
          dropdown costing two actions. They stay on the screen: a
          wallet cannot be worked out afterwards from anything the till
          holds, and "mobile money 20.00" with no wallet on it is
          unreconcilable at cash-up.
          The number CAN wait. It is read off the customer's phone or
          the confirmation message, it is not needed to take the money,
          and a box standing open on every mobile payment is a box a
          cashier tabs past with a queue behind them. Same treatment as
          the card slip, and open already if the line carries one. */}
      {line.method === "mobile_money" && (
        <div className="tender-detail tender-detail-wallet">
          <Choice
            value={line.wallet ?? ""}
            onChange={(v) => {
              const w = WALLETS.find((x) => x.id === v);
              rememberWallet(v);
              set(i, {
                wallet: v,
                currency_code: w && !w.currencies.includes(line.currency_code)
                  ? w.currencies[0] : line.currency_code,
              });
            }}
            /* EACH WALLET'S OWN MARK, ON ITS OWN KEY. These three used to be
               drawn together on the "Mobile money" category key at the top of
               the panel, which put the InnBucks logo as far from the InnBucks
               button as the panel allows and left the InnBucks button a bare
               word. A mark answers "is this the thing in the customer's
               hand?" and can only answer it where that thing is chosen. */
            options={WALLETS.map((w) => ({
              value: w.id, label: w.name, mark: WALLET_LOGO[w.id],
            }))}
            ariaLabel="Which wallet"
          />
          <details
            className="tender-slip"
            open={Boolean(line.phone)}
          >
            <summary>Paying from</summary>
            <div className="tender-detail">
              <input
                value={line.phone ?? ""}
                onChange={(e) => set(i, { phone: e.target.value })}
                placeholder="07…"
                aria-label="Wallet number"
              />
              {suggested && suggested.id !== line.wallet && (
                <button className="btn ghost small"
                        onClick={() => set(i, { wallet: suggested.id })}>
                  {/* Offered, never forced: dual-SIM is ordinary here
                      and a number's prefix is a hint, not a fact. */}
                  That is {suggested.name}?
                </button>
              )}
            </div>
          </details>
        </div>
      )}

      {/* WHAT IS OFF THE CRITICAL PATH.
          A card payment is reconciled against the terminal's own batch
          at the end of the day: the bank, the last four and the
          authorisation code off the slip are a help when a charge is
          disputed weeks later, and no part of them is needed to take
          the money. Three boxes standing open on every card sale is
          three boxes a cashier tabs past with a queue behind them, so
          they are one press away instead.
          THE TEST IS WHETHER IT CAN BE RECOVERED LATER, which is what
          separates these from the wallet above. The slip's details are
          in the terminal's batch and on the paper in the customer's
          hand. The wallet is in neither, so it stays laid out while the
          number beside it - read off a phone, and on the confirmation
          message either way - folds away like these do.
          `open` when any of them already has something in it, so a sale
          reopened from the recovery file does not look empty. */}
      {line.method === "card" && (
        <details
          className="tender-slip"
          open={Boolean(line.scheme || line.last4 || line.auth)}
        >
          <summary>Card slip details</summary>
          <div className="tender-detail">
            <Select
              value={line.scheme ?? ""}
              onChange={(v) => set(i, { scheme: v })}
              /* The three card networks carry their marks here, where they
                 are named. The banks below them have none on file, and an
                 invented mark would be the only made-up one on the screen. */
              options={[{ value: "", label: "Which card or bank?" },
                        ...CARD_SCHEMES.map((c) => ({
                          value: c, label: c, mark: cardLogo(c),
                        }))]}
              ariaLabel="Card scheme"
            />
            <input
              value={line.last4 ?? ""} maxLength={4}
              onChange={(e) => set(i, { last4: e.target.value.replace(/\D/g, "") })}
              placeholder="Last 4"
              aria-label="Last four digits"
            />
            <input
              value={line.auth ?? ""}
              onChange={(e) => set(i, { auth: e.target.value })}
              placeholder="Auth code from the slip"
              aria-label="Authorisation code"
            />
          </div>
        </details>
      )}

      {line.method === "medical_aid" && (
        <>
          {/* Which funder. "Medical aid 40.00" names no scheme, and a
              claim that cannot say who it is against is a claim nobody
              can chase: the same fault as a card line with no bank. */}
          <div className="tender-detail">
            {scheme ? (
              <span className="tender-scheme">
                <b>{scheme.name}</b>
                {scheme.scheme_code && (
                  <span className="muted small mono"> {scheme.scheme_code}</span>
                )}
              </span>
            ) : (
              <Select
                value=""
                onChange={(v) => onScheme?.(Number(v))}
                options={[{ value: "", label: "Which scheme is this?" },
                          ...schemes.map((sc) => ({
                            value: String(sc.id), label: sc.name,
                            hint: sc.scheme_code }))]}
                ariaLabel="Medical aid scheme"
                disabled={!onScheme || schemes.length === 0}
              />
            )}
            <input
              value={line.reference ?? ""}
              onChange={(e) => set(i, { reference: e.target.value })}
              placeholder="Scheme reference, if they gave one"
              aria-label="Scheme reference"
            />
            <span className="muted small">
              {aidCovers > 0.005
                ? <>The claim covers <b>{money(aidCovers)}</b> of this.</>
                : "Recorded against the claim rather than the drawer."}
            </span>
          </div>
          {!scheme && (
            <div className="alert warn">
              This patient has no medical aid on file. Choose the scheme
              to claim against. It will be saved to their record, so it
              is asked once rather than at every visit.
            </div>
          )}
          {/* The switch goes down, and the medicine still has to go out.
              Holding the claim is the only answer that neither turns the
              patient away nor loses the money, and the server has done
              it all along with nothing on any screen to ask for it. */}
          <div className="tender-detail">
            <label className="cbx">
              <input
                type="checkbox"
                checked={!!line.claimLater}
                onChange={(e) => set(i, { claimLater: e.target.checked })}
              />
              <span>Hold this claim. Do not send it now</span>
            </label>
            {line.claimLater && (
              <input
                value={line.claimLaterReason ?? ""}
                onChange={(e) => set(i, { claimLaterReason: e.target.value })}
                placeholder="Why. The switch is down, no card, …"
                aria-label="Why the claim is held"
              />
            )}
          </div>
          {line.claimLater && (
            <div className="muted small tender-conv">
              It will wait in <b>Claims held</b> until somebody sends it.
              The patient settles now and is refunded when the funder pays.
            </div>
          )}
        </>
      )}
      </>
    );
  }

  /** Anything not in base, shown converted. */
  function converted(line: TenderLine) {
    return (
      <>
      {/* Anything not in the base currency is shown converted, because
          the balance below is in base and two numbers that cannot be
          compared are how a cashier takes the wrong amount. */}
      {line.currency_code !== base && Number(line.amount) > 0 && (
        <div className="muted small tender-conv">
          {line.currency_code} {Number(line.amount).toFixed(2)}
          {rates[line.currency_code]
            ? <> = {money(inBase(line, rates, base))}</>
            : <>. No rate on file for {line.currency_code}, so this cannot
                be converted. Record the rate before taking it.</>}
        </div>
      )}
      </>
    );
  }

  const METHODS = [
    { value: "cash", label: "Cash" },
    { value: "card", label: "Card" },
    { value: "mobile_money", label: "Mobile money" },
    ...(allowAid ? [{ value: "medical_aid", label: "Medical aid" }] : []),
    // LAST, AND ONLY WHERE SOMEBODY CAN ACTUALLY BE OWED. It is offered on
    // the dialog that settles a dispensed sale, where the customer is known
    // and the server will accept the transfer; the till has its own route
    // onto an account, chosen with the customer rather than with the money.
    // Offering it where it would be refused is a key that fails on press,
    // which is worse than a key that is not there.
    ...(allowAccount ? [{ value: "account", label: "Account" }] : []),
  ];

  return (
    <div className={`tenders${stacked ? " tenders-stacked" : ""}`}>
      {lines.map((line, i) => {
        const wallet = WALLETS.find((w) => w.id === line.wallet);
        // A wallet can only settle in what it actually supports — offering ZiG
        // on InnBucks produces a payment the customer cannot make.
        const codes = line.method === "mobile_money" && wallet
          ? wallet.currencies
          : currencies;
        const suggested = line.method === "mobile_money"
          ? walletForNumber(line.phone || "")
          : null;

        const face = METHOD_FACE[line.method];
        const pickMethod = (v: string) => set(i, {
          method: v,
          // A method change invalidates what belonged to the old one.
          wallet: v === "mobile_money" ? (lastWallet() || undefined) : undefined,
          phone: undefined, scheme: undefined,
          last4: undefined, auth: undefined,
          currency_code: v === "medical_aid" ? base : line.currency_code,
        });

        if (stacked) return (
          <div className="pay-one" key={i}>
            {lines.length > 1 && (
              <div className="pay-one-head">
                <span className="pay-one-n">
                  Payment {i + 1}{face ? ` · ${face.label}` : ""}
                </span>
                <button className="btn ghost small"
                        aria-label={`Remove payment ${i + 1}`}
                        onClick={() => onChange(lines.filter((_, n) => n !== i))}>
                  <Trash size={13} /> Remove
                </button>
              </div>
            )}

            {/* THE FIRST QUESTION, ASKED FIRST AND NOT ANSWERED FOR THEM.
                Three keys of equal weight, because they are equally likely
                and a screen that makes one of them look like the answer gets
                that answer recorded on sales it was not true of. The chosen
                one carries a border, a wash AND the word, so it reads as
                chosen on a till screen at an angle in daylight and to
                somebody who cannot see the colour. */}
            <div className="pay-ask">How is the patient paying?</div>
            <div className="pay-methods" role="radiogroup"
                 aria-label="How is the patient paying?">
              {METHODS.map((m, n) => {
                const f = METHOD_FACE[m.value];
                const on = line.method === m.value;
                return (
                  <button key={m.value} type="button" role="radio"
                          aria-checked={on}
                          className={`pay-method${on ? " on" : ""}`}
                          onClick={() => pickMethod(m.value)}>
                    {/* ONE DRAWING EACH, AND NOTHING HEAVIER ON ONE KEY.
                        The card key used to carry the Visa, Mastercard and
                        ZimSwitch marks. It was asked for and then asked to
                        be taken away, and taking it away is right: the
                        marks were three different weights above one word,
                        so that key read heavier than the ones beside it on
                        a row whose rule is that none may look like the
                        answer. Where a network IS chosen - in the slip
                        details - `cardLogo` still puts its mark on it. */}
                    {f?.Icon ? (
                      <f.Icon size={22} weight={on ? "fill" : "regular"} />
                    ) : null}
                    <span className="pay-method-name">{m.label}</span>
                    {/* The number it answers to. A counter that takes the
                        same payment three hundred times learns the key, and
                        a shortcut nobody can see is a shortcut nobody
                        learns. */}
                    <span className="pay-method-key" aria-hidden="true">{n + 1}</span>
                    {on && (
                      <span className="pay-method-on">
                        <Check size={11} weight="bold" /> Selected
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            {/* Nothing below this until the first question is answered. The
                fields differ by method, so drawing them early means drawing
                the wrong ones. */}
            {line.method === "account" ? (
              /* NO AMOUNT, NO CURRENCY, NO CHANGE - because none of them
                 happen. The whole outstanding figure moves onto the
                 account; nothing goes in the drawer and nothing comes out
                 of it. An amount box here would invite somebody to put
                 part of a bill on account, which is a different operation
                 the server does not offer and which this dialog must not
                 appear to. */
              <div className="pay-onaccount">
                <b>Nothing is collected now.</b> The whole outstanding
                amount moves onto the customer's account, where it is aged
                and chased with the rest of what they owe.
              </div>
            ) : line.method ? (
              <>
                {methodFields(line, i)}
                <div className="pay-field">
                  <label htmlFor={`pay-amt-${i}`}>Amount to collect</label>
                  <div className="pay-amount-row">
                    {currencyPick(line, i, "pay-amount-ccy")}
                    <input
                      id={`pay-amt-${i}`}
                      type="number" min="0" step="0.01"
                      className="pay-amount"
                      value={line.amount}
                      onChange={(e) => set(i, { amount: e.target.value })}
                      placeholder="0.00"
                    />
                  </div>
                </div>
                {converted(line)}
              </>
            ) : (
              <div className="muted small pay-hint">
                Choose how the money is coming in. What is asked next depends
                on the answer, so nothing is shown until it is given.
              </div>
            )}
          </div>
        );

        return (
          <div className="tender-line" key={i}>
            {/* HOW IT WAS PAID AND IN WHAT ARE LAID OUT, NOT FOLDED AWAY.
                Both are short lists answered on every single payment, and a
                dropdown costs two actions each: four actions, a few hundred
                times a day, with somebody waiting at the counter. `Choice`
                hands back to the dropdown on its own once a list passes four,
                so a pharmacy trading in nine currencies does not get nine
                keys across a 330px column. */}
            <div className="tender-row">
              <Choice
                value={line.method}
                onChange={(v) => set(i, {
                  method: v,
                  // A method change invalidates what belonged to the old one.
                  wallet: undefined, phone: undefined, scheme: undefined,
                  last4: undefined, auth: undefined,
                  currency_code: v === "medical_aid" ? base : line.currency_code,
                })}
                options={METHODS}
                ariaLabel="How it was paid"
                className="tender-method"
              />
              {lines.length > 1 && (
                <button
                  className="btn ghost small tender-drop"
                  aria-label="Remove this payment"
                  onClick={() => onChange(lines.filter((_, n) => n !== i))}
                >
                  <Trash size={14} />
                </button>
              )}
              <Choice
                value={line.currency_code}
                /* The same rule as the inline layout, from the same place:
                   a row that was settling the balance keeps settling it. */
                onChange={(v) => moveCurrency(line, i, v)}
                options={codes.map((c) => ({ value: c, label: c }))}
                ariaLabel="Currency"
                disabled={line.method === "medical_aid"}
                className="tender-ccy"
              />
              <input
                type="number" min="0" step="0.01" className="tender-amount"
                value={line.amount}
                onChange={(e) => set(i, { amount: e.target.value })}
                placeholder="0.00"
                aria-label="Amount"
              />
            </div>

            {methodFields(line, i)}

            {converted(line)}
          </div>
        );
      })}

      {/* THE NEXT ROW OPENS ON WHAT IS STILL OUTSTANDING.
          Somebody splitting a bill has already worked out the first amount;
          the second is whatever is left, and making them compute and type it
          is a keystroke and an arithmetic mistake waiting to happen. It is a
          starting figure, not a decision - it sits in a box they can type
          over. Nought is never prefilled, because a row that opens settled
          is a row somebody confirms without reading.

          The METHOD stays blank in the stacked layout. Prefilling the amount
          answers a question the cashier has already answered; naming a
          method would answer one they have not. */}
      {/* NOT BESIDE AN ACCOUNT TRANSFER. "On account" is the whole sale
          going unpaid, so a second row would be money collected against a
          bill that has already been moved somewhere else - two different
          answers to one question, and the server takes only one of them. */}
      {!lines.some((l) => l.method === "account") && (
      <button className={`btn ${stacked ? "secondary pay-add" : "ghost small"}`}
              onClick={() => onChange([...lines, {
                ...blankLine(base, stacked ? "" : "cash"),
                amount: balance > 0.005 ? balance.toFixed(2) : "",
              }])}>
        <Plus size={13} /> {stacked ? "Add another payment" : "Another payment"}
      </button>
      )}

      {/* NOTHING ON THE COUNTER IS NOT A SETTLED SALE.
          An empty basket gives nought owed and nought taken, which is a
          balance of zero, which rendered a green "Taking $0.00 of $0.00 —
          settles it exactly" above a till nobody had rung anything into. A
          mark of completion on an empty screen is the kind of small untruth
          that teaches people not to read the line at the moment it starts
          mattering. */}
      {showTotal && (
      <div className={`tender-total ${
        owed <= 0.005 && taken <= 0.005 ? "idle"
          : balance > 0.005 ? "short"
          : balance < -0.005 ? "over" : "exact"}`}>
        {owed <= 0.005 && taken <= 0.005 ? (
          <span className="muted">Nothing on the counter to pay for yet</span>
        ) : (
          <>
            <span>Taking <b>{money(taken)}</b> of {money(owed)}</span>
            {balance > 0.005 && <span><b>{money(balance)}</b> still owing</span>}
            {balance < -0.005 && <span><b>{money(-balance)}</b> change</span>}
            {Math.abs(balance) <= 0.005 && <span>settles it exactly</span>}
          </>
        )}
      </div>
      )}
    </div>
  );
}
