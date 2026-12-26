---
name: trustworthy-prepare
description: >-
  Estimate a six-role subagent team and peak concurrency, then form the approved
  team and monitor progress. Run only when the user starts a new top-level task,
  requests a subagent pipeline rebuild, or explicitly invokes trustworthy-prepare.
  Never trigger on an individual agent launch or replacement alone.
---

# Prepare a team for one task

Work as the coordinator. Answer in the user's language. Keep this lightweight
for small requests. An estimate grants no permission to delegate.

## 1. Identify the work that can actually run in parallel

Read the request and the minimum relevant context. Identify the deliverables,
acceptance checks, shared contracts, dependent steps, disjoint ownership,
risk, and likely long waits. Count independently finishable workstreams, not
files. Respect read-only scope and host limits.

For a **pipeline rebuild**, first reconcile the current roster, active work,
remaining budget, blockers and verified results against the live revision.
Prepare a replacement plan for the outstanding work. Show who stays, hands off
or retires, including the transition peak. Keep the current team intact until
approval. Count old sessions until released and never overlap write ownership.
An explicit rerun may simply refresh the estimate. Reuse existing assignments
and avoid duplicate dispatch.

## 2. Size the roster

Count distinct subagents across the task. Exclude the coordinator. Report all
six roles even when zero. These are responsibilities, not assumed host agent
types. Use the smallest team that covers the checks.

- **Small, clear, low-risk change** with one short verification path — recommend
  zero across all roles and proceed solo if the task is authorized. If the user
  wants minimal help, propose one Verifier for the coordinator's change or one
  Worker for a bounded handoff, peak one. Respect a zero budget.
- **Larger work** — start from the following estimates and explain adjustments
  using the actual workstreams. A zero means the coordinator covers applicable
  duties or they are unnecessary. Never waive required independent review.

| Role | Starting estimate and assignment |
| --- | --- |
| Planner | 0 for a settled approach, 1 for unresolved architecture or dependencies, 2 only for genuinely independent design questions. Agree on contracts before parallel edits. |
| Verifier | 1 per 2–4 Workers, rounded up, with at least 1 for a delegated implementation team. Split by distinct test surfaces when needed. Reproduce acceptance flows and check both sides of integrations. |
| Worker | 1 per independent implementation or investigation stream. Combine related sequential pieces under one owner. Use 0 for a review-only team. |
| Auditor | 0 for routine work, 1 for high risk, exhaustive review or sensitive boundaries. Add another only for a distinct risk area. Independently challenge evidence and coverage. |
| Meta-Auditor | 0 initially. Reserve 1 independent adjudicator when adversarial review is planned. Activate only on a second or later failed review or disputed or unreachable HIGH/CRITICAL blockers per `epistemic-execution-audit` §6B. Count 1 now if already triggered. |
| Monitor | 1 for a swarm or long-running, interdependent or stall-prone work. Otherwise 0 with the coordinator watching milestones. Reuse the native swarm Monitor. |

## 3. Fit concurrency and cost

1. Use stated budget, speed or deadline and known capacity. Distinguish total
   sessions, simultaneous slots, and token or money limits. Include handoffs,
   repeated context, monitoring and conditional work. Never infer a price from
   a headcount. If a hard limit cannot be checked, clarify it before spending.
2. For economy, combine compatible work and start with one productive slot.
   For balanced pace (default), start with two. For speed, use the widest
   independent batch that shortens the critical path. Keep dependencies serial.
3. Schedule planning, disjoint work, verification, audit and conditional
   adjudication in waves. Reserve a slot for an overlapping Monitor. Limit each
   wave to the smaller of available host slots and the user's concurrent cap.
   Count native members and any waiting sessions that consume slots. Share the
   cap across all ongoing assignments. Report the largest actual wave as peak.
4. If over budget, reduce optional roles, reuse compatible owners, serialize or
   offer solo work. Staggering alone does not reduce total sessions. If a mode
   or required check cannot fit, explain the conflict and offer a feasible plan.
   Keep unapproved costs and blocked checks pending.

For example, three independent packages with settled contracts and one shared
test suite could use Planner 0, Verifier 1, Worker 3, Auditor 0, Meta-Auditor 0,
Monitor 1 in a swarm. Total 5, peak 3 under a three-slot cap if waiting members
release slots. Keep the Monitor on duty. Run two Workers, verify the batch,
run the third Worker, then reuse the Verifier for the integrated result.
With four slots and a speed preference, run all three Workers together.

## 4. Propose, then dispatch

- Follow the plugin's `[Self-Audit]` / `[자체 점검]` rule before proposals.
  Give the six counts, base total, conditional additions, peak, short wave
  plan, budget/speed assumptions and one reason for the recommendation.
  For a solo task compress this into a line. For an estimate-only request,
  stop after presenting the options.
- On Antigravity (AGY), explicitly offer native **Swarm** and explain the
  quota trade-off. Show its counts and peak if different. For tiny tasks keep
  solo first and mention Swarm as optional. Respect explicit opt-outs.
- When proposing delegation, ask for acceptance of the team, mode and any reserve
  in one question. Do not create sessions, post briefs, schedule checks or
  call providers before acceptance. Silence or a request for an estimate is
  insufficient. Resolve ambiguous choices. A solo recommendation needs no
  delegation approval. If declined, respect the decision and continue only
  authorized solo work.
- **On acceptance, assemble the team.** Prefer native Swarm when accepted.
  Use the current swarm if present. Otherwise use exposed native controls.
  If only the user can initiate it, provide a ready-to-run `/swarm` prompt
  containing the task and approved plan. Wait for activation. Do not silently switch modes.
  For ordinary delegation use the host's available subagent mechanism.
  Use `swarm-proxy` only for explicitly designated external model relays.
- Record the agreed limits and actual session IDs in the task tracker. Give
  each member a unique name, scope, excluded files, dependencies, acceptance
  evidence, reporting interval and next checkpoint. In Swarm post public
  briefs on the board. Dispatch only ready waves. Reconcile actual launches
  before retrying. Ask before exceeding approval. Never launch an extra
  team on resume or treat a child's brief as a new user task.

## 5. Monitor until handoff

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

Before closing, reconcile handoffs, run one shared verification pass after
each edit batch and recheck the final revision. In Swarm designate one
Verifier to run shared checks and inspect its evidence as coordinator. Keep
failed, killed or incomplete audits open until resolved.
