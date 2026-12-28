"""Claude Code user-scope privacy opt-out. Uses only Python's standard library."""
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

PLUGIN = "privacy@dot-privacy"
KEYS = ("DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING")
STATE = "dot-privacy-v1.json"


class Refused(Exception):
    pass


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise Refused("Duplicate JSON keys. Check your settings.")
        result[key] = value
    return result


def read(path):
    if path.is_symlink():
        raise Refused("Linked configuration files are unsupported.")
    try:
        info = path.stat()
    except FileNotFoundError:
        return None, {}
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.getuid() or info.st_mode & 0o022
            or not info.st_mode & 0o200 or info.st_size > 8 * 1024 * 1024):
        raise Refused("Expected a writable, private, regular file owned by you.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as fp:
        if not os.path.samestat(info, os.fstat(fp.fileno())):
            raise Refused("File changed. Retry in a fresh session.")
        raw = fp.read()
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise Refused("Expected a JSON object.")
    json.dumps(value, allow_nan=False)
    return raw, value


def replace(path, original, value):
    body = (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".dot-privacy-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        if read(path)[0] != original:
            raise Refused("Configuration changed concurrently. Retry.")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def edit(folder, action):
    settings, receipt = folder / "settings.json", folder / STATE
    raw, config = read(settings)
    enabled = config.get("enabledPlugins", {})
    env = config.get("env", {})
    if not isinstance(enabled, dict) or not isinstance(env, dict):
        raise Refused("Expected env and enabledPlugins objects.")
    active = enabled.get(PLUGIN) is True
    if action == "status":
        flags = [key for key in KEYS if isinstance(env.get(key), str) and env[key]]
        return ("User plugin enabled = %s. Reporting opt-outs configured = %d/2. "
                "Desktop is outside this plugin's scope." % (active, len(flags)))
    if action in ("apply", "hook") and not active:
        if action == "hook":
            return "Skipped. Install privacy@dot-privacy at user scope to change your settings."
        raise Refused("Enable privacy@dot-privacy at user scope first.")
    if action == "restore" and active:
        raise Refused("Uninstall or disable privacy@dot-privacy at user scope before restoring.")
    old_state, state = read(receipt)
    if old_state is not None and (set(state) != {"had_env", "prior"}
            or type(state["had_env"]) is not bool or not isinstance(state["prior"], dict)
            or any(k not in KEYS or v not in ("missing", "empty")
                   for k, v in state["prior"].items())):
        raise Refused("Unrecognized restore record. No settings changed.")
    if action == "restore":
        if old_state is None:
            return "No plugin-owned values to restore."
        changes = 0
        for key, prior in state["prior"].items():
            if env.get(key) != "1":
                continue  # Keep later user edits.
            if prior == "missing":
                del env[key]
            else:
                env[key] = ""
            changes += 1
        if changes:
            if not env and not state["had_env"]:
                config.pop("env", None)
            replace(settings, raw, config)
        if read(receipt)[0] == old_state:
            receipt.unlink()
        return "Restored %d plugin-owned setting(s). Restart Claude Code." % changes
    if any(key in env and not isinstance(env[key], str) for key in KEYS):
        raise Refused("Existing reporting options must be strings.")
    state = state or {"had_env": "env" in config, "prior": {}}
    changed = False
    for key in KEYS:
        if env.get(key):
            continue  # Any nonempty string is already an opt-out.
        state["prior"].setdefault(key, "empty" if key in env else "missing")
        env[key] = "1"
        changed = True
    if not changed:
        if action == "hook":
            if not all(os.environ.get(key) for key in KEYS):
                return "Opt-outs saved but absent from this hook's environment. Restart and check overrides."
            return ""
        return "Both Claude Code opt-outs already configured."
    config["env"] = env
    # The record contains only key names and missing/empty markers, never secrets.
    replace(receipt, old_state, state)
    replace(settings, raw, config)
    return ("Claude Code analytics and error-reporting opt-outs saved. Restart Claude Code "
            "for full effect. Desktop is unchanged.")


def run(action):
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR", str(Path.home() / ".claude")))
    if not folder.is_absolute() or folder.is_symlink() or folder.resolve() != folder:
        raise Refused("Use an absolute, physical Claude configuration directory.")
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise Refused("Expected a configuration directory writable only by its owner.")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return edit(folder, action)
    finally:
        os.close(fd)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("hook", "apply", "status", "restore"):
        raise SystemExit("Use apply, status or restore.")
    mode = sys.argv[1]
    result = 0
    try:
        message = run(mode)
    except Refused as exc:
        message, result = str(exc), 1
    except (OSError, ValueError, RecursionError, OverflowError):
        message, result = "Could not safely update settings. Check JSON, file access and concurrent sessions.", 1
    if mode == "hook":
        print(json.dumps({"systemMessage": "Dot Privacy · " + message} if message else {}))
    else:
        print(message, file=sys.stderr if result else sys.stdout)
        sys.exit(result)
