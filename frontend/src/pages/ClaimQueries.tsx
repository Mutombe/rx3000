/** The scripts a scheme has not paid for, and the record of having asked.
 *
 *  This is the list a pharmacy emails a funder with "please explain these",
 *  and CareXpress already sends it — their own file is called UNPAID SCRIPTS
 *  and carries the same columns as the reconciliation, which is the point: the
 *  scheme is being asked about the same rows the reconciliation reports, so
 *  the two cannot disagree in a meeting.
 *
 *  WHAT THE RECORD OF ASKING IS FOR
 *
 *  A claim nobody has chased and a claim chased three times and still unpaid
 *  are different problems with different next steps — the first needs an
 *  email, the second needs somebody senior on the telephone. A list that
 *  cannot tell them apart sends the same hundred scripts every month and
 *  nobody notices that thirty of them have been sent eleven times.
 *
 *  So marking a list as asked is NOT a status change on the claim. A queried
 *  claim is still outstanding and still belongs on every list it was on. It
 *  only records that somebody asked, and when.
 */
import { useCallback, useEffect, useState } from "react";
import { CheckCircle, DownloadSimple, PaperPlaneTilt, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDate } from "../api";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import Pager, { windowOf } from "../components/Pager";
import { TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
import { useToast } from "../components/Toast";

interface Line {
  claim_id: number;
  script: string;
  date: string | null;
  patient_id: number;
  surname: string;
  initials: string;
  member: string;
  claimed: number;
  outstanding: number;
  queried_at: string | null;
  query_reference: string;
}

interface SchemeGroup {
  scheme_id: number;
  scheme: string;
  currency: string;
  scripts: number;
  outstanding: number;
  never_asked: number;
  lines: Line[];
}

function inCurrency(code: string, n: number): string {
  const amount = n.toLocaleString("en-ZW", { minimumFractionDigits: 2,
                                             maximumFractionDigits: 2 });
  return code === "USD" ? `US$${amount}` : `${code} ${amount}`;
}

export default function ClaimQueries() {
  const toast = useToast();
  const [data, setData] = useState<{ schemes: SchemeGroup[] } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  /** Which page of the open scheme's scripts. Reset when another is opened,
   *  because page nine of CIMAS means nothing in PSMAS. */
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    api.get<{ schemes: SchemeGroup[] }>("/api/claiming/query-list")
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The unpaid scripts could not be read."));
      });
  }, [toast]);
  useEffect(load, [load]);

  async function download(group: SchemeGroup) {
    try {
      const file = await api.blob(
        `/api/claiming/query-list/sheet?scheme_id=${group.scheme_id}`);
      const url = URL.createObjectURL(file.body);
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename
        || `${group.scheme.toLowerCase().replace(/\W+/g, "-")}-unpaid.xlsx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (e) {
      toast.error(errorText(e, "The list could not be built."));
    }
  }

  async function markAsked(group: SchemeGroup) {
    try {
      const r = await api.post<{ queried: number }>(
        "/api/claiming/query-list/mark",
        { claim_ids: group.lines.map((l) => l.claim_id),
          reference: `${group.scheme} ${new Date().toISOString().slice(0, 10)}` });
      toast.ok(`${r.queried} script${r.queried === 1 ? "" : "s"} recorded as asked.`);
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be recorded."));
    }
  }

  return (
    <>
      <PageHead
        title="Unpaid scripts"
        sub="What each scheme has not paid for, ready to send back and ask about"
        count={data ? data.schemes.length : undefined} />

      {failed && (
        <div className="alert error">
          The unpaid scripts could not be read.{" "}
          <button className="linkish" onClick={load}>Try again</button>.
        </div>
      )}

      {/* One card per scheme is the shape of the answer, so that is what
          waits — not a bare spinner and not the whole page. The headings are
          the ones the real rows will carry. */}
      {data === null && !failed && (
        <div className="card">
          <TableSkeleton cols={4} rows={5}
            headers={["Scheme", "Scripts", "Outstanding", ""]} />
        </div>
      )}

      {data && data.schemes.length === 0 && (
        <div className="card cc-clear">
          <CheckCircle size={20} weight="fill" />
          <div>
            <b>Every scheme has paid.</b>
            <div className="muted">Nothing is outstanding in this window.</div>
          </div>
        </div>
      )}

      {data?.schemes.map((group) => (
        <section key={group.scheme_id} className="card cq-scheme">
          <div className="cm-head">
            <div className="cm-said">
              <b className="cm-amount">
                {inCurrency(group.currency, group.outstanding)}
              </b>
              <span>{group.scheme}</span>
              <span className="muted">
                {group.scripts} script{group.scripts === 1 ? "" : "s"}
              </span>
              {/* NEVER ASKED is the number that decides what to do next, so it
                  is the one that gets a colour. Thirty scripts nobody has
                  mentioned to a funder is an email; thirty asked about three
                  times is a different conversation entirely. */}
              {group.never_asked > 0 && (
                <span className="badge warn">
                  <Warning size={11} weight="fill" /> {group.never_asked} never asked about
                </span>
              )}
            </div>
            <div className="cq-acts">
              <button className="btn secondary" onClick={() => download(group)}
                      aria-label={`Download ${group.scheme}'s unpaid scripts`}
                      title={`Download ${group.scheme}'s unpaid scripts`}>
                <DownloadSimple size={14} weight="bold" />
              </button>
              <BusyButton className="btn secondary" busyLabel="Recording…"
                          onClick={() => markAsked(group)}>
                <PaperPlaneTilt size={14} weight="bold" /> Asked
              </BusyButton>
              <button className="btn secondary"
                      onClick={() => {
                        setPage(1);
                        setOpen(open === group.scheme_id ? null : group.scheme_id);
                      }}>
                {open === group.scheme_id ? "Hide" : "Scripts"}
              </button>
            </div>
          </div>

          {open === group.scheme_id && (
            <table className="dt cq-table">
              <thead>
                <tr>
                  <Th>Script</Th><Th>Date</Th><Th>Patient</Th><Th>Member</Th>
                  <Th className="num">Claimed</Th><Th className="num">Unpaid</Th>
                  <Th>Last asked</Th>
                </tr>
              </thead>
              <tbody>
                {windowOf(group.lines, page, 50).rows.map((l) => (
                  <tr key={l.claim_id}>
                    <td className="mono">
                      <EntityLink kind="claim" id={l.claim_id}>{l.script}</EntityLink>
                    </td>
                    <td className="nowrap">{l.date ? fmtDate(l.date) : "no date"}</td>
                    <td>
                      <EntityLink kind="patient" id={l.patient_id}>
                        {l.surname} {l.initials}
                      </EntityLink>
                    </td>
                    <td className="mono">{l.member || <span className="muted">none</span>}</td>
                    <td className="num">{inCurrency(group.currency, l.claimed)}</td>
                    <td className="num"><b>{inCurrency(group.currency, l.outstanding)}</b></td>
                    <td>
                      {l.queried_at
                        ? <span className="muted">{fmtDate(l.queried_at)}</span>
                        : <span className="badge warn">never</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {open === group.scheme_id && group.lines.length > 50 && (() => {
            const w = windowOf(group.lines, page, 50);
            return (
              <Pager page={w.page} pageCount={w.pageCount} from={w.from}
                     to={w.to} total={w.total} perPage={50} noun="scripts"
                     onPage={setPage} />
            );
          })()}
        </section>
      ))}
    </>
  );
}
