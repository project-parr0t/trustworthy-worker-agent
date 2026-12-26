---
name: opencodex-astra
description: >-
  Consult, review with, or collaborate with the local astra (gpt-6.3-astra) model
  via an OpenCodex / OpenAI-compatible HTTP proxy server (default 127.0.0.1:10100).
  Use for an explicit Astra consultation or its advanced tool loop. For designated swarm relays use swarm-proxy.
---

# OpenCodex Astra Collaboration Skill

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
  - **Pre-Slice Rule**: Always pre-slice exact file ranges (`--file path:start-end`) instead of letting Astra spend 20+ exploratory turns reading entire 300KB dumps, and never launch 4+ long-turn high-effort agents concurrently.

## Latency, Effort Tiering & Token-Efficient Zero-Omission Audit Rules
1. **Tier `--effort` to task complexity — NEVER default blindly to `--effort high`**:
   - `--effort high`: Round 1 primary zero-omission adversarial audits, architecture design, security/parser/determinism algorithms, and complex multi-file patches (`>= 4` issues).
   - `--effort medium`: Round 2+ re-audits (verifying fixes + regression check), localized 1–3 item fixes, standard feature implementation, and Meta-Auditor adjudications.
   - `--effort low`: Narrow surgical fixes (1–20 lines), compile-error batches, targeted test updates, and small diff-only sign-offs.
2. **Prefix-Cache Stability (`--cache-file` + Consecutive Packet Execution)**:
   - Pass immutable ground-truth specs / reference dumps via `--cache-file` (placed FIRST) and mutable code/diff/findings via `--file` (placed AFTER).
   - Run `Audit v1 → Fix → Re-Audit v2 → Meta-Auditor` for the same packet consecutively (within KV-cache TTL ~5–10 min) so the static prefix stays hot.
   - Avoid prepending per-line `12345: ` numbers to large mutable files (a 1-line edit shifts every subsequent line number and invalidates downstream prefix cache + adds ~8% formatting tokens); use section headers + periodic line markers (e.g., every 50 lines) instead.
3. **Exception-First Audit Output + Inline Patch (Eliminate Redundant Output & Fix Round-Trips)**:
   - Keep **100% Zero-Omission inspection** (never skip symbols or callee bodies), but require a **compact 1-line PASS ledger** (`PASS_SYMBOLS: ...`) instead of repeating hundreds of lines of PASS prose/tables every round.
   - For `<= 3` localized confirmed mismatches, instruct Astra to emit ready-to-apply `<<<FILE>>> / <<<TARGET>>> / <<<REPLACEMENT>>> / <<<END>>>` blocks directly inside `FIX_SPEC` (see [templates/zero_omission_audit_prompt.md](./templates/zero_omission_audit_prompt.md)) so no separate `FIX` round-trip is needed.
   - Use a separate `FIX` call only when `>= 4` complex/cross-file mismatches require dedicated patch synthesis.
4. **Upfront Trust Boundary & Round >= 3 Meta-Auditor Gate**:
   - Declare the actual production trust boundary upfront in every audit prompt (normal defined-behavior gameplay/runtime parity; exclude C++ UB/OOB memory corruption replication, side-effect-free pure-getter call-count nitpicks, and unreachable synthetic host mocks).
   - At **Round >= 3**, if remaining mismatches are `<= 3` and newly introduced or disputed, invoke a compact **Meta-Auditor (`--effort medium`)** immediately rather than oscillating through Rounds 4–14.
5. **Surgical Patches for Existing Files — NEVER Regenerate Whole Files**:
   - When modifying existing files, pass only the relevant file/line range (`--file path:start-end`) and instruct `gpt-6.3-astra` to return compact `TARGET` / `REPLACEMENT` blocks (or unified diff) instead of re-emitting 500–2,000 lines verbatim.
6. **Mechanical Micro-Fix Exception & Batching (No 1-Line Proxy Round-Trips)**:
   - Within an explicit Astra assignment, all substantive work MUST still run through `gpt-6.3-astra` with verified `RECEIPT`.
   - **Purely mechanical 1–5 line build/compile fixes** (missing `import`, package/identifier typo, constructor argument order mismatch explicitly diagnosed by `javac`/compiler, trivial test assertion/import wiring) MAY be applied directly by the worker **without** an extra HTTP proxy round-trip (unless the user explicitly mandates Astra-only for all edits), provided zero design/algorithm/security semantics change and the final diff is still reviewed by `gpt-6.3-astra`.
   - When non-trivial compile or test errors remain, **batch all errors from the run into ONE `--effort low` or `medium` patch call** instead of firing one call per line/error.

## Thin-Relay & Audit Receipt Verification
- Every `astra-*` worker MUST act strictly as a **thin I/O relay** into `ask_astra.py` (never author substantive modules or review code/images solo on the wrapper model when an Astra review is requested; only the mechanical 1–5 line compile/wiring exception above is permitted locally).
- Every genuine `ask_astra.py` HTTP 200 call appends a JSONL entry with `receipt`, `agent`, `model`, `effort`, `elapsed_s`, `files`, `cache_files`, `prompt_cache_key`, `images`, `chars`, `usage`, and `out` to `<SKILL_DIR>/ask_astra_audit.log` (or the configured `--audit-log` / `OPENCODEX_ASTRA_AUDIT_LOG` path).
- Confirm `OK RECEIPT=<8-hex> model=... effort=... elapsed=...s ...` in stdout, read the generated `--out` file via `read_file`, and report `RECEIPT=<8-hex>` alongside `--out` so the coordinator can verify the call against the audit log.
