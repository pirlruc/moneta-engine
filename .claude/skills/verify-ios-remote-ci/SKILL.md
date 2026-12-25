---
name: verify-ios-remote-ci
description: Watch a macOS iOS run from a Linux host and do not claim a local pass.
---

<!-- Generated from .cursor/ by scripts/render-agent-instructions.py. Edit the source under .cursor/, then re-run that script. -->

# Verify iOS on remote CI

On a Linux host the iOS result is unverified until a `macos-15` run finishes (SWIFT-PAR-001). Start or find that run and watch it:

```sh
gh run watch
```

Paste the run conclusion. A local log is not an iOS pass (SWIFT-PAR-003).

## Anti-silencing

Review `git diff` for a weakened assertion. Then run:

```sh
python3 scripts/check_suppressions.py --base origin/main
```

Paste both outputs (CI-067).
