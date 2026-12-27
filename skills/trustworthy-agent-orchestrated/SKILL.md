---
name: trustworthy-agent-orchestrated
description: >-
  Explicit user slash command for Trustworthy Worker Agent Orchestrated mode
  only. Never auto-select; automatic or unqualified requests default to
  epistemic-execution-audit (Light).
---

# Trustworthy Agent — Orchestrated

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

If auto-selected without an explicit user request, fall back to
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light) in
**Light** mode.

When explicitly invoked by the user, act as coordinator using
[trustworthy-prepare](../trustworthy-prepare/SKILL.md) with
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md) active. Plan
and obtain approval before launching workers or panels. If invoked without a
goal, use the active objective or ask only for the missing objective.
