/** What the funders will refuse, read before the batch goes.
 *
 *  A rejected claim costs twice. The money does not arrive, and somebody
 *  spends an afternoon finding out why, resubmitting, and waiting another
 *  cycle — by which time the scheme's window may have closed and the money is
 *  gone rather than late. The recovery screen is for money already at risk;
 *  this is for money that has not been put at risk yet.
 *
 *  THE PAGE IS ORDERED BY WHAT IT COSTS, not by claim number. A hundred claims
 *  with a warning each matter less than the four that will certainly be
 *  refused, and the four are what somebody has twenty minutes for.
 *
 *  IT REPORTS AND NEVER REFUSES. Every rule behind this can be wrong about a
 *  particular claim: a scheme changes its mind, a member number arrives by
 *  telephone, an authorisation is granted verbally and typed in afterwards. A
 *  checker that blocks is one people learn to route around, and the route
 *  around it is worse than the rejection it was trying to prevent. So there is
 *  no button here that stops anything — there is a list, and the person who
 *  knows the scheme decides.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, CheckCircle, Warning, XCircle } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import { Highlights } from "../components/record";
import Pager, { windowOf } from "../components/Pager";
import { CardListSkeleton, Figure, useFillRows }
  from "../components/Skeleton";
import { useToast } from "../components/Toast";

interface Finding {
  rule: string;
  severity: "stop" | "warn";
  said: string;
  fix: string;
}

interface Checked {
  claim_id: number;
  claim_number: string;
  amount: number;
  stops: Finding[];
  warnings: Finding[];
}

interface Report {
  checked: number;
  clear: number;
  with_stops: number;
  with_warnings: number;
  at_risk: number;
  claims: Checked[];
}

export default function ClaimCheck() {
  const toast = useToast();
  const [data, setData] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);
  /** Which page of the claims being checked.
   *
   *  There was none, and this screen puts one card per claim down one scroll:
   *  forty seven of them measured 7,476px, so the page grew six thousand
   *  pixels the moment the answer landed however tall the placeholder was.
   *  A placeholder cannot cover a list with no end; a page can. */
  const [page, setPage] = useState(1);
  const perPage = 25;
  /** One `.cc-claim` with two findings measures 118px, and the page holds
   *  twenty five of them — so the placeholder is exactly as long as the
   *  answer and the page does not move when it lands. */
  const waiting = useFillRows(118, 250, perPage);

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    api.get<Report>("/api/claiming/check")
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The claims could not be checked."));
      });
  }, [toast]);
  useEffect(load, [load]);

  // Worst first: what will certainly be refused, then what has been refused
  // before, and within each the most money.
  const ordered = [...(data?.claims ?? [])].sort((a, b) => {
    if (!!b.stops.length !== !!a.stops.length) return b.stops.length ? 1 : -1;
    return b.amount - a.amount;
  });
  const shown = windowOf(ordered, page, perPage);

  return (
    <>
      <PageHead
        title="Before Sending"
        hint="What each funder would refuse about the claims waiting to go, and what to do about it"
        count={data ? data.checked : undefined} />

      {failed && (
        <div className="alert error">
          The claims could not be checked, so nothing below is the current
          picture. <button className="linkish" onClick={load}>Try again</button>.
        </div>
      )}

      {data === null && !failed && (
        <div ref={waiting.anchor}>
          {/* A `.cc-claim` is a card with a head and its findings beneath, so
              that is what waits — not a three column table. Two finding lines
              because most refused claims have one or two. */}
          <CardListSkeleton rows={waiting.rows} lines={2} />
        </div>
      )}

      {/* Drawn at once: these three labels are written here and never change.
          Only the counts wait, and a reader can see what is being counted
          while it is counted. */}
      <div className="card">
        <Highlights items={[
          { label: "Ready to go", tone: data ? "ok" : undefined,
            value: <Figure ready={!!data} w="4ch">{data?.clear}</Figure>,
            hint: "nothing found against them" },
          { label: "Would be refused",
            tone: data?.with_stops ? "bad" : undefined,
            value: <Figure ready={!!data} w="4ch">{data?.with_stops}</Figure>,
            hint: !data ? "checking them"
              : data.at_risk > 0 ? `${money(data.at_risk)} at risk` : "none" },
          { label: "Worth a look",
            tone: data?.with_warnings ? "warn" : undefined,
            value: <Figure ready={!!data} w="4ch">{data?.with_warnings}</Figure>,
            hint: "refused before, on this scheme" },
        ]} />
      </div>

      {data && ordered.length === 0 && (
        <div className="card cc-clear">
          <CheckCircle size={20} weight="fill" />
          <div>
            <b>Nothing to fix.</b>
            <div className="muted">
              All {data.checked} claims waiting to go have a member number, a
              diagnosis code, somewhere to go and something to claim.
            </div>
          </div>
        </div>
      )}

      {shown.rows.map((c) => (
        <section key={c.claim_id}
                 className={`card cc-claim${c.stops.length ? " is-stop" : ""}`}>
          <div className="cc-head">
            <div className="cc-said">
              {c.stops.length
                ? <XCircle size={17} weight="fill" className="cc-stop" />
                : <Warning size={17} weight="fill" className="cc-warn" />}
              <EntityLink kind="claim" id={c.claim_id}>
                <b>{c.claim_number}</b>
              </EntityLink>
              <span className="muted">{money(c.amount)}</span>
            </div>
            <EntityLink kind="claim" id={c.claim_id}>
              Open <ArrowRight size={13} weight="bold" />
            </EntityLink>
          </div>
          <ul className="cc-list">
            {[...c.stops, ...c.warnings].map((f) => (
              <li key={f.rule} className={`cc-finding is-${f.severity}`}>
                <b>{f.said}</b>
                {/* The fix, not just the fault. A list of what is wrong with
                    ninety claims is a list somebody closes; a list of what to
                    do about them is one they work through. */}
                <div className="muted">{f.fix}</div>
              </li>
            ))}
          </ul>
        </section>
      ))}

      <Pager page={shown.page} pageCount={shown.pageCount} from={shown.from}
             to={shown.to} total={shown.total} perPage={perPage}
             noun="claims" onPage={setPage} />
    </>
  );
}
