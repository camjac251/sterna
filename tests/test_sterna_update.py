from __future__ import annotations

import http.server
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "contents" / "scripts" / "sterna_update.py"
sys.path.insert(0, str(SCRIPT_PATH.parent))
SPEC = importlib.util.spec_from_file_location("sterna_update", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
update = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(update)

RELEASE = {"tag_name": "v1.1.0", "html_url": "https://github.com/materemias/sterna/releases/tag/v1.1.0"}


class Scratch(unittest.TestCase):
    """A state directory, a git without the user's configuration, no request to GitHub, and none
    of the user's Tern, omp or Plasma folders: every part a test finds is one it made."""

    def setUp(self) -> None:
        # Resolved: on Windows the temp folder can be an 8.3 short name, which the checks resolve.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.root / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@example.invalid\n")
        self.answer = self.root / "latest.json"
        self.answer.write_text(json.dumps(RELEASE))
        self.agent = self.root / "omp" / "agent"
        self.tern_plugins = self.root / "tern-config" / "plugins"
        env = {
            "XDG_STATE_HOME": str(self.root / "state"), "GIT_CONFIG_GLOBAL": str(self.root / "gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1", update.URL_ENV: self.answer.as_uri(),
            "HOME": str(self.root), "USERPROFILE": str(self.root), "XDG_DATA_HOME": str(self.root / "data"),
            "PI_CODING_AGENT_DIR": str(self.agent), "TERN_CONFIG_DIR": str(self.root / "tern-config"),
            # No such program: the plugin folder is TERN_CONFIG_DIR's, never the real Tern's.
            "TERN_EXE": str(self.root / "no-tern"),
        }
        for patch in (mock.patch.dict(os.environ, env),
                      mock.patch.object(update, "SYSTEM_PLASMOIDS", self.root / "usr" / "plasmoids"),
                      mock.patch.object(update.companions, "DATA_DIR", self.root / "data")):
            self.enterContext(patch)
        for name in ("PI_CONFIG_DIR", "OMP_AGENT_DIR"):
            os.environ.pop(name, None)
        self.state = self.root / "state" / "sterna"


class VersionTests(Scratch):
    def test_versions_compare_as_numbers(self) -> None:
        self.assertTrue(update.is_newer("1.10.0", "1.9.9"))
        self.assertTrue(update.is_newer("2.0.0", "1.99.99"))
        self.assertFalse(update.is_newer("1.0.0", "1.0.0"))
        # A development checkout ahead of the release isn't behind it.
        self.assertFalse(update.is_newer("1.0.0", "1.1.0"))
        self.assertFalse(update.is_newer("1.1.0-rc1", "1.0.0"))
        self.assertFalse(update.is_newer("1.1.0", ""))
        self.assertEqual(update.parse_version("v1.2.3"), (1, 2, 3))
        self.assertIsNone(update.parse_version(None))

    def test_the_installed_version_is_the_manifests_top_one(self) -> None:
        (self.root / "tern").mkdir()
        (self.root / "tern" / "plugin.toml").write_text(
            'id = "x"\nversion = "1.2.3"\n\n[[blocks]]\nversion = "9.9.9"\n')
        self.assertEqual(update.installed_version(self.root), "1.2.3")
        (self.root / "tern" / "plugin.toml").write_text('id = "x"\n[[blocks]]\nversion = "9.9.9"\n')
        self.assertEqual(update.installed_version(self.root), "")

    def test_drafts_prereleases_and_odd_pages_are_refused(self) -> None:
        for body, message in (
            ({**RELEASE, "prerelease": True}, "no published release"),
            ({**RELEASE, "tag_name": "nightly"}, "isn't a version"),
        ):
            self.answer.write_text(json.dumps(body))
            with self.assertRaisesRegex(ValueError, message):
                update.fetch_latest(self.answer.as_uri())
        self.answer.write_text(json.dumps({**RELEASE, "html_url": "javascript:alert(1)"}))
        self.assertEqual(update.fetch_latest(self.answer.as_uri())["url"], update.RELEASES_URL)

    def test_the_request_names_no_user(self) -> None:
        seen: dict = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
                if self.path != "/latest":
                    self.send_error(404, "Not Found")
                    return
                seen.update(self.headers.items())
                body = json.dumps(RELEASE).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/latest"
        self.enterContext(mock.patch.dict(os.environ, {"no_proxy": "*", "NO_PROXY": "*"}))
        self.assertEqual(update.fetch_latest(url)["latest"], "1.1.0")
        self.assertEqual(seen["User-Agent"], "sterna")
        self.assertEqual(seen["Accept"], "application/vnd.github+json")
        self.assertLessEqual(set(seen), {"Host", "User-Agent", "Accept", "Accept-Encoding", "Connection"})
        # GitHub answered: no "couldn't reach" for a missing release or a rate limit.
        with mock.patch.dict(os.environ, {update.URL_ENV: url + "-missing"}), update.held_lock():
            self.assertEqual(update.latest_release()[0]["error"], "GitHub answered 404 Not Found")


class CacheTests(Scratch):
    def release(self, now: float, max_age: float = update.SUCCESS_TTL) -> dict:
        with update.held_lock():
            return update.latest_release(max_age, now=now)[0]

    def test_a_success_is_reused_for_a_day(self) -> None:
        with mock.patch.object(update, "fetch_latest", wraps=update.fetch_latest) as fetch:
            self.assertEqual(self.release(1000)["latest"], "1.1.0")
            self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v1.2.0"}))
            self.assertEqual(self.release(1000 + update.SUCCESS_TTL - 1)["latest"], "1.1.0")
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(self.release(1000 + update.SUCCESS_TTL)["latest"], "1.2.0")
            # --max-age 0 asks again at once.
            self.assertEqual(self.release(1000 + update.SUCCESS_TTL, max_age=0)["latest"], "1.2.0")
            self.assertEqual(fetch.call_count, 3)

    def test_a_failure_waits_an_hour_and_keeps_the_release_known(self) -> None:
        self.release(1000)
        self.answer.unlink()
        failed = self.release(1000 + update.SUCCESS_TTL)
        self.assertIn("Couldn't reach GitHub", failed["error"])
        self.assertEqual(failed["latest"], "1.1.0")
        self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v1.2.0"}))
        with mock.patch.object(update, "fetch_latest", wraps=update.fetch_latest) as fetch:
            # Even a forced check waits out the failure's hour.
            self.assertIn("error", self.release(1000 + update.SUCCESS_TTL + update.FAILURE_TTL - 1, max_age=0))
            self.assertEqual(fetch.call_count, 0)
            again = self.release(1000 + update.SUCCESS_TTL + update.FAILURE_TTL)
        self.assertEqual((again["latest"], "error" in again), ("1.2.0", False))

    def test_forget_deletes_every_cached_answer(self) -> None:
        stretch = self.root / "stretch.json"
        stretch.write_text(json.dumps({**RELEASE, "tag_name": "v0.9.3"}))
        with mock.patch.dict(os.environ, {f"{update.URL_ENV}_OMP_STRETCH": stretch.as_uri()}), update.held_lock():
            self.assertEqual(update.latest_release(repository="omp-stretch")[0]["latest"], "0.9.3")
            update.latest_release()
        (self.state / "agents.json").write_text("{}")
        self.assertEqual(update.forget(), (0, {"ok": True, "removed": ["update_check.json", "update_check_omp-stretch.json"]}))
        self.assertEqual(sorted(path.name for path in self.state.iterdir()), ["agents.json", "update_check.lock"])

    def test_a_clock_set_back_asks_again(self) -> None:
        self.release(5000)
        with mock.patch.object(update, "fetch_latest", wraps=update.fetch_latest) as fetch:
            self.release(4000)
        self.assertEqual(fetch.call_count, 1)

    def test_concurrent_checks_make_one_request(self) -> None:
        # Another poller holds the lock while it asks: this check waits, then reuses its answer.
        holding, release = threading.Event(), threading.Event()

        def other() -> None:
            with update.held_lock():
                holding.set()
                release.wait(5)
                update.latest_release()

        thread = threading.Thread(target=other)
        thread.start()
        self.addCleanup(thread.join)
        holding.wait(5)
        with mock.patch.object(update, "fetch_latest", wraps=update.fetch_latest) as fetch:
            threading.Timer(0.2, release.set).start()
            started = time.monotonic()
            answer = update.status(checkout=self.root)
            waited = time.monotonic() - started
        self.assertGreaterEqual(waited, 0.15)
        self.assertEqual(answer["latest"], "1.1.0")
        # One request, the other poller's (the patch counts every thread's); this check made none.
        self.assertEqual(fetch.call_count, 1)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


class Clone(Scratch):
    """A clone at v1.0.0 of an origin that has v1.1.0."""

    def setUp(self) -> None:
        super().setUp()
        origin, work = self.root / "origin.git", self.root / "work"
        git(self.root, "init", "-q", "--bare", "-b", "master", str(origin))
        git(self.root, "init", "-q", "-b", "master", str(work))
        for version in ("1.0.0", "1.1.0"):
            self.manifest(work, version)
            git(work, "add", "-A")
            git(work, "commit", "-q", "-m", version)
            git(work, "tag", f"v{version}")
        git(work, "push", "-q", "--tags", str(origin), "master")
        self.clone = self.root / "clone"
        git(self.root, "clone", "-q", str(origin), str(self.clone))
        git(self.clone, "reset", "-q", "--hard", "v1.0.0")
        # As a clone made before the release: the tag comes with the update's fetch.
        git(self.clone, "tag", "-d", "v1.1.0")
        self.work, self.origin = work, origin

    @staticmethod
    def manifest(folder: Path, version: str) -> None:
        (folder / "tern").mkdir(parents=True, exist_ok=True)
        (folder / "tern" / "plugin.toml").write_text(f'id = "sterna"\nversion = "{version}"\n')

    def plan(self) -> dict:
        return update.status(checkout=self.clone)["update"]

    def apply(self) -> tuple[int, dict]:
        return update.apply_update(self.clone)


class UpdateTests(Clone):
    """Updating the running checkout."""

    def test_a_clean_branch_fast_forwards_to_the_release(self) -> None:
        found = update.status(checkout=self.clone)
        self.assertEqual((found["current"], found["latest"], found["newer"]), ("1.0.0", "1.1.0", True))
        self.assertEqual(found["update"]["possible"], True, found)
        self.assertIn("merge --ff-only v1.1.0", found["update"]["command"])
        (self.clone / "notes.txt").write_text("untracked stays\n")
        code, answer = self.apply()
        self.assertEqual((code, answer), (0, {"ok": True, "updated": True, "from": "1.0.0", "to": "1.1.0", "branch": "master"}))
        self.assertEqual(update.installed_version(self.clone), "1.1.0")
        self.assertEqual(git(self.clone, "rev-parse", "HEAD"), git(self.work, "rev-parse", "v1.1.0"))
        self.assertTrue((self.clone / "notes.txt").exists())
        self.assertEqual(update.status(checkout=self.clone)["newer"], False)

    def test_uncommitted_changes_refuse(self) -> None:
        self.manifest(self.clone, "1.0.1")
        self.assertIn("uncommitted changes", self.plan()["reason"])
        code, answer = self.apply()
        self.assertEqual((code, answer["ok"]), (1, False))
        # PowerShell 5.1, Windows' default shell, has no `&&`.
        chain = "; if ($?) { git -C" if os.name == "nt" else " && git -C"
        self.assertIn("fetch --tags origin" + chain, answer["command"])
        self.assertIn("1.0.1", (self.clone / "tern" / "plugin.toml").read_text())

    def test_a_detached_head_refuses(self) -> None:
        git(self.clone, "checkout", "-q", "--detach")
        plan = self.plan()
        self.assertEqual((plan["possible"], plan["reason"]), (False, "HEAD is detached, so there is no branch to move forward."))
        self.assertIn("checkout v1.1.0", plan["command"])
        self.assertEqual(self.apply()[0], 1)

    def test_a_diverged_branch_refuses(self) -> None:
        (self.clone / "mine.txt").write_text("local work\n")
        git(self.clone, "add", "mine.txt")
        git(self.clone, "commit", "-q", "-m", "local")
        head = git(self.clone, "rev-parse", "HEAD")
        plan = self.plan()
        self.assertEqual(plan["possible"], False)
        self.assertIn("can't fast-forward", plan["reason"])
        self.assertTrue(plan["command"].endswith("merge v1.1.0"), plan)
        self.assertEqual(self.apply()[0], 1)
        self.assertEqual(git(self.clone, "rev-parse", "HEAD"), head)

    def test_a_folder_that_isnt_its_own_checkout_refuses(self) -> None:
        plain = self.root / "plain"
        self.manifest(plain, "1.0.0")
        self.assertIn("isn't a git checkout", update.status(checkout=plain)["update"]["reason"])
        # Nor does a folder inside another repository count.
        nested = self.clone / "nested"
        self.manifest(nested, "1.0.0")
        self.assertIn("isn't a git checkout", update.status(checkout=nested)["update"]["reason"])
        self.assertEqual(update.apply_update(plain)[0], 1)

    def test_a_tag_origin_lacks_refuses_and_is_fetched_once_a_day(self) -> None:
        self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v1.2.0"}))
        plan = self.plan()
        self.assertEqual((plan["possible"], plan["reason"]), (False, "origin has no tag v1.2.0."))
        # The next checks reuse the day's answer and fetch nothing: Update is offered, and
        # --apply fetches and judges.
        with mock.patch.object(update, "_git", wraps=update._git) as run:
            self.assertEqual(self.plan()["possible"], True)
        self.assertNotIn("fetch", [call.args[1] for call in run.call_args_list])
        code, answer = self.apply()
        self.assertEqual((code, answer["error"]), (1, "origin has no tag v1.2.0."))

    def test_up_to_date_has_nothing_to_apply(self) -> None:
        self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v1.0.0"}))
        found = update.status(checkout=self.clone)
        self.assertEqual((found["newer"], found["update"]["possible"]), (False, False))
        code, answer = self.apply()
        self.assertEqual((code, answer["error"]), (1, "1.0.0 is the latest release."))


class PartsTests(Clone):
    """The parts of a setup `check` lists, each built here from the clone."""

    def setUp(self) -> None:
        super().setUp()
        self.package = self.root / "data" / "plasma" / "plasmoids" / update.APPLET_ID

    def parts(self, checkout: Path | None = None) -> dict[str, dict]:
        return {row["id"]: row for row in update.status(checkout=checkout or self.clone)["components"]}

    def widget(self, version: str, built_from: Path | None = None) -> None:
        (self.package / "contents").mkdir(parents=True, exist_ok=True)
        (self.package / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": update.APPLET_ID, "Version": version}}))
        if built_from is not None:
            (self.package / "contents" / "build.json").write_text(
                json.dumps({"source": str(built_from), "build": str(self.root / "build")}))

    def link_tern(self) -> None:
        self.tern_plugins.mkdir(parents=True, exist_ok=True)
        (self.tern_plugins / "sterna.path").write_text(f"{self.clone / 'tern'}\n")

    def test_a_widget_package_has_its_version_in_metadata_and_never_updates_itself(self) -> None:
        self.widget("1.0.0")
        self.assertEqual(update.installed_version(self.package), "1.0.0")
        found = update.status(checkout=self.package)
        self.assertEqual((found["current"], found["newer"], found["update"]["possible"]), ("1.0.0", True, False))
        code, answer = update.apply_update(self.package)
        self.assertEqual((code, answer["ok"]), (1, False))
        self.assertIn("doesn't update itself", answer["error"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "the Plasma widget is Linux only")
    def test_a_widget_behind_the_release_moves_its_checkout_then_rebuilds(self) -> None:
        self.widget("1.0.0", built_from=self.clone)
        with mock.patch.object(update, "_git", wraps=update._git) as run:
            widget = self.parts()["plasma"]
        # The running clone is the widget's checkout too: its tag is fetched once.
        self.assertEqual([call.args[1] for call in run.call_args_list].count("fetch"), 1)
        self.assertEqual((widget["current"], widget["latest"], widget["outdated"]), ("1.0.0", "1.1.0", True))
        command = widget["command"]
        self.assertTrue(command.startswith(f"git -C {self.clone} fetch --tags origin && "), command)
        self.assertIn(f"merge --ff-only v1.1.0 && cmake -S {self.clone} -B {self.root / 'build'} && ", command)
        self.assertIn(f"&& kpackagetool6 -t Plasma/Applet -u {self.root / 'build' / 'package'}; ", command)
        # Plasma starts again whether or not installing worked.
        self.assertTrue(command.endswith("; systemctl --user start plasma-plasmashell.service"), command)

    @unittest.skipUnless(sys.platform.startswith("linux"), "the Plasma widget is Linux only")
    def test_a_widget_behind_its_checkout_only_rebuilds(self) -> None:
        git(self.clone, "reset", "-q", "--hard", "origin/master")
        self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v1.0.0"}))
        self.widget("1.0.0", built_from=self.clone)
        widget = self.parts()["plasma"]
        self.assertEqual((widget["outdated"], widget["status"]), (True, "Its checkout has 1.1.0: rebuild to install it."))
        self.assertTrue(widget["command"].startswith(f"cmake -S {self.clone} "), widget["command"])
        self.assertNotIn("git ", widget["command"])
        # Built from the checkout as it is, nothing to do.
        self.widget("1.1.0")
        self.assertEqual(self.parts()["plasma"]["outdated"], False)

    @unittest.skipUnless(sys.platform.startswith("linux"), "the Plasma widget is Linux only")
    def test_a_widget_that_records_no_checkout_uses_the_tern_plugins(self) -> None:
        self.link_tern()
        self.widget("1.0.0")
        widget = self.parts()["plasma"]
        self.assertTrue(widget["outdated"])
        self.assertIn("uses the Tern plugin's checkout", widget["steps"])
        self.assertTrue(widget["command"].startswith(f"git -C {self.clone} fetch --tags origin && "), widget["command"])
        self.assertIn(f"&& cmake -S {self.clone} -B {self.clone / 'build'} && ", widget["command"])
        # Its recorded checkout gone, and the Tern plugin's already at the release: a rebuild alone.
        git(self.clone, "reset", "-q", "--hard", "origin/master")
        self.widget("1.0.0", built_from=self.root / "moved-away")
        widget = self.parts()["plasma"]
        self.assertIn("moved-away", widget["steps"])
        self.assertTrue(widget["command"].startswith(f"cmake -S {self.clone} -B {self.clone / 'build'} "), widget["command"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "the Plasma widget is Linux only")
    def test_a_widget_without_any_checkout_builds_a_fresh_clone(self) -> None:
        self.widget("1.0.0", built_from=self.root / "moved-away")
        widget = self.parts()["plasma"]
        self.assertTrue(widget["outdated"])
        self.assertIn("moved-away", widget["steps"])
        self.assertTrue(widget["command"].startswith(f"git clone --branch v1.1.0 {update.CLONE_URL} sterna && "))

    def link_omp_extension(self, target: Path) -> None:
        link = self.agent / "extensions" / update.install_integration.OMP_EXTENSION_NAME
        link.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            link.write_text(update.install_integration._omp_loader(target), encoding="utf-8")
        else:
            link.symlink_to(target)

    def test_the_omp_extension_follows_the_tern_checkout(self) -> None:
        extension = self.clone / "omp-extension" / "waitingfor.ts"
        extension.parent.mkdir()
        extension.write_text("export default function () {}\n")
        self.link_tern()
        self.link_omp_extension(extension)
        parts = self.parts()
        self.assertEqual(list(parts), ["tern", "omp"])
        self.assertEqual((parts["tern"]["current"], parts["tern"]["outdated"]), ("1.0.0", True))
        self.assertIn("merge --ff-only v1.1.0", parts["tern"]["command"])
        extension_part = parts["omp"]
        self.assertEqual((extension_part["current"], extension_part["outdated"], extension_part["command"]),
                         ("1.0.0", True, ""))
        self.assertIn("updating the Tern plugin updates it", extension_part["steps"])
        self.assertIn("/restart", extension_part["steps"])

    def test_a_broken_omp_extension_link_says_how_to_reinstall_it(self) -> None:
        self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v1.0.0"}))
        gone = self.root / "gone" / "omp-extension" / "waitingfor.ts"
        self.link_omp_extension(gone)
        extension_part = self.parts()["omp"]
        self.assertEqual((extension_part["outdated"], extension_part["status"]), (True, f"Broken link to {gone}."))
        self.assertIn("Sterna: Install omp extension", extension_part["steps"])
        self.assertIn("Settings › Agents › Install", extension_part["steps"])
        self.assertTrue(extension_part["command"].endswith(" --omp-extension"), extension_part["command"])

    def companion_checkout(self, name: str, tag: str, entry: str) -> Path:
        repository = self.root / "code" / name
        (repository / entry).parent.mkdir(parents=True, exist_ok=True)
        (repository / entry).write_text("export {}\n")
        git(self.root, "init", "-q", "-b", "master", str(repository))
        git(repository, "add", "-A")
        git(repository, "commit", "-q", "-m", tag)
        git(repository, "tag", tag)
        return repository

    def test_a_companion_checkout_behind_its_release(self) -> None:
        stretch = self.companion_checkout("omp-stretch", "v0.9.0", "stretch.ts")
        awui = self.companion_checkout("tern-awui", "v0.15.1", "tern-plugin/plugin.toml")
        self.agent.mkdir(parents=True)
        (self.agent / "settings.json").write_text(json.dumps({"extensions": [str(stretch / "stretch.ts")]}))
        self.tern_plugins.mkdir(parents=True)
        (self.tern_plugins / "tern-awui.path").write_text(f"{awui / 'tern-plugin'}\n")
        for name, tag in (("omp-stretch", "v0.9.3"), ("tern-awui", "v0.15.1")):
            answer = self.root / f"{name}.json"
            answer.write_text(json.dumps({"tag_name": tag, "html_url": f"https://github.com/x/{name}/releases/tag/{tag}"}))
            os.environ[f"{update.URL_ENV}_{name.upper().replace('-', '_')}"] = answer.as_uri()
        parts = self.parts()
        self.assertEqual(list(parts), ["tern-awui", "omp-stretch"])
        behind = parts["omp-stretch"]
        self.assertEqual((behind["current"], behind["latest"], behind["outdated"], behind["companion"]),
                         ("0.9.0", "0.9.3", True, True))
        self.assertEqual(behind["command"], f"git -C {update._quote(stretch)} pull --ff-only")
        self.assertEqual(behind["url"], "https://github.com/materemias/omp-stretch#updates")
        current = parts["tern-awui"]
        self.assertEqual((current["current"], current["outdated"], current["command"]), ("0.15.1", False, ""))
        self.assertTrue((self.state / "update_check_omp-stretch.json").is_file())


FAKE_TERN = '''import json, os, re, sys
from pathlib import Path
plugins = Path(os.environ["FAKE_TERN_PLUGINS"])
with open(plugins.parent / "calls.jsonl", "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
verb, *rest = sys.argv[2:]
if verb == "dir":
    print(plugins)
elif verb == "link":
    found = re.search(r'^id = "([^"]+)"', Path(rest[0], "plugin.toml").read_text(), re.M)
    (plugins / f"{found[1]}.path").write_text(rest[0] + "\\n")
elif verb == "unlink":
    link = plugins / f"{rest[0]}.path"
    if not link.exists():
        sys.exit(f"tern plugin: no plugin {rest[0]} in {plugins}")
    link.unlink()
'''


class RelinkTests(Scratch):
    """A Tern plugins directory and a fake `tern` that links, unlinks and logs its calls."""

    def setUp(self) -> None:
        super().setUp()
        self.plugins = self.root / "config" / "plugins"
        self.plugins.mkdir(parents=True)
        self.checkout = self.root / "checkout"
        UpdateTests.manifest(self.checkout, "1.1.0")
        if os.name == "nt":
            script = self.root / "fake_tern.py"
            script.write_text(FAKE_TERN)
            fake = self.root / "tern.cmd"
            fake.write_text(f'@"{sys.executable}" "{script}" %*\n')
        else:
            fake = self.root / "tern"
            fake.write_text(f"#!{sys.executable}\n" + FAKE_TERN)
            fake.chmod(0o755)
        for patch in (mock.patch.dict(os.environ, {"FAKE_TERN_PLUGINS": str(self.plugins)}),
                      mock.patch("sterna_agents.tern_bin", return_value=str(fake))):
            self.enterContext(patch)

    def calls(self) -> list[str]:
        log = self.root / "config" / "calls.jsonl"
        return [json.loads(line)[1] for line in log.read_text().splitlines()] if log.exists() else []

    def links(self) -> list[str]:
        return sorted(path.name for path in self.plugins.iterdir())

    def test_a_former_link_to_this_checkout_becomes_sternas(self) -> None:
        (self.plugins / "codexbar-agentview.path").write_text(f"{self.checkout / 'tern'}\n")
        self.assertEqual(update.relink(self.checkout), (0, {"ok": True, "relinked": True, "widgets": 0}))
        self.assertEqual(self.links(), ["sterna.path"])
        self.assertEqual(Path((self.plugins / "sterna.path").read_text().strip()), self.checkout / "tern")
        # A rename, never `tern plugin link` beside the old link: that loads the plugin twice.
        self.assertEqual(self.calls(), ["dir"])

    def test_other_links_stay(self) -> None:
        self.assertEqual(update.relink(self.checkout), (0, {"ok": True, "relinked": False, "widgets": 0}))
        (self.plugins / "codexbar-agentview.path").write_text(f"{self.root / 'other' / 'tern'}\n")
        self.assertEqual(update.relink(self.checkout), (0, {"ok": True, "relinked": False, "widgets": 0}))
        self.assertEqual(self.links(), ["codexbar-agentview.path"])
        self.assertEqual(self.calls(), ["dir", "dir"])

    def test_an_existing_sterna_link_stays_and_the_former_goes(self) -> None:
        (self.plugins / "codexbar-agentview.path").write_text(f"{self.checkout / 'tern'}\n")
        (self.plugins / "sterna.path").write_text(f"{self.checkout / 'tern'}\n")
        self.assertEqual(update.relink(self.checkout), (0, {"ok": True, "relinked": True, "widgets": 0}))
        self.assertEqual(self.links(), ["sterna.path"])

    def test_a_sterna_link_to_another_checkout_keeps_both(self) -> None:
        (self.plugins / "codexbar-agentview.path").write_text(f"{self.checkout / 'tern'}\n")
        (self.plugins / "sterna.path").write_text(f"{self.root / 'other' / 'tern'}\n")
        code, answer = update.relink(self.checkout)
        self.assertEqual((code, answer["ok"]), (1, False))
        self.assertEqual(self.links(), ["codexbar-agentview.path", "sterna.path"])

    def test_widget_bar_entries_follow_the_new_id(self) -> None:
        settings = self.root / "config" / "settings.json"
        settings.write_text(
            '{\n  "widgets": [\n    {\n      "id": "codexbar-agentview/claude",\n      "style": "bar"\n    },\n'
            '    {"id": "codexbar-agentview-fork/x"},\n    {"id": "clock/time", "note": "codexbar-agentview/"}\n  ]\n}\n')
        self.assertEqual(update.relink(self.checkout), (0, {"ok": True, "relinked": False, "widgets": 1}))
        # Only the former plugin's widget ids change; formatting and every other value stay.
        self.assertEqual(settings.read_text(), (
            '{\n  "widgets": [\n    {\n      "id": "sterna/claude",\n      "style": "bar"\n    },\n'
            '    {"id": "codexbar-agentview-fork/x"},\n    {"id": "clock/time", "note": "codexbar-agentview/"}\n  ]\n}\n'))


class CommandLineTests(Scratch):
    def test_check_prints_json(self) -> None:
        # Not newer than this checkout, so no git command reaches its real origin.
        self.answer.write_text(json.dumps({**RELEASE, "tag_name": "v0.0.1"}))
        env = dict(os.environ, HOME=str(self.root))
        done = subprocess.run([sys.executable, str(SCRIPT_PATH), "check"], capture_output=True, text=True,
                              env=env, check=False, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        answer = json.loads(done.stdout)
        self.assertEqual((answer["latest"], answer["newer"]), ("0.0.1", False))
        self.assertEqual(set(answer) - {"error"}, {"current", "latest", "newer", "url", "checkedAt", "update", "components"})
        self.assertTrue((self.state / update.CACHE_NAME).is_file())


if __name__ == "__main__":
    unittest.main()
