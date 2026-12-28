"""Integration test. Run only inside a fresh, disposable Linux container."""
import hashlib
from pathlib import Path
import runpy
import socket
import ssl
import sys

api = runpy.run_path(str(Path(__file__).with_name("dot-privacy")))
desktop = api["desktop"]
lookup = api["lookup"]
hosts = api["INTAKE"]
control = api["CONTROL"]


def require(value):
    if not value:
        raise SystemExit("test failed")


def tls(host):
    with socket.create_connection((host, 443), timeout=5) as conn:
        with ssl.create_default_context().wrap_socket(conn, server_hostname=host) as secure:
            require(secure.version())
    print(host, "verified tls handshake")


def digest():
    return hashlib.sha256(Path("/etc/hosts").read_bytes()).digest()


def test():
    if sys.platform != "linux" or not Path("/.dockerenv").is_file() or sys.argv[1:] != ["disposable"]:
        raise SystemExit("requires a disposable docker container")
    before = digest()
    baseline = {h for h in hosts if lookup(h) - api["BLOCKED"]}
    print("intake hosts resolving beyond null addresses before", len(baseline))
    require(len(baseline) == len(hosts))
    desktop("test")
    require(digest() == before)
    try:
        desktop("on")
        once = digest()
        desktop("on")
        require(once == digest() and before != once)
        desktop("check")
        for host in hosts:
            try:
                conn = socket.create_connection((host, 443), timeout=3)
            except ConnectionRefusedError:
                print(host, "tcp 443 refused")
            else:
                conn.close()
                raise SystemExit("unexpected connection")
        for host in control:
            tls(host)
    finally:
        desktop("off")
    require(digest() == before)
    require(baseline == {h for h in hosts if lookup(h) - api["BLOCKED"]})
    print("original hosts hash and all seven public lookups restored")


if __name__ == "__main__":
    test()
