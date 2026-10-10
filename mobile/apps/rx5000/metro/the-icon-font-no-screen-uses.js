/**
 * Stands in for Google's Material Symbols font, which nothing here draws.
 *
 * WHAT IT COSTS, MEASURED RATHER THAN ASSUMED
 *
 * An Android export is 10.55 MB: a 9,405 KB JavaScript bundle and 1.1 MB of
 * assets. 944 KB of those assets is `MaterialSymbols_400Regular.ttf`. That is
 * the second largest single file in the whole download, 8.7% of it, and more
 * than three times the 281 KB of all four Manrope faces, which are the
 * typeface every screen and every printed document in this product actually
 * uses.
 *
 * No screen in this app shows a Material Symbol. The icons are Phosphor.
 *
 * HOW IT GETS IN, WHICH IS NOBODY'S MISTAKE
 *
 * `expo-router` requires `expo-symbols`, and `expo-symbols` imports this font
 * for each of its weights. The only thing in expo-router that calls it is
 * `native-tabs/utils/materialIconConverter.android.js`, which converts a
 * Material icon name into an image for a NATIVE TAB BAR.
 *
 * This app has no tab bar. It is a Stack of screens with rows in it, and
 * `grep NativeTabs` over `app/` finds nothing.
 *
 * Metro bundles the static module graph and does not shake trees, so a
 * `require` that is reachable but never called still drags its assets along.
 * The font is in the download because of a code path no handset will ever
 * execute.
 *
 * WHY THE FONT AND NOT THE MODULE
 *
 * The narrow cut on purpose. `expo-symbols` has native code and is
 * autolinked; redirecting the module itself would change what the binary
 * contains and risk the build. Only `@expo-google-fonts/material-symbols` is
 * redirected here, which is pure asset, so the native shell is untouched and
 * only the bytes nobody reads are gone.
 *
 * WHAT WOULD BREAK IT, stated so it can be checked rather than argued
 *
 * Adopting `NativeTabs` from expo-router. Then the converter runs, asks for a
 * font that resolves to this file, and gets nothing. So that combination is a
 * guard rather than a comment: see
 * qa/the-app-does-not-pay-for-icons-it-never-draws.py, which fails if the app
 * starts using native tabs while this redirect is in place. Remove the
 * redirect in metro.config.js at that point, and take the 944 KB back
 * knowingly.
 *
 * The named exports are deliberately absent rather than faked. A plausible
 * looking empty font would load, draw nothing, and leave somebody wondering
 * why their tab icons are blank; an undefined import fails where the mistake
 * actually is.
 */
module.exports = {};
