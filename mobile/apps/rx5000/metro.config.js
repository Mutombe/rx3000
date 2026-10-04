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
module.exports = config;
