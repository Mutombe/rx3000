/** The figures along the bottom of a script, read before it is finished.
 *
 *  The incumbent puts a dozen of them there, and the reason is not
 *  bookkeeping: a dispenser reads them at a glance to know the script is right
 *  *before* handing it over. Margin belongs here rather than in a report next
 *  month, because it is how a good dispenser notices they are about to sell
 *  below cost, and by the time it reaches a report the medicine has gone.
 *
 *  The endpoint has computed all of it since it was written and nothing called
 *  it. So the whole thing existed except the one part that makes it useful:
 *  being on the screen where the decision is.
 *
 *  What is shown is what changes a decision. Gross, what the scheme carries,
 *  what the patient actually pays, and the margin — with the per-line detail
 *  folded away, because one bad line inside a profitable script is invisible in
 *  a total and is exactly what somebody occasionally needs to open.
 */
import { useEffect, useState } from "react";
import { CaretDown, CaretRight, Warning } from "@phosphor-icons/react";
import { api, money } from "../api";
import { BEFORE_THE_CLAIM, PATIENT_BEFORE_CLAIM, TERMS } from "../terms";
import { Figure, GhostRows } from "./Skeleton";
import Th from "./Th";
import { EmptyRow } from "./Empty";

interface Line {
  product_id: number; description: string; quantity: number;
  gross: number; cost: number; claim: number; no_claim: boolean;
  /** The medicine on its own, and the professional fee the scheme's model
   *  adds to it. `gross` is the two together, which is why a line could look
   *  as though it disagreed with the amount printed on the row. */
  medicine?: number; fee?: number;
  /** What the patient is left with on this line. Beside the claim, because the
   *  two move together the moment somebody sets one by hand. */
  levy?: number;
  /** The figure somebody set for this line, where they did. Null means the
   *  cover rule decided it. */
  claim_set?: number | null;
  margin_percent: number;
}
interface Totals {
  rx_gross: number; gross: number; nett: number; no_claim: number;
  /** The professional fee over the whole script. Nought on a cash patient,
   *  and on a scheme it is the difference between the amounts on the rows and
   *  the Gross under them - which is the whole reason it is on the screen. */
  fee: number;
  surcharge: number; vat: number; levy: number; tot_levy: number;
  claim: number; cost: number; profit: number; profit_percent: number;
  patient_pays: number;
}
interface Reply { lines: Line[]; totals: Totals; scheme: string; warning: string }

/** The priced lines for a basket, fetched once and shared.
 *
 *  Extracted from the component because the same numbers are wanted in two
 *  places: along the bottom of the script, and on each line as it is built.
 *  Two components each doing their own POST would price the same basket twice
 *  on every keystroke, and could disagree with each other for a render — which
 *  on a margin figure somebody is about to grant a discount against is worse
 *  than not showing it.
 */
export function useScriptPricing(
  items: { product_id: number; quantity: number; no_claim?: boolean;
           /** A price set by hand for this line, per unit. Absent on almost
            *  every line, which means "price it off the shelf". */
           unit_price?: number }[],
  medicalAidId?: number | null,
): Reply | null {
  const [data, setData] = useState<Reply | null>(null);
  const key = JSON.stringify(items) + `|${medicalAidId ?? ""}`;
  useEffect(() => {
    if (!items.length) { setData(null); return; }
    let live = true;
    api.post<Reply>("/api/script-totals", {
      items, medical_aid_id: medicalAidId ?? null,
    })
      .then((d) => { if (live) setData(d); })
      // A pricing figure that cannot be worked out must not stop anybody
      // dispensing. It simply does not appear.
      .catch(() => { if (live) setData(null); });
    return () => { live = false; };
  }, [key]);
  return data;
}

export default function ScriptTotals({ items, medicalAidId, data: given,
                                       variant = "bar", onGross }: {
  /** What is on the script now. Recomputed as it changes. */
  items: { product_id: number; quantity: number; no_claim?: boolean;
           unit_price?: number }[];
  medicalAidId?: number | null;
  /** The basket already priced by `useScriptPricing`. Given, it is used as it
   *  is and nothing is fetched a second time. */
  data?: Reply | null;
  /** "footer" is one ruled line under a table: the figures, and nothing that
   *  opens. The rows above it already carry each line's amount and margin. */
  variant?: "bar" | "footer";
  /** WHAT TO DO WITH A GROSS SOMEBODY TYPES OVER.
   *
   *  Given, the Gross figure in the footer becomes a field. The number itself
   *  is a sum and cannot be stored - there is nowhere in the system for "this
   *  script is 15.00 because somebody said so" to live, and a total that
   *  disagreed with the rows above it would be the exact fault the line
   *  editor was built to remove. So the handler is handed the figure that was
   *  typed and moves the LINES to make it true, through the price path they
   *  already go through, with the same authorisation and the same record.
   *
   *  Absent, the figure is drawn as it always was. */
  onGross?: (target: number) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  /** The Gross being typed over, as text, or null when it is just a figure. */
  const [grossDraft, setGrossDraft] = useState<string | null>(null);
  const [grossBusy, setGrossBusy] = useState(false);

  async function commitGross() {
    const typed = Number(grossDraft);
    setGrossDraft(null);
    if (!onGross || grossDraft === null || grossDraft.trim() === "") return;
    if (!Number.isFinite(typed) || typed < 0) return;
    // Typed back to what it already was is not a change and must not ask
    // anybody for a password.
    if (t && Math.abs(typed - t.gross) < 0.005) return;
    setGrossBusy(true);
    try {
      await onGross(typed);
    } finally {
      setGrossBusy(false);
    }
  }
  const fetched = useScriptPricing(given === undefined ? items : [], medicalAidId);
  const data = given === undefined ? fetched : given;

  /* SCOPED LOADING.
   *
   * `if (!data) return null` meant the whole strip did not exist until the
   * server had priced the basket, so every keystroke on a script made a row of
   * eight figures appear from nothing and shove the table it belongs under. The
   * labels are not priced by anybody: Gross, VAT, Cost and Margin say the same
   * words on every script in the country, and the two that vary are read off
   * TERMS and the scheme's own name.
   *
   * So the strip stands as soon as there is a basket to total, and the amounts
   * alone pulse. An EMPTY basket is a different thing from an unpriced one, and
   * that is the one case where nothing is drawn: there is genuinely nothing to
   * put a figure against. */
  if (!items.length) return null;
  const ready = !!data;
  const t = data?.totals;

  // The sums of the table, drawn as the table's last row. A total is a fact
  // about the columns above it, and a total in a card of its own under the
  // table reads as a separate thing to go and look at.
  if (variant === "footer") {
    return (
      <div className={`st-foot${data?.warning ? " st-loss" : ""}`}
           role="group" aria-label="Script totals">
        {/* GROSS IS THE ONE FIGURE HERE THAT IS AN INSTRUCTION AS WELL AS A
            FACT. The rest of the strip is arithmetic about the script - VAT,
            cost, margin, what the scheme carries - and typing over any of
            them would be asking the pharmacy to believe something untrue. A
            gross is what the pharmacy is charging, which is theirs to decide:
            a round figure for a regular, a total matched to what a patient
            has in their hand.
            Typed here it is spread back over the lines in proportion, so
            every row, the claim, the margin and the till agree with it
            afterwards. What cannot happen is a total that disagrees with the
            rows above it. */}
        <span className={`st-foot-cell st-foot-gross${grossBusy ? " is-busy" : ""}`}>
          <span>Gross</span>
          {onGross && t ? (
            grossDraft !== null ? (
              <input
                className="st-gross-input mono"
                type="number" step="0.01" min={0}
                autoFocus
                aria-label="What this script comes to in all"
                value={grossDraft}
                onChange={(e) => setGrossDraft(e.target.value)}
                onFocus={(e) => e.currentTarget.select()}
                onBlur={() => { void commitGross(); }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") { e.preventDefault(); void commitGross(); }
                  if (e.key === "Escape") { e.preventDefault(); setGrossDraft(null); }
                }}
              />
            ) : (
              <b>
                <button type="button" className="st-gross-open"
                        disabled={grossBusy}
                        title={"What this script comes to. Type a figure and "
                               + "the lines are moved in proportion to make it "
                               + "true - the same authorisation as changing one "
                               + "price."}
                        onClick={() => setGrossDraft(t.gross.toFixed(2))}>
                  {grossBusy ? "working…" : money(t.gross)}
                </button>
              </b>
            )
          ) : (
            <b><Figure ready={ready} w="8ch">{t && money(t.gross)}</Figure></b>
          )}
        </span>
        {/* THE WARNING BELONGS BESIDE THE FIGURE IT IS ABOUT.
            It was the first thing in the strip, and `margin-right: auto` on
            it then pushed everything else to the far end: measured on an
            1,100px strip, the sentence sat at the left edge with Gross, Cost
            and Margin bunched 500 pixels away at the right. A sentence that
            far from the number it explains is a sentence about nothing -
            "Amoxicillin 500mg is 93.60 below cost" is about the Gross and
            the Margin, and the eye has to cross the whole strip to join them.
            Asked for directly: the message should be just after Gross, not
            at the far right end.
            It keeps `margin-right: auto`, so Cost and Margin still hold the
            right-hand end where they have always been. The dense console
            places every cell by explicit grid column, so its layout - Gross
            left, the message in the middle, Cost and Margin over their own
            table columns - is unchanged by the move. */}
        {data?.warning && (
          <span className="st-foot-warn" title={data.warning}>
            <Warning size={13} weight="fill" />
            {/* The sentence is its own element so it can ellipsise. As a bare
                text node beside the icon it was clipped by the flex box with
                no ellipsis at all, and a message cut mid-word reads as
                something broken rather than as something shortened. */}
            <span className="st-warn-text">{data.warning}</span>
          </span>
        )}
        {/* THERE IS NO FEE CELL, AND THE REASON IS WORTH KEEPING.
            One stood here. It was added because the footer read higher than
            the rows it totals - 3,468.00 of rows under a Gross of 5,202.00 -
            and printing the difference made the two reconcile. The difference
            was a PROFESSIONAL FEE that `pricing.price_line` estimates from
            the scheme's fee model, and the mistake was taking it for part of
            the price. It is not. No sale this product has ever written
            charges a fee: `prescriptions_router` bills
            `billed_per_unit() * quantity` and nothing else. A dispensing fee
            is the FUNDER'S figure, and it arrives in their adjudication.
            So the rows were right and the footer was wrong, and the fix was
            to take the fee out of Gross rather than to print it. Gross is now
            what the sale will charge, the footer equals its own rows, and
            there is nothing left for a cell here to explain. */}
        <span className={`st-foot-cell st-foot-cost`}>
          <span>Cost</span>
          <b><Figure ready={ready} w="8ch">{t && money(t.cost)}</Figure></b>
        </span>
        {/* THE AMOUNT ONLY. The percentage was the second half of this cell
            and it is the half nobody acts on: a dispenser deciding whether a
            script is worth doing reads the money, and the percentage made the
            cell too wide to sit on the Margin column it belongs under. It is
            still on every line's own margin tag, where a proportion is about
            one medicine and means something. */}
        <span className={`st-foot-cell st-foot-margin${
          t && t.profit < 0 ? " is-bad" : ""}`}>
          <span>Margin</span>
          <b><Figure ready={ready} w="8ch">{t && money(t.profit)}</Figure></b>
        </span>
      </div>
    );
  }

  return (
    <div className={`st-bar${data?.warning ? " st-loss" : ""}`}>
      {/* Selling below cost is not a rounding question, and should not be left
          for somebody to spot in a column of ten numbers. */}
      {data?.warning && (
        <p className="st-warning">
          <Warning size={15} weight="fill" />
          <span>{data.warning}</span>
        </p>
      )}

      <div className="st-figures">
        <div><span>Gross</span><b><Figure ready={ready} w="8ch">{t && money(t.gross)}</Figure></b></div>
        {t && t.claim > 0.005 && (
          <div><span>{data?.scheme || "Scheme"} pays</span><b>{money(t.claim)}</b></div>
        )}
        {/* A shortfall only exists where a scheme was billed and did not
            cover it all. A private patient paying cash is paying the price,
            not a shortfall, and calling it one would be wrong on every cash
            sale, which is most of them - and on a scheme script it is wrong
            until the claim has been answered, which while this strip is being
            read it has not. */}
        <div className="st-lead" title={BEFORE_THE_CLAIM}>
          <span>{PATIENT_BEFORE_CLAIM}</span>
          <b><Figure ready={ready} w="8ch">{t && money(t.patient_pays)}</Figure></b>
        </div>
        {/* The two halves of it, kept apart because a patient querying the
            amount is querying one and not the other: the levy is a term of
            their cover, the excess is a consequence of what was dispensed. */}
        {t && t.levy > 0.005 && (
          <div><span>{TERMS.levy}</span><b>{money(t.levy)}</b></div>
        )}
        {t && t.surcharge > 0.005 && (
          <div><span>{TERMS.aboveRate}</span><b>{money(t.surcharge)}</b></div>
        )}
        {/* No fee here either — see the footer variant above for why there
            is no such thing to show. The server now returns nought for it. */}
        <div><span>VAT</span><b><Figure ready={ready} w="7ch">{t && money(t.vat)}</Figure></b></div>
        <div><span>Cost</span><b><Figure ready={ready} w="8ch">{t && money(t.cost)}</Figure></b></div>
        <div className={t && t.profit < 0 ? "is-bad" : ""}>
          <span>Margin</span>
          <b><Figure ready={ready} w="12ch">{t && <>{money(t.profit)} · {t.profit_percent}%</>}</Figure></b>
        </div>
      </div>

      <button type="button" className="btn ghost small st-toggle"
              onClick={() => setOpen((o) => !o)}>
        {open ? <CaretDown size={12} /> : <CaretRight size={12} />}
        {open ? "Hide the lines" : <>Line by line (
          <Figure ready={ready} w="2ch">{data?.lines.length}</Figure>)</>}
      </button>

      {open && (
        <table className="dt st-lines">
          <thead>
            <tr>
              <Th>Item</Th><Th className="num">Qty</Th>
              <Th className="num">Medicine</Th><Th className="num">Fee</Th>
              <Th className="num">Gross</Th><Th className="num">Cost</Th>
              <Th className="num">Claimed</Th><Th className="num">Margin</Th>
            </tr>
          </thead>
          {!data ? (
            <GhostRows cols={8} rows={3} secondLine={[0]}
                       widths={["70%", "30%", "50%", "40%", "50%", "50%",
                                "50%", "40%"]} />
          ) : (
          <tbody>
            {data.lines.map((l) => (
              <tr key={l.product_id} className={l.margin_percent < 0 ? "row-flag" : ""}>
                <td>
                  {l.description}
                  {l.no_claim && <div className="muted small">not claimed</div>}
                </td>
                <td className="num">{l.quantity}</td>
                {/* The two halves of the gross, because the amount on the
                    console row is the first of them and a dispenser comparing
                    the two should not have to work out the difference. */}
                <td className="num">{money(l.medicine ?? l.gross)}</td>
                <td className="num muted">{l.fee ? money(l.fee) : "none"}</td>
                <td className="num">{money(l.gross)}</td>
                <td className="num muted">{money(l.cost)}</td>
                <td className="num">{l.claim ? money(l.claim) : <span className="muted">None</span>}</td>
                <td className={`num${l.margin_percent < 0 ? " is-bad" : ""}`}>
                  {l.margin_percent}%
                </td>
              </tr>
            ))}
          
              {data.lines.length === 0 && (
                <EmptyRow cols={8} title="Nothing has been dispensed on this script">
                  The items, what they were worth and what the scheme took appear here once something goes out.
                </EmptyRow>
              )}
            </tbody>
          )}
        </table>
      )}
    </div>
  );
}
