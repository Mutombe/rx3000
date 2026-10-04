/**
 * Home: what is due, what is waiting, where the parcel is.
 *
 * ORDERED BY WHAT SOMEBODY OPENED THE APP TO FIND OUT. A repeat due this week
 * and a parcel on a van are the two reasons anybody launches this. Their
 * dispensing history from March is something they go looking for, so it is a
 * tap away and not on this screen.
 *
 * SEVERAL PHARMACIES, ONE LIST. A person on two pharmacies' books does not
 * care which one a repeat is at until they go to collect it, so the pharmacy
 * is said on the line rather than being what the screen is divided by.
 */
import { useFocusEffect, useRouter } from "expo-router";
import React, { useCallback, useState } from "react";
import { View } from "react-native";

import { ApiError, patient, type Mine } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Nothing,
  Page,
  Row,
  Section,
  Small,
  Stars,
  Title,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";

import { stopBeingTold } from "../lib/notify";
import { useSession } from "../lib/session";

type Record = NonNullable<Mine["pharmacies"][number]["record"]>;

export default function Home() {
  const { token, signOut } = useSession();
  const router = useRouter();
  const [mine, setMine] = useState<Mine | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [rated, setRated] = useState(0);

  const load = useCallback(async () => {
    if (!token) return;
    setBusy(true);
    try {
      setMine(await patient.me(token));
      setTrouble(null);
    } catch (e) {
      // A dead session is not an error to read, it is a sign-in to do. The
      // gate in _layout sends them to the door the moment the token goes.
      if (e instanceof ApiError && e.status === 401) return void signOut();
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token, signOut]);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  if (!mine && busy) return <Waiting says="One moment" />;

  const shops = mine?.pharmacies ?? [];
  /** One flat list of a kind of line, each remembering which shop it is at. */
  function across<T>(pick: (r: Record) => T[]) {
    return shops.flatMap((s) =>
      (s.record ? pick(s.record) : []).map((line) => ({
        line,
        where: s.pharmacy,
      })),
    );
  }

  const deliveries = across((r) => r.deliveries);
  const due = shops.flatMap((s) =>
    (s.record?.due ?? []).map((line) => ({
      line,
      where: s.pharmacy,
      // Carried so a tap can ask for THIS line at THIS pharmacy without the
      // next screen having to work out which is which.
      pharmacyId: s.pharmacy_id,
      address: s.record?.deliveries?.[0]?.address ?? "",
    })),
  );
  const waiting = across((r) => r.waiting);
  // The one handover worth an opinion, if there is one. The server picks it
  // and picks ONE: a screen that opens with six rating prompts is one nobody
  // answers. See patient_portal._worth_asking_about.
  const askAbout = shops
    .map((s) => ({ shop: s, review: s.record?.to_review }))
    .find((x) => x.review);
  const quiet =
    shops.length > 0 && !deliveries.length && !due.length && !waiting.length;

  return (
    <Page busy={busy} onRefresh={load}>
      <Title>
        {mine?.account.display_name
          ? `Hello ${mine.account.display_name}`
          : "Your medicines"}
      </Title>
      <Trouble says={trouble} />

      {shops.length === 0 ? (
        <Card tinted>
          <Body>Add the pharmacy you use.</Body>
          <Button onPress={() => router.push("/pharmacies")}>Find it</Button>
        </Card>
      ) : null}

      {deliveries.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Section>ON THE WAY</Section>
          {deliveries.map((d, i) => (
            <Card key={`${d.line.number}-${i}`}>
              <Body>{d.line.address || "Your delivery"}</Body>
              <Small>
                {`${d.line.status === "out" ? "With the driver" : d.line.status} · ${d.where}`}
              </Small>
              {d.line.to_collect > 0 ? (
                <Small>{`Driver collects $${d.line.to_collect}`}</Small>
              ) : null}
            </Card>
          ))}
        </View>
      ) : null}

      {due.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Section>REPEATS DUE</Section>
          {due.map((d, i) => (
            <Card key={`${d.line.product}-${i}`}>
              <Body>{d.line.product}</Body>
              <Small>
                {`${
                  d.line.overdue
                    ? `${Math.abs(d.line.days)} days late`
                    : d.line.days === 0
                      ? "Today"
                      : `In ${d.line.days} days`
                } · ${d.where}`}
              </Small>
              <Button
                onPress={() =>
                  router.push({
                    pathname: "/ask",
                    params: {
                      item: String(d.line.item_id),
                      product: d.line.product,
                      pharmacy: String(d.pharmacyId),
                      pharmacyName: d.where,
                      address: d.address,
                    },
                  })
                }
              >
                Ask for it
              </Button>
            </Card>
          ))}
        </View>
      ) : null}

      {waiting.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Section>READY TO COLLECT</Section>
          {waiting.map((w, i) => (
            <Card key={`${w.line.product}-${i}`} tinted>
              <Body>{`${w.line.product}  ${w.line.quantity}`}</Body>
              <Small>{`Waiting ${w.line.days} days · ${w.where}`}</Small>
            </Card>
          ))}
        </View>
      ) : null}

      {askAbout?.review ? (
        <Card>
          <Body>{`How was ${askAbout.review.what.slice(0, 2).join(" and ")}?`}</Body>
          <Small>
            {`${askAbout.review.how || "Dispensed"} · ${askAbout.shop.pharmacy}`}
          </Small>
          <Stars
            value={rated}
            onPick={async (n) => {
              setRated(n);
              if (!token || !askAbout.review) return;
              try {
                await patient.rate(token, {
                  pharmacy_id: askAbout.shop.pharmacy_id,
                  ids: askAbout.review.ids,
                  rating: n,
                });
                load();
              } catch {
                // Their opinion is a courtesy to us, not a task for them. A
                // failure here is not something to put in front of anybody.
              }
            }}
          />
        </Card>
      ) : null}

      {quiet ? <Nothing says="Nothing due, nothing waiting." /> : null}

      <View style={{ gap: space.snug, paddingTop: space.step }}>
        <Row title="What I asked for" onPress={() => router.push("/requests")} />
        {shops[0] ? (
          <Row
            title="Ask a pharmacist"
            onPress={() =>
              router.push({
                pathname: "/pharmacist",
                params: {
                  pharmacy: String(shops[0]!.pharmacy_id),
                  pharmacyName: shops[0]!.pharmacy,
                },
              })
            }
          />
        ) : null}
        <Row title="My record" onPress={() => router.push("/record")} />
        <Row
          title="Pharmacies"
          note={shops.length ? `${shops.length} added` : "none yet"}
          onPress={() => router.push("/pharmacies")}
        />
        <Row
          title="Sign out"
          onPress={async () => {
            // The handset goes first, while the session still works, so the
            // next person signing in here is not told about this one's
            // pharmacy.
            if (token) await stopBeingTold(token);
            await signOut();
          }}
        />
      </View>
    </Page>
  );
}
