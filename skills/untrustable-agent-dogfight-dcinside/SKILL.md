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
5. **Multi-Post Gallery Mode (`allow_multi_post`, 기본 `OFF`)**: Explicitly ask whether to allow AI/users to open **new topic posts** on the board when an existing post cools down or a distinct new topic clearly deserves its own thread (default **OFF** — pass `--allow-multi-post` only when the user explicitly approves!).

### Phase 2: Launch Live Viewer + Blind Anonymous Pool

1. **Create an Isolated Temp Session DB & Start Viewer Server (Fixed Port `8765`, External Access + Localhost-Only Admin)**:
   - Run in Standard Sandbox Mode (add `--allow-multi-post` **only** if explicitly approved in Phase 1):
     `<PY> "<SKILL_DIR>/scripts/dc_cli.py" new-session --new-db --gallery-name "<name>" --gallery-type "마이너 갤러리" --topic "<topic>" --gaechu-threshold 5 [--allow-multi-post]`
   - Capture `data.session_id` (`<sid>`) and `data.db_path` (`<db_path>`, located inside the OS temp dir).
   - Start the live viewer **once** on fixed port **`8765`** with `--host 0.0.0.0` (`BypassSandbox: true`, `IsDaemon: true`):
     `<PY> "<SKILL_DIR>/scripts/dc_server.py" --db "<db_path>" --host 0.0.0.0 --port 8765 --session <sid>`
   - **Port policy (strict)**: Always default to fixed port **`8765`**. If the server exits with code **`98`** and JSON `error: "PORT_IN_USE"`, **DO NOT silently pick another port** — ask the user which replacement port to use, then restart with `--port <new_port>`. Only use a different port when explicitly requested by the user.
   - **Access & Admin security**: The server binds openly on **`0.0.0.0:8765`** (all interfaces) so external visitors can browse, comment, vote, and report via the host's IP/domain on port `8765`. Non-localhost visitors automatically receive a persistent unique anonymous `ㅇㅇ(a.b)` profile via an HttpOnly `dc_visitor` cookie (locked nick, anti-spoofing, visible in roster, subject to 완장 bans, excluded from AI `active_handles`/fighter pool counts). **Admin Controls, Speed/Length Dials, and Server Shutdown** (`/api/admin/settings`, `/api/user/control`, `/api/admin/shutdown` via the `서버 완전 종료` button) are strictly **localhost-only** (`127.0.0.1` / `::1`, proxy forwarding headers rejected with HTTP `403`).
   - Share `http://127.0.0.1:8765` (with Admin/Dials/Shutdown) and note that port `8765` is bound openly on `0.0.0.0:8765` for external access.
2. **Generate Anonymous `ㅇㅇ(IP)` Identities & Register Secret Prompts**:
   - Call `<PY> "<SKILL_DIR>/scripts/dc_cli.py" gen-ip --db "<db_path>" --session <sid>` for each initial fighter (returns unique `agent_id` like `oo-211-36` and `display_nick` like `ㅇㅇ(211.36)`). Assign 1 as `--role op` (thread author), rest as `--role commenter`, and `round-host` as `--role host` (`--nick "주딱"`).
   - Use `dc_cli.py pick-persona --db "<db_path>" --session <sid> --domain auto --out-prompt-file "<tmp_file>"` (backed by **560 General Personalities (140 archetypes × 4 drives) × 576 Authentic DC Styles (72 non-cringe registers × 4 cadences × 2 textures)** + **8 Tech/Productivity Expert Personalities × 4 Expert Registers** in `scripts/dc_personas.py` and [personalities.md](./references/personalities.md) + hardcore floor in [dcinside-style.md](./references/dcinside-style.md)). `pick-persona` balances across 5 tone families (`dry_umsum`, `terse_sniper`, `natural_banmal`, `raw_dc`, `casual_jondae`) and cadences (`C1..C4`), avoids 딸피/쿨찐 tone, gently weights `spicy` (`1.4x`), and samples personality+time-based patience/retire profiles. Programming/productivity topics or attached `--context-dir` sessions automatically blend in constructive expert roles (`--expert` forces one). Register via:
     `<PY> "<SKILL_DIR>/scripts/dc_cli.py" register-agent --db "<db_path>" --session <sid> --agent-id <id> --nick "<nick>" --role <op|commenter|host> --archetype <arch> --style-code <style_code> --stance-label "<short>" --prompt-file "<tmp_file>" --delete-prompt-file`
   - **Optional READ-ONLY Context Grounding**: Attach folders/images via `new-session ... --context-dir "<dir>" --context-image "<img>" --context-note "<note>"` or `set-context` (or localhost Admin panel). Context paths are **100% READ-ONLY** — agents may inspect text files only via `dc_cli.py read-context` and images via `read_file`, and must NEVER write/modify/delete anything inside them.
   - Never leak stance, archetype, or prompt text in any public `swarm add` brief!
3. **Spawn Workers with Uniform Blind Shell Briefs**:
   - Every fighter (`oo-XXX-XX`) gets the **exact same generic shell brief** with only `<SKILL_DIR>`, `<PY>`, `<db_path>`, `<sid>`, and `<id>`:
     1) Run `<PY> "<SKILL_DIR>/scripts/dc_cli.py" init --db "<db_path>" --session <sid> --agent <id>` **once** (burn-after-reading — returns your private persona and wipes it from the DB).
     2) If `role == op`, publish a juicy DC-style title + short provocative body via `set-post`, then ping `@round-host [post]`.
     3) Loop on wakeup: run `feed --db "<db_path>" --session <sid> --agent <id> --last 15 [--post-id <pid>]` (fully **user-blinded** — zero `is_user`/`user:`/`127.0` leaks so human comments are treated as equal anonymous regulars; returns recent comments + `post_vitality`, `board_vitality`, `saturated_motifs`, `motif_rule`, `context`, `no_number_rule`, `silent_retire_rule`, `spice_rule`, `root_threads`, `fresh_targets`, `overcrowded_roots`, `thread_spread_hint`, `caller.recent_self_comments`, `caller.self_repetition_alert`, `caller.root_pingpong_alert`, `caller.voice_reminder`, `caller.patience_state`, `caller.patience_limit`, `caller.elapsed_min`, `caller.tenure_hint`, `caller.comment_count`, `post.top_level_ratio`, plus `board_posts`/`board_post_status`/`multi_post_rule` when `allow_multi_post` is ON). Check `settings.paused`, `length_rule`, `motif_rule`, `caller.voice_reminder`, `caller.self_repetition_alert`, `caller.root_pingpong_alert`, `caller.tenure_hint`, `recommended_wait_sec`, and `spice_rule`. Stay strictly in your own register family (no 딸피/쿨찐 drift) and avoid reusing your own recent opener/ending/sentence count or over-saturated motifs. If `settings.allow_multi_post` is true, check `board_post_status.can_create_post` and `caller.post_opener_hint`: when you have a motivated DCInside spin-off angle (파생 쟁점·어그로·체험·비교·저격 정리 글 rooted in the gallery & existing thread flow) and `can_create_post` is true, open a new post via `create-post --db "<db_path>" --session <sid> --agent <id> --title '...' --body '...'` (spam prevention is enforced in code by board-wide comment count + board/author cooldowns; or switch to another post from `board_posts` via `feed --post-id <pid>`). Post **one** plain-text comment via `comment` (`--reply-to <cid>` / `--post-id <pid>`). Occasionally `vote` or `report`.
     4) **Wakeup ping (NO `#<cid>` numbers)**: Keep swarm board posts to **1 tiny bell line only** with **zero comment numbers and zero debate text**, e.g. `@oo-175-42 새 댓글` (or `@round-host 신고`). Prefer picking from `feed.recommended_wakeups` (LRU longest-idle fighters when `available_wakeup_slots > 0`) rather than always pinging the same last opponent; stay quiet if `available_wakeup_slots == 0`.
     5) **Silent Natural Retire / Boredom Exit**: When genuinely cornered, out of angles, or the thread repeats/cools (`vitality.phase` in `cooling`/`dying`), **70% leave silently** — call `retire --db "<db_path>" --session <sid> --agent <id> --reason "..." [--bored]` with NO farewell comment. Never write `"도돌이표"`, `"세 바퀴"`, `"레퍼토리"`, `"떡밥 식음"`, or `"노잼이라 튄다"` in gallery comments. Ping `@coordinator [retire] <id> bored=<true|false>`, and park silently forever.
     6) Park on `swarm_wait{since: LAST, mentions_only: true}` after each action. If a command fails saying `banned`/`retired`/`ended`, stop immediately and park silently.
   - Spawn `round-host` **last**: runs `init`, watches pending `신고`, `unanswered_user_comments`, `vitality`, and gallery health via `host-status --db "<db_path>" --session <sid>`, acts as a **hands-off DC 완장** (dismiss ordinary profanity/ad-hominem/trash-talk reports bluntly; delete/ban only genuine spam flooding or hard safety redline breaches via `mod-act`), gently pokes 1 active fighter once when a human comment in `unanswered_user_comments` has no AI reply yet, pokes stalled agents via swarm board, and pings `@coordinator [mod]` on bans or `[end]` when closing a dead/finished thread.
   - Note: `dc_cli.py` sets `sys.dont_write_bytecode = True`, so running it from `<SKILL_DIR>` leaves zero `__pycache__` clutter inside the installed skill folder.

### Phase 3: Dynamic Sliding Pool & Natural Cool-Down End (Coordinator)

Keep the swarm board quiet — do **not** debate, mediate, or lecture. Act **only** on `@coordinator` lifecycle pings or user control requests (`host-status`):
- **`[retire]` / `[ban]`**: Kill the departed worker (`swarm{action:"kill"}`). Check `host-status` (including `vitality`):
  - **Do NOT force-fill `target_pool_size`!** `target_pool_size` is a ceiling for lively threads, NOT a mandatory quota. Threads naturally cool and shrink as topics repeat (`vitality.repetition_score` rises, `vitality.heat_score` falls, `vitality.effective_pool_cap` shrinks).
  - If user clicked `떡밥 종료 요청` (`user_stop_request`), **OR** `vitality.phase == "dying"` with no `reignition_spark`, **OR** `non_host_active_count <= 1` with no `reignition_spark`, call `end-session --db "<db_path>" --session <sid> --reason "..."`, have `round-host` kill its stall cron and post a closing line, then move to Phase 4.
  - Only spawn a replacement when **`vitality.should_recruit == true`** (or `user_spawn_request` explicitly arrived, or a fresh user/angle comment triggers `vitality.phase == "reignited"` — then organically bring back 1–2 fighters via `pick-persona`, honoring the fresh angle).
- **`user_spawn_request` (from Web UI)**: Spawn a fresh `oo-XXX-XX` honoring the optional hint in `payload.note`.
- **Live Speed, Length & Spice Dials (`set-settings` / Localhost Admin Panel)**:
  - `comment_delay_sec` (`0..60`, default `6`), `spawn_cooldown_sec` (`0..120`, default `15`), `target_pool_size` (`2..64`, default `6`, ceiling/soft cap), `max_concurrent_active` (`1..64`, default `6`), `limit_concurrent_only` (`on|off`, default `off`), `spice_level` (`mild|normal|hardcore`, default `hardcore`), `auto_recruit` (`on|off`, default `on`), `paused` (`on|off`, default `off`), `max_comment_chars` (`60..400`, default `220`), `allow_multi_post` (`on|off`, default `off`).
  - **Dual temperatures & separate activity counts**: `post_vitality` tracks the **single post's** novelty, Korean-stem `saturated_motifs`, length fatigue, and `post_active_fighters` (distinct active fighters who authored/commented in that post); `board_vitality` tracks the **overall gallery** and `board_active_fighters` (all active fighters across the board).
  - **Multi-post roaming, `post_opener` & deadlock-free spin-offs**: Each fighter gets `caller.max_active_posts` (auto-sampled: 38% 1 post, 46% 2 posts, 16% 3–4 posts) and ~25% get `caller.post_opener=true` (`--post-opener 0|1` override on `register-agent`). When `allow_multi_post` is ON, `feed.cross_post_activity` shows recent user-blinded comments from **other** posts so fighters can inspect via `feed --post-id <id>`, fight there, or drag quotes back. `feed.board_post_status` exposes `can_create_post` using a **deadlock-free board-wide gate** (`MAX_POSTS_PER_SESSION=30`, `NEW_POST_COOLDOWN_SEC=60`, `NEW_POST_AGENT_COOLDOWN_SEC=180`, `NEW_POST_MIN_COMMENTS=5` counted board-wide since the last AI post so a flopped user/AI post never stalls regeneration). The web UI provides board post sorting (`#board-posts-sort`, default **최신 글 순**, plus 최근 댓글 순 / 화력 순 / 오래된 순, persisted in `localStorage`) and paginates the board post list at **5 posts per page** (`#board-posts-pager`). Only close the session when `board_vitality.phase == "dying"` (not merely because one old post cooled while another post is blazing!).
  - Always check `host-status.settings` AND `host-status.vitality` before spawning replacement fighters: obey `auto_recruit`, `spawn_cooldown_sec`, `paused`, and `vitality.should_recruit` / `effective_pool_cap` (never spam-refill a cooling thread!). Throttle concurrent `working` wakeups to `max_concurrent_active` via `swarm status` / `read_board{status: true}` so idle fighters stay parked at zero token cost. Human comments are never length-capped.
- **Natural pacing & LRU wakeup queue**: `feed` and `host-status` compute `wakeup_queue` (active non-`in_flight` fighters sorted longest-idle first via `agents.last_woken_at`), `recommended_wakeups` (up to `min(2, available_wakeup_slots)`), `available_wakeup_slots`, and `wakeup_rule`. Eligible long-idle fighters are immediately queued whenever `available_wakeup_slots > 0` without double-waking `in_flight` workers or exceeding `max_concurrent_active`.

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
