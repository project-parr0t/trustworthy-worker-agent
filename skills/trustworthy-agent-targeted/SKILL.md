---
name: trustworthy-agent-targeted
description: >-
  Explicit user slash command for Trustworthy Worker Agent Targeted mode only.
  Never auto-select; automatic or unqualified requests default to
  epistemic-execution-audit (Light).
---

# Trustworthy Agent — Targeted

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

If auto-selected without an explicit user request, fall back to
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light) in
**Light** mode.

When explicitly invoked by the user, follow the solo
[Targeted workflow](../epistemic-execution-audit/references/targeted.md) and
keep [epistemic-execution-audit](../epistemic-execution-audit/SKILL.md) active.
If invoked without a goal, use the active objective or ask only for the missing
objective.
