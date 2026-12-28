# dot privacy

this user-level claude code plugin opts out of usage analytics and error reports. it works on macos with python 3.9 or later at `/usr/bin/python3`.

```text
/plugin marketplace add usedotai/dot-privacy
/plugin install privacy@dot-privacy
```

choose user scope. start a session, wait for the settings notice, then exit and launch claude code again. the [hook](hooks/hooks.json) runs a [local script](scripts/privacy.py) that writes two opt-outs to your user settings. feature flag access may change. desktop device checks and ordinary requests remain outside its scope.

to undo, uninstall the plugin and run `./privacy restore` in a clone of [the repository](https://github.com/usedotai/dot-privacy). removing the plugin alone leaves the saved preferences in place.
