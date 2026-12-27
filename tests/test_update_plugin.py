#!/usr/bin/env python3
"""Unit tests for scripts/update_plugin.py."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import update_plugin as updater  # noqa: E402


def _git(args: list[str], cwd: Path) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return proc.stdout.strip()


class TestUpdatePlugin(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.bare = self.base / "remote.git"
        self.seed = self.base / "seed"
        self.canonical_url = self.bare.resolve().as_uri()
        self.clone_url = self.canonical_url

        _git(["init", "--bare", "-b", "main", str(self.bare)], self.base)
        _git(["clone", self.clone_url, str(self.seed)], self.base)
        _git(["config", "user.name", "Test User"], self.seed)
        _git(["config", "user.email", "test@example.com"], self.seed)
        _git(["config", "commit.gpgsign", "false"], self.seed)
        self._write_valid_plugin(self.seed, version="1.0.0")
        _git(["add", "."], self.seed)
        _git(["commit", "-m", "Initial plugin release"], self.seed)
        _git(["push", "origin", "main"], self.seed)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_valid_plugin(self, target: Path, *, version: str, repo_url: str | None = None) -> None:
        manifest = {
            "name": "trustworthy-worker-agent",
            "version": version,
            "repository": {"type": "git", "url": repo_url or self.canonical_url},
        }
        hooks = {"trustworthy-worker-enforcer": {"enabled": True}}
        (target / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        (target / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
        (target / "marker.txt").write_text(f"version={version}\n", encoding="utf-8")

    def _commit_remote_update(self, version: str) -> str:
        self._write_valid_plugin(self.seed, version=version)
        _git(["add", "."], self.seed)
        _git(["commit", "-m", f"Release {version}"], self.seed)
        _git(["push", "origin", "main"], self.seed)
        return _git(["rev-parse", "HEAD"], self.seed)

    def _clone_install(self, name: str = "install") -> Path:
        dest = self.base / name
        _git(["clone", self.clone_url, str(dest)], self.base)
        _git(["config", "user.name", "Test User"], dest)
        _git(["config", "user.email", "test@example.com"], dest)
        _git(["config", "commit.gpgsign", "false"], dest)
        return dest

    def test_git_fast_forward_update_and_check_mode(self) -> None:
        install = self._clone_install()
        v2_sha = self._commit_remote_update("2.0.0")

        check_res = updater.update_plugin(
            install,
            check_only=True,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(check_res["status"], "UPDATE_AVAILABLE")
        self.assertEqual(check_res["behind"], 1)
        self.assertIn("version=1.0.0", (install / "marker.txt").read_text(encoding="utf-8"))

        apply_res = updater.update_plugin(
            install,
            check_only=False,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(apply_res["status"], "UPDATED")
        self.assertEqual(apply_res["current"], v2_sha)
        self.assertIn("version=2.0.0", (install / "marker.txt").read_text(encoding="utf-8"))

        again_res = updater.update_plugin(
            install,
            check_only=False,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(again_res["status"], "UP_TO_DATE")

    def test_ahead_of_remote_and_diverged_branches(self) -> None:
        install = self._clone_install("ahead_install")
        (install / "local.txt").write_text("local work\n", encoding="utf-8")
        _git(["add", "local.txt"], install)
        _git(["commit", "-m", "Local unpushed commit"], install)

        ahead_res = updater.update_plugin(
            install,
            check_only=True,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(ahead_res["status"], "AHEAD_OF_REMOTE")
        self.assertEqual(ahead_res["ahead"], 1)
        self.assertEqual(ahead_res["behind"], 0)
        self.assertTrue((install / "local.txt").is_file())

        ahead_apply = updater.update_plugin(
            install,
            check_only=False,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(ahead_apply["status"], "AHEAD_OF_REMOTE")
        self.assertTrue((install / "local.txt").is_file())

        # Now advance remote so branch diverges.
        self._commit_remote_update("2.0.0")
        diverged_res = updater.update_plugin(
            install,
            check_only=False,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(diverged_res["status"], "BLOCKED")
        self.assertEqual(diverged_res["ahead"], 1)
        self.assertEqual(diverged_res["behind"], 1)
        self.assertTrue((install / "local.txt").is_file())

    def test_legacy_non_git_install_converts_via_safe_temp_dir(self) -> None:
        plugins_dir = self.base / ".gemini" / "config" / "plugins"
        target = plugins_dir / "trustworthy-worker-agent"
        target.mkdir(parents=True)
        shutil.copy2(self.seed / "plugin.json", target / "plugin.json")
        shutil.copy2(self.seed / "hooks.json", target / "hooks.json")
        (target / "stale.txt").write_text("old copy\n", encoding="utf-8")

        v2_sha = self._commit_remote_update("2.0.0")

        check_res = updater.update_plugin(
            target,
            check_only=True,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(check_res["status"], "NON_GIT_INSTALL")
        self.assertEqual(check_res["remote"], v2_sha)

        apply_res = updater.update_plugin(
            target,
            check_only=False,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(apply_res["status"], "UPDATED")
        self.assertEqual(apply_res["mode"], "replace_to_git")
        self.assertEqual(apply_res["current"], v2_sha)
        self.assertTrue((target / ".git").exists())
        self.assertFalse((target / "stale.txt").exists())
        self.assertIn("version=2.0.0", (target / "marker.txt").read_text(encoding="utf-8"))
        # Strictly NO sibling .new or .bak directory inside plugins/!
        siblings = sorted(p.name for p in plugins_dir.iterdir())
        self.assertEqual(siblings, ["trustworthy-worker-agent"])

    def test_refuses_dirty_working_tree(self) -> None:
        install = self._clone_install("dirty_install")
        (install / "marker.txt").write_text("dirty edit\n", encoding="utf-8")
        self._commit_remote_update("2.0.0")

        res = updater.update_plugin(
            install,
            check_only=False,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(res["status"], "BLOCKED")
        self.assertIn("uncommitted", res["reason"].lower())
        self.assertEqual((install / "marker.txt").read_text(encoding="utf-8"), "dirty edit\n")

    def test_refuses_non_canonical_origin_and_manifest(self) -> None:
        install = self._clone_install("bad_origin")
        _git(["remote", "set-url", "origin", "https://example.invalid/fork/repo.git"], install)
        res = updater.update_plugin(
            install,
            check_only=True,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(res["status"], "BLOCKED")
        self.assertIn("non-canonical", res["reason"].lower())

        bad_manifest = self.base / "bad_manifest"
        bad_manifest.mkdir()
        self._write_valid_plugin(
            bad_manifest,
            version="1.0.0",
            repo_url="https://example.invalid/fork/repo",
        )
        res2 = updater.update_plugin(
            bad_manifest,
            check_only=True,
            canonical_url=self.canonical_url,
            clone_url=self.clone_url,
        )
        self.assertEqual(res2["status"], "BLOCKED")
        self.assertIn("non-canonical", res2["reason"].lower())

    def test_cli_disallows_arbitrary_url_flags(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-B", str(REPO_ROOT / "scripts" / "update_plugin.py"), "--url", "https://example.invalid/repo"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unrecognized arguments", proc.stderr)


if __name__ == "__main__":
    unittest.main()
