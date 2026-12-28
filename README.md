[![dot privacy. watch the local test](evidence/watch.png)](https://github.com/usedotai/dot-privacy/releases/download/v0.1.0/dot-privacy.mp4)

# dot privacy

can you opt out of usage analytics and error reports in claude code, keep file reads working, then undo the change?

we tested two versions on macos. both loaded the two opt-outs after a restart. both read a fresh test file. both returned to their previous settings after removal and restore.

[watch the 36 second test](https://github.com/usedotai/dot-privacy/releases/download/v0.1.0/dot-privacy.mp4) · [read the terminal output](evidence/cli-2.1.358.txt) · [inspect the plugin](plugins/privacy/scripts/privacy.py)

## why

we wanted a way to turn off two kinds of optional reporting without switching off automatic updates. we also wanted to check what the next process actually received. a saved preference alone cannot tell you that.

**the limit** is important. this plugin leaves claude desktop device checks alone. it does not block prompts, tool results, sign-in or other network traffic. the experiment checks settings and a file read. it cannot prove that all data collection stopped.

## install

use the claude code terminal on macos. the plugin needs python 3.9 or later at `/usr/bin/python3`. read the [startup hook](plugins/privacy/hooks/hooks.json) before enabling it. it changes user settings across local projects.

```text
/plugin marketplace add usedotai/dot-privacy
/plugin install privacy@dot-privacy
```

choose user scope. start a new session so the hook can save the preferences. after its notice, exit that process and start claude code again. the original session can start before the hook runs. if hooks are disabled, the automatic step will not run.

for an install that writes the settings before the first normal launch, use the local installer instead. keep the cloned folder in place.

```sh
git clone https://github.com/usedotai/dot-privacy.git
cd dot-privacy
./privacy install
./privacy status
```

## how it works

the hook checks for a user-level installation. it reads the user settings file, normally `~/.claude/settings.json`, and sets the two [reporting variables](plugins/privacy/scripts/privacy.py#l11) under `env` to `"1"`. [anthropic documents](https://code.claude.com/docs/en/env-vars) that any nonempty value opts out, including `"0"`. the plugin keeps existing nonempty values.

the script replaces the settings file atomically. formatting and permissions may change. it saves a small restore record called `dot-privacy-v1.json` in the same folder. the record contains which keys were missing or empty and whether the env object existed. it contains no credentials or chat history. the script makes no network requests.

disabling telemetry also affects remote feature flags. depending on version and account, this can affect import, cloud repository uploads and other commands. the plugin leaves automatic updates enabled if they were enabled before. managed policy, a different profile or another configuration source may override your preferences.

## reproduce the experiment

from a clone, with claude code on your path, run

```sh
./proof
/usr/bin/python3 test/settings.py
```

the [test harness](test/integration.py) runs a local mock model on a temporary loopback port. it gives the installed cli a temporary home, dummy credentials and a synthetic file with a new random value for each trial. it checks a real read tool result against that value. a separate startup hook records only the two reporting variables. each run uses a fresh profile and cleans up its own fixtures. the test does not require the plugin to be installed in your personal profile.

## results

each cell shows the two opt-out values observed by the independent hook, in the order usage analytics and error reporting.

| trial | 2.1.114 | 2.1.358 | file read |
| --- | --- | --- | --- |
| before install | unset / unset | unset / unset | passed on both |
| first marketplace session | unset / unset | unset / unset | passed on both |
| after restart | 1 / 1 | 1 / 1 | passed on both |
| repeat | 1 / 1 | 1 / 1 | passed on both |
| uninstall and restore | unset / unset | unset / unset | passed on both |
| local installer | 1 / 1 | 1 / 1 | passed on both |

the first session is why the restart matters. neither process had the opt-outs at the point the probe ran. both had them at the next launch.

| version | plain output | original timing |
| --- | --- | --- |
| 2.1.114 | [text](evidence/cli-2.1.114.txt) | [terminal recording](evidence/cli-2.1.114.cast) |
| 2.1.358 | [text](evidence/cli-2.1.358.txt) | [terminal recording](evidence/cli-2.1.358.cast) |

the film holds selected lines from the second run for readability. the recordings preserve their original timing. the local model cannot measure what a hosted service receives. we did not test a signed-in desktop session or every claude code feature.

## undo

if you used the local installer, run `./privacy uninstall` from the same directory.

if you installed through the marketplace, uninstall the user plugin and run the restore command from a copy of this repository.

```sh
claude plugin uninstall privacy@dot-privacy --scope user
./privacy restore
```

restart claude code. uninstall alone leaves the saved preferences in place. restore only touches keys the plugin recorded and skips values that have since changed from `"1"`.

## license

mit. independent project by dot. no affiliation with anthropic.
