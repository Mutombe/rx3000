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
import { ArrowRight, ArrowSquareOut, ArrowUUpLeft, Basket, Check, CheckCircle, Circle, HandArrowDown, Printer, Warning, XCircle } from "@phosphor-icons/react";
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
import ClaimFormButton, { ClaimFormDownload }
  from "../components/ClaimFormButton";
import { REVERSAL_REASONS } from "../reversal";
import { useDoing } from "../components/Doing";
import { bagName } from "../components/TakeItBack";

/** A bill the till can still add to. A settled sale cannot be changed: the
 *  receipt has been handed over. The server refuses the same states in
 *  `pos_router.add_to_sale`; this is only about which button to draw. */
const STILL_OWED = ["pending", "held", "parked", "part_paid"];

/** What the server says reversing this would do, before anything is written. */
interface Preview {
  returning: number;
  outstanding: number;
  sale_number: string;
  refund: number;
  notes: string[];
}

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
  /** Supplied, and then sent back. Kept apart from collection because
   *  "nobody came for it" and "the ward returned it" are different facts
   *  that both leave a bag off the shelf. Optional for an older server. */
  returned_quantity?: number;
  reversed_at?: string | null;
  reversal_reason?: string;
  reversal_restocked?: boolean;
  reversed_by?: string;
  days_waiting: number | null;
  product: { id: number; name: string; form: string; schedule: number } | null;
  patient: { id: number | null; name: string; phone: string };
  prescription: { id: number; number: string; date: string;
                  doctor: string; doctor_id: number | null } | null;
  directions: string; icd10_code: string;
  sale: { id: number; number: string; status: string;
          total: number; line_value: number } | null;
  /** The claim this handover was billed under, and whether it can still be
   *  taken back off the funder.
   *
   *  THE CLAIM IS THE SALE'S, NOT THIS LINE'S. One claim covers every
   *  medicine on the script, so reversing it takes all of them back - which
   *  is why `covers` is carried and said out loud beside the button. Optional
   *  for an older server. */
  claim?: {
    id: number; number: string; status: string; currency: string;
    claimed: number; approved: number;
    /** What the funder left the patient, in the SALE's money - never
     *  `claimed` less `approved`, which on a fund registered in ZiG are two
     *  different currencies. The claim form's button is drawn off it. */
    shortfall?: number;
    reversed_at: string | null; reversal_reason: string;
    covers: number;
    reversal: { may: boolean; why_not: string };
  } | null;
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
  /** The bag the reprint dialog is about, where the dialog is where this
   *  till ends up. Kept beside the script because a label belongs to a
   *  dispensing: a script dispensed twice would otherwise preview the lines
   *  from both bags. */
  const [reprint, setReprint] = useState<
    { rxId: number; saleId: number | null; dispensingId: number | null } | null
  >(null);
  const label = useLabelPrinter((rxId, saleId, dispensingId) =>
    setReprint({ rxId, saleId: saleId ?? null,
                 dispensingId: dispensingId ?? null }));

  const load = useCallback(() => {
    api.get<Detail>(`/api/dispensings/${id}`)
      .then(setData)
      .catch((e) => setError(errorText(e)));
  }, [id]);
  useEffect(load, [load]);

  const controlled = !!d && ((d.schedule || 0) >= 5 || d.dispense_type === "controlled");
  const incomplete = controlled && !(d!.id_verified && d!.script_sighted);

  const toast = useToast();
  const doing = useDoing();
  const ask = useAsk();
  /** A refusal that stays until the page is left. See `reverseClaim`. */
  const [refusal, setRefusal] = useState("");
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
  /** What this supply would do if it came back, and then doing it.
   *
   *  THE WARD THAT OVER-ORDERED.
   *
   *  A pharmacy next to a hospital sends supplies on a phone call and some of
   *  it comes back the same afternoon. The only reversal that existed deletes
   *  the dispensing and refuses outright once anybody has collected the bag —
   *  which is this case exactly, because the bag went to the ward.
   *
   *  Read before it is done. This moves stock and money at once, so the
   *  server is asked what would happen and the figures it returns are shown
   *  before anything is written. Nothing here chooses an amount.
   */
  async function itCameBack() {
    if (!d) return;
    let preview: Preview;
    try {
      preview = await api.get<Preview>(`/api/dispensing/${d.id}/reversal`);
    } catch (e) {
      toast.error(errorText(e, "What this would do could not be worked out, "
                               + "so nothing has been changed."));
      return;
    }
    const { ok, value } = await ask({
      title: "It came back",
      body: (
        <>
          <p>
            Putting <b>{preview.returning}</b> of {d.quantity}{" "}
            {d.product?.name || "this medicine"} back
            {preview.sale_number
              ? <> and taking <b>{money(preview.refund)}</b> off{" "}
                  {preview.sale_number}</>
              : null}.
          </p>
          {/* Every consequence the server named, in its words. A refund on a
              settled bill, and a controlled item that cannot go back on a
              saleable shelf, are both said here before the button. */}
          {(preview.notes ?? []).map((n) => (
            <p key={n} className="muted">{n}</p>
          ))}
          <p data-said className="muted">
            The dispensing stays on file and records the return. The script
            line is not re-opened: it was supplied, and then returned.
          </p>
        </>
      ),
      field: "Why is it coming back?",
      placeholder: "Ward 4 over-ordered; boxes still sealed",
      required: true,
      maxLength: 200,
      confirmLabel: "Take it back",
    });
    if (!ok) return;
    try {
      const said = await api.post<{ said: string }>(
        `/api/dispensing/${d.id}/reversal`,
        { quantity: preview.returning, reason: value, restock: true });
      toast.ok(said.said || "Taken back.");
      load();
    } catch (e) {
      toast.error(errorText(e, "It could not be taken back, and nothing has "
                               + "been changed."));
    }
  }

  /** TAKE THE CLAIM BACK OFF THE FUNDER, FROM THE HANDOVER'S OWN RECORD.
   *
   *  "It came back" above is a different act and the two are easy to confuse,
   *  which is why both say what they do in full: a return puts medicine back
   *  on the shelf and leaves the claim where it is, and this withdraws the
   *  claim and the sale with it.
   *
   *  It is also not this line. The claim covers the whole script, so the
   *  question names how many medicines go back, and the sentence says the
   *  script returns to the console - because it does, all of it.
   *
   *  Same endpoint and same words as the console's own button. A reversal
   *  written out a second time is a reversal that drifts from the first. */
  async function reverseClaim() {
    const claim = d?.claim;
    if (!d || !claim) return;
    const { ok, value } = await ask({
      title: `Reverse ${claim.number || "this claim"}?`,
      body: (
        <>
          <p>
            The funder is told to take the claim back.{" "}
            {d.sale ? <><b>{d.sale.number}</b> is withdrawn</> : "The sale is withdrawn"},
            the medicine goes back to the batches it came from, and the script
            returns to the dispensing console to be corrected and sent again.
          </p>
          {claim.covers > 1 && (
            <p className="muted">
              This claim covers {claim.covers} medicines, not just{" "}
              {d.product?.name || "this one"}. All of them come back.
            </p>
          )}
        </>
      ),
      field: "Why it is being reversed",
      suggestions: REVERSAL_REASONS,
      placeholder: "Or type the reason",
      required: true,
      maxLength: 200,
      confirmLabel: "Reverse it",
      destructive: true,
    });
    if (!ok) return;
    try {
      const said = await api.post<{ sale_number: string; said: string }>(
        `/api/claiming/capture/${claim.id}/reverse`, { reason: value });
      toast.ok(`${said.sale_number} reversed. ${said.said}`);
      doing.retire(bagName(d.sale?.id));
      setRefusal("");
      load();
    } catch (e) {
      // STANDS ON THE PAGE, NOT ONLY IN A TOAST. The refusal of a reversal is
      // a result to be evidenced rather than acknowledged, and a message that
      // fades cannot be photographed or read twice.
      const why = errorText(e, "That claim could not be reversed, and nothing "
                               + "has been changed.");
      setRefusal(why);
      toast.error(why);
    }
  }

  return (
    <RecordPage
      trail={[{ label: "Dispensing History", to: "/dispensing-history" },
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
          {/* ONE BILL FOR ONE CUSTOMER.
              A patient collecting a script with a shortfall and a bottle of
              water in their hand is one person in one queue; rung up
              separately they are two sales, two receipts, and on a card two
              bank charges the pharmacy carries. The till has been able to add
              to a waiting bag for a while, and the only way in was the till's
              own waiting list — so from a dispensing or a script there was no
              way to reach it at all. */}
          {d.sale && STILL_OWED.includes(d.sale.status) && (
            <Link className="btn secondary" to={`/pos?add=${d.sale.id}`}>
              <Basket size={14} weight="bold" /> Add items at the till
            </Link>
          )}
          {/* A ward sending supplies back. Offered only where something is
              left to send back, so a dispensing already returned in full does
              not carry a button that can only refuse. */}
          {(d.returned_quantity ?? 0) < d.quantity && (
            <button className="btn secondary" onClick={itCameBack}>
              <ArrowUUpLeft size={14} weight="bold" /> It came back
            </button>
          )}
          {/* THE CLAIM, UNDONE WHERE THE HANDOVER IS READ. This was on the
              capture result and nowhere else, and that result is on screen
              only until the dispenser presses New script. After that the one
              page that holds the claim's own evidence - the funder's calls are
              printed below - had no way to take the claim back.

              Named by its number, not "Reverse claim", because "It came back"
              sits beside it and the two acts are different: that one returns
              medicine and leaves the claim standing. */}
          {/* THE CLAIM FORM, WHERE THE FUNDER LEFT SOMETHING.
              This page is where a shortfall is read weeks later - a funder
              query, a patient who wants the form for their own fund - and the
              only way to print one was from the dispensary screen in the
              minute after the medicine went out. Drawn off the shortfall
              rather than off the claim, because a claim that covered the
              whole bill needs no form filling in. */}
          {d.prescription && !!d.claim?.shortfall && (
            <>
              <ClaimFormButton rxId={d.prescription.id} className="btn secondary"
                               label="Claim form"
                               said={d.prescription.number || "this script"} />
              {/* AND AS A FILE, for the day the printer is the broken thing.
                  See claimFormFile: this one is always the drawn A4 form. */}
              <ClaimFormDownload rxId={d.prescription.id}
                                 said={d.prescription.number || "this script"} />
            </>
          )}
          {d.claim && (
            <BusyButton
              className={`btn ${d.claim.reversal.may ? "danger" : "secondary"}`}
              busyLabel="Reversing…"
              title={d.claim.reversal.may
                ? "Take this claim back off the funder and put the script "
                  + "back on the console"
                : d.claim.reversal.why_not}
              onClick={reverseClaim}>
              <ArrowUUpLeft size={14} weight="bold" />{" "}
              Reverse {d.claim.number || "the claim"}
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
                      && void label.print(d.prescription.id,
                                          d.sale?.id ?? null, d.id)}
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
        ...(d?.reversed_at ? [{
          label: "Came back",
          value: `${d.returned_quantity ?? 0} of ${d.quantity}`,
          hint: d.reversal_restocked === false
            ? "returned, not put back on the shelf"
            : `back in stock ${fmtDate(d.reversed_at)}`,
          tone: "warn" as const,
        }] : []),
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
      {/* THE REFUSAL, WHERE IT CAN BE READ TWICE AND PHOTOGRAPHED. First on
          the page because it is about what has just been attempted, and it
          stays until the page is left. */}
      {refusal && (
        <div className="alert error" role="alert">
          <b>This claim was not reversed</b>{": "}{refusal}
        </div>
      )}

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
                          ? <EntityLink kind="prescriber" id={d.prescription.doctor_id}><Person kind="prescriber" name={d.prescription.doctor} /></EntityLink>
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
            {/* THE CLAIM, AND WHY IT CANNOT BE TAKEN BACK WHERE IT CANNOT.
                A page that simply draws no Reverse claim button leaves
                somebody hunting for one. Where the act would refuse, the
                server's own sentence stands here instead - settled, paid at
                the till, already reversed, or never sent. */}
            {d?.claim && (
              <>
                <dt>Claim</dt>
                <dd>
                  <EntityLink kind="claim" id={d.claim.id}>
                    {d.claim.number || `#${d.claim.id}`}
                  </EntityLink>{" "}
                  <span className={`badge ${
                    d.claim.status === "approved" ? "ok"
                      : d.claim.status === "rejected" ? "bad"
                        : d.claim.status === "reversed" ? "bad" : "warn"}`}>
                    {d.claim.status}
                  </span>
                  {d.claim.reversed_at && d.claim.reversal_reason && (
                    <div className="muted small">
                      Reversed {fmtDateTime(d.claim.reversed_at)}:{" "}
                      {d.claim.reversal_reason}
                    </div>
                  )}
                  {!d.claim.reversal.may && !d.claim.reversed_at && (
                    <div className="muted small">{d.claim.reversal.why_not}</div>
                  )}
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
                ) : d.reversed_at ? (
                  // NOT "still on the shelf", which is the sentence this used
                  // to print for a bag that had been supplied to a ward and
                  // sent back. Two different absences, said differently.
                  <span className="muted">
                    Supplied, then returned
                    {d.reversed_by && ` · taken back by ${d.reversed_by}`}
                    {d.reversal_reason && (
                      <div className="muted small">{d.reversal_reason}</div>
                    )}
                  </span>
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
                    <td><EntityLink kind="dispensing" id={s.id}>{s.product}</EntityLink></td>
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
        <LabelSheet rxId={reprint.rxId} saleId={reprint.saleId}
                    dispensingId={reprint.dispensingId}
                    onClose={() => setReprint(null)} />
      )}
    </RecordPage>
  );
}
