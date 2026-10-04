/**
 * Pharmacies: one list, every row tappable.
 *
 * ONE LIST, NOT TWO. It drew the ones that could be added with a button each,
 * and under them the rest as inert cards explaining why not. For anybody whose
 * number is on nobody's books that is a screen where nothing answers a tap,
 * which does not read as a rule. It reads as broken software.
 *
 * So: tapping one that has your number adds it; tapping one that does not says
 * so at the moment you asked, which is the only moment it is worth saying. The
 * sort order carries what two headings and two paragraphs used to.
 *
 * THE SKELETON IS THE LIST'S SHAPE. The heading is drawn on the first frame
 * because it is not waiting on anything; only the rows shimmer, and at the
 * height the rows will be, so nothing jumps when they land.
 */
import React, { useCallback, useState } from "react";
import { Buildings, CheckCircle } from "phosphor-react-native";
import { View } from "react-native";

import {
  ApiError,
  patient,
  type Holding,
  type Link,
  type PharmacyListing,
} from "@rx5000/api";
import {
  Body,
  BoneRows,
  Card,
  Page,
  Row,
  Small,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";

import { askToBeTold } from "../lib/notify";
import { useLoad } from "../lib/useLoad";
import { usePatient } from "../lib/who";

type Everything = {
  holding: Holding[];
  links: Link[];
  all: PharmacyListing[];
};

export default function Pharmacies() {
  const { token, signOut } = usePatient();
  const c = useColours();
  const [said, setSaid] = useState<string | null>(null);
  const [working, setWorking] = useState<number | null>(null);

  const { data, loading, refreshing, error, refresh, reload } =
    useLoad<Everything>(
      async () => {
        const [holding, links, all] = await Promise.all([
          patient.holding(token!),
          patient.links(token!),
          patient.pharmacies(),
        ]);
        return {
          holding: holding.pharmacies,
          links: links.links,
          all: all.pharmacies,
        };
      },
      [token],
      { enabled: !!token, onExpired: signOut },
    );

  const tap = useCallback(
    async (shop: PharmacyListing) => {
      if (!token) return;
      setSaid(null);
      setWorking(shop.id);
      const linked = data?.links.find((l) => l.pharmacy_id === shop.id);
      try {
        if (linked) {
          await patient.unlink(token, linked.id);
        } else {
          await patient.link(token, shop.id);
          const how = await askToBeTold(token);
          if (how === "on") setSaid("We will tell you when something is ready.");
        }
        reload();
      } catch (e) {
        // The commonest answer, said when it was asked for rather than as a
        // standing paragraph over a list nobody has touched yet.
        setSaid(
          e instanceof ApiError && e.status === 404
            ? `${shop.name} does not have your number. Ask them to add it.`
            : e instanceof ApiError
              ? e.message
              : String(e),
        );
      } finally {
        setWorking(null);
      }
    },
    [token, data, reload],
  );

  const linked = new Set((data?.links ?? []).map((l) => l.pharmacy_id));
  const knowsMe = new Set((data?.holding ?? []).map((h) => h.pharmacy_id));
  // Mine first, then the ones that know me, then the rest.
  const sorted = [...(data?.all ?? [])].sort((a, b) => {
    const rank = (p: PharmacyListing) =>
      linked.has(p.id) ? 0 : knowsMe.has(p.id) ? 1 : 2;
    return rank(a) - rank(b) || a.name.localeCompare(b.name);
  });

  return (
    <Page headered refreshing={refreshing} onRefresh={refresh}>
      <Trouble says={error ?? undefined} />
      {said ? (
        <Card tinted>
          <Small>{said}</Small>
        </Card>
      ) : null}

      {loading ? (
        <BoneRows rows={5} />
      ) : (
        <View style={{ gap: space.snug }}>
          {sorted.map((shop) => (
            <Row
              key={shop.id}
              icon={
                linked.has(shop.id) ? (
                  <CheckCircle size={22} weight="fill" color={c.go} />
                ) : (
                  <Buildings size={22} color={c.faint} />
                )
              }
              title={shop.name}
              note={
                linked.has(shop.id)
                  ? "Added"
                  : shop.branches[0]?.city || shop.branches[0]?.address || ""
              }
              busy={working === shop.id}
              onPress={() => tap(shop)}
            />
          ))}
        </View>
      )}

      {!loading && sorted.length === 0 ? (
        <Body soft>No pharmacies listed yet.</Body>
      ) : !loading ? (
        <Small>Tap to add. Tap again to remove.</Small>
      ) : null}
    </Page>
  );
}
