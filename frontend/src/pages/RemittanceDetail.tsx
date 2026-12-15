/** One payment from one funder, and what it did to the claims it names.
 *
 *  The listing could say CIMAS paid ninety-one dollars against a hundred and
 *  fourteen, that five lines came back short and two matched nothing, and gave
 *  no way to find out which. That is the whole job: a shortfall is not work
 *  until you can see whose claim it was and why, and decide whether the patient
 *  owes it or the pharmacy swallows it.
 *
 *  Both of those are real money leaving, so neither happens without a reason
 *  written down. "Reduced by the member's levy" is billed on; "not on the
 *  formulary" usually is not, and a pharmacy that writes off both without
 *  looking is one paying its patients' levies for them.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowCounterClockwise, FileText, PencilSimple, Warning, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useParams } from "react-router-dom";
import Th from "../components/Th";
import { badgeOf } from "../verdict";

interface Line {
  id: number; line_number: number; claim_reference: string;
  policy_number: string; member_name: string; service_date: string | null;
  amount_claimed: number; amount_allowed: number; amount_paid: number;
  variance: number; reason_code: string; reason: string; status: string;
  claim_id: number | null; gateway_transaction_id: string;
  written_off: boolean; patient_billed: boolean; resolution_note: string;
}
interface Reason { reason_code: string; reason: string; lines: number; amount: number }
interface Advice {
  id: number; remittance_number: string; funder_id: string;
  payment_date: string | null; payment_reference: string; currency_code: string;
  status: string; line_count: number;
  total_claimed: number; total_paid: number;
  shortfall: number; outstanding: number;
  // NEITHER PAID NOR REFUSED, AND BOTH WERE ARRIVING UNREAD. The server has
  // sent `held_says` since it learnt to tell a held claim from a refused one,
  // and this page never declared the field, so the sentence that stops a
  // pharmacy writing off money the scheme was always going to pay reached
  // nothing. `wrong_money_says` is the same shape and the same stakes.
  held: number; held_value: number; held_says: string;
  wrong_money: number; wrong_money_value: number; wrong_money_says: string;
  counts: Record<string, number>; unmatched: number;
  by_reason: Reason[]; lines: Line[];
}

/** What each state means at a glance, in the reader's terms not the table's. */
const STATE: Record<string, string> = {
  matched: "paid in full", short_paid: "short paid", rejected: "refused",
  unmatched: "No claim found", overpaid: "overpaid",
  // HELD IS NOT REFUSED, and this map did not carry it although the server has
  // sent it for as long as it has distinguished them. An unmapped state falls
  // through to the raw string, so the one line a pharmacy must not write off
  // was labelled "suspended" in a column of plain English.
  suspended: "held by the funder",
  // PAID, IN MONEY THE CLAIM IS NOT HELD IN. Not a shortfall and not a
  // refusal: their figures match ours because they quote our own number back
  // in their currency, so nothing in this table's arithmetic can show it.
  wrong_money: "paid in another currency",
};

type Action = "bill_patient" | "write_off" | "reopen";

export default function RemittanceDetail() {
  const { id } = useParams();
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [error, setError] = useState("");
  // Asking for the reason in the row itself was the first attempt and it broke
  // the row. The action column is sized by counting the buttons it holds and
  // clips whatever exceeds that, so an input beside two buttons pushed both
  // past the clip and they stopped being clickable at all — caught by trying to
  // click one, not by looking at it. A modal also suits the question better:
  // "why is the pharmacy absorbing this" deserves more than a box three
  // characters wide.
  const [asking, setAsking] = useState<{ line: Line; action: Action } | null>(null);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  const toast = useToast();

  const load = useCallback(() => {
    api.get<Advice>(`/api/remittances/${id}`)
      .then(setAdvice)
      .catch((e) => setError(errorText(e, "That advice could not be opened.")));
  }, [id]);
  useEffect(() => { setAdvice(null); load(); }, [load]);

  async function resolve(line: Line, action: Action, note = "") {
    setBusy(line.id);
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setAsking(null);
      await api.post(
        `/api/remittances/lines/${line.id}/resolve?action=${action}`
        + `&note=${encodeURIComponent(note)}`, {});
      toast.ok(action === "bill_patient" ? "Billed to the patient."
             : action === "write_off" ? "Written off."
             : "Reopened.");
      setWhy("");
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be recorded. Nothing was saved."));
    } finally {
      setBusy(null);
    }
  }

  /** Every figure on this page, in the money the FUNDER paid in.
   *
   *  NOT THE BASE CURRENCY, WHICH IS WHAT `money()` ASSUMES. An advice is
   *  one payment in one currency and every figure on it - claimed, paid,
   *  short, each line - is in that currency, because the funder quotes our
   *  own numbers back in their own money.
   *
   *  Rendered and looked at, 15 December 2026: a ZiG advice for 227.00
   *  headed this page "PAID $227.00" in the largest type on it, over a panel
   *  explaining that it was not paid in dollars. The warning was right and
   *  the figure above it was the error the warning is about.
   *
   *  An advice that names no currency gets no symbol rather than the wrong
   *  one: a bare figure is honest about not knowing, and "Currency: Not
   *  stated" beside it says so in words.
   */
  const theirs = (n: number | undefined | null) =>
    money(n, advice?.currency_code ? `${advice.currency_code} ` : "");

  const open = advice?.lines.filter(
    (l) => (l.status === "short_paid" || l.status === "rejected")
           && !l.written_off && !l.patient_billed) ?? [];

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Remittances", to: "/remittances" },
              { label: advice?.remittance_number ?? "This advice" }]}
      eyebrow="Remittance advice"
      title={advice?.remittance_number ?? ""}
      subtitle={advice?.funder_id}
      loading={!advice && !error}
      error={error}
      facts={[
        /* Claimed, paid, short, still to settle: the four columns every advice
           is read down, written here rather than fetched. Only the money
           waits. */
        { label: "Claimed",
          value: <Figure ready={!!advice} w="9ch">{advice && theirs(advice.total_claimed)}</Figure> },
        { label: "Paid",
          value: <Figure ready={!!advice} w="9ch">{advice && theirs(advice.total_paid)}</Figure>,
          hint: advice?.payment_date ? `on ${fmtDate(advice.payment_date)}` : undefined },
        { label: "Short",
          value: <Figure ready={!!advice} w="9ch">
            {advice && (advice.shortfall > 0.005 ? theirs(advice.shortfall) : "nothing")}
          </Figure> },
        { label: "Still to settle",
          value: <Figure ready={!!advice} w="9ch">
            {advice && (advice.outstanding > 0.005 ? theirs(advice.outstanding) : "nothing")}
          </Figure>,
          hint: advice && open.length ? `${open.length} lines` : undefined },
      ]}
    >
      {/* The accusation waits for the figures, because a page that has not
          heard back cannot say anybody paid for something we never sent. */}
      {advice && (
        <>
          {advice.unmatched > 0 && (
            <div className="alert warn">
              <Warning size={16} weight="fill" />
              <span>
                <b>{advice.unmatched} line{advice.unmatched === 1 ? "" : "s"} match no
                claim of ours.</b> Either they have paid for something this
                pharmacy never sent, or the reference we submitted was wrong.
                Both are worth a telephone call before the money is banked
                against the wrong thing.
              </span>
            </div>
          )}
        </>
      )}

      {/* Three panel headings, six field labels and eleven column heads, all of
          them true of any advice from any funder and none of them fetched.
          Behind the gate a reader chasing a shortfall waited on a blank page
          and then had the whole advice land at once. The words stay put now
          and only the money pulses. */}
      <div className="grid cols-2">
        <Panel title="The payment">
          <dl className="kv">
            <dt>Funder</dt>
            <dd><Figure ready={!!advice} w="14ch">{advice?.funder_id}</Figure></dd>
            <dt>Paid on</dt>
            <dd>
              <Figure ready={!!advice} w="11ch">
                {advice && (advice.payment_date ? fmtDate(advice.payment_date) : "No date")}
              </Figure>
            </dd>
            <dt>Their reference</dt>
            <dd className="mono">
              <Figure ready={!!advice} w="14ch">
                {advice && (advice.payment_reference || "none")}
              </Figure>
            </dd>
            <dt>Currency</dt>
            {/* SAID IN WORDS WHERE IT IS MISSING. A blank here is now a real
                state - an advice whose own document never named a currency -
                and it is the state that stops claims being settled, so it is
                the last thing to render as an empty cell. */}
            <dd><Figure ready={!!advice} w="9ch">
              {advice && (advice.currency_code || "Not stated")}
            </Figure></dd>
            <dt>Lines</dt>
            <dd><Figure ready={!!advice} w="3ch">{advice?.line_count}</Figure></dd>
            <dt>State</dt>
            <dd>
              <Figure ready={!!advice} w="10ch">
                {advice && (
                  <span className={`badge ${advice.status === "settled" ? "ok"
                    : advice.status === "rejected" ? "danger" : "warn"}`}>
                    {advice.status}
                  </span>
                )}
              </Figure>
            </dd>
          </dl>
        </Panel>

        {/* NEITHER OF THESE IS A SHORTFALL, AND BOTH LOOK LIKE ONE.
            On screen rather than behind a hint, deliberately: see Panel's own
            note - anything somebody needs in order not to make a mistake
            stays on screen. The mistake here is billing a patient for
            medicine the scheme has already paid for. */}
        {advice?.wrong_money_says ? (
          <Panel title="Paid, but not in the money these claims are held in">
            <p className="alert warn">
              <Warning weight="fill" aria-hidden /> <span>{advice.wrong_money_says}</span>
            </p>
          </Panel>
        ) : null}
        {advice?.held_says ? (
          <Panel title="Held by the funder, not refused">
            <p className="alert warn">
              <Warning weight="fill" aria-hidden /> <span>{advice.held_says}</span>
            </p>
          </Panel>
        ) : null}

        {/* "Every line paid in full" is the best news on this page and the
            worst thing to say before the lines have been read. */}
        <Panel title="Why they held money back" count={advice?.by_reason.length}
               empty={advice ? "Every line paid in full." : undefined}>
          {/* Ranked, because the top one or two reasons are usually the
              whole story and are what goes back to the funder. */}
          <table className="dt">
            <thead>
              <tr><Th>Reason</Th><Th className="num">Lines</Th><Th className="num">Amount</Th></tr>
            </thead>
            {!advice ? (
              <GhostRows cols={3} rows={3} widths={["80%", "30%", "45%"]} secondLine={[0]} />
            ) : (
              <tbody>
                {advice.by_reason.map((r) => (
                  <tr key={r.reason_code}>
                    <td>
                      <span className="mono small">{r.reason_code}</span>
                      <div className="muted small">{r.reason}</div>
                    </td>
                    <td className="num">{r.lines}</td>
                    <td className="num">{theirs(r.amount)}</td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </Panel>
      </div>

      <Panel title="Every line on the advice" count={advice?.lines.length}>
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <th>#</th><Th>Claim</Th><Th>Member</Th>
                <Th className="num">Claimed</Th><Th className="num">Paid</Th>
                <Th className="num">Short</Th><Th>What happened</Th>
                <th className="actions" />
              </tr>
            </thead>
            {!advice ? (
              <GhostRows cols={8} rows={3} secondLine={[2, 6]}
                         widths={["20%", "70%", "70%", "45%", "45%", "45%", "60%", "40%"]} />
            ) : (
              <tbody>
                {advice.lines.map((l) => {
                  const settled = l.written_off || l.patient_billed;
                  const owed = (l.status === "short_paid" || l.status === "rejected")
                               && !settled;
                  return (
                    <tr key={l.id} className={owed ? "row-flag" : ""}>
                      <td className="muted">{l.line_number}</td>
                      <td className="mono">
                        {l.claim_id
                          ? <EntityLink kind="claim" id={l.claim_id}>{l.claim_reference}</EntityLink>
                          : (l.claim_reference || "none")}
                      </td>
                      <td>
                        {l.member_name
                          ? <span className="tone-person">{l.member_name}</span>
                          : <span className="muted">Nobody named</span>}
                        {l.policy_number && (
                          <div className="muted small mono">{l.policy_number}</div>
                        )}
                      </td>
                      <td className="num">{theirs(l.amount_claimed)}</td>
                      <td className="num">{theirs(l.amount_paid)}</td>
                      <td className={`num${l.variance > 0.005 ? " cu-diff" : ""}`}>
                        {/* A WRONG-MONEY LINE OWES ALL OF IT, IN A CURRENCY
                            THIS COLUMN IS NOT IN. Its variance is the whole
                            claim in the CLAIM's money, not the advice's, so
                            printing it here under the funder's currency
                            would be a third figure in a fourth money. Said
                            in words instead. */}
                        {l.status === "wrong_money"
                          ? "all of it, until the rate is agreed"
                          : l.variance > 0.005 ? theirs(l.variance) : "none"}
                      </td>
                      <td>
                        <span className={`badge ${badgeOf(l.status)}`}>
                          {STATE[l.status] ?? l.status}
                        </span>
                        {l.reason && <div className="muted small">{l.reason}</div>}
                        {/* Kept apart from the funder's own words, so a line
                            resolved twice does not rewrite what they said. */}
                        {l.resolution_note && (
                          <div className="muted small">{l.resolution_note}</div>
                        )}
                        {l.patient_billed && <span className="badge">Billed on</span>}
                        {l.written_off && <span className="badge">Written off</span>}
                      </td>
                      <td className="actions">
                        {owed ? (
                          <>
                            <button className="btn secondary small"
                                    onClick={() => { setWhy(""); setAsking({ line: l, action: "bill_patient" }); }}><FileText size={14} weight="bold" /> 
                              Bill patient
                            </button>
                            <button className="btn small ghost"
                                    onClick={() => { setWhy(""); setAsking({ line: l, action: "write_off" }); }}><PencilSimple size={14} weight="bold" /> 
                              Write off
                            </button>
                          </>
                        ) : settled ? (
                          <BusyButton className="btn small ghost"
                                      disabled={busy === l.id}
                                      onClick={() => resolve(l, "reopen")}><ArrowCounterClockwise size={14} weight="bold" /> 
                            Reopen
                          </BusyButton>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            )}
          </table>
        </div>
      </Panel>

      {asking && (
        <div className="modal-backdrop" onClick={() => setAsking(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setAsking(null)} />
            <h2>
              {asking.action === "bill_patient" ? "Bill this to the patient"
                                                : "Write this off"}
            </h2>
            <p className="muted">
              {asking.action === "bill_patient" ? (
                <>
                  {theirs(asking.line.variance)} the funder did not pay goes
                  onto <b>{asking.line.member_name || "the patient"}</b>&rsquo;s
                  account. Right when it is their levy or co-payment. They
                  always owed it.
                </>
              ) : (
                <>
                  The pharmacy absorbs {theirs(asking.line.variance)}. Right
                  when the money was never claimable, and wrong when it was
                  the patient&rsquo;s levy. Writing those off is how a
                  pharmacy ends up paying its patients&rsquo; co-payments
                  for them.
                </>
              )}
            </p>
            <p className="muted small">
              {asking.line.claim_reference}
              {asking.line.reason ? `: ${asking.line.reason}` : ""}
            </p>
            <label className="field">
              Why
              <input value={why} onChange={(e) => setWhy(e.target.value)}
                     placeholder="so the next person reading this knows"
                     autoFocus />
            </label>
            <div className="modal-actions">
              <BusyButton
                disabled={busy === asking.line.id}
                onClick={() => resolve(asking.line, asking.action, why.trim())}
              >
                {asking.action === "bill_patient" ? "Bill it on" : "Write it off"}
              </BusyButton>
            </div>
          </div>
        </div>
      )}
    </RecordPage>
  );
}
