/** Which parts of the shop have not been counted, oldest first.
 *
 *  THE SCREEN THIS PRODUCT DID NOT HAVE, and the reason stock taking quietly
 *  fails in pharmacies that genuinely mean to do it.
 *
 *  Everything about counting here was about the count in progress. Nothing
 *  anywhere said which shelves had been missed. So what happens - and nobody
 *  decides it, it is just what happens when "do a stock take" is one button -
 *  is that the front shop gets counted every month, because it is easy, well
 *  lit and in neat rows, and the back of the dispensary has not been counted
 *  since the shop opened. The evidence existed the whole time, as a list of
 *  past takes nobody was ever going to cross-reference against the shelves.
 *
 *  So this is not a report. It is the first step of the job: the top of this
 *  list is what to count next, and every row opens a count already scoped to
 *  it. Oldest and never-counted first, because that ordering IS the decision.
 *
 *  THREE STATES, AND THE MIDDLE ONE IS THE DANGEROUS ONE:
 *
 *    never counted    honest, and the top of the list.
 *    part counted     THE WORST. The paperwork says the shelf was done, and
 *                     nobody goes back to a shelf that has been signed off.
 *    counted          with how long ago, in words.
 */
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowRight, Warning } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { Figure, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { COUNT_TABS } from "../countTabs";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";

interface Group {
  group: string; label: string;
  lines: number; counted_lines: number;
  last_counted: string; days_since: number | null;
  says: string; never: boolean; partial: boolean;
}
interface Answer {
  by: string; groups: Group[]; never: number; stale: number;
  nothing: string;
}

/** How long is too long.
 *
 *  Not a setting, and deliberately not. This is only used to colour a row and
 *  to count how many are overdue; a pharmacy that counts on a different cycle
 *  still reads the same list in the same order, because the ORDER is the
 *  advice and the colour is only emphasis.
 */
const STALE_DAYS = 90;

export default function StockTakeCoverage() {
  const [data, setData] = useState<Answer | null>(null);
  const [loading, setLoading] = useState(true);
  const [params, setParams] = useSearchParams();
  const by = params.get("by") === "category" ? "category" : "bin";
  const toast = useToast();
  const go = useNavigate();

  useEffect(() => {
    setLoading(true);
    api.get<Answer>(`/api/stock-takes/coverage?by=${by}`)
      .then(setData)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [by]);

  const unit = by === "bin" ? "shelf" : "department";

  return (
    <>
      <PageHead
        title="What to count next"
        hint="How long since each part of the shop was actually counted"
        count={<Figure ready={!loading} w="12ch">
          {!loading && data && (data.never
            ? `${data.never} never counted`
            : data.stale ? `${data.stale} overdue` : "all counted")}
        </Figure>}
      />
      <SectionNav tabs={COUNT_TABS} end="/stock-take" />

      <div className="dt-filters">
        <span className="filter-dim">
          <Select
            value={by}
            onChange={(v) => {
              const next = new URLSearchParams(params);
              if (v === "category") next.set("by", v); else next.delete("by");
              setParams(next, { replace: true });
            }}
            ariaLabel="Grouped by"
            options={[
              { value: "bin", label: "by shelf" },
              { value: "category", label: "by department" },
            ]}
          />
        </span>
        <span className="muted dt-count">
          Oldest first, because the top of this list is what to count next
          {" "}
          <InfoHint label="Why this screen exists">
            A count that has to be chosen by a person gets chosen by how easy
            it is to walk, so the front shop is counted every month and the
            back of the dispensary is never counted at all. Nobody decides
            that. This orders the shop by how long it has been ignored, so the
            decision is already made by the time anybody reads it.
          </InfoHint>
        </span>
      </div>

      {data && (data.never > 0 || data.stale > 0) && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            {data.never > 0 && (
              <><b>{data.never}</b> {data.never === 1 ? `${unit} has` : `${unit}s have`}
                {" "}never been counted</>
            )}
            {data.never > 0 && data.stale > 0 && ", and "}
            {data.stale > 0 && (
              <><b>{data.stale}</b> {data.stale === 1 ? "has" : "have"} not been
                {" "}counted in {STALE_DAYS} days</>
            )}
            . Start at the top: every row here opens a count already scoped to
            it, so choosing what to count is not a decision anybody has to
            make.
          </span>
        </p>
      )}

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>{by === "bin" ? "Shelf" : "Department"}</Th>
              <Th className="num">Lines on it</Th>
              <Th className="num">Ever counted</Th>
              <Th>Last counted</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {loading && !data && <GhostTableRows cols={5} rows={8} />}
            {data?.groups.map((g) => (
              <tr key={g.label}
                  className={g.never ? "is-off" : g.partial ? "is-off" : ""}>
                <td><b>{g.label}</b></td>
                <td className="num">{g.lines}</td>
                <td className="num">
                  {/* NEVER A DASH, and never a bare nought either. "0 of 48"
                      is a fact; a blank cell is a question. */}
                  {g.counted_lines
                    ? <>{g.counted_lines} of {g.lines}</>
                    : <span className="muted">none of them</span>}
                </td>
                <td>
                  <span className={g.never ? "tone-danger"
                    : (g.days_since ?? 0) > STALE_DAYS ? "tone-warn" : ""}>
                    {g.says}
                  </span>
                  {/* THE STATE WORTH SHOUTING ABOUT. A part-counted shelf
                      reads as done on the paperwork, and nobody walks back to
                      a shelf that has been signed off. */}
                  {g.partial && (
                    <div className="muted sub">
                      Part counted only: {g.lines - g.counted_lines} line(s) on
                      this {unit} have never been counted, while the count that
                      covered it was closed as done.
                    </div>
                  )}
                </td>
                <td className="actions">
                  <button
                    className="btn small"
                    onClick={() => {
                      /* STRAIGHT INTO A SCOPED COUNT. The decision this
                         screen exists to support is "count that one", and
                         making somebody then re-type which shelf into a form
                         on another page is how a good list becomes a report
                         nobody acts on. */
                      const q = new URLSearchParams();
                      q.set(by === "bin" ? "bin" : "category", g.group);
                      go(`/stock-take?${q.toString()}`);
                    }}
                  >
                    Count this <ArrowRight size={12} weight="bold" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data?.nothing && <p className="alert">{data.nothing}</p>}
      {data && !data.nothing && data.groups.length > 0
        && data.never === 0 && data.stale === 0 && (
        <p className="alert">
          Every {unit} in the shop has been counted within the last
          {" "}{STALE_DAYS} days. That is unusual and worth knowing.
        </p>
      )}
    </>
  );
}
