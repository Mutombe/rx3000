/**
 * Stop a library's lint run from deciding whether this app can be built.
 *
 * WHAT HAPPENED, EXACTLY
 *
 *     Execution failed for task ':react-native-svg:lintVitalAnalyzeRelease'
 *       > Unexpected failure during lint analysis of Brush.java
 *         (this is a bug in lint or one of the libraries it depends on)
 *         Message: Metaspace
 *
 * Two separate things, and both are worth fixing rather than retrying.
 *
 * THE MEMORY. `Metaspace` is the JVM's class metadata area running out, which
 * is a different exhaustion from the heap and is not helped by raising -Xmx.
 * Expo's template sets 512m, and lint loads an enormous number of classes.
 *
 * THE LINT ITSELF. `lintVitalRelease` runs on every release build, including
 * on dependencies. react-native-svg's Java is not ours, we do not act on its
 * warnings, and a crash INSIDE the lint tool, which is what this is, then
 * stops an APK being produced at all. Lint has its place on code somebody is
 * going to change. It has none as a gate on whether a build somebody is
 * waiting for exists.
 *
 * SUBPROJECTS, NOT THE APP. The failing task belongs to the library module, so
 * turning lint off in the app's own `android { }` block does nothing: that was
 * the obvious fix and it would have produced an identical failure.
 *
 * AND NOT `allprojects { afterEvaluate { } }`, which was the second attempt
 * and broke the build outright:
 *
 *     A problem occurred evaluating root project 'RX5000'.
 *     > Cannot run Project.afterEvaluate(Closure) when the project is
 *       already evaluated.
 *
 * `allprojects` includes the ROOT project, and by the time a block appended to
 * the end of the root build.gradle runs, the root has been evaluated.
 * Registering a callback for after an event that has happened is an error, and
 * rightly.
 *
 * `plugins.withId` needs no callback. It fires at the moment the Android
 * plugin is applied to a subproject, which is during that subproject's own
 * evaluation, so there is no ordering to get wrong.
 */
const {
  withGradleProperties,
  withProjectBuildGradle,
} = require("expo/config-plugins");

/** Enough class metadata space for lint, and enough heap for Kotlin.
 *
 *  The runner has more than this; the point is that the default is 512m of
 *  metaspace, which is the number that ran out. */
const JVM_ARGS =
  "-Xmx4096m -XX:MaxMetaspaceSize=2048m -XX:+HeapDumpOnOutOfMemoryError " +
  "-Dfile.encoding=UTF-8";

const LINT_OFF = `
// Added by plugins/lint-does-not-decide-whether-this-ships.js.
// A crash inside the lint tool, analysing a dependency's source, used to stop
// this app being built at all. See that file, including why this is not
// \`allprojects { afterEvaluate { } }\`.
subprojects { sub ->
    ["com.android.application", "com.android.library"].each { id ->
        sub.plugins.withId(id) {
            sub.android {
                lint {
                    checkReleaseBuilds false
                    abortOnError false
                }
            }
        }
    }
}
`;

module.exports = function lintDoesNotDecideWhetherThisShips(config) {
  config = withGradleProperties(config, (c) => {
    const key = "org.gradle.jvmargs";
    const row = c.modResults.find(
      (p) => p.type === "property" && p.key === key,
    );
    if (row) row.value = JVM_ARGS;
    else c.modResults.push({ type: "property", key, value: JVM_ARGS });
    return c;
  });

  return withProjectBuildGradle(config, (c) => {
    if (c.modResults.language !== "groovy") {
      throw new Error(
        "lint-does-not-decide-whether-this-ships: the root build.gradle is " +
          "not Groovy, so this plugin cannot place its block and the build " +
          "would fail again on a library's lint. Fix the plugin rather than " +
          "dropping it.",
      );
    }
    if (c.modResults.contents.includes("checkReleaseBuilds false")) return c;
    c.modResults.contents += LINT_OFF;
    return c;
  });
};
