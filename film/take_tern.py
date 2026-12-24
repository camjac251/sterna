#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Films the Tern take for docs/tern.mp4 and docs/tern.gif: this checkout's tern/ plugin in a real
Tern window, on a private session daemon with a scratch HOME, so your windows, sessions, usage and
Sterna state stay out of it. Native omp, Claude Code and Codex clients resume fictional
transcripts inside offline Bubblewrap sandboxes. Initial launches and History restores
use the same isolated profiles. The blocked omp asks its question live: it sends its last prompt
at launch to a scripted model inside its own sandbox (film/scripted_model.py), which answers with
omp's ask tool. A python3 shim turns the plugin's /proc sweeps into fixture updates and its usage
fetches into cache reads.
The window is shot about ten times a second; frames, captions, key presses and camera framings go
to WORK/timeline.json for film/compose.py.

    headless-gui -- uv run film/take_tern.py [WORK]     (default /tmp/sterna-film-tern)
    uv run film/compose.py tern [WORK]

Needs Linux, Bubblewrap, Tern, omp, Claude Code and Codex.
"""

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import textwrap
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from demo_models import CLAUDE_MODEL, CODEX_MODEL

REPO = Path(__file__).resolve().parent.parent
TAKE = Path(__file__).resolve()
SCRIPTS = REPO / "contents/scripts"
PYTHON = shutil.which("python3") or "/usr/bin/python3"
SIZE = (1500, 820)
FONT = 14
TRANSITION_MS = 1400
PROVIDERS = ["claude", "codex", "zai", "opencodego", "openrouter", "kilo"]
# The widget bar: the plugin's widgets, then its status segment at the far end. No directory widget:
# the working folder is the take's scratch folder, not a project's.
WIDGETS = [{"id": "sterna/claude", "style": "ring"}, {"id": "sterna/claude-7d", "style": "graph"},
           {"id": "sterna/codex", "style": "graph"},
           {"id": "sterna/agents"}, {"id": "sterna/on-me"},
           {"id": "sterna/restore"}, {"id": "spacer"}, {"id": "status"}]

# The made-up workspace: one tab per project, a pane per live session. `turns` are the session's
# last messages as the peek shows them; `ago` is minutes since its state changed.
SESSIONS = [
    {"id": "4f1c2a90-7d3e-4b51-9a0e-2c6d8e1f3a01", "folder": "atlas", "title": "Review cache invalidation",
     "provider": "codex", "model": CODEX_MODEL, "state": "working", "ago": 3,
     "turns": [("user", "text", "Check whether a failed cache refresh keeps the previous result."),
               ("assistant", "text", "A dropped connection keeps the previous result. A `503` clears it. Both paths go through `refresh.ts`."),
               ("user", "text", "Keep the old value in both cases. What about an empty cache?"),
               ("assistant", "text", "With no previous value, the caller still gets the error. I'm checking both cases in `refresh.test.ts`.")]},
    {"id": "8b2e6d14-3c9a-4f07-b5d1-6e0a9c4b7f02", "folder": "atlas", "title": "Polish settings layout",
     "provider": "omp", "model": CLAUDE_MODEL, "state": "idle", "ago": 18,
     "recap": "The switches now line up on a 12 px grid. Mia is reviewing the layout.",
     "turns": [("user", "text", "Tighten the spacing on the settings page and line up the switches."),
               ("assistant", "text", "The switches now share a column. Long labels wrap without moving the switch."),
               ("user", "text", "How much space did we save on a small screen?"),
               ("assistant", "text", "**40 px** at 390 px wide. The last row now fits without scrolling.\n\n"
                "| Page height | Mobile | Desktop |\n| --- | ---: | ---: |\n| Before | 780 px | 620 px |\n| After | 740 px | 580 px |")]},
    {"id": "019a3e5c-6b7d-7f21-a8c4-3d5e7f9a1b03", "folder": "harbor", "title": "Trace upload retries", "away": True,
     "provider": "omp", "model": CLAUDE_MODEL, "state": "working", "ago": 6,
     "turns": [("user", "text", "Uploads over 50 MB retry forever on a flaky network. Find out why."),
               ("assistant", "text", "The retry loop resets its attempt counter after every partial success, so it never reaches the limit."),
               ("assistant", "tools", "Read src/upload/retry.ts · Ran the upload tests")]},
    {"id": "c3d9f2a7-1e4b-4c86-9f30-7a2b5d8e6c04", "folder": "harbor", "title": "Review query timeout",
     "provider": "claude", "model": CLAUDE_MODEL, "state": "blocked", "ago": 9,
     "turns": [("user", "text", "Reports time out after 30 s on large accounts. Review the query."),
               ("assistant", "text", "The report joins events without an index on account_id. Adding one means a migration on a 40 GB table."),
               ("assistant", "text", "Run the migration now, or schedule it for tonight?")]},
    {"id": "5e7a1c3b-9d2f-4a68-8b14-0f6c3e9d2a05", "folder": "harbor", "title": "Check export permissions", "away": True,
     "provider": "claude", "model": CLAUDE_MODEL, "state": "idle", "ago": 41,
     "turns": [("user", "text", "Make sure viewers can't export billing data."),
               ("assistant", "text", "Viewers were blocked in the UI but not in the API. The export endpoint now checks the role too, with a test for each role.")]},
    {"id": "019a3f0d-2c4e-7b39-9e51-8f0a2c4d6e06", "folder": "beacon", "title": "Fix runner shutdown", "away": True,
     "provider": "omp", "model": CLAUDE_MODEL, "state": "working", "ago": 2,
     "turns": [("user", "text", "The runner hangs on SIGTERM when a job is mid-upload."),
               ("assistant", "text", "Shutdown waits on the upload, and the upload waits on a context nobody cancels. Wiring the shutdown context through."),
               ("assistant", "tools", "Edited src/runner/shutdown.go · Ran go test ./runner/...")]},
    {"id": "9a4c7e2f-5b1d-4e93-a6c8-1d3f5b7e9c07", "folder": "beacon", "title": "Review webhook errors",
     "provider": "omp", "model": CLAUDE_MODEL, "state": "blocked", "ago": 7,
     "turns": [("user", "text", "Webhook deliveries fail with 401 since we rotated the signing secret."),
               ("assistant", "text", "`verify.ts` reads the signing secret once at startup. The old key stays in memory until the worker restarts."),
               ("user", "text", "Can we rotate it without restarting the workers?"),
               ("assistant", "text", "Yes. **Reload on rotation** keeps verification local. Reading the key on every request adds a network call to each delivery.")],
     "recap": "Webhooks fail since the secret rotation: the verifier caches the old secret. Waiting for a choice between reloading on rotation and reading per request.",
     # The last exchange happens live and ends in omp's question picker.
     "ask": {"i": "Choosing how the verifier gets new secrets", "questions": [{
         "id": "rotation", "header": "Secret rotation", "question": "How should the verifier pick up a new signing secret?",
         "options": [{"label": "Reload on rotation", "description": "Verification stays local. I'll wire up the rotation event."},
                     {"label": "Read on every request", "description": "Nothing to wire up, but every delivery makes a network call."}]}]}},
    {"id": "e6b8d1f4-7a3c-4d25-b9e0-5c7a9e1b3d08", "folder": "beacon", "title": "Improve log grouping", "away": True,
     "provider": "omp", "model": CLAUDE_MODEL, "state": "working", "ago": 4,
     "turns": [("user", "text", "Group repeated errors in the log view by their stack trace."),
               ("assistant", "text", "Grouping by a hash of the top five frames. Writing tests for traces that differ only in line numbers.")]},
]
# Sessions that exited on this boot; the take brings back the newest one. No row is interrupted by a
# restart: Tern brings its own sessions back after one, so the film shows no Restore all.
HISTORY = [
    {"id": "d2f5a8c1-4b7e-4093-8c26-9e1b4d7a0c10", "folder": "atlas", "title": "Fix keyboard navigation",
     "provider": "omp", "model": CLAUDE_MODEL, "closedBy": "exit", "ago": 6,
     "turns": [("user", "text", "Keep the selection on the same session when the list changes."),
               ("assistant", "text", "Selection now follows the session, not the row index. Two tests cover a list that reorders under it.")]},
    {"id": "7c0e3b6a-2d9f-4e51-a4b8-6f2c8e0a4d11", "folder": "harbor", "title": "Update API docs",
     "provider": "claude", "model": CLAUDE_MODEL, "closedBy": "exit", "ago": 190,
     "turns": [("user", "text", "Document the new pagination parameters."),
               ("assistant", "text", "Added cursor and limit to the reference, with an example for each endpoint.")]},
    {"id": "019a3d12-4f6a-7c83-b2d9-5e1f3a7c9b14", "folder": "beacon", "title": "Tune alert thresholds",
     "provider": "omp", "model": CLAUDE_MODEL, "closedBy": "exit", "ago": 310,
     "turns": [("user", "text", "Alerts fire on every deploy. Tune the thresholds."),
               ("assistant", "text", "Error-rate alerts now wait five minutes after a deploy before they fire.")]},
]
# Sessions set aside, by title, with the `sterna_waiting.py add` arguments that set them aside:
# one back on you (a check that already passed), one waiting on someone, one for when you have time.
# None needs the network or a prompt, so no agent is ever asked anything.
WAITS = [
    ("Check export permissions", ["--kind", "command", "--argv", "true", "--label", "Staging deploy finished",
                                  "--note", "Re-run the export audit on staging once the deploy is out"]),
    ("Polish settings layout", ["--kind", "something", "--what", "Mia's design review",
                                "--note", "Check the layout with Mia"]),
    ("Improve log grouping", ["--kind", "later", "--note", "Rework the grouping UI on a quiet afternoon"]),
]
RESUME_PREFIXES = {"claude": ("claude", "--resume"), "codex": ("codex", "resume"), "omp": ("omp", "--resume")}
# The scripted model's port on the loopback of a sandbox that has one.
MODEL_PORT = 8765
# omp inside its sandbox, given the session ID. A session with a film prompt starts the scripted
# model beside it and sends the prompt at launch. One line: the launcher's template is dedented.
OMP_ENTRY = (
    'p=$HOME/.omp/agent/film-prompts/$1; [ -f "$p" ] || exec /app/omp --resume "$1"; '
    f'python3 -I {shlex.quote(str(REPO / "film/scripted_model.py"))} {MODEL_PORT} "$p.json" /tmp/model.ready & '
    'until [ -e /tmp/model.ready ]; do sleep 0.05; done; exec /app/omp --resume "$1" "$(cat "$p")"')


def resume_command(provider: str, sid: str, cwd: str) -> str:
    """sterna_agents._resume_command for a proven identity, which launch checks against."""
    return f"{shlex.join(['cd', '--', cwd])} && {shlex.join([*RESUME_PREFIXES[provider], sid])}"


def write_json(path: Path, data) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


# --refresh: what a sweep of the film's world finds -------------------------------------------------


def refresh(work: Path) -> None:
    """Writes agents.json from WORK/world.json, measured now. The plugin sweeps only when the
    snapshot is over 15 s old; the take refreshes it every few seconds and the python3 shim answers
    any sweep with this, so no /proc scan ever writes your real sessions into the film."""
    world = json.loads((work / "world.json").read_text())
    now = int(time.time() * 1000)
    agents = [{**r, "updatedAt": now} for r in world["agents"]]
    counts = {s: sum(r["state"] == s for r in agents) for s in ("working", "blocked", "idle", "untracked")}
    counts["total"] = len(agents)
    state = Path(world["stateDir"])
    write_json(state / "agents.json", {
        "bootId": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "updatedAt": now, "counts": counts, "agents": agents, "history": world["history"], "ternInstalled": True,
    })


def process_chain(pid: int) -> list[int]:
    """Include the scratch daemon so Sterna can match pane IDs to this window."""
    chain = []
    while pid > 1 and pid not in chain:
        chain.append(pid)
        status = Path(f"/proc/{pid}/status").read_text()
        pid = int(re.search(r"^PPid:\s*(\d+)", status, re.M).group(1))
    return chain


class Take:
    size = SIZE  # the window, in shot pixels
    font = FONT  # Tern's font size, which its interface zooms by too

    def __init__(self, work: Path):
        self.work = work
        self.home = work / "home"
        self.state = self.home / ".local/state"
        self.state_dir = self.state / "sterna"
        self.bin = work / "bin"
        self.sock = work / "win.sock"
        self.daemon_sock = work / "d.sock"
        self.config = work / "tern-config"
        self.shots = work / "target/shots/tern/live"
        self.procs: list[subprocess.Popen] = []
        self.world_lock = threading.Lock()
        self.events: list[dict] = []
        self.frames: list[dict] = []
        self.filming = False
        self.t0 = time.monotonic()
        self.pointer = (self.size[0] * 0.5, self.size[1] * 0.5)

    def now(self) -> float:
        return (time.monotonic() - self.t0) * 1000

    # Setup.

    def prepare(self):
        """The scratch HOME, the shims, the fixtures and a private Tern configuration."""
        sentinel = self.work / ".take_tern"
        if self.work.exists():
            if not sentinel.exists():
                sys.exit(f"{self.work} exists and wasn't made by film/take_tern.py: pick a new folder")
            shutil.rmtree(self.work)
        self.shots.mkdir(parents=True)
        sentinel.write_text("")
        self.state_dir.mkdir(parents=True)
        self.bin.mkdir()
        for folder in {s["folder"] for s in SESSIONS + HISTORY}:
            (self.home / "code" / folder).mkdir(parents=True, exist_ok=True)
        log = self.work / "helpers.log"
        shim = self.bin / "python3"
        shim.write_text(textwrap.dedent(f"""\
            #!/bin/sh
            # film/take_tern.py: the plugin's helpers never scan /proc or fetch usage in the film.
            echo "$*" >> {shlex.quote(str(log))}
            case "$1" in
            */sterna_agents.py)
              for a in "$@"; do [ "$a" = --once ] && exec {PYTHON} {shlex.quote(str(TAKE))} --refresh {shlex.quote(str(self.work))}; done ;;
            */sterna_fetch.py)
              for a in "$@"; do [ "$a" = --cache-only ] && exec {PYTHON} "$@"; done
              exec {PYTHON} "$@" --cache-only ;;
            esac
            exec {PYTHON} "$@"
            """))
        # History runs the same client launchers through Tern's login shell.
        agents = self.work / "agents"
        agents.mkdir()
        shell = self.bin / "film-shell"
        shell.write_text(textwrap.dedent(f"""\
            #!/bin/sh
            export HOME={shlex.quote(str(self.home))} PATH={shlex.quote(str(self.bin))}:{shlex.quote(str(agents))}:/usr/bin:/bin PS1='\\W $ '
            exec /bin/bash --norc --noprofile "$@"
            """))
        for f in self.bin.iterdir():
            f.chmod(0o755)
        (self.bin / "tern").symlink_to(shutil.which("tern"))

        self.env = {key: os.environ[key] for key in (
            "PATH", "LANG", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"
        ) if key in os.environ}
        runtime = Path(self.env.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
        if not self.env.get("WAYLAND_DISPLAY"):
            sockets = sorted(p.name for p in runtime.glob("wayland-[0-9]"))
            if not sockets:
                sys.exit("no Wayland session: run the take from your desktop session")
            self.env["WAYLAND_DISPLAY"] = sockets[0]
        self.env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
        self.env.update(
            HOME=str(self.home), XDG_STATE_HOME=str(self.state), SHELL=str(shell),
            PATH=f"{self.bin}:{self.env.get('PATH', '/usr/bin:/bin')}",
            TERN_DAEMON_SOCKET=str(self.daemon_sock), TERN_CONFIG_DIR=str(self.config),
        )

        self.write_logins()
        self.write_usage()
        self.prepare_clients()
        # The daemon can request its first sweep before the panes exist.
        self.world = {"stateDir": str(self.state_dir), "agents": [], "history": []}
        self.save_world()

        (self.config / "plugins").mkdir(parents=True)
        (self.config / "plugins/sterna.path").write_text(str(REPO / "tern"))
        # A blinking cursor would be on in one shot and off in the next.
        (self.config / "settings.json").write_text(json.dumps(
            {"theme": "Dark", "widgets": WIDGETS, "plugins_disabled": ["agents"], "new_tabs": "Home",
             "font_size": self.font, "ui_font_size": 13, "cursor": {"blink": False}}, indent=1))
        # Do not offer to manage the installed omp during a recording.
        (self.config / "omp").mkdir()
        (self.config / "omp/state.json").write_text(json.dumps(
            {"managed": False, "checked": 0, "no_build": False, "offered": True}, indent=1))
        # Your Stencil account's picture sits at the left of the tab bar; banners would cover panes.
        (self.work / "film.css").write_text(
            "nav#tabbar button.tn-peers { display: none !important; }\n"
            "div#banners.tn-bn-stack, div#banners.tn-bn-stack > div.tn-bn { display: none !important; }\n"
            "div.toast { display: none !important; }\n"
            ".tn-glow { display: none !important; }\n"
            # Tern's own card for the omp question would cover the sidebar's header.
            "div#needs.tn-nd { display: none !important; }\n")

    def write_transcript(self, s: dict) -> Path:
        """An omp session file holding `turns`, as omp writes one, so `omp --resume` shows them."""
        cwd = self.home / "code" / s["folder"]
        cwd.mkdir(parents=True, exist_ok=True)
        start = datetime.now(timezone.utc) - timedelta(minutes=s["ago"], seconds=40 * len(s["turns"]))
        stamp = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"  # noqa: E731
        folder = self.omp_home / "sessions" / ("-" + str(cwd.relative_to(self.home)).replace("/", "-"))
        folder.mkdir(parents=True, exist_ok=True)
        lines = [
            {"type": "title", "v": 1, "title": s["title"], "source": "auto", "updatedAt": stamp(start), "pad": ""},
            {"type": "session", "version": 3, "id": s["id"], "timestamp": stamp(start), "cwd": str(cwd)},
            {"type": "model_change", "id": "m0", "parentId": None, "timestamp": stamp(start),
             "model": f"anthropic/{s['model']}", "resolvedModelIsFallback": False},
        ]
        parent = "m0"
        for i, (role, _kind, text) in enumerate(s["turns"]):
            at = start + timedelta(seconds=40 * (i + 1))
            message = {"role": role, "content": [{"type": "text", "text": text}], "timestamp": int(at.timestamp() * 1000)}
            if role == "user":
                message["attribution"] = "user"
            else:
                message.update(api="anthropic-messages", provider="anthropic", model=s["model"], stopReason="stop",
                               usage={"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "totalTokens": 0})
            lines.append({"type": "message", "id": f"t{i}", "parentId": parent, "timestamp": stamp(at), "message": message})
            parent = f"t{i}"
        path = folder / f"{start.strftime('%Y-%m-%dT%H-%M-%S')}-{start.microsecond // 1000:03d}Z_{s['id']}.jsonl"
        compact = lambda line: json.dumps(line, separators=(",", ":"), ensure_ascii=False)  # noqa: E731
        # omp pads the title line to 256 bytes so it can rewrite it in place; a header without it is malformed.
        title = compact(lines[0])
        lines[0]["pad"] = " " * (255 - len(title.encode()))
        path.write_text("".join(compact(line) + "\n" for line in lines))
        return path

    def prepare_clients(self):
        import native_claude
        import native_codex

        (self.work / "panes").mkdir()
        (self.work / "passwd").write_text(f"demo:x:{os.getuid()}:{os.getgid()}:Demo:{self.home}:/bin/bash\n")
        (self.work / "group").write_text(f"demo:x:{os.getgid()}:\n")
        self.prepare_omp()

        for name, client in (("claude", native_claude), ("codex", native_codex)):
            sessions = [s for s in SESSIONS + HISTORY if s["provider"] == name]
            self.launcher(name, *client.prepare(self.home, sessions))

    def omp_profile(self, model_port: int, config: str = ""):
        """An omp home past first-run setup, with Sterna's extension and every Anthropic model
        going to the scripted stand-in on `model_port`."""
        self.omp_home = self.home / ".omp/agent"
        extensions = self.omp_home / "extensions"
        extensions.mkdir(parents=True)
        # The same path inside the sandbox and out, so the dashboard's update check finds the extension.
        (extensions / "sterna-waitingfor.ts").symlink_to(REPO / "omp-extension/waitingfor.ts")
        # Quiet startup drops the welcome screen and its random tips.
        (self.omp_home / "config.yml").write_text(
            "setupVersion: 3\nstartup:\n  checkUpdate: false\n  quiet: true\nupdate:\n  auto: false\n" + config)
        (self.omp_home / "models.yml").write_text(
            f"providers:\n  anthropic:\n    baseUrl: http://127.0.0.1:{model_port}\n    apiKey: film\n")

    def prepare_omp(self):
        # Only a session with a film prompt starts the stand-in; the others never ask a model anything.
        self.omp_profile(MODEL_PORT)
        prompts = self.omp_home / "film-prompts"
        prompts.mkdir()
        for session in SESSIONS + HISTORY:
            if session["provider"] != "omp":
                continue
            if "ask" not in session:
                self.write_transcript(session)
                continue
            # omp sends the last prompt at launch; the stand-in answers with the last words and
            # the ask tool, whose picker stays open.
            (_, _, prompt), (_, _, words) = session["turns"][-2:]
            self.write_transcript({**session, "turns": session["turns"][:-2]})
            (prompts / session["id"]).write_text(prompt)
            write_json(prompts / f"{session['id']}.json", [{"after": prompt, "stop": "tool_use", "blocks": [
                {"type": "text", "text": words},
                {"type": "tool_use", "id": "toolu_film_ask", "name": "ask", "input": session["ask"]}]}])
        self.launcher("omp", {}, [shutil.which("omp")], entry=["/bin/sh", "-c", OMP_ENTRY, "sh"])

    def launcher(self, name, overrides, prefix, entry=None):
        """Expose only the fixture home, system binaries and the chosen CLI, never the login profile.
        `entry` runs in the sandbox with the session ID appended; by default the CLI with `prefix`'s flags."""
        if not prefix[0]:
            sys.exit(f"{name} isn't on PATH")
        home = str(self.home)
        env = {"HOME": home, "XDG_STATE_HOME": str(self.state), "USER": "demo", "LOGNAME": "demo",
               "PATH": "/app:/usr/bin", "SHELL": "/bin/bash", "LANG": "C.UTF-8",
               "TERM": "xterm-256color", "COLORTERM": "truecolor", **overrides}
        cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid", "--clearenv",
               "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
               "--symlink", "usr/bin", "/bin", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
               "--bind", home, home, "--ro-bind", str(Path(prefix[0]).resolve()), f"/app/{name}",
               "--ro-bind", str(self.work / "passwd"), "/etc/passwd", "--ro-bind", str(self.work / "group"), "/etc/group"]
        if name == "omp":
            for directory in ("omp-extension", "contents/scripts", "film"):
                cmd.extend(["--ro-bind", str(REPO / directory), str(REPO / directory)])
        for key, value in env.items():
            cmd.extend(["--setenv", key, value])
        script = self.work / "agents" / name
        ids = "|".join(s["id"] for s in SESSIONS + HISTORY if s["provider"] == name)
        script.write_text(textwrap.dedent(f"""\
            #!/bin/sh
            set -eu
            case "${{2-}}" in {ids}) id=$2 ;; *) exit 2 ;; esac
            echo "$$ $TERN_PANE" > {shlex.quote(str(self.work))}/panes/"$id"
            exec {shlex.join(cmd)} --chdir "$PWD" --setenv TERN_PANE "$TERN_PANE" {shlex.join(entry or [f"/app/{name}", *prefix[1:]])} "$id"
            """))
        script.chmod(0o755)

    def write_logins(self):
        """Made-up logins for the film's providers: Sterna lists only the providers it detects."""
        for folder in (".claude", ".codex", ".codexbar"):
            (self.home / folder).mkdir(parents=True, exist_ok=True)
        write_json(self.home / ".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "film"}})
        write_json(self.home / ".codex/auth.json", {"tokens": {"access_token": "film"}})
        write_json(self.home / ".codexbar/config.json", {"version": 1, "providers": [
            {"id": p, "enabled": True, "apiKey": "film"} for p in PROVIDERS if p not in ("claude", "codex")]})

    def write_usage(self):
        """usage_cache.json as the fetcher writes it, measured a minute ago, under the account
        scope the fetcher computes in the film's environment, with a run-length history behind each
        window's recent consumption."""
        scope = subprocess.run(
            [PYTHON, "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); import sterna_fetch as f; "
             "print(json.dumps(f._usage_cache_scopes(sys.argv[2], sys.argv[3].split(','))))",
             str(SCRIPTS), "/usr/bin/codexbar", ",".join(PROVIDERS)],
            env=self.env, capture_output=True, text=True, check=True)
        scopes = json.loads(scope.stdout)
        now = time.time()
        measured = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 60))
        history: dict[str, list] = {}

        def window(provider, email, slot, used, minutes, hours_left, recent=None):
            reset = int(now + hours_left * 3600)
            key = f"{provider}:{(email or '').casefold()}:{slot}"
            if recent is not None:
                # Readings over the whole window (every 10 minutes for 5h, hourly for 7d): the previous
                # window's tail, then this window from its start, reaching used - recent at the
                # lookback's start (1h or 24h ago) and `used` now.
                span, step = minutes * 60, 600 if minutes == 300 else 3600
                lookback = 3600 if minutes == 300 else 24 * 3600
                first, begin, back = int(now) - span, reset - span, int(now) - lookback
                runs = []
                for t in range(first, int(now) - 60, step):
                    if t < begin:
                        v, rst = 30 + 40 * (t - first) / max(1, begin - first), begin
                    elif t < back:
                        v, rst = (used - recent) * (t - begin) / max(1, back - begin), reset
                    else:
                        v, rst = used - recent + recent * (t - back) / lookback, reset
                    runs.append([t, t + 300, round(v), rst])
                runs.append([int(now) - 60, int(now) - 60, used, reset])
                history[key] = runs
            return {"usedPercent": used, "windowMinutes": minutes,
                    "resetsAt": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(reset))}

        def record(provider, email=None, plan=None, balance=None, **slots):
            r = {"id": provider, "ok": True, "error": None, "updatedAt": measured, "cachedAt": measured,
                 "accountEmail": email, "loginMethod": plan, "balanceText": balance,
                 "primary": None, "secondary": None, "tertiary": None, "extraRateWindows": []}
            for slot, spec in slots.items():
                if slot == "extra":
                    r["extraRateWindows"] = [{"id": "claude-design", "title": "Design", "window": window(provider, email, "extra:claude-design", *spec)}]
                elif slot == "router":
                    r["openRouterUsage"] = spec
                else:
                    r[slot] = window(provider, email, slot, *spec)
            return r

        records = {
            "claude": [
                {**record("claude", "work@example.com", "Claude Team", primary=(28, 300, 2, 9), secondary=(39, 10080, 80, 13), extra=(14, 10080, 80)), "planWeight": 1},
                {**record("claude", "home@example.com", "Claude Max 5x", primary=(54, 300, 3, 17), secondary=(61, 10080, 30, 8)), "planWeight": 5},
            ],
            "codex": [
                record("codex", "studio@example.com", "Pro", primary=(35, 300, 1.5, 4), secondary=(42, 10080, 72, 11)),
                record("codex", "lab@example.com", "Plus", primary=(68, 300, 2, 21), secondary=(76, 10080, 48, 18)),
                record("codex", "team@example.com", "Plus", primary=(18, 300, 3, 0), secondary=(30, 10080, 96, 2)),
            ],
            "zai": [record("zai", primary=(25, 300, 2), secondary=(46, 43200, 240))],
            "opencodego": [record("opencodego", primary=(19, 300, 2), secondary=(28, 10080, 72), tertiary=(32, 43200, 240))],
            "openrouter": [record("openrouter", router={"balance": 18.4})],
            "kilo": [record("kilo", balance="$12.60 left", primary=(37, 43200, 400))],
        }
        providers = {p: {"scope": scopes[p], "records": rs} for p, rs in records.items()}
        write_json(self.state_dir / "usage_cache.json", {"version": 1, "providers": providers, "history": history})

    def start(self):
        out = open(self.work / "tern.log", "w")
        self.procs.append(subprocess.Popen(["tern", "daemon", "--socket", str(self.daemon_sock)],
                                           env=self.env, stdout=out, stderr=out))
        time.sleep(1.5)
        self.procs.append(subprocess.Popen(["tern", "--control", str(self.sock), str(self.home / "code")],
                                           cwd=self.work, env=self.env, stdout=out, stderr=out))
        for _ in range(80):
            if self.sock.exists():
                break
            time.sleep(0.25)
        # The socket opens before the first shell and window are ready for input.
        deadline = time.monotonic() + 20
        while not (self.ctl("state").get("focused") or {}).get("prompt"):
            if time.monotonic() >= deadline:
                raise RuntimeError("The scratch shell did not reach its prompt")
            time.sleep(0.1)
        self.ctl("resize", str(self.size[0]), str(self.size[1]))
        self.ctl("css", "sterna-film", str(self.work / "film.css"))
        # Opaque, as the README's screenshots: glass lets your desktop through.
        self.ctl("style", "solid")

    def tern(self, *args: str) -> str:
        p = subprocess.run(["tern", *args], env=self.env, capture_output=True, text=True, timeout=20)
        if p.returncode:
            raise RuntimeError(f"tern {' '.join(args)}: {p.stderr or p.stdout}")
        return p.stdout

    def ctl(self, *args: str) -> dict:
        p = subprocess.run(["tern", "ctl", "--control", str(self.sock), *args], env=self.env,
                           capture_output=True, text=True, timeout=30)
        line = next((ln for ln in p.stdout.splitlines() if ln.startswith("{")), None)
        reply = json.loads(line) if line else {"ok": False, "error": p.stdout + p.stderr}
        if not reply.get("ok"):
            raise RuntimeError(f"ctl {' '.join(args)}: {reply.get('error')}")
        return reply

    def blocks(self) -> list[dict]:
        tree = json.loads(self.tern("ls", "--json"))
        return [b for s in tree["sessions"] for t in s["tabs"] for b in t["blocks"]]

    def session_name(self) -> str:
        """The name of the session the window shows."""
        return next(s["name"] for s in json.loads(self.tern("ls", "--json"))["sessions"] if s.get("shown"))

    def build_workspace(self):
        """A tab per project with a pane per session, sessions marked `away` in a second Tern
        session, then the fixture pointing at those panes."""
        for folder, branch in (("atlas", "settings-grid"), ("beacon", "rotate-secret")):
            subprocess.run(["git", "init", "-q", "-b", branch, str(self.home / "code" / folder)],
                           env=self.env, check=True)
        first = [b["id"] for b in self.blocks()]
        tabs: dict[str, int] = {}
        away = 0
        for s in SESSIONS:
            cwd = str(self.home / "code" / s["folder"])
            name, resume = RESUME_PREFIXES[s["provider"]]
            launch = ["--cwd", cwd, "--", str(self.work / "agents" / name), resume, s["id"]]
            if s.get("away"):
                if not away:
                    away = json.loads(self.tern("new", "session", "side work", "--json", *launch))["block"]
                else:
                    self.tern("split", str(away), "right", *launch)
            elif s["folder"] not in tabs:
                made = json.loads(self.tern("new", "tab", "--json", *launch))
                tabs[s["folder"]] = made["block"]
                self.tern("rename", str(made["block"]), s["folder"])
            else:
                self.tern("split", str(tabs[s["folder"]]), "right", *launch)
        for block in first:
            self.tern("close", str(block))
        self.tern("rename", self.session_name(), "Demo workspace")
        self.tabs = tabs
        self.panes = {}
        self.wait_for_clients([s["id"] for s in SESSIONS])
        # The blocked omp asks its question live; the film needs it up before it starts.
        asking = next(s for s in SESSIONS if "ask" in s)
        deadline = time.monotonic() + 30
        while "Submit" not in self.tern("capture", str(self.panes[asking["id"]][1]), "--surfaces"):
            if time.monotonic() > deadline:
                raise RuntimeError("The blocked omp didn't ask its question")
            time.sleep(0.25)
        with self.world_lock:
            self.world = {"stateDir": str(self.state_dir),
                          "agents": [self.live_record(s) for s in SESSIONS],
                          "history": [self.history_record(s) for s in HISTORY]}
            self.save_world()

    def wait_for_clients(self, ids):
        """Wait for each native transcript, not merely the shell that launched it."""
        expected = {s["id"]: " ".join(s["turns"][0][2].split()[:3]) for s in SESSIONS + HISTORY if s["id"] in ids}
        deadline = time.monotonic() + 40
        while expected:
            for sid, words in list(expected.items()):
                marker = self.work / "panes" / sid
                fields = marker.read_text().split() if marker.exists() else []
                if len(fields) != 2:  # the shell creates the file before it writes the line
                    continue
                pid, pane = map(int, fields)
                text = self.tern("capture", str(pane), "--surfaces")
                if words in " ".join(text.split()):
                    self.panes[sid] = (pid, pane)
                    del expected[sid]
            if expected and time.monotonic() >= deadline:
                raise RuntimeError(f"Native transcripts did not appear: {list(expected)}")
            if expected:
                time.sleep(0.25)

    def turns(self, s: dict, end_ms: int) -> list[dict]:
        n = len(s["turns"])
        return [{"role": role, "kind": kind, "text": text, "ts": end_ms - (n - i) * 45000}
                for i, (role, kind, text) in enumerate(s["turns"])]

    def live_record(self, s: dict) -> dict:
        now = int(time.time() * 1000)
        changed = now - s["ago"] * 60000
        cwd = str(self.home / "code" / s["folder"])
        pid, pane = self.panes.get(s["id"], (0, 0))
        user = [t for t in s["turns"] if t[0] == "user"]
        return {
            "provider": s["provider"], "sessionId": s["id"], "cwd": cwd, "pid": pid,
            "ancestorPids": process_chain(pid)[1:],
            "host": "tern", "state": s["state"], "model": s["model"], "lastPrompt": user[-1][2] if user else "",
            "recent": self.turns(s, changed), "windowTitle": s["title"], "recap": s.get("recap", ""),
            "recapStale": False, "startedAt": changed - 1800000, "stateChangedAt": changed,
            "identityExact": True, "codexHome": "", "resumeCommand": resume_command(s["provider"], s["id"], cwd),
            "ternPane": pane,
        }

    def history_record(self, s: dict) -> dict:
        seen = int(time.time() * 1000) - s["ago"] * 60000
        cwd = str(self.home / "code" / s["folder"])
        user = [t for t in s["turns"] if t[0] == "user"]
        return {
            "provider": s["provider"], "sessionId": s["id"], "cwd": cwd, "windowTitle": s["title"],
            "lastPrompt": user[-1][2] if user else "", "host": "tern", "desktop": "", "lastState": "idle",
            "lastSeenAt": seen, "model": s["model"], "resumeCommand": resume_command(s["provider"], s["id"], cwd),
            "codexHome": "", "closedBy": s["closedBy"], "recent": self.turns(s, seen), "recap": s.get("recap", ""),
        }

    def save_world(self):
        write_json(self.work / "world.json", self.world)
        refresh(self.work)

    def set_aside(self):
        """Sets WAITS's sessions aside through the CLI, as Ctrl+Alt+B would, and ticks once so the
        passed check is back on you before the take starts."""
        cli = [PYTHON, str(SCRIPTS / "sterna_waiting.py")]
        ids = {s["title"]: s for s in SESSIONS}
        for title, args in WAITS:
            s = ids[title]
            subprocess.run([*cli, "add", "--session", s["id"], "--cwd", str(self.home / "code" / s["folder"]), *args],
                           env=self.env, capture_output=True, text=True, check=True)
        subprocess.run([*cli, "tick"], env=self.env, capture_output=True, text=True, check=True)

    def keep_fresh(self):
        while self.alive:
            with self.world_lock:
                refresh(self.work)
            time.sleep(4)

    def restored(self, sids: list[str]):
        """After a restore from the History tab: those sessions run again, each in its new pane."""
        self.wait_for_clients(sids)
        with self.world_lock:
            self.world["history"] = [r for r in self.world["history"] if r["sessionId"] not in sids]
            for s in HISTORY:
                if s["id"] in sids:
                    self.world["agents"].append(self.live_record({**s, "state": "idle", "ago": 0}))
            self.save_world()

    # Filming.

    def shoot(self):
        """Shoots the window about ten times a second for the whole take."""
        while self.filming:
            t = self.now()
            name = f"desktop-{len(self.frames):05d}"
            self.ctl("shot", name)
            self.frames.append({"t": t, "path": str(self.shots / f"{name}.png")})
            time.sleep(max(0, 0.1 - (self.now() - t) / 1000))

    def event(self, kind: str, **fields):
        self.events.append({"t": self.now(), "kind": kind, **fields})

    def caption(self, eyebrow: str, headline: str):
        self.event("caption", eyebrow=eyebrow, headline=headline)

    def cut(self, rect=None, scene="desktop", fill=None, wait=True):
        """A new framing: compose.py moves the camera over TRANSITION_MS, so the action waits."""
        fields = {"scene": scene}
        if rect:
            fields["rect"] = [round(v) for v in rect]
        if fill:
            fields["fill"] = fill
        self.event("scene", **fields)
        if wait:
            time.sleep(TRANSITION_MS / 1000)

    def key(self, chord: str, *caps: str):
        """A key the dashboard takes; compose.py draws `caps` as key caps."""
        self.event("key", keys=list(caps))
        time.sleep(0.12)
        self.ctl("key", chord)

    def command(self, name: str, *caps: str):
        """One of the plugin's keyed commands. `ctl key` reaches the focused element and not
        Tern's keymap, so the command bound to `caps` runs as its key would run it."""
        self.event("key", keys=list(caps))
        time.sleep(0.12)
        self.ctl("plugins", "run", f"plugin.sterna.{name}")

    def type(self, text: str, pause=0.11):
        for i, ch in enumerate(text):
            self.event("key", label=text[: i + 1])
            self.ctl("type", json.dumps(ch))
            time.sleep(pause)

    def glide(self, x: float, y: float, ms=500):
        x0, y0 = self.pointer
        steps = 12
        for i in range(1, steps + 1):
            k = i / steps
            e = 2 * k * k if k < 0.5 else 1 - (-2 * k + 2) ** 2 / 2
            at = (x0 + (x - x0) * e, y0 + (y - y0) * e)
            self.ctl("move", f"{at[0]:.1f}", f"{at[1]:.1f}")
            self.event("move", surface="desktop", x=round(at[0], 1), y=round(at[1], 1))
            time.sleep(ms / 1000 / steps)
        self.pointer = (x, y)

    def click(self):
        self.event("click", surface="desktop")
        self.ctl("click", f"{self.pointer[0]:.1f}", f"{self.pointer[1]:.1f}")

    def layout(self) -> list[dict]:
        """The window's elements and boxes, from a shot's layout JSON."""
        self.ctl("shot", "layout")
        return json.loads((self.shots / "layout.layout.json").read_text())["elements"]

    def find(self, pattern: str) -> list[float]:
        for e in self.layout():
            if e["visible"] and re.search(pattern, e["path"]) and e["rect"][2] > 0:
                return e["rect"]
        raise RuntimeError(f"no visible element matches {pattern}")

    def wait_shown(self, pattern: str, timeout=5.0):
        """Waits until an element matching `pattern` is on screen."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                return self.find(pattern)
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
            time.sleep(0.1)

    def dashboard(self) -> list[float]:
        """The dashboard's bounds: it opens beside the focused pane, at whatever width that leaves,
        and its placement runs on a timer after it opens, so it is read once it stops moving."""
        pattern = r"div\.tv-cover>div\.sf-region\.sf-main[.a-z-]*$"
        rect = self.wait_shown(pattern)
        while True:
            time.sleep(0.25)
            settled, rect = rect, self.wait_shown(pattern)
            if rect == settled:
                return rect

    def dashboard_top(self, height=440) -> tuple:
        x, y, w, _ = self.dashboard()
        return (x - 24, y - 10, w + 36, height)

    def film(self):
        """Read and switch sessions in the sidebar, then open, search and restore in the dashboard."""
        exited = min(HISTORY, key=lambda s: s["ago"])["id"]

        self.tern("focus", str(self.panes[SESSIONS[1]["id"]][1]))
        time.sleep(2.5)
        self.filming = True
        shooter = threading.Thread(target=self.shoot)
        shooter.start()
        try:
            self.cut(scene="wide", wait=False)
            self.caption("Session sidebar", "Keep your agents beside your work.")
            time.sleep(1.1)
            self.command("sidebar", "Ctrl", "Alt", "E")
            self.wait_shown(r"button\.rail-row\.rail-selected$")
            time.sleep(0.9)
            self.cut((365, 40, 1135, 624))
            time.sleep(1.6)

            # The focused pane is the omp session waiting for design review.
            self.caption("Session sidebar", "See what omp is waiting for.")
            self.wait_shown(r"div\.rail-line\.rail-wait$")
            self.cut((900, 35, 600, 295))
            time.sleep(2.4)

            self.caption("Session sidebar", "Read the recap before you switch.")
            rows = [e["rect"] for e in self.layout()
                    if e["visible"] and re.search(r"button\.rail-row[^>]*$", e["path"])]
            # The third row, in beacon, is the blocked webhook review.
            x, y, w, h = rows[2]
            self.cut((795, 245, 705, 380))
            self.glide(x + w * 0.35, y + h / 2)
            time.sleep(3.2)
            self.caption("Session sidebar", "Click to jump to the question.")
            self.click()
            self.glide(940, 600, 300)
            self.event("hide", surface="desktop")
            if self.ctl("state")["focused"]["id"] != self.tabs["beacon"]:
                raise RuntimeError("The sidebar did not focus the webhook review")
            # The question's picker and, beside it, the sidebar's recap of the newly focused session.
            self.cut((150, 35, 1350, 650))
            time.sleep(3.6)
            self.cut()
            self.command("sidebar", "Ctrl", "Alt", "E")
            time.sleep(0.8)

            self.caption("Widget bar", "Your limits, at a glance.")
            widgets = sorted((e["rect"] for e in self.layout() if e["visible"]
                              and re.search(r"div\.wg-row>div\.wg\.carded[.a-z-]*$", e["path"])), key=lambda r: r[0])
            # Claude's usage ring leads; the agent counts are the fourth widget.
            usage, agents = widgets[0], widgets[3]
            # As wide as the widgets, as tall as the card's shape allows, resting on the window's bottom edge.
            width = agents[0] + agents[2] + 160
            self.cut((0, self.size[1] - 4 - 0.46 * width, width, 0.46 * width))
            self.pointer = (usage[0] + 260, usage[1] - 80)
            self.glide(usage[0] + usage[2] / 2, usage[1] + usage[3] / 2, 600)
            time.sleep(2.2)
            self.caption("Widget bar", "Who needs you, at a glance.")
            self.glide(agents[0] + agents[2] / 2, agents[1] + agents[3] / 2, 500)
            time.sleep(1.8)
            self.caption("Agents", "Click for every session.")
            self.click()
            self.event("hide", surface="desktop")
            # Pull back while the dashboard opens beside the pane, then frame it once it settles.
            self.cut()
            self.cut(self.dashboard_top())
            time.sleep(1.4)
            self.caption("Agents", "Find any session by typing.")
            self.type("timeout", 0.09)
            time.sleep(1.2)
            # With a query typed, Space is part of it; Esc clears the query and keeps the selection.
            self.caption("Agents", "Peek at where it left off.")
            self.key("Escape", "Esc")
            time.sleep(0.7)
            self.key("Space", "Space")
            selected = self.wait_shown(r"sf-list-slot>div\.sf\.sf-item\.sel$")
            time.sleep(0.4)
            said = [e["rect"] for e in self.layout() if e["visible"]
                    and re.search(r"sf-scroll-view[^>]*>div\.sf\.sf-message[.a-z-]*$", e["path"])]
            bottom = max(r[1] + r[3] for r in said)
            x, _, w, _ = self.dashboard()
            self.cut((x - 24, selected[1] - 40, w + 36, bottom - selected[1] + 60))
            time.sleep(2.8)
            self.caption("Agents", "Jump to Claude Code.")
            self.cut()
            self.key("Enter", "Enter")
            time.sleep(0.6)
            self.cut((0, 0, 970, 380))
            time.sleep(2.4)

            self.caption("Waiting", "See why you set a session aside.")
            self.command("waiting", "Ctrl", "Alt", "W")
            self.cut(self.dashboard_top())
            time.sleep(1.8)
            # The first row is the one back on you: its check passed while you were away.
            self.caption("Waiting", "Find out what changed.")
            self.key("Space", "Space")
            time.sleep(2.6)
            self.key("Space", "Space")
            time.sleep(0.4)

            self.caption("Usage", "No surprise limits.")
            self.command("usage", "Ctrl", "Alt", "P")
            dash = self.dashboard_top()
            self.cut(dash)
            time.sleep(2.2)

            self.caption("Settings", "Every option, one search away.")
            # The status bar's Settings segment, its rightmost clickable one.
            x, y, w, h = max((e["rect"] for e in self.layout() if e["visible"]
                              and re.search(r"sf-st-r>div\.sf\.sf-seg\.sf-act[.a-z-]*$", e["path"])), key=lambda r: r[0])
            self.cut((dash[0], y - 380, dash[2], 420))
            self.pointer = (x + w / 2 - 180, y + h / 2 - 170)
            self.glide(x + w / 2, y + h / 2, 600)
            time.sleep(0.25)
            self.click()
            # The keyboard takes over: the pointer goes, and Tern's real one leaves the window's
            # content, whose hover shows a drag handle.
            self.event("hide", surface="desktop")
            self.ctl("move", "4", str(self.size[1] - 4))
            prefs = self.wait_shown(r"sf-prefs\.sf-act\.sf-window$")
            # The search field and the first matches, not the empty lower half.
            self.cut((prefs[0] - 10, prefs[1] - 10, prefs[2] + 20, prefs[3] * 0.62))
            self.type("combined")
            time.sleep(0.9)
            self.key("ArrowDown", "↓")
            time.sleep(0.5)
            self.key("Space", "Space")
            time.sleep(1.4)
            self.key("Escape", "Esc")
            time.sleep(0.3)
            self.key("Escape", "Esc")
            time.sleep(0.6)

            self.caption("History", "Closed one by mistake? Bring it back.")
            self.command("history", "Ctrl", "Alt", "H")
            self.cut(self.dashboard_top())
            time.sleep(1.6)
            # Pull back first: the restored session opens in a tab of its own.
            self.cut()
            self.key("Enter", "Enter")
            self.restored([exited])
            time.sleep(1.2)

            self.caption("Sterna for Tern", "Pick up where you left off.")
            self.cut(scene="wide")
            time.sleep(2.6)
        finally:
            self.filming = False
            shooter.join()
        self.write_timeline()

    def write_timeline(self, **extra):
        """WORK/timeline.json for film/compose.py; `extra` adds keys after the transition."""
        write_json(self.work / "timeline.json", {
            "transitionMs": TRANSITION_MS,
            **extra,
            "devices": [{"surface": "desktop", "kind": "display", "size": list(self.size)}],
            "frames": {"desktop": self.frames},
            "events": self.events,
        })
        seconds = (self.now() - self.events[0]["t"]) / 1000
        print(f"{len(self.frames)} frames over {seconds:.1f} s -> {self.work / 'timeline.json'}")

    def run(self):
        self.prepare()
        self.alive = True
        try:
            self.start()
            self.build_workspace()
            self.set_aside()
            threading.Thread(target=self.keep_fresh, daemon=True).start()
            self.film()
        finally:
            self.alive = False
            self.filming = False
            try:
                self.ctl("quit")
            except Exception:
                pass
            self.stop()

    def stop(self):
        """Stops the window, the daemon (which detaches), everything still running in its panes and
        anything else it started, such as a dialog."""
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        mine = str(self.work)
        sockets = {f"TERN_PANE_SOCKET={self.daemon_sock}", f"TERN_DAEMON_SOCKET={self.daemon_sock}"}
        # `uv run film/take_tern.py WORK` names WORK too.
        spare = set(process_chain(os.getpid()))
        for proc in Path("/proc").iterdir():
            if not proc.name.isdigit() or int(proc.name) in spare:
                continue
            try:
                args = (proc / "cmdline").read_bytes().decode(errors="replace").split("\0")
                env = (proc / "environ").read_bytes().decode(errors="replace").split("\0")
            except OSError:
                continue
            if any(a == mine or a.startswith(mine + "/") for a in args) or sockets.intersection(env):
                try:
                    os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    pass


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refresh"]:
        refresh(Path(sys.argv[2]))
    else:
        Take(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/sterna-film-tern").resolve()).run()
