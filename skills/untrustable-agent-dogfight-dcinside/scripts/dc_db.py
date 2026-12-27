"""SQLite (WAL) persistence and domain logic for the DCInside Live Gallery Dogfight."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def default_db_dir() -> Path:
    return Path(tempfile.gettempdir()) / "dc-gallery-dogfight"


def default_db_path() -> Path:
    env_path = os.environ.get("DC_DOGFIGHT_DB", "").strip()
    if env_path:
        return Path(env_path)
    return default_db_dir() / "gallery.db"


def make_unique_db_path() -> Path:
    return default_db_dir() / f"run-{secrets.token_hex(4)}.db"


KOREAN_ISP_PREFIXES = (
    "211", "175", "118", "59", "223", "106", "121", "220",
    "112", "183", "14", "39", "125", "218", "119",
)

OVERCROWDED_ROOT_THRESHOLD = 5
MAX_POOL_SIZE = 64
MAX_CONCURRENT_ACTIVE_CAP = 64
MAX_POSTS_PER_SESSION = 30
NEW_POST_COOLDOWN_SEC = 60
NEW_POST_AGENT_COOLDOWN_SEC = 180
NEW_POST_MIN_COMMENTS = 5
SPICE_LEVELS: tuple[str, ...] = ("mild", "normal", "hardcore")
DEFAULT_SPICE_LEVEL = "hardcore"

_TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9]{2,}")
_KO_SUFFIXES: tuple[str, ...] = (
    "이라는", "에서는", "으로는", "까지도", "이라도", "이지만", "인데도", "하면서",
    "하시네요", "하시네", "하시는", "하시고", "하겠", "거라는", "다는", "냐고",
    "인데", "에서", "으로", "까지", "부터", "이랑", "하고", "이나", "보다",
    "처럼", "한테", "에게", "만은", "도는", "에는", "로는", "들은", "들이",
    "들을", "이냐", "잖아", "거든", "이라", "라는", "라고", "하는", "해서",
    "했다", "했냐", "한다", "된다", "이다", "은", "는", "이", "가", "을",
    "를", "에", "의", "도", "만", "로", "와", "과", "야", "아", "냐",
    "지", "네", "요", "죠",
)
_STOP_TOKENS = frozenset({
    "ㅋㅋ", "ㅋㅋㅋ", "ㅎㅎ", "ㅇㅇ", "ㄴㄴ", "ㄹㅇ", "ㅂㅅ", "ㅅㅂ", "ㅉㅉ", ";;",
    "그냥", "진짜", "아니", "근데", "그래서", "그러면", "그래도", "이거", "저거", "그거",
    "여기", "거기", "위에", "아래", "니가", "내가", "우리", "너는", "지금", "아직", "다시",
    "계속", "이미", "솔직히", "사실", "결국", "어차피", "존나", "개소리", "지랄", "병신",
    "글쓴", "글쓴이", "본인", "하나", "사람", "얘기", "소리", "말이", "하는", "되는",
    "있는", "없는", "같은", "보면", "보니", "새끼", "자식", "놈들", "뭔데", "어쩌",
    "이건", "저건", "그건", "무슨", "대체", "아예", "아주", "제일", "너무", "그리",
    "오늘", "저녁", "댓글", "글에", "정도", "수준", "아깐", "방금", "이젠", "언제",
})
_ENDING_MARKERS: tuple[str, ...] = ("^^", "ㅉㅉ", ";;", "..", "ㅋㅋ", "ㅎㅎ", "ㄷㄷ")

_CONTEXT_TEXT_EXTS = frozenset({
    ".md", ".txt", ".rst", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".css", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".rs", ".go", ".java", ".kt", ".cs", ".c", ".cpp", ".h", ".sql", ".sh", ".ps1",
})
_CONTEXT_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_CONTEXT_SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv", ".mypy_cache",
    ".pytest_cache", "dist", "build", ".next", ".turbo", ".idea", ".vscode",
})
_CONTEXT_SECRET_EXTS = frozenset({".pem", ".key", ".p12", ".pfx", ".keystore", ".jks"})
_CONTEXT_SECRET_PARTS = ("secret", "credential", "id_rsa", "id_ed25519", "id_ecdsa", "auth_token", "api_key")
_CONTEXT_MAX_DIRS = 4
_CONTEXT_MAX_IMAGES = 12
_CONTEXT_MAX_FILES_PER_DIR = 40
_CONTEXT_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_CONTEXT_READ_MAX_LINES = 200
_CONTEXT_READ_MAX_BYTES = 16_000

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gallery_name TEXT NOT NULL,
    gallery_type TEXT NOT NULL DEFAULT '마이너 갤러리',
    topic TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    op_agent_id TEXT,
    op_display_nick TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    end_reason TEXT,
    gaechu_threshold INTEGER NOT NULL DEFAULT 5,
    comment_delay_sec INTEGER NOT NULL DEFAULT 6,
    spawn_cooldown_sec INTEGER NOT NULL DEFAULT 15,
    target_pool_size INTEGER NOT NULL DEFAULT 6,
    auto_recruit INTEGER NOT NULL DEFAULT 1,
    paused INTEGER NOT NULL DEFAULT 0,
    max_comment_chars INTEGER NOT NULL DEFAULT 220,
    max_concurrent_active INTEGER NOT NULL DEFAULT 6,
    limit_concurrent_only INTEGER NOT NULL DEFAULT 0,
    spice_level TEXT NOT NULL DEFAULT 'hardcore',
    allow_multi_post INTEGER NOT NULL DEFAULT 0,
    localhost_nick TEXT NOT NULL DEFAULT '',
    context_dirs_json TEXT NOT NULL DEFAULT '[]',
    context_images_json TEXT NOT NULL DEFAULT '[]',
    context_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    ended_at TEXT
);

CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    post_no INTEGER NOT NULL,
    topic TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    author_agent_id TEXT,
    author_display_nick TEXT,
    is_user INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    end_reason TEXT,
    created_at TEXT NOT NULL,
    ended_at TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
    UNIQUE (session_id, post_no)
);

CREATE TABLE IF NOT EXISTS visitors (
    session_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    display_nick TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (session_id, token),
    UNIQUE (session_id, agent_id),
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agents (
    session_id INTEGER NOT NULL,
    agent_id TEXT NOT NULL,
    display_nick TEXT NOT NULL,
    role TEXT NOT NULL,
    archetype TEXT NOT NULL DEFAULT '',
    style_code TEXT NOT NULL DEFAULT '',
    max_active_posts INTEGER NOT NULL DEFAULT 0,
    post_opener INTEGER NOT NULL DEFAULT 0,
    patience_limit INTEGER NOT NULL DEFAULT 0,
    patience_decay_min INTEGER NOT NULL DEFAULT 0,
    retire_style TEXT NOT NULL DEFAULT '',
    last_woken_at TEXT,
    stance_label TEXT NOT NULL DEFAULT '',
    secret_prompt TEXT,
    claimed_at TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    retire_reason TEXT,
    bored INTEGER NOT NULL DEFAULT 0,
    ban_reason TEXT,
    joined_at TEXT NOT NULL,
    left_at TEXT,
    PRIMARY KEY (session_id, agent_id),
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    post_id INTEGER,
    parent_id INTEGER,
    agent_id TEXT NOT NULL,
    display_nick TEXT NOT NULL,
    is_op INTEGER NOT NULL DEFAULT 0,
    is_host INTEGER NOT NULL DEFAULT 0,
    is_user INTEGER NOT NULL DEFAULT 0,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'visible',
    deleted_by TEXT,
    delete_reason TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_id) REFERENCES comments(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('post', 'comment')),
    target_id INTEGER NOT NULL,
    agent_id TEXT NOT NULL,
    vote_type TEXT NOT NULL CHECK (vote_type IN ('up', 'down')),
    created_at TEXT NOT NULL,
    UNIQUE (session_id, target_type, target_id, agent_id),
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    comment_id INTEGER NOT NULL,
    reporter_agent_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'dismissed', 'deleted', 'banned')),
    host_note TEXT,
    resolved_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (comment_id) REFERENCES comments(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    actor_id TEXT,
    actor_nick TEXT,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_comments_session ON comments(session_id, id);
CREATE INDEX IF NOT EXISTS idx_posts_session ON posts(session_id, post_no);
CREATE INDEX IF NOT EXISTS idx_votes_target ON votes(session_id, target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_reports_session ON reports(session_id, status);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, id);
CREATE INDEX IF NOT EXISTS idx_visitors_session ON visitors(session_id, agent_id);
"""


class GalleryError(ValueError):
    """Domain validation error returned as clean JSON by CLI and HTTP server."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def connect_db(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else default_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


SESSION_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("comment_delay_sec", "INTEGER NOT NULL DEFAULT 6"),
    ("spawn_cooldown_sec", "INTEGER NOT NULL DEFAULT 15"),
    ("target_pool_size", "INTEGER NOT NULL DEFAULT 6"),
    ("auto_recruit", "INTEGER NOT NULL DEFAULT 1"),
    ("paused", "INTEGER NOT NULL DEFAULT 0"),
    ("max_comment_chars", "INTEGER NOT NULL DEFAULT 220"),
    ("max_concurrent_active", "INTEGER NOT NULL DEFAULT 6"),
    ("limit_concurrent_only", "INTEGER NOT NULL DEFAULT 0"),
    ("spice_level", "TEXT NOT NULL DEFAULT 'hardcore'"),
    ("allow_multi_post", "INTEGER NOT NULL DEFAULT 0"),
    ("localhost_nick", "TEXT NOT NULL DEFAULT ''"),
    ("context_dirs_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("context_images_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("context_note", "TEXT NOT NULL DEFAULT ''"),
)


def _migrate_sessions_table(conn: sqlite3.Connection) -> None:
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    for col_name, col_def in SESSION_MIGRATION_COLUMNS:
        if col_name not in cols:
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {col_name} {col_def}")

    agent_cols = {row["name"] for row in conn.execute("PRAGMA table_info(agents)").fetchall()}
    if agent_cols and "style_code" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN style_code TEXT NOT NULL DEFAULT ''")
    if agent_cols and "max_active_posts" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN max_active_posts INTEGER NOT NULL DEFAULT 0")
    if agent_cols and "post_opener" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN post_opener INTEGER NOT NULL DEFAULT 0")
    if agent_cols and "patience_limit" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN patience_limit INTEGER NOT NULL DEFAULT 0")
    if agent_cols and "patience_decay_min" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN patience_decay_min INTEGER NOT NULL DEFAULT 0")
    if agent_cols and "retire_style" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN retire_style TEXT NOT NULL DEFAULT ''")
    if agent_cols and "last_woken_at" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN last_woken_at TEXT")

    comment_cols = {row["name"] for row in conn.execute("PRAGMA table_info(comments)").fetchall()}
    if comment_cols and "post_id" not in comment_cols:
        conn.execute("ALTER TABLE comments ADD COLUMN post_id INTEGER")

    conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(session_id, post_id, id)")

    # Backfill Post #1 for every legacy session row lacking a posts record
    srows = conn.execute("SELECT * FROM sessions ORDER BY id ASC").fetchall()
    for srow in srows:
        sid = int(srow["id"])
        prow = conn.execute(
            "SELECT id FROM posts WHERE session_id = ? ORDER BY post_no ASC, id ASC LIMIT 1",
            (sid,),
        ).fetchone()
        if prow is None:
            cur = conn.execute(
                """
                INSERT INTO posts (
                    session_id, post_no, topic, title, body,
                    author_agent_id, author_display_nick, is_user,
                    status, end_reason, created_at, ended_at
                )
                VALUES (?, 1, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    sid,
                    str(srow["topic"] or ""),
                    str(srow["title"] or ""),
                    str(srow["body"] or ""),
                    srow["op_agent_id"],
                    srow["op_display_nick"],
                    str(srow["status"] or "active"),
                    srow["end_reason"],
                    str(srow["created_at"]),
                    srow["ended_at"],
                ),
            )
            primary_post_id = int(cur.lastrowid)
        else:
            primary_post_id = int(prow["id"])

        conn.execute(
            "UPDATE comments SET post_id = ? WHERE session_id = ? AND post_id IS NULL",
            (primary_post_id, sid),
        )
        # Ensure legacy post votes keyed by session_id remain bound to primary Post #1
        if primary_post_id != sid:
            conn.execute(
                """
                UPDATE OR IGNORE votes
                SET target_id = ?
                WHERE session_id = ? AND target_type = 'post' AND target_id = ?
                """,
                (primary_post_id, sid, sid),
            )


def _extract_settings(session: sqlite3.Row) -> dict[str, Any]:
    keys = set(session.keys())
    return {
        "comment_delay_sec": int(session["comment_delay_sec"]) if "comment_delay_sec" in keys else 6,
        "spawn_cooldown_sec": int(session["spawn_cooldown_sec"]) if "spawn_cooldown_sec" in keys else 15,
        "target_pool_size": int(session["target_pool_size"]) if "target_pool_size" in keys else 6,
        "auto_recruit": bool(session["auto_recruit"]) if "auto_recruit" in keys else True,
        "paused": bool(session["paused"]) if "paused" in keys else False,
        "max_comment_chars": int(session["max_comment_chars"]) if "max_comment_chars" in keys else 220,
        "max_concurrent_active": int(session["max_concurrent_active"]) if "max_concurrent_active" in keys else 6,
        "limit_concurrent_only": bool(session["limit_concurrent_only"]) if "limit_concurrent_only" in keys else False,
        "spice_level": str(session["spice_level"]) if ("spice_level" in keys and session["spice_level"] in SPICE_LEVELS) else DEFAULT_SPICE_LEVEL,
        "allow_multi_post": bool(session["allow_multi_post"]) if "allow_multi_post" in keys else False,
    }


def _recommended_wait_sec(last_comment_at: str | None, comment_delay_sec: int) -> int:
    if comment_delay_sec <= 0 or not last_comment_at:
        return 0
    try:
        last_dt = datetime.strptime(last_comment_at, "%Y-%m-%d %H:%M:%S")
        now_dt = datetime.now()
        elapsed = (now_dt - last_dt).total_seconds()
        return max(0, int(round(comment_delay_sec - elapsed)))
    except Exception:
        return 0


def init_db(db_path: Path | str | None = None) -> Path:
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = connect_db(path)
    try:
        conn.executescript(SCHEMA_SQL)
        _migrate_sessions_table(conn)
    finally:
        conn.close()
    return path


def _log_event(
    conn: sqlite3.Connection,
    session_id: int,
    event_type: str,
    summary: str,
    actor_id: str | None = None,
    actor_nick: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO events (session_id, event_type, actor_id, actor_nick, summary, payload_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            event_type,
            actor_id,
            actor_nick,
            summary,
            json.dumps(payload or {}, ensure_ascii=False),
            utc_now_iso(),
        ),
    )
    return int(cur.lastrowid)


def get_latest_session_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        raise GalleryError("생성된 갤러리 세션이 없습니다. 먼저 new-session을 실행하세요.")
    return int(row["id"])


def resolve_session_id(conn: sqlite3.Connection, session_id: int | None) -> int:
    if session_id is None:
        return get_latest_session_id(conn)
    row = conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise GalleryError(f"세션 #{session_id}을(를) 찾을 수 없습니다.")
    return int(row["id"])


def _get_session_row(conn: sqlite3.Connection, session_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise GalleryError(f"세션 #{session_id}을(를) 찾을 수 없습니다.")
    return row


def _get_agent_row(conn: sqlite3.Connection, session_id: int, agent_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM agents WHERE session_id = ? AND agent_id = ?",
        (session_id, agent_id),
    ).fetchone()
    if row is None:
        raise GalleryError(f"에이전트 '{agent_id}'가 세션 #{session_id}에 등록되어 있지 않습니다.")
    return row


def _require_active_session(conn: sqlite3.Connection, session_id: int) -> sqlite3.Row:
    session = _get_session_row(conn, session_id)
    if session["status"] != "active":
        raise GalleryError(f"세션 #{session_id}은(는) 이미 종료되었습니다 ({session['end_reason'] or 'ended'}).")
    return session


def _require_active_agent(conn: sqlite3.Connection, session_id: int, agent_id: str) -> sqlite3.Row:
    agent = _get_agent_row(conn, session_id, agent_id)
    if agent["status"] == "banned":
        raise GalleryError(f"에이전트 '{agent_id}'는 완장에게 차단되어 활동할 수 없습니다 ({agent['ban_reason'] or 'banned'}).")
    if agent["status"] == "retired":
        raise GalleryError(f"에이전트 '{agent_id}'는 이미 퇴역했습니다 ({agent['retire_reason'] or 'retired'}).")
    return agent


def _vote_counts(conn: sqlite3.Connection, session_id: int, target_type: str, target_id: int) -> tuple[int, int]:
    rows = conn.execute(
        """
        SELECT vote_type, COUNT(*) AS cnt
        FROM votes
        WHERE session_id = ? AND target_type = ? AND target_id = ?
        GROUP BY vote_type
        """,
        (session_id, target_type, target_id),
    ).fetchall()
    up = 0
    down = 0
    for r in rows:
        if r["vote_type"] == "up":
            up = int(r["cnt"])
        elif r["vote_type"] == "down":
            down = int(r["cnt"])
    return up, down


def _is_secret_filename(name: str) -> bool:
    low = name.lower()
    if low == ".env" or low.startswith(".env.") or low.endswith(".env"):
        return True
    if Path(low).suffix in _CONTEXT_SECRET_EXTS:
        return True
    return any(part in low for part in _CONTEXT_SECRET_PARTS)


def _validate_context_dirs(dirs: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in dirs or []:
        s = str(raw).strip()
        if not s:
            continue
        p = Path(s).expanduser().resolve()
        if not p.exists() or not p.is_dir():
            raise GalleryError(f"컨텍스트 폴더를 찾을 수 없습니다: {s}")
        ps = str(p)
        if ps not in seen:
            seen.add(ps)
            out.append(ps)
        if len(out) >= _CONTEXT_MAX_DIRS:
            break
    return out


def _validate_context_images(images: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in images or []:
        s = str(raw).strip()
        if not s:
            continue
        p = Path(s).expanduser().resolve()
        if not p.exists() or not p.is_file():
            raise GalleryError(f"컨텍스트 이미지를 찾을 수 없습니다: {s}")
        if _is_secret_filename(p.name):
            raise GalleryError(f"보안상 첨부할 수 없는 파일입니다: {p.name}")
        if p.suffix.lower() not in _CONTEXT_IMAGE_EXTS:
            raise GalleryError(f"지원하지 않는 이미지 형식입니다 ({p.suffix}): {p.name}")
        if p.stat().st_size > _CONTEXT_MAX_IMAGE_BYTES:
            raise GalleryError(f"이미지 파일 크기 초과(최대 10MB): {p.name}")
        ps = str(p)
        if ps not in seen:
            seen.add(ps)
            out.append(ps)
        if len(out) >= _CONTEXT_MAX_IMAGES:
            break
    return out


def _load_json_list(raw: Any) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(str(raw))
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _build_context_manifest(session: sqlite3.Row, include_abs_paths: bool = False) -> dict[str, Any]:
    keys = set(session.keys())
    dirs = _load_json_list(session["context_dirs_json"]) if "context_dirs_json" in keys else []
    images = _load_json_list(session["context_images_json"]) if "context_images_json" in keys else []
    note = str(session["context_note"]) if ("context_note" in keys and session["context_note"]) else ""

    dir_entries: list[dict[str, Any]] = []
    for d_idx, raw_dir in enumerate(dirs):
        root = Path(raw_dir)
        files_out: list[str] = []
        truncated = False
        if root.is_dir():
            root_resolved = root.resolve()
            for cur_root, subdirs, filenames in os.walk(str(root_resolved), followlinks=False):
                subdirs[:] = sorted(sd for sd in subdirs if sd not in _CONTEXT_SKIP_DIRS and not sd.startswith(".git"))
                for fname in sorted(filenames):
                    if _is_secret_filename(fname):
                        continue
                    fp = Path(cur_root) / fname
                    if fp.is_symlink():
                        continue
                    if fp.suffix.lower() not in _CONTEXT_TEXT_EXTS:
                        continue
                    try:
                        resolved_fp = fp.resolve()
                        if not resolved_fp.is_relative_to(root_resolved):
                            continue
                        rel = resolved_fp.relative_to(root_resolved).as_posix()
                    except Exception:
                        continue
                    if len(files_out) >= _CONTEXT_MAX_FILES_PER_DIR:
                        truncated = True
                        break
                    files_out.append(rel)
                if truncated:
                    break
        entry: dict[str, Any] = {
            "dir_index": d_idx,
            "name": root.name or raw_dir,
            "file_count": len(files_out),
            "truncated": truncated,
            "files": files_out,
        }
        if include_abs_paths:
            entry["abs_path"] = raw_dir
        dir_entries.append(entry)

    img_entries: list[dict[str, Any]] = []
    for i_idx, raw_img in enumerate(images):
        ip = Path(raw_img)
        entry = {
            "image_index": i_idx,
            "name": ip.name,
            "url": f"/api/context/image/{i_idx}",
        }
        if include_abs_paths:
            entry["abs_path"] = raw_img
        img_entries.append(entry)

    has_context = bool(dir_entries or img_entries or note)
    result: dict[str, Any] = {
        "read_only": True,
        "has_context": has_context,
        "note": note,
        "dirs": dir_entries,
        "images": img_entries,
    }
    if include_abs_paths and has_context:
        result["read_only_rule"] = (
            "첨부된 컨텍스트 폴더·이미지는 100% READ-ONLY다. 절대 파일 생성/수정/삭제/이동/셸 쓰기를 하지 마라. "
            "폴더 파일은 dc_cli.py read-context로만 읽고, 이미지는 read_file로만 확인해라. 안 읽은 내용 지어내기 금지."
        )
    return result


def set_session_context(
    conn: sqlite3.Connection,
    session_id: int | None,
    context_dirs: list[str] | None = None,
    context_images: list[str] | None = None,
    context_note: str | None = None,
    clear: bool = False,
    actor_nick: str = "로컬 관리자",
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    conn.execute("BEGIN IMMEDIATE")
    try:
        session = _get_session_row(conn, sid)
        if clear:
            new_dirs: list[str] = []
            new_images: list[str] = []
            new_note = ""
        else:
            existing_dirs = _load_json_list(session["context_dirs_json"]) if "context_dirs_json" in session.keys() else []
            existing_images = _load_json_list(session["context_images_json"]) if "context_images_json" in session.keys() else []
            new_dirs = _validate_context_dirs(existing_dirs + list(context_dirs or [])) if context_dirs is not None else existing_dirs
            new_images = _validate_context_images(existing_images + list(context_images or [])) if context_images is not None else existing_images
            new_note = str(context_note).strip() if context_note is not None else (str(session["context_note"]) if "context_note" in session.keys() else "")

        conn.execute(
            "UPDATE sessions SET context_dirs_json = ?, context_images_json = ?, context_note = ? WHERE id = ?",
            (json.dumps(new_dirs, ensure_ascii=False), json.dumps(new_images, ensure_ascii=False), new_note, sid),
        )
        summary = "컨텍스트(읽기전용) 비움" if clear else f"컨텍스트(읽기전용) 갱신: 폴더 {len(new_dirs)}개, 이미지 {len(new_images)}개"
        _log_event(
            conn,
            sid,
            "context_updated",
            summary,
            actor_id="admin",
            actor_nick=actor_nick,
            payload={"dir_count": len(new_dirs), "image_count": len(new_images), "read_only": True},
        )
        updated = _get_session_row(conn, sid)
        manifest = _build_context_manifest(updated, include_abs_paths=False)
        conn.execute("COMMIT")
        return {"session_id": sid, "context": manifest}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def read_session_context_file(
    conn: sqlite3.Connection,
    session_id: int | None,
    rel_path: str,
    dir_index: int = 0,
    start_line: int = 1,
    end_line: int = 120,
) -> dict[str, Any]:
    """Strictly read-only bounded file reader for an attached session context dir."""
    sid = resolve_session_id(conn, session_id)
    session = _get_session_row(conn, sid)
    dirs = _load_json_list(session["context_dirs_json"]) if "context_dirs_json" in session.keys() else []
    if not dirs:
        raise GalleryError("이 세션에 첨부된 컨텍스트 폴더가 없습니다.")
    idx = int(dir_index)
    if idx < 0 or idx >= len(dirs):
        raise GalleryError(f"유효하지 않은 dir_index입니다: {idx}")

    raw_rel = str(rel_path).strip().replace("\\", "/")
    if not raw_rel or raw_rel.startswith("/") or "\x00" in raw_rel:
        raise GalleryError("상대 파일 경로가 올바르지 않습니다.")

    root_resolved = Path(dirs[idx]).resolve()
    candidate = root_resolved / raw_rel
    if candidate.is_symlink():
        raise GalleryError("심볼릭 링크 파일은 읽을 수 없습니다.")
    target = candidate.resolve()
    if not target.is_relative_to(root_resolved):
        raise GalleryError("컨텍스트 폴더 밖 경로 접근은 금지됩니다.")
    if not target.exists() or not target.is_file():
        raise GalleryError(f"컨텍스트 파일을 찾을 수 없습니다: {raw_rel}")
    if _is_secret_filename(target.name):
        raise GalleryError(f"보안상 읽을 수 없는 파일입니다: {target.name}")
    if target.suffix.lower() not in _CONTEXT_TEXT_EXTS:
        raise GalleryError(f"읽기 허용되지 않은 확장자입니다: {target.suffix}")

    text = target.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    s = max(1, int(start_line))
    e = min(len(lines), max(s, int(end_line)), s + _CONTEXT_READ_MAX_LINES - 1)
    sliced = "\n".join(lines[s - 1 : e])
    truncated = False
    raw_bytes = sliced.encode("utf-8")
    if len(raw_bytes) > _CONTEXT_READ_MAX_BYTES:
        sliced = raw_bytes[:_CONTEXT_READ_MAX_BYTES].decode("utf-8", errors="ignore")
        truncated = True
    return {
        "read_only": True,
        "dir_index": idx,
        "dir_name": root_resolved.name,
        "rel_path": target.relative_to(root_resolved).as_posix(),
        "start_line": s,
        "end_line": e,
        "total_lines": len(lines),
        "truncated": truncated or e < len(lines),
        "content": sliced,
    }


def get_session_context_image_path(conn: sqlite3.Connection, session_id: int | None, image_index: int) -> tuple[Path, str]:
    sid = resolve_session_id(conn, session_id)
    session = _get_session_row(conn, sid)
    images = _load_json_list(session["context_images_json"]) if "context_images_json" in session.keys() else []
    idx = int(image_index)
    if idx < 0 or idx >= len(images):
        raise GalleryError("해당 컨텍스트 이미지를 찾을 수 없습니다.")
    ip = Path(images[idx]).resolve()
    if not ip.exists() or not ip.is_file() or ip.suffix.lower() not in _CONTEXT_IMAGE_EXTS or _is_secret_filename(ip.name):
        raise GalleryError("컨텍스트 이미지 파일을 읽을 수 없습니다.")
    ctype, _ = mimetypes.guess_type(str(ip))
    return ip, ctype or "application/octet-stream"


def new_session(
    conn: sqlite3.Connection,
    gallery_name: str,
    topic: str,
    gallery_type: str = "마이너 갤러리",
    title: str = "",
    body: str = "",
    gaechu_threshold: int = 5,
    allow_multi_post: bool = False,
    context_dirs: list[str] | None = None,
    context_images: list[str] | None = None,
    context_note: str = "",
) -> dict[str, Any]:
    validated_dirs = _validate_context_dirs(context_dirs)
    validated_images = _validate_context_images(context_images)
    clean_note = str(context_note or "").strip()
    now = utc_now_iso()
    first = secrets.choice(KOREAN_ISP_PREFIXES)
    second = secrets.randbelow(254) + 1
    localhost_nick = f"ㅇㅇ({first}.{second})"
    conn.execute("BEGIN IMMEDIATE")
    try:
        cur = conn.execute(
            """
            INSERT INTO sessions (
                gallery_name, gallery_type, topic, title, body, gaechu_threshold,
                allow_multi_post, localhost_nick,
                context_dirs_json, context_images_json, context_note, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                gallery_name.strip(),
                gallery_type.strip() or "마이너 갤러리",
                topic.strip(),
                title.strip(),
                body.strip(),
                int(gaechu_threshold),
                1 if allow_multi_post else 0,
                localhost_nick,
                json.dumps(validated_dirs, ensure_ascii=False),
                json.dumps(validated_images, ensure_ascii=False),
                clean_note,
                now,
            ),
        )
        sid = int(cur.lastrowid)
        pcur = conn.execute(
            """
            INSERT INTO posts (
                session_id, post_no, topic, title, body, status, created_at
            )
            VALUES (?, 1, ?, ?, ?, 'active', ?)
            """,
            (sid, topic.strip(), title.strip(), body.strip(), now),
        )
        primary_post_id = int(pcur.lastrowid)
        _log_event(
            conn,
            sid,
            "session_start",
            f"[{gallery_name.strip()} {gallery_type.strip() or '마이너 갤러리'}] 새 떡밥 개장: {topic.strip()}",
            payload={
                "gallery_name": gallery_name.strip(),
                "topic": topic.strip(),
                "primary_post_id": primary_post_id,
                "allow_multi_post": bool(allow_multi_post),
                "context_dir_count": len(validated_dirs),
                "context_image_count": len(validated_images),
                "read_only_context": True,
            },
        )
        session_row = _get_session_row(conn, sid)
        manifest = _build_context_manifest(session_row, include_abs_paths=False)
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "primary_post_id": primary_post_id,
            "gallery_name": gallery_name.strip(),
            "gallery_type": gallery_type.strip() or "마이너 갤러리",
            "topic": topic.strip(),
            "title": title.strip(),
            "body": body.strip(),
            "gaechu_threshold": int(gaechu_threshold),
            "allow_multi_post": bool(allow_multi_post),
            "localhost_nick": localhost_nick,
            "status": "active",
            "context": manifest,
            "created_at": now,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _allocate_unique_ip_identity(conn: sqlite3.Connection, sid: int) -> tuple[str, str]:
    existing = {
        row["agent_id"]
        for row in conn.execute("SELECT agent_id FROM agents WHERE session_id = ?", (sid,)).fetchall()
    }
    has_visitors = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='visitors'"
    ).fetchone()
    if has_visitors:
        existing.update(
            row["agent_id"]
            for row in conn.execute("SELECT agent_id FROM visitors WHERE session_id = ?", (sid,)).fetchall()
        )
    for _ in range(500):
        first = secrets.choice(KOREAN_ISP_PREFIXES)
        second = secrets.randbelow(254) + 1
        agent_id = f"oo-{first}-{second}"
        if agent_id not in existing:
            return agent_id, f"ㅇㅇ({first}.{second})"
    raise GalleryError("사용 가능한 고유 IP 닉네임을 생성하지 못했습니다.")


def _deterministic_oo_identity(seed_key: str) -> tuple[str, str]:
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    first = KOREAN_ISP_PREFIXES[digest[0] % len(KOREAN_ISP_PREFIXES)]
    second = (digest[1] % 254) + 1
    return f"oo-{first}-{second}", f"ㅇㅇ({first}.{second})"


def _blind_user_identity(agent_id: str, display_nick: str, is_user: bool = False) -> tuple[str, str]:
    aid = str(agent_id or "")
    nick = str(display_nick or "")
    needs_blind = is_user or aid.startswith("user:") or aid.startswith("visitor:") or ("127." in nick) or ("127." in aid)
    if not needs_blind:
        return aid, nick
    masked_id, masked_nick = _deterministic_oo_identity(f"blind:{aid}:{nick}")
    if is_user or aid.startswith("user:") or aid.startswith("visitor:"):
        out_id = masked_id
    else:
        out_id = aid
    if "127." in nick or nick.startswith("user:") or not nick.strip():
        out_nick = masked_nick
    else:
        out_nick = nick
    return out_id, out_nick


def get_or_create_localhost_nick(conn: sqlite3.Connection, session_id: int | None) -> str:
    sid = resolve_session_id(conn, session_id)
    row = conn.execute("SELECT localhost_nick FROM sessions WHERE id = ?", (sid,)).fetchone()
    if row is not None:
        cur_nick = str(row["localhost_nick"] or "").strip()
        if cur_nick and "127." not in cur_nick:
            return cur_nick
    _, generated_nick = _allocate_unique_ip_identity(conn, sid)
    conn.execute("UPDATE sessions SET localhost_nick = ? WHERE id = ?", (generated_nick, sid))
    return generated_nick


def _ensure_primary_post(conn: sqlite3.Connection, sid: int) -> sqlite3.Row:
    prow = conn.execute(
        "SELECT * FROM posts WHERE session_id = ? ORDER BY post_no ASC, id ASC LIMIT 1",
        (sid,),
    ).fetchone()
    if prow is not None:
        return prow
    srow = _get_session_row(conn, sid)
    cur = conn.execute(
        """
        INSERT INTO posts (
            session_id, post_no, topic, title, body,
            author_agent_id, author_display_nick, is_user,
            status, end_reason, created_at, ended_at
        )
        VALUES (?, 1, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
        """,
        (
            sid,
            str(srow["topic"] or ""),
            str(srow["title"] or ""),
            str(srow["body"] or ""),
            srow["op_agent_id"],
            srow["op_display_nick"],
            str(srow["status"] or "active"),
            srow["end_reason"],
            str(srow["created_at"]),
            srow["ended_at"],
        ),
    )
    return conn.execute("SELECT * FROM posts WHERE id = ?", (int(cur.lastrowid),)).fetchone()


def _resolve_post_row(conn: sqlite3.Connection, sid: int, post_id: int | None = None) -> sqlite3.Row:
    if post_id is not None and int(post_id) > 0:
        prow = conn.execute(
            "SELECT * FROM posts WHERE session_id = ? AND id = ?",
            (sid, int(post_id)),
        ).fetchone()
        if prow is None:
            raise GalleryError(f"게시글 #{post_id}을(를) 찾을 수 없습니다.")
        return prow
    return _ensure_primary_post(conn, sid)


def gen_unique_ip_agent(conn: sqlite3.Connection, session_id: int | None) -> dict[str, str]:
    sid = resolve_session_id(conn, session_id)
    agent_id, display_nick = _allocate_unique_ip_identity(conn, sid)
    return {
        "session_id": str(sid),
        "agent_id": agent_id,
        "display_nick": display_nick,
    }


def get_or_create_visitor_profile(
    conn: sqlite3.Connection,
    session_id: int | None,
    token: str | None = None,
) -> dict[str, Any]:
    """Return a persistent unique ㅇㅇ(IP) profile for an external web visitor."""
    sid = resolve_session_id(conn, session_id)
    clean_tok = (token or "").strip()
    if len(clean_tok) > 128:
        clean_tok = ""

    if clean_tok:
        row = conn.execute(
            """
            SELECT v.token, v.agent_id, v.display_nick, a.status, a.ban_reason
            FROM visitors v
            LEFT JOIN agents a ON a.session_id = v.session_id AND a.agent_id = v.agent_id
            WHERE v.session_id = ? AND v.token = ?
            """,
            (sid, clean_tok),
        ).fetchone()
        if row is not None:
            return {
                "session_id": sid,
                "token": row["token"],
                "agent_id": row["agent_id"],
                "display_nick": row["display_nick"],
                "status": row["status"] or "active",
                "ban_reason": row["ban_reason"],
                "is_new": False,
            }

    session = _get_session_row(conn, sid)
    if session["status"] != "active":
        return {
            "session_id": sid,
            "token": None,
            "agent_id": None,
            "display_nick": "ㅇㅇ(구경꾼)",
            "status": "ended",
            "ban_reason": None,
            "is_new": False,
        }

    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        agent_id, display_nick = _allocate_unique_ip_identity(conn, sid)
        new_token = secrets.token_urlsafe(24)
        conn.execute(
            """
            INSERT INTO visitors (session_id, token, agent_id, display_nick, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (sid, new_token, agent_id, display_nick, now),
        )
        conn.execute(
            """
            INSERT INTO agents (session_id, agent_id, display_nick, role, archetype, stance_label, secret_prompt, joined_at)
            VALUES (?, ?, ?, 'visitor', '', '', NULL, ?)
            """,
            (sid, agent_id, display_nick, now),
        )
        _log_event(
            conn,
            sid,
            "visitor_join",
            f"{display_nick} (외부 유동 입장)",
            actor_id=agent_id,
            actor_nick=display_nick,
            payload={"role": "visitor"},
        )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "token": new_token,
            "agent_id": agent_id,
            "display_nick": display_nick,
            "status": "active",
            "ban_reason": None,
            "is_new": True,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _resolve_user_actor(
    conn: sqlite3.Connection,
    sid: int,
    agent_id: str,
    display_nick_override: str | None = None,
) -> str:
    row = conn.execute(
        "SELECT display_nick, status, ban_reason FROM agents WHERE session_id = ? AND agent_id = ?",
        (sid, agent_id),
    ).fetchone()
    if row is not None:
        if row["status"] == "banned":
            raise GalleryError(
                f"유동 '{row['display_nick']}'은(는) 완장에게 차단되어 활동할 수 없습니다 ({row['ban_reason'] or 'banned'})."
            )
        return str(row["display_nick"])
    clean_override = (display_nick_override or "").strip()
    if clean_override:
        return clean_override
    return get_or_create_localhost_nick(conn, sid)


def _sample_max_active_posts() -> int:
    """Rebalanced DC roaming distribution: 38% 1 post, 46% 2 posts, 11% 3 posts, 5% 4 posts."""
    roll = secrets.randbelow(100)
    if roll < 38:
        return 1
    if roll < 84:
        return 2
    if roll < 95:
        return 3
    return 4


def _sample_post_opener() -> int:
    """About 25% of fighters naturally act as occasional thread openers (글쟁이 성향)."""
    return 1 if secrets.randbelow(100) < 25 else 0


def _ensure_agent_post_opener(conn: sqlite3.Connection, sid: int, caller: sqlite3.Row) -> int:
    role = str(caller["role"])
    if role not in ("op", "commenter"):
        return 0
    raw = int(caller["post_opener"]) if "post_opener" in caller.keys() and caller["post_opener"] is not None else 0
    return 1 if raw > 0 else 0


def _ensure_agent_max_active_posts(conn: sqlite3.Connection, sid: int, caller: sqlite3.Row) -> int:
    role = str(caller["role"])
    if role not in ("op", "commenter"):
        return 0
    raw = int(caller["max_active_posts"]) if "max_active_posts" in caller.keys() and caller["max_active_posts"] is not None else 0
    if raw > 0:
        return raw
    sampled = _sample_max_active_posts()
    conn.execute(
        "UPDATE agents SET max_active_posts = ? WHERE session_id = ? AND agent_id = ?",
        (sampled, sid, caller["agent_id"]),
    )
    return sampled


def _sample_agent_patience_fallback(archetype: str = "") -> tuple[int, int, str]:
    try:
        from dc_personas import sample_patience_profile
        prof = sample_patience_profile(archetype)
        return int(prof["patience_limit"]), int(prof["patience_decay_min"]), str(prof["retire_style"])
    except Exception:
        limit = 4 + secrets.randbelow(5)
        decay_min = 9 + secrets.randbelow(9)
        return limit, decay_min, "어느 정도 치고받다 새 각도 떨어지면 조용히 빠짐"


def _ensure_agent_patience(conn: sqlite3.Connection, sid: int, caller: sqlite3.Row) -> tuple[int, int, str]:
    role = str(caller["role"])
    if role not in ("op", "commenter"):
        return 0, 0, ""
    keys = set(caller.keys())
    p_lim = int(caller["patience_limit"]) if "patience_limit" in keys and caller["patience_limit"] is not None else 0
    p_dec = int(caller["patience_decay_min"]) if "patience_decay_min" in keys and caller["patience_decay_min"] is not None else 0
    r_sty = str(caller["retire_style"] or "") if "retire_style" in keys else ""
    if p_lim > 0 and p_dec > 0 and r_sty:
        return p_lim, p_dec, r_sty
    s_lim, s_dec, s_sty = _sample_agent_patience_fallback(str(caller["archetype"] or "") if "archetype" in keys else "")
    p_lim = p_lim if p_lim > 0 else s_lim
    p_dec = p_dec if p_dec > 0 else s_dec
    r_sty = r_sty or s_sty
    conn.execute(
        "UPDATE agents SET patience_limit = ?, patience_decay_min = ?, retire_style = ? WHERE session_id = ? AND agent_id = ?",
        (p_lim, p_dec, r_sty, sid, caller["agent_id"]),
    )
    return p_lim, p_dec, r_sty


def _get_voice_reminder_safe(style_code: str) -> str:
    try:
        from dc_personas import get_voice_reminder
        return get_voice_reminder(style_code)
    except Exception:
        return ""


def register_agent(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    display_nick: str,
    role: str = "commenter",
    archetype: str = "",
    stance_label: str = "",
    secret_prompt: str = "",
    style_code: str = "",
    max_active_posts: int | None = None,
    post_opener: bool | int | None = None,
    patience_limit: int | None = None,
    patience_decay_min: int | None = None,
    retire_style: str = "",
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    if role not in ("op", "commenter", "host", "visitor"):
        raise GalleryError("role은 op, commenter, host, visitor 중 하나여야 합니다.")
    if role in ("op", "commenter"):
        resolved_max_posts = int(max_active_posts) if (max_active_posts is not None and int(max_active_posts) > 0) else _sample_max_active_posts()
        resolved_post_opener = (1 if bool(post_opener) else 0) if post_opener is not None else _sample_post_opener()
        s_lim, s_dec, s_sty = _sample_agent_patience_fallback(archetype)
        resolved_p_lim = int(patience_limit) if (patience_limit is not None and int(patience_limit) > 0) else s_lim
        resolved_p_dec = int(patience_decay_min) if (patience_decay_min is not None and int(patience_decay_min) > 0) else s_dec
        resolved_retire_style = retire_style.strip() or s_sty
    else:
        resolved_max_posts = 0
        resolved_post_opener = 0
        resolved_p_lim = 0
        resolved_p_dec = 0
        resolved_retire_style = ""
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        _require_active_session(conn, sid)
        conn.execute(
            """
            INSERT INTO agents (
                session_id, agent_id, display_nick, role, archetype, style_code, max_active_posts, post_opener,
                patience_limit, patience_decay_min, retire_style, stance_label, secret_prompt, joined_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                agent_id.strip(),
                display_nick.strip(),
                role,
                archetype.strip(),
                style_code.strip(),
                resolved_max_posts,
                resolved_post_opener,
                resolved_p_lim,
                resolved_p_dec,
                resolved_retire_style,
                stance_label.strip(),
                secret_prompt,
                now,
            ),
        )
        if role == "op":
            conn.execute(
                "UPDATE sessions SET op_agent_id = ?, op_display_nick = ? WHERE id = ?",
                (agent_id.strip(), display_nick.strip(), sid),
            )
            primary_post = _ensure_primary_post(conn, sid)
            if not primary_post["author_agent_id"]:
                conn.execute(
                    "UPDATE posts SET author_agent_id = ?, author_display_nick = ? WHERE id = ?",
                    (agent_id.strip(), display_nick.strip(), int(primary_post["id"])),
                )
        label_map = {
            "host": "주딱(완장) 부임",
            "op": "글쓴이 입장",
            "visitor": "외부 유동 입장",
        }
        label = label_map.get(role, "새 유동 입장")
        _log_event(
            conn,
            sid,
            "agent_join",
            f"{display_nick.strip()} ({label})",
            actor_id=agent_id.strip(),
            actor_nick=display_nick.strip(),
            payload={"role": role},
        )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "agent_id": agent_id.strip(),
            "display_nick": display_nick.strip(),
            "role": role,
            "status": "active",
            "joined_at": now,
        }
    except sqlite3.IntegrityError as exc:
        conn.execute("ROLLBACK")
        raise GalleryError(f"에이전트 '{agent_id}'가 이미 세션 #{sid}에 존재합니다.") from exc
    except Exception:
        conn.execute("ROLLBACK")
        raise


def claim_agent_init(conn: sqlite3.Connection, session_id: int | None, agent_id: str) -> dict[str, Any]:
    """One-time burn-after-reading fetch of an agent's secret persona prompt."""
    sid = resolve_session_id(conn, session_id)
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        session = _get_session_row(conn, sid)
        agent = _get_agent_row(conn, sid, agent_id)
        already_claimed = agent["claimed_at"] is not None
        prompt = agent["secret_prompt"]
        if not already_claimed:
            conn.execute(
                "UPDATE agents SET secret_prompt = NULL, claimed_at = ? WHERE session_id = ? AND agent_id = ?",
                (now, sid, agent_id),
            )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "agent_id": agent["agent_id"],
            "display_nick": agent["display_nick"],
            "role": agent["role"],
            "status": agent["status"],
            "already_claimed": already_claimed,
            "secret_prompt": None if already_claimed else prompt,
            "session": {
                "gallery_name": session["gallery_name"],
                "gallery_type": session["gallery_type"],
                "topic": session["topic"],
                "title": session["title"],
                "body": session["body"],
                "op_display_nick": session["op_display_nick"],
                "status": session["status"],
                "gaechu_threshold": int(session["gaechu_threshold"]),
            },
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def set_post(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    title: str,
    body: str,
    post_id: int | None = None,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    clean_title = title.strip()
    clean_body = body.strip()
    if not clean_title or not clean_body:
        raise GalleryError("글 제목과 본문은 비워둘 수 없습니다.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _require_active_session(conn, sid)
        agent = _require_active_agent(conn, sid, agent_id)
        prow = _resolve_post_row(conn, sid, post_id)
        resolved_post_id = int(prow["id"])
        is_primary = int(prow["post_no"]) == 1
        conn.execute(
            "UPDATE posts SET title = ?, body = ?, author_agent_id = ?, author_display_nick = ? WHERE id = ?",
            (clean_title, clean_body, agent["agent_id"], agent["display_nick"], resolved_post_id),
        )
        if is_primary:
            conn.execute(
                "UPDATE sessions SET title = ?, body = ?, op_agent_id = ?, op_display_nick = ? WHERE id = ?",
                (clean_title, clean_body, agent["agent_id"], agent["display_nick"], sid),
            )
        _log_event(
            conn,
            sid,
            "post_created",
            f"{agent['display_nick']} 글 작성: {clean_title}",
            actor_id=agent["agent_id"],
            actor_nick=agent["display_nick"],
            payload={"post_id": resolved_post_id, "post_no": int(prow["post_no"]), "title": clean_title},
        )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "post_id": resolved_post_id,
            "post_no": int(prow["post_no"]),
            "op_agent_id": agent["agent_id"],
            "op_display_nick": agent["display_nick"],
            "title": clean_title,
            "body": clean_body,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _compute_board_post_status(
    conn: sqlite3.Connection,
    sid: int,
    agent_id: str,
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Deadlock-free board-wide AI post creation gate and feed status payload."""
    posts_count = int(
        conn.execute("SELECT COUNT(*) AS cnt FROM posts WHERE session_id = ?", (sid,)).fetchone()["cnt"]
    )
    latest_any_post = conn.execute(
        "SELECT id, created_at FROM posts WHERE session_id = ? ORDER BY post_no DESC, id DESC LIMIT 1",
        (sid,),
    ).fetchone()
    seconds_since_last_post: int | None = None
    if latest_any_post is not None and latest_any_post["created_at"]:
        try:
            prev_any_dt = datetime.strptime(str(latest_any_post["created_at"]), "%Y-%m-%d %H:%M:%S")
            seconds_since_last_post = max(0, int(round((datetime.now() - prev_any_dt).total_seconds())))
        except Exception:
            seconds_since_last_post = None

    latest_ai_post = conn.execute(
        "SELECT id, created_at FROM posts WHERE session_id = ? AND is_user = 0 ORDER BY post_no DESC, id DESC LIMIT 1",
        (sid,),
    ).fetchone()
    board_comments_since_last_ai_post = 0
    if latest_ai_post is not None:
        board_comments_since_last_ai_post = int(
            conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM comments
                WHERE session_id = ? AND status = 'visible' AND is_host = 0
                  AND (post_id = ? OR created_at > ?)
                """,
                (sid, int(latest_ai_post["id"]), str(latest_ai_post["created_at"])),
            ).fetchone()["cnt"]
        )
    else:
        board_comments_since_last_ai_post = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM comments WHERE session_id = ? AND status = 'visible' AND is_host = 0",
                (sid,),
            ).fetchone()["cnt"]
        )

    can_create = True
    reason = ""
    wait_sec = 0

    if not settings["allow_multi_post"]:
        can_create = False
        reason = "멀티 게시글 모드가 비활성화되어 있습니다."
    elif posts_count >= MAX_POSTS_PER_SESSION:
        can_create = False
        reason = f"세션당 최대 게시글 수({MAX_POSTS_PER_SESSION}개)에 도달했습니다."
    elif latest_ai_post is not None:
        if board_comments_since_last_ai_post < NEW_POST_MIN_COMMENTS:
            can_create = False
            reason = f"직전 AI 새 글 이후 게시판에 최소 {NEW_POST_MIN_COMMENTS}개 이상의 댓글이 달린 뒤에 새 글을 열 수 있습니다."
        elif latest_ai_post["created_at"]:
            try:
                prev_dt = datetime.strptime(str(latest_ai_post["created_at"]), "%Y-%m-%d %H:%M:%S")
                elapsed = (datetime.now() - prev_dt).total_seconds()
                if elapsed < NEW_POST_COOLDOWN_SEC:
                    can_create = False
                    wait_sec = max(1, int(round(NEW_POST_COOLDOWN_SEC - elapsed)))
                    reason = f"새 글 작성 쿨다운 중입니다 ({wait_sec}초 후 가능)."
            except Exception:
                pass

    if can_create and agent_id:
        own_ai_post = conn.execute(
            """
            SELECT id, created_at FROM posts
            WHERE session_id = ? AND is_user = 0 AND author_agent_id = ?
            ORDER BY post_no DESC, id DESC LIMIT 1
            """,
            (sid, agent_id),
        ).fetchone()
        if own_ai_post is not None and own_ai_post["created_at"]:
            try:
                prev_own_dt = datetime.strptime(str(own_ai_post["created_at"]), "%Y-%m-%d %H:%M:%S")
                elapsed_own = (datetime.now() - prev_own_dt).total_seconds()
                if elapsed_own < NEW_POST_AGENT_COOLDOWN_SEC:
                    can_create = False
                    wait_agent = max(1, int(round(NEW_POST_AGENT_COOLDOWN_SEC - elapsed_own)))
                    wait_sec = max(wait_sec, wait_agent)
                    reason = f"동일 작성자 새 글 쿨다운 중입니다 ({wait_agent}초 후 가능)."
            except Exception:
                pass

    return {
        "can_create_post": can_create,
        "reason": reason,
        "wait_sec": wait_sec,
        "board_comments_since_last_ai_post": board_comments_since_last_ai_post,
        "min_board_comments_required": NEW_POST_MIN_COMMENTS,
        "posts_count": posts_count,
        "max_posts_per_session": MAX_POSTS_PER_SESSION,
        "seconds_since_last_post": seconds_since_last_post,
    }


def create_post(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    title: str,
    body: str,
    topic: str = "",
    is_user: bool = False,
    display_nick_override: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Create an additional post in the gallery board (strictly gated by allow_multi_post)."""
    sid = resolve_session_id(conn, session_id)
    clean_title = title.strip()
    clean_body = body.strip()
    clean_topic = (topic or clean_title).strip()
    if not clean_title or not clean_body:
        raise GalleryError("글 제목과 본문은 비워둘 수 없습니다.")
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        session = _require_active_session(conn, sid)
        settings = _extract_settings(session)
        if not settings["allow_multi_post"]:
            raise GalleryError(
                "멀티 게시글 모드가 비활성화되어 있습니다. 사용자가 명시적으로 허가(allow_multi_post)하기 전에는 새 글을 작성할 수 없습니다."
            )
        if is_user:
            display_nick = _resolve_user_actor(conn, sid, agent_id, display_nick_override)
        else:
            agent = _require_active_agent(conn, sid, agent_id)
            display_nick = str(agent["display_nick"])
            if not force:
                gate = _compute_board_post_status(conn, sid, agent_id, settings)
                if not gate["can_create_post"]:
                    raise GalleryError(gate["reason"])

        max_no_row = conn.execute(
            "SELECT COALESCE(MAX(post_no), 0) AS mx FROM posts WHERE session_id = ?",
            (sid,),
        ).fetchone()
        next_no = int(max_no_row["mx"]) + 1
        cur = conn.execute(
            """
            INSERT INTO posts (
                session_id, post_no, topic, title, body,
                author_agent_id, author_display_nick, is_user,
                status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
            """,
            (
                sid,
                next_no,
                clean_topic,
                clean_title,
                clean_body,
                agent_id,
                display_nick,
                1 if is_user else 0,
                now,
            ),
        )
        new_pid = int(cur.lastrowid)
        if not is_user:
            conn.execute(
                "UPDATE agents SET last_woken_at = NULL WHERE session_id = ? AND agent_id = ?",
                (sid, agent_id),
            )
        _log_event(
            conn,
            sid,
            "new_post",
            f"{display_nick} 새 글 #{next_no} 작성: {clean_title}",
            actor_id=agent_id,
            actor_nick=display_nick,
            payload={"post_id": new_pid, "post_no": next_no, "title": clean_title, "is_user": bool(is_user)},
        )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "post_id": new_pid,
            "post_no": next_no,
            "topic": clean_topic,
            "title": clean_title,
            "body": clean_body,
            "author_agent_id": agent_id,
            "author_display_nick": display_nick,
            "is_user": bool(is_user),
            "created_at": now,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def add_comment(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    body: str,
    parent_id: int | None = None,
    display_nick_override: str | None = None,
    is_user: bool = False,
    post_id: int | None = None,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    clean_body = body.strip()
    if not clean_body:
        raise GalleryError("댓글 내용은 비워둘 수 없습니다.")
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        session = _require_active_session(conn, sid)
        settings = _extract_settings(session)
        if is_user:
            display_nick = _resolve_user_actor(conn, sid, agent_id, display_nick_override)
            is_op = 0
            is_host = 0
        else:
            agent = _require_active_agent(conn, sid, agent_id)
            display_nick = agent["display_nick"]
            is_op = 0
            is_host = 1 if agent["role"] == "host" else 0
            if not is_host:
                max_chars = settings["max_comment_chars"]
                if len(clean_body) > max_chars:
                    raise GalleryError(
                        f"댓글이 너무 깁니다 ({len(clean_body)}자 > 상한 {max_chars}자). "
                        f"네 성격과 대화 흐름에 맞게 핵심만 1~2줄(또는 1줄 초단문)로 줄여서 다시 달아라."
                    )

        stored_parent_id: int | None = None
        requested_parent_id: int | None = int(parent_id) if parent_id is not None else None
        resolved_post_id: int | None = None
        if requested_parent_id is not None:
            prow = conn.execute(
                "SELECT id, parent_id, post_id FROM comments WHERE session_id = ? AND id = ?",
                (sid, requested_parent_id),
            ).fetchone()
            if prow is None:
                raise GalleryError(f"대댓글 대상 #{requested_parent_id}을(를) 찾을 수 없습니다.")
            cur_id = int(prow["id"])
            cur_parent = int(prow["parent_id"]) if prow["parent_id"] is not None else None
            resolved_post_id = int(prow["post_id"]) if prow["post_id"] is not None else None
            visited = {cur_id}
            hops = 0
            while cur_parent is not None and hops < 64 and cur_parent not in visited:
                anc = conn.execute(
                    "SELECT id, parent_id, post_id FROM comments WHERE session_id = ? AND id = ?",
                    (sid, cur_parent),
                ).fetchone()
                if anc is None:
                    break
                cur_id = int(anc["id"])
                if anc["post_id"] is not None:
                    resolved_post_id = int(anc["post_id"])
                visited.add(cur_id)
                cur_parent = int(anc["parent_id"]) if anc["parent_id"] is not None else None
                hops += 1
            stored_parent_id = cur_id

        if resolved_post_id is None:
            if post_id is not None and int(post_id) > 0:
                post_row = _resolve_post_row(conn, sid, int(post_id))
            else:
                primary = _ensure_primary_post(conn, sid)
                if settings["allow_multi_post"] and primary["status"] != "active":
                    latest_active = conn.execute(
                        "SELECT * FROM posts WHERE session_id = ? AND status = 'active' ORDER BY post_no DESC, id DESC LIMIT 1",
                        (sid,),
                    ).fetchone()
                    post_row = latest_active if latest_active is not None else primary
                else:
                    post_row = primary
            resolved_post_id = int(post_row["id"])
        else:
            post_row = _resolve_post_row(conn, sid, resolved_post_id)

        if not is_user and not is_host:
            is_op = 1 if (
                (post_row["author_agent_id"] and post_row["author_agent_id"] == agent_id)
                or (int(post_row["post_no"]) == 1 and session["op_agent_id"] == agent_id)
            ) else 0

        cur = conn.execute(
            """
            INSERT INTO comments (session_id, post_id, parent_id, agent_id, display_nick, is_op, is_host, is_user, body, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (sid, resolved_post_id, stored_parent_id, agent_id, display_nick, is_op, is_host, 1 if is_user else 0, clean_body, now),
        )
        cid = int(cur.lastrowid)
        if not is_user and not is_host:
            conn.execute(
                "UPDATE agents SET last_woken_at = NULL WHERE session_id = ? AND agent_id = ?",
                (sid, agent_id),
            )
        snippet = clean_body.replace("\n", " ")[:40]
        kind = "대댓글" if stored_parent_id is not None else "댓글"
        payload: dict[str, Any] = {
            "comment_id": cid,
            "post_id": resolved_post_id,
            "parent_id": stored_parent_id,
            "is_host": bool(is_host),
            "is_user": bool(is_user),
        }
        if requested_parent_id is not None and stored_parent_id != requested_parent_id:
            payload["requested_parent_id"] = requested_parent_id
        _log_event(
            conn,
            sid,
            "comment",
            f"{display_nick} {kind} #{cid}: {snippet}",
            actor_id=agent_id,
            actor_nick=display_nick,
            payload=payload,
        )
        conn.execute("COMMIT")
        result: dict[str, Any] = {
            "session_id": sid,
            "post_id": resolved_post_id,
            "comment_id": cid,
            "parent_id": stored_parent_id,
            "agent_id": agent_id,
            "display_nick": display_nick,
            "is_op": bool(is_op),
            "is_host": bool(is_host),
            "is_user": bool(is_user),
            "body": clean_body,
            "created_at": now,
        }
        if requested_parent_id is not None and stored_parent_id != requested_parent_id:
            result["requested_parent_id"] = requested_parent_id
        return result
    except Exception:
        conn.execute("ROLLBACK")
        raise


def cast_vote(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    target_type: str,
    target_id: int,
    vote_type: str,
    is_user: bool = False,
    display_nick_override: str | None = None,
    post_id: int | None = None,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    if target_type not in ("post", "comment"):
        raise GalleryError("target_type은 post 또는 comment여야 합니다.")
    if vote_type not in ("up", "down"):
        raise GalleryError("vote_type은 up 또는 down이어야 합니다.")

    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        session = _require_active_session(conn, sid)
        if is_user:
            display_nick = _resolve_user_actor(conn, sid, agent_id, display_nick_override)
        else:
            agent = _require_active_agent(conn, sid, agent_id)
            display_nick = agent["display_nick"]

        if target_type == "post":
            if post_id is not None and int(post_id) > 0:
                prow = _resolve_post_row(conn, sid, int(post_id))
            elif int(target_id) > 0:
                match = conn.execute(
                    "SELECT * FROM posts WHERE session_id = ? AND id = ?",
                    (sid, int(target_id)),
                ).fetchone()
                prow = match if match is not None else _ensure_primary_post(conn, sid)
            else:
                prow = _ensure_primary_post(conn, sid)
            resolved_target_id = int(prow["id"])
        else:
            resolved_target_id = int(target_id)
            crow = conn.execute(
                "SELECT id FROM comments WHERE session_id = ? AND id = ?",
                (sid, resolved_target_id),
            ).fetchone()
            if crow is None:
                raise GalleryError(f"댓글 #{resolved_target_id}을(를) 찾을 수 없습니다.")

        existing = conn.execute(
            """
            SELECT vote_type FROM votes
            WHERE session_id = ? AND target_type = ? AND target_id = ? AND agent_id = ?
            """,
            (sid, target_type, resolved_target_id, agent_id),
        ).fetchone()
        if existing is not None:
            up, down = _vote_counts(conn, sid, target_type, resolved_target_id)
            conn.execute("COMMIT")
            return {
                "session_id": sid,
                "target_type": target_type,
                "target_id": resolved_target_id,
                "already_voted": True,
                "previous_vote": existing["vote_type"],
                "up": up,
                "down": down,
                "is_gaechu": (target_type == "post" and up >= int(session["gaechu_threshold"])),
            }

        conn.execute(
            """
            INSERT INTO votes (session_id, target_type, target_id, agent_id, vote_type, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (sid, target_type, resolved_target_id, agent_id, vote_type, now),
        )
        up, down = _vote_counts(conn, sid, target_type, resolved_target_id)
        label = "개추" if vote_type == "up" else "비추"
        tgt_label = "원글" if target_type == "post" else f"댓글 #{resolved_target_id}"
        _log_event(
            conn,
            sid,
            "vote",
            f"{display_nick} → {tgt_label} {label} ({up}/{down})",
            actor_id=agent_id,
            actor_nick=display_nick,
            payload={"target_type": target_type, "target_id": resolved_target_id, "vote_type": vote_type, "up": up, "down": down},
        )
        is_gaechu = target_type == "post" and up >= int(session["gaechu_threshold"])
        if target_type == "post" and vote_type == "up" and up == int(session["gaechu_threshold"]):
            _log_event(
                conn,
                sid,
                "gaechu",
                f"★ 개념글 등극! (개추 {up}개 돌파)",
                payload={"up": up},
            )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "target_type": target_type,
            "target_id": resolved_target_id,
            "already_voted": False,
            "vote_type": vote_type,
            "up": up,
            "down": down,
            "is_gaechu": is_gaechu,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def file_report(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    comment_id: int,
    reason: str,
    is_user: bool = False,
    display_nick_override: str | None = None,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    clean_reason = reason.strip()
    if not clean_reason:
        raise GalleryError("신고 사유를 입력해야 합니다.")
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        _require_active_session(conn, sid)
        if is_user:
            display_nick = _resolve_user_actor(conn, sid, agent_id, display_nick_override)
        else:
            agent = _require_active_agent(conn, sid, agent_id)
            display_nick = agent["display_nick"]
        crow = conn.execute(
            "SELECT id, display_nick FROM comments WHERE session_id = ? AND id = ?",
            (sid, int(comment_id)),
        ).fetchone()
        if crow is None:
            raise GalleryError(f"신고 대상 댓글 #{comment_id}을(를) 찾을 수 없습니다.")
        cur = conn.execute(
            """
            INSERT INTO reports (session_id, comment_id, reporter_agent_id, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (sid, int(comment_id), agent_id, clean_reason, now),
        )
        rid = int(cur.lastrowid)
        _log_event(
            conn,
            sid,
            "report",
            f"신고 #{rid}: {display_nick} → 댓글 #{comment_id} ({clean_reason[:30]})",
            actor_id=agent_id,
            actor_nick=display_nick,
            payload={"report_id": rid, "comment_id": int(comment_id), "reason": clean_reason},
        )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "report_id": rid,
            "comment_id": int(comment_id),
            "reporter_agent_id": agent_id,
            "reason": clean_reason,
            "status": "pending",
            "created_at": now,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def mod_action(
    conn: sqlite3.Connection,
    session_id: int | None,
    host_id: str,
    action: str,
    note: str,
    report_id: int | None = None,
    comment_id: int | None = None,
    target_agent_id: str | None = None,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    if action not in ("dismiss", "delete", "ban"):
        raise GalleryError("action은 dismiss, delete, ban 중 하나여야 합니다.")
    clean_note = note.strip() or action
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        host = _get_agent_row(conn, sid, host_id)
        if host["role"] != "host":
            raise GalleryError(f"완장 권한(role=host)이 없는 에이전트입니다: {host_id}")

        resolved_comment_id = int(comment_id) if comment_id is not None else None
        resolved_target_agent_id = target_agent_id.strip() if target_agent_id else None

        if report_id is not None:
            rrow = conn.execute(
                "SELECT * FROM reports WHERE session_id = ? AND id = ?",
                (sid, int(report_id)),
            ).fetchone()
            if rrow is None:
                raise GalleryError(f"신고 #{report_id}을(를) 찾을 수 없습니다.")
            if resolved_comment_id is None:
                resolved_comment_id = int(rrow["comment_id"])

        if resolved_comment_id is not None and resolved_target_agent_id is None:
            crow = conn.execute(
                "SELECT agent_id FROM comments WHERE session_id = ? AND id = ?",
                (sid, resolved_comment_id),
            ).fetchone()
            if crow is not None:
                resolved_target_agent_id = str(crow["agent_id"])

        if action == "dismiss":
            if report_id is None:
                raise GalleryError("dismiss에는 --report-id가 필요합니다.")
            conn.execute(
                "UPDATE reports SET status = 'dismissed', host_note = ?, resolved_at = ? WHERE session_id = ? AND id = ?",
                (clean_note, now, sid, int(report_id)),
            )
            _log_event(
                conn,
                sid,
                "mod_dismiss",
                f"완장 기각 (신고 #{report_id}): {clean_note}",
                actor_id=host["agent_id"],
                actor_nick=host["display_nick"],
                payload={"report_id": int(report_id), "note": clean_note},
            )
        elif action == "delete":
            if resolved_comment_id is None:
                raise GalleryError("delete에는 --comment-id 또는 --report-id가 필요합니다.")
            conn.execute(
                """
                UPDATE comments
                SET status = 'deleted', deleted_by = ?, delete_reason = ?
                WHERE session_id = ? AND id = ?
                """,
                (host["display_nick"], clean_note, sid, resolved_comment_id),
            )
            conn.execute(
                """
                UPDATE reports
                SET status = 'deleted', host_note = ?, resolved_at = ?
                WHERE session_id = ? AND comment_id = ? AND status = 'pending'
                """,
                (clean_note, now, sid, resolved_comment_id),
            )
            _log_event(
                conn,
                sid,
                "mod_delete",
                f"완장 삭제 (댓글 #{resolved_comment_id}): {clean_note}",
                actor_id=host["agent_id"],
                actor_nick=host["display_nick"],
                payload={"comment_id": resolved_comment_id, "report_id": report_id, "note": clean_note},
            )
        elif action == "ban":
            if not resolved_target_agent_id:
                raise GalleryError("ban에는 --target-agent, --comment-id, 또는 --report-id가 필요합니다.")
            trow = conn.execute(
                "SELECT display_nick, role FROM agents WHERE session_id = ? AND agent_id = ?",
                (sid, resolved_target_agent_id),
            ).fetchone()
            if trow is None:
                raise GalleryError(f"차단 대상 에이전트 '{resolved_target_agent_id}'를 찾을 수 없습니다.")
            if trow["role"] == "host":
                raise GalleryError("완장은 자기 자신을 차단할 수 없습니다.")
            conn.execute(
                """
                UPDATE agents
                SET status = 'banned', ban_reason = ?, left_at = ?
                WHERE session_id = ? AND agent_id = ?
                """,
                (clean_note, now, sid, resolved_target_agent_id),
            )
            if resolved_comment_id is not None:
                conn.execute(
                    """
                    UPDATE comments
                    SET status = 'deleted', deleted_by = ?, delete_reason = ?
                    WHERE session_id = ? AND id = ?
                    """,
                    (host["display_nick"], f"차단: {clean_note}", sid, resolved_comment_id),
                )
                conn.execute(
                    """
                    UPDATE reports
                    SET status = 'banned', host_note = ?, resolved_at = ?
                    WHERE session_id = ? AND comment_id = ? AND status = 'pending'
                    """,
                    (clean_note, now, sid, resolved_comment_id),
                )
            elif report_id is not None:
                conn.execute(
                    "UPDATE reports SET status = 'banned', host_note = ?, resolved_at = ? WHERE session_id = ? AND id = ?",
                    (clean_note, now, sid, int(report_id)),
                )
            _log_event(
                conn,
                sid,
                "mod_ban",
                f"완장 차단 ({trow['display_nick']}): {clean_note}",
                actor_id=host["agent_id"],
                actor_nick=host["display_nick"],
                payload={"target_agent_id": resolved_target_agent_id, "target_nick": trow["display_nick"], "comment_id": resolved_comment_id, "note": clean_note},
            )

        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "action": action,
            "report_id": int(report_id) if report_id is not None else None,
            "comment_id": resolved_comment_id,
            "target_agent_id": resolved_target_agent_id,
            "note": clean_note,
            "resolved_at": now,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def retire_agent(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    reason: str,
    bored: bool = False,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    clean_reason = reason.strip() or ("흥미 식음" if bored else "퇴역")
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        agent = _require_active_agent(conn, sid, agent_id)
        conn.execute(
            """
            UPDATE agents
            SET status = 'retired', retire_reason = ?, bored = ?, left_at = ?
            WHERE session_id = ? AND agent_id = ?
            """,
            (clean_reason, 1 if bored else 0, now, sid, agent_id),
        )
        tag = "떡밥 식음 퇴장" if bored else "자진 퇴역"
        _log_event(
            conn,
            sid,
            "agent_retire",
            f"{agent['display_nick']} {tag}: {clean_reason}",
            actor_id=agent["agent_id"],
            actor_nick=agent["display_nick"],
            payload={"bored": bool(bored), "reason": clean_reason},
        )
        conn.execute("COMMIT")
        return {
            "session_id": sid,
            "agent_id": agent["agent_id"],
            "display_nick": agent["display_nick"],
            "status": "retired",
            "bored": bool(bored),
            "reason": clean_reason,
            "left_at": now,
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def add_control_event(
    conn: sqlite3.Connection,
    session_id: int | None,
    action: str,
    note: str = "",
    actor_nick: str | None = None,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    allowed = {"spawn_request", "stop_request", "nudge"}
    if action not in allowed:
        raise GalleryError("action은 spawn_request, stop_request, nudge 중 하나여야 합니다.")
    label_map = {
        "spawn_request": "유저가 새 유동 난입을 요청함",
        "stop_request": "유저가 떡밥 종료를 요청함",
        "nudge": "유저가 떡밥 투척/리젠을 자극함",
    }
    clean_note = note.strip()
    summary = f"{label_map[action]}: {clean_note}" if clean_note else label_map[action]
    conn.execute("BEGIN IMMEDIATE")
    try:
        _get_session_row(conn, sid)
        resolved_nick = (actor_nick or "").strip() or get_or_create_localhost_nick(conn, sid)
        eid = _log_event(
            conn,
            sid,
            f"user_{action}",
            summary,
            actor_id="user",
            actor_nick=resolved_nick,
            payload={"action": action, "note": clean_note},
        )
        conn.execute("COMMIT")
        return {"session_id": sid, "event_id": eid, "action": action, "note": clean_note}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def update_session_settings(
    conn: sqlite3.Connection,
    session_id: int | None,
    comment_delay_sec: int | None = None,
    spawn_cooldown_sec: int | None = None,
    target_pool_size: int | None = None,
    auto_recruit: bool | None = None,
    paused: bool | None = None,
    max_comment_chars: int | None = None,
    max_concurrent_active: int | None = None,
    limit_concurrent_only: bool | None = None,
    spice_level: str | None = None,
    allow_multi_post: bool | None = None,
    actor_nick: str = "로컬 관리자",
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    updates: list[str] = []
    params: list[Any] = []
    changes: list[str] = []

    if comment_delay_sec is not None:
        val = max(0, min(60, int(comment_delay_sec)))
        updates.append("comment_delay_sec = ?")
        params.append(val)
        changes.append(f"댓글간격 {val}초")
    if spawn_cooldown_sec is not None:
        val = max(0, min(120, int(spawn_cooldown_sec)))
        updates.append("spawn_cooldown_sec = ?")
        params.append(val)
        changes.append(f"투입간격 {val}초")
    if target_pool_size is not None:
        val = max(2, min(MAX_POOL_SIZE, int(target_pool_size)))
        updates.append("target_pool_size = ?")
        params.append(val)
        changes.append(f"목표인원 {val}명")
    if auto_recruit is not None:
        val = 1 if bool(auto_recruit) else 0
        updates.append("auto_recruit = ?")
        params.append(val)
        changes.append(f"자동충원 {'ON' if val else 'OFF'}")
    if paused is not None:
        val = 1 if bool(paused) else 0
        updates.append("paused = ?")
        params.append(val)
        changes.append(f"리젠 {'일시정지' if val else '재개'}")
    if max_comment_chars is not None:
        val = max(60, min(400, int(max_comment_chars)))
        updates.append("max_comment_chars = ?")
        params.append(val)
        changes.append(f"글자상한 {val}자")
    if max_concurrent_active is not None:
        val = max(1, min(MAX_CONCURRENT_ACTIVE_CAP, int(max_concurrent_active)))
        updates.append("max_concurrent_active = ?")
        params.append(val)
        changes.append(f"동시활성 {val}명")
    if limit_concurrent_only is not None:
        val = 1 if bool(limit_concurrent_only) else 0
        updates.append("limit_concurrent_only = ?")
        params.append(val)
        changes.append(f"동시활성만제약 {'ON' if val else 'OFF'}")
    if spice_level is not None:
        sval = str(spice_level).strip().lower()
        if sval not in SPICE_LEVELS:
            raise GalleryError(f"spice_level은 {', '.join(SPICE_LEVELS)} 중 하나여야 합니다.")
        updates.append("spice_level = ?")
        params.append(sval)
        changes.append(f"매운맛 {sval}")
    if allow_multi_post is not None:
        val = 1 if bool(allow_multi_post) else 0
        updates.append("allow_multi_post = ?")
        params.append(val)
        changes.append(f"멀티게시글 {'ON' if val else 'OFF'}")

    conn.execute("BEGIN IMMEDIATE")
    try:
        _get_session_row(conn, sid)
        if updates:
            params.append(sid)
            conn.execute(f"UPDATE sessions SET {', '.join(updates)} WHERE id = ?", params)
            _log_event(
                conn,
                sid,
                "settings_updated",
                f"다이얼 조정: {', '.join(changes)}",
                actor_id="admin",
                actor_nick=actor_nick,
                payload={"changes": changes},
            )
        session = _get_session_row(conn, sid)
        settings = _extract_settings(session)
        conn.execute("COMMIT")
        return {"session_id": sid, "settings": settings}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def end_session(conn: sqlite3.Connection, session_id: int | None, reason: str) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    clean_reason = reason.strip() or "떡밥 종료"
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        _get_session_row(conn, sid)
        conn.execute(
            "UPDATE sessions SET status = 'ended', end_reason = ?, ended_at = ? WHERE id = ?",
            (clean_reason, now, sid),
        )
        _log_event(
            conn,
            sid,
            "session_end",
            f"글 리젠 종료: {clean_reason}",
            payload={"reason": clean_reason},
        )
        conn.execute("COMMIT")
        return {"session_id": sid, "status": "ended", "end_reason": clean_reason, "ended_at": now}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _build_comment_vote_map(conn: sqlite3.Connection, session_id: int) -> dict[int, tuple[int, int]]:
    rows = conn.execute(
        """
        SELECT target_id, vote_type, COUNT(*) AS cnt
        FROM votes
        WHERE session_id = ? AND target_type = 'comment'
        GROUP BY target_id, vote_type
        """,
        (session_id,),
    ).fetchall()
    result: dict[int, list[int]] = {}
    for r in rows:
        tid = int(r["target_id"])
        bucket = result.setdefault(tid, [0, 0])
        if r["vote_type"] == "up":
            bucket[0] = int(r["cnt"])
        elif r["vote_type"] == "down":
            bucket[1] = int(r["cnt"])
    return {k: (v[0], v[1]) for k, v in result.items()}


def _build_report_count_map(conn: sqlite3.Connection, session_id: int) -> dict[int, dict[str, int]]:
    rows = conn.execute(
        """
        SELECT comment_id, status, COUNT(*) AS cnt
        FROM reports
        WHERE session_id = ?
        GROUP BY comment_id, status
        """,
        (session_id,),
    ).fetchall()
    result: dict[int, dict[str, int]] = {}
    for r in rows:
        cid = int(r["comment_id"])
        bucket = result.setdefault(cid, {"pending": 0, "total": 0})
        cnt = int(r["cnt"])
        bucket["total"] += cnt
        if r["status"] == "pending":
            bucket["pending"] += cnt
    return result


def _resolve_root_comment_id(parent_map: dict[int, int | None], cid: int) -> int:
    cur = cid
    visited = {cur}
    hops = 0
    while hops < 64:
        pid = parent_map.get(cur)
        if pid is None or pid not in parent_map or pid in visited:
            return cur
        cur = pid
        visited.add(cur)
        hops += 1
    return cur


def _compute_thread_overview(
    conn: sqlite3.Connection,
    sid: int,
    vote_map: dict[int, tuple[int, int]],
    post_id: int | None = None,
    blind_user: bool = False,
) -> dict[str, Any]:
    if post_id is not None and int(post_id) > 0:
        all_rows = conn.execute(
            """
            SELECT id, parent_id, agent_id, display_nick, is_op, is_host, is_user, status, body, created_at
            FROM comments
            WHERE session_id = ? AND post_id = ?
            ORDER BY id ASC
            """,
            (sid, int(post_id)),
        ).fetchall()
    else:
        all_rows = conn.execute(
            """
            SELECT id, parent_id, agent_id, display_nick, is_op, is_host, is_user, status, body, created_at
            FROM comments
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (sid,),
        ).fetchall()

    parent_map: dict[int, int | None] = {}
    row_by_id: dict[int, sqlite3.Row] = {}
    for r in all_rows:
        cid = int(r["id"])
        parent_map[cid] = int(r["parent_id"]) if r["parent_id"] is not None else None
        row_by_id[cid] = r

    root_of: dict[int, int] = {
        cid: _resolve_root_comment_id(parent_map, cid)
        for cid in parent_map
    }

    reply_counts: dict[int, int] = {}
    last_activity: dict[int, str] = {}
    for r in all_rows:
        cid = int(r["id"])
        rid = root_of[cid]
        if rid not in reply_counts:
            reply_counts[rid] = 0
        if rid not in last_activity or str(r["created_at"]) > last_activity[rid]:
            last_activity[rid] = str(r["created_at"])
        if cid != rid and r["status"] == "visible":
            reply_counts[rid] += 1

    root_rows = [
        r for r in reversed(all_rows)
        if r["parent_id"] is None and r["status"] == "visible"
    ]
    top_level_count = len(root_rows)

    root_threads: list[dict[str, Any]] = []
    for r in root_rows[:12]:
        rid = int(r["id"])
        rc = reply_counts.get(rid, 0)
        up, down = vote_map.get(rid, (0, 0))
        snippet = str(r["body"]).replace("\r", " ").replace("\n", " ").strip()[:120]
        _, disp_nick = (
            _blind_user_identity(str(r["agent_id"]), str(r["display_nick"]), bool(r["is_user"]))
            if blind_user
            else (str(r["agent_id"]), str(r["display_nick"]))
        )
        item: dict[str, Any] = {
            "id": rid,
            "display_nick": disp_nick,
            "is_op": bool(r["is_op"]),
            "is_host": bool(r["is_host"]),
            "body": snippet,
            "up": up,
            "down": down,
            "reply_count": rc,
            "last_activity_at": last_activity.get(rid, str(r["created_at"])),
            "overcrowded": rc >= OVERCROWDED_ROOT_THRESHOLD,
        }
        if not blind_user:
            item["is_user"] = bool(r["is_user"])
        root_threads.append(item)

    overcrowded_roots = sorted(
        rid
        for rid, r in row_by_id.items()
        if r["parent_id"] is None and reply_counts.get(rid, 0) >= OVERCROWDED_ROOT_THRESHOLD
    )

    unanswered_user_comments: list[dict[str, Any]] = []
    for r in reversed(all_rows):
        if len(unanswered_user_comments) >= 5:
            break
        if r["status"] != "visible" or not r["is_user"]:
            continue
        cid = int(r["id"])
        rid = root_of[cid]
        has_reply = any(
            int(other["id"]) > cid
            and other["status"] == "visible"
            and not other["is_user"]
            and not other["is_host"]
            and (
                (int(other["parent_id"]) if other["parent_id"] is not None else None) == cid
                or root_of[int(other["id"])] == rid
            )
            for other in all_rows
        )
        if not has_reply:
            snippet = str(r["body"]).replace("\r", " ").replace("\n", " ").strip()[:120]
            unanswered_user_comments.append({
                "id": cid,
                "root_id": rid,
                "parent_id": int(r["parent_id"]) if r["parent_id"] is not None else None,
                "display_nick": r["display_nick"],
                "body": snippet,
                "created_at": r["created_at"],
            })

    fresh_targets: list[dict[str, Any]] = []
    seen_fresh: set[int] = set()
    for uc in unanswered_user_comments:
        cid = int(uc["id"])
        if cid in seen_fresh:
            continue
        seen_fresh.add(cid)
        uc_row = row_by_id.get(cid)
        rc = reply_counts.get(uc["root_id"], 0)
        if blind_user:
            _, disp_nick = _blind_user_identity(
                str(uc_row["agent_id"]) if uc_row else "",
                str(uc["display_nick"]),
                True,
            )
            fresh_targets.append({
                "id": cid,
                "root_id": uc["root_id"],
                "display_nick": disp_nick,
                "body": uc["body"],
                "reply_count": rc,
                "reason": f"대댓글 {rc}개",
            })
        else:
            fresh_targets.append({
                "id": cid,
                "root_id": uc["root_id"],
                "display_nick": uc["display_nick"],
                "is_user": True,
                "body": uc["body"],
                "reply_count": rc,
                "reason": "미응답 유저 댓글",
            })
        if len(fresh_targets) >= 5:
            break

    if len(fresh_targets) < 5:
        for r in root_rows:
            if r["is_host"]:
                continue
            rid = int(r["id"])
            if rid in seen_fresh:
                continue
            rc = reply_counts.get(rid, 0)
            if rc <= 2:
                seen_fresh.add(rid)
                snippet = str(r["body"]).replace("\r", " ").replace("\n", " ").strip()[:120]
                _, disp_nick = (
                    _blind_user_identity(str(r["agent_id"]), str(r["display_nick"]), bool(r["is_user"]))
                    if blind_user
                    else (str(r["agent_id"]), str(r["display_nick"]))
                )
                ft: dict[str, Any] = {
                    "id": rid,
                    "root_id": rid,
                    "display_nick": disp_nick,
                    "body": snippet,
                    "reply_count": rc,
                    "reason": f"대댓글 {rc}개",
                }
                if not blind_user:
                    ft["is_user"] = bool(r["is_user"])
                fresh_targets.append(ft)
                if len(fresh_targets) >= 5:
                    break

    return {
        "root_of": root_of,
        "top_level_count": top_level_count,
        "root_threads": root_threads,
        "fresh_targets": fresh_targets,
        "overcrowded_roots": overcrowded_roots,
        "unanswered_user_comments": unanswered_user_comments,
    }


def _strip_ko_suffix(token: str) -> str:
    s = token
    for suf in _KO_SUFFIXES:
        if len(s) - len(suf) >= 2 and s.endswith(suf):
            return s[: -len(suf)]
    return s


def _extract_topic_tokens(text: str) -> set[str]:
    out: set[str] = set()
    for raw in _TOKEN_RE.findall(str(text).lower()):
        if raw.isdigit() or raw in _STOP_TOKENS:
            continue
        stem = _strip_ko_suffix(raw)
        if stem in _STOP_TOKENS or stem.isdigit() or len(stem) < 2:
            continue
        out.add(stem)
    return out


def _compute_saturated_motifs(
    token_sets: list[set[str]],
    topic_text: str = "",
    title_text: str = "",
) -> list[dict[str, Any]]:
    total_vis = len(token_sets)
    if total_vis < 6:
        return []
    whitelist = _extract_topic_tokens(f"{topic_text} {title_text}")
    doc_freq: Counter[str] = Counter()
    for ts in token_sets:
        for tok in ts:
            if tok not in whitelist:
                doc_freq[tok] += 1
    out: list[tuple[str, int]] = []
    for tok, cnt in doc_freq.most_common(24):
        if cnt >= 5 or (cnt >= 4 and (cnt / total_vis) >= 0.15):
            out.append((tok, int(cnt)))
        if len(out) >= 6:
            break
    return [{"motif": m, "count": c} for m, c in out]


def _detect_self_repetition(recent_self_comments: list[str]) -> str:
    """Detect repeated opener, ending marker/suffix, or rigid line/sentence structure."""
    if len(recent_self_comments) < 2:
        return ""
    alerts: list[str] = []

    def _tokens(txt: str) -> list[str]:
        return re.findall(r"[가-힣A-Za-z0-9]+", txt.lower())

    def _sig_end(txt: str) -> str:
        s = txt.strip()
        for mk in _ENDING_MARKERS:
            if s.endswith(mk):
                return mk
        s_clean = re.sub(r"[!?~\.\s]+$", "", s)
        for mk in _ENDING_MARKERS:
            if s_clean.endswith(mk):
                return mk
        hangul = re.findall(r"[가-힣]+", s_clean)
        if hangul:
            last_w = hangul[-1]
            return last_w[-2:] if len(last_w) >= 2 else last_w
        return ""

    tok_lists = [_tokens(c) for c in recent_self_comments]
    last2_toks = tok_lists[-2:]
    if last2_toks[0] and last2_toks[1]:
        if len(last2_toks[0]) >= 2 and len(last2_toks[1]) >= 2 and last2_toks[0][:2] == last2_toks[1][:2]:
            alerts.append(f"직전 댓글과 첫 도입부('{' '.join(last2_toks[1][:2])}') 동일")
        elif last2_toks[0][0] == last2_toks[1][0] and len(last2_toks[1][0]) >= 2:
            alerts.append(f"직전 댓글과 첫 단어('{last2_toks[1][0]}') 반복")

    ends = [_sig_end(c) for c in recent_self_comments]
    if len(ends) >= 2 and ends[-1] and ends[-1] == ends[-2]:
        alerts.append(f"종결 패턴('{ends[-1]}') 연속 중복")
    else:
        for mk in ("^^", "ㅉㅉ", ";;", ".."):
            if mk in recent_self_comments[-1] and mk in recent_self_comments[-2]:
                alerts.append(f"기호('{mk}') 연속 재사용")
                break

    def _shape(txt: str) -> tuple[int, int]:
        lines = [ln for ln in txt.splitlines() if ln.strip()]
        sents = [seg for seg in re.split(r"[.!?\n]+", txt.strip()) if seg.strip()]
        return (len(lines), len(sents))

    if len(recent_self_comments) >= 3:
        shapes = [_shape(c) for c in recent_self_comments[-3:]]
        if shapes[0] == shapes[1] == shapes[2]:
            alerts.append(f"3연속 동일 문장 틀({shapes[2][0]}줄/{shapes[2][1]}문장)")

    if not alerts:
        return ""
    return "본인 반복 경고: " + " · ".join(alerts) + ". 다음 댓글은 오프닝·길이·종결어미·문장 수를 완전히 틀어라."


def _compute_thread_vitality(
    conn: sqlite3.Connection,
    sid: int,
    settings: dict[str, Any],
    active_fighters: int,
    bored_retired_count: int,
    banned_count: int,
    *,
    post_id: int | None = None,
    topic_text: str = "",
    title_text: str = "",
    blind_user: bool = False,
) -> dict[str, Any]:
    if post_id is not None and int(post_id) > 0:
        rows = conn.execute(
            """
            SELECT id, is_user, is_host, status, body, created_at
            FROM comments
            WHERE session_id = ? AND post_id = ? AND status = 'visible' AND is_host = 0
            ORDER BY id ASC
            """,
            (sid, int(post_id)),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, is_user, is_host, status, body, created_at
            FROM comments
            WHERE session_id = ? AND status = 'visible' AND is_host = 0
            ORDER BY id ASC
            """,
            (sid,),
        ).fetchall()

    token_sets = [_extract_topic_tokens(r["body"]) for r in rows]
    total_vis = len(rows)
    saturated_motifs = _compute_saturated_motifs(token_sets, topic_text=topic_text, title_text=title_text)
    sat_set = {m["motif"] for m in saturated_motifs}

    if total_vis < 10:
        novelty_score = 1.0
        motif_saturation = 0.0
    else:
        recent_slice = token_sets[-12:]
        older_slice = token_sets[:-12]
        recent_union: set[str] = set().union(*recent_slice) if recent_slice else set()
        older_union: set[str] = set().union(*older_slice) if older_slice else set()
        if recent_union:
            new_ratio = len(recent_union - older_union) / len(recent_union) if older_union else 1.0
        else:
            new_ratio = 0.0

        overlaps: list[float] = []
        for idx in range(1, len(recent_slice)):
            a, b = recent_slice[idx - 1], recent_slice[idx]
            union_sz = len(a | b)
            if union_sz > 0:
                overlaps.append(len(a & b) / union_sz)
        adj_overlap = sum(overlaps) / len(overlaps) if overlaps else 0.0
        if sat_set:
            sat_hits = sum(1 for ts in recent_slice if ts & sat_set)
            motif_saturation = round(sat_hits / len(recent_slice), 2)
        else:
            motif_saturation = 0.0
        novelty_raw = 0.72 * new_ratio + 0.28 * (1.0 - min(1.0, adj_overlap * 2.0)) - (motif_saturation * 0.25)
        novelty_score = round(max(0.0, min(1.0, novelty_raw)), 2)

    repetition_score = round(max(0.0, min(1.0, max(1.0 - novelty_score, motif_saturation * 0.85))), 2)

    user_spark = False
    fresh_angle_spark = False
    if total_vis > 0:
        last4 = rows[-4:]
        user_spark = any(bool(r["is_user"]) and len(_extract_topic_tokens(r["body"])) >= 2 for r in last4)
        if total_vis >= 10:
            last4_union: set[str] = set().union(*token_sets[-4:])
            prev_union: set[str] = set().union(*token_sets[:-4])
            new_non_sat = (last4_union - prev_union) - sat_set
            if last4_union and prev_union:
                fresh_ratio = len(new_non_sat) / len(last4_union)
                fresh_angle_spark = fresh_ratio >= 0.50 and len(new_non_sat) >= 4

    reignition_spark = bool(user_spark or fresh_angle_spark)
    idle_decay = 0.0
    if total_vis > 0 and rows[-1]["created_at"]:
        try:
            last_dt = datetime.strptime(str(rows[-1]["created_at"]), "%Y-%m-%d %H:%M:%S")
            idle_sec = max(0.0, (datetime.now() - last_dt).total_seconds())
            if idle_sec > 90.0:
                idle_decay = min(25.0, (idle_sec - 90.0) / 12.0)
        except Exception:
            idle_decay = 0.0

    length_decay = min(28.0, max(0.0, (total_vis - 25) * 0.7))

    reignition_bonus = 0.0
    if user_spark:
        reignition_bonus += 18.0
    if fresh_angle_spark:
        reignition_bonus += 12.0
    reignition_bonus = min(22.0, reignition_bonus)

    raw_heat = (
        85.0
        + (novelty_score - 0.45) * 45.0
        - motif_saturation * 26.0
        - length_decay
        - bored_retired_count * 7.0
        - banned_count * 4.0
        - idle_decay
        + reignition_bonus
    )
    heat_score = int(max(0, min(100, round(raw_heat))))
    if active_fighters == 0 and not user_spark:
        heat_score = 0

    if reignition_spark and heat_score >= 45 and bored_retired_count >= 2:
        phase = "reignited"
    elif heat_score >= 70:
        phase = "blazing"
    elif heat_score >= 45:
        phase = "active"
    elif heat_score >= 25:
        phase = "cooling"
    else:
        phase = "dying"

    cap_base = MAX_POOL_SIZE if settings["limit_concurrent_only"] else int(settings["target_pool_size"])
    if heat_score >= 65:
        effective_pool_cap = cap_base
    elif heat_score >= 45:
        effective_pool_cap = max(2, round(cap_base * 0.65))
    elif heat_score >= 25:
        effective_pool_cap = max(2 if reignition_spark else 1, round(cap_base * 0.35))
    else:
        effective_pool_cap = 2 if reignition_spark else 0

    should_recruit = (
        (not settings["paused"])
        and bool(settings["auto_recruit"])
        and (active_fighters < effective_pool_cap)
    )

    if phase == "reignited":
        cooling_note = (
            "새 각도 떡밥으로 재점화됨. 자연스럽게 1~2명 정도만 다시 붙을 수 있음."
            if blind_user
            else "새 각도·유저 떡밥으로 재점화됨. 자연스럽게 1~2명 정도만 다시 붙을 수 있음."
        )
    elif phase in ("cooling", "dying"):
        cooling_note = (
            f"반복도 {int(repetition_score * 100)}%로 이 글의 떡밥이 식는 중. "
            "목표 인원을 억지로 채우지 말고 자연스럽게 줄거나 새 주제로 전환하라."
        )
    else:
        cooling_note = "떡밥 화력 유지 중."

    out: dict[str, Any] = {
        "heat_score": heat_score,
        "novelty_score": novelty_score,
        "repetition_score": repetition_score,
        "motif_saturation": motif_saturation,
        "saturated_motifs": saturated_motifs,
        "comment_count": total_vis,
        "phase": phase,
        "reignition_spark": reignition_spark,
        "fresh_angle_spark": fresh_angle_spark,
        "effective_pool_cap": effective_pool_cap,
        "should_recruit": should_recruit,
        "cooling_note": cooling_note,
    }
    if not blind_user:
        out["user_spark"] = user_spark
    return out


def _compute_board_vitality(
    post_rows: list[sqlite3.Row],
    post_vitalities: list[tuple[int, dict[str, Any]]],
    settings: dict[str, Any],
    active_fighters: int,
) -> dict[str, Any]:
    active_pairs = [
        (pid, vit)
        for prow, (pid, vit) in zip(post_rows, post_vitalities)
        if prow["status"] == "active"
    ]
    total_post_count = len(post_rows)
    active_post_count = len(active_pairs)
    if not active_pairs:
        return {
            "heat_score": 0,
            "phase": "dying",
            "active_post_count": 0,
            "total_post_count": total_post_count,
            "hot_post_ids": [],
            "should_recruit": False,
            "cooling_note": "활성 게시글이 없음.",
        }

    if total_post_count == 1 and not settings.get("allow_multi_post"):
        sole_pid, sole_vit = active_pairs[0]
        return {
            "heat_score": int(sole_vit["heat_score"]),
            "phase": str(sole_vit["phase"]),
            "active_post_count": 1,
            "total_post_count": 1,
            "hot_post_ids": [sole_pid] if sole_vit["heat_score"] >= 45 else [],
            "should_recruit": bool(sole_vit["should_recruit"]),
            "cooling_note": str(sole_vit["cooling_note"]),
        }

    heats = sorted((int(vit["heat_score"]) for _, vit in active_pairs), reverse=True)
    max_heat = heats[0]
    top3_avg = sum(heats[:3]) / len(heats[:3])
    multi_bonus = min(10.0, max(0, active_post_count - 1) * 4.0)
    board_heat = int(max(0, min(100, round(0.65 * max_heat + 0.35 * top3_avg + multi_bonus))))
    if active_fighters == 0 and board_heat < 45:
        board_heat = 0

    if board_heat >= 70:
        phase = "blazing"
    elif board_heat >= 45:
        phase = "active"
    elif board_heat >= 25:
        phase = "cooling"
    else:
        phase = "dying"

    hot_post_ids = [
        pid for pid, vit in sorted(active_pairs, key=lambda kv: int(kv[1]["heat_score"]), reverse=True)
        if int(vit["heat_score"]) >= 45
    ][:5]

    cap_base = MAX_POOL_SIZE if settings["limit_concurrent_only"] else int(settings["target_pool_size"])
    should_recruit = (
        (not settings["paused"])
        and bool(settings["auto_recruit"])
        and (active_fighters < cap_base)
        and (board_heat >= 40)
    )
    if phase in ("cooling", "dying"):
        cooling_note = "게시판 전체 떡밥이 식는 중. 억지 충원 대신 자연 종료 또는 새 화제 투입을 검토하라."
    elif active_post_count > 1:
        cooling_note = f"활성 글 {active_post_count}개가 돌아가는 중."
    else:
        cooling_note = "게시판 화력 유지 중."

    return {
        "heat_score": board_heat,
        "phase": phase,
        "active_post_count": active_post_count,
        "total_post_count": total_post_count,
        "hot_post_ids": hot_post_ids,
        "should_recruit": should_recruit,
        "cooling_note": cooling_note,
    }


def _collect_board_posts(
    conn: sqlite3.Connection,
    sid: int,
    session: sqlite3.Row,
    settings: dict[str, Any],
    active_fighters: int,
    bored_retired: int,
    banned_cnt: int,
    *,
    blind_user: bool = False,
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]], dict[str, Any]]:
    _ensure_primary_post(conn, sid)
    post_rows = conn.execute(
        "SELECT * FROM posts WHERE session_id = ? ORDER BY post_no ASC, id ASC",
        (sid,),
    ).fetchall()
    threshold = int(session["gaechu_threshold"])
    stats_rows = conn.execute(
        """
        SELECT post_id, COUNT(*) AS cnt, MAX(created_at) AS last_at
        FROM comments
        WHERE session_id = ? AND status = 'visible'
        GROUP BY post_id
        """,
        (sid,),
    ).fetchall()
    stats_map = {int(r["post_id"]): (int(r["cnt"]), r["last_at"]) for r in stats_rows if r["post_id"] is not None}

    active_fighter_ids = {
        str(r["agent_id"])
        for r in conn.execute(
            "SELECT agent_id FROM agents WHERE session_id = ? AND status = 'active' AND role IN ('op', 'commenter')",
            (sid,),
        ).fetchall()
    }
    post_commenters: dict[int, set[str]] = {}
    for r in conn.execute(
        """
        SELECT DISTINCT post_id, agent_id
        FROM comments
        WHERE session_id = ? AND status = 'visible' AND post_id IS NOT NULL
        """,
        (sid,),
    ).fetchall():
        aid = str(r["agent_id"])
        if aid in active_fighter_ids:
            post_commenters.setdefault(int(r["post_id"]), set()).add(aid)

    posts_out: list[dict[str, Any]] = []
    vit_by_id: dict[int, dict[str, Any]] = {}
    vit_pairs: list[tuple[int, dict[str, Any]]] = []
    for prow in post_rows:
        pid = int(prow["id"])
        up, down = _vote_counts(conn, sid, "post", pid)
        c_cnt, last_at = stats_map.get(pid, (0, None))
        participants = set(post_commenters.get(pid, set()))
        raw_aid = str(prow["author_agent_id"] or "")
        if raw_aid in active_fighter_ids:
            participants.add(raw_aid)
        post_active_fighters = len(participants)
        # Newly opened post with < 2 comments should not read 0° dead while the board still has active fighters.
        effective_active = max(post_active_fighters, 1) if (c_cnt < 2 and active_fighters > 0) else post_active_fighters
        pvit = _compute_thread_vitality(
            conn,
            sid,
            settings,
            effective_active,
            bored_retired,
            banned_cnt,
            post_id=pid,
            topic_text=str(prow["topic"] or ""),
            title_text=str(prow["title"] or ""),
            blind_user=blind_user,
        )
        pvit["post_active_fighters"] = post_active_fighters
        pvit["board_active_fighters"] = active_fighters
        vit_by_id[pid] = pvit
        vit_pairs.append((pid, pvit))
        raw_nick = str(prow["author_display_nick"] or session["op_display_nick"] or "ㅇㅇ(준비중)")
        _, disp_nick = (
            _blind_user_identity(raw_aid, raw_nick, bool(prow["is_user"]))
            if blind_user
            else (raw_aid, raw_nick)
        )
        item: dict[str, Any] = {
            "post_id": pid,
            "post_no": int(prow["post_no"]),
            "topic": str(prow["topic"] or ""),
            "title": str(prow["title"] or prow["topic"] or ""),
            "body_preview": str(prow["body"] or "").replace("\r", " ").replace("\n", " ").strip()[:100],
            "author_display_nick": disp_nick,
            "comment_count": c_cnt,
            "active_fighters": post_active_fighters,
            "up": up,
            "down": down,
            "is_gaechu": up >= threshold,
            "status": str(prow["status"]),
            "created_at": str(prow["created_at"]),
            "last_comment_at": last_at,
            "heat_score": int(pvit["heat_score"]),
            "phase": str(pvit["phase"]),
            "post_vitality": pvit,
        }
        if not blind_user:
            item["is_user"] = bool(prow["is_user"])
        posts_out.append(item)

    board_vit = _compute_board_vitality(post_rows, vit_pairs, settings, active_fighters)
    board_vit["board_active_fighters"] = active_fighters
    return posts_out, vit_by_id, board_vit


def list_posts(
    conn: sqlite3.Connection,
    session_id: int | None,
    *,
    blind_user: bool = False,
) -> dict[str, Any]:
    sid = resolve_session_id(conn, session_id)
    session = _get_session_row(conn, sid)
    settings = _extract_settings(session)
    dep_rows = conn.execute(
        "SELECT status, bored, COUNT(*) AS cnt FROM agents WHERE session_id = ? AND role IN ('op', 'commenter') GROUP BY status, bored",
        (sid,),
    ).fetchall()
    active_cnt = sum(int(r["cnt"]) for r in dep_rows if r["status"] == "active")
    bored_cnt = sum(int(r["cnt"]) for r in dep_rows if r["status"] == "retired" and bool(r["bored"]))
    banned_cnt = sum(int(r["cnt"]) for r in dep_rows if r["status"] == "banned")
    posts_out, _, board_vit = _collect_board_posts(
        conn, sid, session, settings, active_cnt, bored_cnt, banned_cnt, blind_user=blind_user
    )
    return {
        "session_id": sid,
        "allow_multi_post": bool(settings["allow_multi_post"]),
        "board_vitality": board_vit,
        "posts": posts_out,
    }


def _spice_rule_text(spice_level: str) -> str:
    if spice_level == "hardcore":
        return (
            "매운맛(하드코어): 논리 토론회 금지. 단, 반드시 본인 어체(caller.voice_reminder)를 끝까지 유지하고 "
            "딸피·쿨찐투(피식/허 참/^^/귀하신 분/머리가 숙여집니다)는 절대 쓰지 마라. "
            "본인 캐릭터 결 그대로 직구·비꼼·조리돌림·팀킬 전부 허용. 현실 폭력/자해 협박·실제 신상털이·보호집단 혐오만 절대 금지."
        )
    if spice_level == "normal":
        return "매운맛(보통): 직설적이고 거친 디씨 구어체로 치고박되 과도한 쌍욕 도배는 절제."
    return "매운맛(순한맛): 쌍욕과 과한 인신공격 없이 재치·빈정거림·반박 위주로 참여."


def _parse_iso_dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.strptime(str(ts), "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _compute_wakeup_queue(
    conn: sqlite3.Connection,
    sid: int,
    settings: dict[str, Any],
    exclude_agent_id: str | None = None,
) -> dict[str, Any]:
    """Build an LRU wakeup rotation queue respecting max_concurrent_active and in-flight state."""
    rows = conn.execute(
        """
        SELECT a.agent_id, a.display_nick, a.role, a.joined_at, a.last_woken_at,
               (SELECT MAX(c.created_at) FROM comments c
                WHERE c.session_id = a.session_id AND c.agent_id = a.agent_id AND c.status = 'visible') AS last_comment_at,
               (SELECT MAX(p.created_at) FROM posts p
                WHERE p.session_id = a.session_id AND p.author_agent_id = a.agent_id) AS last_post_at
        FROM agents a
        WHERE a.session_id = ? AND a.status = 'active' AND a.role IN ('op', 'commenter')
        """,
        (sid,),
    ).fetchall()

    now_dt = datetime.now()
    in_flight_window = max(int(settings.get("comment_delay_sec", 6)) * 2, 12)
    items: list[dict[str, Any]] = []
    for r in rows:
        aid = str(r["agent_id"])
        joined_at = str(r["joined_at"] or "")
        last_woken_at = str(r["last_woken_at"] or "")
        last_comment_at = str(r["last_comment_at"] or "")
        last_post_at = str(r["last_post_at"] or "")
        action_ts = [ts for ts in (last_comment_at, last_post_at) if ts]
        last_action_at = max(action_ts) if action_ts else ""
        activity_ts = [ts for ts in (last_action_at, last_woken_at, joined_at) if ts]
        last_activity_at = max(activity_ts) if activity_ts else ""

        act_dt = _parse_iso_dt(last_activity_at)
        idle_sec = max(0, int(round((now_dt - act_dt).total_seconds()))) if act_dt else 0

        woken_dt = _parse_iso_dt(last_woken_at)
        in_flight = False
        if woken_dt is not None:
            woken_elapsed = (now_dt - woken_dt).total_seconds()
            if (not last_action_at or last_woken_at >= last_action_at) and 0 <= woken_elapsed < in_flight_window:
                in_flight = True

        items.append({
            "agent_id": aid,
            "display_nick": str(r["display_nick"]),
            "last_activity_at": last_activity_at,
            "idle_sec": idle_sec,
            "in_flight": in_flight,
        })

    in_flight_count = sum(1 for it in items if it["in_flight"])
    max_conc = max(1, int(settings.get("max_concurrent_active", 6)))
    available_slots = 0 if settings.get("paused") else max(0, max_conc - in_flight_count)

    ready = [it for it in items if it["agent_id"] != exclude_agent_id and not it["in_flight"]]
    ready.sort(key=lambda it: (it["last_activity_at"] or "", it["agent_id"]))
    recommended_wakeups = [it["agent_id"] for it in ready[:min(2, available_slots)]] if available_slots > 0 else []

    if settings.get("paused"):
        wakeup_rule = "현재 일시정지(paused) 상태: 추가 핑을 보내지 말고 대기해라."
    elif available_slots == 0:
        wakeup_rule = f"동시 활성 상한({max_conc}명) 도달 중(처리 중 {in_flight_count}명): 중복 각성 금지, 조용히 대기해라."
    elif recommended_wakeups:
        wakeup_rule = (
            f"동시 활성 여유 {available_slots}슬롯(상한 {max_conc}명): 직전 상대만 반복 핑하지 말고 "
            f"장기 대기 우선 로테이션 큐(recommended_wakeups={', '.join(recommended_wakeups)}) 대상을 바로 핑해 큐에 넣어라(@all 금지)."
        )
    else:
        wakeup_rule = "현재 추가 각성 가능한 대기 유동이 없다."

    return {
        "wakeup_queue": [
            {"agent_id": it["agent_id"], "display_nick": it["display_nick"], "idle_sec": it["idle_sec"]}
            for it in ready
        ],
        "recommended_wakeups": recommended_wakeups,
        "in_flight_count": in_flight_count,
        "available_wakeup_slots": available_slots,
        "wakeup_rule": wakeup_rule,
    }


def get_agent_feed(
    conn: sqlite3.Connection,
    session_id: int | None,
    agent_id: str,
    last_n: int = 15,
    since_id: int = 0,
    post_id: int | None = None,
) -> dict[str, Any]:
    """Blind feed for fighters: NO secret prompts, NO archetypes, NO stance labels, NO user identity leaks."""
    sid = resolve_session_id(conn, session_id)
    session = _get_session_row(conn, sid)
    caller = _get_agent_row(conn, sid, agent_id)
    if caller["role"] in ("op", "commenter") and caller["status"] == "active":
        conn.execute(
            "UPDATE agents SET last_woken_at = ? WHERE session_id = ? AND agent_id = ?",
            (utc_now_iso(), sid, agent_id),
        )
        conn.commit()
    settings = _extract_settings(session)
    post_row = _resolve_post_row(conn, sid, post_id)
    resolved_post_id = int(post_row["id"])
    post_up, post_down = _vote_counts(conn, sid, "post", resolved_post_id)
    vote_map = _build_comment_vote_map(conn, sid)
    overview = _compute_thread_overview(conn, sid, vote_map, post_id=resolved_post_id, blind_user=True)

    caller_comment_count = int(
        conn.execute(
            "SELECT COUNT(*) AS cnt FROM comments WHERE session_id = ? AND post_id = ? AND agent_id = ? AND status = 'visible'",
            (sid, resolved_post_id, agent_id),
        ).fetchone()["cnt"]
    )
    self_rows = conn.execute(
        """
        SELECT id, parent_id, body
        FROM comments
        WHERE session_id = ? AND post_id = ? AND agent_id = ? AND status = 'visible'
        ORDER BY id DESC
        LIMIT 3
        """,
        (sid, resolved_post_id, agent_id),
    ).fetchall()
    recent_self_comments = [str(r["body"]) for r in reversed(self_rows)]
    self_repetition_alert = _detect_self_repetition(recent_self_comments)
    root_pingpong_alert = ""
    if len(self_rows) >= 2:
        r0 = overview["root_of"].get(int(self_rows[0]["id"]), int(self_rows[0]["id"]))
        r1 = overview["root_of"].get(int(self_rows[1]["id"]), int(self_rows[1]["id"]))
        if r0 == r1 and self_rows[0]["parent_id"] is not None:
            root_pingpong_alert = "같은 타래에 2연속 댓글을 달았다. 이번 턴은 새 독립 원댓글(--reply-to 생략)이나 다른 타래로 옮겨라."

    is_post_author = bool(
        (post_row["author_agent_id"] and post_row["author_agent_id"] == agent_id)
        or (int(post_row["post_no"]) == 1 and caller["role"] == "op")
    )
    p_limit, p_decay_min, retire_style = _ensure_agent_patience(conn, sid, caller)
    effective_limit = max(1, (p_limit if p_limit > 0 else 5) + (2 if is_post_author else 0))
    elapsed_min = 0.0
    if caller["joined_at"]:
        try:
            joined_dt = datetime.strptime(str(caller["joined_at"]), "%Y-%m-%d %H:%M:%S")
            elapsed_min = max(0.0, round((datetime.now() - joined_dt).total_seconds() / 60.0, 2))
        except Exception:
            elapsed_min = 0.0
    time_pressure = (elapsed_min / max(1, p_decay_min if p_decay_min > 0 else 12)) * 2.5
    effective_load = caller_comment_count + time_pressure
    patience_remaining = max(0.0, round(effective_limit - effective_load, 2))
    patience_ratio = patience_remaining / max(1.0, float(effective_limit))
    if effective_load >= effective_limit or caller_comment_count >= effective_limit:
        patience_state = "exhausted"
    elif patience_ratio <= 0.25:
        patience_state = "thin"
    elif patience_ratio <= 0.55:
        patience_state = "fraying"
    else:
        patience_state = "fresh"

    voice_reminder = _get_voice_reminder_safe(str(caller["style_code"] or ""))

    tenure_hint = ""
    if patience_state in ("thin", "exhausted") or caller_comment_count >= effective_limit:
        style_note = f" (성향: {retire_style})" if retire_style else ""
        if settings["allow_multi_post"]:
            tenure_hint = (
                f"이 글에 {caller_comment_count}개 작성·경과 {round(elapsed_min, 1)}분으로 인내심 바닥({patience_state}){style_note}. "
                "같은 소리 재탕하지 말고 완전히 새 각도를 꺼내거나, 다른 글로 넘어가거나, 갤 주제·옆 글 흐름에서 꽂힌 파생 글이 떠오르면 create-post로 새 글을 파고, 지쳤으면 조용히 retire해라."
            )
        else:
            tenure_hint = (
                f"이 글에 {caller_comment_count}개 작성·경과 {round(elapsed_min, 1)}분으로 인내심 바닥({patience_state}){style_note}. "
                "같은 소리 재탕하지 말고 완전히 새 각도를 꺼내든가, 할 말 없으면 작별 인사 없이 조용히 retire해라."
            )

    if since_id > 0:
        rows = conn.execute(
            """
            SELECT * FROM comments
            WHERE session_id = ? AND post_id = ? AND id > ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (sid, resolved_post_id, int(since_id), max(1, int(last_n))),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM comments
            WHERE session_id = ? AND post_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (sid, resolved_post_id, max(1, int(last_n))),
        ).fetchall()

    comments = []
    for r in reversed(rows):
        cid = int(r["id"])
        up, down = vote_map.get(cid, (0, 0))
        is_deleted = r["status"] == "deleted"
        blinded_aid, blinded_nick = _blind_user_identity(
            str(r["agent_id"]), str(r["display_nick"]), bool(r["is_user"])
        )
        comments.append({
            "id": cid,
            "post_id": resolved_post_id,
            "parent_id": int(r["parent_id"]) if r["parent_id"] is not None else None,
            "root_id": overview["root_of"].get(cid, cid),
            "agent_id": blinded_aid,
            "display_nick": blinded_nick,
            "is_op": bool(r["is_op"]),
            "is_host": bool(r["is_host"]),
            "status": r["status"],
            "body": f"[완장에 의해 삭제된 댓글입니다. 사유: {r['delete_reason'] or '규정 위반'}]" if is_deleted else r["body"],
            "up": up,
            "down": down,
            "created_at": r["created_at"],
        })

    active_rows = conn.execute(
        """
        SELECT agent_id, display_nick, role
        FROM agents
        WHERE session_id = ? AND status = 'active' AND role IN ('op', 'commenter', 'host')
        ORDER BY joined_at ASC
        """,
        (sid,),
    ).fetchall()
    active_handles = [
        {"agent_id": r["agent_id"], "display_nick": r["display_nick"], "is_host": r["role"] == "host", "is_op": r["role"] == "op"}
        for r in active_rows
    ]

    comment_stats = conn.execute(
        "SELECT COUNT(*) AS cnt, MAX(created_at) AS last_at FROM comments WHERE session_id = ? AND post_id = ?",
        (sid, resolved_post_id),
    ).fetchone()
    total_comments = int(comment_stats["cnt"])
    top_level_count = int(overview["top_level_count"])
    top_level_ratio = round(top_level_count / total_comments, 2) if total_comments > 0 else 1.0

    wait_sec = _recommended_wait_sec(comment_stats["last_at"], settings["comment_delay_sec"])
    dep_rows = conn.execute(
        "SELECT status, bored, COUNT(*) AS cnt FROM agents WHERE session_id = ? AND role IN ('op', 'commenter') GROUP BY status, bored",
        (sid,),
    ).fetchall()
    active_fighter_cnt = 0
    bored_retired_cnt = 0
    banned_cnt = 0
    for dr in dep_rows:
        if dr["status"] == "active":
            active_fighter_cnt += int(dr["cnt"])
        elif dr["status"] == "retired" and bool(dr["bored"]):
            bored_retired_cnt += int(dr["cnt"])
        elif dr["status"] == "banned":
            banned_cnt += int(dr["cnt"])

    board_posts, vit_by_id, board_vitality = _collect_board_posts(
        conn, sid, session, settings, active_fighter_cnt, bored_retired_cnt, banned_cnt, blind_user=True
    )
    post_vitality = vit_by_id.get(resolved_post_id) or _compute_thread_vitality(
        conn,
        sid,
        settings,
        active_fighter_cnt,
        bored_retired_cnt,
        banned_cnt,
        post_id=resolved_post_id,
        topic_text=str(post_row["topic"] or ""),
        title_text=str(post_row["title"] or ""),
        blind_user=True,
    )
    saturated_motifs = post_vitality.get("saturated_motifs", [])
    if saturated_motifs:
        motif_summary = ", ".join(f"{m['motif']}({m['count']}회)" for m in saturated_motifs)
        motif_rule = f"이미 우려먹은 소재(재탕 자제): {motif_summary}. 새 예시나 다른 관점으로 틀어라."
    else:
        motif_rule = ""

    context_manifest = _build_context_manifest(session, include_abs_paths=True)

    if caller_comment_count == 0:
        thread_spread_hint = (
            "너는 방금 들어온 신규 유동이다. 기존 과밀 타래 대댓글로 바로 붙지 말고, "
            "가급적 --reply-to 없이 본문이나 전체 흐름에 대한 새 독립 원댓글을 먼저 박고 시작해라 "
            "(끌리는 fresh_targets가 있으면 거기에 답글도 OK)."
        )
    elif overview["overcrowded_roots"] or (total_comments >= 10 and top_level_ratio < 0.25):
        parts: list[str] = []
        if overview["overcrowded_roots"]:
            parts.append(f"대댓글이 몰린 과밀 타래 {len(overview['overcrowded_roots'])}개 있음")
        if total_comments >= 10 and top_level_ratio < 0.25:
            parts.append(f"독립 원댓글 비중 낮음({top_level_count}/{total_comments}, {int(top_level_ratio * 100)}%)")
        prefix = " / ".join(parts)
        thread_spread_hint = (
            f"{prefix}. 한 타래에만 매달리지 말고 "
            "① --reply-to 없이 새 독립 원댓글로 본문/새 각도 던지기 "
            "② fresh_targets의 덜 다뤄진 원댓글에 답글 달기 "
            "③ 진행 중 설전 받아치기를 자연스럽게 섞어라."
        )
    else:
        thread_spread_hint = (
            "매번 --reply-to만 쓰지 말고 독립 원댓글(--reply-to 생략)과 "
            "fresh_targets의 덜 다뤄진 원댓글 반응을 자연스럽게 섞어라."
        )

    post_author_raw_aid = str(post_row["author_agent_id"] or "")
    post_author_raw_nick = str(post_row["author_display_nick"] or session["op_display_nick"] or "")
    _, blinded_post_op_nick = _blind_user_identity(post_author_raw_aid, post_author_raw_nick, bool(post_row["is_user"]))

    multi_post_rule = ""
    cross_post_activity: list[dict[str, Any]] = []
    max_active_posts = _ensure_agent_max_active_posts(conn, sid, caller)
    is_post_opener = bool(_ensure_agent_post_opener(conn, sid, caller))
    board_post_status = _compute_board_post_status(conn, sid, agent_id, settings)
    caller_post_id_rows = conn.execute(
        """
        SELECT DISTINCT post_id FROM (
            SELECT post_id FROM comments WHERE session_id = ? AND agent_id = ? AND status = 'visible' AND post_id IS NOT NULL
            UNION
            SELECT id AS post_id FROM posts WHERE session_id = ? AND author_agent_id = ?
        )
        ORDER BY post_id ASC
        """,
        (sid, agent_id, sid, agent_id),
    ).fetchall()
    caller_active_post_ids = [int(r["post_id"]) for r in caller_post_id_rows if r["post_id"] is not None]
    caller_active_post_count = len(caller_active_post_ids)
    if max_active_posts == 1:
        roaming_hint = (
            "너는 주로 한 글에 눌러앉아 노는 편이지만, 다른 글(cross_post_activity)에서 거슬리는 발언이 보이거나 "
            "직접 판을 옮기고 싶은 파생 떡밥이 떠오르면 그 글로 넘어가거나 create-post로 새 글을 파도 된다."
        )
    elif max_active_posts == 2:
        if caller_active_post_count >= 2:
            roaming_hint = (
                f"이미 {caller_active_post_count}개 글에 발을 담갔다(기본 성향 1~2개). "
                "강한 타 글 저격·끌고오기 상황이 아니면 3번째 글로 무작정 퍼지지 말고 기존 글에 집중해라."
            )
        else:
            roaming_hint = "보통 1~2개 글에서 활동하는 성향이다. 끌리는 다른 글이 있으면 오가며 붙어라."
    elif max_active_posts >= 3:
        roaming_hint = (
            f"너는 드문 다중 글 상주 유동(최대 {max_active_posts}개 글 권장)이다. "
            "다른 글(cross_post_activity) 발언을 조회해 쫓아가거나 여기로 끌고 와 판을 키워도 된다."
        )
    else:
        roaming_hint = ""

    post_opener_hint = ""
    if settings["allow_multi_post"] and is_post_opener:
        if board_post_status["can_create_post"]:
            post_opener_hint = (
                "너는 가끔 새 떡밥·어그로·체험담·비교·저격 정리 글을 직접 파서 판을 키우는 글쟁이 성향 유동이다. "
                "지금 새 글 작성 가능(can_create_post=true) 상태다! 댓글로만 맞받아치기보다 갤 주제나 옆 글 흐름에서 꽂힌 파생 떡밥을 "
                "create-post로 독립시켜 새 판을 깔아보는 것도 적극 고려해라."
            )
        else:
            post_opener_hint = (
                "너는 가끔 새 글을 파는 글쟁이 성향 유동이다(현재 새 글 조건/쿨다운 대기 중 — 풀리면 새 떡밥 투하 가능)."
            )

    if settings["allow_multi_post"] or len(board_posts) > 1:
        cross_rows = conn.execute(
            """
            SELECT c.id AS comment_id, c.post_id, c.agent_id, c.display_nick, c.is_user, c.body, c.created_at,
                   p.post_no, p.title, p.topic
            FROM comments c
            JOIN posts p ON p.id = c.post_id
            WHERE c.session_id = ? AND c.post_id != ? AND c.status = 'visible' AND c.is_host = 0
            ORDER BY c.id DESC
            LIMIT 6
            """,
            (sid, resolved_post_id),
        ).fetchall()
        seen_other_posts: set[int] = set()
        for cr in cross_rows:
            pid_other = int(cr["post_id"])
            seen_other_posts.add(pid_other)
            _, b_nick = _blind_user_identity(str(cr["agent_id"]), str(cr["display_nick"]), bool(cr["is_user"]))
            cross_post_activity.append({
                "post_id": pid_other,
                "post_no": int(cr["post_no"]),
                "post_title": str(cr["title"] or cr["topic"] or ""),
                "comment_id": int(cr["comment_id"]),
                "display_nick": b_nick,
                "snippet": str(cr["body"]).replace("\r", " ").replace("\n", " ").strip()[:100],
                "created_at": str(cr["created_at"]),
            })
        if len(cross_post_activity) < 6:
            empty_others = conn.execute(
                """
                SELECT p.id, p.post_no, p.title, p.topic, p.body, p.author_agent_id, p.author_display_nick, p.is_user, p.created_at
                FROM posts p
                WHERE p.session_id = ? AND p.id != ? AND p.status = 'active'
                ORDER BY p.id DESC
                LIMIT 6
                """,
                (sid, resolved_post_id),
            ).fetchall()
            for ep in empty_others:
                epid = int(ep["id"])
                if epid in seen_other_posts:
                    continue
                _, b_nick = _blind_user_identity(str(ep["author_agent_id"] or ""), str(ep["author_display_nick"] or ""), bool(ep["is_user"]))
                cross_post_activity.append({
                    "post_id": epid,
                    "post_no": int(ep["post_no"]),
                    "post_title": str(ep["title"] or ep["topic"] or ""),
                    "comment_id": None,
                    "display_nick": b_nick,
                    "snippet": str(ep["body"] or "").replace("\r", " ").replace("\n", " ").strip()[:100],
                    "created_at": str(ep["created_at"]),
                })
                if len(cross_post_activity) >= 6:
                    break

    if settings["allow_multi_post"]:
        multi_post_rule = (
            "멀티 게시글 허용(ON, 디씨인사이드식 게시판 운영): 이 글 활동 수(post_active_fighters)와 게시판 전체 활동 수(board_active_fighters)는 별개다. "
            "다른 글의 최근 발언(cross_post_activity)이 거슬리거나 저격할 거리가 보이면 feed --post-id <id>로 조회해 거기서 바로 붙거나, "
            "그 발언을 이 글로 끌고 와 죽어라 싸워라. "
            "댓글 싸움만 하지 말고 갤 주제나 옆 글 흐름에서 꽂힌 파생 쟁점·어그로·체험·비교·저격 정리 글이 떠오르고 "
            "board_post_status.can_create_post=true이면 주저 말고 create-post --title '...' --body '...'로 새 글을 파라(남발은 코드 쿨다운이 막는다)."
        )

    post_active_fighters = int(post_vitality.get("post_active_fighters", active_fighter_cnt))

    feed: dict[str, Any] = {
        "session_id": sid,
        "post_id": resolved_post_id,
        "caller": {
            "agent_id": caller["agent_id"],
            "display_nick": caller["display_nick"],
            "status": caller["status"],
            "comment_count": caller_comment_count,
            "active_post_ids": caller_active_post_ids,
            "active_post_count": caller_active_post_count,
            "max_active_posts": max_active_posts,
            "roaming_hint": roaming_hint,
            "voice_reminder": voice_reminder,
            "patience_limit": effective_limit,
            "patience_decay_min": p_decay_min,
            "elapsed_min": elapsed_min,
            "patience_remaining": patience_remaining,
            "patience_state": patience_state,
            "retire_style": retire_style,
            "post_opener": is_post_opener,
            "post_opener_hint": post_opener_hint,
            "recent_self_comments": recent_self_comments,
            "self_repetition_alert": self_repetition_alert,
            "root_pingpong_alert": root_pingpong_alert,
            "tenure_hint": tenure_hint,
        },
        "settings": settings,
        "vitality": post_vitality,
        "post_vitality": post_vitality,
        "board_vitality": board_vitality,
        "post_active_fighters": post_active_fighters,
        "board_active_fighters": active_fighter_cnt,
        "saturated_motifs": saturated_motifs,
        "motif_rule": motif_rule,
        "context": context_manifest,
        "recommended_wait_sec": wait_sec,
        "length_rule": (
            f"대화 흐름과 네 어체에 맞게 길이를 섞어라(1줄 초단문 10~45자 환영, 보통 40~110자, "
            f"최대 {settings['max_comment_chars']}자 초과 시 거부). 남의 직전 댓글 및 본인 직전 댓글과 같은 줄 수·오프닝·종결어미 복붙 금지."
        ),
        "no_number_rule": (
            "실제 디씨엔 댓글 번호가 없다. 댓글 본문에 '36번/#109/50플' 같은 숫자 번호를 절대 쓰지 말고 "
            "'위에 놈', '글쓴이', '220.67'처럼 불러라."
        ),
        "silent_retire_rule": (
            "퇴역할 때 70%는 작별 댓글 없이 조용히 retire만 호출해라. "
            "댓글에 '세 바퀴/도돌이표/레퍼토리/떡밥 식음/노잼이라 튄다' 같은 메타 작별사 금지."
        ),
        "spice_rule": _spice_rule_text(settings["spice_level"]),
        "concurrency_rule": (
            f"동시 활성 세션 상한 {settings['max_concurrent_active']}명"
            f"({'동시 활성만 제약 ON' if settings['limit_concurrent_only'] else '최대 풀 ' + str(settings['target_pool_size']) + '명'}). "
            "스웜 보드 핑은 반드시 1명만 깨우고 @all 금지."
        ),
        "thread_spread_hint": thread_spread_hint,
        "overcrowded_roots": overview["overcrowded_roots"],
        "root_threads": overview["root_threads"],
        "fresh_targets": overview["fresh_targets"],
        "post": {
            "post_id": resolved_post_id,
            "post_no": int(post_row["post_no"]),
            "gallery_name": session["gallery_name"],
            "gallery_type": session["gallery_type"],
            "topic": str(post_row["topic"] or session["topic"]),
            "title": str(post_row["title"] or ""),
            "body": str(post_row["body"] or ""),
            "op_display_nick": blinded_post_op_nick,
            "status": str(post_row["status"]),
            "up": post_up,
            "down": post_down,
            "is_gaechu": post_up >= int(session["gaechu_threshold"]),
            "total_comments": total_comments,
            "active_fighters": post_active_fighters,
            "top_level_count": top_level_count,
            "top_level_ratio": top_level_ratio,
        },
        "active_handles": active_handles,
        "comments": comments,
    }
    wqueue = _compute_wakeup_queue(conn, sid, settings, exclude_agent_id=agent_id)
    feed["wakeup_queue"] = wqueue["wakeup_queue"]
    feed["recommended_wakeups"] = wqueue["recommended_wakeups"]
    feed["available_wakeup_slots"] = wqueue["available_wakeup_slots"]
    feed["wakeup_rule"] = wqueue["wakeup_rule"]
    if settings["allow_multi_post"] or len(board_posts) > 1:
        feed["board_posts"] = board_posts
        feed["cross_post_activity"] = cross_post_activity
        feed["board_post_status"] = board_post_status
        feed["multi_post_rule"] = multi_post_rule
    return feed


def get_host_status(conn: sqlite3.Connection, session_id: int | None) -> dict[str, Any]:
    """Operational overview for round-host and coordinator (no secret prompts)."""
    sid = resolve_session_id(conn, session_id)
    session = _get_session_row(conn, sid)
    primary_post = _ensure_primary_post(conn, sid)
    primary_pid = int(primary_post["id"])
    post_up, post_down = _vote_counts(conn, sid, "post", primary_pid)
    vote_map = _build_comment_vote_map(conn, sid)
    overview = _compute_thread_overview(conn, sid, vote_map, post_id=None, blind_user=False)

    agent_rows = conn.execute(
        """
        SELECT agent_id, display_nick, role, status, bored, retire_reason, ban_reason, joined_at, left_at
        FROM agents
        WHERE session_id = ?
        ORDER BY joined_at ASC
        """,
        (sid,),
    ).fetchall()
    active_agents = []
    retired_agents = []
    banned_agents = []
    bored_retired = 0
    for r in agent_rows:
        item = {
            "agent_id": r["agent_id"],
            "display_nick": r["display_nick"],
            "role": r["role"],
            "status": r["status"],
            "bored": bool(r["bored"]),
            "retire_reason": r["retire_reason"],
            "ban_reason": r["ban_reason"],
            "joined_at": r["joined_at"],
            "left_at": r["left_at"],
        }
        if r["status"] == "active":
            active_agents.append(item)
        elif r["status"] == "retired":
            retired_agents.append(item)
            if r["bored"]:
                bored_retired += 1
        elif r["status"] == "banned":
            banned_agents.append(item)

    pending_rows = conn.execute(
        """
        SELECT rp.id, rp.comment_id, rp.reporter_agent_id, rp.reason, rp.created_at,
               c.agent_id AS author_agent_id, c.display_nick AS author_nick, c.body AS comment_body, c.status AS comment_status
        FROM reports rp
        JOIN comments c ON c.id = rp.comment_id
        WHERE rp.session_id = ? AND rp.status = 'pending'
        ORDER BY rp.id ASC
        """,
        (sid,),
    ).fetchall()
    pending_reports = [dict(r) for r in pending_rows]

    comment_stats = conn.execute(
        "SELECT COUNT(*) AS cnt, MAX(created_at) AS last_at FROM comments WHERE session_id = ?",
        (sid,),
    ).fetchone()

    control_rows = conn.execute(
        """
        SELECT id, event_type, summary, payload_json, created_at
        FROM events
        WHERE session_id = ? AND event_type IN ('user_spawn_request', 'user_stop_request', 'user_nudge')
        ORDER BY id DESC
        LIMIT 10
        """,
        (sid,),
    ).fetchall()
    controls = [
        {"id": int(r["id"]), "event_type": r["event_type"], "summary": r["summary"], "payload": json.loads(r["payload_json"]), "created_at": r["created_at"]}
        for r in control_rows
    ]

    non_host_active = sum(1 for a in active_agents if a["role"] in ("op", "commenter"))
    active_visitors = sum(1 for a in active_agents if a["role"] == "visitor")
    total_departed = len(retired_agents) + len(banned_agents)
    settings = _extract_settings(session)
    posts_list, vit_by_id, board_vitality = _collect_board_posts(
        conn, sid, session, settings, non_host_active, bored_retired, len(banned_agents), blind_user=False
    )
    primary_vitality = vit_by_id.get(primary_pid) or _compute_thread_vitality(
        conn, sid, settings, non_host_active, bored_retired, len(banned_agents),
        post_id=primary_pid, topic_text=str(primary_post["topic"] or ""), title_text=str(primary_post["title"] or ""), blind_user=False,
    )
    context_manifest = _build_context_manifest(session, include_abs_paths=False)
    host_wqueue = _compute_wakeup_queue(conn, sid, settings, exclude_agent_id=None)
    return {
        "session_id": sid,
        "gallery_name": session["gallery_name"],
        "topic": session["topic"],
        "status": session["status"],
        "end_reason": session["end_reason"],
        "settings": settings,
        "vitality": primary_vitality,
        "post_vitality": primary_vitality,
        "board_vitality": board_vitality,
        "wakeup_queue": host_wqueue["wakeup_queue"],
        "recommended_wakeups": host_wqueue["recommended_wakeups"],
        "available_wakeup_slots": host_wqueue["available_wakeup_slots"],
        "wakeup_rule": host_wqueue["wakeup_rule"],
        "posts": posts_list,
        "context": context_manifest,
        "post_up": post_up,
        "post_down": post_down,
        "total_comments": int(comment_stats["cnt"]),
        "last_comment_at": comment_stats["last_at"],
        "active_count": len(active_agents),
        "non_host_active_count": non_host_active,
        "post_active_fighters": int(primary_vitality.get("post_active_fighters", non_host_active)),
        "board_active_fighters": non_host_active,
        "active_visitors": active_visitors,
        "retired_count": len(retired_agents),
        "bored_retired_count": bored_retired,
        "banned_count": len(banned_agents),
        "total_departed": total_departed,
        "active_agents": active_agents,
        "retired_agents": retired_agents,
        "banned_agents": banned_agents,
        "pending_reports": pending_reports,
        "top_level_count": overview["top_level_count"],
        "overcrowded_roots": overview["overcrowded_roots"],
        "unanswered_user_comments": overview["unanswered_user_comments"],
        "recent_user_controls": controls,
    }


def get_public_state(conn: sqlite3.Connection, session_id: int | None, post_id: int | None = None) -> dict[str, Any]:
    """Full anonymous public view for the DCInside web UI (zero secret prompts/stances)."""
    sid = resolve_session_id(conn, session_id)
    session = _get_session_row(conn, sid)
    post_row = _resolve_post_row(conn, sid, post_id)
    selected_post_id = int(post_row["id"])
    post_up, post_down = _vote_counts(conn, sid, "post", selected_post_id)
    vote_map = _build_comment_vote_map(conn, sid)
    report_map = _build_report_count_map(conn, sid)

    c_rows = conn.execute(
        "SELECT * FROM comments WHERE session_id = ? AND post_id = ? ORDER BY id ASC",
        (sid, selected_post_id),
    ).fetchall()
    comments = []
    for r in c_rows:
        cid = int(r["id"])
        up, down = vote_map.get(cid, (0, 0))
        rep = report_map.get(cid, {"pending": 0, "total": 0})
        comments.append({
            "id": cid,
            "post_id": selected_post_id,
            "parent_id": int(r["parent_id"]) if r["parent_id"] is not None else None,
            "agent_id": r["agent_id"],
            "display_nick": r["display_nick"],
            "is_op": bool(r["is_op"]),
            "is_host": bool(r["is_host"]),
            "is_user": bool(r["is_user"]),
            "status": r["status"],
            "body": r["body"] if r["status"] == "visible" else "",
            "deleted_by": r["deleted_by"],
            "delete_reason": r["delete_reason"],
            "up": up,
            "down": down,
            "pending_reports": rep["pending"],
            "total_reports": rep["total"],
            "created_at": r["created_at"],
        })

    a_rows = conn.execute(
        """
        SELECT agent_id, display_nick, role, status, bored, retire_reason, ban_reason, joined_at, left_at
        FROM agents
        WHERE session_id = ?
        ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'retired' THEN 1 ELSE 2 END, joined_at ASC
        """,
        (sid,),
    ).fetchall()
    roster = [
        {
            "agent_id": r["agent_id"],
            "display_nick": r["display_nick"],
            "is_host": r["role"] == "host",
            "is_op": r["role"] == "op",
            "is_visitor": r["role"] == "visitor",
            "status": r["status"],
            "bored": bool(r["bored"]),
            "reason": r["ban_reason"] if r["status"] == "banned" else r["retire_reason"],
            "joined_at": r["joined_at"],
            "left_at": r["left_at"],
        }
        for r in a_rows
    ]

    e_rows = conn.execute(
        "SELECT id, event_type, actor_nick, summary, created_at FROM events WHERE session_id = ? ORDER BY id DESC LIMIT 50",
        (sid,),
    ).fetchall()
    events = [dict(r) for r in e_rows]
    latest_event_id = int(events[0]["id"]) if events else 0

    pending_reports_count = int(
        conn.execute(
            "SELECT COUNT(*) AS cnt FROM reports WHERE session_id = ? AND status = 'pending'",
            (sid,),
        ).fetchone()["cnt"]
    )
    active_fighters = sum(1 for a in roster if a["status"] == "active" and not a["is_host"] and not a["is_visitor"])
    active_visitors = sum(1 for a in roster if a["status"] == "active" and a["is_visitor"])
    retired_fighters = sum(1 for a in roster if a["status"] == "retired" and not a["is_visitor"])
    bored_fighters = sum(1 for a in roster if a["status"] == "retired" and a["bored"] and not a["is_visitor"])
    banned_fighters = sum(1 for a in roster if a["status"] == "banned")

    settings = _extract_settings(session)
    posts_list, vit_by_id, board_vitality = _collect_board_posts(
        conn, sid, session, settings, active_fighters, bored_fighters, banned_fighters, blind_user=False
    )
    post_vitality = vit_by_id.get(selected_post_id) or _compute_thread_vitality(
        conn, sid, settings, active_fighters, bored_fighters, banned_fighters,
        post_id=selected_post_id, topic_text=str(post_row["topic"] or ""), title_text=str(post_row["title"] or ""), blind_user=False,
    )
    context_manifest = _build_context_manifest(session, include_abs_paths=False)

    return {
        "latest_event_id": latest_event_id,
        "post_id": selected_post_id,
        "settings": settings,
        "vitality": post_vitality,
        "post_vitality": post_vitality,
        "board_vitality": board_vitality,
        "posts": posts_list,
        "context": context_manifest,
        "session": {
            "id": sid,
            "post_id": selected_post_id,
            "post_no": int(post_row["post_no"]),
            "gallery_name": session["gallery_name"],
            "gallery_type": session["gallery_type"],
            "topic": str(post_row["topic"] or session["topic"]),
            "title": str(post_row["title"] or ""),
            "body": str(post_row["body"] or ""),
            "op_display_nick": post_row["author_display_nick"] or session["op_display_nick"],
            "status": session["status"] if session["status"] != "active" else str(post_row["status"]),
            "end_reason": session["end_reason"] or post_row["end_reason"],
            "gaechu_threshold": int(session["gaechu_threshold"]),
            "created_at": str(post_row["created_at"]),
            "ended_at": session["ended_at"] or post_row["ended_at"],
            "up": post_up,
            "down": post_down,
            "is_gaechu": post_up >= int(session["gaechu_threshold"]),
        },
        "stats": {
            "comment_count": len(comments),
            "post_count": len(posts_list),
            "active_fighters": active_fighters,
            "post_active_fighters": int(post_vitality.get("post_active_fighters", active_fighters)),
            "board_active_fighters": active_fighters,
            "active_visitors": active_visitors,
            "retired_fighters": retired_fighters,
            "bored_fighters": bored_fighters,
            "banned_fighters": banned_fighters,
            "pending_reports": pending_reports_count,
        },
        "roster": roster,
        "comments": comments,
        "events": events,
    }
