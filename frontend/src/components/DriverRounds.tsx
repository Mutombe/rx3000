/**
 * What a driver has actually done, a day at a time, with the line they drove.
 *
 * WHY A DAY IS THE UNIT. A round is a day. Not a shift, which nothing in this
 * system records, and not a waybill, which is one parcel out of thirty. "How
 * was Tuesday" is the question a manager asks and the one a driver is asked
 * back, so Tuesday is the row.
 *
 * THE DISTANCE IS ONLY WHAT WAS RECORDED, and the number of fixes is printed
 * beside it saying so. A driver who did not open the app, or whose handset
 * spent the afternoon in a pocket with no signal, has fewer fixes and a
 * smaller figure. Presented as a fuel bill it would be an accusation; printed
 * with its own evidence beside it, it is a measurement.
 *
 * A day with nothing on it is not a row. A list padded with zeros for every
 * Sunday is a list nobody scrolls.
 */
import { useCallback, useEffect, useState } from "react";

import { api, errorText, fmtDate } from "../api";
import RoundMap, { type Drop, type Fix } from "./RoundMap";

interface Day {
  day: string;
  travelled_km: number;
  fixes: number;
  drops: number;
  delivered: number;
  failed: number;
  signed: number;
  collected: number;
  first: string | null;
  last: string | null;
}

interface History {
  driver: string;
  driver_id: number;
  days: Day[];
  totals: {
    travelled_km: number;
    delivered: number;
    failed: number;
    days_out: number;
  };
}

interface Round {
  day: string;
  path: Fix[];
  drops: Drop[];
  travelled_km: number;
  fixes: number;
}

export default function DriverRounds({ driverId }: { driverId: number }) {
  const [history, setHistory] = useState<History | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [round, setRound] = useState<Round | null>(null);
  const [failed, setFailed] = useState("");

  const load = useCallback(() => {
    api
      .get<History>(`/api/drivers/${driverId}/history?days=60`)
      .then((h) => {
        setHistory(h);
        setFailed("");
      })
      .catch((e) => setFailed(errorText(e, "The rounds could not be read.")));
  }, [driverId]);

  useEffect(() => {
    load();
  }, [load]);

  // The map is fetched only for the day somebody opened. Sixty days of fixes
  // in one response would be a megabyte to draw one line from.
  useEffect(() => {
    if (!open) {
      setRound(null);
      return;
    }
    api
      .get<Round>(`/api/drivers/${driverId}/round?day=${open}`)
      .then(setRound)
      .catch((e) => setFailed(errorText(e, "That day could not be drawn.")));
  }, [driverId, open]);

  if (failed) return <p className="road-bad">{failed}</p>;

  return (
    <section className="rounds">
      <header className="rounds-head">
        <h3>Rounds</h3>
        {history && (
          <span className="rounds-totals">
            {history.totals.days_out} day(s) out ·{" "}
            {history.totals.travelled_km} km · {history.totals.delivered}{" "}
            delivered
            {history.totals.failed > 0 && ` · ${history.totals.failed} failed`}
          </span>
        )}
      </header>

      {history && history.days.length === 0 && (
        <p data-said className="rounds-empty">
          No rounds recorded. Positions appear once a driver records a round
          from the staff app.
        </p>
      )}

      <ul className="rounds-list">
        {history?.days.map((d) => (
          <li key={d.day}>
            <button
              className={d.day === open ? "on" : ""}
              onClick={() => setOpen(d.day === open ? null : d.day)}
            >
              <span className="rounds-when">{fmtDate(d.day)}</span>
              <span className="rounds-meta">
                {d.delivered} of {d.drops} delivered
                {d.failed > 0 && `, ${d.failed} failed`}
              </span>
              <span className="rounds-meta">
                {/* The figure and its evidence together, always. */}
                {d.travelled_km} km from {d.fixes} position(s)
                {d.collected > 0 && ` · $${d.collected} collected`}
              </span>
            </button>

            {d.day === open && round && (
              <div className="rounds-map">
                <RoundMap path={round.path} drops={round.drops} height={280} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
