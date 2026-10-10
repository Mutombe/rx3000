// Metro has to be told about a monorepo: by default it watches only the app's
// own folder, so a change in packages/ui would not reload and an import from
// it would not resolve.
//
// APPENDED to Expo's defaults, not replacing them. Replacing watchFolders
// outright drops the entries expo/metro-config puts there for itself, which
// expo-doctor reports and which shows up later as a module that resolves in
// development and not in a build.
//
// `disableHierarchicalLookup` is deliberately NOT set. It belongs to isolated
// installs like pnpm; these are npm workspaces, where dependencies hoist to
// the root node_modules and turning the hierarchy off breaks the resolution
// it was meant to help.
const { getDefaultConfig } = require("expo/metro-config");
const path = require("path");

const projectRoot = __dirname;
const workspaceRoot = path.resolve(projectRoot, "../..");

const config = getDefaultConfig(projectRoot);
config.watchFolders = [...(config.watchFolders ?? []), workspaceRoot];
config.resolver.nodeModulesPaths = [
  ...(config.resolver.nodeModulesPaths ?? []),
  path.resolve(projectRoot, "node_modules"),
  path.resolve(workspaceRoot, "node_modules"),
];
// 944 KB of Google's Material Symbols font, for an icon set no screen in this
// app draws. It arrives because expo-router requires expo-symbols, which
// imports the font, and the only caller is the native tab bar converter. This
// app has no tab bar. Metro does not shake trees, so a reachable require that
// never runs still brings its assets.
//
// Redirected rather than blocked, so the failure is an undefined import at the
// point of use and not a module resolution error somewhere unrelated. Only the
// FONT is redirected: expo-symbols itself is autolinked native code and is
// left exactly as it was. See metro/the-icon-font-no-screen-uses.js for the
// measurements and for what would make this wrong.
const UNUSED_FONT = "@expo-google-fonts/material-symbols";
const STUB = path.resolve(projectRoot, "metro/the-icon-font-no-screen-uses.js");

const upstream = config.resolver.resolveRequest;
config.resolver.resolveRequest = (context, moduleName, platform) => {
  if (moduleName === UNUSED_FONT || moduleName.startsWith(UNUSED_FONT + "/")) {
    return { type: "sourceFile", filePath: STUB };
  }
  // Expo sets its own resolveRequest and it must keep running. Calling
  // context.resolveRequest directly here would skip it.
  return (upstream ?? context.resolveRequest)(context, moduleName, platform);
};

module.exports = config;
