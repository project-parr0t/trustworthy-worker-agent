#!/usr/bin/env python3
"""Environment-independent unit tests for scripts/update_plugin.py (zero network/git-file:// dependency)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import update_plugin as updater  # noqa: E402


def _ok(stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["git"], 0, stdout, "")


class TestUpdatePlugin(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.canonical_url = "https://github.com/example/trustworthy-worker-agent"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_valid_plugin(self, target: Path, *, version: str, repo_url: str | None = None, with_git: bool = False) -> None:
        target.mkdir(parents=True, exist_ok=True)
        manifest = {
            "name": "trustworthy-worker-agent",
            "version": version,
            "repository": {"type": "git", "url": repo_url or self.canonical_url},
        }
        hooks = {"trustworthy-worker-enforcer": {"enabled": True}}
        (target / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        (target / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
        (target / "marker.txt").write_text(f"version={version}\n", encoding="utf-8")
        if with_git:
            (target / ".git").mkdir(exist_ok=True)

    def test_git_fast_forward_check_up_to_date_ahead_and_diverged(self) -> None:
        install = self.base / "install"
        self._write_valid_plugin(install, version="1.0.0", with_git=True)

        def make_git(counts: str, *, pull_version: str | None = None):
            def fake_git(args: list[str], *, cwd: Path | None = None):
                if args[:3] == ["remote", "get-url", "origin"]:
                    return _ok(self.canonical_url + ".git\n")
                if args[:2] == ["status", "--porcelain"]:
                    return _ok("")
                if args[:2] == ["rev-parse", "HEAD"]:
                    return _ok("sha-new\n" if pull_version else "sha-old\n")
                if args[0] == "fetch":
                    return _ok("")
                if args[0] == "rev-parse":
                    return _ok("sha-new\n")
                if args[0] == "rev-list":
                    return _ok(f"{counts}\n")
                if args[0] == "pull":
                    if pull_version:
                        self._write_valid_plugin(install, version=pull_version, with_git=True)
                    return _ok("")
                return _ok("")
            return fake_git

        with patch.object(updater, "_run_git", side_effect=make_git("0\t1")):
            res = updater.update_plugin(install, check_only=True, canonical_url=self.canonical_url)
            self.assertEqual((res["status"], res["behind"]), ("UPDATE_AVAILABLE", 1))

        with patch.object(updater, "_run_git", side_effect=make_git("0\t1", pull_version="2.0.0")):
            res = updater.update_plugin(install, check_only=False, canonical_url=self.canonical_url)
            self.assertEqual(res["status"], "UPDATED")
            self.assertIn("version=2.0.0", (install / "marker.txt").read_text(encoding="utf-8"))

        with patch.object(updater, "_run_git", side_effect=make_git("0\t0")):
            self.assertEqual(updater.update_plugin(install, canonical_url=self.canonical_url)["status"], "UP_TO_DATE")

        with patch.object(updater, "_run_git", side_effect=make_git("2\t0")):
            res = updater.update_plugin(install, canonical_url=self.canonical_url)
            self.assertEqual((res["status"], res["ahead"], res["behind"]), ("AHEAD_OF_REMOTE", 2, 0))

        with patch.object(updater, "_run_git", side_effect=make_git("1\t1")):
            res = updater.update_plugin(install, canonical_url=self.canonical_url)
            self.assertEqual((res["status"], res["ahead"], res["behind"]), ("BLOCKED", 1, 1))

    def test_legacy_non_git_install_stages_strictly_outside_plugins_dir(self) -> None:
        plugins_dir = self.base / "plugins"
        target = plugins_dir / "trustworthy-worker-agent"
        self._write_valid_plugin(target, version="1.0.0", with_git=False)
        (target / "stale.txt").write_text("old copy\n", encoding="utf-8")

        def fake_git(args: list[str], *, cwd: Path | None = None):
            if args[0] == "ls-remote":
                return _ok("deadbeef\trefs/heads/main\n")
            if args[0] == "clone":
                staging_dst = Path(args[-1])
                self.assertFalse(updater.is_inside_plugins_dir(staging_dst, target))
                self._write_valid_plugin(staging_dst, version="2.0.0", with_git=True)
                return _ok("")
            if args[:2] == ["rev-parse", "HEAD"]:
                return _ok("deadbeef\n")
            return _ok("")

        with patch.object(updater, "_run_git", side_effect=fake_git):
            chk = updater.update_plugin(target, check_only=True, canonical_url=self.canonical_url)
            self.assertEqual((chk["status"], chk["remote"]), ("NON_GIT_INSTALL", "deadbeef"))

            applied = updater.update_plugin(target, check_only=False, canonical_url=self.canonical_url)
            self.assertEqual((applied["status"], applied["mode"]), ("UPDATED", "replace_to_git"))
            self.assertTrue((target / ".git").exists())
            self.assertFalse((target / "stale.txt").exists())
            self.assertIn("version=2.0.0", (target / "marker.txt").read_text(encoding="utf-8"))
            self.assertEqual(sorted(p.name for p in plugins_dir.iterdir()), ["trustworthy-worker-agent"])

    def test_refuses_dirty_tree_bad_origin_bad_manifest_and_bad_branch(self) -> None:
        install = self.base / "dirty"
        self._write_valid_plugin(install, version="1.0.0", with_git=True)

        def dirty_git(args: list[str], *, cwd: Path | None = None):
            if args[:3] == ["remote", "get-url", "origin"]:
                return _ok(self.canonical_url + ".git\n")
            if args[:2] == ["status", "--porcelain"]:
                return _ok(" M marker.txt\n")
            return _ok("")

        with patch.object(updater, "_run_git", side_effect=dirty_git):
            res = updater.update_plugin(install, canonical_url=self.canonical_url)
            self.assertEqual(res["status"], "BLOCKED")
            self.assertIn("uncommitted", res["reason"].lower())

        def bad_origin_git(args: list[str], *, cwd: Path | None = None):
            return _ok("https://example.invalid/fork/repo.git\n")

        with patch.object(updater, "_run_git", side_effect=bad_origin_git):
            res = updater.update_plugin(install, canonical_url=self.canonical_url)
            self.assertEqual(res["status"], "BLOCKED")
            self.assertIn("non-canonical", res["reason"].lower())

        bad_manifest = self.base / "bad_manifest"
        self._write_valid_plugin(bad_manifest, version="1.0.0", repo_url="https://example.invalid/fork/repo")
        self.assertEqual(updater.update_plugin(bad_manifest, canonical_url=self.canonical_url)["status"], "BLOCKED")
        self.assertEqual(updater.update_plugin(install, branch="../evil", canonical_url=self.canonical_url)["status"], "BLOCKED")

    def test_cli_disallows_arbitrary_url_flags(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            with patch.object(sys, "argv", ["update_plugin.py", "--url", "https://example.invalid/repo"]):
                updater.main()
        self.assertNotEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
