import type { ExpoConfig } from "expo/config";

/**
 * The staff app: the round, the scanner, the numbers.
 *
 * THIS is the binary that asks for the awkward permissions, and that is the
 * whole reason it is a separate one. Location while the app is in use, so a
 * driver's round can be drawn; the camera, so a phone can be a scanner. A
 * patient is never asked for either, because the patient app does not contain
 * the code that would want them.
 *
 * Not a public listing. This goes out on an internal track to people the
 * pharmacy employs.
 */
const config: ExpoConfig = {
  name: "RX5000 Staff",
  slug: "rx5000-staff",
  scheme: "rx5000staff",
  version: "1.0.0",
  icon: "./assets/icon.png",
  orientation: "portrait",
  userInterfaceStyle: "automatic",
  android: {
    package: "zw.co.rx5000.staff",
    adaptiveIcon: {
      foregroundImage: "./assets/adaptive-icon.png",
      backgroundColor: "#f7f8fb",
    },
    // Location is NOT listed here: the expo-location plugin below adds it,
    // and naming it in both puts it in the manifest twice.
    permissions: ["CAMERA", "POST_NOTIFICATIONS"],
  },
  ios: { bundleIdentifier: "zw.co.rx5000.staff", supportsTablet: true },
  plugins: [
    // The splash moved out of a top-level `splash` key in SDK 57 and into
    // this plugin. Same picture, same ground; it is configured here now.
    [
      "expo-splash-screen",
      {
        image: "./assets/splash-icon.png",
        resizeMode: "contain",
        backgroundColor: "#f7f8fb",
      },
    ],
    "expo-router",
    "expo-secure-store",
    "expo-font",
    [
      "expo-camera",
      {
        // Said in the words a member of staff would use, because this is the
        // prompt they see at a counter with a queue behind them.
        cameraPermission:
          "RX5000 uses the camera to read barcodes at the counter.",
      },
    ],
    [
      "expo-location",
      {
        // WHILE IN USE, not always. A driver's round is drawn while they are
        // driving it with the app open; tracking a person's handset when the
        // app is shut is a different thing to ask for and we are not asking.
        locationWhenInUsePermission:
          "RX5000 draws your delivery round while you are on it, so the " +
          "shop can tell a patient where their parcel is.",
      },
    ],
  ],
  experiments: { typedRoutes: true },
  // Its own EAS project, because two apps are two listings and two sets of
  // credentials. Written here rather than left to `eas init`, which cannot
  // write to a dynamic config at all and says so after creating the project.
  extra: { eas: { projectId: "3e7e36cd-d9ad-47dc-a9d2-196213784f68" } },
};

export default config;
