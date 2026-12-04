/** Say that a settled sale was taken on a different instrument.
 *
 *  WHY THIS EXISTS
 *
 *  INV261100442 at Chinamano was paid by card and rung up as cash. The sale
 *  said "Cash (USD)" and there was nowhere in the product to say otherwise.
 *  The cash-up sheet absorbs it on the night — the drawer comes up short, the
 *  card row is corrected against the terminal slip — but that records a
 *  DISCREPANCY, not the fact, and the sale goes on reading cash for ever.
 *
 *  WHAT IT CAN AND CANNOT DO. Only which instrument the money arrived on. The
 *  amount, the currency, the invoice total, the VAT and the claim's figures
 *  are untouchable here and the server refuses every one of them — see
 *  `services/retender.py`, which also posts the correcting journal entry,
 *  because a correction that left the books saying cash would be the same lie
 *  in a second place.
 *
 *  THE REASON IS NOT OPTIONAL, and it is offered rather than typed. A
 *  correction to a settled sale with nothing written against it cannot be
 *  told apart from a mistake, and a counter asked to compose a sentence at
 *  half past five writes "correction".
 */
import { useEffect, useMemo, useState } from "react";
import { CreditCard, Money, DeviceMobile, Bank, Notebook } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import { useToast } from "./Toast";
import ModalClose from "./ModalClose";
import type { Tender } from "../types";

/** The ways money can arrive at a till, and nothing else.
 *
 *  `medical_aid` is deliberately absent and the server refuses it too: a
 *  scheme's share is not a till tender, so offering it here would be a way to
 *  turn a patient's payment into a claim without raising one.
 */
const WAYS = [
  { value: "cash", label: "Cash", Icon: Money },
  { value: "card", label: "Card", Icon: CreditCard },
  { value: "mobile_money", label: "Mobile money", Icon: DeviceMobile },
  { value: "eft", label: "Bank transfer", Icon: Bank },
  { value: "account", label: "On account", Icon: Notebook },
];

/** What actually happens, in the words it happens in.
 *
 *  Pressing one fills the box rather than replacing it, so the sentence can
 *  be finished — "…, terminal slip 0042" — which is what makes it worth
 *  reading six weeks later at reconciliation.
 */
const USUALLY = [
  "Taken on the card machine, rung up as cash",
  "Swiped in ZiG, rung up in USD — terminal slip ",
  "Paid by EcoCash, rung up as cash",
  "Cash was taken, rung up as card",
  "The wrong instrument was chosen at the till",
];

interface Instrument {
  id: number;
  code: string;
  name: string;
  method: string;
  active?: boolean;
  /** What this instrument can actually take. A card machine on a dual
   *  account takes both; `cash_usd` takes one. */
  currencies?: string[];
}

export default function CorrectTender({
  saleId, saleNumber, tenders, onDone, onCancel,
}: {
  saleId: number;
  saleNumber: string;
  tenders: Tender[];
  /** The sale has changed; the page should read it again. */
  onDone: () => void;
  onCancel: () => void;
}) {
  const toast = useToast();
  // Change given back is held as a negative tender and is not a way anybody
  // paid, so it is not offered. The server refuses it as well.
  const payments = (tenders || []).filter((t) => !t.is_change && t.amount > 0);
  const [tenderId, setTenderId] = useState<number | null>(
    payments.length === 1 ? payments[0].id : null);
  const [method, setMethod] = useState("");
  const [instrument, setInstrument] = useState("");
  /** WHICH CURRENCY THE MONEY ARRIVED IN, which is not the same question as
   *  which instrument, and was the one nobody could answer.
   *
   *  Unlike the method, this OPENS ON WHAT WAS RECORDED rather than blank.
   *  The method opens blank because the old dialog's pre-selection was a
   *  guess nobody had made; the currency on the row is a thing the till
   *  actually wrote down, and most corrections do not touch it. Blank here
   *  would make every instrument correction answer a second question it has
   *  no opinion about. */
  const [currency, setCurrency] = useState("");
  const [why, setWhy] = useState("");
  const [instruments, setInstruments] = useState<Instrument[] | null>(null);
  const [saving, setSaving] = useState(false);

  // The pharmacy's own instruments, so a correction names the card machine or
  // the wallet this shop actually has rather than a generic word. Fetched
  // when the dialog opens, not when the page does: most visits to a sale
  // never open this.
  useEffect(() => {
    let alive = true;
    api.get<Instrument[]>("/api/payment-instruments")
      .then((rows) => { if (alive) setInstruments(rows || []); })
      // A LIST THAT DID NOT ARRIVE IS NOT AN EMPTY LIST. The correction can
      // still be made on the method alone, which is the half that moves the
      // cash-up and the ledger, so this degrades rather than blocks.
      .catch(() => { if (alive) setInstruments([]); });
    return () => { alive = false; };
  }, []);

  const chosen = payments.find((t) => t.id === tenderId) || null;
  const forMethod = (instruments || []).filter(
    (i) => i.method === method && i.active !== false);

  /* The currency follows the payment being corrected until somebody says
     otherwise, and is re-pointed whenever a different payment is chosen. */
  const was = (chosen?.currency_code || "").toUpperCase();
  useEffect(() => { setCurrency(was); }, [was]);

  /** The currencies this correction could land in: the named instrument's,
   *  or everything the chosen method's instruments can take between them.
   *  Never a list the server would then refuse. */
  const codes = useMemo(() => {
    const pool = instrument
      ? forMethod.filter((i) => i.code === instrument) : forMethod;
    const seen = new Set<string>(was ? [was] : []);
    pool.forEach((i) => (i.currencies || []).forEach(
      (c) => seen.add((c || "").toUpperCase())));
    return [...seen].filter(Boolean).sort();
  }, [forMethod, instrument, was]);

  const ready = !!chosen && !!method && why.trim().length >= 8 && !saving;

  async function save() {
    if (!chosen || !ready) return;
    setSaving(true);
    try {
      const done = await api.post<{ moved: number; from_method: string;
                                    to_method: string; journal_reference: string;
                                    from_currency: string; to_currency: string;
                                    amount_now: number }>(
        `/api/pos/sales/${saleId}/retender`,
        { tender_id: chosen.id, method, instrument,
          currency_code: currency, why: why.trim() });
      /* SAY THE FIGURE THEY WILL NOW SEE. After a currency correction the
         sheet reads 665.00 ZWG where it read 19.00 USD, and a message that
         only mentioned the old figure would read as if nothing happened. */
      const turned = done.to_currency !== done.from_currency;
      toast.ok(
        `${saleNumber}: ${money(done.moved)} moved from ${done.from_method} `
        + `to ${done.to_method}`
        + (turned
           ? `, now ${money(done.amount_now)} ${done.to_currency} instead of `
             + `${done.from_currency}` : "")
        + (done.journal_reference ? `, posted as ${done.journal_reference}` : ""));
      onDone();
    } catch (wrong: any) {
      // The server's own sentence, which names what it refused and why. This
      // component could only manage "could not save".
      toast.error(errorText(wrong) || "The correction was refused.");
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onCancel} />
        <h2>How was this actually paid?</h2>

        <p className="muted small">
          This changes which instrument the money arrived on and which
          currency it arrived in, and moves it in the books to match. It does
          not change what {saleNumber} is worth, what was tendered, or
          anything the funder was told.
        </p>

        {payments.length === 0 ? (
          <p className="alert warn">
            There are no payments recorded against this sale, so there is
            nothing to correct. A sale that was never settled is paid at the
            till rather than corrected here.
          </p>
        ) : (
          <>
            {/* Asked only when there is a question. One payment is the one
                being corrected and making somebody choose it is a tap that
                answers itself. */}
            {payments.length > 1 && (
              <div className="field">
                <span>Which payment</span>
                <div className="pay-methods" role="radiogroup"
                     aria-label="Which payment">
                  {payments.map((t) => (
                    <button key={t.id} type="button" role="radio"
                            aria-checked={t.id === tenderId}
                            className={`pay-method${t.id === tenderId ? " on" : ""}`}
                            onClick={() => setTenderId(t.id)}>
                      <span className="pay-method-name">
                        {money(t.amount)} {t.currency_code}
                      </span>
                      <span className="muted small">
                        {t.instrument_name || t.method}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="field">
              <span>
                It was actually taken on
                {chosen && (
                  <span className="muted small">
                    {" "}· recorded as {chosen.instrument_name || chosen.method}
                  </span>
                )}
              </span>
              <div className="pay-methods" role="radiogroup"
                   aria-label="It was actually taken on">
                {WAYS.map((w) => (
                  <button key={w.value} type="button" role="radio"
                          aria-checked={method === w.value}
                          className={`pay-method${method === w.value ? " on" : ""}`}
                          onClick={() => { setMethod(w.value); setInstrument(""); }}>
                    <w.Icon size={22} weight={method === w.value ? "fill" : "regular"} />
                    <span className="pay-method-name">{w.label}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* WHICH card machine, WHICH wallet. Offered where the pharmacy
                has more than one on that method, and skipped where it does
                not: a choice of one is not a choice. */}
            {forMethod.length > 1 && (
              <label className="field">
                <span>Which one</span>
                <select value={instrument}
                        onChange={(e) => setInstrument(e.target.value)}>
                  <option value="">Not saying which</option>
                  {forMethod.map((i) => (
                    <option key={i.id} value={i.code}>{i.name}</option>
                  ))}
                </select>
              </label>
            )}

            {/* AND IN WHICH CURRENCY, which is the half the card machine
                decides and the till cannot know.

                A dual-account terminal charges USD or ZiG at the moment the
                customer taps, after the cashier has already pressed the
                green button on a tender that opened in the base currency.
                Offered only where the instrument really takes more than one
                — `cash_usd` takes one, and a choice of one is not a choice.

                The figure does not move: it is re-expressed. 19.00 base is
                665.00 ZWG at the rate of the day the sale was taken, which
                is the slip in their hand to the cent. */}
            {method && codes.length > 1 && (
              <div className="field">
                <span>
                  In which currency
                  {was && (
                    <span className="muted small"> · recorded as {was}</span>
                  )}
                </span>
                <div className="pay-methods" role="radiogroup"
                     aria-label="In which currency">
                  {codes.map((c) => (
                    <button key={c} type="button" role="radio"
                            aria-checked={currency === c}
                            className={`pay-method${currency === c ? " on" : ""}`}
                            onClick={() => setCurrency(c)}>
                      <span className="pay-method-name">{c}</span>
                    </button>
                  ))}
                </div>
                {currency && currency !== was && (
                  <p className="muted small">
                    The same money, written down in {currency} at the rate of
                    the day {saleNumber} was taken. What the sale is worth,
                    what the funder was told and what the books say do not
                    change — only the column the cash-up files it under.
                  </p>
                )}
              </div>
            )}

            <label className="field">
              <span>What happened</span>
              <input value={why} onChange={(e) => setWhy(e.target.value)}
                     placeholder="Taken on the card machine, rung up as cash" />
            </label>
            <div className="chip-row">
              {USUALLY.map((said) => (
                <button key={said} type="button" className="btn ghost small"
                        onClick={() => setWhy(said)}>
                  {said}
                </button>
              ))}
            </div>

            <div className="modal-actions">
              <button className="btn secondary" onClick={onCancel}>
                Leave it as it is
              </button>
              <button className="btn" disabled={!ready} onClick={save}>
                {saving ? "Correcting…" : "Correct how it was paid"}
              </button>
            </div>
            {!ready && !saving && (
              /* WHY THE BUTTON IS OFF, rather than a button that refuses
                 after it is pressed. */
              <p className="muted small">
                {!chosen ? "Choose which payment this is about."
                 : !method ? "Say what it was actually taken on."
                 : "Say what happened, in a few words — it is the only thing "
                   + "that tells the next person reading this sale apart from "
                   + "a mistake."}
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
