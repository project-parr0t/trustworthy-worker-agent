# Trustworthy Worker Agent

Trustworthy Worker Agent is an [Antigravity plugin](https://antigravity.google/docs/plugins/)
that helps agents check their work against your request. It starts with one
agent in **Light** mode. You can ask for a deeper solo review, divide work
among specialists, or have independent reviewers challenge each other's findings.

[Install](#install) | [Update](#update) | [Choose a mode](#choose-a-mode) | [Run a panel](#run-a-panel) | [Check evidence](#check-evidence) | [Run tests](#run-tests)

## Install

The hooks use Python 3.9 or later with SQLite 3.24 or later. They use only
the Python standard library. Make sure `python` on the host's `PATH` runs
the intended interpreter, as specified in [hooks.json](hooks.json).

With the [Antigravity CLI](https://antigravity.google/docs/plugins/), install
the plugin and check that `trustworthy-worker-agent` is enabled.

```sh
agy plugin install https://github.com/project-parr0t/trustworthy-worker-agent
agy plugin list
```

For a manual installation, choose **one** location and keep the repository
layout intact.

For the **current workspace**, run this from the project root.

```sh
git clone https://github.com/project-parr0t/trustworthy-worker-agent.git .agents/plugins/trustworthy-worker-agent
```

For **all workspaces**, clone into the global plugin directory.

```sh
git clone https://github.com/project-parr0t/trustworthy-worker-agent.git ~/.gemini/config/plugins/trustworthy-worker-agent
```

## Update

Run the official updater from the plugin root. It only accepts the canonical
repository URL from `plugin.json` and stages legacy non-Git replacements in the
OS temp directory strictly outside any `plugins/` folder so Antigravity never
auto-loads a duplicate copy.

```sh
python -B scripts/update_plugin.py --check
python -B scripts/update_plugin.py
```

For clean Git installations, `git pull --ff-only origin main` is also allowed
when explicitly requested. Avoid creating staging or backup copies inside
`~/.gemini/config/plugins/` or `.agents/plugins/`.

## Try it

Start a new conversation and enter this prompt in Antigravity.

> /epistemic-execution-audit A plan costs 40 dollars before a 25% discount.
> Is the discounted price 32 dollars? Show the calculation.

The agent should use **Light** and catch the error. A 25% discount saves
10 dollars, bringing the price to **30 dollars**. No team or model relay is needed.

The [entry skill](skills/epistemic-execution-audit/SKILL.md) uses the current
goal when called without arguments. If there is no goal, it asks for one.
Antigravity can also [select skills from a request](https://antigravity.google/docs/skills/).
Use the slash command when you want to invoke the skill explicitly.

## Choose a mode

**Light mode runs automatically by default** whenever this plugin is installed
and enabled—no slash command is required (`/trustworthy-agent-light` is also
available explicitly). Put another mode after `/epistemic-execution-audit` and
before your request, or use its explicit user shortcut (`/trustworthy-agent-targeted`,
`-heavy`, `-orchestrated`, `-swarm`, `-dogfighting`). All non-Light shortcuts
are for direct user invocation only. A resumed task keeps its assignment.
Quoting a mode name in the material under review leaves the current mode unchanged.

| Mode | User command | When to use it | How it finishes |
| --- | --- | --- | --- |
| [Light](skills/epistemic-execution-audit/SKILL.md#light) | `/trustworthy-agent-light` | A focused edit, calculation, or review | One agent does the work, questions a key assumption, and checks the result. |
| [Targeted](skills/epistemic-execution-audit/references/targeted.md) | `/trustworthy-agent-targeted` | One goal with a clear acceptance test | One agent changes its approach until the test passes or no permitted approach remains. There is no fixed retry limit. |
| [Heavy](skills/epistemic-execution-audit/references/heavy.md) | `/trustworthy-agent-heavy` | A thorough audit in one session | One agent completes all seven steps, including a review of its own evidence, without delegating or consulting another model. |
| [Orchestrated](skills/trustworthy-prepare/SKILL.md) | `/trustworthy-agent-orchestrated` | Separate assignments that must work together | A coordinator assigns owners, skills, effort, and checks, then verifies the integrated result. |
| [Swarm](skills/epistemic-execution-audit/references/swarm.md) | `/trustworthy-agent-swarm` | Independent expert reviews of the same work | At least two auditors test each other's claims and report findings and unresolved disagreements. |
| [`swarm_dogfighting`](skills/epistemic-execution-audit/references/swarm_dogfighting.md) | `/trustworthy-agent-dogfighting` | An explicit request for adversarial debate until agreement | Participants defend different positions and revise one proposal until everyone agrees or the moderator reports an impasse. |

With **Targeted**, name the failure and a behavior you want to preserve.

> /epistemic-execution-audit Targeted Fix CSV imports so quoted commas stay in
> one field. Check that empty fields still work.

### Ask for a recommendation

> /trustworthy-prepare Which mode should I use to check a renewal notice for
> pricing errors and readability? Recommend only.

[Prepare](skills/trustworthy-prepare/SKILL.md) recommends one mode, explains
why, and lists alternatives. It includes Swarm on Antigravity and wherever
a panel can run. It identifies two relevant perspectives, the available
communication channel, and any limits. A recommendation alone starts no
sessions, creates no board, and incurs no relay charges.

### Plan a team

> /epistemic-execution-audit Orchestrated Plan the API and client changes.
> Limit the team to three concurrent agents, including any monitor.
> Show me the plan before starting.

The coordinator estimates total and peak agent counts, then waits for
approval before launching the team. Each worker gets a solo mode, a scope,
and a check to run. The coordinator checks progress every five minutes by
default, or at milestones if the host lacks timers.

## Run a panel

Use **Swarm** to find problems. Reviewers can disagree about the wording of
a renewal notice even after they confirm the arithmetic.

> /epistemic-execution-audit Swarm Review the renewal notice against the rate
> card. Have a pricing analyst and an editor challenge each other's findings.
> Leave the files unchanged.

Use `swarm_dogfighting` when the participants must agree on a decision.
Only an explicit request activates this mode.

> /epistemic-execution-audit swarm_dogfighting Debate the renewal wording from
> the customer's and billing team's perspectives. Agree on one paragraph that
> states the price and effective date.

Both modes follow the [panel procedure](skills/epistemic-execution-audit/references/panel.md).

1. The coordinator assigns distinct perspectives to at least two independent
   agent sessions. The coordinator and relay agents do not count as reviewers.
2. Participants form their initial views independently. They use the
   [shared board](https://antigravity.google/docs/swarm/) whenever available.
   If the board is unavailable, the coordinator records why and uses direct
   or relayed agent messages. Without a working channel, the panel is blocked.
3. Each participant challenges a peer and answers a challenge. The moderator
   records the evidence, replies, and remaining objections for the same revision.
   In a debate, a revised proposal needs fresh agreement from everyone.

### Check the final round

Save the [round record](skills/epistemic-execution-audit/references/panel.md#check-the-final-round)
in an approved artifact directory. Run this command from the plugin root,
replacing the path with the actual file.

```sh
python -B skills/epistemic-execution-audit/scripts/panel_record.py "<artifacts>/round.json"
```

| Result | Meaning |
| --- | --- |
| `COMPLETE` | The Swarm exchange is complete. Findings and disagreements may remain. |
| `CONSENSUS` | Every debate participant explicitly agreed to the same revision and closed all objections. |
| `BLOCKED` | The record failed validation. Inspect `reason` and resolve the issue before claiming completion. |

The [checker](skills/epistemic-execution-audit/scripts/panel_record.py) validates
the submitted record. The moderator still needs to compare it with the actual
roster and messages, verify the claims, and account for any missing replies.
Neither success status clears a [tracked audit](skills/epistemic-execution-audit/references/swarm.md#tracked-audits)
or authorizes action on the proposal.

## What the hooks check

The [shared rules](rules/AGENTS.md) and [routing instructions](rules/prepare-delegation.md)
apply as soon as any bundled skill loads. They stay in effect across handoffs,
mode changes, and context resets. The [hook handler](hooks/enforce_trustworthy_worker.py)
keeps its state in SQLite.

| Event | What the handler does |
| --- | --- |
| `SessionStart` and `PreInvocation` | Reminds the agent of the rules at startup and after a context reset. Lists pending checks. |
| `PreToolUse` | Checks tool arguments, blocks recognized writes under a read-only lock, and requires a fresh direct read before editing an existing workspace file. It also protects the state database and checks authorization for changes to plugin files. |
| `PostToolUse` | Records file reads, edits, verification attempts, and audit activity. A changed file or a context reset invalidates earlier read receipts. |
| `Stop` | Can request one continuation per turn if verification is stale, an audit is unfinished, or a substantive proposal lacks a preceding `[Self-Audit]`. Unresolved checks persist. |

The host controls [hook execution](https://antigravity.google/docs/hooks/),
tool access, and sandbox permissions. An `allow` response leaves the host's
own checks in place. The handler can miss the effects of an unfamiliar shell
command. A workspace snapshot can reveal a change only after it happens.
The agent must still inspect the result and decide whether it meets your goal.

## Check evidence

An explicit request for exhaustive verification or equivalence can activate
the [evidence ledger](skills/epistemic-execution-audit/references/directive_ledger_template.md#mechanical-ledger-for-exhaustive-work)
in any mode. Choosing Heavy alone leaves the ledger off.

1. Use `trustworthy-evidence.json` in the task workspace by default. To choose
   another path, set `TWA_EVIDENCE_FILE` before starting. Setting this variable
   also activates the ledger. Use the same ledger and state database for the
   hooks and the checker, including any `TWA_STATE_DB` override.
2. Keep each instruction verbatim. Add cases as the scope grows and append
   each round, including failed attempts. Link the tested revision to the
   inputs, expected and observed results, and independent review for each case.
3. After the final edit, rerun the relevant checks. From the plugin root,
   pass the absolute path to the ledger in the task workspace.

```sh
python -B hooks/enforce_trustworthy_worker.py check-evidence "<workspace>/trustworthy-evidence.json"
```

Require both `"status": "PASS"` and exit code `0`. On `BLOCKED`, inspect
`reasons` in the JSON response. Address the missing evidence or report what
remains unverified. The [validator](hooks/evidence_gate.py) checks the records
and known host state. It cannot authenticate reviewers or discover work that
the host never reported. See the [test cases](tests/test_evidence_gate.py)
for working examples.

## Optional model relays

Use [swarm-proxy](skills/swarm-proxy/SKILL.md) only when you explicitly want
to send an approved prompt to another provider. A panel request alone gives
no permission to do so. Provider calls may incur charges.

| Agent | Setup |
| --- | --- |
| [`claude-proxy`](agents/claude-proxy.md) | Sign in to the Claude CLI. Put `claude` on `PATH` or set `TWA_CLAUDE_BIN` to the executable. |
| [`opencodex-proxy`](agents/opencodex-proxy.md) | Use a running OpenCodex server. The default endpoint is `http://127.0.0.1:10100/v1/chat/completions`. Set `TWA_OPENCODEX_URL` and, if needed, `TWA_OPENCODEX_API_KEY` in the worker environment. Remote endpoints require HTTPS. |

The coordinator prepares a separate JSON packet for each assignment outside
the source tree. The worker runs the [relay](skills/swarm-proxy/scripts/relay.py)
once. The coordinator then checks the returned `receipt` offline. For a
Claude packet, run these commands from the plugin root with the actual packet
path and the receipt value returned by the first command.

```sh
python skills/swarm-proxy/scripts/relay.py run --provider claude --packet "<artifacts>/A.json"
python skills/swarm-proxy/scripts/relay.py verify --provider claude --packet "<artifacts>/A.json" --receipt "<receipt>"
```

Read `A.json.result/answer.md` and check the answer against the original
task. The receipt links the packet, reported model, and answer bytes. It
cannot prove which model ran upstream or whether the answer is correct.
A failed call leaves the result directory reserved to prevent duplicate
charges. Investigate the first attempt before submitting a new packet.

For a separate Astra consultation, see [opencodex-astra](skills/opencodex-astra/SKILL.md).
It has its own settings and usage limits.

## Run tests

From the plugin root, run the [test suite](tests/).

```sh
python -B -m unittest discover -s tests -v
```

The suite covers hooks, evidence history, panel records, and relay behavior.
The OpenCodex test starts a temporary loopback server. No provider account is
required.

To check behavior in a live host, start fresh conversations. Try a bare
`/epistemic-execution-audit` with no goal, ask Prepare for advice only, and
inspect the skill reads and session list. Expect a question about the goal
in the first case and a recommendation without any launches in the second.
