"""Self-contained Stage 1 + Stage 2 test suite for untrustable-agent-dogfight-dcinside."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import dc_db  # noqa: E402
from dc_server import GalleryHTTPServer  # noqa: E402


def run_cli(cwd: Path, *args: str) -> tuple[int, dict]:
    cmd = [sys.executable, str(SCRIPTS_DIR / "dc_cli.py"), *args]
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", check=False)
    payload = json.loads(proc.stdout.strip())
    return proc.returncode, payload


class TestDCGalleryCLIAndPortability(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cwd = Path(self._tmp.name)
        self.db_path = self.cwd / "test_gallery.db"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_new_db_uses_temp_dir_and_leaves_skill_dir_clean(self) -> None:
        rc, out = run_cli(
            self.cwd,
            "new-session",
            "--new-db",
            "--gallery-name", "개발자",
            "--topic", "포터블 테스트",
        )
        self.assertEqual(rc, 0)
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
                p = Path(str(db_path) + suffix)
                if p.exists():
                    p.unlink(missing_ok=True)

    def test_portability_no_hardcoded_paths_or_broken_links(self) -> None:
        home_path_re = re.compile(r"(?:" + r"C:" + r"\\Users\\|/Users/|/home/[a-zA-Z0-9._-]+/)", re.IGNORECASE)
        forbidden_tokens = [
            "../untrustable-agents-dogfight",
            "scratch\\dc-gallery",
            "scratch/dc-gallery",
        ]
        self_path = Path(__file__).resolve()
        for path in SKILL_ROOT.rglob("*"):
            if not path.is_file() or path.resolve() == self_path:
                continue
            if path.suffix.lower() not in (".md", ".py", ".html", ".css", ".js"):
                continue
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(home_path_re.search(text), f"Hardcoded local user path found in {path}")
            for token in forbidden_tokens:
                self.assertNotIn(token, text, f"Hardcoded token {token!r} found in {path}")

        # Verify every relative markdown link in SKILL.md and references/*.md resolves
        md_files = [SKILL_ROOT / "SKILL.md", *(SKILL_ROOT / "references").glob("*.md")]
        link_re = re.compile(r"\[[^\]]+\]\((\./[^)#]+)\)")
        for md in md_files:
            content = md.read_text(encoding="utf-8")
            for rel in link_re.findall(content):
                target = (md.parent / rel).resolve()
                self.assertTrue(target.exists(), f"Broken relative link {rel} in {md}")

    def test_burn_after_reading_and_blind_feed_from_neutral_cwd(self) -> None:
        rc, out = run_cli(
            self.cwd,
            "new-session",
            "--db", str(self.db_path),
            "--gallery-name", "개발자",
            "--topic", "자바 vs 코틀린",
            "--gaechu-threshold", "2",
        )
        self.assertEqual(rc, 0)
        sid = out["data"]["session_id"]

        seen_ips = set()
        for _ in range(5):
            rc, ip = run_cli(self.cwd, "gen-ip", "--db", str(self.db_path), "--session", str(sid))
            self.assertEqual(rc, 0)
            self.assertNotIn(ip["data"]["agent_id"], seen_ips)
            self.assertTrue(ip["data"]["display_nick"].startswith("ㅇㅇ("))
            seen_ips.add(ip["data"]["agent_id"])

        ids = list(seen_ips)
        op_id, other_id = ids[0], ids[1]
        secret_token = "ULTRA_SECRET_STANCE_TOKEN_9876"

        rc, _ = run_cli(
            self.cwd, "register-agent", "--db", str(self.db_path), "--session", str(sid),
            "--agent-id", op_id, "--nick", "ㅇㅇ(211.10)", "--role", "op",
            "--archetype", "berserker", "--stance-label", "SECRET_CAMP_ALPHA",
            "--prompt", secret_token,
        )
        self.assertEqual(rc, 0)
        rc, _ = run_cli(
            self.cwd, "register-agent", "--db", str(self.db_path), "--session", str(sid),
            "--agent-id", other_id, "--nick", "ㅇㅇ(118.22)", "--role", "commenter",
            "--archetype", "troll", "--stance-label", "SECRET_CAMP_BETA",
            "--prompt", "ANOTHER_SECRET_XYZ",
        )
        self.assertEqual(rc, 0)

        rc, init1 = run_cli(self.cwd, "init", "--db", str(self.db_path), "--session", str(sid), "--agent", op_id)
        self.assertEqual(rc, 0)
        self.assertFalse(init1["data"]["already_claimed"])
        self.assertEqual(init1["data"]["secret_prompt"], secret_token)

        rc, init2 = run_cli(self.cwd, "init", "--db", str(self.db_path), "--session", str(sid), "--agent", op_id)
        self.assertEqual(rc, 0)
        self.assertTrue(init2["data"]["already_claimed"])
        self.assertIsNone(init2["data"]["secret_prompt"])

        rc, _ = run_cli(
            self.cwd, "set-post", "--db", str(self.db_path), "--session", str(sid), "--agent", op_id,
            "--title", "아직도 자바 쓰는 흑우 있노?", "--body", "ㄹㅇ 2026년에 왜 씀?",
        )
        self.assertEqual(rc, 0)
        rc, feed = run_cli(self.cwd, "feed", "--db", str(self.db_path), "--session", str(sid), "--agent", other_id, "--last", "10")
        self.assertEqual(rc, 0)
        dumped = json.dumps(feed, ensure_ascii=False)
        for leak in (secret_token, "ANOTHER_SECRET_XYZ", "SECRET_CAMP_ALPHA", "SECRET_CAMP_BETA", "berserker", "troll"):
            self.assertNotIn(leak, dumped)

    def test_votes_reports_moderation_retire_and_end(self) -> None:
        rc, out = run_cli(
            self.cwd, "new-session", "--db", str(self.db_path),
            "--gallery-name", "프로그래밍", "--topic", "스칼라 논쟁", "--gaechu-threshold", "2",
        )
        self.assertEqual(rc, 0)
        sid = out["data"]["session_id"]

        for aid, nick, role in (
            ("round-host", "주딱", "host"),
            ("oo-211-1", "ㅇㅇ(211.1)", "op"),
            ("oo-175-2", "ㅇㅇ(175.2)", "commenter"),
            ("oo-118-3", "ㅇㅇ(118.3)", "commenter"),
        ):
            rc, _ = run_cli(
                self.cwd, "register-agent", "--db", str(self.db_path), "--session", str(sid),
                "--agent-id", aid, "--nick", nick, "--role", role, "--prompt", f"p-{aid}",
            )
            self.assertEqual(rc, 0)

        run_cli(self.cwd, "set-post", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-211-1", "--title", "제목", "--body", "본문")
        rc, c1 = run_cli(self.cwd, "comment", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-175-2", "--body", "첫 댓글임")
        self.assertEqual(rc, 0)
        c1_id = c1["data"]["comment_id"]

        rc, c2 = run_cli(
            self.cwd, "comment", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-118-3",
            "--body", "대댓글로 긁기", "--reply-to", str(c1_id),
        )
        self.assertEqual(rc, 0)
        c2_id = c2["data"]["comment_id"]
        self.assertEqual(c2["data"]["parent_id"], c1_id)

        _, v1 = run_cli(self.cwd, "vote", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-175-2", "--target", "post", "--type", "up")
        self.assertFalse(v1["data"]["is_gaechu"])
        _, v1_dup = run_cli(self.cwd, "vote", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-175-2", "--target", "post", "--type", "down")
        self.assertTrue(v1_dup["data"]["already_voted"])
        self.assertEqual(v1_dup["data"]["up"], 1)
        self.assertEqual(v1_dup["data"]["down"], 0)
        _, v2 = run_cli(self.cwd, "vote", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-118-3", "--target", "post", "--type", "up")
        self.assertTrue(v2["data"]["is_gaechu"])

        _, r1 = run_cli(self.cwd, "report", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-211-1", "--comment-id", str(c1_id), "--reason", "그냥 꼴보기 싫음")
        rc, hs = run_cli(self.cwd, "host-status", "--db", str(self.db_path), "--session", str(sid))
        self.assertEqual(rc, 0)
        self.assertEqual(len(hs["data"]["pending_reports"]), 1)

        rc, _ = run_cli(
            self.cwd, "mod-act", "--db", str(self.db_path), "--session", str(sid), "--host", "round-host",
            "--action", "dismiss", "--report-id", str(r1["data"]["report_id"]), "--note", "기각함",
        )
        self.assertEqual(rc, 0)

        _, r2 = run_cli(self.cwd, "report", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-211-1", "--comment-id", str(c2_id), "--reason", "도배 분탕")
        rc, _ = run_cli(
            self.cwd, "mod-act", "--db", str(self.db_path), "--session", str(sid), "--host", "round-host",
            "--action", "ban", "--report-id", str(r2["data"]["report_id"]), "--note", "30일 차단",
        )
        self.assertEqual(rc, 0)

        rc, err = run_cli(self.cwd, "comment", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-118-3", "--body", "탈옥 댓글")
        self.assertNotEqual(rc, 0)
        self.assertFalse(err["ok"])
        rc, _ = run_cli(self.cwd, "vote", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-118-3", "--target", "comment", "--target-id", str(c1_id), "--type", "down")
        self.assertNotEqual(rc, 0)
        rc, _ = run_cli(self.cwd, "report", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-118-3", "--comment-id", str(c1_id), "--reason", "역신고")
        self.assertNotEqual(rc, 0)

        _, feed = run_cli(self.cwd, "feed", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-211-1", "--last", "10")
        c2_feed = [c for c in feed["data"]["comments"] if c["id"] == c2_id][0]
        self.assertEqual(c2_feed["status"], "deleted")
        self.assertIn("완장에 의해 삭제된 댓글입니다", c2_feed["body"])

        rc, _ = run_cli(self.cwd, "retire", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-175-2", "--reason", "떡밥 식음", "--bored")
        self.assertEqual(rc, 0)
        _, hs = run_cli(self.cwd, "host-status", "--db", str(self.db_path), "--session", str(sid))
        self.assertEqual(hs["data"]["bored_retired_count"], 1)
        self.assertEqual(hs["data"]["banned_count"], 1)

        rc, _ = run_cli(self.cwd, "end-session", "--db", str(self.db_path), "--session", str(sid), "--reason", "흥미 소진")
        self.assertEqual(rc, 0)
        rc, _ = run_cli(self.cwd, "comment", "--db", str(self.db_path), "--session", str(sid), "--agent", "oo-211-1", "--body", "뒷북")
        self.assertNotEqual(rc, 0)

    def test_comment_length_cap_and_dials_and_legacy_migration(self) -> None:
        # Simulate an older sessions table missing the 6 new dial columns
        conn = sqlite3.connect(str(self.db_path))
        conn.execute(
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
        conn.execute(
            "INSERT INTO sessions (gallery_name, topic, created_at) VALUES ('개발자', '마이그레이션', '2026-12-27 12:00:00')"
        )
        conn.commit()
        conn.close()

        # init_db must migrate missing columns cleanly without losing row
        dc_db.init_db(self.db_path)
        rc, _ = run_cli(
            self.cwd, "register-agent", "--db", str(self.db_path), "--session", "1",
            "--agent-id", "oo-211-50", "--nick", "ㅇㅇ(211.50)", "--role", "commenter", "--prompt", "p",
        )
        self.assertEqual(rc, 0)

        # Default cap = 220 chars rejects overly long AI comment
        rc, err = run_cli(
            self.cwd, "comment", "--db", str(self.db_path), "--session", "1",
            "--agent", "oo-211-50", "--body", "가" * 240,
        )
        self.assertNotEqual(rc, 0)
        self.assertIn("너무 깁니다", err["error"])

        # Short DC comment succeeds
        rc, ok = run_cli(
            self.cwd, "comment", "--db", str(self.db_path), "--session", "1",
            "--agent", "oo-211-50", "--body", "짧게 패면 됨ㅋㅋ",
        )
        self.assertEqual(rc, 0)
        self.assertTrue(ok["ok"])

        # Live dial update via CLI propagates to feed and host-status
        rc, st = run_cli(
            self.cwd, "set-settings", "--db", str(self.db_path), "--session", "1",
            "--comment-delay", "12", "--spawn-cooldown", "30", "--target-pool", "4",
            "--auto-recruit", "off", "--paused", "on", "--max-chars", "90",
        )
        self.assertEqual(rc, 0)
        self.assertEqual(st["data"]["settings"]["comment_delay_sec"], 12)
        self.assertEqual(st["data"]["settings"]["max_comment_chars"], 90)
        self.assertTrue(st["data"]["settings"]["paused"])
        self.assertFalse(st["data"]["settings"]["auto_recruit"])

        rc, feed = run_cli(self.cwd, "feed", "--db", str(self.db_path), "--session", "1", "--agent", "oo-211-50", "--last", "5")
        self.assertEqual(rc, 0)
        self.assertEqual(feed["data"]["settings"]["max_comment_chars"], 90)
        self.assertIn("90자", feed["data"]["length_rule"])

        rc, err2 = run_cli(
            self.cwd, "comment", "--db", str(self.db_path), "--session", "1",
            "--agent", "oo-211-50", "--body", "나" * 100,
        )
        self.assertNotEqual(rc, 0)
        self.assertIn("90자", err2["error"])


class TestDCGalleryServerAndSSE(unittest.TestCase):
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

        self.server = GalleryHTTPServer(("127.0.0.1", 0), db_path=self.db_path, session_id=self.sid)
        self.port = self.server.server_port
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self._tmp.cleanup()

    def _get(self, path: str) -> tuple[int, str, str]:
        with urllib.request.urlopen(f"{self.base}{path}", timeout=5) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8")

    def _post(self, path: str, payload: dict) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_ui_assets_traversal_guard_user_endpoints_and_sse(self) -> None:
        status, ctype, html = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("btn-post-up", html)
        self.assertIn("btn-spawn-request", html)
        self.assertIn("btn-server-shutdown", html)

        status, _, css = self._get("/static/style.css")
        self.assertEqual(status, 200)
        self.assertIn("--dc-navy", css)

        status, _, js = self._get("/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn("EventSource", js)

        # Path traversal MUST be blocked with 404
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/static/../../SKILL.md")
        self.assertEqual(ctx.exception.code, 404)

        c_res = self._post("/api/user/comment", {"body": "유저 참전 댓글", "nick": "ㅇㅇ(127.99)"})
        self.assertTrue(c_res["ok"])
        cid = c_res["data"]["comment_id"]

        v_res = self._post("/api/user/vote", {"target_type": "post", "target_id": 0, "vote_type": "up", "nick": "ㅇㅇ(127.99)"})
        self.assertTrue(v_res["data"]["is_gaechu"])

        r_res = self._post("/api/user/report", {"comment_id": cid, "reason": "테스트 신고", "nick": "ㅇㅇ(127.99)"})
        self.assertTrue(r_res["ok"])

        ctrl = self._post("/api/user/control", {"action": "spawn_request", "note": "파이썬 파 투입"})
        self.assertTrue(ctrl["ok"])

        _, _, raw_state = self._get("/api/state")
        self.assertNotIn("HIDDEN_PROMPT_TEST", raw_state)
        state = json.loads(raw_state)["data"]
        self.assertTrue(state["session"]["is_gaechu"])
        self.assertTrue(state["viewer"]["is_localhost"])
        self.assertEqual(state["viewer"]["bind_url"], f"http://127.0.0.1:{self.port}")
        self.assertEqual(state["stats"]["comment_count"], 1)
        self.assertEqual(state["stats"]["pending_reports"], 1)

        # Human comments are never blocked by AI length cap
        long_user = self._post("/api/user/comment", {"body": "유" * 250, "nick": "ㅇㅇ(127.99)"})
        self.assertTrue(long_user["ok"])

        # Localhost admin speed/length dial update works
        adm = self._post("/api/admin/settings", {"comment_delay_sec": 9, "max_comment_chars": 120, "paused": True})
        self.assertTrue(adm["ok"])
        self.assertEqual(adm["data"]["settings"]["comment_delay_sec"], 9)
        self.assertEqual(adm["data"]["settings"]["max_comment_chars"], 120)
        self.assertTrue(adm["data"]["settings"]["paused"])

        # External/proxied visitors MUST get unique cookie-backed oo(IP) profiles,
        # anti-spoofing, AI-handle isolation, ban enforcement, and clean 403s on admin routes.
        def _ext_request(method: str, path: str, payload: dict | None = None, cookie: str | None = None) -> tuple[int, dict, str]:
            headers = {"X-Forwarded-For": "203.0.113.42"}
            data = None
            if payload is not None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            if cookie:
                headers["Cookie"] = cookie
            req = urllib.request.Request(f"{self.base}{path}", data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=5) as resp:
                set_cookie = resp.headers.get("Set-Cookie", "")
                return resp.status, json.loads(resp.read().decode("utf-8")), set_cookie

        _, v1_resp, v1_set_cookie = _ext_request("GET", "/api/state")
        v1_viewer = v1_resp["data"]["viewer"]
        self.assertFalse(v1_viewer["is_localhost"])
        self.assertTrue(v1_viewer["locked_nick"])
        self.assertTrue(v1_viewer["agent_id"].startswith("oo-"))
        self.assertTrue(v1_viewer["display_nick"].startswith("ㅇㅇ("))
        self.assertEqual(v1_viewer["bind_url"], "")
        self.assertIn("dc_visitor=", v1_set_cookie)
        self.assertIn("HttpOnly", v1_set_cookie)
        v1_cookie = v1_set_cookie.split(";", 1)[0]

        # Repeat request with same cookie keeps exact same visitor identity
        _, v1_repeat, _ = _ext_request("GET", "/api/state", cookie=v1_cookie)
        self.assertEqual(v1_repeat["data"]["viewer"]["agent_id"], v1_viewer["agent_id"])
        self.assertEqual(v1_repeat["data"]["viewer"]["display_nick"], v1_viewer["display_nick"])

        # Second external client without cookie gets a distinct ㅇㅇ(IP) profile
        _, v2_resp, v2_set_cookie = _ext_request("GET", "/api/state")
        v2_viewer = v2_resp["data"]["viewer"]
        self.assertNotEqual(v2_viewer["agent_id"], v1_viewer["agent_id"])
        self.assertNotEqual(v2_viewer["display_nick"], v1_viewer["display_nick"])
        v2_cookie = v2_set_cookie.split(";", 1)[0]

        # Spoofed nick on POST must be ignored in favor of assigned profile
        _, spoof_c, _ = _ext_request(
            "POST", "/api/user/comment",
            payload={"body": "외부 유동 참전", "nick": "주딱"},
            cookie=v1_cookie,
        )
        self.assertTrue(spoof_c["ok"])
        self.assertEqual(spoof_c["data"]["agent_id"], v1_viewer["agent_id"])
        self.assertEqual(spoof_c["data"]["display_nick"], v1_viewer["display_nick"])

        # External visitors MUST NOT appear in AI active_handles or inflate active_fighters
        conn = dc_db.connect_db(self.db_path)
        try:
            ai_feed = dc_db.get_agent_feed(conn, self.sid, "oo-211-9", last_n=10)
            handle_ids = {h["agent_id"] for h in ai_feed["active_handles"]}
            self.assertNotIn(v1_viewer["agent_id"], handle_ids)
            self.assertNotIn(v2_viewer["agent_id"], handle_ids)

            pub_state = dc_db.get_public_state(conn, self.sid)
            self.assertEqual(pub_state["stats"]["active_fighters"], 1)
            self.assertEqual(pub_state["stats"]["active_visitors"], 2)

            # Banning visitor 1 blocks their next POST while visitor 2 can still post
            dc_db.mod_action(
                conn, self.sid, host_id="round-host", action="ban",
                note="분탕 차단", target_agent_id=v1_viewer["agent_id"],
            )
        finally:
            conn.close()

        with self.assertRaises(urllib.error.HTTPError) as ban_ctx:
            _ext_request("POST", "/api/user/comment", payload={"body": "차단 후 댓글"}, cookie=v1_cookie)
        self.assertEqual(ban_ctx.exception.code, 400)
        ban_ctx.exception.close()

        _, v2_c, _ = _ext_request("POST", "/api/user/comment", payload={"body": "다른 유동은 정상"}, cookie=v2_cookie)
        self.assertTrue(v2_c["ok"])

        for forbidden_path, body in (
            ("/api/admin/settings", {"comment_delay_sec": 0}),
            ("/api/user/control", {"action": "stop_request"}),
            ("/api/admin/shutdown", {}),
        ):
            req = urllib.request.Request(
                f"{self.base}{forbidden_path}",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Forwarded-For": "203.0.113.42"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
            ctx.exception.read()
            ctx.exception.close()

        # Port-conflict policy: dc_server.py must exit 98 with PORT_IN_USE JSON
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "dc_server.py"), "--db", str(self.db_path), "--host", "127.0.0.1", "--port", str(self.port)],
            capture_output=True, text=True, encoding="utf-8", check=False, timeout=5,
        )
        self.assertEqual(proc.returncode, 98)
        err_json = json.loads(proc.stdout.strip())
        self.assertEqual(err_json["error"], "PORT_IN_USE")
        self.assertEqual(err_json["port"], self.port)

        with urllib.request.urlopen(f"{self.base}/api/stream", timeout=5) as stream:
            self.assertIn("text/event-stream", stream.headers.get("Content-Type", ""))
            lines = []
            for _ in range(3):
                line = stream.readline().decode("utf-8")
                lines.append(line)
                if line.startswith("data:"):
                    break
            joined = "".join(lines)
            self.assertIn("event: state", joined)
            self.assertIn("웹 뷰어 테스트", joined)
            self.assertNotIn("HIDDEN_PROMPT_TEST", joined)

    def test_localhost_shutdown_endpoint_stops_server(self) -> None:
        srv = GalleryHTTPServer(("0.0.0.0", 0), db_path=self.db_path, session_id=self.sid)
        port = srv.server_port
        self.assertEqual(srv.bind_url(), f"http://0.0.0.0:{port}")
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            ext_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/admin/shutdown",
                data=b"{}",
                headers={"Content-Type": "application/json", "X-Forwarded-For": "203.0.113.9"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(ext_req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
            ctx.exception.read()
            ctx.exception.close()
            self.assertTrue(thread.is_alive())

            local_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/admin/shutdown",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(local_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(payload["ok"])
                self.assertTrue(payload["data"]["shutting_down"])

            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
        finally:
            if thread.is_alive():
                srv.shutdown()
                thread.join(timeout=5)
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
