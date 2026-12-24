#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Films the waiting take for docs/waiting.mp4 and docs/waiting.gif: three agents each wait on an
event nobody can time. One babysits a pull request, one checks a migration once it finishes, one
repeats a check daily after a rollout. Their tabs close or park, the Waiting tab shows what each
waits for, a review lands on the PR (the parked agent fixes it, and the PR comes back ready to
merge), and the migration finishing reopens its closed session so the agent can report.

It runs take_tern.py's world (scratch HOME, private Tern daemon, fixture agents.json)
with three real omps and the omp extension, each resumed from a transcript this script
writes. Their model is a scripted stand-in served from this process: it answers each line the take
types, calls the `waitingfor` tool as an agent would, and answers the prompts waits send. A fake
`gh` serves the pull request and a fake `billing-migrate` the migration, so nothing reaches the
network. Time skips ("an hour later") move the sessions' records into the past under the CLI's lock.

    headless-gui -- uv run film/take_waiting.py [WORK]   (default /tmp/sterna-film-waiting)
    uv run film/compose.py waiting [WORK]

Needs Tern, omp and a Wayland session (headless-gui keeps the window off your desktop).
"""

import fcntl
import http.server
import json
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import take_tern as base  # noqa: E402
from scripted_model import Model, user_text  # noqa: E402

OMP = shutil.which("omp")
CLI = [base.PYTHON, str(base.SCRIPTS / "sterna_waiting.py")]
ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")


def omp_session(sid: str, folder: str, title: str, ask: str, answer: str, recap: str) -> dict:
    return {"id": sid, "folder": folder, "title": title, "provider": "omp", "model": base.CLAUDE_MODEL, "state": "idle",
            "ago": 5, "turns": [("user", "text", ask), ("assistant", "text", answer)], "recap": recap}


PR_SESSION = omp_session(
    "019a4b21-6c3e-7d14-9b2a-5e8f1c3a7d20", "harbor", "Fix upload retry backoff",
    "Fix the upload retry backoff and open a pull request.",
    "Opened PR #42 with the backoff fix. CI is running, and CodeRabbit usually reviews within the hour.",
    "PR #42 fixes the retry delay for uploads. Check the review and CI results here.")
JOB_SESSION = omp_session(
    "019a4b22-1d5f-7a20-8c3b-6f9e2d4b8e21", "harbor", "Migrate billing tables",
    "Start the billing table migration on staging.",
    "Started `billing-migrate` on staging. It copies 14 tables and takes about 40 minutes. "
    "[Migration log](https://staging.example.com/billing/log)",
    "Check the staging copy of all 14 billing tables against the source before the cutover.")
ROLLOUT_SESSION = omp_session(
    "019a4b23-8e2a-7b31-9d4c-7a0f3e5c9f22", "beacon", "Roll out 2.4",
    "Roll 2.4 out to the whole fleet.",
    "2.4 is on all 40 hosts. Error rate and latency look normal so far.",
    "Watch error rates and latency across the fleet after rolling out 2.4.")
SESSIONS = [PR_SESSION, JOB_SESSION, ROLLOUT_SESSION]

# The strip above the focused omp's composer, and the session card floating over its pane.
STRIP = r"sf-dock[^>]*>div\.sf\.sf-col\.gap-none>div\.sf\.sf-row\.sf-act\.gap-sm\.al-center$"
# The strip's close verdict, the badge at its right end.
BADGE = STRIP[:-1] + r">.*sf-badge[^>]*$"
CARD = r"section\.tn-pane\.tn-float-card[^>]*\.pip-focus[^>]*$"
GLANCE_CLOSE = r"pip-glance[^>]*>header\.tn-head>button[^>]*\.tn-close$"
# The window's tab bar, and the dashboard's own tabs (Usage, Agents, Waiting, History) once it is drawn.
TABS = r"nav#tabbar>div\.tb-in>div\.tb-tabs\.kit-tabs$"
DASHBOARD = r"div\.sf\.sf-el\.cb-fill>div\.sf\.sf-tabs\.kit-tabs$"
# How long before Tern's tree lists a pane gone the window may already draw it gone: the 0.2 s
# poll, `tern ls` and a frame.
PARK_LAG = 0.5

# The lines typed into each session, in its own words.
PR_LINE = "babysit it until it's merged"
JOB_LINE = "check the migration when it finishes and report back. I'm closing this"
ROLLOUT_LINE = "check the fleet every day for a week"

HEAD, FIXED = "3f2a9c1e7b4d8a20c6e95f1b3d7a4c8e2f6b9d05", "b4e91c27d3a6f0e8b5c1d9a4e7f2b6c03a8d5e91"

# The scripted model: the line it answers (a substring of the latest user text), then its turn: a
# tool call and the words after the call's result, or only words. A call that parks says its words
# first: the pane leaves its tab as soon as the call returns.
SCRIPT = [
    (PR_LINE, {"action": "babysit_pr", "number": 42, "note": "Ship the upload backoff fix", "park": True},
     "I'll babysit PR #42. When a review lands I'll fix what's real and push. Once it's green and reviewed, "
     "it's back on you to merge. Parking this session."),
    ("A review landed on", None,
     "CodeRabbit flagged two things on 3f2a9c1:\n\n"
     "1. The jitter could push the delay below zero. Real: it's clamped at zero now.\n"
     "2. Nothing tested the retry cap. Added a test.\n\n"
     "Pushed b4e91c2 and resolved both threads."),
    (JOB_LINE, {"action": "add", "kind": "command", "argv": ["billing-migrate", "status", "current"],
                "predicate": "stdout_regex:^finished", "interval": "5m", "label": "Migration finished",
                "expect_hit": "finished: 14 tables, 2,301,442 rows\n", "expect_miss": "running: table 9 of 14\n",
                "control_argv": ["billing-migrate", "status", "last"],
                "note": "Report on the migration",
                "prompt": "The billing migration finished. Read `billing-migrate log`, compare the row counts "
                          "with the source, and report."},
     "Set. Code runs `billing-migrate status current` every 5 minutes, no tokens; last week's finished run "
     "matched, so the check works. When it says finished, Tern reopens this session and I'll report. "
     "Safe to close."),
    ("The billing migration finished", None,
     "The migration finished in 41 minutes: 14 tables, 2.3M rows, no errors. Row counts match the source "
     "on every table. Nothing left to do."),
    (ROLLOUT_LINE, {"action": "add", "kind": "repeat", "every": "1d", "for": "1w", "label": "Fleet check after 2.4",
                    "note": "Watch the fleet after the 2.4 rollout",
                    "prompt": "Daily check after the 2.4 rollout: compare the fleet's error rate and p95 latency "
                              "with last week, and report anything off.", "park": True},
     "I'll check the fleet once a day for a week, then stop. Parking this session."),
]

# acme/harbor#42 as the PR poller reads it, by stage: open with CI running; reviewed with two open
# threads; fixed on a new head, green, reviewed again, threads resolved; merged.
STAGES = ("open", "reviewed", "fixed", "merged")


def pr_answer(stage: str) -> dict:
    head = FIXED if stage in ("fixed", "merged") else HEAD
    reviewed = stage != "open"
    resolved = stage in ("fixed", "merged")
    threads = [{"id": f"t{i}", "isResolved": resolved, "path": "src/upload/retry.ts", "line": line,
                "comments": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
                    {"id": f"tc{i}", "body": body, "author": {"login": "coderabbitai", "__typename": "Bot"}}]}}
               for i, (line, body) in enumerate([(18, "The jitter can make the delay negative."),
                                                 (31, "Nothing tests the retry cap.")])] if reviewed else []
    reviews = []
    if reviewed:
        reviews.append({"id": "r1", "state": "COMMENTED", "body": "2 actionable comments.",
                        "commit": {"oid": HEAD}, "author": {"login": "coderabbitai", "__typename": "Bot"}})
    if resolved:
        reviews.append({"id": "r2", "state": "APPROVED", "body": "Both comments addressed.",
                        "commit": {"oid": FIXED}, "author": {"login": "coderabbitai", "__typename": "Bot"}})
    done = stage != "open"
    return {"data": {"viewer": {"login": "me"}, "repository": {"pullRequest": {
        "state": "MERGED" if stage == "merged" else "OPEN", "headRefOid": head, "baseRefName": "main",
        "mergeStateStatus": "CLEAN" if resolved else "BLOCKED",
        "mergedAt": "2026-11-15T12:00:00Z" if stage == "merged" else None, "closedAt": None,
        "mergeCommit": {"oid": "9c4e1a7b2d8f5e3a0b6c9d1e4f7a2b5c8d0e3f61"} if stage == "merged" else None, "author": {"login": "me"},
        "baseRef": {"target": {"oid": "e17b3d9a5c2f8e4b0a6d1c7f3e9b5a2d8c4f0e63"}}, "comments": {"nodes": []}, "reviews": {"nodes": reviews},
        "reviewThreads": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": threads},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"name": name, "status": "COMPLETED" if done else "IN_PROGRESS",
                       "conclusion": "SUCCESS" if done else None, "isRequired": True,
                       "checkSuite": {"app": {"slug": "github-actions"}}} for name in ("test", "lint")]}}}}]},
    }}}}


class WaitingTake(base.Take):
    # The explainer's stage is about 4:3. A window near its size is drawn almost 1:1, and the
    # larger font keeps the conversation readable in the film.
    size = (900, 690)
    font = 16

    def prepare_clients(self):
        if not OMP:
            sys.exit("omp isn't on PATH")
        self.stage = "open"
        self.closed_records: dict[str, dict] = {}
        self.holds: list[tuple[float, float]] = []
        self.model_log = open(self.work / "model.log", "a")
        Model.turn = staticmethod(self.turn)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

        # Tools run without asking, as most people set them.
        self.omp_profile(self.server.server_address[1], "tools:\n  approvalMode: yolo\n")
        for s in SESSIONS:
            self.write_transcript(s)
        self.write_tools()

    def write_tools(self):
        """Run omp against the scripted model, with local gh and billing-migrate commands."""
        omp = self.bin / "omp-film"
        omp.write_text(textwrap.dedent(f"""\
            #!/bin/sh
            exec env HOME={shlex.quote(str(self.home))} XDG_STATE_HOME={shlex.quote(str(self.state))} \\
              PATH={shlex.quote(self.env["PATH"])} {shlex.quote(OMP)} "$@"
            """))
        (self.work / "agents/omp").symlink_to(omp)
        self.stage_file = self.work / "pr-stage"
        self.stage_file.write_text("open")
        for stage in STAGES:
            (self.work / f"pr-{stage}.json").write_text(json.dumps(pr_answer(stage)))
        gh = self.bin / "gh"
        gh.write_text(textwrap.dedent(f"""\
            #!{base.PYTHON}
            # film/take_waiting.py: acme/harbor#42 as the film shows it, without the network.
            import json, sys
            args = sys.argv[1:]
            with open({str(self.work / "gh.log")!r}, "a") as log:
                log.write(" ".join(args)[:200] + "\\n")
            stage = open({str(self.stage_file)!r}).read().strip()
            answer = json.load(open({str(self.work)!r} + "/pr-" + stage + ".json"))
            if args[:2] == ["repo", "view"]:
                print("acme/harbor"); sys.exit(0)
            if args[:3] == ["pr", "view", "42"]:
                pr = answer["data"]["repository"]["pullRequest"]
                print(json.dumps({{"title": "Fix upload retry backoff", "state": pr["state"], "isDraft": False,
                                   "reviewDecision": "APPROVED" if stage in ("fixed", "merged") else "REVIEW_REQUIRED",
                                   "statusCheckRollup": pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"]}}))
                sys.exit(0)
            if args[:1] == ["api"]:
                target = next((a for a in args[1:] if a.startswith(("repos/", "query=", "rate_limit", "user"))), "")
                if target == "rate_limit":
                    print(5000); sys.exit(0)
                if target == "user":
                    print("me"); sys.exit(0)
                if target.startswith("query="):
                    print(json.dumps(answer)); sys.exit(0)
                if "/rules/branches/" in target or "/actions/runs" in target:
                    sys.exit(0)
            sys.stderr.write("gh: Not Found (HTTP 404)\\n")
            sys.exit(1)
            """))
        self.migration_done = self.work / "migration-done"
        migrate = self.bin / "billing-migrate"
        migrate.write_text(textwrap.dedent(f"""\
            #!/bin/sh
            # film/take_waiting.py: the staging migration, finished once the take says so.
            [ "$2" = last ] || [ -e {shlex.quote(str(self.migration_done))} ] && echo "finished: 14 tables, 2,301,442 rows" || echo "running: table 9 of 14"
            """))
        for f in (omp, gh, migrate):
            f.chmod(0o755)

    def set_stage(self, stage: str):
        """Moves the PR on. The cards' PR pills come from the CLI's 10-minute cache: dropped, so
        the next card asks the fake `gh` again."""
        self.stage = stage
        self.stage_file.write_text(stage)
        (self.state_dir / "pr_cache.json").unlink(missing_ok=True)

    def turn(self, messages: list[dict]) -> tuple[list[dict], str]:
        """The scripted model's next turn for `messages`: a tool call's follow-up words once its
        result is in, else the turn for the latest line it knows."""
        last = messages[-1] if messages else {}
        content = last.get("content") if isinstance(last.get("content"), list) else []
        result = next((c for c in content if c.get("type") == "tool_result"), None)
        self.model_log.write(json.dumps({"result": bool(result), "text": user_text(last)[-160:]}) + "\n")
        self.model_log.flush()
        if result:
            step = int(result["tool_use_id"].removeprefix("toolu_film_"))
            call, words = SCRIPT[step][1:]
            return [{"type": "text", "text": "Parked." if call.get("park") else words}], "end_turn"
        text = user_text(last)
        if "</composer-prediction>" in text:
            return [{"type": "text", "text": "NO_PREDICTION"}], "end_turn"
        for i, (line, call, words) in enumerate(SCRIPT):
            if line in text:
                if call:
                    tool = {"type": "tool_use", "id": f"toolu_film_{i}", "name": "waitingfor", "input": call}
                    return [*([{"type": "text", "text": words}] if call.get("park") else []), tool], "tool_use"
                if line == "A review landed on":
                    if self.stage == "fixed":
                        return [{"type": "text", "text": "CodeRabbit approved b4e91c2. Both threads are resolved, "
                                                         "and CI is green. Ready for you to merge."}], "end_turn"
                    # The agent pushes its fix: a new head, green, reviewed again, threads resolved.
                    threading.Timer(1.5, self.set_stage, ("fixed",)).start()
                return [{"type": "text", "text": words}], "end_turn"
        return [{"type": "text", "text": "OK."}], "end_turn"

    def build_workspace(self):
        """A tab for each omp session."""
        first = [b["id"] for b in self.blocks()]
        self.blocks_of = {}
        omp = [str(self.bin / "omp-film"), "--resume"]
        for s in SESSIONS:
            cwd = str(self.home / "code" / s["folder"])
            made = json.loads(self.tern("new", "tab", "--json", "--cwd", cwd, "--", *omp, s["id"]))
            self.blocks_of[s["id"]] = made["block"]
            self.tern("rename", str(made["block"]), s["folder"])
        for block in first:
            self.tern("close", str(block))
        self.tern("rename", self.session_name(), "Demo workspace")
        time.sleep(1.5)
        self.wait_for_omps([s["id"] for s in SESSIONS])
        with self.world_lock:
            self.world = {"stateDir": str(self.state_dir), "history": [],
                          "agents": [self.live_record(s) for s in SESSIONS]}
            self.save_world()
        # The omps load their extension and draw their conversations.
        time.sleep(8)

    def wait_for_omps(self, ids: list[str], tries: int = 160):
        for _ in range(tries):
            self.panes = self.pane_processes()
            if all(sid in self.panes for sid in ids):
                return
            time.sleep(0.25)
        raise RuntimeError(f"omp didn't start for {ids}")

    def pane_processes(self) -> dict[str, tuple[int, int]]:
        """Identify real omp sessions by the ID passed to --resume."""
        found = {}
        ids = {s["id"] for s in SESSIONS}
        for proc in Path("/proc").iterdir():
            if not proc.name.isdigit():
                continue
            try:
                argv = [a.decode() for a in (proc / "cmdline").read_bytes().split(b"\0") if a]
                environ = (proc / "environ").read_bytes().split(b"\0")
            except OSError:
                continue
            sid = next((a for a in argv if a in ids), None)
            if sid is None or "--resume" not in argv or Path(argv[0]).name in ("env", "sh"):
                continue
            env = dict(e.decode().split("=", 1) for e in environ if b"=" in e)
            # A restore runs through Tern's own shell, whose environment can drop the socket path.
            if env.get("TERN_PANE_SOCKET", str(self.daemon_sock)) == str(self.daemon_sock) and env.get("TERN_PANE", "").isdigit():
                found[sid] = (int(proc.name), int(env["TERN_PANE"]))
        return found

    # The CLI's state.

    def rewrite(self, change):
        """Changes waiting.json under the CLI's lock, then ticks as Tern would."""
        with open(self.state_dir / "waiting.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            path = self.state_dir / "waiting.json"
            state = json.loads(path.read_text())
            change(state)
            base.write_json(path, state)
        self.tick()

    def tick(self):
        subprocess.run([*CLI, "tick"], env=self.env, capture_output=True, text=True)

    def skip(self, minutes: int, closed: dict):
        """The clock jumps `minutes` ahead for the whole fixture: every session's waits and events,
        and every agent's start and activity, move that far into the past, so all ages agree, and
        what was due within those minutes is due now; later times (a snooze's end, a repeat's next
        run) keep their date. The `closed` session's extension has been gone that long too, long
        enough to reopen it."""
        jump = timedelta(minutes=minutes)
        horizon = datetime.now().astimezone() + jump

        def shift(value):
            if isinstance(value, dict):
                return {k: shift(v) for k, v in value.items()}
            if isinstance(value, list):
                return [shift(v) for v in value]
            if isinstance(value, str) and ISO.match(value):
                at = datetime.fromisoformat(value)
                if at.astimezone() < horizon:
                    return (at - jump).isoformat(timespec="seconds")
            return value

        def change(state):
            state["sessions"] = shift(state["sessions"])
            if closed["id"] in state["extensions"]:
                state["extensions"][closed["id"]] = shift(state["extensions"][closed["id"]])
        ms = minutes * 60000
        with self.world_lock:
            for r in self.world["agents"] + list(self.closed_records.values()):
                r["startedAt"] -= ms
                r["stateChangedAt"] -= ms
                for turn in r["recent"]:
                    turn["ts"] -= ms
            for r in self.world["history"]:
                r["lastSeenAt"] -= ms
                for turn in r["recent"]:
                    turn["ts"] -= ms
            self.save_world()
        self.rewrite(change)

    def poke(self, session: str):
        """Makes every check the session has due now."""
        now = datetime.now().astimezone().isoformat(timespec="seconds")

        def due(state):
            for wait in state["sessions"][session]["waits"]:
                if wait.get("next_check_at") and wait["next_check_at"] > now:
                    wait["next_check_at"] = now
        self.rewrite(due)

    def poke_while(self, session: str, done, seconds: float):
        """Pokes the session every second and a half until `done()` or `seconds` pass."""
        end = time.monotonic() + seconds
        while not done():
            if time.monotonic() >= end:
                raise RuntimeError(f"PR did not advance at stage {self.stage}: {self.waits(session)}")
            self.poke(session)
            time.sleep(1.5)

    def waits(self, session: str) -> list[dict]:
        state = json.loads((self.state_dir / "waiting.json").read_text())
        return (state["sessions"].get(session) or {}).get("waits") or []

    def wait_state(self, session: str, until: str | None = None) -> str | None:
        return next((w["state"] for w in self.waits(session) if (w.get("condition") or {}).get("until") == until), None)

    def close_session(self, s: dict):
        """Closes the session's pane with Tern's key; the fixture then lists it as closed, as the
        scanner would, and keeps its record for the reopen."""
        self.event("key", keys=["Ctrl", "Shift", "W"])
        time.sleep(0.3)
        self.tern("close", str(self.blocks_of[s["id"]]))
        with self.world_lock:
            self.closed_records[s["id"]] = next(r for r in self.world["agents"] if r["sessionId"] == s["id"])
            self.world["agents"] = [r for r in self.world["agents"] if r["sessionId"] != s["id"]]
            self.world["history"].append(self.history_record({**s, "closedBy": "exit", "ago": 0}))
            self.save_world()

    def reopened(self, s: dict, seconds: float = 40):
        """After Tern reopened the closed session in a new tab: it runs again, in that pane, still
        started when it first was."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.panes = self.pane_processes()
            if s["id"] in self.panes:
                pid, pane = self.panes[s["id"]]
                with self.world_lock:
                    self.world["history"] = [r for r in self.world["history"] if r["sessionId"] != s["id"]]
                    self.world["agents"].append({**self.closed_records.pop(s["id"]), "pid": pid, "ternPane": pane,
                                                 "ancestorPids": base.process_chain(pid)[1:],
                                                 "stateChangedAt": int(time.time() * 1000)})
                    self.save_world()
                return
            self.tick()
            time.sleep(0.5)
        raise RuntimeError(f"Tern did not reopen {s['title']}")

    def until(self, done, seconds: float, what: str):
        end = time.monotonic() + seconds
        while not done():
            if time.monotonic() >= end:
                raise RuntimeError(f"timed out: {what}")
            time.sleep(0.2)

    def shown_blocks(self) -> set[int]:
        """The blocks of the tabs the window shows; a parked or snoozed pane is not among them."""
        tree = json.loads(self.tern("ls", "--json"))
        return {b["id"] for s in tree["sessions"] if s.get("shown") for t in s["tabs"] for b in t["blocks"]}

    def parked(self, s: dict, seconds: float = 20):
        """Waits until Tern has taken the session's pane off its tab."""
        self.until(lambda: self.blocks_of[s["id"]] not in self.shown_blocks(), seconds, f"{s['title']} parked")

    def hold(self, back: float = 0):
        """From `back` seconds ago until `release`, the film keeps its last frame before: a jump
        cut over an in-between state, such as an empty window before a tab opens."""
        self.held = self.now() - back * 1000

    def release(self):
        self.holds.append((self.held, self.now()))

    def layout_has(self, pattern: str) -> bool:
        return any(e["visible"] and e["rect"][2] > 0 and re.search(pattern, e["path"]) for e in self.layout())

    # Filming.

    def chapter(self, title: str, **fields):
        """The explainer column's text from now on: step, title, body, say, then and dot."""
        self.event("chapter", title=title, **fields)

    def mark(self, rect=None):
        """Rings `rect` of the window on the stage until the next mark; none clears it."""
        self.event("mark", surface="desktop", rect=[round(v) for v in rect] if rect else None)

    def ask(self, s: dict, line: str, after: float):
        """Puts `line` into the session's omp, sends it and gives the agent `after` seconds. The
        column shows what you say, so the line goes in whole instead of being typed out."""
        self.tern("focus", str(self.blocks_of[s["id"]]))
        time.sleep(0.6)
        self.ctl("type", json.dumps(line))
        time.sleep(1.4)
        self.key("Enter", "Enter")
        time.sleep(after)

    def click_control(self, pattern: str):
        x, y, w, h = self.wait_shown(pattern)
        self.glide(x + w / 2, y + h / 2)
        self.click()

    def closable_badge(self) -> list[float] | None:
        """The strip's badge once it says closing is safe, in green."""
        for e in self.layout():
            if e["visible"] and e["rect"][2] > 0 and re.search(BADGE, e["path"]):
                r, g, _ = map(int, re.findall(r"\d+", e["color"])[:3])
                if g > r + 60:
                    return e["rect"]
        return None

    def around(self, rect, width: float) -> tuple[float, float, float, float]:
        """A shot `width` wide centered on `rect`, in the explainer stage's 5:4: a wider one would
        show the whole window's height and the monitor's stand under it."""
        x, y, w, h = rect
        height = width * 0.8
        return (x + w / 2 - width / 2, y + h / 2 - height / 2, width, height)

    def film(self):
        self.tern("focus", str(self.blocks_of[PR_SESSION["id"]]))
        time.sleep(2.0)
        self.filming = True
        shooter = threading.Thread(target=self.shoot)
        shooter.start()
        pr_id, job_id = PR_SESSION["id"], JOB_SESSION["id"]
        try:
            self.cut(scene="wide", wait=False)
            self.chapter("Agents wait a lot", body="On a review, a 40-minute job, a rollout. Until now you "
                         "left the tab open and kept checking.")
            time.sleep(0.8)
            self.mark(self.find(TABS))
            time.sleep(3.2)
            self.mark()
            self.chapter("Set sessions aside", body="Now the agent waits for the event itself. Close the tab "
                         "and it comes back, or leave it open and it carries on.")
            self.cut()
            time.sleep(1.6)

            pr = {"dot": 0, "step": "Babysit a pull request", "title": "The agent just opened PR #42.",
                  "body": "The review could land in ten minutes or in three hours.",
                  "say": PR_LINE}
            self.chapter(**pr)
            time.sleep(3.0)
            self.ask(PR_SESSION, PR_LINE, 0)
            # The agent answers before its parking call: the bullets come with its words.
            time.sleep(1.5)
            self.chapter(**pr, then=["It parks the session and watches GitHub, no tokens spent.",
                                     "When a review lands, it picks the work back up."])
            # The next chapter starts as Tern takes the parked pane off its tab.
            self.parked(PR_SESSION)

            job = {"dot": 1, "step": "Wait for a job", "title": "A migration runs for 40 minutes.",
                   "body": "Maybe longer. You want the result, not a tab to keep an eye on.", "say": JOB_LINE}
            self.chapter(**job)
            time.sleep(3.0)
            self.ask(JOB_SESSION, JOB_LINE, 0)
            self.until(lambda: self.waits(job_id), 15, "migration check set")
            wrote = ["The agent writes a check that passes when the job is done."]
            self.chapter(**job, then=wrote)
            time.sleep(3.0)
            self.until(self.closable_badge, 10, "closable badge")
            self.mark(self.closable_badge())
            self.chapter(**job, then=[*wrote, "The strip's badge says it's safe to close."])
            time.sleep(4.0)
            self.mark()
            self.chapter(**job, then=[*wrote, "The strip's badge says it's safe to close.",
                                      "Close it. Tern reopens it when the check passes."])
            time.sleep(1.5)
            self.close_session(JOB_SESSION)
            time.sleep(1.5)

            rollout = {"dot": 2, "step": "Check on a schedule", "title": "A rollout needs a daily look.",
                       "body": "Every day for a week, then it should stop by itself.", "say": ROLLOUT_LINE}
            self.chapter(**rollout)
            time.sleep(3.0)
            self.ask(ROLLOUT_SESSION, ROLLOUT_LINE, 0)
            time.sleep(1.5)
            self.chapter(**rollout, then=["It parks and wakes once a day to check.",
                                          "After a week the checks stop."])
            # The rollout parks the window's last tab: the film holds its last frame from the park
            # over the empty window until the Waiting tab, opened in its place, is drawn.
            self.parked(ROLLOUT_SESSION)
            self.hold(PARK_LAG)
            self.command("waiting", "Ctrl", "Alt", "W")
            self.wait_shown(DASHBOARD)
            time.sleep(0.5)
            self.release()
            self.chapter("Three tabs gone, three agents waiting.",
                         body="On GitHub, on a job, on a timer. The Waiting tab shows what each one waits for.")
            time.sleep(4.5)

            # An hour later: the film cuts from the rows as they were to the rows aged an hour.
            self.hold()
            self.skip(60, JOB_SESSION)

            review = {"dot": 0, "step": "Babysit a pull request", "title": "An hour later, a review lands.",
                      "body": "Nobody was watching. The session was still parked."}
            self.chapter(**review)
            time.sleep(1.5)
            self.release()
            time.sleep(1.0)
            self.set_stage("reviewed")
            fixed = ["The parked agent gets the review and fixes it.",
                     "It pushes and resolves both threads."]
            self.chapter(**review, then=fixed)
            self.poke_while(pr_id, lambda: self.stage == "fixed", 12)
            time.sleep(3.0)
            self.poke_while(pr_id, lambda: self.wait_state(pr_id, "ready") in ("fired", "done"), 20)
            self.chapter(**review, then=[*fixed, "Green and reviewed: now it's your turn to merge."])
            # The row's details tell what happened while it was parked, without the babysit's long
            # prompts the conversation holds.
            self.key("Home", "Home")
            time.sleep(0.8)
            self.key("Space", "Space")
            time.sleep(5.0)

            # You merge on GitHub; the last step of the babysat chain sees it and closes the PR out.
            self.chapter(dot=0, step="Babysit a pull request", title="You merge it on GitHub.",
                         body="The babysit's last step sees the merge and tells you. The agent never merges.")
            self.set_stage("merged")
            self.poke_while(pr_id, lambda: self.wait_state(pr_id, "merged") in ("fired", "done"), 15)
            time.sleep(4.5)

            self.chapter(dot=1, step="Wait for a job", title="Meanwhile, the migration finished.",
                         then=["Tern reopens the closed session in a new tab.",
                               "The agent reads the log and reports."])
            self.cut()
            # An open dashboard holds a resume back for 30 s. Closed, it leaves the window empty
            # until the reopened tab opens: the film holds its last frame over that.
            self.hold()
            # Esc folds the row's details first, then closes the dashboard.
            for _ in range(3):
                if not self.layout_has(DASHBOARD):
                    break
                self.key("Escape", "Esc")
                time.sleep(0.4)
            self.until(lambda: not self.layout_has(DASHBOARD), 5, "dashboard closed")
            self.migration_done.write_text("")
            self.poke(job_id)
            self.reopened(JOB_SESSION)
            # Tern opens it as a background tab; you switch to it.
            self.tern("focus", str(self.panes[job_id][1]))
            self.until(lambda: self.layout_has(r"sf-dock"), 15, "reopened omp drawn")
            self.release()
            self.until(lambda: self.wait_state(job_id) == "review", 30, f"migration report: {self.waits(job_id)}")
            time.sleep(4.0)

            # The strip and the full session card.
            back = {"dot": 3, "step": "Coming back"}
            strip = {**back, "title": "A strip above the composer.",
                     "body": "It says what the session waited for and what came back."}
            self.chapter(**strip)
            sx, sy, sw, sh = self.wait_shown(STRIP)
            self.cut(self.around((sx, sy, sw, sh), sw + 40))
            self.mark((sx, sy + 2, sw, sh - 4))
            time.sleep(1.5)
            self.chapter(**strip, then=["Your sentence first, then the wait and its result.",
                                        "Green when something came back, amber when it needs you."])
            time.sleep(5.5)
            self.mark()
            card = {**back, "title": "The session card.",
                    "body": "Press Ctrl+Alt+I to read the report and the session recap."}
            self.chapter(**card)
            self.cut()
            self.command("session_card", "Ctrl", "Alt", "I")
            x, y, w, h = self.wait_shown(CARD)
            time.sleep(0.4)
            x, y, w, h = self.find(CARD)
            # The window is drawn almost 1:1, so the camera only needs to come a little closer.
            cw, ch = max(w + 100, self.size[0] * 0.7), max(h + 80, self.size[1] * 0.7)
            cx = min(max(0, x + w / 2 - cw / 2), self.size[0] - cw)
            cy = min(max(0, y + h / 2 - ch / 2), self.size[1] - ch)
            self.cut((round(cx), round(cy), round(cw), round(ch)))
            self.mark((x, y, w, h))
            time.sleep(1.5)
            self.chapter(**card, then=["Seen clears the result. Snooze 1d brings it back tomorrow.",
                                       "Close session closes the pane. Close just dismisses the card."])
            time.sleep(4.0)
            # On to what happened since it was set aside: scrolled to its end, the card's top line
            # is its note's heading, and the pointer leaves the text.
            self.glide(x + w - 30, y + h * 0.5)
            self.ctl("wheel", "0", "460")
            self.glide(x + w - 30, y + h - 60)
            self.event("hide", surface="desktop")
            time.sleep(3.5)
            self.mark()
            self.click_control(r"pip-focus.*tn-close$")
            # Closed, the card folds back to its glance, which would cover the conversation.
            time.sleep(0.6)
            if self.layout_has(GLANCE_CLOSE):
                self.click_control(GLANCE_CLOSE)
            self.chapter("Set sessions aside", body="Ask in your own words, or type /wait. Close the tab or "
                         "leave it open: the agent carries on when the event arrives. Works in omp, best in Tern.")
            self.cut(scene="wide")
            time.sleep(3.5)
        finally:
            self.filming = False
            shooter.join()
        # The held stretches keep the frame before them.
        self.frames = [f for f in self.frames if not any(a <= f["t"] < b for a, b in self.holds)]
        self.write_timeline(layout="explainer", dots=4)

    def set_aside(self):
        """The film sets its sessions aside on camera."""

    def start(self):
        super().start()
        # The parked sessions' deck peeks up at the bottom middle, over the strip, the dashboard's
        # key legend and the key caps the film draws there; the film is not about it.
        css = self.work / "film-waiting.css"
        css.write_text("div.pk-pile { display: none !important; }\n")
        self.ctl("css", "sterna-film-waiting", str(css))

    def stop(self):
        super().stop()
        self.server.shutdown()


if __name__ == "__main__":
    WaitingTake(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/sterna-film-waiting").resolve()).run()
