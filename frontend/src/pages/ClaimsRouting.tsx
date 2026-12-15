/** Which schemes actually reach a funder, and which are settled in here.
 *
 *  THERE WAS NO SCREEN, AND THAT IS THE WHOLE STORY.
 *
 *  A claim goes to the switch only where a fund of NH263's is pointed at the
 *  patient's scheme. Where none is, `claims_engine` adjudicates it here
 *  instead — correctly, because a pharmacy with no switch still has to price
 *  a sale — and the console reports that working in the funder's name.
 *
 *  So a dispensary could file four hundred claims, watch every one come back
 *  "accepted in part", and have sent nothing to anybody. The first sign of it
 *  was a funder saying they had never heard of a script, or a second
 *  submission on the funder's own platform going through with no duplicate.
 *
 *  `/api/gateway/routing` has answered this since it was written and nothing
 *  called it. This is the page.
 *
 *  AND THE FIELD HAD NO WRITER.
 *
 *  `MedicalAid.scheme_code` is what makes the link, and it was read on six
 *  screens and written on none — no form, no endpoint, no import. The one
 *  field standing between a dispensing and a funder could only be changed
 *  with the database open. The picker here is that writer.
 *
 *  WHAT IT WILL NOT DO IS GUESS. Their register has sixty-one funds and the
 *  names very nearly line up: "Cimas Usd Manual" is obviously "Cimas USD",
 *  and obviously is doing real work in that sentence. A claim filed with the
 *  wrong fund is settled into the wrong account and found on a remittance a
 *  month later. So the resemblances are offered, ordered, and chosen by a
 *  person.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowClockwise, CheckCircle, DownloadSimple, MagnifyingGlass,
  Warning, X } from "@phosphor-icons/react";

import RefreshButton from "../components/RefreshButton";
import { api, errorText } from "../api";
import ModalClose from "../components/ModalClose";
import { EntityLink } from "../components/Filters";
import BusyButton from "../components/BusyButton";
import PageHead from "../components/PageHead";
import PageTabs, { usePageTabs } from "../components/PageTabs";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
import { useToast } from "../components/Toast";

interface Likely {
  name: string; fund_code: string; submission_code: string; currency: string;
}
/** The same fund already standing for a different scheme in this pharmacy. */
interface Twin {
  fund: string; fund_code: string;
  scheme: string; scheme_id: number; insured_patients: number;
}
interface Unrouted {
  scheme_id: number; scheme: string; scheme_code: string;
  insured_patients: number; currency: string; likely: Likely[];
  twin: Twin | null;
}
interface Routed {
  scheme_id: number; scheme: string; scheme_code: string; currency: string;
  insured_patients: number; fund: string; fund_currency: string;
  fund_code: string; submission_code: string; switch: string;
  active: boolean; mismatch: boolean;
  /** THE WHOLE VERDICT, from the code the counter itself asks.
   *
   *  `mismatch` is this screen's own reading of one of the four reasons a
   *  route refuses, and it was the only one drawn - so a funder pointed at
   *  the simulator, or a switch with no adapter registered, read here as a
   *  scheme that claims and refused every claim at the counter. Optional for
   *  an older server, which sent neither. */
  ready?: boolean;
  blocked?: string;
}
interface Fund {
  name: string; currency: string; funder_code: string;
  submission_code: string; fund_code: string; administrator: string;
  taken_by: string;
}
interface Data {
  register: string; funds_held: number;
  /** Whether NH263 is being told these are real claims.
   *
   *  Their test indicator rides on every call and is "Y" - a rehearsal -
   *  until a deployment turns it off. There is one set of URLs, so that one
   *  character is the whole difference. A claim marked as a test comes back
   *  accepted, with a transaction number, and is never paid. Optional for an
   *  older server, which did not say. */
  files_for_real?: boolean;
  /** Which of NH263's services answered, by host name, and whether that one
   *  invents the people it describes. Optional for an older server. */
  estate?: string;
  estate_is_rehearsal?: boolean;
  routed: Routed[]; unrouted: Unrouted[];
  insured_patients_unrouted: number; funds: Fund[];
  /** How many schemes would refuse at a counter today, linked or not, and how
   *  many people that is. Optional for an older server. */
  not_ready?: number;
  insured_patients_not_ready?: number;
}

type Tab = "stuck" | "going";

const TABS = [
  { key: "stuck" as Tab, label: "Not reaching a funder",
    hint: "Every claim for these is worked out in this software and sent to "
        + "nobody" },
  // LINKED IS NOT THE SAME AS REACHING. This said "Reaching a funder" over a
  // list that includes schemes pointed at a fund in the wrong currency, at a
  // switch with no adapter, or at the claims simulator - none of which reach
  // anybody. The rows say which; the label must not contradict them.
  { key: "going" as Tab, label: "Linked to a fund",
    hint: "These are pointed at one of NH263's funds. The ones that still "
        + "would not carry a claim today are at the top, with the reason" },
];

/** The scheme being pointed at a fund, and the search over their register. */
function ChooseTheFund({ scheme, funds, routed, onClose, onChosen }: {
  scheme: Unrouted | Routed;
  funds: Fund[];
  /** Whether this scheme already has a fund, so it can be taken off again. */
  routed: boolean;
  onClose: () => void;
  onChosen: (said: string) => void;
}) {
  const [term, setTerm] = useState("");
  const [picked, setPicked] = useState("");
  const toast = useToast();

  // Their currency first. A pharmacy claiming in USD does not want thirty
  // ZWG funds above the three it could possibly mean, and the currency is
  // the half of this that is never a judgement call.
  const want = (scheme.currency || "").toUpperCase();
  const hits = useMemo(() => {
    const said = term.trim().toLowerCase();
    return funds
      .filter((f) => !said
        || f.name.toLowerCase().includes(said)
        || f.fund_code.toLowerCase().includes(said)
        // BOTH OF THEIR CODES, because a pharmacy is handed whichever one the
        // person on the telephone had in front of them. The submission code
        // is the likelier of the two: it is what their member lookup and
        // their documents API ask for, so it is the one already written down
        // in the file - and typing it here found nothing at all, which reads
        // as the fund not being in the register.
        || f.submission_code.toLowerCase().includes(said)
        || f.administrator.toLowerCase().includes(said))
      .slice()
      .sort((a, b) => {
        if (want && (a.currency === want) !== (b.currency === want)) {
          return a.currency === want ? -1 : 1;
        }
        return a.name.localeCompare(b.name);
      });
  }, [funds, term, want]);

  async function save(code: string) {
    try {
      const out = await api.post<{ said: string }>(
        `/api/gateway/routing/scheme/${scheme.scheme_id}`,
        { fund_code: code });
      onChosen(out.said);
      onClose();
    } catch (e) {
      // The server's refusals are the point of this dialog: they name the
      // scheme that would lose the fund, or the two currencies that disagree.
      // Shown as written.
      toast.error(errorText(e, "That fund could not be put on this scheme."));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>Which fund is {scheme.scheme}?</h2>
        <p className="muted">
          NH263 claim per fund, not per society, and the same scheme in two
          currencies is two funds that settle into two accounts. Pick the one
          this pharmacy's patients are actually on — from them, not from the
          name. {scheme.currency
            ? <>This scheme is recorded in <b>{scheme.currency}</b>, so their{" "}
              {scheme.currency} funds are first.</>
            : "This scheme has no currency recorded, so it will take the "
              + "fund's."}
        </p>

        <div className="alt-search">
          <MagnifyingGlass size={16} />
          <input type="search" autoFocus value={term}
                 onChange={(e) => setTerm(e.target.value)}
                 aria-label="Search NH263's funds by name, code or administrator"
                 placeholder="Fund, code or administrator" />
        </div>

        <ul className="cr-funds">
          {hits.map((f) => {
            const spoken = !!f.taken_by;
            return (
              <li key={f.fund_code}>
                <button type="button"
                        className={`cr-fund${picked === f.fund_code ? " is-picked" : ""}`
                          + `${spoken ? " is-taken" : ""}`}
                        disabled={spoken}
                        title={spoken
                          ? `${f.name} already stands for ${f.taken_by}`
                          : undefined}
                        onClick={() => setPicked(f.fund_code)}>
                  <span className="cr-fund-name">{f.name}</span>
                  <span className={`badge ${f.currency === want ? "ok" : "muted"}`}>
                    {f.currency}
                  </span>
                  <span className="cr-fund-code mono">{f.fund_code}
                    {f.submission_code && f.submission_code !== f.fund_code && (
                      <span className="muted"> · {f.submission_code}</span>
                    )}
                  </span>
                  <span className="cr-fund-who">
                    {spoken ? `already ${f.taken_by}` : f.administrator}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        {hits.length === 0 && (
          <div className="empty">
            <b>Nothing in their register matches that</b>
            <p>
              Search by the fund's name, its code, or the administrator behind
              it. A fund that is not here is one NH263 have not published, and
              the code has to come from them.
            </p>
          </div>
        )}

        <div className="modal-actions">
          {/* A WRONG ONE CAN BE TAKEN OFF AGAIN. Found by using this screen:
              a fund could be put on a scheme and never removed, so a mistake
              made here needed the database opening — which is the exact
              position this page exists to get the pharmacy out of. */}
          {routed && (
            <BusyButton className="btn secondary" onClick={() => save("")}
                        busyLabel="Taking it off…">
              <X size={14} weight="bold" /> Take this fund off
            </BusyButton>
          )}
          <BusyButton className="btn primary" disabled={!picked}
                      onClick={() => save(picked)}
                      busyLabel="Pointing it there…">
            <CheckCircle size={14} weight="bold" /> Claim from this fund
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** What the funder said when asked which fund one of their members is on. */
type TheirAnswer = {
  scheme_id: number; scheme: string;
  asked_under: string; administrator: string;
  membership: string;
  fund_code: string; fund: string; fund_currency: string;
  product_name: string; standing: string;
  transaction_id: string;
  said: string;
};

export default function ClaimsRouting() {
  const [data, setData] = useState<Data | null>(null);
  const [tab, setTab] = usePageTabs<Tab>(TABS, "stuck");
  const [loading, setLoading] = useState(true);
  const [spinning, setSpinning] = useState(false);
  const [failed, setFailed] = useState("");
  const [choosing, setChoosing] = useState<Unrouted | Routed | null>(null);
  /** Their answers, by scheme, kept on the row that asked for them. */
  const [answers, setAnswers] = useState<Record<number, TheirAnswer>>({});
  const toast = useToast();

  const load = useCallback(() => {
    setSpinning(true);
    api.get<Data>("/api/gateway/routing")
      .then((d) => { setData(d); setFailed(""); })
      .catch((e) => setFailed(errorText(e, "The claims routing could not be read.")))
      .finally(() => { setLoading(false); setSpinning(false); });
  }, []);

  useEffect(() => { load(); }, [load]);

  async function loadRegister() {
    try {
      const out = await api.post<Record<string, unknown>>(
        "/api/gateway/routing/load", {});
      toast.ok(`${out["added"]} of their funds added, `
               + `${out["schemes linked"]} scheme(s) linked by their own code.`);
      // A LINK THIS RELOAD JUST MADE WHOSE LABEL CONTRADICTS IT.
      //
      // The fund decides the money, so the link stands and the claim goes;
      // what is wrong is the scheme row's own currency, which is what a
      // dispenser reads on the screen and what narrows the fund walk. Said
      // here rather than left for somebody to notice in the table, because
      // this reload is what created it and somebody is standing in front of
      // it having pressed the button.
      const odd = (out["labels contradicted"] as string[] | undefined) ?? [];
      if (odd.length) {
        toast.warn(odd.length === 1 ? odd[0]
          : `${odd.length} scheme rows are labelled in a currency their own `
            + `fund does not settle in. ${odd[0]}`);
      }
      load();
    } catch (e) {
      toast.error(errorText(e, "Their register could not be loaded."));
    }
  }

  // ASK THEM RATHER THAN GUESS. The fund a member is on is on their card and
  // in the funder's system, and nowhere in this database - so the screen used
  // to offer two or three names it had scored from a resemblance. Their own
  // platform resolves a member to one of an administrator's funds when asked
  // with the funder code, and the administrator IS what a scheme's name
  // identifies. Nothing is linked on the answer: it is one member's fund, and
  // a person reads it and decides.
  async function askTheFunder(scheme: Unrouted) {
    try {
      const out = await api.post<TheirAnswer>(
        `/api/gateway/routing/scheme/${scheme.scheme_id}/ask-the-funder`, {});
      setAnswers((held) => ({ ...held, [scheme.scheme_id]: out }));
      toast.ok(out.fund
        ? `${out.administrator} say this member is on ${out.fund}.`
        : `${out.administrator} answered, and named no fund.`);
    } catch (e) {
      // Their refusals are the point. "Provider not launched for soft-launch
      // fund/funder" and "no beneficiary on that membership" are different
      // problems for different people, and both arrive here in their words.
      toast.error(errorText(e, "The funder could not be asked."));
    }
  }

  const stuck = data?.unrouted ?? [];
  const going = data?.routed ?? [];
  const wrongWay = going.filter((r) => r.mismatch).length;
  /* THE ONES THAT WOULD REFUSE AT A COUNTER TODAY. `ready === false` and not
   * `!ready`: an older server sends neither field, and a screen that reads
   * "undefined" as "broken" would accuse every scheme in the shop. */
  const blocked = going.filter((r) => r.ready === false);

  return (
    <div className="page">
      <PageHead
        title="Claims Routing"
        hint="Which schemes reach a funder, and which are worked out in here and sent to nobody"
        /* EVERY SCHEME THAT CANNOT CLAIM, not only the unlinked ones. A
           scheme linked to a fund it cannot claim from is in exactly the
           same position as one with no fund at all, and counting only the
           second understated the headline by the subtlest cases - the ones
           nobody would otherwise find. */
        count={<><Figure ready={!!data} w="4ch">
            {data && stuck.length + blocked.length}</Figure>
          {" "}of {data ? stuck.length + going.length : "…"} schemes cannot
          claim</>}
        bring={
          <BusyButton className="btn secondary" onClick={loadRegister}
                      busyLabel="Loading their register…">
            <DownloadSimple size={14} /> Load NH263's register
          </BusyButton>
        }
        also={
          <RefreshButton onRefresh={load}
                         what="the routing table" />
        }
      />

      {/* THE NUMBER THIS SCREEN EXISTS FOR, said before any table.
          Not a count of schemes — a count of PATIENTS, because a scheme with
          two members and a scheme with two thousand are the same row and very
          different problems. */}
      {data && data.insured_patients_unrouted > 0 && (
        <div className="alert warn cr-headline">
          <Warning size={18} weight="fill" />
          <span>
            <b>{data.insured_patients_unrouted.toLocaleString()} insured
            patient{data.insured_patients_unrouted === 1 ? "" : "s"}</b> are on
            schemes with no fund behind them. Every claim dispensed for them is
            worked out by this software and filed with nobody — the amounts on
            the console are this pharmacy's own, not a funder's answer.
          </span>
        </div>
      )}
      {/* EVERY REASON A CLAIM WOULD STOP HERE TODAY, not just the currency.
          This counted the schemes pointed at a fund in the wrong currency,
          which is one of four faults, so a funder left pointed at the claims
          simulator was not in the figure and refused every claim at the
          counter. The server now decides with the same function the counter
          asks, and this reads its answer. */}
      {/* REHEARSAL OR REAL, said before anything else on the screen. Drawn
          only when the server actually answered the question: an older one
          did not, and a screen that reads silence as "these are tests" would
          be making the same kind of claim this page exists to stop. */}
      {data?.files_for_real === false && (
        <div className="alert error cr-headline">
          <Warning size={18} weight="fill" />
          <span>
            <b>Every claim is going out marked as a test.</b> NH263 accept a
            claim marked this way, answer it with a transaction number, and
            pay none of them. The same mark rides on every fingerprint check
            and member lookup. It is one setting on the server,
            {" "}<code>NEXUS_LIVE_CLAIMS</code>, and nothing in the pharmacy
            changes it.
            {data.estate && data.estate_is_rehearsal === false && (
              <> The service answering is <code>{data.estate}</code>, which is
              NH263's live one, so these are real funders being sent claims
              that will never be paid.</>
            )}
          </span>
        </div>
      )}
      {data?.files_for_real === true && (
        <div className="alert cr-headline">
          <span>
            Claims, fingerprint checks and member lookups are going to NH263
            as real{data.estate ? <> on <code>{data.estate}</code></> : null}.
            Anything that reaches a funder from here is a claim they will act
            on.
            {data.estate_is_rehearsal === true && (
              <> That service is their rehearsal one, which will not accept a
              live claim and makes up the people it describes.</>
            )}
          </span>
        </div>
      )}
      {data && blocked.length > 0 && (
        <div className="alert error cr-headline">
          <Warning size={18} weight="fill" />
          <span>
            <b>{blocked.length} scheme{blocked.length === 1 ? "" : "s"} would
            be refused at the counter today</b>
            {!!data.insured_patients_not_ready && (
              <>, which is {data.insured_patients_not_ready.toLocaleString()}
              {" "}insured patient
              {data.insured_patients_not_ready === 1 ? "" : "s"}</>
            )}. These look linked and are not: the reason is on each row, and
            every one of them is a field in this pharmacy's own setup rather
            than anything about a patient.
          </span>
        </div>
      )}

      {failed && <div className="alert error">{failed}</div>}

      <div className="card">
        <PageTabs tabs={TABS.map((t) => ({
          ...t,
          count: t.key === "stuck" ? stuck.length : going.length,
        }))} tab={tab} setTab={setTab} />

        <p className="muted pad">
          {TABS.find((t) => t.key === tab)?.hint}.
          {data && <> Register: <span className="mono">{data.register}</span>,{" "}
            {data.funds_held} funds held.</>}
        </p>

        {tab === "stuck" ? (
          <Refreshable
            loading={loading}
            hasData={stuck.length > 0}
            skeleton={<TableSkeleton pageSize={12} cols={4}
              headers={["Scheme", "Insured", "Currency", "Which fund"]}
              widths={["22ch", "7ch", "8ch", "30ch"]} secondLine={[0, 3]} />}
          >
            {stuck.length === 0 ? (
              <div className="empty">
                <b>Every scheme on file reaches a funder.</b>
                <p data-said>
                  Nothing here is being adjudicated in this software. A claim
                  that comes back refused came back refused from the funder.
                </p>
              </div>
            ) : (
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Scheme</Th>
                    <Th className="num">Insured</Th>
                    <Th>Currency</Th>
                    <Th>Which fund of theirs</Th>
                  </tr>
                </thead>
                <tbody>
                  {stuck.map((r) => (
                    <tr key={r.scheme_id}>
                      <td>
                        <EntityLink kind="scheme" id={r.scheme_id}>
                          {r.scheme}
                        </EntityLink>
                        <div className="muted small">
                          {r.scheme_code
                            ? <>code <span className="mono">{r.scheme_code}</span>,
                              which is not one of theirs</>
                            : "no scheme code recorded"}
                        </div>
                      </td>
                      <td className="num">
                        {r.insured_patients
                          ? r.insured_patients.toLocaleString()
                          : <span className="muted">none on file</span>}
                      </td>
                      <td>
                        {r.currency
                          ? <span className="badge muted">{r.currency}</span>
                          : <span className="muted small">not recorded</span>}
                      </td>
                      <td>
                        {/* THE SAME FUND UNDER TWO SCHEME NAMES.
                            One scheme carries the patients, another carries
                            the code, which is what a pharmacy has when it
                            imported a patient list and was set up for NH263
                            afterwards. A picker here would be a dead end:
                            one fund answers for one scheme, so taking it
                            would unroute the other. The way out is to move
                            the patients, so that is what this says. */}
                        {r.twin ? (
                          <>
                            <div className="muted small cr-likely">
                              <b>{r.twin.fund}</b> is already{" "}
                              <EntityLink kind="scheme" id={r.twin.scheme_id}>
                                {r.twin.scheme}
                              </EntityLink>{" "}
                              in this pharmacy. One fund answers for one
                              scheme, so move these{" "}
                              {r.insured_patients.toLocaleString()} patient
                              {r.insured_patients === 1 ? "" : "s"} onto that
                              scheme and their claims will go.
                            </div>
                            <EntityLink kind="patient" id={0}
                                        to={`/patients?medical_aid=${r.scheme_id}`}>
                              See who is on this scheme
                            </EntityLink>
                          </>
                        ) : r.likely.length > 0 ? (
                          <div className="muted small cr-likely">
                            Probably {r.likely.map((l) => (
                              <span key={l.fund_code}>
                                <b>{l.name}</b>{" "}
                                <span className="mono">{l.fund_code}</span>
                              </span>
                            )).reduce((all, one) => <>{all}, {one}</>)}
                          </div>
                        ) : (
                          <div className="muted small">
                            Nothing in their register resembles this name, so
                            the fund has to come from NH263.
                          </div>
                        )}
                        {/* WHAT THEY THEMSELVES SAID, above every guess on
                            this row, because it is the only line here that
                            is not a resemblance. */}
                        {answers[r.scheme_id] && (
                          <div className={"cr-theirs"
                            + (answers[r.scheme_id].fund ? "" : " is-thin")}>
                            {answers[r.scheme_id].fund && (
                              <div>
                                <b>{answers[r.scheme_id].fund}</b>{" "}
                                <span className="mono">
                                  {answers[r.scheme_id].fund_code}
                                </span>{" "}
                                <span className="badge muted">
                                  {answers[r.scheme_id].fund_currency}
                                </span>
                              </div>
                            )}
                            <div className="small">
                              {answers[r.scheme_id].said}
                            </div>
                          </div>
                        )}
                        <div className="cr-row-acts">
                          {/* ASKING COSTS ONE CALL AND ANSWERS THE QUESTION
                              THE GUESSES ARE ABOUT, so it leads. */}
                          <BusyButton className="btn small secondary"
                                      onClick={() => askTheFunder(r)}
                                      busyLabel="Asking them…">
                            {answers[r.scheme_id] ? "Ask again"
                                                  : "Ask the funder"}
                          </BusyButton>
                          {/* Still offered where a twin was named, because the
                              twin is a resemblance and this scheme may be a
                              different fund of the same administrator's. It is
                              the quieter of the two there. */}
                          <button className={`btn small ${r.twin ? "ghost" : "ghost"}`}
                                  onClick={() => setChoosing(r)}>
                            {r.twin ? "Or point it at another fund"
                                    : "Point it at a fund"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Refreshable>
        ) : (
          <Refreshable
            loading={loading}
            hasData={going.length > 0}
            skeleton={<TableSkeleton pageSize={12} cols={4}
              headers={["Scheme", "Insured", "Fund at NH263", "Codes"]}
              widths={["22ch", "7ch", "24ch", "16ch"]} secondLine={[0, 2]} />}
          >
            {going.length === 0 ? (
              <div className="empty">
                <b>No scheme reaches a funder yet.</b>
                <p data-said>
                  Nothing dispensed in this pharmacy has been filed with
                  anybody. Load NH263's register, then point each scheme at the
                  fund its patients are actually on.
                </p>
              </div>
            ) : (
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Scheme</Th>
                    <Th className="num">Insured</Th>
                    <Th>Fund at NH263</Th>
                    <Th>Codes</Th>
                  </tr>
                </thead>
                <tbody>
                  {going.map((r) => (
                    <tr key={r.scheme_id}
                        className={r.mismatch || r.ready === false
                          ? "row-warn" : undefined}>
                      <td>
                        <EntityLink kind="scheme" id={r.scheme_id}>
                          {r.scheme}
                        </EntityLink>
                        <div className="muted small">
                          {r.currency || "no currency recorded"}
                        </div>
                      </td>
                      <td className="num">
                        {r.insured_patients
                          ? r.insured_patients.toLocaleString()
                          : <span className="muted">none on file</span>}
                      </td>
                      <td>
                        {r.fund}
                        {r.ready === false ? (
                          /* The server's own sentence, which names the field
                             to fix. It covers the currency clash as well, so
                             there is one place the reason comes from. */
                          <div className="neg small">
                            <Warning size={12} weight="fill" /> {r.blocked
                              || "a claim for this scheme would not reach "
                                 + "anybody, and the reason was not recorded"}
                          </div>
                        ) : r.mismatch ? (
                          <div className="neg small">
                            <Warning size={12} weight="fill" /> claims in{" "}
                            {r.fund_currency} and this scheme is{" "}
                            {r.currency} — every sale is refused at the counter
                          </div>
                        ) : (
                          <div className="muted small">
                            {r.switch}{r.active ? "" : " · switched off"}
                          </div>
                        )}
                      </td>
                      <td>
                        <div className="mono small">{r.fund_code}</div>
                        <div className="muted small mono">{r.submission_code}</div>
                        <button className="btn small ghost"
                                onClick={() => setChoosing(r)}>
                          Change it
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Refreshable>
        )}
      </div>

      {choosing && data && (
        <ChooseTheFund scheme={choosing} funds={data.funds}
                       routed={"fund_code" in choosing}
                       onClose={() => setChoosing(null)}
                       onChosen={(said) => { toast.ok(said); load(); }} />
      )}
    </div>
  );
}
