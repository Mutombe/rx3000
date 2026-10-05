/**
 * The staff side: one switch, one form, and the scanner in the corner.
 *
 * WHAT THIS WAS AND WHY IT CHANGED
 *
 * Three cards down the screen, each with a heading, a sentence explaining
 * itself and a button that opened a form inside it. An accordion, and on a
 * phone an accordion of sign in forms is the wrong shape twice over: most of
 * what you can see is prose about things you are not doing, the field you came
 * to type in is below the fold, and opening one moves the others.
 *
 * Nobody arriving here is choosing. They are driving today, or they are on the
 * counter. So: a switch across the top, one form under it, nothing else.
 *
 * AND THE SCANNER IS NOT A THIRD CHOICE. It is not a person, it is a tool, and
 * the person holding the phone is already standing at the till that is asking
 * for it. It is an icon in the bar, which is where a tool goes.
 *
 * THE TILL IS STILL NOT HERE. It needs a cash drawer, a receipt printer and a
 * fiscal device. That used to be a paragraph; it is one line now, and it only
 * appears where somebody would look for it.
 */
import { Stack, useRouter } from "expo-router";
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { ApiError, driver as driverApi, staff } from "@rx5000/api";
import {
  Button,
  Input,
  Page,
  Pin,
  Row,
  Small,
  Switch,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import {
  Barcode,
  ChartLineUp,
  Moped,
  SignOut,
  Storefront,
} from "phosphor-react-native";

import { useDriver, useWho } from "../lib/who";

type Side = "road" | "shop";

export default function Work() {
  const router = useRouter();
  const c = useColours();
  const { held, signIn, signOut } = useWho();
  const { keys: driverKeys, signIn: driverIn, signOut: driverOut } =
    useDriver();

  // Whichever they are already signed in as, so somebody coming back lands on
  // their own side without choosing again.
  const [side, setSide] = useState<Side>(
    held.staff && !driverKeys ? "shop" : "road",
  );
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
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

  const asDriver = (digits: string) =>
    run(async () => {
      const got = await driverApi.signIn(phone, digits);
      await driverIn({ token: got.token, pass: got.pass,
                       pharmacy: got.pharmacy });
      setCode("");
      router.push("/round");
    });

  return (
    <Page headered>
      <Stack.Screen
        options={{
          title: "I work here",
          // THE TOOL LIVES IN THE BAR. One tap from anywhere on this screen,
          // and it costs no room on it.
          headerRight: () => (
            <Pressable
              onPress={() => router.push("/scanner")}
              accessibilityLabel="Scanner"
              hitSlop={12}
              style={({ pressed }) => ({ opacity: pressed ? 0.6 : 1 })}
            >
              <Barcode size={24} weight="bold" color={c.onBar} />
            </Pressable>
          ),
        }}
      />

      <Switch<Side>
        value={side}
        onPick={setSide}
        choices={[
          { value: "road", label: "Delivery",
            icon: <Moped size={18} weight="bold"
                         color={side === "road" ? c.onAction : c.soft} /> },
          { value: "shop", label: "Dispensary",
            icon: <Storefront size={18} weight="bold"
                              color={side === "shop" ? c.onAction : c.soft} /> },
        ]}
      />

      <Trouble says={trouble} />

      {side === "road" ? (
        driverKeys ? (
          <>
            <Row
              icon={<Moped size={22} color={c.action} />}
              title="My round"
              note={driverKeys.pharmacy}
              onPress={() => router.push("/round")}
            />
            <Row
              icon={<SignOut size={22} color={c.soft} />}
              title="Sign out"
              onPress={() => driverOut()}
            />
          </>
        ) : (
          <View style={{ gap: space.gap }}>
            <Input
              label="Mobile number"
              value={phone}
              onChangeText={setPhone}
              placeholder="0772 123 456"
              inputMode="tel"
              autoComplete="tel"
            />
            <Pin value={code} onChange={setCode} onFilled={asDriver}
                 disabled={busy} />
            <Button
              busy={busy}
              disabled={phone.replace(/\D/g, "").length < 9 ||
                        code.length !== 4}
              onPress={() => asDriver(code)}
            >
              Open my round
            </Button>
          </View>
        )
      ) : held.staff ? (
        <>
          <Row
            icon={<ChartLineUp size={22} color={c.action} />}
            title="Today at a glance"
            onPress={() => router.push("/today")}
          />
          <Row
            icon={<SignOut size={22} color={c.soft} />}
            title="Sign out"
            onPress={() => signOut("staff")}
          />
          <Small>The till stays at the counter. A phone has no drawer.</Small>
        </>
      ) : (
        <View style={{ gap: space.gap }}>
          <Input
            label="Username"
            value={username}
            onChangeText={setUsername}
            autoCapitalize="none"
            autoComplete="username"
          />
          <Input
            label="Password"
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            autoCapitalize="none"
            autoComplete="current-password"
          />
          <Button
            busy={busy}
            disabled={!username.trim() || password.length < 4}
            onPress={() =>
              run(async () => {
                const got = await staff.signIn(username, password);
                await signIn("staff", got.access_token);
                setPassword("");
                router.push("/today");
              })
            }
          >
            Sign in
          </Button>
        </View>
      )}
    </Page>
  );
}
