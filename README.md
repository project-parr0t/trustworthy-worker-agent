# Trustworthy Worker Agent

A universal, domain-agnostic **Antigravity plugin** (always-on rules + cognitive audit skill + mechanical lifecycle hooks) designed to eliminate recurring autonomous-agent failure modes—especially **acknowledging rules in prose while silently bypassing them in execution**.

## Honest Enforcement Matrix

This plugin separates what is **mechanically enforced** at the hook handler level from what is **host-bounded** or **protocol-governed**—explicitly disclosing Antigravity's documented host boundaries (`hooks.md`):

| Invariant / Guard | Enforcement Tier | Runtime Mechanism & Boundary |
| :--- | :--- | :--- |
| **GPG bypass flags (`--no-gpg-sign`, `commit.gpgsign=false`), `git --no-verify`** | `MECHANICALLY_ENFORCED` (handler-level) | `PreToolUse` quote-aware deny on recognized bypass flags |
| **Live outgoing `git push` GPG check & per-repo commit audit** | `MECHANICALLY_ENFORCED` (handler-level) | `PreToolUse` enumerates outgoing commits for recognized `git push` commands and requires GPG status `G`/`U` (denying unsigned/indeterminate commits and reconciling per-repo state); `PostToolUse` audits commit-creating git commands |
| **Target-bound anti-tampering (state DB, plugin config, plugin source)** | `MECHANICALLY_ENFORCED` (handler-level) | Direct file tools & recognized shell mutations cannot edit the SQLite state DB; `config.json` and plugin files require explicit file-specific affirmative user authorization (no package-wide wildcard or negated wording) |
| **Persistent Read-Only Audit Mode** | `MECHANICALLY_ENFORCED` (handler-level) | `READ_ONLY` persists across neutral follow-ups, generic continuations, questions, quotes, and negated instructions until explicit affirmative write authorization; denies recognized mutating shell commands (including `git add`), auto-allows only complete single-command safe read-only forms, escalates unknown shell commands via `force_ask`, and captures pre-execution snapshots for retrospective git content-diff detection |
| **Versioned Direct-Read Verify-Before-Write & Compaction Invalidation** | `MECHANICALLY_ENFORCED` (handler-level) | Requires strict `direct_read` provenance with valid SHA-256 + `mtimeNs` + `size` freshness check per context epoch in ACID SQLite (`PLUGIN_DATA`/user state dir); edits invalidate prior read receipts; compaction `CHECKPOINT` or transcript rotation increments epoch |
| **Handler-level fail-closed schema & parse guard** | `MECHANICALLY_ENFORCED` (handler-level) | Malformed JSON, missing path/command args, or state corruption emit explicit `deny` on `PreToolUse`. *(Host boundary: per Antigravity docs, missing Python or hook timeout in user/workspace hooks fails open on the host side.)* |
| **Post-edit verification gate & Pre-proposal `[자체 점검]` ordering** | `HOST_BOUNDED` | `Stop` blocks premature stop when git content revision (`HEAD` + `status -uall` + `git diff HEAD` + untracked file hashes, tracking completeness) changed or became unavailable since the last non-informational test/build/lint tool success (`git verify-commit`, `pip show pytest`, `--help`, `--version`, `-V`, `--fixtures` never clear code verification; verbose `-v` is accepted), or when proposals omit a preceding non-empty `[자체 점검]` / `[Self-Audit]`. Bounded to 1 continuation per turn via `continuationActive`; unresolved obligations persist across turns. *(Host boundary: `PostToolUse` observes error status, not stdout contents.)* |
| **Semantic baseline equivalence, architecture parity, Stage-2 audit quality & efficiency hygiene** | `PROSE_AND_SKILL_PROTOCOL` | Always-on `rules/AGENTS.md` + `epistemic-execution-audit` skill protocol (zero-omission transitive audits, exception-first reporting, inline localized patches, upfront trust-boundary exclusions, conditional Meta-Auditor adjudication, and multi-turn subagent delegation hygiene: pre-sliced complete context packets, right-sized worker scope, phase effort tiering, unified post-batch verification) |

> **Requirements & Language Note**: Requires Python 3.9+ with stdlib SQLite 3.24+ (UPSERT support). State locks, versioned file receipts, content-based workspace revision digests, SQLite transactions, and live GPG signature audits are 100% language-independent. Natural-language directive detection (read-only lock, fidelity tags, self-audit markers) currently includes English and Korean patterns.

## Plugin Structure

```text
trustworthy-worker-agent/
├── plugin.json                                   # Native Antigravity plugin manifest
├── hooks.json                                    # Lifecycle hooks (SessionStart, PreInvocation, PreToolUse, PostToolUse, Stop)
├── rules/
│   └── AGENTS.md                                 # Always-on consolidated policy (< 24 KB)
├── skills/
│   ├── epistemic-execution-audit/
│   │   ├── SKILL.md                              # 7-step cognitive & execution audit protocol
│   │   └── references/
│   │       ├── anti_bypass_rubric.md             # Taxonomy of agent self-deception & rejection triggers
│   │       └── directive_ledger_template.md      # Reusable ledger, inventory, and verification templates
│   └── opencodex-astra/
│       ├── SKILL.md                              # OpenCodex Astra audit/fix skill with prefix-cache & effort tiering
│       ├── scripts/
│       │   └── ask_astra.py                      # Streaming OpenCodex client with --cache-file & runaway budget pause
│       └── templates/
│           └── zero_omission_audit_prompt.md     # Exception-first + inline-patch zero-omission audit template
├── hooks/
│   └── enforce_trustworthy_worker.py             # Zero-dependency Python 3 + SQLite mechanical enforcer
└── tests/
    └── test_hooks_and_generalization.py          # Automated schema, concurrency, git, and hygiene test suite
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
