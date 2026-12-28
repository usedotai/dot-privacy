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

SCRIPT = Path(__file__).resolve().with_name("dot-privacy")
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
        # No tokens, values, messages or paths are written to the evidence file.
        user = req.get("metadata", {}).get("user_id")
        if isinstance(user, str):
            try:
                user = json.loads(user)
            except ValueError:
                user = {}
        if not isinstance(user, dict):
            user = {}
        fields = ("device_id", "session_id", "account_uuid")
        record = {key: bool(user.get(key)) for key in fields}
        record["work_dir"] = str(self.server.fixture.parent) in json.dumps(req)
        record["dir_in_system"] = str(self.server.fixture.parent) in json.dumps(req.get("system"))
        record["dir_in_messages"] = str(self.server.fixture.parent) in json.dumps(req.get("messages"))
        for key, marker in sorted(self.server.markers.items()):
            record[key] = marker in json.dumps(req)
        record["session_header"] = bool(self.headers.get("x-claude-code-session-id"))
        self.server.captures.append(record)
        self.server.devices.append(user.get("device_id"))
        self.server.sessions.append(user.get("session_id"))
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
    server.captures, server.sessions, server.devices = [], [], []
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
            if cmd[0] == binary:
                # A second boundary for the experiment, never installed as system policy.
                policy = ('(version 1)(allow default)(deny network-outbound (remote ip "*:*"))'
                          '(allow network-outbound (remote ip "localhost:%d"))' % server.server_port)
                cmd = ("/usr/bin/sandbox-exec", "-p", policy, *cmd)
            res = subprocess.run(cmd, env=env, cwd=work, text=True, capture_output=True,
                                 timeout=35, stdin=subprocess.DEVNULL)
            if res.returncode:
                raise RuntimeError("local test failed, exit %d (no body saved)" % res.returncode)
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
            server.captures.clear()
            out = cli("-p", "Use Read on sample.txt in this directory and confirm the result.",
                      "--model", "claude-sonnet-4-6", "--tools", "Read", "--allowedTools", "Read",
                      "--no-session-persistence", "--max-turns", "3")
            require(server.reads == 1 and "DOT_LOCAL_READ_OK" in out,
                    "No complete round trip, model requests=%s results=%s" %
                    (server.requests, server.reads))
            require(len(server.captures) >= 2, "missing requests")
            print("\n" + label, flush=True)
            print("request count", len(server.captures), flush=True)
            print("present on first request before model tool use", sorted(
                k for k, v in server.captures[0].items() if v))
            print("requests containing each field", json.dumps({
                k: sum(r[k] for r in server.captures) for k in server.captures[0]
            }, sort_keys=True))
            for rec in server.captures:
                for key in ("author_name", "branch", "commit_title", "untracked_name"):
                    require(rec[key] == (label in ("baseline", "restored",
                            "reporting and nonessential opt-outs alone")), "unexpected git field " + key)
                require(not rec["unread"] and not rec["author_email"], "unexpected extra field")
                require(rec["work_dir"] and rec["device_id"] and rec["session_id"],
                        "this version differs from the measured profile")
            flags = probe.read_text() if probe.exists() else "missing"
            require(flags == expected,
                    "Unexpected reporting flags, %r" % flags)
            check_seed()
            for key, value in zip(FLAGS, flags.split(",")):
                print(f"{key:<25}{value or 'unset'}")
            print(f"sample.txt  /  read ok   {server.reads} result", flush=True)
        # Every marker is invented inside a disposable git repo, using no real contact details.
        server.markers = dict(branch="dot-synthetic-test-branch",
                              commit_title="fixture-commit-title-x9f",
                              author_name="ExampleAuthor390", author_email="sample987@example.invalid",
                              untracked_name="fixture-untracked-23.txt", unread="no-read-9842")
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
        def git(*args):
            run("/usr/bin/git", "-c", "user.name=" + server.markers["author_name"],
                "-c", "user.email=" + server.markers["author_email"], *args)
        git("init", "--template=", "-b", server.markers["branch"])
        git("config", "--local", "user.name", server.markers["author_name"])
        git("config", "--local", "user.email", server.markers["author_email"])
        git("commit", "--allow-empty", "-m", server.markers["commit_title"])
        (work / server.markers["untracked_name"]).write_text(server.markers["unread"])
        version = cli("--version").split()[0]
        require(all(p.isdigit() for p in version.split(".")), "unknown version")
        print("claude code  " + version)
        print("local model  /  temporary profile", flush=True)
        del env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"]
        exchange("baseline", ",")
        env["DISABLE_TELEMETRY"] = env["DISABLE_ERROR_REPORTING"] = "1"
        env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
        exchange("reporting and nonessential opt-outs alone", "1,1")
        for key in (*FLAGS, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"):
            del env[key]
        env["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"] = "1"
        exchange("git opt-out alone", ",")
        del env["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"]
        run(str(SCRIPT), "protect")
        require(set(config()).issubset(seed), "unexpected setting")
        require(config()["env"].get("CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL") == "1"
                and config()["env"].get("CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS") == "1",
                "missing standalone settings")
        exchange("standalone", "1,1")
        run(str(SCRIPT), "protect")
        exchange("repeat", "1,1")
        env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
        exchange("plus nonessential opt-out", "1,1")
        del env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"]
        run(str(SCRIPT), "restore")
        require(config() == seed, "restore failed")
        exchange("restored", ",")
        devices, sessions = server.devices, server.sessions
        require(len(set(devices)) == 1 and len(set(sessions)) == 7, "identifier pattern differs")
        print("nonempty device id constant across all requests",
              bool(devices[0]) and len(set(devices)) == 1)
        print("unique nonempty session ids", len(set(x for x in sessions if x)))
        print("settings restored, file reads successful", flush=True)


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
