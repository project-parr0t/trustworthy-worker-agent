---
name: epistemic-execution-audit
description: >-
  Checks goals and verifies outcomes for ordinary tasks, writing, analysis,
  decisions, debugging, implementation and review. Use for Trustworthy Worker
  Agent calls. Defaults to Light without a mode instruction. Supports Targeted,
  Heavy, Orchestrated, Swarm expert cross-audits and user-requested
  swarm_dogfighting debates to consensus. 단독 호출은 Light, 전문가 교차 검증은
  Swarm, 명시적 적대적 합의 토론은 swarm_dogfighting.
---

# Trustworthy Worker Agent

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting. Read either rule if absent from context. Keep both active through
handoffs, mode changes and reporting. Restore them first on resume or reset.
If unavailable, preserve user scope, permissions and evidence requirements,
stay solo and disclose the missing rules before dependent work.

## Select one mode

**Default to Light** on new tasks, automatic selection or bare invocation.
Use the current objective or ask only what to accomplish. Never require a mode
choice. Honor explicit choices first, then equivalent workflow instructions.
Ignore incidental, quoted or negated mode names. Difficulty, urgency and prior
failures never cause promotion. A resume keeps the active assignment.

For Prepare or mode advice, use [trustworthy-prepare](../trustworthy-prepare/SKILL.md)
to recommend a mode without launching it. List Swarm on AGY or whenever available.

- **Light** — use the inline loop. Load no mode references.
- **Targeted** — for one goal pursued until verified, use
  [Targeted](references/targeted.md).
- **Heavy** — for the full seven-step solo workflow, use
  [Heavy](references/heavy.md) in this session. Never delegate.
- **swarm_dogfighting** — only when the user explicitly requests this mode or
  adversarial debate to consensus, follow [the debate](references/swarm_dogfighting.md).
- **Swarm** — for requested cross-verification by multiple expert auditors,
  follow [the cross-audit](references/swarm.md).
- **Orchestrated** — for other team coordination or pipeline rebuilds,
  load [trustworthy-prepare](../trustworthy-prepare/SKILL.md) as manager.

Light mode runs automatically by default whenever this plugin is installed and
active—no slash command is required. Users may also invoke modes directly with
`/trustworthy-agent-light` (explicit shortcut for Light),
`/trustworthy-agent-targeted`, `/trustworthy-agent-heavy`,
`/trustworthy-agent-orchestrated`, `/trustworthy-agent-swarm`, or
`/trustworthy-agent-dogfighting`. All non-Light shortcuts are explicit user
entry points only and must never be auto-selected.

Both panel modes follow [panel procedures](references/panel.md). Use the
shared board when available, otherwise exchange agent messages. Only a
top-level team coordinator may delegate. Workers follow their assigned solo
mode or Light and never form a nested team. Resolve conflicting instructions
before dispatch. A solo constraint rules out real multi-agent work.

## Light

1. Identify the requested result, constraints and smallest decisive check.
   Read just the relevant source and any live file before changing it.
2. Do the work. Reconsider the candidate against the original request.
   Challenge its most consequential assumption with independent evidence
   or a contrasting case when the example might hide a defect.
3. Check the actual outcome. Correct any gap and recheck the affected result.
   Return the deliverable in the requested form with material limits. Skip
   process narration, team estimates and routine ledgers.

## All modes

Respect scope, permissions, read-only locks and existing verification gates.
Keep the acceptance criterion fixed. Solve the underlying requirement without
special-casing the sample or weakening a test. Recheck after changes.

Use the [ledger](references/directive_ledger_template.md) only for an explicit
exhaustive or fidelity mandate or an active evidence gate. Selecting Heavy
alone does not activate the ledger. For Heavy, use the
[review rubric](references/anti_bypass_rubric.md) to challenge the evidence.
Missing required independent review stays open even in a solo session.
