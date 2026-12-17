"""Generated waiting lifecycle regressions; every example owns its state directory."""
from __future__ import annotations

import contextlib
import json
import math
import os
import string
import unittest
from datetime import timedelta
from unittest import mock

from props import fixes, given, property_settings, st
from hypothesis import example, settings
import test_sterna_waiting as fixtures
import test_waiting_github as ghfixtures

waiting = fixtures.waiting
github = ghfixtures.github
SID, OTHER, T0 = fixtures.SID, fixtures.OTHER, fixtures.T0
words = st.text(alphabet=string.ascii_letters + string.digits, min_size=1, max_size=24)


@contextlib.contextmanager
def fresh(kind=fixtures.Case):
    case = kind()
    case.setUp()
    try:
        yield case
    finally:
        case.doCleanups()


def save(case, state):
    (case.state_dir / "waiting.json").write_text(json.dumps(state), encoding="utf-8")


def poll(gh, memo, until="activity", now=1000, **kwargs):
    return github.poll({"repo": ghfixtures.REPO, "number": 7, "until": until}, memo,
                       run=gh, now=now, **kwargs)


class WaitingLifecycleProperties(unittest.TestCase):
    @fixes("20beefa")
    @settings(property_settings, max_examples=12)
    @example(short=".Values.x", long="quote", installed=False, parts=True)
    @example(short="Checks pass.", long="Checks pass on all runners.", installed=True, parts=False)
    @given(short=words, long=words, installed=st.booleans(), parts=st.booleans())
    def test_finished_wait_reply_preserves_templates_without_stretch_plugin(self, short, long, installed, parts):
        import sterna_companions
        with fresh(fixtures.SessionPrCase) as c:
            with mock.patch.object(sterna_companions, "DATA_DIR", c.root / "data"), \
                    mock.patch.dict(os.environ, {"PI_CONFIG_DIR": ".omp"}):
                if installed:
                    (c.root / "home" / ".omp" / "plugins" / "node_modules" / "omp-stretch").mkdir(parents=True)
                waiting.stretch_text._omp_stretch_installed.cache_clear()
                try:
                    c.live()
                    wid, _ = c.queued_prompt()
                    text = "Finished. {{" + short + "|" + long + "}}"
                    content = [{"type": "text", "text": text}] if parts else text
                    reply = {"type": "message", "message": {"role": "assistant", "content": content}}
                    c.write(fixtures.stamped(reply, c.clock + timedelta(seconds=1)))
                    c.finish_turn()
                    expected = "Finished. " + short if installed else text
                    self.assertEqual(c.wait_of(wid)["state"], "review")
                    entry, = c.session()["on_you"]
                    self.assertEqual((entry["id"], entry["report"]), (wid, expected))
                    cached = c.run_cli("card", "--session", SID, "--cached")["card"]["on_you"]
                    self.assertEqual([(item["id"], item["report"]) for item in cached], [(wid, expected)])
                finally:
                    waiting.stretch_text._omp_stretch_installed.cache_clear()

    @fixes("8968d65")
    @property_settings
    @given(label=words)
    def test_on_you_does_not_repeat_the_label(self, label):
        with fresh() as c:
            wait = c.add("--kind", "time", "--in", "1s", "--label", label)["id"]
            c.advance(seconds=2)
            c.tick()
            state = c.state()
            stored = state["sessions"][SID]["waits"][0]
            stored["fired_text"] = label
            save(c, state)
            self.assertEqual(c.session()["on_you"][0]["text"], "")
            stored["fired_text"] = "result " + label
            save(c, state)
            self.assertEqual(c.session()["on_you"][0]["text"], "result " + label)
            self.assertEqual(c.session()["on_you"][0]["id"], wait)
            for reason, expected in ((None, ""), (label, ""), ("why " + label, "why " + label)):
                stored.update(state="needs_attention", reason=reason)
                save(c, state)
                self.assertEqual(c.session()["on_you"][0]["text"], expected)

    @fixes("041a89d", "c856be6")
    @settings(property_settings, max_examples=12)
    @example(hours=[200, 1, 100], reply="done")
    @given(hours=st.lists(st.integers(1, 200), min_size=2, max_size=6, unique=True), reply=words)
    def test_due_order_preserves_chains_and_review_reports(self, hours, reply):
        with fresh(fixtures.SessionPrCase) as c:
            heads = []
            children = {}
            for hour in hours:
                head = c.add("--kind", "time", "--at", (T0 + timedelta(hours=hour)).isoformat())["id"]
                child = c.add("--kind", "later", "--after", head)["id"]
                heads.append((hour, head))
                children[head] = child
            c.live()
            reviewed, _ = c.queued_prompt()
            c.write(fixtures.stamped(fixtures.said(reply), c.clock + timedelta(seconds=1)))
            c.advance(seconds=2)
            c.finish_turn()
            row = c.session()
            expected = [reviewed] + [wid for _, head in sorted(heads) for wid in (head, children[head])]
            self.assertEqual([w["id"] for w in row["waits"]], expected)
            self.assertEqual({e["id"]: e["report"] for e in row["on_you"]}, {reviewed: reply})

    @fixes("2e79486")
    @property_settings
    @given(offset=st.integers(1, 120), count=st.integers(1, 4))
    def test_heartbeat_replacements_flush_waits_before_replacing(self, offset, count):
        with fresh() as c:
            c.live()
            ids = [c.add("--kind", "later")["id"] for _ in range(count)]
            c.advance(seconds=offset)
            events = []
            real_fsync, real_replace = os.fsync, os.replace
            real_fsync_dir = fixtures.state_paths.fsync_dir
            def fsync(fd):
                events.append("sync")
                return real_fsync(fd)
            def fsync_dir(path):
                events.append("sync_dir")
                return real_fsync_dir(path)
            def replace(src, dst, *args, **kwargs):
                if str(dst).endswith("waiting.json"):
                    events.append("replace")
                return real_replace(src, dst, *args, **kwargs)
            with mock.patch.object(os, "fsync", fsync), mock.patch.object(os, "replace", replace), \
                    mock.patch.object(fixtures.state_paths, "fsync_dir", fsync_dir):
                c.heartbeat()
            self.assertIn("replace", events)
            self.assertIn("sync", events[:events.index("replace")])
            self.assertIn("sync_dir", events[events.index("replace") + 1:])
            self.assertEqual([w["id"] for w in c.state()["sessions"][SID]["waits"]], ids)

    @fixes("ba8d526")
    @property_settings
    @given(panes=st.lists(st.integers(1, 200), min_size=2, max_size=5, unique=True))
    def test_skipped_daemon_still_receives_only_its_pane_actions(self, panes):
        with fresh() as c:
            c.tick("--daemon", "a")
            for index, pane in enumerate(panes):
                c.creator = "b" if index % 2 == 0 else "a"
                c.run_cli("add", "--pane", str(pane), "--kind", "later", "--park")
            c.creator = None
            answer = c.tick("--daemon", "b")
            self.assertEqual(answer["skipped"], waiting.TICK_SKIPPED)
            self.assertEqual([a["pane"] for a in answer["actions"]], panes[::2])
            for action in answer["actions"]:
                c.run_cli("ack", "--action", action["id"], "--result", "done")
            self.assertEqual(c.tick("--daemon", "b")["actions"], [])
            self.assertEqual([a["pane"] for a in c.tick("--daemon", "a")["actions"]], panes[1::2])

    @fixes("8197252")
    @property_settings
    @given(delay=st.integers(181, 1200), delivered=st.booleans())
    def test_first_post_reboot_command_resends_exactly_once(self, delay, delivered):
        with fresh() as c:
            c.live()
            c.system_boot = "old"
            wid = c.due_prompt()
            prompt = c.claim()[0]
            if delivered:
                c.run_cli("ack", "--action", prompt["action"], "--result", "delivered")
            c.system_boot = "new"
            c.advance(seconds=delay)
            if delivered:
                c.heartbeat(SID, "--idle")
            else:
                prompt = c.claim()[0]
                self.assertEqual(prompt["text"], waiting.REBOOT_NOTE + "\n\ngo")
                c.run_cli("ack", "--action", prompt["action"], "--result", "delivered")
            c.tick()
            queue = c.state()["sessions"][SID]["prompt_queue"]
            self.assertEqual([e["text"] for e in queue], [waiting.REBOOT_NOTE + "\n\ngo"])
            self.assertEqual(c.wait_of(wid)["state"], "acting")
            self.assertEqual(c.state()["boot_id"], "new")
            self.assertEqual(sum(t.startswith("Sending again after a reboot") for t in c.history()), 1)

    @fixes("6a9227d", "a81a4f0")
    @settings(property_settings, max_examples=12)
    @example(comment="before reviewed push", sessions=2)
    @example(comment="review and comment", sessions=5)
    @given(comment=words, sessions=st.integers(2, 5))
    def test_review_always_answers_comments_and_rebase_has_one_owner(self, comment, sessions):
        with fresh() as c:
            c.live()
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(
                memo, fired=True, head="abc123", events=[{"key": "c:1", "text": comment, "talk": True}]))
            c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", "7")
            c.tick()
            queue = c.state()["sessions"][SID]["prompt_queue"]
            self.assertEqual([e["text"] for e in queue], ["answer o/r#7:\n- " + comment + "\n", "fix o/r#7 at abc123"])
        with fresh() as c:
            event = {"key": "merge:DIRTY:abc123:b1", "text": comment, "on_me": True}
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(
                memo, events=[event], head="abc123", merge_state="DIRTY", base="main"))
            for index in range(sessions):
                c.run_cli("babysit-pr", "--session", "session" + str(index), "--repo", "o/r", "--number", "7")
            c.tick()
            self.assertEqual(sum(bool(e.get("rebase")) for r in c.state()["sessions"].values() for e in r["prompt_queue"]), 1)

    @fixes("930c92e")
    @settings(property_settings, max_examples=8)
    @example(count=1, delay=1)
    @example(count=6, delay=60)
    @example(count=7, delay=1)
    @example(count=25, delay=60)
    @given(count=st.integers(1, 25), delay=st.integers(1, 60))
    def test_claim_capacity_and_unchanged_view_and_recheck_caches(self, count, delay):
        with fresh() as c:
            c.live()
            path = c.state_dir / "waiting_view.json"
            before = path.read_bytes(), path.stat().st_mtime_ns
            c.advance(seconds=delay)
            self.assertEqual(c.claim("--pane", "99"), [])
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
            c.github()
            for number in range(1, count + 1):
                c.add("--kind", "pr", "--repo", "o/r", "--number", str(number))
            state = c.state()
            jobs = waiting._claim_checks(state, c.clock)
            # A worst-case PR poll performs six sequential 30-second gh calls.
            self.assertLessEqual(math.ceil(len(jobs) / waiting.CHECK_WORKERS) * 180, waiting.CHECK_CLAIM_S)
            self.assertGreater(len(jobs), 0)
            record = state["sessions"][SID]
            wait = record["waits"][0]
            wait.update(state="fired", fired_head="a" * 40, memo={"seen": ["old"]})
            memo = {"seen": ["new"], "rate": {"at": delay}, "required": {"names": [str(count)]}, "viewer": "me"}
            waiting._apply_recheck(state, record, wait, fixtures.poll_result(memo, head="a" * 40), c.clock)
            self.assertEqual(wait["memo"], {**memo, "seen": ["old"]})

    @fixes("6a46a2c")
    @property_settings
    @given(merged=st.booleans(), count=st.integers(1, 4))
    def test_terminal_pr_activity_fires_only_reached_steps(self, merged, count):
        with fresh() as c:
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(
                memo, merged=merged, events=[] if merged else [{"key": "closed:1", "text": "PR#7 closed without merging"}]))
            active, pending = [], []
            for _ in range(count):
                active.append(c.add("--kind", "pr", "--repo", "o/r", "--number", "7", "--until", "activity")["id"])
                first = c.add("--kind", "time", "--in", "1h")["id"]
                pending.append(c.add("--kind", "pr", "--repo", "o/r", "--number", "7", "--until", "activity", "--after", first)["id"])
            c.tick()
            states = c.waits()
            self.assertEqual([states[w]["state"] for w in active], ["fired"] * count)
            self.assertEqual([states[w]["state"] for w in pending], ["done"] * count)

    @fixes("e4032d3", "0b5231a", "374d17e", "c23d337")
    @settings(property_settings, max_examples=12)
    @example(number=1, future_manual=False, pane=False)
    @example(number=1, future_manual=False, pane=True)
    @example(number=999, future_manual=True, pane=False)
    @example(number=999, future_manual=True, pane=True)
    @given(number=st.integers(1, 999), future_manual=st.booleans(), pane=st.booleans())
    def test_close_distinguishes_news_future_work_and_already_seen_work(self, number, future_manual, pane):
        with fresh(fixtures.CloseTests) as c:
            c.github()
            c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", str(number))
            self.assertEqual(c.close()["verdict"], "safe")
            c.run_cli("stop", "--session", SID, "--all")
            reviewed, _ = c.queued_prompt()
            c.finish_turn()
            self.assertEqual(c.wait_of(reviewed)["state"], "review")
            self.assertEqual(c.close()["verdict"], "safe")
            if future_manual:
                first = c.add("--kind", "time", "--in", "1h", "--prompt", "go")["id"]
                c.add("--kind", "pr", "--repo", "o/r", "--number", str(number), "--until", "merged", "--after", first)
            else:
                c.add("--kind", "time", "--in", "1h", "--prompt", "go")
            self.assertEqual(c.close()["verdict"], "manual" if future_manual else "safe")
            if not pane:
                path = c.state_dir / "agents.json"
                data = json.loads(path.read_text())
                del data["agents"][0]["ternPane"]
                path.write_text(json.dumps(data))
            c.activity("--idle", "--work")
            self.assertEqual(c.close()["text"], ("park only" if pane else "keep open") + ": work runs in this session")
            c.activity("--idle")
            self.assertEqual(c.close()["verdict"], "manual" if future_manual else "safe")
        with fresh(fixtures.CloseTests) as c:
            c.github()
            c.run_cli("babysit-pr", "--session", SID, "--repo", "o/r", "--number", str(number), "--no-fix")
            self.assertEqual(c.close()["verdict"], "manual")

    @fixes("3517b98")
    @property_settings
    @given(conditions=st.lists(words, min_size=1, max_size=4, unique=True), duplicate=st.booleans())
    def test_continuation_handover_preserves_unique_waits_and_stops_twins(self, conditions, duplicate):
        with fresh(fixtures.SessionMoveTests) as c:
            ids = [c.add("--kind", "time", "--in", str(i + 1) + "h", "--label", value)["id"] for i, value in enumerate(conditions)]
            c.moved("open-elsewhere")
            c.tick()
            self.assertEqual([w["id"] for w in c.session()["waits"]], ids)
            if duplicate:
                twin = c.add("--kind", "time", "--in", "1h", "--label", conditions[0], session=OTHER)["id"]
            c.agents(OTHER)
            c.tick()
            if duplicate:
                old = c.waits()
                self.assertEqual(old[ids[0]]["state"], "done")
                self.assertEqual([old[w]["state"] for w in ids[1:]], ["waiting"] * (len(ids) - 1))
                self.assertEqual([w["id"] for w in c.session(OTHER)["waits"]], [twin])
            else:
                self.assertNotIn(SID, c.state()["sessions"])
                self.assertEqual([w["id"] for w in c.session(OTHER)["waits"]], ids)
            before = c.state()["sessions"]
            c.tick()
            self.assertEqual(c.state()["sessions"], before)

    @fixes("608ca3e")
    @property_settings
    @given(value=words)
    def test_failed_pin_transfer_never_discards_the_original_pin(self, value):
        with fresh(fixtures.SessionMoveTests) as c:
            c.add("--kind", "something", "--what", value)
            c.pin(SID)
            real_replace = os.replace
            def replace(src, dst, *args, **kwargs):
                if str(dst).endswith("session-pins.json"):
                    with open(src, encoding="utf-8") as stream:
                        if OTHER in json.load(stream):
                            raise PermissionError("pin destination unavailable")
                return real_replace(src, dst, *args, **kwargs)
            with mock.patch.object(os, "replace", replace):
                c.moved("replaced")
            self.assertEqual(json.loads((c.omp / "session-pins.json").read_text()), [SID])

    @fixes("e646df8")
    @property_settings
    @given(seconds=st.integers(120, 600), end=st.sampled_from(["stop", "wake", "time"]))
    def test_snooze_cancels_stale_actions_and_needs_live_evidence_to_wake(self, seconds, end):
        with fresh(fixtures.SessionSnoozeTests) as c:
            wid = c.snooze("--in", str(seconds) + "s", "--hide", "close")["wait"]["id"]
            c.snooze("--in", str(seconds) + "s", "--hide", "park")
            self.assertFalse(any(a["type"] == "close_pane" for a in c.state()["actions"]))
            c.closed()
            c.advance(seconds=1)
            c.tick()
            c.heartbeat()
            self.assertEqual(c.wait_of(wid)["state"], "waiting")
            if end == "stop":
                c.run_cli("stop", "--session", SID, "--wait", wid)
            elif end == "wake":
                c.agents(SID)
                c.heartbeat()
            else:
                c.advance(seconds=seconds)
                c.tick()
            self.assertFalse(any(a["type"] in ("park", "close_pane") and a.get("wait") == wid for a in c.state()["actions"]))
            self.assertEqual(c.waits()[wid]["state"], "fired" if end == "time" else "done")

    @fixes("189638e", "76502f8")
    @property_settings
    @given(every=st.integers(1, 10), times=st.integers(1, 5))
    def test_overdue_repeat_keeps_run_and_close_retries_it_once(self, every, times):
        with fresh(fixtures.RepeatTests) as c:
            wid = c.repeat("--times", str(times), "--deadline-in", "30s", every=str(every) + "m")
            c.at(minutes=every)
            self.assertEqual(c.wait_of(wid)["outcome"], "overdue")
            c.run_cli("snooze", "--session", SID, "--wait", wid, "--for", "1d")
            self.assertEqual(c.wait_of(wid)["outcome"], None)
            c.deliver()
            self.assertEqual(c.waits()[wid]["repeat"]["runs"], 1)
            c.agents()
            c.advance(seconds=10)
            c.tick()
            self.assertEqual([e["text"] for e in c.state()["sessions"][SID]["prompt_queue"]], [waiting.CLOSE_NOTE + "\n\ncheck it"])
            c.agents(SID)
            c.heartbeat()
            c.deliver()
            self.assertEqual(c.session()["close"]["reason"], "turn")
            self.assertEqual(c.waits()[wid]["repeat"]["runs"], 1)
            c.agents()
            c.advance(seconds=10)
            c.tick()
            self.assertEqual(c.state()["sessions"][SID]["prompt_queue"], [])
            self.assertEqual(c.waits()[wid]["state"], "fired" if times == 1 else "waiting")

    @fixes("088b96a")
    @settings(property_settings, max_examples=12)
    @example(times=2, runs=1)
    @example(times=6, runs=4)
    @given(times=st.integers(2, 6), runs=st.integers(1, 4))
    def test_revoked_chain_repeat_gets_its_full_run_budget_again(self, times, runs):
        with fresh(fixtures.FiredPrTests) as c:
            c.live()
            ready = c.ready()[0]
            wid = c.add("--kind", "repeat", "--every", "1m", "--times", str(times), "--prompt", "ping", "--after", ready)["id"]
            c.tick()
            for _ in range(min(runs, times - 1)):
                c.advance(minutes=1)
                c.heartbeat()
                c.tick()
                c.deliver()
                c.finish_turn()
            c.pr.update(head="b" * 40, holds=False)
            c.advance(minutes=4)
            c.tick()
            self.assertEqual((c.waits()[wid]["state"], c.waits()[wid]["repeat"]["runs"]), ("pending", 0))
            c.pr["holds"] = True
            c.advance(minutes=4)
            c.tick()
            c.advance(minutes=1)
            c.heartbeat()
            c.tick()
            c.deliver()
            self.assertEqual(c.waits()[wid]["repeat"]["runs"], 1)

    @fixes("355e101", "3c6fc7b")
    @property_settings
    @given(pane=st.integers(2, 200), gap=st.integers(2, 30))
    def test_reboot_and_daemon_cutover_keep_only_new_resources(self, pane, gap):
        with fresh() as c:
            c.agents(boot="old")
            c.creator = "a"
            c.run_cli("add", "--pane", "1", "--kind", "job")
            c.tick("--daemon", "a")
            c.heartbeat(OTHER, "--pane", "1", "--features", "menu")
            c.booted = c.clock.timestamp() + 1
            c.advance(seconds=gap)
            c.creator = "b"
            c.run_cli("add", "--pane", str(pane), "--kind", "job", "--park")
            c.heartbeat(SID, "--pane", str(pane), "--features", "menu")
            # Boot identity becomes available after this boot's producers wrote.
            c.system_boot = "new"
            answer = c.tick("--daemon", "b")
            self.assertEqual([a["pane"] for a in answer["actions"] if a["type"] == "park"], [pane])
            self.assertEqual([r["pane"] for r in c.run_cli("list")["panes"]], [pane])
            self.assertEqual(list(c.run_cli("list")["extension_panes"]), [str(pane)])

    @fixes("59401f0")
    @property_settings
    @given(copies=st.lists(st.integers(3, 6), min_size=1, max_size=6))
    def test_folded_toast_counts_distinct_waits_across_repeated_folds(self, copies):
        with fresh(fixtures.ToastFoldTests) as c:
            c.fire(len(copies))
            state = c.state()
            toasts = [a for a in state["actions"] if a["type"] == "toast"]
            for toast, count in zip(toasts, copies):
                state["actions"] += [{**toast, "id": toast["id"] + "copy" + str(i)} for i in range(count)]
            save(c, state)
            c.advance(minutes=61)
            noun = "wait" if len(copies) == 1 else "waits"
            expected = f"{len(copies)} {noun} changed while no Tern window was open"
            self.assertEqual(c.toasts(), [expected])
            c.advance(minutes=61)
            self.assertEqual(c.toasts(), [expected])

    @fixes("9c0fc51")
    @property_settings
    @given(prompt=words, repeat=st.booleans(), delivered=st.booleans())
    def test_quarantine_restores_only_prompts_not_yet_delivered(self, prompt, repeat, delivered):
        with fresh() as c:
            c.live()
            args = ("--kind", "repeat", "--every", "1m") if repeat else ("--kind", "time", "--in", "1m")
            wid = c.add(*args, "--prompt", prompt)["id"]
            c.advance(minutes=1)
            c.tick()
            if delivered:
                c.deliver()
            state = c.state()
            waiting._quarantine(state, state["sessions"][SID], c.clock, RuntimeError("record failed"))
            save(c, state)
            self.assertEqual(c.wait_of(wid)["state"], "needs_attention")
            c.run_cli("retry", "--session", SID, "--wait", wid)
            if delivered:
                self.assertEqual(c.claim(), [])
                if not repeat:
                    self.assertEqual(c.wait_of(wid)["state"], "review")
            else:
                self.assertEqual([p["text"] for p in c.claim()], [prompt])

    @fixes("6a7327a", "5e6be6d")
    @property_settings
    @given(bad=words, delay=st.integers(1, 90))
    def test_caller_errors_and_non_tick_commands_do_not_rewrite_tick_health(self, bad, delay):
        with fresh() as c:
            c.tick()
            c.run_cli("tick", "--now", "not-a-date-" + bad, expect=2)
            self.assertIsNone(json.loads((c.state_dir / "waiting_view.json").read_text())["health"]["error"])
            c.add("--kind", "later", session=OTHER)
            state = c.state()
            state["sessions"][OTHER]["prompt_queue"] = [{"bogus": bad}]
            save(c, state)
            c.add("--kind", "later")
            self.assertIsNone(json.loads((c.state_dir / "waiting_view.json").read_text())["health"]["error"])
            health = c.tick()["view"]["health"]
            self.assertIsNotNone(health["error"])
            since = health["error_since"]
            c.advance(seconds=delay)
            c.heartbeat()
            carried = json.loads((c.state_dir / "waiting_view.json").read_text())["health"]
            self.assertEqual((carried["error"], carried["error_since"]), (health["error"], since))
            state = c.state()
            state["sessions"][OTHER]["prompt_queue"] = []
            save(c, state)
            c.add("--kind", "later")
            self.assertEqual(json.loads((c.state_dir / "waiting_view.json").read_text())["health"]["error_since"], since)
            self.assertIsNone(c.tick()["view"]["health"]["error"])

    @fixes("ab1fa53")
    @property_settings
    @given(age=st.integers(301, 1000), elapsed=st.integers(1, 170))
    def test_resume_deadline_drives_next_tick_even_for_old_outbox(self, age, elapsed):
        with fresh(fixtures.ResumeTests) as c:
            c.fired_prompt()
            self.assertEqual(len(c.resumes(window=False)), 1)
            c.advance(seconds=age)
            c.tick("--window")
            c.advance(seconds=elapsed)
            self.assertEqual(c.tick("--window")["next_tick_s"], max(15, 180 - elapsed))

    @unittest.skipUnless(fixtures.HAS_PROC, "requires Linux process identity")
    @fixes("3590c99")
    @property_settings
    @given(awake_elapsed=st.integers(0, 300), wall_elapsed=st.integers(0, 10000))
    def test_running_ticker_lease_counts_awake_not_wall_time(self, awake_elapsed, wall_elapsed):
        with fresh() as c:
            # The process identity comes from the same OS boundary as a daemon identity.
            from pathlib import Path
            raw = Path("/proc/self/stat").read_text()
            daemon = f"{os.getpid()}-{raw[raw.rfind(')') + 2:].split()[19]}"
            awake = [1000.0]
            with mock.patch.object(waiting.time, "monotonic", lambda: awake[0]):
                c.tick("--daemon", daemon)
                c.advance(seconds=wall_elapsed)
                awake[0] += awake_elapsed
                result = c.tick("--daemon", "other")
            self.assertEqual("skipped" in result, awake_elapsed < waiting.TICKER_LEASE_S)

    @fixes("332eb98")
    @property_settings
    @given(every=st.integers(60, 86400), delta=st.integers(-59, 60))
    def test_repeat_window_must_allow_a_first_run(self, every, delta):
        with fresh() as c:
            answer = c.run_cli("add", "--session", SID, "--kind", "repeat", "--every", str(every) + "s",
                               "--for", str(every + delta) + "s", "--prompt", "run", expect=0 if delta > 0 else 2)
            if delta > 0:
                c.live()
                c.advance(seconds=every)
                c.tick()
                self.assertEqual([p["text"] for p in c.claim()], ["run"])

    @fixes("045d344")
    @settings(property_settings, max_examples=12)
    @example(events=[("comment", False), ("changes requested", True)])
    @given(events=st.lists(st.tuples(words, st.booleans()), min_size=1, max_size=5, unique_by=lambda x: x[0]))
    def test_failed_hourly_retry_preserves_events_and_attention(self, events):
        with fresh() as c:
            news = []
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(memo, error="HTTP 401: Bad credentials", events=news))
            wid = c.add("--kind", "pr", "--repo", "o/r", "--number", "7")["id"]
            for _ in range(waiting.MAX_ERRORS):
                c.tick()
                c.advance(minutes=4)
            self.assertEqual(c.wait_of(wid)["state"], "needs_attention")
            news[:] = [{"key": "c:" + str(i), "text": text, "on_me": on_me} for i, (text, on_me) in enumerate(events)]
            c.advance(hours=1)
            c.tick()
            lines = {(e["text"], e["kind"]) for e in c.session()["history"]}
            for text, on_me in events:
                self.assertIn((text, "attention" if on_me else None), lines)
            self.assertEqual(c.wait_of(wid)["state"], "needs_attention")
            if any(on_me for _, on_me in events):
                self.assertTrue(c.state()["sessions"][SID]["unseen"])
                self.assertTrue(any(a["type"] == "toast" and a["level"] == "error" for a in c.state()["actions"]))

    @fixes("8b58a2e", "a1d00da", "930c92e")
    @property_settings
    @given(minutes=st.integers(1, 59), auth=st.booleans())
    def test_outage_restart_and_verification_name_the_failing_service(self, minutes, auth):
        with fresh() as c:
            down = [True]
            c.github(poll=lambda cond, memo, **kw: fixtures.poll_result(memo, error="unreachable", transient=True, auth=auth) if down[0] else fixtures.poll_result(memo))
            wid = c.add("--kind", "pr", "--repo", "o/r", "--number", "7")["id"]
            c.tick()
            c.advance(minutes=minutes)
            state = c.state()
            w = state["sessions"][SID]["waits"][0]
            waiting._attention(state, state["sessions"][SID], w, c.clock, "check failed", retry_as="check")
            save(c, state)
            c.run_cli("snooze", "--session", SID, "--wait", wid, "--for", "1d")
            c.advance(days=1)
            c.tick()
            c.advance(minutes=minutes)
            c.tick()
            self.assertIsNone(c.wait_of(wid)["progress"])
            c.advance(hours=1)
            c.tick()
            self.assertIn("gh auth login" if auth else "GitHub unreachable since", c.wait_of(wid)["progress"])
            down[0] = False
            c.advance(minutes=4)
            c.tick()
            self.assertIsNone(c.wait_of(wid)["progress"])
        with fresh() as c:
            c.live()
            wid = c.add("--kind", "command", "--argv", '["python3","check.py"]', "--prompt", "merge",
                        "--verify", '{"type":"pr","repo":"o/r","number":7,"until":"merged"}')["id"]
            state = c.state()
            w = state["sessions"][SID]["waits"][0]
            w.update(state="acting", verify_pending=True, transient_since=(c.clock - timedelta(hours=1, minutes=minutes)).isoformat())
            save(c, state)
            self.assertTrue(c.wait_of(wid)["progress"].startswith("GitHub unreachable since"))

    @fixes("8b58a2e")
    @property_settings
    @given(minutes=st.integers(61, 1000), transition=st.sampled_from(["arm", "attention", "snooze", "hide"]))
    def test_outage_episode_does_not_survive_checks_being_restarted(self, minutes, transition):
        with fresh() as c:
            c.github()
            wid = c.add("--kind", "pr", "--repo", "o/r", "--number", "7")["id"]
            state = c.state()
            record = state["sessions"][SID]
            wait = record["waits"][0]
            wait.update(transient_since=(c.clock - timedelta(minutes=minutes)).isoformat(),
                        transient_logged=True, transient_auth=True)
            if transition == "arm":
                waiting._arm(wait, c.clock)
            elif transition == "attention":
                waiting._attention(state, record, wait, c.clock, "check failed", retry_as="check")
            else:
                # Persisted waits on the user retain an earlier episode until snoozed.
                wait.update(on_me=True, state="fired" if transition == "hide" else "waiting")
                save(c, state)
                c.run_cli("snooze", "--session", SID, "--wait", wid, "--for", "1d")
                state = c.state()
                record = state["sessions"][SID]
                wait = record["waits"][0]
            self.assertIsNone(wait["transient_since"])
            self.assertFalse(wait["transient_logged"])
            self.assertFalse(wait["transient_auth"])
            waiting._note_transient(record, wait, c.clock)
            self.assertEqual(wait["transient_since"], c.clock.isoformat())
            self.assertFalse(any("unreachable since" in line["text"] for line in record["history"]))

    @fixes("be4f119")
    @property_settings
    @given(age=st.integers(1, 6), jump=st.integers(8, 15), refreshed=st.booleans())
    def test_tick_time_ages_cache_and_final_scan_decides_staleness(self, age, jump, refreshed):
        with fresh() as c:
            path = c.state_dir / "pr_cache.json"
            entry = {"path": "/t", "offset": 0, "calls": [], "prs": [], "links": [],
                     "used_at": (c.clock - timedelta(days=age)).isoformat()}
            path.write_text(json.dumps({"version": waiting.PR_CACHE_VERSION,
                                        "sessions": {"old": entry}, "statuses": {}}))
            c.run_cli("tick", "--now", (c.clock + timedelta(days=jump)).isoformat())
            self.assertEqual(json.loads(path.read_text())["sessions"], {})
        with fresh() as c:
            c.agents(swept_at=c.clock)
            def slow_poll(condition, memo, **kwargs):
                c.advance(seconds=121 + age)
                if refreshed:
                    c.agents(swept_at=c.clock)
                return fixtures.poll_result(memo)
            c.github(poll=slow_poll)
            c.add("--kind", "pr", "--repo", "o/r", "--number", "7")
            health = c.run_cli("tick")["view"]["health"]
            self.assertEqual(health["agents_stale_since"], None if refreshed else c.clock.isoformat())

    @fixes("a3c2e9d")
    @settings(property_settings, max_examples=8)
    @example(writers=2, remove=set())
    @example(writers=5, remove={0, 1, 2, 3, 4})
    @given(writers=st.integers(2, 5), remove=st.sets(st.integers(0, 4), max_size=4))
    def test_competing_pin_writers_preserve_every_other_update(self, writers, remove):
        from concurrent.futures import ThreadPoolExecutor
        import time
        sleep = time.sleep
        with fresh() as c:
            path = c.omp / "session-pins.json"
            ids = ["writer" + str(i) for i in range(writers)]
            # Keep the real locks and concurrent filesystem writes; shorten only
            # the retry clock so contention does not spend the test sleeping.
            with mock.patch.object(time, "sleep", lambda delay: sleep(min(delay, 0.01))):
                with ThreadPoolExecutor(max_workers=writers) as pool:
                    list(pool.map(lambda sid: waiting._write_pin(path, sid, True), ids))
                self.assertEqual(set(json.loads(path.read_text())), set(ids))
                removed = {ids[i] for i in remove if i < writers}
                with ThreadPoolExecutor(max_workers=writers) as pool:
                    list(pool.map(lambda sid: waiting._write_pin(path, sid, False), removed))
            self.assertEqual(set(json.loads(path.read_text())), set(ids) - removed)

    @unittest.skipUnless(fixtures.HAS_PROC, "requires Linux daemon start time")
    @fixes("3c6fc7b")
    @property_settings
    @given(pane=st.integers(2, 200), seconds=st.integers(2, 60))
    def test_daemon_cutover_preserves_reports_since_its_start(self, pane, seconds):
        with fresh() as c:
            c.tick("--daemon", fixtures.GONE_DAEMON)
            c.heartbeat(OTHER, "--pane", "1", "--features", "menu")
            c.advance(seconds=seconds)
            c.booted = c.clock.timestamp() - 100
            c.advance(seconds=1)
            c.heartbeat(SID, "--pane", str(pane), "--features", "menu")
            c.tick("--daemon", f"4242-{100 * os.sysconf('SC_CLK_TCK')}")
            self.assertEqual(list(c.run_cli("list")["extension_panes"]), [str(pane)])

    @fixes("e646df8")
    @property_settings
    @given(seconds=st.integers(361, 900), arrival=st.integers(1, 60))
    def test_resnoozing_an_inflight_resume_hides_it_when_it_arrives(self, seconds, arrival):
        with fresh(fixtures.SessionSnoozeTests) as c:
            wid = c.snooze("--in", str(seconds) + "s", "--hide", "close")["wait"]["id"]
            c.closed()
            c.advance(seconds=seconds)
            self.assertEqual(len(c.actions("resume", "--window")), 1)
            c.run_cli("snooze", "--session", SID, "--wait", wid, "--for", "1d")
            self.assertEqual(c.actions("resume", "--window"), [])
            c.advance(seconds=arrival)
            c.tick()
            c.agents(SID)
            c.heartbeat()
            self.assertEqual([a["pane"] for a in c.actions("close_pane")], [40])
            self.assertEqual(c.session()["snooze_hide"], "close")


class GithubProperties(unittest.TestCase):
    @fixes("ce3e5f8", "f65a227")
    @property_settings
    @given(tags=st.lists(st.integers(1, 1000), min_size=1, max_size=6, unique=True), status=st.sampled_from(["ahead", "identical", "behind"]))
    def test_prereleases_are_news_and_compare_404_is_not_permanent(self, tags, status):
        gh = ghfixtures.FakeGh(ghfixtures.pr_answer(state="MERGED"))
        gh.releases = [ghfixtures.release("v" + str(tag), "2026-11-02T00:00:00Z", "#7", prerelease=True) for tag in tags]
        memo = {}
        self.assertFalse(poll(gh, memo, "released")["fired"])
        gh.compare = {"v" + str(tag): status for tag in tags}
        result = poll(gh, memo, "released", now=1200)
        self.assertFalse(result["fired"])
        self.assertFalse(result["confirm"])
        self.assertEqual(len(result["events"]), 0 if status == "behind" else 1)
        self.assertEqual(poll(gh, memo, "released", now=1400)["events"], [])
        gh.releases[0]["prerelease"] = False
        self.assertEqual(poll(gh, memo, "released", now=1600)["fired"], status != "behind")

    @fixes("8a43468")
    @property_settings
    @given(owner=words, suffix=words, transient=st.sampled_from(["timeout", "temporary failure", "unexpected EOF"]))
    def test_error_locations_do_not_mask_or_invent_network_failures(self, owner, suffix, transient):
        repo = owner + "/timeout-eof-" + suffix
        self.assertFalse(github.is_transient("release not found in " + repo))
        self.assertFalse(github.is_transient('Not Found (HTTP 404) (https://api.github.com/repos/' + repo + '/releases)'))
        self.assertTrue(github.is_transient(json.dumps({"documentation_url": "https://docs.github.com/" + suffix, "message": transient}, separators=(",", ":"))))

    @fixes("9877283")
    @property_settings
    @given(older=st.integers(1, 70), new=st.integers(0, 4))
    def test_rest_never_resurrects_reviews_outside_graphql_window(self, older, new):
        gh = ghfixtures.FakeGh(remaining=100)
        gh.rest_pr = ghfixtures.rest_pr()
        total = older + 100
        gh.rest_reviews = [ghfixtures.rest_review(login="alice", kind="User", body="review " + str(i), rid="R" + str(i)) for i in range(total + new)]
        memo = {"seen": ["head:" + ghfixtures.HEAD, *("c:R" + str(i) for i in range(older, total))],
                "baselined": True, "rest_baselined": True, "viewer": "me"}
        result = poll(gh, memo)
        self.assertEqual(result["fired"], new > 0)
        if new == 1:
            self.assertEqual(result["events"], [])
            self.assertEqual(result["fire_text"], "review from alice (commented): review " + str(total))
        else:
            self.assertEqual({e["key"] for e in result["events"]}, {"c:R" + str(i) for i in range(total, total + new)})

    @fixes("f65a227")
    @property_settings
    @given(state=st.sampled_from(["OPEN", "CLOSED", "MERGED"]), draft=st.booleans(), head=st.text(alphabet="abcdef0123456789", min_size=40, max_size=40))
    def test_ready_requires_open_nondraft_pr(self, state, draft, head):
        answer = ghfixtures.pr_answer(state=state, head=head, reviews=[ghfixtures.bot_review(head)])
        answer["data"]["repository"]["pullRequest"]["isDraft"] = draft
        gh = ghfixtures.FakeGh(answer)
        memo = {}
        result = poll(gh, memo, "ready", snapshot=True)
        self.assertEqual(result["fired"], state == "OPEN" and not draft)
        if state == "OPEN" and draft:
            self.assertEqual([e["key"] for e in result["events"]], ["draft:" + head])
            self.assertEqual(poll(gh, memo, "ready")["events"], [])
        if result["fired"]:
            self.assertEqual(result["snapshot"]["head"], head)
        self.assertEqual(gh.count("rate_limit"), 1)

    @fixes("f65a227")
    @property_settings
    @given(replies=st.lists(st.sampled_from(["me", "author", "greptile-apps", "stranger"]), min_size=1, max_size=10), resolved=st.booleans())
    def test_only_viewer_or_author_reply_can_verify_a_fix(self, replies, resolved):
        before = github.snapshot(ghfixtures.REPO, 7, run=ghfixtures.FakeGh(ghfixtures.pr_answer(author="author", threads=[ghfixtures.thread()])))
        thread = ghfixtures.thread(resolved=resolved)
        thread["comments"]["nodes"] += [ghfixtures.comment("reply" + str(i), login) for i, login in enumerate(replies)]
        gh = ghfixtures.FakeGh(ghfixtures.pr_answer(author="author", threads=[thread]))
        self.assertEqual(github.verify_fix(ghfixtures.REPO, 7, before, run=gh)[0], resolved or bool({"me", "author"} & set(replies)))

    @fixes("f65a227")
    @property_settings
    @given(before=st.integers(1, 100), after=st.integers(1, 100), healthy_polls=st.integers(1, 6))
    def test_graphql_baseline_reports_comments_since_rest_start_and_reuses_snapshot(self, before, after, healthy_polls):
        start = 1000000000
        gh = ghfixtures.FakeGh(remaining=100)
        gh.rest_pr = ghfixtures.rest_pr()
        memo = {}
        self.assertFalse(poll(gh, memo, now=start)["fired"])
        from datetime import datetime, timezone
        at = lambda offset: datetime.fromtimestamp(start + offset, timezone.utc).isoformat()
        gh.remaining = 5000
        gh.pr = ghfixtures.pr_answer(author="author", comments=[
            ghfixtures.comment("old", "alice", created=at(-before)),
            ghfixtures.comment("new", "alice", created=at(after)),
        ])
        result = poll(gh, memo, now=start + github.RATE_CHECK_S)
        self.assertEqual((result["fired"], result["fire_text"]), (True, "comment from alice: hello"))
        self.assertEqual(result["events"], [])
        for i in range(healthy_polls):
            repeated = poll(gh, memo, now=start + github.RATE_CHECK_S * (i + 2))
            self.assertEqual((repeated["fired"], repeated["fire_text"], repeated["events"]), (False, None, []))
        self.assertEqual(gh.count("rate_limit"), 2)
        gh.pr = ghfixtures.pr_answer(reviews=[ghfixtures.bot_review()])
        gh.calls.clear()
        result = poll(gh, {}, "review_on_head", snapshot=True)
        self.assertEqual(result["snapshot"], {"head": ghfixtures.HEAD, "threads": []})
        self.assertEqual(gh.count("query="), 1)

    @fixes("f65a227")
    @property_settings
    @given(owner=words, repo=words, number=st.integers(1, 99999), stderr=words)
    def test_ascii_references_auth_failure_and_stale_required_checks(self, owner, repo, number, stderr):
        ref = owner + "/" + repo
        self.assertEqual(github.parse_pr(ref + "#" + str(number)), (ref, number))
        self.assertIsNone(github.parse_pr("ö" + ref + "#" + str(number)))
        self.assertIsNone(github.parse_pr(owner + "/..#" + str(number)))
        result = poll(lambda *args, **kwargs: ghfixtures.ok(code=4, stderr=stderr), {})
        self.assertTrue(result["transient"] and result["auth"])
        self.assertIn("gh auth login", result["error"])
        result = github.pr_status(ghfixtures.REPO, 7, run=lambda *args, **kwargs: ghfixtures.ok(json.dumps({
            "state": "OPEN", "statusCheckRollup": [ghfixtures.check("ci", conclusion="STALE", required=True)],
        })))
        self.assertEqual(result["checks"], "failing")
