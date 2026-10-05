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
 *
 * WHAT WAITS AND WHAT DOES NOT, which is the rule this screen used to break.
 * The greeting, the counts and the three lists are read from the server, so
 * those spots and only those spots shimmer at the size they will be. The menu
 * at the foot is this app's own structure: it is drawn on the first frame,
 * fully tappable, before any reply arrives, because none of it is waiting on
 * one. The screen never greys itself out and never jumps.
 */
import { useFocusEffect, useRouter } from "expo-router";
import React, { useCallback, useState } from "react";
import { View } from "react-native";

import { patient, type Mine } from "@rx5000/api";
import {
  Avatar,
  Body,
  Bone,
  BoneCard,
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
  space,
  useColours,
} from "@rx5000/ui";
import {
  ChatCircleText,
  ClipboardText,
  Heartbeat,
  Package,
  Pill,
  SignOut,
  Storefront,
  Wrench,
} from "phosphor-react-native";

import { Wordmark } from "../lib/Wordmark";
import { stopBeingTold } from "../lib/notify";
import { useLoad } from "../lib/useLoad";
import { useWho } from "../lib/who";

type Record = NonNullable<Mine["pharmacies"][number]["record"]>;

export default function Home() {
  const { held, ready, signOut } = useWho();
  const router = useRouter();
  const c = useColours();
  const token = held.patient;
  const [rated, setRated] = useState(0);

  const { data: mine, loading, refreshing, error, refresh, reload } =
    useLoad<Mine>(() => patient.me(token!), [token], {
      enabled: !!token,
      onExpired: () => signOut("patient"),
    });

  // Read again when the screen comes back, because a repeat may have been
  // asked for on another screen and this is where it stops being due. Quiet:
  // what is on screen stays on screen while it happens.
  useFocusEffect(
    useCallback(() => {
      if (token) reload();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [token]),
  );

  // ------------------------------------------------------------- the door
  // The keystore read is milliseconds and nothing is drawn against it, because
  // until it lands we do not know WHICH screen this is: a door and a home are
  // not the same shape and a skeleton of the wrong one would be a worse lie
  // than a blank page.
  if (!ready)
    return (
      <Page scroll={false} style={{ flex: 1 }}>
        <View />
      </Page>
    );

  if (!token) {
    return (
      <Page scroll={false} style={{ flex: 1 }}>
        <Middle>
          <View style={{ gap: space.step, alignItems: "center" }}>
            <Wordmark />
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
    !loading &&
    shops.length > 0 &&
    !deliveries.length &&
    !due.length &&
    !waiting.length;

  const named = mine?.account.display_name ?? "";

  return (
    <Page refreshing={refreshing} onRefresh={refresh}>
      {/* The greeting is a fetched value, so the name's spot waits and the
          rest of the line does not. */}
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.step }}>
        {loading ? (
          <Bone w={44} h={44} round={22} />
        ) : (
          <Avatar seed={named || "rx5000"} size={44} />
        )}
        <View style={{ flex: 1, gap: 4 }}>
          {loading ? (
            <Bone w="56%" h={22} />
          ) : (
            <Title>{named ? `Hello ${named}` : "Your medicines"}</Title>
          )}
        </View>
      </View>

      <Trouble says={error ?? undefined} />

      {/* Three lists come back in one reply, so one shape stands in for all
          three at the height a card actually is. */}
      {loading ? (
        <View style={{ gap: space.snug }}>
          <BoneCard lines={3} />
          <BoneCard lines={2} />
        </View>
      ) : null}

      {!loading && shops.length === 0 ? (
        <Card tinted>
          <Button onPress={() => router.push("/pharmacies")}>
            Add your pharmacy
          </Button>
        </Card>
      ) : null}

      {deliveries.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Heading icon={<Package size={16} weight="bold" color={c.soft} />}>
            ON THE WAY
          </Heading>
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
          <Heading icon={<Pill size={16} weight="bold" color={c.soft} />}>
            REPEATS DUE
          </Heading>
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
          <Heading
            icon={<Storefront size={16} weight="bold" color={c.soft} />}
          >
            READY TO COLLECT
          </Heading>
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
                reload();
              } catch {
                // Their opinion is a courtesy to us, not a task for them. A
                // failure here is not something to put in front of anybody.
              }
            }}
          />
        </Card>
      ) : null}

      {quiet ? <Nothing says="Nothing due." /> : null}

      {/* THE MENU IS NOT WAITING ON ANYTHING, so it is drawn and tappable on
          the first frame. Only the counts in the notes are fetched, and a
          count that is not known yet is simply not written. */}
      <View style={{ gap: space.snug, paddingTop: space.step }}>
        <Row
          icon={<ClipboardText size={22} color={c.navy} />}
          title="What I asked for"
          onPress={() => router.push("/requests")}
        />
        <Row
          icon={<ChatCircleText size={22} color={c.navy} />}
          title="Ask a pharmacist"
          note={shops[0] ? shops[0].pharmacy : undefined}
          onPress={() =>
            // Without a pharmacy there is nobody to ask, so the tap goes
            // where it can be fixed rather than nowhere at all.
            shops[0]
              ? router.push({
                  pathname: "/pharmacist",
                  params: {
                    pharmacy: String(shops[0].pharmacy_id),
                    pharmacyName: shops[0].pharmacy,
                  },
                })
              : router.push("/pharmacies")
          }
        />
        <Row
          icon={<Heartbeat size={22} color={c.navy} />}
          title="My record"
          onPress={() => router.push("/record")}
        />
        <Row
          icon={<Storefront size={22} color={c.navy} />}
          title="Pharmacies"
          note={loading ? undefined : shops.length ? `${shops.length} added` : "none yet"}
          onPress={() => router.push("/pharmacies")}
        />
        {/* The staff side, at the foot, where somebody who also works at the
            pharmacy will look and nobody else will notice. */}
        <Row
          icon={<Wrench size={22} color={c.soft} />}
          title="I work here"
          note={held.scanner ? "scanner paired" : undefined}
          onPress={() => router.push("/work")}
        />
        <Row
          icon={<SignOut size={22} color={c.soft} />}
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

/** A section label with its mark beside it. Never waits: it is a label. */
function Heading({
  icon,
  children,
}: {
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}>
      {icon}
      <Section>{children}</Section>
    </View>
  );
}
