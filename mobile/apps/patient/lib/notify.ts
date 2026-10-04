/**
 * Asking to be told, and handing the handset over.
 *
 * WHEN IT ASKS, which is the only interesting decision here.
 *
 * Not at launch. A permission prompt on first open, before the person has
 * seen anything, is the one people decline, and on Android and iOS alike a
 * declined prompt does not come back: the app has to send them to Settings,
 * which nobody does. So this is called after a pharmacy has been LINKED,
 * when the person has just done something that gives notifications an obvious
 * purpose, and the screen says what they are for before the system dialog
 * appears.
 *
 * WHAT ARRIVES is fixed on the server in services/push.py and never names a
 * medicine, because a notification is read off a locked screen by whoever is
 * near the phone. Nothing here can change the wording, and that is deliberate.
 *
 * WHY THIS LIVES IN lib/ AND NOT IN app/
 *
 * expo-router treats EVERY file under app/ as a route and expects a default
 * export of a React component. This one exports two functions, so the router
 * built a route out of it, found no component, and the app died on launch
 * with "RX5000 keeps stopping" and nothing else. It typechecked, it bundled,
 * and it installed. Only app/ is routes; everything else goes here.
 */
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";

import { notifications } from "@rx5000/api";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

/**
 * Ask, and tell the server. Returns what happened, for a screen to show.
 *
 * Never throws. Being told about a repeat is a convenience, and an app that
 * fell over because a handset would not issue a token would be worse than one
 * that quietly does without.
 */
export async function askToBeTold(
  session: string,
): Promise<"on" | "declined" | "unavailable"> {
  try {
    // A simulator has no push service, and asking produces an error rather
    // than a prompt. Said plainly rather than reported as a failure.
    if (!Device.isDevice) return "unavailable";

    if (Platform.OS === "android") {
      // Android needs a channel before anything will show. Without one the
      // notification arrives and is silently dropped, which looks exactly
      // like the server not having sent it.
      await Notifications.setNotificationChannelAsync("default", {
        name: "From your pharmacy",
        importance: Notifications.AndroidImportance.DEFAULT,
      });
    }

    const existing = await Notifications.getPermissionsAsync();
    let status = existing.status;
    if (status !== "granted") {
      status = (await Notifications.requestPermissionsAsync()).status;
    }
    if (status !== "granted") return "declined";

    const handset = (await Notifications.getExpoPushTokenAsync()).data;
    await notifications.remember(session, handset, Platform.OS);
    return "on";
  } catch {
    return "unavailable";
  }
}

/** Signing out. The row goes, so the next person on this handset is not told
 *  about somebody else's pharmacy. */
export async function stopBeingTold(session: string): Promise<void> {
  try {
    if (!Device.isDevice) return;
    const handset = (await Notifications.getExpoPushTokenAsync()).data;
    await notifications.forget(session, handset);
  } catch {
    // Nothing to undo. The server drops a handset the push service says is
    // gone anyway; see push.sweep.
  }
}
