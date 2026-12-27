"""Zero-dependency HTTP + SSE live viewer server for the DCInside Live Gallery Dogfight.

Features:
- Fixed default port 8765 (never silently swaps ports on conflict; exits 98 with JSON error).
- Open bind on 0.0.0.0 (default) for external access on all interfaces.
- Strict localhost-only enforcement for admin/control/shutdown endpoints (/api/admin/settings, /api/user/control, /api/admin/shutdown).
- Persistent unique ㅇㅇ(IP) profiles via HttpOnly cookie for external visitors (anti-spoofing, ban support).
"""

from __future__ import annotations

import argparse
import errno
import json
import mimetypes
import os
import sqlite3
import sys
import threading
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

sys.dont_write_bytecode = True
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from dc_db import (  # noqa: E402
    GalleryError,
    add_comment,
    add_control_event,
    cast_vote,
    connect_db,
    create_post,
    default_db_path,
    file_report,
    get_or_create_localhost_nick,
    get_or_create_visitor_profile,
    get_public_state,
    get_session_context_image_path,
    init_db,
    set_session_context,
    update_session_settings,
)

WEB_DIR = (Path(__file__).resolve().parent.parent / "resources" / "web").resolve()
DEFAULT_PORT = 8765
PORT_IN_USE_EXIT_CODE = 98
VISITOR_COOKIE_NAME = "dc_visitor"
MAX_BODY_BYTES = 262144
LOOPBACK_IPS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
PROXY_HEADERS = ("X-Forwarded-For", "Forwarded", "CF-Connecting-IP", "X-Real-IP")


def _is_port_in_use_error(exc: OSError) -> bool:
    return exc.errno in (errno.EADDRINUSE, 10048) or getattr(exc, "winerror", None) == 10048


def _is_client_disconnect_error(exc: BaseException | None) -> bool:
    if exc is None:
        return False
    if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)):
        return True
    if isinstance(exc, OSError):
        return (
            exc.errno in (errno.EPIPE, errno.ECONNRESET, errno.ECONNABORTED)
            or getattr(exc, "winerror", None) in (10053, 10054)
        )
    return False


class GalleryHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, SO_REUSEADDR allows a second server to silently bind the same port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address: tuple[str, int], db_path: Path, session_id: int | None = None):
        self.db_path = db_path
        self.fixed_session_id = session_id
        self.stop_event = threading.Event()
        self.bind_host = str(server_address[0])
        super().__init__(server_address, GalleryRequestHandler)

    def shutdown(self) -> None:
        self.stop_event.set()
        super().shutdown()

    def handle_error(self, request: Any, client_address: Any) -> None:
        if _is_client_disconnect_error(sys.exc_info()[1]):
            return
        super().handle_error(request, client_address)

    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def bind_url(self) -> str:
        return f"http://{self.bind_host}:{self.server_port}"


class GalleryRequestHandler(BaseHTTPRequestHandler):
    server: GalleryHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _has_proxy_header(self) -> bool:
        return any(bool(self.headers.get(h)) for h in PROXY_HEADERS)

    def _peer_ip(self) -> str:
        return str(self.client_address[0]) if self.client_address else ""

    def _is_localhost(self) -> bool:
        return self._peer_ip() in LOOPBACK_IPS and not self._has_proxy_header()

    def _visitor_cookie_token(self) -> str | None:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return None
        jar = SimpleCookie()
        try:
            jar.load(raw_cookie)
        except Exception:
            return None
        morsel = jar.get(VISITOR_COOKIE_NAME)
        return morsel.value.strip() if morsel and morsel.value else None

    def _format_visitor_cookie(self, token: str) -> tuple[str, str]:
        return ("Set-Cookie", f"{VISITOR_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax")

    def _parse_post_id_query(self, query: str) -> int | None:
        qs = parse_qs(query or "")
        raw = (qs.get("post_id") or [None])[0]
        if raw and str(raw).isdigit() and int(raw) > 0:
            return int(raw)
        return None

    def _resolve_viewer(
        self,
        conn: sqlite3.Connection | None = None,
    ) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        if self._is_localhost():
            default_nick = "ㅇㅇ(211.1)"
            own_conn = conn is None
            active_conn = connect_db(self.server.db_path) if own_conn else conn
            try:
                default_nick = get_or_create_localhost_nick(active_conn, self.server.fixed_session_id)
            except Exception:
                pass
            finally:
                if own_conn:
                    active_conn.close()
            return (
                {
                    "is_localhost": True,
                    "is_visitor": False,
                    "locked_nick": False,
                    "agent_id": None,
                    "display_nick": default_nick,
                    "default_nick": default_nick,
                    "status": "active",
                    "ban_reason": None,
                    "local_url": self.server.local_url(),
                    "bind_url": self.server.bind_url(),
                    "bind_host": self.server.bind_host,
                },
                [],
            )

        own_conn = conn is None
        active_conn = connect_db(self.server.db_path) if own_conn else conn
        try:
            profile = get_or_create_visitor_profile(
                active_conn,
                self.server.fixed_session_id,
                token=self._visitor_cookie_token(),
            )
            extra_headers: list[tuple[str, str]] = []
            if profile.get("is_new") and profile.get("token"):
                extra_headers.append(self._format_visitor_cookie(str(profile["token"])))
            return (
                {
                    "is_localhost": False,
                    "is_visitor": True,
                    "locked_nick": True,
                    "agent_id": profile["agent_id"],
                    "display_nick": profile["display_nick"],
                    "default_nick": profile["display_nick"],
                    "status": profile["status"],
                    "ban_reason": profile.get("ban_reason"),
                    "local_url": self.server.local_url(),
                    "bind_url": "",
                    "bind_host": "",
                },
                extra_headers,
            )
        except GalleryError:
            return (
                {
                    "is_localhost": False,
                    "is_visitor": True,
                    "locked_nick": True,
                    "agent_id": None,
                    "display_nick": "ㅇㅇ(외부)",
                    "default_nick": "ㅇㅇ(외부)",
                    "status": "readonly",
                    "ban_reason": None,
                    "local_url": self.server.local_url(),
                    "bind_url": "",
                    "bind_host": "",
                },
                [],
            )
        finally:
            if own_conn:
                active_conn.close()

    def _drain_request_body(self) -> None:
        length_str = self.headers.get("Content-Length", "0")
        try:
            length = int(length_str)
        except ValueError:
            return
        if 0 < length <= MAX_BODY_BYTES:
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _require_localhost(self) -> bool:
        if not self._is_localhost():
            self._drain_request_body()
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "관리자 패널 및 다이얼/종료 제어는 로컬호스트(127.0.0.1) 접속에서만 가능합니다."},
            )
            return False
        return True

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        for key, value in extra_headers or ():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length_str = self.headers.get("Content-Length", "0")
        try:
            length = int(length_str)
        except ValueError as exc:
            raise GalleryError("잘못된 Content-Length 헤더입니다.") from exc
        if length <= 0 or length > MAX_BODY_BYTES:
            raise GalleryError("요청 본문 크기가 올바르지 않습니다.")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise GalleryError("JSON 파싱 실패") from exc
        if not isinstance(data, dict):
            raise GalleryError("JSON 객체가 필요합니다.")
        return data

    def _serve_static(
        self,
        rel_path: str,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        if not rel_path or rel_path.startswith("/") or "\x00" in rel_path:
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        target = (WEB_DIR / rel_path).resolve()
        if not target.is_relative_to(WEB_DIR) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        ctype, _ = mimetypes.guess_type(str(target))
        raw = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        for key, value in extra_headers or ():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle_stream(self, post_id: int | None = None) -> None:
        viewer, extra_headers = self._resolve_viewer()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        for key, value in extra_headers:
            self.send_header(key, value)
        self.end_headers()

        last_event_id = -1
        last_heartbeat = time.monotonic()
        try:
            while not self.server.stop_event.is_set():
                conn = connect_db(self.server.db_path)
                try:
                    state = get_public_state(conn, self.server.fixed_session_id, post_id=post_id)
                except GalleryError as exc:
                    err_payload = json.dumps({"error": str(exc)}, ensure_ascii=False)
                    self.wfile.write(f"event: empty\ndata: {err_payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    if self.server.stop_event.wait(1.5):
                        break
                    continue
                finally:
                    conn.close()

                cur_id = int(state["latest_event_id"])
                if cur_id != last_event_id:
                    last_event_id = cur_id
                    if viewer.get("agent_id"):
                        for member in state.get("roster", ()):
                            if member.get("agent_id") == viewer["agent_id"]:
                                viewer["status"] = member.get("status", viewer["status"])
                                viewer["ban_reason"] = member.get("reason")
                                break
                    state["viewer"] = dict(viewer)
                    payload = json.dumps(state, ensure_ascii=False)
                    self.wfile.write(f"event: state\ndata: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15.0:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_heartbeat = time.monotonic()

                if self.server.stop_event.wait(0.5):
                    break

            if self.server.stop_event.is_set():
                shut_payload = json.dumps({"message": "로컬 관리자가 서버를 종료했습니다."}, ensure_ascii=False)
                self.wfile.write(f"event: shutdown\ndata: {shut_payload}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/" or path == "/index.html":
            try:
                _, extra_headers = self._resolve_viewer()
            except Exception:
                extra_headers = []
            self._serve_static("index.html", extra_headers=extra_headers)
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
            return
        if path == "/api/state":
            post_id = self._parse_post_id_query(parsed.query)
            conn = connect_db(self.server.db_path)
            try:
                state = get_public_state(conn, self.server.fixed_session_id, post_id=post_id)
                viewer, extra_headers = self._resolve_viewer(conn)
                state["viewer"] = viewer
                self._send_json(HTTPStatus.OK, {"ok": True, "data": state}, extra_headers=extra_headers)
            except GalleryError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": str(exc)})
            finally:
                conn.close()
            return
        if path == "/api/stream":
            self._handle_stream(post_id=self._parse_post_id_query(parsed.query))
            return
        if path.startswith("/api/context/image/"):
            idx_str = path[len("/api/context/image/"):]
            if not idx_str.isdigit():
                self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
                return
            conn = connect_db(self.server.db_path)
            try:
                img_path, ctype = get_session_context_image_path(conn, self.server.fixed_session_id, int(idx_str))
                raw = img_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except GalleryError:
                self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            finally:
                conn.close()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/api/admin/settings", "/api/admin/context", "/api/user/control", "/api/admin/shutdown"):
            if not self._require_localhost():
                return

        if path == "/api/admin/shutdown":
            self._drain_request_body()
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "data": {"shutting_down": True, "message": "서버를 완전히 종료합니다."}},
            )
            try:
                self.wfile.flush()
            except OSError:
                pass
            def _delayed_shutdown() -> None:
                time.sleep(0.15)
                self.server.shutdown()
            threading.Thread(target=_delayed_shutdown, daemon=True).start()
            return

        conn = connect_db(self.server.db_path)
        extra_headers: list[tuple[str, str]] = []
        try:
            data = self._read_json_body()
            viewer, extra_headers = self._resolve_viewer(conn)
            if viewer["locked_nick"]:
                nick = str(viewer["display_nick"])
                actor_id = str(viewer["agent_id"] or "visitor:readonly")
            else:
                default_nick = str(viewer["default_nick"])
                nick = str(data.get("nick") or default_nick).strip()[:24] or default_nick
                actor_id = f"user:{nick}"
            if path == "/api/user/comment":
                parent_raw = data.get("parent_id")
                parent_id = int(parent_raw) if parent_raw not in (None, "", 0, "0") else None
                post_raw = data.get("post_id")
                post_id = int(post_raw) if post_raw not in (None, "", 0, "0") else None
                res = add_comment(
                    conn,
                    session_id=self.server.fixed_session_id,
                    agent_id=actor_id,
                    body=str(data.get("body") or ""),
                    parent_id=parent_id,
                    display_nick_override=nick,
                    is_user=True,
                    post_id=post_id,
                )
            elif path == "/api/user/post":
                res = create_post(
                    conn,
                    session_id=self.server.fixed_session_id,
                    agent_id=actor_id,
                    title=str(data.get("title") or ""),
                    body=str(data.get("body") or ""),
                    topic=str(data.get("topic") or ""),
                    is_user=True,
                    display_nick_override=nick,
                )
            elif path == "/api/user/vote":
                post_raw = data.get("post_id")
                post_id = int(post_raw) if post_raw not in (None, "", 0, "0") else None
                res = cast_vote(
                    conn,
                    session_id=self.server.fixed_session_id,
                    agent_id=actor_id,
                    target_type=str(data.get("target_type") or ""),
                    target_id=int(data.get("target_id") or 0),
                    vote_type=str(data.get("vote_type") or ""),
                    is_user=True,
                    display_nick_override=nick,
                    post_id=post_id,
                )
            elif path == "/api/user/report":
                res = file_report(
                    conn,
                    session_id=self.server.fixed_session_id,
                    agent_id=actor_id,
                    comment_id=int(data.get("comment_id") or 0),
                    reason=str(data.get("reason") or ""),
                    is_user=True,
                    display_nick_override=nick,
                )
            elif path == "/api/user/control":
                res = add_control_event(
                    conn,
                    session_id=self.server.fixed_session_id,
                    action=str(data.get("action") or ""),
                    note=str(data.get("note") or ""),
                    actor_nick=nick,
                )
            elif path == "/api/admin/settings":
                res = update_session_settings(
                    conn,
                    session_id=self.server.fixed_session_id,
                    comment_delay_sec=data.get("comment_delay_sec"),
                    spawn_cooldown_sec=data.get("spawn_cooldown_sec"),
                    target_pool_size=data.get("target_pool_size"),
                    auto_recruit=data.get("auto_recruit"),
                    paused=data.get("paused"),
                    max_comment_chars=data.get("max_comment_chars"),
                    max_concurrent_active=data.get("max_concurrent_active"),
                    limit_concurrent_only=data.get("limit_concurrent_only"),
                    spice_level=data.get("spice_level"),
                    allow_multi_post=data.get("allow_multi_post"),
                    actor_nick="로컬 관리자",
                )
            elif path == "/api/admin/context":
                raw_dirs = data.get("context_dirs")
                raw_images = data.get("context_images")
                res = set_session_context(
                    conn,
                    session_id=self.server.fixed_session_id,
                    context_dirs=raw_dirs if isinstance(raw_dirs, list) else None,
                    context_images=raw_images if isinstance(raw_images, list) else None,
                    context_note=data.get("context_note"),
                    clear=bool(data.get("clear", False)),
                    actor_nick="로컬 관리자",
                )
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "알 수 없는 API 경로입니다."}, extra_headers=extra_headers)
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "data": res}, extra_headers=extra_headers)
        except GalleryError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)}, extra_headers=extra_headers)
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"서버 오류: {exc}"}, extra_headers=extra_headers)
        finally:
            conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="DCInside Live Gallery HTTP/SSE Server")
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite gallery DB (defaults to OS temp dir or DC_DOGFIGHT_DB)")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (0.0.0.0 enables external/LAN viewing; admin remains localhost-only)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Fixed listen port (default 8765; exits 98 on conflict)")
    parser.add_argument("--session", type=int, default=None)
    args = parser.parse_args()

    db_path = args.db if args.db is not None else default_db_path()
    init_db(db_path)
    try:
        server = GalleryHTTPServer((args.host, args.port), db_path=db_path, session_id=args.session)
    except OSError as exc:
        if _is_port_in_use_error(exc):
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
            msg = f"포트 {args.port}가 이미 사용 중입니다. 유저에게 다른 포트로 변경할지 요청한 뒤 --port <새포트>로 다시 실행하세요."
            print(json.dumps({"ok": False, "error": "PORT_IN_USE", "port": args.port, "message": msg}, ensure_ascii=False), flush=True)
            raise SystemExit(PORT_IN_USE_EXIT_CODE) from exc
        raise

    print(
        f"DCInside Live Gallery listening on {server.bind_url()} | local admin: {server.local_url()} "
        f"| admin: localhost-only | db={db_path.resolve()}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop_event.set()
        server.server_close()


if __name__ == "__main__":
    main()
