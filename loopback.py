"""Check OS policy against two disposable listeners and send a synthetic local question."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading
import uuid

tool = Path(__file__).with_name("dot-privacy").resolve()
api = runpy.run_path(str(tool))


class Local(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.startswith("/v1/messages") or self.server.denied:
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length < 2000000:
            self.send_error(400)
            return
        req = json.loads(self.rfile.read(length))
        body = json.dumps(req)
        self.server.records.append(dict(prompt="synthetic-question-f3" in body,
                                        tool_count=len(req.get("tools") or []),
                                        ambient_secret="fake-secret-must-stay-out" in str(self.headers),
                                        caller_path=str(self.server.caller) in body))
        msg = dict(id="msg_local", type="message", role="assistant", model=req["model"],
                   content=[], usage=dict(input_tokens=42, output_tokens=8))
        finish = dict(stop_reason="end_turn", stop_sequence=None)
        if req.get("stream"):
            events = [
                dict(type="message_start", message=msg),
                dict(type="content_block_start", index=0, content=dict(), content_block=dict(type="text", text="")),
                dict(type="content_block_delta", index=0, delta=dict(type="text_delta", text=self.server.reply)),
                dict(type="content_block_stop", index=0),
                dict(type="message_delta", delta=finish, usage=dict(output_tokens=8)),
                dict(type="message_stop")]
            payload = "".join("event: %s\ndata: %s\n\n" % (x["type"], json.dumps(x)) for x in events)
            mime = "text/event-stream"
        else:
            msg.update(finish, content=[dict(type="text", text=self.server.reply)])
            payload, mime = json.dumps(msg), "application/json"
        data = payload.encode()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


if __name__ == "__main__":
    if not sys.argv[1:]:
        sys.exit("supply absolute paths to local claude code executables")
    with ThreadingHTTPServer(("127.0.0.1", 0), Local) as model, \
            ThreadingHTTPServer(("127.0.0.1", 0), Local) as other, \
            tempfile.TemporaryDirectory() as name:
        model.denied, other.denied = False, True
        model.caller = Path(name).resolve()
        model.reply = "TEST_" + uuid.uuid4().hex[:12]
        threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (model, other)]
        for t in threads:
            t.start()
        try:
            policy = api["loopback_policy"](model.server_port)
            probe = """import errno,socket,sys
def dial(p):
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(('127.0.0.1',int(p)))
allowed,denied = (dial(p) for p in sys.argv[1:])
assert allowed==0 and denied in (errno.EPERM,errno.EACCES), (allowed,denied)
"""
            subprocess.run(["/usr/bin/sandbox-exec", "-p", policy, "/usr/bin/python3", "-I", "-B",
                            "-c", probe, str(model.server_port), str(other.server_port)], check=True, timeout=8)
            print("model port allowed. second listening port denied by macos", flush=True)
            for i, binary in enumerate(sys.argv[1:]):
                require(Path(binary).is_absolute(), "use absolute paths")
                model.records = []
                bindir = model.caller / str(i)
                bindir.mkdir()
                (bindir / "claude").symlink_to(binary)
                env = dict(PATH=str(bindir) + ":/usr/bin:/bin",
                           ANTHROPIC_API_KEY="fake-secret-must-stay-out", HOME=str(model.caller))
                result = subprocess.run([str(tool), "local", str(model.server_port), "claude-sonnet-4-6"],
                                        cwd=model.caller, env=env, input="synthetic-question-f3",
                                        text=True, capture_output=True, timeout=50)
                if result.returncode or model.reply not in result.stdout:
                    print("fixture failed", result.returncode, len(model.records))
                    raise RuntimeError("no local reply")
                require(len(model.records) == 1, "unexpected call count")
                require(model.records == [dict(prompt=True, tool_count=0, ambient_secret=False,
                                               caller_path=False)], "unexpected fixture context")
                print("client", i + 1, "one local reply, zero tools, no caller directory or ambient test key")
        finally:
            model.shutdown()
            other.shutdown()
            for t in threads:
                t.join(timeout=3)
