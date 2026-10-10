# -*- coding: utf-8 -*-
"""What the manifest points a handset at is something a handset can fetch.

THE FAILURE THIS EXISTS FOR, WHICH RAN FOR A MONTH WITHOUT A SYMPTOM

`backend/app/updates/published.json` told every Android handset on runtime 1
to fetch its JavaScript from

    https://github.com/Mutombe/rx3000/releases/download/ota-android/<md5>.hbc

and that URL answers 404. So did every one of its 32 assets. So did the bundle
published before it, which had been live since 5 October.

The repository is PRIVATE. A GitHub release asset on a private repository
needs an authenticated request, and a phone is not authenticated. The design
in services/app_updates.py says the assets go to a release because that is
"free, on a CDN" and keeps 8 MB per publish out of the repository, all of
which is true of a PUBLIC repository and none of which is true of this one.

NOTHING BROKE, WHICH IS WHY IT LASTED. The client is built to fail quietly and
keep the bundle it has, and that is the right behaviour: a handset at a
counter must not be left with no application because a download failed. The
cost of being right about that is that a completely dead update channel and a
perfectly working one look identical from every screen anybody looks at. The
workflow said "uploaded 33 file(s)" and was telling the truth. The manifest
was valid JSON naming real hashes. The API served it with the correct headers
and a 200. Every indicator was green and no phone ever received a byte.

So the only thing that can tell the difference is asking for the file the way
a handset asks for it, unauthenticated, which is what this does.

WHY IT IS ALLOWED TO USE THE NETWORK, when almost nothing in qa/ does

Because the fault is not in the repository. Every local file was correct and
self consistent; the manifest, the hashes, the workflow and the service all
agreed with each other and were all wrong together. There is no static check
that would have caught this, and a guard that cannot catch it is not worth
writing. Run with no network it says so and passes, rather than failing on
somebody's aeroplane.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLISHED = ROOT / "backend" / "app" / "updates" / "published.json"

#: How many of an update's assets to check besides the bundle. All 32 would be
#: 32 round trips to prove a point that two make: they are uploaded by one step
#: of one workflow, so they share a fate.
SAMPLE = 3

TIMEOUT = 30


def reachable(url: str) -> tuple[bool, str]:
    """Whether an anonymous GET of this URL would give a handset the file.

    HEAD is not used. GitHub answers a release asset with a redirect to object
    storage, and some hosts answer HEAD differently from GET or not at all, so
    the thing that matters is tested rather than something near it. The body
    is not read: the status after redirects is the whole question.
    """
    request = urllib.request.Request(url, method="GET", headers={
        # No credentials, on purpose. This is the question being asked.
        "user-agent": "rx5000-qa/a-published-update-can-actually-be-fetched",
    })
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            code = answer.getcode()
            return (200 <= code < 300, f"HTTP {code}")
    except urllib.error.HTTPError as refused:
        return (False, f"HTTP {refused.code}")
    except urllib.error.URLError as broken:
        raise Offline(str(broken.reason)) from broken


class Offline(Exception):
    """No network, which is not an answer either way."""


def faults() -> list[str]:
    if not PUBLISHED.exists():
        print("ok  nothing has been published, so there is nothing a handset "
              "could be sent to fetch")
        return []

    try:
        published = json.loads(PUBLISHED.read_text(encoding="utf-8"))
    except json.JSONDecodeError as broken:
        return [f"backend/app/updates/published.json is not valid JSON "
                f"({broken}). Every handset is being served a broken manifest"]

    bad: list[str] = []
    for update in published.get("updates", []):
        where = f"{update.get('platform', '?')} runtime " \
                f"{update.get('runtimeVersion', '?')}"

        bundle = (update.get("launchAsset") or {}).get("url", "")
        if not bundle:
            bad.append(f"{where}: the manifest names no launch asset, so "
                       f"there is no JavaScript for a handset to run")
            continue

        ok, said = reachable(bundle)
        if not ok:
            bad.append(
                f"{where}: the JavaScript bundle answers {said} to an "
                f"anonymous request.\n      {bundle}\n      That is what a "
                f"handset makes. A release asset on a PRIVATE repository "
                f"needs authentication, so every phone is told to fetch "
                f"something it cannot have, fails quietly, and keeps the "
                f"bundle it was installed with. The update reaches nobody "
                f"and nothing anywhere reports an error")

        for asset in (update.get("assets") or [])[:SAMPLE]:
            url = asset.get("url", "")
            if not url:
                continue
            ok, said = reachable(url)
            if not ok:
                bad.append(
                    f"{where}: the asset {asset.get('key', '?')}"
                    f"{asset.get('fileExtension', '')} answers {said} to an "
                    f"anonymous request. A bundle whose assets cannot be "
                    f"fetched is a bundle that cannot launch")

    return bad


def report() -> int:
    try:
        bad = faults()
    except Offline as why:
        print(f"ok  skipped: nothing on the network is reachable from here "
              f"({why}), so whether a handset could fetch the published "
              f"bundle cannot be decided. This guard needs the internet by "
              f"its nature; see the note at the top of the file")
        return 0

    if not bad:
        print("ok  every URL the published manifest points a handset at can "
              "be fetched without credentials, which is how a handset fetches "
              "it")
        return 0

    print(f"\nFAIL  {len(bad)} thing(s) a handset is told to fetch and "
          f"cannot\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Point the manifest at a URL that cannot be fetched, and check.

    The planted fault is the real one: a well formed URL on the right host
    that answers 404. A made up hostname would only prove that DNS failures
    are noticed, which is not what went wrong.
    """
    if not PUBLISHED.exists():
        print("FAIL  could not plant: nothing is published, so there is no "
              "manifest to spoil")
        return 1
    real = PUBLISHED.read_text(encoding="utf-8")
    try:
        doc = json.loads(real)
        first = doc["updates"][0]
        first["launchAsset"]["url"] = (
            "https://github.com/Mutombe/rx3000/releases/download/"
            "ota-android/planted-by-the-guard-and-not-a-real-bundle.hbc")
        PUBLISHED.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        try:
            bad = faults()
        except Offline as why:
            print(f"ok  skipped: no network from here ({why}), so the planted "
                  f"fault could not be tested")
            return 0
    finally:
        PUBLISHED.write_text(real, encoding="utf-8")

    if not bad:
        print("FAIL  the manifest was pointed at a bundle that does not exist "
              "and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0].splitlines()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
