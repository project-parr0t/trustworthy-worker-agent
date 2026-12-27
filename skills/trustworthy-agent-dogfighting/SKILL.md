---
name: trustworthy-agent-dogfighting
description: >-
  Explicit user slash command for Trustworthy Worker Agent swarm_dogfighting
  adversarial debate only. Never auto-select or escalate into this mode;
  automatic or unqualified requests default to epistemic-execution-audit
  (Light).
---

# Trustworthy Agent — Dogfighting

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

If auto-selected without an explicit user request, or requested by a worker,
fall back to
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light) in
**Light** mode.

When explicitly invoked by the user, run
[swarm_dogfighting](../epistemic-execution-audit/references/swarm_dogfighting.md)
following [panel procedures](../epistemic-execution-audit/references/panel.md)
with [epistemic-execution-audit](../epistemic-execution-audit/SKILL.md) active.
Use the shared board when available and require explicit unanimous assent for
`CONSENSUS`. If invoked without a goal, use the active objective or ask only for
the missing objective.
