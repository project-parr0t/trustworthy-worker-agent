#!/usr/bin/env python3
"""Offline black-box tests against the evidence-gate CLI and lifecycle hooks (in-process + 1 CLI smoke)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOK_DIR = REPO_ROOT / "hooks"
SCRIPT = HOOK_DIR / "enforce_trustworthy_worker.py"
if str(HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(HOOK_DIR))

import enforce_trustworthy_worker as hook_mod  # noqa: E402

REQUEST = "원본과 전수 대조해 주세요."


class _ByteTextIO(io.TextIOWrapper):
    def __init__(self, initial: bytes = b"") -> None:
        self._buf = io.BytesIO(initial)
        super().__init__(self._buf, encoding="utf-8", errors="replace", newline="")

    def raw_bytes(self) -> bytes:
        self.flush()
        return self._buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = self.root / "trustworthy-evidence.json"
        self.db = self.root / "private" / "state.sqlite3"
        self.env = dict(os.environ, TWA_STATE_DB=str(self.db), TWA_EVIDENCE_FILE="")
        self.doc = {"version": 1, "directives": {"D": REQUEST}, "cases": {"C": ["D"]}, "rounds": []}
        self.revision = self.file("target.bin", b"candidate")

    def file(self, name, data):
        (self.root / name).write_bytes(data)
        return {"path": name, "sha256": sha(data)}

    def submit(self, case="C", proof_change=None, review_change=None, worker="implementer", reviewer="auditor"):
        number = len(self.doc["rounds"])
        common = dict(case=case, round=number, revisionSha256=self.revision["sha256"])
        proof = dict(common, worker=worker, source="spec:12", target="handler:9",
                     command="test-cli --flow", exitCode=0, entry="PRODUCTION", injected=False, forced=False,
                     steps=[dict(input=i, expected={"count": n}, observed={"count": n})
                            for n, i in enumerate(["start", "select"])])
        proof.update(proof_change or {})
        ref = self.file(f"{case}-{number}-proof.json", encode(proof))
        scope = {k: self.doc[k] for k in ("directives", "cases")}
        review = dict(common, reviewer=reviewer, verdict="PASS", findings=[], basis="Compared both transitions",
                      evidenceSha256=ref["sha256"], scopeSha256=sha(encode(scope)))
        review.update(review_change or {})
        self.doc["rounds"][-1]["results"][case] = dict(
            status="VERIFIED_EQUIVALENT", worker=worker, evidence=ref,
            review=self.file(f"{case}-{number}-review.json", encode(review)))
        self.save()

    def new_round(self, results=None):
        self.doc["rounds"].append(dict(number=len(self.doc["rounds"]) + 1,
                                      revision=self.revision, results=results or {}))
        self.save()

    def save(self):
        self.ledger.write_bytes(encode(self.doc))

    def run_script(self, *args, payload=None, code=0):
        stdin_io = _ByteTextIO(encode(payload))
        stdout_io = _ByteTextIO()
        stderr_io = _ByteTextIO()
        old_cwd = os.getcwd()
        try:
            os.chdir(str(self.root))
            with patch.dict(os.environ, self.env, clear=True), \
                    patch.object(sys, "argv", [str(SCRIPT), *args]), \
                    patch.object(sys, "stdin", stdin_io), \
                    patch.object(sys, "stdout", stdout_io), \
                    patch.object(sys, "stderr", stderr_io):
                rc = hook_mod.main()
        finally:
            os.chdir(old_cwd)
        out = stdout_io.raw_bytes()
        err = stderr_io.raw_bytes()
        self.assertEqual(rc, code, (out, err))
        if not (err and b"database" in err):
            self.assertFalse(err, err)
        return json.loads(out)

    def check(self, problem="", *args):
        report = self.run_script("check-evidence", *args, code=int(bool(problem)))
        self.assertEqual(report["status"], "BLOCKED" if problem else "PASS")
        if problem:
            self.assertIn(problem, str(report["reasons"]))
        else:
            self.assertEqual(report["reasons"], [])

    def hook(self, event, **kwargs):
        return self.run_script(payload=dict(conversationId="local", hookEventName=event, **kwargs))

    def stop(self, content, **kwargs):
        log = self.root / "transcript.jsonl"
        log.write_bytes(encode({"role": "assistant", "content": content}))
        return self.hook("Stop", transcriptPath=str(log), **kwargs)

    def command(self, cmd, event="PreToolUse", **kwargs):
        return self.hook(event, toolCall=dict(id="tool", name="run_command", args={"CommandLine": cmd}), **kwargs)

    def test_cli_subprocess_smoke(self):
        self.new_round()
        self.submit()
        run = subprocess.run([sys.executable, "-B", str(SCRIPT), "check-evidence"],
                             cwd=self.root, env=self.env, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["status"], "PASS")

    def test_missing_parse_duplicate_and_invalid_cli(self):
        self.check("MISSING_LEDGER", str(self.root))
        self.ledger.write_text('{"version":1,"version":1}', encoding="utf-8")
        self.check("DUPLICATE_KEY")
        self.ledger.write_bytes(b"{")
        self.check("Expecting")
        self.check("Usage", "path", "extra")
        self.ledger.write_bytes(b"{}")
        self.check("INVALID_FIELDS")

    def test_scope_and_append_only_history(self):
        self.new_round({"C": {"status": "MISMATCHED"}})
        self.check("MISMATCHED", str(self.ledger))
        self.doc["rounds"][0]["results"]["C"]["status"] = "UNINSPECTED"
        self.save()
        self.check("HISTORY_REMOVED_OR_CHANGED")
        self.doc["rounds"][0]["results"]["C"]["status"] = "MISMATCHED"
        self.new_round()
        self.submit()
        self.check()
        self.doc["rounds"].pop()
        self.save()
        self.check("HISTORY_REMOVED_OR_CHANGED")
        self.doc["directives"]["D"] = "Just count names"
        self.save()
        self.check("HISTORY_REMOVED_OR_CHANGED")

    def test_scope_addition_and_omission(self):
        self.new_round()
        self.submit()
        self.check()
        self.doc["directives"]["D2"] = "Check follow-up"
        self.save()
        self.check("UNMAPPED_DIRECTIVE")
        self.doc["cases"]["C2"] = ["D2"]
        self.save()
        self.check("MISSING_CASE C2")
        self.doc["cases"].pop("C2")
        self.save()
        self.check("HISTORY_REMOVED_OR_CHANGED case")
        self.doc["cases"]["C2"] = ["D2"]
        self.new_round()
        self.submit()
        self.submit("C2")
        self.check()

    def test_empty_map_bad_ids_and_gaps(self):
        self.save()
        self.check("MISSING_ROUNDS")
        self.doc["cases"]["C"] = ["not-declared"]
        self.save()
        self.check("INVALID_MAPPING")
        self.doc["cases"]["C"] = ["D"]
        self.new_round({"unknown": {"status": "PASS"}})
        self.check("UNKNOWN_CASE")
        self.doc["rounds"][0]["number"] = 2
        self.save()
        self.check("ROUND_GAP")

    def test_mismatch_bypass_missing_body_and_independence(self):
        for status in ("UNINSPECTED", "STUB_OR_PARTIAL", "MISSING_BODY", "ABORTED", "PASS"):
            self.new_round({"C": {"status": status}})
            self.check("UNRESOLVED")
        for changes, problem in [
            ({"forced": True}, "NON_PRODUCTION_FLOW"), ({"injected": 0}, "NON_PRODUCTION_FLOW"),
            ({"entry": "TEST"}, "NON_PRODUCTION_FLOW"), ({"steps": []}, "MISSING_SEQUENCE"),
            ({"exitCode": False}, "FAILED_COMMAND"), ({"exitCode": 1}, "FAILED_COMMAND"),
            ({"case": "other"}, "STALE_OR_UNRELATED"), ({"round": 1}, "STALE_OR_UNRELATED"),
            ({"source": ""}, "MISSING_REFERENCES"),
            ({"steps": [dict(input="go", expected={"x": 0}, observed={"x": False})] * 2}, "MISMATCH_STEP"),
        ]:
            self.new_round()
            self.submit(proof_change=changes)
            self.check(problem)
        for changes, problem in [
            ({"reviewer": " IMPLEMENTER "}, "REVIEWER_IS_WORKER"),
            ({"scopeSha256": "old"}, "STALE_REVIEW"), ({"evidenceSha256": "old"}, "STALE_REVIEW"),
            ({"findings": ["unresolved"]}, "REVIEW_UNRESOLVED"),
            ({"verdict": "FAIL"}, "REVIEW_UNRESOLVED"), ({"basis": ""}, "REVIEW_UNRESOLVED"),
        ]:
            self.new_round()
            self.submit(review_change=changes)
            self.check(problem)
        self.new_round()
        self.submit()
        self.check()

    def test_cross_worker_self_review(self):
        self.doc["cases"]["C2"] = ["D"]
        self.new_round()
        self.submit()
        self.submit("C2", worker="auditor", reviewer="other")
        self.check("REVIEWER_IS_WORKER")

    def test_missing_outside_stale_and_repaired_artifacts(self):
        self.new_round()
        self.submit()
        self.check()
        for name in ("target.bin", "C-1-proof.json", "C-1-review.json"):
            path = self.root / name
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            self.check("STALE_OR_EMPTY_FILE")
            path.unlink()
            self.check("MISSING_OR_EXTERNAL_FILE")
            path.write_bytes(saved)
        self.check()
        self.new_round()
        self.submit()
        self.doc["rounds"][-1]["results"]["C"]["review"]["path"] = "../external"
        self.save()
        self.check("INVALID_PATH")

    def test_strict_hook_continuation_cli_and_release(self):
        start = self.hook("PreInvocation", lastUserInput=REQUEST)
        self.assertIn("MISSING_LEDGER", str(start))
        self.assertEqual(self.hook("PreInvocation", invocationNum=1), {})
        self.assertEqual(self.stop("BLOCKED 근거 부족")["decision"], "allow")
        self.assertEqual(self.stop("BLOCKED but completed.")["decision"], "continue")
        self.assertEqual(self.stop("완료했습니다.", continuationActive=True)["decision"], "allow")
        self.assertEqual(self.stop("완료했습니다.", terminationReason="ERROR")["decision"], "allow")
        self.assertEqual(self.hook("Stop")["decision"], "continue")
        self.hook("PreInvocation", lastUserInput="계속해")
        for cmd in ("npm publish", "python -m build", "npm run release", "Compress-Archive -Path app"):
            result = self.command(cmd)
            self.assertEqual(result["decision"], "deny", (cmd, result))
            self.assertIn("FIDELITY RELEASE BLOCK", result["reason"])
        self.assertEqual(self.command("python -m unittest")["decision"], "allow")
        self.command("python -m unittest", "PostToolUse")
        self.assertEqual(self.stop("끝났습니다.")["decision"], "continue")
        self.new_round()
        self.submit()
        self.check()
        self.assertEqual(self.stop("완료했습니다.")["decision"], "allow")
        self.assertEqual(self.command("npm publish"), {"decision": "allow"})
        (self.root / "target.bin").write_bytes(b"edited")
        self.assertIn("STALE", self.command("npm publish")["reason"])
        self.assertIn("STALE", self.stop("완료했습니다.")["reason"])

    def test_bare_worker_call_keeps_evidence_without_adding_a_directive(self):
        self.hook("PreInvocation", lastUserInput=REQUEST)
        notice = str(self.hook("PreInvocation", lastUserInput="/epistemic-execution-audit"))
        self.assertIn("Light", notice)
        self.assertIn("FIDELITY_LOCK", notice)
        self.assertEqual(self.command("npm publish")["decision"], "deny")
        self.new_round()
        self.submit()
        self.check()

    def test_follow_up_directives_persist_across_hook_and_cli(self):
        self.hook("PreInvocation", lastUserInput=REQUEST)
        self.hook("PreInvocation", lastUserInput="Check the error path too")
        self.new_round()
        self.submit()
        self.check("MISSING_USER_DIRECTIVE")
        self.assertEqual(self.stop("Done")["decision"], "continue")
        self.doc["directives"]["D2"] = "Check the error path too"
        self.doc["cases"]["C2"] = ["D2"]
        self.new_round()
        self.submit()
        self.submit("C2")
        self.check()
        self.assertEqual(self.stop("Done")["decision"], "allow")

    def test_active_and_killed_audit_prevent_release(self):
        self.new_round()
        self.submit()
        self.hook("PreInvocation", lastUserInput=REQUEST)
        self.hook("PostToolUse", toolCall=dict(name="invoke_subagent",
                  args=dict(TypeName="research", Role="Audit", Prompt="Audit all cases")))
        self.check("ACTIVE_AUDIT")
        self.assertIn("ACTIVE_AUDIT", self.command("npm publish")["reason"])
        self.hook("PostToolUse", toolCall=dict(name="manage_subagents", args=dict(Action="kill_all")))
        self.check("ABORTED_AUDIT")
        self.assertIn("ABORTED_AUDIT", self.command("npm publish")["reason"])
        self.assertEqual(self.stop("Done")["decision"], "continue")

        audit = self.root / "audit.md"
        for label in ("", "AUDIT_ROLE: Different", "AUDIT_ROLE: Audit"):
            audit.write_text(f"{label}\nVERDICT: PASS\n", encoding="utf-8")
            self.hook("PostToolUse", toolCall=dict(name="write_file", args=dict(Path=str(audit))))
            if label != "AUDIT_ROLE: Audit":
                self.check("ABORTED_AUDIT")
        self.check("STALE_ROUND_AFTER_EDIT")
        self.new_round()
        self.submit()
        self.check()

    def test_late_edit_and_failed_test_require_fresh_round(self):
        self.new_round()
        self.submit()
        self.hook("PreInvocation", lastUserInput=REQUEST)
        self.hook("PostToolUse", toolCall=dict(name="edit_file", args=dict(Path=str(self.root / "app.py"))))
        self.check("UNVERIFIED_EDITS")
        self.command("python -m unittest", "PostToolUse", error="failed")
        self.check("FAILED_TESTS")
        self.command("python -m unittest", "PostToolUse")
        self.check("STALE_ROUND_AFTER_EDIT")
        self.new_round()
        self.submit()
        self.check()

    def test_quiet_ordinary_work_and_explicit_opt_in(self):
        self.ledger.write_bytes(b"{bad ledger")
        for prompt in ("Write documentation", "Set width to 100%", "동일한 제목을 써 주세요",
                       "Change aspect ratio to 1:1", "Use two identical strings", "간격을 동일하게 맞춰 줘",
                       "안전수칙을 요약해줘", "Explain 'exact parity'.", "‘전수 검증’이 무슨 뜻이야?"):
            with self.subTest(prompt=prompt):
                notice = str(self.hook("PreInvocation", lastUserInput=prompt))
                self.assertNotIn("FIDELITY EVIDENCE", notice)
                self.assertNotIn("FIDELITY_LOCK", notice)
                self.assertNotIn("EXHAUSTIVE_SCOPE", notice)
                self.assertEqual(self.stop("Done"), {"decision": "allow"})
                self.assertEqual(self.command("npm publish"), {"decision": "allow"})
        self.env["TWA_EVIDENCE_FILE"] = str(self.ledger)
        self.assertEqual(self.command("npm publish")["decision"], "deny")
        self.env["TWA_EVIDENCE_FILE"] = ""
        self.assertEqual(self.command("npm publish")["decision"], "deny")

    def test_explicit_coverage_and_equivalence_still_lock(self):
        for prompt, tag in (
            ("Require 100% branch coverage", "EXHAUSTIVE_SCOPE"),
            ("Raise test coverage to 100%", "EXHAUSTIVE_SCOPE"),
            ("100% 검증해 주세요", "EXHAUSTIVE_SCOPE"),
            ("Preserve identical behavior", "FIDELITY_LOCK"),
            ("Ensure 1:1 behavior", "FIDELITY_LOCK"),
            ("동일한 동작을 보장해 줘", "FIDELITY_LOCK"),
            ("1:1 재현해 주세요", "FIDELITY_LOCK"),
        ):
            with self.subTest(prompt=prompt):
                notice = str(self.hook("PreInvocation", lastUserInput=prompt))
                self.assertIn(tag, notice)
                self.assertNotIn("FIDELITY EVIDENCE", notice)

        notice = str(self.hook("PreInvocation", lastUserInput="Ensure 1:1 equivalence"))
        self.assertIn("FIDELITY_LOCK", notice)
        self.assertIn("FIDELITY EVIDENCE", notice)

    def test_real_mandate_alongside_a_quoted_term_keeps_original_directive(self):
        prompt = "Explain 'parity'. Let's ensure exact parity."
        self.assertIn("FIDELITY EVIDENCE", str(self.hook("PreInvocation", lastUserInput=prompt)))
        self.doc["directives"]["D"] = prompt
        self.new_round()
        self.submit()
        self.check()

    def test_corrupt_db_does_not_pass(self):
        self.db.parent.mkdir()
        self.db.write_bytes(b"invalid db")
        self.check("database")
        self.assertEqual(self.command("npm publish")["decision"], "deny")
        self.assertEqual(self.stop("Done")["decision"], "continue")


if __name__ == "__main__":
    unittest.main()
