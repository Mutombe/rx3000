/**
 * The door: a number, then the code that was texted to it.
 *
 * TWO STEPS ON ONE SCREEN, not two screens. The second step needs the number
 * from the first, and a person who mistyped it should be able to see it and
 * fix it without going back, which is the commonest thing that happens here.
 *
 * NOTHING IS SAID ABOUT WHETHER A NUMBER IS KNOWN. The server answers
 * identically for a number nobody has heard of and one on three pharmacies'
 * books, so this screen moves to the code step either way. See the router: a
 * sign in screen that distinguishes them is a way of asking whether a given
 * person uses a pharmacy.
 */
import { useRouter } from "expo-router";
import React, { useState } from "react";
import { View } from "react-native";

import { ApiError, patient } from "@rx5000/api";
import {
  Body,
  Button,
  Input,
  Page,
  Small,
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

  const ask = async () => {
    setBusy(true);
    setTrouble(null);
    try {
      await patient.askForCode(phone);
      setSent(true);
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const enter = async () => {
    setBusy(true);
    setTrouble(null);
    try {
      const session = await patient.signIn(phone, code);
      await signIn(session.token);
      // Somebody with nothing linked yet is sent to find their pharmacy,
      // because an empty home screen is a dead end they cannot act on.
      router.replace(session.linked ? "/" : "/pharmacies");
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page>
      <View style={{ gap: space.snug, paddingTop: space.room }}>
        <Title>Your pharmacy, on your phone</Title>
        <Body soft>
          Your repeats, what you have been dispensed, and where your delivery
          has got to.
        </Body>
      </View>

      <View style={{ gap: space.gap, paddingTop: space.step }}>
        <Input
          label="Mobile number"
          value={phone}
          onChangeText={setPhone}
          editable={!sent}
          placeholder="0772 123 456"
          inputMode="tel"
          autoComplete="tel"
          hint={
            sent
              ? undefined
              : "The number your pharmacy has for you. We text you a code."
          }
        />

        {sent ? (
          <>
            <Input
              label="The code we texted you"
              value={code}
              onChangeText={setCode}
              placeholder="6 digits"
              inputMode="numeric"
              autoComplete="sms-otp"
              textContentType="oneTimeCode"
              maxLength={6}
              autoFocus
              hint="It lasts ten minutes."
            />
            <Trouble says={trouble} />
            <Button onPress={enter} busy={busy} disabled={code.length < 6}>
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
              Use a different number
            </Button>
          </>
        ) : (
          <>
            <Trouble says={trouble} />
            <Button onPress={ask} busy={busy} disabled={phone.length < 9}>
              Text me a code
            </Button>
          </>
        )}
      </View>

      <Small>
        If your pharmacy does not have this number for you, give it to them
        next time you are in and it will work after that.
      </Small>
    </Page>
  );
}
