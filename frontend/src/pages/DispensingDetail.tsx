/** One handover, in full.
 *
 *  The dispensing history listed thousands of these and opened none. Every
 *  column on that list was a link to something *else* — the script, the
 *  patient, the prescriber, and the dispensing itself was the one thing you
 *  could not read.
 *
 *  That is the wrong way round. On a controlled item this row IS the legal
 *  record, and "who had it, checked by whom, against which script" is a
 *  question asked by an inspector rather than out of curiosity.
 *
 *  The compliance block shows on every dispensing, not only scheduled ones. A
 *  blank identity check on an S5 has to read as a blank; a section that
 *  disappears when it is empty is a section nobody notices is missing.
 */
import { useCallback, useEffect, useState } from "react";
import RepeatValue from "../components/RepeatValue";
import { Link, useParams } from "react-router-dom";
import { ArrowRight, ArrowSquareOut, Check, CheckCircle, Circle, HandArrowDown, Printer, Warning, XCircle } from "@phosphor-icons/react";
import { api, errorText, fmtDate, fmtDateTime, money } from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useAsk, useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import { useScheduleCodes } from "../schedules";
import Person from "../components/Person";
import Th from "../components/Th";
import LabelSheet from "../components/LabelSheet";
import FunderCalls, { FunderCall } from "../components/FunderCalls";
import { useLabelPrinter } from "../hooks/useLabelPrinter";

interface Detail {
  id: number; quantity: number; dispensed_at: string; is_repeat: boolean;
  dispensed_by: string; dispensed_by_id: number | null;
  pharmacist_initial: string;
  dispense_type: string; schedule: number;
  id_verified: boolean; id_number_seen: string;
  script_sighted: boolean; prescriber_verified: boolean;
  compliance_notes: string;
  /** Every point that could have been covered, each marked. Optional for an
   *  older server. */
  counselling?: { key: string; label: string; covered: boolean }[];
  counselling_notes?: string;
  counselled_by?: string;
  /** The pack was scanned and matched to the script line. */
  scan_verified?: boolean;
  scan_code?: string;
  collected_at: string | null; collected_name: string; collected_by: string;
  days_waiting: number | null;
  product: { id: number; name: string; form: string; schedule: number } | null;
  patient: { id: number | null; name: string; phone: string };
  prescription: { id: number; number: string; date: string;
                  doctor: string; doctor_id: number | null } | null;
  directions: string; icd10_code: string;
  sale: { id: number; number: string; status: string;
          total: number; line_value: number } | null;
  repeat: { item_id: number; allowed: number; used: number; left: number;
            next_due: string | null; interval_days: number } | null;
  siblings: { id: number; product: string; quantity: number;
              dispensed_at: string; collected_at: string | null }[];
  /** What a funder was asked about this handover and what they said.
   *  Optional for an older server, which returned nothing here. */
  funder_calls?: FunderCall[];
}

/** A check on a handover, in the three states a handover actually has.
 *
 *  A SECOND CROSS IS NOT THE SAME AS THE FIRST. This drew a red cross for
 *  every check nobody had ticked, so an ordinary pharmacist-prescribed
 *  amoxicillin — no identity check required, no script to sight, no
 *  counselling written down — came out as ten failures in a column, in the
 *  colour this product uses for a refused claim. Nothing had failed. The
 *  page was reporting silence as fault.
 *
 *  Where the omission IS a fault the cross stays, and that is what `matters`
 *  decides: on a scheduled item the record is the legal record and a gap in
 *  it is exactly what an inspection is looking for. Everywhere else an
 *  unticked check is said quietly, in words, as not recorded — which is what
 *  it is, and is never a dash.
 */
function Mark({ ok, matters, children }: {
  ok: boolean; matters?: boolean; children: React.ReactNode;
}) {
  const state = ok ? "done" : matters ? "missing" : "unrecorded";
  return (
    <li className={`dd-mark is-${state}`}>
      {ok ? <CheckCircle size={15} weight="fill" />
        : matters ? <XCircle size={15} weight="fill" />
        : <Circle size={14} weight="bold" />}
      <span>{children}</span>
      {!ok && <em>{matters ? "missing" : "not recorded"}</em>}
    </li>
  );
}

export default function DispensingDetail() {
  const schedCode = useScheduleCodes();
  const { id } = useParams();
  const [d, setData] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  /** The reprint dialog, opened only where this machine has no printer set —
   *  which is also where the printer gets chosen. */
  const [reprint, setReprint] = useState<number | null>(null);
  const label = useLabelPrinter(setReprint);

  const load = useCallback(() => {
    api.get<Detail>(`/api/dispensings/${id}`)
      .then(setData)
      .catch((e) => setError(errorText(e)));
  }, [id]);
  useEffect(load, [load]);

  const controlled = !!d && ((d.schedule || 0) >= 5 || d.dispense_type === "controlled");
  const incomplete = controlled && !(d!.id_verified && d!.script_sighted);

  const toast = useToast();
  const ask = useAsk();
  /** Hand the bag over from the will-call shelf.
   *
   *  This page says a bag has been sitting there for eleven days and had no
   *  way to close it — the collection lived only on the will-call screen, so
   *  reading the record and acting on it were two places.
   */
  async function collect() {
    if (!d) return;
    // ASKED ONLY WHERE THE LAW ASKS.
    //
    // This demanded a name for every hand-over, with the patient's own name
    // showing as grey placeholder text it then refused to accept as the
    // answer: the screen knew the overwhelmingly common reply and made
    // somebody type it anyway. The shelf screen has always had the right rule
    // (WillCall.tsx) and asks only for a controlled item, so one action had
    // two rules depending on which door it was reached through.
    const controlledItem = (d.schedule || 0) >= 5;
    let takenBy = "";
    if (controlledItem) {
      const answer = await ask({
        title: `Who is taking ${d.product?.name ?? "this"}?`,
        body: `This is a ${schedCode(d.schedule)} item. The name of whoever `
            + "physically receives it is the answer to \"who had it\".",
        field: "Name, as given",
        placeholder: "Full name",
        required: true,
        maxLength: 120,
        confirmLabel: "Record the handover",
      });
      if (!answer.ok) return;
      takenBy = answer.value;
    }
    try {
      await api.post(`/api/dispensing/will-call/${d.id}/collect`,
                     { taken_by: takenBy, id_seen: "" });
      toast.ok(takenBy ? `Handed to ${takenBy}.` : "Handed over.");
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be recorded."));
    }
  }
  return (
    <RecordPage
      trail={[{ label: "Dispensing history", to: "/dispensing-history" },
              { label: d?.product?.name ?? "Dispensing" }]}
      eyebrow="Dispensing"
      title={d?.product?.name ?? "Dispensing"}
      subtitle={d && (
        <>
          {d.quantity} to {d.patient.name} on {fmtDateTime(d.dispensed_at)}
          {d.dispensed_by && ` · ${d.dispensed_by}`}
          {d.is_repeat && " · a repeat"}
        </>
      )}
      loading={!d && !error}
      error={error}
      actions={d && (
        <div className="page-actions">
          {!d.collected_at && (
            <BusyButton className="btn primary" onClick={collect}
                        busyLabel="Recording…"><HandArrowDown size={14} weight="bold" /> 
              Hand it over
            </BusyButton>
          )}
          {d.sale && (
            <Link className="btn secondary" to={`/sales/${d.sale.id}`}><ArrowRight size={14} weight="bold" /> 
              The sale
            </Link>
          )}
          {d.prescription && (
            <Link className="btn secondary"
                  to={`/prescriptions/${d.prescription.id}`}><ArrowRight size={14} weight="bold" /> 
              The script
            </Link>
          )}
          {/* THE SCREEN THIS IS ASKED FOR ON, and it could not do it.
              A dispensing's own record is where somebody lands from the
              history, and the one thing they came to do about an old
              dispensing — print the sticker again, because the box came back
              or the first one smudged — was only possible from the list they
              had just left. */}
          {d.prescription && (
            <button className="btn secondary"
                    disabled={label.busy(d.prescription.id)}
                    onClick={() => d.prescription
                      && void label.print(d.prescription.id)}
                    aria-label={label.says} title={label.says}>
              <Printer size={14} weight="bold" />
              {label.busy(d.prescription.id) ? "Printing…" : "Print the label"}
            </button>
          )}
        </div>
      )}
      facts={[
        /* Quantity, collection and the state of the record are asked of every
           dispensing, so those three labels stand from the first frame and only
           their answers pulse. Charged and Repeat are not: a dispensing that
           was never sold has no charge and one off a single script has no
           repeat, and inventing a label for a figure that will never come is
           worse than the strip growing by one. */
        { label: "Dispensed",
          value: <Figure ready={!!d} w="4ch">{d?.quantity}</Figure>,
          hint: d?.product?.form || undefined },
        { label: "Collected",
          value: <Figure ready={!!d} w="11ch">
            {d && (d.collected_at ? fmtDate(d.collected_at) : "Not yet")}
          </Figure>,
          hint: <Figure ready={!!d} w="16ch">
            {d && (d.collected_at ? (d.collected_name || "Taker not recorded")
              : d.days_waiting !== null ? `${d.days_waiting} days on the shelf`
              : "still on the shelf")}
          </Figure>,
          tone: !d ? undefined
            : d.collected_at ? undefined
            : (d.days_waiting ?? 0) > 14 ? "bad" : "warn" },
        ...(d?.sale ? [{
          label: "Charged",
          value: money(d.sale.line_value || d.sale.total),
          hint: d.sale.line_value ? "this line" : "the whole sale",
        }] : []),
        ...(d?.repeat ? [{
          label: "Repeat",
          value: `${d.repeat.used} of ${d.repeat.allowed}`,
          hint: d.repeat.left > 0 ? `${d.repeat.left} left` : "the last one",
        }] : []),
        { label: "Record",
          value: <Figure ready={!!d} w="11ch">
            {d && (incomplete ? "incomplete" : controlled ? "complete" : "kept")}
          </Figure>,
          hint: controlled ? `schedule ${d!.schedule}` : undefined,
          tone: incomplete ? "bad" : undefined },
      ]}
    >
      {/* The gate that stood here withheld both card headings, the nine
          labels under them, the wording of every compliance check and the
          head of the sibling table until the dispensing came back. A handover
          record asks the same questions of every dispensing, scheduled or
          not, and that is the whole reason this block never disappears when
          it is empty. Withholding the questions while the answers load was
          the same fault in a smaller form. Only the answers pulse now. */}

      {/* Not collected is the state that costs money and nobody sees. The
          stock is off the shelf, the patient is not taking it, and on a
          scheme script a claim has been made for something never received. */}
      {d && !d.collected_at && (
        <div className={`alert ${(d.days_waiting ?? 0) > 14 ? "error" : "warn"}`}>
          <Warning size={16} weight="fill" />{" "}
          Still on the will-call shelf
          {d.days_waiting !== null && `: ${d.days_waiting} day${
            d.days_waiting === 1 ? "" : "s"} now`}
          . The stock is out of circulation and the patient is not taking it.
        </div>
      )}

      {d && incomplete && (
        // Said out loud rather than left for somebody to infer from two
        // red crosses. A scheduled item handed over without the checks is
        // exactly what an inspection is looking for.
        <div className="alert error">
          <Warning size={16} weight="fill" />{" "}
          This is a schedule {d.schedule} item and the handover record is
          incomplete.
        </div>
      )}

      <div className="grid cols-2">
        <Panel title="What was handed over">
          <dl className="kv">
            <dt>Medicine</dt>
            <dd>
              <Figure ready={!!d} w="20ch">
                {d && (
                  <>
                    {d.product
                      ? <EntityLink kind="product" id={d.product.id}>
                          {d.product.name}
                        </EntityLink>
                      : "none"}
                    {d.product?.form && (
                      <span className="muted"> · {d.product.form}</span>
                    )}
                    {(d.product?.schedule ?? 0) > 0 && (
                      <span className="badge warn"> {schedCode(d.product!.schedule)}</span>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Quantity</dt>
            <dd><Figure ready={!!d} w="4ch">{d?.quantity}</Figure></dd>
            <dt>Directions</dt>
            <dd className="wrap">
              <Figure ready={!!d} w="30ch">
                {d && (d.directions || <span className="muted">None recorded</span>)}
              </Figure>
            </dd>
            <dt>Diagnosis</dt>
            <dd className="mono">
              <Figure ready={!!d} w="8ch">
                {d && (d.icd10_code || <span className="muted">None</span>)}
              </Figure>
            </dd>
            <dt>Patient</dt>
            <dd>
              <Figure ready={!!d} w="18ch">
                {d && (
                  <>
                    {d.patient.id
                      ? <EntityLink kind="patient" id={d.patient.id}><Person name={d.patient.name} /></EntityLink>
                      : d.patient.name}
                    {d.patient.phone && (
                      <div className="muted small">{d.patient.phone}</div>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Script</dt>
            <dd>
              <Figure ready={!!d} w="14ch">
                {d && (d.prescription ? (
                  <>
                    <EntityLink kind="prescription" id={d.prescription.id}>
                      {d.prescription.number || `#${d.prescription.id}`}
                    </EntityLink>
                    {d.prescription.date && (
                      <span className="muted"> · {fmtDate(d.prescription.date)}</span>
                    )}
                    {d.prescription.doctor && (
                      <div className="muted small">
                        {d.prescription.doctor_id
                          ? <EntityLink kind="prescriber" id={d.prescription.doctor_id}><Person name={d.prescription.doctor} /></EntityLink>
                          : d.prescription.doctor}
                      </div>
                    )}
                  </>
                ) : <span className="muted">None</span>)}
              </Figure>
            </dd>
            {d?.sale && (
              <>
                <dt>Sale</dt>
                <dd>
                  <EntityLink kind="sale" id={d.sale.id}>
                    {d.sale.number}
                  </EntityLink>{" "}
                  <span className={`badge ${
                    d.sale.status === "paid" ? "ok"
                      : d.sale.status === "void" ? "bad" : "warn"}`}>
                    {d.sale.status}
                  </span>
                </dd>
              </>
            )}
          </dl>
        </Panel>

        <Panel
          title="The record"
          // Which of the two sentences applies depends on the schedule, so
          // it waits rather than guessing and telling somebody this is not
          // the legal record when it is.
          aside={d ? <span className="muted small">
            {controlled
              ? "A scheduled item. This is the legal record"
              : "Kept on every dispensing, so a gap reads as a gap"}
          </span> : undefined}
        >
          <dl className="kv">
            <dt>Dispensed by</dt>
            <dd>
              <Figure ready={!!d} w="16ch">
                {d && (
                  <>
                    {d.dispensed_by_id
                      ? <EntityLink kind="staff" id={d.dispensed_by_id}>
                          {d.dispensed_by || "none"}
                        </EntityLink>
                      : d.dispensed_by || <span className="muted">None</span>}
                    {d.pharmacist_initial && (
                      <span className="muted"> · initialled {d.pharmacist_initial}</span>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>When</dt>
            <dd>
              <Figure ready={!!d} w="16ch">{d && fmtDateTime(d.dispensed_at)}</Figure>
            </dd>
            <dt>Collected</dt>
            <dd>
              <Figure ready={!!d} w="16ch">
                {d && (d.collected_at ? (
                  <>
                    {fmtDateTime(d.collected_at)}
                    {d.collected_name && (
                      <div className="muted small">
                        Taken by {d.collected_name}
                        {d.collected_by && ` · released by ${d.collected_by}`}
                      </div>
                    )}
                  </>
                ) : <span className="muted">Still on the shelf</span>)}
              </Figure>
            </dd>
          </dl>
          {/* THE CHECKS, UNDER A HEADING OF THEIR OWN.
              They ran straight on from "Collected · Still on the shelf" with
              nothing between, so the first of them read as another row of
              the list above it. They are a different kind of fact: those
              are what happened, these are what was checked. */}
          <div className="dd-checks">
            <h4>
              Checked at the counter
              {d && <span className="muted">{controlled
                ? ` · required on a schedule ${d.schedule} item`
                : " · kept on every dispensing"}</span>}
            </h4>
            <ul className="dd-marks">
              {d ? (
                <>
                  {d.scan_verified !== undefined && (
                    <Mark ok={!!d.scan_verified} matters={controlled}>
                      Pack scanned{d.scan_code && `: ${d.scan_code}`}
                    </Mark>
                  )}
                  <Mark ok={d.script_sighted} matters={controlled}>
                    Original script sighted
                  </Mark>
                  <Mark ok={d.prescriber_verified} matters={controlled}>
                    Prescriber verified
                  </Mark>
                  <Mark ok={d.id_verified} matters={controlled}>
                    Identity checked{d.id_number_seen && `: ${d.id_number_seen}`}
                  </Mark>
                </>
              ) : (
                /* The points themselves are written here, so they are read
                   while the answers come. The mark is not: a cross drawn
                   before the server has said anything would report a failed
                   check on a record nobody has looked at. */
                ["Original script sighted", "Prescriber verified",
                 "Identity checked"].map((point) => (
                  <li key={point} className="dd-mark">
                    <Figure ready={false} w="2ch">{null}</Figure>
                    <span>{point}</span>
                  </li>
                ))
              )}
            </ul>
            {d?.compliance_notes && (
              <p className="prose">{d.compliance_notes}</p>
            )}
          </div>

          {/* WHAT THE PATIENT WAS TOLD. Every point stays listed, covered
              or not, so a record with nothing ticked reads as nothing
              covered rather than as a section somebody has to notice is
              absent — but as a line of chips rather than six red crosses.
              Counselling is good practice and not the legal record, so a
              point nobody wrote down has not failed an inspection; it has
              simply not been written down, and the heading says so once. */}
          {d?.counselling && (
            <div className="dd-counsel">
              <h4>
                Counselling
                <span className="muted">
                  {d.counselling.some((p) => p.covered)
                    ? ` · ${d.counselling.filter((p) => p.covered).length} of `
                      + `${d.counselling.length}`
                      + (d.counselled_by ? `, by ${d.counselled_by}` : "")
                    : " · none recorded"}
                </span>
              </h4>
              <ul className="dd-chips">
                {d.counselling.map((p) => (
                  <li key={p.key} className={p.covered ? "is-done" : ""}>
                    {p.covered && <Check size={11} weight="bold" />}
                    {p.label}
                  </li>
                ))}
              </ul>
              {d.counselling_notes && <p className="prose">{d.counselling_notes}</p>}
            </div>
          )}
        </Panel>
      </div>

      {/* Most dispensings are not on a repeat, so this card is not part of
          the frame and has nothing to hold open. */}
      {d?.repeat && (
        <Panel
          title="Where this sits in the repeat"
          aside={<Link className="btn ghost sm"
                       to={`/repeats/${d.repeat.item_id}`}><ArrowSquareOut size={14} weight="bold" /> 
            Open the repeat
          </Link>}
        >
          <p className="muted">
            Fill {d.repeat.used} of {d.repeat.allowed}
            {d.repeat.left > 0
              ? `, ${d.repeat.left} left`
              : ", the last one on this script"}
            {d.repeat.next_due && ` · next due ${fmtDate(d.repeat.next_due)}`}
            {d.repeat.interval_days
              ? ` · every ${d.repeat.interval_days} days`
              : ""}
          </p>
        </Panel>
      )}

      {/* WHAT THE FUNDER WAS ASKED, where the question gets asked.
          This record is what a funder query is answered from months later,
          and the request and the reply behind it were readable only on the
          Admin tab's switch log - a different screen, opened by a different
          person. A dispensing that never reached a switch at all used to
          leave no trace on either. */}
      <Panel
        slim
        title="What the funder was asked"
        count={d?.funder_calls?.length}
        empty={d
          ? (d.sale
             ? "No funder was asked anything about this handover."
             : "This was not settled through a sale, so no funder was asked.")
          : undefined}
        aside={<span className="muted small">
          The request and the reply, word for word, so a query months from now
          is answered from the record
        </span>}
      >
        {d?.funder_calls?.length
          ? <FunderCalls calls={d.funder_calls} />
          : null}
      </Panel>

      <Panel
        slim
        title="The rest of this script"
        count={d?.siblings.length}
        /* The one thing this card exists to say is whether the rest of the
           bag is still on the shelf, so it must not say "nothing else" until
           it has been told. */
        empty={d ? "Nothing else was dispensed against this script." : undefined}
        aside={<span className="muted small">
          {/* A bag with one of three items in it is a different thing from
              a finished script, and only this says which. */}
          So a bag is not handed over while its other half stays on the shelf
        </span>}
      >
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <Th>Medicine</Th><Th className="num">Qty</Th>
                <Th>Dispensed</Th><Th>Collected</Th>
              </tr>
            </thead>
            {!d ? (
              <GhostRows cols={4} rows={3}
                         widths={["75%", "30%", "60%", "50%"]} />
            ) : (
              <tbody>
                {d.siblings.map((s) => (
                  <tr key={s.id}>
                    <td><Link to={`/dispensings/${s.id}`}>{s.product}</Link></td>
                    <td className="num">{s.quantity}</td>
                    <td>{fmtDateTime(s.dispensed_at)}</td>
                    <td>
                      {s.collected_at
                        ? fmtDate(s.collected_at)
                        : <span className="badge warn">On the shelf</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      </Panel>
      {reprint !== null && (
        <LabelSheet rxId={reprint} onClose={() => setReprint(null)} />
      )}
    </RecordPage>
  );
}
