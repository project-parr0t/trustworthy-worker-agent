#!/usr/bin/env python3
"""Unit tests for scripts/run_tests.py content-addressed cache integrity."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import run_tests as runner  # noqa: E402


class TestRunTestsCache(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.fake_repo = self.base / "repo"
        self.fake_repo.mkdir()
        self.cache_file = self.base / "cache.json"
        self.counter_file = self.base / "count.txt"
        self.counter_file.write_text("0", encoding="utf-8")

        self.dep_file = self.fake_repo / "dep.txt"
        self.dep_file.write_text("v1", encoding="utf-8")

        self.flag_file = self.fake_repo / "should_fail.txt"
        self.flag_file.write_text("0", encoding="utf-8")

        self.probe_script = self.fake_repo / "probe.py"
        self.probe_script.write_text(
            "from pathlib import Path\n"
            f"cnt = Path(r'{self.counter_file}')\n"
            "cnt.write_text(str(int(cnt.read_text()) + 1))\n"
            f"if Path(r'{self.flag_file}').read_text().strip() == '1':\n"
            "    raise SystemExit(1)\n",
            encoding="utf-8",
        )
        self.suite = runner.SuiteSpec(
            name="probe",
            commands=((sys.executable, "-B", str(self.probe_script)),),
            cwd=".",
            input_patterns=("dep.txt", "should_fail.txt", "probe.py"),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _count(self) -> int:
        return int(self.counter_file.read_text(encoding="utf-8").strip())

    def test_cold_pass_then_warm_cache_hit_skips_execution(self) -> None:
        r1 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertTrue(r1["ok"])
        self.assertFalse(r1["results"][0]["cached"])
        self.assertEqual(self._count(), 1)

        r2 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertTrue(r2["ok"])
        self.assertTrue(r2["results"][0]["cached"])
        self.assertEqual(r2["cache_hits"], 1)
        self.assertEqual(self._count(), 1)

    def test_dependency_edit_invalidates_cache(self) -> None:
        r1 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertTrue(r1["ok"])
        self.assertEqual(self._count(), 1)

        self.dep_file.write_text("v2", encoding="utf-8")
        r2 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertTrue(r2["ok"])
        self.assertFalse(r2["results"][0]["cached"])
        self.assertEqual(self._count(), 2)

    def test_failure_is_never_cached_and_evicts_stale_pass(self) -> None:
        r1 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertTrue(r1["ok"])
        self.assertEqual(self._count(), 1)

        self.flag_file.write_text("1", encoding="utf-8")
        r2 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertFalse(r2["ok"])
        self.assertFalse(r2["results"][0]["cached"])
        self.assertEqual(self._count(), 2)

        # Second failing run must re-execute instead of serving stale cached pass.
        r3 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertFalse(r3["ok"])
        self.assertFalse(r3["results"][0]["cached"])
        self.assertEqual(self._count(), 3)

    def test_no_cache_flag_forces_reexecution(self) -> None:
        r1 = runner.run_suites(self.fake_repo, [self.suite], cache_file=self.cache_file)
        self.assertTrue(r1["ok"])
        self.assertEqual(self._count(), 1)

        r2 = runner.run_suites(self.fake_repo, [self.suite], use_cache=False, cache_file=self.cache_file)
        self.assertTrue(r2["ok"])
        self.assertFalse(r2["results"][0]["cached"])
        self.assertEqual(self._count(), 2)


if __name__ == "__main__":
    unittest.main()
