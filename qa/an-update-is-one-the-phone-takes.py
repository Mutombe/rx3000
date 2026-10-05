# -*- coding: utf-8 -*-
"""A published update is one a handset will actually accept and run.

WHY THIS NEEDS A GUARD MORE THAN MOST THINGS

An over the air update fails SILENTLY by design. A handset that cannot verify a
bundle, or is handed a manifest it does not understand, keeps the bundle it
already has and says nothing to the person holding the phone. That is the right
behaviour and it is also indistinguishable, from the outside, from nothing
having been published at all. There is no error to go and look at.

So every way of getting it wrong looks the same, and one of them is very easy
to get wrong. The protocol wants TWO digests of every file:

    hash  base64url of the SHA-256, with the padding stripped
    key   the MD5, in hex

They are not interchangeable, they sit next to each other in the manifest, and
a manifest with them swapped is well formed, reasonable looking, and rejected
by every phone. This recomputes both, independently of the code that wrote
them, and compares.

It also checks the things the endpoint has to get right, which are all about
NOT offering an update:

  A handset already running the published id is told 204, not handed the same
  8 MB again on every launch for ever.

  A handset whose native shell is an older runtime version is told 204. This
  is the one that matters: a bundle calling into a native module an older
  binary does not contain is a crash on launch with no way back but a
  reinstall, and "near enough" is how that happens.

Builds its own export rather than running the real one, so it takes a second
rather than ninety.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "publish_update.py"
BASE = "https://example.invalid/ota"
RUNTIME = "1"


def an_export(where: Path) -> Path:
    """What `expo export` leaves behind, in miniature.

    The same shape: a bundle under _expo/static/js/android, assets named by a
    hash with no extension, and a metadata.json naming both.
    """
    dist = where / "dist"
    (dist / "_expo" / "static" / "js" / "android").mkdir(parents=True)
    (dist / "assets").mkdir(parents=True)

    bundle = dist / "_expo" / "static" / "js" / "android" / "entry-abc.hbc"
    bundle.write_bytes(b"// pretend this is eight megabytes of Hermes\n")

    font = dist / "assets" / "f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0"
    font.write_bytes(b"\x00\x01ttf-ish bytes")

    (dist / "metadata.json").write_text(json.dumps({
        "version": 0,
        "bundler": "metro",
        "fileMetadata": {
            "android": {
                "bundle": "_expo/static/js/android/entry-abc.hbc",
                "assets": [{"path": "assets/f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0",
                            "ext": "ttf"}],
            }
        },
    }), encoding="utf-8")
    return dist


def expected(path: Path) -> tuple[str, str]:
    """The two digests, worked out here rather than asked of the script."""
    blob = path.read_bytes()
    sha = base64.urlsafe_b64encode(hashlib.sha256(blob).digest()).decode()
    return sha.rstrip("="), hashlib.md5(blob).hexdigest()


def publish(dist: Path, out: Path) -> dict:
    subprocess.run(
        [sys.executable, str(SCRIPT), "--dist", str(dist), "--runtime",
         RUNTIME, "--base-url", BASE, "--out", str(out)],
        check=True, capture_output=True, text=True)
    return json.loads(out.read_text(encoding="utf-8"))


def faults() -> list[str]:
    bad: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        where = Path(tmp)
        dist = an_export(where)
        out = where / "published.json"
        published = publish(dist, out)

        entries = published.get("updates", [])
        if len(entries) != 1:
            return [f"publishing one export wrote {len(entries)} update(s)"]
        made = entries[0]

        for want in ("id", "createdAt", "runtimeVersion", "launchAsset",
                     "assets"):
            if want not in made:
                bad.append(f"the manifest has no {want!r}, which the client "
                           f"requires")
        if made.get("runtimeVersion") != RUNTIME:
            bad.append(f"the runtime version came out as "
                       f"{made.get('runtimeVersion')!r}, not {RUNTIME!r}")

        # ---- THE TWO DIGESTS, recomputed ------------------------------
        files = {
            "the bundle": (dist / "_expo" / "static" / "js" / "android"
                           / "entry-abc.hbc", made.get("launchAsset", {})),
        }
        if made.get("assets"):
            files["the font"] = (
                dist / "assets" / "f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0",
                made["assets"][0])

        for what, (path, entry) in files.items():
            sha, md5 = expected(path)
            if entry.get("hash") != sha:
                bad.append(
                    f"{what}: `hash` is {entry.get('hash')!r} and the file's "
                    f"base64url SHA-256 is {sha!r}. A phone verifies the "
                    f"bytes against this and will refuse the update without "
                    f"saying anything")
            if entry.get("key") != md5:
                bad.append(
                    f"{what}: `key` is {entry.get('key')!r} and the file's "
                    f"MD5 is {md5!r}")
            if entry.get("hash") == entry.get("key"):
                bad.append(f"{what}: `hash` and `key` are the same string, so "
                           f"one of them is the wrong digest")
            if not entry.get("url", "").startswith(BASE):
                bad.append(f"{what}: the url is {entry.get('url')!r}, which "
                           f"is not where the files are being put")

        if made.get("launchAsset", {}).get("contentType") \
                != "application/javascript":
            bad.append(
                f"the bundle is offered as "
                f"{made.get('launchAsset', {}).get('contentType')!r}; the "
                f"client wants application/javascript and ignores the rest")

        # ---- and the endpoint's refusals -------------------------------
        bad += the_endpoint(published)
    return bad


def the_endpoint(published: dict) -> list[str]:
    """What the server does with it, which is mostly to say no."""
    bad: list[str] = []
    sys.path.insert(0, str(ROOT / "backend"))
    here = os.getcwd()
    os.chdir(ROOT / "backend")
    try:
        from app.services import app_updates          # noqa: PLC0415

        was = app_updates.PUBLISHED
        with tempfile.TemporaryDirectory() as tmp:
            live = Path(tmp) / "published.json"
            live.write_text(json.dumps(published), encoding="utf-8")
            app_updates.PUBLISHED = live
            made = published["updates"][0]

            try:
                got = app_updates.manifest_for(platform="android",
                                               runtime_version=RUNTIME)
                if got["id"] != made["id"]:
                    bad.append("the endpoint served a different update from "
                               "the one published")
            except app_updates.NoUpdate as exc:
                bad.append(f"a handset on the published runtime was offered "
                           f"nothing: {exc}")

            try:
                app_updates.manifest_for(platform="android",
                                         runtime_version=RUNTIME,
                                         current_update_id=made["id"])
                bad.append("a handset ALREADY RUNNING this update was offered "
                           "it again, which is the whole bundle downloaded on "
                           "every launch for ever")
            except app_updates.NoUpdate:
                pass

            try:
                app_updates.manifest_for(platform="android",
                                         runtime_version="0")
                bad.append("a binary on an OLDER runtime was offered this "
                           "bundle. If it calls native code that binary does "
                           "not have, it crashes on launch and the only way "
                           "back is a reinstall")
            except app_updates.NoUpdate:
                pass

            try:
                app_updates.manifest_for(platform="ios",
                                         runtime_version=RUNTIME)
                bad.append("an iOS handset was served the Android bundle")
            except app_updates.NoUpdate:
                pass

        app_updates.PUBLISHED = was
    finally:
        os.chdir(here)
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a published update carries both digests computed the way "
              "the client checks them, and is offered only to a handset on "
              "the same platform and the same runtime that is not already "
              "running it")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) that would make an update silently "
          f"not happen\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Swap the two digests, which is the mistake and which looks fine."""
    src = SCRIPT.read_text(encoding="utf-8")
    broken = src.replace(
        "    return sha.rstrip(\"=\"), hashlib.md5(blob).hexdigest()",
        "    return hashlib.md5(blob).hexdigest(), sha.rstrip(\"=\")", 1)
    if broken == src:
        print("FAIL  could not plant: the digest pair has moved, so this "
              "guard may be reading the wrong thing")
        return 1
    SCRIPT.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        SCRIPT.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  the two digests were swapped and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
