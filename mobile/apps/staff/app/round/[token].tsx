/**
 * A driver's round: the drops, the line they have driven, and the distance.
 *
 * WHY THE FIXES ARE KEPT ON THE HANDSET AND SENT IN BATCHES
 *
 * Half of every round in this country has no signal. A screen that posts each
 * position as it is taken loses every one taken in a dip, which is most of
 * them, and the line comes back as a dotted scatter of the places that
 * happened to have bars. So positions go into a queue here and the queue is
 * handed over whenever a call succeeds; the server takes them late and orders
 * them by the device clock. See services/driver_track.py.
 *
 * WHILE IN USE, NOT ALWAYS. The watcher runs while this screen is open and
 * stops when it is not. A driver's round is drawn while they are driving it
 * with the app in front of them; following a person's handset after they have
 * shut the app is a different thing to ask for.
 */
import * as Location from "expo-location";
import { useLocalSearchParams } from "expo-router";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";

import { ApiError, driver, type Fix, type RoundMap } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Field,
  Nothing,
  Page,
  Section,
  Small,
  Title,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";
// Straight from its own module, not the shared entry point: it carries a
// native dependency and only this app declares one. See packages/ui/src/index.
import { Map, type Pin } from "@rx5000/ui/Map";

/** How often to take a fix. Thirty seconds is a street at delivery speed. */
const EVERY_MS = 30_000;
/** And how far, so a van crawling in traffic is not pinging on every metre. */
const EVERY_M = 40;

export default function Round() {
  const { token } = useLocalSearchParams<{ token: string }>();
  const [round, setRound] = useState<RoundMap | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [tracking, setTracking] = useState(false);
  const [held, setHeld] = useState(0);

  //: Fixes taken but not yet accepted by the server. Lives in a ref because
  //: losing them on a re-render is the whole thing this is trying to prevent.
  const queue = useRef<Fix[]>([]);
  const watcher = useRef<Location.LocationSubscription | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setRound(await driver.map(token));
      setTrouble(null);
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  /** Hand over whatever is queued. Keeps it on failure rather than dropping. */
  const flush = useCallback(async () => {
    if (!token || queue.current.length === 0) return;
    const sending = queue.current.slice();
    try {
      await driver.pings(token, sending);
      queue.current = queue.current.slice(sending.length);
      setHeld(queue.current.length);
      load();
    } catch {
      // Still no signal. They stay in the queue; that is what it is for.
      setHeld(queue.current.length);
    }
  }, [token, load]);

  const start = async () => {
    const { granted } = await Location.requestForegroundPermissionsAsync();
    if (!granted) {
      setTrouble(
        "Without location the shop cannot tell a patient where their parcel " +
          "is. You can still deliver and sign off as normal.",
      );
      return;
    }
    watcher.current = await Location.watchPositionAsync(
      {
        accuracy: Location.Accuracy.Balanced,
        timeInterval: EVERY_MS,
        distanceInterval: EVERY_M,
      },
      (where) => {
        queue.current.push({
          latitude: where.coords.latitude,
          longitude: where.coords.longitude,
          accuracy_m: where.coords.accuracy,
          at: new Date(where.timestamp).toISOString(),
        });
        setHeld(queue.current.length);
        if (queue.current.length >= 5) flush();
      },
    );
    setTracking(true);
  };

  const stop = useCallback(async () => {
    watcher.current?.remove();
    watcher.current = null;
    setTracking(false);
    await flush();
  }, [flush]);

  // Leaving the screen stops the watcher. Said once, here, so no code path
  // can leave a handset reporting its position to a screen nobody is on.
  useEffect(() => () => void watcher.current?.remove(), []);

  if (busy) return <Waiting says="Opening your round" />;

  const pins: Pin[] = (round?.drops ?? [])
    .filter((d) => d.lat !== null && d.lng !== null)
    .map((d) => ({
      lat: d.lat as number,
      lng: d.lng as number,
      label: `${d.waybill_number} · ${d.recipient}`,
      kind: d.status === "delivered" ? "done" : "drop",
    }));

  const left = (round?.drops ?? []).filter((d) => d.status !== "delivered");

  return (
    <Page>
      <Title>{round?.driver ?? "Your round"}</Title>
      <Trouble says={trouble} />

      <Map path={round?.path ?? []} pins={pins} />

      <Card tinted>
        <View style={{ flexDirection: "row", gap: space.wide }}>
          <Field label="Travelled" value={`${round?.travelled_km ?? 0} km`} />
          <Field label="Still out" value={left.length} />
          <Field label="Fixes" value={round?.fixes ?? 0} />
        </View>
        {held > 0 ? (
          <Small>
            {`${held} position(s) waiting for signal. They are not lost; they go up when you have bars.`}
          </Small>
        ) : null}
      </Card>

      <Button onPress={tracking ? stop : start} quiet={tracking}>
        {tracking ? "Stop recording my round" : "Start recording my round"}
      </Button>

      <Section>DROPS</Section>
      {left.length === 0 ? (
        <Nothing says="Nothing left out. Everything on this round has been signed for." />
      ) : (
        left.map((d) => (
          <Card key={d.id}>
            <Body>{d.recipient || d.waybill_number}</Body>
            <Small>{d.address}</Small>
            <Small>
              {d.status === "out" ? "Out with you" : "Waiting at the shop"}
            </Small>
          </Card>
        ))
      )}
    </Page>
  );
}
