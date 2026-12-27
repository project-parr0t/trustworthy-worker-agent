#!/usr/bin/env python3
"""Safe self-updater for trustworthy-worker-agent.

Updates ONLY from the canonical repository URL recorded in plugin.json:
- For Git checkouts: verifies origin URL and clean working tree, then runs
  `git fetch` + `git pull --ff-only`.
- For legacy non-Git copies: clones into an OS temp directory strictly outside
  any `plugins/` auto-discovery directory, validates plugin.json and hooks.json,
  and replaces contents in-place with rollback on failure.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_REPO_URL = "https://github.com/project-parr0t/trustworthy-worker-agent"
PLUGIN_DIR_MARKERS = (
    "/.gemini/config/plugins",
    "/.agents/plugins",
    "/_agents/plugins",
)
SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def normalize_repo_url(url: str) -> str:
    """Normalize a Git/HTTPS repository URL for canonical equality checks."""
    text = (url or "").strip()
    if not text:
        return ""
    parsed = urlsplit(text)
    if parsed.scheme and parsed.netloc:
        path = parsed.path.rstrip("/")
        if path.lower().endswith(".git"):
            path = path[:-4]
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path.lower()}"
    # Fallback for local filesystem paths (used in isolated unit tests).
    if text.lower().startswith("file://"):
        path = parsed.path.rstrip("/")
        if path.lower().endswith(".git"):
            path = path[:-4]
        return f"file://{path.lower()}"
    return text.rstrip("/").lower()


def is_inside_plugins_dir(path: Path, target_dir: Path) -> bool:
    """Return True if path is inside target_dir's parent or any plugins/ discovery root."""
    resolved = path.resolve()
    parent_resolved = target_dir.parent.resolve()
    try:
        resolved.relative_to(parent_resolved)
        return True
    except ValueError:
        pass
    posix_lower = resolved.as_posix().lower()
    for marker in PLUGIN_DIR_MARKERS:
        if posix_lower == marker or posix_lower.endswith(marker) or f"{marker}/" in posix_lower:
            return True
    return False


def validate_branch_name(branch: str) -> str:
    cleaned = (branch or "").strip()
    if (
        not cleaned
        or cleaned.startswith("-")
        or cleaned.endswith("/")
        or ".." in cleaned
        or not SAFE_BRANCH_RE.match(cleaned)
    ):
        raise ValueError(f"Invalid branch name: {branch!r}")
    return cleaned


def validate_plugin_manifest(plugin_dir: Path, expected_url: str) -> dict[str, Any]:
    """Validate plugin.json and hooks.json integrity and canonical repository URL."""
    plugin_json_path = plugin_dir / "plugin.json"
    hooks_json_path = plugin_dir / "hooks.json"
    if not plugin_json_path.is_file():
        raise ValueError(f"Missing plugin.json in {plugin_dir}")
    if not hooks_json_path.is_file():
        raise ValueError(f"Missing hooks.json in {plugin_dir}")

    manifest = json.loads(plugin_json_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("plugin.json must be a JSON object")
    if manifest.get("name") != "trustworthy-worker-agent":
        raise ValueError(f"Unexpected plugin name: {manifest.get('name')!r}")

    repo_field = manifest.get("repository")
    repo_url = repo_field.get("url") if isinstance(repo_field, dict) else repo_field
    if not isinstance(repo_url, str) or normalize_repo_url(repo_url) != normalize_repo_url(expected_url):
        raise ValueError(
            f"Non-canonical repository URL in plugin.json: {repo_url!r} (expected {expected_url!r})"
        )

    hooks = json.loads(hooks_json_path.read_text(encoding="utf-8"))
    if not isinstance(hooks, dict) or "trustworthy-worker-enforcer" not in hooks:
        raise ValueError("hooks.json missing trustworthy-worker-enforcer configuration")
    return manifest


def create_safe_temp_dir(prefix: str, target_dir: Path) -> Path:
    """Create a temporary directory guaranteed to lie outside any plugins/ directory."""
    temp_path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    if is_inside_plugins_dir(temp_path, target_dir):
        shutil.rmtree(temp_path, ignore_errors=True)
        raise RuntimeError(
            f"Refusing to stage update inside plugin auto-discovery directory: {temp_path}"
        )
    return temp_path


def _force_remove_readonly(func: Any, path: str, _exc_info: Any) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        raise


def _remove_tree(path: Path) -> None:
    if path.exists() or path.is_symlink():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, onerror=_force_remove_readonly)
        else:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            path.unlink()


def _copy_children(src_dir: Path, dst_dir: Path) -> None:
    for child in src_dir.iterdir():
        dest = dst_dir / child.name
        if child.is_dir() and not child.is_symlink():
            shutil.copytree(child, dest, symlinks=True)
        elif child.is_symlink():
            os.symlink(os.readlink(child), dest)
        else:
            shutil.copy2(child, dest)


def _clear_children(directory: Path) -> None:
    for child in list(directory.iterdir()):
        _remove_tree(child)


def _run_git(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    cmd = ["git"]
    if cwd is not None:
        cmd.extend(["-C", str(cwd)])
    cmd.extend(args)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def update_plugin(
    target_dir: Path | None = None,
    *,
    branch: str = "main",
    check_only: bool = False,
    canonical_url: str = CANONICAL_REPO_URL,
    clone_url: str | None = None,
) -> dict[str, Any]:
    """Update target_dir from the canonical repository.

    Note: `canonical_url` and `clone_url` exist solely for isolated unit tests
    and are never exposed as CLI flags or environment variables.
    """
    try:
        safe_branch = validate_branch_name(branch)
    except ValueError as exc:
        return {"status": "BLOCKED", "reason": str(exc)}

    target = (target_dir or PLUGIN_ROOT).resolve()
    if not target.is_dir():
        return {"status": "BLOCKED", "reason": f"Target directory does not exist: {target}"}

    try:
        validate_plugin_manifest(target, canonical_url)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"status": "BLOCKED", "reason": f"Invalid installed manifest: {exc}"}

    effective_clone_url = clone_url or f"{canonical_url.rstrip('/')}.git"

    # Case 1: Git checkout — update in place with strict origin + clean-tree checks.
    if (target / ".git").exists():
        origin_proc = _run_git(["remote", "get-url", "origin"], cwd=target)
        if origin_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Failed to read git origin remote: {origin_proc.stderr.strip()}",
            }
        origin_url = origin_proc.stdout.strip()
        if normalize_repo_url(origin_url) != normalize_repo_url(canonical_url):
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Non-canonical git origin remote: {origin_url}",
            }

        status_proc = _run_git(["status", "--porcelain"], cwd=target)
        if status_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Failed to check git status: {status_proc.stderr.strip()}",
            }
        if status_proc.stdout.strip():
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": "Working tree has uncommitted changes; commit, stash, or revert before updating.",
            }

        head_proc = _run_git(["rev-parse", "HEAD"], cwd=target)
        if head_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Failed to read current HEAD: {head_proc.stderr.strip()}",
            }
        current = head_proc.stdout.strip()

        fetch_proc = _run_git(["fetch", "origin", safe_branch], cwd=target)
        if fetch_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"git fetch failed: {fetch_proc.stderr.strip()}",
            }

        remote_proc = _run_git(["rev-parse", f"origin/{safe_branch}"], cwd=target)
        if remote_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Failed to resolve origin/{safe_branch}: {remote_proc.stderr.strip()}",
            }
        remote = remote_proc.stdout.strip()

        counts_proc = _run_git(["rev-list", "--left-right", "--count", f"HEAD...origin/{safe_branch}"], cwd=target)
        if counts_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Failed to compare HEAD with origin/{safe_branch}: {counts_proc.stderr.strip()}",
            }
        count_parts = counts_proc.stdout.strip().split()
        if len(count_parts) != 2 or not all(p.isdigit() for p in count_parts):
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Unexpected rev-list count output: {counts_proc.stdout.strip()!r}",
            }
        ahead, behind = int(count_parts[0]), int(count_parts[1])

        if ahead == 0 and behind == 0:
            return {
                "status": "UP_TO_DATE",
                "mode": "git",
                "branch": safe_branch,
                "current": current,
                "remote": remote,
            }

        if ahead > 0 and behind == 0:
            return {
                "status": "AHEAD_OF_REMOTE",
                "mode": "git",
                "branch": safe_branch,
                "current": current,
                "remote": remote,
                "ahead": ahead,
                "behind": 0,
            }

        if ahead > 0 and behind > 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Branch has diverged from origin/{safe_branch} (ahead={ahead}, behind={behind}); cannot fast-forward.",
                "ahead": ahead,
                "behind": behind,
            }

        if check_only:
            return {
                "status": "UPDATE_AVAILABLE",
                "mode": "git",
                "branch": safe_branch,
                "current": current,
                "remote": remote,
                "behind": behind,
            }

        pull_proc = _run_git(["pull", "--ff-only", "origin", safe_branch], cwd=target)
        if pull_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"git pull --ff-only failed: {pull_proc.stderr.strip()}",
            }

        try:
            validate_plugin_manifest(target, canonical_url)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return {
                "status": "BLOCKED",
                "mode": "git",
                "reason": f"Post-update manifest validation failed: {exc}",
            }

        new_head_proc = _run_git(["rev-parse", "HEAD"], cwd=target)
        new_head = new_head_proc.stdout.strip() if new_head_proc.returncode == 0 else remote
        return {
            "status": "UPDATED",
            "mode": "git",
            "branch": safe_branch,
            "previous": current,
            "current": new_head,
        }

    # Case 2: Legacy non-git copy — stage strictly outside plugins/, validate, replace in place.
    if check_only:
        ls_proc = _run_git(["ls-remote", effective_clone_url, f"refs/heads/{safe_branch}"])
        if ls_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "replace_to_git",
                "reason": f"git ls-remote failed: {ls_proc.stderr.strip()}",
            }
        first_line = ls_proc.stdout.strip().splitlines()[0] if ls_proc.stdout.strip() else ""
        remote_sha = first_line.split()[0] if first_line else ""
        return {
            "status": "NON_GIT_INSTALL",
            "mode": "replace_to_git",
            "branch": safe_branch,
            "remote": remote_sha,
        }

    staging: Path | None = None
    backup: Path | None = None
    try:
        staging = create_safe_temp_dir("twa-update-stage-", target)
        backup = create_safe_temp_dir("twa-update-bak-", target)

        clone_proc = _run_git(["clone", "--branch", safe_branch, effective_clone_url, str(staging)])
        if clone_proc.returncode != 0:
            return {
                "status": "BLOCKED",
                "mode": "replace_to_git",
                "reason": f"git clone failed: {clone_proc.stderr.strip()}",
            }

        validate_plugin_manifest(staging, canonical_url)

        prev_backup = backup / "prev"
        shutil.copytree(target, prev_backup, symlinks=True)

        try:
            _clear_children(target)
            _copy_children(staging, target)
            validate_plugin_manifest(target, canonical_url)
        except Exception as swap_exc:
            try:
                _clear_children(target)
                _copy_children(prev_backup, target)
            except Exception as rollback_exc:
                return {
                    "status": "BLOCKED",
                    "mode": "replace_to_git",
                    "reason": f"Replace failed ({swap_exc}) and rollback failed ({rollback_exc})",
                }
            return {
                "status": "BLOCKED",
                "mode": "replace_to_git",
                "reason": f"Replace failed and rolled back cleanly: {swap_exc}",
            }

        new_head_proc = _run_git(["rev-parse", "HEAD"], cwd=target)
        new_head = new_head_proc.stdout.strip() if new_head_proc.returncode == 0 else ""
        return {
            "status": "UPDATED",
            "mode": "replace_to_git",
            "branch": safe_branch,
            "current": new_head,
        }
    except Exception as exc:
        return {"status": "BLOCKED", "mode": "replace_to_git", "reason": str(exc)}
    finally:
        if staging is not None:
            try:
                _remove_tree(staging)
            except OSError:
                pass
        if backup is not None:
            try:
                _remove_tree(backup)
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely update trustworthy-worker-agent from its canonical repository."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check for updates without modifying the installed plugin.",
    )
    parser.add_argument(
        "--branch",
        default="main",
        help="Branch to fetch/update from (default: main).",
    )
    args = parser.parse_args(argv)
    result = update_plugin(branch=args.branch, check_only=args.check)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"UP_TO_DATE", "UPDATE_AVAILABLE", "UPDATED", "AHEAD_OF_REMOTE", "NON_GIT_INSTALL"} else 1


if __name__ == "__main__":
    sys.exit(main())
