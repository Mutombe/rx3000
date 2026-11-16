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
  ArrowClockwise, ArrowSquareOut, ChartBar, ChartLineUp, Package, Users,
} from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import ExportButton, { Dataset } from "../components/ExportButton";
import { Figure } from "../components/Skeleton";
import PageHead from "../components/PageHead";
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
  what: string;
  icon: JSX.Element;
  to: string;
  dataset: Dataset;
  params?: Record<string, string | undefined>;
  children: React.ReactNode;
  /** Said instead of the figures where the tracker has nothing to measure. */
  nothing?: string;
}

function Tracker({ title, what, icon, to, dataset, params, children,
                   nothing }: CardProps) {
  return (
    <div className="card perf-card">
      <div className="perf-card-head">
        <h3>{icon} {title}</h3>
        <p className="muted">{what}</p>
      </div>
      {nothing
        ? <p className="perf-nothing muted">{nothing}</p>
        : <div className="wc-bands">{children}</div>}
      <div className="perf-card-foot">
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

export default function Performance() {
  const [days, setDays] = useState("30");
  const [month] = useState(thisMonth());
  const [spinning, setSpinning] = useState(false);
  const [error, setError] = useState("");

  const [dispensary, setDispensary] = useState<DispensaryMonth | null>(null);
  const [card, setCard] = useState<ScorecardSaid | null>(null);
  const [moved, setMoved] = useState<MovementSaid | null>(null);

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
            <button className="btn secondary" onClick={load}>
              <ArrowClockwise size={15} className={spinning ? "spin" : ""} />
              {" "}Refresh
            </button>
          </>
        }
      />

      {error && <div className="alert error">{error}</div>}

      <div className="perf-grid">
        <Tracker
          title="The dispensary, this month"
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

        <Tracker
          title="Stock movement by branch"
          what="What moved through each shop, and what is sitting still. The
                buying conversation."
          icon={<Package size={18} />}
          to="/stock-performance"
          dataset="branch-movement"
          params={{ days }}
        >
          <Stat ready={!!moved} wide="4ch" label="Branches measured"
                value={moved?.branches?.length ?? 0} />
          <Stat ready={!!moved} wide="18ch" label="What it says"
                value={moved?.headline || null} />
        </Tracker>
      </div>
    </>
  );
}
