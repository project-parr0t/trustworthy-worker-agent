"""Portable, fast test suite for untrustable-agent-dogfight-dcinside.

Works cleanly in restricted sandboxes and across OSes:
- Domain logic tested in-process via dc_db (plus 1 CLI temp-dir smoke test).
- HTTP, visitor cookies, anti-spoofing, ban enforcement, 403 gating, and shutdown
  tested via a zero-socket in-memory GalleryRequestHandler harness.
- Port-conflict exit 98 tested deterministically via mocked OSError.
- Live loopback SSE check runs automatically when loopback sockets are allowed.
- Optional --cached / --clear-cache flag caches passing runs by SHA-256 of skill inputs.
"""

from __future__ import annotations

import email.message
import errno
import hashlib
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import dc_db  # noqa: E402
import dc_server  # noqa: E402
from dc_server import GalleryHTTPServer, GalleryRequestHandler  # noqa: E402


def _can_bind_loopback() -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            port = srv.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as cli:
                cli.settimeout(0.5)
                cli.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False


def _skill_input_digest() -> str:
    h = hashlib.sha256()
    h.update(f"py={sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}|os={os.name}\n".encode("utf-8"))
    files = sorted(
        (
            p for p in SKILL_ROOT.rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and p.suffix.lower() in (".py", ".md", ".html", ".css", ".js")
        ),
        key=lambda p: p.relative_to(SKILL_ROOT).as_posix(),
    )
    for fp in files:
        rel = fp.relative_to(SKILL_ROOT).as_posix()
        h.update(f"{rel}:{hashlib.sha256(fp.read_bytes()).hexdigest()}\n".encode("utf-8"))
    return h.hexdigest()


class _FakeServer:
    def __init__(self, db_path: Path, session_id: int, bind_host: str = "0.0.0.0", server_port: int = 8765):
        self.db_path = db_path
        self.fixed_session_id = session_id
        self.bind_host = bind_host
        self.server_port = server_port
        self.stop_event = threading.Event()
        self.shutdown_called = False

    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def bind_url(self) -> str:
        return f"http://{self.bind_host}:{self.server_port}"

    def shutdown(self) -> None:
        self.shutdown_called = True
        self.stop_event.set()


def _dispatch_http(
    server: _FakeServer,
    method: str,
    path: str,
    *,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    client_ip: str = "127.0.0.1",
) -> tuple[int, dict[str, str], bytes]:
    raw_body = b""
    req_headers = dict(headers or {})
    if payload is not None:
        raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
        req_headers["Content-Length"] = str(len(raw_body))

    msg = email.message.Message()
    for k, v in req_headers.items():
        msg[k] = v

    handler = object.__new__(GalleryRequestHandler)
    handler.server = server  # type: ignore[assignment]
    handler.client_address = (client_ip, 50000)
    handler.command = method
    handler.path = path
    handler.request_version = "HTTP/1.1"
    handler.headers = msg
    handler.rfile = io.BytesIO(raw_body)
    handler.wfile = io.BytesIO()
    handler._headers_buffer = []

    status_holder = {"code": 0}
    resp_headers: dict[str, str] = {}

    def send_response(code: int, message: str | None = None) -> None:
        status_holder["code"] = int(code)

    def send_header(keyword: str, value: str) -> None:
        resp_headers[keyword] = value

    def end_headers() -> None:
        pass

    def send_error(code: int, message: str | None = None, explain: str | None = None) -> None:
        status_holder["code"] = int(code)
        handler.wfile.write((message or "").encode("utf-8"))

    handler.send_response = send_response  # type: ignore[method-assign]
    handler.send_header = send_header  # type: ignore[method-assign]
    handler.end_headers = end_headers  # type: ignore[method-assign]
    handler.send_error = send_error  # type: ignore[method-assign]

    if method == "GET":
        handler.do_GET()
    elif method == "POST":
        handler.do_POST()
    else:
        raise AssertionError(f"Unsupported method: {method}")
    return status_holder["code"], resp_headers, handler.wfile.getvalue()


class TestDCGalleryDomainAndPortability(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cwd = Path(self._tmp.name)
        self.db_path = self.cwd / "test_gallery.db"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cli_new_db_uses_temp_dir_and_leaves_skill_dir_clean(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS_DIR / "dc_cli.py"),
                "new-session",
                "--new-db",
                "--gallery-name", "개발자",
                "--topic", "포터블 테스트",
            ],
            cwd=str(self.cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip())
        db_path = Path(out["data"]["db_path"])
        try:
            self.assertTrue(db_path.exists())
            temp_root = Path(tempfile.gettempdir()).resolve()
            self.assertTrue(db_path.resolve().is_relative_to(temp_root))
            self.assertFalse(db_path.resolve().is_relative_to(SKILL_ROOT.resolve()))
            self.assertFalse((SCRIPTS_DIR / "__pycache__").exists())
            self.assertFalse((SKILL_ROOT / "data").exists())
        finally:
            for suffix in ("", "-wal", "-shm"):
                Path(str(db_path) + suffix).unlink(missing_ok=True)

    def test_portability_no_hardcoded_user_paths_or_broken_links(self) -> None:
        home_path_re = re.compile(
            "(?:" + "C:" + r"\\Users\\" + "|/" + "Users" + "/|/" + "home" + "/[a-zA-Z0-9._-]+/)",
            re.IGNORECASE,
        )
        self_path = Path(__file__).resolve()
        for path in SKILL_ROOT.rglob("*"):
            if not path.is_file() or path.resolve() == self_path:
                continue
            if path.suffix.lower() not in (".md", ".py", ".html", ".css", ".js"):
                continue
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(home_path_re.search(text), f"Hardcoded local user path found in {path}")

        md_files = [SKILL_ROOT / "SKILL.md", *(SKILL_ROOT / "references").glob("*.md")]
        link_re = re.compile(r"\[[^\]]+\]\((\./[^)#]+)\)")
        for md in md_files:
            content = md.read_text(encoding="utf-8")
            for rel in link_re.findall(content):
                self.assertTrue((md.parent / rel).resolve().exists(), f"Broken relative link {rel} in {md}")

    def test_burn_after_reading_and_blind_feed(self) -> None:
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sid = dc_db.new_session(conn, "개발자", "자바 vs 코틀린", gaechu_threshold=2)["session_id"]
            seen_ids = set()
            for _ in range(5):
                ip = dc_db.gen_unique_ip_agent(conn, sid)
                self.assertNotIn(ip["agent_id"], seen_ids)
                self.assertTrue(ip["display_nick"].startswith("ㅇㅇ("))
                seen_ids.add(ip["agent_id"])

            op_id, other_id = list(seen_ids)[:2]
            secret = "SECRET_STANCE_TOKEN_9876"
            dc_db.register_agent(conn, sid, op_id, "ㅇㅇ(211.10)", role="op", archetype="berserker", stance_label="ALPHA", secret_prompt=secret)
            dc_db.register_agent(conn, sid, other_id, "ㅇㅇ(118.22)", role="commenter", archetype="troll", stance_label="BETA", secret_prompt="BETA_SECRET")

            init1 = dc_db.claim_agent_init(conn, sid, op_id)
            self.assertFalse(init1["already_claimed"])
            self.assertEqual(init1["secret_prompt"], secret)
            init2 = dc_db.claim_agent_init(conn, sid, op_id)
            self.assertTrue(init2["already_claimed"])
            self.assertIsNone(init2["secret_prompt"])

            dc_db.set_post(conn, sid, op_id, "제목", "본문")
            feed = dc_db.get_agent_feed(conn, sid, other_id, last_n=10)
            dumped = json.dumps(feed, ensure_ascii=False)
            for leak in (secret, "BETA_SECRET", "ALPHA", "BETA", "berserker", "troll"):
                self.assertNotIn(leak, dumped)
        finally:
            conn.close()

    def test_votes_reports_moderation_retire_and_end(self) -> None:
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sid = dc_db.new_session(conn, "프로그래밍", "논쟁", gaechu_threshold=2)["session_id"]
            dc_db.register_agent(conn, sid, "round-host", "주딱", role="host", secret_prompt="h")
            dc_db.register_agent(conn, sid, "oo-211-1", "ㅇㅇ(211.1)", role="op", secret_prompt="p1")
            dc_db.register_agent(conn, sid, "oo-175-2", "ㅇㅇ(175.2)", role="commenter", secret_prompt="p2")
            dc_db.register_agent(conn, sid, "oo-118-3", "ㅇㅇ(118.3)", role="commenter", secret_prompt="p3")

            dc_db.set_post(conn, sid, "oo-211-1", "제목", "본문")
            c1_id = dc_db.add_comment(conn, sid, "oo-175-2", "첫 댓글임")["comment_id"]
            c2 = dc_db.add_comment(conn, sid, "oo-118-3", "대댓글", parent_id=c1_id)
            c2_id = c2["comment_id"]
            self.assertEqual(c2["parent_id"], c1_id)

            v1 = dc_db.cast_vote(conn, sid, "oo-175-2", "post", sid, "up")
            self.assertFalse(v1["is_gaechu"])
            v_dup = dc_db.cast_vote(conn, sid, "oo-175-2", "post", sid, "down")
            self.assertTrue(v_dup["already_voted"])
            self.assertEqual((v_dup["up"], v_dup["down"]), (1, 0))
            self.assertTrue(dc_db.cast_vote(conn, sid, "oo-118-3", "post", sid, "up")["is_gaechu"])

            r1 = dc_db.file_report(conn, sid, "oo-211-1", c1_id, "사유1")
            self.assertEqual(len(dc_db.get_host_status(conn, sid)["pending_reports"]), 1)
            dc_db.mod_action(conn, sid, "round-host", "dismiss", "기각함", report_id=r1["report_id"])

            r2 = dc_db.file_report(conn, sid, "oo-211-1", c2_id, "도배")
            dc_db.mod_action(conn, sid, "round-host", "ban", "30일 차단", report_id=r2["report_id"])

            with self.assertRaises(dc_db.GalleryError):
                dc_db.add_comment(conn, sid, "oo-118-3", "차단 후 댓글")
            with self.assertRaises(dc_db.GalleryError):
                dc_db.cast_vote(conn, sid, "oo-118-3", "comment", c1_id, "down")
            with self.assertRaises(dc_db.GalleryError):
                dc_db.file_report(conn, sid, "oo-118-3", c1_id, "역신고")

            c2_feed = [c for c in dc_db.get_agent_feed(conn, sid, "oo-211-1")["comments"] if c["id"] == c2_id][0]
            self.assertEqual(c2_feed["status"], "deleted")
            self.assertIn("완장에 의해 삭제된 댓글입니다", c2_feed["body"])

            dc_db.retire_agent(conn, sid, "oo-175-2", "떡밥 식음", bored=True)
            hs = dc_db.get_host_status(conn, sid)
            self.assertEqual((hs["bored_retired_count"], hs["banned_count"]), (1, 1))

            dc_db.end_session(conn, sid, "흥미 소진")
            with self.assertRaises(dc_db.GalleryError):
                dc_db.add_comment(conn, sid, "oo-211-1", "뒷북")
        finally:
            conn.close()

    def test_comment_length_cap_dials_and_legacy_migration(self) -> None:
        raw = sqlite3.connect(str(self.db_path))
        raw.execute(
            """
            CREATE TABLE sessions (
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
                created_at TEXT NOT NULL,
                ended_at TEXT
            )
            """
        )
        raw.execute("INSERT INTO sessions (gallery_name, topic, created_at) VALUES ('개발자', '마이그레이션', '2026-12-27 12:00:00')")
        raw.commit()
        raw.close()

        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            dc_db.register_agent(conn, 1, "oo-211-50", "ㅇㅇ(211.50)", role="commenter", secret_prompt="p")
            with self.assertRaisesRegex(dc_db.GalleryError, "너무 깁니다"):
                dc_db.add_comment(conn, 1, "oo-211-50", "가" * 240)
            self.assertTrue(dc_db.add_comment(conn, 1, "oo-211-50", "짧게 패면 됨ㅋㅋ")["comment_id"] > 0)

            st = dc_db.update_session_settings(
                conn, 1, comment_delay_sec=12, spawn_cooldown_sec=30,
                target_pool_size=4, auto_recruit=False, paused=True, max_comment_chars=90,
            )
            self.assertEqual(st["settings"]["comment_delay_sec"], 12)
            self.assertEqual(st["settings"]["max_comment_chars"], 90)
            self.assertTrue(st["settings"]["paused"])
            self.assertFalse(st["settings"]["auto_recruit"])

            feed = dc_db.get_agent_feed(conn, 1, "oo-211-50", last_n=5)
            self.assertIn("90자", feed["length_rule"])
            with self.assertRaisesRegex(dc_db.GalleryError, "90자"):
                dc_db.add_comment(conn, 1, "oo-211-50", "나" * 100)
        finally:
            conn.close()

    def test_complete_user_blinding_in_agent_feed(self) -> None:
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sess = dc_db.new_session(conn, "야식", "탕수육 vs 짬뽕", title="탕수육 vs 짬뽕", body="골라봐")
            sid = sess["session_id"]
            dc_db.register_agent(conn, sid, "oo-211-10", "ㅇㅇ(211.10)", role="op", secret_prompt="op")
            dc_db.register_agent(conn, sid, "oo-118-20", "ㅇㅇ(118.20)", role="commenter", secret_prompt="c1")
            lnick = dc_db.get_or_create_localhost_nick(conn, sid)
            self.assertNotIn("127.", lnick)
            self.assertTrue(lnick.startswith("ㅇㅇ("))

            # Localhost user comment (even if legacy nick contained 127.0)
            dc_db.add_comment(conn, sid, "user:ㅇㅇ(127.0)", "난 탕수육 찍먹이 진리임", display_nick_override="ㅇㅇ(127.0)", is_user=True)
            vis = dc_db.get_or_create_visitor_profile(conn, sid)
            dc_db.add_comment(conn, sid, vis["agent_id"], "외부에서도 짬뽕 국물이 최고다", display_nick_override=vis["display_nick"], is_user=True)

            feed = dc_db.get_agent_feed(conn, sid, "oo-118-20", last_n=10)
            dumped = json.dumps(feed, ensure_ascii=False)
            for forbidden in ('"is_user"', '"user_spark"', "user:", "visitor:", "127.0", "미응답 유저 댓글", "유저 댓글", "유저 떡밥"):
                self.assertNotIn(forbidden, dumped, f"User leak found in agent feed: {forbidden}")

            # Host status & public UI MUST preserve user visibility
            hs = dc_db.get_host_status(conn, sid)
            self.assertEqual(len(hs["unanswered_user_comments"]), 2)
            self.assertIn("user_spark", hs["vitality"])
            pub = dc_db.get_public_state(conn, sid)
            self.assertTrue(all(c["is_user"] for c in pub["comments"]))
        finally:
            conn.close()

    def test_persona_anti_anchoring_domain_drift_and_register_dedup(self) -> None:
        import dc_personas

        for _ in range(30):
            p_gen = dc_personas.pick_persona(domain="general", drive="D3")
            for tech_kw in ("PC 사양", "서버 렉", "운영사", "벤치마크"):
                self.assertNotIn(tech_kw, p_gen["prompt"])
            self.assertIn("어체 감각(복붙 금지)", p_gen["prompt"])
            self.assertIn("리듬 변주 & 어체 균열", p_gen["prompt"])
            self.assertIn("동등한 익명 유동", p_gen["prompt"])
            self.assertNotIn("유저 떡밥", p_gen["prompt"])

        p_tech = dc_personas.pick_persona(domain="tech", drive="D3", archetype="factbomb")
        self.assertIn("초반 1~2회만", p_tech["prompt"])

        # Catalog expansion (140 archetypes x 4 drives = 560, 72 registers x 4 cadences x 2 textures = 576)
        summary = dc_personas.catalog_summary()
        self.assertEqual(len(dc_personas.ARCHETYPES), 140)
        self.assertEqual(len({a["id"] for a in dc_personas.ARCHETYPES}), 140)
        self.assertEqual(len(dc_personas.REGISTERS), 72)
        self.assertEqual(len({r["id"] for r in dc_personas.REGISTERS}), 72)
        self.assertEqual(summary["personality_count"], 560)
        self.assertEqual(summary["style_count"], 576)
        cringe_terms = ("피식", "허 참", "귀하신", "품격", "머리가 숙여", "^^")
        for reg in dc_personas.REGISTERS:
            for cw in cringe_terms:
                self.assertNotIn(cw, reg["markers"], f"Cringe term {cw!r} in {reg['id']}")
                self.assertNotIn(cw, reg["label"], f"Cringe term {cw!r} in {reg['id']} label")
        for tex in dc_personas.TEXTURES:
            for cw in cringe_terms:
                self.assertNotIn(cw, tex["hint"], f"Cringe term {cw!r} in {tex['id']}")

        # Balanced tone-family and cadence matching over 10 consecutive picks
        ua, ur, uc, uf = [], [], [], []
        for _ in range(10):
            pk = dc_personas.pick_persona(
                used_archetypes=ua, used_registers=ur, used_cadences=uc, used_families=uf,
                spice_level="hardcore", domain="general",
            )
            ua.append(pk["archetype"])
            ur.append(pk["register"])
            uc.append(pk["cadence"])
            uf.append(pk["register_family"])
        self.assertGreaterEqual(len(set(uf)), 4)
        self.assertEqual(set(uc), {"C1", "C2", "C3", "C4"})

        # CLI register-agent --style-code deduplicates active registers in pick-persona
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sid = dc_db.new_session(conn, "야식", "치킨 vs 피자")["session_id"]
            all_regs = [r["id"] for r in dc_personas.REGISTERS]
            for i, reg_id in enumerate(all_regs[:-1]):
                dc_db.register_agent(
                    conn, sid, f"oo-211-{i+1}", f"ㅇㅇ(211.{i+1})",
                    role="commenter", archetype="factbomb", style_code=f"{reg_id}:C1:T1", secret_prompt="x",
                )
        finally:
            conn.close()

        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "dc_cli.py"), "pick-persona", "--db", str(self.db_path), "--session", str(sid), "--domain", "general", "--spice", "normal"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        picked = json.loads(proc.stdout.strip())["data"]
        self.assertEqual(picked["register"], all_regs[-1])

    def test_self_repetition_pingpong_tenure_and_saturation_decay(self) -> None:
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sid = dc_db.new_session(conn, "야식", "오늘 저녁 탕수육 vs 짬뽕", title="탕수육 vs 짬뽕", body="골라봐")["session_id"]
            dc_db.register_agent(conn, sid, "oo-211-1", "ㅇㅇ(211.1)", role="op", secret_prompt="op")
            dc_db.register_agent(conn, sid, "oo-118-2", "ㅇㅇ(118.2)", role="commenter", style_code="R1:C1:T1", secret_prompt="SECRET_PROMPT_CHECK")
            dc_db.register_agent(conn, sid, "oo-175-3", "ㅇㅇ(175.3)", role="commenter", style_code="R4:C2:T1", patience_limit=4, patience_decay_min=8, retire_style="금방 탭 닫음", secret_prompt="c3")

            r1 = dc_db.add_comment(conn, sid, "oo-211-1", "야 병신아 써멀이랑 배달비 얘기만 하냐. 대단하시네^^")["comment_id"]
            dc_db.add_comment(conn, sid, "oo-118-2", "야 병신아 써멀 바르다 패드 찢었냐. 어이없네^^", parent_id=r1)
            dc_db.add_comment(conn, sid, "oo-118-2", "야 병신아 써멀 패드 또 찢었냐. 대단하네^^", parent_id=r1)

            # Build a 35-comment repetitive thread saturating "써멀"/"패드" (NOT title words)
            for idx in range(32):
                aid = "oo-175-3" if idx % 2 == 0 else "oo-118-2"
                dc_db.add_comment(conn, sid, aid, f"써멀 패드 뜯다가 배달비만 날렸음 탕수육이나 시켜라 {idx}", parent_id=r1 if idx < 5 else None)

            feed = dc_db.get_agent_feed(conn, sid, "oo-118-2", last_n=10)
            self.assertEqual(len(feed["caller"]["recent_self_comments"]), 3)
            self.assertTrue(feed["caller"]["self_repetition_alert"])
            self.assertTrue(feed["caller"]["tenure_hint"])
            self.assertIn("건조 음슴체", feed["caller"]["voice_reminder"])
            self.assertNotIn("SECRET_PROMPT_CHECK", json.dumps(feed, ensure_ascii=False))
            self.assertNotIn("능지", feed["spice_rule"])
            self.assertNotIn("겜안분", feed["spice_rule"])
            sat_words = {m["motif"] for m in feed["saturated_motifs"]}
            self.assertIn("써멀", sat_words)
            self.assertNotIn("탕수육", sat_words)
            self.assertNotIn("짬뽕", sat_words)
            self.assertIn(r1, feed["overcrowded_roots"])
            self.assertLess(feed["post_vitality"]["heat_score"], 70)

            # Time-based patience decay drives fresh -> exhausted and populates personalized tenure_hint
            conn.execute(
                "UPDATE agents SET joined_at = datetime('now', 'localtime', '-25 minutes') WHERE session_id = ? AND agent_id = ?",
                (sid, "oo-175-3"),
            )
            conn.commit()
            feed_tired = dc_db.get_agent_feed(conn, sid, "oo-175-3", last_n=5)
            self.assertEqual(feed_tired["caller"]["patience_state"], "exhausted")
            self.assertIn("금방 탭 닫음", feed_tired["caller"]["tenure_hint"])

            # Verify pingpong alert when caller posts 2 consecutive replies on same root
            dc_db.add_comment(conn, sid, "oo-211-1", "방금 첫 대댓글", parent_id=r1)
            dc_db.add_comment(conn, sid, "oo-211-1", "연속 두번째 대댓글", parent_id=r1)
            feed_op = dc_db.get_agent_feed(conn, sid, "oo-211-1", last_n=5)
            self.assertTrue(feed_op["caller"]["root_pingpong_alert"])
        finally:
            conn.close()

    def test_multi_post_gate_and_dual_vitality(self) -> None:
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sess = dc_db.new_session(conn, "야식", "탕수육 vs 짬뽕", title="탕수육 vs 짬뽕", body="첫 글")
            sid = sess["session_id"]
            p1_id = sess["primary_post_id"]
            self.assertFalse(sess["allow_multi_post"])
            dc_db.register_agent(conn, sid, "oo-211-1", "ㅇㅇ(211.1)", role="op", secret_prompt="op")
            dc_db.register_agent(conn, sid, "oo-118-2", "ㅇㅇ(118.2)", role="commenter", secret_prompt="c2")

            # Hard-blocked while allow_multi_post is OFF (default)
            with self.assertRaisesRegex(dc_db.GalleryError, "멀티 게시글"):
                dc_db.create_post(conn, sid, "oo-118-2", "새 글", "본문")

            # Enable multi-post
            dc_db.update_session_settings(conn, sid, allow_multi_post=True)

            # Cool down Post #1 with 35 repetitive comments
            for idx in range(35):
                dc_db.add_comment(conn, sid, "oo-211-1" if idx % 2 == 0 else "oo-118-2", f"써멀 패드 배달비 재탕함 {idx}", post_id=p1_id)

            # Create Post #2 (force bypasses wall-clock cooldown in unit test)
            p2 = dc_db.create_post(conn, sid, "oo-118-2", "라면 vs 우동", "야식 국물 대전 열자", topic="라면 vs 우동", force=True)
            p2_id = p2["post_id"]
            dc_db.add_comment(conn, sid, "oo-211-1", "김치찌개라면이 압승임", post_id=p2_id)

            # Also verify non-forced cooldown blocks rapid AI follow-up post
            with self.assertRaisesRegex(dc_db.GalleryError, "최소 5개|쿨다운"):
                dc_db.create_post(conn, sid, "oo-118-2", "또 새 글", "바로 올림")

            f1 = dc_db.get_agent_feed(conn, sid, "oo-118-2", post_id=p1_id)
            f2 = dc_db.get_agent_feed(conn, sid, "oo-118-2", post_id=p2_id)
            self.assertEqual(dc_db.MAX_POSTS_PER_SESSION, 30)
            self.assertEqual(dc_db.NEW_POST_COOLDOWN_SEC, 60)
            self.assertEqual(dc_db.NEW_POST_AGENT_COOLDOWN_SEC, 180)
            self.assertEqual(dc_db.NEW_POST_MIN_COMMENTS, 5)
            self.assertIn("파생", f1["multi_post_rule"])
            self.assertIn("can_create_post", f1["multi_post_rule"])
            self.assertIn("board_posts", f1)
            self.assertIn("board_post_status", f1)
            self.assertEqual(len(f1["board_posts"]), 2)
            self.assertLess(f1["post_vitality"]["heat_score"], f2["post_vitality"]["heat_score"])
            self.assertGreater(f1["board_vitality"]["heat_score"], f1["post_vitality"]["heat_score"])
            self.assertEqual(f1["post"]["title"], "탕수육 vs 짬뽕")
            self.assertEqual(f2["post"]["title"], "라면 vs 우동")

            # Deadlock-free gate: flopped user Post #3 (1 comment < 5) must NOT block a 3rd AI
            # once board comments since last AI post >= 5 and board cooldown elapsed.
            dc_db.register_agent(conn, sid, "oo-175-3", "ㅇㅇ(175.3)", role="commenter", secret_prompt="c3", post_opener=1)
            conn.execute(
                "UPDATE posts SET created_at = datetime('now', 'localtime', '-5 minutes') WHERE session_id = ?",
                (sid,),
            )
            conn.commit()
            p3 = dc_db.create_post(conn, sid, "user:ㅇㅇ(127.0)", "월요일 뻘글", "심심한데 하나 씀", is_user=True, display_nick_override="ㅇㅇ(127.0)", force=True)
            dc_db.add_comment(conn, sid, "oo-211-1", "뻘글엔 댓글 1개만", post_id=p3["post_id"])
            for k in range(5):
                dc_db.add_comment(conn, sid, "oo-211-1", f"1번글 활기 유지 {k}", post_id=p1_id)
            f3 = dc_db.get_agent_feed(conn, sid, "oo-175-3", post_id=p1_id)
            self.assertTrue(f3["board_post_status"]["can_create_post"])
            self.assertTrue(f3["caller"]["post_opener"])
            self.assertIn("글쟁이", f3["caller"]["post_opener_hint"])
            p4 = dc_db.create_post(conn, sid, "oo-175-3", "후속 비교글", "옆 글 뻘글 말고 이거 보자")
            self.assertEqual(p4["post_no"], 4)

            # Same-agent cooldown blocks oo-175-3 even after 5 new comments and backdated board time
            conn.execute(
                "UPDATE posts SET created_at = datetime('now', 'localtime', '-70 seconds') WHERE id = ?",
                (p4["post_id"],),
            )
            conn.commit()
            for k in range(5):
                dc_db.add_comment(conn, sid, "oo-211-1", f"새 글 이후 댓글 {k}", post_id=p4["post_id"])
            with self.assertRaisesRegex(dc_db.GalleryError, "동일 작성자 새 글 쿨다운"):
                dc_db.create_post(conn, sid, "oo-175-3", "또 올림", "연속 도배")
        finally:
            conn.close()

    def test_multi_post_separate_activity_counts_roaming_and_cross_post_feed(self) -> None:
        samples = [dc_db._sample_max_active_posts() for _ in range(400)]
        in_1_2 = sum(1 for x in samples if x in (1, 2))
        in_3_plus = sum(1 for x in samples if x >= 3)
        self.assertGreater(in_1_2 / len(samples), 0.75)
        self.assertGreater(in_3_plus, 0)
        self.assertLess(in_3_plus / len(samples), 0.25)

        opener_samples = [dc_db._sample_post_opener() for _ in range(400)]
        opener_rate = sum(opener_samples) / len(opener_samples)
        self.assertGreater(opener_rate, 0.12)
        self.assertLess(opener_rate, 0.40)

        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sess = dc_db.new_session(conn, "특이점은 갔다", "Gemma 5", title="Gemma 5 출시", body="본문1", allow_multi_post=True)
            sid = sess["session_id"]
            p1_id = sess["primary_post_id"]
            dc_db.register_agent(conn, sid, "oo-211-1", "ㅇㅇ(211.1)", role="op", secret_prompt="a", max_active_posts=1)
            dc_db.register_agent(conn, sid, "oo-118-2", "ㅇㅇ(118.2)", role="commenter", secret_prompt="b", max_active_posts=2)
            dc_db.register_agent(conn, sid, "oo-175-3", "ㅇㅇ(175.3)", role="commenter", secret_prompt="c", max_active_posts=3)

            # Post #1 has oo-211-1 (author) + oo-118-2 (commenter) => post_active_fighters = 2
            dc_db.add_comment(conn, sid, "oo-118-2", "첫 글에서 211.1 헛소리하네", post_id=p1_id)
            dc_db.add_comment(conn, sid, "oo-211-1", "반박해봄", post_id=p1_id)

            # Post #2 has oo-175-3 (author) + oo-118-2 (commenter) => post_active_fighters = 2
            p2 = dc_db.create_post(conn, sid, "oo-175-3", "로컬 양자화", "Q4면 충분하지 않냐", force=True)
            p2_id = p2["post_id"]
            dc_db.add_comment(conn, sid, "oo-118-2", "다른 글에서도 Q4는 너무 망가짐", post_id=p2_id)
            # Also add a user comment in Post #2 to verify cross_post_activity is 100% user-blinded
            dc_db.add_comment(conn, sid, "user:ㅇㅇ(127.0)", "유저가 단 Q4 반박 댓글", display_nick_override="ㅇㅇ(127.0)", is_user=True, post_id=p2_id)

            # Board has 3 distinct active fighters (oo-211-1, oo-118-2, oo-175-3)
            f1_op = dc_db.get_agent_feed(conn, sid, "oo-211-1", post_id=p1_id)
            f1_mid = dc_db.get_agent_feed(conn, sid, "oo-118-2", post_id=p1_id)
            f2_heavy = dc_db.get_agent_feed(conn, sid, "oo-175-3", post_id=p2_id)

            self.assertEqual(f1_op["post_active_fighters"], 2)
            self.assertEqual(f1_op["board_active_fighters"], 3)
            self.assertEqual(f2_heavy["post_active_fighters"], 2)
            self.assertEqual(f2_heavy["board_active_fighters"], 3)

            self.assertEqual(f1_op["caller"]["max_active_posts"], 1)
            self.assertEqual(f1_op["caller"]["active_post_ids"], [p1_id])
            self.assertEqual(f1_mid["caller"]["active_post_count"], 2)
            self.assertIn("2개 글", f1_mid["caller"]["roaming_hint"])
            self.assertEqual(f2_heavy["caller"]["max_active_posts"], 3)
            self.assertIn("다중 글", f2_heavy["caller"]["roaming_hint"])

            # Cross-post activity shows Post #2 comments inside Post #1 feed, completely user-blinded
            cross = f1_op["cross_post_activity"]
            self.assertTrue(any(item["post_id"] == p2_id and "Q4" in item["snippet"] for item in cross))
            cross_dump = json.dumps(cross, ensure_ascii=False)
            for forbidden in ('"is_user"', "user:", "127.0"):
                self.assertNotIn(forbidden, cross_dump)

            pub1 = dc_db.get_public_state(conn, sid, post_id=p1_id)
            self.assertEqual(pub1["stats"]["post_active_fighters"], 2)
            self.assertEqual(pub1["stats"]["board_active_fighters"], 3)
            self.assertEqual(pub1["posts"][0]["active_fighters"], 2)
            self.assertEqual(pub1["posts"][1]["active_fighters"], 2)
        finally:
            conn.close()

    def test_wakeup_rotation_queue_and_concurrency_slots(self) -> None:
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sess = dc_db.new_session(conn, "테스트", "로테이션 떡밥", title="로테이션 테스트", body="본문")
            sid = sess["session_id"]
            dc_db.update_session_settings(conn, sid, max_concurrent_active=2)
            dc_db.register_agent(conn, sid, "oo-211-1", "ㅇㅇ(211.1)", role="op", secret_prompt="a")
            dc_db.register_agent(conn, sid, "oo-118-2", "ㅇㅇ(118.2)", role="commenter", secret_prompt="b")
            dc_db.register_agent(conn, sid, "oo-175-3", "ㅇㅇ(175.3)", role="commenter", secret_prompt="c")
            conn.execute(
                "UPDATE agents SET joined_at = datetime('now', 'localtime', '-15 minutes') WHERE session_id = ? AND agent_id = 'oo-175-3'",
                (sid,),
            )
            conn.commit()

            # oo-211-1 wakes (in_flight=1, slots=1): longest-idle oo-175-3 must be queued first
            f1 = dc_db.get_agent_feed(conn, sid, "oo-211-1", last_n=5)
            self.assertEqual(f1["available_wakeup_slots"], 1)
            self.assertEqual(f1["wakeup_queue"][0]["agent_id"], "oo-175-3")
            self.assertEqual(f1["recommended_wakeups"], ["oo-175-3"])

            # oo-175-3 wakes too (in_flight=2 == max_concurrent_active): slots drop to 0
            f2 = dc_db.get_agent_feed(conn, sid, "oo-175-3", last_n=5)
            self.assertEqual(f2["available_wakeup_slots"], 0)
            self.assertEqual(f2["recommended_wakeups"], [])

            # Expanding concurrency lets oo-118-2 enter the queue immediately while skipping in-flight oo-175-3
            dc_db.update_session_settings(conn, sid, max_concurrent_active=4)
            f3 = dc_db.get_agent_feed(conn, sid, "oo-211-1", last_n=5)
            self.assertEqual(f3["available_wakeup_slots"], 2)
            self.assertIn("oo-118-2", f3["recommended_wakeups"])
            self.assertNotIn("oo-175-3", f3["recommended_wakeups"])

            hs = dc_db.get_host_status(conn, sid)
            self.assertIn("wakeup_queue", hs)
            self.assertIn("recommended_wakeups", hs)
            self.assertIn("available_wakeup_slots", hs)
            self.assertIn("wakeup_rule", hs)
        finally:
            conn.close()


class TestDCGalleryHTTPHandlers(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "http_gallery.db"
        dc_db.init_db(self.db_path)
        conn = dc_db.connect_db(self.db_path)
        try:
            sess = dc_db.new_session(conn, "개발자", "테스트 떡밥", title="웹 뷰어 테스트", body="본문 내용", gaechu_threshold=1)
            self.sid = sess["session_id"]
            dc_db.register_agent(conn, self.sid, "oo-211-9", "ㅇㅇ(211.9)", role="op", secret_prompt="HIDDEN_PROMPT_TEST")
            dc_db.register_agent(conn, self.sid, "round-host", "주딱", role="host", secret_prompt="HOST_PROMPT")
        finally:
            conn.close()
        self.server = _FakeServer(self.db_path, self.sid)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_static_assets_traversal_guard_user_actions_and_dials(self) -> None:
        code, hdrs, raw = _dispatch_http(self.server, "GET", "/")
        html = raw.decode("utf-8")
        self.assertEqual(code, 200)
        self.assertIn("text/html", hdrs.get("Content-Type", ""))
        for required_id in ("btn-post-up", "btn-spawn-request", "btn-server-shutdown", "my-ip-pill", "board-posts-pager", "board-posts-sort"):
            self.assertIn(required_id, html)

        self.assertIn(b"--dc-navy", _dispatch_http(self.server, "GET", "/static/style.css")[2])
        app_js = _dispatch_http(self.server, "GET", "/static/app.js")[2]
        self.assertIn(b"EventSource", app_js)
        self.assertIn(b"BOARD_POSTS_PAGE_SIZE", app_js)
        self.assertIn(b"sortBoardPosts", app_js)
        self.assertIn(b"dc_gallery_post_sort", app_js)
        self.assertEqual(_dispatch_http(self.server, "GET", "/static/../../SKILL.md")[0], 404)

        code, _, c_raw = _dispatch_http(self.server, "POST", "/api/user/comment", payload={"body": "유저 참전", "nick": "ㅇㅇ(127.99)"})
        self.assertEqual(code, 200)
        cid = json.loads(c_raw)["data"]["comment_id"]

        code, _, v_raw = _dispatch_http(self.server, "POST", "/api/user/vote", payload={"target_type": "post", "target_id": 0, "vote_type": "up", "nick": "ㅇㅇ(127.99)"})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(v_raw)["data"]["is_gaechu"])

        self.assertEqual(_dispatch_http(self.server, "POST", "/api/user/report", payload={"comment_id": cid, "reason": "신고", "nick": "ㅇㅇ(127.99)"})[0], 200)
        self.assertEqual(_dispatch_http(self.server, "POST", "/api/user/control", payload={"action": "spawn_request", "note": "투입"})[0], 200)
        # Human comments bypass AI length cap
        self.assertEqual(_dispatch_http(self.server, "POST", "/api/user/comment", payload={"body": "유" * 260, "nick": "ㅇㅇ(127.99)"})[0], 200)

        code, _, s_raw = _dispatch_http(self.server, "GET", "/api/state")
        self.assertEqual(code, 200)
        text = s_raw.decode("utf-8")
        self.assertNotIn("HIDDEN_PROMPT_TEST", text)
        state = json.loads(text)["data"]
        self.assertTrue(state["viewer"]["is_localhost"])
        self.assertEqual(state["viewer"]["bind_url"], "http://0.0.0.0:8765")
        self.assertEqual(state["stats"]["comment_count"], 2)
        self.assertEqual(state["stats"]["pending_reports"], 1)

        code, _, a_raw = _dispatch_http(self.server, "POST", "/api/admin/settings", payload={"comment_delay_sec": 9, "max_comment_chars": 120, "paused": True, "allow_multi_post": True})
        self.assertEqual(code, 200)
        adm = json.loads(a_raw)["data"]["settings"]
        self.assertEqual((adm["comment_delay_sec"], adm["max_comment_chars"], adm["paused"], adm["allow_multi_post"]), (9, 120, True, True))

        # Localhost default nick must not leak 127.0
        self.assertNotIn("127.", state["viewer"]["default_nick"])

        # User creates Post #2 and switches via ?post_id=
        code, _, np_raw = _dispatch_http(self.server, "POST", "/api/user/post", payload={"title": "두번째 글", "body": "새 떡밥 본문"})
        self.assertEqual(code, 200)
        p2_id = json.loads(np_raw)["data"]["post_id"]
        code, _, s2_raw = _dispatch_http(self.server, "GET", f"/api/state?post_id={p2_id}")
        self.assertEqual(code, 200)
        s2 = json.loads(s2_raw)["data"]
        self.assertEqual(s2["session"]["title"], "두번째 글")
        self.assertEqual(len(s2["posts"]), 2)
        self.assertEqual(len(s2["comments"]), 0)
        self.assertIn("board_vitality", s2)
        self.assertIn("post_vitality", s2)
        self.assertIn("post_active_fighters", s2["stats"])
        self.assertIn("board_active_fighters", s2["stats"])
        self.assertIn("active_fighters", s2["posts"][0])

    def test_external_visitor_cookies_anti_spoofing_ban_and_localhost_guards(self) -> None:
        ext_hdrs = {"X-Forwarded-For": "203.0.113.42"}
        code, h1, r1 = _dispatch_http(self.server, "GET", "/api/state", headers=ext_hdrs, client_ip="203.0.113.42")
        self.assertEqual(code, 200)
        v1 = json.loads(r1)["data"]["viewer"]
        self.assertFalse(v1["is_localhost"])
        self.assertTrue(v1["locked_nick"])
        self.assertEqual(v1["bind_url"], "")
        self.assertTrue(v1["agent_id"].startswith("oo-"))
        set_cookie_1 = h1.get("Set-Cookie", "")
        self.assertIn("dc_visitor=", set_cookie_1)
        self.assertIn("HttpOnly", set_cookie_1)
        v1_cookie = set_cookie_1.split(";", 1)[0]

        _, _, r1_rep = _dispatch_http(self.server, "GET", "/api/state", headers={**ext_hdrs, "Cookie": v1_cookie}, client_ip="203.0.113.42")
        self.assertEqual(json.loads(r1_rep)["data"]["viewer"]["agent_id"], v1["agent_id"])

        _, h2, r2 = _dispatch_http(self.server, "GET", "/api/state", headers=ext_hdrs, client_ip="203.0.113.42")
        v2 = json.loads(r2)["data"]["viewer"]
        self.assertNotEqual(v2["agent_id"], v1["agent_id"])
        v2_cookie = h2.get("Set-Cookie", "").split(";", 1)[0]

        # Spoofed nick must be ignored in favor of assigned profile
        code, _, spoof = _dispatch_http(
            self.server, "POST", "/api/user/comment",
            payload={"body": "외부 참전", "nick": "주딱"},
            headers={**ext_hdrs, "Cookie": v1_cookie},
            client_ip="203.0.113.42",
        )
        self.assertEqual(code, 200)
        spoof_data = json.loads(spoof)["data"]
        self.assertEqual((spoof_data["agent_id"], spoof_data["display_nick"]), (v1["agent_id"], v1["display_nick"]))

        conn = dc_db.connect_db(self.db_path)
        try:
            handles = {h["agent_id"] for h in dc_db.get_agent_feed(conn, self.sid, "oo-211-9")["active_handles"]}
            self.assertNotIn(v1["agent_id"], handles)
            self.assertNotIn(v2["agent_id"], handles)
            st = dc_db.get_public_state(conn, self.sid)["stats"]
            self.assertEqual((st["active_fighters"], st["active_visitors"]), (1, 2))
            dc_db.mod_action(conn, self.sid, "round-host", "ban", "분탕 차단", target_agent_id=v1["agent_id"])
        finally:
            conn.close()

        self.assertEqual(
            _dispatch_http(self.server, "POST", "/api/user/comment", payload={"body": "차단 후"}, headers={**ext_hdrs, "Cookie": v1_cookie}, client_ip="203.0.113.42")[0],
            400,
        )
        self.assertEqual(
            _dispatch_http(self.server, "POST", "/api/user/comment", payload={"body": "정상 유동"}, headers={**ext_hdrs, "Cookie": v2_cookie}, client_ip="203.0.113.42")[0],
            200,
        )

        # Admin/control/shutdown endpoints MUST deny external/proxied callers
        for path, body in (
            ("/api/admin/settings", {"comment_delay_sec": 0}),
            ("/api/user/control", {"action": "stop_request"}),
            ("/api/admin/shutdown", {}),
        ):
            self.assertEqual(
                _dispatch_http(self.server, "POST", path, payload=body, headers=ext_hdrs, client_ip="127.0.0.1")[0],
                403,
            )
        self.assertFalse(self.server.shutdown_called)

        # Localhost shutdown succeeds and triggers server.shutdown()
        code, _, sh_raw = _dispatch_http(self.server, "POST", "/api/admin/shutdown", payload={})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(sh_raw)["data"]["shutting_down"])
        self.server.stop_event.wait(timeout=2)
        self.assertTrue(self.server.shutdown_called)

    def test_port_in_use_exits_98_deterministically(self) -> None:
        self.assertTrue(dc_server._is_port_in_use_error(OSError(errno.EADDRINUSE, "in use")))
        win_err = OSError(10048, "in use")
        self.assertTrue(dc_server._is_port_in_use_error(win_err))

        buf = io.StringIO()
        with patch.object(sys, "argv", ["dc_server.py", "--db", str(self.db_path), "--port", "8765"]), \
                patch.object(dc_server, "GalleryHTTPServer", side_effect=OSError(errno.EADDRINUSE, "in use")), \
                patch.object(sys, "stdout", buf):
            with self.assertRaises(SystemExit) as ctx:
                dc_server.main()
        self.assertEqual(ctx.exception.code, 98)
        payload = json.loads(buf.getvalue().strip())
        self.assertEqual((payload["error"], payload["port"]), ("PORT_IN_USE", 8765))

    @unittest.skipUnless(_can_bind_loopback(), "loopback sockets restricted in this environment")
    def test_live_loopback_sse_and_shutdown(self) -> None:
        srv = GalleryHTTPServer(("127.0.0.1", 0), db_path=self.db_path, session_id=self.sid)
        port = srv.server_port
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        err_buf = io.StringIO()
        thread.start()
        try:
            # Benign client disconnect errors must produce zero stderr noise
            with patch.object(sys, "stderr", err_buf):
                try:
                    raise ConnectionAbortedError(10053, "aborted by client")
                except ConnectionAbortedError:
                    srv.handle_error(None, ("127.0.0.1", 12345))
                self.assertEqual(err_buf.getvalue(), "")

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stream", timeout=5) as stream:
                    self.assertIn("text/event-stream", stream.headers.get("Content-Type", ""))
                    chunk = b""
                    for _ in range(3):
                        line = stream.readline()
                        chunk += line
                        if line.startswith(b"data:"):
                            break
                    joined = chunk.decode("utf-8")
                    self.assertIn("event: state", joined)
                    self.assertNotIn("HIDDEN_PROMPT_TEST", joined)

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/admin/shutdown",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                thread.join(timeout=5)
                self.assertFalse(thread.is_alive())
            self.assertNotIn("ConnectionAbortedError", err_buf.getvalue())

            # Non-disconnect application exceptions must still be reported
            app_err_buf = io.StringIO()
            with patch.object(sys, "stderr", app_err_buf):
                try:
                    raise RuntimeError("REAL_SERVER_BUG")
                except RuntimeError:
                    srv.handle_error(None, ("127.0.0.1", 12345))
            self.assertIn("REAL_SERVER_BUG", app_err_buf.getvalue())
        finally:
            if thread.is_alive():
                srv.shutdown()
                thread.join(timeout=5)
            srv.server_close()


def _run_main() -> int:
    argv = list(sys.argv)
    use_cache = "--cached" in argv
    clear_cache = "--clear-cache" in argv
    filtered = [a for a in argv if a not in ("--cached", "--clear-cache")]
    cache_file = Path(tempfile.gettempdir()) / "dc-gallery-dogfight" / "test-cache.json"

    if use_cache:
        digest = _skill_input_digest()
        if not clear_cache and cache_file.is_file():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("digest") == digest and cached.get("passed") is True:
                    print(f"[CACHED PASS] test_dc_gallery ({digest[:12]})")
                    return 0
            except Exception:
                pass
        program = unittest.main(argv=filtered, exit=False)
        ok = program.result.wasSuccessful()
        if ok:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(
                json.dumps(
                    {
                        "digest": digest,
                        "passed": True,
                        "cached_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        else:
            cache_file.unlink(missing_ok=True)
        return 0 if ok else 1

    program = unittest.main(argv=filtered, exit=False)
    return 0 if program.result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_run_main())
