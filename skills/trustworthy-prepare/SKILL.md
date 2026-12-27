---
name: trustworthy-prepare
description: >-
  Plan, assign and verify a subagent team for an explicit Orchestrated request,
  team planning or pipeline rebuild (에이전트 팀 구성, 서브에이전트 재편).
  Use for team planning when the user names trustworthy-prepare.
  Leave ordinary tasks and unqualified audit calls to Light.
---

# Orchestrated — coordinate one task

Act as the coordinator. Own the user's objective, constraints, shared decisions
and final verdict. Answer in the user's language. For a plugin or
`epistemic-execution-audit` invocation without a mode or team instruction,
use its **Light** default and skip team preparation. A new task, resume,
status check or member replacement alone never starts this workflow.
Delegates do not form teams.

Treat a bare user command `/trustworthy-prepare` as a request for a plan.
If selected automatically without team instructions, return to
[`epistemic-execution-audit`](../epistemic-execution-audit/SKILL.md)
with the requested mode or Light by default. Use the current objective or
ask for it if absent. If delegation is unavailable or prohibited,
identify the limitation, preserve required independent checks as pending and
continue only authorized solo work. Never simulate worker results.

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
Keep Orchestrated at the coordinator. Choose by the outcome each owner must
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

Count distinct subagents across the task. Exclude the coordinator. Report all
six roles even when zero. Map responsibilities to available host agents.
Use the smallest team that covers the checks.

- **Small, clear, low-risk change** with one short verification path — recommend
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
  Give the six counts, base total, conditional additions, peak, short wave
  plan, mode and effort per assignment, budget/speed assumptions and one
  reason for the recommendation.
  For a solo task compress this into a line. For an estimate-only request,
  stop after presenting the options.
- On Antigravity (AGY), explicitly offer native **Swarm** and explain the
  quota trade-off. Show its counts and peak if different. For tiny tasks keep
  solo first and mention Swarm as optional. Respect explicit opt-outs.
- Reuse explicit approval within its limits. Ask for any outstanding acceptance
  of the team, mode and reserve in one question. Do not create sessions,
  post briefs, schedule checks or call providers before acceptance.
  Silence or a request for an estimate is insufficient.
  Resolve ambiguous choices. A solo recommendation needs no
  delegation approval. If declined, respect the decision and continue only
  authorized solo work.
- **On acceptance, assemble the team.** Prefer native Swarm when accepted.
  Use the current swarm if present. Otherwise use exposed native controls.
  If only the user can initiate it, provide a ready-to-run `/swarm` prompt
  containing the task and approved plan. Wait for activation. Do not silently switch modes.
  For ordinary delegation use the host's available subagent mechanism.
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
- In Swarm post approved briefs on the board. Dispatch only ready waves.
  Reconcile actual launches before retrying. Ask before exceeding approval.
  Never launch an extra team on resume or treat a child's brief as a new task.

## 6. Monitor until handoff

Give the Monitor the following instructions, or apply them as coordinator
when there is no dedicated Monitor.

- Agree on a check interval (default 5 minutes, adjustable for cost and pace).
  Require a report at each checkpoint, on blockers and at handoff. Include
  assignment, concrete progress or evidence, blocker or wait reason, and next
  step with expected update time. In Swarm require these reports on the shared
  board. Set the first deadline at dispatch and allow longer tool runs by agreement.
- Use host-supported timed wakeups or bounded waits between checks. In Swarm
  inspect the roster and board **per session** at each interval, even while
  others post. Supplement the native whole-team silence check. Outside Swarm
  use task events and direct reports. If timed wakes or board access are
  unavailable, disclose the gap and use available milestone checks. Never
  promise background coverage or loop on `manage_task` status/list calls.
- Track each open assignment's start, last meaningful report, last evidence
  of progress, next deadline and outstanding ping. Check missing first reports,
  overdue or incomplete updates and repeated unchanged claims. Other members'
  posts and empty acknowledgments cannot reset a session's clock. Exclude
  completed work and agreed waits until due. Check blocked dependencies.
- Inspect the affected session's actual state and latest available evidence.
  Distinguish slow tools, approval waits and quota pauses from a stall. Ask
  once for a concrete update and ETA using a targeted `@name` board mention
  in Swarm or a direct status request otherwise. Keep unrelated work moving.
- Escalate confirmed blockers immediately. If still unresolved at the next
  interval, tell the coordinator which session, last evidence/time, elapsed
  silence, impact and proposed recovery. Record recovery and clear the alert
  on real progress. Never kill or duplicate work merely for silence. Stop
  scheduled checks when the task ends or is cancelled.

## 7. Integrate and verify

Inspect the work and evidence against the original acceptance criteria.
Run one shared verification pass after each edit batch with a single runner.
In Swarm designate one Verifier and inspect its evidence as coordinator.
Check both sides of changed contracts together and test a relevant variation
beyond the supplied examples. Resolve contradictory claims against the source
or a reproducible check. Reopen affected assignments if their inputs change.
Keep failed, killed or incomplete audits open until resolved. Recheck the
final revision and report verified outcomes, remaining gaps and blockers.
