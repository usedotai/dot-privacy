"""Smoke test a real local Claude Code binary with isolated settings and a fake model."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import uuid

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "plugins/privacy/scripts/privacy.py"
PLUGIN = "privacy@dot-privacy"
FLAGS = ("DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING")


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_body(self, mime, body):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/v1/messages":
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length", 0))
        if not 0 < n <= 2000000:
            self.send_error(400)
            return
        req = json.loads(self.rfile.read(n))
        messages = req.get("messages", [])
        result = any(isinstance(block, dict) and block.get("type") == "tool_result"
                     and self.server.proof in json.dumps(block)
                     for message in messages if message.get("role") == "user"
                     for block in message.get("content", []))
        turn = sum(m.get("role") == "assistant" for m in messages)
        call = not result and not turn
        if result:
            self.server.reads += 1
        self.server.requests += 1
        action = {"file_path": str(self.server.fixture)}
        answer = "DOT_LOCAL_READ_OK" if result else "NO_READ"
        block = (dict(type="tool_use", name="Read", id="toolu_test_fixture", input={})
                 if call else dict(type="text", text=""))
        delta = (dict(type="input_json_delta", partial_json=json.dumps(action))
                 if call else dict(type="text_delta", text=answer))
        base = dict(id="msg_test_" + uuid.uuid4().hex, type="message", role="assistant",
                    model=req["model"], content=[], stop_reason=None, stop_sequence=None,
                    usage=dict(input_tokens=42, output_tokens=1))
        stop = "tool_use" if call else "end_turn"
        if not req.get("stream"):
            block.update(dict(input=action) if call else dict(text=answer))
            base.update(content=[block], stop_reason=stop)
            self.send_body("application/json", json.dumps(base).encode())
            return
        events = [
            dict(type="message_start", message=base),
            dict(type="content_block_start", index=0, content_block=block),
            dict(type="content_block_delta", index=0, delta=delta),
            dict(type="content_block_stop", index=0),
            dict(type="message_delta", delta=dict(stop_reason=stop, stop_sequence=None),
                 usage=dict(output_tokens=9)),
            dict(type="message_stop")]
        body = "".join("event: %s\ndata: %s\n\n" % (e["type"], json.dumps(e)) for e in events)
        self.send_body("text/event-stream", body.encode())


def test(binary, server):
    with tempfile.TemporaryDirectory(prefix="dot private test ") as d:
        home = Path(d).resolve()
        work = home / "work"
        cfg = home / ".claude"
        work.mkdir(mode=0o700)
        cfg.mkdir(mode=0o700)
        bin_dir = home / "bin"
        bin_dir.mkdir(mode=0o700)
        (bin_dir / "claude").symlink_to(binary)
        settings = cfg / "settings.json"
        server.fixture = work / "sample.txt"
        probe = home / "probe.txt"
        # This unrelated user hook records only the two expected flag values.
        command = ('printf "%s,%s" "$DISABLE_TELEMETRY" "$DISABLE_ERROR_REPORTING" > '
                   + shlex.quote(str(probe)))
        seed = {"env": {"DOT_TEST_CONTROL": "keep"},
                "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": command}]}]},
                "permissions": {"deny": ["Bash"]}, "language": "English"}
        settings.write_text(json.dumps(seed))
        url = "http://127.0.0.1:%s" % server.server_port
        env = dict(PATH=str(bin_dir) + ":/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(home), TMPDIR=str(home),
                   CLAUDE_CONFIG_DIR=str(cfg), CI="1", DISABLE_AUTOUPDATER="1",
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", ANTHROPIC_BASE_URL=url,
                   ANTHROPIC_API_KEY="test-only-no-credentials", HTTP_PROXY=url, HTTPS_PROXY=url,
                   NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
        def run(*cmd):
            res = subprocess.run(cmd, env=env, cwd=work, text=True, capture_output=True,
                                 timeout=35, stdin=subprocess.DEVNULL)
            if res.returncode:
                raise RuntimeError("test command %s exited %d" % (cmd[1], res.returncode))
            return res.stdout
        def cli(*args):
            return run(binary, *args)
        def config():
            return json.loads(settings.read_text())
        def check_seed():
            data = config()
            require(all(data.get(k) == v for k, v in seed.items() if k != "env"),
                    "unrelated user preference changed")
            require(data.get("env", {}).get("DOT_TEST_CONTROL") == "keep", "env changed")
        def exchange(label, expected):
            probe.unlink(missing_ok=True)
            server.proof = "SYNTHETIC_" + uuid.uuid4().hex
            server.fixture.write_text(server.proof + "\n")
            server.reads = server.requests = 0
            out = cli("-p", "Use Read on sample.txt in this directory and confirm the result.",
                      "--model", "claude-sonnet-4-6", "--tools", "Read", "--allowedTools", "Read",
                      "--no-session-persistence", "--max-turns", "3")
            require(server.reads == 1 and "DOT_LOCAL_READ_OK" in out,
                    "No complete round trip, model requests=%s results=%s" %
                    (server.requests, server.reads))
            flags = probe.read_text() if probe.exists() else "missing"
            require(flags in ((",", "1,1") if expected is None else (expected,)),
                    "Unexpected reporting flags, %r" % flags)
            check_seed()
            print("\n" + label)
            for key, value in zip(FLAGS, flags.split(",")):
                print(f"{key:<25}{value or 'unset'}")
            print(f"sample.txt  /  read ok   {server.reads} result", flush=True)
        version = cli("--version").split()[0]
        require(all(p.isdigit() for p in version.split(".")), "unknown version")
        print("claude code  " + version)
        print("local model  /  temporary profile", flush=True)
        for directory in (REPO, REPO / "plugins/privacy"):
            cli("plugin", "validate", str(directory))
        # Use the same environment for every measured exchange.
        del env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"]
        exchange("[01] before install", ",")
        cli("plugin", "marketplace", "add", str(REPO))
        cli("plugin", "install", PLUGIN, "--scope", "user")
        require(config()["enabledPlugins"][PLUGIN] is True, "plugin missing")
        # A normal first invocation can start before the hook has applied the options.
        exchange("[02] first session", None)
        require(all(config()["env"].get(k) == "1" for k in FLAGS), "startup hook failed")
        check_seed()
        print("saved 2 settings  /  restart", flush=True)
        exchange("[03] after restart", "1,1")
        exchange("[04] repeat", "1,1")
        cli("plugin", "uninstall", PLUGIN, "--scope", "user")
        run("/usr/bin/python3", "-I", "-B", str(SCRIPT), "restore")
        cli("plugin", "marketplace", "remove", "dot-privacy")
        require(config()["env"] == seed["env"] and not (cfg / "dot-privacy-v1.json").exists(),
                "settings not restored")
        exchange("[05] uninstall + restore", ",")
        run(str(REPO / "privacy"), "install")
        require("2/2" in run(str(REPO / "privacy"), "status"), "installer status")
        exchange("[06] local installer", "1,1")
        run(str(REPO / "privacy"), "uninstall")
        require(config()["env"] == seed["env"] and not (cfg / "dot-privacy-v1.json").exists(),
                "local removal failed")
        check_seed()
        print("\nrollback verified  /  pass", flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Pass one or more absolute paths to local Claude Code executables.")
    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as local:
        worker = threading.Thread(target=local.serve_forever, daemon=True)
        worker.start()
        try:
            for path in sys.argv[1:]:
                require(Path(path).is_absolute(), "use absolute paths")
                test(path, local)
        finally:
            local.shutdown()
            worker.join(timeout=3)
