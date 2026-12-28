"""Offline checks for settings edits. Never uses the active Claude profile."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/privacy/scripts/privacy.py"
NAME = "privacy@dot-privacy"
FIRST, SECOND = "DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING"


class SettingsTest(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name).resolve()
        self.file = self.root / "settings.json"
        self.receipt = self.root / "dot-privacy-v1.json"
        self.data = {"enabledPlugins": {NAME: True}, "model": "default",
                     "permissions": {"deny": ["Bash"]}, "language": "日本語"}
        self.save()

    def save(self):
        self.file.write_text(json.dumps(self.data))
        self.file.chmod(0o600)

    def invoke(self, action="hook", success=True):
        result = subprocess.run(["/usr/bin/python3", "-I", "-B", SCRIPT, action],
                                env={"HOME": str(self.root), "CLAUDE_CONFIG_DIR": str(self.root)},
                                input="{}", capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def disable(self):
        x = json.loads(self.file.read_text())
        x["enabledPlugins"][NAME] = False
        self.file.write_text(json.dumps(x))

    def test_roundtrip(self):
        self.invoke()
        self.assertEqual(json.loads(self.file.read_text()),
                         dict(self.data, env={FIRST: "1", SECOND: "1"}))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        stamp = self.file.stat().st_mtime_ns
        self.invoke()
        self.assertEqual(stamp, self.file.stat().st_mtime_ns)
        self.invoke("restore", False)
        self.disable()
        self.invoke("restore")
        self.data["enabledPlugins"][NAME] = False
        self.assertEqual(self.data, json.loads(self.file.read_text()))
        self.assertFalse(self.receipt.exists())

    def test_preserve_existing(self):
        self.data["env"] = {FIRST: "0", SECOND: "", "OTHER": "private_fixture"}
        self.save()
        out = self.invoke()
        self.assertNotIn("private_fixture", out + self.receipt.read_text())
        self.assertEqual(json.loads(self.file.read_text())["env"][FIRST], "0")
        self.disable()
        self.invoke("restore")
        self.assertEqual(json.loads(self.file.read_text())["env"], self.data["env"])

    def test_later_manual_changes_survive(self):
        self.invoke()
        self.disable()
        data = json.loads(self.file.read_text())
        data["env"][FIRST] = "custom"
        data["language"] = "English"
        self.file.write_text(json.dumps(data))
        self.invoke("restore")
        after = json.loads(self.file.read_text())
        self.assertEqual(after["env"], {FIRST: "custom"})
        self.assertEqual(after["language"], "English")

    def test_project_only(self):
        self.data.pop("enabledPlugins")
        self.save()
        before = self.file.read_bytes()
        self.invoke()
        self.assertEqual(before, self.file.read_bytes())
        self.assertFalse(self.receipt.exists())

    def test_invalid_or_duplicate_json(self):
        for raw in ('{', '{"env":{},"env":{}}', '{"env":null}', '{"env":{"x":NaN}}'):
            self.file.write_text(raw)
            self.invoke("apply", False)
            self.assertEqual(raw, self.file.read_text())
            self.assertFalse(self.receipt.exists())

    def test_linked_files(self):
        other = self.root / "linked"
        self.file.rename(other)
        self.file.symlink_to(other)
        self.invoke("apply", False)
        self.assertEqual(json.loads(other.read_text()), self.data)
        self.file.unlink()
        os.link(other, self.file)
        self.invoke("apply", False)
        self.assertEqual(json.loads(other.read_text()), self.data)

    def test_reject_unsafe_restore_record(self):
        self.receipt.write_text('{"had_env":false,"prior":{"UNRELATED":"missing"}}')
        self.invoke("apply", False)
        self.assertEqual(json.loads(self.file.read_text()), self.data)

    def test_restore_when_already_opted_out(self):
        self.data["env"] = {FIRST: "already", SECOND: "1"}
        self.save()
        self.invoke()
        self.assertFalse(self.receipt.exists())
        self.disable()
        self.invoke("restore")
        self.assertEqual(json.loads(self.file.read_text())["env"], self.data["env"])


if __name__ == "__main__":
    unittest.main()
