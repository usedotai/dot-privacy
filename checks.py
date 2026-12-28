"""Offline regression tests. No real Claude app, settings, credentials or network."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

FILE = Path(__file__).with_name("dot-privacy")
api = runpy.run_path(str(FILE))
guard = api["Refused"]
keys = api["KEYS"]
main = api["main"]


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.file = self.folder / "settings.json"
        self.receipt = self.folder / api["UNDO"]
        self.env = patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.folder)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.dump = redirect_stdout(io.StringIO())
        self.dump.__enter__()
        self.addCleanup(self.dump.__exit__, None, None, None)

    def test_roundtrip(self):
        seed = {"env": {keys[0]: "1", keys[1]: "0", "TOKEN": "unrelated"},
                "permissions": {"deny": ["Bash"]}, "language": "French"}
        self.file.write_text(json.dumps(seed))
        main(["protect"])
        state = self.receipt.read_text()
        self.assertNotIn("unrelated", state)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.receipt.stat().st_mode & 0o777, 0o600)
        main(["protect"])
        self.assertEqual(self.receipt.read_text(), state)
        data = json.loads(self.file.read_text())
        self.assertTrue(all(data["env"][k] == "1" for k in keys))
        data["other"] = 42
        self.file.write_text(json.dumps(data))
        main(["restore"])
        self.assertEqual(json.loads(self.file.read_text()), dict(seed, other=42))
        self.assertFalse(self.receipt.exists())
        main(["restore"])

    def test_clean(self):
        main(["protect"])
        main(["restore"])
        self.assertFalse(self.file.exists())

    def test_previous_empty_env(self):
        self.file.write_text('{"env": {}}')
        main(["protect"])
        main(["restore"])
        self.assertEqual(json.loads(self.file.read_text()), {"env": {}})

    def test_all_preexisting(self):
        self.file.write_text(json.dumps({"env": dict.fromkeys(keys, "1")}))
        main(["protect"])
        self.assertFalse(self.receipt.exists())

    def test_conflict(self):
        main(["protect"])
        data = json.loads(self.file.read_text())
        data["env"][keys[2]] = "0"
        self.file.write_text(json.dumps(data))
        with self.assertRaises(guard):
            main(["restore"])
        self.assertTrue(self.receipt.exists())
        self.assertEqual(json.loads(self.file.read_text()), data)

    def test_invalid(self):
        for raw in ['{"env":1}', '{"x":1,"x":1}', '{"env":{"DISABLE_TELEMETRY":null}}',
                    '{"env":{"DISABLE_ERROR_REPORTING":"other"}}', '[1]', '{bad']:
            self.file.write_text(raw)
            with self.assertRaises((guard, ValueError)):
                main(["protect"])
            self.assertEqual(self.file.read_text(), raw)
            self.assertFalse(self.receipt.exists())

    def test_links(self):
        other = self.folder / "unrelated.json"
        other.write_text("{}")
        self.file.symlink_to(other)
        with self.assertRaises(guard):
            main(["protect"])
        self.file.unlink()
        os.link(other, self.file)
        with self.assertRaises(guard):
            main(["protect"])
        self.assertEqual(other.read_text(), "{}")

    def test_invalid_undo(self):
        self.receipt.write_text('{"had_file":true, "had_env":false,"prior":{"TOKEN":null}}')
        with self.assertRaises(guard):
            main(["restore"])

    def test_settings_conflict(self):
        self.file.write_text('{"theme":"user-edited"}')
        with self.assertRaises(guard):
            api["replace"](self.file, b'{}', {"env": {}})
        self.assertEqual(json.loads(self.file.read_text()), {"theme": "user-edited"})

    def test_status(self):
        with patch.dict(main.__globals__, {"processes": lambda: {}}):
            main(["status"])
        self.assertFalse(self.file.exists())

    def test_quit_success(self):
        calls = []
        running = {"42": ("desktop", ("t",))}
        cli = {"88": ("cli", ("t",))}
        seq = iter([running, cli, cli])
        with patch.dict(main.__globals__, {"processes": lambda: next(seq),
                        "request_quit": lambda: calls.append(1)}), patch("time.sleep"):
            main(["lock"])
        self.assertEqual(calls, [1])

    def test_remaining_helper_is_failure(self):
        calls = []
        with patch.dict(main.__globals__, {"processes": lambda: {"39": ("helper", ("t",))},
                        "request_quit": lambda: calls.append(1)}), patch("time.monotonic", side_effect=[0, 40]):
            with self.assertRaises(guard):
                main(["lock"])
        self.assertEqual(calls, [1])

    def test_incomplete_first_write(self):
        main(["protect"])
        self.file.unlink()
        main(["restore"])
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.file.exists())

    def test_invalid_port(self):
        for port in [-1, 0, 80, 99999]:
            with self.assertRaises(guard):
                api["loopback_policy"](port)

    def test_parser(self):
        h = ",interface,state,bytes_in,bytes_out,\nClaude Helper.42,,,0,0,\n"
        def snap(i):
            return (h + "tcp4 10.1.2.3:111<->1.1.1.1:443,en0,Established,10,%s,\n" % i +
                    "tcp4 127.0.0.1:111<->127.0.0.1:2050,lo0,Established,10,75,\n")
        frames = list(api["snapshots"](snap(8) + snap(18) + snap(4), {"42"}))
        totals, resets = api["changes"](frames)
        self.assertEqual(list(totals.values()), [[0, 10]])
        self.assertEqual(resets, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
