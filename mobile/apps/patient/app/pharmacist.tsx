/**
 * Asking a pharmacist something, and correcting what they hold on you.
 *
 * WHAT THIS SCREEN IS CAREFUL ABOUT
 *
 * It is a message to a shop. Nobody is standing by, and the screen says so
 * ABOVE the box rather than in terms underneath it, because the sentence that
 * matters is the one read before typing and not after. The pharmacy's own
 * number is on the screen for when waiting is not the right answer.
 *
 * Nothing here gives advice. It carries words to a pharmacy and carries the
 * pharmacy's words back.
 *
 * A CORRECTION IS A PROPOSAL. The record is the pharmacy's and a phone left on
 * a table is not where one gets edited, so the wording is "ask them to change
 * it" rather than "save", which is what actually happens.
 */
import { useLocalSearchParams, useRouter } from "expo-router";
import React, { useEffect, useState } from "react";
import { Linking, View } from "react-native";

import { ApiError, patient, type PharmacyListing } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Input,
  Page,
  Row,
  Small,
  Trouble,
  space,
} from "@rx5000/ui";

import { useSession } from "../lib/session";

type Doing = "ask" | "address" | "phone";

export default function Pharmacist() {
  const { token } = useSession();
  const router = useRouter();
  const { pharmacy, pharmacyName } = useLocalSearchParams<{
    pharmacy: string;
    pharmacyName: string;
  }>();

  const [doing, setDoing] = useState<Doing>("ask");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [ring, setRing] = useState("");

  useEffect(() => {
    // The number to ring, off the public directory. Shown because "we will
    // get back to you" is the wrong answer to some of what gets typed here.
    patient
      .pharmacies()
      .then(({ pharmacies }: { pharmacies: PharmacyListing[] }) => {
        const shop = pharmacies.find((p) => p.id === Number(pharmacy));
        setRing(shop?.branches.find((b) => b.phone)?.phone ?? "");
      })
      .catch(() => {});
  }, [pharmacy]);

  const send = async () => {
    if (!token) return;
    setBusy(true);
    setTrouble(null);
    try {
      if (doing === "ask") {
        await patient.askAPharmacist(token, Number(pharmacy), text);
      } else {
        await patient.proposeDetail(token, {
          pharmacy_id: Number(pharmacy),
          field: doing,
          value: text,
        });
      }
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
        <Body>{pharmacyName}</Body>
        <Small>
          Messages are read while the pharmacy is open. Nobody is watching
          this out of hours.
        </Small>
        {ring ? (
          <Button quiet onPress={() => Linking.openURL(`tel:${ring}`)}>
            {`Ring them instead  ${ring}`}
          </Button>
        ) : null}
      </Card>

      <View style={{ gap: space.snug }}>
        <Row
          title="Ask a pharmacist"
          tick={doing === "ask"}
          onPress={() => {
            setDoing("ask");
            setText("");
          }}
        />
        <Row
          title="My address is wrong"
          tick={doing === "address"}
          onPress={() => {
            setDoing("address");
            setText("");
          }}
        />
        <Row
          title="My number is wrong"
          tick={doing === "phone"}
          onPress={() => {
            setDoing("phone");
            setText("");
          }}
        />
      </View>

      <Input
        label={
          doing === "ask"
            ? "Your question"
            : doing === "address"
              ? "What it should be"
              : "Your mobile number"
        }
        value={text}
        onChangeText={setText}
        multiline={doing !== "phone"}
        inputMode={doing === "phone" ? "tel" : "text"}
        placeholder={doing === "phone" ? "0772 123 456" : ""}
        maxLength={doing === "ask" ? 600 : 200}
      />

      <Trouble says={trouble} />
      <Button busy={busy} disabled={text.trim().length < 3} onPress={send}>
        {doing === "ask" ? "Send it" : "Ask them to change it"}
      </Button>

      {doing !== "ask" ? (
        <Small>
          Nothing changes until the pharmacy agrees it.
        </Small>
      ) : null}
    </Page>
  );
}
