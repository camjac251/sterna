"""Seed native Codex rollouts for the film's network-isolated panes."""

import json
import shutil
import time
from itertools import groupby
from pathlib import Path


def _rollout(root: Path, cwd: Path, session: dict) -> None:
    when = time.gmtime(time.time() - session["ago"] * 60)
    day = root / "sessions" / time.strftime("%Y/%m/%d", when)
    day.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", when)
    path = day / f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S', when)}-{session['id']}.jsonl"
    with path.open("w") as out:
        def record(kind: str, **payload):
            print(json.dumps({"timestamp": stamp, "type": kind, "payload": payload}), file=out)

        record("session_meta", id=session["id"], timestamp=stamp, cwd=str(cwd),
               originator="sterna-film", cli_version="film", source="cli", model_provider="film")
        # On resume Codex folds all but the last assistant message of a turn.
        for role, parts in groupby(session["turns"], key=lambda part: part[0]):
            message = "\n\n".join(f"*{text}*" if kind == "tools" else text for _, kind, text in parts)
            record("event_msg", type="user_message" if role == "user" else "agent_message", message=message)


def prepare(home: Path, sessions: list[dict]) -> tuple[dict[str, str], list[str]]:
    codex = shutil.which("codex")
    if not codex:
        raise SystemExit("The Tern take needs the standalone Codex CLI on PATH")

    # Keep Codex away from the usage widget's synthetic ~/.codex/auth.json.
    root = home / ".codex-film"
    tmp = root / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    offline = "http://127.0.0.1:1"
    with (root / "config.toml").open("w") as config:
        config.write(f"""model = {json.dumps(sessions[0]['model'])}
model_provider = "film"
check_for_update_on_startup = false
sandbox_mode = "read-only"
analytics.enabled = false
feedback.enabled = false
features.plugins = false
features.apps = false

[model_providers.film]
name = "Film"
base_url = "{offline}/v1"
wire_api = "responses"
requires_openai_auth = false
""")
        for folder in sorted({s["folder"] for s in sessions}):
            project = json.dumps(str(home / "code" / folder))
            config.write(f'\n[projects.{project}]\ntrust_level = "trusted"\n')
    for session in sessions:
        _rollout(root, home / "code" / session["folder"], session)

    # Codex refuses helper binaries beneath TMPDIR. Keep its temporary files
    # below the profile, and route background GitHub lookups to closed loopback.
    env = {"CODEX_HOME": str(root), "TMPDIR": str(tmp), "HTTPS_PROXY": offline, "NO_PROXY": "127.0.0.1,localhost"}
    return env, [str(Path(codex).resolve()), "resume", "--no-daemon"]
