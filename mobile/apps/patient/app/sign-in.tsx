/**
 * The door. A number, then the code texted to it.
 *
 * CENTRED, AND NEARLY WORDLESS.
 *
 * This had a heading, a sentence under it, a hint under the field and a
 * paragraph at the foot, all crowded at the top of a tall empty page. Four
 * pieces of explanation for one input nobody needs explained: everybody alive
 * has typed a phone number into a box.
 *
 * So: one line of type, one field, one button, held in the middle of the
 * screen where a thumb already is. What survives is said only where it is
 * needed, which is why the code's ten minutes sits beside the code box and
 * nowhere else.
 *
 * NOTHING IS SAID ABOUT WHETHER A NUMBER IS KNOWN. The server answers
 * identically for a number nobody has heard of and one on three pharmacies'
 * books, so this moves to the code step either way. A sign in screen that
 * distinguishes them is a way of asking whether a given person uses a
 * pharmacy.
 */
import { useRouter } from "expo-router";
import React, { useState } from "react";
import { View } from "react-native";

import { ApiError, patient } from "@rx5000/api";
import {
  Body,
  Button,
  Input,
  Middle,
  Page,
  Title,
  Trouble,
  space,
} from "@rx5000/ui";

import { useSession } from "../lib/session";

export default function SignIn() {
  const { signIn } = useSession();
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);

  const run = async (what: () => Promise<void>) => {
    setBusy(true);
    setTrouble(null);
    try {
      await what();
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page scroll={false} style={{ flex: 1 }}>
      <Middle>
        <View style={{ gap: space.tight, alignItems: "center" }}>
          <Title>RX5000</Title>
          <Body soft>Your repeats, scripts and deliveries.</Body>
        </View>

        {sent ? (
          <View style={{ gap: space.step }}>
            <Input
              label="Code"
              value={code}
              onChangeText={setCode}
              placeholder="6 digits"
              inputMode="numeric"
              autoComplete="sms-otp"
              textContentType="oneTimeCode"
              maxLength={6}
              autoFocus
              hint={`Texted to ${phone}. It lasts ten minutes.`}
            />
            <Trouble says={trouble} />
            <Button
              busy={busy}
              disabled={code.length < 6}
              onPress={() =>
                run(async () => {
                  const session = await patient.signIn(phone, code);
                  await signIn(session.token);
                  // Nothing linked yet means an empty home screen, which is a
                  // dead end. Straight to the list instead.
                  router.replace(session.linked ? "/" : "/pharmacies");
                })
              }
            >
              Sign in
            </Button>
            <Button
              quiet
              onPress={() => {
                setSent(false);
                setCode("");
                setTrouble(null);
              }}
            >
              Change number
            </Button>
          </View>
        ) : (
          <View style={{ gap: space.step }}>
            <Input
              label="Mobile number"
              value={phone}
              onChangeText={setPhone}
              placeholder="0772 123 456"
              inputMode="tel"
              autoComplete="tel"
              autoFocus
            />
            <Trouble says={trouble} />
            <Button
              busy={busy}
              disabled={phone.replace(/\D/g, "").length < 9}
              onPress={() =>
                run(async () => {
                  await patient.askForCode(phone);
                  setSent(true);
                })
              }
            >
              Send me a code
            </Button>
          </View>
        )}
      </Middle>
    </Page>
  );
}
