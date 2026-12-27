#!/usr/bin/env python3
"""Parallel test runner with content-addressed SHA-256 pass caching.

Caches passing suite results strictly outside the repository (OS temp dir or
TWA_TEST_CACHE_DIR). Any edit to a suite's input files, Python version, OS, or
this runner invalidates its cache entry automatically. Failures are never cached.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
IGNORED_DIRS = frozenset({".git", "__pycache__", ".pytest_cache"})
IGNORED_SUFFIXES = frozenset({".pyc", ".pyo", ".tmp"})


@dataclasses.dataclass(frozen=True)
class SuiteSpec:
    name: str
    commands: tuple[tuple[str, ...], ...]
    cwd: str
    input_patterns: tuple[str, ...]


def default_cache_file(repo_root: Path) -> Path:
    base_dir = Path(os.environ.get("TWA_TEST_CACHE_DIR") or (Path(tempfile.gettempdir()) / "twa-test-cache"))
    repo_id = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:12]
    return base_dir / f"cache-{repo_id}.json"


def _iter_matching_files(repo_root: Path, patterns: Sequence[str]) -> list[Path]:
    seen: set[Path] = set()
    files: list[Path] = []
    root_resolved = repo_root.resolve()
    for pat in patterns:
        if pat == "**":
            candidates = root_resolved.rglob("*")
        elif pat.endswith("/**"):
            base = (root_resolved / pat[:-3]).resolve()
            candidates = base.rglob("*") if base.exists() else ()
        else:
            candidates = root_resolved.glob(pat)
        for p in candidates:
            if not p.is_file():
                continue
            try:
                rel = p.resolve().relative_to(root_resolved)
            except ValueError:
                continue
            if any(part in IGNORED_DIRS for part in rel.parts):
                continue
            if p.suffix.lower() in IGNORED_SUFFIXES:
                continue
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(resolved)
    files.sort(key=lambda p: p.relative_to(root_resolved).as_posix())
    return files


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def hash_inputs(
    repo_root: Path,
    patterns: Sequence[str],
    extra_paths: Sequence[Path] = (),
) -> str:
    root_resolved = repo_root.resolve()
    h = hashlib.sha256()
    h.update(f"py={sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}|os={os.name}\n".encode("utf-8"))
    runner_path = Path(__file__).resolve()
    if runner_path.is_file():
        h.update(f"runner={_sha256_file(runner_path)}\n".encode("utf-8"))

    matched = _iter_matching_files(root_resolved, patterns)
    for fp in matched:
        rel = fp.relative_to(root_resolved).as_posix()
        st = fp.stat()
        h.update(f"f:{rel}:{st.st_size}:{_sha256_file(fp)}\n".encode("utf-8"))
    for ep in sorted((p.resolve() for p in extra_paths if p.is_file()), key=str):
        st = ep.stat()
        h.update(f"x:{ep.as_posix()}:{st.st_size}:{_sha256_file(ep)}\n".encode("utf-8"))
    return h.hexdigest()


def _discover_mechanical_shards(repo_root: Path, shard_count: int = 4) -> tuple[tuple[str, ...], ...]:
    tests_dir = repo_root / "tests"
    if not (tests_dir / "test_hooks_and_generalization.py").is_file():
        return ()
    old_path = list(sys.path)
    sys.path.insert(0, str(tests_dir))
    try:
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromName("test_hooks_and_generalization.TestMechanicalHooks")
        names = sorted(
            f"test_hooks_and_generalization.TestMechanicalHooks.{case._testMethodName}"
            for case in suite
            if hasattr(case, "_testMethodName")
        )
    except Exception:
        names = []
    finally:
        sys.path[:] = old_path

    if not names:
        return ((sys.executable, "-B", "-m", "unittest", "test_hooks_and_generalization.TestMechanicalHooks"),)
    buckets: list[list[str]] = [[] for _ in range(max(1, min(shard_count, len(names))))]
    for idx, name in enumerate(names):
        buckets[idx % len(buckets)].append(name)
    return tuple(
        (sys.executable, "-B", "-m", "unittest", *bucket)
        for bucket in buckets
        if bucket
    )


def build_default_suites(repo_root: Path) -> list[SuiteSpec]:
    suites: list[SuiteSpec] = [
        SuiteSpec(
            name="manifest_hygiene",
            commands=((sys.executable, "-B", "-m", "unittest", "test_hooks_and_generalization.TestManifestAndHygiene"),),
            cwd="tests",
            input_patterns=("**",),
        ),
        SuiteSpec(
            name="mechanical_hooks",
            commands=((sys.executable, "-B", "-m", "unittest", "test_hooks_and_generalization.TestMechanicalHooks"),),
            cwd="tests",
            input_patterns=(
                "hooks/**",
                "hooks.json",
                "plugin.json",
                "rules/**",
                "scripts/update_plugin.py",
                "tests/test_hooks_and_generalization.py",
            ),
        ),
        SuiteSpec(
            name="evidence_gate",
            commands=((sys.executable, "-B", "-m", "unittest", "test_evidence_gate"),),
            cwd="tests",
            input_patterns=(
                "hooks/**",
                "hooks.json",
                "rules/**",
                "skills/epistemic-execution-audit/**",
                "tests/test_evidence_gate.py",
            ),
        ),
        SuiteSpec(
            name="panel",
            commands=((sys.executable, "-B", "-m", "unittest", "test_panel"),),
            cwd="tests",
            input_patterns=(
                "skills/epistemic-execution-audit/**",
                "tests/test_panel.py",
            ),
        ),
        SuiteSpec(
            name="swarm_proxy",
            commands=((sys.executable, "-B", "-m", "unittest", "test_swarm_proxy"),),
            cwd="tests",
            input_patterns=(
                "skills/swarm-proxy/**",
                "agents/**",
                "hooks/**",
                "tests/test_swarm_proxy.py",
            ),
        ),
        SuiteSpec(
            name="update_plugin",
            commands=((sys.executable, "-B", "-m", "unittest", "test_update_plugin"),),
            cwd="tests",
            input_patterns=(
                "scripts/update_plugin.py",
                "plugin.json",
                "hooks.json",
                "tests/test_update_plugin.py",
            ),
        ),
        SuiteSpec(
            name="run_tests_self",
            commands=((sys.executable, "-B", "-m", "unittest", "test_run_tests"),),
            cwd="tests",
            input_patterns=(
                "scripts/run_tests.py",
                "tests/test_run_tests.py",
            ),
        ),
    ]
    dc_test = repo_root / "skills" / "untrustable-agent-dogfight-dcinside" / "tests" / "test_dc_gallery.py"
    if dc_test.is_file():
        suites.append(
            SuiteSpec(
                name="dc_gallery",
                commands=((sys.executable, "-B", str(dc_test)),),
                cwd=".",
                input_patterns=("skills/untrustable-agent-dogfight-dcinside/**",),
            )
        )
    return suites


def _load_cache(cache_file: Path) -> dict[str, Any]:
    if not cache_file.is_file():
        return {}
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(cache_file: Path, data: dict[str, Any]) -> None:
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, cache_file)


def _run_command(cmd: Sequence[str], cwd: Path, verbose: bool = False) -> tuple[int, str]:
    full_cmd = list(cmd)
    if verbose and "-v" not in full_cmd:
        full_cmd.append("-v")
    proc = subprocess.run(
        full_cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, output


def _execute_suite(repo_root: Path, suite: SuiteSpec, verbose: bool = False) -> dict[str, Any]:
    t0 = time.monotonic()
    cwd = (repo_root / suite.cwd).resolve()
    if len(suite.commands) == 1:
        rc, output = _run_command(suite.commands[0], cwd, verbose=verbose)
        elapsed = time.monotonic() - t0
        return {
            "name": suite.name,
            "passed": rc == 0,
            "cached": False,
            "returncode": rc,
            "duration_sec": round(elapsed, 3),
            "output": output,
        }

    # Run shards in parallel for large suites like mechanical_hooks.
    outputs: list[str] = []
    worst_rc = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(suite.commands)) as ex:
        futs = [ex.submit(_run_command, cmd, cwd, verbose) for cmd in suite.commands]
        for fut in futs:
            rc, out = fut.result()
            if rc != 0 and worst_rc == 0:
                worst_rc = rc
            if out:
                outputs.append(out)
    elapsed = time.monotonic() - t0
    return {
        "name": suite.name,
        "passed": worst_rc == 0,
        "cached": False,
        "returncode": worst_rc,
        "duration_sec": round(elapsed, 3),
        "output": "\n".join(outputs),
    }


def run_suites(
    repo_root: Path,
    suites: Sequence[SuiteSpec] | None = None,
    *,
    use_cache: bool = True,
    clear_cache: bool = False,
    selected_suites: Sequence[str] | None = None,
    max_workers: int | None = None,
    cache_file: Path | None = None,
    verbose: bool = False,
) -> dict[str, Any]:
    t_start = time.monotonic()
    all_suites = list(suites) if suites is not None else build_default_suites(repo_root)
    if selected_suites:
        wanted = set(selected_suites)
        unknown = wanted - {s.name for s in all_suites}
        if unknown:
            raise ValueError(f"Unknown suite(s): {', '.join(sorted(unknown))}")
        all_suites = [s for s in all_suites if s.name in wanted]

    cfile = cache_file if cache_file is not None else default_cache_file(repo_root)
    cache = {} if clear_cache else _load_cache(cfile)

    digests: dict[str, str] = {}
    cached_results: dict[str, dict[str, Any]] = {}
    to_run: list[SuiteSpec] = []

    for suite in all_suites:
        digest = hash_inputs(repo_root, suite.input_patterns)
        digests[suite.name] = digest
        entry = cache.get(suite.name)
        if use_cache and isinstance(entry, dict) and entry.get("digest") == digest and entry.get("passed") is True:
            cached_results[suite.name] = {
                "name": suite.name,
                "passed": True,
                "cached": True,
                "returncode": 0,
                "duration_sec": 0.0,
                "output": "",
                "digest": digest[:12],
            }
        else:
            to_run.append(suite)

    fresh_results: dict[str, dict[str, Any]] = {}
    if to_run:
        workers = max_workers or min(6, max(1, os.cpu_count() or 4), len(to_run))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            future_map = {ex.submit(_execute_suite, repo_root, suite, verbose): suite for suite in to_run}
            for fut in concurrent.futures.as_completed(future_map):
                suite = future_map[fut]
                res = fut.result()
                res["digest"] = digests[suite.name][:12]
                fresh_results[suite.name] = res
                if res["passed"]:
                    cache[suite.name] = {
                        "digest": digests[suite.name],
                        "passed": True,
                        "duration_sec": res["duration_sec"],
                        "cached_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    }
                else:
                    cache.pop(suite.name, None)

    if to_run or clear_cache:
        _save_cache(cfile, cache)

    ordered = [cached_results.get(s.name) or fresh_results[s.name] for s in all_suites]
    failed = [r for r in ordered if not r["passed"]]
    cache_hits = sum(1 for r in ordered if r["cached"])
    total_sec = round(time.monotonic() - t_start, 3)

    return {
        "ok": len(failed) == 0,
        "total_sec": total_sec,
        "cache_hits": cache_hits,
        "suite_count": len(ordered),
        "cache_file": str(cfile),
        "results": ordered,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Parallel test runner with SHA-256 content-addressed cache")
    parser.add_argument("--no-cache", action="store_true", help="Force re-running suites even if cached")
    parser.add_argument("--clear-cache", action="store_true", help="Discard existing cache before running")
    parser.add_argument("--suite", action="append", dest="suites", default=None, help="Run only named suite(s)")
    parser.add_argument("--workers", type=int, default=None, help="Max concurrent suite workers")
    parser.add_argument("-v", "--verbose", action="store_true", help="Pass -v to unittest commands")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary")
    args = parser.parse_args(argv)

    try:
        summary = run_suites(
            REPO_ROOT,
            use_cache=not args.no_cache,
            clear_cache=args.clear_cache,
            selected_suites=args.suites,
            max_workers=args.workers,
            verbose=args.verbose,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        for r in summary["results"]:
            status = "CACHED PASS" if r["cached"] else ("PASS" if r["passed"] else "FAIL")
            print(f"[{status:<11}] {r['name']:<18} {r['duration_sec']:>6.2f}s  ({r['digest']})")
            if not r["passed"] and r["output"]:
                print(r["output"].rstrip())
        print(
            f"\nTotal: {summary['suite_count']} suites | "
            f"cache hits: {summary['cache_hits']} | "
            f"elapsed: {summary['total_sec']:.2f}s | "
            f"status: {'OK' if summary['ok'] else 'FAILED'}"
        )
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
