"""Generated startup-state migrations and synchronous daemon lookup answers."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from props import fixes, given, property_settings, st

ROOT = Path(__file__).resolve().parents[1]
LUAU = shutil.which("luau")


def luau(value):
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        return "{" + ",".join(f"[{luau(k)}]={luau(v)}" for k, v in value.items()) + "}"
    return "{" + ",".join(luau(v) for v in value) + "}"


@unittest.skipUnless(LUAU, "needs the luau CLI")
class StartupProperties(unittest.TestCase):
    def run_startup(self, preload, assertions):
        source = "\n".join([
            (ROOT / "tests/tern_fake.luau").read_text(encoding="utf-8"),
            preload,
            (ROOT / "tern/host.luau").read_text(encoding="utf-8"),
            "do (function()\n" + assertions + "\nend)() end",
        ])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "startup.luau"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run([LUAU, str(path)], encoding="utf-8", capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @fixes("83cc9c2")
    @property_settings
    @given(
        old=st.dictionaries(
            st.sampled_from(["waitingResumes", "waitingLaunches", "waitingToasts", "waitingRequest"]),
            st.dictionaries(st.text(alphabet="abcdef0123456789", min_size=1, max_size=12), st.integers(0, 100000), min_size=1, max_size=4),
            min_size=1, max_size=4,
        ),
        existing=st.dictionaries(st.sampled_from(["waitingResumes", "waitingToasts"]), st.integers(0, 9999), max_size=2),
        former=st.sampled_from(["codexbar-agentview", "codexbar"]),
        carried=st.booleans(),
        configured=st.booleans(),
    )
    def test_unconfigured_install_preserves_pending_state(self, old, existing, former, carried, configured):
        old = {
            key: (
                {sid: {"result": "done" if stamp % 2 else "failed"} for sid, stamp in value.items()}
                if key == "waitingResumes" else
                {sid: True for sid in value} if key == "waitingToasts" else
                {"pane": 99, "seq": next(iter(value.values())), "op": "launch",
                 "session": next(iter(value)), "command": "omp --resume " + next(iter(value))}
                if key == "waitingRequest" else value
            )
            for key, value in old.items()
        }
        current = {
            key: {"current": {"result": "done"}} if key == "waitingResumes" else {"current": True}
            for key in existing
        }
        if carried:
            current["carried"] = True
        if configured:
            current["settings"] = {"usage": False}
        expected = dict(current)
        if not carried and not configured:
            for key, value in old.items():
                expected.setdefault(key, value)
        expected["carried"] = True
        preload = (
            f"fake.kv = {luau(current)}\n"
            f"fake.files['/plugin-data/sterna/../{former}/kv.json'] = fake.json({luau(old)})"
        )
        assertions = [
            f"assert(tern.json.encode(fake.kv[{luau(key)}]) == tern.json.encode({luau(value)}), {luau('lost or overwrote ' + key)})"
            for key, value in expected.items() if key != "settings"
        ]
        if configured:
            assertions.append("assert(fake.kv.settings.usage == false, 'overwrote the existing usage preference')")
        if carried or configured:
            assertions.extend(f"assert(fake.kv[{luau(key)}] == nil, 'reimported former state')" for key in old.keys() - current.keys())
        self.run_startup(preload, "\n".join(assertions))

    @fixes("9c4393e")
    @property_settings
    @given(pid=st.integers(1, 999999), suffix=st.text(alphabet="abcdef0123456789", min_size=1, max_size=24), status=st.integers(0, 10), throws=st.booleans())
    def test_synchronous_lookup_answer_does_not_suspend_waits(self, pid, suffix, status, throws):
        identifier = f"{pid}-{suffix}" if status == 0 and not throws else None
        preload = f"""
tern.runtime.os = 'macos'
do
    local run = tern.process.run
    tern.process.run = function(argv, opts, cb)
        if argv[1] == '/bin/sh' then
            if {luau(throws)} then error('spawn unavailable') end
            cb({{ status = {status}, stdout = {luau(f'{pid} {suffix}')}, stderr = '', timed_out = false }})
            return
        end
        run(argv, opts, cb)
    end
end
"""
        assertions = f"""
local initial = table.clone(fake.timers)
for _, timer in initial do
    if timer.delay == 0 then timer.cb() end
end
assert(store.daemonKnown == true, 'synchronous lookup answer was overwritten')
assert(store.daemonId == {luau(identifier)}, 'wrong daemon identity')
store.waitingTicking = false
waitingTick()
local count = 0
for _, run in fake.runsOf('sterna_waiting.py') do
    if fake.has(run.argv, 'tick') then
        count += 1
        local index = table.find(run.argv, '--daemon')
        assert((index ~= nil) == {luau(identifier is not None)}, 'tick used wrong identity scope')
        if index then assert(run.argv[index + 1] == {luau(identifier)}) end
    end
end
assert(count > 0, 'daemon lookup left wait checks suspended')
"""
        self.run_startup(preload, assertions)
