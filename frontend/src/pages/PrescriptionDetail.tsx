/** One script: who wrote it, who it is for, and what is left on it.
 *
 *  Rx numbers appear on a dozen screens — the will-call shelf, the register,
 *  recalls, claims, to-follows, and not one of them opened. The script is the
 *  document a dispensary organises itself around, and it was the one record you
 *  could not look at.
 *
 *  WHAT CHANGED, AND WHAT HAS GONE OUT
 *
 *  Two things the page did not say and the record has always known.
 *
 *  `ScriptChange` has recorded every correction — per field, with the old
 *  value, the new value, a reason and a name — since the alter endpoint was
 *  written, and nothing read it back except a report nobody opens on the day it
 *  matters. "What did this used to say" is asked about one script at a time,
 *  usually with somebody on the telephone.
 *
 *  And what has actually left the shelf, which is the difference between a
 *  script and a supply. It also decides whether a line can still be corrected:
 *  not a matter of permission but of fact, because a dispensed line records
 *  something that physically happened and editing it would make the register
 *  disagree with the medicine.
 */
import { useCallback, useEffect, useState } from "react";
import { useScheduleCodes } from "../schedules";
import { ArrowsClockwise, PencilSimple, PencilSimpleLine, Pill, Printer, User, UsersThree } from "@phosphor-icons/react";
import { api, errorText, fmtDate, fmtDateTime, money , sentence} from "../api";
import { EntityLink } from "../components/Filters";
import AlterScript from "../components/AlterScript";
import RepeatValue from "../components/RepeatValue";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import { Link, useNavigate, useParams } from "react-router-dom";
import Person from "../components/Person";
import Th from "../components/Th";
import ClaimFormButton, { ClaimFormDownload }
  from "../components/ClaimFormButton";
import ScriptPaper, { paperOnTheScript } from "../components/ScriptPaper";
import { Paperclip } from "@phosphor-icons/react";

interface Item {
  id: number; product_id: number; dosage_instructions: string;
  quantity: number; repeats_allowed: number; repeats_used: number;
  repeat_interval_days: number; next_repeat_date: string | null;
  auto_refill: boolean; icd10_code: string; supply_days: number;
  no_claim: boolean; not_dispensed: boolean;
  product?: { id: number; name: string; strength?: string; schedule?: number;
              unit_price?: number } | null;
}
interface Data {
  id: number; rx_number: string | null; status: string;
  patient_id: number; doctor_id: number | null;
  date_prescribed: string; notes: string;
  items: Item[];
  patient?: { id: number; first_name: string; last_name: string; phone?: string } | null;
  doctor?: { id: number; name: string; practice_number?: string } | null;
}

interface Alteration {
  id: number; item_id: number | null; field: string;
  old_value: string; new_value: string; reason: string;
  changed_at: string; changed_by: string;
}
interface Dispensed {
  id: number; dispensed_at: string; quantity: number; product: string;
  is_repeat: boolean; dispensed_by: string; sale_id: number | null;
  /** The bill behind the handover, and whether it is still owed for.
   *  Optional for an older server, which sent only the id. */
  sale_number?: string;
  sale_status?: string;
  /** Supplied, and then sent back by whoever it went to. */
  returned_quantity?: number;
  reversed_at?: string | null;
  reversal_reason?: string;
}
interface Trail {
  script_id: string;
  alterations: Alteration[];
  /** What the scheme left the patient on this script. Zero where the funder
   *  covered it or where no claim was raised; the claim form's button is
   *  drawn off it, because a shortfall is the only reason to want one. */
  shortfall?: number;
  dispensings: Dispensed[];
  items: { id: number; alterable: boolean }[];
}

/** Field names as a dispenser would say them, not as the column is spelt. */
const FIELD_NAMES: Record<string, string> = {
  quantity: "Quantity",
  dosage_instructions: "Directions",
  icd10_code: "Diagnosis",
  supply_days: "Days of supply",
};

export default function PrescriptionDetail() {
  const sched = useScheduleCodes();
  const { id } = useParams();
  const navigate = useNavigate();
  const [d, setD] = useState<Data | null>(null);
  const [trail, setTrail] = useState<Trail | null>(null);
  const [trailUnknown, setTrailUnknown] = useState(false);
  const [error, setError] = useState("");
  const [altering, setAltering] = useState(false);
  /** Bumped by a correction, so the page it was made from reads it back.
   *
   *  Both panels below would otherwise still show the quantity that was just
   *  changed, and the alterations panel — the one thing on this screen whose
   *  job is to say what has been corrected — would not list the correction
   *  somebody has this second been told was made. */
  const [nonce, setNonce] = useState(0);
  /** The paper behind this script: the dialog, and how many pages are on it.
   *
   *  THIS PAGE HAD NO PAPER AT ALL. The doctor's writing was reachable only
   *  through a claim, so a script paid in cash - which is most of them - kept
   *  its page nowhere, even though the column pointing at the script has been
   *  there from the first day. The script is the document a dispensary
   *  organises itself around, and this is the page you are on when somebody
   *  telephones to ask what was written. */
  const [paperOpen, setPaperOpen] = useState(false);
  const [paperCount, setPaperCount] = useState<number | null>(null);

  const countThePaper = useCallback(() => {
    if (!id) return;
    paperOnTheScript(Number(id))
      .then(setPaperCount)
      /* NOT ZERO ON A FAILURE. "No paper on file" and "we could not look" are
         different answers, and drawing the first for the second tells
         somebody to photograph a page that is already here. */
      .catch(() => setPaperCount(null));
  }, [id]);

  useEffect(countThePaper, [countThePaper, nonce]);

  useEffect(() => {
    setD(null);
    api.get<Data>(`/api/prescriptions/${id}`)
      .then(setD)
      .catch((e) => setError(errorText(e, "That prescription could not be opened.")));
    // A second request rather than a heavier first one: the capture shape is
    // what the dispensing screen asks for on every keystroke of a script being
    // built, and hanging an alteration history off it would make that request
    // carry a trail nobody is looking at yet.
    setTrail(null);
    setTrailUnknown(false);
    api.get<Trail>(`/api/prescriptions/${id}/full`)
      .then(setTrail)
      // The trail is an addition to this page, not the page. Failing to load it
      // must not blank a script somebody opened to read.
      //
      // But it must not vanish either. The panel it fills is the only thing on
      // this screen that says what has left the shelf, and a script whose
      // supply history is simply absent is a script that gets dispensed twice.
      .catch(() => { setTrail(null); setTrailUnknown(true); });
  }, [id, nonce]);

  const patientName = d?.patient
    ? `${d.patient.first_name} ${d.patient.last_name}`.trim() : "";
  const repeatsLeft = d?.items.reduce(
    (n, i) => n + Math.max(0, (i.repeats_allowed || 0) - (i.repeats_used || 0)), 0) ?? 0;
  // What the script still has in it. The figure a shop would want on the day a
  // patient says they are moving away, and nothing anywhere produced it.
  const worthToCome = d?.items.reduce(
    (n, i) => n + (i.product?.unit_price ?? 0) * (i.quantity ?? 0)
      * Math.max(0, (i.repeats_allowed || 0) - (i.repeats_used || 0)), 0) ?? 0;

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Dispensary", to: "/dispense" },
              { label: d?.rx_number || "This script" }]}
      eyebrow="Prescription"
      // The number on the paper, whichever kind it is. An N-Repeat
      // carries a draft reference rather than an Rx number, and titling
      // that page "Unnumbered" told somebody holding one they had the
      // wrong script.
      title={<span className="script-id">
        {d?.rx_number || trail?.script_id || "Unnumbered"}</span>}
      /* The number is the whole reason anybody arrives here, and it is what
         they take away: into a search, into a message to the rooms, down a
         telephone to a funder querying it. */
      copy={{ value: d?.rx_number || trail?.script_id, what: "script number" }}
      subtitle={d && (
        <>
          <EntityLink kind="patient" id={d.patient_id}>{patientName || "Walk-in"}</EntityLink>
          {d.doctor && <> · <EntityLink kind="prescriber" id={d.doctor_id}><Person kind="prescriber" name={d.doctor.name} /></EntityLink></>}
        </>
      )}
      loading={!d && !error}
      error={error}
      // A script you could read and not act on. The one thing anybody opens a
      // script to do is dispense it, and the route was to go back to the
      // dispensary and find it again by patient.
      actions={d && (
        <div className="page-actions">
          {d.status !== "cancelled" && repeatsLeft >= 0 && (
            <button className="btn primary"
              onClick={() => navigate(`/dispense?rx=${d.id}`)}>
              {/* The conditional label is why the codemod left this one alone:
                  two sentences, two verbs, one mark each. */}
              {d.status === "draft"
                ? <><PencilSimple size={14} weight="bold" /> Finish capturing it</>
                : <><Pill size={14} weight="bold" /> Dispense it</>}
            </button>
          )}
          {/* THE TWO THINGS WRONG WITH A SCRIPT SOMEBODY IS LOOKING AT.
              It says the wrong thing, or it says the right thing about the
              wrong patient. Both were answered on the dispensary screen by a
              dialog that asked you to find the script again by number, from a
              page that is already open on it — which is the mistake that
              dialog's own notes record having made once.

              A draft is edited rather than altered, and the server says so, so
              nothing is offered here: "Finish capturing it" above is the way
              in to a draft. */}
          {d.status !== "draft" && (
            <button className="btn secondary" onClick={() => setAltering(true)}>
              <PencilSimpleLine size={14} /> Alter it
            </button>
          )}
          <button className="btn secondary"
            onClick={() => navigate(`/dispense?like=${d.id}`)}
            title="Copy these lines onto a new script and choose who it is for">
            <UsersThree size={14} /> Same script, another patient
          </button>
          {/* Labels are asked for again far more often than they are printed
              the first time: a bag re-bagged, a label that smudged. */}
          {d.status !== "draft" && (
            <button className="btn secondary"
              onClick={() => navigate(`/dispense?reprint=${d.id}`)}
              aria-label="Print these labels again"
              title="Print these labels again">
              <Printer size={14} weight="bold" />
            </button>
          )}
          {/* GOING SOMEWHERE IS NOT DOING SOMETHING. Three buttons of equal
              weight made a reader work out which one was the point; this is a
              link to a record, so it reads as one. */}
          {/* THE CLAIM FORM, WHERE THE FUNDER LEFT SOMETHING.
              This is the page somebody is on when they discover a shortfall
              weeks later - a query from the funder, a patient who wants the
              form for their own fund - and until now the only way to print
              one was from the dispensary screen in the minute after the
              medicine went out. Which sheet comes out is the pharmacy's
              setting; see ClaimFormButton. */}
          {!!trail?.shortfall && (
            <>
              <ClaimFormButton rxId={d.id} className="btn secondary"
                               label="Claim form"
                               said={trail.script_id || d.rx_number || "this script"} />
              {/* AND AS A FILE. See claimFormFile. */}
              <ClaimFormDownload rxId={d.id}
                                 said={trail.script_id || d.rx_number
                                       || "this script"} />
            </>
          )}
          {d.patient?.id && (
            <Link className="btn ghost" to={`/patients/${d.patient.id}`}>
              <User size={14} weight="bold" /> The patient
            </Link>
          )}
        </div>
      )}
      facts={[
        /* Five words that are true of every script ever written, so they stand
           before this one arrives and only the counts and the money pulse.
           Altered stays behind its own answer: most scripts have no alteration
           at all, and a label promising one would be a promise the page cannot
           keep. */
        { label: "Status",
          value: <Figure ready={!!d} w="10ch">{d?.status}</Figure> },
        { label: "Items",
          value: <Figure ready={!!d} w="3ch">{d?.items.length}</Figure> },
        { label: "Repeats left",
          value: <Figure ready={!!d} w="3ch">{d && repeatsLeft}</Figure>,
          hint: <Figure ready={!!d} w="14ch">
            {d && (repeatsLeft ? "across all items" : "None remaining")}
          </Figure> },
        // What is still in the script. The figure a shop wants on the day a
        // patient says they are moving away, and nothing produced it.
        { label: "Still to come",
          value: <Figure ready={!!d} w="9ch">{d && money(worthToCome)}</Figure>,
          hint: <Figure ready={!!d} w="20ch">
            {d && (repeatsLeft ? "if the patient keeps returning"
                               : "the script is used up")}
          </Figure> },
        { label: "Written",
          value: <Figure ready={!!d} w="11ch">{d && fmtDate(d.date_prescribed)}</Figure> },
        // Only when there is something to say. A zero here would be a fifth
        // figure competing with four that change a decision.
        ...(trail && trail.alterations.length ? [{
          label: "Altered", value: trail.alterations.length,
          tone: "warn", hint: "corrected since capture. See below",
        }] : []),
      ]}
    >
      {/* Four panel headings, seventeen column heads and four field labels, all
          of them written here and none of them fetched. A script is the
          document a dispensary organises itself around and this page used to
          arrive as a title over nothing, then as four tables at once. The
          frame stands from the first frame now, and every empty line waits
          for its own count: telling somebody that nothing has been dispensed
          on a script before the supply history has been read is how a script
          gets dispensed twice. */}
      <Panel title="Items on this script" count={d?.items.length}
             empty={d ? "Nothing was captured against this script." : undefined}>
        <table className="dt">
          <thead>
            <tr>
              <Th>Medicine</Th><Th>Directions</Th>
              <Th className="num">Qty</Th><Th className="num">Repeats</Th>
              {/* A script listing four repeats and no money cannot answer
                  what the script is worth if the patient keeps coming
                  back, which is the only commercial question anybody asks
                  of one. */}
              <Th className="num">Worth</Th>
              <Th>Next due</Th>
            </tr>
          </thead>
          {!d ? (
            <GhostRows cols={6} rows={3} secondLine={[0]}
                       widths={["80%", "70%", "30%", "45%", "45%", "50%"]} />
          ) : (
            <tbody>
              {d.items.map((i) => {
                  const left = Math.max(0, (i.repeats_allowed || 0) - (i.repeats_used || 0));
                  return (
                    <tr key={i.id}>
                      <td>
                        <EntityLink kind="product" id={i.product_id}>
                          {i.product
                            ? `${i.product.name} ${i.product.strength ?? ""}`.trim()
                            : `#${i.product_id}`}
                        </EntityLink>
                        {(i.product?.schedule ?? 0) >= 3 && (
                          <span className="badge sched">{sched(i.product?.schedule)}</span>
                        )}
                        {i.not_dispensed && (
                          <div className="muted small">not dispensed</div>
                        )}
                      </td>
                      <td>{i.dosage_instructions || "none"}</td>
                      <td className="num">{i.quantity}</td>
                      <td className="num">
                        {left} <span className="muted">of {i.repeats_allowed}</span>
                      </td>
                      <td className="num">
                        <RepeatValue
                          value={(i.product?.unit_price ?? 0) * (i.quantity ?? 0)}
                          remaining={(i.product?.unit_price ?? 0) * (i.quantity ?? 0) * left} />
                      </td>
                      <td>
                        {i.next_repeat_date ? fmtDate(i.next_repeat_date)
                          : <span className="muted">None</span>}
                        {i.auto_refill && <div className="muted small">auto refill</div>}
                      </td>
                    </tr>
                );
              })}
            </tbody>
          )}
        </table>
      </Panel>

      {/* What has actually left the shelf. A script and a supply are not
          the same thing, and this page said nothing about the difference. */}
      {trailUnknown ? (
        <Panel title="What has gone out">
          <p data-said className="muted pad">
            What has been dispensed against this script could not be read.
            Do not read this as a script nothing has gone out on. Reload
            the page before supplying it.
          </p>
        </Panel>
      ) : (
        <Panel title="What has gone out" count={trail?.dispensings.length}
               empty={trail ? "Nothing on this script has been dispensed yet." : undefined}>
          <table className="dt">
            <thead>
              <tr>
                <Th>When</Th><Th>Medicine</Th>
                <Th className="num">Qty</Th><Th>Dispensed by</Th><th></th>
              </tr>
            </thead>
            {!trail ? (
              <GhostRows cols={5} rows={3} widths={["70%", "80%", "30%", "55%", "40%"]} />
            ) : (
              <tbody>
                {trail.dispensings.map((x) => (
                    <tr key={x.id}>
                      <td>{fmtDateTime(x.dispensed_at)}</td>
                      <td>
                        <EntityLink kind="dispensing" id={x.id}>{x.product}</EntityLink>
                        {x.is_repeat && (
                          <span className="badge muted set-beside">
                            <ArrowsClockwise size={10} /> repeat
                          </span>
                        )}
                      </td>
                      <td className="num">
                        {x.quantity}
                        {/* WHAT WENT OUT IS NOT WHAT IS STILL OUT.
                            A ward that sent six of ten back leaves a row
                            reading ten, which is true of the handover and
                            wrong about the pharmacy. Both numbers, so the
                            quantity keeps meaning what it says. */}
                        {(x.returned_quantity ?? 0) > 0 && (
                          <div className="muted small">
                            {x.returned_quantity} back
                          </div>
                        )}
                      </td>
                      <td className="muted">
                        {x.dispensed_by
                          ? <span className="tone-person">{x.dispensed_by}</span>
                          : "Not recorded"}
                      </td>
                      <td>
                        {x.reversed_at && (
                          <div className="badge warn"
                               title={x.reversal_reason || undefined}>
                            Supplied, then returned
                          </div>
                        )}
                        {x.sale_id && (
                          <Link to={`/sales/${x.sale_id}`} className="muted small">
                            the sale
                          </Link>
                        )}
                        {/* THE SAME DOOR AS THE HISTORY LIST AND THE
                            DISPENSING ITSELF. Somebody standing on a script
                            with a patient in front of them should not have to
                            find the till's own waiting list to put a bottle of
                            water on the bill they are already looking at. */}
                        {x.sale_id
                          && ["pending", "held", "parked", "part_paid"]
                               .includes(x.sale_status || "") && (
                          <Link to={`/pos?add=${x.sale_id}`}
                                className="muted small set-beside"
                                title={`Add something else to ${x.sale_number || "this bill"} at the till`}>
                            add at the till
                          </Link>
                        )}
                      </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </Panel>
      )}

      {/* Newest first: somebody checking a script wants the last thing
          that happened to it and reads backwards from there.

          Nothing is offered at all when the trail could not be read, since an
          alterations panel that will never fill reads as a script nobody has
          ever corrected. */}
      {!trailUnknown && (
        <Panel title="Alterations" count={trail?.alterations.length}
               empty={trail ? "Nothing on this script has been changed since it was captured."
                            : undefined}>
          <table className="dt">
            <thead>
              <tr>
                <Th>When</Th><Th>Field</Th><Th>Change</Th>
                <Th>Reason</Th><Th>By</Th>
              </tr>
            </thead>
            {!trail ? (
              <GhostRows cols={5} rows={3} widths={["70%", "45%", "80%", "60%", "45%"]} />
            ) : (
              <tbody>
                {trail.alterations.map((a) => (
                    <tr key={a.id}>
                      <td>{fmtDateTime(a.changed_at)}</td>
                      <td>{FIELD_NAMES[a.field] ?? a.field}</td>
                      {/* THE CHANGE AS ONE THING, NOT TWO COLUMNS.
                          From and To sat apart and the reader compared them
                          across a gap, on a screen where the answer to "what
                          did it used to say" is the whole reason for looking.
                          Struck through and replaced, it reads as a sentence.
                          The old value in full: "Directions changed" is
                          exactly the note that is useless afterwards. */}
                      <td className="chg">
                        <del>{a.old_value || <em>blank</em>}</del>
                        <span className="chg-to" aria-label="became">→</span>
                        <b>{a.new_value || <em>blank</em>}</b>
                      </td>
                      <td>{a.reason || <span className="muted">None</span>}</td>
                    <td className="muted">{a.changed_by || "none"}</td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </Panel>
      )}

      <div className="grid cols-2">
        <Panel title="Who it is for">
          <dl className="kv">
            <dt>Patient</dt>
            <dd>
              <Figure ready={!!d} w="20ch">
                {d && (
                  <>
                    <EntityLink kind="patient" id={d.patient_id}>
                      {patientName || "Walk-in"}
                    </EntityLink>
                    {d.patient?.phone && <div className="muted small">{d.patient.phone}</div>}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Prescriber</dt>
            <dd>
              <Figure ready={!!d} w="20ch">
                {d && (
                  <>
                    <EntityLink kind="prescriber" id={d.doctor_id}>
                      {d.doctor?.name ?? "Not recorded"}
                    </EntityLink>
                    {d.doctor?.practice_number && (
                      <div className="muted small mono">{d.doctor.practice_number}</div>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Written</dt>
            <dd><Figure ready={!!d} w="11ch">{d && fmtDate(d.date_prescribed)}</Figure></dd>
            <dt>Status</dt>
            <dd>
              <Figure ready={!!d} w="10ch">
                {d && <span className="badge">{sentence(d.status)}</span>}
              </Figure>
            </dd>
          </dl>
        </Panel>

        {/* A script that has not arrived has not told us it was noteless. */}
        <Panel title="Notes"
               empty={d ? "Nothing was noted on this script." : undefined}>
          <Figure ready={!!d} w="36ch">
            {d && (d.notes
              ? <p className="prose">{d.notes}</p>
              : <div className="empty"><p>Nothing was noted on this script.</p></div>)}
          </Figure>
        </Panel>

      {/* THE PAPER, WHOEVER PAID. Last of the side panels because it is what
          you come back for rather than what you read first - but on the
          script's own page, which is the one place somebody looks when a
          funder, an inspector or a patient asks what the doctor wrote. */}
        <Panel title="The paper behind it"
               count={paperCount ?? undefined}>
          <p className="muted small">
            {paperCount === null
              ? "What is on file could not be read just now."
              : paperCount === 0
                ? "No page is on file against this script."
                : `${paperCount} page${paperCount === 1 ? "" : "s"} on file.`}
          </p>
          <button type="button" className="btn small ghost"
                  disabled={!d}
                  onClick={() => setPaperOpen(true)}>
            <Paperclip size={13} weight="bold" />{" "}
            {paperCount ? "Open the paper" : "Attach the prescription"}
          </button>
        </Panel>
      </div>

      {paperOpen && d && (
        <ScriptPaper
          script={{ prescriptionId: d.id,
                    rxNumber: d.rx_number || "",
                    patient: patientName }}
          onClose={() => setPaperOpen(false)}
          onChanged={countThePaper} />
      )}

      {/* Opened on this script, so there is nothing to find and nothing to get
          wrong. It names every line and says which of them have gone out and
          therefore cannot be touched. */}
      {altering && d && (
        <AlterScript rxId={d.id} onClose={() => setAltering(false)}
                     onAltered={() => setNonce((n) => n + 1)} />
      )}
    </RecordPage>
  );
}
