/** One pay office, and everything that goes through it.
 *
 *  WHAT A PAY OFFICE IS
 *
 *  A funder is who owes the money. A pay office is where the claim is SENT —
 *  the address, real or electronic, that a batch goes to. Several schemes
 *  share one: a group's main fund, its ZiG arm and its healthguard product may
 *  all be submitted to the same desk, and a batch is addressed to the office
 *  rather than to any one of them.
 *
 *  WHY IT NEEDED A PAGE
 *
 *  The claiming screen is organised by pay office — what is waiting for each,
 *  when each cut-off falls, which batches have gone — and the office was the
 *  only thing on that screen that opened nothing. A name in bold, eight times
 *  over, on the screen where the week's claiming is planned.
 */
import { useCallback, useEffect, useState } from "react";
import { Buildings } from "@phosphor-icons/react";
import { useParams } from "react-router-dom";

import { api, errorText, fmtDate } from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { Highlights } from "../components/record";
import Th from "../components/Th";
import { inCurrency } from "../money";

interface SchemeRow {
  scheme_id: number;
  scheme: string;
  scripts: number;
  claimed: number;
  paid: number;
  outstanding: number;
  currency: string;
  /** Claims not yet in a batch — the funder has not seen these at all. */
  unbatched: number;
}

interface Batch {
  id: number;
  batch_number: string;
  status: string;
  claim_count: number;
  period_from: string | null;
  period_to: string | null;
}

interface Office {
  id: number;
  code: string;
  name: string;
  active: boolean;
  submission: string;
  submission_says: string;
  contact: string;
  phone: string;
  email: string;
  schemes: { id: number; name: string; scheme_code: string }[];
  by_scheme: SchemeRow[];
  waiting: { currency: string; scripts: number; value: number }[];
  batches: Batch[];
  outstanding: number;
  says: string;
}

/** What a batch's standing earns on screen. */
const TONE: Record<string, string> = {
  sent: "ok", paid: "ok", draft: "warn", part_paid: "warn", rejected: "danger",
};

export default function PayOfficeDetail() {
  const { id } = useParams();
  const [data, setData] = useState<Office | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setData(null);
    setError("");
    api.get<Office>(`/api/claiming/pay-offices/${id}`)
      .then(setData)
      .catch((e) => setError(
        errorText(e, "That pay office could not be opened.")));
  }, [id]);
  useEffect(load, [load]);

  const main = data?.waiting[0];

  return (
    <RecordPage
      trail={[{ label: "Claims", to: "/claiming" },
              { label: data?.name ?? "Pay office" }]}
      eyebrow="Pay office"
      title={data?.name ?? "Loading"}
      subtitle={data && (data.code
        ? `Code ${data.code} · ${data.submission_says}`
        : data.submission_says)}
      error={error}
      loading={!data}
      meta={data ? [
        { label: "Who to speak to",
          value: data.contact || "Nobody is named for this office" },
        { label: "Phone", value: data.phone || "No number on file" },
        { label: "Email", value: data.email || "No address on file" },
        { label: "In use",
          value: data.active ? "Yes" : "Retired, and still on old batches" },
      ] : undefined}
    >
      <div className="card">
        <Highlights items={[
          { label: "Funders through it",
            value: <Figure ready={!!data} w="4ch">
              {data?.schemes.length}</Figure>,
            hint: "submitting to this office" },
          { label: "Waiting to be batched",
            tone: main?.scripts ? "warn" : undefined,
            value: <Figure ready={!!data} w="5ch">{data && (main
              ? main.scripts : 0)}</Figure>,
            // THE FUNDER HAS NOT SEEN THESE. A claim nobody has batched has
            // not been sent, and a funder cannot refuse what it never had.
            hint: main
              ? `${inCurrency(main.currency, main.value)}, not yet sent`
              : "nothing is waiting" },
          { label: "Still owed",
            tone: data?.outstanding ? "bad" : undefined,
            value: <Figure ready={!!data} w="10ch">
              {data && inCurrency(
                data.by_scheme[0]?.currency ?? "USD", data.outstanding)}
            </Figure>,
            hint: "across every funder here" },
        ]} />
      </div>

      {data && <p className="muted">{data.says}</p>}

      {!data && !error && (
        <div className="card">
          <TableSkeleton cols={6} rowHeight={40}
            headers={["Funder", "Scripts", "Claimed", "Paid", "Still owed",
                      "Not yet batched"]} />
        </div>
      )}

      {data && data.by_scheme.length > 0 && (
        <Panel title="The funders that submit through it"
               count={data.by_scheme.length}>
          <table className="dt">
            <thead>
              <tr>
                <Th>Funder</Th>
                <Th className="num">Scripts</Th>
                <Th className="num rule-before">Claimed</Th>
                <Th className="num">Paid</Th>
                <Th className="num">Still owed</Th>
                <Th className="num">Not yet batched</Th>
              </tr>
            </thead>
            <tbody>
              {data.by_scheme.map((s) => (
                <tr key={s.scheme_id}>
                  <td>
                    <EntityLink kind="scheme" id={s.scheme_id}>
                      {s.scheme}
                    </EntityLink>
                  </td>
                  <td className="num">{s.scripts.toLocaleString()}</td>
                  <td className="num rule-before">
                    {inCurrency(s.currency, s.claimed)}
                  </td>
                  <td className="num">{inCurrency(s.currency, s.paid)}</td>
                  <td className="num">
                    <b>{inCurrency(s.currency, s.outstanding)}</b>
                  </td>
                  <td className="num">
                    {s.unbatched
                      ? <span className="badge warn">{s.unbatched}</span>
                      : <span className="muted">none</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}

      {data && data.schemes.length === 0 && (
        <div className="card">
          <h2><Buildings size={16} weight="bold" /> Nothing is claimed here</h2>
          <p className="muted">
            No funder is set to submit through {data.name}, so nothing reaches
            it. A scheme is pointed at a pay office on the scheme's own page.
          </p>
        </div>
      )}

      <Panel title="Batches sent here" count={data?.batches.length}
             empty="No batch has gone to this office yet.">
        {data && data.batches.length > 0 && (
          <table className="dt">
            <thead>
              <tr>
                <Th>Batch</Th>
                <Th>Period</Th>
                <Th className="num">Claims</Th>
                <Th>Standing</Th>
              </tr>
            </thead>
            <tbody>
              {data.batches.map((b) => (
                <tr key={b.id}>
                  <td className="mono">
                    <EntityLink kind="claim_batch" id={b.id}>
                      {b.batch_number}
                    </EntityLink>
                  </td>
                  <td>
                    {/* NOT A DASH. A batch with no period is one raised
                        outside a claiming cycle, which is a real thing. */}
                    {b.period_from
                      ? `${fmtDate(b.period_from)}${
                          b.period_to ? ` to ${fmtDate(b.period_to)}` : ""}`
                      : <span className="muted">no period recorded</span>}
                  </td>
                  <td className="num">{b.claim_count.toLocaleString()}</td>
                  <td>
                    <span className={`badge ${TONE[b.status] || ""}`}>
                      {b.status || "not recorded"}
                    </span>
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
