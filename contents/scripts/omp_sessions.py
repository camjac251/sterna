"""Read-only access to what omp keeps of its sessions: the names and tails of
transcripts and the tables of history.db. Callers judge the rows."""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO


def session_files(sessions: Path) -> Iterator[tuple[str, str]]:
    """(session id, path) of every root transcript (`<time>_<id>.jsonl`) under
    `sessions`, in glob order, without a Path per file: there can be thousands."""
    for folder in sessions.glob("*"):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        prefix = str(folder) + os.sep
        for name in names:
            if "_" in name and (name.lower() if os.name == "nt" else name).endswith(".jsonl"):
                yield name[:-len(".jsonl")].partition("_")[2], prefix + name


def lines_backward(file: BinaryIO, size: int, chunk: int = 64 * 1024) -> Iterator[bytes]:
    """The lines of `file`'s first `size` bytes, last first. The tail is read
    in chunks that grow fourfold, so a reader that stops early reads only
    what it needs."""
    end, window, cut = size, chunk, b""
    while end:
        start = max(0, size - window)
        file.seek(start)
        lines = (file.read(end - start) + cut).split(b"\n")
        cut = lines.pop(0) if start else b""  # the first may be cut
        yield from reversed(lines)
        end, window = start, window * 4


@contextmanager
def history_db(db: Path) -> Iterator[sqlite3.Connection]:
    """history.db, opened read-only; raises sqlite3.Error."""
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.5)
    try:
        yield con
    finally:
        con.close()


def recap_rows(con: sqlite3.Connection, ids: list[str]) -> sqlite3.Cursor:
    """(session id, recap, created_at) of every recap of `ids`, oldest first,
    so the newest recap of each session wins; `id` orders recaps written
    within one second."""
    return con.execute(
        "SELECT session_id, recap, created_at FROM session_recaps"
        f" WHERE session_id IN ({','.join('?' * len(ids))}) ORDER BY created_at, id",
        ids,
    )


def title_rows(con: sqlite3.Connection, ids: list[str] | None = None) -> sqlite3.Cursor:
    """(session id, title) of `ids`, or of every session without them."""
    if ids is None:
        return con.execute("SELECT session_id, title FROM session_titles")
    return con.execute(
        f"SELECT session_id, title FROM session_titles WHERE session_id IN ({','.join('?' * len(ids))})", ids
    )
