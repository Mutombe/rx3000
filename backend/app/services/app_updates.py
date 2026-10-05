"""Serving the phone app's JavaScript over the air.

WHY THIS EXISTS

A sideloaded APK is frozen on the version it was installed as. Everything that
has actually needed fixing in this app so far is JavaScript: how the scanner
counts a box, what colour a button is, what a screen says. The bundle is about
8 MB against a 78 MB APK, so shipping one of those fixes as a binary is ten
times the download, a transfer to the handset and an install, for a change that
did not touch a line of native code. And the free cloud build quota ran out.

So the JavaScript comes down on launch, and a new binary is needed only when
the native shell genuinely changes.

WHAT THIS FILE IS AND IS NOT

It is the Expo Updates protocol's manifest endpoint, and nothing else. It does
not store the bundle. The bundle and its assets are uploaded to a GitHub
release by the workflow that builds them, which is free, on a CDN, and keeps
8 MB per publish out of a repository that would otherwise carry every version
of it for ever. This serves a few kilobytes of JSON that says where they are.

WHY NOT A STATIC FILE, which would have been simpler still: the client is
particular about the response. It wants `application/json`, it wants the
protocol version echoed back, and it sends the platform and the runtime version
as HEADERS rather than in the URL, so one static file cannot answer two
platforms honestly. A release asset is served as octet-stream and redirected,
which the client does not reliably parse.

RUNTIME VERSION IS THE WHOLE SAFETY ARGUMENT

A bundle is only safe on a binary whose native shell can run it. If a bundle
calls into a native module an older binary does not contain, that is a crash on
launch with no way back but a reinstall. So an update is offered ONLY to a
runtime version it was built for, the comparison is exact, and a handset asking
with a runtime this has nothing for is told there is no update rather than
given the nearest thing.
"""
from __future__ import annotations

import json
from pathlib import Path

#: Where the published manifest is kept. A few kilobytes, written by the
#: publish workflow and committed, so what is being served is in the history
#: like everything else and can be reverted by reverting a commit.
PUBLISHED = Path(__file__).resolve().parent.parent / "updates" / "published.json"

#: The protocol this speaks. Echoed back in a header the client checks.
PROTOCOL = "1"


class NoUpdate(Exception):
    """Nothing to offer this handset, which is a 204 and not an error."""


def _published() -> dict:
    if not PUBLISHED.exists():
        raise NoUpdate("nothing has been published")
    try:
        return json.loads(PUBLISHED.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:                      # noqa: BLE001
        # A malformed file is a broken publish, not a reason to hand a phone
        # something unreadable. Said out loud in the log and treated as
        # nothing published, which leaves every handset on the bundle it has.
        raise NoUpdate(f"the published manifest is not valid JSON: {exc}")


def manifest_for(*, platform: str, runtime_version: str,
                 current_update_id: str = "") -> dict:
    """The manifest to hand a handset, or `NoUpdate`.

    `current_update_id` is what the phone says it is already running. Offering
    it the same id again is a download it does not need, every single launch,
    on a mobile connection.
    """
    published = _published()

    for entry in published.get("updates", []):
        if entry.get("runtimeVersion") != runtime_version:
            # Exact, deliberately. See the module note: the nearest thing is
            # how a handset ends up running a bundle its binary cannot serve.
            continue
        if entry.get("platform") != platform:
            continue
        if current_update_id and entry.get("id") == current_update_id:
            raise NoUpdate("the handset already has this one")
        return {
            "id": entry["id"],
            "createdAt": entry["createdAt"],
            "runtimeVersion": entry["runtimeVersion"],
            "launchAsset": entry["launchAsset"],
            "assets": entry.get("assets", []),
            "metadata": entry.get("metadata", {}),
            "extra": entry.get("extra", {}),
        }

    raise NoUpdate(
        f"nothing published for {platform} on runtime {runtime_version!r}")
