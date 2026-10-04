/**
 * The staff side of one app: the two things a phone is genuinely good for.
 *
 * SEPARATE FROM THE PATIENT SIDE, not hidden from it. Somebody who works at a
 * pharmacy and collects their own repeats there is one person with two
 * relationships, and the app should not make them choose. So this is a door
 * off the home screen rather than a different app, and signing in here
 * changes nothing about the medical record they hold on the same handset.
 *
 * WHAT IS NOT HERE, AND WHY IT IS SAID RATHER THAN LEFT BLANK
 *
 * A till. It needs a cash drawer, a receipt printer and a fiscal device, and
 * a phone has none of the three; a till that cannot open a drawer or print is
 * not a till, it is a way of losing an audit trail. Saying so is better than
 * an empty tab somebody keeps pressing.
 */
import { useRouter } from "expo-router";
import React, { useState } from "react";
import { View } from "react-native";

import {
  Body,
  Button,
  Card,
  Input,
  Page,
  Small,
  Title,
  space,
} from "@rx5000/ui";

import { useWho } from "../lib/who";

export default function Work() {
  const router = useRouter();
  const { held } = useWho();
  const [link, setLink] = useState("");

  return (
    <Page headered>
      <Card>
        <Title>At the counter</Title>
        <Small>
          Use this phone as a barcode scanner. Point the camera at the code on
          the counter's screen and it pairs itself.
        </Small>
        <Button onPress={() => router.push("/scanner")}>
          {held.scanner ? "Back to the scanner" : "Open the scanner"}
        </Button>
      </Card>

      <Card>
        <Title>On the road</Title>
        <Small>
          Open the link the pharmacy sent you. It lasts one shift.
        </Small>
        <Input
          label="Shift link"
          value={link}
          onChangeText={setLink}
          placeholder="Paste the link, or its code"
          autoCapitalize="none"
        />
        <Button
          disabled={link.trim().length < 8}
          onPress={() => {
            // Takes a whole URL or just the token: what lands in a WhatsApp
            // group is a URL, and what somebody reads out down a phone is not.
            const bare = link.trim().split("/").filter(Boolean).pop() ?? "";
            router.push(`/round/${encodeURIComponent(bare)}`);
          }}
        >
          Open my round
        </Button>
      </Card>

      <View style={{ paddingTop: space.step }}>
        <Card tinted>
          <Body soft>
            The till is not here and is not coming to a phone. It needs a
            drawer, a printer and a fiscal device.
          </Body>
        </Card>
      </View>
    </Page>
  );
}
