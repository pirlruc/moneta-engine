---
name: verify-android-ui
description: Verify a Compose screen with semantics, Roborazzi, and Maestro, then audit suppressions.
---

<!-- Generated from .cursor/ by scripts/render-agent-instructions.py. Edit the source under .cursor/, then re-run that script. -->

# Verify Android UI

In this order:

1. Compose semantics (`contentDescription` or `testTag`) on every control the test touches (CUI-A11Y-001).
2. Roborazzi JVM snapshots for the loading, empty, error, dark, and large-font states. Open the PNGs (CUI-TEST-001).
3. An emulator Maestro flow through the MCP server (`maestro mcp`).
4. The committed `.maestro/*.yaml` for that path.

## Anti-silencing

From the repository root, review `git diff` for a weakened assertion, a skipped test, or a new baseline. Then run:

```sh
python3 scripts/check_suppressions.py --base origin/main
```

Paste both outputs. A suppression without a cited deviation does not pass (CI-067).
