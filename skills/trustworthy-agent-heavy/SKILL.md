---
name: trustworthy-agent-heavy
description: >-
  Explicit user slash command for Trustworthy Worker Agent Heavy mode only.
  Never auto-select; automatic or unqualified requests default to
  epistemic-execution-audit (Light).
---

# Trustworthy Agent — Heavy

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

If auto-selected without an explicit user request, fall back to
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light) in
**Light** mode.

When explicitly invoked by the user, run all seven solo steps in
[Heavy](../epistemic-execution-audit/references/heavy.md) using the
[review rubric](../epistemic-execution-audit/references/anti_bypass_rubric.md)
and [epistemic-execution-audit](../epistemic-execution-audit/SKILL.md). Never
delegate. Heavy alone does not activate the exhaustive ledger. If invoked
without a goal, use the active objective or ask only for the missing objective.
