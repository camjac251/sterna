"""Generated waiting lifecycle, GitHub and command-proof regressions."""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from props import fixes, given, property_settings, st
from hypothesis import example as explicit_example
import test_sterna_waiting as fixtures
import test_waiting_github as ghfixtures

waiting = fixtures.waiting
github = ghfixtures.github
SID, OTHER = fixtures.SID, fixtures.OTHER
words = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=18)


@contextlib.contextmanager
def example():
    # unittest setUp is not per Hypothesis example. Borrow only the fixture,
    # never its test classes, and dispose its filesystem and patches each time.
    case = fixtures.Case()
    case.setUp()
    try:
        yield case
    finally:
        case.doCleanups()


def save(case, state):
    (case.state_dir / "waiting.json").write_text(json.dumps(state), encoding="utf-8")


def closed(case):
    case.agents(closed=[{"sessionId": SID, "cwd": str(case.root),
                         "resumeCommand": f"omp --resume {SID}"}])


def poll(fake, memo=None, now=1000, until="ready"):
    return github.poll({"repo": ghfixtures.REPO, "number": 7, "until": until},
                       {} if memo is None else memo, run=fake, now=now)


class WaitingRuntimeProperties(unittest.TestCase):
    @fixes("8d21314", "25a196c")
    @property_settings
    @given(age=st.integers(min_value=121, max_value=86400), broken=st.booleans())
    def test_unknown_scan_stays_stale_until_a_fresh_sweep(self, age, broken):
        with example() as c:
            wait = c.add("--kind", "time", "--in", "1s", "--prompt", "go")["id"]
            c.agents(SID, swept_at=c.clock - timedelta(seconds=age))
            if broken:
                (c.state_dir / "agents.json").write_text("{torn")
            c.advance(seconds=2)
            answer = c.tick("--window")
            since = c.clock.isoformat()
            self.assertEqual(answer["view"]["health"]["agents_stale_since"], since)
            self.assertFalse(any(a["type"] == "resume" for a in answer["actions"]))
            self.assertIsNone(c.wait_of(wait)["reason"])
            c.advance(seconds=5)
            self.assertEqual(c.tick()["view"]["health"]["agents_stale_since"], since)
            c.agents(SID, swept_at=c.clock)
            c.heartbeat()
            self.assertIsNone(c.tick()["view"]["health"]["agents_stale_since"])

    @fixes("8d21314")
    @property_settings
    @given(offset=st.integers(min_value=0, max_value=600))
    def test_absent_scan_is_reported_without_inventing_closed_sessions(self, offset):
        with example() as c:
            c.add("--kind", "later")
            c.advance(seconds=offset)
            self.assertEqual(c.tick()["view"]["health"]["agents_stale_since"], c.clock.isoformat())

    @fixes("25a196c", "f66849f")
    @property_settings
    @given(pane=st.integers(min_value=1, max_value=10000), slept=st.integers(min_value=121, max_value=7200))
    def test_reboot_forgets_old_scan_liveness_and_reported_panes(self, pane, slept):
        with example() as c:
            c.system_boot = "before"
            c.agents(SID, boot="before", swept_at=c.clock)
            c.heartbeat(SID, "--pane", str(pane))
            wait, _ = c.queued_prompt()
            c.system_boot = "after"
            c.advance(seconds=slept)
            answer = c.tick()
            self.assertFalse(c.session()["live"])
            self.assertNotIn(str(pane), answer["view"]["extension_panes"])
            self.assertEqual(c.state()["sessions"][SID]["prompt_queue"][0]["state"], "queued")
            self.assertNotEqual(c.wait_of(wait)["reason"], waiting.REASON_NO_EXTENSION)
            c.agents(SID, boot="after", swept_at=c.clock)
            c.heartbeat(SID, "--pane", str(pane + 1))
            self.assertEqual(c.run_cli("list")["extension_panes"][str(pane + 1)]["session"], SID)

    @fixes("4d8f0ae")
    @property_settings
    @given(delay=st.integers(min_value=1, max_value=600), suffix=words)
    def test_one_corrupt_record_does_not_stop_other_timers_or_repeat_its_alarm(self, delay, suffix):
        with example() as c:
            bad = c.add("--kind", "later", session=OTHER)["id"]
            good = c.add("--kind", "time", "--in", f"{delay}s")["id"]
            state = c.state()
            state["sessions"][OTHER]["waits"][0]["deadline"] = "invalid-" + suffix
            save(c, state)
            c.advance(seconds=delay + 1)
            c.tick()
            self.assertEqual(c.wait_of(good)["state"], "fired")
            self.assertEqual(c.wait_of(bad, OTHER)["state"], "needs_attention")
            self.assertTrue(c.wait_of(bad, OTHER)["reason"].startswith("internal error:"))
            history = c.session(OTHER)["history"]
            c.advance(seconds=31)
            c.tick()
            self.assertEqual(c.session(OTHER)["history"], history)

    @fixes("6c1fa02")
    @property_settings
    @given(count=st.integers(min_value=1, max_value=4))
    def test_unavailable_github_dependency_is_tick_health_not_record_quarantine(self, count):
        with example() as c:
            for i in range(count):
                c.add("--kind", "pr", "--repo", "o/r", "--number", str(i + 1))
            # Missing external dependency, rather than a patched internal helper.
            with mock.patch.dict(sys.modules, {"waiting_github": None}):
                health = c.tick()["view"]["health"]
            self.assertIn("PR checks:", health["error"])
            self.assertTrue(all(w["state"] == "waiting" and w["reason"] is None
                                for w in c.waits().values()))

    @fixes("9edc775")
    @property_settings
    @given(panes=st.lists(st.integers(min_value=1, max_value=9999), min_size=2, max_size=6, unique=True))
    def test_outbox_routes_pane_actions_to_their_own_daemon(self, panes):
        with example() as c:
            c.tick("--daemon", "owner")
            for i, pane in enumerate(panes):
                c.run_cli("add", "--pane", str(pane), "--kind", "later", "--park",
                          "--daemon", "owner" if i % 2 == 0 else "other")
            answer = c.tick("--daemon", "owner")
            self.assertEqual([a["pane"] for a in answer["actions"] if a["type"] == "park"], panes[::2])
            self.assertEqual([a["pane"] for a in c.state()["actions"]], panes)

    @fixes("6d41b95")
    @property_settings
    @given(depth=st.integers(min_value=1, max_value=6), start=st.integers(min_value=10, max_value=100000), daemon=st.booleans())
    def test_only_a_daemon_ancestor_names_the_panes(self, depth, start, daemon):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            for i in range(depth + 1):
                pid = start + i
                parent = pid - 1 if i else 1
                row = proc / str(pid)
                row.mkdir()
                fields = ["S", str(parent), *["0"] * 17, str(pid * 100)]
                (row / "stat").write_text(f"{pid} (tern) {' '.join(fields)}\n")
                mode = "daemon" if daemon and i == 0 else ("tray" if i % 2 else "remote")
                (row / "cmdline").write_bytes(f"/bin/tern\0{mode}\0".encode())
            expected = f"{start}-{start * 100}" if daemon else None
            self.assertEqual(waiting._daemon_above(start + depth, proc), expected)

    @fixes("f38f461")
    @property_settings
    @given(sleep=st.integers(min_value=3600, max_value=86400))
    def test_sleep_does_not_steal_a_live_daemons_ticker(self, sleep):
        if not fixtures.NAMES_DAEMONS:
            self.skipTest("requires process identity")
        with example() as c:
            daemon = fixtures.DaemonTests.own_daemon(c)
            # Awake time is a clock boundary: wall time includes sleep, this does not.
            with mock.patch.object(waiting, "_awake_s", return_value=1000.0):
                c.tick("--daemon", daemon)
                c.advance(seconds=sleep)
                self.assertEqual(c.tick("--daemon", "other")["skipped"], waiting.TICK_SKIPPED)

    @fixes("55004e8")
    @property_settings
    @given(ages=st.lists(st.integers(min_value=0, max_value=10 * 86400), min_size=1, max_size=8))
    def test_retention_uses_age_and_preserves_surviving_chain_and_history(self, ages):
        with example() as c:
            head = c.add("--kind", "time", "--in", "20d")["id"]
            ids = [head]
            for _ in ages:
                ids.append(c.add("--kind", "later", "--after", ids[-1])["id"])
            tail = c.add("--kind", "later", "--after", ids[-1])["id"]
            state = c.state()
            record = state["sessions"][SID]
            for wait, age in zip(record["waits"][1:], ages):
                wait.update(state="done", done_at=(c.clock - timedelta(seconds=age)).isoformat())
            save(c, state)
            history = c.history()
            c.tick()
            kept = [wid for wid, age in zip(ids[1:], ages) if age <= 7 * 86400]
            self.assertEqual(list(c.waits()), [head, *kept, tail])
            self.assertEqual(c.history(), history)
            chain = [head, *kept, tail]
            self.assertEqual([c.waits()[wid]["next"] for wid in chain], [*chain[1:], None])

    @fixes("55004e8")
    @property_settings
    @given(ages=st.lists(st.integers(min_value=0, max_value=10 * 86400), min_size=1, max_size=8))
    def test_unused_pr_cache_rows_expire_without_expiring_legacy_rows(self, ages):
        with example() as c:
            entry = {"path": "/t", "offset": 0, "calls": [], "prs": [], "links": []}
            stamps = {str(i): (c.clock - timedelta(seconds=age)).isoformat() for i, age in enumerate(ages)}
            cachefile = c.state_dir / "pr_cache.json"
            cachefile.write_text(json.dumps({"version": waiting.PR_CACHE_VERSION,
                "sessions": {**{k: {**entry, "used_at": v} for k, v in stamps.items()}, "legacy": entry},
                "statuses": {k: {"asked_at": v} for k, v in stamps.items()}}))
            cache = waiting.PrCache()
            keep = {str(i) for i, age in enumerate(ages) if age <= 7 * 86400}
            self.assertEqual(set(cache.sessions), keep | {"legacy"})
            self.assertEqual(set(cache.statuses), keep)
            cache.save()
            saved = json.loads(cachefile.read_text())
            self.assertEqual(saved["sessions"]["legacy"]["used_at"], c.clock.isoformat())

    @fixes("aa345eb")
    @property_settings
    @given(interval=st.integers(min_value=60, max_value=3600), ahead=st.integers(min_value=2, max_value=100), snooze=st.integers(min_value=0, max_value=20000))
    def test_clock_recovery_bounds_machine_checks_not_user_deadlines(self, interval, ahead, snooze):
        with example() as c:
            wait = c.add("--kind", "command", "--argv", json.dumps([sys.executable, "-c", "pass"]),
                         "--interval", f"{interval}s")["id"]
            state = c.state()
            target = state["sessions"][SID]["waits"][0]
            bound = max(interval, waiting.CHECK_CLAIM_S, snooze)
            future = (c.clock + timedelta(seconds=bound * ahead)).isoformat()
            target.update(next_check_at=future, deadline=future, snooze_s=snooze)
            save(c, state)
            c.tick()
            self.assertEqual(c.waits()[wait]["next_check_at"], (c.clock + timedelta(seconds=bound)).isoformat())
            self.assertEqual(c.waits()[wait]["deadline"], future)

    @fixes("93ea7c5")
    @property_settings
    @given(count=st.integers(min_value=4, max_value=10), repeats=st.integers(min_value=1, max_value=4), errors=st.booleans())
    def test_unseen_old_toasts_fold_without_counting_a_wait_twice(self, count, repeats, errors):
        with example() as c:
            c.add("--kind", "later")
            state = c.state()
            old = (c.clock - timedelta(seconds=3601)).isoformat()
            state["actions"] = [{"id": f"a{i}", "type": "toast", "created_at": old, "level": "error" if errors and i == 0 else "info",
                "text": "changed", "wait": f"w{i % repeats}", "session": SID, "pane": None}
                for i in range(count)]
            save(c, state)
            toasts = [a for a in c.tick()["actions"] if a["type"] == "toast"]
            self.assertEqual(len(toasts), 1)
            n = min(count, repeats)
            self.assertEqual(toasts[0]["text"], f"{n} {'wait' if n == 1 else 'waits'} changed while no Tern window was open")
            self.assertEqual(toasts[0]["level"], "error" if errors else "info")

    @fixes("2d51398", "bbad50a")
    @property_settings
    @given(with_window=st.integers(min_value=1, max_value=179), absent=st.integers(min_value=361, max_value=7200))
    def test_resume_timeout_counts_only_unbroken_window_availability(self, with_window, absent):
        with example() as c:
            closed(c)
            wait = c.due_prompt()
            self.assertTrue(any(a["type"] == "resume" for a in c.tick("--window")["actions"]))
            c.advance(seconds=with_window)
            c.tick()
            c.advance(seconds=absent)
            answer = c.tick()
            self.assertTrue(any(a["type"] == "resume" for a in answer["actions"]))
            self.assertEqual(c.wait_of(wait)["reason"], waiting.REASON_NO_WINDOW)
            self.assertFalse(any(waiting.REASON_NO_WINDOW in a.get("text", "") for a in answer["actions"]))
            c.tick("--window")
            self.assertEqual(c.wait_of(wait)["reason"], waiting.REASON_RESUMING)
            c.advance(seconds=waiting.RESUME_GRACE_S - 1)
            self.assertTrue(any(a["type"] == "resume" for a in c.tick("--window")["actions"]))
            c.advance(seconds=1)
            self.assertFalse(any(a["type"] == "resume" for a in c.tick("--window")["actions"]))

    @fixes("7facc32")
    @property_settings
    @given(sleep=st.integers(min_value=1000, max_value=12000), grace=st.integers(min_value=361, max_value=899))
    def test_wake_allows_extension_heartbeat_before_flagging_missing(self, sleep, grace):
        with example() as c:
            c.live()
            wait = c.add("--kind", "time", "--in", "1s", "--prompt", "go")["id"]
            c.tick()
            c.advance(seconds=sleep)
            c.tick()
            c.tick_through(seconds=grace)
            self.assertIsNone(c.wait_of(wait)["reason"])
            c.tick_through(seconds=901 - grace)
            self.assertEqual(c.wait_of(wait)["reason"], waiting.REASON_NO_EXTENSION)
            c.heartbeat()
            self.assertIsNone(c.wait_of(wait)["reason"])

    @fixes("4f0f11c")
    @property_settings
    @given(age=st.integers(min_value=0, max_value=500), idle=st.booleans())
    def test_idle_heartbeat_settles_only_delivered_prompts_past_two_minutes(self, age, idle):
        with example() as c:
            c.live()
            wait, _ = c.queued_prompt()
            c.advance(seconds=age)
            c.heartbeat(SID, *(('--idle',) if idle else ()))
            self.assertEqual(c.wait_of(wait)["state"], "review" if idle and age > 120 else "acting")

    @fixes("5c7678a")
    @property_settings
    @given(watched=st.integers(min_value=1, max_value=5), attention=st.integers(min_value=0, max_value=4))
    def test_done_leaves_watched_waits_when_any_wait_is_on_me(self, watched, attention):
        with example() as c:
            timers = [c.add("--kind", "time", "--in", f"{i + 1}h")["id"] for i in range(watched)]
            mine = [c.add("--kind", "later")["id"] for _ in range(attention)]
            # Saved question flags may coexist with independently watched timers.
            state = c.state()
            for wait in state["sessions"][SID]["waits"]:
                if wait["id"] in mine:
                    wait.update(on_me=True, reason=waiting.REASON_QUESTION)
            save(c, state)
            c.run_cli("mark-seen", "--session", SID, expect=0 if attention else 2)
            states = c.states()
            self.assertEqual([states[w] for w in timers], ["waiting"] * watched)
            self.assertTrue(all(states[w] == "done" for w in mine))

    @fixes("8c0fd4b")
    @property_settings
    @given(by=st.sampled_from(["user", "agent"]), elapsed=st.integers(min_value=1, max_value=80))
    def test_only_a_new_agent_wait_supersedes_a_delivered_prompt(self, by, elapsed):
        with example() as c:
            c.live()
            wait, _ = c.queued_prompt()
            c.advance(seconds=elapsed)
            c.add("--kind", "time", "--in", "1h", "--by", by)
            c.finish_turn()
            self.assertEqual(c.states()[wait], "done" if by == "agent" else "review")

    @fixes("b3cacea")
    @property_settings
    @given(delay=st.integers(min_value=1, max_value=240), snoozes=st.lists(st.integers(min_value=1, max_value=1000), min_size=1, max_size=3))
    def test_snoozing_a_ran_prompt_never_runs_it_again(self, delay, snoozes):
        with example() as c:
            c.live()
            wait = c.add("--kind", "command", "--argv", json.dumps([sys.executable, "-c", "pass"]), "--prompt", "go")["id"]
            c.tick()
            c.deliver()
            c.finish_turn()
            for seconds in snoozes:
                c.run_cli("snooze", "--session", SID, "--wait", wait, "--for", f"{seconds}s")
                c.advance(seconds=seconds + delay)
                c.tick()
                self.assertEqual(c.wait_of(wait)["state"], "review")
                self.assertEqual(c.claim(), [])

    @fixes("7a5b87c", "2a0527a")
    @property_settings
    @given(count=st.integers(min_value=1, max_value=6), acting=st.booleans())
    def test_every_independent_thread_survives_a_sibling_outcome(self, count, acting):
        with example() as c:
            c.live()
            c.due_prompt() if acting else c.add("--kind", "time", "--in", "1s", "--label", "arrived")
            labels = [f"future-{i}" for i in range(count)]
            for label in labels:
                c.add("--kind", "time", "--in", "1h", "--label", label)
            c.advance(seconds=2)
            c.tick()
            row = c.session()
            self.assertEqual(len(row["threads"]), count + 1)
            for label in labels:
                self.assertTrue(any(label in text for text in row["still_waiting"]))
            if acting:
                run = next(w for w in row["waits"] if w["state"] == "acting")
                self.assertIsNone(run["outcome"])
                self.assertEqual(run["progress"], "agent on it")
                self.assertEqual(run["mark"], "🔧 ")

    @fixes("e6efa3f")
    @property_settings
    @given(old=words, new=words, delay=st.integers(min_value=1, max_value=300))
    def test_chained_free_text_replaces_only_when_the_chain_reaches_it(self, old, new, delay):
        with example() as c:
            first = c.add("--kind", "something", "--what", "old-" + old)["id"]
            timer = c.add("--kind", "time", "--in", f"{delay}s")["id"]
            successor = c.add("--kind", "something", "--what", "new-" + new, "--after", timer)["id"]
            self.assertEqual(c.states()[first], "waiting")
            self.assertEqual(c.states()[successor], "pending")
            c.advance(seconds=delay + 1)
            c.tick()
            self.assertEqual(c.states()[first], "done")
            self.assertEqual(c.states()[successor], "waiting")

    @fixes("7f0071c")
    @property_settings
    @given(number=st.integers(min_value=1, max_value=100000), until=st.sampled_from(["merged", "ready", "review_on_head", "released"]))
    def test_legacy_pr_outcomes_still_identify_the_pr(self, number, until):
        with example() as c:
            c.add("--kind", "pr", "--repo", "o/r", "--number", str(number), "--until", until)
            state = c.state()
            state["sessions"][SID]["waits"][0].update(state="fired", fired_text=None, fired_at=None)
            save(c, state)
            row = c.session()
            self.assertIn(f"PR#{number}", row["headline"])

    @fixes("77d8b8d", "1f5f265")
    @property_settings
    @explicit_example(name="home", holds=True)
    @explicit_example(name="omp", holds=False)
    @explicit_example(name="state", holds=True)
    @given(name=words, holds=st.booleans())
    def test_verification_runs_on_tick_in_its_saved_directory_not_on_turn_finished(self, name, holds):
        with example() as c:
            c.live()
            directory = c.root / "generated" / name
            directory.mkdir(parents=True)
            marker = directory / "verified"
            verify = {"type": "command", "argv": [sys.executable, "-c",
                "from pathlib import Path; Path('verified').write_text('ran'); raise SystemExit(" + str(0 if holds else 1) + ")"]}
            wait, _ = c.queued_prompt("--verify", json.dumps(verify), "--cwd", str(directory))
            c.finish_turn()
            self.assertFalse(marker.exists())
            self.assertEqual(c.wait_of(wait)["state"], "acting")
            c.tick()
            self.assertEqual(marker.read_text(), "ran")
            self.assertEqual(c.states()[wait], "done" if holds else "needs_attention")
            self.assertFalse((c.root / "verified").exists())


    @fixes("528976a")
    @property_settings
    @given(short=st.integers(min_value=1, max_value=3500), overtime=st.integers(min_value=1, max_value=300))
    def test_outages_are_reported_once_after_an_hour_and_success_clears_them(self, short, overtime):
        with example() as c:
            down = [True]
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(
                memo, error="broken pipe" if down[0] else None, transient=down[0], next_poll_s=1))
            wait = c.add("--kind", "pr", "--repo", "o/r", "--number", "7")["id"]
            c.tick()
            c.advance(seconds=short)
            c.tick()
            self.assertIsNone(c.wait_of(wait)["progress"])
            c.advance(seconds=3600 + overtime - short)
            c.tick()
            self.assertIn("GitHub unreachable since", c.wait_of(wait)["progress"])
            c.advance(seconds=2)
            c.tick()
            reports = [line for line in c.history() if "unreachable since" in line]
            self.assertEqual(len(reports), 1)
            self.assertEqual(c.waits()[wait]["errors"], 0)
            down[0] = False
            c.advance(seconds=2)
            c.tick()
            self.assertIsNone(c.wait_of(wait)["progress"])

    @fixes("528976a")
    @property_settings
    @given(message=words, network=st.booleans())
    def test_only_github_errors_are_transient_verification_outages(self, message, network):
        with example() as c:
            error = fixtures.FakeGhError(message, True) if network else KeyError(message)
            def failing(*args):
                raise error
            c.github(verify_fix=failing)
            result = waiting._run_verify({"verify": {"type": "pr_fix", "repo": "o/r", "number": 7}, "snapshot": {}})
            self.assertEqual(result["transient"], network)
            self.assertFalse(result["ok"])
            self.assertTrue(result["error"])

    @fixes("0539266")
    @property_settings
    @given(number=st.integers(min_value=1, max_value=10000), suffix=words)
    def test_merge_settles_obsolete_review_steps_and_fires_the_merge_step(self, number, suffix):
        with example() as c:
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(memo, merged=True))
            chain = c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", str(number), "--no-fix")["waits"]
            c.tick()
            states = c.states()
            self.assertEqual([states[w["id"]] for w in chain], ["done", "done", "fired"])
            self.assertIn(f"PR#{number} merged", c.session()["headline"])
            command = c.add("--kind", "command", "--argv", json.dumps(["tool", "--case", suffix]))
            self.assertIn("tool --case " + suffix, command["label"])

    @fixes("0c353dc")
    @property_settings
    @given(heads=st.lists(st.text(alphabet="abcdef0123456789", min_size=8, max_size=8), min_size=2, max_size=4, unique=True))
    def test_seen_babysit_rounds_fire_again_only_for_new_heads(self, heads):
        with example() as c:
            head = [heads[0]]
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(
                memo, fired=cond["until"] == "review_on_head", fire_text="review landed", head=head[0]))
            chain = c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", "7", "--no-fix")["waits"]
            review = chain[0]["id"]
            for value in heads:
                head[0] = value
                c.advance(seconds=240)
                c.tick()
                self.assertEqual(c.wait_of(review)["state"], "fired")
                c.run_cli("mark-seen", "--session", SID, "--wait", review)
                c.advance(seconds=240)
                c.tick()
                self.assertEqual(c.wait_of(review)["state"], "waiting")

    @fixes("422853b", "77d8b8d")
    @property_settings
    @given(name=words, aliases=st.integers(min_value=1, max_value=3))
    def test_saved_command_directory_keeps_identity_through_symlink_aliases(self, name, aliases):
        if os.name == "nt":
            self.skipTest("requires unprivileged symlinks")
        with example() as c:
            real = c.root / ("project-" + name)
            real.mkdir()
            (real / "status").write_text("pending")
            alias = real
            for i in range(aliases):
                link = c.root / f"alias-{i}"
                link.symlink_to(alias, target_is_directory=True)
                alias = link
            (c.root / "status").write_text("ready")
            argv = [sys.executable, "-c", "from pathlib import Path; import os; Path('checked').write_text(os.getcwd()); raise SystemExit(Path('status').read_text() != 'ready')"]
            wait = c.add("--kind", "command", "--cwd", str(alias), "--argv", json.dumps(argv), "--interval", "1s")["id"]
            c.tick()
            self.assertEqual(c.wait_of(wait)["state"], "waiting")
            self.assertEqual(Path((real / "checked").read_text()).resolve(), real.resolve())
            self.assertFalse((c.root / "checked").exists())
            (real / "status").write_text("ready")
            c.advance(seconds=2)
            c.tick()
            self.assertEqual(c.wait_of(wait)["state"], "fired")


class GithubProperties(unittest.TestCase):
    @fixes("02e1b45")
    @property_settings
    @given(repo=words, signal=st.sampled_from(["server misbehaving", "no route to host", "broken pipe", "deadline exceeded"]), prefix=words)
    def test_failure_kind_depends_on_error_not_repository_names(self, repo, signal, prefix):
        self.assertTrue(github.is_transient(f"{prefix}: {signal}"))
        for name in ("timeout", "temporary", "connection-refused"):
            self.assertFalse(github.is_transient(f"Not Found (HTTP 404) https://github.com/{repo}/{name}"))
            self.assertFalse(github.is_transient(f"Not Found (HTTP 404) '{repo}/{name}'"))

    @fixes("650453d")
    @property_settings
    @given(prior=st.integers(min_value=501, max_value=700), count=st.integers(min_value=1, max_value=45))
    def test_complete_poll_bounds_seen_events_without_reannouncing_visible_comments(self, prior, count):
        comments = [ghfixtures.comment(f"new{i}", "reviewer", body=f"message {i}") for i in range(count)]
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(comments=comments))
        memo = {"baselined": True, "seen": [f"c:old{i}" for i in range(prior)]}
        result = poll(fake, memo, until="review_on_head")
        self.assertLessEqual(len(result["memo"]["seen"]), 500)
        self.assertEqual(sum(e["key"].startswith("c:new") for e in result["events"]), count)
        again = poll(fake, result["memo"], now=1200, until="review_on_head")
        self.assertFalse(any(e["key"].startswith("c:new") for e in again["events"]))
        fake.pr = ghfixtures.ok(code=1, stderr="broken pipe")
        failed = poll(fake, {"baselined": True, "seen": [str(i) for i in range(prior)]})
        self.assertEqual(len(failed["memo"]["seen"]), prior)

    @fixes("eae461a")
    @property_settings
    @given(start=st.integers(min_value=1000, max_value=1000000), age=st.integers(min_value=0, max_value=2000), name=words)
    def test_settling_starts_when_head_is_first_seen_and_resets_on_push(self, start, age, name):
        fake = ghfixtures.FakeGh()
        first = poll(fake, now=start)
        self.assertFalse(first["fired"])
        second = poll(fake, first["memo"], now=start + age)
        self.assertEqual(second["fired"], age >= 900)
        fake.pr = ghfixtures.pr_answer(head=ghfixtures.NEW_HEAD)
        pushed = poll(fake, second["memo"], now=start + age + 1)
        self.assertFalse(pushed["fired"])
        fake.pr = ghfixtures.pr_answer(head=ghfixtures.NEW_HEAD, checks=[ghfixtures.check(name, "FAILURE")])
        blocked = poll(fake, now=start)
        self.assertTrue(any(e["on_me"] and name in e["text"] for e in blocked["events"]))

    @fixes("50d1a33", "e01bd42")
    @property_settings
    @given(bot=st.sampled_from(["roboomp", "greptile-apps", "coderabbitai"]), age=st.integers(min_value=900, max_value=7000))
    def test_a_once_bot_never_substitutes_for_an_every_push_reviewer(self, bot, age):
        reviews = [ghfixtures.bot_review(ghfixtures.OLD_HEAD, bot, "old"),
                   ghfixtures.bot_review(login="copilot-pull-request-reviewer", rid="once")]
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(reviews=reviews))
        first = poll(fake)
        result = poll(fake, first["memo"], now=1000 + age)
        self.assertFalse(result["fired"])
        if age > 3600:
            self.assertTrue(any(e["on_me"] and "hasn't reviewed" in e["text"] for e in result["events"]))
        fake.pr = ghfixtures.pr_answer(reviews=[*reviews, ghfixtures.bot_review(login=bot, rid="new")])
        self.assertTrue(poll(fake, result["memo"], now=1001 + age)["fired"])

    @fixes("e01bd42", "eae461a")
    @property_settings
    @given(name=words, status=st.sampled_from(["queued", "in_progress", "completed"]), conclusion=st.sampled_from(["failure", "cancelled", "action_required", "success"]))
    def test_workflow_runs_gate_readiness_and_only_latest_run_counts(self, name, status, conclusion):
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(reviews=[ghfixtures.bot_review()]),
            runs=[(name, status, conclusion, "1/pull_request"), (name, "completed", "failure", "1/pull_request")])
        result = poll(fake)
        ready = status == "completed" and conclusion == "success"
        self.assertEqual(result["fired"], ready)
        if status == "completed" and conclusion in ("failure", "cancelled"):
            self.assertTrue(any(e["on_me"] for e in result["events"]))
        fake.runs = [(name, "completed", "success", "1/pull_request"), *fake.runs]
        self.assertTrue(poll(fake, result["memo"], now=1200)["fired"])

    @fixes("eae461a")
    @property_settings
    @given(count=st.integers(min_value=1, max_value=8), name=words)
    def test_later_pages_of_checks_and_thread_comments_are_observed(self, count, name):
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(reviews=[ghfixtures.bot_review()], more_checks="p2"))
        fake.more_checks = {"p2": [ghfixtures.check(f"{name}{i}", "FAILURE") for i in range(count)]}
        result = poll(fake)
        self.assertFalse(result["fired"])
        self.assertEqual(sum(e["key"].startswith("fail:") for e in result["events"]), count)
        node = ghfixtures.thread(resolved=True)
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(threads=[node]))
        fake.more_comments = {"p2": []}
        base = poll(fake, until="review_on_head")
        node["comments"]["pageInfo"] = {"hasNextPage": True, "endCursor": "p2"}
        fake.more_comments = {"p2": [ghfixtures.comment(f"reply{i}", "reviewer", f"reply {i}") for i in range(count)]}
        result = poll(fake, base["memo"], now=1200, until="review_on_head")
        self.assertFalse(result["fired"])
        self.assertEqual(sum(e["key"].startswith("c:reply") for e in result["events"]), count)


    @fixes("9bbd09f")
    @property_settings
    @given(age=st.integers(min_value=900, max_value=100000), head=st.text(alphabet="abcdef0123456789", min_size=40, max_size=40))
    def test_review_on_head_never_substitutes_elapsed_settling_for_a_review(self, age, head):
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(head=head))
        first = poll(fake, until="review_on_head")
        self.assertFalse(poll(fake, first["memo"], now=1000 + age, until="review_on_head")["fired"])
        fake.pr = ghfixtures.pr_answer(head=head, reviews=[ghfixtures.bot_review(head)])
        self.assertTrue(poll(fake, first["memo"], now=1001 + age, until="review_on_head")["fired"])


class CheckProofProperties(unittest.TestCase):
    @fixes("af7c334")
    @property_settings
    @given(before=st.lists(words, min_size=1, max_size=8), after=st.lists(words, max_size=8), token=words, code=st.integers(min_value=1, max_value=125))
    def test_regex_anchors_each_line_and_loud_failures_are_errors(self, before, after, token, code):
        predicate = "stdout_regex:^id\\t" + re.escape(token) + "$"
        output = "\n".join([*before, "id\t" + token, *after])
        self.assertEqual(waiting._predicate(predicate, 0, output), (True, ""))
        self.assertEqual(waiting._predicate(predicate, code, "\n".join(before)), (False, ""))
        held, error = waiting._predicate(predicate, code, output, "authentication failed")
        self.assertFalse(held)
        self.assertTrue(error)

    @fixes("f2c4cb5")
    @property_settings
    @given(program=st.sampled_from(["perl", "ruby", "lua"]), fragments=st.lists(words, min_size=2, max_size=8), data=words)
    def test_every_inline_fragment_is_code_but_script_operands_are_data(self, program, fragments, data):
        argv = [program, *[arg for fragment in fragments for arg in ("-e", fragment)], data]
        for index in range(2, len(argv) - 1, 2):
            control = list(argv)
            control[index] += "changed"
            self.assertIsNotNone(waiting._control_problem(argv, control))
        self.assertIsNone(waiting._control_problem(argv, [*argv[:-1], data + "changed"]))

    @fixes("b237609", "01ed8d0")
    @property_settings
    @given(script=words, data=words, timeout=st.integers(min_value=1, max_value=60), flags=st.lists(st.sampled_from(["env", "timeout", "nice"]), max_size=4))
    def test_nested_wrapper_and_interpreter_grammar_separates_code_from_cases(self, script, data, timeout, flags):
        argv = []
        for wrapper in flags:
            argv += {"env": ["env", "CHECK_MODE=1"], "timeout": ["timeout", str(timeout)], "nice": ["nice", "-n", "1"]}[wrapper]
        argv += ["python3", "-W", "ignore", script, data]
        script_index = len(argv) - 2
        for index in (0, script_index):
            control = list(argv)
            control[index] += "changed"
            self.assertIsNotNone(waiting._control_problem(argv, control))
        self.assertIsNone(waiting._control_problem(argv, [*argv[:-1], data + "changed"]))
        ambiguous = ["python3", "--unrecognized-option", "operand", script, data]
        self.assertIsNotNone(waiting._control_problem(ambiguous, [*ambiguous[:-1], data + "changed"]))

    @fixes("b237609")
    @property_settings
    @given(code=words, data=words, option=words)
    def test_program_specific_code_options_do_not_turn_data_into_code(self, code, data, option):
        for argv, at in ((["gh", "pr", "view", data, "-q", code], 5),
                         (["jq", "-e", "-r", code, data], 3),
                         (["bash", "-lc", code, "bash", data], 2),
                         (["ssh", "host", code], 2)):
            changed = list(argv)
            changed[at] += "changed"
            self.assertIsNotNone(waiting._control_problem(argv, changed))
        self.assertIsNone(waiting._control_problem(["test", "-e", data], ["test", "-e", data + "changed"]))
        self.assertIsNone(waiting._control_problem(["tool", f"--{option}={data}"], ["tool", f"--{option}={data}changed"]))
        self.assertIsNotNone(waiting._control_problem(["tool", "--" + option], ["tool", data]))
        self.assertIsNone(waiting._control_problem(["curl", "https://example.test/" + data + ".js"], ["curl", "https://example.test/new.js"]))

    @fixes("e232a98")
    @property_settings
    @given(name=words, depth=st.integers(min_value=1, max_value=4))
    def test_own_scripts_are_still_scripts_through_a_symlinked_home(self, name, depth):
        if os.name == "nt":
            self.skipTest("POSIX shebang scripts")
        with example() as c:
            real = c.root / "real-home"
            bindir = real.joinpath(*(["nested"] * depth), "bin")
            bindir.mkdir(parents=True)
            script = bindir / ("check-" + name)
            script.write_text("#!/bin/sh\nexit 1\n")
            script.chmod(0o755)
            link = c.root / "home-link"
            link.symlink_to(real, target_is_directory=True)
            with mock.patch.dict(os.environ, {"HOME": str(link), "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", "")}):
                self.assertTrue(waiting._is_script(["check-" + name, "case"], str(c.root)))
                self.assertFalse(waiting._is_script(["git", "status"], str(c.root)))

    @fixes("dce71dd")
    @property_settings
    @given(output=words, alternate=words)
    def test_proof_cases_cannot_replace_the_check_argv_or_its_interpreter(self, output, alternate):
        with example() as c:
            cases = [{"expect": "hit", "argv": [sys.executable, "-c", f"print({alternate!r})"]}]
            with self.assertRaises(waiting.BadInput):
                waiting._parse_check_tests(json.dumps(cases), "exit0")
            program = Path(sys.executable).name
            condition = {"argv": [program, "-c", f"print({output!r})"], "cwd": str(c.root), "predicate": "exit0"}
            fake_cases = [
                {"expect": "hit", "stubs": {program: {"stdout": alternate}}},
                {"expect": "miss", "stubs": {program: {"exit": 1}}},
                {"expect": "error", "stubs": {program: {"exit": 2, "stderr": alternate}}},
            ]
            with self.assertRaisesRegex(waiting.BadInput, "can't replace"):
                waiting._prove_check(condition, "agent", None, None, fake_cases, condition["argv"])
            result, _ = waiting._run_case(condition, {"expect": "hit", "env": {"IGNORED": alternate}}, 5)
            self.assertEqual(result, "hit")


class WaitingBoundaryProperties(unittest.TestCase):
    @fixes("e01bd42", "b3cacea")
    @property_settings
    @given(until=st.sampled_from(["ready", "review_on_head"]), changed=st.booleans(),
           merge_state=st.sampled_from(["CLEAN", "DIRTY", "BEHIND"]))
    def test_rechecking_a_fired_pr_revokes_only_invalid_facts_and_rearms_relative_chain_times(self, until, changed, merge_state):
        with example() as c:
            answer = {"head": "oldhead", "merge_state": "CLEAN", "fired": True, "fire_text": "reviewed"}
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(memo, **answer))
            first = c.add("--kind", "pr", "--repo", "o/r", "--number", "7", "--until", until)["id"]
            following = c.add("--kind", "time", "--in", "5m", "--deadline-in", "10m", "--after", first)["id"]
            c.tick()
            self.assertEqual(c.wait_of(first)["state"], "fired")
            answer.update(head="newhead" if changed else "oldhead", merge_state=merge_state)
            c.advance(seconds=240)
            c.tick()
            revoked = changed or until == "ready" and merge_state in ("DIRTY", "BEHIND")
            self.assertEqual(c.wait_of(first)["state"], "waiting" if revoked else "fired")
            tail = c.waits()[following]
            self.assertEqual(tail["state"], "pending" if revoked else "waiting")
            if revoked:
                self.assertIsNone(tail["condition"]["at"])
                self.assertIsNone(tail["deadline"])

    @fixes("b3cacea")
    @property_settings
    @given(pane=st.integers(min_value=1, max_value=10000), status=st.integers(min_value=1, max_value=125),
           seconds=st.integers(min_value=1, max_value=1000))
    def test_snoozed_finished_jobs_do_not_watch_reused_panes(self, pane, status, seconds):
        with example() as c:
            wait = c.add("--kind", "job", "--pane", str(pane))["id"]
            c.run_cli("event", "--type", "job_finished", "--pane", str(pane), "--status", str(status))
            reason = c.wait_of(wait)["reason"]
            c.run_cli("snooze", "--session", SID, "--wait", wait, "--for", f"{seconds}s")
            c.run_cli("event", "--type", "pane_closed", "--pane", str(pane))
            self.assertEqual(c.wait_of(wait)["state"], "snoozed")
            c.advance(seconds=seconds + 1)
            c.tick()
            self.assertEqual(c.wait_of(wait)["state"], "needs_attention")
            self.assertEqual(c.wait_of(wait)["reason"], reason)
            self.assertEqual(c.claim(), [])

    @fixes("b3cacea")
    @property_settings
    @given(wrappers=st.lists(st.one_of(st.none(), words), min_size=1, max_size=8), leaf=st.booleans())
    def test_json_predicates_distinguish_booleans_from_numbers_at_every_depth(self, wrappers, leaf):
        expected, actual = leaf, int(leaf)
        for key in wrappers:
            if key is None:
                expected, actual = [expected], [actual]
            else:
                expected, actual = {key: expected}, {key: actual}
        predicate = "json_eq:result=" + json.dumps(expected)
        self.assertEqual(waiting._predicate(predicate, 0, json.dumps({"result": actual})), (False, ""))
        self.assertEqual(waiting._predicate(predicate, 0, json.dumps({"result": expected})), (True, ""))

    @fixes("b3cacea", "2a0527a")
    @property_settings
    @given(count=st.integers(min_value=1, max_value=4), number=st.integers(min_value=1, max_value=1000))
    def test_replacing_a_babysit_preserves_independent_waits_and_attached_followups(self, count, number):
        with example() as c:
            c.github()
            lone = c.add("--kind", "pr", "--repo", "o/r", "--number", str(number), "--until", "released")["id"]
            chain = c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", str(number), "--no-fix")["waits"]
            tail = chain[-1]["id"]
            appended = []
            for _ in range(count):
                tail = c.add("--kind", "later", "--after", tail)["id"]
                appended.append(tail)
            replacement = c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", str(number), "--no-fix")["waits"]
            waits = c.waits()
            self.assertEqual(waits[lone]["state"], "waiting")
            self.assertTrue(all(waits[w["id"]]["state"] == "done" for w in chain))
            self.assertTrue(all(waits[w]["state"] == "pending" for w in appended))
            self.assertEqual(waits[replacement[-1]["id"]]["next"], appended[0])

    @fixes("0c353dc")
    @property_settings
    @given(extra=st.integers(min_value=0, max_value=4), sessions=st.integers(min_value=1, max_value=3))
    def test_closed_pr_settles_all_sessions_once_without_cancelling_activity(self, extra, sessions):
        with example() as c:
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(memo, events=[
                {"key": "closed:head", "text": "PR#7 closed without merging", "on_me": True}]))
            all_ids = []
            for i in range(sessions):
                sid = f"session-{i}"
                chain = c.run_cli("babysit-pr", "--session", sid, "--repo", "o/r", "--number", "7", "--no-fix")["waits"]
                for _ in range(extra):
                    c.add("--kind", "pr", "--repo", "o/r", "--number", "7", "--until", "merged", session=sid)
                activity = c.add("--kind", "pr", "--repo", "o/r", "--number", "7", "--until", "activity", session=sid)["id"]
                all_ids.append((sid, chain[-1]["id"], activity))
            c.tick()
            for sid, merged, activity in all_ids:
                waits = c.waits(sid)
                self.assertEqual(waits[merged]["state"], "needs_attention")
                self.assertNotEqual(waits[activity]["state"], "done")
                self.assertEqual(sum(w["state"] == "needs_attention" for w in waits.values()), 1)
                c.run_cli("mark-seen", "--session", sid, "--wait", merged)
                self.assertEqual(c.waits(sid)[merged]["state"], "done")

    @fixes("650453d")
    @property_settings
    @given(count=st.integers(min_value=501, max_value=550))
    def test_more_than_the_cap_of_visible_events_are_kept_across_rest_fallback(self, count):
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(threads=[ghfixtures.thread("large", comments=count, author="reviewer")]))
        first = poll(fake, until="activity")
        self.assertGreaterEqual(len(first["memo"]["seen"]), count)
        fake.remaining = 100
        fake.rest_pr = ghfixtures.rest_pr()
        rest = poll(fake, first["memo"], now=1000 + github.RATE_CHECK_S + 1, until="activity")
        self.assertGreaterEqual(len(rest["memo"]["seen"]), count)
        fake.remaining = 5000
        again = poll(fake, rest["memo"], now=1000 + 2 * github.RATE_CHECK_S + 2, until="activity")
        self.assertFalse(again["fired"])
        self.assertEqual(again["events"], [])

    @fixes("eae461a")
    @property_settings
    @given(name=words, state=st.sampled_from(["DIRTY", "BEHIND"]), head=st.text(alphabet="abcdef0123456789", min_size=40, max_size=40))
    def test_standing_merge_blockers_are_reported_on_first_poll_and_again_for_a_new_head(self, name, state, head):
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(merge_state=state, head=head))
        first = poll(fake)
        self.assertTrue(any(e["on_me"] and e["key"].startswith("merge:") for e in first["events"]))
        self.assertFalse(any(e["key"].startswith("merge:") for e in poll(fake, first["memo"], now=1200)["events"]))
        fake.pr = ghfixtures.pr_answer(merge_state=state, head="new-" + name)
        self.assertTrue(any(e["on_me"] and e["key"].startswith("merge:") for e in poll(fake, first["memo"], now=1300)["events"]))

    @fixes("eae461a")
    @property_settings
    @given(name=words, error=st.sampled_from(["broken pipe", "no route to host", "deadline exceeded"]))
    def test_transient_release_failures_retry_soon_even_on_the_slow_release_path(self, name, error):
        fake = ghfixtures.FakeGh(ghfixtures.pr_answer(state="MERGED", merge_commit=False),
            releases=[ghfixtures.release(name, "2026-11-02T00:00:00Z")],
            compare={name: ghfixtures.ok(code=1, stderr=error)})
        first = poll(fake, until="released")
        self.assertTrue(first["transient"])
        self.assertLessEqual(first["next_poll_s"], 60)
        fake.compare = {name: "ahead"}
        self.assertTrue(poll(fake, first["memo"], now=1100, until="released")["fired"])

    @fixes("dce71dd", "b237609")
    @property_settings
    @given(text=words, status=st.sampled_from(["hit", "miss", "error"]))
    def test_each_proof_case_runs_the_actual_script_with_its_own_environment(self, text, status):
        with example() as c:
            argv = [sys.executable, "-c", "import os,sys; v=os.environ['CASE']; print(v); sys.exit(os.environ.get('ERROR') or (0 if v == sys.argv[1] else 1))", text]
            condition = {"argv": argv, "cwd": str(c.root), "predicate": "stdout_regex:^" + re.escape(text) + "$"}
            env = {"CASE": text if status == "hit" else text + "miss", "ERROR": ""}
            if status == "error":
                env["ERROR"] = "broken-" + text
            result, _ = waiting._run_case(condition, {"expect": status, "env": env}, 5)
            self.assertEqual(result, status)
            program = Path(sys.executable).name
            wrapped = {"argv": ["env", program, "-c", f"print({text!r})"], "cwd": str(c.root), "predicate": "exit0"}
            cases = [
                {"expect": "hit", "stubs": {program: {"stdout": text}}},
                {"expect": "miss", "stubs": {program: {"exit": 1}}},
                {"expect": "error", "stubs": {program: {"exit": 2, "stderr": text}}},
            ]
            with self.assertRaisesRegex(waiting.BadInput, "can't replace"):
                waiting._prove_check(wrapped, "agent", None, None, cases, wrapped["argv"])


class DescribedCheckLifecycleProperties(unittest.TestCase):
    @fixes("6eb6026")
    @property_settings
    @explicit_example(description="queued-long", queued_delay=3600, offered_delay=600, ended=False)
    @explicit_example(description="offered-long", queued_delay=600, offered_delay=3600, ended=False)
    @explicit_example(description="turn-ended", queued_delay=600, offered_delay=3600, ended=True)
    @given(description=words, queued_delay=st.integers(min_value=0, max_value=7200),
           offered_delay=st.integers(min_value=0, max_value=7200), ended=st.booleans())
    def test_instruction_ownership_not_elapsed_time_controls_writing_a_described_check(self, description, queued_delay, offered_delay, ended):
        # The former extension TTL no longer applies: the persisted CLI request
        # lasts until its delivered turn ends, even beyond ten minutes.
        with example() as c, mock.patch.dict(os.environ, {"STERNA_PROP_OUTCOME": ""}):
            c.live()
            wait = c.add("--kind", "command", "--describe", description, "--cwd", str(c.root))["id"]
            argv = [sys.executable, "-c",
                "import os,sys; v=os.environ.get('STERNA_PROP_OUTCOME') or sys.argv[1]; "
                "sys.exit('proof-error' if v == 'error' else int(v != 'hit'))", "hit"]
            proof = [{"expect": outcome, "env": {"STERNA_PROP_OUTCOME": outcome}}
                     for outcome in ("hit", "miss", "error")]
            write = ("write-check", "--session", SID, "--argv", json.dumps(argv),
                     "--control-argv", json.dumps(argv), "--tests", json.dumps(proof))
            c.advance(seconds=queued_delay)
            c.run_cli(*write, expect=2)
            self.assertIsNone(c.wait_of(wait)["condition"]["argv"])
            instruction = c.deliver()
            self.assertTrue(instruction["check"])
            c.advance(seconds=offered_delay)
            if ended:
                c.finish_turn()
                c.run_cli(*write, expect=2)
                self.assertEqual(c.wait_of(wait)["reason"], waiting.REASON_NO_CHECK)
                self.assertIsNone(c.wait_of(wait)["condition"]["argv"])
            else:
                written = c.run_cli(*write)["wait"]
                self.assertEqual(written["id"], wait)
                self.assertEqual(written["condition"]["argv"], argv)
                self.assertEqual(written["state"], "waiting")
                self.assertEqual(c.claim(), [])


if __name__ == "__main__":
    unittest.main()
