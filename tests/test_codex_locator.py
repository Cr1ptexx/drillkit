import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from drillkit.codex_locator import GenerationError, codex_executable


class LocatorTests(unittest.TestCase):
    def test_path_has_priority(self):
        with patch.dict(os.environ, {}, clear=True), patch("drillkit.codex_locator.shutil.which", return_value="installed-codex"):
            self.assertEqual(codex_executable(), "installed-codex")

    def test_desktop_install_without_path_picks_newest(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            root = home / "AppData" / "Local" / "OpenAI" / "Codex" / "bin"
            old = root / "old-version" / "codex.exe"
            new = root / "new-version" / "codex.exe"
            for path, timestamp in [(old, 100), (new, 200)]:
                path.parent.mkdir(parents=True)
                path.write_bytes(b"test executable")
                os.utime(path, (timestamp, timestamp))
            with patch.dict(os.environ, {}, clear=True), patch("drillkit.codex_locator.shutil.which", return_value=None), patch("drillkit.codex_locator.Path.home", return_value=home):
                self.assertEqual(codex_executable(), str(new.resolve()))

    def test_quoted_override_and_invalid_override(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / "codex.exe"
            executable.write_bytes(b"test")
            with patch.dict(os.environ, {"CODEX_BIN": f'"{executable}"'}, clear=True):
                self.assertEqual(codex_executable(), str(executable.resolve()))
            with patch.dict(os.environ, {"CODEX_BIN": "missing-file"}, clear=True), patch("drillkit.codex_locator.shutil.which", return_value=None):
                with self.assertRaisesRegex(GenerationError, "CODEX_BIN"):
                    codex_executable()

    def test_missing_install_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {}, clear=True), patch("drillkit.codex_locator.shutil.which", return_value=None), patch("drillkit.codex_locator.Path.home", return_value=Path(folder)):
                with self.assertRaisesRegex(GenerationError, "CODEX_BIN"):
                    codex_executable()


if __name__ == "__main__":
    unittest.main()
