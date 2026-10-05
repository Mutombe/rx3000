/**
 * Ship the app for the processors real phones actually have.
 *
 * WHAT THIS IS FIXING, MEASURED RATHER THAN ASSUMED
 *
 * The preview APK was 137.9 MB, and 59.1 MB of that was `lib/x86` and
 * `lib/x86_64`: the React Native runtime compiled for Intel processors. No
 * Android phone sold has one. They exist so the app can run in an emulator on
 * a developer's laptop, and they were 43% of what a person in Harare was
 * being asked to pull down a mobile connection to install a test build.
 *
 * It did not merely cost data. The download kept breaking: the handset
 * finished at 66.3 MB one time and 66.5 MB the next, the installer was handed
 * half a file, and Android said "App not installed as package appears to be
 * invalid" -- which is what it says about a truncated APK, and which reads to
 * everybody as a broken app rather than a broken download.
 *
 * WHY BOTH ARM ARCHITECTURES STAY
 *
 * `arm64-v8a` is every phone of the last several years. `armeabi-v7a` is 32
 * bit ARM, which is the cheap handset this product is actually used on: a
 * dispensary assistant's phone and a motorbike courier's phone are not new
 * flagships. It is 18.9 MB and it is not the thing to save.
 *
 * NOT A SPLIT, DELIBERATELY. Per-architecture APKs would be smaller still and
 * would mean somebody at a pharmacy choosing which file to download off a
 * WhatsApp message. One file that installs on everything is worth 19 MB.
 *
 * This is a build-time property with no supported Expo config key, so it is
 * written into the app's own Gradle file the way a config plugin is meant to.
 */
const {
  withAppBuildGradle,
  withGradleProperties,
} = require("expo/config-plugins");

/** The two ARM targets, and nothing else. */
const KEEP = ["arm64-v8a", "armeabi-v7a"];

const BLOCK = `
    // Added by plugins/only-the-chips-phones-have.js. See that file: the x86
    // builds are for emulators and were 43% of the download.
    defaultConfig {
        ndk {
            abiFilters ${KEEP.map((a) => `"${a}"`).join(", ")}
        }
    }
`;

module.exports = function onlyTheChipsPhonesHave(config) {
  // TWO LEVERS, AND THEY DO DIFFERENT THINGS.
  //
  // `reactNativeArchitectures` decides what React Native BUILDS. `abiFilters`
  // decides what ends up in the APK. Setting only the first leaves the filter
  // off and a later change could put the Intel libraries back without anybody
  // noticing; setting only the second builds 59 MB of native code and then
  // throws it away, which is build minutes nobody gets back.
  config = withGradleProperties(config, (c) => {
    const key = "reactNativeArchitectures";
    const row = c.modResults.find((p) => p.type === "property" && p.key === key);
    if (row) row.value = KEEP.join(",");
    else c.modResults.push({ type: "property", key, value: KEEP.join(",") });
    return c;
  });

  return withAppBuildGradle(config, (c) => {
    if (c.modResults.language !== "groovy") {
      throw new Error(
        "only-the-chips-phones-have: the app's build.gradle is not Groovy, " +
          "so this plugin cannot place its block and the APK would silently " +
          "go back to 138 MB. Fix the plugin rather than dropping it.",
      );
    }
    if (c.modResults.contents.includes("abiFilters")) return c;

    // Into the `android { ... }` block, which is the first one in this file.
    const at = c.modResults.contents.indexOf("android {");
    if (at === -1) {
      throw new Error(
        "only-the-chips-phones-have: no `android {` block in the app's " +
          "build.gradle, so there is nowhere to put the filter.",
      );
    }
    const after = at + "android {".length;
    c.modResults.contents =
      c.modResults.contents.slice(0, after) +
      BLOCK +
      c.modResults.contents.slice(after);
    return c;
  });
};
