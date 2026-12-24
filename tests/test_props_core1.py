"""Generated consumer-visible regressions for the first core history slice."""
from __future__ import annotations

import builtins
import contextlib
import copy
import datetime as dt
import io
import json
import os
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from hypothesis import settings
from props import given, st, property_settings, fixes

SCRIPTS = Path(__file__).resolve().parents[1] / "contents" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sterna_focus as focus
import sterna_fetch as fetch
import sterna_companions as companions

agents = focus.agents
WORD = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=24)
NOW = dt.datetime(2026, 11, 20, 12, tzinfo=dt.timezone.utc)
START = int(NOW.timestamp() * 1000)


def iso(milliseconds):
    return dt.datetime.fromtimestamp(milliseconds / 1000, dt.timezone.utc).isoformat()


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


@contextlib.contextmanager
def isolated():
    """Every generated example owns its home, state, caches and process table."""
    with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
        home = Path(directory)
        env = {"HOME": directory, "USERPROFILE": directory, "PATH": "",
               "XDG_STATE_HOME": str(home / "state"), "XDG_CONFIG_HOME": str(home / "config"),
               "XDG_DATA_HOME": str(home / "data"), "XDG_CACHE_HOME": str(home / "cache"),
               "CODEX_HOME": str(home / "codex"), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
               "OMP_CONFIG_DIR": str(home / ".omp"), "PI_CONFIG_DIR": ".omp"}
        if agents.state_paths.WINDOWS:
            # A child Python can't load Winsock, which asyncio needs, without it.
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        stack.enter_context(mock.patch.dict(os.environ, env, clear=True))
        stack.enter_context(mock.patch.object(Path, "home", return_value=home))
        stack.enter_context(mock.patch.object(companions, "DATA_DIR", home / "data"))
        stack.enter_context(mock.patch.object(agents, "_all_pids", return_value=[]))
        agents._TRANSCRIPT_CACHE.clear()
        agents._ENTRY_SEEN.clear()
        agents._extension_reports.cache_clear()
        agents.stretch_text._omp_stretch_installed.cache_clear()
        try:
            yield home
        finally:
            agents._TRANSCRIPT_CACHE.clear()
            agents._ENTRY_SEEN.clear()
            agents._extension_reports.cache_clear()
            agents.stretch_text._omp_stretch_installed.cache_clear()


@contextlib.contextmanager
def processes(table, *, files=None, cwd="/work", start=START, environment=None):
    """Replace only process/OS reads; discovery and identity logic stay real."""
    files, environment = files or {}, environment or {}
    with contextlib.ExitStack() as stack:
        for name, effect in (
            ("_all_pids", lambda: list(table)),
            ("_argv_of", lambda pid: table.get(pid, [])),
            ("_comm_of", lambda pid: Path((table.get(pid) or [""])[0]).name),
            ("_ppid_of", lambda pid: 0),
            ("_exe_of", lambda pid: (table.get(pid) or [""])[0]),
            ("_cwd_of", lambda pid: cwd),
            ("_start_ms", lambda pid: start),
            ("_open_paths", lambda pid: [Path(path).as_posix() for path in files.get(pid, [])]),
            ("_environ_value", lambda pid, name: environment.get((pid, name), "")),
        ):
            stack.enter_context(mock.patch.object(agents, name, side_effect=effect))
        yield


def in_terminal(*pids):
    """Pid 10 as the terminal the agents run in, and their environment. Windows
    lists only sessions in a Tern pane."""
    if agents.state_paths.WINDOWS:
        return {10: ["tern"]}, {(pid, "TERN_PANE"): str(pid) for pid in pids}
    return {10: ["kitty"]}, {}


def session(path, sid, *, title="", turns=(), parent="", stamp=START):
    header = {"type": "session", "id": sid, "cwd": "/work", "timestamp": iso(stamp)}
    if parent:
        header["continuationOf"] = parent
    return write_rows(path, [{"type": "title", "title": title}, header, *turns])


def message(role, text="hello", **changes):
    return {"type": "message", "message": {"role": role, "content": text, **changes}}


def active(sid, **changes):
    row = {"provider": "omp", "sessionId": sid, "cwd": "/work", "windowTitle": sid,
           "lastPrompt": "ask", "state": "idle", "identityExact": True,
           "host": "tern", "updatedAt": 100, "startedAt": 50, "pid": 42}
    return dict(row, **changes)


def usage(provider, account, used, when=NOW):
    return fetch._normalize_record(provider, {"usage": {
        "accountEmail": account, "updatedAt": when.isoformat(),
        "primary": {"usedPercent": used, "windowMinutes": 300,
                    "resetsAt": (when + dt.timedelta(hours=3)).isoformat()}}})


class AgentProperties(unittest.TestCase):
    @fixes("3a1bd12")
    @property_settings
    @given(depth=st.integers(1, 5), child_age=st.integers(20, 5000), title=WORD)
    def test_nested_rollouts_cannot_steal_root_title(self, depth, child_age, title):
        with isolated() as home:
            base = home / ".omp/agent/sessions/explicit"
            root = session(base / "root.jsonl", "root", title=title)
            other = session(base / "other.jsonl", "other", title="other")
            os.utime(root, (100, 100))
            os.utime(other, (90, 90))
            nested = root
            for n in range(depth):
                nested = session(nested.with_suffix("") / f"child{n}.jsonl", f"child{n}", title="child")
                os.utime(nested, (100 + child_age + n, 100 + child_age + n))
            sidecar = write_rows(nested.with_suffix("") / "__advisor.x.jsonl", [message("user", "advisor")])
            with processes({42: ["omp", "--session-dir", str(base)]}):
                self.assertEqual(agents._pi_info(42)["windowTitle"], title)
            with processes({42: ["omp"]}, files={42: [str(nested), str(sidecar)]}):
                info = agents._pi_info(42)
                self.assertEqual((info["sessionId"], info["windowTitle"]), ("root", title))

    @fixes("97a27d2")
    @property_settings
    @given(events=st.lists(st.sampled_from(["user", "toolResult", "toolUse", "stop"]), min_size=1, max_size=35),
           age=st.integers(31, 100000))
    def test_activity_follows_last_turn_not_file_age(self, events, age):
        rows = [message("assistant" if e in ("toolUse", "stop") else e,
                        stopReason=e if e in ("toolUse", "stop") else None) for e in events]
        with isolated() as home:
            path = session(home / ".omp/agent/sessions/x/s.jsonl", "s", turns=rows)
            os.utime(path, (NOW.timestamp() - age, NOW.timestamp() - age))
            with processes({42: ["omp"]}, files={42: [str(path)]}):
                self.assertEqual(agents._pi_info(42)["state"], "idle" if events[-1] == "stop" else "working")

    @fixes("31f21d4", "d48cc78", "e9a066a", "d77050e")
    @property_settings
    @given(names=st.lists(WORD, min_size=1, max_size=8), joined=st.booleans())
    def test_process_discovery_partitions_interactive_and_program_driven(self, names, joined):
        table, interactive, background = {}, {}, {}
        for offset, provider in enumerate(("omp", "pi", "codex")):
            base = 100 * (offset + 1)
            table[base] = [provider, "--model", names[0]]
            table[base + 1] = [provider, "--resume" if provider != "codex" else "resume", "session"]
            interactive[provider] = [base, base + 1]
            commands = [[f"__{provider}_worker_{name}"] for name in names] if provider != "codex" else [["exec", name] for name in names]
            commands += [["--mode=" + mode] if joined else ["--mode", mode] for mode in ("rpc", "json")] if provider != "codex" else [["app-server"]]
            for i, args in enumerate(commands, base + 2):
                table[i] = [provider, *args]
            background[provider] = list(range(base + 2, base + 2 + len(commands)))
        # Codex's -p is a profile, not print mode, and an option value is not a subcommand.
        table[999] = ["codex", "-p", "work", "-m", "exec", "resume", "session"]
        interactive["codex"].append(999)
        with isolated(), processes(table):
            for provider in interactive:
                self.assertEqual(agents._pgrep(provider), interactive[provider])
                self.assertEqual(agents._pgrep(provider, services=True), background[provider])

    @fixes("329c210")
    @property_settings
    @given(provider=st.sampled_from(["claude", "codex", "pi"]), words=st.lists(WORD, min_size=2, max_size=12),
           split=st.integers(1, 8))
    def test_incremental_transcript_edits_match_complete_conversation(self, provider, words, split):
        def row(text):
            if provider == "codex":
                return {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}
            if provider == "claude":
                return {"type": "user", "message": {"content": text}}
            return message("user", text)
        with isolated() as home:
            path = write_rows(home / "transcript.jsonl", [row(words[0])])
            self.assertEqual(agents._transcript_info(str(path), provider)["lastPrompt"], words[0])
            for index, word in enumerate(words[1:], 1):
                encoded = json.dumps(row(word))
                with path.open("a") as f:
                    f.write(encoded[:split])
                self.assertEqual(agents._transcript_info(str(path), provider)["lastPrompt"], words[index - 1])
                with path.open("a") as f:
                    f.write(encoded[split:] + "\n")
                self.assertEqual(agents._transcript_info(str(path), provider)["lastPrompt"], word)
            stamp = path.stat().st_mtime_ns
            write_rows(path, [row("rewritten")])
            os.utime(path, ns=(stamp, stamp))
            self.assertEqual(agents._transcript_info(str(path), provider)["lastPrompt"], "rewritten")
            replacement = write_rows(home / "rotated", [row(words[0])])
            replacement.replace(path)
            self.assertEqual(agents._transcript_info(str(path), provider)["lastPrompt"], words[0])
            path.write_text("{}\n")
            self.assertEqual(agents._transcript_info(str(path), provider)["lastPrompt"], "")

    @fixes("329c210")
    @property_settings
    @given(names=st.lists(WORD, min_size=11, max_size=80), prompt=WORD)
    def test_tool_runs_collapse_without_losing_real_prompt(self, names, prompt):
        rows = [{"type": "user", "message": {"content": prompt}}]
        rows += [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name}]}} for name in names]
        rows += [{"type": "user", "message": {"content": "<system-reminder>generated noise</system-reminder>"}}]
        with isolated() as home:
            path = write_rows(home / "c.jsonl", rows)
            info = agents._transcript_info(str(path), "claude")
            self.assertEqual(info["lastPrompt"], prompt)
            self.assertEqual([r["text"] for r in info["recent"]], [prompt, ", ".join(names[:10]) + f" +{len(names) - 10} more"])

    @fixes("3070bc5", "07e0c2d", "69830b2")
    @property_settings
    @given(depth=st.integers(1, 5), suffix=WORD, joined=st.booleans(), direct=st.booleans())
    def test_resume_paths_follow_copies_unless_process_holds_original(self, depth, suffix, joined, direct):
        with isolated() as home:
            folder = home / ".omp/agent/sessions/--work--"
            turns, paths = [], []
            for i in range(depth + 1):
                sid = f"s{i}-{suffix}"
                turns.append(dict(message("user", f"turn{i}"), id=f"entry{i}", timestamp=iso(START + i * 1000)))
                paths.append(session(folder / f"2026-11-20T12-00-{i:02}-000Z_{sid}.jsonl", sid,
                                     turns=copy.deepcopy(turns), parent=f"s{i-1}-{suffix}" if i else ""))
            flag = "--restore" if depth > 1 else "--resume"
            argv = ["omp", f"{flag}={paths[0]}"] if joined else ["omp", flag, str(paths[0])]
            with processes({42: argv}, files={42: [str(paths[0])] if direct else []}):
                info = agents._pi_info(42)
                self.assertEqual(info["sessionId"], f"s{0 if direct else depth}-{suffix}")
                self.assertEqual(info["identityExact"], direct)
            # Without continuations, a path resume remains exact despite a newer unrelated file.
            with processes({42: ["omp", "--resume", str(paths[-1])]}):
                info = agents._pi_info(42)
                self.assertEqual((info["sessionId"], info["identityExact"]), (f"s{depth}-{suffix}", True))

    @fixes("3070bc5")
    @property_settings
    @given(suffix=WORD, offset=st.integers(0, 25000), twin=st.booleans())
    def test_pi_shell_resume_and_fresh_session_ownership(self, suffix, offset, twin):
        with isolated() as home:
            folder = home / ".pi/agent/sessions/--work--"
            path = write_rows(folder / f"a_{suffix}.jsonl", [{"type": "session", "id": suffix, "cwd": "/work", "timestamp": iso(START + offset)}])
            if twin:
                write_rows(folder / "b_twin.jsonl", [{"type": "session", "id": "twin", "cwd": "/work", "timestamp": iso(START + 1000)}])
            with processes({42: ["pi"]}):
                self.assertEqual(agents._created_by(42, str(path)), not twin)
            with processes({42: ["pi"], 43: ["sh", "-ic", f"cd /work && pi --session {shlex.quote(suffix)}; exec sh -i"]}), mock.patch.object(agents, "_ppid_of", side_effect=lambda pid: 43 if pid == 42 else 0):
                info = agents._INFO_FN["pi"](42)
                self.assertEqual((info["sessionId"], info["identityExact"]), (suffix, True))

    @fixes("3070bc5")
    @property_settings
    @given(suffix=WORD, fresh_offset=st.integers(0, 30000), peers=st.integers(0, 3))
    def test_codex_shared_server_distinguishes_fresh_resumed_and_ambiguous(self, suffix, fresh_offset, peers):
        with isolated() as home:
            codex_home = home / "custom codex"
            day = codex_home / "sessions/2026/11/20"
            held = []
            for sid, cwd, stamp in (("mine", "/work", START + fresh_offset), ("old", "/work", START - 60000), ("other", "/elsewhere", START + 1)):
                path = write_rows(day / f"rollout-x-{sid}.jsonl", [{"type": "session_meta", "payload": {"id": sid, "cwd": cwd, "timestamp": iso(stamp)}}])
                held.append(str(path))
            write_rows(codex_home / "session_index.jsonl", [{"id": "mine", "thread_name": "old title"}, {"id": "mine", "thread_name": suffix}])
            table = {42: ["codex"], 44: ["codex", "resume", "old"], 77: ["codex", "app-server"]}
            table.update({100 + n: ["codex"] for n in range(peers)})
            env = {(pid, "CODEX_HOME"): codex_home.as_posix() for pid in table}
            with processes(table, files={77: held}, environment=env):
                fresh, resumed = agents._codex_info(42), agents._codex_info(44)
            self.assertEqual((fresh["sessionId"], fresh["identityExact"], fresh["windowTitle"]), ("mine", peers == 0 and not agents.state_paths.WINDOWS, suffix))
            self.assertEqual((resumed["sessionId"], resumed["identityExact"]), ("old", True))
            self.assertEqual(Path(fresh["codexHome"]), codex_home)

    @fixes("20beefa")
    @property_settings
    @given(short=WORD, long=WORD, installed=st.booleans(), parts=st.booleans())
    def test_reply_templates_are_literal_without_stretch_installation(self, short, long, installed, parts):
        with isolated() as home:
            if installed:
                (home / ".omp/plugins/node_modules/omp-stretch").mkdir(parents=True)
            text = "Reply {{" + short + "|" + long + "}}"
            content = [{"type": "text", "text": text}] if parts else text
            path = write_rows(home / "s.jsonl", [message("assistant", content, stopReason="stop")])
            self.assertEqual(agents._transcript_info(str(path), "pi")["recent"][-1]["text"], "Reply " + short if installed else text)

    @fixes("24c8b47")
    @property_settings
    @given(short=WORD, long=WORD, revision=st.one_of(st.none(), st.integers(0, 10)), provider=st.sampled_from(["omp", "pi", "claude"]))
    def test_saved_history_text_is_never_reinterpreted(self, short, long, revision, provider):
        turns = [{"role": "assistant", "kind": "text", "text": f"Example: ~~~ {{{{{short}|{long}}}}} ~~~", "ts": 2}]
        with isolated():
            previous = {"writerRevision": revision, "bootId": "a", "agents": [active("live", provider=provider, recent=turns)],
                        "history": [active("saved", provider=provider, recent=turns, closedBy="exit", lastSeenAt=2)]}
            rows = agents._merge_snapshot([], previous, "a", 200)["history"]
            self.assertEqual({r["sessionId"] for r in rows}, {"live", "saved"})
            self.assertTrue(all(r["recent"] == turns for r in rows))

    @fixes("762664f", "5b2b043")
    @property_settings
    @given(pid=st.integers(10, 99999), pane=st.integers(1, 999), suffix=WORD,
           age=st.integers(-2, 2), owner=st.sampled_from(["self", "other", "legacy"]))
    def test_extension_identity_requires_matching_pid_or_legacy_pane(self, pid, pane, suffix, age, owner):
        with isolated() as home:
            state = {"extensions": {suffix: iso(START + age * 1000)}, "extension_panes": {suffix: pane}, "extension_pids": {}}
            if owner != "legacy":
                state["extension_pids"][suffix] = pid if owner == "self" else pid + 1
            waiting = agents.state_paths.state_dir() / "waiting.json"
            waiting.parent.mkdir(parents=True)
            waiting.write_text(json.dumps(state))
            with processes({pid: ["omp"]}, environment={(pid, "TERN_PANE"): str(pane)}):
                expected = suffix if age >= 0 and owner != "other" else ""
                self.assertEqual(agents._extension_session(pid), expected)
                held, unresolved = agents._live_omp_sessions()
                self.assertEqual(held, {suffix} if expected else set())
                self.assertEqual(unresolved, set() if expected else {"/work"})

    @fixes("d77050e")
    @property_settings
    @given(extra=st.integers(1, 65), lost=st.integers(1, 12))
    def test_history_capacity_and_reboot_lifecycle(self, extra, lost):
        rows = [active(f"s{i}", closedBy="exit", lastSeenAt=i + 1) for i in range(1000 + extra)]
        with isolated():
            previous = {"bootId": "a", "agents": [active(f"untracked-{i}", state="untracked", identityExact=False) for i in range(lost)], "history": rows}
            first = agents._merge_snapshot([], previous, "b", 10000)
            self.assertEqual([r["sessionId"] for r in first["history"]], [f"s{i}" for i in range(999 + extra, extra - 1, -1)])
            reboot = agents._merge_snapshot([], {"bootId": "a", "agents": [active("ended")], "history": []}, "b", 200)
            self.assertEqual(reboot["history"][0]["closedBy"], "reboot")
            self.assertEqual(agents._merge_snapshot([], reboot, "c", 300)["history"][0]["closedBy"], "exit")

    @fixes("d77050e", "329c210")
    @property_settings
    @given(suffix=WORD, special=st.text(alphabet=" /_-.áű🚀", min_size=1, max_size=20), long=st.booleans(), depth=st.integers(1100, 1300))
    def test_untrusted_rows_and_project_path_do_not_hide_healthy_prompt(self, suffix, special, long, depth):
        cwd = "/work/" + suffix + special + ("x" * 220 if long else "")
        # Claude's producer maps UTF-16 code units, not Python codepoints.
        slug = "".join(chr(unit) if 48 <= unit <= 57 or 65 <= unit <= 90 or 97 <= unit <= 122 else "-"
                       for unit in (int.from_bytes(cwd.encode("utf-16-le")[i:i+2], "little") for i in range(0, len(cwd.encode("utf-16-le")), 2)))
        folder = slug[:200] + "-hash" if long else slug
        with isolated() as home:
            state = home / ".claude/sessions/42.json"
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({"sessionId": suffix, "cwd": cwd, "status": "idle"}))
            transcript = write_rows(home / ".claude/projects" / folder / f"{suffix}.jsonl", [])
            transcript.write_text("[" * depth + "]" * depth + "\n" + json.dumps({"type": "user", "message": {"content": suffix}}) + "\n")
            self.assertEqual(agents._claude_info(42)["lastPrompt"], suffix)
            comm = home / "comm"
            comm.write_bytes(suffix.encode() + b"\xff\xfe\n")
            self.assertEqual(agents._read_text(str(comm)), suffix + "\ufffd\ufffd\n")

    @fixes("99586b5", "762664f")
    @property_settings
    @given(ahead=st.integers(1, 100), suffix=WORD)
    def test_older_writers_cannot_sweep_or_dismiss_newer_snapshot(self, ahead, suffix):
        with isolated() as home:
            path = home / "agents.json"
            saved = {"writerRevision": agents.WRITER_REVISION + ahead, "bootId": "a", "agents": [], "history": [active(suffix)]}
            path.write_text(json.dumps(saved))
            before = path.read_bytes()
            with self.assertRaises(agents._NewerWriter):
                agents._locked_sweep(aggregate_path=path)
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaises(agents._NewerWriter):
                agents._dismiss_history({("omp", suffix)}, aggregate_path=path)
            self.assertEqual(path.read_bytes(), before)
            saved["writerRevision"] = agents.WRITER_REVISION - 1
            path.write_text(json.dumps(saved))
            self.assertTrue(agents._locked_sweep(aggregate_path=path)[1])
            self.assertEqual(json.loads(path.read_text())["writerRevision"], agents.WRITER_REVISION)

    @fixes("3abf021")
    @property_settings
    @given(suffix=WORD, contenders=st.integers(2, 5), failed=st.integers(1, 8))
    def test_session_dispatch_is_single_owner_until_expiry(self, suffix, contenders, failed):
        with isolated() as home, mock.patch.object(focus, "AGGREGATE_PATH", home / "agents.json"), mock.patch.object(focus.time, "monotonic", return_value=1000), mock.patch.object(focus.sys, "stderr", io.StringIO()):
            sent = []
            gate = threading.Barrier(contenders)
            def dispatch(provider, sid, payload, cwd):
                sent.append((provider, sid))
                return 0
            def contender(n):
                gate.wait(timeout=5)
                return focus._session_operation("omp", suffix, "launch" if n % 2 else "teleport", dispatch)
            with ThreadPoolExecutor(max_workers=contenders) as pool:
                results = list(pool.map(contender, range(contenders)))
            self.assertEqual(sorted(results), [0] + [5] * (contenders - 1))
            self.assertEqual(sent, [("omp", suffix)])
            # Other sessions are independently owned; a rejected dispatch can be retried.
            self.assertEqual(focus._session_operation("omp", suffix + "-other", "launch", lambda *_: failed), failed)
            self.assertEqual(focus._session_operation("omp", suffix + "-other", "launch", dispatch), 0)
            with mock.patch.object(focus.time, "monotonic", return_value=1100):
                self.assertEqual(focus._session_operation("omp", suffix, "launch", dispatch), 0)


class FetchProperties(unittest.TestCase):
    @fixes("ba48b83", "7fb4309")
    @property_settings
    @given(delta=st.integers(-600, 600), used=st.integers(0, 100), weekly_used=st.integers(0, 100),
           zone=st.sampled_from(["+00:00", "Z"]))
    def test_only_codex_weekly_reset_truncates_a_running_session(self, delta, used, weekly_used, zone):
        end = NOW + dt.timedelta(minutes=300)
        weekly = end + dt.timedelta(minutes=delta)
        primary = {"usedPercent": used, "windowMinutes": 300, "resetsAt": end.isoformat().replace("+00:00", zone)}
        secondary = {"usedPercent": weekly_used, "windowMinutes": 10080,
                     "resetsAt": weekly.isoformat().replace("+00:00", zone)}
        for provider in ("claude", "codex"):
            result = fetch._normalize_record(provider, {"usage": {"primary": primary, "secondary": secondary}})["primary"]
            if provider == "codex" and -300 < delta < 0:
                self.assertEqual(result["resetsAt"], secondary["resetsAt"])
                self.assertEqual(result["startsAt"], NOW.isoformat().replace("+00:00", "Z"))
            else:
                self.assertEqual(result, primary)
        self.assertNotIn("startsAt", primary)

    @fixes("c7a187c")
    @property_settings
    @given(age=st.integers(0, 1200), failures=st.integers(1, 8), used=st.integers(0, 100))
    def test_recent_one_off_meridian_failures_are_quiet_but_still_stale(self, age, failures, used):
        record = usage("claude", "a@example.com", used, NOW - dt.timedelta(seconds=age))
        with mock.patch.object(fetch.time, "time", return_value=NOW.timestamp()):
            result = fetch._meridian_stale(record, {"stale": True, "fetchedAt": (NOW.timestamp() - age) * 1000, "failure": {"consecutiveFailures": failures, "reason": "rate_limited"}})
        self.assertEqual(bool(result["refreshError"]), failures >= 2 or age >= 600)
        self.assertTrue(result["stale"])
        self.assertEqual(result["primary"]["usedPercent"], used)
        self.assertEqual(result["cachedAt"], (NOW - dt.timedelta(seconds=age)).isoformat())

    def test_denied_claim_shows_providers_discovered_while_claiming(self):
        with isolated() as home:
            cli = str(home / "cli")
            now = dt.datetime.now(dt.timezone.utc)
            claim = Path(fetch._state_file(fetch.FETCH_CLAIM_NAME))
            claim.parent.mkdir(parents=True, exist_ok=True)
            claim.write_text(json.dumps({fetch.OMP_DETECT_CLAIM: now.timestamp()}))
            real_open = os.open

            def open_after_refresh(path, *args, **kwargs):
                if Path(path) == claim:
                    fetch._usage_cache_write(
                        fetch._usage_cache_scopes(cli, ["kilo"]),
                        [usage("kilo", "a@example.com", 47, now)], now, {"providers": ["kilo"]},
                    )
                return real_open(path, *args, **kwargs)

            output = io.StringIO()
            with mock.patch.object(os, "open", side_effect=open_after_refresh), \
                    mock.patch.object(fetch.shutil, "which", side_effect=lambda name: name if name == "omp" else None), \
                    mock.patch.object(fetch.sys, "stdout", output):
                fetch.main(["--cli-path", cli, "--usage-source", "omp", "--min-interval", "60"])
            result = json.loads(output.getvalue())
            self.assertTrue(result["sharedCache"])
            self.assertEqual([p["id"] for p in result["detected"]], ["kilo"])
            self.assertEqual([(p["id"], p["primary"]["usedPercent"]) for p in result["providers"]], [("kilo", 47)])

    @fixes("90bc34d", "6a7019b", "6b507e9")
    @property_settings
    @given(interval=st.integers(1, 100), elapsed=st.integers(1, 100), extra=st.integers(2, 100), suffix=WORD)
    def test_provider_claims_cover_inflight_fetch_and_release_cadence(self, interval, elapsed, extra, suffix):
        start = 1000.0
        advance = interval + elapsed
        until = start + advance + extra + 100
        clock = [start]
        other_provider = "other-" + suffix
        with isolated(), mock.patch.object(fetch.time, "time", side_effect=lambda: clock[0]):
            self.assertEqual(fetch._claim_fetch(interval, ["claude"], until), ["claude"])
            clock[0] += advance
            self.assertEqual(fetch._claim_fetch(interval, ["claude", other_provider], clock[0] + 1), [other_provider])
            self.assertEqual(fetch._claim_fetch(interval, ["claude"], clock[0] + 1), [])
            fetch._release_fetch(["claude"], until)
            clock[0] += interval - 0.5
            self.assertEqual(fetch._claim_fetch(interval, ["claude"], until + 100), [])
            clock[0] += 1
            self.assertEqual(fetch._claim_fetch(interval, ["claude"], until + 100), ["claude"])
            # A clock rollback before the recorded claim frees it, not a shorter caller budget.
            clock[0] = start - 1
            self.assertEqual(fetch._claim_fetch(interval, ["claude"], until), ["claude"])

    @fixes("90bc34d")
    @property_settings
    @given(interval=st.integers(1, 300), age=st.integers(0, 500), source_stale=st.booleans(), failed=st.booleans())
    def test_legacy_claims_and_adopted_reading_age(self, interval, age, source_stale, failed):
        with isolated(), mock.patch.object(fetch.time, "time", return_value=1000):
            path = Path(fetch._state_file(fetch.FETCH_CLAIM_NAME))
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(1000 - age))
            self.assertEqual(fetch._claim_fetch(interval, ["claude", "codex"], 1100), [] if age < interval else ["claude", "codex"])
        measured = NOW - dt.timedelta(seconds=age)
        record = dict(usage("claude", "a@example.com", 30, measured), cachedAt=measured.isoformat(), stale=True,
                      sourceStale=source_stale, refreshError="offline" if failed else "")
        fetch._adopt_shared([record], NOW, interval)
        self.assertEqual(record["stale"], source_stale or failed or age > 2 * interval + 30)
        self.assertEqual(record["updatedAt"], measured.isoformat())

    @fixes("7a55c99")
    @property_settings
    @given(used=st.integers(0, 100), age=st.integers(0, 100), bad=st.booleans())
    def test_shared_meridian_reading_prevents_missing_cli_fatal(self, used, age, bad):
        with isolated() as home:
            cli = str(home / "missing-cli")
            now = dt.datetime.now(dt.timezone.utc)
            record = usage("claude", "team@example.com", used, now - dt.timedelta(seconds=age))
            if bad:
                record.update(stale=True, refreshError="offline")
            fetch._usage_cache_write(fetch._usage_cache_scopes(cli, ["claude"]), [record], now)
            claim = Path(fetch._state_file(fetch.FETCH_CLAIM_NAME))
            claim.write_text(json.dumps({"claude": __import__("time").time()}))
            output = io.StringIO()
            with mock.patch.object(fetch.subprocess, "Popen", side_effect=OSError("offline")), mock.patch.object(fetch.subprocess, "run", side_effect=FileNotFoundError("missing")), mock.patch.object(fetch.sys, "stdout", output):
                self.assertEqual(fetch.main(["--cli-path", cli, "--providers", "claude,codex", "--usage-source", "codexbar", "--min-interval", "60"]), 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["fatal"] is not None, bad)
            claude, codex = result["providers"]
            self.assertEqual((claude["id"], claude["ok"], claude["primary"]["usedPercent"]), ("claude", True, used))
            self.assertEqual((codex["id"], codex["ok"]), ("codex", False))

    @fixes("6a7019b")
    @property_settings
    @given(values=st.lists(st.integers(0, 100), min_size=2, max_size=10), fresh=st.integers(0, 100))
    def test_source_failure_keeps_missing_accounts_beside_fresh_seat(self, values, fresh):
        cached = [usage("codex", f"a{i}@example.com", used) for i, used in enumerate(values)]
        seat = usage("codex", "seat@example.com", fresh)
        failed = fetch._result_error("codex", "timeout", "offline")
        result = fetch._merge_usage_results([seat, failed], cached, NOW)
        accounts = {r["accountEmail"]: r for r in result}
        self.assertEqual(set(accounts), {"seat@example.com", *(f"a{i}@example.com" for i in range(len(values)))})
        self.assertEqual(accounts["seat@example.com"]["primary"]["usedPercent"], fresh)
        for i, used in enumerate(values):
            self.assertEqual((accounts[f"a{i}@example.com"]["primary"]["usedPercent"], accounts[f"a{i}@example.com"]["stale"], accounts[f"a{i}@example.com"]["refreshError"]), (used, True, "offline"))

    @fixes("6a7019b")
    @property_settings
    @given(token=WORD, uuid=WORD, used=st.integers(0, 100), ahead=st.integers(1, 10000))
    def test_claude_cache_follows_identity_not_refreshed_secret(self, token, uuid, used, ahead):
        with isolated() as home:
            login = home / ".claude"
            login.mkdir()
            credentials, account = login / ".credentials.json", login / ".claude.json"
            credentials.write_text(json.dumps({"claudeAiOauth": {"accessToken": token}}))
            account.write_text(json.dumps({"oauthAccount": {"accountUuid": uuid, "emailAddress": "a@example.com"}}))
            cli = str(home / "cli")
            first = fetch._usage_cache_scopes(cli, ["claude"])
            fetch._usage_cache_write(first, [usage("claude", "a@example.com", used)], NOW)
            credentials.write_text(json.dumps({"claudeAiOauth": {"accessToken": token + "-renewed"}}))
            second = fetch._usage_cache_scopes(cli, ["claude"])
            self.assertEqual(fetch._usage_cache_read(second, NOW)["claude"][0]["primary"]["usedPercent"], used)
            account.write_text(json.dumps({"oauthAccount": {"accountUuid": uuid + "-other", "emailAddress": "a@example.com"}}))
            self.assertFalse(fetch._usage_cache_read(fetch._usage_cache_scopes(cli, ["claude"]), NOW).get("claude"))
            history = {}
            fetch._usage_history_observe(history, usage("codex", "a@example.com", 99, NOW + dt.timedelta(seconds=ahead)), NOW)
            fetch._usage_history_observe(history, usage("codex", "a@example.com", used), NOW)
            self.assertEqual([run[2] for runs in history.values() for run in runs], [used])

    @fixes("329c210")
    @property_settings
    @given(provider=st.sampled_from(["kilo", "codex", "zai"]), number=st.integers(1, 9999))
    def test_process_failures_are_normalized_without_losing_provider(self, provider, number):
        with mock.patch.object(fetch.subprocess, "run", side_effect=OSError(number, "controlled failure")):
            [result] = fetch._run_cli("missing", provider, None, 1)
        expected = "cli_missing" if number == 2 else "cli_error"
        self.assertEqual((result["id"], result["ok"], result["error"]["code"]), (provider, False, expected))

    @fixes("e726af9")
    @property_settings
    @given(day=st.integers(20, 31), hour=st.integers(3, 10), minute=st.integers(0, 58), roll=st.integers(1, 12))
    def test_forecast_snaps_and_rolls_in_window_wall_time(self, day, hour, minute, roll):
        zone = ZoneInfo("America/Los_Angeles")
        projected = dt.datetime(2026, 10, day, hour, minute, tzinfo=zone)
        last = projected.astimezone(dt.timezone.utc) - dt.timedelta(days=1)
        # A daytime projection lies before the 23:00 start; advance now across DST.
        now = projected + dt.timedelta(days=roll, hours=12)
        expected = dt.datetime(2026, 10, day, 23, tzinfo=zone)
        while expected <= now:
            expected += dt.timedelta(days=1)
        result = fetch._forecast_eta(last, 1, 23, 2, "America/Los_Angeles", now)
        self.assertEqual(result, expected.astimezone(dt.timezone.utc))
        self.assertEqual(result.astimezone(zone).hour, 23)

    @fixes("e726af9", "cc5b7c2")
    @property_settings
    @given(offset=st.integers(-120, 120), second=st.integers(0, 59), micro=st.integers(0, 999999), quote=WORD)
    def test_announcements_lapse_at_rounded_deadline_and_settle_older_hints(self, offset, second, micro, quote):
        deadline = (NOW + dt.timedelta(minutes=offset)).replace(second=second, microsecond=micro)
        rounded = deadline.replace(second=0, microsecond=0) + dt.timedelta(minutes=1) if second == 59 else deadline
        announcement = {"at": (NOW - dt.timedelta(hours=2)).isoformat(), "summary": quote,
                        "window": {"target_at": deadline.isoformat(), "label": "foreign-zone label"}}
        self.assertEqual(fetch._announcement_deadline(announcement), rounded)
        data = {"last_reset_at": (NOW - dt.timedelta(days=2)).isoformat(), "official_signal": announcement,
                "cadence": {"recent_median_days": 2},
                "latest_hint": {"at": (NOW - dt.timedelta(hours=3)).isoformat(), "quote": quote}}
        with mock.patch.object(fetch._dt, "datetime", wraps=dt.datetime) as clock:
            clock.now.return_value = NOW
            result = fetch._normalize_forecast(data)
        if rounded <= NOW:
            self.assertIsNone(result["signal"])
            self.assertIsNone(result["hint"])
        else:
            self.assertEqual(result["signal"]["deadlineAt"], rounded.isoformat())
            self.assertNotIn("windowLabel", result["signal"])
            self.assertEqual(result["hint"]["quote"], quote)

    @fixes("cc5b7c2")
    @property_settings
    @given(grants=st.lists(st.tuples(st.integers(0, 6), st.integers(-100, 100), st.integers(-100, 100), st.booleans()), min_size=1, max_size=15))
    def test_saved_resets_count_only_current_unpaused_grants(self, grants):
        raw, expected, ends = [], 0, []
        for count, start, end, paused in grants:
            raw.append({"resets_left": count, "starts_at": (NOW + dt.timedelta(seconds=start)).isoformat(),
                        "ends_at": (NOW + dt.timedelta(seconds=end)).isoformat(), "paused": paused})
            if count > 0 and start <= 0 < end and not paused:
                expected += count
                ends.append(end)
        result = fetch._claude_reset_credits({"eligible": True, "grants": raw}, NOW)
        self.assertEqual(result, {"count": expected, "soonestExpiresAt": (NOW + dt.timedelta(seconds=min(ends))).isoformat() if ends else None})


class BoundaryProperties(unittest.TestCase):
    @fixes("d77050e", "329c210")
    @property_settings
    @given(suffix=WORD, guessed_pid=st.integers(30, 60), exact_pid=st.integers(70, 100))
    def test_exact_owner_keeps_session_and_guessed_process_stays_visible(self, suffix, guessed_pid, exact_pid):
        with isolated() as home:
            folder = home / ".omp/agent/sessions/--work--"
            path = session(folder / f"2026-11-20T12-00-00-000Z_{suffix}.jsonl", suffix,
                           turns=[message("user", "private prompt")])
            terminal, environment = in_terminal(guessed_pid, exact_pid)
            table = {**terminal, guessed_pid: ["omp", "--session-dir", str(folder)], exact_pid: ["omp"]}
            with processes(table, files={exact_pid: [str(path)]}, environment=environment), mock.patch.object(
                agents, "_ppid_of", side_effect=lambda pid: 0 if pid == 10 else 10
            ):
                records = {row["pid"]: row for row in agents._build_records()}
            self.assertEqual(set(records), {guessed_pid, exact_pid})
            self.assertEqual((records[exact_pid]["sessionId"], records[exact_pid]["identityExact"]), (suffix, True))
            loser = records[guessed_pid]
            self.assertEqual((loser["state"], loser["identityExact"], loser["resumeCommand"], loser["lastPrompt"]),
                             ("untracked", False, "", ""))

    @fixes("d77050e")
    @property_settings
    @given(parts=st.lists(WORD, min_size=1, max_size=5))
    def test_native_tool_folders_do_not_borrow_other_providers_session(self, parts):
        with isolated() as home, mock.patch.object(tempfile, "gettempdir", return_value="/unrelated-temp-root"):
            work = str(home.joinpath("work", *parts))
            omp_name = "-work-" + "-".join(parts)
            omp = write_rows(home / ".omp/agent/sessions" / omp_name / "omp.jsonl", [])
            pi_name = "--" + work.lstrip("/\\").replace("\\", "-").replace(":", "-").replace("/", "-") + "--"
            pi = write_rows(home / ".pi/agent/sessions" / pi_name / "pi.jsonl", [])
            self.assertEqual(agents._find_pi_rollout(work, "omp"), str(omp))
            self.assertEqual(agents._find_pi_rollout(work, "pi"), str(pi))
            pi.unlink()
            self.assertEqual(agents._find_pi_rollout(work, "pi"), "")

    @fixes("69830b2")
    @property_settings
    @given(suffix=WORD, latest=st.integers(1, 1000), parent_newer=st.booleans())
    def test_divergent_parent_remains_candidate_for_newest_turn(self, suffix, latest, parent_newer):
        with isolated() as home:
            folder = home / ".omp/agent/sessions/--work--"
            common = dict(message("user", "common"), id="common", timestamp=iso(START))
            parent_turn = dict(message("user", "parent"), id="parent", timestamp=iso(START + (latest + 2 if parent_newer else 1) * 1000))
            child_turn = dict(message("user", "child"), id="child", timestamp=iso(START + (1 if parent_newer else latest + 2) * 1000))
            parent = session(folder / f"2026-11-20T12-00-00-000Z_parent-{suffix}.jsonl", f"parent-{suffix}", turns=[common, parent_turn])
            session(folder / f"2026-11-20T12-01-00-000Z_child-{suffix}.jsonl", f"child-{suffix}",
                    turns=[common, child_turn], parent=f"parent-{suffix}")
            with processes({42: ["omp", "--restore", str(parent)]}):
                result = agents._pi_info(42)
            self.assertEqual(result["sessionId"], ("parent-" if parent_newer else "child-") + suffix)
            self.assertEqual(result["identityExact"], parent_newer)

    @fixes("6a7019b")
    @property_settings
    @given(interval=st.integers(1, 100), budget=st.integers(1, 100), extra=st.integers(1, 100))
    def test_crashed_fetch_expires_and_old_release_cannot_free_new_owner(self, interval, budget, extra):
        clock = [1000.0]
        until = clock[0] + budget
        with isolated(), mock.patch.object(fetch.time, "time", side_effect=lambda: clock[0]):
            self.assertEqual(fetch._claim_fetch(interval, ["codex"], until), ["codex"])
            clock[0] = max(until, 1000 + interval) + 1
            newer = clock[0] + extra
            self.assertEqual(fetch._claim_fetch(interval, ["codex"], newer), ["codex"])
            fetch._release_fetch(["codex"], until)
            self.assertEqual(fetch._claim_fetch(interval, ["codex"], newer + 1), [])
            clock[0] = newer + interval + 1
            self.assertEqual(fetch._claim_fetch(interval, ["codex"], clock[0] + budget), ["codex"])

    @fixes("6a7019b")
    @property_settings
    @given(count=st.integers(1, 30), ahead=st.integers(1, 10000), used=st.integers(0, 100))
    def test_future_history_suffix_drops_without_erasing_past(self, count, ahead, used):
        now = int(NOW.timestamp())
        runs = [[now - (count - i) * 60, now - (count - i) * 60 + 30, used, None] for i in range(count)]
        key = "codex:a@example.com:primary"
        payload = {"history": {key: [*runs, [now + ahead, now + ahead + 1, 99, None]]}}
        self.assertEqual(fetch._usage_history_entries(payload, NOW), {key: runs})

    @fixes("6a7019b")
    @property_settings
    @given(used=st.integers(0, 100), exponent=st.integers(20, 100), count=st.integers(1, 10))
    def test_unrepresentable_meridian_times_keep_usage_and_reset_counts(self, used, exponent, count):
        with isolated():
            invalid = 10.0 ** exponent
            profile = {"id": "a", "email": "a@example.com", "subscriptionType": "max"}
            raw = {"fetchedAt": invalid, "windows": [{"type": "five_hour", "utilization": used / 100, "resetsAt": invalid}],
                   "bankedResets": {"eligible": True, "grants": [{"resetsLeft": count, "expiresAt": invalid}]}}
            [result] = fetch._meridian_claude_account(profile, raw, None)
            self.assertEqual((result["ok"], result["primary"]["usedPercent"], result["primary"]["resetsAt"]),
                             (True, used, None))
            self.assertEqual(result["resetCredits"], {"count": count, "soonestExpiresAt": None})
            self.assertEqual(fetch._meridian_seat_resets({"available": count, "expiresAt": [invalid]}),
                             {"count": count, "soonestExpiresAt": None})

    @fixes("6a7019b")
    @property_settings
    @given(offset=st.integers(-3600, 3600), count=st.integers(1, 10))
    def test_expired_cached_saved_resets_are_not_advertised(self, offset, count):
        with isolated():
            now = dt.datetime.now(dt.timezone.utc)
            credits = {"count": count, "soonestExpiresAt": (now + dt.timedelta(seconds=offset)).isoformat()}
            path = Path(fetch._state_file(fetch.CLAUDE_RESET_CACHE_NAME))
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"a@example.com": {"at": now.timestamp(), "credits": credits}}))
            result = fetch._claude_reset_credits_for("a@example.com", None, False)
            self.assertEqual(result, credits if offset > 0 else None)

    @fixes("6a7019b")
    @property_settings
    @given(words=st.lists(WORD, min_size=2, max_size=8, unique=True))
    def test_concurrent_forecast_cache_writers_publish_complete_readings(self, words):
        with isolated():
            payloads = [{"ok": True, "marker": word, "padding": word * 8192} for word in words]
            gate = threading.Barrier(len(payloads))
            def write(payload):
                reads = []
                gate.wait(timeout=5)
                for _ in range(3):
                    fetch._forecast_cache_write(payload)
                    try:
                        raw = Path(fetch._state_file(fetch.FORECAST_CACHE_NAME)).read_bytes()
                    except PermissionError:
                        if not agents.state_paths.WINDOWS:
                            raise
                        reads.append(None)
                        continue
                    reads.append(json.loads(raw)["forecast"])
                return reads
            with ThreadPoolExecutor(max_workers=len(payloads)) as pool:
                reads = [read for batch in pool.map(write, payloads) for read in batch]
            # Windows can refuse an open during replace; any reading served must be whole.
            self.assertTrue(any(read is not None for read in reads))
            for read in reads:
                if read is not None:
                    self.assertIn(read, payloads)
            self.assertIn(fetch._forecast_cache_read(None), payloads)

    @fixes("329c210")
    @property_settings
    @given(size=st.integers(0, 2048), excess=st.integers(1, 200))
    def test_http_worker_body_limit_and_success_payload(self, size, excess):
        class Output:
            def __init__(self):
                self.buffer = io.BytesIO()
                self.text = ""
            def write(self, text):
                self.text += text
        for body, expected in ((b"x" * size, 0), (b"x" * (fetch.FORECAST_MAX_BODY_BYTES + excess), 1)):
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.read.side_effect = lambda limit: body[:limit]
            output = Output()
            request = io.StringIO(json.dumps({"url": "https://example.invalid", "timeout": 1}))
            with mock.patch("urllib.request.urlopen", return_value=response), mock.patch.object(fetch.sys, "stdin", request), mock.patch.object(fetch.sys, "stdout", output):
                self.assertEqual(fetch._http_worker(), expected)
            self.assertEqual(output.buffer.getvalue(), body if expected == 0 else b"")

    @fixes("329c210", "6a7019b")
    @property_settings
    @given(timeout=st.integers(1, 20), spent=st.integers(0, 50))
    def test_http_total_budget_includes_worker_startup_and_kills_timeout(self, timeout, spent):
        requested = []
        killed = []
        class Worker:
            returncode = 0
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def communicate(self, request=None, timeout=None):
                if request is None:
                    return b"", b""
                requested.append(timeout)
                raise subprocess.TimeoutExpired("http-worker", timeout)
            def kill(self):
                killed.append(True)
        with mock.patch.object(fetch.time, "monotonic", side_effect=[1000, 1000 + spent]), mock.patch.object(fetch.subprocess, "Popen", return_value=Worker()):
            with self.assertRaises(subprocess.TimeoutExpired):
                fetch._read_http_body("https://example.invalid", timeout)
        self.assertEqual(requested, [max(0, timeout - spent)])
        self.assertEqual(killed, [True])


class RefreshBudgetProperties(unittest.TestCase):
    @fixes("6a7019b")
    @property_settings
    @given(timeout=st.integers(1, 100), left=st.integers(0, 250))
    def test_fallback_cli_attempts_share_the_remaining_run_budget(self, timeout, left):
        clock = [1000.0]
        budgets = []
        def stalled(command, timeout, **_):
            budgets.append(timeout)
            clock[0] += timeout
            raise subprocess.TimeoutExpired(command, timeout)
        with mock.patch.object(fetch.time, "monotonic", side_effect=lambda: clock[0]), mock.patch.object(
            fetch.subprocess, "run", side_effect=stalled
        ):
            [result] = fetch._fetch_sources("cli", "claude", timeout, deadline=1000 + left)
        self.assertEqual(sum(budgets), min(left, 2 * timeout))
        self.assertTrue(all(budget > 0 for budget in budgets))
        self.assertEqual(result["error"]["code"], "timeout")

    @fixes("329c210")
    @property_settings
    @given(used=st.integers(0, 100), invalid_byte=st.integers(128, 255))
    def test_one_provider_decode_failure_does_not_hide_healthy_provider(self, used, invalid_byte):
        with isolated() as home:
            output = io.StringIO()
            def cli(command, **_):
                if "--version" in command:
                    return subprocess.CompletedProcess(command, 0, "CodexBar 1.0", "")
                provider = command[command.index("--provider") + 1]
                if provider == "kilo":
                    raise UnicodeDecodeError("utf-8", bytes([invalid_byte]), 0, 1, "invalid")
                return subprocess.CompletedProcess(command, 0, json.dumps({"usage": {"primary": {"usedPercent": used}}}), "")
            with mock.patch.object(fetch.subprocess, "run", side_effect=cli), mock.patch.object(fetch.sys, "stdout", output):
                self.assertEqual(fetch.main(["--cli-path", str(home / "cli"), "--providers", "kilo,zai", "--usage-source", "codexbar"]), 0)
            result = json.loads(output.getvalue())
            self.assertIsNone(result["fatal"])
            bad, good = result["providers"]
            self.assertEqual((bad["id"], bad["ok"], bad["error"]["code"]), ("kilo", False, "parse"))
            self.assertEqual((good["id"], good["ok"], good["primary"]["usedPercent"]), ("zai", True, used))

    @fixes("3abf021")
    @property_settings
    @given(suffix=WORD, elapsed=st.integers(1, 59))
    def test_unacknowledged_dispatch_stays_owned_until_startup_expires(self, suffix, elapsed):
        clock = [1000.0]
        with isolated() as home, mock.patch.object(focus, "AGGREGATE_PATH", home / "agents.json"), mock.patch.object(
            focus.time, "monotonic", side_effect=lambda: clock[0]
        ), mock.patch.object(focus.sys, "stderr", io.StringIO()):
            def unknown(*_):
                raise focus._DispatchAckUnknown
            self.assertEqual(focus._session_operation("omp", suffix, "launch", unknown), 8)
            clock[0] += elapsed
            self.assertEqual(focus._session_operation("omp", suffix, "launch", lambda *_: 0), 5)
            clock[0] = 1061
            self.assertEqual(focus._session_operation("omp", suffix, "launch", lambda *_: 0), 0)


    @fixes("90bc34d", "6a7019b")
    @property_settings
    @given(cached_used=st.integers(0, 100), fresh_used=st.integers(0, 100), interval=st.integers(1, 200))
    def test_partial_claim_fetches_only_due_provider_without_refreshing_meridian(self, cached_used, fresh_used, interval):
        with isolated() as home:
            now = dt.datetime.now(dt.timezone.utc)
            cli = str(home / "cli")
            fetch._usage_cache_write(fetch._usage_cache_scopes(cli, ["claude"]), [usage("claude", "a@example.com", cached_used, now)], now)
            claim = Path(fetch._state_file(fetch.FETCH_CLAIM_NAME))
            claim.write_text(json.dumps({"claude": now.timestamp()}))
            launched, http = [], []
            def run(command, **_):
                if "--version" in command:
                    return subprocess.CompletedProcess(command, 0, "CodexBar 1.0", "")
                provider = command[command.index("--provider") + 1]
                launched.append(provider)
                return subprocess.CompletedProcess(command, 0, json.dumps({"usage": {"primary": {"usedPercent": fresh_used}}}), "")
            def no_http(*args, **kwargs):
                http.append(args)
                raise OSError("offline")
            output = io.StringIO()
            with mock.patch.object(fetch.subprocess, "run", side_effect=run), mock.patch.object(
                fetch.subprocess, "Popen", side_effect=no_http
            ), mock.patch.object(fetch.sys, "stdout", output):
                self.assertEqual(fetch.main(["--cli-path", cli, "--providers", "claude,kilo", "--usage-source", "codexbar",
                                             "--min-interval", str(interval)]), 0)
            result = json.loads(output.getvalue())
            self.assertEqual(launched, ["kilo"])
            self.assertEqual(http, [])
            claude, kilo = result["providers"]
            self.assertEqual((claude["id"], claude["primary"]["usedPercent"], claude["stale"], claude["updatedAt"]),
                             ("claude", cached_used, False, now.isoformat()))
            self.assertEqual((kilo["id"], kilo["primary"]["usedPercent"]), ("kilo", fresh_used))
            restored = fetch._usage_cache_read(fetch._usage_cache_scopes(cli, ["claude"]), dt.datetime.now(dt.timezone.utc))
            self.assertEqual(restored["claude"][0]["primary"]["usedPercent"], cached_used)

    @fixes("90bc34d")
    @property_settings
    @given(cadence=st.integers(1, 7), age=st.integers(1000, 10000))
    def test_refused_usage_claim_still_refreshes_independent_forecast(self, cadence, age):
        with isolated():
            now = dt.datetime.now(dt.timezone.utc)
            last = now - dt.timedelta(hours=1)
            cached = {"ok": True, "expectedAt": "2000-01-01T00:00:00+00:00"}
            with mock.patch.object(fetch.time, "time", return_value=now.timestamp() - age):
                fetch._forecast_cache_write(cached)
            claim = Path(fetch._state_file(fetch.FETCH_CLAIM_NAME))
            claim.write_text(json.dumps({"codex": now.timestamp()}))
            urls = []
            class Worker:
                returncode = 0
                def __enter__(self):
                    return self
                def __exit__(self, *_):
                    pass
                def communicate(self, request=None, timeout=None):
                    url = json.loads(request)["url"]
                    urls.append(url)
                    payload = {"last_reset_at": last.isoformat(), "cadence": {"recent_median_days": cadence}} if url.endswith("/forecast") else {}
                    return json.dumps(payload).encode(), b""
            output = io.StringIO()
            with mock.patch.object(fetch.subprocess, "Popen", side_effect=lambda *a, **k: Worker()), mock.patch.object(
                fetch.subprocess, "run", side_effect=AssertionError("a refused claim must not launch usage")
            ), mock.patch.object(fetch.sys, "stdout", output):
                self.assertEqual(fetch.main(["--cli-path", "missing", "--providers", "codex", "--usage-source", "codexbar",
                                             "--min-interval", "60", "--forecast-url", "https://example.invalid/forecast"]), 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result["sharedCache"])
            self.assertIn("https://example.invalid/forecast", urls)
            self.assertEqual(dt.datetime.fromisoformat(result["forecast"]["expectedAt"]), last + dt.timedelta(days=cadence))


class RemainingCoreProperties(unittest.TestCase):
    @fixes("329c210")
    @property_settings
    @given(words=st.lists(WORD, min_size=10, max_size=50), polls=st.integers(2, 6))
    def test_cold_pollers_reuse_checkpoint_without_rereading_unchanged_transcript(self, words, polls):
        with isolated() as home:
            path = write_rows(home / ".claude/projects/-work/sid.jsonl",
                              [{"type": "user", "message": {"content": word}} for word in words])
            state = home / ".claude/sessions/42.json"
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({"sessionId": "sid", "cwd": "/work", "status": "idle"}))
            aggregate = home / "agents.json"
            read_work = [0]
            class Meter:
                def __init__(self, source):
                    self.source = source
                def __enter__(self):
                    self.source.__enter__()
                    return self
                def __exit__(self, *args):
                    return self.source.__exit__(*args)
                def __getattr__(self, name):
                    return getattr(self.source, name)
                def read(self, *args):
                    data = self.source.read(*args)
                    read_work[0] += len(data)
                    return data
                def readline(self, *args):
                    data = self.source.readline(*args)
                    read_work[0] += len(data)
                    return data
                def __iter__(self):
                    return self
                def __next__(self):
                    line = self.readline()
                    if not line:
                        raise StopIteration
                    return line
            builtin_open, io_open = builtins.open, io.open
            def metered(open_file):
                def opened(name, *args, **kwargs):
                    source = open_file(name, *args, **kwargs)
                    if isinstance(name, (str, os.PathLike)) and Path(name) == path:
                        return Meter(source)
                    return source
                return opened
            terminal, environment = in_terminal(42)
            with processes({**terminal, 42: ["claude"]}, environment=environment), mock.patch.object(
                agents, "_ppid_of", side_effect=lambda pid: 0 if pid == 10 else 10
            ), mock.patch.object(builtins, "open", side_effect=metered(builtin_open)), mock.patch.object(
                io, "open", side_effect=metered(io_open)
            ):
                first, _ = agents._locked_sweep(aggregate_path=aggregate)
                self.assertEqual(first["agents"][0]["lastPrompt"], words[-1])
                self.assertGreater(read_work[0], 0)
                read_work[0] = 0
                for _ in range(polls):
                    # Every installed poller starts without an in-process checkpoint.
                    agents._TRANSCRIPT_CACHE.clear()
                    current, _ = agents._locked_sweep(aggregate_path=aggregate)
                    self.assertEqual(current["agents"][0]["lastPrompt"], words[-1])
                self.assertEqual(read_work[0], 0)

    @fixes("d77050e")
    @property_settings
    @given(depth=st.integers(1100, 1300), suffix=WORD)
    def test_nested_codex_metadata_and_index_rows_do_not_hide_healthy_thread(self, depth, suffix):
        with isolated() as home:
            codex_home = home / "custom codex"
            folder = codex_home / "sessions/2026/11/20"
            deep = "[" * depth + "]" * depth
            bad = folder / "rollout-x-bad.jsonl"
            bad.parent.mkdir(parents=True)
            bad.write_text('{"type":"session_meta","payload":' + deep + "}\n")
            good = write_rows(folder / f"rollout-x-{suffix}.jsonl", [
                {"type": "session_meta", "payload": {"id": suffix, "cwd": "/work", "timestamp": iso(START)}},
                {"type": "response_item", "payload": {"type": "message", "role": "user",
                                                     "content": [{"type": "input_text", "text": suffix}]}}])
            index = codex_home / "session_index.jsonl"
            index.write_text('{"id":' + json.dumps(suffix) + ',"nested":' + deep + "}\n" +
                             json.dumps({"id": suffix, "thread_name": suffix}) + "\n")
            table = {42: ["codex"], 77: ["codex", "app-server"]}
            env = {(pid, "CODEX_HOME"): codex_home.as_posix() for pid in table}
            with processes(table, files={77: [str(bad), str(good)]}, environment=env):
                result = agents._codex_info(42)
            self.assertEqual((result["sessionId"], result["windowTitle"], result["lastPrompt"]),
                             (suffix, suffix, suffix))

    @fixes("d77050e")
    @property_settings
    @given(depth=st.integers(1100, 1300), suffix=WORD)
    def test_nested_sqlite_message_and_part_payloads_do_not_hide_healthy_message(self, depth, suffix):
        with isolated() as home:
            path = home / ".local/share/opencode/opencode.db"
            path.parent.mkdir(parents=True)
            deep = "[" * depth + "]" * depth
            with contextlib.closing(sqlite3.connect(path)) as con, con:
                con.executescript("""
                    CREATE TABLE session (id TEXT, directory TEXT, title TEXT, time_updated INTEGER);
                    CREATE TABLE message (id TEXT, session_id TEXT, time_created INTEGER, data TEXT);
                    CREATE TABLE part (message_id TEXT, time_created INTEGER, data TEXT);
                """)
                con.execute("INSERT INTO session VALUES (?, ?, ?, ?)", ("sid", "/work", suffix, START))
                con.execute("INSERT INTO message VALUES (?, ?, ?, ?)", ("bad", "sid", 1, '{"role":"assistant","nested":' + deep + "}"))
                con.execute("INSERT INTO message VALUES (?, ?, ?, ?)", ("good", "sid", 2, json.dumps({"role": "assistant", "model_id": "provider/" + suffix})))
                con.execute("INSERT INTO part VALUES (?, ?, ?)", ("good", 1, '{"type":"text","nested":' + deep + "}"))
                con.execute("INSERT INTO part VALUES (?, ?, ?)", ("good", 2, json.dumps({"type": "text", "text": suffix})))
            with processes({42: ["opencode"]}):
                result = agents._opencode_info(42)
            self.assertEqual((result["sessionId"], result["model"]), ("sid", "provider/" + suffix))
            self.assertEqual(result["recent"][-1]["text"], suffix)

    @fixes("cc5b7c2")
    @property_settings
    @given(token=WORD, count=st.integers(1, 8))
    def test_saved_reset_request_uses_claude_client_identity_at_http_boundary(self, token, count):
        requests = []
        body = json.dumps({"cedar_ember": {"eligible": True, "grants": [{"resets_left": count}]}}).encode()
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = lambda limit: body[:limit]
        def network(request, **_):
            requests.append(request)
            return response
        class Output:
            def __init__(self):
                self.buffer = io.BytesIO()
            def write(self, text):
                raise AssertionError(text)
        class Worker:
            returncode = 0
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def communicate(self, request=None, timeout=None):
                output = Output()
                with mock.patch.object(fetch.sys, "stdin", io.StringIO(request.decode())), mock.patch.object(
                    fetch.sys, "stdout", output
                ):
                    self.returncode = fetch._http_worker()
                return output.buffer.getvalue(), b""
        with mock.patch.object(fetch.subprocess, "Popen", side_effect=lambda *a, **k: Worker()), mock.patch(
            "urllib.request.urlopen", side_effect=network
        ):
            answered, credits = fetch._fetch_claude_reset_credits(token, 1)
        self.assertTrue(answered)
        self.assertEqual(credits, {"count": count, "soonestExpiresAt": None})
        [request] = requests
        self.assertEqual(request.full_url, "https://api.anthropic.com/api/oauth/usage?cedar_ember=1&skip_spend=1")
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["authorization"], "Bearer " + token)
        self.assertEqual(headers["anthropic-beta"], "oauth-2025-04-20")
        self.assertEqual(headers["user-agent"], "claude-cli/2.1.280 (external, cli)")

    @fixes("6a7019b")
    @settings(parent=property_settings, max_examples=8)
    @given(suffix=WORD, left=st.integers(1, 8), right=st.integers(1, 8))
    def test_independent_reset_credit_writers_wait_for_shared_lock_and_merge_accounts(self, suffix, left, right):
        worker = r'''
import io, json, sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import sterna_fetch as fetch
email, count = sys.argv[2], int(sys.argv[3])
class Worker:
    returncode = 0
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def communicate(self, request=None, timeout=None):
        return json.dumps({"cedar_ember": {"eligible": True, "grants": [{"resets_left": count}]}}).encode(), b""
print("ready", flush=True)
assert sys.stdin.readline() == "go\n"
with mock.patch.object(fetch.subprocess, "Popen", side_effect=lambda *a, **k: Worker()):
    result = fetch._claude_reset_credits_for(email, "test-token", True)
print(json.dumps(result), flush=True)
'''
        with isolated():
            path = Path(fetch._state_file(fetch.CLAUDE_RESET_CACHE_NAME))
            path.parent.mkdir(parents=True)
            original = {"kept@example.com": {"at": 1, "credits": {"count": 7, "soonestExpiresAt": None}}}
            path.write_text(json.dumps(original))
            before = path.read_bytes()
            accounts = [(f"a-{suffix}@example.com", left), (f"b-{suffix}@example.com", right)]
            children = []
            try:
                with open(str(path) + ".lock", "a") as lock:
                    fetch.state_paths.lock(lock)
                    for email, count in accounts:
                        child = subprocess.Popen([sys.executable, "-c", worker, str(SCRIPTS), email, str(count)],
                                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                        children.append(child)
                        self.assertEqual(child.stdout.readline(), "ready\n")
                    for child in children:
                        child.stdin.write("go\n")
                        child.stdin.flush()
                        child.stdin.close()
                        child.stdin = None
                    for child in children:
                        with self.assertRaises(subprocess.TimeoutExpired):
                            child.communicate(timeout=0.05)
                    self.assertEqual(path.read_bytes(), before)
                for child, (_, count) in zip(children, accounts):
                    stdout, stderr = child.communicate(timeout=5)
                    self.assertEqual(child.returncode, 0, stderr)
                    self.assertEqual(json.loads(stdout), {"count": count, "soonestExpiresAt": None})
            finally:
                for child in children:
                    if child.poll() is None:
                        child.kill()
                    child.communicate(timeout=5)
            saved = json.loads(path.read_bytes())
            expected = {"kept@example.com": 7, **dict(accounts)}
            self.assertEqual({email: row["credits"]["count"] for email, row in saved.items()}, expected)


if __name__ == "__main__":
    unittest.main()
