/** What was taken today, in the words the people who took it use.
 *
 *  WHY THIS IS ON THE PERFORMANCE SCREEN AND IS NOT THE PERFORMANCE SCREEN
 *
 *  Everything else there answers a manager's question: how is the month
 *  going, against what it should be, against the three months before it. The
 *  people doing the work have a different and much simpler one, and they
 *  asked it plainly - what did we take today, how much of it is the medical
 *  aids', how much did patients pay on top, and how many people did we serve.
 *
 *  None of that was on any screen. It was derivable from four of them by
 *  somebody who already knew which figures may be added together, and the two
 *  that may NOT be are exactly the two a dispensary cares about most.
 *
 *  EVERY FIGURE SAYS WHAT IT MEANS, in a line under it, because the whole
 *  complaint behind this was that the numbers did not say straight things. A
 *  figure nobody can defend when it is questioned at a handover is worse than
 *  no figure: it gets argued about once and ignored afterwards.
 *
 *  WHAT IS DELIBERATELY NOT HERE
 *
 *  Margin, cost, a target, a grade. Those are the month's business and they
 *  are drawn below this. This band is the day's work.
 */
import { useCallback, useEffect, useState } from "react";
import { api, errorText, money } from "../api";
import DateField from "../components/DateField";
import ExportButton from "../components/ExportButton";
import InfoHint from "../components/InfoHint";
import Th from "../components/Th";
import { Figure } from "../components/Skeleton";
import VerdictBar from "../components/VerdictBar";

export type DaysWork = {
  from: string; to: string; days: number; base: string;
  collected: number; invoiced: number;
  still_to_collect: number; still_to_collect_count: number;
  dispensary: number; front_shop: number;
  aid_allowed: Record<string, number>;
  aid_answered: number; aid_waiting: number; aid_refused: number;
  /** How many of `aid_answered` came back only PART paid. At Care Xpress
   *  Chinamano on 18 November 2026 that was 6 of the 10, so "10 answered"
   *  read as a fair day when only 4 claims in 15 had been paid in full.
   *
   *  OPTIONAL, AND THAT IS NOT TIDINESS. The desktop app is a shell around a
   *  built front end and the API is deployed separately, so for the minutes
   *  between the two a new screen talks to an older server. Without the `??`
   *  below, `aid_answered - undefined` is NaN, NaN becomes a flex-grow of
   *  NaN, and the bar collapses - a blank strip where the day's work was,
   *  with nothing in the console to say why. */
  aid_part?: number;
  aid_claims: number;
  shortfall: number; levies: number;
  customers: number; patients_named: number; walk_ins: number;
  named_sales: number;
  scripts: number; items: number;

  /** What the window cost and what is left of it, off the LEDGER.
   *
   *  All optional, for the reason spelled out on `aid_part` above: the
   *  desktop app is a shell around a built front end and the API deploys
   *  separately, so for the minutes between the two this screen is talking
   *  to a server that has never heard of these. Required, every one of them
   *  would be `undefined`, `money(undefined)` would render NaN, and the
   *  tile would read "$NaN" with nothing in the console to say why.
   *
   *  `books_recorded` is the one that must not be inferred from a zero.
   *  Nothing posted and 0.00 spent look identical and mean opposite things:
   *  a shop that spent nothing, and a shop that has not said what it spent.
   */
  cost_of_sales?: number | null;
  expenses?: number | null;
  gross_profit?: number | null;
  net_profit?: number | null;
  gross_margin?: number | null;
  net_margin?: number | null;
  books_recorded?: boolean;
  books_said?: string;
  expense_lines?: { code: string; name: string; section: string;
                    amount: number }[];

  /** Who dispensed, over the same window.
   *
   *  A breakdown rather than a filter: most of the figures above have no
   *  pharmacist attached to them and never will, so narrowing the ones that
   *  do would leave a screen where no two numbers are about the same thing.
   *  Work done only — no money figure, because a dispensed line has no
   *  stored value and re-deriving one in a report makes a seventh place that
   *  prices a dispensary line.
   */
  who_dispensed?: { user_id: number | null; who: string; scripts: number;
                    items: number; patients: number }[];
};

/** The chips, and what each one means in dates. */
function range(key: string): { since: string; until: string } {
  const at = new Date();
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  const back = (n: number) => {
    const d = new Date(at);
    d.setDate(d.getDate() - n);
    return d;
  };
  if (key === "yesterday") return { since: iso(back(1)), until: iso(back(1)) };
  if (key === "7d") return { since: iso(back(6)), until: iso(at) };
  if (key === "30d") return { since: iso(back(29)), until: iso(at) };
  if (key === "month") {
    const first = new Date(at.getFullYear(), at.getMonth(), 1);
    return { since: iso(first), until: iso(at) };
  }
  return { since: iso(at), until: iso(at) };     // today
}

const CHIPS: [string, string][] = [
  ["today", "Today"], ["yesterday", "Yesterday"], ["7d", "Last 7 days"],
  ["30d", "Last 30 days"], ["month", "This month"], ["custom", "Dates"],
];

export default function TheDaysWork({ branchId }: { branchId?: number | null }) {
  // TODAY, because that is the question. Asked for in those words: "we should
  // have date filters as well but the default date would be 'today'".
  const [when, setWhen] = useState("today");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [said, setSaid] = useState<DaysWork | null>(null);
  const [failed, setFailed] = useState("");

  const asked = when === "custom"
    ? { since: from, until: to || from }
    : range(when);

  const load = useCallback(() => {
    const query = new URLSearchParams();
    if (asked.since) query.set("since", asked.since);
    if (asked.until) query.set("until", asked.until);
    if (branchId) query.set("branch_id", String(branchId));
    setFailed("");
    api.get<DaysWork>(`/api/reports/dispensary-performance/day?${query}`)
      .then(setSaid)
      .catch((e) => {
        setSaid(null);
        setFailed(errorText(e, "The day could not be worked out."));
      });
  }, [asked.since, asked.until, branchId]);

  useEffect(load, [load]);

  const base = said?.base ?? "";
  // NEVER SUMMED ACROSS CURRENCIES. A fund answers in its own, so each is
  // written as itself - two of them added together is a number about nothing.
  const aid = said ? Object.entries(said.aid_allowed) : [];

  return (
    <section className="card days-work">
      <div className="days-work-head">
        <div>
          <h3>The day&rsquo;s work</h3>
          <p className="muted small">
            {said
              ? (said.from === said.to
                  ? new Date(`${said.from}T00:00:00`).toLocaleDateString(
                      undefined, { weekday: "long", day: "numeric",
                                   month: "long" })
                  : `${said.from} to ${said.to}`)
              : "Working it out"}
          </p>
        </div>
        <div className="days-work-when">
          <div className="seg" role="group" aria-label="Which days">
            {CHIPS.map(([key, label]) => (
              <button key={key} type="button"
                      className={when === key ? "on" : ""}
                      aria-pressed={when === key}
                      onClick={() => {
                        setWhen(key);
                        if (key !== "custom") { setFrom(""); setTo(""); }
                      }}>
                {label}
              </button>
            ))}
          </div>
          {when === "custom" && (
            <span className="days-work-dates">
              <DateField value={from} ariaLabel="From" placeholder="From"
                         onChange={(e) => setFrom(e.target.value)} />
              <span className="muted small">to</span>
              <DateField value={to} ariaLabel="To" placeholder="To"
                         min={from || undefined}
                         onChange={(e) => setTo(e.target.value)} />
            </span>
          )}
          {/* THE SAME FIGURES, AS A FILE. Not a second arithmetic: the export
              calls the service this screen calls, so a sheet handed to a
              manager and the screen it came off cannot disagree. */}
          <ExportButton
            dataset="dispensary-today"
            label="Export"
            title="This summary as a PDF, spreadsheet or CSV"
            params={{ since: asked.since || undefined,
                      until: asked.until || undefined,
                      branch_id: branchId ? String(branchId) : undefined }} />
        </div>
      </div>

      {failed && <p className="alert error">{failed}</p>}

      <div className="days-work-figures">
        <div className="dw-stat dw-lead">
          <div className="label">
            Taken at the till{" "}
            <InfoHint label="What taken at the till means">
              <p><strong>Money that actually came in</strong> over this
                window — every way it was paid, not just notes in the
                drawer: cash, card, mobile money, each counted in
                {" "}{said?.base || "the pharmacy's own currency"} whatever
                it was handed over in.</p>
              <p>It is <strong>every till in the shop</strong>, or one
                branch if you have picked one — not one operator's drawer.
                For what is physically in a drawer, cash up that till.</p>
              <p><strong>Invoiced</strong> underneath is everything billed
                over the same window, including what a medical aid will pay
                and what went on account. The gap between the two is what is
                still to collect.</p>
            </InfoHint>
          </div>
          <div className="value accent">
            <Figure ready={!!said} w="7ch">{said && money(said.collected)}</Figure>
          </div>
          <div className="hint">
            {said
              ? <>{money(said.invoiced)} invoiced
                  {said.still_to_collect > 0.005 && <>
                    {" · "}{money(said.still_to_collect)} still to collect
                    {" "}on {said.still_to_collect_count}
                  </>}</>
              : " "}
          </div>
        </div>

        {/* WHAT IT COST AND WHAT IS LEFT, over the same from and to.
            Off the journal, so an expense a bookkeeper posted as an
            ordinary entry counts - not only what was typed into the
            Expenses form. */}
        <div className="dw-stat">
          <div className="label">
            Profit{" "}
            <InfoHint label="How profit is worked out here">
              <p>Drawn on <strong>invoiced</strong> rather than collected,
                because a script billed to a medical aid is earned when it
                is dispensed, not when the fund pays.</p>
              <p><strong>Gross</strong> is sales less what the goods cost.
                <strong> Net</strong> takes the running costs off as well —
                rent, wages, electricity, bank charges.</p>
              <p>It reads the <strong>ledger</strong>, so anything your
                bookkeeper posted directly is in here too, not just what was
                entered on the Expenses screen.</p>
            </InfoHint>
          </div>
          <div className="value">
            <Figure ready={!!said} w="7ch">
              {said && (said.net_profit === null
                || said.net_profit === undefined
                ? <span className="muted">the books are not posted</span>
                : money(said.net_profit))}
            </Figure>
          </div>
          <div className="hint">
            {said
              ? (said.books_recorded
                  ? <>{money(said.gross_profit ?? 0)} gross
                      {" · "}{money(said.expenses ?? 0)} spent</>
                  : <span className="muted">
                      no expenses posted for this window, so net and gross
                      are the same figure
                    </span>)
              : " "}
          </div>
        </div>

        <div className="dw-stat">
          <div className="label">Medical aids allowed</div>
          <div className="value">
            <Figure ready={!!said} w="6ch">
              {said && (aid.length === 0
                ? <span className="muted">nothing yet</span>
                : aid.map(([code, value], i) => (
                    <span key={code}>
                      {i > 0 && <span className="muted"> · </span>}
                      <span className="muted">{code}</span>{" "}
                      <span className="tone-ok">{value.toFixed(2)}</span>
                    </span>
                  )))}
            </Figure>
          </div>
          <div className="hint">
            {said
              ? <>
                  {/* A ZERO IS NOT GOOD NEWS. "0 answered" in green claimed
                      something about a day on which no fund answered
                      anything; tone belongs on a figure that has something
                      in it. */}
                  <span className={said.aid_answered > 0
                                   ? "tone-ok" : "muted"}>
                    {said.aid_answered} answered
                  </span>
                  {said.aid_refused > 0 && <> · <b className="tone-danger">
                    {said.aid_refused} refused</b>, not counted</>}
                  {said.aid_waiting > 0 && <> · <span className="tone-waiting">
                    {said.aid_waiting} still waiting</span></>}
                </>
              : " "}
          </div>
          {/* THE PROPORTION, WHICH THE COUNTS NEVER SAID. "10 answered, 5
              refused" reads as a fair day. On this day at Chinamano, 6 of
              those 10 were only part paid - so 4 claims in 15 were actually
              paid in full, and that took a division to find. Drawn only once
              the figures are in: an empty bar and a bar that has not loaded
              look identical. */}
          {said && (said.aid_answered + said.aid_refused
                    + said.aid_waiting) > 0 && (
            <div className="dw-bar">
              <VerdictBar counts={{
                ok: said.aid_answered - (said.aid_part ?? 0),
                warn: said.aid_part ?? 0,
                waiting: said.aid_waiting,
                bad: said.aid_refused,
              }} />
            </div>
          )}
        </div>

        <div className="dw-stat">
          <div className="label">Shortfalls</div>
          <div className="value">
            <Figure ready={!!said} w="6ch">
              {/* AMBER, NOT RED. Nothing failed - the fund paid its share and
                  the patient found the rest - and it is nobody's good news
                  either, so it is not green. */}
              {said && <span className={said.shortfall > 0.005
                                        ? "tone-warn" : undefined}>
                {money(said.shortfall)}
              </span>}
            </Figure>
          </div>
          <div className="hint">
            what patients owed on top of their scheme
          </div>
        </div>

        <div className="dw-stat">
          <div className="label">Customers served</div>
          <div className="value">
            <Figure ready={!!said} w="4ch">{said?.customers}</Figure>
          </div>
          <div className="hint">
            {said
              ? <>{said.named_sales} named · {said.walk_ins} walk-in</>
              : " "}
          </div>
        </div>

        <div className="dw-stat">
          <div className="label">Scripts dispensed</div>
          <div className="value">
            <Figure ready={!!said} w="4ch">{said?.scripts}</Figure>
          </div>
          <div className="hint">
            {said ? <>{said.items} item{said.items === 1 ? "" : "s"} went out</> : " "}
          </div>
        </div>

        <div className="dw-stat">
          <div className="label">Dispensary / front shop</div>
          <div className="value">
            <Figure ready={!!said} w="7ch">
              {said && <>{money(said.dispensary)}<span className="muted"> / </span>
                        {money(said.front_shop)}</>}
            </Figure>
          </div>
          <div className="hint">of what was rung up {base && `in ${base}`}</div>
        </div>
      </div>

      {/* WHO DISPENSED, over the same from and to.
          A breakdown rather than a filter, because most of the figures
          above have no pharmacist attached to them: narrowing the ones that
          do would leave a screen where no two numbers are about the same
          thing, and nothing on it would say which were which. */}
      {(said?.who_dispensed?.length ?? 0) > 0 && (
        <div className="days-work-who">
          <h4>Who dispensed
            {" "}
            <InfoHint label="Why there is no money column here">
              <p>Scripts, lines and patients only. A dispensed line carries
                no stored value — the price is worked out at the till from
                an override or the shelf — so a money column here would be a
                second place that prices a dispensary line, and the first
                time the two disagreed this is the one nobody could
                defend.</p>
              <p>The figures above it are the whole shop over the same dates,
                not this person&rsquo;s share of them.</p>
            </InfoHint>
          </h4>
          <table className="dt">
            <thead><tr>
              <Th className="col-name">Dispenser</Th>
              <Th className="num col-count">Scripts</Th>
              <Th className="num col-count">Items</Th>
              <Th className="num col-count">Patients</Th>
            </tr></thead>
            <tbody>
              {said!.who_dispensed!.map((r) => (
                <tr key={r.user_id ?? r.who}>
                  <td>{r.who}</td>
                  <td className="num">{r.scripts.toLocaleString()}</td>
                  <td className="num">{r.items.toLocaleString()}</td>
                  <td className="num">{r.patients.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* THE SENTENCE THAT MAKES THE FIGURES ARGUABLE.
          Said once, under the band, rather than six times beside six numbers.
          It is the answer to "are you sure?" at a handover, which is the
          moment these numbers are actually used. */}
      <p className="muted small days-work-rule">
        A refused claim is not counted as money, a claim nobody has answered
        yet is counted as neither, and a script that was never handed over is
        not a script. Voids and credit notes are out of every figure here.
      </p>
    </section>
  );
}
