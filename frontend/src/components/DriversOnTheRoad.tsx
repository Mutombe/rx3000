/**
 * Where every driver is, for the person answering the telephone.
 *
 * THE QUESTION THIS ANSWERS is the one a counter is actually asked: a patient
 * rings to ask where their parcel is. Until now the driver could see their own
 * round on their own handset and nobody at the shop could see any of it, which
 * made the tracking an app feature rather than a pharmacy one.
 *
 * ONE VAN AT A TIME. Every driver's fixes on one map in one colour is a
 * scribble; the eye can follow one line. So the list picks and the map shows
 * the picked one.
 *
 * HOW LATE THE POSITION IS, said in words beside it. "In Epworth" is worth
 * repeating to a patient; "in Epworth, forty minutes ago" is worth repeating
 * differently, and "no signal since eleven" is a different answer again. A map
 * that shows a stale pin as though it were current is the one that gets
 * somebody told the wrong thing.
 */
import { useCallback, useEffect, useState } from "react";
import { Phone } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import RoundMap, { type Drop, type Fix } from "./RoundMap";

interface Round {
  driver_id: number;
  driver: string;
  phone: string;
  vehicle: string;
  registration: string;
  travelled_km: number;
  fixes: number;
  last_seen: string | null;
  minutes_ago: number | null;
  at: Fix | null;
  path: Fix[];
  drops: Drop[];
  still_out: number;
}

interface Live {
  day: string;
  rounds: Round[];
  on_the_road: number;
  parcels_out: number;
}

/** How a position's age should be read, in the words a person would use. */
function freshness(minutes: number | null): string {
  if (minutes === null) return "no position yet";
  if (minutes < 2) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  return hours === 1 ? "an hour ago" : `${hours} hours ago`;
}

export default function DriversOnTheRoad() {
  const [live, setLive] = useState<Live | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [failed, setFailed] = useState("");

  const load = useCallback(() => {
    api
      .get<Live>("/api/deliveries/live")
      .then((d) => {
        setLive(d);
        setFailed("");
        setPicked((was) =>
          was && d.rounds.some((r) => r.driver_id === was)
            ? was
            : (d.rounds[0]?.driver_id ?? null),
        );
      })
      .catch((e) =>
        setFailed(errorText(e, "The road could not be loaded.")),
      );
  }, []);

  useEffect(() => {
    load();
    // A position that was right ten minutes ago is worse than none, because
    // it reads as current. Refreshed often enough to be worth believing.
    const timer = window.setInterval(load, 60_000);
    return () => window.clearInterval(timer);
  }, [load]);

  const on = live?.rounds.find((r) => r.driver_id === picked) ?? null;

  return (
    <section className="road">
      <header className="road-head">
        <h2>On the road</h2>
        <span className="road-counts">
          {live
            ? `${live.on_the_road} driver(s), ${live.parcels_out} parcel(s) out`
            : " "}
        </span>
        <button className="road-refresh" onClick={load} title="Refresh">
          Refresh
        </button>
      </header>

      {failed && <p className="road-bad">{failed}</p>}

      {live && live.rounds.length === 0 && (
        <p className="road-empty">
          Nobody is out. A driver appears here once they start recording their
          round, or as soon as a parcel is dispatched to them.
        </p>
      )}

      {live && live.rounds.length > 0 && (
        <div className="road-body">
          <ul className="road-list">
            {live.rounds.map((r) => (
              <li key={r.driver_id}>
                <button
                  className={r.driver_id === picked ? "on" : ""}
                  onClick={() => setPicked(r.driver_id)}
                >
                  <span className="road-who">{r.driver}</span>
                  <span className="road-meta">
                    {r.still_out} out · {r.travelled_km} km ·{" "}
                    {freshness(r.minutes_ago)}
                  </span>
                  {r.registration && (
                    <span className="road-meta">{r.registration}</span>
                  )}
                </button>
              </li>
            ))}
          </ul>

          <div className="road-map">
            {on && <RoundMap path={on.path} drops={on.drops} height={340} />}
            {on && (
              <p className="road-foot">
                {/* Who to ring, because the next thing somebody does after
                    looking at this map is telephone the driver. */}
                {on.phone ? (
                  <a href={`tel:${on.phone}`} className="road-call">
                    <Phone size={12} weight="fill" /> {on.phone}
                  </a>
                ) : null}
                <span>
                  {on.fixes === 0
                    ? "No positions today. They may not have opened the app."
                    : `${on.fixes} position(s) today`}
                </span>
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
