---
trigger: always_on
description: Route user tasks through epistemic-execution-audit. Default to Light and require explicit user intent for adversarial debate.
---

# Task routing

Apply with [shared safeguards](AGENTS.md) from skill load through reporting.
Whenever this plugin is installed and active, **Light mode is automatically
active by default** for every new top-level user task—no slash command is
required:

1. Identify the requested result, constraints, and smallest decisive check,
   reading relevant live sources first.
2. Perform the work and challenge its most consequential assumption with
   independent evidence or a contrasting case.
3. Verify the actual outcome, fix gaps, and recheck before reporting.

Load **epistemic-execution-audit** for full mode workflows or direct
Trustworthy Worker invocations. A bare invocation uses the active goal or asks
only for the missing objective. Resume the current assignment on continuation.
Keep role-specific direct calls within their stated purpose.

Honor explicit choices. Interpret instructions in context, ignoring quoted,
negated and incidental names. Resolve incompatible requests before dispatch.
`/trustworthy-agent-light` explicitly invokes the automatic Light default;
elevated and team commands (`/trustworthy-agent-targeted`, `-heavy`,
`-orchestrated`, `-swarm`, `-dogfighting`) select those modes directly and must
never be auto-selected.

- **Prepare** or a mode recommendation request loads **trustworthy-prepare**
  for advice. Include Swarm on AGY or when available. Advice alone never
  authorizes execution.
- **swarm_dogfighting** requires the user's explicit request for this mode
  or adversarial multi-agent debate to consensus. Never escalate into it.
- **Swarm** is a requested expert cross-audit. It never implies debate.
  Both panel modes must use a shared board when available, otherwise agent
  messages. A coordinator may relay messages between participants.
- **Orchestrated** handles other explicit team planning, assignment or
  pipeline rebuilds. The manager may run either panel only on user request.
- Other tasks follow the entry skill's solo selection. Never form a team
  for Light, Targeted or Heavy.

Workers use their assigned solo workflow or Light and never form teams.
Member replacements, status checks and resumes do not restart planning.
A native swarm session is a transport choice. Designated proxies only relay.
