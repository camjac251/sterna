"""Seed Claude Code's native --resume files in the take's offline sandbox."""

import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4


def _transcript(home: Path, cwd: str, session: dict) -> None:
    directory = home / ".claude/projects" / re.sub(r"[^a-zA-Z0-9]", "-", cwd)
    directory.mkdir(parents=True, exist_ok=True)
    sid = session["id"]
    turns = session["turns"]
    end = datetime.now(timezone.utc) - timedelta(minutes=session["ago"])
    parent = None
    with (directory / f"{sid}.jsonl").open("w") as stream:
        for i, (role, _kind, text) in enumerate(turns):
            at = end - timedelta(seconds=40 * (len(turns) - i - 1))
            uid = uuid4()
            if role == "user":
                message = {"role": role, "content": text}
            else:
                message = {"role": role, "type": "message", "id": f"msg_{uid.hex}", "model": session["model"],
                           "content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}
            print(json.dumps({"type": role, "sessionId": sid, "cwd": cwd, "uuid": str(uid), "parentUuid": parent,
                              "timestamp": at.isoformat(timespec="milliseconds"), "message": message}), file=stream)
            parent = str(uid)
        print(json.dumps({"type": "custom-title", "sessionId": sid, "customTitle": session["title"]}), file=stream)


def prepare(home: Path, sessions: list[dict]) -> tuple[dict[str, str], list[str]]:
    executable = shutil.which("claude")
    if not executable:
        raise FileNotFoundError("claude isn't on PATH")
    projects = {}
    for session in sessions:
        cwd = str(home / "code" / session["folder"])
        projects[cwd] = {"hasTrustDialogAccepted": True}
        _transcript(home, cwd, session)

    # --bare skips the keychain, but interactive startup still asks about a new
    # API key and tries to install the official plugin marketplace independently.
    dummy = "offline"
    (home / ".claude.json").write_text(json.dumps({
        "hasCompletedOnboarding": True, "projects": projects,
        "customApiKeyResponses": {"approved": [dummy], "rejected": []},
    }))
    env = {
        "ANTHROPIC_API_KEY": dummy,
        "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # Concurrent first launches otherwise mistake each other's pending
        # fullscreen startup for a crash and show a renderer warning.
        "CLAUDE_CODE_NO_FLICKER": "1",
        "CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL": "1",
    }
    return env, [str(Path(executable).absolute()), "--bare", "--model", sessions[0]["model"], "--resume"]
