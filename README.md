# dot privacy

a standalone macos command for claude code and claude desktop. no plugin, marketplace registration, login, proxy certificate or background agent. the command runs with your own permissions. review the single script before running it.

## quick start

[download the standalone zip](https://github.com/usedotai/dot-privacy/releases/download/v0.2.0/dot-privacy-0.2.0.zip) and open the unpacked folder in terminal. [inspect the code](dot-privacy) or [check the results](requests.txt).

to switch off optional reporting and automatic git context while leaving desktop open, run

```sh
./dot-privacy protect
```

to apply the same preferences and request a full desktop quit, save your work first. this can interrupt active desktop sessions.

```sh
./dot-privacy lock
```

if your download lost its executable bit, use `/bin/sh ./dot-privacy lock`. the script uses the apple developer tools python 3 at `/usr/bin/python3`. tested with python 3.9.6. no packages to install.

1. save four preferences in your claude code user settings and read them back.
2. request normal quit for the standard macos desktop application.
3. check for the app, helpers and desktop code workers twice. return a failure if recognized processes remain.

the preferences take effect in new code sessions. restart existing sessions yourself. quit can result in a final network flush. reopening desktop, including at login, ends the protection from quitting. terminal sessions are independent. the settings stay in place even if quit is cancelled.

## other commands

| command | effect |
| --- | --- |
| `./dot-privacy protect` | save the code preferences only. leave desktop running. |
| `./dot-privacy status` | check the four saved values, undo record and known processes. |
| `./dot-privacy watch 30` | measure public network byte increases for about 30 seconds. |
| `./dot-privacy restore` | roll back the preferences this command changed. |
| `./dot-privacy local 8080 my-model` | ask one question of your own local messages server. |

## what changes

we set four environment values to 1 in the user settings file. they request opt-outs for usage metrics and errors, skip automatic official marketplace setup, and omit the automatic git snapshot and built-in commit instructions. we leave application updates and web address safety checks alone. disabling telemetry may affect remote control and other features. the full variable names are at the top of the script.

the default file is `~/.claude/settings.json`. an absolute physical custom config directory is supported. the script parses the whole file, writes private json atomically and may reformat it. the separate undo file holds key names, missing or previous off states and file structure flags. the tool refuses unsafe paths, duplicate keys and unsupported custom values. close other settings editors first. the lock coordinates copies of this utility. other writers can still race. restore preserves unrelated edits and refuses conflicting flag edits. a newly created empty config directory may remain.

this does not uninstall an existing plugin, change desktop account preferences or override managed policy. if you already use the old plugin, remove it and restore its settings first if you want a clean baseline. [previous release](https://github.com/usedotai/dot-privacy/releases/tag/v0.1.0)

## evidence

**two builds, 14 sessions, 28 model requests.** with reporting off, the first request still included a git user name, branch, commit title and an untracked filename. turning off automatic git context removed all four in the test.

we tested two real clients against a loopback mock using an invented git project. the server checked the first model request before it asked for a file. each cell shows whether the test marker appeared on both tested versions.

| marker | reporting and nonessential opt-outs alone | standalone | restored |
| --- | --- | --- | --- |
| git user name, branch, recent commit title and untracked file name | present | absent | present |
| email and contents of the unrelated file | absent | absent | absent |
| working directory, device id and session id | present | present | present |
| requested file read completed | yes | yes | yes |

the tests cover code 2.1.114 and 2.1.358. setting just the git opt-out also removed all four git markers. [request counts](requests.txt) and [local connection test](loopback.txt) include no request bodies or identifier values. the experiment shows what an api-compatible server received in this setup. it cannot establish what a signed-in account sent in the past. an explicit tool call or prompt can still disclose git details.

## local model option

start a trusted local server that implements the anthropic messages api. supply its port and model name. the tool reads one question, starts a new bare cli from an empty temporary directory with tools disabled and uses a placeholder key. it requires a trusted claude executable on your path. macos sandbox-exec restricts outbound ip connections for this invocation to the selected loopback port. the command has no hosted fallback. no model is bundled. the server can see the question, may log it and has its own network access. use a server you control. this legacy macos facility may be unavailable on other systems. this mode does not isolate your whole computer or change existing apps.

## reproduce

run the optional tests from the unpacked folder. the first runs offline. the other two start temporary loopback listeners and use your installed client with synthetic data. they need apple developer tools, git and sandbox-exec. the request comparison checks the measured behavior, so new client versions can fail it. the test-only startup hook observes two environment flags in a temporary profile. the standalone command installs no hook.

```sh
/usr/bin/python3 checks.py
/usr/bin/python3 proof.py "$(command -v claude)"
/usr/bin/python3 loopback.py "$(command -v claude)"
```

## limits

the watcher uses macos process paths and nettop. it prints aggregate bytes only. short connections, private networks, vpns, new helpers, nonstandard paths, vms and wrappers may be missed. a counter cannot tell you the content or purpose of a request. status checks saved settings only. neither command certifies zero collection.

see [reporting controls](https://code.claude.com/docs/en/data-usage), [git settings](https://code.claude.com/docs/en/settings-reference) and [managed desktop controls](https://claude.com/docs/third-party/claude-desktop/telemetry).

## earlier plugin

the [plugin](https://github.com/usedotai/dot-privacy/tree/main/plugins/privacy) and [original terminal recordings](https://github.com/usedotai/dot-privacy/tree/main/evidence) remain available for existing users. the standalone download includes only the command, license, instructions and tests with redacted results.

## license

mit. independent project by dot. no affiliation with anthropic.
