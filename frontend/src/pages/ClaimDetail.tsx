/** One claim: what was billed to the scheme, what came back, and what is left.
 *
 *  The claiming screens listed hundreds of claims and none of them opened. The
 *  question a clerk asks about a short payment — what did we ask for, what did
 *  they allow, and who owes the difference — had to be reassembled from three
 *  columns and a memory of the scheme's rules.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowUUpLeft, Paperclip } from "@phosphor-icons/react";
import { api, errorText, fmtDateTime, money } from "../api";
import BusyButton from "../components/BusyButton";
import { useAsk } from "../components/Confirm";
import { useToast } from "../components/Toast";
/* THE PAPER THE CLAIM WAS BUILT FROM. This page is where somebody lands when
   a funder writes about a claim by number, and it was the one place with
   nothing to say about the prescription behind it — the question the letter
   is usually asking. See components/ClaimPaper. */
import ClaimPaper, { PaperDocument, UPLOAD_WORDS }
  from "../components/ClaimPaper";
import { EntityLink } from "../components/Filters";
import { PaperFileRow } from "../components/PaperFile";
import RecordPage, { Panel } from "../components/RecordPage";

/** One thing that happened to a claim. */
interface Event {
  id: number;
  what: string;
  /** What it means, in a sentence, from the server — so two screens cannot
   *  invent two words for one event. */
  means: string;
  at: string;
  by: string;
  reference: string;
  amount: number;
  currency: string;
  said: string;
}

interface Trail {
  events: Event[];
  /** When it FIRST went to the funder, which `submitted_at` cannot say. */
  first_submitted: string | null;
  says: string;
}
import { Figure, GhostRows } from "../components/Skeleton";
import { useParams } from "react-router-dom";
import Person from "../components/Person";
import Th from "../components/Th";
import { badgeOf } from "../verdict";
import { REVERSAL_REASONS } from "../reversal";
import { useDoing } from "../components/Doing";
import { bagName } from "../components/TakeItBack";

interface Line {
  product_id: number | null; product: string; quantity: number; line_total: number;
}
interface Data {
  id: number; claim_number: string; status: string;
  patient: { id: number | null; name: string; phone: string };
  scheme: { id: number | null; name: string };
  sale_id: number | null; sale_number: string;
  gross: number; discount: number; levy: number; dispensing_fee: number;
  amount_claimed: number; amount_approved: number; settled_amount: number;
  patient_liable: number; shortfall: number;
  icd10_code: string; authorisation: string;
  response_message: string; deferred_reason: string;
  /** Their answer as points, refusals first, with their type on each. The
   *  joined `response_message` is still here for a claim captured before the
   *  messages were kept as rows. See `claim_capture.points_of`. */
  funder_points: { n: number; kind: string; code: string; said: string }[];
  funder_rehearsal: boolean;
  funder_reference: string;
  submitted_at: string | null; settled_at: string | null;
  submit_attempts: number; created_at: string;
  lines: Line[];
  /** Whether Reverse claim can go, and the sentence to show where it cannot.
   *
   *  Decided by the server, from the act itself, so this page cannot offer a
   *  reversal the POST would refuse — or withhold one it would have allowed.
   *  Optional for a server that predates it, in which case the button is
   *  simply absent and the page reads as it always did. */
  reversal?: { may: boolean; why_not: string };
}


/** The same words the captured-claims list uses. This alert led with the
 *  stored status verbatim, so the page said "rejected" in lower case above a
 *  "Rejected" badge, and "deferred" was the one status given a word. */
const STATUS_WORDS: Record<string, string> = {
  approved: "Accepted in full", partial: "Accepted in part",
  rejected: "Rejected", deferred: "Held here, not sent",
  submitted: "With the funder", reversed: "Reversed", settled: "Settled",
};

export default function ClaimDetail() {
  const { id } = useParams();
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState("");
  /** What has happened to this claim, in order. Fetched beside the claim
   *  rather than inside it: the claim is what the page is, and a trail that
   *  fails to load should cost the reader the trail, not the claim. */
  const [trail, setTrail] = useState<Trail | null>(null);
  /** Every document ever filed against this claim, the ones taken off again
   *  included: "it was attached and then removed on Tuesday" is the answer
   *  somebody is looking for, and leaving it out says there was never one. */
  const [paper, setPaper] = useState<PaperDocument[] | null>(null);
  const [attaching, setAttaching] = useState(false);
  const toast = useToast();
  const askFor = useAsk();
  const doing = useDoing();
  /** A refusal that stays on the page until something else happens.
   *
   *  A toast was not enough. Refusing a reversal is a result somebody has to
   *  EVIDENCE - the funder's conformance tests ask for a rejected claim to be
   *  refused and for the refusal to be shown - and a message that fades after
   *  four seconds cannot be photographed or read twice. */
  const [refusal, setRefusal] = useState("");

  const loadClaim = useCallback(() => {
    api.get<Data>(`/api/claims/${id}`)
      .then(setD)
      .catch((e) => setError(errorText(e, "That claim could not be opened.")));
    api.get<Trail>(`/api/claiming/claims/${id}/trail`)
      .then(setTrail)
      .catch(() => { /* the claim is the page; the trail sits beside it */ });
  }, [id]);

  /** TAKE THE CLAIM BACK OFF THE FUNDER, FROM THE PAGE THE CLAIM IS ON.
   *
   *  This existed only on the capture result in the dispensing console, which
   *  is on screen until the dispenser presses New script and gone for ever
   *  afterwards. A funder writes about a claim by number, somebody opens it
   *  here, and there was nothing on this page that could undo it.
   *
   *  Deliberately the same endpoint, the same question and the same words as
   *  the console's button. Two reversals written twice would be two reversals
   *  that drift. */
  async function reverse() {
    if (!d) return;
    setRefusal("");
    /* THE BUTTON IS OFFERED EVEN WHERE IT WILL REFUSE, AND THAT IS DELIBERATE.
       Drawing no button on a rejected claim is correct and useless: there is
       nothing to press, nothing to read and nothing to photograph, and "no
       button" is indistinguishable from "not built". So the attempt goes to
       the server, is refused there, and the server's own sentence stands on
       the page. The refusal is real - a 400 from the reversal endpoint - not
       a message this screen wrote about a button it had disabled. */
    const answer = await askFor({
      title: `Reverse this claim with ${d.scheme.name || "the scheme"}?`,
      body: "The claim is withdrawn, the stock goes back, and the script "
        + "returns to the dispensing console to correct and send again.",
      field: "Why it is being reversed",
      suggestions: REVERSAL_REASONS,
      placeholder: "Or type the reason",
      required: true,
      maxLength: 200,
      confirmLabel: "Reverse it",
      destructive: true,
    });
    if (!answer.ok) return;
    try {
      const said = await api.post<{ sale_number: string; said: string }>(
        `/api/claiming/capture/${d.id}/reverse`, { reason: answer.value });
      toast.ok(`${said.sale_number} reversed. ${said.said}`);
      // A work chip may still be offering to reverse this very sale, or to
      // walk to a till for a shortfall that no longer exists.
      doing.retire(bagName(d.sale_id));
      loadClaim();
    } catch (e) {
      const said = errorText(e, "That claim could not be reversed.");
      setRefusal(said);
      toast.error(said);
    }
  }

  const loadPaper = useCallback(() => {
    api.get<{ documents: PaperDocument[] }>(
      `/api/claiming/claims/${id}/documents`)
      .then((r) => setPaper(r.documents))
      .catch(() => setPaper([]));
  }, [id]);

  useEffect(() => {
    setD(null);
    setTrail(null);
    setPaper(null);
    loadPaper();
    loadClaim();
  }, [id, loadPaper, loadClaim]);

  const here = (paper || []).filter((x) => !x.link?.removed_at);
  const gone = (paper || []).filter((x) => x.link?.removed_at);

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Claiming", to: "/claiming" },
              { label: d?.claim_number ?? "This claim" }]}
      eyebrow="Claim"
      title={d?.claim_number ?? ""}
      subtitle={d && <>{d.scheme.name} · <EntityLink kind="patient" id={d.patient.id}><Person name={d.patient.name} /></EntityLink></>}
      loading={!d && !error}
      error={error}
      /* OFFERED EITHER WAY, AND THE REASON IS CARRIED ON IT.
         A page that draws no button where a reversal would refuse leaves
         somebody hunting for one, and leaves them nothing to read or
         photograph when a funder's conformance test asks for the refusal. So
         the button stands on every claim: red where it will go, plain where
         it will not, with the server's sentence as its tooltip and as a
         standing alert once it has been pressed. */
      actions={d && (
        <BusyButton className={`btn ${d.reversal?.may ? "danger" : "secondary"}`}
                    busyLabel="Reversing…"
                    title={d.reversal && !d.reversal.may
                      ? d.reversal.why_not
                      : "Take this claim back off the funder and put the "
                        + "script back on the console"}
                    onClick={reverse}>
          <ArrowUUpLeft size={14} weight="bold" /> Reverse claim
        </BusyButton>
      )}
      facts={[
        /* Every claim is priced the same four ways, so the four words are the
           form and are drawn at once. Only the amounts beside them pulse. */
        { label: "Claimed",
          value: <Figure ready={!!d} w="9ch">{d && money(d.amount_claimed)}</Figure> },
        { label: "Allowed",
          value: <Figure ready={!!d} w="9ch">{d && money(d.amount_approved)}</Figure>,
          hint: d && d.shortfall > 0.005 ? `${money(d.shortfall)} short` : undefined },
        { label: "Settled",
          value: <Figure ready={!!d} w="9ch">{d && money(d.settled_amount)}</Figure>,
          hint: <Figure ready={!!d} w="16ch">
            {d && (d.settled_at ? fmtDateTime(d.settled_at) : "Not yet paid")}
          </Figure> },
        { label: "Patient owes",
          value: <Figure ready={!!d} w="9ch">{d && money(d.patient_liable)}</Figure>,
          hint: "levy and any shortfall" },
      ]}
    >
      {/* THE REFUSAL, WHERE SOMEBODY CAN READ IT TWICE.
          First on the page, above the funder's own words, because it is about
          something that has just been attempted rather than about the claim's
          history. It stays until the page is left: this is the evidence a
          conformance test asks for, and a toast that fades in four seconds
          cannot be photographed. */}
      {refusal && (
        <div className="alert error" role="alert">
          <b>This claim was not reversed</b>{": "}{refusal}
        </div>
      )}

      {/* The gate that stood here withheld all three card headings, the
          fourteen labels under the first two and the head of the lines table
          until the claim came back. Every claim is priced the same way and
          carries the same fields; those words are the form, not the answer.
          Only the amounts and the names beside them pulse. */}

      {/* The scheme's own words, first. A clerk chasing a rejection needs
          the reason before any of the arithmetic. */}
      {/* NUMBERED, AND COLOURED BY WHOSE DECISION EACH ONE WAS. A funder
          answers with several messages at once and they were printed as one
          paragraph: a warning about the prescriber ending "the claim went
          on", then two stamps naming the estate that answered, then the
          refusal that actually stopped it, then a correlation id. Their type
          is on every message and the server sorts and splits them, so the
          refusal leads, each point can be quoted on the telephone by number,
          and the stamp and the id are no longer read as reasons. */}
      {d && (d.funder_points.length > 0 || d.response_message
             || d.deferred_reason) && (
        <div className={`alert ${d.status === "rejected" ? "error" : "warn"}`}>
          <b>{STATUS_WORDS[d.status] ?? d.status}</b>
          {d.funder_points.length === 0 ? (
            <>{": "}{d.deferred_reason || d.response_message}</>
          ) : d.funder_points.length === 1 ? (
            <>{": "}{d.funder_points[0].said}</>
          ) : (
            <ol className="claim-points">
              {d.funder_points.map((p) => (
                <li key={`${p.code}-${p.n}`} className={`cap-msg is-${p.kind}`}>
                  {p.code && <span className="cap-msg-code">{p.code}</span>}
                  <span>{p.said}</span>
                </li>
              ))}
            </ol>
          )}
          {/* Facts about the call, not reasons the claim failed, so they sit
              under the points rather than among them. */}
          {(d.funder_rehearsal || d.funder_reference) && (
            <p className="muted small claim-points-foot">
              {d.funder_rehearsal
                && "They answered from their rehearsal service, which pays nobody. "}
              {d.funder_reference
                && `Their reference for this answer is ${d.funder_reference}.`}
            </p>
          )}
        </div>
      )}

      <div className="grid cols-2">
        <Panel title="How it was priced">
          <dl className="kv">
            <dt>Gross</dt>
            <dd className="num"><Figure ready={!!d} w="9ch">{d && money(d.gross)}</Figure></dd>
            <dt>Scheme discount</dt>
            <dd className="num"><Figure ready={!!d} w="9ch">{d && money(d.discount)}</Figure></dd>
            <dt>Levy</dt>
            <dd className="num"><Figure ready={!!d} w="9ch">{d && money(d.levy)}</Figure></dd>
            <dt>Dispensing fee</dt>
            <dd className="num">
              <Figure ready={!!d} w="9ch">{d && money(d.dispensing_fee)}</Figure>
            </dd>
            <dt>Claimed</dt>
            <dd className="num">
              <b><Figure ready={!!d} w="9ch">{d && money(d.amount_claimed)}</Figure></b>
            </dd>
            <dt>Allowed</dt>
            <dd className="num">
              <Figure ready={!!d} w="9ch">{d && money(d.amount_approved)}</Figure>
            </dd>
            <dt>Shortfall</dt>
            <dd className="num">
              <Figure ready={!!d} w="9ch">
                {d && (d.shortfall > 0.005
                  ? money(d.shortfall)
                  : <span className="muted">None</span>)}
              </Figure>
            </dd>
          </dl>
        </Panel>

        <Panel title="The claim">
          <dl className="kv">
            <dt>Status</dt>
            <dd>
              <Figure ready={!!d} w="8ch">
                {d && <span className={`badge ${badgeOf(d.status)}`}>{d.status}</span>}
              </Figure>
            </dd>
            <dt>Patient</dt>
            <dd>
              <Figure ready={!!d} w="18ch">
                {d && (
                  <>
                    <EntityLink kind="patient" id={d.patient.id}>
                      <Person name={d.patient.name}
                              meta={d.patient.phone || undefined} />
                    </EntityLink>
                  </>
                )}
              </Figure>
            </dd>
            <dt>Scheme</dt>
            <dd><Figure ready={!!d} w="18ch">{d?.scheme.name}</Figure></dd>
            <dt>Sale</dt>
            <dd className="mono">
              <Figure ready={!!d} w="12ch">
                {d && (
                  <EntityLink kind="sale" id={d.sale_id}>{d.sale_number || "none"}</EntityLink>
                )}
              </Figure>
            </dd>
            <dt>Diagnosis</dt>
            <dd className="mono">
              <Figure ready={!!d} w="8ch">{d && (d.icd10_code || "none")}</Figure>
            </dd>
            <dt>Authorisation</dt>
            <dd className="mono">
              <Figure ready={!!d} w="12ch">{d && (d.authorisation || "none")}</Figure>
            </dd>
            <dt>Submitted</dt>
            <dd>
              <Figure ready={!!d} w="16ch">
                {d && (
                  <>
                    {d.submitted_at ? fmtDateTime(d.submitted_at)
                      : <span className="muted">Not sent</span>}
                    {d.submit_attempts > 1 && (
                      <div className="muted small">{d.submit_attempts} attempts</div>
                    )}
                  </>
                )}
              </Figure>
            </dd>
          </dl>
        </Panel>
      </div>

      <Panel title="What was dispensed" count={d?.lines.length}
             /* Only once the claim is in hand. Until then nothing is known
                about what was dispensed, which is not the same as nothing
                having been dispensed. */
             empty={d ? "No sale lines are attached to this claim." : undefined}>
        <table className="dt">
          <thead>
            <tr><Th>Medicine</Th><Th className="num">Qty</Th><Th className="num">Value</Th></tr>
          </thead>
          {!d ? (
            <GhostRows cols={3} rows={3} widths={["75%", "30%", "50%"]} />
          ) : (
            <tbody>
              {d.lines.map((l, i) => (
                <tr key={i}>
                  <td>
                    <EntityLink kind="product" id={l.product_id}>
                      {l.product || "none"}
                    </EntityLink>
                  </td>
                  <td className="num">{l.quantity}</td>
                  <td className="num">{money(l.line_total)}</td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </Panel>

      {/* THE PAPER BEHIND IT, between the medicines and the trail.
          A funder holding a claim back writes to ask for the doctor's own
          writing, and it is this page the claim number is looked up on. The
          answer used to be on a screen somebody had to know existed; here it
          is on the claim, with the way to put it right beside it. */}
      <Panel title="The paper behind this claim"
             count={paper ? here.length : undefined}
             aside={
               <button className="btn small"
                       onClick={() => setAttaching(true)}>
                 <Paperclip size={13} weight="bold" /> Attach a prescription
               </button>
             }>
        {paper === null && <p className="muted">Reading…</p>}
        {paper !== null && here.length === 0 && (
          <div className="empty">
            <p data-said>
              Nothing is filed against this claim. A funder querying it would
              be told the prescription is in a box in the storeroom.
            </p>
          </div>
        )}
        {here.length > 0 && (
          <table className="dt">
            <thead>
              <tr>
                <Th>Document</Th><Th>What it is</Th>
                <Th>Filed</Th><Th>Where it got to</Th>
              </tr>
            </thead>
            <tbody>
              {here.map((x) => (
                <tr key={x.id}>
                  <td>
                    <PaperFileRow file={x} />
                    {x.note && <div className="muted small">{x.note}</div>}
                  </td>
                  <td>{x.kind_said || "What it is was not recorded"}</td>
                  <td>
                    {fmtDateTime(x.link?.at || x.at)}
                    <div className="muted small">
                      {x.link?.by || x.by || "Who filed it was not recorded"}
                    </div>
                  </td>
                  <td>
                    {x.link?.upload_state === "uploaded" ? (
                      <span className="ok">The funder has it</span>
                    ) : x.link?.upload_state ? (
                      <span className="warn">
                        {UPLOAD_WORDS[x.link.upload_state]
                          || x.link.upload_state}
                      </span>
                    ) : (
                      <span>Filed here only</span>
                    )}
                    <div className="muted small">
                      {x.link?.upload_said
                        || "This claim went to no switch that takes documents"}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {gone.length > 0 && (
          <p className="muted small">
            {gone.length === 1
              ? "One document was attached to this claim and taken off again"
              : `${gone.length} documents were attached to this claim and taken off again`}
            {": "}
            {gone.map((x) => `${x.file_name} on ${fmtDateTime(
              x.link?.removed_at || "")}${x.link?.removed_by
                ? ` by ${x.link.removed_by}` : ""}`).join("; ")}.
          </p>
        )}
      </Panel>

      {attaching && d && (
        <ClaimPaper
          claim={{ claimId: d.id, claimNumber: d.claim_number,
                   patient: d.patient.name, scheme: d.scheme.name,
                   at: d.submitted_at || "" }}
          onClose={() => setAttaching(false)}
          onChanged={loadPaper} />
      )}

      {/* WHAT HAPPENED TO IT, IN ORDER.
          The dates on the claim itself hold the LAST of each kind, which is
          where they fail: a claim corrected and resent reads as sent on the
          day it was corrected — the date that loses a deadline argument the
          pharmacy should win. This is the record underneath that can still
          say when it first went. */}
      <Panel title="What has happened to it" count={trail?.events.length}
             empty="Nothing has been recorded against this claim yet."
             aside={trail?.first_submitted && (
               <span className="muted">
                 First sent{" "}
                 {new Date(trail.first_submitted).toLocaleDateString("en-ZW",
                   { day: "numeric", month: "short", year: "numeric" })}
               </span>
             )}>
        {trail && trail.events.length > 0 && (
          <table className="dt">
            <thead>
              <tr>
                <Th>When</Th>
                <Th>What</Th>
                <Th>Who says so</Th>
                <Th>Reference</Th>
                <Th className="num">Amount</Th>
              </tr>
            </thead>
            <tbody>
              {trail.events.map((ev) => (
                <tr key={ev.id}>
                  <td className="nowrap">
                    {new Date(ev.at).toLocaleDateString("en-ZW",
                      { day: "numeric", month: "short", year: "numeric" })}
                  </td>
                  <td>
                    <b>{ev.means}</b>
                    {ev.said && ev.said !== ev.means && (
                      <div className="muted small">
                        <span className="clip-2">{ev.said}</span>
                      </div>
                    )}
                  </td>
                  <td>{ev.by}</td>
                  <td className="mono">
                    {ev.reference || <span className="muted">none given</span>}
                  </td>
                  <td className="num">
                    {ev.amount
                      ? `${ev.currency || ""} ${ev.amount.toFixed(2)}`.trim()
                      : <span className="muted">no money moved</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </RecordPage>
  );
}
