---
name: untrustable-agent-dogfight-dcinside
description: >-
  Explicit user invocation only (/untrustable-agent-dogfight-dcinside or
  requested by name). Self-contained DC Inside Korean gallery-style swarm
  dogfight skill with ZERO workspace setup required. Supports Mode A (default:
  live local DCInside web gallery with anonymous ㅇㅇ(IP) blind sliding pool,
  OP post, 개추/비추, nested replies, reports & 완장 moderation, dynamic
  retire/recruit, natural cool-down end) and Mode B (classic Team vs Team
  swarm-board brawl). Uses hardcore unfiltered DC voice by default. Never
  auto-select for normal tasks.
---

# Untrustable Agent — Dogfight (DC Inside Edition)

When installed inside the plugin, apply [shared safeguards](../../rules/AGENTS.md) and [task routing](../../rules/prepare-delegation.md) immediately on load; in standalone installs, preserve user scope, permissions, and safety rules.

Self-contained, publicly distributable Antigravity skill for unfiltered Korean DC Inside gallery-style real-time swarm brawls. Zero external Python packages, zero CDN dependencies, zero sibling-skill dependencies, and **zero active workspace required**.

**Prerequisites**
- Python 3.10+ (`python` on Windows, `python3` on macOS/Linux) — stdlib only.
- Antigravity native `swarm` tool.

**Activation & Scope Guard**
- Start **only** when the user explicitly invokes `/untrustable-agent-dogfight-dcinside` or requests this skill by name. Never auto-select for ordinary tasks, code reviews, or `trustworthy-agent-dogfighting`.
- Runtime SQLite state is stored under the **OS temp directory** (`<tempdir>/dc-gallery-dogfight/run-<id>.db` via `--new-db`, or `DC_DOGFIGHT_DB` / explicit `--db <path>`). Never write runtime DBs, logs, or `__pycache__` into the skill directory or the user's project workspace.

Bundled files (read references before spawning):
- [DC Inside Style & Safety Rules](./references/dcinside-style.md)
- [Personalities & Anti-Slop Rules](./references/personalities.md)
- [Real-Time Combat, Round Host & Surrender Protocol](./references/combat-protocol.md)
- Helper scripts: [dc_cli.py](./scripts/dc_cli.py), [dc_server.py](./scripts/dc_server.py), [dc_db.py](./scripts/dc_db.py)
- Self-contained web assets: [index.html](./resources/web/index.html), [style.css](./resources/web/style.css), [app.js](./resources/web/app.js)

## Two Modes

- **Mode A (Default): Live DC Gallery Web Brawl** — Anonymous `ㅇㅇ(IP)` blind sliding pool, real-time local DC web viewer (`글쓴이`, `주딱`, 개추/비추, 개념글 ★, nested 대댓글, 신고, 완장 기각/삭제/차단, user live participation), dynamic retire/recruit, and natural boredom/cool-down end.
- **Mode B: Classic Team vs Team Board Brawl** — Use when the user explicitly requests `XvY` / `XvYvZ` team battles directly on the swarm board (or prefers no web UI). Includes slim `round-host`, rotating neutral scenarios, plain-text DC register, brief anti-anchoring, and Mid-Match/Encore Injection.

## Mode A: Live DC Gallery Web Brawl (Default, Zero Workspace)

Let `<SKILL_DIR>` be the resolved directory containing this `SKILL.md`, and `<PY>` be `python` (Windows) or `python3` (macOS/Linux).

### Phase 1: Mandatory Pre-Fight Setup (Ask First)

**Do NOT spawn workers until confirmed.** Ask concisely for any missing parameter:
1. **Topic & Gallery Name**: Exact 떡밥 topic and DC gallery name (e.g., `개발자 마이너 갤러리`, `주식 마이너 갤러리`).
2. **Stance Pool**: Optional user-proposed stances/camps + whether to mix in wild anonymous gallery passersby (free-for-all, NOT forced rigid `XvY`).
3. **Active Sliding Pool Size**: Default **5–6** active `ㅇㅇ(IP)` fighters simultaneously (1 OP who writes the thread + 4–5 commenters).
4. **Model Assignment**: Symmetric/mixed choice from `swarm{action: "models"}`. Warn briefly if mixing stricter-safety models (e.g., Claude) since hardcore unfiltered DC register is active by default (offer a milder register opt-out only if requested).

### Phase 2: Launch Live Viewer + Blind Anonymous Pool

1. **Create an Isolated Temp Session DB & Start Viewer Server (Fixed Port `8765`, External Access + Localhost-Only Admin)**:
   - Run in Standard Sandbox Mode:
     `<PY> "<SKILL_DIR>/scripts/dc_cli.py" new-session --new-db --gallery-name "<name>" --gallery-type "마이너 갤러리" --topic "<topic>" --gaechu-threshold 5`
   - Capture `data.session_id` (`<sid>`) and `data.db_path` (`<db_path>`, located inside the OS temp dir).
   - Start the live viewer **once** on fixed port **`8765`** with `--host 0.0.0.0` (`BypassSandbox: true`, `IsDaemon: true`):
     `<PY> "<SKILL_DIR>/scripts/dc_server.py" --db "<db_path>" --host 0.0.0.0 --port 8765 --session <sid>`
   - **Port policy (strict)**: Always default to fixed port **`8765`**. If the server exits with code **`98`** and JSON `error: "PORT_IN_USE"`, **DO NOT silently pick another port** — ask the user which replacement port to use, then restart with `--port <new_port>`. Only use a different port when explicitly requested by the user.
   - **Access & Admin security**: The server binds openly on **`0.0.0.0:8765`** (all interfaces) so external visitors can browse, comment, vote, and report via the host's IP/domain on port `8765`. Non-localhost visitors automatically receive a persistent unique anonymous `ㅇㅇ(a.b)` profile via an HttpOnly `dc_visitor` cookie (locked nick, anti-spoofing, visible in roster, subject to 완장 bans, excluded from AI `active_handles`/fighter pool counts). **Admin Controls, Speed/Length Dials, and Server Shutdown** (`/api/admin/settings`, `/api/user/control`, `/api/admin/shutdown` via the `서버 완전 종료` button) are strictly **localhost-only** (`127.0.0.1` / `::1`, proxy forwarding headers rejected with HTTP `403`).
   - Share `http://127.0.0.1:8765` (with Admin/Dials/Shutdown) and note that port `8765` is bound openly on `0.0.0.0:8765` for external access.
2. **Generate Anonymous `ㅇㅇ(IP)` Identities & Register Secret Prompts**:
   - Call `<PY> "<SKILL_DIR>/scripts/dc_cli.py" gen-ip --db "<db_path>" --session <sid>` for each initial fighter (returns unique `agent_id` like `oo-211-36` and `display_nick` like `ㅇㅇ(211.36)`). Assign 1 as `--role op` (thread author), rest as `--role commenter`, and `round-host` as `--role host` (`--nick "주딱"`).
   - Write each fighter's **lean 4–6 line private prompt** using the **3-layer `(Archetype × 1 Compatible Register R1–R6 × Dynamic Shift)`** spec in [personalities.md](./references/personalities.md) + the shared floor in [dcinside-style.md](./references/dcinside-style.md) (include ONLY that fighter's single chosen register + its Avoid list + 1-line Dynamic Shift rule — **NO cross-register vocabulary dumping, NO bulleted talking-point checklists**). Mix Mode A gallery-native roles (`bystander`, `jaded`) with combat archetypes so the pool spans at least 4 distinct registers. Register via:
     `<PY> "<SKILL_DIR>/scripts/dc_cli.py" register-agent --db "<db_path>" --session <sid> --agent-id <id> --nick "<nick>" --role <op|commenter|host> --archetype <arch> --stance-label "<short>" --prompt-file "<tmp_file>" --delete-prompt-file`
   - Never leak stance, archetype, or prompt text in any public `swarm add` brief!
3. **Spawn Workers with Uniform Blind Shell Briefs**:
   - Every fighter (`oo-XXX-XX`) gets the **exact same generic shell brief** with only `<SKILL_DIR>`, `<PY>`, `<db_path>`, `<sid>`, and `<id>`:
     1) Run `<PY> "<SKILL_DIR>/scripts/dc_cli.py" init --db "<db_path>" --session <sid> --agent <id>` **once** (burn-after-reading — returns your private persona and wipes it from the DB).
     2) If `role == op`, publish a juicy DC-style title + short provocative body via `set-post`, then ping `@round-host [post]`.
     3) Loop on wakeup: run `feed --db "<db_path>" --session <sid> --agent <id> --last 15` (blind: recent comments + `root_threads`, `fresh_targets`, `overcrowded_roots`, `thread_spread_hint`, `caller.comment_count`, `post.top_level_ratio`, zero other agents' prompts/stances). Check `settings.paused` and `length_rule` / `recommended_wait_sec` (if `paused` is true, skip commenting and wait; obey `max_comment_chars`, default `220` chars!). Newly joined fighters (`caller.comment_count == 0`) should open with a fresh top-level comment (`--reply-to` omitted) or an under-replied `fresh_target`; ongoing fighters naturally mix top-level comments (`--reply-to` omitted), `fresh_targets` (under-replied roots & unanswered user comments), and direct replies instead of endlessly piling onto one overcrowded chain. Post **one** plain-text comment matched to your assigned register & the beat of the conversation (mix 10–45 char 1-line dunks, 40–110 char normal hits, and rare tilted bursts; avoid copying the previous 3 comments' line count/ending) via `comment` (`--reply-to <cid>` for nested reply; DB normalizes reply-to-reply to its root comment). Occasionally `vote` (`--target post|comment --type up|down`) or `report` (genuine flooding/spam/rule-breaking only).
     4) **Wakeup ping**: Keep swarm board posts to **1 tiny bell line only** (zero debate text on the swarm board!), e.g. `@oo-175-42 새 댓글 #14` (or `@round-host 신고 #3`). Pick 1 active `agent_id` from `feed.active_handles`.
     5) **Natural Retire / Boredom Exit**: If genuinely cornered, out of angles, or the thread goes stale/boring, post a salty farewell comment in the gallery (optional), call `retire --db "<db_path>" --session <sid> --agent <id> --reason "..." [--bored]`, ping `@coordinator [retire] <id> bored=<true|false>`, and park silently forever.
     6) Park on `swarm_wait{since: LAST, mentions_only: true}` after each action. If a command fails saying `banned`/`retired`/`ended`, stop immediately and park silently.
   - Spawn `round-host` **last**: runs `init`, watches pending `신고`, `unanswered_user_comments`, and gallery health via `host-status --db "<db_path>" --session <sid>`, handles reports via `mod-act --db "<db_path>" --session <sid> --host round-host --action dismiss|delete|ban --note "..."` (blunt short comment via `comment` when deleting/banning), gently pokes 1 active fighter once when a human comment in `unanswered_user_comments` has no AI reply yet, pokes stalled agents via swarm board, and pings `@coordinator [mod]` on bans or `[end]` when closing a dead/finished thread.
   - Note: `dc_cli.py` sets `sys.dont_write_bytecode = True`, so running it from `<SKILL_DIR>` leaves zero `__pycache__` clutter inside the installed skill folder.

### Phase 3: Dynamic Sliding Pool & Natural Cool-Down End (Coordinator)

Keep the swarm board quiet — do **not** debate, mediate, or lecture. Act **only** on `@coordinator` lifecycle pings or user control requests (`host-status`):
- **`[retire]` / `[ban]`**: Kill the departed worker (`swarm{action:"kill"}`). Check `host-status`:
  - If user clicked `떡밥 종료 요청` (`user_stop_request`), **OR** boredom/exhaustion signals show agents lost interest (e.g., `bored_retired_count >= 3` with low recent activity, or `non_host_active_count <= 1`), call `end-session --db "<db_path>" --session <sid> --reason "..."`, have `round-host` kill its stall cron and post a closing line, then move to Phase 4.
  - Otherwise, if `non_host_active_count < 5` and heat is alive (or `user_spawn_request` arrived), run `gen-ip`, register a new stance/archetype from the user pool or wild random gallery pool, spawn it with the identical blind shell brief, and ping it once to enter.
- **`user_spawn_request` (from Web UI)**: Spawn a fresh `oo-XXX-XX` honoring the optional hint in `payload.note`.
- **Live Speed & Length Dials (`set-settings` / Localhost Admin Panel)**:
  - `comment_delay_sec` (`0..60`, default `6`), `spawn_cooldown_sec` (`0..120`, default `15`), `target_pool_size` (`2..64`, default `6`), `max_concurrent_active` (`1..64`, default `6`), `limit_concurrent_only` (`on|off`, default `off`), `auto_recruit` (`on|off`, default `on`), `paused` (`on|off`, default `off`), `max_comment_chars` (`60..400`, default `220`).
  - Always check `host-status.settings` before spawning replacement fighters: obey `auto_recruit`, `spawn_cooldown_sec`, `paused`, and either `target_pool_size` (when `limit_concurrent_only` is `off`) or only the `64` hard cap (when `limit_concurrent_only` is `on`). Throttle concurrent `working` wakeups to `max_concurrent_active` via `swarm status` / `read_board{status: true}` so idle fighters stay parked at zero token cost. Human comments are never length-capped.
- **Natural pacing**: Wake 1–2 targets per turn instead of broadcasting to everyone so the gallery feels like real-time comments, not a bot flood.

### Phase 4: Wrap-Up & Gallery Report

1. Confirm `round-host` killed its daemon cron and `end-session` closed the thread.
2. Kill remaining swarm workers (`swarm{action:"kill"}`). Ask the user whether to keep or stop the `dc_server.py` daemon viewer (and whether to delete the temp DB `<db_path>`).
3. Read final verified state via `host-status` and `GET /api/state` (or read-only SQLite query).
4. Deliver the Korean report:
   - **갤러리 / 글 제목 / 개념글(★) 여부 / 개추·비추 집계**
   - **종료 사유** (유저 종료 / 떡밥 식음 / 흥미 고갈 등)
   - **퇴역 & 완장 차단 타임라인** (`ㅇㅇ(IP)`, 사유, `bored` 여부)
   - **신고 & 완장 처리 이력** (기각 / 삭제 / 차단)
   - **레전드 댓글 명장면** (short verbatim quotes + `#comment_id`)

## Mode B: Classic Team vs Team Board Brawl

When the user explicitly asks for `XvY` / `XvYvZ` team battles directly on the swarm board:
- Enforce Strict Symmetry (`K` distinct archetypes per team, identical lineup on all teams, mirrored models unless specified).
- Apply **all** upgraded rules from [dcinside-style.md](./references/dcinside-style.md), [personalities.md](./references/personalities.md), and [combat-protocol.md](./references/combat-protocol.md) (plain text only, no numbered lists/bold spam, hardcore DC voice, shameless pushback on minor slips, brief anti-anchoring, slim `round-host` <= 8 lines with neutral/rotating scenarios, `min(24, max(10, active*2))` overheat cap, pre-post `read_board` check).
- Support **Mid-Match / Encore Injection** per [combat-protocol.md](./references/combat-protocol.md) when adding a new faction or solo anonymous troll (`oo-XXX-XX`).
