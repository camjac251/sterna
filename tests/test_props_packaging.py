from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hypothesis import example, settings
from props import fixes, given, st


class PackagedExtensionProperties(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("cmake") is None:
            raise unittest.SkipTest("building the real Plasma package requires CMake and Qt6 development files")
        cls.scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.scratch.cleanup)
        cls.root = Path(cls.scratch.name)
        build = cls.root / "build"
        source = Path(__file__).resolve().parents[1]
        configured = subprocess.run(["cmake", "-S", str(source), "-B", str(build)],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        diagnostics = (configured.stdout + configured.stderr).lower()
        if configured.returncode and "qt6" in diagnostics and any(
                phrase in diagnostics for phrase in ("could not find", "not found", "not been found", "not installed")):
            raise unittest.SkipTest("building the real Plasma package requires Qt6 development files")
        if configured.returncode:
            raise AssertionError(configured.stdout + configured.stderr)
        built = subprocess.run(["cmake", "--build", str(build), "--target", "package", "--parallel", "2"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)
        cls.package = build / "package"

    @fixes("e286d86")
    @settings(derandomize=True, database=None, deadline=None, max_examples=8)
    @example(name="Unicode é and spaces")
    @example(name="--option-looking-name")
    @given(name=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _-é", min_size=1, max_size=25).map(str.strip).filter(bool))
    def test_built_package_extension_still_installs_and_runs_after_relocation(self, name):
        # One real CMake package build per test, not per generated example.
        # Move the output itself: no source-tree fixture can hide missing files.
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            relocated = home / ("installed-" + name)
            self.package.rename(relocated)
            try:
                environment = {**os.environ, "HOME": str(home), "USERPROFILE": str(home),
                               "XDG_CONFIG_HOME": str(home / "config"), "XDG_STATE_HOME": str(home / "state"),
                               "OMP_AGENT_DIR": str(home / "omp/agent"), "PI_CODING_AGENT_DIR": str(home / "omp/agent"),
                               "PYTHONUTF8": "1"}
                result = subprocess.run([sys.executable, str(relocated / "contents/scripts/install_integration.py"), "--omp-extension"],
                                        cwd=home, env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                link = home / "omp/agent/extensions/sterna-waitingfor.ts"
                if sys.platform == "win32":
                    # Loader file on Windows; the shipped source must still be
                    # the copy beside this installer, not the source checkout.
                    self.assertIn((relocated / "omp-extension/waitingfor.ts").as_uri(), link.read_text(encoding="utf-8"))
                    extension = relocated / "omp-extension/waitingfor.ts"
                else:
                    extension = link.resolve(strict=True)
                    self.assertTrue(extension.is_relative_to(relocated))
                menu = subprocess.run([sys.executable, str(extension.parent.parent / "contents/scripts/sterna_waiting.py"), "menu"],
                                      cwd=home, env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
                self.assertEqual(menu.returncode, 0, menu.stdout + menu.stderr)
                answer = json.loads(menu.stdout)
                self.assertTrue(answer["ok"])
                self.assertTrue(any("session" in item["targets"] for item in answer["items"]))
            finally:
                relocated.rename(self.package)


if __name__ == "__main__":
    unittest.main()
