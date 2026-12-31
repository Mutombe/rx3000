"""Build the installers and put them on the website, in one step.

Doing this by hand means four things that must agree: the version in
`Cargo.toml`, the version in `tauri.conf.json`, the files in the site's
downloads folder, and the links on the page pointing at them. They drifted
once already — the folder held a 1.0.0, a 1.1.0 and a 1.2.0 with the page
naming only the last, so every earlier build sat there being downloadable by
anyone who guessed the URL.

    python desktop/publish.py 1.3.0            # bump, build, publish
    python desktop/publish.py 1.3.0 --no-build # publish what is already built

The old installers are removed rather than left beside the new one. A
downloads folder with four versions in it is a folder where somebody installs
the wrong one, which is exactly how a "the fix did not work" report starts.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAURI = ROOT / "desktop" / "src-tauri"
BUNDLE = TAURI / "target" / "release" / "bundle"
DOWNLOADS = ROOT / "landing" / "downloads"
#: Where the site is served from. The updater fetches the manifest and the
#: installer from here, so it has to be the real origin rather than a relative
#: path — a till has no page to be relative to.
#:
#: THE DOMAIN WE OWN, NOT THE HOST THAT HAPPENS TO SERVE IT.
#:
#: This was `rx3000-site.onrender.com`, baked into every installed binary as
#: the updater endpoint. When the services moved to another Render account on
#: 26 December 2026 that name could not be taken with them - Render will not
#: release a used `*.onrender.com` - and the moment the old account was
#: suspended, five days later, EVERY till in the field said "this till cannot
#: check for updates" and could not be reached by a release. Measured at
#: 07:56 on 31 December: the old host answers 503 and the new one answers 200
#: with the same file.
#:
#: A hostname a third party assigns is not an address to bake into a binary
#: somebody else is running. `rx5000.com` is ours, its DNS can be pointed
#: anywhere in minutes, and a move of hosts never reaches the till again.
SITE = "https://rx5000.com"
PAGE = ROOT / "landing" / "index.html"


def set_version(version: str) -> None:
    cargo = TAURI / "Cargo.toml"
    text = cargo.read_text(encoding="utf-8")
    text = re.sub(r'^version = "[^"]+"', f'version = "{version}"', text,
                  count=1, flags=re.M)
    cargo.write_text(text, encoding="utf-8")

    conf = TAURI / "tauri.conf.json"
    raw = conf.read_text(encoding="utf-8")
    raw = re.sub(r'("version"\s*:\s*)"[^"]+"', rf'\1"{version}"', raw, count=1)
    conf.write_text(raw, encoding="utf-8")
    # Read it back rather than trust the substitution: a broken tauri.conf.json
    # fails deep inside the build with a message about nothing in particular.
    assert json.loads(raw)["version"] == version
    print(f"  version set to {version}")


#: Where the private half of the update signing key lives on a build machine.
#: Outside the repository, deliberately and permanently: whoever holds it can
#: hand every till in the country a program of their choosing.
KEY_PATH = Path.home() / ".rx5000" / "rx5000-updater.key"


def _signing_env() -> dict:
    """The environment the bundler signs with.

    `TAURI_SIGNING_PRIVATE_KEY` takes either a path or the key itself. CI sets
    it to the key from a secret; a laptop has the file. Both are checked here
    rather than left to fail four minutes into a build with a message about
    a missing artefact.
    """
    env = dict(os.environ)
    if env.get("TAURI_SIGNING_PRIVATE_KEY"):
        return env
    if KEY_PATH.exists():
        env["TAURI_SIGNING_PRIVATE_KEY"] = KEY_PATH.read_text(
            encoding="utf-8").strip()
        env.setdefault("TAURI_SIGNING_PRIVATE_KEY_PASSWORD", "")
        return env
    raise SystemExit(
        f"No update signing key.\n"
        f"  Expected {KEY_PATH}, or TAURI_SIGNING_PRIVATE_KEY in the "
        f"environment.\n"
        f"  Without it the installers are unsigned and no existing till can "
        f"update itself.")


#: The server a desktop build points at unless the shell says otherwise.
#: Read from the Rust source so there is one statement of it, not two that
#: drift.
def _default_server() -> str:
    src = (TAURI / "src" / "main.rs").read_text(encoding="utf-8")
    found = re.search(r'const DEFAULT_SERVER: &str = "([^"]+)"', src)
    if not found:
        raise SystemExit(
            "Could not find DEFAULT_SERVER in main.rs, so the front end would "
            "be built with no server address and every request in the desktop "
            "application would go nowhere.")
    return found.group(1)


def build() -> None:
    env = _signing_env()

    # Bake the server address into the bundle.
    #
    # `apiBase` prefers the address the Rust shell injects and falls back to
    # this. The hosted site sets it in its own build environment, which is why
    # the browser has always worked; a laptop build had nothing, so the bundle
    # fell back to "" and every request went to http://tauri.localhost/api/…
    # — reported, accurately, as not being able to reach the server.
    #
    # The injected global still wins where it exists. That is what lets a
    # pharmacy point a till at a server in their own back office.
    api_base = _default_server()
    env["VITE_API_BASE"] = api_base
    print(f"  front end will fall back to {api_base}")

    # The front end is NOT built here any more. `tauri.conf.json` carries a
    # `beforeBuildCommand` that builds it, so the bundle is rebuilt whoever
    # starts the build — this script, `npx tauri build` by hand, or CI.
    #
    # It used to be built here and only here, which meant `tauri build` on its
    # own bundled whatever `frontend/dist` happened to be lying on the disk.
    # That is how a download ends up five days behind the repository while the
    # person who built it is looking at today's code, and it is invisible
    # until somebody installs it and reports screens that were changed a week
    # ago. The environment below is passed through to that command.
    print("  building the installers… (several minutes, front end included)")
    subprocess.run(["npx", "--yes", "@tauri-apps/cli", "build"], cwd=TAURI,
                   check=True, shell=True, env=env)

    # Checked AFTER the build, against what was actually bundled.
    #
    # EVERY chunk, not `index-*.js`. The address lives in `api.ts`, and which
    # chunk that lands in is Vite's business, not ours: when the staff
    # application moved behind its own lazy boundary the entry chunk became a
    # router and almost nothing else, and `api.ts` went to a shared chunk
    # named after whichever module happened to be first in it. The check
    # started failing on a bundle that was perfectly correct, which is the
    # good failure — it stopped a publish rather than shipping something
    # unverified — but the question it means to ask is "is the address in the
    # bundle", and the bundle is all of these files.
    built = sorted((ROOT / "frontend" / "dist" / "assets").glob("*.js"))
    if not any(api_base in f.read_text(encoding="utf-8", errors="replace")
               for f in built):
        raise SystemExit(
            f"The built bundle does not contain {api_base}.\n"
            f"  A desktop build with no server address reports every request "
            f"as a connection failure, which sends everybody looking at the "
            f"network instead of at this.")
    print("  the address is in the bundle")

    # And the bundle is THIS RUN'S. A build that silently shipped a stale
    # front end is the fault this check exists for: the installer is only
    # worth handing to a pharmacy if what is inside it is what is in the
    # repository.
    #
    # MEASURED AGAINST WHEN THIS RUN STARTED, NOT AGAINST THE CLOCK. It used
    # to refuse a bundle more than thirty minutes old, which asks the right
    # question on a fast machine and the wrong one on a slow one: the front
    # end is built by `beforeBuildCommand` at the START of `tauri build`, and
    # everything after it - a cargo compile, candle, light, makensis - is
    # minutes of work with nothing to do with the bundle. On 1.8.141 that
    # tail took forty-six minutes on a loaded machine and the publish was
    # refused over a bundle that had been built correctly, by this very run,
    # one minute in.
    #
    # Built before this script started is the real fault and is still caught,
    # with no threshold to tune and nothing that gets slower as a machine
    # gets busier.
    newest = max(f.stat().st_mtime for f in built)
    if newest < _STARTED_AT:
        stale = (_STARTED_AT - newest) / 60
        raise SystemExit(
            f"The bundled front end is older than this run by {stale:.0f} "
            f"minute(s), so the build did not rebuild it. Check "
            f"`beforeBuildCommand` in tauri.conf.json.")
    took = (newest - _STARTED_AT) / 60
    print(f"  the bundle was built {took:.0f} minute(s) into this run")


def _head_commit() -> str:
    """Whatever HEAD is at this moment."""
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              check=True, capture_output=True, text=True,
                              shell=False).stdout.strip()
    except Exception:
        return ""


#: HEAD as it was when this run started, which is the code the bundle can
#: possibly contain. Read at import so it is taken before anything is built.
_HEAD_AT_START = _head_commit()

#: And when that was. Taken at import for the same reason: it is the line
#: that separates a bundle this run built from one that was already lying
#: there. See the check in `build`.
_STARTED_AT = datetime.now(timezone.utc).timestamp()


def _built_from() -> str:
    """The commit the bundle in this installer was ACTUALLY built from.

    NOT HEAD at publish time. HEAD can move while a build runs — a fifteen
    minute Rust compile is long enough to commit something else — and stamping
    the later commit claims the installer contains code it does not.

    That is the one failure qa/the-download-is-not-behind-the-code.py cannot
    catch. It compares the stamp against the branch, so a stamp that OVERCLAIMS
    reads as "the download is the code" while the download quietly is not. It
    happened on 1.6.30: the bundle was built at 13:48 from 9848568 and stamped
    ce17458, committed eight minutes into the compile.

    So the stamp is HEAD as it was when this run started.

    AND IT CANNOT CLAIM MORE THAN THAT, which this said for a while and was
    wrong about on 1.8.125. The front end is not built by this script: it is
    built by `beforeBuildCommand` inside `tauri build`, several minutes in,
    once cargo has resolved. A commit that lands between this script starting
    and that step running IS in the bundle. One that lands after it is not.
    From here, after the fact, there is no way to tell which happened - so it
    says which two commits it is between rather than asserting one of them.

    It can still be precise in the common case: if nothing the bundle is made
    of changed between the two, the stamp is right whichever way it went.
    """
    now = _head_commit()
    if _HEAD_AT_START and now and now != _HEAD_AT_START:
        # Does the move touch anything that ends up IN an installer?
        moved = subprocess.run(
            ["git", "diff", "--name-only", _HEAD_AT_START, now,
             "--", "frontend/", "desktop/"],
            cwd=ROOT, capture_output=True, text=True)
        touched = [f for f in moved.stdout.split() if f.strip()]
        print(f"  NOTE      the branch moved during the build "
              f"({_HEAD_AT_START[:7]} to {now[:7]}).")
        if moved.returncode == 0 and not touched:
            print(f"            Nothing in frontend/ or desktop/ changed "
                  f"between them, so {_HEAD_AT_START[:7]} describes these "
                  f"installers either way.")
        else:
            print(f"            The front end is built by tauri's "
                  f"beforeBuildCommand, minutes in, so these installers hold "
                  f"one of the two and this cannot tell which.")
            print(f"            Stamped {_HEAD_AT_START[:7]}. Treat the "
                  f"bundle as somewhere between {_HEAD_AT_START[:7]} and "
                  f"{now[:7]}, and build again from a settled branch to be "
                  f"certain.")
            for f in touched[:6]:
                print(f"              {f}")
            if len(touched) > 6:
                print(f"              and {len(touched) - 6} more")
    return _HEAD_AT_START or now


def _previous_pair(being_published: str = "") -> list[Path]:
    """The installers of the newest version already on the site.

    Sorted by version rather than by name or date: `1.7.9` is after `1.7.18`
    alphabetically and a copy restored from a backup carries the wrong date,
    and either would keep the wrong pair.

    The version being published is left out of the reckoning, because it may
    already be sitting in the folder from an earlier build of the same number.
    Counting it would make it its own predecessor and the real previous
    version would be deleted as too old — which is precisely the deletion the
    caller's comment exists to prevent. It happened on 1.7.41.
    """
    def ordering(path: Path) -> tuple:
        found = re.search(r"RX5000_([0-9]+(?:\.[0-9]+)*)_", path.name)
        return tuple(int(n) for n in found.group(1).split(".")) if found else ()

    mine = tuple(int(n) for n in being_published.split(".")
                 if n.isdigit()) if being_published else ()
    have = [p for p in DOWNLOADS.glob("RX5000_*")
            if ordering(p) and ordering(p) != mine]
    if not have:
        return []
    newest = max(ordering(p) for p in have)
    return [p for p in have if ordering(p) == newest]


def publish(version: str) -> list[Path]:
    DOWNLOADS.mkdir(parents=True, exist_ok=True)

    wanted = {
        "nsis": f"RX5000_{version}_x64-setup.exe",
        "msi": f"RX5000_{version}_x64_en-US.msi",
    }
    found: list[Path] = []
    for kind, name in wanted.items():
        src = BUNDLE / kind / name
        if not src.exists():
            raise SystemExit(f"not built: {src}")
        found.append(src)

    # THE VERSION BEFORE THIS ONE STAYS ON THE SITE, and that is not tidiness
    # but the one thing standing between a till and a baffling error.
    #
    # A till checks `latest.json` on its own schedule and downloads the file it
    # names. Between a new manifest going up and a particular till reading it,
    # that till is still asking for the PREVIOUS installer — and the site
    # answers anything it cannot find with the landing page, 200 and 43KB of
    # HTML. Tauri then verifies a web page against the signature it holds and
    # reports "The signature verification failed", which sounds like a broken
    # key and is really a deleted file. It happened on 1.7.18.
    #
    # So only versions older than the one being replaced are cleared. One
    # spare installer on the site costs five megabytes and spares every till
    # that checks a minute late.
    keep = set(wanted.values()) | {p.name for p in _previous_pair(version)}
    for old in DOWNLOADS.glob("RX*"):
        if old.name not in keep:
            print(f"  removing {old.name}")
            old.unlink()

    for src in found:
        shutil.copy2(src, DOWNLOADS / src.name)
        size = (DOWNLOADS / src.name).stat().st_size
        print(f"  published {src.name}  ({size / 1024 / 1024:.1f} MB)")

    _manifest(version, wanted["nsis"])

    page = PAGE.read_text(encoding="utf-8")
    page = re.sub(r'downloads/RX5000_[0-9.]+_x64-setup\.exe',
                  f'downloads/{wanted["nsis"]}', page)
    page = re.sub(r'downloads/RX5000_[0-9.]+_x64_en-US\.msi',
                  f'downloads/{wanted["msi"]}', page)
    page = re.sub(r'RX5000 [0-9]+\.[0-9]+\.[0-9]+ MSI',
                  f'RX5000 {version} MSI', page)
    # And the size, which the page stated and nobody maintained: it read
    # 3.5 MB beside a 5.0 MB installer. A page that is wrong about the thing
    # it is offering is a page nobody checks the rest of.
    mb = (DOWNLOADS / wanted["nsis"]).stat().st_size / 1024 / 1024
    page = re.sub(r'(Windows 10 and 11, 64-bit\. )[0-9.]+ MB',
                  rf'\g<1>{mb:.1f} MB', page)
    PAGE.write_text(page, encoding="utf-8")

    still = re.findall(r'downloads/RX5000[^"]*', page)
    for link in still:
        target = DOWNLOADS / link.split("/", 1)[1]
        mark = "ok" if target.exists() else "MISSING"
        print(f"  {mark}: page links {link}")
        if not target.exists():
            raise SystemExit("the page links a file that is not there")
    return found


def _manifest(version: str, installer: str) -> None:
    """Write the file every running till asks for.

    One entry per platform, each naming the installer and the signature that
    proves it came from here. The app carries the public key and refuses
    anything that does not verify, so a manifest without a valid signature is
    not a broken update — it is no update, which is the safe way for this to
    fail.

    Windows only, and deliberately. Windows is what a till in a Zimbabwean
    pharmacy runs, and it is what is built here.

    This used to say a Linux or macOS build from the workflow would add its own
    platform to this file. Nothing does: .github/workflows/desktop.yml attaches
    its installers to a GitHub release and never opens latest.json, and this
    function rewrites the file whole. So the entries for the other two platforms
    were not lost, they were never maintained, and the version they carried went
    stale the moment a Windows release moved past it. Offering a till an
    installer built against a different version of the app is worse than
    offering it nothing, so this writes only what it has just built and signed.
    """
    setup = BUNDLE / "nsis" / installer
    signature = setup.with_suffix(setup.suffix + ".sig")
    if not signature.exists():
        raise SystemExit(
            f"not signed: {signature}\n"
            f"  The bundler produced no signature, so nothing can be offered "
            f"as an update. Check that createUpdaterArtifacts is on and the "
            f"signing key was found.")

    notes = (ROOT / "desktop" / "RELEASE_NOTES.md")
    body = notes.read_text(encoding="utf-8").strip() if notes.exists() else ""

    manifest = {
        "version": version,
        "notes": body,
        "pub_date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "platforms": {
            "windows-x86_64": {
                "signature": signature.read_text(encoding="utf-8").strip(),
                "url": f"{SITE}/downloads/{installer}",
            },
        },
    }
    out = DOWNLOADS / "latest.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"  manifest  {out.name} offers {version} to every running till")

    # WHICH COMMIT IS IN THE THING PEOPLE DOWNLOAD.
    #
    # Nothing recorded this, and without it nobody can answer the only
    # question that matters about an installer: is it the code we are looking
    # at. The website redeploys on every push; a desktop build happens when
    # somebody runs this. So the two drift by default, silently, and the drift
    # is discovered by a pharmacy installing a five-day-old application and
    # reporting screens that were changed last week.
    #
    # Written beside the manifest rather than inside it: `latest.json` is a
    # contract with the Tauri updater, and an unrecognised key there is a risk
    # taken for no reason. qa/the-download-is-not-behind-the-code.py reads it.
    stamp = DOWNLOADS / "published.json"
    stamp.write_text(json.dumps({
        "version": version,
        "commit": _built_from(),
        "published_at": manifest["pub_date"],
    }, indent=2) + "\n", encoding="utf-8")
    print(f"  stamped   built from {_built_from()[:7] or 'unknown'}")


#: How the installer gets the web view the application is drawn in.
#:
#: The default, and what the website serves, is `downloadBootstrapper`: a few
#: kilobytes that fetch the WebView2 runtime from Microsoft if the machine does
#: not already have it. Windows 11 always has it and most Windows 10 machines do,
#: so on almost every till nothing is fetched at all and the installer stays
#: 5 MB — which matters, because somebody downloads it over a Zimbabwean line.
#:
#: `offlineInstaller` embeds Microsoft's full standalone runtime instead. The
#: installer becomes 210 MB, measured, and needs no connection at all. That is
#: forty times the ordinary one, which is why it is a flag and not the default.
OFFLINE_MODE = {"type": "offlineInstaller"}


def _with_offline_webview():
    """Build this one with the runtime embedded, then put the file back.

    The setting lives in tauri.conf.json, which is committed, so an offline
    build must not leave it changed: the next ordinary build would silently
    produce a 210 MB installer and the website would serve it to every pharmacy
    on a metered connection.
    """
    import contextlib

    @contextlib.contextmanager
    def swap():
        conf = TAURI / "tauri.conf.json"
        original = conf.read_text(encoding="utf-8")
        data = json.loads(original)
        data.setdefault("bundle", {}).setdefault("windows", {})[
            "webviewInstallMode"] = OFFLINE_MODE
        conf.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        try:
            yield
        finally:
            conf.write_text(original, encoding="utf-8")
    return swap()


def build_offline(version: str) -> int:
    """An installer for a pharmacy with no line at all.

    Not published to the website. This one travels on a memory stick to a
    counter that cannot reach Microsoft during an install, which is the case
    the ordinary installer cannot serve: it fetches the web view runtime while
    it runs, and a machine with no connection has nowhere to fetch it from.

    The build machine does need a connection, once, to embed the runtime.
    """
    with _with_offline_webview():
        build()
    setup = BUNDLE / "nsis" / f"RX5000_{version}_x64-setup.exe"
    if not setup.exists():
        raise SystemExit(f"not built: {setup}")
    offline = setup.with_name(f"RX5000_{version}_x64-setup-offline.exe")
    shutil.move(str(setup), offline)
    size = offline.stat().st_size / 1024 / 1024
    print(f"\n  {offline}")
    print(f"  {size:.0f} MB, and it needs nothing from the internet.")
    print("\nNot published. The website keeps serving the small installer, "
          "which is right\nfor every machine that can reach Microsoft. Copy "
          "this one to a memory stick\nfor the pharmacies that cannot.")
    print("\nNOTE the ordinary installer for this version is no longer in the "
          "bundle folder:\nthis build replaced it and the file was renamed. "
          "Build again without --offline\nbefore publishing.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument(
        "--offline", action="store_true",
        help="build an installer with the web view runtime embedded, for a "
             "pharmacy with no connection. 210 MB, and not published.")
    args = parser.parse_args()

    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        raise SystemExit("version must look like 1.3.0")

    set_version(args.version)
    if args.offline:
        return build_offline(args.version)
    if not args.no_build:
        build()
    publish(args.version)
    print("\nDone. Commit and push to put it on the site.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
