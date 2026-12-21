"""Runs QML scenarios in the Qt 6 qml tool, offscreen."""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

QML = shutil.which("qml6") or shutil.which("qml") or "/usr/lib/qt6/bin/qml"


def run_qml(case: unittest.TestCase, root: Path, source: str, expect: str, timeout: float = 15,
            env: dict[str, str] | None = None) -> None:
    """Writes `source` to `root`/test.qml and runs it offscreen in `env` (the
    test's own environment by default); `case` fails unless it exits 0 having
    logged `expect`."""
    (root / "test.qml").write_text(source)
    result = subprocess.run([QML, str(root / "test.qml")],
                            env=dict(os.environ if env is None else env, QT_QPA_PLATFORM="offscreen",
                                     QT_FORCE_STDERR_LOGGING="1", QT_LOGGING_TO_CONSOLE="1"),
                            capture_output=True, text=True, timeout=timeout)
    output = result.stdout + result.stderr
    case.assertEqual(result.returncode, 0, output)
    case.assertIn(expect, output)
