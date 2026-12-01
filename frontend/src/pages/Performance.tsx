/** Every tracker in the business, in one place, each one able to leave as a file.
 *
 *  WHY THIS EXISTS
 *
 *  Four screens already measured this pharmacy and they lived four unrelated
 *  places: the dispensary's own month under Dispensing, stock performance
 *  under Stock, the branch scorecard off in the group section, and movement
 *  by branch behind a chart on another page again. Somebody asked to "see how
 *  we are doing" opened a sidebar and guessed. Three of the four had no
 *  export at all, so the figures that go in front of a board or a bank were
 *  being retyped out of a screen once a month.
 *
 *  So: one page that says what is measured, shows each tracker's headline
 *  figure so the page is worth opening on its own, and puts the way in and
 *  the way out side by side on every card.
 *
 *  WHAT A CARD MAY SAY
 *
 *  Only what its own endpoint returned. A card with nothing behind it says
 *  so in words - a pharmacy with one branch has no branch comparison to make,
 *  and "0" would read as a measurement rather than as an absence.
 */
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowClockwise, ArrowSquareOut, ChartBar, ChartLineUp, Clock, Package,
  Receipt, Scales, Target, Users, Vault,
} from "@phosphor-icons/react";
import RefreshButton from "../components/RefreshButton";
import { api, errorText, money } from "../api";
import ExportButton, { Dataset } from "../components/ExportButton";
import { Figure } from "../components/Skeleton";
import PageHead from "../components/PageHead";
import InfoHint from "../components/InfoHint";
import { Graded, againstBefore, againstPeers, againstTarget,
         best, gradeClass } from "../grade";
import Select from "../components/Select";

/** The window the two group-wide trackers are read over. The dispensary's own
 *  month is a month and is not governed by this: a month is the unit that
 *  pharmacy's book is kept in. */
const WINDOWS = [
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last quarter" },
  { value: "365", label: "Last year" },
];

/** One figure on a card: the number, and the words for what it is. */
function Stat({ ready, value, label, wide }: {
  ready: boolean; value: string | number | null; label: string; wide?: string;
}) {
  return (
    <div className="wl-stat">
      <b>
        <Figure ready={ready} w={wide || "7ch"}>
          {value === null
            ? <span className="muted">Not measured</span>
            : value}
        </Figure>
      </b>
      <span>{label}</span>
    </div>
  );
}

interface CardProps {
  title: string;
  /** THE ONE LINE THAT STAYS ON THE CARD.
   *
   *  Six words or so, and the same shape on every card, because the cards
   *  have to be the same height and this is what varied: the descriptions
   *  ran one line on four cards and two on six, which is nineteen pixels,
   *  and it was most of why no row of them lined up.
   *
   *  It says what the tracker measures. Why it is measured that way, and
   *  what the figures must not be read as, go in `what`. */
  says: string;
  /** THE REST OF IT, BEHIND THE ICON.
   *
   *  The full explanation - the caveats, the reason a figure is kept apart
   *  from another, what a reader would get wrong. Worth saying once and
   *  furniture by the tenth visit, which is exactly what `InfoHint` is for,
   *  and the same move `PageHead`'s `hint` already made for forty-one
   *  pages. */
  what: string;
  icon: JSX.Element;
  to: string;
  dataset: Dataset;
  params?: Record<string, string | undefined>;
  children: React.ReactNode;
  /** Said instead of the figures where the tracker has nothing to measure. */
  nothing?: string;
  /** Good or bad, and on what basis. See grade.ts: a tracker with nothing to
   *  compare against passes `unknown` and gets no colour, rather than a
   *  green that nobody has earned. */
  grade?: Graded;
  /** A SENTENCE THE TRACKER WANTS TO SAY, under the figures rather than in
   *  them.
   *
   *  This exists because the alternative was being done instead, and it was
   *  bad: a standing sentence was handed to a `<Stat>` as its value, so
   *  "Nothing has been set for 2026-11 yet, so every shop is being graded
   *  against the pharmacy's own figure" rendered at figure size, in bold, in
   *  a quarter-width column - forty words wrapped into eleven lines, clipped
   *  at both edges, in a card twice the height of the two beside it.
   *
   *  A figure is short and is the point of the tile. A sentence is neither.
   *  It goes here, at reading size, across the whole card. */
  foot?: string;
}

function Tracker({ title, says, what, icon, to, dataset, params, children,
                   nothing, foot, grade }: CardProps) {
  return (
    <div className="card perf-card">
      <div className="perf-card-head">
        <h3>
          {icon} {title}
          <InfoHint label={`What “${title}” measures`}>{what}</InfoHint>
        </h3>
        <p className="perf-says muted">{says}</p>
      </div>
      {/* THE FIGURES TAKE THE SLACK, so a card with one stat and a card with
          four are the same height. The card is a three-row grid - head,
          figures, foot - and this is the row that stretches. Nothing is
          padded out with an invented figure to make the shapes match. */}
      <div className="perf-card-body">
        {nothing
          ? <p className="perf-nothing muted">{nothing}</p>
          : <>
              <div className="wc-bands">{children}</div>
              {foot && <p className="perf-foot muted">{foot}</p>}
            </>}
      </div>
      <div className="perf-card-foot">
        {/* GOOD OR BAD, IN WORDS AS WELL AS IN COLOUR. The colour is read at
            a glance across ten cards; the words say what it was measured
            against, which is the thing somebody deciding whether to act
            actually needs. A colour on its own is also no use to a reader
            who cannot tell these five hues apart. */}
        {grade && grade.grade !== "unknown" && (
          <span className={`perf-grade ${gradeClass(grade.grade)}`}>
            {grade.said}
          </span>
        )}
        <Link to={to} className="btn secondary small">
          <ArrowSquareOut size={15} /> Open
        </Link>
        {/* THE WAY OUT BESIDE THE WAY IN. A tracker that has to be opened
            before it can be exported is a tracker somebody exports by
            retyping it. The file carries the same window this card is
            showing, so the spreadsheet and the card cannot disagree. */}
        <ExportButton dataset={dataset} params={params}
                      title={`Take ${title.toLowerCase()} away as a file`} />
      </div>
    </div>
  );
}

/** "2026-11" as a person says it. A period code is a key and belongs in a
 *  URL, not on a card. */
function monthName(period: string): string {
  const [y, m] = (period || "").split("-");
  const at = Number(m) - 1;
  const names = ["January", "February", "March", "April", "May", "June",
                 "July", "August", "September", "October", "November",
                 "December"];
  return names[at] ? `${names[at]} ${y}` : period;
}

/** The month this screen defaults to: the one we are in. */
function thisMonth(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

interface DispensaryMonth {
  month_label: string;
  mtd: { turnover: number; scripts: number; gross_profit: number;
         margin: number | null };
  days_reported: number;
  dispensers: { id: number; name: string; scripts: number }[];
}
interface ScorecardSaid {
  branches: { branch_id: number }[];
  totals: Record<string, number>;
}
interface MovementSaid {
  branches: unknown[];
  group: Record<string, number>;
  headline: string;
}
interface RequestsSaid {
  asked: number; supplied: number; missed: number; still_open: number;
  missed_value: number;
  turnaround: {
    answered_median_hours: number | null;
    in_hand_median_hours: number | null;
    in_hand_of: number;
    said: string;
  };
}
interface SpendSaid {
  sales: number; operating_expenses: number; net_profit: number;
  expense_rate: number | null; recorded: boolean; said: string;
}
interface TargetsSaid {
  period: string; shops: number; planned: number; measures: number;
  said: string; adds_up: boolean;
}

export default function Performance() {
  const [days, setDays] = useState("30");
  const [month] = useState(thisMonth());
  const [spinning, setSpinning] = useState(false);
  const [error, setError] = useState("");

  const [dispensary, setDispensary] = useState<DispensaryMonth | null>(null);
  const [card, setCard] = useState<ScorecardSaid | null>(null);
  const [moved, setMoved] = useState<MovementSaid | null>(null);
  const [asked, setAsked] = useState<RequestsSaid | null>(null);
  const [spend, setSpend] = useState<SpendSaid | null>(null);
  const [aiming, setAiming] = useState<TargetsSaid | null>(null);

  const load = useCallback(() => {
    setSpinning(true);
    // FOUR REQUESTS, EACH FILLING ITS OWN CARD AS IT LANDS.
    //
    // Not one combined endpoint: these are four separate measurements of
    // four different things, and the slowest of them - the branch scorecard,
    // which reads every shop - would otherwise hold up the three that are
    // already answered. A card waits for its own figures and nothing else's.
    const all = [
      api.get<DispensaryMonth>(`/api/reports/dispensary-performance?month=${month}`)
        .then(setDispensary),
      api.get<ScorecardSaid>(`/api/scorecard?days=${days}`).then(setCard),
      api.get<MovementSaid>(`/api/insight/movement/branches?days=${days}`)
        .then(setMoved),
      api.get<RequestsSaid>(`/api/insight/patient-requests?days=${days}`)
        .then(setAsked),
      api.get<SpendSaid>(`/api/insight/expenses?days=${days}`).then(setSpend),
      api.get<{ summary: TargetsSaid }>("/api/insight/targets")
        .then((d) => setAiming(d.summary)),
    ];
    Promise.allSettled(all).then((out) => {
      const fell = out.find((r) => r.status === "rejected");
      setError(fell
        ? errorText((fell as PromiseRejectedResult).reason,
                    "Some of these trackers could not be loaded.")
        : "");
      window.setTimeout(() => setSpinning(false), 350);
    });
  }, [days, month]);
  useEffect(() => { load(); }, [load]);

  const drawers = card?.branches as unknown as
    { branch: string; cashup?: { shifts_counted: number; exact: number;
                                 total_variance: number; over: number;
                                 short: number } }[] | undefined;
  const counted = (drawers || []).reduce(
    (n, b) => n + (b.cashup?.shifts_counted || 0), 0);
  const outBy = Math.round((drawers || []).reduce(
    (n, b) => n + (b.cashup?.total_variance || 0), 0) * 100) / 100;
  const over = Math.round((drawers || []).reduce(
    (n, b) => n + (b.cashup?.over || 0), 0) * 100) / 100;
  const short = Math.round((drawers || []).reduce(
    (n, b) => n + (b.cashup?.short || 0), 0) * 100) / 100;

  /* WHAT IS GOOD, AND ON WHAT BASIS.
   *
   * Only where there is a real basis. Three of these have a target that is
   * not a judgement call but a definition - every counted drawer should
   * balance, every request should become a supply, every shop should have
   * every measure set - so `againstTarget` is reading a committed number
   * rather than a threshold somebody invented on this screen.
   *
   * The other trackers have no target in what their endpoint returns and no
   * way to ask for the window before (they take `days`, not a date range),
   * so they pass no grade and draw no chip. A colour on a figure with
   * nothing behind it is a claim, and grade.ts refuses to make it. Giving
   * those cards their colour means each service returning its prior window,
   * the way command_centre already does for takings. */
  const exact = (drawers || []).reduce(
    (n, b) => n + (b.cashup?.exact || 0), 0);
  const drawersGrade = card
    ? againstTarget(exact, counted,
                    { what: "the drawers", higherIsBetter: true })
    : undefined;
  const requestsGrade = asked
    ? againstTarget(asked.supplied, asked.asked,
                    { what: "what was asked for", higherIsBetter: true })
    : undefined;
  const targetsGrade = aiming
    ? againstTarget(aiming.planned, aiming.measures,
                    { what: "the month's measures", higherIsBetter: true })
    : undefined;
  /* Spent against taken has one real bar and it is nought: a window that
     took less than it spent is a loss, whatever the rate. Not a threshold -
     the sign of the number. */
  const spendGrade = spend?.recorded
    ? (spend.net_profit > 0
        ? { grade: "good" as const,
            said: `${money(spend.net_profit)} left after expenses` }
        : { grade: "poor" as const,
            said: `${money(Math.abs(spend.net_profit))} short of covering `
                + `expenses` })
    : undefined;

  const mtd = dispensary?.mtd;
  const totals = card?.totals ?? {};
  const shops = card?.branches?.length ?? 0;
  const dispensers = dispensary?.dispensers ?? [];

  return (
    <>
      <PageHead
        title="Performance"
        hint="Every tracker in the business, and the file behind each one"
        also={
          <>
            <Select value={days} onChange={setDays} options={WINDOWS} />
            <RefreshButton onRefresh={load}
                           what="the performance figures" />
          </>
        }
      />

      {error && <div className="alert error">{error}</div>}

      <div className="perf-grid">
        <Tracker
          title="The dispensary, this month"
          says="Taken, dispensed and earned this month"
          what={`What the dispensary has taken in ${dispensary?.month_label
            || "the month"}, day by day, against its target.`}
          icon={<ChartLineUp size={18} />}
          to="/dispensary-performance"
          dataset="dispensary-day"
          params={{ month }}
        >
          <Stat ready={!!mtd} wide="9ch" label="Taken this month"
                value={mtd ? money(mtd.turnover) : 0} />
          <Stat ready={!!mtd} wide="5ch" label="Scripts"
                value={mtd?.scripts ?? 0} />
          <Stat ready={!!mtd} wide="9ch" label="Gross profit"
                value={mtd ? money(mtd.gross_profit) : 0} />
          <Stat ready={!!mtd} wide="5ch" label="Days traded"
                value={dispensary?.days_reported ?? 0} />
        </Tracker>

        <Tracker
          title="Scripts by dispenser"
          says="Who dispensed what, and how much"
          what="Who dispensed what, and what it came to. Read for workload and
                for cover, not as a league table."
          icon={<Users size={18} />}
          to="/dispensary-performance"
          dataset="script-by-dispenser"
          params={{ month }}
          nothing={dispensary && !dispensers.length
            ? `Nothing was dispensed in ${dispensary.month_label}, so there is `
              + `nobody to measure. The month chooser on the dispensary's own `
              + `screen reaches the months before it.`
            : undefined}
        >
          <Stat ready={!!dispensary} wide="4ch" label="Dispensers"
                value={dispensers.length} />
          <Stat ready={!!dispensary} wide="5ch" label="Scripts between them"
                value={dispensers.reduce((n, d) => n + d.scripts, 0)} />
          <Stat ready={!!dispensary} wide="14ch" label="Busiest"
                value={dispensers[0]?.name || null} />
        </Tracker>

        <Tracker
          title="Every branch, measured"
          says="Each shop's takings, money and drawers"
          what="Each shop against the others: what it took, how the money
                arrived, and where a drawer did not balance."
          icon={<ChartBar size={18} />}
          to="/scorecard"
          dataset="branch-scorecard"
          params={{ days }}
          nothing={card && shops < 2
            ? "This pharmacy has one branch, so there is nothing to compare "
              + "it with. The scorecard starts measuring the day a second "
              + "shop opens."
            : undefined}
        >
          <Stat ready={!!card} wide="4ch" label="Branches" value={shops} />
          <Stat ready={!!card} wide="9ch" label="Taken, all branches"
                value={money(totals.sales_value ?? 0)} />
          <Stat ready={!!card} wide="5ch" label="Sales"
                value={totals.sales_count ?? 0} />
          <Stat ready={!!card} wide="9ch" label="Stock at cost"
                value={money(totals.stock_at_cost ?? 0)} />
        </Tracker>

        {/* ---------------------------------------------- the month end */}
        <Tracker
          title="What each branch is aiming at"
          grade={targetsGrade}
          says="This month's target, shop by shop"
          what="The month's target, shared across the shops that have to meet
                it. A shop with no figure of its own is being graded against
                the group's."
          icon={<Target size={18} />}
          to="/targets"
          dataset="branch-targets"
          foot={aiming?.said}
          nothing={aiming && aiming.shops < 2
            ? "This pharmacy has one shop, so there is nothing to share out. "
              + "Its targets are the pharmacy's own and are set under "
              + "Dispensary performance."
            : undefined}
        >
          {/* `2026-11` is a key, not a month. Nobody says it out loud. */}
          <Stat ready={!!aiming} wide="9ch" label="Month"
                value={aiming ? monthName(aiming.period) : null} />
          <Stat ready={!!aiming} wide="4ch" label="Shops"
                value={aiming?.shops ?? 0} />
          <Stat ready={!!aiming} wide="6ch" label="Measures set for every shop"
                value={aiming ? `${aiming.planned} of ${aiming.measures}` : null} />
        </Tracker>

        {/* ------------------------------------------- what patients asked for */}
        <Tracker
          title="Requests that did not become a supply"
          grade={requestsGrade}
          says="What was asked for and never supplied"
          what="What patients asked for through the app and did not get, and
                what it was worth. Kept apart by reason, because only one of
                the three is anybody's to fix."
          icon={<Users size={18} />}
          to="/repeats"
          dataset="patient-requests"
          params={{ days }}
          nothing={asked && !asked.asked
            ? "Nobody has asked for a repeat through the app in this window. "
              + "That is a fact about the app rather than about the repeat "
              + "book: what fell due and was never collected is on the repeat "
              + "tracker."
            : undefined}
        >
          <Stat ready={!!asked} wide="5ch" label="Asked for"
                value={asked?.asked ?? 0} />
          <Stat ready={!!asked} wide="5ch" label="Did not arrive"
                value={asked?.missed ?? 0} />
          <Stat ready={!!asked} wide="9ch" label="What that was worth"
                value={asked ? money(asked.missed_value) : 0} />
          <Stat ready={!!asked} wide="5ch" label="Still open"
                value={asked?.still_open ?? 0} />
        </Tracker>

        {/* ------------------------------------------------- how long they wait */}
        <Tracker
          title="How long patients wait"
          says="Asked to answered, and asked to in hand"
          what="Asked to answered, and asked to the medicine actually being
                handed over. Read the usual wait rather than the average: one
                long weekend drags a mean past two days."
          icon={<Clock size={18} />}
          to="/repeats"
          dataset="request-turnaround"
          params={{ days }}
          nothing={asked && !asked.turnaround.in_hand_of
            ? asked.turnaround.said
            : undefined}
        >
          <Stat ready={!!asked} wide="6ch" label="Usually answered within"
                value={asked?.turnaround.answered_median_hours !== null
                  && asked?.turnaround.answered_median_hours !== undefined
                  ? `${asked.turnaround.answered_median_hours}h` : null} />
          <Stat ready={!!asked} wide="6ch" label="Usually in hand within"
                value={asked?.turnaround.in_hand_median_hours !== null
                  && asked?.turnaround.in_hand_median_hours !== undefined
                  ? `${asked.turnaround.in_hand_median_hours}h` : null} />
          <Stat ready={!!asked} wide="5ch" label="Measured over"
                value={asked?.turnaround.in_hand_of ?? 0} />
        </Tracker>

        {/* ------------------------------------------------ spent against taken */}
        <Tracker
          title="Spent, against taken"
          grade={spendGrade}
          says="Running costs against what came in"
          what="Every expense account with something posted to it, against
                what came through the till over the same window."
          icon={<Scales size={18} />}
          to="/expenses"
          dataset="expenses-vs-sales"
          params={{ days }}
          nothing={spend && !spend.recorded ? spend.said : undefined}
        >
          <Stat ready={!!spend} wide="9ch" label="Taken"
                value={spend ? money(spend.sales) : 0} />
          <Stat ready={!!spend} wide="9ch" label="Spent on running it"
                value={spend ? money(spend.operating_expenses) : 0} />
          <Stat ready={!!spend} wide="5ch" label="Share of the till"
                value={spend?.expense_rate !== null && spend?.expense_rate !== undefined
                  ? `${spend.expense_rate}%` : null} />
          <Stat ready={!!spend} wide="9ch" label="Left after expenses"
                value={spend ? money(spend.net_profit) : 0} />
        </Tracker>

        {/* ------------------------------------------------------- the drawers */}
        <Tracker
          title="What the drawers are out by"
          grade={drawersGrade}
          says="Every counted drawer, over and short"
          what="Every counted drawer in the group. Over and short are never
                netted: forty over at one till and forty short at another is
                two mistakes worth eighty dollars."
          icon={<Vault size={18} />}
          to="/shifts"
          dataset="cashup-variance"
          params={{ days }}
          nothing={card && !counted
            ? "No drawer has been counted in this window, so nothing here "
              + "says the money is right - only that nobody has checked."
            : undefined}
        >
          <Stat ready={!!card} wide="9ch" label="Out by, either way"
                value={money(outBy)} />
          <Stat ready={!!card} wide="9ch" label="Over" value={money(over)} />
          <Stat ready={!!card} wide="9ch" label="Short" value={money(short)} />
          <Stat ready={!!card} wide="5ch" label="Drawers counted"
                value={counted} />
        </Tracker>

        {/* ------------------------------------------------- months before us */}
        <Tracker
          title="Months from the old system"
          says="Headline months this software did not see"
          what="Headline figures for months this software did not measure.
                They draw beside a measured month and are never mixed with
                one."
          icon={<Receipt size={18} />}
          to="/targets"
          dataset="historic-months"
          nothing="Headline figures for months this software did not measure.
                   Load them from the old system's export under Targets and
                   month end; they draw beside a measured month and are never
                   mixed with one."
        >
          <></>
        </Tracker>

        <Tracker
          title="Stock movement by branch"
          says="What moved, what earned, what sat still"
          what="What moved through each shop, and what is sitting still. The
                buying conversation."
          icon={<Package size={18} />}
          to="/stock-performance"
          dataset="branch-movement"
          params={{ days }}
          foot={moved?.headline}
        >
          <Stat ready={!!moved} wide="4ch" label="Branches measured"
                value={moved?.branches?.length ?? 0} />
        </Tracker>
      </div>
    </>
  );
}
