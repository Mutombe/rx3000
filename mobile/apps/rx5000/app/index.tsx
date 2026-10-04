/**
 * The front door, and the patient's home behind it.
 *
 * ONE APP, SEVERAL KINDS OF PERSON, AND NO ROLE PICKER
 *
 * There is no "I am a patient / I am staff" screen, because almost everybody
 * opening this is a patient and asking them to classify themselves first is a
 * question they should never have been shown. A patient signs in and is home.
 * Work is a row at the FOOT of that home, which is where somebody who also
 * works at the pharmacy will look for it and where nobody else will notice it.
 *
 * Somebody holding both is signed in to both, and neither signs the other out.
 * See lib/who.tsx: three credentials, three compartments, three lifetimes.
 *
 * ORDERED BY WHAT SOMEBODY OPENED THE APP TO FIND OUT. A repeat due this week
 * and a parcel on a van are the two reasons anybody launches this; their
 * history from March is a tap away and not on this screen.
 */
import { useFocusEffect, useRouter } from "expo-router";
import React, { useCallback, useState } from "react";
import { View } from "react-native";

import { ApiError, patient, type Mine } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Middle,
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
import { useWho } from "../lib/who";

type Record = NonNullable<Mine["pharmacies"][number]["record"]>;

export default function Home() {
  const { held, ready, signOut } = useWho();
  const router = useRouter();
  const token = held.patient;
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
      // A dead session is not an error to read, it is a sign-in to do.
      if (e instanceof ApiError && e.status === 401) {
        return void signOut("patient");
      }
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

  if (!ready) return <Waiting says="Just a moment" />;

  // ------------------------------------------------------------- the door
  if (!token) {
    return (
      <Page scroll={false} style={{ flex: 1 }}>
        <Middle>
          <View style={{ gap: space.tight, alignItems: "center" }}>
            <Title>RX5000</Title>
            <Body soft>Your repeats, scripts and deliveries.</Body>
          </View>
          <View style={{ gap: space.step }}>
            <Button onPress={() => router.push("/sign-in")}>Sign in</Button>
            {/* Quiet, and at the bottom. The people who need it know they
                need it; everybody else should not have to read past it. */}
            <Button quiet onPress={() => router.push("/work")}>
              I work here
            </Button>
          </View>
        </Middle>
      </Page>
    );
  }

  // ------------------------------------------------------- the patient's home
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
      pharmacyId: s.pharmacy_id,
      address: s.record?.deliveries?.[0]?.address ?? "",
    })),
  );
  const waiting = across((r) => r.waiting);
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
        {/* The staff side, at the foot, where somebody who also works at the
            pharmacy will look and nobody else will notice. */}
        <Row
          title="I work here"
          note={held.scanner ? "scanner paired" : undefined}
          onPress={() => router.push("/work")}
        />
        <Row
          title="Sign out"
          onPress={async () => {
            // The handset goes first, while the session still works, so the
            // next person signing in here is not told about this one's
            // pharmacy. Only the patient compartment: a counter pairing on
            // this phone is the pharmacy's and is not ours to drop.
            if (token) await stopBeingTold(token);
            await signOut("patient");
          }}
        />
      </View>
    </Page>
  );
}
