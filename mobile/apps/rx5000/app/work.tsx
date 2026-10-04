/**
 * The staff side of one app: three doors, and each one asks for what it needs.
 *
 * SEPARATE FROM THE PATIENT SIDE, not hidden from it. Somebody who works at a
 * pharmacy and collects their own repeats there is one person with two
 * relationships, and the app should not make them choose. So this is a door
 * off the home screen rather than a different app, and signing in here
 * changes nothing about the medical record they hold on the same handset.
 *
 * WHAT EACH DOOR ASKS FOR, AND WHY THEY ARE NOT THE SAME
 *
 *   A driver types their number and four digits. They are often a contractor
 *   the shop uses on Saturdays. A seat licence and a password for somebody who
 *   needs one screen for one afternoon is how this ends up unused and the
 *   deliveries go on being closed from the office.
 *
 *   The counter scanner points a camera at a code on the till's screen. There
 *   is nothing to type at all, because the person holding the phone is already
 *   standing at the till that is asking.
 *
 *   A member of staff types the username and password they already use on the
 *   dispensary's own screens. Not a PIN: a PIN here would be a second secret
 *   for the same person, and the thing it unlocks is the real system.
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

import { ApiError, driver as driverApi, staff } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Input,
  Page,
  Pin,
  Row,
  Small,
  Title,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import {
  Barcode,
  ChartLineUp,
  Moped,
  SignOut,
  UserCircle,
} from "phosphor-react-native";

import { useDriver, useWho } from "../lib/who";

export default function Work() {
  const router = useRouter();
  const c = useColours();
  const { held, signIn, signOut } = useWho();
  const { keys: driverKeys, signIn: driverIn, signOut: driverOut } =
    useDriver();

  //: Which door is open. Closed by default: three expanded forms on one
  //: screen is three keyboards fighting over the same thumb, and nobody here
  //: is using two of them.
  const [open, setOpen] = useState<"driver" | "staff" | null>(null);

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
      await driverIn({
        token: got.token,
        pass: got.pass,
        pharmacy: got.pharmacy,
      });
      setCode("");
      router.push("/round");
    });

  return (
    <Page headered>
      {/* ---------------------------------------------------- the counter */}
      <Card>
        <Head
          icon={<Barcode size={22} color={c.navy} />}
          title="At the counter"
        />
        <Small>
          Use this phone as a barcode scanner. Point the camera at the code on
          the counter's screen and it pairs itself.
        </Small>
        <Button onPress={() => router.push("/scanner")}>
          {held.scanner ? "Back to the scanner" : "Open the scanner"}
        </Button>
      </Card>

      {/* ------------------------------------------------------ the road */}
      <Card>
        <Head icon={<Moped size={22} color={c.navy} />} title="On the road" />
        {driverKeys ? (
          <>
            <Small>{`Signed in at ${driverKeys.pharmacy}. A shift lasts sixteen hours.`}</Small>
            <Button onPress={() => router.push("/round")}>
              Open my round
            </Button>
            <Button quiet onPress={() => driverOut()}>
              Sign out of the round
            </Button>
          </>
        ) : open === "driver" ? (
          <>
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
              onFilled={asDriver}
              disabled={busy}
              hint="The four digits the pharmacy gave you."
            />
            <Trouble says={trouble} />
            <Button
              busy={busy}
              disabled={
                phone.replace(/\D/g, "").length < 9 || code.length !== 4
              }
              onPress={() => asDriver(code)}
            >
              Open my round
            </Button>
          </>
        ) : (
          <>
            <Small>
              Your number and the four digits the pharmacy gave you. No link to
              paste.
            </Small>
            <Button
              quiet
              onPress={() => {
                setTrouble(null);
                setOpen("driver");
              }}
            >
              I am driving today
            </Button>
          </>
        )}
      </Card>

      {/* ----------------------------------------------------- the office */}
      <Card>
        <Head
          icon={<UserCircle size={22} color={c.navy} />}
          title="Dispensary staff"
        />
        {held.staff ? (
          <>
            <Row
              icon={<ChartLineUp size={22} color={c.navy} />}
              title="Today at a glance"
              onPress={() => router.push("/today")}
            />
            <Row
              icon={<SignOut size={22} color={c.soft} />}
              title="Sign out of work"
              onPress={() => signOut("staff")}
            />
          </>
        ) : open === "staff" ? (
          <>
            <Input
              label="Username"
              value={username}
              onChangeText={setUsername}
              placeholder="your dispensary username"
              autoCapitalize="none"
              autoComplete="username"
              autoFocus
            />
            <Input
              label="Password"
              value={password}
              onChangeText={setPassword}
              secureTextEntry
              autoCapitalize="none"
              autoComplete="current-password"
            />
            <Trouble says={trouble} />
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
          </>
        ) : (
          <>
            <Small>
              The same username and password you use on the dispensary's
              screens.
            </Small>
            <Button
              quiet
              onPress={() => {
                setTrouble(null);
                setOpen("staff");
              }}
            >
              I work in the dispensary
            </Button>
          </>
        )}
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

/** A card's heading with its mark. Drawn at once: it waits on nothing. */
function Head({ icon, title }: { icon: React.ReactNode; title: string }) {
  return (
    <View
      style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
    >
      {icon}
      <Title>{title}</Title>
    </View>
  );
}
