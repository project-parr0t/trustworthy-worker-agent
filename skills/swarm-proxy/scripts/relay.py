#!/usr/bin/env python3
"""One immutable AGY swarm packet, one provider request, one verifiable answer."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

PROVIDERS = ("claude", "opencodex")
DEFAULT_URL = "http://127.0.0.1:10100/v1/chat/completions"
MAX_PACKET = 1024 * 1024
MAX_RESPONSE = 8 * 1024 * 1024


class RelayError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise RelayError(message)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def read_packet(path: Path, provider: str):
    require(path.is_file() and path.stat().st_size <= MAX_PACKET, "invalid packet or over 1 MiB")
    raw = path.read_bytes()
    packet = json.loads(raw.decode("utf-8-sig"))
    require(isinstance(packet, dict) and set(packet) <= {"provider", "model", "prompt", "effort"},
            "expected a packet with provider, model, prompt and optional effort")
    require(packet.get("provider") == provider, "wrong provider for this agent")
    model = packet.get("model")
    require(isinstance(model, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,159}", model),
            "invalid model ID")
    require(isinstance(packet.get("prompt"), str) and packet["prompt"].strip(), "empty prompt")
    require("effort" not in packet or packet["effort"] in ("low", "medium", "high", "xhigh", "max"),
            "invalid effort")
    return packet, digest(raw)


def check_model(provider, requested, reported):
    require(isinstance(reported, str) and reported, "provider did not identify the model")
    if reported == requested:
        return
    if provider == "claude" and requested in ("sonnet", "opus", "haiku", "fable"):
        if reported.startswith("claude-") and requested in reported.split("-"):
            return
    if provider == "opencodex" and requested.startswith("openai/") and requested[7:] == reported:
        return
    raise RelayError("target model mismatch; check the provider's exact model ID")


def call_claude(packet, timeout):
    binary = shutil.which(os.environ.get("TWA_CLAUDE_BIN") or "claude")
    require(binary, "Claude CLI unavailable; check PATH or TWA_CLAUDE_BIN")
    argv = [str(Path(binary).resolve()), "-p", "--output-format", "json", "--model", packet["model"],
            "--no-session-persistence", "--tools", "", "--strict-mcp-config",
            "--disallowedTools", "mcp__*", "--disable-slash-commands", "--setting-sources", "user",
            "--max-turns", "1"]
    if "effort" in packet:
        argv.extend(["--effort", packet["effort"]])
    # Preserve the user's CLI authentication. No project settings or packet text on argv.
    with tempfile.TemporaryDirectory(prefix="twa-claude-") as cwd:
        proc = subprocess.run(argv, input=packet["prompt"].encode("utf-8"), cwd=cwd,
                              capture_output=True, timeout=timeout, shell=False, check=False)
    require(proc.returncode == 0, f"Claude CLI exited {proc.returncode}; check CLI login and model")
    require(len(proc.stdout) <= MAX_RESPONSE, "Claude response too large")
    data = json.loads(proc.stdout.decode("utf-8-sig"))
    require(isinstance(data, dict) and data.get("type") == "result"
            and data.get("subtype") == "success" and not data.get("is_error")
            and data.get("stop_reason") in (None, "end_turn", "stop_sequence"),
            "Claude returned an error or unfinished response")
    models = data.get("modelUsage") or {}
    reported = data.get("model")
    if not reported and isinstance(models, dict) and len(models) == 1:
        reported = next(iter(models))
    return data.get("result"), reported, data.get("usage")


def call_opencodex(packet, timeout):
    # A packet cannot change the endpoint, choose credentials or enable tools.
    url = urlsplit(os.environ.get("TWA_OPENCODEX_URL") or DEFAULT_URL)
    require(url.hostname and url.scheme in ("https", "http") and not url.username and not url.password
            and not url.query and not url.fragment, "invalid OpenCodex endpoint")
    if url.scheme == "http":
        try:
            local = url.hostname == "localhost" or ipaddress.ip_address(url.hostname).is_loopback
        except ValueError:
            local = False
        require(local, "non-local OpenCodex endpoints require HTTPS")
    client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    key = os.environ.get("TWA_OPENCODEX_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    payload = {"model": packet["model"], "stream": False,
               "messages": [{"role": "user", "content": packet["prompt"]}]}
    if "effort" in packet:
        payload["reasoning_effort"] = packet["effort"]
    conn = client(url.hostname, url.port, timeout=timeout)
    try:
        conn.request("POST", url.path or "/v1/chat/completions", body=encode(payload), headers=headers)
        response = conn.getresponse()
        require(response.status == 200, f"OpenCodex HTTP {response.status}")
        raw = response.read(MAX_RESPONSE + 1)
        require(len(raw) <= MAX_RESPONSE, "OpenCodex response too large")
    finally:
        conn.close()
    data = json.loads(raw.decode("utf-8"))
    require(isinstance(data, dict) and not data.get("error"), "OpenCodex returned an error")
    choices = data.get("choices")
    require(isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict),
            "expected one OpenCodex choice")
    choice = choices[0]
    msg = choice.get("message")
    require(choice.get("finish_reason") == "stop" and isinstance(msg, dict)
            and not any(msg.get(k) for k in ("tool_calls", "function_call", "refusal")),
            "OpenCodex returned an unfinished response, refusal or tool request")
    return msg.get("content"), data.get("model"), data.get("usage")


def run(packet, packet_hash, directory, timeout):
    # An exclusive reservation survives timeouts and crashes to prevent double billing.
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        raise RelayError("job already reserved; verify it or inspect the failure before resubmitting")
    call = call_claude if packet["provider"] == "claude" else call_opencodex
    text, actual, usage = call(packet, timeout)
    check_model(packet["provider"], packet["model"], actual)
    require(isinstance(text, str) and text.strip(), "empty target answer")
    raw = text.encode("utf-8")
    metadata = {"provider": packet["provider"], "requested_model": packet["model"],
                "reported_model": actual, "packet_sha256": packet_hash, "answer_sha256": digest(raw)}
    if isinstance(usage, dict):
        metadata["usage"] = {k: v for k, v in usage.items() if isinstance(v, int) and k.endswith("_tokens")}
    with (directory / "answer.md").open("xb") as handle:
        handle.write(raw)
    with (directory / "receipt.json").open("xb") as handle:
        handle.write(encode(metadata))


def verify(packet, packet_hash, directory, expected=None):
    raw = (directory / "receipt.json").read_bytes()
    receipt = digest(raw)
    if expected is not None:
        require(expected == receipt, "receipt mismatch")
    meta = json.loads(raw.decode("utf-8"))
    require(isinstance(meta, dict) and meta.get("packet_sha256") == packet_hash
            and meta.get("provider") == packet["provider"] and meta.get("requested_model") == packet["model"],
            "packet or target changed")
    check_model(packet["provider"], packet["model"], meta.get("reported_model"))
    answer = (directory / "answer.md").read_bytes()
    require(answer.strip() and digest(answer) == meta.get("answer_sha256"), "answer mismatch")
    return {"receipt": receipt, "provider": meta["provider"], "model": meta["reported_model"],
            "answer": str(directory / "answer.md")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify"))
    parser.add_argument("--provider", required=True, choices=PROVIDERS)
    parser.add_argument("--packet", required=True, type=Path)
    parser.add_argument("--receipt", help="receipt returned by run, required for offline verification")
    parser.add_argument("--timeout", type=int, default=300, help="CLI runtime or HTTP socket timeout in seconds")
    args = parser.parse_args(argv)
    try:
        require(1 <= args.timeout <= 3600, "timeout must be 1..3600 seconds")
        path = args.packet.absolute()
        directory = path.with_name(path.name + ".result")
        require(not path.is_symlink() and not directory.is_symlink(), "expected ordinary artifact paths")
        packet, packet_hash = read_packet(path, args.provider)
        if args.action == "run":
            require(args.receipt is None, "use verify with a receipt")
            run(packet, packet_hash, directory, args.timeout)
            require(digest(path.read_bytes()) == packet_hash, "packet changed in flight")
        else:
            require(args.receipt, "missing receipt for verification")
        print(json.dumps(verify(packet, packet_hash, directory, args.receipt)))
        return 0
    except RelayError as exc:
        print(f"RELAY_FAILED: {exc}", file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError, http.client.HTTPException) as exc:
        # Provider responses and process arguments can contain confidential material.
        print(f"RELAY_FAILED: {type(exc).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
