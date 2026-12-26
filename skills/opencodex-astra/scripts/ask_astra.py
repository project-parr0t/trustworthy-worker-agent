#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import datetime
import fnmatch
import hashlib
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

DEFAULT_URL = os.environ.get("OPENCODEX_ASTRA_URL", "http://127.0.0.1:10100/v1/chat/completions")
DEFAULT_MODEL = os.environ.get("OPENCODEX_ASTRA_MODEL", "gpt-6.3-astra")
DEFAULT_API_KEY = os.environ.get("OPENCODEX_ASTRA_API_KEY", "")
AUDIT_LOG_PATH = Path(
    os.environ.get(
        "OPENCODEX_ASTRA_AUDIT_LOG",
        str(Path(__file__).resolve().parent.parent / "ask_astra_audit.log"),
    )
)

MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

EFFORT_CHOICES = ["low", "medium", "high", "xhigh", "max", "ultra", "persistent"]

EXIT_BUDGET_PAUSE = 42

DEFAULT_MAX_TURNS = 15
DEFAULT_MAX_TOKENS = 12000
DEFAULT_MAX_UNCACHED_TOKENS = 400_000
DEFAULT_MAX_TOTAL_TOKENS = 800_000
DEFAULT_MAX_TURN_TOKENS = 90_000
DEFAULT_KEEP_RECENT_TOOL_TURNS = 2
DEFAULT_COMPACT_THRESHOLD_RATIO = 0.65
COMPACT_TOOL_CHAR_THRESHOLD = 600
READ_FILE_DEFAULT_LINES = 200
READ_FILE_MAX_LINES = 300
READ_FILE_BYTE_CAP = 16_000
SEARCH_DEFAULT_MATCHES = 40
SEARCH_MAX_MATCHES = 100
LIST_DIR_DEFAULT_ENTRIES = 100
LIST_DIR_MAX_ENTRIES = 300
SHELL_OUTPUT_CAP = 12_000

PROTECTED_BASENAMES = {
    "CANONICAL_RULES.md",
    "RULE_LOCK.json",
}
PROTECTED_PATH_PARTS = {
    "trustworthy-worker-agent",
}


def build_user_content(prompt_text: str, image_paths: list[Path]):
    if not image_paths:
        return prompt_text

    parts: list[dict] = [{"type": "text", "text": prompt_text}]
    for img_path in image_paths:
        if not img_path.is_file():
            raise FileNotFoundError(f"Image file not found: {img_path}")
        mime = MIME_BY_SUFFIX.get(img_path.suffix.lower())
        if not mime:
            raise ValueError(f"Unsupported image extension '{img_path.suffix}' for {img_path}")
        b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
    return parts


def load_attached_files(file_specs: list[str]) -> str:
    if not file_specs:
        return ""
    blocks: list[str] = []
    for raw_spec in file_specs:
        spec = raw_spec.strip()
        if not spec:
            continue
        start_line: int | None = None
        end_line: int | None = None
        path_str = spec
        colon_idx = spec.rfind(":")
        if colon_idx > 2:
            range_part = spec[colon_idx + 1 :]
            if "-" in range_part:
                lo, hi = range_part.split("-", 1)
                if lo.isdigit() and hi.isdigit():
                    path_str = spec[:colon_idx]
                    start_line = int(lo)
                    end_line = int(hi)
            elif range_part.isdigit():
                path_str = spec[:colon_idx]
                start_line = int(range_part)
                end_line = int(range_part)
        p = Path(path_str)
        if not p.is_file():
            raise FileNotFoundError(f"Attached file not found: {p}")
        text = p.read_text(encoding="utf-8", errors="replace")
        header = str(p)
        if start_line is not None and end_line is not None:
            lines = text.splitlines()
            s = max(1, start_line)
            e = min(len(lines), max(s, end_line))
            text = "\n".join(lines[s - 1 : e])
            header = f"{p}:{s}-{e}"
        blocks.append(f"=== FILE: {header} ===\n{text}\n=== END FILE ===")
    return "\n\n".join(blocks)


def _is_under_any(path: Path, roots: list[Path]) -> bool:
    if not roots:
        return True
    rp = path.resolve()
    for root in roots:
        rr = root.resolve()
        try:
            rp.relative_to(rr)
            return True
        except ValueError:
            continue
    return False


def _is_protected_write_target(path: Path) -> bool:
    rp = path.resolve()
    if rp.name in PROTECTED_BASENAMES:
        return True
    parts_lower = {part.lower() for part in rp.parts}
    for bad in PROTECTED_PATH_PARTS:
        if bad.lower() in parts_lower:
            return True
    return False


def build_tool_schemas(allow_write: bool, allow_shell: bool) -> list[dict]:
    tools: list[dict] = [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": (
                    "Read a UTF-8 text file with 1-based line numbers. "
                    "Returns up to 300 lines or 16KB per call. Always request narrow line ranges."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Absolute path to file"},
                        "start_line": {"type": "integer", "description": "1-based start line (default 1)"},
                        "end_line": {"type": "integer", "description": "1-based inclusive end line (default start_line+199, max +299)"},
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_dir",
                "description": "List files and directories under a directory (optionally recursive and glob-filtered).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Absolute directory path"},
                        "recursive": {"type": "boolean", "description": "Recurse subdirectories (default false)"},
                        "glob": {"type": "string", "description": "Optional filename glob filter (e.g. '*.java')"},
                        "max_entries": {"type": "integer", "description": "Max entries to return (default 100, max 300)"},
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_text",
                "description": "Search for a literal substring or regex across a file or directory tree.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Absolute file or directory path"},
                        "pattern": {"type": "string", "description": "Text or regex pattern"},
                        "is_regex": {"type": "boolean", "description": "Treat pattern as regex (default false)"},
                        "case_sensitive": {"type": "boolean", "description": "Case-sensitive search (default true)"},
                        "glob": {"type": "string", "description": "Optional filename glob filter (e.g. '*.java')"},
                        "max_matches": {"type": "integer", "description": "Maximum matching lines (default 40, max 100)"},
                    },
                    "required": ["path", "pattern"],
                },
            },
        },
    ]

    if allow_write:
        tools.extend(
            [
                {
                    "type": "function",
                    "function": {
                        "name": "edit_file",
                        "description": (
                            "Edit an existing UTF-8 file by replacing exact Target text with Replacement. "
                            "Fails if Target is not found. Set replace_all=true to replace multiple occurrences."
                        ),
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string", "description": "Absolute file path inside allowed write roots"},
                                "target": {"type": "string", "description": "Exact existing text to replace"},
                                "replacement": {"type": "string", "description": "Replacement text"},
                                "replace_all": {"type": "boolean", "description": "Replace all occurrences (default false; requires unique match if false)"},
                            },
                            "required": ["path", "target", "replacement"],
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "write_file",
                        "description": "Create or overwrite a UTF-8 (no BOM) file inside allowed write roots.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string", "description": "Absolute file path inside allowed write roots"},
                                "content": {"type": "string", "description": "Full file content"},
                                "overwrite": {"type": "boolean", "description": "Must be true to overwrite an existing file"},
                            },
                            "required": ["path", "content"],
                        },
                    },
                },
            ]
        )

    if allow_shell:
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "run_command",
                    "description": "Execute a PowerShell command inside an allowed workspace root.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string", "description": "PowerShell command line"},
                            "cwd": {"type": "string", "description": "Working directory"},
                            "timeout": {"type": "integer", "description": "Timeout seconds (default 120)"},
                        },
                        "required": ["command"],
                    },
                },
            }
        )

    return tools


class AgentToolbox:
    def __init__(
        self,
        read_roots: list[Path],
        write_roots: list[Path],
        allow_write: bool,
        allow_shell: bool,
    ):
        self.read_roots = read_roots
        self.write_roots = write_roots
        self.allow_write = allow_write
        self.allow_shell = allow_shell
        self.modified_files: list[str] = []

    def execute(self, name: str, raw_args: str) -> str:
        try:
            args = json.loads(raw_args) if raw_args and raw_args.strip() else {}
            if not isinstance(args, dict):
                return "ERROR: tool arguments must be a JSON object"
        except Exception as e:
            return f"ERROR: invalid JSON arguments: {e}"

        try:
            if name == "read_file":
                return self._read_file(args)
            if name == "list_dir":
                return self._list_dir(args)
            if name == "search_text":
                return self._search_text(args)
            if name == "edit_file":
                return self._edit_file(args)
            if name == "write_file":
                return self._write_file(args)
            if name == "run_command":
                return self._run_command(args)
            return f"ERROR: unknown or disabled tool '{name}'"
        except Exception as e:
            return f"ERROR executing {name}: {type(e).__name__}: {e}"

    def _read_file(self, args: dict) -> str:
        p = Path(str(args.get("path", "")))
        if not p.is_absolute():
            return f"ERROR: path must be absolute: {p}"
        if not _is_under_any(p, self.read_roots):
            return f"ERROR: path outside allowed read roots: {p}"
        if not p.is_file():
            return f"ERROR: file not found: {p}"

        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        total = len(lines)
        start = max(1, int(args.get("start_line", 1)))
        default_end = start + (READ_FILE_DEFAULT_LINES - 1)
        end = int(args.get("end_line", default_end))
        end = min(total, max(start, min(end, start + (READ_FILE_MAX_LINES - 1))))

        out_lines = [f"FILE: {p} (lines {start}-{end} of {total})"]
        byte_budget = READ_FILE_BYTE_CAP
        used = 0
        truncated = False
        for i in range(start, end + 1):
            entry = f"{i}: {lines[i - 1]}"
            eb = len(entry.encode("utf-8")) + 1
            if used + eb > byte_budget:
                out_lines.append(f"... [TRUNCATED at line {i - 1} due to {READ_FILE_BYTE_CAP // 1000}KB per-call cap; call read_file with start_line={i}]")
                truncated = True
                break
            out_lines.append(entry)
            used += eb
        if not truncated and end < total:
            out_lines.append(f"... [{total - end} more lines; call read_file with start_line={end + 1}]")
        return "\n".join(out_lines)

    def _list_dir(self, args: dict) -> str:
        p = Path(str(args.get("path", "")))
        if not p.is_absolute():
            return f"ERROR: path must be absolute: {p}"
        if not _is_under_any(p, self.read_roots):
            return f"ERROR: path outside allowed read roots: {p}"
        if not p.is_dir():
            return f"ERROR: directory not found: {p}"

        recursive = bool(args.get("recursive", False))
        glob_pat = str(args.get("glob", "") or "")
        max_entries = max(1, min(LIST_DIR_MAX_ENTRIES, int(args.get("max_entries", LIST_DIR_DEFAULT_ENTRIES))))

        entries: list[str] = []
        if recursive:
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {"build", "node_modules"})
                for fn in sorted(files):
                    if glob_pat and not fnmatch.fnmatch(fn, glob_pat):
                        continue
                    fp = Path(root) / fn
                    rel = fp.relative_to(p)
                    size = fp.stat().st_size if fp.exists() else 0
                    entries.append(f"{rel} ({size}B)")
                    if len(entries) >= max_entries:
                        break
                if len(entries) >= max_entries:
                    break
        else:
            for child in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
                if glob_pat and not fnmatch.fnmatch(child.name, glob_pat):
                    continue
                if child.is_dir():
                    entries.append(f"{child.name}/")
                else:
                    entries.append(f"{child.name} ({child.stat().st_size}B)")
                if len(entries) >= max_entries:
                    break

        return f"DIR: {p} ({len(entries)} entries)\n" + "\n".join(entries)

    def _search_text(self, args: dict) -> str:
        p = Path(str(args.get("path", "")))
        pattern = str(args.get("pattern", ""))
        if not p.is_absolute():
            return f"ERROR: path must be absolute: {p}"
        if not _is_under_any(p, self.read_roots):
            return f"ERROR: path outside allowed read roots: {p}"
        if not pattern:
            return "ERROR: empty pattern"

        is_regex = bool(args.get("is_regex", False))
        case_sensitive = bool(args.get("case_sensitive", True))
        glob_pat = str(args.get("glob", "") or "")
        max_matches = max(1, min(SEARCH_MAX_MATCHES, int(args.get("max_matches", SEARCH_DEFAULT_MATCHES))))

        flags = 0 if case_sensitive else re.IGNORECASE
        regex = re.compile(pattern if is_regex else re.escape(pattern), flags)

        files: list[Path] = []
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            for root, dirs, fns in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {"build", "node_modules"})
                for fn in sorted(fns):
                    if glob_pat and not fnmatch.fnmatch(fn, glob_pat):
                        continue
                    files.append(Path(root) / fn)
        else:
            return f"ERROR: path not found: {p}"

        matches: list[str] = []
        for fp in files:
            try:
                if fp.stat().st_size > 8 * 1024 * 1024:
                    continue
                content = fp.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for lineno, line in enumerate(content.splitlines(), start=1):
                if regex.search(line):
                    rel = fp.relative_to(p) if p.is_dir() else fp.name
                    snippet = line.strip()
                    if len(snippet) > 180:
                        snippet = snippet[:180] + "..."
                    matches.append(f"{rel}:{lineno}: {snippet}")
                    if len(matches) >= max_matches:
                        return f"MATCHES ({len(matches)}, capped at {max_matches}):\n" + "\n".join(matches)

        return f"MATCHES ({len(matches)}):\n" + ("\n".join(matches) if matches else "(none)")

    def _edit_file(self, args: dict) -> str:
        if not self.allow_write:
            return "ERROR: write tools are disabled (read-only audit mode)"
        p = Path(str(args.get("path", "")))
        if not p.is_absolute():
            return f"ERROR: path must be absolute: {p}"
        if not _is_under_any(p, self.write_roots):
            return f"ERROR: path outside allowed write roots: {p}"
        if _is_protected_write_target(p):
            return f"ERROR: path is protected and cannot be modified: {p}"
        if not p.is_file():
            return f"ERROR: file not found: {p}"

        target = str(args.get("target", ""))
        replacement = str(args.get("replacement", ""))
        replace_all = bool(args.get("replace_all", False))
        if not target:
            return "ERROR: target cannot be empty"

        original = p.read_text(encoding="utf-8")
        count = original.count(target)
        if count == 0:
            return f"ERROR: target not found in {p}"
        if count > 1 and not replace_all:
            return f"ERROR: target matched {count} times in {p}; include more context or set replace_all=true"

        updated = original.replace(target, replacement) if replace_all else original.replace(target, replacement, 1)
        p.write_text(updated, encoding="utf-8", newline="")
        sp = str(p.resolve())
        if sp not in self.modified_files:
            self.modified_files.append(sp)
        return f"OK: edited {p} (replaced {count if replace_all else 1} occurrence(s), {len(original)} -> {len(updated)} chars)"

    def _write_file(self, args: dict) -> str:
        if not self.allow_write:
            return "ERROR: write tools are disabled (read-only audit mode)"
        p = Path(str(args.get("path", "")))
        if not p.is_absolute():
            return f"ERROR: path must be absolute: {p}"
        if not _is_under_any(p, self.write_roots):
            return f"ERROR: path outside allowed write roots: {p}"
        if _is_protected_write_target(p):
            return f"ERROR: path is protected and cannot be modified: {p}"

        overwrite = bool(args.get("overwrite", False))
        if p.exists() and not overwrite:
            return f"ERROR: file already exists and overwrite=false: {p}"

        content = str(args.get("content", ""))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="")
        sp = str(p.resolve())
        if sp not in self.modified_files:
            self.modified_files.append(sp)
        return f"OK: wrote {p} ({len(content)} chars)"

    def _run_command(self, args: dict) -> str:
        if not self.allow_shell:
            return "ERROR: shell execution is disabled"
        cmd = str(args.get("command", "")).strip()
        if not cmd:
            return "ERROR: empty command"
        cwd_str = str(args.get("cwd", "") or "")
        cwd = Path(cwd_str) if cwd_str else (self.write_roots[0] if self.write_roots else Path.cwd())
        if not _is_under_any(cwd, self.read_roots):
            return f"ERROR: cwd outside allowed roots: {cwd}"
        timeout = max(5, min(600, int(args.get("timeout", 120))))
        shell_argv = ["powershell", "-NoProfile", "-Command", cmd] if os.name == "nt" else ["sh", "-c", cmd]
        proc = subprocess.run(
            shell_argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        out = (proc.stdout or "") + (("\n[STDERR]\n" + proc.stderr) if proc.stderr else "")
        if len(out) > SHELL_OUTPUT_CAP:
            half = SHELL_OUTPUT_CAP // 2
            out = out[:half] + "\n... [TRUNCATED] ...\n" + out[-half:]
        return f"EXIT_CODE={proc.returncode}\n{out}"


def _open_http_connection(parsed: urllib.parse.ParseResult, idle_timeout: float) -> http.client.HTTPConnection:
    host = parsed.hostname or "127.0.0.1"
    if parsed.scheme == "https":
        port = parsed.port or 443
        return http.client.HTTPSConnection(host, port, timeout=idle_timeout)
    port = parsed.port or 80
    return http.client.HTTPConnection(host, port, timeout=idle_timeout)


def send_chat_completion(
    url: str,
    payload: dict,
    stream: bool,
    idle_timeout: float,
    turn_index: int,
    stream_log_file=None,
    quiet: bool = False,
    api_key: str = "",
) -> dict:
    """
    Sends one Chat Completions request.
    When stream=True, socket timeout applies ONLY to idle gaps between incoming SSE bytes/chunks:
    as long as the server continues streaming tokens, reasoning, or keepalive comments,
    the request will NEVER time out regardless of total wall-clock duration.
    """
    parsed = urllib.parse.urlparse(url)
    path = parsed.path or "/v1/chat/completions"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    req_payload = dict(payload)
    if stream:
        req_payload["stream"] = True
        req_payload.setdefault("stream_options", {"include_usage": True})

    body_bytes = json.dumps(req_payload, ensure_ascii=False).encode("utf-8")
    conn = _open_http_connection(parsed, idle_timeout)
    try:
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "text/event-stream" if stream else "application/json",
        }
        if api_key and api_key.strip():
            headers["Authorization"] = f"Bearer {api_key.strip()}"
        conn.request(
            "POST",
            path,
            body=body_bytes,
            headers=headers,
        )
        resp = conn.getresponse()
        if resp.status >= 400:
            err_body = resp.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {resp.status}: {err_body}")

        # Ensure underlying socket timeout is strictly per-read (idle timeout only).
        if conn.sock is not None:
            conn.sock.settimeout(idle_timeout)

        if not stream:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            choices = data.get("choices") or []
            msg = choices[0].get("message") if choices else {}
            return {
                "model": data.get("model", payload.get("model", "")),
                "content": msg.get("content") or "",
                "reasoning": msg.get("reasoning_content") or "",
                "tool_calls": msg.get("tool_calls") or [],
                "finish_reason": choices[0].get("finish_reason") if choices else None,
                "usage": data.get("usage") or {},
                "chunks": 1,
            }

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_idx: dict[int, dict] = {}
        finish_reason = None
        usage: dict = {}
        model_name = payload.get("model", "")
        chunk_count = 0
        total_chars = 0
        last_progress_ts = time.monotonic()

        # Read SSE lines incrementally; every arriving byte/line resets socket idle timeout.
        while True:
            raw_line = resp.fp.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            if line.startswith(":"):
                # SSE keepalive comment — stream is still alive!
                continue
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break

            try:
                evt = json.loads(data_str)
            except json.JSONDecodeError:
                continue

            chunk_count += 1
            if evt.get("model"):
                model_name = evt["model"]
            if evt.get("usage"):
                usage = evt["usage"]

            choices = evt.get("choices") or []
            if choices:
                ch0 = choices[0]
                if ch0.get("finish_reason") is not None:
                    finish_reason = ch0.get("finish_reason")
                delta = ch0.get("delta") or {}

                c_piece = delta.get("content")
                if c_piece:
                    content_parts.append(c_piece)
                    total_chars += len(c_piece)
                    if stream_log_file is not None:
                        stream_log_file.write(c_piece)
                        stream_log_file.flush()

                r_piece = delta.get("reasoning_content") or delta.get("reasoning")
                if r_piece:
                    reasoning_parts.append(r_piece)

                tc_deltas = delta.get("tool_calls") or []
                for tcd in tc_deltas:
                    idx = int(tcd.get("index", 0))
                    entry = tool_calls_by_idx.setdefault(
                        idx,
                        {
                            "id": "",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        },
                    )
                    if tcd.get("id"):
                        entry["id"] = tcd["id"]
                    if tcd.get("type"):
                        entry["type"] = tcd["type"]
                    fn = tcd.get("function") or {}
                    if fn.get("name"):
                        entry["function"]["name"] += fn["name"]
                    if fn.get("arguments"):
                        entry["function"]["arguments"] += fn["arguments"]

            now = time.monotonic()
            if not quiet and (now - last_progress_ts) >= 5.0:
                print(
                    f"[astra] turn={turn_index} streaming alive: chunks={chunk_count} "
                    f"content_chars={total_chars} reasoning_chars={sum(len(x) for x in reasoning_parts)} "
                    f"tool_calls={len(tool_calls_by_idx)}",
                    file=sys.stderr,
                    flush=True,
                )
                last_progress_ts = now

        ordered_tool_calls = [tool_calls_by_idx[k] for k in sorted(tool_calls_by_idx)]
        return {
            "model": model_name,
            "content": "".join(content_parts),
            "reasoning": "".join(reasoning_parts),
            "tool_calls": ordered_tool_calls,
            "finish_reason": finish_reason,
            "usage": usage,
            "chunks": chunk_count,
        }
    except socket.timeout as e:
        raise TimeoutError(f"Idle timeout after {idle_timeout}s with no stream output") from e
    finally:
        conn.close()


def merge_usage(total: dict, delta: dict) -> dict:
    for k, v in (delta or {}).items():
        if isinstance(v, (int, float)):
            total[k] = total.get(k, 0) + v
        elif isinstance(v, dict):
            sub = total.get(k)
            if not isinstance(sub, dict):
                sub = {}
            total[k] = merge_usage(sub, v)
    return total


def extract_usage_breakdown(usage: dict) -> tuple[int, int, int, int]:
    """Returns (prompt_tokens, cached_tokens, uncached_prompt_tokens, completion_tokens)."""
    u = usage or {}
    pt = int(u.get("prompt_tokens") or 0)
    details = u.get("prompt_tokens_details") or {}
    cached = int(details.get("cached_tokens") or 0)
    uncached = max(0, pt - cached)
    ct = int(u.get("completion_tokens") or 0)
    return pt, cached, uncached, ct


def estimate_messages_tokens(messages: list[dict]) -> int:
    """Conservative token estimator (~3.0 chars/token for mixed code/Korean + image overhead)."""
    chars = 0
    image_tokens = 0
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            chars += len(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    chars += len(str(part.get("text") or ""))
                elif part.get("type") == "image_url":
                    image_tokens += 1500
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            chars += len(str(fn.get("name") or "")) + len(str(fn.get("arguments") or "")) + 32
        chars += 24
    return int(chars / 3.0) + image_tokens


def compact_old_tool_messages(messages: list[dict], keep_recent_turns: int) -> int:
    """
    Replaces bulky old role='tool' messages outside the most recent `keep_recent_turns`
    assistant-with-tool-calls rounds with a 1-line summary stub to prevent O(N^2) uncached
    prompt-token blowup when the proxy backend does not hit prefix cache.
    Returns total characters reclaimed.
    """
    if keep_recent_turns < 0:
        return 0
    assistant_tool_indices = [
        idx for idx, m in enumerate(messages) if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    if len(assistant_tool_indices) <= keep_recent_turns:
        return 0
    cutoff_idx = assistant_tool_indices[-keep_recent_turns] if keep_recent_turns > 0 else len(messages)
    reclaimed = 0
    for idx in range(cutoff_idx):
        m = messages[idx]
        if m.get("role") != "tool":
            continue
        content = m.get("content")
        if not isinstance(content, str) or len(content) <= COMPACT_TOOL_CHAR_THRESHOLD:
            continue
        if content.startswith("[COMPACTED "):
            continue
        first_line = content.splitlines()[0].strip()[:140] if content.splitlines() else ""
        fn_name = m.get("name") or "tool"
        stub = (
            f"[COMPACTED old {fn_name} output: {first_line} "
            f"({len(content)} chars compacted to prevent uncached token blowup; re-read targeted lines only if still needed)]"
        )
        reclaimed += max(0, len(content) - len(stub))
        m["content"] = stub
    return reclaimed


def check_budget_violation(
    total_usage: dict,
    est_next_turn_tokens: int,
    max_uncached_tokens: int,
    max_total_tokens: int,
    max_turn_tokens: int,
) -> str | None:
    """Returns a non-empty reason string if any cost/token safety limit is exceeded or would be exceeded."""
    pt, cached, uncached, ct = extract_usage_breakdown(total_usage)
    total_so_far = pt + ct
    if max_turn_tokens > 0 and est_next_turn_tokens > max_turn_tokens:
        return (
            f"single-turn input estimate ({est_next_turn_tokens:,} tok) exceeds "
            f"--max-turn-tokens ({max_turn_tokens:,})"
        )
    if max_uncached_tokens > 0 and uncached > max_uncached_tokens:
        return (
            f"cumulative uncached prompt tokens ({uncached:,}) exceeded "
            f"--max-uncached-tokens ({max_uncached_tokens:,})"
        )
    if max_uncached_tokens > 0 and est_next_turn_tokens > 0 and (uncached + est_next_turn_tokens) > max_uncached_tokens:
        return (
            f"projected uncached prompt tokens ({uncached:,} + est {est_next_turn_tokens:,} = "
            f"{uncached + est_next_turn_tokens:,}) would exceed --max-uncached-tokens ({max_uncached_tokens:,})"
        )
    if max_total_tokens > 0 and total_so_far > max_total_tokens:
        return (
            f"cumulative total tokens ({total_so_far:,}) exceeded "
            f"--max-total-tokens ({max_total_tokens:,})"
        )
    if max_total_tokens > 0 and est_next_turn_tokens > 0 and (total_so_far + est_next_turn_tokens) > max_total_tokens:
        return (
            f"projected total tokens ({total_so_far:,} + est {est_next_turn_tokens:,} = "
            f"{total_so_far + est_next_turn_tokens:,}) would exceed --max-total-tokens ({max_total_tokens:,})"
        )
    return None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Query local OpenCodex gpt-6.3-astra with streaming (idle-only timeout), token compaction, runaway budget pause, and autonomous agent mode"
    )
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--api-key", default=DEFAULT_API_KEY, help="Optional Bearer token (or OPENCODEX_ASTRA_API_KEY)")
    parser.add_argument("--audit-log", default=str(AUDIT_LOG_PATH), help="Path to JSONL audit log (or OPENCODEX_ASTRA_AUDIT_LOG)")
    parser.add_argument("--system", default="")
    parser.add_argument("--system-file", default="")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--prompt-file", default="")
    parser.add_argument(
        "--cache-file",
        action="append",
        default=[],
        help=(
            "Repeatable immutable reference file placed at the VERY FRONT of the prompt "
            "(before --prompt/--file) and hashed into the stable default prompt_cache_key "
            "so repeated rounds/fixes/meta-audits share the same KV-cache prefix."
        ),
    )
    parser.add_argument(
        "--file",
        action="append",
        default=[],
        help="Repeatable UTF-8 source/context file to append (supports optional :start-end line range)",
    )
    parser.add_argument(
        "--image",
        action="append",
        default=[],
        help="Repeatable path to PNG/JPG/WEBP image for multimodal vision review",
    )
    parser.add_argument("--agent", default="", help="Calling agent/worker name for audit logging")
    parser.add_argument("--out", required=True)
    parser.add_argument("--effort", default="medium", choices=EFFORT_CHOICES)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--timeout", type=int, default=300, help="Backward-compatible default for --idle-timeout")
    parser.add_argument(
        "--idle-timeout",
        type=int,
        default=0,
        help="Per-read idle timeout in seconds during streaming (never fires while tokens/chunks arrive). Defaults to --timeout.",
    )
    parser.add_argument("--stream", dest="stream", action="store_true", default=True, help="Enable SSE streaming (default)")
    parser.add_argument("--no-stream", dest="stream", action="store_false", help="Disable SSE streaming")
    parser.add_argument("--stream-log", default="", help="Optional file path to tee live streamed assistant output")
    parser.add_argument("--quiet", action="store_true", help="Suppress stderr streaming progress logs")

    # Token efficiency & runaway cost circuit-breaker options
    parser.add_argument(
        "--max-uncached-tokens",
        type=int,
        default=DEFAULT_MAX_UNCACHED_TOKENS,
        help=f"Hard uncached prompt token budget; pauses with exit code {EXIT_BUDGET_PAUSE} for user confirmation if exceeded (default {DEFAULT_MAX_UNCACHED_TOKENS}; 0 disables).",
    )
    parser.add_argument(
        "--max-total-tokens",
        type=int,
        default=DEFAULT_MAX_TOTAL_TOKENS,
        help=f"Hard total token budget; pauses with exit code {EXIT_BUDGET_PAUSE} for user confirmation if exceeded (default {DEFAULT_MAX_TOTAL_TOKENS}; 0 disables).",
    )
    parser.add_argument(
        "--max-turn-tokens",
        type=int,
        default=DEFAULT_MAX_TURN_TOKENS,
        help=f"Hard single-turn input token estimate cap; pauses with exit code {EXIT_BUDGET_PAUSE} before sending oversized turns (default {DEFAULT_MAX_TURN_TOKENS}; 0 disables).",
    )
    parser.add_argument(
        "--keep-recent-tool-turns",
        type=int,
        default=DEFAULT_KEEP_RECENT_TOOL_TURNS,
        help=f"Keep full tool outputs only for the most recent N tool turns; older bulky outputs auto-compact to prevent O(N^2) blowup (default {DEFAULT_KEEP_RECENT_TOOL_TURNS}; -1 disables).",
    )
    parser.add_argument(
        "--compact-threshold-ratio",
        type=float,
        default=DEFAULT_COMPACT_THRESHOLD_RATIO,
        help=(
            f"Only compact old agent tool outputs once estimated turn tokens reach this fraction of "
            f"--max-turn-tokens (default {DEFAULT_COMPACT_THRESHOLD_RATIO}; 0 compacts every turn). "
            "Preserves mid-run KV prefix cache on shorter agent runs."
        ),
    )
    parser.add_argument(
        "--prompt-cache-key",
        default="",
        help="Optional stable prompt_cache_key (if omitted, derived stably from model + static prefix so repeated rounds share KV cache)",
    )
    parser.add_argument(
        "--resume-checkpoint",
        default="",
        help="Resume a previously budget-paused run from its .budget_pause.json checkpoint ONLY after explicit user approval.",
    )

    # Autonomous agent loop options
    parser.add_argument("--agent-mode", action="store_true", help="Run multi-turn autonomous tool-calling agent loop")
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS, help=f"Max agent loop turns (default {DEFAULT_MAX_TURNS})")
    parser.add_argument(
        "--read-root",
        action="append",
        default=[],
        help="Allowed read root directory for agent tools (repeatable; defaults to unrestricted if omitted)",
    )
    parser.add_argument(
        "--write-root",
        action="append",
        default=[],
        help="Allowed write root directory when --allow-write is set (repeatable)",
    )
    parser.add_argument("--allow-write", action="store_true", help="Enable edit_file and write_file tools inside --write-root")
    parser.add_argument("--allow-shell", action="store_true", help="Enable run_command tool inside allowed roots")
    args = parser.parse_args()

    idle_timeout = float(args.idle_timeout if args.idle_timeout > 0 else args.timeout)

    read_roots = [Path(p) for p in (args.read_root or []) if p and p.strip()]
    write_roots = [Path(p) for p in (args.write_root or []) if p and p.strip()]
    if args.allow_write and not write_roots:
        print("Error: --allow-write requires at least one --write-root", file=sys.stderr)
        return 1
    if write_roots and read_roots:
        for wr in write_roots:
            if wr not in read_roots:
                read_roots.append(wr)

    toolbox = AgentToolbox(read_roots, write_roots, args.allow_write, args.allow_shell) if args.agent_mode else None
    tools_schema = build_tool_schemas(args.allow_write, args.allow_shell) if args.agent_mode else None

    image_paths = [Path(p) for p in (args.image or []) if p and p.strip()]
    total_usage: dict = {}
    total_tool_calls = 0
    turns_run = 0
    prior_turns = 0
    final_content = ""
    final_model = args.model
    all_turn_contents: list[str] = []

    if args.resume_checkpoint:
        cp_path = Path(args.resume_checkpoint)
        if not cp_path.is_file():
            print(f"Error: resume checkpoint not found: {cp_path}", file=sys.stderr)
            return 1
        cp_data = json.loads(cp_path.read_text(encoding="utf-8"))
        messages: list[dict] = cp_data.get("messages") or []
        total_usage = cp_data.get("usage") or {}
        total_tool_calls = int(cp_data.get("total_tool_calls") or 0)
        prior_turns = int(cp_data.get("turns_run") or 0)
        if toolbox is not None:
            toolbox.modified_files = list(cp_data.get("modified_files") or [])
        prompt_cache_key = args.prompt_cache_key or str(cp_data.get("prompt_cache_key") or "")
    else:
        system_text = args.system
        if args.system_file:
            system_text = Path(args.system_file).read_text(encoding="utf-8")

        prompt_text = args.prompt
        if args.prompt_file:
            prompt_text = Path(args.prompt_file).read_text(encoding="utf-8")

        try:
            cached_files_text = load_attached_files(args.cache_file or [])
            attached_text = load_attached_files(args.file or [])
        except Exception as e:
            print(f"File attach error: {e}", file=sys.stderr)
            return 1

        # Static-first ordering: place immutable --cache-file blocks BEFORE per-round
        # prompt text and mutable --file inputs so Audit/Fix/Meta calls share prefix KV cache.
        sections: list[str] = []
        if cached_files_text:
            sections.append(f"=== STATIC REFERENCE CONTEXT ===\n{cached_files_text}\n=== END STATIC REFERENCE CONTEXT ===")
        if prompt_text.strip():
            sections.append(prompt_text.rstrip())
        if attached_text:
            sections.append(attached_text)
        prompt_text = "\n\n".join(sections)

        if not prompt_text.strip():
            print("Error: empty prompt", file=sys.stderr)
            return 1

        try:
            user_content = build_user_content(prompt_text, image_paths)
        except Exception as e:
            print(f"Image error: {e}", file=sys.stderr)
            return 1

        messages = []
        if system_text.strip():
            messages.append({"role": "system", "content": system_text})
        messages.append({"role": "user", "content": user_content})

        if args.prompt_cache_key:
            prompt_cache_key = args.prompt_cache_key
        else:
            # Stable prefix-derived routing key (NEVER include timestamps or args.out!)
            # so consecutive rounds, fixes, and meta-audits on the same static prefix hit KV cache.
            if cached_files_text:
                prefix_seed = f"{args.model}|sys:{system_text}|cache:{cached_files_text[:65536]}"
            elif system_text.strip():
                prefix_seed = f"{args.model}|sys:{system_text}|head:{prompt_text[:8192]}"
            else:
                prefix_seed = f"{args.model}|head:{prompt_text[:16384]}"
            prompt_cache_key = hashlib.sha256(prefix_seed.encode("utf-8")).hexdigest()[:16]

    stream_log_fh = None
    if args.stream_log:
        slp = Path(args.stream_log)
        slp.parent.mkdir(parents=True, exist_ok=True)
        stream_log_fh = slp.open("w", encoding="utf-8")

    t0 = time.monotonic()
    out_path = Path(args.out)
    audit_log_path = Path(args.audit_log) if args.audit_log else AUDIT_LOG_PATH

    def pause_for_budget(reason: str, est_next: int) -> int:
        elapsed_pause = round(time.monotonic() - t0, 2)
        pt, cached, uncached, ct = extract_usage_breakdown(total_usage)
        cp_path = out_path.with_suffix(out_path.suffix + ".budget_pause.json")
        cp_path.parent.mkdir(parents=True, exist_ok=True)
        cp_obj = {
            "status": "BUDGET_PAUSED",
            "reason": reason,
            "agent": args.agent,
            "model": final_model,
            "effort": args.effort,
            "turns_run": turns_run,
            "total_tool_calls": total_tool_calls,
            "usage": total_usage,
            "uncached_prompt_tokens": uncached,
            "cached_tokens": cached,
            "completion_tokens": ct,
            "est_next_turn_tokens": est_next,
            "limits": {
                "max_uncached_tokens": args.max_uncached_tokens,
                "max_total_tokens": args.max_total_tokens,
                "max_turn_tokens": args.max_turn_tokens,
            },
            "prompt_cache_key": prompt_cache_key,
            "modified_files": toolbox.modified_files if toolbox else [],
            "messages": messages,
        }
        cp_path.write_text(json.dumps(cp_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        utc_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        audit_entry = {
            "ts": utc_iso,
            "status": "BUDGET_PAUSED",
            "reason": reason,
            "agent": args.agent,
            "model": final_model,
            "effort": args.effort,
            "stream": args.stream,
            "agent_mode": args.agent_mode,
            "allow_write": args.allow_write,
            "turns": turns_run,
            "tool_calls": total_tool_calls,
            "modified_files": toolbox.modified_files if toolbox else [],
            "elapsed_s": elapsed_pause,
            "usage": total_usage,
            "est_next_turn_tokens": est_next,
            "checkpoint": str(cp_path),
            "out": str(out_path),
        }
        try:
            audit_log_path.parent.mkdir(parents=True, exist_ok=True)
            with audit_log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(audit_entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
        msg = (
            f"BUDGET_EXCEEDED_CONFIRM_REQUIRED exit_code={EXIT_BUDGET_PAUSE} "
            f"reason=\"{reason}\" turns={turns_run} tool_calls={total_tool_calls} "
            f"uncached={uncached:,}/{args.max_uncached_tokens:,} cached={cached:,} "
            f"total={pt + ct:,}/{args.max_total_tokens:,} est_next={est_next:,} "
            f"modified={len(audit_entry['modified_files'])} checkpoint={cp_path}"
        )
        print(msg, file=sys.stderr, flush=True)
        print(msg, flush=True)
        return EXIT_BUDGET_PAUSE

    try:
        max_turns = args.max_turns if args.agent_mode else 1
        for turn_offset in range(1, max_turns + 1):
            turn = prior_turns + turn_offset
            turns_run = turn

            # Compact bulky older tool results only when approaching turn token cap,
            # preserving mid-run prefix KV cache on shorter agent runs.
            if args.agent_mode and turn_offset >= 2:
                pre_est = estimate_messages_tokens(messages)
                compact_trigger = (
                    int(args.max_turn_tokens * args.compact_threshold_ratio)
                    if args.max_turn_tokens > 0
                    else (60_000 if args.compact_threshold_ratio > 0 else 0)
                )
                if pre_est >= compact_trigger:
                    reclaimed = compact_old_tool_messages(messages, args.keep_recent_tool_turns)
                    if reclaimed > 0 and not args.quiet:
                        print(
                            f"[astra] turn={turn} compacted old tool outputs (-{reclaimed:,} chars, pre_est={pre_est:,})",
                            file=sys.stderr,
                            flush=True,
                        )

            est_next = estimate_messages_tokens(messages)
            violation = check_budget_violation(
                total_usage,
                est_next,
                args.max_uncached_tokens,
                args.max_total_tokens,
                args.max_turn_tokens,
            )
            if violation:
                return pause_for_budget(violation, est_next)

            payload: dict = {
                "model": args.model,
                "messages": messages,
                "reasoning_effort": args.effort,
                "max_tokens": args.max_tokens,
            }
            if prompt_cache_key:
                payload["prompt_cache_key"] = prompt_cache_key
            if tools_schema:
                payload["tools"] = tools_schema
                payload["tool_choice"] = "auto"

            try:
                res = send_chat_completion(
                    url=args.url,
                    payload=payload,
                    stream=args.stream,
                    idle_timeout=idle_timeout,
                    turn_index=turn,
                    stream_log_file=stream_log_fh,
                    quiet=args.quiet,
                    api_key=args.api_key,
                )
            except Exception as e:
                print(f"Request failed on turn {turn}: {e}", file=sys.stderr)
                return 3

            final_model = res.get("model") or final_model
            turn_usage = res.get("usage") or {}
            merge_usage(total_usage, turn_usage)
            content = res.get("content") or ""
            tool_calls = res.get("tool_calls") or []

            if not args.quiet:
                pt, cached, uncached, ct = extract_usage_breakdown(total_usage)
                t_pt, t_cached, t_uncached, t_ct = extract_usage_breakdown(turn_usage)
                hit_pct = (100.0 * cached / pt) if pt > 0 else 0.0
                print(
                    f"[astra] turn={turn} done: turn_uncached={t_uncached:,} cum_uncached={uncached:,}/{args.max_uncached_tokens:,} "
                    f"cache_hit={hit_pct:.1f}% cum_total={pt + ct:,}/{args.max_total_tokens:,}",
                    file=sys.stderr,
                    flush=True,
                )

            if content.strip():
                all_turn_contents.append(content)
                final_content = content

            if not args.agent_mode or not tool_calls:
                break

            assistant_msg: dict = {
                "role": "assistant",
                "content": content if content else None,
                "tool_calls": tool_calls,
            }
            messages.append(assistant_msg)

            for tc in tool_calls:
                total_tool_calls += 1
                tc_id = tc.get("id") or f"call_{turn}_{total_tool_calls}"
                fn = tc.get("function") or {}
                fn_name = fn.get("name") or ""
                fn_args = fn.get("arguments") or "{}"
                if not args.quiet:
                    preview = fn_args.replace("\n", " ")[:140]
                    print(
                        f"[astra] turn={turn} tool #{total_tool_calls}: {fn_name}({preview})",
                        file=sys.stderr,
                        flush=True,
                    )
                tool_result = toolbox.execute(fn_name, fn_args)
                remaining_turns = max_turns - turn_offset
                if remaining_turns <= 3 and tc is tool_calls[-1]:
                    tool_result += (
                        f"\n\n[SYSTEM TURN BUDGET WARNING: Only {remaining_turns} turn(s) left. "
                        "Finish work and write your concise final summary now.]"
                    )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "name": fn_name,
                        "content": tool_result,
                    }
                )

            # Post-turn hard budget guard before continuing loop
            post_violation = check_budget_violation(
                total_usage,
                0,
                args.max_uncached_tokens,
                args.max_total_tokens,
                args.max_turn_tokens,
            )
            if post_violation:
                return pause_for_budget(post_violation, estimate_messages_tokens(messages))
        else:
            if args.agent_mode and not final_content.strip():
                compact_old_tool_messages(messages, args.keep_recent_tool_turns)
                est_synth = estimate_messages_tokens(messages)
                synth_violation = check_budget_violation(
                    total_usage,
                    est_synth,
                    args.max_uncached_tokens,
                    args.max_total_tokens,
                    args.max_turn_tokens,
                )
                if synth_violation:
                    return pause_for_budget(synth_violation, est_synth)
                if not args.quiet:
                    print(
                        f"[astra] reached max_turns={max_turns}; running final no-tools synthesis turn...",
                        file=sys.stderr,
                        flush=True,
                    )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Tool-call turn budget is exhausted. Do NOT request any further tools. "
                            "Synthesize every verified finding/edit you performed into the final report now."
                        ),
                    }
                )
                turns_run += 1
                synth_payload = {
                    "model": args.model,
                    "messages": messages,
                    "reasoning_effort": args.effort,
                    "max_tokens": args.max_tokens,
                }
                if prompt_cache_key:
                    synth_payload["prompt_cache_key"] = prompt_cache_key
                res = send_chat_completion(
                    url=args.url,
                    payload=synth_payload,
                    stream=args.stream,
                    idle_timeout=idle_timeout,
                    turn_index=turns_run,
                    stream_log_file=stream_log_fh,
                    quiet=args.quiet,
                    api_key=args.api_key,
                )
                final_model = res.get("model") or final_model
                merge_usage(total_usage, res.get("usage") or {})
                final_content = res.get("content") or "\n\n".join(all_turn_contents)
    finally:
        if stream_log_fh is not None:
            stream_log_fh.close()

    elapsed_s = round(time.monotonic() - t0, 2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(final_content, encoding="utf-8")

    utc_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    receipt_seed = f"{utc_iso}|{out_path}|{len(final_content)}|{json.dumps(total_usage, sort_keys=True)}"
    receipt_id = hashlib.sha256(receipt_seed.encode("utf-8")).hexdigest()[:8]

    audit_entry = {
        "ts": utc_iso,
        "receipt": receipt_id,
        "agent": args.agent,
        "model": final_model,
        "effort": args.effort,
        "stream": args.stream,
        "agent_mode": args.agent_mode,
        "allow_write": args.allow_write,
        "turns": turns_run,
        "tool_calls": total_tool_calls,
        "modified_files": toolbox.modified_files if toolbox else [],
        "elapsed_s": elapsed_s,
        "files": len([f for f in (args.file or []) if f and f.strip()]) + len([f for f in (args.cache_file or []) if f and f.strip()]),
        "cache_files": len([f for f in (args.cache_file or []) if f and f.strip()]),
        "prompt_cache_key": prompt_cache_key,
        "images": [str(p) for p in image_paths],
        "chars": len(final_content),
        "usage": total_usage,
        "out": str(out_path),
    }
    try:
        audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        with audit_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(audit_entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"Warning: failed to write audit log: {e}", file=sys.stderr)

    print(
        f"OK RECEIPT={receipt_id} model={final_model} "
        f"effort={args.effort} stream={args.stream} agent_mode={args.agent_mode} "
        f"turns={turns_run} tool_calls={total_tool_calls} modified={len(audit_entry['modified_files'])} "
        f"elapsed={elapsed_s}s files={audit_entry['files']} "
        f"images={len(image_paths)} chars={len(final_content)} usage={total_usage} out={out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
