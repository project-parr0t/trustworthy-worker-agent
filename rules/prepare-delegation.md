---
trigger: always_on
description: Route user tasks through epistemic-execution-audit. Default to Light and require explicit user intent for adversarial debate.
---

# Task routing

Apply with [shared safeguards](AGENTS.md) from skill load through reporting.
For a new top-level user task or direct Trustworthy Worker invocation, load
**epistemic-execution-audit** once. Default to **Light**. A bare invocation
uses the active goal or asks only for the missing objective. Resume the
current assignment on continuation. Keep role-specific direct calls within
their stated purpose.

Honor explicit choices. Interpret instructions in context, ignoring quoted,
negated and incidental names. Resolve incompatible requests before dispatch.
Explicit user mode commands (`/trustworthy-agent-light`, `-targeted`, `-heavy`,
`-orchestrated`, `-swarm`, `-dogfighting`) select that mode directly and must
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
