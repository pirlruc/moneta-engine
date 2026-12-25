---
name: ci-ui-fuzzing
description: Evaluate a Bombadil web-UI property gate and record whether it becomes a required check.
---

<!-- Generated from .cursor/ by scripts/render-agent-instructions.py. Edit the source under .cursor/, then re-run that script. -->

# UI property gate

Bombadil (`@antithesishq/bombadil`) checks a web UI against a temporal property. Evaluate it on a scheduled run. Record the property, the result, and whether the gate is ready to be required. Do not mark a pull request green on an evaluation that did not run.

## Anti-silencing

Review `git diff` for a weakened assertion. Then run:

```sh
python3 scripts/check_suppressions.py --base origin/main
```

Paste both outputs (CI-067).
