# -*- coding: utf-8 -*-
"""The phone build is built for phones, and an APK handed over is a whole APK.

WHAT WENT WRONG, AND WHY IT DID NOT LOOK LIKE THIS

The preview APK was 137.9 MB. 59.1 MB of it was `lib/x86` and `lib/x86_64`:
the React Native runtime compiled for Intel processors, which exist so the app
can run in an emulator on a developer's laptop. No Android phone has one. It
was 43% of what somebody in Harare was asked to pull down a mobile connection.

It did not read as a size problem. The handset's download finished at 66.3 MB
one time and 66.5 MB the next, the installer was handed half a file, and
Android said:

    App not installed as package appears to be invalid.

Which is what Android says about a truncated APK, and which reads to everybody
who sees it as a broken app. Two builds were blamed before the file was
weighed.

WHAT THIS CHECKS

  1. The config plugin that drops the Intel targets is still registered, and
     still names both ARM architectures. `armeabi-v7a` is the 32 bit cheap
     handset this product is actually used on; dropping it to save 19 MB would
     be saving the wrong 19 MB.

  2. Both levers are still pulled. `reactNativeArchitectures` decides what is
     BUILT and `abiFilters` decides what is PACKAGED, and either alone leaves
     the other free to put the Intel libraries back.

  3. Any APK sitting in the scratch area is complete and signed: a valid zip,
     with a manifest, dex, resources, and an APK Signing Block. That is the
     check that would have been run on the first report instead of the third.

Reads the plugin and, if one has been downloaded, the APK. No device, no
emulator and no build.
"""
from __future__ import annotations

import os
import re
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "mobile" / "apps" / "rx5000"
PLUGIN = APP / "plugins" / "only-the-chips-phones-have.js"
#: The other one the build cannot do without. A crash inside Android Lint,
#: analysing a dependency's Java, stopped the APK existing at all; this turns
#: that gate off and gives the JVM the metaspace lint needs.
LINT = APP / "plugins" / "lint-does-not-decide-whether-this-ships.js"
CONFIG = APP / "app.config.ts"

#: The processors a phone in this market actually has. Both, deliberately.
WANTED = ("arm64-v8a", "armeabi-v7a")
#: What must never be in a file somebody downloads over mobile data.
EMULATOR_ONLY = ("x86", "x86_64")


def strip_comments(src: str) -> str:
    """What the file does, with what it says about itself taken out."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


def the_build() -> list[str]:
    bad: list[str] = []
    if not PLUGIN.exists():
        return [f"{PLUGIN.name} is gone, so the APK goes back to 138 MB with "
                f"43% of it compiled for processors no phone has"]
    src = PLUGIN.read_text(encoding="utf-8")

    if PLUGIN.name not in CONFIG.read_text(encoding="utf-8"):
        bad.append(f"{PLUGIN.name} exists but app.config.ts does not list it "
                   f"in `plugins`, so it never runs and nothing is filtered")

    keeps = src.split("const KEEP")[-1].split("]")[0]
    for abi in WANTED:
        if abi not in keeps:
            bad.append(f"the plugin no longer keeps {abi!r}. "
                       + ("arm64-v8a is every phone of the last several years"
                          if abi == "arm64-v8a" else
                          "armeabi-v7a is the cheap 32 bit handset a courier "
                          "and a dispensary assistant actually carry"))
    for abi in EMULATOR_ONLY:
        if f'"{abi}"' in keeps:
            bad.append(f"the plugin keeps {abi!r}, which is emulator only and "
                       f"was 43% of a download that failed twice")

    # Both levers. Either alone lets the other put the Intel builds back.
    if "abiFilters" not in src:
        bad.append("the plugin no longer sets abiFilters, which is what "
                   "decides WHAT GOES IN THE APK")
    if "reactNativeArchitectures" not in src:
        bad.append("the plugin no longer sets reactNativeArchitectures, which "
                   "is what decides WHAT IS BUILT: 59 MB of native code "
                   "compiled and then thrown away")

    # ---- and the one that keeps lint from stopping the build ------------
    if not LINT.exists():
        bad.append(f"{LINT.name} is gone. A crash inside Android Lint, "
                   f"analysing react-native-svg, stopped the APK being built "
                   f"at all; without this the build fails on a library's "
                   f"warnings")
    else:
        # COMMENTS ARE NOT CODE. This file documents, at length, why it is not
        # written with `allprojects` and `afterEvaluate`, so matching on the
        # raw text failed the guard on its own explanation. A guard that reads
        # source reads the source.
        lint = strip_comments(LINT.read_text(encoding="utf-8"))
        if LINT.name not in CONFIG.read_text(encoding="utf-8"):
            bad.append(f"{LINT.name} exists but app.config.ts does not list "
                       f"it, so it never runs")
        if "MaxMetaspaceSize" not in lint:
            bad.append("the lint plugin no longer raises MaxMetaspaceSize. "
                       "That is the exhaustion that actually failed, and it "
                       "is not the heap: raising -Xmx does not help it")
        if "checkReleaseBuilds" not in lint:
            bad.append("the lint plugin no longer turns off release lint, so "
                       "a warning in a dependency can again decide whether "
                       "this app can be built")
        if "subprojects" not in lint:
            bad.append("the lint plugin only reaches the app's own module. "
                       "The task that failed belongs to react-native-svg, so "
                       "that was the obvious fix and it changes nothing")
        if "allprojects" in lint:
            bad.append("the lint plugin is back on `allprojects`, which "
                       "includes the ROOT project. A block appended to the "
                       "root build.gradle runs after the root is evaluated, "
                       "and registering an afterEvaluate callback then is an "
                       "error that fails the build outright")
        if "afterEvaluate" in lint:
            bad.append("the lint plugin is registering an afterEvaluate "
                       "callback again. `plugins.withId` fires during the "
                       "subproject's own evaluation and has no ordering to "
                       "get wrong; afterEvaluate broke the build once")
    return bad


def apk_faults(path: Path) -> list[str]:
    """Everything that would make Android call a file an invalid package."""
    bad: list[str] = []
    size = path.stat().st_size
    try:
        z = zipfile.ZipFile(path)
    except Exception as exc:                                 # noqa: BLE001
        return [f"{path.name} is {size/1e6:.1f} MB and is not a readable zip "
                f"({exc}). That is a TRUNCATED DOWNLOAD, and it is what "
                f"Android means by 'package appears to be invalid'"]

    names = set(z.namelist())
    for want in ("AndroidManifest.xml", "classes.dex", "resources.arsc"):
        if want not in names:
            bad.append(f"{path.name} has no {want}, so it is not an APK")

    found = {n.split("/")[1] for n in names
             if n.startswith("lib/") and n.count("/") >= 2}
    for abi in EMULATOR_ONLY:
        if abi in found:
            bad.append(f"{path.name} still carries lib/{abi}, which no phone "
                       f"can run and which is tens of megabytes of a download "
                       f"that has already failed twice")
    for abi in WANTED:
        if found and abi not in found:
            bad.append(f"{path.name} has no lib/{abi}, so it will not install "
                       f"on those handsets at all")

    # The signing block sits between the last entry and the central directory,
    # so it cannot be read with zipfile. A build that lost its signature
    # installs nowhere and says exactly the same sentence.
    data = path.read_bytes()
    eocd = data.rfind(b"PK\x05\x06")
    if eocd == -1:
        bad.append(f"{path.name} has no end of central directory: truncated")
    else:
        cd = struct.unpack_from("<I", data, eocd + 16)[0]
        if data[cd - 16:cd] != b"APK Sig Block 42":
            bad.append(f"{path.name} has no APK Signing Block, so it is "
                       f"UNSIGNED and Android will refuse it as an invalid "
                       f"package")
    return bad


def found_apks() -> list[Path]:
    """Any APK lying about in the scratch area, which is where one is put to
    be weighed before it is sent to anybody."""
    places: list[Path] = []
    scratch = os.environ.get("CLAUDE_SCRATCH", "")
    if scratch:
        places.append(Path(scratch))
    temp = os.environ.get("TEMP", "")
    if temp:
        places.append(Path(temp) / "claude")
    out: list[Path] = []
    for place in places:
        if place.exists():
            out += sorted(place.rglob("*.apk"))
    return out


def faults() -> list[str]:
    bad = the_build()
    for apk in found_apks():
        bad += apk_faults(apk)
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        apks = found_apks()
        weighed = (f", and the {len(apks)} APK(s) to hand are complete, "
                   f"signed and carry no emulator code" if apks else "")
        print(f"ok  the phone build is filtered to {' and '.join(WANTED)} by "
              f"both levers, and the plugin is registered{weighed}")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with what the phone is sent\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put the Intel targets back, which is what dropping the plugin does."""
    src = PLUGIN.read_text(encoding="utf-8")
    broken = src.replace(
        'const KEEP = ["arm64-v8a", "armeabi-v7a"];',
        'const KEEP = ["arm64-v8a", "armeabi-v7a", "x86", "x86_64"];', 1)
    if broken == src:
        print("FAIL  could not plant: the plugin's KEEP list has moved, so "
              "this guard may be reading the wrong thing")
        return 1
    PLUGIN.write_text(broken, encoding="utf-8")
    try:
        bad = the_build()
    finally:
        PLUGIN.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  the emulator architectures were put back and this said "
              "nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
