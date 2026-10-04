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
} from "@rx5000/ui";

import { useSession } from "../lib/session";

export default function Ask() {
  const { token } = useSession();
  const router = useRouter();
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
      <Card tinted>
        <Title>{product}</Title>
        <Small>{pharmacyName}</Small>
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
        <Input
          label="Deliver to"
          value={to}
          onChangeText={setTo}
          placeholder="Where to bring it"
          multiline
        />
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
