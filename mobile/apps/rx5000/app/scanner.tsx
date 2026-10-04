/**
 * A phone, borrowed as a barcode scanner for one counter.
 *
 * NOBODY SIGNS IN HERE. The pairing code the counter shows IS the credential:
 * single use, three minutes, worth nothing once claimed. A member of staff who
 * had to type a password into a phone at a counter, with a queue behind them,
 * would type it where somebody can watch, which is the worse trade.
 *
 * WHAT THIS SCREEN NEVER SHOWS. What it scanned resolved to. It sends a string
 * and is told "sent". It does not learn the patient, the medicine or the
 * script, and its token opens nothing else. So it shows how many have gone and
 * what the last one looked like, because a person needs to know a scan
 * registered, and nothing else.
 *
 * PAIRING IS ITSELF A SCAN. The counter draws its pairing code as a barcode,
 * so the camera that is about to do the work is the thing that sets it up.
 * Nobody types anything. The code can still be typed, for the counter whose
 * screen is too dim or too far to read.
 *
 * WHY THIS EXISTS WHEN THE WEB PAGE ALREADY DID
 *
 * The same job, done by a real camera rather than a video element and a
 * decoder in JavaScript: it reads a scuffed barcode on a dim shelf that the
 * browser gives up on, it has a torch, and it is an app somebody opens rather
 * than a URL they have to find. The contract is identical, deliberately.
 */
import { CameraView, useCameraPermissions } from "expo-camera";
import * as Haptics from "expo-haptics";
import React, { useCallback, useRef, useState } from "react";
import { View } from "react-native";

import { ApiError, scanner, type Pairing } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Input,
  Page,
  Section,
  Small,
  Title,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import {
  Barcode,
  CheckCircle,
  Flashlight,
  LinkBreak,
} from "phosphor-react-native";

/** The same window the web scanner uses: one box, moved past the lens, is one
 *  scan and not twenty. */
const QUIET_MS = 2500;
/** What a counter barcode could be. Code 128 is what this product draws. */
const READS = ["code128", "code39", "ean13", "ean8", "upc_a", "qr", "itf14"];

type Shot = { code: string; at: number; ok: boolean; why?: string };

export default function Scanner() {
  const c = useColours();
  const [permission, ask] = useCameraPermissions();
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [torch, setTorch] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [shots, setShots] = useState<Shot[]>([]);

  //: When each code was last sent. A ref because losing it on a re-render
  //: means the next frame sends the same box again.
  const recent = useRef<Map<string, number>>(new Map());

  const take = useCallback(
    async (code: string) => {
      code = (code || "").trim();
      if (!code) return;
      const now = Date.now();

      if (!pairing) {
        // Still at the door: this read is the pairing code.
        setBusy(true);
        setTrouble(null);
        try {
          const held = await scanner.pair(code, "RX5000 Staff");
          setPairing(held);
          recent.current.clear();
          Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
        } catch (e) {
          setTrouble(e instanceof ApiError ? e.message : String(e));
          Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
        } finally {
          setBusy(false);
        }
        return;
      }

      const when = recent.current.get(code);
      if (when && now - when < QUIET_MS) return;
      recent.current.set(code, now);

      try {
        await scanner.send(pairing.token, code);
        setShots((all) => [{ code, at: now, ok: true }, ...all].slice(0, 40));
        setTrouble(null);
        Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
      } catch (e) {
        const said = e instanceof ApiError ? e.message : String(e);
        // Kept in the list as a failure rather than dropped. A scan that
        // vanished silently is what this screen exists to prevent, and "it
        // said forty and the counter has thirty-nine" is not a conversation
        // anybody can have without a list.
        setShots((all) =>
          [{ code, at: now, ok: false, why: said }, ...all].slice(0, 40));
        setTrouble(said);
        // A heavier buzz, because the operator is looking at the goods and
        // not at the screen, and needs to know this one did not count.
        Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
      }
    },
    [pairing],
  );

  if (!permission) return <Page headered><Body soft>One moment.</Body></Page>;

  if (!permission.granted) {
    return (
      <Page headered>
        <Title>The camera</Title>
        <Body soft>
          This reads barcodes at a counter. It sends what it reads and is told
          only that it arrived.
        </Body>
        <Button onPress={ask}>Allow the camera</Button>
      </Page>
    );
  }

  const sent = shots.filter((s) => s.ok).length;

  return (
    <Page headered scroll={false} style={{ flex: 1 }}>
      <View
        style={{
          height: 300,
          borderRadius: 14,
          overflow: "hidden",
          backgroundColor: "#000",
        }}
      >
        <CameraView
          style={{ flex: 1 }}
          facing="back"
          enableTorch={torch}
          barcodeScannerSettings={{ barcodeTypes: READS as never }}
          onBarcodeScanned={({ data }) => take(data)}
        />
      </View>

      <View style={{ flexDirection: "row", gap: space.snug }}>
        <View style={{ flex: 1 }}>
          <Button quiet={!torch} onPress={() => setTorch((on) => !on)}>
            {torch ? "Light on" : "Light"}
          </Button>
        </View>
        {pairing ? (
          <View style={{ flex: 1 }}>
            <Button
              quiet
              onPress={() => {
                setPairing(null);
                setShots([]);
                recent.current.clear();
              }}
            >
              Unpair
            </Button>
          </View>
        ) : null}
      </View>

      <Trouble says={trouble} />

      {pairing ? (
        <Card tinted>
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: space.tight,
            }}
          >
            <CheckCircle size={18} weight="fill" color={c.go} />
            <Body>{`Sending to ${pairing.station || "the counter"}`}</Body>
          </View>
          <Small>
            {sent === 0
              ? "Point it at a barcode."
              : `${sent} sent${shots[0] ? ` · last ${shots[0].code}` : ""}`}
          </Small>
        </Card>
      ) : (
        <View style={{ gap: space.step }}>
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: space.tight,
            }}
          >
            <Barcode size={16} weight="bold" color={c.soft} />
            <Section>PAIR WITH A COUNTER</Section>
          </View>
          <Small>
            Point the camera at the code on the counter's screen. Or type it.
          </Small>
          <Input
            label="Pairing code"
            value={typed}
            onChangeText={setTyped}
            autoCapitalize="characters"
            placeholder="From the counter"
          />
          <Button
            busy={busy}
            disabled={typed.trim().length < 4}
            onPress={() => take(typed)}
          >
            Pair
          </Button>
        </View>
      )}

      {shots.some((s) => !s.ok) ? (
        <Small>
          {`${shots.filter((s) => !s.ok).length} did not reach the counter.`}
        </Small>
      ) : null}
    </Page>
  );
}
