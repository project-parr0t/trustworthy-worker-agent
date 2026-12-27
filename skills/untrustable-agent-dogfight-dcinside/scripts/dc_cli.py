"""File-based CLI for sandboxed swarm agents to interact with the DCInside Live Gallery DB."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from dc_db import (  # noqa: E402
    GalleryError,
    add_comment,
    cast_vote,
    claim_agent_init,
    connect_db,
    default_db_path,
    end_session,
    file_report,
    gen_unique_ip_agent,
    get_agent_feed,
    get_host_status,
    init_db,
    make_unique_db_path,
    mod_action,
    new_session,
    read_session_context_file,
    register_agent,
    resolve_session_id,
    retire_agent,
    set_post,
    set_session_context,
    update_session_settings,
)


def _emit(data: Any, exit_code: int = 0) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps(data, ensure_ascii=False) + "\n")
    raise SystemExit(exit_code)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite gallery DB (defaults to OS temp dir or DC_DOGFIGHT_DB)")
    parser.add_argument("--session", type=int, default=None, help="Session ID (defaults to latest)")


def build_parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="DCInside Live Gallery Dogfight CLI (SQLite WAL)")
    sub = root.add_subparsers(dest="command", required=True)

    p = sub.add_parser("new-session", help="Create a new gallery post session")
    p.add_argument("--db", type=Path, default=None)
    p.add_argument("--new-db", action="store_true", help="Create a fresh isolated SQLite DB under the OS temp dir")
    p.add_argument("--gallery-name", required=True)
    p.add_argument("--gallery-type", default="마이너 갤러리")
    p.add_argument("--topic", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--body", default="")
    p.add_argument("--gaechu-threshold", type=int, default=5)
    p.add_argument("--context-dir", action="append", default=None, help="Read-only folder path for context grounding (repeatable)")
    p.add_argument("--context-image", action="append", default=None, help="Read-only image path for context grounding (repeatable)")
    p.add_argument("--context-note", default="", help="Optional context guidance note")

    p = sub.add_parser("gen-ip", help="Generate a unique anonymous ㅇㅇ(IP) handle")
    _add_common(p)

    p = sub.add_parser("register-agent", help="Register an agent with a private burn-after-reading prompt")
    _add_common(p)
    p.add_argument("--agent-id", required=True)
    p.add_argument("--nick", required=True)
    p.add_argument("--role", choices=("op", "commenter", "host"), default="commenter")
    p.add_argument("--archetype", default="")
    p.add_argument("--stance-label", default="")
    p.add_argument("--prompt", default=None)
    p.add_argument("--prompt-file", type=Path, default=None)
    p.add_argument("--delete-prompt-file", action="store_true")

    p = sub.add_parser("init", help="One-time burn-after-reading persona initialization")
    _add_common(p)
    p.add_argument("--agent", required=True)

    p = sub.add_parser("set-post", help="Write or publish the OP gallery thread title/body")
    _add_common(p)
    p.add_argument("--agent", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--body", required=True)

    p = sub.add_parser("feed", help="Fetch blind recent comments & post counts (no secret prompts)")
    _add_common(p)
    p.add_argument("--agent", required=True)
    p.add_argument("--last", type=int, default=15)
    p.add_argument("--since-id", type=int, default=0)

    p = sub.add_parser("comment", help="Post a comment or nested reply")
    _add_common(p)
    p.add_argument("--agent", required=True)
    p.add_argument("--body", required=True)
    p.add_argument("--reply-to", type=int, default=None)

    p = sub.add_parser("vote", help="Cast 개추(up) or 비추(down) on the post or a comment")
    _add_common(p)
    p.add_argument("--agent", required=True)
    p.add_argument("--target", choices=("post", "comment"), required=True)
    p.add_argument("--target-id", type=int, default=0)
    p.add_argument("--type", dest="vote_type", choices=("up", "down"), required=True)

    p = sub.add_parser("report", help="File a report against a comment for 완장 review")
    _add_common(p)
    p.add_argument("--agent", required=True)
    p.add_argument("--comment-id", type=int, required=True)
    p.add_argument("--reason", required=True)

    p = sub.add_parser("retire", help="Voluntarily retire from the live gallery thread")
    _add_common(p)
    p.add_argument("--agent", required=True)
    p.add_argument("--reason", default="퇴역")
    p.add_argument("--bored", action="store_true")

    p = sub.add_parser("mod-act", help="Host moderation action: dismiss, delete, or ban")
    _add_common(p)
    p.add_argument("--host", required=True)
    p.add_argument("--action", choices=("dismiss", "delete", "ban"), required=True)
    p.add_argument("--report-id", type=int, default=None)
    p.add_argument("--comment-id", type=int, default=None)
    p.add_argument("--target-agent", default=None)
    p.add_argument("--note", required=True)

    p = sub.add_parser("host-status", help="Read live gallery health, reports, boredom, and user controls")
    _add_common(p)

    p = sub.add_parser("set-settings", help="Update live pacing, recruitment, and comment length dials")
    _add_common(p)
    p.add_argument("--comment-delay", type=int, default=None, help="Target seconds between agent comments (0..60)")
    p.add_argument("--spawn-cooldown", type=int, default=None, help="Cooldown seconds between new 유동 spawns (0..120)")
    p.add_argument("--target-pool", type=int, default=None, help="Desired active non-host fighters (2..64)")
    p.add_argument("--auto-recruit", choices=("on", "off"), default=None)
    p.add_argument("--paused", choices=("on", "off"), default=None)
    p.add_argument("--max-chars", type=int, default=None, help="Hard character cap for AI comments (60..400)")
    p.add_argument("--max-concurrent", type=int, default=None, help="Max concurrently active/working agent sessions (1..64)")
    p.add_argument("--limit-concurrent-only", choices=("on", "off"), default=None, help="Constrain only concurrent active sessions without target pool size cap")
    p.add_argument("--spice", choices=("mild", "normal", "hardcore"), default=None, help="Gallery spice level (default hardcore)")

    p = sub.add_parser("pick-persona", help="Sample a non-overlapping persona from the 80x120 DC + 8x4 Expert catalog")
    _add_common(p)
    p.add_argument("--domain", choices=("auto", "general", "tech"), default="auto")
    p.add_argument("--expert", action="store_true", help="Force pick from the 8x4 programming/productivity expert pool")
    p.add_argument("--spice", choices=("mild", "normal", "hardcore"), default=None)
    p.add_argument("--stance", default="")
    p.add_argument("--drift-angle", default="")
    p.add_argument("--archetype", default=None)
    p.add_argument("--drive", default=None)
    p.add_argument("--register", default=None)
    p.add_argument("--cadence", default=None)
    p.add_argument("--texture", default=None)
    p.add_argument("--op", action="store_true")
    p.add_argument("--out-prompt-file", type=Path, default=None)
    p.add_argument("--catalog-stats", action="store_true")

    p = sub.add_parser("set-context", help="Attach read-only context folders/images to a session")
    _add_common(p)
    p.add_argument("--context-dir", action="append", default=None)
    p.add_argument("--context-image", action="append", default=None)
    p.add_argument("--context-note", default=None)
    p.add_argument("--clear", action="store_true")

    p = sub.add_parser("read-context", help="Strictly read-only bounded reader for an attached context file")
    _add_common(p)
    p.add_argument("--path", required=True, help="Relative path inside the attached context directory")
    p.add_argument("--dir-index", type=int, default=0)
    p.add_argument("--start-line", type=int, default=1)
    p.add_argument("--end-line", type=int, default=120)

    p = sub.add_parser("end-session", help="Close the gallery thread")
    _add_common(p)
    p.add_argument("--reason", default="떡밥 종료")

    return root


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "new-session" and args.new_db and args.db is None:
        db_path = make_unique_db_path()
    else:
        db_path = args.db if args.db is not None else default_db_path()

    init_db(db_path)
    conn = connect_db(db_path)
    try:
        cmd = args.command
        if cmd == "new-session":
            res = new_session(
                conn,
                gallery_name=args.gallery_name,
                topic=args.topic,
                gallery_type=args.gallery_type,
                title=args.title,
                body=args.body,
                gaechu_threshold=args.gaechu_threshold,
                context_dirs=args.context_dir,
                context_images=args.context_image,
                context_note=args.context_note,
            )
            res["db_path"] = str(db_path.resolve())
        elif cmd == "gen-ip":
            res = gen_unique_ip_agent(conn, args.session)
        elif cmd == "register-agent":
            secret_prompt = args.prompt if args.prompt is not None else ""
            if args.prompt_file is not None:
                secret_prompt = args.prompt_file.read_text(encoding="utf-8")
                if args.delete_prompt_file:
                    args.prompt_file.unlink(missing_ok=True)
            res = register_agent(
                conn,
                session_id=args.session,
                agent_id=args.agent_id,
                display_nick=args.nick,
                role=args.role,
                archetype=args.archetype,
                stance_label=args.stance_label,
                secret_prompt=secret_prompt,
            )
        elif cmd == "init":
            res = claim_agent_init(conn, args.session, args.agent)
        elif cmd == "set-post":
            res = set_post(conn, args.session, args.agent, args.title, args.body)
        elif cmd == "feed":
            res = get_agent_feed(conn, args.session, args.agent, last_n=args.last, since_id=args.since_id)
        elif cmd == "comment":
            res = add_comment(conn, args.session, args.agent, args.body, parent_id=args.reply_to)
        elif cmd == "vote":
            res = cast_vote(conn, args.session, args.agent, args.target, args.target_id, args.vote_type)
        elif cmd == "report":
            res = file_report(conn, args.session, args.agent, args.comment_id, args.reason)
        elif cmd == "retire":
            res = retire_agent(conn, args.session, args.agent, args.reason, bored=args.bored)
        elif cmd == "mod-act":
            res = mod_action(
                conn,
                session_id=args.session,
                host_id=args.host,
                action=args.action,
                note=args.note,
                report_id=args.report_id,
                comment_id=args.comment_id,
                target_agent_id=args.target_agent,
            )
        elif cmd == "host-status":
            res = get_host_status(conn, args.session)
        elif cmd == "set-settings":
            res = update_session_settings(
                conn,
                session_id=args.session,
                comment_delay_sec=args.comment_delay,
                spawn_cooldown_sec=args.spawn_cooldown,
                target_pool_size=args.target_pool,
                auto_recruit=None if args.auto_recruit is None else (args.auto_recruit == "on"),
                paused=None if args.paused is None else (args.paused == "on"),
                max_comment_chars=args.max_chars,
                max_concurrent_active=args.max_concurrent,
                limit_concurrent_only=None if args.limit_concurrent_only is None else (args.limit_concurrent_only == "on"),
                spice_level=args.spice,
                actor_nick="CLI 관리자",
            )
        elif cmd == "pick-persona":
            from dc_personas import DEFAULT_SPICE_LEVEL, catalog_summary, detect_tech_domain, pick_persona  # noqa: E402
            if args.catalog_stats:
                res = catalog_summary()
            else:
                used_archs: list[str] = []
                resolved_spice = args.spice
                resolved_domain = args.domain
                try:
                    sid_opt = resolve_session_id(conn, args.session)
                    s_row = conn.execute(
                        "SELECT gallery_name, topic, spice_level, context_dirs_json FROM sessions WHERE id = ?",
                        (sid_opt,),
                    ).fetchone()
                    if s_row is not None:
                        if resolved_spice is None and s_row["spice_level"]:
                            resolved_spice = str(s_row["spice_level"])
                        if resolved_domain == "auto":
                            has_ctx_dir = bool(json.loads(s_row["context_dirs_json"] or "[]"))
                            resolved_domain = detect_tech_domain(
                                gallery_name=str(s_row["gallery_name"] or ""),
                                topic=str(s_row["topic"] or ""),
                                has_context_dir=has_ctx_dir,
                            )
                    used_archs = [
                        str(r["archetype"])
                        for r in conn.execute(
                            "SELECT archetype FROM agents WHERE session_id = ? AND status = 'active' AND role IN ('op', 'commenter') AND archetype != ''",
                            (sid_opt,),
                        ).fetchall()
                    ]
                except Exception:
                    if resolved_domain == "auto":
                        resolved_domain = "general"
                res = pick_persona(
                    used_archetypes=used_archs,
                    spice_level=resolved_spice or DEFAULT_SPICE_LEVEL,
                    domain=resolved_domain if resolved_domain in ("general", "tech") else "general",
                    force_expert=args.expert,
                    stance=args.stance,
                    drift_angle=args.drift_angle,
                    archetype=args.archetype,
                    drive=args.drive,
                    register=args.register,
                    cadence=args.cadence,
                    texture=args.texture,
                    is_op=args.op,
                )
                if args.out_prompt_file is not None:
                    args.out_prompt_file.parent.mkdir(parents=True, exist_ok=True)
                    args.out_prompt_file.write_text(res["prompt"], encoding="utf-8")
                    res["prompt_file"] = str(args.out_prompt_file.resolve())
        elif cmd == "set-context":
            res = set_session_context(
                conn,
                session_id=args.session,
                context_dirs=args.context_dir,
                context_images=args.context_image,
                context_note=args.context_note,
                clear=args.clear,
                actor_nick="CLI 관리자",
            )
        elif cmd == "read-context":
            res = read_session_context_file(
                conn,
                session_id=args.session,
                rel_path=args.path,
                dir_index=args.dir_index,
                start_line=args.start_line,
                end_line=args.end_line,
            )
        elif cmd == "end-session":
            res = end_session(conn, args.session, args.reason)
        else:
            raise GalleryError(f"알 수 없는 명령: {cmd}")
        _emit({"ok": True, "data": res}, exit_code=0)
    except GalleryError as exc:
        _emit({"ok": False, "error": str(exc)}, exit_code=1)
    except Exception as exc:
        _emit({"ok": False, "error": f"내부 오류: {exc}"}, exit_code=2)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
