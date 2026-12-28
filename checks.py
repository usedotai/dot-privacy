"""Offline regression tests. No real Claude app, settings, credentials or network."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

FILE = Path(__file__).with_name("dot-privacy")
api = runpy.run_path(str(FILE))
guard = api["Refused"]
keys = api["KEYS"]
main = api["main"]


@unittest.skipIf(sys.platform == "win32", "posix preferences")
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

    @unittest.skipUnless(sys.platform == "darwin", "mac only")
    def test_quit_success(self):
        calls = []
        running = {"42": ("desktop", ("t",))}
        cli = {"88": ("cli", ("t",))}
        seq = iter([running, cli, cli])
        with patch.dict(main.__globals__, {"processes": lambda: next(seq),
                        "request_quit": lambda: calls.append(1)}), patch("time.sleep"):
            main(["lock"])
        self.assertEqual(calls, [1])

    @unittest.skipUnless(sys.platform == "darwin", "mac only")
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


class DesktopTests(unittest.TestCase):
    def test_roundtrip(self):
        for raw in (b"", b"# user", b"127.0.0.1 localhost\r\n", b"# \xfe\n"):
            with tempfile.TemporaryFile(buffering=0) as f:
                f.write(raw)
                marked = api["apply_block"](f, raw, True)
                self.assertEqual(api["apply_block"](f, marked, True), marked)
                self.assertEqual(api["apply_block"](f, marked, False), raw)
                self.assertEqual(api["apply_block"](f, raw, False), raw)
                self.assertEqual(api["snapshot"](f), raw)

    def test_no_conflicts(self):
        block = api["host_block"]()
        intake = api["INTAKE"][0].upper().encode()
        for raw in (block + b"# other", block * 2, block[:-3], b"1.2.3.4 " + intake + b"."):
            with self.assertRaises(guard):
                api["installed"](raw)
        self.assertFalse(api["installed"](b"# " + intake))

    def test_concurrent(self):
        with tempfile.TemporaryFile(buffering=0) as f:
            f.write(b"another program")
            with self.assertRaises(guard):
                api["apply_block"](f, b"stale", True)
            self.assertEqual(api["snapshot"](f), b"another program")

    def test_scope(self):
        self.assertEqual(len(set(api["INTAKE"])), 7)
        for host in api["INTAKE"]:
            self.assertTrue(host.startswith("browser-intake-"))
            self.assertEqual(api["host_block"]().count(host.encode()), 2)
        for host in api["CONTROL"]:
            self.assertNotIn(host.encode(), api["host_block"]())

    def test_mixed_dns_is_failure(self):
        for answers in (set(), {"::", "1.1.1.1"}, {"127.0.0.1"}):
            with patch.dict(main.__globals__, {"lookup": lambda h: answers}), redirect_stdout(io.StringIO()):
                with self.assertRaises(guard):
                    main(["desktop", "check"])

    @unittest.skipIf(sys.platform == "win32", "posix fixture ownership")
    def test_rollback_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hosts"
            path.write_bytes(b"original")
            info = path.stat()
            with patch.dict(main.__globals__, {"system_hosts": lambda: path,
                            "verify": lambda: 1 / 0}), patch("os.getuid", return_value=0), \
                    patch("pathlib.Path.lstat", return_value=type("Owned", (), dict(
                        st_mode=info.st_mode, st_nlink=1, st_uid=0,
                        st_dev=info.st_dev, st_ino=info.st_ino))()), redirect_stdout(io.StringIO()):
                with self.assertRaises(ZeroDivisionError):
                    main(["desktop", "test"])
            self.assertEqual(path.read_bytes(), b"original")

    def test_windows_launcher(self):
        with patch("sys.platform", "win32"), patch("pathlib.Path.is_file", return_value=True), \
                patch("subprocess.call", return_value=0) as run, self.assertRaises(SystemExit):
            main(["code", "--version"])
        self.assertTrue(all(run.call_args.kwargs["env"][k] == "1" for k in keys))
        self.assertEqual(run.call_args.args[0][-1], "--version")

    @unittest.skipIf(sys.platform == "win32", "posix executable")
    def test_session(self):
        with patch("shutil.which", return_value=str(FILE.resolve())), patch("os.execve") as run:
            main(["code", "--version"])
            command, args, env = run.call_args.args
            self.assertEqual(args, [command, "--version"])
            self.assertTrue(all(env[k] == "1" for k in keys))


if __name__ == "__main__":
    unittest.main(verbosity=2)
