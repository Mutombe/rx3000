/**
 * The staff app's front door.
 *
 * Three ways in, named by what somebody is about to do rather than by which
 * part of the system they are entering. A driver arriving by their shift link
 * never sees this screen at all: the link opens the round directly, which is
 * the point of it.
 */
import { useRouter } from "expo-router";
import React, { useState } from "react";
import { View } from "react-native";

import { Body, Button, Card, Input, Page, Small, Title, space } from "@rx5000/ui";

export default function Front() {
  const router = useRouter();
  const [token, setToken] = useState("");

  return (
    <Page>
      <View style={{ gap: space.snug, paddingTop: space.wide }}>
        <Title>RX5000 Staff</Title>
        <Body soft>The round, the scanner, and the day's numbers.</Body>
      </View>

      <Card>
        <Body>On the road</Body>
        <Small>
          Open the link the pharmacy sent you, or paste it here. It lasts one
          shift.
        </Small>
        <Input
          label="Shift link"
          value={token}
          onChangeText={setToken}
          placeholder="Paste the link or its code"
          autoCapitalize="none"
        />
        <Button
          disabled={token.trim().length < 8}
          onPress={() => {
            // Takes a whole URL or just the token, because what lands in a
            // WhatsApp group is a URL and what somebody reads out is not.
            const bare = token.trim().split("/").filter(Boolean).pop() ?? "";
            router.push(`/round/${encodeURIComponent(bare)}`);
          }}
        >
          Open my round
        </Button>
      </Card>

      <Card>
        <Body>At the counter</Body>
        <Small>
          Use this phone as a barcode scanner. Pair it by pointing the camera
          at the code on the counter's screen.
        </Small>
        <Button onPress={() => router.push("/scanner")}>Open the scanner</Button>
      </Card>

      <Card tinted>
        <Body soft>
          The till and head office come next. A till needs a drawer, a printer
          and a fiscal device, which a phone has none of.
        </Body>
      </Card>
    </Page>
  );
}
