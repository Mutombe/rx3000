/** A recall: from a batch number to the people holding it.
 *
 *  A manufacturer withdraws a batch and the pharmacy has to answer two questions
 *  the same afternoon. Who has it, so they can be telephoned — that is the one
 *  with a clock on it. And where did it come from and what is left, so the rest
 *  can be quarantined and returned.
 *
 *  Every fact was already in the database and nothing joined them up, so a recall
 *  was answered from memory and a shelf.
 *
 *  The screen leads with what to do first — quarantine what is still here, then
 *  telephone — because the list of names is long and the thing that stops another
 *  person receiving it takes ten seconds.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useScheduleCodes } from "../schedules";
import { Copy, MagnifyingGlass, Phone, Prohibit, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDate, fmtDateTime, money, prefetchRoute } from "../api";
import { useToast } from "../components/Toast";
import BusyButton from "../components/BusyButton";
import { useConfirm } from "../components/Confirm";
import RowLink, { RowActions } from "../components/RowLink";
import { EntityLink } from "../components/Filters";
import { TableSkeleton } from "../components/Skeleton";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import { useBulkWork } from "../hooks/useBulkWork";

interface Hit {
  batch_id: number; batch_number: string; product: string;
  expiry_date: string | null; quantity_received: number; quantity_remaining: number;
}
interface Recipient {
  patient_id: number; patient: string; phone: string; quantity: number;
  sale_id: number | null; sale_number: string;
  prescription_id: number | null; rx_number: string; sold_at: string;
}
interface Trace {
  batch: { batch_id: number; batch_number: string; product: string;
           schedule: number | null; expiry_date: string | null; unit_cost: number };
  origin: { order_number: string; ordered_on: string | null; received_on: string | null;
            supplier: string; supplier_phone: string; supplier_email: string; certain: boolean };
  quantities: { received: number; on_shelf: number; held: number;
                traced_to_a_patient: number;
                sold_to_a_walk_in: number; unaccounted: number };
  recipients: Recipient[];
  to_call: number;
  no_phone: number;
  value_on_shelf: number;
  /** Whether what is left has been taken out of circulation. */
  is_held: boolean;
  value_dispensed: number;
  warnings: string[];
}

export default function Recall() {
  const sched = useScheduleCodes();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [busy, setBusy] = useState(false);
  /** Which batch is being traced, so its own button says so and the others
   *  do not all go busy at once. */
  const [tracing, setTracing] = useState<number | null>(null);
  const traceRef = useRef<HTMLDivElement | null>(null);
  const toast = useToast();
  const confirm = useConfirm();
  const bulk = useBulkWork();

  const search = useCallback(async (term: string) => {
    if (!term.trim()) { setHits([]); return; }
    setBusy(true);
    try {
      const r = await api.get<{ items: Hit[] }>(
        `/api/recall/batches?q=${encodeURIComponent(term)}`);
      setHits(r.items);
    } catch (e) {
      // A verdict with no way forward, on the screen with the shortest clock
      // in the product.
      toast.error(errorText(e,
        "The batch search could not be run. Try the medicine's name, or "
        + "reload the page."));
    } finally { setBusy(false); }
  }, [toast]);

  useEffect(() => {
    const t = window.setTimeout(() => search(q), 350);
    return () => window.clearTimeout(t);
  }, [q, search]);

  /** Trace one batch, and say so while it is happening.
   *
   *  It said nothing at all. No busy state on the button, and the result
   *  renders BELOW a search that routinely returns forty rows, so on a real
   *  screen the panel appeared somewhere off the bottom of the page. Pressing
   *  it looked exactly like pressing a dead button, and the honest reading of
   *  that is that the software ignored you.
   *
   *  A recall trace is also the slowest read in this product — it walks every
   *  sale line, dispensing and patient the batch ever reached — so it is the
   *  last place to leave somebody guessing.
   */
  async function open(hit: Hit) {
    setTracing(hit.batch_id);
    try {
      const got = await api.get<Trace>(`/api/recall/batches/${hit.batch_id}`);
      setTrace(got);
      // Put the answer in front of them. Requested rather than instant so it
      // does not fight a reader who has already started scrolling.
      window.requestAnimationFrame(() => {
        traceRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    } catch (e) {
      toast.error(errorText(e, "That batch could not be traced."));
    } finally {
      setTracing(null);
    }
  }

  function copyCallList() {
    if (!trace) return;
    const lines = trace.recipients
      .filter((r) => r.phone)
      .map((r) => `${r.patient}\t${r.phone}\t${r.quantity}\t${r.sale_number}`);
    navigator.clipboard?.writeText(
      `Recall ${trace.batch.batch_number}: ${trace.batch.product}\n` + lines.join("\n"));
    toast.ok(`${lines.length} number(s) copied.`);
  }

  /** Take what is left of this batch out of circulation.
   *
   *  THE ONLY STEP THAT STOPS IT REACHING SOMEBODY ELSE.
   *
   *  Everything else a recall involves is about people who already have the
   *  medicine. This is about the ones who would get it next, and it is the
   *  cheapest thing on the page: the stock stays on the books, nothing is
   *  written off, and it cannot be dispensed, sold or transferred while it is
   *  held. Reversible by somebody with the approval capability, which is why
   *  holding it asks less of the presser than releasing it does.
   *
   *  Not a confirmation. A confirmation on this would be asking somebody to
   *  agree that a recalled batch should stop being dispensed.
   */
  async function holdWhatIsLeft() {
    if (!trace) return;
    try {
      const said = await api.post<{ message: string }>(
        `/api/stock/batches/${trace.batch.batch_id}/quarantine`,
        { reason: "recalled",
          note: `Recall of ${trace.batch.batch_number}. Held from the recall screen.` });
      toast.ok(said.message);
      // Traced again rather than patched: holding changes what is on the
      // shelf, and the figures above are the reason somebody is here.
      const got = await api.get<Trace>(
        `/api/recall/batches/${trace.batch.batch_id}`);
      setTrace(got);
    } catch (e) {
      toast.error(errorText(e, "That batch could not be held."));
    }
  }

  /** Tell everybody holding this batch, in one go.
   *
   *  THE ONE THING A RECALL IS MEASURED ON.
   *
   *  A manufacturer withdraws a batch and the pharmacy has to reach the people
   *  holding it the same afternoon. This screen could find them, list them and
   *  copy their numbers to the clipboard, and then the copying was the end of
   *  what software did: forty names went to a person with a telephone, and the
   *  fortieth was rung the next morning if at all.
   *
   *  A message reaches all of them in the time it takes to ring one. It does
   *  not replace the call for a schedule 5 or 6 item, and it says so in the
   *  prompt, because the point of the call there is to hear the patient answer.
   *
   *  Sent one at a time because there is no bulk endpoint, and counted, so a
   *  number that fails is named rather than folded into a total.
   */
  async function textEveryone() {
    if (!trace) return;
    const reachable = trace.recipients.filter((r) => r.phone && r.patient_id);
    if (!reachable.length) {
      toast.warn("None of these have a telephone number on file, so every one "
                 + "of them has to be reached by hand.");
      return;
    }
    const controlled = (trace.batch.schedule ?? 0) >= 5;
    const ok = await confirm({
      title: `Tell ${reachable.length} `
           + `${reachable.length === 1 ? "person" : "people"} to stop taking it?`,
      body: (
        <>
          <p>
            Each of them gets one message naming {trace.batch.product} and
            asking them to stop taking it and come back to the pharmacy. It goes
            to the number on their profile.
          </p>
          {trace.no_phone > 0 && (
            <p className="muted">
              {trace.no_phone} of them have no number on file and are not
              reached by this. They still have to be found another way.
            </p>
          )}
          {controlled && (
            <p className="muted">
              This is a controlled item, so the message is a first contact and
              not the whole of it. Each of these people still has to be spoken
              to.
            </p>
          )}
        </>
      ),
      confirmLabel: `Send ${reachable.length}`,
    });
    if (!ok) return;
    // The loop, the count and the naming of who was not reached are
    // `useBulkWork`. This screen and the will call shelf had each written that
    // by hand, slightly differently, and the difference showed: one of them
    // said what was not done and the other said how many.
    await bulk.run(reachable, {
      each: (r) => api.post("/api/messages", {
        patient_id: r.patient_id,
        channel: "sms",
        subject: "Important: medicine recall",
        body: `Good day ${r.patient}. Please stop taking the `
            + `${trace.batch.product} you collected from us and bring it back `
            + `to the pharmacy. The batch has been recalled by the `
            + `manufacturer. We will replace it. Please telephone us if you `
            + `have any questions.`,
      }),
      name: (r) => r.patient,
      ok: (n) => `${n} ${n === 1 ? "person has" : "people have"} been told to `
               + `stop taking it.`,
      refused: "did not go and must be reached by hand",
    });
  }

  const qty = trace?.quantities;

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* A manufacturer does not recall one batch. It recalls a product across six
     batch numbers, which is exactly what this search returns, and the first
     thing to do with all six is stop them leaving the shelf. That was a trace
     and a hold, one batch at a time, while the stock stayed dispensable
     between presses.

     Only the batches with something left are offered: holding an empty one
     changes nothing and would spend a refusal saying so. Telling the patients
     stays on the trace, where the list of who actually got it is, and each
     batch's recipients are a different set of people.

     No confirmation, for the reason the single hold gives: a confirmation here
     asks somebody to agree that recalled stock should stop being dispensed. */
  const pick = useRowPicker(hits ?? [], (h) => h.batch_id, {
    noun: "batch",
    actions: (picked, picker) => {
      const left = picked.filter((h) => h.quantity_remaining > 0);
      if (!left.length) return null;
      return (
        <BulkAction rows={left} label={`Hold ${left.length}`}
                    icon={<Prohibit size={14} weight="bold" />}
                    plan={{
                      each: (h) => api.post(
                        `/api/stock/batches/${h.batch_id}/quarantine`,
                        { reason: "recalled",
                          note: `Recall of ${h.batch_number}. Held from the `
                              + `recall screen.` }),
                      name: (h) => h.batch_number || h.product,
                      ok: (n) => `${n} batch${n === 1 ? "" : "es"} held. `
                               + `Nothing in them can be dispensed, sold or `
                               + `transferred.`,
                      refused: "could not be held and are still on the shelf",
                      after: () => search(q),
                      settle: picker.keepOnly,
                    }} />
      );
    },
  });
  return (
    <>
      <PageHead title="Recall" sub="Trace a batch to who received it, and to where it came from" />

      <div className="card">
        <label className="field">
          Batch number or medicine
          <div className="rc-search">
            <MagnifyingGlass size={15} />
            <input autoFocus value={q} placeholder="e.g. A43566, or Amoxicillin"
                   onChange={(e) => setQ(e.target.value)} />
          </div>
          <span className="field-hint">
            Matched loosely: a recall notice gives the number in the
            manufacturer's format and whoever booked the delivery in typed what
            was on the box.
          </span>
        </label>

        {/* A sentence where a table is about to be makes the page jump when
            the answer lands. The ghost holds the shape. */}
        {busy && (
          <TableSkeleton cols={5}
            widths={["14ch", "22ch", "12ch", "10ch", "12ch"]} />
        )}
        {!busy && q.trim() && hits.length === 0 && (
          <div className="empty">
            <b>No batch matches that.</b>
            <p>
              Try the medicine's name instead of the number. A batch received
              before this system was in use will not be here, and stock with no
              batch recorded against it cannot be traced at all.
            </p>
          </div>
        )}

        {hits.length > 0 && (
          <table className="dt">
            <thead>
              <tr>
              {pick.head}
                <Th>Batch</Th><Th>Medicine</Th><Th>Expiry</Th>
                <Th className="num">On shelf</Th><th className="actions" />
              </tr>
            </thead>
            <tbody>
              {hits.map((h) => (
                <RowLink key={h.batch_id} to={`/batches/${h.batch_id}`}
                         prefetch={prefetchRoute}>
                {pick.cell(h)}
                  <td className="mono">
                    <EntityLink kind="batch" id={h.batch_id}>
                      {h.batch_number || "none"}
                    </EntityLink>
                  </td>
                  <td><span className="tone-medicine">{h.product}</span></td>
                  <td>{h.expiry_date ? fmtDate(h.expiry_date) : "No date"}</td>
                  <td className="num">
                    {h.quantity_remaining} <span className="muted">of {h.quantity_received}</span>
                  </td>
                  <RowActions>
                    <button className="btn secondary small" onClick={() => open(h)}
                            disabled={tracing !== null}>
                      {tracing === h.batch_id ? "Tracing…" : "Trace it"}
                    </button>
                  </RowActions>
                </RowLink>
              ))}
            </tbody>
                {pick.bar}
      </table>
        )}
      </div>

      {trace && (
        <div ref={traceRef}>
          {/* What to do first, before the list of names. Quarantining what is
              still on the shelf takes ten seconds and is the only step that
              stops another person receiving it. */}
          {trace.warnings.length > 0 && (
            <div className="alert warn recall-do">
              <Warning size={16} weight="fill" />
              <ul>
                {trace.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
              {/* THE ADVICE ABOVE, WITH A WAY TO TAKE IT.
                  This screen has told the reader since it was written that
                  holding what is left is the first thing to do and the only
                  step that stops the batch reaching somebody else. The
                  endpoint to do it has existed just as long, carries its own
                  `recalled` reason, and nothing in the product called it. So
                  the instruction was followed by walking to the shelf, and on
                  a busy afternoon it was followed after the telephone calls,
                  or not at all. */}
              {(qty?.on_shelf ?? 0) > 0 && (
                <BusyButton className="btn primary" onClick={holdWhatIsLeft}
                            busyLabel="Holding it…">
                  <Prohibit size={14} weight="bold" /> Hold the{" "}
                  {qty?.on_shelf} still on the shelf
                </BusyButton>
              )}
            </div>
          )}

          <div className="wc-bands">
            <div className="wl-stat"><b>{qty?.received}</b><span>Received</span></div>
            {/* Two different states, never both. Stock that is loose on the
                shelf is the part still capable of reaching somebody, and held
                stock is the part that has been stopped. Showing the same
                figure under the same words after holding it is how somebody
                concludes the hold did not work. */}
            {trace.is_held ? (
              <div className="wl-stat"><b>{qty?.held}</b><span>Held, cannot go out</span></div>
            ) : (
              <div className="wl-stat wc-abandoned"><b>{qty?.on_shelf}</b><span>Still on the shelf</span></div>
            )}
            <div className="wl-stat"><b>{qty?.traced_to_a_patient}</b><span>Traced to a patient</span></div>
            <div className="wl-stat"><b>{qty?.sold_to_a_walk_in}</b><span>Sold to a walk-in</span></div>
            <div className={`wl-stat${qty?.unaccounted ? " wc-stale" : ""}`}>
              <b>{qty?.unaccounted}</b><span>Unaccounted for</span>
            </div>
          </div>

          <div className="grid cols-2">
            <div className="card">
              <div className="card-head"><h3>Where it came from</h3></div>
              <dl className="kv">
                <dt>Medicine</dt>
                <dd>
                  {trace.batch.product}
                  {(trace.batch.schedule ?? 0) >= 3 && (
                    <span className="badge sched">{sched(trace.batch.schedule)}</span>
                  )}
                </dd>
                <dt>Batch</dt><dd className="mono">{trace.batch.batch_number || "not recorded"}</dd>
                <dt>Expiry</dt>
                <dd>{trace.batch.expiry_date ? fmtDate(trace.batch.expiry_date) : "Not recorded"}</dd>
                <dt>Supplier</dt>
                <dd>
                  {trace.origin.supplier || <span className="muted">Not recorded</span>}
                  {trace.origin.supplier_phone && (
                    <div className="muted small">{trace.origin.supplier_phone}</div>
                  )}
                  {/* Said out loud. When the supplier was inferred rather than
                      recorded, the pharmacy is about to telephone a guess. */}
                  {!trace.origin.certain && trace.origin.supplier && (
                    <div className="muted small">
                      Inferred from the most recent order for this medicine, not
                      recorded against the batch. Confirm before returning stock.
                    </div>
                  )}
                </dd>
                <dt>Order</dt>
                <dd className="mono">{trace.origin.order_number || "not recorded"}</dd>
                <dt>Received</dt>
                <dd>{trace.origin.received_on ? fmtDateTime(trace.origin.received_on) : "Not recorded"}</dd>
                <dt>Value on the shelf</dt><dd>{money(trace.value_on_shelf)}</dd>
                <dt>Value dispensed</dt>
                <dd>
                  {money(trace.value_dispensed)}
                  {/* The write-off is a decision, not a consequence. What a
                      recall costs depends on whether the manufacturer credits
                      it, and posting before that is known turns one uncertainty
                      into a wrong number in the ledger. */}
                  <div className="muted small">
                    Nothing is posted to the ledger from here. What a recall costs
                    depends on whether the supplier credits it.
                  </div>
                </dd>
              </dl>
            </div>

            <div className="card">
              <div className="card-head">
                <h3>Who to telephone</h3>
                {trace.to_call > 0 && (
                  <div className="page-actions">
                    <button className="btn secondary small" onClick={copyCallList}><Copy size={14} weight="bold" /> 
                      Copy the call list
                    </button>
                    {/* Loudest control on the screen, because reaching these
                        people is the whole job and the clock is the
                        manufacturer's. */}
                    <BusyButton className="btn primary small" onClick={textEveryone}
                                busyLabel="Telling them…">
                      <Phone size={13} /> Tell all {trace.to_call} now
                    </BusyButton>
                  </div>
                )}
              </div>
              {trace.recipients.length === 0 ? (
                <div className="empty">
                  <b>Nobody can be traced to this batch.</b>
                  <p>
                    {qty?.on_shelf
                      ? "All of it is still on the shelf, which is the best possible answer."
                      : "It left the shelf without a batch recorded against the sale, so who received it cannot be established from here."}
                  </p>
                </div>
              ) : (
                <>
                  <p className="muted">
                    {trace.to_call} patient{trace.to_call === 1 ? "" : "s"} to telephone
                    {trace.no_phone > 0 && `, and ${trace.no_phone} with no number on file`}.
                  </p>
                  <div className="dt-scroll" style={{ maxHeight: "46vh" }}>
                    <table className="dt">
                      <thead>
                        <tr>
                          <Th>Patient</Th><Th className="num">Qty</Th><Th>When</Th>
                        </tr>
                      </thead>
                      <tbody>
                        {trace.recipients.map((r, i) => (
                          <tr key={`${r.sale_number}-${i}`}>
                            <td>
                              <EntityLink kind="patient" id={r.patient_id}>
                                <Person className="strong" name={r.patient} />
                              </EntityLink>
                              <div className="muted small">
                                {r.phone
                                  ? <><Phone size={11} /> {r.phone}</>
                                  : "No telephone number on file"}
                              </div>
                            </td>
                            <td className="num">{r.quantity}</td>
                            <td>
                              {fmtDate(r.sold_at)}
                              <div className="muted small mono">
                                {r.rx_number
                                  ? <EntityLink kind="prescription" id={r.prescription_id}>
                                      {r.rx_number}
                                    </EntityLink>
                                  : <EntityLink kind="sale" id={r.sale_id}>
                                      {r.sale_number}
                                    </EntityLink>}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
