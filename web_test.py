"""Ask Chromium's matcher about synthetic URLs. No real API requests."""
import time
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CASES = [
    ("event_logging/v2/batch", "post", "claude.ai", 1),
    ("v2/rum", "post", "claude.ai", 2),
    ("v2/rum?source=example", "post", "claude.ai", 2),
    ("landfill/desktop/example", "post", "claude.ai", 3),
    ("v2/rum-extra", "post", "claude.ai", 0),
    ("event_logging/v2/batch", "get", "claude.ai", 0),
    ("v2/rum", "post", "example.org", 0),
    ("organizations/example/chat_conversations/test/completion", "post", "claude.ai", 0),
    ("auth/login", "post", "claude.ai", 0),
]


def test(chrome):
    with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryFile() as logs:
        web = Path(temp) / "web"
        shutil.copytree(Path(__file__).with_name("web"), web)
        manifest = web / "manifest.json"
        config = json.loads(manifest.read_text())
        config["background"] = {"service_worker": "worker.js"}
        manifest.write_text(json.dumps(config))
        (web / "worker.js").write_text("""
        chrome.runtime.onInstalled.addListener(async () => {
          let result = "fail";
          try {
            for (const [path,method,origin,expected] of %s) {
              const {matchedRules} = await chrome.declarativeNetRequest.testMatchOutcome({
                url: "https://claude.ai/api/" + path, type: "xmlhttprequest",
                method, initiator: "https://" + origin
              });
              if (matchedRules.length !== Number(expected > 0) ||
                  (expected && matchedRules[0].ruleId !== expected)) throw Error();
            }
            result = "ok";
          } catch (e) {console.error(e.message)} finally {
            console.log("dot-rule-test-" + result);
          }
        });""" % json.dumps(CASES))
        passed = False
        with subprocess.Popen([chrome, "--headless", "--enable-logging=stderr", "--no-first-run",
                "--disable-background-networking", "--disable-sync",
                "--user-data-dir=" + temp + "/profile", "--load-extension=" + str(web),
                "--disable-extensions-except=" + str(web), "about:blank"],
                stdout=subprocess.DEVNULL, stderr=logs) as child:
            try:
                deadline = time.monotonic() + 22
                while time.monotonic() < deadline and child.poll() is None:
                    time.sleep(0.25)
                    logs.seek(0)
                    output = logs.read()
                    if b"dot-rule-test-ok" in output:
                        passed = True
                        break
                    if b"dot-rule-test-fail" in output:
                        break
            finally:
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
        if not passed:
            sys.exit("matcher test failed or timed out")
        print("chromium matcher passed. four reporting cases blocked and five controls unmatched.")


if __name__ == "__main__":
    test(sys.argv[1])
