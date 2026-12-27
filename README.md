# Trustworthy Worker Agent

An [Antigravity plugin](https://antigravity.google/docs/plugins/) that checks
work against the user's goal. Start with one skill,
[epistemic-execution-audit](skills/epistemic-execution-audit/SKILL.md).
The default is **Light**, including small edits, writing, analysis and review.

## Choose a workflow

| Mode | Example request | What runs |
| --- | --- | --- |
| **Light** | `/epistemic-execution-audit Fix the typo in the title.` | One agent checks the goal, acts, reconsiders the result and verifies it. No team setup or extra mode files. |
| **[Targeted](skills/epistemic-execution-audit/references/targeted.md)** | `/epistemic-execution-audit Targeted Fix the failing import until it passes the stated checks.` | One goal and a fixed acceptance check. Change the approach and retry without an attempt cap until verified or genuinely blocked. |
| **[Heavy](skills/epistemic-execution-audit/references/heavy.md)** | `/epistemic-execution-audit Heavy Audit this migration in one session.` | One agent runs all seven steps, including a challenge to its own evidence. No subagents or model relays. |
| **[Orchestrated](skills/trustworthy-prepare/SKILL.md)** | `/epistemic-execution-audit Orchestrated Plan a team for the migration.` | A manager assigns a mode, domain skills, effort, inputs, ownership and checks to each worker, then verifies the combined result. |
| **[Swarm](skills/epistemic-execution-audit/references/swarm.md)** | `/epistemic-execution-audit Swarm Cross-check this plan for feasibility and accessibility.` | At least two independent auditors with distinct expertise exchange challenges and verify each other's findings. Disagreement may remain. |
| **[swarm_dogfighting](skills/epistemic-execution-audit/references/swarm_dogfighting.md)** | `/epistemic-execution-audit swarm_dogfighting Debate the plan from the organizer's and participants' perspectives until agreement.` | Participants defend different briefs, rebut, revise and explicitly agree on the same final candidate. Only an explicit user request activates this mode. |

Calling `/epistemic-execution-audit` alone selects Light for the current goal.
Without a goal the agent asks what to do. Explicit workflow instructions take
precedence. A new task starts with Light unless instructed otherwise. A simple
resume keeps the existing assignment. Scope, read-only locks, user budgets,
required evidence and host limits apply throughout. A required independent
review remains pending if a solo agent cannot obtain it.

단계 지정 없이 호출하면 **Light**로 시작합니다. 목표가 없으면 작업 내용만
묻습니다. 난이도나 예시 속 모드명으로 단계를 올리지 않습니다. 한 목표를
달성할 때까지 개선하려면 **Targeted**, 한 세션에서 7단계 검증을 모두
수행하려면 **Heavy**, 작업을 나눠 맡기려면 **Orchestrated**를 지정하세요.

## Prepare and choose a mode

Use `/trustworthy-prepare` with your goal to get one recommendation, a reason
and relevant alternatives. Prepare does not start work by itself. The manager
includes Swarm on AGY or any host capable of running the panel, even when
Light is recommended. It identifies two useful perspectives and the available
communication channel. A restricted option is labeled unavailable.
The adversarial debate mode requires explicit user direction.

> /trustworthy-prepare 출시 공지를 검토할 모드를 추천해 줘. 정확한 가격 표기와
> 처음 읽는 사람이 이해할 수 있는지가 중요해. 실행은 하지 마.

AGY에서는 가벼운 작업에도 Swarm을 선택지에 포함합니다. 다른 환경에서도
독립된 에이전트 두 명 이상이 상호 검증할 수 있으면 Swarm을 제안합니다.
추천만 요청하면 보드를 만들거나 에이전트를 호출하지 않습니다.

## Expert review and adversarial debate

**Swarm**은 서로 다른 전문 관점의 감사자 2명 이상이 독립적으로 판단하고
서로의 근거를 검증합니다. 합의가 없어도 확인된 문제와 남은 이견을 보고합니다.

**swarm_dogfighting**은 사용자가 명시적으로 요청한 경우에만 시작합니다.
사용자가 제시한 관점과 조건을 참가자별로 나누고, 서로의 주장에 반론과
근거를 제시합니다. 최종안이 바뀌면 전원이 다시 판단합니다. 이견이
남았거나 누군가 답하지 않으면 합의로 처리하지 않습니다.

The [shared procedure](skills/epistemic-execution-audit/references/panel.md)
requires real participants, independent openings and a connected exchange of
challenges and replies. The moderator checks each decision against the same
candidate. A plan-only request starts no sessions. Neither mode automatically
authorizes external services. `swarm-proxy` relays approved packets only.

Both modes **use the shared board whenever available**. On
[native AGY Swarm](https://antigravity.google/docs/swarm/) post briefs,
readiness, exchanges and decisions on the live board. Collect readiness
before disclosing independent opening positions. If a board is unavailable,
record why and use direct agent messages or coordinator-relayed exchanges.
If neither works, report the blocker. A record alone cannot simulate a panel.

Use the [offline checker](skills/epistemic-execution-audit/scripts/panel_record.py)
for the final round from the plugin root.

```sh
python -B skills/epistemic-execution-audit/scripts/panel_record.py "<artifact-directory>/round.json"
```

`COMPLETE` for Swarm describes the exchange and allows open objections.
`CONSENSUS` requires explicit agreement from each recorded participant,
the same revision and no open challenges. A missing reply, split group,
stale decision or invalid record produces `BLOCKED` and a nonzero exit.
The checker cannot authenticate speakers, reconstruct omitted participants
or verify evidence. The moderator must compare records to the real roster
and the actual exchanges. Neither result clears an outstanding audit.
For each tracked audit use a unique role and a separate
[audit report](skills/epistemic-execution-audit/references/swarm.md#tracked-audits).
The hook surfaces pending roles as `ACTIVE_AUDITS` and challenges premature
completion claims. Report failed checks as findings, without asserting a pass.

## How activation works

[Antigravity discovers skills](https://antigravity.google/docs/skills/) by
name and description. The [always-on rule](rules/prepare-delegation.md) and
`SessionStart` direct new tasks to the entry skill. If the hook receives the
literal skill or plugin name alone, `PreInvocation` reinforces Light once.

Every bundled skill starts by applying [shared safeguards](rules/AGENTS.md)
and [routing](rules/prepare-delegation.md). Keep the plugin layout intact.
Both rules remain active through dispatch, handoffs, context resets and final
reporting. If the host skipped session startup, a successful direct read of
a bundled skill triggers a reminder before the next invocation. The hook
restores this reminder after a context reset without repeating it every turn.
Natural-language selection and loading the skill body still depend on the
host and model. No hook dispatches a team or changes permissions.

Derive checks from the requirement. Where examples might hide a defect,
vary an irrelevant feature and test an independently chosen boundary.
A sample that passes cannot establish general correctness. A percentage,
aspect ratio or equality adjective alone does not request a fidelity audit.

## Prepare a team

Use **Orchestrated** for explicit coordination. Ask
[`trustworthy-prepare`](skills/trustworthy-prepare/SKILL.md) for a mode
recommendation or a team plan. Adding or replacing a member mid-task
does not restart planning.

> Use trustworthy-prepare to plan changes across three packages. Keep at most
> three subagents active, including monitoring. Prioritize speed within that
> limit and show me the plan before starting.

The coordinator selects roles by need, separates conditional reviews from the initial total,
and proposes a peak and dispatch order. Small tasks can stay solo. Teams
start only after acceptance. External model relays remain opt-in.

The Monitor checks each open session for missing reports and stalled work.
The default interval is five minutes. Timed checks require host wakeups and
access to the swarm board. If unavailable, the coordinator reports the gap
and checks at milestones. This is a coordination protocol, with no background
service or change to hook permissions.

## AGY swarm delegation

Explicitly assign `claude-proxy` for an Anthropic model or `opencodex-proxy` for an OpenAI model. Both are [custom Antigravity subagents](https://antigravity.google/docs/subagents/) using the Flash tier. Ordinary delegation is unchanged. After installing the plugin, check the two entries with `agy agents`. See the [coordinator instructions](skills/swarm-proxy/SKILL.md) for a mixed batch.

Example request to the coordinator

> Use swarm-proxy. Have claude-proxy with sonnet review the API contract, and opencodex-proxy with my selected OpenAI model check the consumer. Keep inputs separate. Verify both receipts and compare the answers before proposing a patch.

Sign in to [Claude CLI](https://code.claude.com/docs/en/cli-reference) beforehand or point `TWA_CLAUDE_BIN` at the executable. For OpenAI, use an already running OpenCodex server. The default chat endpoint is `http://127.0.0.1:10100/v1/chat/completions`. Set `TWA_OPENCODEX_URL` and optionally `TWA_OPENCODEX_API_KEY` in the worker environment. Configure an exact target route and disable upstream fallback. The legacy Astra skill keeps its own settings.

A coordinator writes one JSON packet per assignment outside the source tree. Only the approved prompt goes to the target. A provider call may incur charges. Example commands from the plugin root, given an approved packet at the indicated path

```sh
python skills/swarm-proxy/scripts/relay.py run --provider claude --packet "<artifacts>/A.json"
python skills/swarm-proxy/scripts/relay.py verify --provider claude --packet "<artifacts>/A.json" --receipt "<returned digest>"
```

`run` reserves a new result directory before calling the model. A success stores the unmodified text in `A.json.result/answer.md` and metadata in `receipt.json`. The worker sends the one-line receipt to the coordinator. `verify` runs offline. A failed reservation remains in place to avoid duplicate calls.

The relay-only role is a behavioral instruction. AGY still grants a sandboxed shell for the helper. Keep the host's permissions in place. A valid digest checks consistency with a retained receipt. It cannot prove which model an upstream proxy used or that the answer is correct.

## Permission prompts

The plugin never requests an approval dialog or grants permission on the user's behalf.
A [native hook decision](https://antigravity.google/docs/hooks/) of `allow` passes control
to the remaining hooks and AGY's normal checks. The host can still ask about sandbox
access, trust or other permissions. Unknown shell commands can have side effects.
Use inspection tools for read-only work. A post-execution snapshot cannot prevent a write.

## Honest Enforcement Matrix

This plugin separates what is **mechanically enforced** at the hook handler level from what is **host-bounded** or **protocol-governed**—explicitly disclosing Antigravity's documented host boundaries (`hooks.md`):

| Invariant / Guard | Enforcement Tier | Runtime Mechanism & Boundary |
| :--- | :--- | :--- |
| **Designated swarm proxies** | `PROSE_AND_SKILL_PROTOCOL` + helper checks | Flash workers transport prepared packets to Claude CLI or OpenCodex. The helper checks request routing, result identity and content hashes. The coordinator checks the answer. |
| **Target-bound anti-tampering (state DB, plugin config, plugin source)** | `MECHANICALLY_ENFORCED` (handler-level) | Direct file tools & recognized shell mutations cannot edit the SQLite state DB; `config.json` and plugin files require explicit file-specific affirmative user authorization (no package-wide wildcard or negated wording) |
| **Persistent Read-Only Audit Mode** | `MECHANICALLY_ENFORCED` + `HOST_BOUNDED` | The hook denies recognized writes and ordinary write-capable subagents. Unclassified commands and designated relays follow AGY's normal permission policy. Workspace snapshots help detect mutations afterwards. |
| **Subagent governance & `manage_task` polling-loop guard** | `MECHANICALLY_ENFORCED` + `HOST_BOUNDED` | `PreToolUse`/`PostToolUse` on `invoke_subagent`, `manage_subagents`, and `manage_task`: denies audit-loophole prompt clauses under strict locks, tracks writer-subagent workspace mutations via baseline revision digests, records repo-scoped `abortedAuditsByRepo` on `kill`/`kill_all` (blocking completion claims via `ABORTED-AUDIT STOP BLOCK`), and denies consecutive `manage_task("status"/"list")` polling turns without intervening productive work |
| **Versioned Direct-Read Verify-Before-Write & Compaction Invalidation** | `MECHANICALLY_ENFORCED` (handler-level) | Requires strict `direct_read` provenance with valid SHA-256 + `mtimeNs` + `size` freshness check per context epoch in ACID SQLite (`PLUGIN_DATA`/user state dir); edits invalidate prior read receipts; compaction `CHECKPOINT` or transcript rotation increments epoch |
| **Test and packaging checks** | `HOST_BOUNDED` | Suspected test detours under strict locks and packaging requests with unresolved checks generate one agent warning per category on the next invocation. Existing verification and completion gates remain active. |
| **Handler-level fail-closed schema & parse guard** | `MECHANICALLY_ENFORCED` (handler-level) | Malformed JSON, missing path/command/subagent/task args, or state corruption emit explicit `deny` on `PreToolUse`. *(Host boundary: per Antigravity docs, missing Python or hook timeout in user/workspace hooks fails open on the host side.)* |
| **Post-edit verification gate, `CHURN_ALERT` telemetry & Pre-proposal `[자체 점검]` ordering** | `HOST_BOUNDED` | `PreInvocation` surfaces `MODIFIED_EXISTING_TESTS`, `ABORTED_AUDITS`, and `CHURN_ALERT` (repeated rereads `>= 6x`, consecutive failed verifies `>= 3`, fixer subagent count `>= 3`). `Stop` blocks premature stop when git content revision changed or became unavailable since the last valid verification (informational flags never clear verification; verbose `-v` is accepted), or when proposals omit a preceding non-empty `[자체 점검]` / `[Self-Audit]`. Bounded to 1 continuation per turn via `continuationActive`; unresolved obligations persist across turns. *(Host boundary: `PostToolUse` observes error status, not stdout contents.)* |
| **Workflow selection and semantic verification** | `PROSE_AND_SKILL_PROTOCOL` | The entry skill selects one mode. Explicit fidelity and exhaustive mandates add transitive scope and evidence checks in every mode. The coordinator verifies shared contracts after integrating assignments. |

> Requires Python 3.9+ and SQLite 3.24+. English and Korean directive patterns are supported. Only designated relay assignments need their respective provider.

## Plugin Structure

```text
trustworthy-worker-agent/
├── plugin.json                                   # Native Antigravity plugin manifest
├── hooks.json                                    # Lifecycle hooks (SessionStart, PreInvocation, PreToolUse, PostToolUse, Stop)
├── rules/
│   ├── AGENTS.md                                 # Always-on consolidated policy (< 24 KB)
│   └── prepare-delegation.md                     # Task and pipeline triggers
├── agents/
│   ├── claude-proxy.md                           # Flash relay to Anthropic through Claude CLI
│   └── opencodex-proxy.md                        # Flash relay to OpenAI through OpenCodex
├── skills/
│   ├── trustworthy-prepare/
│   │   └── SKILL.md                              # Team sizing, approval and stall checks
│   ├── swarm-proxy/
│   │   ├── SKILL.md                              # Coordinator and transport contract
│   │   └── scripts/relay.py                      # One-shot run and offline verification
│   ├── epistemic-execution-audit/
│   │   ├── SKILL.md                              # Entry point, Light loop and mode selection
│   │   ├── scripts/panel_record.py               # Offline final-round validation
│   │   └── references/
│   │       ├── panel.md                          # Shared roster, exchange and evidence rules
│   │       ├── swarm.md                          # Independent expert cross-audit
│   │       ├── swarm_dogfighting.md              # Adversarial debate with unanimous assent
│   │       ├── targeted.md                       # One goal, evidence-driven iteration
│   │       ├── heavy.md                          # Seven mandatory steps in one session
│   │       ├── anti_bypass_rubric.md             # Counterexamples and verifier checks
│   │       └── directive_ledger_template.md      # Reusable ledger, inventory, and verification templates
│   └── opencodex-astra/
│       ├── SKILL.md                              # OpenCodex Astra audit/fix skill with prefix-cache & effort tiering
│       ├── scripts/
│       │   └── ask_astra.py                      # Streaming OpenCodex client with --cache-file & runaway budget pause
│       └── templates/
│           └── zero_omission_audit_prompt.md     # Exception-first + inline-patch zero-omission audit template
├── hooks/
│   ├── evidence_gate.py                          # Persistent fidelity evidence checks
│   └── enforce_trustworthy_worker.py             # Zero-dependency Python 3 + SQLite mechanical enforcer
└── tests/
    ├── test_panel.py                             # Peer exchange, dissent and revision checks
    ├── test_evidence_gate.py                    # Scope, review and evidence retention
    ├── test_hooks_and_generalization.py          # Lifecycle and workspace checks
    └── test_swarm_proxy.py                       # Offline relay, concurrency and mixed-agent tests
```

## Installation

### Global Antigravity Plugin (Always-On Across All Workspaces)

```bash
git clone https://github.com/project-parr0t/trustworthy-worker-agent ~/.gemini/config/plugins/trustworthy-worker-agent
```

### Workspace-Scoped Plugin

```bash
git clone https://github.com/project-parr0t/trustworthy-worker-agent .agents/plugins/trustworthy-worker-agent
```

> **Interpreter note**: `hooks.json` invokes `python hooks/enforce_trustworthy_worker.py` (standard on Windows and modern Python environments). On Unix systems where only `python3` is on `PATH`, ensure `python` resolves to Python 3 or update `hooks.json`.

## Running the Verification Suite

```bash
python -m unittest discover -s tests -v
```
The suite checks shipped metadata and links, real hook messages, isolation
of ordinary tasks and retention of strict obligations. To check model behavior
in an enabled host, start fresh conversations and inspect the skill reads.

- Call the entry skill alone. Expect Light and only a question about the goal.
- Ask for an ordinary edit without naming the plugin. Expect the entry skill
  and no manager or audit references. Repeat with a mode name in quoted data.
- Try Targeted, Heavy and Orchestrated. Check for a changed strategy
  after a failed attempt, seven steps without delegation, or per-worker
  assignments without unapproved launches, respectively.
- In Prepare compare a small AGY task, a non-AGY panel with messaging only,
  and a single-agent host. Confirm the recommendation and Swarm availability.
- In Swarm check that actual auditors challenge one another. Ask for a
  separate swarm_dogfighting round and introduce an unresolved objection.
  Verify the moderator withholds consensus until everyone accepts a revision.

## 전수 검증과 결과 제출

전수 검증이나 의미론적 동등성을 명시한 작업에서는 사용자 지시 원문을 보존합니다. 추가 요청마다 새 사례를 연결하고 각 사례의 실제 입력, 기대 결과, 관측 결과, 실행한 빌드와 독립 검토 근거를 남겨 주세요. 기존 사례나 실패한 회차를 삭제할 수 없습니다. 일반 작업에는 이 제출 절차가 필요하지 않습니다.

기본 파일은 작업 루트의 trustworthy-evidence.json입니다. 별도 경로를 사용하시면 최초 실행 전 TWA_EVIDENCE_FILE을 지정해 주세요. 같은 작업에서 모든 훅과 검사기가 같은 경로와 TWA_STATE_DB를 사용해야 합니다.

    python -B hooks/enforce_trustworthy_worker.py check-evidence ./trustworthy-evidence.json

검사 결과는 JSON으로 출력됩니다. PASS와 종료 코드 0이 함께 있어야 합니다. 누락된 항목은 reasons에 표시됩니다. 호스트에서 차단한 작업은 해당 원인을 바로잡은 뒤 다시 검사해 주세요. 제출할 수 없을 때는 BLOCKED와 남은 근거를 명시합니다. 일반 확인 창을 추가하지 않습니다.

[작성 규격과 예시](skills/epistemic-execution-audit/references/directive_ledger_template.md)와 tests/test_evidence_gate.py에 재현 가능한 예시가 있습니다. 로컬 기록은 관찰자가 실제로 독립적이었는지 인증하지 못합니다. 저장소 외부의 실행이나 호스트가 전달하지 않은 대화도 자동으로 검사할 수 없습니다.
