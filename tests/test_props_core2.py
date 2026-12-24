from __future__ import annotations

import contextlib
import datetime as dt
import errno
import importlib.util
import io
import json
import os
import shlex
import signal
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from hypothesis import example
from props import fixes, given, property_settings, st
import test_sterna_fetch as fetch_tests
import test_sterna_focus as focus_tests
import test_install_integration as integration_tests
import test_sterna_update as update_tests

fetch = fetch_tests.fetch
focus = focus_tests.focus
state = fetch.state_paths
NOW = dt.datetime(2026, 11, 20, 12, tzinfo=dt.timezone.utc)
SID = st.uuids().map(str)
NAME = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _-é", min_size=1, max_size=18).filter(lambda value: bool(value.strip()))


def folder_name(name: str) -> str:
    """`name` as a folder can end on this platform: Windows drops trailing spaces."""
    return name.rstrip() if os.name == "nt" else name


@contextlib.contextmanager
def usage():
    # unittest's setUp is not run between Hypothesis examples. Each example owns
    # its complete cache, environment and cleanup stack instead.
    fixture = fetch_tests.UsageCacheTests(methodName="runTest")
    fixture.setUp()
    fixture.now = NOW
    try:
        with mock.patch.object(fetch._dt, "datetime", wraps=dt.datetime) as clock:
            clock.now.return_value = NOW
            yield fixture
    finally:
        fixture.doCleanups()


@contextlib.contextmanager
def installer(home: Path, config: str = "", data: str = ""):
    environment = {
        "HOME": str(home), "USERPROFILE": str(home),
        "XDG_CONFIG_HOME": config, "XDG_DATA_HOME": data,
        "XDG_STATE_HOME": str(home / "state"),
    }
    with mock.patch.dict(os.environ, environment), mock.patch.object(Path, "home", return_value=home):
        for name in ("OMP_AGENT_DIR", "PI_CODING_AGENT_DIR"):
            os.environ.pop(name, None)
        spec = importlib.util.spec_from_file_location("props_core2_installer", integration_tests.SCRIPT_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        script = home / "focus.py"
        script.write_text("# fixture\n")
        module.FOCUS_SCRIPT_PATH = script
        with mock.patch.object(module.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            yield module


@contextlib.contextmanager
def sessions(root: Path, rows=(), history=()):
    path = root / "agents.json"
    path.write_text(json.dumps({"agents": list(rows), "history": list(history)}))
    with (
        mock.patch.object(focus, "AGGREGATE_PATH", path),
        mock.patch.object(focus, "USE_KWIN", False),
        mock.patch.object(focus.agents, "_PROC_NAMES", {}),
        mock.patch.object(focus.agents, "_pgrep", return_value=[]),
        mock.patch.object(focus.agents, "_omp_log_files", return_value={}),
        mock.patch.object(focus.agents, "_extension_session", return_value=""),
        mock.patch.object(focus.time, "monotonic", return_value=1000.0),
        contextlib.redirect_stderr(io.StringIO()),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        yield path


def history_record(sid, cwd, provider="omp", host="tern"):
    return {"provider": provider, "sessionId": sid, "cwd": cwd, "host": host,
            "resumeCommand": focus.agents._resume_command(provider, sid, cwd, True)}


class UsageProperties(unittest.TestCase):
    @fixes("b3a7d55")
    @property_settings
    @given(start=st.integers(0, 100), duration=st.integers(0, 100), gap=st.integers(1, 1400),
           before=st.integers(0, 100), after=st.integers(0, 100),
           shift=st.one_of(st.none(), st.integers(-900, 1800)))
    def test_thinning_never_erases_a_reset_or_unobserved_gap(self, start, duration, gap, before, after, shift):
        base = int((NOW - dt.timedelta(days=3)).timestamp()) // 1800 * 1800
        reset = base + 3600
        first = [base + start, base + start + duration, before, reset]
        second = [first[1] + gap, first[1] + gap + 10, after, None if shift is None else reset + shift]
        history = {"window": [first[:], second[:]]}
        fetch._usage_history_prune(history, NOW)
        # Independent requirements: >15m without observation, a >0.5 point
        # usage drop or a reset moved >10m all mark a new run.
        boundary = gap > 900 or after < before - 0.5 or (shift is not None and shift > 600)
        expected = [first, second] if boundary else [[first[0], second[1], after, second[3]]]
        self.assertEqual(history["window"], expected)

    @fixes("817f7a3")
    @property_settings
    @given(cents=st.integers(0, 999999999), fallback=st.integers(0, 999999999),
           use_details=st.booleans(), allowance=st.one_of(st.none(), st.integers(1, 100000)),
           monthly=st.integers(0, 200000))
    def test_openrouter_shows_real_balance_not_placeholder_usage(self, cents, fallback, use_details, allowance, monthly):
        money = f"${cents / 100:,.2f}"
        usage_record = {"primary": {"usedPercent": 100}, "loginMethod": f"Balance: ${fallback / 100:,.2f}",
                        "details": [{"title": "Unrelated", "rows": [{"label": "Remaining", "value": "$999"}]}]}
        if use_details:
            usage_record["details"].append({"title": "Credits", "rows": [{"label": "Remaining", "value": money}]})
        if allowance is not None:
            usage_record["openRouterUsage"] = {"keyLimit": allowance, "keyUsageMonthly": monthly}
        result = fetch._normalize_record("openrouter", {"usage": usage_record})
        if allowance is None:
            self.assertIsNone(result["primary"])
            self.assertEqual(result["balanceText"], f"${(cents if use_details else fallback) / 100:.2f} left")
        else:
            self.assertAlmostEqual(result["primary"]["usedPercent"], min(100, monthly * 100 / allowance))
            self.assertIsNone(result["balanceText"])

    @fixes("889f763", "da77fdc")
    @property_settings
    @given(age=st.integers(0, 599), failures=st.integers(0, 4), used=st.integers(0, 100),
           interval=st.integers(1, 300))
    def test_source_late_usage_stays_last_known_through_cache_and_shared_adoption(self, age, failures, used, interval):
        with usage() as fixture:
            fixture.measured = NOW - dt.timedelta(seconds=age)
            with mock.patch.object(fetch.time, "time", return_value=NOW.timestamp()):
                late = fetch._meridian_stale(fixture.record("claude", used=used), {
                    "stale": True, "fetchedAt": fixture.measured.timestamp() * 1000,
                    "failure": {"reason": "rate_limited", "consecutiveFailures": failures}})
            fixture.snapshot([late], providers="claude")
            before = fixture.cache_path.read_bytes()
            with mock.patch.object(fetch, "_claim_fetch", return_value=[]):
                [restored] = fixture.snapshot(providers="claude", min_interval=interval)["providers"]
            self.assertTrue(restored["stale"])
            self.assertTrue(restored["sourceStale"])
            self.assertEqual(restored["refreshError"], "" if failures < 2 else "Meridian refresh failed (rate_limited)")
            self.assertEqual(restored["primary"]["usedPercent"], used)
            self.assertEqual(fixture.cache_path.read_bytes(), before)

    @fixes("da77fdc")
    @property_settings
    @given(interval=st.integers(1, 300), offset=st.integers(-2, 2), explicit=st.booleans(), used=st.integers(0, 100))
    def test_shared_freshness_uses_requesting_cadence_without_renewing_measurement(self, interval, offset, explicit, used):
        age = 2 * interval + 30 + offset
        with usage() as fixture:
            fixture.measured = NOW - dt.timedelta(seconds=age)
            fixture.snapshot([fixture.record(used=used)])
            before = fixture.cache_path.read_bytes()
            with mock.patch.object(fetch, "_claim_fetch", return_value=[]):
                result = fixture.snapshot(cache_only=explicit, min_interval=interval)
            [record] = result["providers"]
            self.assertEqual(record["stale"], explicit or offset > 0)
            self.assertEqual(dt.datetime.fromisoformat(record["cachedAt"]), fixture.measured)
            self.assertEqual(record["primary"]["usedPercent"], used)
            self.assertEqual(bool(result.get("sharedCache")), not explicit)
            self.assertEqual(fixture.cache_path.read_bytes(), before)

    @fixes("e7ce390")
    @property_settings
    @given(first=NAME, second=NAME.filter(lambda value: bool(value.strip())))
    def test_cache_reread_exposes_changed_login_scope_and_drops_old_readings(self, first, second):
        with usage() as fixture:
            auth = fixture.home / ".codex/auth.json"
            auth.parent.mkdir()
            auth.write_text(json.dumps({"tokens": {"account_id": first}}))
            fixture.measured = NOW
            fresh = fixture.snapshot([fixture.record()])
            old_scope = fresh["providers"][0]["sourceScope"]
            same = fixture.snapshot(cache_only=True)
            self.assertEqual(same["scopes"]["codex"], old_scope)
            auth.write_text(json.dumps({"tokens": {"account_id": first + "-changed-" + second}}))
            changed = fixture.snapshot(cache_only=True)
            self.assertEqual(changed["providers"], [])
            self.assertNotEqual(changed["scopes"]["codex"], old_scope)

    @fixes("5173c54")
    @property_settings
    @given(emails=st.lists(st.text(alphabet="abcxyzABCXYZ012", min_size=1, max_size=10).map(lambda s: s + "@example.com"),
                           min_size=2, max_size=10, unique_by=str.casefold),
           anonymous=st.integers(0, 2))
    def test_fetch_and_cache_publish_the_same_case_insensitive_account_order(self, emails, anonymous):
        with usage() as fixture:
            fixture.measured = NOW
            records = [fixture.record(account=email, used=i) for i, email in enumerate(emails)]
            records.extend(fixture.record(account=None, used=90 + i) for i in range(anonymous))
            expected = sorted(emails, key=str.casefold) + [None] * anonymous
            for result in (fixture.snapshot(records), fixture.snapshot(cache_only=True)):
                self.assertEqual([r["accountEmail"] for r in result["providers"]], expected)
                self.assertTrue(all(r["accountCount"] == len(records) for r in result["providers"]))


class FocusProperties(unittest.TestCase):
    @fixes("155da9f", "1e22e68")
    @property_settings
    @given(sid=SID, other=SID, order=st.lists(st.sampled_from(["reserve", "launch"]), min_size=2, max_size=8))
    def test_reserve_and_launch_share_one_startup_owner(self, sid, other, order):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cwd = str(root / "project")
            events = []
            def terminal(argv, **kwargs):
                if "new" in argv:
                    events.append(argv)
                    return subprocess.CompletedProcess(argv, 0, '{"block": 9}', "")
                return subprocess.CompletedProcess(argv, 0, "", "")
            with sessions(root, history=[history_record(sid, cwd), history_record(other, cwd)]), \
                    mock.patch.object(focus.agents, "tern_window_pids", return_value=[70]), \
                    mock.patch.object(focus.agents, "tern_bin", return_value="tern"), \
                    mock.patch.object(focus.subprocess, "run", side_effect=terminal):
                actions = {"reserve": lambda value: focus.reserve("omp", value, cwd),
                           "launch": lambda value: focus.launch("omp", value)}
                results = [actions[action](sid) for action in order]
                self.assertEqual(results, [0] + [5] * (len(order) - 1))
                self.assertEqual(len(events), int(order[0] == "launch"))
                if other != sid:
                    self.assertEqual(focus.reserve("omp", other, cwd), 0)

    @fixes("1e22e68")
    @property_settings
    @given(sid=SID, mode=st.sampled_from(["current", "other-token", "other-boot", "expired"]),
           advance=st.integers(1, 100))
    def test_release_cannot_clear_another_or_expired_reservation(self, sid, mode, advance):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with sessions(root), mock.patch.object(focus.agents, "_read_boot_id", return_value="boot-one"):
                self.assertEqual(focus.reserve("omp", sid, str(root)), 0)
                path = focus._reservation_path("omp", sid)
                owner = json.loads(path.read_text())
                token = str(owner["expiresAt"])
                if mode == "other-token":
                    token = str(owner["expiresAt"] + advance)
                elif mode == "other-boot":
                    owner["bootId"] = "boot-two"
                    path.write_text(json.dumps(owner))
                before = path.read_bytes()
                with mock.patch.object(focus.time, "monotonic", return_value=owner["expiresAt"] + advance if mode == "expired" else 1000):
                    self.assertEqual(focus.release("omp", sid, token), 0)
                if mode == "current":
                    self.assertFalse(path.exists())
                    self.assertEqual(focus.reserve("omp", sid, str(root)), 0)
                else:
                    self.assertEqual(path.read_bytes(), before)

    @fixes("99c8ff8")
    @property_settings
    @given(sid=SID, pid=st.one_of(st.none(), st.integers(2, 100000)), alive=st.booleans())
    def test_a_stale_live_row_blocks_only_while_its_process_runs(self, sid, pid, alive):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            row = {"provider": "omp", "sessionId": sid, "cwd": str(root)}
            if pid is not None:
                row["pid"] = pid
            with sessions(root, rows=[row]), mock.patch.object(focus, "_exited", return_value=not alive):
                self.assertEqual(focus.reserve("omp", sid, str(root)), 5 if pid is None or alive else 0)

    @fixes("627b87b", "c64d1d8", "575425b")
    @property_settings
    @given(sid=SID, neighbor=SID, clue=st.sampled_from(["none", "argv", "log"]),
           same_folder=st.booleans(), background=st.booleans())
    def test_reopen_checks_its_folder_but_named_neighbors_do_not_block_it(self, sid, neighbor, clue, same_folder, background):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cwd = str(root / "project")
            logs = root / ".omp/logs"
            logs.mkdir(parents=True)
            log = logs / "omp.2026-11-20.77.log"
            log.write_text(json.dumps({"sessionId": neighbor}) + "\n")
            with sessions(root), mock.patch.object(Path, "home", return_value=root), \
                    mock.patch.object(focus.agents, "_pgrep", side_effect=lambda _, services=False: [77] if services == background else []), \
                    mock.patch.object(focus.agents, "_omp_log_files", return_value={77: [str(log)]} if clue == "log" else {}), \
                    mock.patch.object(focus.agents, "_start_ms", return_value=int(NOW.timestamp() * 1000)), \
                    mock.patch.object(focus.agents, "_TRANSCRIPT_CACHE", {}), \
                    mock.patch.object(focus.agents, "_open_paths", return_value=[]), \
                    mock.patch.object(focus.agents, "_argv_of", return_value=["omp", "--resume", neighbor] if clue == "argv" else ["omp"]), \
                    mock.patch.object(focus.agents, "_cwd_of", return_value=cwd if same_folder else str(root / "elsewhere")):
                if clue != "none" and neighbor == sid:
                    expected = 5
                elif clue == "none" and same_folder and not background:
                    expected = 11
                else:
                    expected = 0
                self.assertEqual(focus.reserve("omp", sid, cwd), expected)
                # Always exercise the known-writer branch as well as neighboring
                # session identities generated independently above.
                if clue != "none" and neighbor != sid:
                    self.assertEqual(focus.reserve("omp", neighbor, cwd), 5)

    @unittest.skipUnless(sys.platform == "linux", "Codex's /proc fd visibility optimization is Linux-only")
    @fixes("7740c3d", "575425b")
    @property_settings
    @given(sid=SID, visible=st.lists(st.booleans(), min_size=1, max_size=5), held=st.booleans())
    def test_codex_unknown_neighbors_are_safe_only_with_complete_fd_visibility(self, sid, visible, held):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cwd = str(root / "project")
            pids = list(range(70, 70 + len(visible)))
            real_listdir = os.listdir
            real_readlink = os.readlink
            def listdir(path):
                text = os.fspath(path)
                if text.startswith("/proc/") and text.endswith("/fd"):
                    pid = int(text.split("/")[2])
                    if not visible[pids.index(pid)]:
                        raise PermissionError(errno.EACCES, "hidden fd directory")
                    return ["4"]
                return real_listdir(path)
            def readlink(path, *args, **kwargs):
                text = os.fspath(path)
                if text.startswith("/proc/") and "/fd/" in text:
                    return "/dev/null"
                return real_readlink(path, *args, **kwargs)
            with sessions(root), \
                    mock.patch.object(focus.agents, "_pgrep", side_effect=lambda _, services=False: [] if services else pids), \
                    mock.patch.dict(focus.agents._INFO_FN, {"codex": lambda pid: {"cwd": cwd, "identityExact": False}}), \
                    mock.patch.object(focus.agents, "_argv_of", return_value=["codex"]), \
                    mock.patch.object(focus.agents, "_cwd_of", return_value=cwd), \
                    mock.patch.object(focus.agents, "_environ_value", return_value=""), \
                    mock.patch.object(focus.agents, "_open_paths", side_effect=lambda pid: [str(root / ".codex/sessions" / f"rollout-any-{sid}.jsonl")] if held and pid == pids[0] else []), \
                    mock.patch.object(Path, "home", return_value=root), \
                    mock.patch.object(os, "listdir", side_effect=listdir), mock.patch.object(os, "readlink", side_effect=readlink):
                if held:
                    expected = 5
                elif all(visible):
                    expected = 0
                else:
                    expected = 11
                self.assertEqual(focus.reserve("codex", sid, cwd), expected)

    @fixes("00cdbe9", "30e3155")
    @property_settings
    @given(ages=st.lists(st.tuples(st.integers(0, 200000), st.one_of(st.none(), st.integers(0, 200000)), st.booleans()),
                        min_size=1, max_size=8), keep_index=st.integers(0, 7))
    def test_pruning_removes_only_unused_unlocked_lock_and_reservation_pairs(self, ages, keep_index):
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            root = Path(directory)
            now = 2000000.0
            locks = []
            for i, (lock_age, reservation_age, locked) in enumerate(ages):
                path = root / f"agents.json.{i}.startup.lock"
                reservation = path.with_suffix(".json")
                # An orphan reservation must be collected too.
                if i % 2 == 0 or locked:
                    path.touch()
                    os.utime(path, (now - lock_age, now - lock_age))
                if reservation_age is not None:
                    reservation.write_text("{}")
                    os.utime(reservation, (now - reservation_age, now - reservation_age))
                if locked:
                    handle = stack.enter_context(open(path, "r+"))
                    state.lock(handle.fileno())
                locks.append((path, reservation, lock_age, reservation_age, locked))
            keep = locks[keep_index % len(locks)][0]
            with mock.patch.object(focus, "AGGREGATE_PATH", root / "agents.json"), mock.patch.object(focus.time, "time", return_value=now):
                focus._prune_startup_locks(root, keep)
            for i, (path, reservation, age, reservation_age, locked) in enumerate(locks):
                existed = i % 2 == 0 or locked
                removable = path != keep and not locked and (not existed or age >= 86400) and (reservation_age is None or reservation_age >= 86400)
                self.assertEqual(reservation.exists(), reservation_age is not None and not removable)
                self.assertEqual(path.exists(), existed and not removable)

    @unittest.skipIf(state.WINDOWS, "POSIX allows pruning an inode a waiter has open")
    @fixes("00cdbe9")
    @property_settings
    @given(rotations=st.integers(1, 4))
    def test_waiter_on_a_pruned_inode_rejoins_the_current_lock(self, rotations):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.startup.lock"
            real_lock = state.lock
            remaining = rotations
            def lock(fd, blocking=True):
                nonlocal remaining
                if blocking and remaining:
                    # The pruner won before this waiter acquired its old fd.
                    path.unlink()
                    path.touch()
                    remaining -= 1
                return real_lock(fd, blocking=blocking)
            with mock.patch.object(state, "lock", side_effect=lock):
                with focus._startup_lock(path):
                    with open(path, "r+") as contender:
                        self.assertFalse(real_lock(contender.fileno(), blocking=False))
            with open(path, "r+") as contender:
                self.assertTrue(real_lock(contender.fileno(), blocking=False))

    @fixes("30e3155")
    @property_settings
    @given(age=st.integers(86401, 200000), payload=NAME)
    def test_pruner_rechecks_a_reservation_refreshed_before_it_acquired_the_lock(self, age, payload):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "agents.json.other.startup.lock"
            reservation = path.with_suffix(".json")
            now = 2000000.0
            path.touch()
            reservation.write_text("old")
            for candidate in (path, reservation):
                os.utime(candidate, (now - age, now - age))
            real_lock = state.lock
            def lock(fd, blocking=True):
                acquired = real_lock(fd, blocking=blocking)
                if acquired and not blocking:
                    reservation.write_text(payload)
                    os.utime(reservation, (now, now))
                return acquired
            with mock.patch.object(state, "lock", side_effect=lock), \
                    mock.patch.object(focus, "AGGREGATE_PATH", root / "agents.json"), \
                    mock.patch.object(focus.time, "time", return_value=now):
                focus._prune_startup_locks(root, keep=root / "keep")
            self.assertEqual(reservation.read_text(), payload)
            self.assertTrue(path.exists())

    @unittest.skipIf(state.WINDOWS, "kitty is unavailable on Windows")
    @fixes("56629a8")
    @property_settings
    @given(sid=SID, cwd_name=NAME, launch_ok=st.booleans(), agent_pid=st.integers(100, 100000))
    def test_teleport_closes_old_shell_only_after_new_tab_acknowledgement(self, sid, cwd_name, launch_ok, agent_pid):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cwd = str(root / cwd_name)
            shell, kitty = agent_pid + 1, agent_pid + 2
            events = []
            def run(argv, **kwargs):
                if "new" in argv:
                    events.append(("tab", argv))
                    return subprocess.CompletedProcess(argv, 0 if launch_ok else 1, '{"block": 9}', "refused")
                return subprocess.CompletedProcess(argv, 0, "", "")
            row = {"provider": "omp", "sessionId": sid, "pid": agent_pid, "host": "kitty"}
            info = {"sessionId": sid, "identityExact": True, "state": "idle", "cwd": cwd}
            with sessions(root, rows=[row]), \
                    mock.patch.dict(focus.agents._INFO_FN, {"omp": lambda pid: info}), \
                    mock.patch.object(focus.agents, "_parent_walk_for_host", return_value=("kitty", [])), \
                    mock.patch.object(focus.agents, "_ppid_of", side_effect=lambda pid: shell if pid == agent_pid else kitty), \
                    mock.patch.object(focus.agents, "_comm_of", side_effect=lambda pid: "sh" if pid == shell else "kitty"), \
                    mock.patch.object(focus.agents, "tern_window_pids", return_value=[70]), \
                    mock.patch.object(focus.agents, "tern_bin", return_value="tern"), \
                    mock.patch.object(focus, "_exited", return_value=True), \
                    mock.patch.object(focus.os, "kill", side_effect=lambda pid, sig: events.append(("signal", pid, sig))), \
                    mock.patch.object(focus.subprocess, "run", side_effect=run):
                self.assertEqual(focus.teleport("omp", sid), 0 if launch_ok else 8)
            self.assertEqual(events[0], ("signal", agent_pid, signal.SIGHUP))
            self.assertEqual(events[1][0], "tab")
            self.assertEqual(events[2:], [("signal", shell, signal.SIGHUP)] if launch_ok else [])
            self.assertIn(cwd, events[1][1])

    @unittest.skipIf(state.WINDOWS, "kitty is unavailable on Windows")
    @fixes("56629a8")
    @property_settings
    @given(sid=SID, installed=st.booleans(), exit_code=st.one_of(st.none(), st.integers(0, 255)))
    def test_launch_reports_a_missing_or_dying_kitty_as_failure(self, sid, installed, exit_code):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = history_record(sid, str(root), host="kitty")
            with sessions(root, history=[record]), \
                    mock.patch.object(focus.sys, "platform", "linux"), \
                    mock.patch.object(focus.shutil, "which", return_value="/fixture/kitty" if installed else None), \
                    mock.patch.object(focus.time, "sleep"), \
                    mock.patch.object(focus.subprocess, "Popen", return_value=mock.Mock(pid=90, **{"poll.return_value": exit_code})) as spawn:
                self.assertEqual(focus.launch("omp", sid), 0 if installed and exit_code in (None, 0) else 8)
                self.assertEqual(spawn.call_count, int(installed))

    @fixes("56629a8")
    @property_settings
    @given(pids=st.lists(st.integers(2, 99999), min_size=1, max_size=5, unique=True),
           matched=st.booleans(), polls_before_match=st.integers(0, 4))
    def test_kwin_focus_success_requires_window_match_acknowledgement(self, pids, matched, polls_before_match):
        polls = 0
        paths = []
        def qdbus(argv, **kwargs):
            nonlocal polls
            method = argv[3].rsplit(".", 1)[-1]
            out = ""
            if method == "loadScript":
                paths.append(Path(argv[4]))
                out = "7"
            elif method == "isScriptLoaded":
                self.assertTrue(paths[0].exists())
                polls += 1
                out = "false" if matched and polls > polls_before_match else "true"
            return subprocess.CompletedProcess(argv, 0, out, "")
        with mock.patch.object(focus.subprocess, "run", side_effect=qdbus), mock.patch.object(focus.time, "sleep"):
            self.assertEqual(focus._kwin_activate(pids), matched)
        self.assertTrue(paths)
        self.assertFalse(paths[0].exists())

    @fixes("c58782a", "56629a8")
    @property_settings
    @given(sid=st.text(alphabet="abc012 é/?%#\\", min_size=1, max_size=18).filter(lambda value: bool(value.strip())),
           env=NAME, threads=st.lists(NAME, min_size=1, max_size=6, unique=True))
    def test_url_focus_opens_latest_native_t3_thread_and_decodes_session(self, sid, env, threads):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "environment-id").write_text(env + "\n")
            with contextlib.closing(sqlite3.connect(root / "statev2.sqlite")) as db:
                db.execute("CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, updated_at TEXT, payload_json TEXT)")
                for i, thread in enumerate(threads):
                    db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES (?, ?, ?)",
                               (thread, f"{i:04}", json.dumps({"nativeThreadRef": {"nativeId": sid}})))
                db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES (NULL, '9999', ?)",
                           (json.dumps({"nativeThreadRef": {"nativeId": sid}}),))
                db.commit()
            row = {"provider": "codex", "sessionId": sid, "pid": 70, "host": "t3code"}
            with sessions(root, rows=[row]), mock.patch.object(focus, "T3_DIR", root), \
                    mock.patch.object(focus.agents, "_ppid_of", return_value=0), \
                    mock.patch.object(focus.state_paths, "migrate"), \
                    mock.patch.object(focus.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
                self.assertEqual(focus.main(["sterna://focus/" + quote(sid, safe="") + "/?q#fragment"]), 0)
                self.assertEqual(run.call_args.args[0][-1], "t3code://threads/" + quote(env.strip(), safe="") + "/" + quote(threads[-1], safe=""))


    @unittest.skipIf(state.WINDOWS, "POSIX command consumer fixture")
    @fixes("3070bc5")
    @property_settings
    @given(sid=SID, name=st.text(alphabet="abc012 é'$;&_", min_size=1, max_size=25))
    def test_custom_codex_home_reaches_the_resumed_process_through_terminal_dispatch(self, sid, name):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cwd = root / "project"
            cwd.mkdir()
            custom_home = str(root / ("codex-home-" + name))
            record = history_record(sid, str(cwd), provider="codex")
            record["codexHome"] = custom_home
            record["resumeCommand"] = focus.agents._resume_command("codex", sid, str(cwd), True, custom_home)
            requests = []
            def terminal(argv, **kwargs):
                if "new" in argv:
                    requests.append(argv)
                    return subprocess.CompletedProcess(argv, 0, '{"block": 9}', "")
                return subprocess.CompletedProcess(argv, 0, "", "")
            with sessions(root, history=[record]), \
                    mock.patch.dict(os.environ, {"SHELL": "/bin/sh"}), \
                    mock.patch.object(focus.agents, "tern_window_pids", return_value=[70]), \
                    mock.patch.object(focus.agents, "tern_bin", return_value="tern"), \
                    mock.patch.object(focus.subprocess, "run", side_effect=terminal):
                self.assertEqual(focus.launch("codex", sid), 0)
            self.assertEqual(len(requests), 1)
            request = requests[0]
            shell_argv = request[request.index("--") + 1:]
            binary = root / "bin/codex"
            binary.parent.mkdir()
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$CODEX_HOME" "$@" > "$RESULT"\n')
            binary.chmod(0o700)
            result_path = root / "received"
            # Consume the actual terminal request in a clean shell, with a fake
            # codex executable. No user shell configuration or real agent runs.
            environment = {"HOME": str(root), "PATH": str(binary.parent) + os.pathsep + os.defpath,
                           "RESULT": str(result_path), "SHELL": "/bin/sh"}
            result = subprocess.run(shell_argv, input=b"", capture_output=True, env=environment, cwd=cwd, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result_path.read_bytes(), (custom_home + "\nresume\n" + sid + "\n").encode())


class StateAndIntegrationProperties(unittest.TestCase):
    @unittest.skipIf(state.WINDOWS, "mimeapps.list and its umask belong to the Linux desktop")
    @fixes("de7e4f1", "f41a09f")
    @property_settings
    @given(mask=st.integers(0, 0o077), existing_mode=st.one_of(st.none(), st.integers(0, 0o177).map(lambda value: value | 0o600)),
           linked=st.booleans(), names=st.lists(NAME, min_size=1, max_size=6))
    def test_mime_updates_preserve_other_associations_modes_and_user_symlink(self, mask, existing_mode, linked, names):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with installer(home) as module:
                config = module.MIMEAPPS_FILE
                config.parent.mkdir(parents=True)
                original = "[Default Applications]\n" + "".join(f"application/x-{i}={name}.desktop;\n" for i, name in enumerate(names))
                target = home / "associations.list" if linked else config
                if existing_mode is not None:
                    target.write_text(original, encoding="utf-8")
                    target.chmod(existing_mode)
                if linked:
                    config.symlink_to(target)
                previous = os.umask(mask)
                try:
                    module._set_mimeapps_default(module.SCHEME_KEY, "new.desktop")
                    self.assertEqual(target.stat().st_mode & 0o777, 0o666 & ~mask if existing_mode is None else existing_mode)
                finally:
                    os.umask(previous)
                self.assertEqual(config.is_symlink(), linked)
                self.assertTrue(module._drop_mimeapps_key(module.SCHEME_KEY))
                self.assertEqual(target.read_text(encoding="utf-8"), original if existing_mode is not None else "[Default Applications]\n")

    @unittest.skipIf(state.WINDOWS, "mimeapps.list belongs to the Linux desktop")
    @fixes("f41a09f")
    @property_settings
    @given(names=st.lists(NAME, min_size=1, max_size=8), drop=st.booleans(), linked=st.booleans())
    def test_failed_mime_replace_preserves_every_original_association_byte(self, names, drop, linked):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with installer(home) as module:
                config = module.MIMEAPPS_FILE
                config.parent.mkdir(parents=True)
                target = home / "mime-target" if linked else config
                original = ("[Default Applications]\n" + "".join(f"text/x-{i}={name};\n" for i, name in enumerate(names)) + module.SCHEME_KEY + "=old.desktop;\n").encode()
                target.write_bytes(original)
                if linked:
                    config.symlink_to(target)
                with mock.patch.object(module.os, "replace", side_effect=OSError(errno.EACCES, "denied")):
                    with self.assertRaises(OSError) as raised:
                        if drop:
                            module._drop_mimeapps_key(module.SCHEME_KEY)
                        else:
                            module._set_mimeapps_default(module.SCHEME_KEY, "new.desktop")
                self.assertEqual(raised.exception.errno, errno.EACCES)
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(list(target.parent.glob(f".{target.name}.*.tmp")), [])
                self.assertEqual(config.is_symlink(), linked)

    @fixes("112b878")
    @property_settings
    @given(original=st.text(max_size=100), replacement=st.text(max_size=100), durable=st.booleans(), cleanup_fails=st.booleans())
    def test_failed_write_closes_temp_before_cleanup_and_preserves_original_error(self, original, replacement, durable, cleanup_fails):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_bytes(original.encode("utf-8"))
            failure = OSError(errno.ENOSPC, "disk full")
            real_temp = tempfile.NamedTemporaryFile
            real_unlink = Path.unlink
            outputs = []
            class FailingOutput:
                def __init__(self, *args, **kwargs):
                    self.output = real_temp(*args, **kwargs)
                    self.name = self.output.name
                    outputs.append(self.output)
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    self.output.close()
                def fileno(self):
                    return self.output.fileno()
                def write(self, text):
                    self.output.write(text[:len(text) // 2])
                    raise failure
            def unlink(candidate, *args, **kwargs):
                if outputs and str(candidate) == outputs[0].name:
                    if not outputs[0].closed or cleanup_fails:
                        raise PermissionError(errno.EACCES, "cannot remove open file")
                return real_unlink(candidate, *args, **kwargs)
            with mock.patch.object(tempfile, "NamedTemporaryFile", side_effect=FailingOutput), \
                    mock.patch.object(Path, "unlink", new=unlink):
                with self.assertRaises(OSError) as raised:
                    state.write_file(path, replacement, durable)
            self.assertIs(raised.exception, failure)
            self.assertEqual(path.read_bytes(), original.encode("utf-8"))
            self.assertTrue(outputs[0].closed)
            self.assertEqual(len(list(path.parent.glob(".state.json.*.tmp"))), int(cleanup_fails))

    @fixes("3ad7397")
    @property_settings
    @given(payload=st.text(max_size=100), runs=st.integers(2, 7))
    def test_migration_recognizes_directory_links_even_when_not_reported_as_symlinks(self, payload, runs):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base = home / "state"
            former = base / "codexbar-agentview"
            former.mkdir(parents=True)
            (former / "waiting.json").write_bytes(payload.encode("utf-8"))
            real_is_symlink = Path.is_symlink
            # A Windows junction is readable by readlink but is_symlink=False.
            # Use that filesystem contract on POSIX too, not the fix's helper.
            with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(base)}), \
                    mock.patch.object(Path, "home", return_value=home), \
                    mock.patch.object(Path, "is_symlink", new=lambda path: False if path == former else real_is_symlink(path)):
                for _ in range(runs):
                    target = state.migrate()
                    self.assertEqual((former / "waiting.json").read_bytes(), payload.encode("utf-8"))
                    self.assertEqual(former.resolve(), target.resolve())
                    self.assertEqual(list(base.glob("codexbar-agentview.old-*")), [])

    @fixes("3ad7397")
    @property_settings
    @given(depth=st.integers(1, 5), trailing=st.booleans(), change_case=st.booleans())
    def test_default_claude_config_path_uses_normalized_identity(self, depth, trailing, change_case):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = str(home / ".claude") + "/." * depth + ("/" if trailing else "")
            if os.name == "nt" and change_case:
                config = config.swapcase()
            with mock.patch.object(Path, "home", return_value=home), mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
                files = fetch._claude_account_files(config)
            self.assertIn(home / ".claude.json", [Path(path) for path in files])

    @unittest.skipUnless(sys.platform == "linux", "Plasma installation belongs to Linux")
    @fixes("e2ed26e", "56629a8")
    @property_settings
    @given(config_name=NAME, data_name=NAME, absolute=st.booleans(), omp_exists=st.booleans())
    def test_install_writes_xdg_locations_without_creating_an_unconfigured_omp(self, config_name, data_name, absolute, omp_exists):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = str(home / ("cfg-" + config_name)) if absolute else "cfg-" + config_name
            data = str(home / ("data-" + data_name)) if absolute else "data-" + data_name
            with installer(home, config, data) as module, mock.patch.object(module.sys, "platform", "linux"):
                if omp_exists:
                    (home / ".omp/agent").mkdir(parents=True)
                settings = home / ".claude/settings.json"
                settings.parent.mkdir()
                settings.write_text(json.dumps({"model": config_name, "hooks": {
                    "Stop": [{"hooks": [{"command": "codexbar_agent_hook.py " + data_name}]}]}}))
                legacy_service = home / ".config/systemd/user/codexbar-agents.service"
                legacy_service.parent.mkdir(parents=True)
                legacy_service.write_text("[Service]\nExecStart=" + data_name + "\n")
                preserved = {path: path.read_bytes() for path in (settings, legacy_service)}
                # Do not let the installer mutate permissions on source files.
                module.install_all()
                self.assertEqual({path: path.read_bytes() for path in preserved}, preserved)
                self.assertFalse(any("codexbar-agents.service" in call.args[0]
                                     for call in module.subprocess.run.call_args_list))
                expected_config = Path(config) if absolute else home / ".config"
                expected_data = Path(data) if absolute else home / ".local/share"
                self.assertTrue((expected_config / "mimeapps.list").is_file())
                self.assertTrue((expected_config / "plasma-workspace/env/sterna-xhr.sh").is_file())
                self.assertTrue((expected_data / "applications/sterna-focus.desktop").is_file())
                self.assertEqual((home / ".omp").exists(), omp_exists)
                if omp_exists:
                    link = home / ".omp/agent/extensions/sterna-waitingfor.ts"
                    self.assertEqual(link.resolve(), module.OMP_EXTENSION_SOURCE)

    @fixes("e2ed26e")
    @property_settings
    @given(name=NAME)
    def test_uninstall_reports_an_owned_extension_it_cannot_remove(self, name):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with installer(home) as module:
                module.install_omp_extension()
                link = module._omp_extension_link()
                real_unlink = Path.unlink
                def unlink(path, *args, **kwargs):
                    if path == link:
                        raise PermissionError(errno.EACCES, name)
                    return real_unlink(path, *args, **kwargs)
                with mock.patch.object(Path, "unlink", new=unlink):
                    result = module.remove_omp_extension()
                self.assertIn("can't remove", result)
                self.assertIn(str(link), result)
                self.assertTrue(link.exists())


class CommandAndPathProperties(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "Desktop Entry quoting belongs to the Linux desktop")
    @fixes("56629a8")
    @property_settings
    @given(name=st.text(alphabet='abc012 é"$%`\\', min_size=1, max_size=20))
    def test_desktop_exec_decodes_to_exact_script_path_and_one_url_argument(self, name):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with installer(home) as module:
                script = home / ("handler-" + name + ".py")
                script.write_text("# fixture\n")
                module.FOCUS_SCRIPT_PATH = script
                module.install_focus_url_handler()
                line = next(line[5:] for line in module.DESKTOP_FILE.read_text().splitlines() if line.startswith("Exec="))
                # Read both Desktop Entry escape layers independently of its
                # encoder. The percent field-code layer quotes literal %%.
                value = line.replace("\\\\", "\\")
                self.assertEqual(value[0], '"')
                decoded, index = [], 1
                while index < len(value):
                    character = value[index]
                    if character == '"':
                        break
                    if character == "\\":
                        index += 1
                        character = value[index]
                    elif character == "%":
                        self.assertEqual(value[index + 1], "%")
                        index += 1
                    decoded.append(character)
                    index += 1
                self.assertEqual("".join(decoded), str(script))
                self.assertEqual(value[index + 1:], " %u")

    @unittest.skipIf(state.WINDOWS, "POSIX resume shell fallback")
    @fixes("56629a8")
    @property_settings
    @given(folder=NAME, payload=st.text(alphabet="abc012 é'$;&", max_size=30), shell_name=st.sampled_from(["nu", "tcsh"]))
    def test_non_posix_user_shell_executes_resume_in_sh_then_keeps_interactive_shell(self, folder, payload, shell_name):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shell = root / folder / shell_name
            shell.parent.mkdir()
            shell.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" >> \"$OUTPUT\"\n")
            shell.chmod(0o700)
            output = root / "events"
            command = "printf '%s\\n' " + shlex.quote(payload) + ' >> "$OUTPUT"'
            with mock.patch.object(focus.sys, "platform", "linux"):
                argv = focus._resume_shell_argv(str(shell), command)
            result = subprocess.run(argv, env={**os.environ, "OUTPUT": str(output)}, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_bytes(), (payload + "\n-i\n").encode())

    @fixes("24dcf56")
    @property_settings
    @given(name=NAME, alias_name=NAME)
    def test_extension_status_names_the_resolved_destination_through_real_aliases(self, name, alias_name):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            physical = home / ("physical-" + folder_name(name))
            source = physical / "omp-extension/waitingfor.ts"
            source.parent.mkdir(parents=True)
            source.write_text("export default () => {};\n")
            alias = home / ("alias-" + folder_name(alias_name))
            state._link_directory(alias, physical)
            with installer(home) as module:
                link = module._omp_extension_link()
                link.parent.mkdir(parents=True)
                if state.WINDOWS:
                    link.write_text(module._omp_loader(alias / "omp-extension/waitingfor.ts"), encoding="utf-8")
                else:
                    link.symlink_to(alias / "omp-extension/waitingfor.ts")
                status = module.status_all()
                self.assertIn("other copy: " + str(source.resolve()), status)
                self.assertNotIn(str(alias), status)

    @fixes("0865d68", "0a562bd")
    @property_settings
    @example(name="trailing ", alias_name="leading", major=1, minor=0, patch=0)
    @given(name=NAME, alias_name=NAME, major=st.integers(1, 50), minor=st.integers(0, 50), patch=st.integers(0, 50))
    def test_dirty_update_plan_accepts_real_path_alias_and_uses_native_success_chaining(self, name, alias_name, major, minor, patch):
        update = update_tests.update
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            checkout = home / ("checkout-" + folder_name(name))
            checkout.mkdir()
            alias = home / (" " + alias_name + "-alias")
            state._link_directory(alias, checkout)
            def git(argv, **kwargs):
                if "--show-toplevel" in argv:
                    return subprocess.CompletedProcess(argv, 0, str(checkout.resolve()) + "\n", "")
                return subprocess.CompletedProcess(argv, 0, " M tracked-file\n", "")
            version = f"{major}.{minor}.{patch}"
            with mock.patch.object(update.subprocess, "run", side_effect=git):
                plan = update.update_plan(version, alias, fetch=False)
            self.assertEqual(plan["state"], "dirty")
            self.assertFalse(plan["possible"])
            where = subprocess.list2cmdline([str(alias)]) if os.name == "nt" else shlex.quote(str(alias))
            first = f"git -C {where} fetch --tags origin"
            second = f"git -C {where} merge --ff-only v{version}"
            expected = first + "; if ($?) { " + second + " }" if os.name == "nt" else first + " && " + second
            self.assertEqual(plan["command"], expected)


if __name__ == "__main__":
    unittest.main()
