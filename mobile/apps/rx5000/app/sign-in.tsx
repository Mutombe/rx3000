/**
 * The door. A number, and the four digits the pharmacy gave you.
 *
 * ONE STEP, WHICH IT WAS NOT
 *
 * It was two: type a number, wait for a text, type six digits. The text never
 * arrived, because there is no SMS gateway on this deployment, so the only way
 * into the app was a screen that could not finish. And the code already
 * existed: every pharmacy here hands a patient four digits at the counter for
 * the web portal. So the app takes those, and signing in is one screen with
 * nothing to wait for.
 *
 * CENTRED, AND NEARLY WORDLESS.
 *
 * This had a heading, a sentence under it, a hint under the field and a
 * paragraph at the foot, all crowded at the top of a tall empty page. Four
 * pieces of explanation for inputs nobody needs explained: everybody alive has
 * typed a phone number into a box. What survives is said where it is needed,
 * which is why where the code comes from is written beside the code and
 * nowhere else.
 *
 * IT SUBMITS ITSELF. The fourth digit is the whole of the answer, so there is
 * no button to press afterwards. The button is still drawn, because a thumb
 * that lifted off the fourth digit needs somewhere obvious to go when the
 * reply is slow, and because a control that works only by magic reads as a
 * control that is broken.
 *
 * NOTHING IS SAID ABOUT WHETHER A NUMBER IS KNOWN. The server answers a
 * number nobody has heard of and a known number with the wrong code with the
 * same sentence, word for word. A screen that distinguished them would be a
 * way of asking whether a given person uses a pharmacy.
 */
import { useRouter } from "expo-router";
import React, { useCallback, useState } from "react";
import { View } from "react-native";

import { ApiError, patient } from "@rx5000/api";
import {
  Body,
  Button,
  Input,
  Middle,
  Page,
  Pin,
  Title,
  Trouble,
  space,
} from "@rx5000/ui";

import { useWho } from "../lib/who";

export default function SignIn() {
  const { signIn } = useWho();
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);

  const enough = phone.replace(/\D/g, "").length >= 9 && code.length === 4;

  const go = useCallback(
    async (digits: string) => {
      // Guards against the self submit firing while the first attempt is
      // still in flight, which is what a double tap on the fourth digit is.
      if (busy) return;
      setBusy(true);
      setTrouble(null);
      try {
        const session = await patient.signIn(phone, digits);
        await signIn("patient", session.token);
        // The code they typed belongs to a pharmacy, so signing in linked it:
        // they land on their own home with something on it. Only somebody
        // whose code opened nothing new goes to the list, and that is a state
        // the server does not produce today.
        router.replace(session.linked ? "/" : "/pharmacies");
      } catch (e) {
        setCode("");
        setTrouble(e instanceof ApiError ? e.message : String(e));
      } finally {
        setBusy(false);
      }
    },
    [busy, phone, router, signIn],
  );

  return (
    <Page scroll={false} style={{ flex: 1 }}>
      <Middle>
        <View style={{ gap: space.tight, alignItems: "center" }}>
          <Title>RX5000</Title>
          <Body soft>Your repeats, scripts and deliveries.</Body>
        </View>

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
          <Pin
            value={code}
            onChange={setCode}
            onFilled={go}
            disabled={busy}
            hint="The four digits your pharmacy gave you."
          />
          <Trouble says={trouble} />
          <Button busy={busy} disabled={!enough} onPress={() => go(code)}>
            Sign in
          </Button>
        </View>
      </Middle>
    </Page>
  );
}
