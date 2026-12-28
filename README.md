# dot privacy

reduce what leaves your computer while you use claude. one standalone command, no claude marketplace, background service or proxy certificate.

[download v0.3.0](https://github.com/usedotai/dot-privacy/releases/download/v0.3.0/dot-privacy-0.3.0.zip) · [inspect the command](dot-privacy) · [desktop results](desktop.txt) · [code results](requests.txt)

## what we measured

| experiment | before | after | what still worked |
| --- | --- | --- | --- |
| desktop destinations, disposable linux container | seven performance reporting hosts resolved publicly | all seven connection attempts refused on port 443 | verified tls to claude.ai and api.anthropic.com |
| claude code, two real clients and a local model stub | four git details appeared even with reporting off | all four absent from the first request | reading the requested file |
| optional browser rules, chromium matcher | nine hypothetical requests | four reporting cases matched | five controls including login and chat stayed unmatched |

the desktop test used synthetic probes. we observed no confirmed upload from a signed-in desktop session. a successful connection to the chat service does not prove a complete conversation works. these controls leave shared first-party reporting, account security and device checks possible. they cannot guarantee zero collection or stop local measurement.

## desktop

unpack the download and inspect the script before running it. use python 3.9 or newer. no extra packages. the filter changes the system hosts file for **every app** on this machine, including other sites using the same datadog service. only use it on a machine you administer. avoid managed networks and close other hosts editors.

on macos or linux with python at /usr/bin/python3, run this from the unpacked folder

```sh
sudo /bin/sh ./dot-privacy desktop on
./dot-privacy desktop check
```

on windows, use a trusted python launcher and an administrator terminal in the unpacked folder

```powershell
.\dot-privacy.cmd desktop on
.\dot-privacy.cmd desktop check
```

replace `on` with `test` for a temporary check that restores the original file on normal exit or a handled failure. use `off` to remove the block. `check` needs no administrator privileges. save your work and fully quit and reopen desktop once if cached addresses or existing connections are still in use. the rules persist across restarts. no need to leave a terminal open.

### how it works

the command appends a marked block for the seven [performance intake hosts](https://claude.com/docs/third-party/claude-desktop/firewall) with null ipv4 and ipv6 addresses. it checks the file after writing. rollback trims only this exact block at the end. it refuses existing entries, changed markers and later additions. if interrupted, inspect the block between the two dot-privacy markers. remove only those lines and their leading blank line if automatic rollback refuses. do not edit the file concurrently.

`check` queries the system resolver. a proxy, separate dns resolver, cached connection, new hostname or direct ip can bypass this. the tool leaves claude.ai reachable because the same host handles chat and some analytics, performance and crash reports. it never reads messages or decrypts traffic. see [managed telemetry settings](https://claude.com/docs/third-party/claude-desktop/telemetry) for supported third-party deployments.

we tested live resolution, connection refusal, repeat application, restoration and tls in linux. macos tests covered temporary files, failure recovery and code. windows support is experimental and has no native test yet. the windows launcher logic was tested with a mock.

## claude code

run commands as a regular user. for one new session on macos or linux, use `./dot-privacy code`. on windows use `.\dot-privacy.cmd code` with the native executable installed in your user .local/bin folder. close that session to end these preferences. arguments pass through to the native client.

for persistent code settings on macos and linux, run

```sh
./dot-privacy protect
```

restart code. use `./dot-privacy status` to inspect the saved flags and `./dot-privacy restore` to undo them. desktop rules are independent. restoring code preferences leaves the desktop block in place.

### macos extras

| command | effect |
| --- | --- |
| `./dot-privacy lock` | save code preferences, request a normal desktop quit and check recognized processes twice. save work first. active jobs may stop and quit may flush data. |
| `./dot-privacy watch 30` | measure public network byte increases for about 30 seconds. |
| `./dot-privacy local 8080 my-model` | ask one question of your own local messages server. |

## optional browser coverage

for claude.ai in a chromium browser, open the extensions page, enable developer mode and load the unpacked `web` folder. remove the extension to undo. this is a separate option for browser tabs only. it cannot affect native desktop or the terminal.

the [three static rules](web/rules.json) block matching post requests from claude.ai to event logging, performance monitoring and the desktop crash route on that host. there is no background script, storage or remote list. the match test uses invented urls, including the crash route which a browser tab may never call. blocking reports can cause retries or errors. disable the extension if needed.

### what protect saves

we set four environment values to 1 in the user settings file. they request opt-outs for usage metrics and errors, skip automatic official marketplace setup, and omit the automatic git snapshot and built-in commit instructions. we leave application updates and web address safety checks alone. disabling telemetry may affect remote control and other features. the full variable names are at the top of the script.

the default file is `~/.claude/settings.json`. an absolute physical custom config directory is supported. the script parses the whole file, writes private json atomically and may reformat it. the separate undo file holds key names, missing or previous off states and file structure flags. the tool refuses unsafe paths, duplicate keys and unsupported custom values. close other settings editors first. the lock coordinates copies of this utility. other writers can still race. restore preserves unrelated edits and refuses conflicting flag edits. a newly created empty config directory may remain.

this does not uninstall an existing plugin, change desktop account preferences or override managed policy. if you already use the old plugin, remove it and restore its settings first if you want a clean baseline. [previous release](https://github.com/usedotai/dot-privacy/releases/tag/v0.1.0)

### code evidence

**two builds, 14 sessions, 28 model requests.** with reporting off, the first request still included a git user name, branch, commit title and an untracked filename. turning off automatic git context removed all four in the test.

we tested two real clients against a loopback mock using an invented git project. the server checked the first model request before it asked for a file. each cell shows whether the test marker appeared on both tested versions.

| marker | reporting and nonessential opt-outs alone | standalone | restored |
| --- | --- | --- | --- |
| git user name, branch, recent commit title and untracked file name | present | absent | present |
| email and contents of the unrelated file | absent | absent | absent |
| working directory, device id and session id | present | present | present |
| requested file read completed | yes | yes | yes |

the tests cover code 2.1.114 and 2.1.358. setting just the git opt-out also removed all four git markers. [request counts](requests.txt) and [local connection test](loopback.txt) include no request bodies or identifier values. the experiment shows what an api-compatible server received in this setup. it cannot establish what a signed-in account sent in the past. an explicit tool call or prompt can still disclose git details.

### local model option

start a trusted local server that implements the anthropic messages api. supply its port and model name. the tool reads one question, starts a new bare cli from an empty temporary directory with tools disabled and uses a placeholder key. it requires a trusted claude executable on your path. macos sandbox-exec restricts outbound ip connections for this invocation to the selected loopback port. the command has no hosted fallback. no model is bundled. the server can see the question, may log it and has its own network access. use a server you control. this legacy macos facility may be unavailable on other systems. this mode does not isolate your whole computer or change existing apps.

## reproduce

the linux integration test needs a fresh disposable docker container. it changes only the container hosts file, attempts seven connections and checks two public tls handshakes without sending credentials. do not mount your system hosts file.

```sh
docker run --rm --cap-drop=all -v "$(pwd):/work:ro" -w /work python:3.13-alpine python desktop_test.py disposable
```

run `python3 web_test.py /path/to/chromium` with a chromium test build that supports unpacked extensions. a temporary copy adds a test worker to query the browser matcher. the distributed web folder contains only json.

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

the [plugin](https://github.com/usedotai/dot-privacy/tree/main/plugins/privacy) and [original terminal recordings](https://github.com/usedotai/dot-privacy/tree/main/evidence) remain available for existing users. the download includes the command, windows launcher, optional browser rules, license, instructions, tests and redacted results.

## license

mit. independent project by dot. no affiliation with anthropic.
