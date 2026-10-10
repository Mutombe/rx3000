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
 * script, and its token opens nothing else.
 *
 * THE CAMERA IS THE SCREEN, which it was not. It was a 300pt window at the top
 * of a page of form, so a barcode landed on a few hundred pixels and the
 * decoder had little to work with: the thing that makes a scanner feel fast is
 * the code filling the frame. Everything else floats on top of it now, and the
 * only thing with a fixed place is the strip along the bottom that says
 * whether a scan registered.
 *
 * TWO SYMBOLOGIES AT A TIME, NEVER SEVEN. The decoder is handed only what can
 * possibly be useful at this moment: the counter draws its pairing code as a
 * Code 128, so that is the only thing looked for before pairing, and the
 * product symbologies are the only thing looked for after. Every format in the
 * list is work done on every frame.
 *
 * AND THE FOCUS IS LEFT ALONE. expo-camera's `autofocus` is named backwards:
 * "on" focuses ONCE AND LOCKS, "off" refocuses whenever it needs to. The
 * default is "off" and that is continuous autofocus, which is what reading a
 * barcode at a varying distance wants.
 */
import { CameraView, useCameraPermissions } from "expo-camera";
import * as Haptics from "expo-haptics";
import { useRouter } from "expo-router";
import React, { useCallback, useRef, useState } from "react";
import { Pressable, View } from "react-native";

import { ApiError, scanner, type Pairing } from "@rx5000/api";
import {
  Body,
  Button,
  Input,
  Page,
  Small,
  Title,
  Trouble,
  radius,
  space,
  useColours,
} from "@rx5000/ui";
import {
  CheckCircle,
  Flashlight,
  Keyboard as KeyboardIcon,
  LinkBreak,
  Warning,
} from "phosphor-react-native";

import { OneScan, PAIRING_SHAPE, notAPairingCode } from "../lib/oneScan";

/** What the counter draws its pairing code as. One format, so the decoder
 *  spends every frame looking for the only thing that can help. */
const PAIRING_READS = ["code128", "qr"] as const;
/** And what a product carries. */
const PRODUCT_READS = [
  "ean13", "ean8", "upc_a", "upc_e", "code128", "code39", "itf14",
] as const;

type Shot = { code: string; at: number; ok: boolean; why?: string };

export default function Scanner() {
  const c = useColours();
  const router = useRouter();
  const [permission, ask] = useCameraPermissions();
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [torch, setTorch] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [shots, setShots] = useState<Shot[]>([]);

  //: One box is one scan. A ref, because losing it on a re-render means the
  //: next frame sends the same box again. See lib/oneScan.ts.
  const boxes = useRef(new OneScan());
  //: Nothing is sent while something is in flight. The camera fires on every
  //: frame and an await is not a lock.
  const working = useRef(false);

  const take = useCallback(
    async (code: string, typedIn = false) => {
      code = (code || "").trim();
      if (!code || working.current) return;

      // --------------------------------------------------- still at the door
      if (!pairing) {
        const looks = code.toUpperCase();
        if (!PAIRING_SHAPE.test(looks)) {
          // A PRODUCT BARCODE IS NOT A FAILED PAIRING. It is somebody
          // scanning the right thing at the wrong moment, and it must never
          // reach the server: posting a tin of beans to the pairing endpoint
          // thirty times a second, with an error buzz for each, is what made
          // the phone vibrate without stopping.
          if (boxes.current.refusedFor(code)) return;
          if (!boxes.current.offer(code)) return;
          boxes.current.refuse(code, "not a pairing code");
          setTrouble(notAPairingCode(code));
          Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
          return;
        }
        if (boxes.current.refusedFor(looks)) return;
        if (!typedIn && !boxes.current.offer(looks)) return;

        working.current = true;
        setBusy(true);
        setTrouble(null);
        try {
          const held = await scanner.pair(looks, "RX5000");
          setPairing(held);
          setTyping(false);
          setTyped("");
          boxes.current.clear();
          Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
        } catch (e) {
          const said = e instanceof ApiError ? e.message : String(e);
          // Single use and three minutes: a code the server refused will not
          // start working because it is still in shot.
          boxes.current.refuse(looks, said);
          setTrouble(said);
          Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
        } finally {
          working.current = false;
          setBusy(false);
        }
        return;
      }

      // ------------------------------------------------------- at the counter
      if (!boxes.current.offer(code)) return;

      working.current = true;
      const now = Date.now();
      try {
        await scanner.send(pairing.token, code);
        setShots((all) => [{ code, at: now, ok: true }, ...all].slice(0, 40));
        setTrouble(null);
        Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
      } catch (e) {
        const said = e instanceof ApiError ? e.message : String(e);
        // Kept in the list as a failure rather than dropped: "it said forty
        // and the counter has thirty nine" is not a conversation anybody can
        // have without one.
        setShots((all) =>
          [{ code, at: now, ok: false, why: said }, ...all].slice(0, 40));
        setTrouble(said);
        boxes.current.refuse(code, said);
        Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
      } finally {
        working.current = false;
      }
    },
    [pairing],
  );

  if (!permission) return <Page headered><View /></Page>;

  if (!permission.granted) {
    return (
      <Page headered>
        <Title>The camera</Title>
        <Body soft>It reads barcodes and sends what it reads. Nothing else.</Body>
        <Button onPress={ask}>Allow the camera</Button>
      </Page>
    );
  }

  const sent = shots.filter((s) => s.ok).length;
  const failed = shots.filter((s) => !s.ok).length;

  return (
    <Page headered scroll={false} style={{ flex: 1, padding: 0, gap: 0 }}>
      <View style={{ flex: 1, backgroundColor: "#000" }}>
        <CameraView
          style={{ flex: 1 }}
          facing="back"
          enableTorch={torch}
          barcodeScannerSettings={{
            barcodeTypes: (pairing
              ? PRODUCT_READS
              : PAIRING_READS) as unknown as never,
          }}
          onBarcodeScanned={({ data }) => take(data)}
        />

        {/* The window to aim through. It does not crop anything, it tells a
            thumb where to point, which is most of what makes a scanner feel
            quick. */}
        <View
          pointerEvents="none"
          style={{
            position: "absolute",
            left: "12%",
            right: "12%",
            top: "26%",
            bottom: "26%",
            borderRadius: radius.card,
            borderWidth: 2,
            borderColor: pairing ? c.brand : c.onLens,
            opacity: 0.85,
          }}
        />

        {/* Floating, because the camera is the screen. */}
        <View
          style={{
            position: "absolute",
            top: space.gap,
            right: space.gap,
            gap: space.snug,
          }}
        >
          <Tool
            on={torch}
            onPress={() => setTorch((was) => !was)}
            label="Light"
          >
            <Flashlight size={22} weight={torch ? "fill" : "regular"}
                        color={c.onLens} />
          </Tool>
          {pairing ? (
            <Tool
              onPress={() => {
                setPairing(null);
                setShots([]);
                setTrouble(null);
                boxes.current.clear();
              }}
              label="Unpair"
            >
              <LinkBreak size={22} color={c.onLens} />
            </Tool>
          ) : (
            <Tool onPress={() => setTyping((was) => !was)} label="Type the code">
              <KeyboardIcon size={22} color={c.onLens} />
            </Tool>
          )}
        </View>
      </View>

      {/* The strip. The one fixed thing, because somebody looking at the goods
          and not at the screen still has to know a scan registered. */}
      <View
        style={{
          padding: space.gutter,
          gap: space.snug,
          backgroundColor: c.page,
        }}
      >
        <Trouble says={trouble} />

        {pairing ? (
          <View
            style={{ flexDirection: "row", alignItems: "center",
                     gap: space.snug }}
          >
            <CheckCircle size={20} weight="fill" color={c.go} />
            <View style={{ flex: 1 }}>
              <Body>{`${sent} sent`}</Body>
              <Small>
                {shots[0]
                  ? `${pairing.station || "the counter"} · last ${shots[0].code}`
                  : pairing.station || "the counter"}
              </Small>
            </View>
            {failed > 0 ? (
              <View
                style={{ flexDirection: "row", alignItems: "center", gap: 4 }}
              >
                <Warning size={16} weight="fill" color={c.stop} />
                <Small>{`${failed}`}</Small>
              </View>
            ) : null}
          </View>
        ) : typing ? (
          <View style={{ gap: space.snug }}>
            <Input
              label="Pairing code"
              value={typed}
              onChangeText={setTyped}
              autoCapitalize="characters"
              autoCorrect={false}
              maxLength={6}
              autoFocus
            />
            <Button
              busy={busy}
              disabled={!PAIRING_SHAPE.test(typed.trim().toUpperCase())}
              onPress={() => take(typed, true)}
            >
              Pair
            </Button>
          </View>
        ) : (
          <Body soft>Point at the code on the counter's screen.</Body>
        )}
      </View>
    </Page>
  );
}

/** A control floating over the camera. Dark disc, white mark, thumb sized. */
function Tool({
  children,
  onPress,
  on,
  label,
}: {
  children: React.ReactNode;
  onPress: () => void;
  on?: boolean;
  label: string;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityLabel={label}
      hitSlop={8}
      style={({ pressed }) => ({
        width: 46,
        height: 46,
        borderRadius: 23,
        alignItems: "center",
        justifyContent: "center",
        // Its own ground rather than the palette's: it sits on a camera
        // picture, which is neither theme and is whatever the room is.
        backgroundColor: on ? "rgba(255,255,255,0.32)" : "rgba(0,0,0,0.45)",
        opacity: pressed ? 0.7 : 1,
      })}
    >
      {children}
    </Pressable>
  );
}
