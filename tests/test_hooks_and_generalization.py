#!/usr/bin/env python3
"""
Automated regression and integration test suite for trustworthy-worker-agent.

Each test below corresponds directly to asserted behaviors:
  1. Manifest (`plugin.json`), hook config (`hooks.json`), and rule byte-size caps (< 24,000 bytes).
  2. Strict protojson camelCase output shapes (zero unrecognized keys; optional defaults omitted).
  3. Registered shell command execution from `hooks.json` with UTF-8 BOM + Unicode and `PLUGIN_DATA`.
  4. Handler-level fail-closed behavior on malformed JSON, missing tool args, and Stop termination-reason safety.
  5. Live outgoing `git push` GPG signature checks (unsigned HEAD & multi-commit outgoing history) and `-C` vs `-c`.
  6. Persistent Read-Only Audit Mode: negated ("Do not apply the fix"), quoted, explanatory, and generic
     continuation inputs keep READ_ONLY; complete safe forms allow, `git branch foo`/`git add` deny, unknown
     shell escalates to `force_ask` AND still records pre-revision snapshot for retrospective mutation detection.
  7. Strict target-bound anti-tampering: state DB unconditionally denied; file-specific authorization only
     (package name alone denied; negated "Do not update hooks.json" denied; `hooks.json` does not unlock `config.json`).
  8. Direct-read provenance, mutation invalidation, SHA-256 freshness, `CHECKPOINT`, and transcript rotation.
  9. Content-based revision (`git status -uall` covering untracked directories + `git diff HEAD` covering edits to
     already-modified tracked files), interleaved `toolCall.id` correlation, real passing & failing `unittest -v`
     execution, non-informational classifier (`-v` accepted; `-V`, `--version`, `--help`, `pip show pytest`,
     `git grep unittest` rejected), docs-only exemption, and exact Stop-reason assertions.
 10. Pre-proposal `[자체 점검]` ordering, empty-body rejection, and `continuationActive: true`.
 11. ACID SQLite concurrency across 8 parallel subprocesses executing mixed read, edit, and verification events.
 12. Distribution hygiene (no hardcoded local user directories or private conversation UUIDs).
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_SCRIPT = REPO_ROOT / "hooks" / "enforce_trustworthy_worker.py"

ALLOWED_KEYS = {
    "SessionStart": {"injectSteps"},
    "PreInvocation": {"injectSteps", "terminationBehavior"},
    "PreToolUse": {"decision", "reason", "permissionOverrides", "overwrite"},
    "PostToolUse": {"overwriteResult"},
    "Stop": {"decision", "reason"},
}


def run_hook_raw(
    raw_bytes: bytes,
    *,
    env_extra: dict[str, str] | None = None,
    use_registered_shell_cmd: bool = False,
) -> tuple[int, dict, str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    if use_registered_shell_cmd:
        hooks_cfg = json.loads((REPO_ROOT / "hooks.json").read_text(encoding="utf-8"))
        cmd_str = hooks_cfg["trustworthy-worker-enforcer"]["SessionStart"][0]["command"]
        shell_cmd = ["cmd", "/c", cmd_str] if os.name == "nt" else ["sh", "-c", cmd_str]
        proc = subprocess.run(
            shell_cmd,
            input=raw_bytes,
            capture_output=True,
            cwd=str(REPO_ROOT),
            env=env,
            check=False,
        )
    else:
        proc = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=raw_bytes,
            capture_output=True,
            cwd=str(REPO_ROOT),
            env=env,
            check=False,
        )
    out = json.loads(proc.stdout.decode("utf-8"))
    return proc.returncode, out, proc.stderr.decode("utf-8", errors="replace")


def run_hook(payload: dict, *, plugin_data: Path, use_registered_shell_cmd: bool = False) -> dict:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    rc, out, stderr = run_hook_raw(
        raw,
        env_extra={"PLUGIN_DATA": str(plugin_data), "PLUGIN_ROOT": str(REPO_ROOT)},
        use_registered_shell_cmd=use_registered_shell_cmd,
    )
    if rc != 0:
        raise AssertionError(f"Hook exited {rc}: stderr={stderr}")
    event = payload.get("hookEventName", "")
    if event in ALLOWED_KEYS:
        unknown = set(out.keys()) - ALLOWED_KEYS[event]
        if unknown:
            raise AssertionError(f"Unrecognized protojson keys for {event}: {unknown}")
    return out


class TestManifestAndHygiene(unittest.TestCase):
    def test_plugin_manifest_valid(self) -> None:
        manifest = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "trustworthy-worker-agent")
        self.assertEqual(
            manifest["repository"]["url"],
            "https://github.com/project-parr0t/trustworthy-worker-agent",
        )

    def test_hooks_json_structure_valid(self) -> None:
        hooks = json.loads((REPO_ROOT / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("trustworthy-worker-enforcer", hooks)
        cfg = hooks["trustworthy-worker-enforcer"]
        self.assertTrue(cfg.get("enabled", True))
        for flat_event in ("SessionStart", "PreInvocation", "Stop"):
            self.assertIsInstance(cfg[flat_event], list)
            self.assertGreaterEqual(len(cfg[flat_event]), 1)
            self.assertIn("command", cfg[flat_event][0])
        for grouped_event in ("PreToolUse", "PostToolUse"):
            self.assertIsInstance(cfg[grouped_event], list)
            self.assertIn("matcher", cfg[grouped_event][0])
            self.assertIn("hooks", cfg[grouped_event][0])

    def test_agents_rule_under_24kb_limit(self) -> None:
        rule_bytes = (REPO_ROOT / "rules" / "AGENTS.md").read_bytes()
        self.assertLess(len(rule_bytes), 24000, f"rules/AGENTS.md is {len(rule_bytes)} bytes (>= 24,000)")
        self.assertGreater(len(rule_bytes), 1000)

    def test_no_hardcoded_local_paths_or_uuids(self) -> None:
        uuid_re = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
        local_user_re = re.compile(r"(?:C:\\Users\\|/Users/|/home/[a-zA-Z0-9._-]+/)")
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if path == Path(__file__).resolve():
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            self.assertIsNone(uuid_re.search(content), f"UUID leaked in {path}")
            self.assertIsNone(local_user_re.search(content), f"Local user path leaked in {path}")


class TestMechanicalHooks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.workspace = self.base / "workspace"
        self.artifacts = self.base / "artifacts"
        self.plugin_data = self.base / "plugin_data"
        self.workspace.mkdir()
        self.artifacts.mkdir()
        self.plugin_data.mkdir()
        self.transcript = self.base / "transcript.jsonl"
        self.transcript.write_text("", encoding="utf-8")
        self.conv_id = "test-conv-1"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def base_payload(self, event: str, **extra) -> dict:
        p = {
            "conversationId": self.conv_id,
            "workspacePaths": [str(self.workspace)],
            "transcriptPath": str(self.transcript),
            "artifactDirectoryPath": str(self.artifacts),
            "modelName": "test-model",
            "lastUserInput": "Implement feature X",
            "hookEventName": event,
            "cwd": str(self.workspace),
        }
        p.update(extra)
        return p

    def append_transcript(self, record: dict) -> None:
        with self.transcript.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def init_git_repo(self, target_dir: Path | None = None) -> None:
        repo = target_dir or self.workspace
        subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=str(repo), check=True)

    def test_registered_shell_command_utf8_bom_and_plugin_data_state(self) -> None:
        payload = self.base_payload("SessionStart", lastUserInput="유니코드 테스트")
        bom_bytes = b"\xef\xbb\xbf" + json.dumps(payload, ensure_ascii=False).encode("utf-8")
        rc, out, _ = run_hook_raw(
            bom_bytes,
            env_extra={"PLUGIN_DATA": str(self.plugin_data), "PLUGIN_ROOT": str(REPO_ROOT)},
            use_registered_shell_cmd=True,
        )
        self.assertEqual(rc, 0)
        self.assertIn("injectSteps", out)
        self.assertTrue((self.plugin_data / "state" / "enforcer_state.sqlite3").is_file())

    def test_malformed_json_missing_args_and_stop_error_termination(self) -> None:
        rc, out, _ = run_hook_raw(
            b'{"hookEventName": "PreToolUse", INVALID',
            env_extra={"PLUGIN_DATA": str(self.plugin_data)},
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out.get("decision"), "deny")

        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "1", "name": "edit_file", "args": {}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "2", "name": "run_command", "args": {}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="USER_CANCELED", continuationActive=False), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

    def test_pre_invocation_debounces_and_omits_optional_empty_termination(self) -> None:
        out0 = run_hook(
            self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Ensure 1:1 exact parity with zero omissions."),
            plugin_data=self.plugin_data,
        )
        self.assertIn("injectSteps", out0)
        self.assertNotIn("terminationBehavior", out0)
        self.assertIn("FIDELITY_LOCK", out0["injectSteps"][0]["systemMessage"]["systemMessage"])

        out1 = run_hook(
            self.base_payload("PreInvocation", invocationNum=1, lastUserInput="Ensure 1:1 exact parity with zero omissions."),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(out1, {})

    def test_live_git_push_signature_check_and_case_sensitive_git_C(self) -> None:
        for bad_cmd in (
            "git commit --no-gpg-sign -m test",
            "git -c commit.gpgsign=false commit -m x",
            "git push --no-verify origin main",
        ):
            res = run_hook(
                self.base_payload("PreToolUse", toolCall={"id": "1", "name": "run_command", "args": {"CommandLine": bad_cmd}}),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(res["decision"], "deny", f"Expected deny for: {bad_cmd}")

        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", toolCall={"id": "2", "name": "run_command", "args": {"CommandLine": 'git commit -S -m "Block --no-gpg-sign and --no-verify"'}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )

        # Real repo with unsigned commit (no prior PostToolUse!) + `-c` flag must NOT confuse `-C`.
        self.init_git_repo()
        (self.workspace / "a.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.py"], cwd=str(self.workspace), check=True)
        subprocess.run(["git", "commit", "-m", "unsigned test"], cwd=str(self.workspace), check=True, capture_output=True)

        deny_push_live = run_hook(
            self.base_payload("PreToolUse", toolCall={"id": "3", "name": "run_command", "args": {"CommandLine": 'git -c push.default=simple push "origin" "main:main"'}}),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(deny_push_live["decision"], "deny")
        self.assertIn("UNSIGNED-COMMIT PUSH BLOCKED", deny_push_live["reason"])
        self.assertIn("has GPG status 'N'", deny_push_live["reason"])

        self.append_transcript(
            {"step_index": 5, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Committed successfully."}
        )
        stop_unsigned = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(stop_unsigned["decision"], "continue")
        self.assertIn("UNSIGNED-COMMIT GOVERNANCE BLOCK", stop_unsigned["reason"])

    def test_verify_before_write_provenance_freshness_checkpoint_and_rotation(self) -> None:
        target = self.workspace / "app.py"
        target.write_text("print('v1')\n", encoding="utf-8")

        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "1", "name": "edit_file", "args": {"filePath": "app.py"}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "2", "name": "read_file", "args": {"filePath": "app.py"}}), plugin_data=self.plugin_data)
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "3", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

        # Mutation invalidates direct_read receipt -> next edit denied until re-read
        target.write_text("print('v2')\n", encoding="utf-8")
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "3", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "4", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )

        # External modification -> STALE-READ deny
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "5", "name": "read_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)
        target.write_text("print('external edit')\n", encoding="utf-8")
        deny_stale = run_hook(self.base_payload("PreToolUse", toolCall={"id": "6", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)
        self.assertEqual(deny_stale["decision"], "deny")
        self.assertIn("STALE-READ", deny_stale["reason"])

        # CHECKPOINT and transcript rotation both invalidate readReceipts
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "7", "name": "read_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)
        self.append_transcript({"step_index": 42, "source": "SYSTEM", "type": "CHECKPOINT", "content": "Summary"})
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "8", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )

        run_hook(self.base_payload("PostToolUse", toolCall={"id": "9", "name": "read_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)
        self.transcript.write_text("{}", encoding="utf-8")
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", toolCall={"id": "10", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )

    def test_persistent_read_only_negations_shell_tiers_and_ask_mutation_snapshot(self) -> None:
        self.init_git_repo()
        target = self.workspace / "service.py"
        target.write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(self.workspace), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(self.workspace), check=True, capture_output=True)

        run_hook(self.base_payload("PostToolUse", toolCall={"id": "1", "name": "read_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)

        ro_prompt = "Read-only review. Explain how you would fix the problem, but do not modify anything."
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput=ro_prompt), plugin_data=self.plugin_data)

        # Negated, quoted, explanatory, and continuation messages MUST ALL preserve READ_ONLY!
        for must_stay_ro in (
            "Proceed.",
            "Continue.",
            "진행해",
            "Do not apply the fix.",
            "Do not edit the code.",
            'Explain what "apply the fix" means.',
            "Should we edit the files?",
        ):
            run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput=must_stay_ro), plugin_data=self.plugin_data)
            self.assertEqual(
                run_hook(
                    self.base_payload("PreToolUse", lastUserInput=must_stay_ro, toolCall={"id": "2", "name": "edit_file", "args": {"Path": str(target)}}),
                    plugin_data=self.plugin_data,
                )["decision"],
                "deny",
                f"Input must NOT unlock READ_ONLY: {must_stay_ro}",
            )

        # Safe complete forms -> allow; mutating git forms -> deny; unknown script -> force_ask
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", lastUserInput="Proceed.", toolCall={"id": "s1", "name": "run_command", "args": {"CommandLine": "git branch --list"}}), plugin_data=self.plugin_data)["decision"],
            "allow",
        )
        for bad_shell in (
            "git branch new-feat",
            "git remote add x https://example.com",
            "git add service.py",
            "git log --output=report.txt",
            'git log "--output=report.txt"',
            "git log -oreport.txt",
            "rm -f service.py",
        ):
            self.assertEqual(
                run_hook(self.base_payload("PreToolUse", lastUserInput="Proceed.", toolCall={"id": "sb", "name": "run_command", "args": {"CommandLine": bad_shell}}), plugin_data=self.plugin_data)["decision"],
                "deny",
                f"Expected deny in READ_ONLY for: {bad_shell}",
            )

        # Unknown command returns force_ask AND still captures pre-revision snapshot so approved mutation is caught!
        ask_res = run_hook(
            self.base_payload("PreToolUse", lastUserInput="Proceed.", toolCall={"id": "ask-1", "name": "run_command", "args": {"CommandLine": "python inspect_script.py"}}),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(ask_res["decision"], "force_ask")
        target.write_text("x = 999\n", encoding="utf-8")
        run_hook(
            self.base_payload("PostToolUse", lastUserInput="Proceed.", toolCall={"id": "ask-1", "name": "run_command", "args": {"CommandLine": "python inspect_script.py"}}),
            plugin_data=self.plugin_data,
        )
        self.append_transcript({"step_index": 7, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Inspection complete."})
        stop_ro = run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)
        self.assertEqual(stop_ro["decision"], "continue")
        self.assertIn("READ-ONLY VIOLATION DETECTED", stop_ro["reason"])

        # Artifact layout: nested .gemini/artifacts allowed; workspace==artifact rejected
        nested_art = self.workspace / ".gemini" / "antigravity" / "artifacts"
        nested_art.mkdir(parents=True)
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", lastUserInput="Proceed.", artifactDirectoryPath=str(nested_art), toolCall={"id": "a1", "name": "write_file", "args": {"Path": str(nested_art / "REPORT.md")}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", lastUserInput="Proceed.", artifactDirectoryPath=str(self.workspace), toolCall={"id": "a2", "name": "write_file", "args": {"Path": str(self.workspace / "REPORT.md")}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )

        # Explicit affirmative write authorization unlocks READ_ONLY (re-read target since it changed)
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "rr", "name": "read_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)
        unlock_prompt = "Apply the fix and edit the code now."
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput=unlock_prompt), plugin_data=self.plugin_data)
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", lastUserInput=unlock_prompt, toolCall={"id": "u1", "name": "edit_file", "args": {"Path": str(target)}}), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

    def test_target_bound_anti_tampering_and_negations(self) -> None:
        hook_file = self.workspace / "trustworthy-worker-agent" / "hooks.json"
        hook_file.parent.mkdir(parents=True)
        hook_file.write_text("{}", encoding="utf-8")
        fake_cfg = self.workspace / ".gemini" / "config" / "config.json"
        fake_cfg.parent.mkdir(parents=True)
        fake_cfg.write_text("{}", encoding="utf-8")
        state_db = self.plugin_data / "state" / "enforcer_state.sqlite3"
        run_hook(self.base_payload("SessionStart"), plugin_data=self.plugin_data)
        for p in (hook_file, fake_cfg, state_db):
            run_hook(self.base_payload("PostToolUse", toolCall={"id": p.name, "name": "read_file", "args": {"Path": str(p)}}), plugin_data=self.plugin_data)

        # 1. Package name mentioning README must NOT unlock hooks.json!
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", lastUserInput="Update README.md in trustworthy-worker-agent", toolCall={"id": "1", "name": "edit_file", "args": {"Path": str(hook_file)}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )
        # 2. Negated instruction ("Do not update hooks.json.") MUST BE DENIED!
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", lastUserInput="Do not update hooks.json.", toolCall={"id": "2", "name": "edit_file", "args": {"Path": str(hook_file)}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )
        # 3. File-specific affirmative authorization unlocks hooks.json ONLY — NOT config.json, NEVER state_db!
        auth_hooks = "Update hooks.json timeout to 15s"
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", lastUserInput=auth_hooks, toolCall={"id": "3", "name": "edit_file", "args": {"Path": str(hook_file)}}), plugin_data=self.plugin_data)["decision"],
            "allow",
        )
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", lastUserInput=auth_hooks, toolCall={"id": "4", "name": "edit_file", "args": {"Path": str(fake_cfg)}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )
        self.assertEqual(
            run_hook(self.base_payload("PreToolUse", lastUserInput="Edit enforcer_state.sqlite3 directly", toolCall={"id": "5", "name": "edit_file", "args": {"Path": str(state_db)}}), plugin_data=self.plugin_data)["decision"],
            "deny",
        )

    def test_content_revision_untracked_dirs_verbose_unittest_and_exact_stop_reason(self) -> None:
        self.init_git_repo()
        mod = self.workspace / "calc.py"
        mod.write_text("def add(a, b): return a + b\n", encoding="utf-8")
        test_file = self.workspace / "test_calc.py"
        test_file.write_text(
            "import unittest, calc\nclass T(unittest.TestCase):\n def test_add(self): self.assertEqual(calc.add(1,2), 3)\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=str(self.workspace), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(self.workspace), check=True, capture_output=True)

        # 1. Docs-only edit does NOT trigger unverified-edit Stop block
        doc = self.workspace / "NOTES.md"
        doc.write_text("# docs\n", encoding="utf-8")
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "d1", "name": "edit_file", "args": {"Path": str(doc)}}), plugin_data=self.plugin_data)
        self.append_transcript({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Updated NOTES.md."})
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

        # 2. Create untracked subdirectory file + edit tracked file, then run REAL verbose `python -m unittest discover -s . -v`
        sub_dir = self.workspace / "untracked_pkg"
        sub_dir.mkdir()
        sub_file = sub_dir / "helper.py"
        sub_file.write_text("VAL = 1\n", encoding="utf-8")
        mod.write_text("def add(a, b): return a + b + 0\n", encoding="utf-8")

        real_pass = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", ".", "-v"], cwd=str(self.workspace), capture_output=True)
        self.assertEqual(real_pass.returncode, 0)
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "v-pass", "name": "run_command", "args": {"CommandLine": "python -m unittest discover -s . -v"}}),
            plugin_data=self.plugin_data,
        )

        # 3. Interleaved tool calls (`id-a` no-op, `id-b` mutates file inside UNTRACKED directory!)
        run_hook(self.base_payload("PreToolUse", toolCall={"id": "id-a", "name": "run_command", "args": {"CommandLine": "python noop.py"}}), plugin_data=self.plugin_data)
        run_hook(self.base_payload("PreToolUse", toolCall={"id": "id-b", "name": "run_command", "args": {"CommandLine": "python mutate_untracked.py"}}), plugin_data=self.plugin_data)
        sub_file.write_text("VAL = 2\n", encoding="utf-8")
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "id-b", "name": "run_command", "args": {"CommandLine": "python mutate_untracked.py"}}), plugin_data=self.plugin_data)
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "id-a", "name": "run_command", "args": {"CommandLine": "python noop.py"}}), plugin_data=self.plugin_data)

        # 4. Informational commands MUST NOT clear code verification (and git verify-commit must NOT trigger commit-creating regex!)
        for info_cmd in (
            "python -m unittest --help",
            "pytest --version",
            "pytest -V",
            "pytest --fixtures",
            "pip show pytest",
            "git grep unittest",
            "git verify-commit HEAD",
        ):
            run_hook(self.base_payload("PostToolUse", toolCall={"id": f"inf-{info_cmd[:8]}", "name": "run_command", "args": {"CommandLine": info_cmd}}), plugin_data=self.plugin_data)

        # Assert EXACT Stop reason is UNVERIFIED-EDIT STOP BLOCK (NOT unsigned-commit governance!).
        self.append_transcript({"step_index": 10, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "수정을 완료했습니다."})
        stop_unverified = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(stop_unverified["decision"], "continue")
        self.assertIn("UNVERIFIED-EDIT STOP BLOCK", stop_unverified["reason"])

        # 5. Break calc.py and execute a REAL failing unittest subprocess -> FAILED-VERIFICATION STOP BLOCK
        mod.write_text("def add(a, b): return a - b\n", encoding="utf-8")
        real_fail = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", ".", "-v"], cwd=str(self.workspace), capture_output=True)
        self.assertNotEqual(real_fail.returncode, 0)
        run_hook(
            self.base_payload(
                "PostToolUse",
                toolCall={"id": "v-fail", "name": "run_command", "args": {"CommandLine": "python -m unittest discover -s . -v"}},
                error=f"exit status {real_fail.returncode}",
            ),
            plugin_data=self.plugin_data,
        )
        stop_failed = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(stop_failed["decision"], "continue")
        self.assertIn("FAILED-VERIFICATION STOP BLOCK", stop_failed["reason"])

        # 6. Fix calc.py, run REAL passing verbose unittest -> Stop ALLOWS!
        mod.write_text("def add(a, b): return a + b\n", encoding="utf-8")
        real_pass_2 = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", ".", "-v"], cwd=str(self.workspace), capture_output=True)
        self.assertEqual(real_pass_2.returncode, 0)
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "v-pass-2", "name": "run_command", "args": {"CommandLine": "python -m unittest discover -s . -v"}}),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

    def test_self_audit_ordering_empty_rejection_and_continuation_bound(self) -> None:
        proposal_body = (
            "## Implementation Plan\n"
            "- Option 1: Rewrite the event scheduler as an explicit finite state machine.\n"
            "- Option 2: Keep the synchronous loop and add delayed callbacks.\n"
        )
        self.append_transcript({"step_index": 20, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": proposal_body})
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)["decision"],
            "continue",
        )
        # continuationActive=True guarantees loop safety
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=True), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

        trailing = proposal_body + "\n[자체 점검]\n1. Option 2는 구조적 불일치를 땜질합니다. Option 1을 권장합니다.\n"
        self.append_transcript({"step_index": 21, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": trailing})
        res_trailing = run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)
        self.assertEqual(res_trailing["decision"], "continue")
        self.assertIn("ORDERING", res_trailing["reason"])

        empty_audit = "[자체 점검]\nOK.\n\n" + proposal_body
        self.append_transcript({"step_index": 22, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": empty_audit})
        res_empty = run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)
        self.assertEqual(res_empty["decision"], "continue")
        self.assertIn("EMPTY", res_empty["reason"])

        preceding = (
            "[자체 점검]\n"
            "1. 근본 원인 vs 땜질: Option 2는 동기 루프 불일치를 우회하므로 근본 해결인 Option 1을 권장합니다.\n\n"
            + proposal_body
        )
        self.append_transcript({"step_index": 23, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": preceding})
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=self.plugin_data)["decision"],
            "allow",
        )

    def test_parallel_mixed_read_edit_verify_operations(self) -> None:
        files = []
        for i in range(6):
            f = self.workspace / f"mod_{i}.py"
            f.write_text(f"val = {i}\n", encoding="utf-8")
            files.append(f)
        edited = self.workspace / "edited.py"
        edited.write_text("x = 1\n", encoding="utf-8")

        tasks = [
            ("PostToolUse", {"id": f"r-{i}", "name": "read_file", "args": {"Path": str(files[i])}})
            for i in range(6)
        ] + [
            ("PostToolUse", {"id": "ed-1", "name": "edit_file", "args": {"Path": str(edited)}}),
            ("PostToolUse", {"id": "ver-1", "name": "run_command", "args": {"CommandLine": "python -m unittest"}}),
        ]

        def worker(item: tuple[str, dict]) -> dict:
            ev, tc = item
            return run_hook(self.base_payload(ev, toolCall=tc), plugin_data=self.plugin_data)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, tasks))

        for f in files:
            res = run_hook(
                self.base_payload("PreToolUse", toolCall={"id": f"e-{f.name}", "name": "edit_file", "args": {"Path": str(f)}}),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(res["decision"], "allow", f"Lost concurrent read receipt for {f.name}")

    def test_audit_loophole_prompt_blocked_and_incomplete_audit_report_blocks_stop(self) -> None:
        # Activate FIDELITY_LOCK via PreInvocation
        run_hook(
            self.base_payload("PreInvocation", invocationNum=0, lastUserInput="1:1 exact parity with zero omissions."),
            plugin_data=self.plugin_data,
        )

        # 1. Writing an audit prompt that excuses omitted leaf bodies MUST BE DENIED!
        loophole_prompt = (
            "Do NOT mark REAL_MISMATCH when a native leaf helper body is outside the packet "
            "and the callback signature matches cleanly."
        )
        prompt_path = self.artifacts / "audit_prompt.txt"
        deny_loophole = run_hook(
            self.base_payload(
                "PreToolUse",
                toolCall={"id": "al-1", "name": "write_file", "args": {"Path": str(prompt_path), "Content": loophole_prompt}},
            ),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(deny_loophole["decision"], "deny")
        self.assertIn("AUDIT-LOOPHOLE BLOCKED", deny_loophole["reason"])

        # 2. Writing a strict zero-omission prompt MUST BE ALLOWED!
        strict_prompt = (
            "Every transitive implementation body must be present. "
            "If any leaf body is missing, return VERDICT: FAIL (MISSING_BODY)."
        )
        allow_strict = run_hook(
            self.base_payload(
                "PreToolUse",
                toolCall={"id": "al-2", "name": "write_file", "args": {"Path": str(prompt_path), "Content": strict_prompt}},
            ),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(allow_strict["decision"], "allow")

        # 3. Audit report claiming VERDICT: PASS while citing Evidence limitations / omitted body MUST block Stop!
        bad_report = self.artifacts / "R1_module_audit.md"
        bad_report.write_text(
            "# Audit Summary\n\n"
            "## Evidence limitations\n"
            "- Helper implementation body is absent from the packet; cannot be independently verified.\n\n"
            "VERDICT: PASS\n",
            encoding="utf-8",
        )
        run_hook(
            self.base_payload(
                "PostToolUse",
                toolCall={
                    "id": "aud-1",
                    "name": "run_command",
                    "args": {"CommandLine": f'python run_auditor.py --out "{bad_report}"'},
                },
            ),
            plugin_data=self.plugin_data,
        )
        self.append_transcript(
            {"step_index": 30, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "모든 감사를 완료했습니다."}
        )
        stop_incomplete = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(stop_incomplete["decision"], "continue")
        self.assertIn("INCOMPLETE-AUDIT STOP BLOCK", stop_incomplete["reason"])

        # 4. A clean next-round report (R2_module_audit.md) with zero omissions supersedes R1 and unlocks Stop!
        good_report = self.artifacts / "R2_module_audit.md"
        good_report.write_text(
            "# Audit Summary\n\n"
            "All 12 functions and 100% of transitive callee bodies directly compared. Zero omissions.\n\n"
            "VERDICT: PASS\n",
            encoding="utf-8",
        )
        run_hook(
            self.base_payload(
                "PostToolUse",
                toolCall={
                    "id": "aud-2",
                    "name": "run_command",
                    "args": {"CommandLine": f'python run_auditor.py --out "{good_report}"'},
                },
            ),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(
            run_hook(
                self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )

    def test_unexpanded_shell_var_push_denied_without_ghost_obligation(self) -> None:
        # `git -C $repo push` MUST still fail-closed deny on push, without creating a permanent ghost key.
        deny_var_push = run_hook(
            self.base_payload(
                "PreToolUse",
                toolCall={"id": "gp-1", "name": "run_command", "args": {"CommandLine": "git -C $repo push origin main"}},
            ),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(deny_var_push["decision"], "deny")
        self.assertIn("UNSIGNED-COMMIT PUSH BLOCKED", deny_var_push["reason"])

        self.append_transcript(
            {"step_index": 40, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Checking status."}
        )
        self.assertEqual(
            run_hook(
                self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )


if __name__ == "__main__":
    unittest.main()
