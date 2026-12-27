---
name: opencodex-astra
description: >-
  Consult, review with, or collaborate with the local astra (gpt-6.3-astra) model
  via an OpenCodex / OpenAI-compatible HTTP proxy server (default 127.0.0.1:10100).
  Use for an explicit Astra consultation or its advanced tool loop. For designated swarm relays use swarm-proxy.
---

# OpenCodex Astra Collaboration Skill

Apply [shared safeguards](../../rules/AGENTS.md) and
[task routing](../../rules/prepare-delegation.md) immediately on load, before
acting. Read either rule if absent from context. Keep both active through
handoffs, mode changes and reporting. Restore them first on resume or reset.
If unavailable, preserve user scope, permissions and evidence requirements,
stay solo and disclose the missing rules before dependent work.

For a designated swarm relay, follow **swarm-proxy** instead. Use this skill whenever the user asks to consult, review with, critique, or generate narrative/design/balance content with the **`astra`** (`gpt-6.3-astra`) model.

## Critical Connection Rules

1. **Do NOT spawn the `ocx` CLI daemon yourself.** Query the running OpenCodex HTTP proxy server directly.
2. **Endpoint**: Defaults to `http://127.0.0.1:10100/v1/chat/completions` (overridable via `--url` or `OPENCODEX_ASTRA_URL`). To inspect available models, query `GET <base_url>/v1/models`.
3. **Model ID**: Defaults to `"gpt-6.3-astra"` (overridable via `--model` or `OPENCODEX_ASTRA_MODEL`).
4. **Sandbox Rule**: HTTP requests to `127.0.0.1:10100` (or an external proxy host) typically require network/localhost access outside a restricted terminal sandbox. Write prompt/script inputs inside `<Artifact Directory Path>/scratch/` in sandboxed mode, and run **only** the HTTP script call with `BypassSandbox: true` when the sandbox blocks localhost/network sockets (set `NotificationTimeoutSeconds: 180` for longer reasoning calls).

## Quick Usage (Helper Script)

Resolve `<SKILL_DIR>` to the directory containing this `SKILL.md` file, and invoke the bundled helper script at [ask_astra.py](./scripts/ask_astra.py):

**POSIX (`bash` / `zsh`)**:
```bash
python3 "<SKILL_DIR>/scripts/ask_astra.py" \
  --system "You are a technical, narrative, and UI/UX reviewer." \
  --prompt-file "<scratch>/prompt.txt" \
  --out "<scratch>/response.md" \
  --effort medium
```

**Windows (`PowerShell`)**:
```powershell
python "<SKILL_DIR>/scripts/ask_astra.py" `
  --system "You are a technical, narrative, and UI/UX reviewer." `
  --prompt-file "<scratch>/prompt.txt" `
  --out "<scratch>/response.md" `
  --effort medium
```

### Arguments & Environment Overrides
- `--url`: Endpoint URL (defaults to `OPENCODEX_ASTRA_URL` or `http://127.0.0.1:10100/v1/chat/completions`)
- `--model`: Model identifier (defaults to `OPENCODEX_ASTRA_MODEL` or `gpt-6.3-astra`)
- `--api-key`: Optional Bearer token (defaults to `OPENCODEX_ASTRA_API_KEY` if set)
- `--system` or `--system-file`: Optional system prompt string or UTF-8 file path
- `--prompt` or `--prompt-file`: User prompt string or UTF-8 file path
- `--cache-file`: Repeatable immutable UTF-8 reference file (supports `:start-end`) placed at the **very front** of the prompt (before `--prompt`/`--file`) and hashed into the stable default `prompt_cache_key`. Use for static ground-truth specs/reference dumps so consecutive `Audit → Fix → Re-Audit → Meta-Auditor` calls share the same KV-cache prefix.
- `--file`: Repeatable UTF-8 mutable source/context file path (supports optional `:start-end` line ranges, e.g. `--file src/Foo.java:40-120`). **Prefer `--file` over writing throwaway Python concatenator scripts.**
- `--prompt-cache-key`: Optional explicit routing key; if omitted, stably derived from `model` + static prefix (never timestamps or `--out`).
- `--compact-threshold-ratio`: In `--agent-mode`, compacts old tool outputs only once estimated tokens reach this fraction of `--max-turn-tokens` (default `0.65`) so mid-run prefix KV cache stays warm.
- `--image`: Repeatable PNG/JPG/WEBP path for native multimodal vision input. **Mandatory for all art, sprite, and UI visual reviews** so the target model inspects the actual pixels directly rather than relying on the wrapper model.
- `--agent`: Optional caller worker name recorded in the audit log
- `--out`: Output UTF-8 markdown file path (also prints `RECEIPT=<8-hex>`, `elapsed=<N>s`, and usage summary to stdout)
- `--audit-log`: Audit JSONL path (defaults to `OPENCODEX_ASTRA_AUDIT_LOG` or `<SKILL_DIR>/ask_astra_audit.log`)
- `--effort`: `low` | `medium` (default) | `high` | `xhigh` | `max` | `ultra` | `persistent`
- `--max-tokens`: Defaults to `12000`
- `--timeout` / `--idle-timeout`: Per-read idle timeout in seconds during SSE streaming (defaults to `300`). **Streaming (`--stream`) is enabled by default**: as long as tokens, reasoning, or SSE keepalive chunks continue arriving, total wall-clock duration NEVER triggers a timeout. Pass `--no-stream` only if needed.
- `--stream-log`: Optional file path to tee live streamed output as it arrives.
- `--agent-mode`: Run `gpt-6.3-astra` as a multi-turn autonomous tool-calling agent (`--max-turns`, default `15`).
  - Read-only by default (`read_file` capped at 300L/16KB, `list_dir` 100 entries, `search_text` 40 matches, confined to repeatable `--read-root`).
  - Pass `--allow-write --write-root <dir>` ONLY when explicitly authorized to let Astra directly edit/create files (protected governance/rule files are always hard-blocked).
  - Pass `--allow-shell` ONLY when explicitly authorized to let Astra run shell commands (`powershell` on Windows, `sh` on POSIX).
- **Runaway Cost / Token Circuit Breaker (MANDATORY)**:
  - `--max-uncached-tokens` (default `400000`), `--max-total-tokens` (default `800000`), `--max-turn-tokens` (default `90000`), `--keep-recent-tool-turns` (default `2`, compacts older bulky tool outputs once `--compact-threshold-ratio` is reached).
  - If any token budget is exceeded or projected to be exceeded before the next turn, `ask_astra.py` **IMMEDIATELY HALTS**, writes `<out>.budget_pause.json`, prints `BUDGET_EXCEEDED_CONFIRM_REQUIRED`, and exits with code **`42`**.
  - **Calling Agent Hard Rule on Exit Code `42`**: STOP immediately. NEVER silently raise `--max-uncached-tokens`/`--max-total-tokens` or retry on your own. Report exact token usage, reason, and modified files to the user and ask whether to resume via `--resume-checkpoint <path>` with a user-approved limit, narrow scope, or abort.
  - Supply focused ranges with complete dependencies. Respect the user's concurrency,
    context and cost limits. Never reduce required coverage to fit a single call.

## Scope, effort and verification

- Use Astra only for the requested consultation or approved assignment. Heavy
  is a single-session workflow. Resolve a conflicting request before any call.
  For a designated relay follow the transport protocol in `swarm-proxy`.
- Choose effort by uncertainty and consequences. Use low for mechanical changes,
  medium for well-specified work and higher effort for unresolved design or
  difficult verification. A narrow change may still affect a critical invariant.
  Respect the assigned effort and provider budget.
- Put stable reference inputs first with `--cache-file` and mutable files after
  them with `--file`. Reuse a stable prefix for related checks. Re-read changed
  inputs and invalidate stale conclusions.
- For explicitly exhaustive comparisons, fill in the
  [audit prompt](templates/zero_omission_audit_prompt.md) with the actual
  scope, authoritative source, candidate and trust boundary. Include complete
  transitive dependencies on both sides. Split oversized scopes into complete
  packets and reconcile all packets before an overall verdict.
- Request localized patches only when authorized and unambiguous. For interacting
  changes, agree on the shared contract before patching. Keep verified items
  compact and require evidence for each mismatch. Recheck the final candidate.
  Escalate disputed findings according to their impact and reproducibility
  within the approved review process. Never infer severity from the issue
  count, language or round number.
- Keep substantive work with the assigned model. Where local edits are authorized
  and the request permits them, only unambiguous mechanical wiring corrections
  may be applied locally. Return the combined diff for the required Astra review.
  Keep unresolved errors together with their diagnostics.

## Thin-Relay & Audit Receipt Verification
- Every `astra-*` worker MUST act strictly as a **thin I/O relay** into `ask_astra.py` (never author substantive modules or review code/images solo on the wrapper model when an Astra review is requested; only the mechanical wiring exception above is permitted locally).
- Every genuine `ask_astra.py` HTTP 200 call appends a JSONL entry with `receipt`, `agent`, `model`, `effort`, `elapsed_s`, `files`, `cache_files`, `prompt_cache_key`, `images`, `chars`, `usage`, and `out` to `<SKILL_DIR>/ask_astra_audit.log` (or the configured `--audit-log` / `OPENCODEX_ASTRA_AUDIT_LOG` path).
- Confirm `OK RECEIPT=<8-hex> model=... effort=... elapsed=...s ...` in stdout, read the generated `--out` file via `read_file`, and report `RECEIPT=<8-hex>` alongside `--out` so the coordinator can verify the call against the audit log.
