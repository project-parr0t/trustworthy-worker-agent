---
name: trustworthy-prepare
description: >-
  Recommends a workflow for the user's goal and available tools. Use for
  Prepare, mode selection (적합한 모드 추천), team planning, pipeline rebuilds
  or Orchestrated coordination. Include Swarm on AGY or when Swarm is available.
  Leave unqualified tasks to Light. Planning alone never starts a team.
---

# Prepare — recommend a mode and coordinate approved work

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting. Read either rule if absent from context. Keep both active through
handoffs, mode changes and reporting. Restore them first on resume or reset.
If unavailable, preserve user scope, permissions and evidence requirements,
stay solo and disclose the missing rules before dependent work.

Answer in the user's language. Use the current objective or ask only for the
missing objective. A bare `/trustworthy-prepare`, Prepare request or question
about the best mode asks for recommendations only. Never start sessions,
create boards, publish briefs or spend provider credits for a plan. If the
host selected this skill without a planning or coordination request, return
to [the entry skill](../epistemic-execution-audit/SKILL.md) in the requested
mode or Light. Delegates never restart preparation.

## Recommend before sizing a team

Inspect the goal, constraints, desired verification, independence, deadlines,
budget and available host capabilities. Distinguish an AGY host from an active
board. Check for a native swarm or the ability to run two distinct agents
that can exchange views on a board, directly or via the coordinator. Use available
session information without launching agents to probe capabilities.

After the self-audit, give **one recommended mode** and the reason. Show a
short list of viable alternatives, each with its distinguishing benefit,
cost and availability. Honor an explicit user selection. With no other signal
prefer Light. Recommend the least involved workflow that meets the criteria.

| Workflow | When it fits |
| --- | --- |
| Light | A bounded outcome with a decisive direct check. |
| Targeted | One unresolved goal benefits from iteration until a measurable or qualitative criterion holds. |
| Heavy | One session needs a full seven-step audit of an interdependent scope. |
| Orchestrated | Multiple owners must deliver and integrate separate workstreams. |
| Swarm | Independent specialists should challenge one another's assessments of a common subject. |
| swarm_dogfighting | Only when explicitly requested by the user, for adversarial debate to unanimous agreement. Never suggest or activate it by default. |

**Always list Swarm on AGY or whenever Swarm is available**, even if the
recommendation is solo or the task is small. List it once if recommended.
Give at least two task-specific auditor perspectives and identify the
communication path. Use the shared board first and agent messages only
when the board is unavailable.
If AGY policy, user constraints or missing sessions prevent execution, label
the option unavailable and explain why. If capability is unknown, mark it
unconfirmed. Never present a blocked option as executable. On other hosts
without Swarm, omit it unless the user asked about it.

Include the required short self-audit before presenting a substantive
proposal. Distinguish recommending a mode from activating it. Stop here for
mode advice alone. For a requested team plan, include sizing and budget below
but stop before dispatch. For an authorized solo choice, return to the
entry workflow. For a requested panel follow the panel procedures below.

## User-requested panels

The coordinator may run a [Swarm cross-audit](../epistemic-execution-audit/references/swarm.md)
or [swarm_dogfighting debate](../epistemic-execution-audit/references/swarm_dogfighting.md)
as a phase only on the user's instructions. Follow the
[panel procedures](../epistemic-execution-audit/references/panel.md) for
participant minimums, exchanges and closure. Keep one coordinator and a shared
budget. Never assign a team mode to a child. Disagreement alone never starts
a debate. Both panel modes must use a shared board when available and
agent communication otherwise. This applies on every host.

## 1. Identify the work that can actually run in parallel

Read the request and the minimum relevant context. Identify the deliverables,
acceptance checks, shared contracts, dependent steps, disjoint ownership,
risk, and likely long waits. Count independently finishable workstreams.
Respect read-only scope and host limits.

For a **pipeline rebuild**, first reconcile the current roster, active work,
remaining budget, blockers and verified results against the live revision.
Prepare a replacement plan for the outstanding work. Show who stays, hands off
or retires, including the transition peak. Keep the current team intact until
approval. Count old sessions until released and never overlap write ownership.
An explicit rerun may simply refresh the estimate. Reuse existing assignments
and avoid duplicate dispatch.

## 2. Select a skill and effort for each assignment

Give each substantive delegate **one** `epistemic-execution-audit` mode.
Keep all team modes at the coordinator. Choose by the outcome each owner must
deliver, independently of the size of the overall task.

| Mode | Assignment and completion check |
| --- | --- |
| Light | Bounded work with a clear check. Reconsider the result against the request and verify it directly. |
| Targeted | One unresolved goal with an observable success condition. Test, revise the approach and retry until verified or a concrete blocker leaves no authorized path. No arbitrary retry cap. Return the blocker, attempted alternatives and evidence. |
| Heavy | One owner must cover an entire interdependent scope. Run all seven audit steps in one session without subagents. Return evidence for each requirement and any unresolved gaps. |

Select available models and domain skills for the required tools, knowledge
and data access, honoring any user choices. Set effort separately. Use modest
effort for a settled check and more for uncertainty, high consequences or
conflicting evidence. If the host lacks an effort control, specify the checks
in the brief. Never claim an unavailable setting. Reassess after each handoff
and change scope or effort only within the agreed limits. Preserve strict
evidence requirements in every mode.

## 3. Size the roster

Count distinct subagents across the task and state whether the coordinator
uses a slot. Respect the user's counting convention. Map only the necessary
responsibilities to available agents. Count panel participants individually.
Never reduce a requested panel to a single perspective.

- **Solo-eligible, low-risk change** with one short verification path — recommend
  zero across all roles and proceed solo if the task is authorized. If the user
  wants minimal help, propose one Verifier for the coordinator's change or one
  Worker for a bounded handoff, peak one. Respect a zero budget.
- **Larger work** — size each role from actual dependencies and review needs.
  A zero means the coordinator covers applicable duties or they are unnecessary.
  Never waive required independent review.

| Role | When to assign |
| --- | --- |
| Planner | Resolve open decisions and agree on contracts before parallel edits. |
| Worker | Own an independent implementation or investigation stream. Keep coupled sequential work together. |
| Verifier | Reproduce acceptance flows independently for delegated implementation. Cover both sides of integrations. |
| Auditor | Challenge evidence and coverage independently for sensitive boundaries, high risk or exhaustive review. |
| Meta-Auditor | Reserve an independent adjudicator for disputed blockers. Require a reachable failure or a specific contract violation. |
| Monitor | Watch long-running or interdependent work. Reuse the native swarm Monitor when available. |

## 4. Fit concurrency and cost

1. Use stated budget, speed or deadline and known capacity. Distinguish total
   sessions, simultaneous slots, and token or money limits. Include handoffs,
   repeated context, monitoring and conditional work. Never infer a price from
   a headcount. If a hard limit cannot be checked, clarify it before spending.
2. For economy, combine compatible work. For speed, use the widest independent
   batch that shortens the critical path. Keep dependencies serial.
3. Schedule planning, disjoint work, verification, audit and conditional
   adjudication in waves. Reserve a slot for an overlapping Monitor. Limit each
   wave to the smaller of available host slots and the user's concurrent cap.
   Count native members and any waiting sessions that consume slots. Share the
   cap across all ongoing assignments. Report the largest actual wave as peak.
4. If over budget, reduce optional roles, reuse compatible owners, serialize or
   offer solo work. Staggering alone does not reduce total sessions. If a mode
   or required check cannot fit, explain the conflict and offer a feasible plan.
   Keep unapproved costs and blocked checks pending.

## 5. Propose, then dispatch

- Follow the plugin's `[Self-Audit]` / `[자체 점검]` rule before proposals.
  Give relevant role counts, base total, conditional additions, peak, short wave
  plan, mode and effort per assignment, budget/speed assumptions and one
  reason for the recommendation.
  For a solo task compress this into a line. For an estimate-only request,
  stop after presenting the options.
- Include the Swarm option under the availability rule above. Explain
  quota effects and any change in peak. Respect explicit preferences.
- Reuse explicit approval within its limits. Ask for any outstanding acceptance
  of the team, mode and reserve in one question. Do not create sessions,
  post briefs, schedule checks or call providers before acceptance.
  Silence or a request for an estimate is insufficient.
  Resolve ambiguous choices. A solo recommendation needs no
  delegation approval. If declined, respect the decision and continue only
  authorized solo work.
- **On acceptance, assemble the team.** For panels use the shared board
  whenever possible. Reuse the approved board or initialize it with exposed
  controls. If only the user can start a specifically required native session,
  provide a ready-to-run `/swarm` prompt with the approved plan. Otherwise,
  when a board cannot be used, keep the same panel mode and coordinate via
  agent messages. Ordinary delegation uses available host mechanisms.
  Use `swarm-proxy` only for explicitly designated external model relays.
- Record approved limits and actual session IDs. Give each owner a unique
  name, objective, mode, effort, applicable skills, authoritative inputs,
  disjoint write scope or read-only boundary, exclusions, dependencies,
  acceptance checks, required evidence, stop conditions and next checkpoint.
  Require the assigned workflow without further delegation. Supply any
  instructions and evidence the owner cannot access directly. For designated
  relays put the substantive brief inside the approved target packet only.
  The proxy transports it unchanged. Verify the receipt and inspect the answer.
  For a one-shot target the coordinator owns verification and any follow-up
  iterations under the approved provider budget.
- Post approved briefs on the active channel. Dispatch only ready waves.
  Reconcile actual launches before retrying. Ask before exceeding approval.
  Never launch an extra team on resume or treat a child's brief as a new task.

## 6. Monitor until handoff

Give the Monitor the following instructions, or apply them as coordinator
when there is no dedicated Monitor.

- Agree on a check interval (default 5 minutes, adjustable for cost and pace).
  Require a report at each checkpoint, on blockers and at handoff. Include
  assignment, concrete progress or evidence, blocker or wait reason, and next
  step with expected update time. Require reports on the active board or
  fallback message channel. Set the first deadline at dispatch and allow
  longer tool runs by agreement.
- Use host-supported timed wakeups or bounded waits between checks. Inspect
  the roster and board **per session** even while others post. Without a
  usable board, check individual agent messages and task events. If timed
  wakes are unavailable, disclose the gap and check at milestones. Never
  promise background coverage or loop on `manage_task` status/list calls.
- Track each open assignment's start, last meaningful report, last evidence
  of progress, next deadline and outstanding ping. Check missing first reports,
  overdue or incomplete updates and repeated unchanged claims. Other members'
  posts and empty acknowledgments cannot reset a session's clock. Exclude
  completed work and agreed waits until due. Check blocked dependencies.
- Inspect the affected session's actual state and latest available evidence.
  Distinguish slow tools, approval waits and quota pauses from a stall. Ask
  once for a concrete update and ETA using a targeted `@name` board mention
  on the active board or an agent message otherwise. Keep unrelated work moving.
- Escalate confirmed blockers immediately. If still unresolved at the next
  interval, tell the coordinator which session, last evidence/time, elapsed
  silence, impact and proposed recovery. Record recovery and clear the alert
  on real progress. Never kill or duplicate work merely for silence. Stop
  scheduled checks when the task ends or is cancelled.

## 7. Integrate and verify

Inspect the work and evidence against the original acceptance criteria.
Run one shared verification pass after each edit batch with a single runner.
In native AGY Swarm assign one shared runner and inspect its evidence as coordinator.
Check dependencies together and challenge the most consequential assumption
with evidence appropriate to the task. Resolve contradictory claims against the source
or a reproducible check. Reopen affected assignments if their inputs change.
Keep failed, killed or incomplete audits open until resolved. Recheck the
final revision and report verified outcomes, remaining gaps and blockers.
For tracked auditors or verifiers, follow the
[tracked audit reporting rules](../epistemic-execution-audit/references/swarm.md#tracked-audits)
for each role even outside a panel.
