---
name: java-quality-gates
description: 'Prove JAVA-* gates before finishing Java edits. Use when editing files that match: **/*.java,**/pom.xml,**/build.gradle.'
paths: '**/*.java,**/pom.xml,**/build.gradle'
disable-model-invocation: true
---

<!-- Generated from .cursor/rules by scripts/render-agent-instructions.py. Edit the .mdc files, then re-run that script. -->

Cursor applies the matching `.cursor/rules` file by glob and does not auto-invoke this skill. Other agents should follow this skill when the description matches.

# Java quality gates

When you edit Java, prove the org Java pack still holds. A suppression marker cites a deviation (JAVA-QUAL-002). Use the local parity script when it exists.

Policy: [guardrails-compliance.mdc](../../../.cursor/rules/guardrails-compliance.mdc).
