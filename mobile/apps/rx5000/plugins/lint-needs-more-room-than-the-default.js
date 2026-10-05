/**
 * Give the build's JVM the class metadata space Android Lint actually needs.
 *
 * WHAT FAILED
 *
 *     Execution failed for task ':react-native-svg:lintVitalAnalyzeRelease'
 *       > Unexpected failure during lint analysis of Brush.java
 *         (this is a bug in lint or one of the libraries it depends on)
 *         Message: Metaspace
 *
 * `Metaspace` is where the JVM keeps class metadata. It is NOT the heap, so
 * raising -Xmx, which is the reflex, does nothing for it. Expo's template
 * allows 512m and lint loads an enormous number of classes.
 *
 * WHAT THIS DELIBERATELY NO LONGER DOES, AND WHY THAT IS WORTH WRITING DOWN
 *
 * It also turned release lint off, on the argument that a dependency's
 * warnings should not gate whether this app can be built. That argument still
 * holds. The implementation did not, twice, in two different ways:
 *
 *     allprojects { afterEvaluate { } }
 *       -> Cannot run Project.afterEvaluate(Closure) when the project is
 *          already evaluated
 *
 *     subprojects { plugins.withId { android { lint { } } } }
 *       -> It is too late to set checkReleaseBuilds. It has already been read
 *          to configure this project.
 *
 * Two fixes were added for one error, and the second one broke the build twice
 * while the first was never given a chance to work on its own. Gradle's
 * evaluation order cannot be tested on this machine, so each attempt was a
 * guess costing a round trip.
 *
 * So: the error said Metaspace, and this answers Metaspace. If lint runs out
 * again at 2048m then the memory was not the whole story and the lint gate can
 * be revisited with something actually learned, rather than two changes in
 * flight and no way to tell which one matters.
 */
const { withGradleProperties } = require("expo/config-plugins");

/** Four times the metaspace the template allows, and heap to match.
 *
 *  The runner has far more than this. The point is not the absolute number,
 *  it is that 512m is the one that ran out. */
const JVM_ARGS =
  "-Xmx4096m -XX:MaxMetaspaceSize=2048m -XX:+HeapDumpOnOutOfMemoryError " +
  "-Dfile.encoding=UTF-8";

module.exports = function lintNeedsMoreRoomThanTheDefault(config) {
  return withGradleProperties(config, (c) => {
    const key = "org.gradle.jvmargs";
    const row = c.modResults.find(
      (p) => p.type === "property" && p.key === key,
    );
    if (row) row.value = JVM_ARGS;
    else c.modResults.push({ type: "property", key, value: JVM_ARGS });
    return c;
  });
};
