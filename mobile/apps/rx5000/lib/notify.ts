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
import { Platform } from "react-native";

import { notifications } from "@rx5000/api";

/**
 * expo-notifications is loaded WHEN IT IS USED, never at module load.
 *
 * Importing it at the top of this file throws outright inside Expo Go:
 *
 *     expo-notifications: Android Push notifications functionality was
 *     removed from Expo Go with the release of SDK 53.
 *
 * An uncaught throw while a module is being evaluated takes the screen that
 * imported it with it, and no try/catch inside the functions below can help,
 * because none of them has run yet. app/index.tsx imports this file, so the
 * home screen died before it drew.
 *
 * A dynamic import moves the throw inside the try/catch that was always meant
 * to cover it, so Expo Go quietly has no notifications and a real build has
 * them.
 */
async function load() {
  const [Notifications, Device] = await Promise.all([
    import("expo-notifications"),
    import("expo-device"),
  ]);
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
  return { Notifications, Device };
}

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
    const { Notifications, Device } = await load();
    // A simulator, or Expo Go, has no push service. Said plainly rather than
    // reported as a failure.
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
    const { Notifications, Device } = await load();
    if (!Device.isDevice) return;
    const handset = (await Notifications.getExpoPushTokenAsync()).data;
    await notifications.forget(session, handset);
  } catch {
    // Nothing to undo. The server drops a handset the push service says is
    // gone anyway; see push.sweep.
  }
}
