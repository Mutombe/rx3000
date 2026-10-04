/**
 * Finding your pharmacy, and adding it.
 *
 * TWO LISTS, AND THE ORDER MATTERS. First the pharmacies that already have
 * this number on a patient record, because that is one tap and it works. Only
 * under it, the rest of the directory, which cannot be added from here and
 * says why.
 *
 * The second list exists because the commonest failure is a pharmacy whose
 * record has an old number or none, and a screen that simply does not list
 * them leaves the person believing their pharmacy is not on the system at
 * all. Showing it, greyed, with the one sentence that fixes it, is the
 * difference between a dead end and an errand.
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
  Button,
  Card,
  Page,
  Section,
  Small,
  Title,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";

import { useSession } from "../lib/session";
import { askToBeTold } from "../lib/notify";

export default function Pharmacies() {
  const { token } = useSession();
  const [holding, setHolding] = useState<Holding[]>([]);
  const [links, setLinks] = useState<Link[]>([]);
  const [all, setAll] = useState<PharmacyListing[]>([]);
  const [busy, setBusy] = useState(true);
  const [working, setWorking] = useState<number | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [told, setTold] = useState<string | null>(null);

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
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  const add = async (id: number) => {
    if (!token) return;
    setWorking(id);
    setTrouble(null);
    try {
      await patient.link(token, id);
      await load();
      // ASKED HERE, not at launch. The person has just added their pharmacy,
      // so what notifications are for is obvious; a prompt on first open is
      // the one people decline, and a declined prompt does not come back.
      const how = await askToBeTold(token);
      if (how === "on") {
        setTold("We will tell you when a repeat is due or a delivery is on its way.");
      } else if (how === "declined") {
        setTold("Notifications are off. You can turn them on in your phone's settings.");
      }
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setWorking(null);
    }
  };

  const remove = async (id: number) => {
    if (!token) return;
    setWorking(id);
    try {
      await patient.unlink(token, id);
      await load();
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setWorking(null);
    }
  };

  if (busy) return <Waiting says="Looking for your pharmacies" />;

  const linkedIds = new Set(links.map((l) => l.pharmacy_id));
  const offerable = holding.filter((h) => !linkedIds.has(h.pharmacy_id));
  const elsewhere = all.filter(
    (p) => !linkedIds.has(p.id) && !holding.some((h) => h.pharmacy_id === p.id),
  );

  return (
    <Page>
      <Title>My pharmacies</Title>
      <Trouble says={trouble} />
      {told ? (
        <Card tinted>
          <Small>{told}</Small>
        </Card>
      ) : null}

      {links.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Section>ADDED</Section>
          {links.map((l) => (
            <Card key={l.id}>
              <Body>{l.pharmacy}</Body>
              <Button
                quiet
                busy={working === l.id}
                onPress={() => remove(l.id)}
              >
                Remove
              </Button>
            </Card>
          ))}
        </View>
      ) : null}

      {offerable.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Section>THESE HAVE YOUR NUMBER</Section>
          {offerable.map((h) => (
            <Card key={h.pharmacy_id} tinted>
              <Body>{h.name}</Body>
              <Button
                busy={working === h.pharmacy_id}
                onPress={() => add(h.pharmacy_id)}
              >
                Add this pharmacy
              </Button>
            </Card>
          ))}
        </View>
      ) : null}

      {elsewhere.length > 0 ? (
        <View style={{ gap: space.snug }}>
          <Section>EVERYWHERE ELSE</Section>
          <Small>
            These do not have this mobile number on a patient record, so they
            cannot be added from here. Give it to them next time you are in
            and they will show up above.
          </Small>
          {elsewhere.map((p) => (
            <Card key={p.id}>
              <Body soft>{p.name}</Body>
              {p.branches[0] ? (
                <Small>
                  {[p.branches[0].address, p.branches[0].city]
                    .filter(Boolean)
                    .join(", ")}
                </Small>
              ) : null}
            </Card>
          ))}
        </View>
      ) : null}
    </Page>
  );
}
