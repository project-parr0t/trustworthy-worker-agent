---
name: trustworthy-agent-light
description: >-
  Explicit user slash command for Trustworthy Worker Agent Light mode only.
  Never auto-select; automatic or unqualified requests use
  epistemic-execution-audit (which defaults to Light).
---

# Trustworthy Agent — Light

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

Run the **Light** inline loop in
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light).
Load no mode references. If invoked without a goal, use the active objective or
ask only for the missing objective.
