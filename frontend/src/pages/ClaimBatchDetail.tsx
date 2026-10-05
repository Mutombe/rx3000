/** One claim batch, and every claim inside it.
 *
 *  The claiming screen shows a batch that came back four hundred dollars short
 *  and stops there. That figure is not actionable — the question is always
 *  *which* claims were cut, by how much, and for whom, and answering it meant
 *  opening claims one at a time from another screen and adding up by hand.
 *
 *  The endpoint had been returning the whole batch since claiming was written.
 *  Nothing called it.
 *
 *  Two things this insists on:
 *
 *  **Short is only short once the batch is settled.** A claim that has not been
 *  paid yet is outstanding, not short, and painting it red teaches staff that
 *  red means nothing.
 *
 *  **What the named lines do not account for is shown, not absorbed.** When a
 *  scheme deducts something that belongs to no single claim — a levy
 *  adjustment, an old recovery — that is the most important number on the page,
 *  and rounding it into the total is how it stays undiscovered for a year.
 */
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, errorText, fmtDate, money } from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useAsk, useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import Th from "../components/Th";
import { Calculator, PaperPlaneTilt } from "@phosphor-icons/react";

interface Line {
  id: number; claim_number: string; status: string;
  patient: string; patient_id: number | null;
  sale_id: number | null; sale_number: string;
  gross: number; levy: number; amount_claimed: number;
  amount_approved: number; settled_amount: number; shortfall: number;
  patient_liable: number; response_message: string; created_at: string;
}
interface Batch {
  id: number; batch_number: string; status: string;
  claim_count: number; total_gross: number; total_discount: number;
  total_levy: number; total_claimed: number; total_settled: number;
  period_from: string | null; period_to: string | null;
  submitted_at: string | null; settled_at: string | null;
  reference: string; notes: string; created_at: string;
  pay_office?: { id: number; name: string } | null;
}
interface Data {
  batch: Batch; settled: boolean; shortfall: number;
  unattributed: number; short_count: number; rejected: number;
  counted_on_batch: number; found: number;
  claims: Line[];
}

/** The badge a claim's state deserves. Red is reserved for a refusal — the one
 *  state where somebody has to do something today. */
function tone(status: string) {
  if (status === "rejected") return "bad";
  if (status === "partial" || status === "deferred") return "warn";
  if (status === "approved") return "ok";
  return "muted";
}

export default function ClaimBatchDetail() {
  const { id } = useParams();
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api.get<Data>(`/api/claiming/batches/${id}`)
      .then(setD)
      .catch((e) => setError(errorText(e, "That batch could not be opened.")));
  }, [id]);
  useEffect(load, [load]);

  const b = d?.batch;
  const period = b?.period_from
    ? `${fmtDate(b.period_from)}${b.period_to ? `. ${fmtDate(b.period_to)}` : ""}`
    : "";

  const toast = useToast();
  const confirm = useConfirm();
  /** Send the batch to the funder, or record what came back.
   *
   *  Both endpoints have existed since claiming was built and the batch's own
   *  page could not reach either, so the screen that shows what is in a batch
   *  could not send it, and somebody went back to the claiming list to press
   *  the same button against a row.
   */
  async function submit() {
    if (!d) return;
    const ok = await confirm({
      title: `Submit ${d.batch.batch_number}?`,
      body: (
        <>
          {d.batch.claim_count} claim(s) worth{" "}
          <b>{money(d.batch.total_claimed)}</b> go to{" "}
          {d.batch.pay_office?.name ?? "the funder"}. Nothing in the batch can
          be changed afterwards.
        </>
      ),
      confirmLabel: "Submit it",
    });
    if (!ok) return;
    try {
      await api.post(`/api/claiming/batches/${d.batch.id}/submit`, {});
      toast.ok(`${d.batch.batch_number} submitted.`);
      load();
    } catch (e) {
      toast.error(errorText(e, "That batch could not be submitted."));
    }
  }
  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Claiming", to: "/claiming" },
              { label: b?.batch_number ?? "This batch" }]}
      eyebrow="Claim batch"
      title={b?.batch_number ?? ""}
      subtitle={b && [b.pay_office?.name, period,
                      b.settled_at ? `settled ${fmtDate(b.settled_at)}`
                        : b.submitted_at ? `sent ${fmtDate(b.submitted_at)}`
                          : "Not sent yet"].filter(Boolean).join(" · ")}
      loading={!d && !error}
      error={error}
      actions={d && (
        <div className="page-actions">
          {d.batch.status === "draft" && d.batch.claim_count > 0 && (
            <BusyButton className="btn primary" onClick={submit}
                        busyLabel="Submitting…"><PaperPlaneTilt size={14} weight="bold" /> 
              Submit {d.batch.claim_count} claim(s)
            </BusyButton>
          )}
          {d.shortfall > 0.005 && (
            // Where the money went. A batch page that shows a shortfall and
            // no way to work it is the report shape again.
            <Link className="btn secondary" to="/remittances"><Calculator size={14} weight="bold" /> 
              Work the {money(d.shortfall)} shortfall
            </Link>
          )}
        </div>
      )}
      facts={[
        /* A claim batch is judged on the same four figures whatever is in it,
           so the strip is drawn at once and the money alone pulses. The third
           label is the exception: whether it reads Short or Outstanding depends
           on whether the scheme has paid, so it opens on the unpaid wording and
           settles once the batch is in hand. */
        { label: "Claimed",
          value: <Figure ready={!!b} w="9ch">{b && money(b.total_claimed)}</Figure>,
          hint: <><Figure ready={!!b} w="2ch">{b?.claim_count}</Figure>
            {" "}claim{b && b.claim_count === 1 ? "" : "s"}</> },
        { label: "Settled",
          value: <Figure ready={!!b} w="9ch">{b && money(b.total_settled)}</Figure>,
          hint: <Figure ready={!!d} w="16ch">
            {d && (d.settled ? "paid by the scheme" : "Not paid yet")}
          </Figure> },
        // Only meaningful once the money has come back. Before that it is the
        // whole batch, which is not a shortfall, it is a queue.
        { label: d?.settled ? "Short" : "Outstanding",
          value: <Figure ready={!!d && !!b} w="9ch">
            {d && b && money(d.settled ? d.shortfall : b.total_claimed)}
          </Figure>,
          hint: <Figure ready={!!d} w="18ch">
            {d && (d.settled
              ? `${d.short_count} claim${d.short_count === 1 ? "" : "s"} cut`
              : "Waiting on the scheme")}
          </Figure>,
          tone: d && d.settled && d.shortfall > 0.005 ? "bad" : undefined },
        { label: "Levies",
          value: <Figure ready={!!b} w="9ch">{b && money(b.total_levy)}</Figure>,
          hint: "paid by patients at the counter" },
      ]}
    >
      {/* The gate that stood here withheld three card headings, the whole
          head of the claims table and every word of the pricing breakdown
          until the batch came back. A claim batch is always priced the same
          way — gross, scheme discount, levies, claimed — and those rows are
          written here, not fetched. Only the money in them waits. */}
      {d && b && (
        <>
          {/* The three alerts below are each a statement about money that has
              already come back, so they stay behind the answer. The cards
              underneath no longer do. */}
          {d.settled && Math.abs(d.unattributed) > 0.005 && (
            // The number this page exists for. A deduction that belongs to no
            // claim is the one a pharmacy never finds, because every screen
            // that could show it rounds it into a total.
            <div className="alert warn">
              <b>{money(Math.abs(d.unattributed))} of this batch is not
              accounted for by any single claim.</b>{" "}
              The lines below come to {money(d.shortfall - d.unattributed)} short
              between them, but the scheme paid {money(d.shortfall)} less than was
              asked for. The difference is a deduction against the batch as a
              whole: a levy adjustment, or a recovery from an earlier period.
              It is worth asking the pay office what it was for.
            </div>
          )}

          {d.counted_on_batch !== d.found && (
            // Two numbers that disagree, said out loud. The batch records that
            // it holds five claims; five claims cannot be found attached to it.
            // The totals above therefore describe claims this page cannot show,
            // and a reader has to know that before trusting them.
            <div className="alert error">
              <b>This batch says it holds {d.counted_on_batch} claim
              {d.counted_on_batch === 1 ? "" : "s"}, and {d.found === 0
                ? "none can be found attached to it"
                : `only ${d.found} can be found attached to it`}.</b>{" "}
              The totals above come from the batch's own record, so they describe
              claims that are not listed below. Something detached them. A
              reversal, or a migration from another system. The figures the
              scheme was sent are still the batch's, but nothing here can show
              you what they were made of.
            </div>
          )}

          {d.rejected > 0 && (
            <div className="alert error">
              {d.rejected} claim{d.rejected === 1 ? " was" : "s were"} refused
              outright. A refusal is not a shortfall. The money will not arrive
              later, and the amount falls to the patient or to the pharmacy.
            </div>
          )}
        </>
      )}

      <Panel title="Claims in this batch" count={d?.claims.length}
             /* Neither sentence is offered before the batch has been read.
                "Nothing has been added yet" is a finding about the batch, and
                a page that has been told nothing has found nothing out. */
             empty={!d ? undefined : d.counted_on_batch > 0
               ? "The claims this batch was built from are no longer attached to it."
               : "Nothing has been added to this batch yet."}
             aside={b?.reference
               ? <span className="muted small">Scheme reference {b.reference}</span>
               : undefined}>
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <Th>Claim</Th>
                <Th>Patient</Th>
                <Th>Sale</Th>
                <Th>Status</Th>
                <Th className="num">Claimed</Th>
                <Th className="num">Approved</Th>
                <Th className="num">Settled</Th>
                <Th className="num">Short</Th>
              </tr>
            </thead>
            {!d || !b ? (
              <GhostRows cols={8} rows={3}
                         widths={["70%", "65%", "70%", "45%",
                                  "55%", "55%", "55%", "45%"]} />
            ) : (
                <tbody>
                  {d.claims.map((c) => (
                    <tr key={c.id}
                        className={c.status === "rejected" ? "row-danger"
                          : c.shortfall > 0.005 ? "row-warn" : undefined}>
                      <td className="mono">
                        <EntityLink kind="claim" id={c.id}>{c.claim_number}</EntityLink>
                      </td>
                      <td>
                        <EntityLink kind="patient" id={c.patient_id}>
                          {c.patient || "none"}
                        </EntityLink>
                      </td>
                      <td className="mono">
                        <EntityLink kind="sale" id={c.sale_id}>
                          {c.sale_number || "none"}
                        </EntityLink>
                      </td>
                      <td>
                        <span className={`badge ${tone(c.status)}`}>{c.status}</span>
                        {c.response_message && (
                          <div className="muted small wrap">{c.response_message}</div>
                        )}
                      </td>
                      <td className="num">{money(c.amount_claimed)}</td>
                      <td className="num">
                        {c.amount_approved > 0.005
                          ? money(c.amount_approved)
                          : <span className="muted">None</span>}
                      </td>
                      <td className="num">
                        {d.settled ? money(c.settled_amount)
                          : <span className="muted">Not yet</span>}
                      </td>
                      <td className="num">
                        {c.shortfall > 0.005
                          ? <b className="neg">{money(c.shortfall)}</b>
                          : <span className="muted">None</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
            )}
            <tfoot>
              <tr>
                <td colSpan={4}><b>Total</b></td>
                <td className="num">
                  <b><Figure ready={!!b} w="9ch">{b && money(b.total_claimed)}</Figure></b>
                </td>
                <td className="num" />
                <td className="num">
                  <b>
                    <Figure ready={!!d && !!b} w="9ch">
                      {d && b && (d.settled ? money(b.total_settled) : "none")}
                    </Figure>
                  </b>
                </td>
                <td className="num">
                  <b className={d?.settled && d.shortfall > 0.005 ? "neg" : undefined}>
                    <Figure ready={!!d} w="9ch">
                      {d && (d.settled ? money(d.shortfall) : "none")}
                    </Figure>
                  </b>
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      </Panel>

      <Panel title="How the batch was priced"
             aside={<span className="muted small">
               What was asked for, and why it is not the shelf price
             </span>}>
        <table className="dt">
          <tbody>
            <tr>
              <td>Gross</td>
              <td className="muted wrap">Before the scheme's discount</td>
              <td className="num">
                <Figure ready={!!b} w="9ch">{b && money(b.total_gross)}</Figure>
              </td>
            </tr>
            <tr>
              <td>Scheme discount</td>
              <td className="muted wrap">Agreed with the pay office</td>
              <td className="num">
                <Figure ready={!!b} w="9ch">{b && <>−{money(b.total_discount)}</>}</Figure>
              </td>
            </tr>
            <tr>
              <td>Levies</td>
              <td className="muted wrap">
                Collected from patients at the counter, so never claimed
              </td>
              <td className="num">
                <Figure ready={!!b} w="9ch">{b && <>−{money(b.total_levy)}</>}</Figure>
              </td>
            </tr>
            <tr>
              <td><b>Claimed from the scheme</b></td>
              <td />
              <td className="num">
                <b><Figure ready={!!b} w="9ch">{b && money(b.total_claimed)}</Figure></b>
              </td>
            </tr>
          </tbody>
        </table>
      </Panel>

      {/* A batch with nothing written on it has no notes card at all, so this
          one stays behind the answer rather than ghosting a card that may
          never exist. */}
      {b?.notes && (
        <Panel title="Notes">
          <p className="wrap">{b.notes}</p>
        </Panel>
      )}
    </RecordPage>
  );
}
