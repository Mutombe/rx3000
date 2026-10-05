"""Turn an `expo export` into a manifest the phone app will accept.

WHAT THIS IS

The Expo Updates protocol wants a manifest naming every file of a JavaScript
bundle, each with two different digests and a URL. `expo export` produces the
files and a `metadata.json` that lists them; this turns the one into the other.

WHY IT IS A SCRIPT IN THE REPOSITORY RATHER THAN SHELL IN A WORKFLOW

Because it can be run and read. The two digests are the part nobody gets right
first time and nobody can see is wrong: `hash` is base64url of the SHA-256 with
the padding stripped, and `key` is the MD5 in hex, and they are not
interchangeable. A phone handed the wrong one rejects the update silently and
goes on running the bundle it has, which looks exactly like nothing having been
published. Written here, it is checked by qa/an-update-is-one-the-phone-takes.py
against a real export.

WHAT IT DOES NOT DO

Upload anything. The files go to a GitHub release, which is free, on a CDN, and
keeps 8 MB per publish out of a repository that would otherwise carry every
version of it for ever. This only says where they will be.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

#: What the client is told each kind of file is. The bundle is the only one
#: that has to be exact; an asset's type is advisory.
TYPES = {
    "hbc": "application/javascript",
    "js": "application/javascript",
    "ttf": "font/ttf",
    "otf": "font/otf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "svg": "image/svg+xml",
    "json": "application/json",
    "xml": "application/xml",
}


def digests(path: Path) -> tuple[str, str]:
    """The two the protocol wants, which are not the same digest.

    `hash` is base64url of the SHA-256 with the padding taken off, and is what
    the client verifies the downloaded bytes against. `key` is the MD5 in hex
    and is only an identifier. Swapping them produces a manifest that looks
    entirely reasonable and that no phone will accept.
    """
    blob = path.read_bytes()
    sha = base64.urlsafe_b64encode(hashlib.sha256(blob).digest()).decode()
    return sha.rstrip("="), hashlib.md5(blob).hexdigest()


def one_file(path: Path, dist: Path, base_url: str) -> dict:
    ext = path.suffix.lstrip(".").lower()
    sha, key = digests(path)
    # The published name is flat and is the key, because a GitHub release has
    # no folders. The manifest therefore has to carry the extension
    # separately, which the protocol expects anyway.
    return {
        "hash": sha,
        "key": key,
        "fileExtension": f".{ext}" if ext else "",
        "contentType": TYPES.get(ext, "application/octet-stream"),
        "url": f"{base_url.rstrip('/')}/{key}{('.' + ext) if ext else ''}",
    }


def build(dist: Path, *, platform: str, runtime: str, base_url: str) -> dict:
    meta = json.loads((dist / "metadata.json").read_text(encoding="utf-8"))
    for_platform = meta["fileMetadata"].get(platform)
    if not for_platform:
        raise SystemExit(
            f"the export has nothing for {platform!r}; it has "
            f"{list(meta['fileMetadata'])}")

    bundle = dist / for_platform["bundle"]
    if not bundle.exists():
        raise SystemExit(f"the export names {bundle} and it is not there")

    assets = []
    for asset in for_platform.get("assets", []):
        at = dist / asset["path"]
        if not at.exists():
            raise SystemExit(f"the export names {at} and it is not there")
        entry = one_file(at, dist, base_url)
        # metadata.json is the authority on the extension: an asset on disk is
        # named by its hash with no suffix at all.
        ext = (asset.get("ext") or "").lstrip(".")
        entry["fileExtension"] = f".{ext}" if ext else ""
        entry["contentType"] = TYPES.get(ext.lower(), entry["contentType"])
        entry["url"] = (f"{base_url.rstrip('/')}/{entry['key']}"
                        f"{('.' + ext) if ext else ''}")
        assets.append(entry)

    return {
        # New every publish. The client compares it with what it is running to
        # decide whether this is worth downloading.
        "id": str(uuid.uuid4()),
        "createdAt": datetime.now(timezone.utc).isoformat(
            timespec="milliseconds").replace("+00:00", "Z"),
        "runtimeVersion": runtime,
        "platform": platform,
        "launchAsset": one_file(bundle, dist, base_url),
        "assets": assets,
        "metadata": {},
        "extra": {},
    }


def files_to_upload(dist: Path, platform: str) -> list[tuple[Path, str]]:
    """Every file, and the flat name it must be uploaded under."""
    meta = json.loads((dist / "metadata.json").read_text(encoding="utf-8"))
    for_platform = meta["fileMetadata"][platform]
    out: list[tuple[Path, str]] = []

    bundle = dist / for_platform["bundle"]
    _, key = digests(bundle)
    out.append((bundle, f"{key}{bundle.suffix}"))

    for asset in for_platform.get("assets", []):
        at = dist / asset["path"]
        _, key = digests(at)
        ext = (asset.get("ext") or "").lstrip(".")
        out.append((at, f"{key}{('.' + ext) if ext else ''}"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dist", required=True, type=Path)
    ap.add_argument("--platform", default="android")
    ap.add_argument("--runtime", required=True,
                    help="must match `runtimeVersion` in app.config.ts")
    ap.add_argument("--base-url", required=True,
                    help="where the uploaded files will be served from")
    ap.add_argument("--out", type=Path,
                    help="published.json to write or add to")
    ap.add_argument("--list-files", action="store_true",
                    help="print 'source<TAB>name' for the uploader instead")
    args = ap.parse_args()

    if args.list_files:
        for path, name in files_to_upload(args.dist, args.platform):
            print(f"{path}\t{name}")
        return 0

    made = build(args.dist, platform=args.platform, runtime=args.runtime,
                 base_url=args.base_url)

    published = {"updates": []}
    if args.out and args.out.exists():
        try:
            published = json.loads(args.out.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    # One current update per platform and runtime. Older ones are not kept:
    # nothing can ask for them, because a handset asks for the newest its
    # runtime can take.
    published["updates"] = [
        u for u in published.get("updates", [])
        if not (u.get("platform") == made["platform"]
                and u.get("runtimeVersion") == made["runtimeVersion"])
    ] + [made]

    text = json.dumps(published, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}: {made['platform']} runtime "
              f"{made['runtimeVersion']}, {len(made['assets'])} asset(s), "
              f"id {made['id']}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
