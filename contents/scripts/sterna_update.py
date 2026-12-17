#!/usr/bin/env python3
"""Whether any part of this machine's Sterna setup is out of date, and how each part updates.

    sterna_update.py check [--max-age SECONDS]
    sterna_update.py update [--apply]
    sterna_update.py reload
    sterna_update.py relink
    sterna_update.py forget

`check` asks GitHub for the latest release of Sterna and of each companion
found here, at most once a day per repository (once an hour after a
failure), the repositories in parallel, and prints

    {"current", "latest", "newer", "url", "checkedAt", "error"?,
     "update": {"possible", "reason"?, "command", ...},
     "components": [{"id", "name", "companion", "current", "latest", "where",
                     "outdated", "status", "steps", "command", "url"}, ...]}

The top-level fields describe the copy this script runs from: a Tern
checkout, or the Plasma widget's package, which never updates itself (its
`update` is the widget's plan, never possible). `components` lists each part
found here, in the order tern (the Tern plugin), plasma (the Plasma widget,
Linux only), omp (the omp extension), tern-awui, omp-stretch, omp-compact: its
version, the newest release, whether the user must act (`outdated`), a status
line, and the steps and one command line that update it. A widget package
built with CMake names its checkout and build folder in contents/build.json;
for one built before that, or whose checkout is gone, the Tern plugin's
checkout stands in, with its build/ folder. The widget is outdated too once
that checkout is ahead of it. A part that can't be read says why in its
status; the others still show.

The requests carry a generic User-Agent and nothing about the user. Answers
are cached in the state directory, `update_check.json` for Sterna (the omp
extension reads it too) and `update_check_<companion>.json` for the others,
which several pollers share under a lock, so a machine makes one request per
repository and interval however many Tern daemons ask. STERNA_UPDATE_URL
replaces Sterna's GitHub URL and STERNA_UPDATE_URL_<COMPANION> a companion's,
e.g. STERNA_UPDATE_URL_OMP_STRETCH (tests).

`update` prints the same; `update --apply` moves this checkout's branch forward
to the release tag with `git merge --ff-only` and refuses, exiting 1, on
anything else: uncommitted changes, a detached HEAD, a branch the tag doesn't
fast-forward, a Plasma package. It never stashes, resets or discards. `reload`
asks Tern to load the plugin again from the updated files. `relink` moves a
link made before the rename, `codexbar-agentview.path` naming this checkout,
to `sterna`. `forget` deletes every cached answer.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import http.client
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import install_integration
import state_paths
import sterna_companions as companions

REPO = "materemias/sterna"
RELEASES_URL = f"https://github.com/{REPO}/releases"
CLONE_URL = f"https://github.com/{REPO}.git"
URL_ENV = "STERNA_UPDATE_URL"
PLUGIN_ID = "sterna"
FORMER_ID = "codexbar-agentview"
APPLET_ID = "io.github.materemias.sterna"
SYSTEM_PLASMOIDS = Path("/usr/share/plasma/plasmoids")
# Companions whose releases the check follows: GitHub repository, and the page saying how to update.
COMPANION_REPOS = {
    "tern-awui": ("materemias/tern-awui", "https://github.com/materemias/tern-awui#updating-and-removing"),
    "omp-stretch": ("materemias/omp-stretch", "https://github.com/materemias/omp-stretch#updates"),
    "omp-compact": ("arksdev/omp-compact", "https://github.com/arksdev/omp-compact"),
}
# The checkout this script runs from: contents/scripts/ sits two levels down.
CHECKOUT = Path(__file__).resolve().parents[2]
CACHE_NAME = "update_check.json"
SUCCESS_TTL = 24 * 60 * 60
FAILURE_TTL = 60 * 60
HTTP_TIMEOUT = 10
GIT_TIMEOUT = 30
MAX_ANSWER = 1 << 20
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_RESTART_OMP = "Then run /restart in omp sessions that were already open."
_INSTALL_OMP = ("in Tern, run Sterna: Install omp extension from the command palette, or in the Plasma widget, "
                "click Settings › Agents › Install")


def parse_version(text: object) -> tuple[int, int, int] | None:
    """`X.Y.Z` (or `vX.Y.Z`) as numbers; None for anything else, pre-releases included."""
    found = _VERSION.match(text.strip()) if isinstance(text, str) else None
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def _metadata_version(package: Path) -> str:
    try:
        data = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    plugin = data.get("KPlugin") if isinstance(data, dict) else None
    version = plugin.get("Version") if isinstance(plugin, dict) else None
    return version.strip() if isinstance(version, str) else ""


def installed_version(copy: Path = CHECKOUT) -> str:
    """A copy's version: its tern/plugin.toml's top table, else, in a Plasma package,
    which has no tern/, metadata.json's KPlugin.Version; "" when it has none."""
    manifest = copy / "tern" / "plugin.toml"
    found = companions.manifest_version(manifest) if manifest.is_file() else _metadata_version(copy)
    return found if parse_version(found) else ""


def is_package(copy: Path) -> bool:
    """Whether `copy` is a Plasma widget package rather than a checkout."""
    return not (copy / "tern" / "plugin.toml").is_file() and (copy / "metadata.json").is_file()


def is_newer(latest: str, current: str) -> bool:
    """Whether release `latest` is past `current`; a checkout ahead of it (development) is not behind."""
    new, old = parse_version(latest), parse_version(current)
    return new is not None and old is not None and new > old


def fetch_latest(url: str, releases: str = RELEASES_URL) -> dict:
    """The latest release as {"latest", "url"}; raises on any failure or an answer that isn't one.
    `releases`: the page to open when the answer names none of GitHub's."""
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "sterna",
    })
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
        body = response.read(MAX_ANSWER + 1)
    if len(body) > MAX_ANSWER:
        raise ValueError("the release answer is too large")
    data = json.loads(body)
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise ValueError("no published release")
    tag = data.get("tag_name")
    version = parse_version(tag)
    if version is None:
        raise ValueError(f"release tag {tag!r} isn't a version")
    page = data.get("html_url")
    return {
        "latest": ".".join(map(str, version)),
        # The page opens in a browser: only GitHub's own.
        "url": page if isinstance(page, str) and page.startswith("https://github.com/") else releases,
    }


def _read_cache(path: Path) -> dict:
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cached if isinstance(cached, dict) else {}


def _fresh(cached: dict, max_age: float, now: float) -> bool:
    checked = cached.get("checkedAt")
    if not isinstance(checked, (int, float)) or isinstance(checked, bool) or checked > now:
        return False  # never checked, or a clock set back since
    # A failure waits its hour even for --max-age 0: an unreachable GitHub isn't asked again sooner.
    ttl = FAILURE_TTL if cached.get("error") else max_age
    return now - checked < ttl


@contextlib.contextmanager
def held_lock():
    """The state directory's update lock: one check or update at a time across every poller."""
    directory = state_paths.state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / "update_check.lock", "a", encoding="utf-8") as held:
        state_paths.make_private(held.fileno())
        state_paths.lock(held)
        yield


def _repository(name: str) -> tuple[str, str, str]:
    """A followed repository's GitHub name, cache file and URL override variable."""
    if name == PLUGIN_ID:
        return REPO, CACHE_NAME, URL_ENV
    return COMPANION_REPOS[name][0], f"update_check_{name}.json", f"{URL_ENV}_{name.upper().replace('-', '_')}"


def latest_release(max_age: float = SUCCESS_TTL, now: float | None = None,
                   repository: str = PLUGIN_ID) -> tuple[dict, bool]:
    """The cached answer when fresh enough, else GitHub's, cached for the next caller; and
    whether this call asked GitHub. `repository`: Sterna, or a COMPANION_REPOS id.

    Callers hold `held_lock()`, so concurrent ones wait for one request and
    then read its answer. A failure keeps the last release found, so a newer
    one stays known while GitHub is unreachable."""
    slug, cache, variable = _repository(repository)
    path = state_paths.state_dir() / cache
    now = time.time() if now is None else now
    cached = _read_cache(path)
    if _fresh(cached, max_age, now):
        return cached, False
    answer: dict = {"checkedAt": int(now)}
    try:
        answer.update(fetch_latest(os.environ.get(variable) or f"https://api.github.com/repos/{slug}/releases/latest",
                                   f"https://github.com/{slug}/releases"))
    except urllib.error.HTTPError as error:
        answer["error"] = f"GitHub answered {error.code} {error.reason}"
    except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
        # A refused connection reads "[Errno 111] Connection refused", not "<urlopen error …>".
        answer["error"] = f"Couldn't reach GitHub: {getattr(error, 'reason', error)}"
    except ValueError as error:
        answer["error"] = f"GitHub's answer isn't a release: {error}"
    if "error" in answer and parse_version(cached.get("latest")) and isinstance(cached.get("url"), str):
        answer["latest"], answer["url"] = cached["latest"], cached["url"]
    state_paths.write_file(path, json.dumps(answer), durable=False)
    return answer, True


def latest_releases(repositories: list[str], max_age: float = SUCCESS_TTL) -> dict[str, tuple[dict, bool]]:
    """latest_release of each repository, asked at once: a check waits about as long as one request."""
    now = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(repositories)) as pool:
        asked = {name: pool.submit(latest_release, max_age, now, name) for name in repositories}
    return {name: future.result() for name, future in asked.items()}


def forget() -> tuple[int, dict]:
    """Deletes every cached release answer: nothing checks any more."""
    removed = []
    with held_lock():
        for path in sorted(state_paths.state_dir().glob("update_check*.json")):
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            except OSError as error:
                return 1, {"ok": False, "error": str(error)}
            removed.append(path.name)
    return 0, {"ok": True, "removed": removed}


def _quote(path: Path) -> str:
    return subprocess.list2cmdline([str(path)]) if os.name == "nt" else shlex.quote(str(path))


def _then(first: str, second: str) -> str:
    """`second` once `first` succeeded, in the user's shell: PowerShell 5.1 on Windows has no `&&`."""
    return f"{first}; if ($?) {{ {second} }}" if os.name == "nt" else f"{first} && {second}"


def _chain(*steps: str) -> str:
    """Each step once the one before it succeeded."""
    command = steps[-1]
    for step in reversed(steps[:-1]):
        command = _then(step, command)
    return command


def _git(checkout: Path, *args: str) -> subprocess.CompletedProcess:
    # No prompt for credentials or a key's passphrase: nobody sees one, and it would hang until the timeout.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    argv = ["git", "-C", str(checkout), *args]
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=GIT_TIMEOUT, check=False, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"git {args[0]} took over {GIT_TIMEOUT} s")
    except OSError as error:
        return subprocess.CompletedProcess(argv, 127, "", f"git: {error}")


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def update_plan(latest: str, checkout: Path = CHECKOUT, fetch: bool = True) -> dict:
    """How `checkout` gets to release `latest`: {"possible", "state", "reason"?, "command", "branch"?}.

    Possible only for a git checkout of its own, without uncommitted changes
    to tracked files, on a branch that release tag `v<latest>` fast-forwards.
    Untracked files may stay: a merge that would overwrite one stops itself
    before changing anything. With `fetch`, origin's tags are fetched when the
    tag is missing; without, a missing tag counts as possible, for `--apply`
    to fetch and judge. `command` is what the user would run themselves.
    `state` names the case: "ready", "outside" (not a checkout of its own),
    "failed" (git failed), "dirty", "detached", "untagged" (origin has no
    such tag), "contains" (the branch has the release already) or "diverged"."""
    tag = f"v{latest}"
    where = _quote(checkout)
    merge = _then(f"git -C {where} fetch --tags origin", f"git -C {where} merge --ff-only {tag}")
    top = _git(checkout, "rev-parse", "--show-toplevel")
    top_path = top.stdout.removesuffix("\n")
    if top.returncode != 0 or not top_path or Path(top_path).resolve() != checkout.resolve():
        return {"possible": False, "state": "outside",
                "reason": f"{checkout} isn't a git checkout, so it can't update itself.",
                "command": f"git clone {CLONE_URL}"}
    status = _git(checkout, "status", "--porcelain", "--untracked-files=no")
    if status.returncode != 0:
        return {"possible": False, "state": "failed", "reason": f"git status failed: {_first_line(status.stderr)}",
                "command": merge}
    if status.stdout.strip():
        return {"possible": False, "state": "dirty",
                "reason": f"{checkout} has uncommitted changes. Commit or stash them, then update.", "command": merge}
    branch = _git(checkout, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if not branch:
        return {"possible": False, "state": "detached",
                "reason": "HEAD is detached, so there is no branch to move forward.",
                "command": _then(f"git -C {where} fetch --tags origin", f"git -C {where} checkout {tag}")}
    ref = f"refs/tags/{tag}"
    if _git(checkout, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").returncode != 0:
        if not fetch:
            return {"possible": True, "state": "ready", "command": merge, "branch": branch}
        fetched = _git(checkout, "fetch", "--tags", "origin")
        if fetched.returncode != 0:
            return {"possible": False, "state": "failed", "reason": f"git fetch failed: {_first_line(fetched.stderr)}",
                    "command": merge}
        if _git(checkout, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").returncode != 0:
            return {"possible": False, "state": "untagged", "reason": f"origin has no tag {tag}.",
                    "command": _then(f"git -C {where} fetch {CLONE_URL} tag {tag}", f"git -C {where} merge --ff-only {tag}")}
    if _git(checkout, "merge-base", "--is-ancestor", "HEAD", ref).returncode == 0:
        return {"possible": True, "state": "ready", "command": merge, "branch": branch}
    if _git(checkout, "merge-base", "--is-ancestor", ref, "HEAD").returncode == 0:
        return {"possible": False, "state": "contains", "reason": f"Branch {branch} already contains {tag}.",
                "command": ""}
    return {"possible": False, "state": "diverged",
            "reason": f"Branch {branch} has commits {tag} doesn't, so it can't fast-forward.",
            "command": f"git -C {where} merge {tag}"}


def _release(answer: dict, releases: str) -> dict:
    """A cached answer as a part reads it: {"latest": version or None, "url", "error"}."""
    latest = answer.get("latest") if parse_version(answer.get("latest")) else None
    url = answer.get("url")
    return {"latest": latest, "url": url if isinstance(url, str) and url else releases,
            "error": answer.get("error") or ""}


def _row(part: str, name: str, current: str, release: dict, where: Path | None, url: str,
         companion: bool = False) -> dict:
    """A part's entry, outdated when the release is newer; callers fill in the steps."""
    latest = release["latest"]
    outdated = bool(latest) and is_newer(latest, current)
    if outdated:
        status = f"{latest} is available."
    elif not latest:
        status = f"Couldn't check: {release['error'] or 'GitHub named no release.'}"
    elif not current:
        status = "Its version is unknown."
    else:
        status = "Up to date."
    return {"id": part, "name": name, "companion": companion, "current": current, "latest": latest,
            "where": str(where) if where else "", "outdated": outdated, "status": status,
            "steps": "", "command": "", "url": url}


def _plasma_install(source: Path, build: Path) -> str:
    """Builds the widget from `source` and replaces the installed one. Plasma starts again
    even when installing failed: the panel stays up."""
    source, build, package = shlex.quote(str(source)), shlex.quote(str(build)), shlex.quote(str(build / "package"))
    return (f"cmake -S {source} -B {build} && cmake --build {build}"
            " && systemctl --user stop plasma-plasmashell.service"
            f" && kpackagetool6 -t Plasma/Applet -u {package}; systemctl --user start plasma-plasmashell.service")


def _built_from(package: Path) -> tuple[Path | None, Path | None]:
    """The checkout and build folder contents/build.json names; Nones without one."""
    try:
        recorded = json.loads((package / "contents" / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    source = recorded.get("source") if isinstance(recorded, dict) else None
    build = recorded.get("build") if isinstance(recorded, dict) else None
    if not isinstance(source, str) or not os.path.isabs(source):
        return None, None
    return Path(source), Path(build) if isinstance(build, str) and os.path.isabs(build) else Path(source) / "build"


def _reinstall_omp_extension() -> str:
    """The command that links the omp extension to the copy this script runs from."""
    if not install_integration.OMP_EXTENSION_SOURCE.is_file():
        return ""
    python = _quote(Path(sys.executable)) if sys.executable else "python3"
    script = _quote(Path(install_integration.__file__).resolve())
    return f"{'& ' if os.name == 'nt' else ''}{python} {script} --omp-extension"


class _Parts:
    """The parts of the Sterna setup found on this machine, and how each updates.
    Plans are made once per checkout: the Tern checkout is often the widget's source too."""

    def __init__(self, release: dict, fetch: bool):
        self.release = release
        self.fetch = fetch
        self.plugins = Path()
        self.plans: dict[Path, dict] = {}
        self.tern_copy: Path | None = None
        self.plasma_package: Path | None = None

    def plan(self, checkout: Path) -> dict:
        key = checkout.resolve()
        if key not in self.plans:
            self.plans[key] = update_plan(self.release["latest"], checkout, self.fetch)
        return self.plans[key]

    def rows(self, plugins: Path, installs: list[dict], answers: dict[str, tuple[dict, bool]]) -> list[dict]:
        """Every part found, in order; `plugins` is Tern's plugin folder."""
        self.plugins = plugins
        url = self.release["url"]
        rows = [_guarded("tern", "Tern plugin", url, self.tern),
                _guarded("plasma", "Plasma widget", url, self.plasma)]
        plasma = rows[1]
        rows.append(_guarded("omp", "omp extension", url, lambda: self.omp(plasma)))
        for install in installs:
            guide = COMPANION_REPOS[install["id"]][1]
            rows.append(_guarded(install["id"], install["id"], guide,
                                 lambda install=install: _companion(install, answers[install["id"]][0]), True))
        return [row for row in rows if row is not None]

    def tern(self) -> dict | None:
        for name in (PLUGIN_ID, FORMER_ID):
            linked = companions.tern_link(self.plugins, name)
            if linked is not None:
                return self._linked_tern(linked.resolve().parent)
        installed = self.plugins / PLUGIN_ID
        if not (installed / "plugin.toml").is_file():
            return None
        version = companions.manifest_version(installed / "plugin.toml")
        row = _row("tern", "Tern plugin", version if parse_version(version) else "", self.release, installed,
                   self.release["url"])
        if row["outdated"]:
            row["steps"] = ("Tern installed a copy of the plugin. The command replaces it with the latest copy "
                            "from GitHub, and Tern loads it again.")
            row["command"] = f"tern plugin install github.com/{REPO}/tern --force"
        return row

    def _linked_tern(self, root: Path) -> dict:
        self.tern_copy = root
        row = _row("tern", "Tern plugin", installed_version(root), self.release, root, self.release["url"])
        if not row["outdated"]:
            return row
        latest = row["latest"]
        plan = self.plan(root)
        moves = f"moves {root} to v{latest} and reloads the plugin"
        reload = f"tern plugin reload {PLUGIN_ID}"
        if plan["state"] == "outside":
            row["steps"] = (f"{root} isn't a git checkout, so it can't move to v{latest}. The command clones the "
                            "release into ./sterna and links its Tern plugin in place of this one.")
            row["command"] = _then(f"git clone --branch v{latest} {CLONE_URL} sterna",
                                   f"tern plugin link {_quote(Path('sterna', 'tern'))}")
        elif plan["state"] == "ready":
            row["steps"] = f"Click Update in Tern's Settings › About, or run the command: it {moves}."
            row["command"] = _then(plan["command"], reload)
        elif plan["command"]:
            row["steps"] = f"{plan['reason']} The command {moves}."
            row["command"] = _then(plan["command"], reload)
        else:
            row["steps"] = plan["reason"]
        return row

    def plasma(self) -> dict | None:
        if not sys.platform.startswith("linux"):
            return None
        user = install_integration._xdg_dir("XDG_DATA_HOME", ".local/share") / "plasma" / "plasmoids" / APPLET_ID
        package = next((folder for folder in (user, SYSTEM_PLASMOIDS / APPLET_ID)
                        if (folder / "metadata.json").is_file()), None)
        if package is None:
            return None
        self.plasma_package = package
        row = _row("plasma", "Plasma widget", installed_version(package), self.release, package, self.release["url"])
        if package != user:
            if row["outdated"]:
                row["steps"] = (f"It is installed system-wide, in {package.parent}: update it with your package "
                                "manager, then restart Plasma.")
            return row
        source, build = _built_from(package)
        source_version = installed_version(source) if source is not None and source.is_dir() else ""
        why = (f"{source}, the checkout it was built from, is gone" if source is not None
               else "It doesn't record the checkout it was built from")
        note = ""
        if not source_version and self.tern_copy is not None and installed_version(self.tern_copy):
            # Widgets built before build.json existed: the Tern plugin's checkout is most likely theirs.
            source, build = self.tern_copy, self.tern_copy / "build"
            source_version = installed_version(source)
            note = f"{why}, so this uses the Tern plugin's checkout. "
        if not source_version:
            if row["outdated"]:
                _fresh_clone(row, why)
            return row
        if not row["outdated"] and is_newer(source_version, row["current"]):
            row["outdated"] = True
            owner = "The Tern plugin's" if note else "Its"
            row["status"] = f"{owner} checkout has {source_version}: rebuild to install it."
        if not row["outdated"]:
            return row
        latest = row["latest"]
        install = _plasma_install(source, build)
        rebuild = (f"{note}Rebuild the widget from {source}, which has {source_version}, and reinstall it. "
                   "Installing restarts Plasma.")
        if not (latest and is_newer(latest, source_version)):
            row["steps"], row["command"] = rebuild, install
            return row
        plan = self.plan(source)
        moves = f"moves {source} to v{latest}, rebuilds the widget and reinstalls it. Installing restarts Plasma."
        if plan["state"] == "outside":
            _fresh_clone(row, f"{note}{source} isn't a git checkout")
        elif plan["state"] == "contains":
            row["steps"], row["command"] = rebuild, install
        elif plan["state"] == "ready":
            row["steps"], row["command"] = f"{note}Run the command: it {moves}", f"{plan['command']} && {install}"
        else:
            row["steps"], row["command"] = (f"{note}{plan['reason']} The command {moves}",
                                            f"{plan['command']} && {install}")
        return row

    def omp(self, plasma: dict | None) -> dict | None:
        link = install_integration.omp_agent_dir() / "extensions" / install_integration.OMP_EXTENSION_NAME
        target = install_integration._omp_extension_target(link)
        if target is None:
            return None  # none, or a file that isn't ours
        loaded = install_integration._omp_extension_destination(link)
        if loaded is None or not loaded.is_file():
            row = _row("omp", "omp extension", "", self.release, link, self.release["url"])
            row.update(outdated=True, status=f"Broken link to {target}.",
                       steps=f"Reinstall it: {_INSTALL_OMP}. {_RESTART_OMP}", command=_reinstall_omp_extension())
            return row
        copy = loaded.parents[1]
        row = _row("omp", "omp extension", installed_version(copy), self.release, link, self.release["url"])
        if self.tern_copy is not None and copy == self.tern_copy.resolve():
            if row["outdated"]:
                row["steps"] = f"It loads the Tern plugin's checkout, {copy}: updating the Tern plugin updates it. {_RESTART_OMP}"
            return row
        if self.plasma_package is not None and copy == self.plasma_package.resolve():
            if not row["outdated"] and plasma is not None and plasma["outdated"]:
                row["outdated"], row["status"] = True, "Its Plasma widget needs a rebuild."
            if row["outdated"]:
                row["steps"] = (f"It loads the Plasma widget's package, {copy}: updating the widget updates it. "
                                f"{_RESTART_OMP}")
            return row
        if not row["outdated"]:
            return row
        plan = self.plan(copy) if not is_package(copy) else {"state": "outside", "command": ""}
        if plan["state"] == "outside" or not plan["command"]:
            row["steps"] = (f"It loads {copy}, which no other part here uses. Update that copy, or reinstall the "
                            f"extension from an up-to-date part: {_INSTALL_OMP}. {_RESTART_OMP}")
        else:
            reason = "" if plan["state"] == "ready" else f"{plan['reason']} "
            row["steps"] = (f"It loads {copy}, a checkout no other part here uses. {reason}The command moves it to "
                            f"v{row['latest']}. {_RESTART_OMP}")
            row["command"] = plan["command"]
        return row


def _fresh_clone(row: dict, why: str) -> None:
    """The widget's update when no checkout of its own is at hand: a new clone of the release."""
    latest = row["latest"]
    release = f"v{latest}" if latest else "Sterna"
    row["steps"] = (f"{why}. The command clones {release} into ./sterna, builds the widget and reinstalls it; "
                    "installing restarts Plasma. A widget built this way records its checkout for next time.")
    branch = f"--branch v{latest} " if latest else ""
    row["command"] = f"git clone {branch}{CLONE_URL} sterna && {_plasma_install(Path('sterna'), Path('sterna', 'build'))}"


def _guarded(part: str, name: str, url: str, find: Callable[[], dict | None], companion: bool = False) -> dict | None:
    """`find`'s entry, or one saying why the part couldn't be read: the other parts still show."""
    try:
        return find()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {"id": part, "name": name, "companion": companion, "current": "", "latest": None, "where": "",
                "outdated": False, "status": f"Couldn't check: {error}", "steps": "", "command": "", "url": url}


def _companion(install: dict, answer: dict) -> dict:
    part = install["id"]
    slug, guide = COMPANION_REPOS[part]
    row = _row(part, part, install["version"], _release(answer, f"https://github.com/{slug}/releases"),
               install["root"], guide, companion=True)
    if install.get("error") and not row["current"]:
        row["status"] = f"Couldn't read its version: {install['error']}"
    if row["outdated"] or not row["current"]:
        row["steps"], row["command"] = _companion_update(install)
    return row


def _companion_update(install: dict) -> tuple[str, str]:
    """The steps and command that update a companion's copy."""
    part, kind, root = install["id"], install["kind"], install["root"]
    slug = COMPANION_REPOS[part][0]
    if kind == "tern":
        return ("Tern installed a copy of its Tern plugin. The command replaces it with the latest copy from "
                "GitHub, and Tern loads it again.", f"tern plugin install github.com/{slug}/tern-plugin --force")
    if kind == "folder":
        return f"{root} isn't a git checkout or an omp install: update it the way you installed it.", ""
    if kind not in ("checkout", "marketplace"):
        return "", ""  # found, but unreadable: its status says why
    if kind == "checkout" and part == "tern-awui":
        return (f"Run the command: in its checkout {root}, it pulls, rebuilds and restarts tern-awui's service and "
                f"updates its omp extension. {_RESTART_OMP}",
                _chain(f"cd {_quote(root)}", "git pull --ff-only", "bun install", "bun install.ts"))
    if kind == "checkout":
        steps = [f"git -C {_quote(root)} pull --ff-only"]
        reload = install["ternLinked"]
        if reload:
            steps.append(f"tern plugin reload {part}")
        return (f"Run the command: it pulls {root}{' and reloads its Tern plugin' if reload else ''}. {_RESTART_OMP}",
                _chain(*steps))
    if part == "omp-stretch":
        steps = ["omp plugin marketplace update omp-stretch", "omp plugin upgrade omp-stretch@omp-stretch"]
        if install["ternLinked"]:
            steps.append(f"tern plugin link {_quote(install['plugins'] / 'node_modules' / 'omp-stretch' / 'tern-plugin')}")
        relinks = ", which also point Tern's link at the new copy of its Tern plugin" if install["ternLinked"] else ""
        return (f"Run /stretch update in omp, or the command{relinks}. {_RESTART_OMP}", _chain(*steps))
    return (f"Run the command. {_RESTART_OMP}",
            _chain("omp plugin marketplace update arksdev", "omp plugin upgrade omp-compact@arksdev"))


def _status(max_age: float, checkout: Path, fetch: bool = False, parts: bool = True) -> dict:
    """`fetch`: fetch a missing tag whatever happens. Else only the call that asked GitHub
    fetches, so a missing tag costs one fetch a day, never one per check. `parts`: list
    every part of the setup in `components`."""
    plugins = companions.tern_plugins_dir() if parts else None
    installs = companions.installs(plugins) if plugins else []
    answers = latest_releases([PLUGIN_ID, *(install["id"] for install in installs)], max_age)
    answer, requested = answers[PLUGIN_ID]
    release = _release(answer, RELEASES_URL)
    current = installed_version(checkout)
    latest = release["latest"]
    newer = bool(latest) and is_newer(latest, current)
    found = _Parts(release, fetch or requested)
    components = found.rows(plugins, installs, answers) if plugins else []
    if is_package(checkout):
        # The widget never updates itself: its plan is the one its part shows.
        widget = next((row for row in components if row["id"] == "plasma"), None)
        if widget is not None and widget["outdated"]:
            update = {"possible": False, "reason": widget["steps"] or widget["status"], "command": widget["command"]}
        elif newer:
            update = {"possible": False, "reason": "Rebuild the widget from a checkout at the release, and reinstall it.",
                      "command": ""}
        else:
            update = {"possible": False, "reason": "Up to date.", "command": ""}
    else:
        update = found.plan(checkout) if newer else {"possible": False, "reason": "Up to date.", "command": ""}
    status = {
        "current": current, "latest": latest, "newer": newer,
        "url": release["url"], "checkedAt": answer.get("checkedAt"), "update": update,
    }
    if release["error"]:
        status["error"] = release["error"]
    if parts:
        status["components"] = components
    return status


def status(max_age: float = SUCCESS_TTL, checkout: Path = CHECKOUT) -> dict:
    """What `check` prints. The plans' fetches run under the lock too: concurrent fetches clash on refs."""
    with held_lock():
        return _status(max_age, checkout)


def apply_update(checkout: Path = CHECKOUT) -> tuple[int, dict]:
    """Fast-forwards `checkout` to the latest release, or refuses."""
    with held_lock():
        return _apply(checkout)


def _apply(checkout: Path) -> tuple[int, dict]:
    if is_package(checkout):
        plan = _status(SUCCESS_TTL, checkout)["update"]
        error = ("The Plasma widget doesn't update itself: run the command in a terminal." if plan["command"]
                 else f"The Plasma widget doesn't update itself. {plan['reason']}")
        return 1, {"ok": False, "error": error, "command": plan["command"]}
    found = _status(SUCCESS_TTL, checkout, fetch=True, parts=False)
    if not found["newer"]:
        reason = found.get("error") or f"{found['current'] or 'This copy'} is the latest release."
        return 1, {"ok": False, "error": reason, "command": ""}
    plan = found["update"]
    if not plan["possible"]:
        return 1, {"ok": False, "error": plan["reason"], "command": plan["command"]}
    tag = f"v{found['latest']}"
    # A branch moved since the plan was made fails this, never anything worse.
    merged = _git(checkout, "merge", "--ff-only", f"refs/tags/{tag}")
    if merged.returncode != 0:
        return 1, {"ok": False, "error": f"git merge failed: {_first_line(merged.stderr or merged.stdout)}",
                   "command": plan["command"]}
    return 0, {"ok": True, "updated": True, "from": found["current"], "to": found["latest"], "branch": plan["branch"]}


def _tern(*args: str) -> subprocess.CompletedProcess:
    from sterna_agents import tern_bin

    argv = [tern_bin() or "tern", "plugin", *args]
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(argv, 1, "", str(error))


def _failed(done: subprocess.CompletedProcess) -> tuple[int, dict]:
    return 1, {"ok": False, "error": _first_line(done.stderr or done.stdout) or f"exit {done.returncode}"}


def reload_plugin() -> tuple[int, dict]:
    done = _tern("reload", PLUGIN_ID)
    return _failed(done) if done.returncode != 0 else (0, {"ok": True})


# Tern's settings.json names each widget bar entry "<plugin id>/<widget>".
_FORMER_WIDGET = re.compile(r'("id"\s*:\s*")' + re.escape(FORMER_ID) + "/")


def _rename_widgets(settings: Path) -> int:
    """Points the widget bar's entries for the former plugin id at `sterna`, so
    they stay on the bar. Rewrites only those ids; Tern reloads the file."""
    try:
        text = settings.read_text(encoding="utf-8")
    except FileNotFoundError:
        return 0
    renamed, count = _FORMER_WIDGET.subn(r"\g<1>" + PLUGIN_ID + "/", text)
    if count:
        temporary = settings.with_name(f"{settings.name}.{os.getpid()}.tmp")
        temporary.write_text(renamed, encoding="utf-8")
        os.replace(temporary, settings)
    return count


def relink(checkout: Path = CHECKOUT) -> tuple[int, dict]:
    """Renames a `codexbar-agentview` link to this checkout to `sterna`.

    Tern loads a linked package under its manifest's id whatever the link's
    name, and reloads its plugins when a link file changes. Renaming the file
    keeps the plugin linked once throughout: `tern plugin link` beside the old
    link would load it twice and raise a "duplicate id" problem."""
    found = _tern("dir")
    if found.returncode != 0:
        return _failed(found)
    if not found.stdout.strip():
        return 1, {"ok": False, "error": "tern plugin dir printed no folder"}
    plugins = Path(found.stdout.strip())
    try:
        widgets = _rename_widgets(plugins.parent / "settings.json")
    except (OSError, UnicodeError) as error:
        return 1, {"ok": False, "error": str(error)}
    former, current = plugins / f"{FORMER_ID}.path", plugins / f"{PLUGIN_ID}.path"
    try:
        named = former.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        named = ""
    except (OSError, UnicodeError) as error:
        return 1, {"ok": False, "error": str(error)}
    if not named or Path(named).resolve() != (checkout / "tern").resolve():
        return 0, {"ok": True, "relinked": False, "widgets": widgets}
    if current.exists():
        try:
            other = current.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError) as error:
            return 1, {"ok": False, "error": str(error)}
        if Path(other).resolve() != (checkout / "tern").resolve():
            return 1, {"ok": False, "error": f"{current} links {other}, so {former} stays: Tern loads both as one id."}
    try:
        if current.exists():
            former.unlink()
        else:
            os.replace(former, current)
    except FileNotFoundError:
        # Another Tern daemon on this configuration renamed it first.
        pass
    except OSError as error:
        return 1, {"ok": False, "error": str(error)}
    return 0, {"ok": True, "relinked": True, "widgets": widgets}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="whether any part of the setup is out of date")
    check.add_argument("--max-age", type=float, default=SUCCESS_TTL,
                       help="reuse a cached answer younger than this many seconds (default a day)")
    update = commands.add_parser("update", help="how this checkout updates; --apply does it")
    update.add_argument("--apply", action="store_true")
    commands.add_parser("reload", help="load the Tern plugin again")
    commands.add_parser("relink", help="link this checkout as sterna in place of a codexbar-agentview link")
    commands.add_parser("forget", help="delete every cached release answer")
    args = parser.parse_args(argv)
    state_paths.migrate()
    if args.command == "reload":
        code, answer = reload_plugin()
    elif args.command == "relink":
        code, answer = relink()
    elif args.command == "forget":
        code, answer = forget()
    elif args.command == "update" and args.apply:
        code, answer = apply_update()
    else:
        code, answer = 0, status(args.max_age if args.command == "check" else SUCCESS_TTL)
    print(json.dumps(answer))
    return code


if __name__ == "__main__":
    sys.exit(main())
