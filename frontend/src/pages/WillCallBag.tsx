/** One bag on the will-call shelf.
 *
 *  The shelf listed bags and opened none of them, so the four questions asked
 *  at the counter — is this the right bag, has it been paid for, who may take
 *  it, how long has it been here — were answered by reading a row and guessing.
 *
 *  Handing it over is the action, so it is the button. Everything else on the
 *  page exists to make that decision safely: what is owed, whether an identity
 *  document is needed, and whether anything else for the same patient is still
 *  on the shelf behind it.
 */
import { useCallback, useEffect, useState } from "react";
import { scheduleRange, useScheduleCodes } from "../schedules";
import { ArrowUUpLeft, HandArrowDown, Phone, Printer, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDateTime, money } from "../api";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import LabelSheet from "../components/LabelSheet";
import { useLabelPrinter } from "../hooks/useLabelPrinter";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import { useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import { useNavigate, useParams } from "react-router-dom";
import Person from "../components/Person";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";

interface Alongside {
  dispensing_id: number; product: string; quantity: number; dispensed_at: string;
}
interface Bag {
  dispensing_id: number; quantity: number; schedule: number; is_repeat: boolean;
  dispensed_at: string; dispensed_by_id: number | null; dispensed_by: string;
  pharmacist_initial: string;
  collected_at: string | null; collected_name: string;
  days_waiting: number; band: string; action: string; needs_id: boolean;
  product_id: number | null; product: string; directions: string;
  prescription_id: number | null; rx_number: string;
  prescriber_id: number | null; prescriber: string;
  patient: { id: number | null; name: string; phone: string };
  sale_id: number | null; sale_number: string; sale_status: string;
  sale_total: number; outstanding: number;
  claim_id: number | null; scheme_pays: number;
  alongside: Alongside[];
}

const TONE: Record<string, string> = {
  fresh: "", waiting: "warn", stale: "warn", abandoned: "bad",
};

export default function WillCallBag() {
  const sched = useScheduleCodes();
  const { id } = useParams();
  const [bag, setBag] = useState<Bag | null>(null);
  const [error, setError] = useState("");
  const [takenBy, setTakenBy] = useState("");
  const [idSeen, setIdSeen] = useState("");
  const [labels, setLabels] = useState(false);
  /** The bag is in somebody's hand and the sticker on it has smudged. One
   *  click sends another to the roll; the dialog is what a till with no
   *  printer set gets, because that is where the printer gets chosen. */
  const label = useLabelPrinter(() => setLabels(true));
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();

  const load = useCallback(() => {
    api.get<Bag>(`/api/dispensing/will-call/${id}`)
      .then(setBag)
      .catch((e) => setError(errorText(e, "That bag could not be opened.")));
  }, [id]);
  useEffect(() => { setBag(null); load(); }, [load]);

  async function handOver() {
    if (!bag) return;
    try {
      await api.post(`/api/dispensing/will-call/${bag.dispensing_id}/collect`, {
        taken_by: takenBy.trim(), id_seen: idSeen.trim(),
      });
      toast.ok(`Handed to ${takenBy.trim() || bag.patient.name}.`);
      navigate("/will-call");
    } catch (e) {
      toast.error(errorText(e, "That could not be recorded."));
    }
  }

  const owed = bag?.outstanding ?? 0;

  /** Put a bag back on the shelf.
   *
   *  A collection marked against the wrong bag is an ordinary counter mistake —
   *  two people at the till, one queue, and until now it was permanent. The
   *  bag showed as handed over, the worklist stopped counting it, and the
   *  medicine sat on the shelf with nothing saying it was still there. The
   *  endpoint to undo it has existed since will-call was written and no screen
   *  ever offered it.
   */
  async function uncollect() {
    if (!bag) return;
    const ok = await confirm({
      title: "Put this bag back on the shelf?",
      body: <>
        It will show as waiting again, from the date it was dispensed rather
        than today, so the queue does not lose track of how long it has been
        there. Use this when a collection was recorded against the wrong bag.
        Not when medicine has been returned, which is a reversal.
      </>,
      confirmLabel: "Put it back",
    });
    if (!ok) return;
    try {
      await api.post(`/api/dispensing/will-call/${bag.dispensing_id}/uncollect`, {});
      toast.ok("Back on the shelf, and waiting again.");
      await load();
    } catch (e) {
      toast.error(errorText(e, "That collection could not be undone."));
    }
  }

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* The patient is at the counter for THIS bag and three more of theirs are on
     the shelf behind it. Handing those over meant opening each one and typing
     the same name into each form, with the patient waiting, which is how two
     of them stay on the shelf for another fortnight.

     Who collected is asked once and recorded against every bag, because it is
     the same person at the same counter and that name is the record. A bag
     whose schedule demands an identity document is refused by the server
     rather than waved through here: it is named afterwards and stays ticked,
     and it is opened on its own, where the number goes in its own field. */
  const pick = useRowPicker(bag?.alongside ?? [], (a) => a.dispensing_id, {
    noun: "bag",
    actions: (picked, picker) => (
      <BulkAction rows={picked} label={`Hand over ${picked.length}`}
                  icon={<HandArrowDown size={14} weight="bold" />}
                  plan={{
                    ask: {
                      title: `Hand over ${picked.length} more bag`
                           + `${picked.length === 1 ? "" : "s"}?`,
                      body: `These leave the shelf as collected, along with `
                          + `whatever is recorded for the bag on screen. `
                          + `Anything needing an identity document is refused `
                          + `and stays where it is.`,
                      field: "Who is collecting",
                      placeholder: bag?.patient.name ?? "The patient",
                      required: true,
                      confirmLabel: "Hand them over",
                    },
                    each: (a, who) => api.post(
                      `/api/dispensing/will-call/${a.dispensing_id}/collect`,
                      { taken_by: who, id_seen: idSeen.trim() }),
                    name: (a) => a.product,
                    ok: (n) => `${n} more bag${n === 1 ? "" : "s"} handed over.`,
                    refused: "could not be handed over and stay on the shelf",
                    after: load,
                    settle: picker.keepOnly,
                  }} />
    ),
  });
  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Will Call", to: "/will-call" },
              { label: bag?.product || "This bag" }]}
      eyebrow="On the shelf"
      title={bag?.product ?? ""}
      subtitle={bag && (
        <EntityLink kind="patient" id={bag.patient.id}><Person name={bag.patient.name} /></EntityLink>
      )}
      loading={!bag && !error}
      error={error}
      facts={[
        /* How long it has waited, how much is in it, what is still to pay and
           when it was made up: the same four things for every bag on the shelf,
           so the words stand and only the figures wait. */
        { label: "Waiting",
          value: <Figure ready={!!bag} w="7ch">
            {bag && `${bag.days_waiting} day${bag.days_waiting === 1 ? "" : "s"}`}
          </Figure>,
          hint: <Figure ready={!!bag} w="12ch">{bag?.band}</Figure> },
        { label: "Quantity",
          value: <Figure ready={!!bag} w="4ch">{bag?.quantity}</Figure> },
        { label: "To pay",
          value: <Figure ready={!!bag} w="9ch">
            {bag && (owed > 0.005 ? money(owed) : "nothing")}
          </Figure>,
          hint: bag && owed > 0.005 ? "collect at the till" : undefined },
        { label: "Dispensed",
          value: <Figure ready={!!bag} w="16ch">{bag && fmtDateTime(bag.dispensed_at)}</Figure> },
      ]}
      actions={bag && !bag.collected_at
        ? <button className="btn secondary"
                  disabled={!bag.prescription_id
                            || label.busy(bag.prescription_id)}
                  onClick={() => bag.prescription_id
                    && void label.print(bag.prescription_id,
                                        bag.sale_id ?? null,
                                        bag.dispensing_id ?? null)}
                  aria-label={label.says} title={label.says}>
            <Printer size={15} />
          </button>
        : undefined}
    >
      {/* The alerts stay behind the fetch on purpose: each of them says what to
          do about this particular bag, and a page that has not heard back has
          nothing to say about it. The panels below no longer wait. */}
      {bag && (
        <>
          {bag.collected_at ? (
            <div className="alert ok">
              <span>
                Handed over {fmtDateTime(bag.collected_at)}
                {bag.collected_name ? ` to ${bag.collected_name}` : ""}.
              </span>
              <button className="btn small secondary" onClick={uncollect}>
                <ArrowUUpLeft size={14} /> Not collected after all
              </button>
            </div>
          ) : (
            <>
              {/* What to do about it, in the band's own words. */}
              <div className={`alert ${TONE[bag.band] || ""}`}>
                <b>{bag.band}</b>: {bag.action}
              </div>

              {owed > 0.005 && (
                <div className="alert warn">
                  <Warning size={16} weight="fill" />
                  <span>
                    <b>{money(owed)} has not been paid.</b> Take it at the till
                    before this goes out, or the medicine leaves and the money
                    stays a question nobody was asked.{" "}
                    <EntityLink kind="sale" id={bag.sale_id}>
                      {bag.sale_number}
                    </EntityLink>
                  </span>
                </div>
              )}
            </>
          )}
        </>
      )}

      {/* The heading and the six labels of the bag card describe every bag on
          the shelf, so they were never waiting on this one. Behind the gate,
          somebody at the counter looked at an empty page and then at a full
          one; now the questions are on the screen while their answers land. */}
      <div className="grid cols-2">
        <Panel title="What is in the bag">
          <dl className="kv">
            <dt>Medicine</dt>
            <dd>
              <Figure ready={!!bag} w="20ch">
                {bag && (
                  <>
                    <EntityLink kind="product" id={bag.product_id}>{bag.product}</EntityLink>
                    {bag.schedule >= 3 && <span className="badge sched">{sched(bag.schedule)}</span>}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Quantity</dt>
            <dd><Figure ready={!!bag} w="3ch">{bag?.quantity}</Figure></dd>
            <dt>Directions</dt>
            <dd>
              <Figure ready={!!bag} w="32ch">
                {bag && (bag.directions || (
                  // Nothing to print, and worth saying which kind of nothing:
                  // every bag that came across from the old system has this,
                  // because an invoice line never carried the directions.
                  <span className="muted">None recorded on this script line</span>
                ))}
              </Figure>
            </dd>
            <dt>Script</dt>
            <dd className="mono">
              <Figure ready={!!bag} w="12ch">
                {bag && (
                  <>
                    <EntityLink kind="prescription" id={bag.prescription_id}>
                      {bag.rx_number || "none"}
                    </EntityLink>
                    {bag.is_repeat && <div className="muted small">repeat</div>}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Prescriber</dt>
            <dd>
              <Figure ready={!!bag} w="18ch">
                {bag && (
                  <EntityLink kind="prescriber" id={bag.prescriber_id}>
                    {bag.prescriber || "Not recorded"}
                  </EntityLink>
                )}
              </Figure>
            </dd>
            <dt>Checked by</dt>
            <dd>
              <Figure ready={!!bag} w="18ch">
                {bag && (
                  <EntityLink kind="staff" id={bag.dispensed_by_id}>
                    {bag.dispensed_by || bag.pharmacist_initial || "none"}
                  </EntityLink>
                )}
              </Figure>
            </dd>
          </dl>
        </Panel>

        {/* The second card is the exception. Its heading is itself the answer:
            a bag still on the shelf is handed over, a bag already gone is a
            record of who took it, and naming either one early would tell the
            counter something the page does not yet know. So this card, alone,
            waits. */}
        {bag && (
          !bag.collected_at ? (
              <Panel title="Hand it over">
                <p className="muted">
                  {bag.needs_id
                    ? `A ${scheduleRange(5, 6, "or")} item cannot go to whoever turns up. Record who took it and the identity document you saw.`
                    : "Often it is not the patient. A relative, a driver, a neighbour going that way. Recording who took it is the answer to “who had it” later."}
                </p>
                <label className="field">
                  Who is taking it?
                  <input
                    value={takenBy} onChange={(e) => setTakenBy(e.target.value)}
                    placeholder={bag.patient.name}
                    autoFocus
                  />
                </label>
                {bag.needs_id && (
                  <label className="field">
                    Identity document seen
                    <input
                      value={idSeen} onChange={(e) => setIdSeen(e.target.value)}
                      placeholder="e.g. 63-1234567-K-42"
                    />
                  </label>
                )}
                <BusyButton
                  onClick={handOver}
                  disabled={bag.needs_id && !takenBy.trim()}
                >
                  Hand over
                </BusyButton>
                {bag.needs_id && !takenBy.trim() && (
                  <p className="muted small">
                    The register has to answer &ldquo;who had it and when&rdquo;.
                  </p>
                )}
              </Panel>
          ) : (
            <Panel title="Who took it">
              <dl className="kv">
                <dt>Collected</dt><dd>{fmtDateTime(bag.collected_at)}</dd>
                <dt>Taken by</dt><dd>{bag.collected_name || "Not recorded"}</dd>
              </dl>
            </Panel>
          )
        )}
      </div>

      {/* Whether anything else of this patient's is on the shelf is a question
          the counter asks of every bag, so it is asked here from the start.
          The answer that there is nothing waits for the count, because an
          unanswered page saying the shelf is clear is how a second bag gets
          left behind. */}
      <Panel title="Also waiting for this patient" count={bag?.alongside.length}
             empty={bag ? "Nothing else of theirs is on the shelf." : undefined}>
        <table className="dt">
          <thead>
            <tr>
              {pick.head}<Th>Medicine</Th><Th className="num">Qty</Th><Th>Dispensed</Th></tr>
          </thead>
          {!bag ? (
            <GhostRows cols={4} rows={3}
                      widths={["1.25rem", "80%", "30%", "70%"]} />
          ) : (
            <tbody>
              {bag.alongside.map((a) => (
                <tr key={a.dispensing_id}>
                {pick.cell(a)}
                  <td>
                    <EntityLink to={`/will-call/${a.dispensing_id}`}>
                      {a.product}
                    </EntityLink>
                  </td>
                  <td className="num">{a.quantity}</td>
                  <td>{fmtDateTime(a.dispensed_at)}</td>
                </tr>
              ))}
            </tbody>
          )}
              {pick.bar}
      </table>
      </Panel>

      {bag?.patient.phone && (
        <p className="muted">
          <Phone size={13} /> {bag.patient.phone}
        </p>
      )}

      {labels && bag?.prescription_id && (
        <LabelSheet rxId={bag.prescription_id} saleId={bag.sale_id ?? null}
                    dispensingId={bag.dispensing_id ?? null}
                    onClose={() => setLabels(false)} />
      )}
    </RecordPage>
  );
}
