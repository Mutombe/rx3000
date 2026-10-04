/**
 * Home: what is due, what is waiting, and where the delivery has got to.
 *
 * ORDERED BY WHAT SOMEBODY OPENED THE APP TO FIND OUT. A repeat due this week
 * and a parcel on a van are the two reasons anybody launches this; their
 * dispensing history from March is a thing they go looking for. So the list
 * is not the record in record order, it is the few things that are live,
 * and everything else is a tap away.
 *
 * SEVERAL PHARMACIES, ONE LIST. The server returns one block per linked
 * pharmacy. A person on two pharmacies' books does not care which of them a
 * repeat is at until they have to go and collect it, so the pharmacy is said
 * on the line rather than being the thing the screen is divided by.
 */
import { useFocusEffect, useRouter } from "expo-router";
import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ApiError, patient, type Mine } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Nothing,
  Section,
  Small,
  Title,
  Trouble,
  Waiting,
  space,
  useColours,
} from "@rx5000/ui";

import { useSession } from "../lib/session";
import { stopBeingTold } from "../lib/notify";

/**
 * A line out of `patient_portal.record`.
 *
 * Deliberately loose. That function is shared with the web portal and gains a
 * field whenever the portal does; pinning every key here would mean this app
 * failed to compile because the portal added a line to a list it renders
 * perfectly well.
 */
type Loose = { [key: string]: unknown };

export default function Home() {
  const { token, signOut } = useSession();
  const router = useRouter();
  const c = useColours();
  const [mine, setMine] = useState<Mine | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!token) return;
    setBusy(true);
    setTrouble(null);
    try {
      setMine(await patient.me(token));
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token]);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  if (!mine && busy) return <Waiting says="Fetching your record" />;

  const shops = mine?.pharmacies ?? [];
  // The line and the pharmacy it came from, kept side by side rather than
  // merged. Spreading a loose record into a new object throws its index
  // signature away, and the compiler then says the keys do not exist.
  const waiting = shops.flatMap((s) =>
    ((s.record?.waiting as Loose[]) ?? []).map((line) => ({
      line,
      where: s.pharmacy,
    })),
  );
  const due = shops.flatMap((s) =>
    ((s.record?.due as Loose[]) ?? []).map((line) => ({
      line,
      where: s.pharmacy,
    })),
  );
  const deliveries = shops.flatMap((s) =>
    (s.record?.deliveries ?? []).map((d) => ({ ...d, where: s.pharmacy })),
  );

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.page }} edges={["top"]}>
      <ScrollView
        contentContainerStyle={{ padding: space.gutter, gap: space.gap }}
        refreshControl={
          <RefreshControl refreshing={busy} onRefresh={load} tintColor={c.navy} />
        }
      >
        <Title>
          {mine?.account.display_name
            ? `Hello ${mine.account.display_name}`
            : "Your medicines"}
        </Title>
        <Trouble says={trouble} />

        {shops.length === 0 ? (
          <Card tinted>
            <Body>
              You have not added a pharmacy yet. Add the one you use and your
              repeats and deliveries will show up here.
            </Body>
            <Button onPress={() => router.push("/pharmacies")}>
              Find my pharmacy
            </Button>
          </Card>
        ) : null}

        {deliveries.length > 0 ? (
          <View style={{ gap: space.snug }}>
            <Section>ON THE WAY</Section>
            {deliveries.map((d, i) => (
              <Card key={`${d.waybill_number}-${i}`}>
                <Body>{d.address || "Your delivery"}</Body>
                <Small>
                  {d.status === "out"
                    ? `Out with the driver · ${d.where}`
                    : `${d.status ?? "Being prepared"} · ${d.where}`}
                </Small>
                {d.to_collect ? (
                  <Small>{`The driver will collect $${d.to_collect}`}</Small>
                ) : null}
              </Card>
            ))}
          </View>
        ) : null}

        {due.length > 0 ? (
          <View style={{ gap: space.snug }}>
            <Section>REPEATS DUE</Section>
            {due.map((d, i) => (
              <Card key={i}>
                <Body>
                  {String(d.line.what ?? d.line.product ?? "A repeat")}
                </Body>
                <Small>{String(d.line.says ?? d.where)}</Small>
              </Card>
            ))}
          </View>
        ) : null}

        {waiting.length > 0 ? (
          <View style={{ gap: space.snug }}>
            <Section>READY TO COLLECT</Section>
            {waiting.map((w, i) => (
              <Card key={i} tinted>
                <Body>{String(w.line.what ?? "Your medicine")}</Body>
                <Small>{w.where}</Small>
              </Card>
            ))}
          </View>
        ) : null}

        {shops.length > 0 &&
        deliveries.length === 0 &&
        due.length === 0 &&
        waiting.length === 0 ? (
          <Nothing says="Nothing is due and nothing is waiting. Your scripts and what you have been dispensed are under My record." />
        ) : null}

        <View style={{ gap: space.snug, paddingTop: space.step }}>
          <Button quiet onPress={() => router.push("/record")}>
            My record
          </Button>
          <Button quiet onPress={() => router.push("/pharmacies")}>
            My pharmacies
          </Button>
          <Button
            quiet
            onPress={async () => {
              // Drop the handset first, while the session still works: the
              // next person to sign in on this phone must not be told about
              // somebody else's pharmacy.
              if (token) await stopBeingTold(token);
              await signOut();
            }}
          >
            Sign out
          </Button>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}
