---
name: mcp-quality-gates
description: 'Prove MCP-* gates before finishing MCP server or client edits. Use when editing files that match: **/.cursor/mcp.json,**/mcp.json.'
paths: '**/.cursor/mcp.json,**/mcp.json'
disable-model-invocation: true
---

<!-- Generated from .cursor/rules by scripts/render-agent-instructions.py. Edit the .mdc files, then re-run that script. -->

Cursor applies the matching `.cursor/rules` file by glob and does not auto-invoke this skill. Other agents should follow this skill when the description matches.

# MCP quality gates

A committed MCP client config pins each server version. `@latest` is not a pin. The file holds no secret (MCP-SEC-004).

Policy: [guardrails-compliance.mdc](../../../.cursor/rules/guardrails-compliance.mdc).
