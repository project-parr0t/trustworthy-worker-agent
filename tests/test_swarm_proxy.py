"""Offline transport and host-event tests. No real CLI credentials or provider calls."""
import concurrent.futures
import contextlib
import http.server
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_hooks_and_generalization import REPO_ROOT, run_hook

SCRIPT = REPO_ROOT / "skills" / "swarm-proxy" / "scripts" / "relay.py"
spec = importlib.util.spec_from_file_location("relay", SCRIPT)
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)


class ProxyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.packet = self.base / "한글 packet.json"
        self.directory = self.base / (self.packet.name + ".result")
        self.prompt = "다음 줄을 그대로 확인해 주세요.\n'$variable & | ; ✨'"
        self.answer = "대상 모델의 답변\r\n  exact trailing whitespace  \n"
        self.claude = {"type": "result", "subtype": "success", "is_error": False,
                       "modelUsage": {"claude-sonnet-4-6": {}}, "result": self.answer}
        self.write_packet()

    def write_packet(self, provider="claude", model="sonnet", **extra):
        self.packet.write_bytes(relay.encode(dict(provider=provider, model=model, prompt=self.prompt, **extra)))

    def cli(self, *args, provider="claude", action="run", success=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = relay.main([action, "--provider", provider, "--packet", str(self.packet), *args])
        self.assertEqual(status, 0 if success else 1, err.getvalue())
        self.assertNotIn(self.prompt, out.getvalue() + err.getvalue())
        if success:
            return json.loads(out.getvalue())
        self.assertEqual(out.getvalue(), "")
        return err.getvalue()

    def test_claude_exact_transport_replay_and_verification(self):
        def cli(argv, **options):
            self.assertEqual(options["input"], self.prompt.encode())
            self.assertNotIn(self.prompt, str(argv))
            self.assertFalse(options["shell"])
            self.assertEqual(argv[argv.index("--tools") + 1], "")
            self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
            self.assertIn("--no-session-persistence", argv)
            self.assertIn("--strict-mcp-config", argv)
            self.assertIn("--disallowedTools", argv)
            return subprocess.CompletedProcess(argv, 0, relay.encode(self.claude))
        with patch.object(relay.shutil, "which", return_value=sys.executable), \
                patch.object(relay.subprocess, "run", side_effect=cli) as process:
            result = self.cli()
            self.assertEqual(Path(result["answer"]).read_bytes(), self.answer.encode())
            self.assertEqual(result["model"], "claude-sonnet-4-6")
            receipt = result["receipt"]
            self.assertEqual(self.cli("--receipt", receipt, action="verify"), result)
            self.cli(success=False)
            process.assert_called_once()
        self.cli("--receipt", "bad", action="verify", success=False)
        self.write_packet(model="opus")
        self.cli("--receipt", receipt, action="verify", success=False)
        self.write_packet()
        Path(result["answer"]).write_text("different", encoding="utf-8")
        self.cli("--receipt", receipt, action="verify", success=False)

    def test_claude_errors_do_not_fall_back(self):
        for response in (dict(self.claude, is_error=True), dict(self.claude, result=" "),
                         dict(self.claude, stop_reason="max_tokens"), dict(self.claude, modelUsage={}),
                         dict(self.claude, modelUsage={"claude-opus-4-6": {}})):
            self.packet = self.base / f"case{len(list(self.base.iterdir()))}.json"
            self.write_packet()
            with patch.object(relay.shutil, "which", return_value=sys.executable), \
                    patch.object(relay.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, relay.encode(response))), \
                    patch.object(relay, "call_opencodex") as other:
                self.cli(success=False)
                other.assert_not_called()
            self.assertFalse((self.base / (self.packet.name + ".result") / "receipt.json").exists())

    def test_missing_cli_timeout_and_redacted_error(self):
        with patch.object(relay.shutil, "which", return_value=None):
            self.assertIn("unavailable", self.cli(success=False))
        self.packet = self.base / "timeout.json"
        self.write_packet()
        with patch.object(relay.shutil, "which", return_value=sys.executable), \
                patch.object(relay.subprocess, "run", side_effect=subprocess.TimeoutExpired(self.prompt, 1)):
            self.assertIn("TimeoutExpired", self.cli(success=False))

    def test_invalid_packets_cannot_launch(self):
        with patch.object(relay, "call_claude") as a, patch.object(relay, "call_opencodex") as b:
            self.cli(provider="opencodex", success=False)
            self.write_packet(url="http://invalid.example")
            self.cli(success=False)
            self.write_packet(model="--help")
            self.cli(success=False)
            self.write_packet(allow_shell=True)
            self.cli(success=False)
            self.packet.write_bytes(b"{")
            self.cli(success=False)
            self.assertFalse(self.directory.exists())
            a.assert_not_called()
            b.assert_not_called()

    def test_single_reservation_under_concurrency(self):
        packet, sha = relay.read_packet(self.packet, "claude")
        def start(_):
            try:
                relay.run(packet, sha, self.directory, 10)
                return True
            except relay.RelayError:
                return False
        with patch.object(relay, "call_claude", return_value=(self.answer, "sonnet", {})) as call:
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                self.assertEqual(sum(pool.map(start, range(5))), 1)
            call.assert_called_once()
        self.assertTrue(relay.verify(packet, sha, self.directory)["receipt"])

    def test_opencodex_http_entrypoint_and_failures(self):
        received = []
        message = {"role": "assistant", "content": self.answer}
        reply = {"model": "gpt-example", "choices": [{"finish_reason": "stop", "message": message}]}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                received.append((self.path, self.headers.get("Authorization"),
                                 json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(self.server.status)
                self.end_headers()
                self.wfile.write(relay.encode(reply))

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.status = 200
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                env = dict(os.environ, TWA_OPENCODEX_API_KEY="test-token",
                           TWA_OPENCODEX_URL=f"http://127.0.0.1:{server.server_port}/v1/chat/completions")
                def invoke():
                    return subprocess.run([sys.executable, str(SCRIPT), "run", "--provider", "opencodex",
                                           "--packet", str(self.packet)], env=env, capture_output=True, timeout=10)
                self.write_packet("opencodex", "gpt-example", effort="medium")
                proc = invoke()
                self.assertEqual(proc.returncode, 0, proc.stderr)
                result = json.loads(proc.stdout)
                self.assertEqual(Path(result["answer"]).read_bytes(), self.answer.encode())
                self.assertEqual(self.cli("--receipt", result["receipt"], provider="opencodex", action="verify"), result)
                self.assertEqual(received, [("/v1/chat/completions", "Bearer test-token",
                    {"model": "gpt-example", "stream": False, "reasoning_effort": "medium",
                     "messages": [{"role": "user", "content": self.prompt}]})])
                for i, (code, model, finish) in enumerate(((200, "different", "stop"), (200, "gpt-example", "length"),
                                                           (200, "gpt-example", "tool_calls"), (401, "gpt-example", "stop"))):
                    server.status = code
                    reply["model"] = model
                    reply["choices"][0]["finish_reason"] = finish
                    self.packet = self.base / f"bad{i}.json"
                    self.write_packet("opencodex", "gpt-example")
                    proc = invoke()
                    self.assertEqual(proc.returncode, 1)
                    self.assertNotIn(b"test-token", proc.stderr)
                    self.assertEqual(proc.stdout, b"")
                self.assertEqual(len(received), 5)
            finally:
                server.shutdown()
                thread.join()


class HostTests(unittest.TestCase):
    def test_subagent_metadata(self):
        for provider in relay.PROVIDERS:
            name = provider + "-proxy"
            text = (REPO_ROOT / "agents" / (name + ".md")).read_text(encoding="utf-8")
            header, body = text.split("---\n")[1:]
            for field in ("name: " + name, "mainAgent: false", "subagent: true", "model: flash",
                          "inheritMcp: false", "commandExecutionPolicy: sandbox"):
                self.assertIn(field, header)
            self.assertEqual(header.split("tools:\n")[1].splitlines(), ["  - run_command", "  - send_message"])
            self.assertIn("run --provider " + provider, body)

    def test_mixed_batched_invocation(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, data = Path(d) / "workspace", Path(d) / "state"
            workspace.mkdir()
            def dispatch(items, event="PreToolUse", prompt="Implement"):
                return run_hook({"hookEventName": event, "conversationId": "mixed", "cwd": str(workspace),
                                 "lastUserInput": prompt, "toolCall": {"name": "invoke_subagent", "id": "s",
                                 "args": {"Subagents": items}}}, plugin_data=data)
            specs = [{"TypeName": p + "-proxy", "Prompt": "Relay only", "Role": "Auditor " + p}
                     for p in relay.PROVIDERS]
            self.assertEqual(dispatch(specs)["decision"], "allow")
            dispatch(specs, "PostToolUse")
            killed = {"hookEventName": "PostToolUse", "conversationId": "mixed", "cwd": str(workspace),
                      "toolCall": {"name": "manage_subagents", "id": "k", "args": {"Action": "kill_all"}}}
            run_hook(killed, plugin_data=data)
            summary = dispatch([], "PreInvocation", "Continue")
            self.assertIn("ABORTED_AUDITS(2)", str(summary))
            report = Path(d) / "audit.md"
            for role, remaining in (("unknown", 2), ("Auditor claude", 1), ("Auditor opencodex", 0)):
                report.write_text(f"AUDIT_ROLE: {role}\nVERDICT: PASS\n", encoding="utf-8")
                run_hook(dict(killed, artifactDirectoryPath=d, workspacePaths=[str(workspace)],
                              toolCall={"id": "report", "name": "write_file", "args": {"Path": str(report)}}),
                         plugin_data=data)
                summary = str(dispatch([], "PreInvocation", "Continue"))
                if remaining:
                    self.assertIn(f"ABORTED_AUDITS({remaining})", summary)
                else:
                    self.assertNotIn("ABORTED_AUDITS", summary)
            for invalid in ([], [specs[0], None], [specs[0], {"TypeName": "self"}]):
                self.assertEqual(dispatch(invalid)["decision"], "deny")
            self.assertEqual(dispatch(specs, prompt="Read-only review")["decision"], "force_ask")
            self.assertEqual(dispatch(specs + [{"TypeName": "self", "Prompt": "Edit"}])["decision"], "deny")

    def test_review_only_and_neutral_resumption(self):
        with tempfile.TemporaryDirectory() as d:
            def turn(prompt):
                return str(run_hook({"hookEventName": "PreInvocation", "conversationId": "review",
                                     "invocationNum": 0, "lastUserInput": prompt}, plugin_data=Path(d)))
            self.assertIn("READ_ONLY_AUDIT_LOCK", turn("1:1 전수 검토만 해줘."))
            self.assertIn("FIDELITY_LOCK", turn("계속해"))
            self.assertIn("FIDELITY_LOCK", turn("Proceed."))
            self.assertNotIn("READ_ONLY_AUDIT_LOCK", turn("이제 코드를 수정해줘."))

    def test_failed_suite_survives_compile(self):
        with tempfile.TemporaryDirectory() as d:
            def post(command, error=""):
                run_hook({"hookEventName": "PostToolUse", "conversationId": "test", "error": error,
                          "toolCall": {"name": "run_command", "args": {"CommandLine": command}}},
                         plugin_data=Path(d))
            def state():
                return str(run_hook({"hookEventName": "PreInvocation", "conversationId": "test",
                                     "invocationNum": 0, "lastUserInput": "continue"}, plugin_data=Path(d)))
            post("python -m unittest", "1 failure")
            post("python -m py_compile calc.py")
            self.assertIn("FAILED_VERIFICATION_UNRESOLVED", state())
            post("python -m unittest")
            self.assertNotIn("FAILED_VERIFICATION_UNRESOLVED", state())


if __name__ == "__main__":
    unittest.main()
