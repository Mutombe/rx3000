/** One delivery, end to end.
 *
 *  The deliveries board answers "what is out today". This answers the question
 *  asked afterwards, and usually under pressure: a patient says nothing
 *  arrived, or a scheme asks for proof that a controlled medicine reached the
 *  person it was dispensed to.
 *
 *  A waybill is a chain of custody, so it is shown as one — raised, dispatched,
 *  delivered — with who did each and when. The board linked its rows to the
 *  patient or the sale, which are the two records that do *not* hold any of
 *  that. `GET /api/waybills/{id}` has returned all of it since waybills were
 *  written and nothing asked for it.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowRight, PaperPlaneTilt, Phone, Prohibit, SignIn, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDateTime } from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useAsk } from "../components/Confirm";
import { useToast } from "../components/Toast";

interface Waybill {
  id: number; waybill_number: string; status: string;
  sale_id: number | null; patient_id: number | null;
  recipient: string; address: string; phone: string; instructions: string;
  driver: string; driver_profile_id: number | null; driver_phone: string;
  received_by: string; failure_reason: string;
  /** The recipient's own mark from the driver's phone, as a data URI. */
  signature: string;
  // The money side, added when deliveries grew one. A waybill that does not
  // say what it is collecting is a parcel with an unknown value attached.
  delivery_fee: number; cod_amount: number; cod_collected: number;
  cod_outstanding: number; cod_settled_at: string | null;
  requires_id_check: boolean; id_number_seen: string;
  created_at: string; dispatched_at: string | null; delivered_at: string | null;
  created_by: string;
}

const TONE: Record<string, string> = {
  pending: "warn", out: "", delivered: "ok", failed: "bad",
};

/** One link in the chain: what happened, when, and who.
 *
 *  A step that has not happened is shown greyed rather than hidden. "Not
 *  dispatched" is the answer to "where is it", and an absent row answers
 *  nothing.
 */
function Step({ label, at, who, note, done, ready = true }: {
  label: ReactNode; at?: string | null; who?: string; note?: string; done: boolean;
  /** False while the waybill is still on its way here. "Not yet" is an answer
   *  about the delivery, so it must not be given by a page that has not been
   *  told anything: until then the time pulses instead. */
  ready?: boolean;
}) {
  return (
    <li className={`wb-step${done ? " is-done" : ""}`}>
      <span className="wb-step-label">{label}</span>
      <span className="wb-step-when">
        <Figure ready={ready} w="16ch">
          {at ? fmtDateTime(at) : <span className="muted">Not yet</span>}
        </Figure>
      </span>
      {who && <span className="wb-step-who">{who}</span>}
      {note && <span className="wb-step-note muted">{note}</span>}
    </li>
  );
}

export default function WaybillDetail() {
  const { id } = useParams();
  const [w, setW] = useState<Waybill | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api.get<Waybill>(`/api/waybills/${id}`)
      .then(setW)
      .catch((e) => setError(errorText(e, "That waybill could not be opened.")));
  }, [id]);
  useEffect(() => { setW(null); load(); }, [load]);

  const toast = useToast();
  const ask = useAsk();

  /** Send it out, sign for it, or record that it did not go.
   *
   *  The first version of this page linked back to the deliveries list to do
   *  each of these, which is not acting on the record — it is sending somebody
   *  to the list to act on it there, with the waybill they were reading held
   *  in their head. Every one of these endpoints already existed.
   */
  async function act(what: "dispatch" | "deliver" | "fail") {
    if (!w) return;
    try {
      if (what === "dispatch") {
        await api.post(`/api/waybills/${w.id}/dispatch`, {});
        toast.ok(`${w.waybill_number} is out for delivery.`);
      } else if (what === "deliver") {
        const answer = await ask({
          title: `Who took ${w.waybill_number}?`,
          body: w.requires_id_check
            ? "This delivery contains a controlled substance. The recipient's "
              + "identity must be checked at the door and recorded."
            : "A parcel signed for by nobody is a missing parcel with a tick "
              + "against it.",
          field: "Received by",
          placeholder: w.recipient || "Full name of whoever took it",
          required: true, maxLength: 120,
          confirmLabel: "Delivered",
        });
        if (!answer.ok) return;
        await api.post(`/api/waybills/${w.id}/deliver`, {
          received_by: answer.value, id_number_seen: "",
          collected: w.cod_amount || null,
        });
        toast.ok(`Signed for by ${answer.value}.`);
      } else {
        const answer = await ask({
          title: `${w.waybill_number} did not deliver`,
          body: "The medicine is still the pharmacy's and still owed to the "
              + "patient. Say what happened so somebody can try again.",
          field: "What happened",
          placeholder: "Nobody home, gate locked",
          required: true,
          confirmLabel: "Record the failure",
          destructive: true,
        });
        if (!answer.ok) return;
        await api.post(`/api/waybills/${w.id}/fail`, { reason: answer.value });
        toast.warn("Recorded. The medicine is still ours.");
      }
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Deliveries", to: "/deliveries" },
              { label: w?.waybill_number ?? "This delivery" }]}
      eyebrow="Waybill"
      title={w?.waybill_number ?? ""}
      subtitle={w && [w.recipient, w.driver ? `driver ${w.driver}` : ""]
        .filter(Boolean).join(" · ")}
      loading={!w && !error}
      error={error}
      // Every delivery action lived on the list. Opening a waybill to check an
      // address and then having to go back to the list to send it out is the
      // shape of a report, not a work screen.
      actions={w && (
        <div className="page-actions">
          {w.status === "pending" && (
            <BusyButton className="btn primary" onClick={() => act("dispatch")}
                        busyLabel="Sending…"><PaperPlaneTilt size={14} weight="bold" /> Send it out</BusyButton>
          )}
          {w.status === "out" && (
            <BusyButton className="btn primary" onClick={() => act("deliver")}
                        busyLabel="Recording…"><SignIn size={14} weight="bold" /> Sign for it</BusyButton>
          )}
          {(w.status === "pending" || w.status === "out") && (
            <BusyButton className="btn secondary" onClick={() => act("fail")}
                        busyLabel="Recording…"><Prohibit size={14} weight="bold" /> Did not deliver</BusyButton>
          )}
          {w.driver_profile_id && (
            <Link className="btn secondary" to={`/drivers/${w.driver_profile_id}`}><ArrowRight size={14} weight="bold" /> 
              The driver
            </Link>
          )}
          {w.patient_id && (
            <Link className="btn secondary" to={`/patients/${w.patient_id}`}><ArrowRight size={14} weight="bold" /> 
              The patient
            </Link>
          )}
        </div>
      )}
      facts={[
        /* A delivery is asked the same four questions whoever is driving, so
           the four labels are up before the answers are. The colours wait with
           the answers: a run nobody has read yet has not failed. */
        { label: "Status",
          value: <Figure ready={!!w} w="10ch">{w?.status}</Figure>,
          tone: w ? (TONE[w.status] || undefined) : undefined,
          hint: w?.status === "failed" ? "the medicine is still ours" : undefined },
        { label: "Raised",
          value: <Figure ready={!!w} w="16ch">{w && fmtDateTime(w.created_at)}</Figure>,
          hint: w?.created_by || undefined },
        { label: "Delivered",
          value: <Figure ready={!!w} w="16ch">
            {w && (w.delivered_at ? fmtDateTime(w.delivered_at) : "Not yet")}
          </Figure>,
          hint: w?.received_by ? `signed by ${w.received_by}` : undefined },
        { label: "Identity check",
          value: <Figure ready={!!w} w="12ch">
            {w && (w.requires_id_check ? "required" : "Not required")}
          </Figure>,
          tone: w && w.requires_id_check && !w.id_number_seen && w.status === "delivered"
            ? "bad" : undefined,
          hint: w?.id_number_seen || undefined },
      ]}
    >
      {w && (
        <>
          {w.status === "failed" && (
            <div className="alert error">
              <Warning size={16} weight="fill" />
              <span>
                <b>This delivery did not arrive.</b>{" "}
                {w.failure_reason || "No reason was recorded."} The medicine is
                still the pharmacy's. It has not been handed to anybody, so it
                is either back on the shelf or still in the vehicle.
              </span>
            </div>
          )}

          {/* The one that matters to an inspector: a controlled medicine that
              had to be handed to a named person, delivered with nothing
              recorded about who took it. */}
          {w.requires_id_check && w.status === "delivered" && !w.id_number_seen && (
            <div className="alert error">
              <Warning size={16} weight="fill" />
              <span>
                <b>This delivery needed an identity check and none was
                recorded.</b> The medicine has gone and there is nothing on file
                saying who took it.
              </span>
            </div>
          )}
        </>
      )}

      {/* A waybill is the same chain of custody whichever one you open, and the
          three panel headings and the seven labels under them say what that
          chain is. Held behind the fetch, somebody chasing a parcel under
          pressure got a header and a blank page. Now the questions stand still
          and the answers arrive into them. */}
      <Panel title="Chain of custody"
             aside={<span className="muted small">
               Who had it, and when it changed hands
             </span>}>
        <ul className="wb-steps">
          <Step label="Raised" at={w?.created_at} who={w?.created_by}
                done={!!w} ready={!!w} />
          <Step label="Left the pharmacy" at={w?.dispatched_at}
                who={w?.driver || undefined}
                note={w && !w.driver ? "No driver recorded" : undefined}
                done={!!w?.dispatched_at} ready={!!w} />
          {/* The last leg is named by what became of it, so its label is part
              of the answer rather than part of the frame. */}
          <Step label={<Figure ready={!!w} w="12ch">
                         {w && (w.status === "failed" ? "Did not arrive" : "Handed over")}
                       </Figure>}
                at={w?.delivered_at}
                who={w?.received_by || undefined}
                note={w?.status === "failed" ? w.failure_reason : undefined}
                done={!!w?.delivered_at || w?.status === "failed"} ready={!!w} />
        </ul>
      </Panel>

      <div className="grid cols-2">
        <Panel title="Where it was going">
          <dl className="kv">
            <dt>Recipient</dt>
            <dd>
              <Figure ready={!!w} w="20ch">
                {w && (
                  <EntityLink kind="patient" id={w.patient_id}>
                    {w.recipient || "none"}
                  </EntityLink>
                )}
              </Figure>
            </dd>
            <dt>Address</dt>
            <dd className="wrap">
              <Figure ready={!!w} w="34ch">
                {w && (w.address || <span className="muted">None given</span>)}
              </Figure>
            </dd>
            <dt>Telephone</dt>
            <dd>
              <Figure ready={!!w} w="14ch">
                {w && (w.phone
                  ? <a href={`tel:${w.phone}`} className="row-link">
                      <Phone size={13} /> {w.phone}
                    </a>
                  : <span className="muted">No number</span>)}
              </Figure>
            </dd>
            <dt>Instructions</dt>
            <dd className="wrap">
              <Figure ready={!!w} w="34ch">
                {w && (w.instructions || <span className="muted">None</span>)}
              </Figure>
            </dd>
          </dl>
        </Panel>

        <Panel title="What it was for">
          <dl className="kv">
            <dt>Sale</dt>
            <dd>
              <Figure ready={!!w} w="8ch">
                {w && (
                  <EntityLink kind="sale" id={w.sale_id}>
                    {w.sale_id ? `#${w.sale_id}` : "none"}
                  </EntityLink>
                )}
              </Figure>
            </dd>
            <dt>Patient</dt>
            <dd>
              <Figure ready={!!w} w="20ch">
                {w && (
                  <EntityLink kind="patient" id={w.patient_id}>
                    {w.patient_id ? w.recipient : "none"}
                  </EntityLink>
                )}
              </Figure>
            </dd>
            <dt>Identity seen</dt>
            <dd>
              <Figure ready={!!w} w="16ch">
                {w && (w.id_number_seen || <span className="muted">Not recorded</span>)}
              </Figure>
            </dd>
          </dl>
        </Panel>

        {/* The signature taken at the door. Shown rather than described,
            because a claim is argued from the mark itself and "signed:
            yes" is not evidence of anything. Whether there is one at all is
            part of the answer, so this card still waits for it. */}
        {w?.signature && (
          <Panel title="Signed for at the door">
            <img className="wb-signature" src={w.signature}
                 alt={`Signature of ${w.received_by || "the recipient"}`} />
            <p className="muted small">
              {w.received_by || "The recipient"} signed on the driver's
              phone{w.delivered_at ? ` on ${fmtDateTime(w.delivered_at)}` : ""}.
            </p>
          </Panel>
        )}
      </div>
    </RecordPage>
  );
}
