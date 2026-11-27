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
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText, money } from "../api";
import DateField, { HOURS } from "../components/DateField";
import ExportButton from "../components/ExportButton";
import InfoHint from "../components/InfoHint";
import Select from "../components/Select";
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

  /** WHAT THE NARROWING WAS, AND WHICH TILES IT COULD NOT REACH.
   *
   *  The band takes an hour window and a pharmacist, and neither reaches
   *  every figure on it. An hour window cannot reach the profit tile - cost
   *  of sales and expenses come off journal entries, and a journal entry
   *  carries a date with no time of day. A pharmacist reaches the scripts
   *  and the items and nothing else: till money belongs to whoever was on
   *  the till, and a dispensed line carries no stored value at all.
   *
   *  So the server says which, and the tiles it could not reach say so on
   *  themselves. Without that this is the screen `by_pharmacist` refused to
   *  build - one where no two numbers are about the same thing and nothing
   *  says which is which.
   *
   *  OPTIONAL, for the reason given on `aid_part`: the desktop app is a
   *  shell around a built front end and the API deploys separately, so for
   *  the minutes between the two this screen is talking to a server that has
   *  never heard of this. `cannotReach` below copes with it being absent by
   *  marking nothing, which is exactly right for a server that narrowed
   *  nothing. */
  narrowed?: {
    from_time?: string;
    to_time?: string;
    user_id?: number | null;
    who?: string;
    cannot_reach?: string[];
    who_worked?: boolean;
  };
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
  // THE HOURS OF THE DAY AND WHOSE WORK. Asked for on this band twice. They
  // existed on the dispensers panel further down the same screen and nowhere
  // here, which is the part anybody actually reads.
  const [fromTime, setFromTime] = useState("");
  const [toTime, setToTime] = useState("");
  const [who, setWho] = useState("");
  const [said, setSaid] = useState<DaysWork | null>(null);
  const [failed, setFailed] = useState("");

  const asked = when === "custom"
    ? { since: from, until: to || from }
    : range(when);

  /* ONE OBJECT, GIVEN TO BOTH THE REQUEST AND THE EXPORT. A file taken with
     "08:00 to 11:00" on screen has to be the morning, and the only way to be
     sure of that is for the two to be handed the same thing rather than each
     building its own query from the same state. */
  const narrowing = useMemo(() => ({
    since: asked.since || undefined,
    until: asked.until || undefined,
    from_time: fromTime || undefined,
    to_time: toTime || undefined,
    user_id: who || undefined,
    branch_id: branchId ? String(branchId) : undefined,
  }), [asked.since, asked.until, fromTime, toTime, who, branchId]);

  const load = useCallback(() => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(narrowing)) {
      if (value) query.set(key, String(value));
    }
    setFailed("");
    api.get<DaysWork>(`/api/reports/dispensary-performance/day?${query}`)
      .then(setSaid)
      .catch((e) => {
        setSaid(null);
        setFailed(errorText(e, "The day could not be worked out."));
      });
  }, [narrowing]);

  useEffect(load, [load]);

  const base = said?.base ?? "";
  // NEVER SUMMED ACROSS CURRENCIES. A fund answers in its own, so each is
  // written as itself - two of them added together is a number about nothing.
  const aid = said ? Object.entries(said.aid_allowed) : [];

  /* WHO THE SELECTOR OFFERS. Off the answer's own breakdown, which the server
     deliberately leaves unnarrowed so choosing somebody does not empty the
     list that chose them. */
  const dispensers = said?.who_dispensed ?? [];

  /* WHAT THE SERVER SAID IT COULD NOT REACH, as a set.
     TAKEN FROM THE ANSWER AND NEVER WORKED OUT HERE. The screen knowing which
     tiles a filter touches is the screen deciding it, and the first time the
     service learns to narrow one more figure the screen would still be
     marking it as unreachable. An older server sends nothing, which marks
     nothing - right, because an older server narrowed nothing either. */
  const cannotReach = useMemo(
    () => new Set(said?.narrowed?.cannot_reach ?? []),
    [said]);

  const filtered = !!(fromTime || toTime || who);
  const byHours = !!(said?.narrowed?.from_time || said?.narrowed?.to_time);
  const byPerson = !!said?.narrowed?.user_id;

  /** The words a tile wears when the filter above it did not reach it.
   *
   *  Said on the tile and not once under the band, because the whole point is
   *  that it applies to SOME of them. A sentence under the band saying "some
   *  of these are the whole shop's" leaves the reader to work out which, and
   *  they will work it out wrong - the two that look most like one
   *  pharmacist's work are the money ones. */
  function Whole({ k }: { k: string }) {
    if (!cannotReach.has(k)) return null;
    // A PHARMACIST FILTER IS THE STRONGER CLAIM, so it is said first: when
    // both are on, a tile the person could not narrow is the whole shop's
    // whatever the hours did.
    const words = byPerson && k !== "profit"
      ? "the whole shop, not one dispenser"
      : byPerson
        ? "the whole shop, and the whole day"
        : "the whole day — the books have no clock";
    return <div className="dw-whole">{words}</div>;
  }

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
            params={narrowing} />
        </div>
      </div>

      {/* THE HOURS AND THE PHARMACIST, on their own rail under the dates.
          A SECOND ROW RATHER THAN MORE CHIPS. The chips are one question -
          which days - and answer it by replacing each other. These are two
          further questions that stack on top of that one and on each other,
          so they are controls and sit apart from it. */}
      <div className="dt-filters days-work-narrow">
        {/* WHICH HOURS OF THOSE DAYS. The question behind "a time filter" is
            which shift, or which rush, and a figure for the whole day cannot
            answer it. */}
        <span className="filter-range">
          <Select value={fromTime} onChange={setFromTime}
                  ariaLabel="From what time of day"
                  placeholder="From any time"
                  options={[{ value: "", label: "From any time" },
                            ...HOURS]} />
          <span className="muted">to</span>
          <Select value={toTime} onChange={setToTime}
                  ariaLabel="To what time of day"
                  placeholder="to any time"
                  options={[{ value: "", label: "to any time" },
                            ...HOURS]} />
        </span>
        {/* WHOSE WORK. Offered only once there is somebody to offer: an empty
            selector on a day nobody dispensed reads as a broken control
            rather than as a quiet day. */}
        {dispensers.length > 0 && (
          <span className="filter-dim">
            <Select value={who} onChange={setWho}
                    ariaLabel="Dispensed by"
                    placeholder="Dispensed by: everyone"
                    options={[
                      { value: "", label: "Dispensed by: everyone" },
                      ...dispensers
                        .filter((d) => d.user_id != null)
                        .map((d) => ({ value: String(d.user_id),
                                       label: d.who })),
                    ]} />
          </span>
        )}
        {filtered && (
          <button className="ghost small filter-clear"
                  onClick={() => { setFromTime(""); setToTime("");
                                   setWho(""); }}>
            Whole day, everyone
          </button>
        )}
        {/* WHAT IS ACTUALLY BEING COUNTED, FROM WHAT THE SERVER UNDERSTOOD.
            Not from the pickers: a time it could not read comes back blank,
            and the band is then showing the whole day whatever the control
            says. A screen that states a filter it did not apply is worse
            than one with no filter at all. */}
        <span className="muted dt-count">
          {!said ? "" : byHours || byPerson
            ? <>
                {byHours && <>
                  {said.narrowed?.from_time || "opening"} to
                  {" "}{said.narrowed?.to_time || "close"}
                </>}
                {byHours && byPerson && " · "}
                {byPerson && <>
                  dispensed by {said.narrowed?.who || "that staff member"}
                  {/* A REAL PHARMACIST WITH NOUGHT SCRIPTS AND SOMEBODY WHO
                      WAS NOT HERE ARE DIFFERENT ANSWERS, and a blank table
                      cannot tell them apart. */}
                  {said.narrowed?.who_worked === false
                    && ", who dispensed nothing in this window"}
                </>}
              </>
            : "the whole day, everybody"}
        </span>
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
          <Whole k="collected" />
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
          <Whole k="profit" />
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
          <Whole k="aids" />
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
          <Whole k="shortfall" />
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
          <Whole k="customers" />
        </div>

        <div className="dw-stat">
          <div className="label">Scripts dispensed</div>
          <div className="value">
            <Figure ready={!!said} w="4ch">{said?.scripts}</Figure>
          </div>
          <div className="hint">
            {said ? <>{said.items} item{said.items === 1 ? "" : "s"} went out</> : " "}
          </div>
          {/* THE ONE TILE A PHARMACIST FILTER REACHES, so it is the one that
              says whose it is. Without this the reader has to infer it from
              the absence of a mark, and an absent mark is not a statement. */}
          {byPerson && (
            <div className="dw-whole dw-theirs">
              {said?.narrowed?.who || "that staff member"} only
            </div>
          )}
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
          <Whole k="split" />
        </div>
      </div>

      {/* WHO DISPENSED, over the same from and to AND the same hours.
          STILL A BREAKDOWN, AND NOW ALSO THE SELECTOR'S LIST. The band above
          can be narrowed to one of these people, and this table is what
          offers them and what the chosen one is read against - so it is
          never narrowed itself. The chosen row is marked rather than being
          the only row: "25 of the day's 40 scripts" is the question somebody
          is actually asking, and one row on its own cannot answer it. */}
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
              <p>Pick somebody here, or in <b>Dispensed by</b> above, and the
                scripts and items at the top of the band become theirs. The
                money, the claims and the customer counts stay the whole
                shop&rsquo;s and say so on themselves &mdash; a sale belongs
                to whoever was on the till, not to whoever dispensed.</p>
              <p>This table is never narrowed, so you can still see the
                chosen person&rsquo;s share of everybody&rsquo;s work.</p>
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
                /* MARKED AGAINST WHAT THE SERVER ECHOED, not against the
                   picker. The picker is this moment's intention and the
                   table is last answer's data: between choosing somebody
                   and the answer arriving they disagree, and the row that
                   lights up is then marked on a table of figures that are
                   still everybody's. The same rule as the words on the rail
                   above - read back what was applied, never what was asked
                   for. */
                <tr key={r.user_id ?? r.who}
                    className={byPerson
                               && r.user_id === said!.narrowed!.user_id
                               ? "is-picked" : undefined}>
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
