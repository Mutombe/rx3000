/**
 * Asking for a repeat: collect or have it brought.
 *
 * ONE DECISION ON ONE SCREEN. The only thing the pharmacy cannot work out for
 * itself is whether this one is being collected or delivered, so that is the
 * only thing asked. Everything else, which patient, which line, which
 * pharmacy, came off the row that was tapped.
 *
 * The address is shown rather than asked for, pre-filled from the record, and
 * editable. Most of the time it is right and nobody touches it; when it is
 * wrong, the moment somebody is arranging a delivery is exactly when they know.
 */
import { useLocalSearchParams, useRouter } from "expo-router";
import React, { useState } from "react";
import { View } from "react-native";

import { ApiError, patient } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Input,
  Page,
  Small,
  Title,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import { MapPin, Pill, Storefront, Truck } from "phosphor-react-native";

import { usePatient } from "../lib/who";

export default function Ask() {
  const { token } = usePatient();
  const router = useRouter();
  const c = useColours();
  const { item, product, pharmacy, pharmacyName, address } =
    useLocalSearchParams<{
      item: string;
      product: string;
      pharmacy: string;
      pharmacyName: string;
      address?: string;
    }>();

  const [want, setWant] = useState<"collect" | "deliver">("collect");
  const [to, setTo] = useState(address ?? "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);

  const send = async () => {
    if (!token) return;
    setBusy(true);
    setTrouble(null);
    try {
      await patient.askForRepeat(token, {
        pharmacy_id: Number(pharmacy),
        item_id: Number(item),
        want,
        deliver_to: want === "deliver" ? to : "",
        note,
      });
      router.replace("/requests");
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page headered>
      {/* Everything on this card came off the row that was tapped, so it is
          all drawn at once: this screen waits on nothing. */}
      <Card tinted>
        <View
          style={{ flexDirection: "row", alignItems: "center", gap: space.step }}
        >
          <Pill size={24} weight="fill" color={c.navy} />
          <View style={{ flex: 1 }}>
            <Title>{product}</Title>
            <View
              style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
            >
              <Storefront size={13} color={c.faint} />
              <Small>{pharmacyName}</Small>
            </View>
          </View>
        </View>
      </Card>

      <View style={{ flexDirection: "row", gap: space.snug }}>
        <View style={{ flex: 1 }}>
          <Button quiet={want !== "collect"} onPress={() => setWant("collect")}>
            I will collect
          </Button>
        </View>
        <View style={{ flex: 1 }}>
          <Button quiet={want !== "deliver"} onPress={() => setWant("deliver")}>
            Bring it to me
          </Button>
        </View>
      </View>

      {want === "deliver" ? (
        <View style={{ gap: space.tight }}>
          <View
            style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
          >
            <MapPin size={14} weight="fill" color={c.navy} />
            <Small>Where the driver should bring it.</Small>
          </View>
        <Input
          label="Deliver to"
          value={to}
          onChangeText={setTo}
          placeholder="Where to bring it"
          multiline
        />
        </View>
      ) : null}

      <Input
        label="Anything to add"
        value={note}
        onChangeText={setNote}
        placeholder="Optional"
        maxLength={200}
      />

      <Trouble says={trouble} />
      <Button
        busy={busy}
        disabled={want === "deliver" && !to.trim()}
        onPress={send}
      >
        Ask the pharmacy
      </Button>
      <Body soft>
        Nothing is dispensed yet. A pharmacist will check it and reply.
      </Body>
    </Page>
  );
}
