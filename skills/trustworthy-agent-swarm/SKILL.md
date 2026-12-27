---
name: trustworthy-agent-swarm
description: >-
  Explicit user slash command for Trustworthy Worker Agent Swarm cross-audit
  only. Never auto-select; automatic or unqualified requests default to
  epistemic-execution-audit (Light).
---

# Trustworthy Agent — Swarm

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

If auto-selected without an explicit user request, fall back to
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light) in
**Light** mode.

When explicitly invoked by the user, run the
[Swarm cross-audit](../epistemic-execution-audit/references/swarm.md) following
[panel procedures](../epistemic-execution-audit/references/panel.md) with
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md) active. Use
the shared board when available; never escalate to debate. If invoked without a
goal, use the active objective or ask only for the missing objective.
