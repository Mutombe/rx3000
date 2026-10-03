import type { ExpoConfig } from "expo/config";

/**
 * The patient's app.
 *
 * WHAT IT DOES NOT ASK FOR, which is the point of it being its own binary:
 * no camera, no location, no background anything. A patient app that asks
 * for background location because the same code also drives a delivery van
 * is an app people decline at the install screen, and a reviewer is right to
 * ask why a pharmacy's patient app wants it.
 */
const config: ExpoConfig = {
  name: "RX5000",
  slug: "rx5000-patient",
  scheme: "rx5000",
  version: "1.0.0",
  icon: "./assets/icon.png",
  orientation: "portrait",
  userInterfaceStyle: "automatic",
  newArchEnabled: true,
  android: {
    package: "zw.co.rx5000.patient",
    adaptiveIcon: {
      foregroundImage: "./assets/adaptive-icon.png",
      backgroundColor: "#f7f8fb",
    },
    // Notifications only. Everything else a pharmacy app could want is in
    // the staff app, which is a different binary for this reason.
    permissions: ["POST_NOTIFICATIONS"],
  },
  ios: { bundleIdentifier: "zw.co.rx5000.patient", supportsTablet: false },
  splash: {
    image: "./assets/splash-icon.png",
    resizeMode: "contain",
    backgroundColor: "#f7f8fb",
  },
  plugins: [
    "expo-router",
    "expo-secure-store",
    "expo-font",
    "expo-notifications",
  ],
  experiments: { typedRoutes: true },
};

export default config;
