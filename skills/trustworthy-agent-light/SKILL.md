---
name: trustworthy-agent-light
description: >-
  Light mode for Trustworthy Worker Agent. Automatically active by default
  whenever this plugin is installed and enabled; /trustworthy-agent-light also
  invokes it explicitly.
---

# Trustworthy Agent — Light

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting.

Run the **Light** inline loop in
[epistemic-execution-audit](../epistemic-execution-audit/SKILL.md#light).
Load no mode references. If invoked without a goal, use the active objective or
ask only for the missing objective.
