/**
 * Pharmacies: one list, every row tappable.
 *
 * WHAT THIS REPLACED, AND WHY
 *
 * Two lists with a paragraph over each: the ones that could be added, and
 * under them the rest as inert cards explaining why not. For anybody whose
 * number is on nobody's books that is a screen where NOTHING answers a tap,
 * which does not read as a rule. It reads as broken software.
 *
 * So: one list. Tapping a pharmacy that has your number adds it. Tapping one
 * that does not says so, in a sentence, at the moment you asked, which is the
 * only moment it is worth saying. Nothing is explained before it matters.
 */
import React, { useCallback, useEffect, useState } from "react";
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
  Card,
  Page,
  Row,
  Small,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";

import { askToBeTold } from "../lib/notify";
import { useSession } from "../lib/session";

export default function Pharmacies() {
  const { token, signOut } = useSession();
  const [holding, setHolding] = useState<Holding[]>([]);
  const [links, setLinks] = useState<Link[]>([]);
  const [all, setAll] = useState<PharmacyListing[]>([]);
  const [busy, setBusy] = useState(true);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setBusy(true);
    try {
      const [held, mine, directory] = await Promise.all([
        patient.holding(token),
        patient.links(token),
        patient.pharmacies(),
      ]);
      setHolding(held.pharmacies);
      setLinks(mine.links);
      setAll(directory.pharmacies);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return void signOut();
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token, signOut]);

  useEffect(() => {
    load();
  }, [load]);

  const tap = async (shop: PharmacyListing) => {
    if (!token) return;
    setSaid(null);
    setTrouble(null);

    const linked = links.find((l) => l.pharmacy_id === shop.id);
    if (linked) {
      await patient.unlink(token, linked.id).catch(() => {});
      await load();
      return;
    }
    try {
      await patient.link(token, shop.id);
      await load();
      const how = await askToBeTold(token);
      if (how === "on") setSaid("We will tell you when something is ready.");
    } catch (e) {
      // The commonest answer, and the one worth saying well: they do not have
      // this number on a record. Said when it was asked for, rather than as a
      // standing paragraph over a list nobody has touched yet.
      setSaid(
        e instanceof ApiError && e.status === 404
          ? `${shop.name} does not have your number. Ask them to add it.`
          : e instanceof ApiError
            ? e.message
            : String(e),
      );
    }
  };

  if (busy && !all.length) return <Waiting says="One moment" />;

  const linkedIds = new Set(links.map((l) => l.pharmacy_id));
  const knowsMe = new Set(holding.map((h) => h.pharmacy_id));
  // Mine first, then the ones that know me, then the rest. The order carries
  // what two headings and two paragraphs used to.
  const sorted = [...all].sort((a, b) => {
    const rank = (p: PharmacyListing) =>
      linkedIds.has(p.id) ? 0 : knowsMe.has(p.id) ? 1 : 2;
    return rank(a) - rank(b) || a.name.localeCompare(b.name);
  });

  return (
    <Page headered busy={busy} onRefresh={load}>
      <Trouble says={trouble} />
      {said ? (
        <Card tinted>
          <Small>{said}</Small>
        </Card>
      ) : null}

      <View style={{ gap: space.snug }}>
        {sorted.map((shop) => (
          <Row
            key={shop.id}
            title={shop.name}
            note={
              linkedIds.has(shop.id)
                ? "Added"
                : shop.branches[0]?.city || shop.branches[0]?.address || ""
            }
            tick={linkedIds.has(shop.id)}
            onPress={() => tap(shop)}
          />
        ))}
      </View>

      {sorted.length === 0 ? (
        <Body soft>No pharmacies listed yet.</Body>
      ) : (
        <Small>Tap to add. Tap again to remove.</Small>
      )}
    </Page>
  );
}
