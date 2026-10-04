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
 *
 * THE TOKEN IS NOT IN THE URL ANY MORE. This was `round/[token]` and the
 * driver got here by pasting a signed link out of a WhatsApp group, which put
 * a live credential into the navigation history of a shared phone. They sign
 * in with their number and four digits now, like everybody else, and the
 * credential lives in the keystore where the other three live. See
 * lib/who.tsx.
 */
import * as Location from "expo-location";
import { useRouter } from "expo-router";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";

import { driver, type Fix, type RoundMap } from "@rx5000/api";
import {
  Body,
  Bone,
  BoneCard,
  Button,
  Card,
  Field,
  Nothing,
  Page,
  Section,
  Small,
  Title,
  Trouble,
  radius,
  space,
  useColours,
} from "@rx5000/ui";
import { MapPin, MapTrifold, NavigationArrow, Phone } from "phosphor-react-native";
// Straight from its own module, not the shared entry point: it carries a
// native dependency and only this app declares one. See packages/ui/src/index.
import { Map, type Pin } from "@rx5000/ui/Map";

import { useLoad } from "../lib/useLoad";
import { useDriver } from "../lib/who";

/** How often to take a fix. Thirty seconds is a street at delivery speed. */
const EVERY_MS = 30_000;
/** And how far, so a van crawling in traffic is not pinging on every metre. */
const EVERY_M = 40;

export default function Round() {
  const { keys, ready, signOut } = useDriver();
  const router = useRouter();
  const c = useColours();
  const token = keys?.token ?? null;
  const pass = keys?.pass ?? null;
  const [said, setSaid] = useState<string | null>(null);
  const [tracking, setTracking] = useState(false);
  const [held, setHeld] = useState(0);

  //: Fixes taken but not yet accepted by the server. Lives in a ref because
  //: losing them on a re-render is the whole thing this is trying to prevent.
  const queue = useRef<Fix[]>([]);
  const watcher = useRef<Location.LocationSubscription | null>(null);

  const {
    data: round,
    loading,
    refreshing,
    error,
    refresh,
    reload,
  } = useLoad<RoundMap>(() => driver.map(token!, pass), [token, pass], {
    enabled: !!token,
    // Sixteen hours, and then the shift is over. Said by sending them back to
    // the door rather than by a refusal they can do nothing with.
    onExpired: () => {
      signOut();
      router.replace("/work");
    },
  });

  /** Hand over whatever is queued. Keeps it on failure rather than dropping. */
  const flush = useCallback(async () => {
    if (!token || queue.current.length === 0) return;
    const sending = queue.current.slice();
    try {
      await driver.pings(token, sending, pass);
      queue.current = queue.current.slice(sending.length);
      setHeld(queue.current.length);
      // Quiet: the line on the map grows, and the screen does not blink
      // while a driver is looking at it.
      reload();
    } catch {
      // Still no signal. They stay in the queue; that is what it is for.
      setHeld(queue.current.length);
    }
  }, [token, pass, reload]);

  const start = async () => {
    const { granted } = await Location.requestForegroundPermissionsAsync();
    if (!granted) {
      setSaid(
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

  const pins: Pin[] = (round?.drops ?? [])
    .filter((d) => d.lat !== null && d.lng !== null)
    .map((d) => ({
      lat: d.lat as number,
      lng: d.lng as number,
      label: `${d.waybill_number} · ${d.recipient}`,
      kind: d.status === "delivered" ? "done" : "drop",
    }));

  const left = (round?.drops ?? []).filter((d) => d.status !== "delivered");

  // The keystore read. Nothing is drawn against it for the reason the home
  // screen gives: until it lands we do not know whether this is a round or a
  // door back to the sign in screen.
  if (!ready) {
    return (
      <Page headered>
        <View />
      </Page>
    );
  }
  if (!token) {
    return (
      <Page headered>
        <Nothing says="Your shift has ended. Sign in again to open today's round." />
        <Button onPress={() => router.replace("/work")}>Sign in</Button>
      </Page>
    );
  }

  return (
    <Page headered refreshing={refreshing} onRefresh={refresh}>
      {/* The driver's own name comes back with the round, so its spot waits
          and nothing else on the screen does. */}
      {loading ? <Bone w="54%" h={22} /> : <Title>{round?.driver ?? "Your round"}</Title>}
      <Trouble says={error ?? said ?? undefined} />

      {/* THE MAP WAITS AT ITS OWN HEIGHT. A map that appears late and pushes
          the figures down the screen is the jump a skeleton exists to stop,
          so the placeholder is the size the map will be. */}
      {loading ? (
        <View
          style={{
            height: 240,
            borderRadius: radius.card,
            overflow: "hidden",
            justifyContent: "center",
            alignItems: "center",
            backgroundColor: c.tint,
            gap: space.snug,
          }}
        >
          <MapTrifold size={28} color={c.faint} />
          <Bone w="40%" h={12} />
        </View>
      ) : (
        <Map path={round?.path ?? []} pins={pins} />
      )}

      <Card tinted>
        {/* The three labels are ours and are written at once; only the figures
            beside them are read from the server. */}
        <View style={{ flexDirection: "row", gap: space.wide }}>
          {loading ? (
            <>
              <Field label="Travelled" waiting wide={54} />
              <Field label="Still out" waiting wide={26} />
              <Field label="Fixes" waiting wide={26} />
            </>
          ) : (
            <>
              <Field label="Travelled" value={`${round?.travelled_km ?? 0} km`} />
              <Field label="Still out" value={left.length} />
              <Field label="Fixes" value={round?.fixes ?? 0} />
            </>
          )}
        </View>
        {held > 0 ? (
          <Small>
            {`${held} position(s) waiting for signal. They are not lost; they go up when you have bars.`}
          </Small>
        ) : null}
      </Card>

      {/* Recording does not need the round to have arrived, so the button is
          live on the first frame. A driver pulling away should not be made to
          wait for a list to load before the line starts being drawn. */}
      <Button onPress={tracking ? stop : start} quiet={tracking}>
        {tracking ? "Stop recording my round" : "Start recording my round"}
      </Button>

      <View style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}>
        <NavigationArrow size={16} weight="bold" color={c.soft} />
        <Section>DROPS</Section>
      </View>
      {loading ? (
        <View style={{ gap: space.snug }}>
          <BoneCard lines={3} />
          <BoneCard lines={3} />
        </View>
      ) : left.length === 0 ? (
        <Nothing says="Nothing left out. Everything on this round has been signed for." />
      ) : (
        left.map((d) => (
          <Card key={d.id}>
            <Body>{d.recipient || d.waybill_number}</Body>
            <View
              style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
            >
              <MapPin size={14} color={c.faint} />
              <Small>{d.address}</Small>
            </View>
            <View
              style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
            >
              <Phone size={14} color={c.faint} />
              <Small>
                {d.status === "out" ? "Out with you" : "Waiting at the shop"}
              </Small>
            </View>
          </Card>
        ))
      )}
    </Page>
  );
}
