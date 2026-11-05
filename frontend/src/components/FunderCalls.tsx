/** The calls behind one dispensing: what a funder was asked, and what they said.
 *
 *  THE EVIDENCE WAS ON THE ADMIN TAB. Every call to a switch has always been
 *  written down with the request and the answer word for word, and the only
 *  screen that read them was the switch log, which an administrator opens.
 *  So "this one did not go through, what happened?" was asked on a dispensing
 *  and answered on somebody else's screen, if at all - and a funder query
 *  arriving months later is answered from this record, not from memory.
 *
 *  The bodies are fetched one at a time on the press rather than with the
 *  list. Eight thousand characters of JSON twice over, for every call on a
 *  page, is half a megabyte nobody reads.
 */
import { Fragment, useState } from "react";
import { api, errorText, fmtDateTime } from "../api";
import Th from "./Th";
import { useToast } from "./Toast";

export type FunderCall = {
  transaction_id: string;
  kind: string;
  status: string;
  error_code: string;
  http_status: number;
  at: string | null;
  duration_ms: number | null;
  said: string;
  /** "claim" where the claim number is in the request, which is exact.
   *  "member and time" where a fingerprint was matched on the membership
   *  number and the clock, which is the best there is and is not the same. */
  linked_by: string;
  /** Whether the switch was told this was a test. Optional for an older
   *  server; undefined is not drawn, because a screen that reads silence as
   *  "this was a rehearsal" is making a claim of its own. */
  filed_as_test?: boolean;
};

type Bodies = { transaction_id: string; request: unknown; response: unknown };

/** What a kind is called where somebody reads it rather than greps it. */
const KINDS: Record<string, string> = {
  claim: "Claim",
  eligibility: "Eligibility",
  authorisation: "Authorisation",
  reversal: "Reversal",
  // Their section 4 is two calls, not one, and naming both "Fingerprint"
  // would put two different acts under one word on the same list: enrolling
  // a member is done once in their life, verifying them happens on every
  // claim, and a pharmacist reading this list needs to know which they are
  // looking at.
  biometric: "Fingerprint check",
  enrolment: "Fingerprint enrolment",
  // Their section 7. Named for the act rather than for their acronym:
  // a pharmacist reading this list is looking for the prescription
  // that had to go up within the hour, not for "DDF".
  document: "Document filed",
};

/** The tone of a status, and the words for it.
 *
 *  NOT_SENT is the one this component exists for: the call never reached a
 *  wire, so there is no HTTP status and no answer from anybody. Reported as
 *  an error it reads as the funder's fault; reported as nothing at all, which
 *  is what happened before, it reads as no call having been wanted.
 */
function statusOf(call: FunderCall): { tone: string; label: string } {
  if (call.status === "NOT_SENT")
    return { tone: "warn", label: "Never sent" };
  if (call.status === "FAILED")
    return { tone: "danger", label: "Could not be reached" };
  if (call.status === "REJECTED")
    return { tone: "danger", label: "Refused" };
  if (call.status === "NOT_MATCHED")
    return { tone: "danger", label: "Not this member" };
  if (call.status === "MATCHED")
    return { tone: "ok", label: "Matched" };
  if (call.status === "PROCESSED")
    return { tone: "ok", label: "Processed" };
  return { tone: "", label: call.status || "Nothing recorded" };
}

export default function FunderCalls({ calls }: { calls: FunderCall[] }) {
  const toast = useToast();
  const [open, setOpen] = useState("");
  const [bodies, setBodies] = useState<Bodies | null>(null);

  function openCall(id: string) {
    if (open === id) { setOpen(""); setBodies(null); return; }
    setOpen(id);
    setBodies(null);
    api.get<Bodies>(`/api/gateway/transactions/${encodeURIComponent(id)}`)
      .then(setBodies)
      .catch((e) => {
        setOpen("");
        toast.error(errorText(e, "That call could not be read."));
      });
  }

  return (
    <div className="dt-scroll">
      <table className="dt">
        <thead>
          <tr>
            <Th>When</Th><Th>What was asked</Th><Th>Answer</Th>
            <Th className="num">Took</Th><th className="actions" />
          </tr>
        </thead>
        <tbody>
          {calls.map((c) => {
            const state = statusOf(c);
            return (
              <Fragment key={c.transaction_id}>
                <tr>
                  <td>{c.at ? fmtDateTime(c.at) : "not recorded"}</td>
                  <td>
                    <strong>{KINDS[c.kind] || c.kind || "A call"}</strong>
                    {/* HOW THIS CALL WAS TIED TO THIS DISPENSING, said out
                        loud. A fingerprint carries no claim number - it is
                        asked before a claim exists - so it is matched on the
                        membership number and the clock, and somebody reading
                        this must know that before they rely on it. */}
                    {c.linked_by === "claim" ? null : (
                      <span className="muted small"> · matched by membership
                        number and time, not by claim number</span>
                    )}
                  </td>
                  <td>
                    <span className={`badge ${state.tone}`}>{state.label}</span>
                    {c.error_code && (
                      <span className="muted small"> {c.error_code}</span>
                    )}
                    {c.filed_as_test === true && (
                      <div><span className="badge warn">Sent as a test</span></div>
                    )}
                    {c.said && <div className="small">{c.said}</div>}
                    {!c.said && !c.error_code && (
                      <div className="muted small">
                        Nothing was recorded against it.
                      </div>
                    )}
                    {c.http_status === 0 && (
                      <div className="muted small">
                        No HTTP status, because no request was made.
                      </div>
                    )}
                  </td>
                  <td className="num">
                    {c.duration_ms != null ? `${c.duration_ms} ms` : "none"}
                  </td>
                  <td className="actions">
                    <button type="button" className="btn ghost small"
                            onClick={() => openCall(c.transaction_id)}>
                      {open === c.transaction_id ? "Hide it" : "What was said"}
                    </button>
                  </td>
                </tr>
                {open === c.transaction_id && (
                  <tr className="txn-said">
                    <td colSpan={5}>
                      {!bodies ? <div className="muted">Reading the call…</div> : (
                        <div className="txn-bodies">
                          <div>
                            <h4>Sent</h4>
                            <pre>{JSON.stringify(bodies.request, null, 2)}</pre>
                          </div>
                          <div>
                            <h4>Came back</h4>
                            <pre>{JSON.stringify(bodies.response, null, 2)}</pre>
                          </div>
                        </div>
                      )}
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
