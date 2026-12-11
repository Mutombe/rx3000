/** What NH263 said about each claim, beside what the money says.
 *
 *  THE RECONCILIATION OTHER SYSTEMS DO BY UPLOADING A FILE.
 *
 *  A pharmacy's usual way to find out what NH263 thinks is to download their
 *  report, upload it beside a claims schedule, and match the two back together
 *  on a member number and a treatment date - because script and invoice
 *  numbers never agree across the two systems, so they have to be excluded
 *  from the match entirely. It works, and it is a week behind.
 *
 *  This pharmacy submits to NH263 live and keeps their answer on the claim:
 *  the transaction number, the status, the amount allowed, the words they
 *  used. So the same reconciliation is a READ rather than an upload, and it is
 *  stronger evidence - it is what NH263 told us about THIS claim, not a line
 *  in a report tied back to it by guesswork.
 *
 *  THE THREE-WAY QUESTION IS THE POINT, not the two-way one. "Claimed against
 *  paid" is already on the remittances screen. What that screen cannot tell
 *  you is WHOSE problem a gap is, and there are three different answers:
 *
 *    NH263 never answered     ours to send. Nothing will pick it up later.
 *    NH263 refused it         ours to query or to bill the patient.
 *    NH263 allowed it         THEIRS. A telephone call with their own
 *                             transaction number on our side of it.
 *
 *  The last of those is the most chaseable number in the product, so it is the
 *  headline and it is a filter, not a row somebody has to notice.
 */
import { useEffect, useState } from "react";
import Pagination from "../components/Pagination";
import { useSearchParams } from "react-router-dom";
import { Warning } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import { Figure, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { RECON_TABS } from "../reconTabs";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";

/** How far back to read. A claiming cycle is a month, so the default is six
 *  of them: long enough that a claim allowed in August and never paid is on
 *  the screen, short enough that the page is about this year. */
const WINDOWS: [string, string][] = [
  ["30", "the last 30 days"],
  ["90", "the last quarter"],
  ["180", "the last six months"],
  ["365", "the last year"],
];

interface Row {
  claim_id: number; claim_number: string; rx_date: string; scheme: string;
  member: string; currency: string;
  claimed: number; allowed: number | null; paid: number; outstanding: number;
  nh263: string; heard: boolean; transaction: string; remit: string;
  says: string;
}
interface Owed {
  claims: number; value: number;
  by_scheme: { scheme: string; claims: number; value: number }[];
}
interface Answer {
  since: string; rows: Row[];
  /** The house paging fields, plus the two that say whether the SUMMARY
   *  above the table is itself standing on a capped set. */
  total: number; page: number; pages: number; per_page: number;
  showing_from: number; showing_to: number; has_more: boolean;
  scanned: number; capped: boolean; cap: number;
  states: { state: string; claims: number }[];
  owed: Owed; nothing: string;
}

/** The tone a state is drawn in.
 *
 *  Only "allowed and not paid" is a fault, and it is only a fault once the
 *  money is missing - a claim NH263 allowed this morning is not a problem.
 *  A refusal is a decision, not a defect; a reversal is already explained.
 *  Colouring all four as warnings would make the screen shout at a month
 *  that went perfectly well.
 */
function toneOf(r: Row): string {
  if (r.nh263 === "allowed" || r.nh263 === "part allowed") {
    return r.outstanding > 0.01 ? "tone-danger" : "tone-ok";
  }
  if (r.nh263 === "never went to NH263") return "tone-warn";
  return "";
}

export default function ClaimNh263() {
  const [data, setData] = useState<Answer | null>(null);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(100);
  const toast = useToast();
  /* IN THE URL, so a filtered view is a link somebody can send to the person
     who has to make the telephone call. */
  const [params, setParams] = useSearchParams();
  const days = params.get("days") || "180";
  const state = params.get("state") || "";

  function set(key: string, value: string, fallback = "") {
    const next = new URLSearchParams(params);
    if (value && value !== fallback) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  }

  useEffect(() => {
    setLoading(true);
    api.get<Answer>(`/api/claim-recon/nh263?days=${days}`
                    + `&page=${page}&per_page=${perPage}`
                    + (state ? `&state=${encodeURIComponent(state)}` : ""))
      .then(setData)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [days, state, page, perPage]);

  /* BACK TO PAGE ONE WHEN THE QUESTION CHANGES, or narrowing to one state
     while standing on page four asks for page four of a shorter list and
     answers with nothing - which reads as "none of those". */
  useEffect(() => { setPage(1); }, [days, state]);

  const owed = data?.owed;

  return (
    <div className="page">
      <PageHead
        title="NH263"
        sub="What the switch said about each claim, against what arrived."
      />
      <SectionNav tabs={RECON_TABS} end="/reconciliation" />

      <div className="dt-filters">
        <span className="filter-dim">
          <Select
            value={days}
            onChange={(v) => set("days", v, "180")}
            ariaLabel="Period"
            options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))}
          />
        </span>
        <span className="filter-dim">
          <Select
            value={state}
            onChange={(v) => set("state", v)}
            ariaLabel="What NH263 said"
            options={[
              { value: "", label: "whatever NH263 said" },
              ...(data?.states ?? []).map((s) => ({
                value: s.state, label: `${s.state} (${s.claims})`,
              })),
            ]}
          />
        </span>
        <span className="muted dt-count">
          {/* SCOPED: the sentence is written here, the figure is fetched. */}
          <Figure ready={!!data} w="3ch">{data?.rows.length}</Figure>
          {" "}claims read, from {data?.since ?? "the start of the window"}
        </span>
      </div>

      {/* THE HEADLINE IS THE CHASEABLE NUMBER, not the number of claims.
          NH263 has committed in writing, through their own switch, and the
          money has not come: that is a different telephone call from "we
          think you owe us", and it is the only figure on this page somebody
          can act on this afternoon. */}
      <div className="wc-bands">
        <div className={`wl-stat${owed?.claims ? " wc-abandoned" : ""}`}>
          <b className={owed?.claims ? "tone-danger" : undefined}>
            <Figure ready={!!owed} w="9ch">
              {owed && money(owed.value)}
            </Figure>
          </b>
          <span>
            NH263 said they would pay this, and it has not arrived
            {" "}
            <InfoHint label="Why this is the number that matters">
              These claims carry NH263's own transaction number and their own
              answer that the claim would be paid. The money has not come.
              That makes it the funder's to explain rather than ours to
              resend, and the transaction number is on each row to quote.
            </InfoHint>
          </span>
        </div>
        <div className="wl-stat">
          <b><Figure ready={!!owed} w="3ch">{owed?.claims}</Figure></b>
          <span>Claims in that position</span>
        </div>
        <div className="wl-stat">
          <b>
            <Figure ready={!!data} w="3ch">
              {data?.states.find((s) => s.state === "never went to NH263")
                ?.claims ?? 0}
            </Figure>
          </b>
          <span>
            Never reached NH263, so ours to send
            {" "}
            <InfoHint label="Why a claim never reaches NH263">
              A claim with no transaction number was never answered by NH263 -
              it failed at the switch, or was never routed to a fund. Nothing
              picks these up later, which is why they are counted separately
              from claims NH263 has refused.
            </InfoHint>
          </span>
        </div>
        <div className="wl-stat">
          <b>
            <Figure ready={!!data} w="3ch">
              {data?.states.find((s) => s.state === "refused")?.claims ?? 0}
            </Figure>
          </b>
          <span>Refused, so the patient's or ours to query</span>
        </div>
      </div>

      {owed && owed.by_scheme.length > 0 && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            Worst first:{" "}
            {owed.by_scheme.slice(0, 3).map((s, i) => (
              <span key={s.scheme}>
                {i > 0 && "; "}
                <b>{s.scheme}</b> owes {money(s.value)} on {s.claims}{" "}
                {s.claims === 1 ? "claim" : "claims"}
              </span>
            ))}
            {owed.by_scheme.length > 3
              && `; and ${owed.by_scheme.length - 3} other schemes.`}
          </span>
        </p>
      )}

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Claim</Th>
              <Th>Scheme</Th>
              <Th>NH263 said</Th>
              <Th className="num">Claimed</Th>
              <Th className="num">They allowed</Th>
              <Th className="num">Arrived</Th>
              <Th className="num">Outstanding</Th>
            </tr>
          </thead>
          <tbody>
            {loading && !data && <GhostTableRows cols={7} rows={8} />}
            {data?.rows.map((r) => (
              <tr key={r.claim_id} title={r.says}>
                <td>
                  <b>{r.claim_number}</b>
                  <div className="muted sub">
                    {r.rx_date || "no date on the claim"}
                    {r.member ? ` · ${r.member}` : " · no membership recorded"}
                  </div>
                </td>
                <td>{r.scheme}</td>
                <td>
                  <span className={toneOf(r)}>{r.nh263}</span>
                  <div className="muted sub">
                    {/* NEVER A DASH. A claim with no transaction number has
                        not got a blank one, it has not got one, and the
                        difference is the whole subject of this column. */}
                    {r.transaction
                      ? `their reference ${r.transaction}`
                      : "no transaction number, so they never answered"}
                    {" · "}{r.remit}
                  </div>
                </td>
                <td className="num">{money(r.claimed)}</td>
                <td className="num">
                  {r.allowed === null
                    ? <span className="muted">they did not say</span>
                    : money(r.allowed)}
                </td>
                <td className="num">{money(r.paid)}</td>
                <td className={`num ${toneOf(r)}`}>
                  {r.outstanding > 0.01
                    ? money(r.outstanding)
                    : <span className="tone-ok">settled</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data && (
        <Pagination
          meta={data}
          noun="claim"
          onPage={setPage}
          onPerPage={(n) => { setPerPage(n); setPage(1); }}
        />
      )}

      {/* THE SUMMARY IS STANDING ON PART OF THE EVIDENCE, said out loud.
          Measured on the development database: 422 claims in range against
          a cap of 400, and the screen showed 400 of them with nothing to
          suggest there were more. "Did they pay us for everything" is the
          question this page exists to answer, and it was being answered
          confidently and wrongly. */}
      {data?.capped && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            {data.scanned.toLocaleString()} claims are in range and this
            reads the most recent {data.cap.toLocaleString()}. The figures
            above describe those {data.cap.toLocaleString()} — narrow the
            period or the funder to bring the whole set inside the limit.
          </span>
        </p>
      )}
      {data?.nothing && <p className="alert">{data.nothing}</p>}
    </div>
  );
}
