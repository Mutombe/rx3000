import type { ExpoConfig } from "expo/config";

/**
 * RX5000. One app, for everybody who deals with a pharmacy.
 *
 * IT WAS TWO, AND THAT WAS THE WRONG CALL
 *
 * The case for splitting rested on permissions, and that was its weak part.
 * Android asks at the point of use, not at install; the manifest line is read
 * by almost nobody; and the permission that genuinely draws a reviewer's
 * attention is ACCESS_BACKGROUND_LOCATION, which this does not use and has
 * never used. The driver's round is watched while the screen is on and the
 * app is in front of somebody.
 *
 * Against that sat a fact worth more: one person is often several things. A
 * pharmacy assistant collects their own repeats. A driver has a chronic
 * script. Two apps asked them to install twice and sign in twice for one
 * relationship with one pharmacy.
 *
 * WHAT WOULD REVERSE THIS, stated so it can be checked rather than argued:
 * if a driver's round ever needs recording with the app CLOSED, that
 * permission is prominent, is reviewed heavily, and should not sit on a
 * patient's handset. That is the moment to split the driver out, and not
 * before.
 *
 * The compartments are in lib/who.tsx: four credentials, four lifetimes, and
 * no shared key. A patient and a driver each prove a number with the four
 * digits their pharmacy issued; the counter scanner claims a pairing code off
 * a till's screen and has no account at all; dispensary staff sign in with
 * the username and password they already use on the real screens.
 */
const config: ExpoConfig = {
  name: "RX5000",
  // Matches the EAS project this builds under, which eas requires. The
  // patient app IS RX5000 as far as anybody outside the pharmacy is
  // concerned, so it takes the plain slug; the staff app gets its own
  // project and its own, because two apps are two listings.
  slug: "rx5000",
  scheme: "rx5000",
  version: "1.0.1",
  icon: "./assets/icon.png",
  orientation: "portrait",
  userInterfaceStyle: "automatic",
  android: {
    package: "zw.co.rx5000.patient",
    adaptiveIcon: {
      foregroundImage: "./assets/adaptive-icon.png",
      backgroundColor: "#f7f8fb",
    },
    // Only what no plugin declares for us. The camera and location arrive
    // from their own plugins below; naming them here as well put each in the
    // manifest twice.
    permissions: ["POST_NOTIFICATIONS"],
  },
  ios: { bundleIdentifier: "zw.co.rx5000.patient", supportsTablet: false },
  plugins: [
    // Drops the Intel builds of the native runtime, which no phone has and
    // which were 43% of a 138 MB download that kept truncating on a mobile
    // connection. The file says what was measured.
    "./plugins/only-the-chips-phones-have.js",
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
    "expo-notifications",
    [
      "expo-camera",
      {
        cameraPermission:
          "RX5000 uses the camera to read barcodes at the counter.",
        // NO MICROPHONE. expo-camera asks for RECORD_AUDIO by default,
        // because a camera can film. This one reads barcodes and never
        // records anything, and a pharmacy app on a patient's phone asking
        // for the microphone is exactly the line in a permissions list that
        // makes somebody uninstall it.
        recordAudioAndroid: false,
      },
    ],
    [
      "expo-location",
      {
        // WHILE IN USE. A driver's round is drawn while they are driving it
        // with the app open; following a handset after the app is shut is a
        // different thing to ask for and is not asked for here.
        locationWhenInUsePermission:
          "RX5000 draws your delivery round while you are on it, so the " +
          "shop can tell a patient where their parcel is.",
      },
    ],
  ],
  experiments: { typedRoutes: true },
  // The EAS project this builds under. Written here rather than left to
  // `eas init` so the build is reproducible from the repository alone: a
  // checkout on another machine builds the same project without anybody
  // remembering to re-link it.
  extra: { eas: { projectId: "d100f97a-c123-4281-93fc-a6203844ef30" } },
};

export default config;
