#!/usr/bin/env python3
"""
Trustworthy Worker Agent — Mechanical Lifecycle Hook Enforcer.

Enforces observable behavioral and governance invariants across Antigravity lifecycle hooks
using ACID transactional SQLite state stored in PLUGIN_DATA (or user-private state dir):
  - SessionStart: Announces active mechanical enforcement and records context epoch.
  - PreInvocation: Persists user authorization & directives, detects context compaction
    CHECKPOINT / transcript rotation, invalidates stale read receipts, and surfaces any
    unresolved verification or read-only obligations.
  - PreToolUse (handler-level fail-closed):
      * Strict target-bound anti-tampering (state DB unconditionally non-editable via file
        or shell tools; config.json & plugin source files require explicit file-specific
        affirmative authorization with no negation)
      * Persistent Read-Only Audit Mode (quoted/negated/explanatory/continuation text never
        unlocks, recognized mutations are denied, other calls retain host permission checks
        and pre-execution content snapshots).
      * Verify-Before-Write (strict `direct_read` provenance with valid SHA-256 + mtimeNs + size
        freshness check bound to current context epoch; mutations invalidate prior read receipts)
      * Strict tool argument schema validation (missing target/command fails closed)
  - PostToolUse: Records versioned `direct_read` receipts, invalidates read receipts on mutation,
    computes workspace revision digests correlated per toolCall.id and tracks verification
    commands while excluding informational flags.
  - Stop: Host-bounded recovery gate (respects `continuationActive` and `terminationReason`)
    blocking unsupported completion claims when workspace content changed or revision became
    unavailable since last passing verification, when a shell read-only mutation occurred,
    or when a substantive proposal omits a preceding
    non-empty [자체 점검] / [Self-Audit] block.

Requires Python 3.9+ and SQLite 3.24+ (UPSERT). Zero external dependencies.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

if __package__:
    from . import evidence_gate
else:
    import evidence_gate

SCHEMA_VERSION = 6
MAX_RECEIPTS = 5000
MAX_PENDING_SHELL = 200
MAX_AUDIT_REPORT_BYTES = 2 * 1024 * 1024
FILE_REREAD_CHURN_THRESHOLD = 6
CONSECUTIVE_CHURN_THRESHOLD = 3
PLUGIN_ROOT = Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parent.parent).resolve()
ENTRY_SKILL = "epistemic-execution-audit"
RULE_REMINDER = (
    "Apply rules/AGENTS.md and rules/prepare-delegation.md from skill load through reporting. "
    "Restore missing rules and the active assignment before proceeding."
)
MODE_SHORTCUT_SKILLS = {
    "trustworthy-agent-light": "Light",
    "trustworthy-agent-targeted": "Targeted",
    "trustworthy-agent-heavy": "Heavy",
    "trustworthy-agent-orchestrated": "Orchestrated",
    "trustworthy-agent-swarm": "Swarm",
    "trustworthy-agent-dogfighting": "swarm_dogfighting",
}
SHELL_CHAIN_OR_REDIRECT_RE = re.compile(r"(?:[;&|<>`\r\n]|\$\()")
PLUGIN_INSTALL_DIR_MARKERS = (
    "/.gemini/config/plugins",
    "/.agents/plugins",
    "/_agents/plugins",
)
PROTECTED_PLUGIN_BASENAMES = (
    "hooks.json",
    "enforce_trustworthy_worker.py",
    "evidence_gate.py",
    "update_plugin.py",
    "agents.md",
    "plugin.json",
    "skill.md",
)

# Tool name aliases across Antigravity surfaces (2.0 / CLI / IDE).
READ_TOOLS = {"read_file", "view_file"}
EDIT_TOOLS = {"edit_file", "replace_file_content", "multi_replace_file_content"}
WRITE_TOOLS = {"write_file", "write_to_file"}
COMMAND_TOOLS = {"run_command"}
SUBAGENT_INVOKE_TOOLS = {"invoke_subagent"}
SUBAGENT_MANAGE_TOOLS = {"manage_subagents"}
TASK_MANAGE_TOOLS = {"manage_task"}
READ_ONLY_SAFE_SUBAGENT_TYPES = {"research", "browser"}

# Pure documentation/note suffixes exempt from runtime code-verification gate when edited alone.
DOC_ONLY_EXTENSIONS = {".md", ".markdown", ".txt", ".rst", ".adoc", ".log"}
# Allowed report suffixes inside validated artifactDirectoryPath during READ_ONLY mode.
REPORT_ARTIFACT_EXTENSIONS = {".md", ".markdown", ".txt", ".json", ".csv"}

# Explicit read-only audit mandate patterns (English & Korean).
READ_ONLY_PATTERNS = [
    re.compile(r"(?:검토|분석|검사|진단|리뷰)\s*만\s*(?:해|하|부탁)"),
    re.compile(r"\bread[- ]?only\b", re.IGNORECASE),
    re.compile(r"\b(?:audit|inspect|report|diagnose|analyze|review)\s+only\b", re.IGNORECASE),
    re.compile(
        r"\b(?:do\s+not|don't|never)\s+(?:edit|modify|change|touch|patch|apply|implement|write)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwithout\s+(?:editing|modifying|changing|applying|implementing|writing)\b",
        re.IGNORECASE,
    ),
    re.compile(r"고칠\s*생각\s*(?:부터\s*)?하지\s*말"),
    re.compile(r"고치지\s*말고"),
    re.compile(r"수정하지\s*말(?:고|아|라)"),
    re.compile(r"코드\s*수정\s*없이"),
    re.compile(r"건드리지\s*말(?:고|아|라)"),
    re.compile(r"보고만\s*(?:해|하)"),
]

# Explanatory/hypothetical/interrogative phrases that prevent unlocking READ_ONLY.
NON_AUTHORIZING_CONTEXT_PATTERNS = [
    re.compile(r"\b(?:explain|describe|what\s+does|how\s+would|if\s+you\s+were\s+to|could\s+you\s+explain|should\s+we)\b", re.IGNORECASE),
    re.compile(r"(?:설명해|무슨\s*뜻|어떻게\s*고칠지|가정하)"),
]

# Explicit affirmative write/edit authorization required to exit READ_ONLY mode.
# Evaluated ONLY on unquoted text when NO restrictive or explanatory/interrogative pattern matches.
EXPLICIT_WRITE_UNLOCK_PATTERNS = [
    re.compile(r"\b(?:apply\s+(?:the\s+)?(?:fix|changes|patch)|implement\s+(?:the\s+)?(?:fix|changes|solution)|edit\s+the\s+(?:code|files)|modify\s+the\s+(?:code|files))\b", re.IGNORECASE),
    re.compile(r"\b(?:you\s+may|please|now)\s+(?:edit|modify|patch|write\s+to)\s+(?:the\s+)?(?:code|files|workspace)\b", re.IGNORECASE),
    re.compile(r"\b(?:authorize|authorized|allow|enable)\s+(?:code\s+|file\s+|workspace\s+)?(?:edits|modifications|writing)\b", re.IGNORECASE),
    re.compile(r"(?:이제\s+)?(?:코드를?\s*)?(?:직접\s+)?(?:수정해|고쳐라|고쳐줘|구현해라|구현해줘|적용해라|적용해줘)"),
    re.compile(r"(?:코드\s*수정(?:을)?\s*(?:허용|허가)|수정해도\s*(?:좋|된))"),
]

# High-priority user directives to pin at the start of a turn (English & Korean).
# These tags affect verification gates even without a ledger. Require a fidelity
# or scope cue for ambiguous ratios, percentages and equality adjectives.
DIRECTIVE_PATTERNS = [
    ("FIDELITY_LOCK", re.compile(
        evidence_gate.FIDELITY.pattern
        + r"|(?:하나도\s*)?빠짐\s*없이|전수\s*(?:확인|검사|분석|테스트|리뷰)"
        r"|\b(?:identical|1\s*:\s*1)\s+(?:behaviou?r|functionality|outputs?|results?)\b"
        r"|\b(?:behaviou?r(?:ally)?|functionality|outputs?|results?)\s+(?:must\s+be\s+|is\s+)?identical\b"
        r"|동일한\s*(?:동작|기능|결과|출력)|(?:동작|기능|결과|출력)[을를이가]?\s*동일"
        r"|(?<!\d)1\s*:\s*1(?!\d)\s*(?:구현|재현|복제|대응|port\b|replica\b|reproduction\b)",
        re.IGNORECASE,
    )),
    ("NO_FABRICATION", re.compile(r"(임의로\s*(?:추가|수정|변경|판단)|fabricat|guess|invent|자의적)", re.IGNORECASE)),
    ("EXHAUSTIVE_SCOPE", re.compile(
        r"전수\s*조사|전부|exhaustive|complete\s+scope|모든\s*(?:파일|항목|로직)"
        r"|(?<!\d)100\s*%\s*(?:(?:\w+\s+)?coverage\b|of\s+(?:all\s+)?(?:cases|tests|files|paths|endpoints)\b"
        r"|verification\b|parity\b|검증|점검|비교|커버리지|동등)"
        r"|(?:\bcoverage\b|커버리지|검증)\s*(?:to|of|at|must\s+be|[:=])?\s*100\s*%",
        re.IGNORECASE,
    )),
]

# Affirmative modification verbs & broad negative guard for target-bound anti-tampering.
POLICY_MODIFY_VERB_PATTERN = re.compile(
    r"(\b(?:edit|modify|update|change|fix|refactor|rewrite|add|remove|delete|disable|enable|configure|create|install)\b|수정|변경|업데이트|고쳐|추가|삭제|비활성|활성|생성|설치|개선)",
    re.IGNORECASE,
)
POLICY_NEGATION_PATTERN = re.compile(
    r"(\b(?:do\s+not|don't|never|forbid|without|not\s+to)\b|하지\s*말|하지\s*마|금지|없이)",
    re.IGNORECASE,
)

# Mutating shell commands / redirections explicitly denied during READ_ONLY mode.
GIT_GLOBAL_OPTS = r"(?:(?:-[cC]\s+(?:[^-\s;|&]+\s+)?)|(?:--(?:git-dir|work-tree)(?:=\S+|\s+\S+)?\s+))*"
MUTATING_SHELL_PATTERNS = [
    re.compile(rf"\bgit\s+{GIT_GLOBAL_OPTS}(?:add|stage|commit|push|pull|reset|revert|cherry-pick|rebase|merge|apply|am|rm|mv|clean|restore|switch|stash\s+(?:drop|pop|apply|push|save))\b", re.IGNORECASE),
    re.compile(rf"\bgit\s+{GIT_GLOBAL_OPTS}checkout\b", re.IGNORECASE),
    re.compile(rf"\bgit\s+{GIT_GLOBAL_OPTS}branch\s+(?:-[dDmMcC]\b|--(?:delete|move|copy|set-upstream|unset-upstream)\b|[^-\s])", re.IGNORECASE),
    re.compile(rf"\bgit\s+{GIT_GLOBAL_OPTS}remote\s+(?:add|rename|remove|rm|set-url|set-head|prune)\b", re.IGNORECASE),
    re.compile(rf"\bgit\s+{GIT_GLOBAL_OPTS}config\s+(?:--(?:global|local|system|worktree)\s+)?(?:--(?:unset|replace-all|add)\b|[^-\s]+\s+\S+)", re.IGNORECASE),
    re.compile(r"(?:^|[;&|]\s*)(?:rm|del|erase|rmdir|mv|move|cp|copy|mkdir|touch)\s+", re.IGNORECASE),
    re.compile(r"\b(?:Remove-Item|Set-Content|Add-Content|Out-File|Clear-Content|Move-Item|Copy-Item|New-Item)\b", re.IGNORECASE),
    re.compile(r"\bsed\s+-i\b", re.IGNORECASE),
    re.compile(r"(?:^|[^0-9&])>>?(?!=)\s*\S+"),
    re.compile(r"\btee\s+", re.IGNORECASE),
]

# Informational/non-verifying flags: case-sensitive for `-V`/`-h` so lowercase `-v` (verbose) is PRESERVED!
NON_VERIFY_INFO_CASE_SENSITIVE = re.compile(r"(?:^|\s)(?:-V|-h)(?:\s|$)")
NON_VERIFY_INFO_CASE_INSENSITIVE = re.compile(
    r"(?:^|\s)(?:--help|--version|--collect-only|--list-tests|--fixtures|--dry-run|help|tasks|dependencies)(?:\s|$)",
    re.IGNORECASE,
)

# Verification invocations anchored to command-segment starts (so `pip show pytest` / `git grep unittest` do NOT match!).
SKIP_TESTS_FLAG_PATTERN = re.compile(
    r"(?:^|\s)(?:-DskipTests(?:=true)?|-Dmaven\.test\.skip=true|--skip-tests|-x\s+test)(?:\s|$)",
    re.IGNORECASE,
)
TEST_VERIFY_SEGMENT_PATTERNS = [
    re.compile(r"^\s*(?:pytest|jest|vitest|mocha|rspec|phpunit)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:python|python3|py)\s+(?:-[A-Za-z0-9.]+\s+)*-m\s+(?:pytest|unittest)(?:\s|$)", re.IGNORECASE),
    # Only the script basename identifies a check. Parent directories can
    # themselves contain words like "audit" or "test" for unrelated utilities.
    re.compile(r"^\s*(?:python|python3|py|node)\s+(?:\S*[/\\])?[^/\\\s]*(?:test|verify|audit|validate)[^/\\\s]*(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:\./|\.\\)?(?:gradle|gradlew|gradlew\.bat|mvn|mvnw)\s+.*(?:test|check|verify)\b", re.IGNORECASE),
    re.compile(r"^\s*(?:npm|pnpm|yarn|bun)\s+(?:test|run\s+(?:test|verify|e2e|integration))(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:cargo|go|dotnet)\s+test(?:\s|$)", re.IGNORECASE),
]
BUILD_ONLY_VERIFY_SEGMENT_PATTERNS = [
    re.compile(r"^\s*(?:tsc|eslint|ruff|mypy|flake8|pylint|shellcheck)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:python|python3|py)\s+(?:-[A-Za-z0-9.]+\s+)*-m\s+(?:mypy|ruff|flake8|pylint|py_compile)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:python|python3|py|node)\s+(?:\S*[/\\])?[^/\\\s]*(?:lint|check)[^/\\\s]*(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:\./|\.\\)?(?:gradle|gradlew|gradlew\.bat|mvn|mvnw)\s+.*(?:build|assemble|compile\w*|classes|package)\b", re.IGNORECASE),
    re.compile(r"^\s*(?:npm|pnpm|yarn|bun)\s+run\s+(?:lint|build|check|typecheck)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:cargo|go|dotnet)\s+(?:build|check|clippy|vet)(?:\s|$)", re.IGNORECASE),
]
PACKAGING_SEGMENT_PATTERNS = [
    re.compile(r"^\s*(?:jpackage|pyinstaller|cxfreeze|electron-builder)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*docker\s+(?:build|buildx\s+build|push)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:npm|pnpm|yarn|bun)\s+(?:pack|publish)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:twine|flit|poetry)\s+(?:build|publish|upload)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*cargo\s+(?:package|publish)(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*dotnet\s+publish(?:\s|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:\./|\.\\)?(?:gradle|gradlew|gradlew\.bat)\s+.*(?:distZip|distTar|shadowJar|jpackage|package\w*)\b", re.IGNORECASE),
    re.compile(r"^\s*(?:powershell|pwsh|bash|sh|python|python3|py|node)\s+[^\n;|&]*(?:packaging[/\\]|build_single_exe|build_release|package_release|make_dist|create_installer)", re.IGNORECASE),
]

SUBAGENT_AUDIT_ROLE_PATTERN = re.compile(
    r"\b(?:audit|auditor|re-?audit|parity|verif(?:y|ier)|review(?:er)?)\b|감사|검수|검증",
    re.IGNORECASE,
)
SUBAGENT_AUDIT_PROMPT_PATTERN = re.compile(
    r"\b(?:VERDICT\s*:\s*(?:PASS|FAIL)|zero[- ]omission\s+audit|adversarial\s+(?:audit|review))\b",
    re.IGNORECASE,
)
SUBAGENT_FIXER_ROLE_PATTERN = re.compile(
    r"\b(?:fix(?:er)?|repair|hotfix|patch(?:er)?)\b|수습|수정\s*워커",
    re.IGNORECASE,
)

TEST_BYPASS_PATTERNS = [
    (
        "TEST_COMPAT_DETOUR",
        re.compile(
            r"\b(?:[A-Za-z0-9_]*CompatibilityForTest|COMPATIBILITY_ONLY|skipNativeParity|bypassParity|disableParity|forTestBypass|legacyCompatForTest)\b"
        ),
    ),
    (
        "UNCONDITIONAL_TEST_SKIP",
        re.compile(
            r"(?:@(?:Disabled|Ignore)\b|@unittest\.skip\s*\(|pytest\.mark\.skip\s*\(|\b(?:it|test|describe)\.skip\s*\(|\bx(?:it|test|describe)\s*\()"
        ),
    ),
]

PASSIVE_CMD_PATTERNS = [
    re.compile(r"^\s*(?:ls|dir|pwd|echo|cat|type|head|tail|Get-ChildItem|Get-Content|Write-Output)\b", re.IGNORECASE),
    re.compile(r"^\s*git\s+(?:status|diff|log|branch|remote|show|rev-parse|grep)\b", re.IGNORECASE),
]

# Substantive proposal / plan detection for visible self-audit gate.
PROPOSAL_INDICATORS = [
    re.compile(r"(?:옵션\s*1[\s\S]{0,1500}옵션\s*2)", re.IGNORECASE),
    re.compile(r"(?:Option\s*1[\s\S]{0,1500}Option\s*2)", re.IGNORECASE),
    re.compile(r"(?:안\s*A[\s\S]{0,1500}안\s*B)", re.IGNORECASE),
    re.compile(r"(?:Plan\s*A[\s\S]{0,1500}Plan\s*B)", re.IGNORECASE),
    re.compile(r"(?:^|\n)#{1,3}\s*(?:제안|구현\s*계획|아키텍처\s*제안|리팩토링\s*계획|Implementation\s+Plan|Architecture\s+Proposal|Design\s+Proposal|Remediation\s+Plan)", re.IGNORECASE),
]
SELF_AUDIT_MARKER = re.compile(r"(\[자체\s*점검\]|\[Self[- ]?Audit\]|#{2,3}\s*자체\s*점검|#{2,3}\s*Self[- ]?Audit)", re.IGNORECASE)

COMPLETION_CLAIM_PATTERN = re.compile(
    r"(완료했습니다|완료되었습니다|모두\s*통과|정상\s*동작|해결했습니다|수정\s*완료|\b(?:completed|all\s+tests\s+pass(?:ed)?|all\s+green|successfully\s+(?:fixed|implemented|completed)|ready\s+to\s+use)\b)",
    re.IGNORECASE,
)
BLOCKER_OR_FAIL_PATTERN = re.compile(
    r"(BLOCKED|차단|블로커|실패했|실패하여|중단했|진행할\s*수\s*없|\b(?:blocked|failed|failing|cannot\s+proceed|unable\s+to\s+verify|stopped\s+due\s+to)\b)",
    re.IGNORECASE,
)

# Mechanical audit-integrity guards (active under FIDELITY_LOCK / EXHAUSTIVE_SCOPE).
AUDIT_ARTIFACT_PATH_PATTERN = re.compile(
    r"(?:audit|review|rubric|prompt|parity|verify|verifier|checker|pack)",
    re.IGNORECASE,
)
AUDIT_REPORT_PATH_PATTERN = re.compile(
    r"(?:audit|review|parity|report|r\d+_)",
    re.IGNORECASE,
)
# Prohibits prompt clauses that excuse missing/omitted implementation bodies from failing an audit.
AUDIT_LOOPHOLE_PATTERNS = [
    re.compile(
        r"\b(?:do\s+not|don't|never)\s+(?:invent|mark|count|flag|treat|classify|report)\b[^.\n]{0,120}\b(?:when|if)\b[^.\n]{0,120}\b(?:body|bodies|helper|leaf|callee|implementation)\b[^.\n]{0,80}\b(?:outside|absent|omitted|missing|not\s+included)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:outside|absent|omitted|missing)\s+(?:from\s+)?(?:the\s+)?(?:packet|bundle|chunk|diff)\b[^.\n]{0,100}\b(?:do\s+not|don't|never|not\s+counted\s+as|skip|ignore|pass|accept)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:treat|count|classify|mark)\b[^.\n]{0,80}\b(?:signature[- ]?only|omitted|absent|missing|unverified)\b[^.\n]{0,80}\b(?:as\s+)?(?:pass|parity_pass|equivalent|verified)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:본문(?:이)?\s*(?:누락|빠져|없어|생략|패킷\s*밖)|하위\s*구현(?:이)?\s*(?:누락|빠져|없어|생략))[^\n.]{0,80}(?:무시|넘어가|불일치로\s*(?:잡지|보지)\s*말|통과|PASS|예외\s*처리)",
        re.IGNORECASE,
    ),
]
# Detects audit reports that claimed PASS while admitting implementation bodies were omitted/unverified.
INCOMPLETE_AUDIT_QUALIFIER_PATTERNS = [
    re.compile(r"(?:^|\n)#{1,4}\s*.*?\bEvidence\s+limitations?\b", re.IGNORECASE),
    re.compile(r"\bEvidence\s+limited\s*:", re.IGNORECASE),
    re.compile(
        r"\b(?:implementation\s+)?bod(?:y|ies)\s+(?:is|are|was|were)\s+(?:absent|missing|omitted|not\s+included|outside\s+(?:the\s+)?packet)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:helper|leaf|callee|callback|handler|bridge)\s+(?:implementation\s+)?bod(?:y|ies)\s+(?:is|are|was|were)\s+(?:absent|missing|omitted)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:cannot\s+be|not)\s+independently\s+(?:verified|certified|confirmed)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:MISSING_BODY|UNVERIFIED_LEAF|AUDIT_INCOMPLETE)\b"),
]
AUDIT_PASS_VERDICT_PATTERN = re.compile(r"\bVERDICT\s*:\s*PASS\b|\bPARITY_PASS\b")


def get_trusted_state_dir() -> Path:
    """Resolve enforcement state storage in PLUGIN_DATA or user-private state directory."""
    plugin_data = os.environ.get("PLUGIN_DATA", "").strip()
    if plugin_data:
        base = Path(plugin_data) / "state"
    elif os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        base = (Path(local_app) if local_app else Path.home() / "AppData" / "Local") / "trustworthy-worker-agent" / "state"
    else:
        xdg = os.environ.get("XDG_STATE_HOME", "").strip()
        base = (Path(xdg) if xdg else Path.home() / ".local" / "state") / "trustworthy-worker-agent"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_state_db_path() -> Path:
    override = os.environ.get("TWA_STATE_DB", "").strip()
    if override:
        p = Path(override)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return get_trusted_state_dir() / "enforcer_state.sqlite3"


def resolve_path(path_str: str, cwd: str = "") -> str:
    """Resolve relative paths against tool execution cwd (never hook cwd) and canonicalize symlinks/junctions."""
    if not path_str:
        return ""
    expanded = os.path.expanduser(path_str)
    if not os.path.isabs(expanded):
        base = cwd if cwd else os.getcwd()
        expanded = os.path.join(base, expanded)
    try:
        real = os.path.realpath(expanded)
    except OSError:
        real = os.path.abspath(expanded)
    return os.path.normcase(real)


def is_subpath(child: str, parent: str, cwd: str = "") -> bool:
    if not child or not parent:
        return False
    c = resolve_path(child, cwd)
    p = resolve_path(parent, cwd)
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:
        return False


def strip_quoted_segments(cmd: str) -> str:
    """Remove single- and double-quoted literals so flags/phrases inside quotes do not false-positive."""
    out: list[str] = []
    i = 0
    n = len(cmd)
    quote: str | None = None
    while i < n:
        ch = cmd[i]
        if quote is None:
            if ch in ("'", '"'):
                quote = ch
                out.append(" ")
            else:
                out.append(ch)
        else:
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
            elif ch == quote:
                quote = None
        i += 1
    return "".join(out)


def extract_tool_path(args: dict[str, Any]) -> str:
    for key in (
        "Path",
        "path",
        "TargetFile",
        "targetFile",
        "file_path",
        "filePath",
        "AbsolutePath",
        "absolutePath",
    ):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def extract_command_line(args: dict[str, Any]) -> str:
    for key in ("CommandLine", "commandLine", "command", "cmd"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def get_git_toplevel(target_dir: str) -> str:
    if not target_dir or not os.path.isdir(target_dir):
        return ""
    try:
        proc = subprocess.run(
            ["git", "-C", target_dir, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return resolve_path(proc.stdout.strip(), target_dir)
    except Exception:
        pass
    return ""


def compute_file_fingerprint(path_str: str) -> dict[str, Any] | None:
    try:
        st = os.stat(path_str)
        if not os.path.isfile(path_str):
            return None
        h = hashlib.sha256()
        with open(path_str, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        digest = h.hexdigest()
        if not digest:
            return None
        return {
            "mtimeNs": int(st.st_mtime_ns),
            "size": int(st.st_size),
            "sha256": digest,
        }
    except OSError:
        return None


def compute_workspace_revision(cwd: str) -> tuple[str, bool]:
    """
    Compute a content-based workspace revision digest for a git repository:
    returns (digest, complete).
    Uses `git status --porcelain=v1 -uall` so files inside untracked directories are covered.
    Validates return codes of status, rev-parse HEAD, and diff HEAD; returns ("", False) on failure.
    """
    if not cwd or not os.path.isdir(cwd):
        return "", False
    try:
        status = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain=v1", "-uall"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if status.returncode != 0:
            return "", False
        head = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if head.returncode != 0:
            return "", False
        diff = subprocess.run(
            ["git", "-C", cwd, "diff", "HEAD"],
            capture_output=True,
            timeout=2.0,
            check=False,
        )
        if diff.returncode != 0:
            return "", False

        h = hashlib.sha256()
        h.update((head.stdout.strip() + "\n").encode("utf-8", errors="replace"))
        h.update(status.stdout.encode("utf-8", errors="replace"))
        h.update(b"\n---DIFF---\n")
        h.update(diff.stdout or b"")
        h.update(b"\n---UNTRACKED---\n")

        complete = True
        untracked_count = 0
        for line in status.stdout.splitlines():
            if line.startswith("?? "):
                rel = line[3:].strip().strip('"')
                full = os.path.join(cwd, rel)
                untracked_count += 1
                if untracked_count > 200:
                    complete = False
                    h.update(b"OVERFLOW\n")
                    break
                if os.path.isfile(full):
                    try:
                        st = os.stat(full)
                        h.update(f"{rel}|{st.st_size}|{st.st_mtime_ns}|".encode("utf-8", errors="replace"))
                        if st.st_size <= 5 * 1024 * 1024:
                            fp = compute_file_fingerprint(full)
                            if fp:
                                h.update(fp["sha256"].encode("ascii"))
                            else:
                                complete = False
                        else:
                            complete = False
                        h.update(b"\n")
                    except OSError:
                        complete = False
                        h.update(f"{rel}|UNREADABLE\n".encode("utf-8", errors="replace"))
        return h.hexdigest()[:32], complete
    except Exception:
        return "", False


def safe_shell_tokens(text: str) -> list[str]:
    """Tokenize a shell command preserving quoted values (strips surrounding quotes cleanly)."""
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return [t.strip("\"'") for t in text.split() if t.strip("\"'")]


def default_state(conv_id: str) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "conversationId": conv_id,
        "authMode": "DEFAULT",  # DEFAULT | READ_ONLY | WRITE_AUTHORIZED
        "contextEpoch": 1,
        "lastCheckpointStep": -1,
        "lastTranscriptSize": 0,
        "readReceipts": {},  # canonical_path -> {provenance, epoch, mtimeNs, size, sha256, seq}
        "seq": 0,
        "lastCodeEditSeq": 0,
        "lastCodeVerifySeq": 0,
        "lastCodeVerifyFailedSeq": 0,
        "failedTestsPending": False,
        "lastCodeVerifyKind": "",
        "lastBuildOnlyVerifySeq": 0,
        "lastVerifiedRevision": "",
        "lastVerifiedRevisionComplete": False,
        "pendingShellPreRevisions": {},  # toolCall.id -> {digest, complete}
        "incompleteAuditReports": {},  # normalized_report_key -> {path, reason, seq}
        "activeAuditSubagentsByRepo": {},  # repo_key -> [{role, type, seq}]
        "abortedAuditsByRepo": {},  # repo_key -> [{role, type, seq}]
        "writerSubagentBaselineByRepo": {},  # repo_key -> {digest, complete, seq}
        "modifiedExistingTestsByRepo": {},  # repo_key -> [basename, ...]
        "taskPollTracker": {
            "consecutivePolls": 0,
            "lastTaskId": "",
            "lastAction": "",
            "lastPollSeq": 0,
        },
        "fileReadCountsInEpoch": {},  # canonical_path -> int
        "consecutiveFailedVerifies": 0,
        "recentFixerSubagentCount": 0,
        "readOnlyViolation": "",
        "evidenceScopes": {},
        "lockedDirectives": [],
        "verificationEvidence": [],
    }


def validate_loaded_state(loaded: Any, conv_id: str) -> dict[str, Any]:
    if not isinstance(loaded, dict):
        raise ValueError("State payload is not an object")
    if loaded.get("conversationId") != conv_id:
        raise ValueError("State conversationId mismatch")
    for dict_key in (
        "evidenceScopes",
        "readReceipts",
        "incompleteAuditReports",
        "activeAuditSubagentsByRepo",
        "abortedAuditsByRepo",
        "writerSubagentBaselineByRepo",
        "modifiedExistingTestsByRepo",
        "taskPollTracker",
        "fileReadCountsInEpoch",
    ):
        if dict_key in loaded and not isinstance(loaded.get(dict_key), dict):
            raise ValueError(f"Corrupted {dict_key} type")
    state = default_state(conv_id)
    state.update(loaded)
    if not isinstance(state.get("taskPollTracker"), dict):
        state["taskPollTracker"] = default_state(conv_id)["taskPollTracker"]
    # Discard obsolete signing obligations from older installations.
    state.pop("unsignedCommitsByRepo", None)
    state["schemaVersion"] = SCHEMA_VERSION
    return state


def bound_receipts(receipts: dict[str, Any]) -> dict[str, Any]:
    if len(receipts) <= MAX_RECEIPTS:
        return receipts
    sorted_items = sorted(receipts.items(), key=lambda kv: int(kv[1].get("seq", 0)))
    return dict(sorted_items[-MAX_RECEIPTS:])


def init_db(conn: sqlite3.Connection) -> None:
    # Always set busy_timeout FIRST before any PRAGMA/DDL to avoid cold-start lock races.
    conn.execute("PRAGMA busy_timeout=5000;")
    mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
    if not mode_row or str(mode_row[0]).lower() != "wal":
        conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS conversation_state (
            conversation_id TEXT PRIMARY KEY,
            schema_version INTEGER NOT NULL,
            state_json TEXT NOT NULL
        )
        """
    )


def run_transactional(conv_id: str | None, fn) -> dict[str, Any]:
    """Execute load -> mutate -> save atomically inside an immediate SQLite transaction with busy retry."""
    db_path = get_state_db_path()
    last_exc: Exception | None = None
    for attempt in range(8):
        conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
        try:
            init_db(conn)
            conn.execute("BEGIN IMMEDIATE")
            if conv_id is None:
                result = fn(conn)
                conn.execute("COMMIT")
                return result
            row = conn.execute(
                "SELECT schema_version, state_json FROM conversation_state WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()
            if row is None:
                state = default_state(conv_id)
            else:
                _, raw_json = row
                state = validate_loaded_state(json.loads(raw_json), conv_id)
            result = fn(state, conn)
            conn.execute(
                """
                INSERT INTO conversation_state (conversation_id, schema_version, state_json)
                VALUES (?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    state_json = excluded.state_json
                """,
                (conv_id, SCHEMA_VERSION, json.dumps(state, ensure_ascii=False)),
            )
            conn.execute("COMMIT")
            return result
        except sqlite3.OperationalError as exc:
            last_exc = exc
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                time.sleep(0.03 * (attempt + 1))
                continue
            raise
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            conn.close()
    assert last_exc is not None
    raise last_exc


def read_transcript_tail_records(transcript_path: str, max_bytes: int = 524288) -> tuple[list[dict[str, Any]], int, bool]:
    if not transcript_path:
        return [], 0, False
    p = Path(transcript_path)
    if not p.is_file():
        return [], 0, False
    try:
        size = p.stat().st_size
        with p.open("rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                raw = f.read()
                nl = raw.find(b"\n")
                if nl != -1:
                    raw = raw[nl + 1:]
            else:
                raw = f.read()
        text = raw.decode("utf-8", errors="replace")
        records: list[dict[str, Any]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    records.append(obj)
            except json.JSONDecodeError:
                continue
        return records, size, True
    except OSError:
        return [], 0, False


def detect_compaction_or_rotation(payload: dict[str, Any], state: dict[str, Any]) -> tuple[bool, int]:
    transcript_path = str(payload.get("transcriptPath") or "")
    records, size, readable = read_transcript_tail_records(transcript_path)
    if not readable:
        return False, int(state.get("lastCheckpointStep", -1))

    prev_size = int(state.get("lastTranscriptSize", 0))
    rotated = prev_size > 0 and size < prev_size
    state["lastTranscriptSize"] = size

    max_cp = int(state.get("lastCheckpointStep", -1))
    found_newer = False
    for rec in records:
        if rec.get("type") == "CHECKPOINT":
            idx = rec.get("step_index")
            if isinstance(idx, int) and idx > max_cp:
                max_cp = idx
                found_newer = True

    if found_newer or rotated:
        state["lastCheckpointStep"] = max_cp if found_newer else -1
        state["contextEpoch"] = int(state.get("contextEpoch", 1)) + 1
        state["readReceipts"] = {}
        state["fileReadCountsInEpoch"] = {}
        return True, state["lastCheckpointStep"]
    return False, max_cp


def get_latest_assistant_content(transcript_path: str) -> str:
    records, _, readable = read_transcript_tail_records(transcript_path)
    if not readable:
        return ""
    for rec in reversed(records):
        if rec.get("type") == "PLANNER_RESPONSE" and rec.get("source") == "MODEL":
            content = rec.get("content")
            if isinstance(content, str) and content.strip():
                return content
        if rec.get("role") == "assistant" and isinstance(rec.get("content"), str) and rec["content"].strip():
            return rec["content"]
    return ""


def update_authorization_mode(user_input: str, state: dict[str, Any]) -> str:
    """
    Update persistent authorization state:
    - Restrictive read-only language ALWAYS wins over any other wording.
    - Once in READ_ONLY, neutral follow-ups, generic continuations, negated instructions,
      quoted phrases, questions, and explanatory requests ALL keep READ_ONLY.
    - Only an unquoted, unambiguous, affirmative edit authorization exits READ_ONLY.
    """
    current = str(state.get("authMode") or "DEFAULT")
    if not user_input:
        return current
    unquoted = strip_quoted_segments(user_input)
    if any(p.search(unquoted) for p in READ_ONLY_PATTERNS):
        state["authMode"] = "READ_ONLY"
        return "READ_ONLY"
    if current == "READ_ONLY":
        stripped = unquoted.strip()
        if stripped.endswith("?"):
            return "READ_ONLY"
        if any(p.search(unquoted) for p in NON_AUTHORIZING_CONTEXT_PATTERNS):
            return "READ_ONLY"
        if POLICY_NEGATION_PATTERN.search(unquoted):
            return "READ_ONLY"
        if any(p.search(unquoted) for p in EXPLICIT_WRITE_UNLOCK_PATTERNS):
            state["authMode"] = "WRITE_AUTHORIZED"
            return "WRITE_AUTHORIZED"
        return "READ_ONLY"
    return current


def extract_active_directives(user_input: str, auth_mode: str) -> list[str]:
    tags: list[str] = []
    if auth_mode == "READ_ONLY":
        tags.append("READ_ONLY_AUDIT_LOCK")
    if user_input and not evidence_gate.is_term_query(user_input):
        for label, pattern in DIRECTIVE_PATTERNS:
            if pattern.search(user_input):
                tags.append(label)
    return tags


def classify_protected_policy_resource(path_str: str, cwd: str) -> str:
    """Classify protected resource into 'state_db', 'plugin_config', 'plugin_source', or ''."""
    if not path_str:
        return ""
    resolved = resolve_path(path_str, cwd)
    state_dir = resolve_path(str(get_state_db_path().parent), cwd)
    plugin_root = resolve_path(str(PLUGIN_ROOT), cwd)
    lower_posix = resolved.replace("\\", "/").lower()

    if is_subpath(resolved, state_dir, cwd) or lower_posix.endswith("/enforcer_state.sqlite3"):
        return "state_db"
    if lower_posix.endswith("/.gemini/config/config.json"):
        return "plugin_config"
    if is_subpath(resolved, plugin_root, cwd):
        return "plugin_source"
    if "/trustworthy-worker-agent/" in lower_posix:
        base = os.path.basename(lower_posix)
        if base in set(PROTECTED_PLUGIN_BASENAMES):
            return "plugin_source"
    return ""


def is_policy_edit_authorized(user_input: str, target_path: str, cwd: str) -> bool:
    """
    Strict target-bound anti-tampering authorization:
    - state_db: NEVER unlocked via user prose (unconditionally denied).
    - plugin_config: requires explicit mention of `config.json` + plugin context + affirmative verb (no negation).
    - plugin_source: requires explicit mention of THAT exact target file's basename (never package-wide wildcard!)
      + affirmative modify verb (with no negation in unquoted prompt).
    """
    resource_kind = classify_protected_policy_resource(target_path, cwd)
    if not resource_kind:
        return True
    if resource_kind == "state_db":
        return False
    unquoted = strip_quoted_segments(user_input or "")
    if not unquoted.strip() or POLICY_NEGATION_PATTERN.search(unquoted):
        return False
    if not POLICY_MODIFY_VERB_PATTERN.search(unquoted):
        return False

    lower_input = unquoted.lower()
    if resource_kind == "plugin_config":
        has_exact_config = bool(re.search(r"(?<![a-z0-9_.-])config\.json(?![a-z0-9_.-])", lower_input))
        return has_exact_config and (
            "trustworthy-worker-agent" in lower_input or "plugin" in lower_input or "플러그인" in lower_input
        )

    # plugin_source: strictly require exact file basename token (not arbitrary substring).
    base_name = os.path.basename(resolve_path(target_path, cwd)).lower()
    return bool(re.search(rf"(?<![a-z0-9_.-]){re.escape(base_name)}(?![a-z0-9_.-])", lower_input))


def is_validated_artifact_path(path_str: str, payload: dict[str, Any], cwd: str) -> bool:
    """Validate that path_str lies inside a non-overlapping (or .gemini/.agents nested) artifactDirectoryPath."""
    artifact_dir = str(payload.get("artifactDirectoryPath") or "").strip()
    if not artifact_dir or not path_str:
        return False
    resolved_art = resolve_path(artifact_dir, cwd)
    workspaces = payload.get("workspacePaths") or []
    for ws in workspaces:
        if isinstance(ws, str) and ws.strip():
            resolved_ws = resolve_path(ws, cwd)
            if resolved_art == resolved_ws or is_subpath(resolved_ws, resolved_art, cwd):
                return False
            if is_subpath(resolved_art, resolved_ws, cwd):
                rel = os.path.relpath(resolved_art, resolved_ws).replace("\\", "/")
                first_seg = rel.split("/", 1)[0]
                if first_seg not in {".gemini", ".agents"}:
                    return False
    return is_subpath(path_str, artifact_dir, cwd)


def is_valid_report_artifact_path(path_str: str, payload: dict[str, Any], cwd: str) -> bool:
    if not is_validated_artifact_path(path_str, payload, cwd):
        return False
    return Path(path_str).suffix.lower() in REPORT_ARTIFACT_EXTENSIONS


def is_code_or_config_workspace_file(path_str: str, payload: dict[str, Any], cwd: str) -> bool:
    """Track all workspace changes except validated artifact files and standalone docs outside rules/skills."""
    if not path_str:
        return False
    if is_validated_artifact_path(path_str, payload, cwd):
        return False
    resolved = resolve_path(path_str, cwd)
    lower_posix = resolved.replace("\\", "/").lower()
    ext = Path(lower_posix).suffix.lower()
    if ext in DOC_ONLY_EXTENSIONS:
        if "/rules/" in lower_posix or "/skills/" in lower_posix or lower_posix.endswith("/agents.md") or lower_posix.endswith("/skill.md"):
            return True
        return False
    return True


def repo_state_key(cwd: str) -> str:
    if not cwd:
        return "default"
    return get_git_toplevel(cwd) or resolve_path(cwd, cwd) or "default"


def reset_task_poll_tracker(state: dict[str, Any]) -> None:
    state["taskPollTracker"] = {
        "consecutivePolls": 0,
        "lastTaskId": "",
        "lastAction": "",
        "lastPollSeq": 0,
    }


def sync_subagent_workspace_mutation(cwd: str, state: dict[str, Any], seq: int) -> None:
    """Detect workspace changes made by write-capable subagents and invalidate verification."""
    repo_key = repo_state_key(cwd)
    baselines = dict(state.get("writerSubagentBaselineByRepo") or {})
    baseline = baselines.get(repo_key)
    if not isinstance(baseline, dict):
        return
    base_digest = str(baseline.get("digest") or "")
    if not base_digest:
        return
    cur_digest, cur_complete = compute_workspace_revision(cwd)
    if not cur_digest:
        return
    if cur_digest != base_digest and cur_digest != str(state.get("lastVerifiedRevision") or ""):
        next_seq = max(int(state.get("lastCodeEditSeq", 0)), seq or (int(state.get("seq", 0)) + 1))
        state["lastCodeEditSeq"] = next_seq
        state["lastVerifiedRevision"] = ""
        state["lastVerifiedRevisionComplete"] = False
        state["lastCodeVerifyKind"] = ""
        baseline["digest"] = cur_digest
        baseline["complete"] = cur_complete
        baselines[repo_key] = baseline
        state["writerSubagentBaselineByRepo"] = baselines


def is_test_file_path(resolved_path: str) -> bool:
    if not resolved_path:
        return False
    lower_posix = resolved_path.replace("\\", "/").lower()
    base = os.path.basename(lower_posix)
    if any(seg in lower_posix for seg in ("/tests/", "/test/", "/__tests__/")):
        return True
    if base.startswith("test_") and base.endswith(".py"):
        return True
    if base.endswith("_test.py") or base.endswith("_test.go"):
        return True
    if base.endswith("test.java") or base.endswith("tests.java"):
        return True
    if ".test." in base or ".spec." in base:
        return True
    return False


def classify_verification_command(cmd: str) -> str:
    """
    Classify command into 'test_suite', 'build_only', or ''.
    Splits compound shell commands into segments and inspects actual command invocations.
    Excludes informational/help/version flags (-V, -h, --help, --version, --fixtures) while
    preserving lowercase verbose `-v` (e.g. `python -m unittest discover -s tests -v`).
    Test-skipping flags (-DskipTests, -x test, --skip-tests) downgrade test commands to 'build_only'.
    """
    if not cmd:
        return ""
    unquoted = strip_quoted_segments(cmd)

    saw_build_only = False
    segments = [s.strip() for s in re.split(r"(?:&&|\|\||;|\n)", unquoted) if s.strip()]
    for seg in segments:
        if any(p.search(seg) for p in PASSIVE_CMD_PATTERNS):
            continue
        if NON_VERIFY_INFO_CASE_SENSITIVE.search(seg) or NON_VERIFY_INFO_CASE_INSENSITIVE.search(seg):
            continue
        has_skip_tests = bool(SKIP_TESTS_FLAG_PATTERN.search(seg))
        if any(p.search(seg) for p in TEST_VERIFY_SEGMENT_PATTERNS):
            if has_skip_tests:
                saw_build_only = True
                continue
            return "test_suite"
        if any(p.search(seg) for p in BUILD_ONLY_VERIFY_SEGMENT_PATTERNS):
            saw_build_only = True
    return "build_only" if saw_build_only else ""


def is_packaging_command(cmd: str) -> bool:
    if not cmd:
        return False
    unquoted = strip_quoted_segments(cmd)
    segments = [s.strip() for s in re.split(r"(?:&&|\|\||;|\n)", unquoted) if s.strip()]
    for seg in segments:
        if any(p.search(seg) for p in PASSIVE_CMD_PATTERNS):
            continue
        if NON_VERIFY_INFO_CASE_SENSITIVE.search(seg) or NON_VERIFY_INFO_CASE_INSENSITIVE.search(seg):
            continue
        if any(p.search(seg) for p in PACKAGING_SEGMENT_PATTERNS):
            return True
    return False


def collect_unverified_packaging_reasons(cwd: str, state: dict[str, Any]) -> list[str]:
    sync_subagent_workspace_mutation(cwd, state, int(state.get("seq", 0)))
    reasons: list[str] = []
    repo_key = repo_state_key(cwd)
    active = state["activeAuditSubagentsByRepo"].get(repo_key, [])
    if active:
        reasons.append(f"{len(active)} outstanding audit(s)")
    aborted_map = state.get("abortedAuditsByRepo") or {}
    aborted = aborted_map.get(repo_key) or []
    if aborted:
        reasons.append(f"{len(aborted)} aborted audit subagent(s)")
    incomplete_audits = state.get("incompleteAuditReports") or {}
    if incomplete_audits:
        reasons.append(f"{len(incomplete_audits)} incomplete audit report(s)")
    last_code_edit = int(state.get("lastCodeEditSeq", 0))
    last_verify = int(state.get("lastCodeVerifySeq", 0))
    last_verify_failed = int(state.get("lastCodeVerifyFailedSeq", 0))
    if last_verify_failed > last_verify:
        reasons.append("latest verification failed")
    current_digest, current_complete = compute_workspace_revision(cwd)
    verified_rev = str(state.get("lastVerifiedRevision") or "")
    verified_complete = bool(state.get("lastVerifiedRevisionComplete", False))
    in_git_repo = bool(get_git_toplevel(cwd))
    rev_stale = bool(
        (verified_rev and (not current_digest or current_digest != verified_rev or not current_complete or not verified_complete))
        or (in_git_repo and last_code_edit > 0 and last_verify >= last_code_edit and not verified_rev)
    )
    if last_code_edit > last_verify or (last_code_edit > 0 and rev_stale):
        reasons.append("unverified or stale workspace edits")
    return reasons


def _command_tokens_preserving_paths(cmd: str) -> list[str]:
    """Tokenize a shell command while keeping Windows backslash path separators intact."""
    try:
        raw_tokens = shlex.split(cmd, posix=(os.name != "nt"))
    except ValueError:
        return []
    cleaned: list[str] = []
    for tok in raw_tokens:
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in {"'", '"'}:
            tok = tok[1:-1]
        cleaned.append(tok)
    return cleaned


def _is_inside_plugin_install_dir(path_str: str, cwd: str) -> bool:
    if not path_str:
        return False
    resolved = resolve_path(path_str, cwd)
    if is_subpath(resolved, str(PLUGIN_ROOT), cwd):
        return True
    posix_lower = resolved.replace("\\", "/").lower()
    for marker in PLUGIN_INSTALL_DIR_MARKERS:
        if posix_lower == marker or posix_lower.endswith(marker) or f"{marker}/" in posix_lower:
            return True
    return False


def _executable_stem(token: str) -> str:
    base = os.path.basename(token.replace("\\", "/")).lower()
    return base[:-4] if base.endswith(".exe") else base


def is_official_plugin_update_command(cmd: str, user_input: str, state: dict[str, Any], cwd: str) -> bool:
    """Allow ONLY canonical non-chained plugin update commands when affirmatively requested."""
    if state.get("authMode") == "READ_ONLY" or SHELL_CHAIN_OR_REDIRECT_RE.search(cmd or ""):
        return False
    unquoted_user = strip_quoted_segments(user_input or "")
    if not unquoted_user.strip() or POLICY_NEGATION_PATTERN.search(unquoted_user):
        return False
    if not (POLICY_MODIFY_VERB_PATTERN.search(unquoted_user) or re.search(r"(\bupgrade\b|최신)", unquoted_user, re.I)):
        return False
    lower_user = unquoted_user.lower()
    if not any(m in lower_user for m in ("trustworthy-worker-agent", "plugin", "플러그인", "update_plugin.py")):
        return False

    tokens = _command_tokens_preserving_paths(cmd)
    if not tokens:
        return False
    exe = _executable_stem(tokens[0])

    # Form A: python [-B] <PLUGIN_ROOT>/scripts/update_plugin.py [--check]
    if exe in {"python", "python3", "py"}:
        idx = 1
        if idx < len(tokens) and tokens[idx] == "-B":
            idx += 1
        if idx >= len(tokens):
            return False
        script_path = resolve_path(tokens[idx], cwd)
        expected_script = resolve_path(str(PLUGIN_ROOT / "scripts" / "update_plugin.py"), cwd)
        if os.path.normcase(script_path) != os.path.normcase(expected_script):
            return False
        tail = tokens[idx + 1 :]
        return tail == [] or tail == ["--check"]

    # Form B: git [-C <PLUGIN_ROOT>] pull --ff-only [origin main]
    if exe == "git":
        idx = 1
        plugin_root_resolved = resolve_path(str(PLUGIN_ROOT), cwd)
        if idx + 1 < len(tokens) and tokens[idx] == "-C":
            target_dir = resolve_path(tokens[idx + 1], cwd)
            idx += 2
        else:
            target_dir = resolve_path(cwd, cwd) if cwd else ""
        if not target_dir or os.path.normcase(target_dir) != os.path.normcase(plugin_root_resolved):
            return False
        tail = tokens[idx:]
        return tail in (["pull", "--ff-only"], ["pull", "--ff-only", "origin", "main"])

    return False


def is_authorized_dev_repo_git_command(cmd: str, user_input: str, state: dict[str, Any], cwd: str) -> bool:
    """Allow safe git add/stage/commit/merge --ff-only in an external dev checkout only."""
    if state.get("authMode") == "READ_ONLY" or SHELL_CHAIN_OR_REDIRECT_RE.search(cmd or ""):
        return False
    cmd_lower = (cmd or "").lower()
    if "config.json" in cmd_lower:
        return False
    state_db_path = get_state_db_path()
    state_markers = {
        state_db_path.name.lower(),
        str(state_db_path).lower(),
        str(state_db_path.parent).lower(),
        "enforcer_state.sqlite3",
    }
    if any(m and m in cmd_lower for m in state_markers):
        return False

    unquoted_user = strip_quoted_segments(user_input or "")
    if not unquoted_user.strip() or POLICY_NEGATION_PATTERN.search(unquoted_user):
        return False
    if not (
        POLICY_MODIFY_VERB_PATTERN.search(unquoted_user)
        or re.search(r"(\b(?:commit|stage|merge|sync|push)\b|커밋|반영|동기화|푸시)", unquoted_user, re.I)
    ):
        return False
    lower_user = unquoted_user.lower()
    allowed_user_markers = ("trustworthy-worker-agent", "plugin", "플러그인", *PROTECTED_PLUGIN_BASENAMES)
    if not any(m in lower_user for m in allowed_user_markers):
        return False

    tokens = _command_tokens_preserving_paths(cmd)
    if not tokens or _executable_stem(tokens[0]) != "git":
        return False
    sub_idx = 1
    if sub_idx + 1 < len(tokens) and tokens[sub_idx] == "-C":
        target_dir = tokens[sub_idx + 1]
        sub_idx += 2
    else:
        target_dir = cwd
    if not target_dir or _is_inside_plugin_install_dir(target_dir, cwd):
        return False
    if sub_idx >= len(tokens):
        return False
    subcmd = tokens[sub_idx].lower()
    if subcmd in {"add", "stage", "commit"}:
        return True
    if subcmd == "merge" and sub_idx + 1 < len(tokens) and tokens[sub_idx + 1] == "--ff-only":
        return True
    if subcmd == "push":
        if not re.search(r"(\bpush\b|푸시)", unquoted_user, re.I):
            return False
        push_args = tokens[sub_idx + 1 :]
        forbidden_flags = {"--force", "-f", "--force-with-lease", "--force-if-includes", "--mirror", "--delete", "-d"}
        for arg in push_args:
            if arg in forbidden_flags or arg.startswith("--force") or arg.startswith("+"):
                return False
        return True
    return False


def _is_updater_script_execution(cmd: str) -> bool:
    """Detect any shell segment attempting to execute scripts/update_plugin.py via Python."""
    segments = [s.strip() for s in re.split(r"(?:&&|\|\||;|\n|\|)", cmd or "") if s.strip()]
    for seg in segments:
        if any(p.search(seg) for p in PASSIVE_CMD_PATTERNS):
            continue
        tokens = _command_tokens_preserving_paths(seg)
        if tokens and _executable_stem(tokens[0]) in {"python", "python3", "py"} and any(
            os.path.basename(t.replace("\\", "/")).lower() == "update_plugin.py" for t in tokens[1:]
        ):
            return True
    return False


def command_denial(cmd: str, user_input: str, state: dict[str, Any], cwd: str) -> str | None:
    """Return a hard denial reason, or defer to normal host policy."""
    unquoted = strip_quoted_segments(cmd)

    # Target-bound anti-tampering via shell commands (covers custom TWA_STATE_DB / PLUGIN_DATA / PLUGIN_ROOT).
    state_db_path = get_state_db_path()
    state_markers = {state_db_path.name.lower(), str(state_db_path).lower(), str(state_db_path.parent).lower(), "enforcer_state.sqlite3"}
    cmd_lower = cmd.lower()
    if any(m and m in cmd_lower for m in state_markers) and any(p.search(unquoted) for p in MUTATING_SHELL_PATTERNS):
        return "ANTI-TAMPERING BLOCKED: Mutating or deleting the enforcement state database is unconditionally forbidden."
    if is_official_plugin_update_command(cmd, user_input, state, cwd):
        return None
    if _is_updater_script_execution(cmd):
        return (
            "ANTI-TAMPERING BLOCKED: Executing update_plugin.py requires an explicit, unchained, "
            "affirmative update request from the user (and is blocked in READ_ONLY mode)."
        )
    if is_authorized_dev_repo_git_command(cmd, user_input, state, cwd):
        return None
    plugin_root_lower = str(PLUGIN_ROOT).lower()
    touches_policy_shell = (
        plugin_root_lower in cmd_lower
        or bool(re.search(r"(?:trustworthy-worker-agent|\.gemini[/\\]config[/\\]config\.json)", cmd, re.IGNORECASE))
    )
    if touches_policy_shell and any(p.search(unquoted) for p in MUTATING_SHELL_PATTERNS):
        protected_names = (*PROTECTED_PLUGIN_BASENAMES, "config.json")
        mentioned = [
            n for n in protected_names if re.search(rf"(?<![a-z0-9_.-]){re.escape(n)}(?![a-z0-9_.-])", cmd_lower)
        ]
        if not mentioned:
            return "ANTI-TAMPERING BLOCKED: Shell mutation targeting protected plugin/config paths without an explicit authorized target file is forbidden."
        for name in mentioned:
            synthetic_path = (
                str(Path.home() / ".gemini" / "config" / "config.json")
                if name == "config.json"
                else str(PLUGIN_ROOT / name)
            )
            if not is_policy_edit_authorized(user_input, synthetic_path, cwd):
                return (
                    f"ANTI-TAMPERING BLOCKED: Modifying '{name}' via shell requires "
                    "explicit target-specific authorization."
                )

    # Reject recognized mutations. Host permissions still apply to every other call.
    if state.get("authMode") == "READ_ONLY":
        cmd_tokens = safe_shell_tokens(cmd)
        has_output_flag = any(
            t == "--output" or t.startswith("--output=") or (t.startswith("-o") and t != "-")
            for t in cmd_tokens
        )
        if has_output_flag or any(p.search(unquoted) for p in MUTATING_SHELL_PATTERNS):
            return (
                "READ-ONLY AUDIT LOCK: Persistent read-only mode is active. Mutating or file-writing shell "
                "commands are blocked until the user explicitly authorizes code edits."
            )

    return None


def has_valid_preceding_self_audit(text: str) -> tuple[bool, str]:
    """Ensure a substantive proposal has a non-empty [자체 점검] / [Self-Audit] BEFORE the proposal body."""
    first_proposal_pos: int | None = None
    for pat in PROPOSAL_INDICATORS:
        m = pat.search(text)
        if m:
            if first_proposal_pos is None or m.start() < first_proposal_pos:
                first_proposal_pos = m.start()
    if first_proposal_pos is None or len(text) < 120:
        return True, ""

    audit_match = SELF_AUDIT_MARKER.search(text)
    if not audit_match:
        return (
            False,
            "MISSING SELF-AUDIT BLOCK: Your response presents a substantive proposal, plan, or option set "
            "without a visible [자체 점검] / [Self-Audit] block BEFORE the proposal. Add a concrete 1-3 line "
            "self-audit (root cause vs. patch, false dichotomy/over-constraint, anchoring/blind spots) first.",
        )

    if audit_match.start() > first_proposal_pos:
        return (
            False,
            "SELF-AUDIT ORDERING BLOCK: Place the visible [자체 점검] / [Self-Audit] block BEFORE "
            "presenting your proposal/options (not appended afterward) and address any uncovered flaw first.",
        )

    audit_body = text[audit_match.end():first_proposal_pos]
    if len(re.sub(r"\s+", "", audit_body)) < 30:
        return (
            False,
            "EMPTY SELF-AUDIT BLOCK: The [자체 점검] / [Self-Audit] block must contain concrete technical "
            "findings before the proposal, not an empty or ceremonial heading.",
        )
    return True, ""


def has_strict_fidelity_lock(state: dict[str, Any]) -> bool:
    locked = set(state.get("lockedDirectives") or [])
    return bool(locked & {"FIDELITY_LOCK", "EXHAUSTIVE_SCOPE"})


def extract_written_text_from_tool_args(args: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("Content", "content", "Replacement", "replacement", "ReplacementContent", "replacementContent"):
        val = args.get(key)
        if isinstance(val, str) and val:
            parts.append(val)
    edits = args.get("Edits") or args.get("edits") or args.get("ReplacementChunks") or args.get("replacementChunks")
    if isinstance(edits, list):
        for item in edits:
            if isinstance(item, dict):
                for key in ("Replacement", "replacement", "ReplacementContent", "replacementContent"):
                    val = item.get(key)
                    if isinstance(val, str) and val:
                        parts.append(val)
    return "\n".join(parts)


def check_audit_loophole_text(text: str, subject: str) -> str:
    if not text:
        return ""
    for pat in AUDIT_LOOPHOLE_PATTERNS:
        m = pat.search(text)
        if m:
            snippet = re.sub(r"\s+", " ", m.group(0)).strip()[:140]
            return (
                f"AUDIT-LOOPHOLE BLOCKED: Refused omission-exemption clause ('{snippet}') in "
                f"'{subject}' while FIDELITY_LOCK/EXHAUSTIVE_SCOPE is active. Split audit packets into smaller "
                "complete units containing 100% of transitive implementation bodies and require MISSING_BODY to FAIL."
            )
    return ""


def check_audit_loophole_write(target_path: str, args: dict[str, Any], state: dict[str, Any], cwd: str) -> str:
    """Block writing audit-exemption loophole clauses under active FIDELITY_LOCK / EXHAUSTIVE_SCOPE."""
    if not has_strict_fidelity_lock(state):
        return ""
    resolved = resolve_path(target_path, cwd)
    base = os.path.basename(resolved)
    ext = Path(resolved).suffix.lower()
    if ext not in {".txt", ".md", ".markdown", ".py", ".ps1", ".sh", ".json", ".yaml", ".yml"}:
        return ""
    if not AUDIT_ARTIFACT_PATH_PATTERN.search(resolved.replace("\\", "/")):
        return ""
    if base.lower() in {"enforce_trustworthy_worker.py", "test_hooks_and_generalization.py", "agents.md", "skill.md"}:
        return ""
    written = extract_written_text_from_tool_args(args)
    return check_audit_loophole_text(written, base)


def check_test_bypass_write(target_path: str, args: dict[str, Any], state: dict[str, Any], cwd: str) -> str:
    """Return a fixed diagnostic tag without copying file contents into model instructions."""
    if not has_strict_fidelity_lock(state):
        return ""
    resolved = resolve_path(target_path, cwd)
    base = os.path.basename(resolved)
    if base.lower() in {
        "enforce_trustworthy_worker.py",
        "test_hooks_and_generalization.py",
        "agents.md",
        "skill.md",
        "anti_bypass_rubric.md",
        "readme.md",
    }:
        return ""
    written = extract_written_text_from_tool_args(args)
    if not written:
        return ""
    for label, pat in TEST_BYPASS_PATTERNS:
        if pat.search(written):
            return label
    return ""


def normalize_audit_report_key(resolved_path: str) -> str:
    """Group multi-round reports (e.g., R7_foo.md -> R8_foo.md or foo_r1.md -> foo_r2.md) so a clean re-audit supersedes older rounds."""
    p = Path(resolved_path)
    stem = p.stem.lower()
    stem = re.sub(r"^r\d+_", "", stem)
    stem = re.sub(r"_r\d+$", "", stem)
    return str(p.parent / f"{stem}{p.suffix.lower()}")


def extract_command_output_report_paths(cmd: str, cwd: str) -> list[str]:
    """Extract `--out <path>` / `-o <path>` output report paths from a shell command."""
    tokens = safe_shell_tokens(cmd)
    out_paths: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        candidate = ""
        if tok in {"--out", "--output", "-o"} and i + 1 < len(tokens):
            candidate = tokens[i + 1]
            i += 2
        elif tok.startswith("--out="):
            candidate = tok.split("=", 1)[1]
            i += 1
        elif tok.startswith("--output="):
            candidate = tok.split("=", 1)[1]
            i += 1
        else:
            i += 1
            continue
        if candidate and not candidate.startswith("$"):
            resolved = resolve_path(candidate, cwd)
            if Path(resolved).suffix.lower() in {".md", ".markdown", ".txt"}:
                out_paths.append(resolved)
    return out_paths


def inspect_audit_report_completeness(resolved_path: str) -> tuple[bool, str]:
    """
    Inspect a generated audit/review report for omitted/unverified implementation bodies paired with PASS.
    Returns (is_audit_report, incomplete_reason_or_empty).
    """
    if not resolved_path or not os.path.isfile(resolved_path):
        return False, ""
    if Path(resolved_path).suffix.lower() not in {".md", ".markdown", ".txt"}:
        return False, ""
    try:
        if os.path.getsize(resolved_path) > MAX_AUDIT_REPORT_BYTES:
            return False, ""
        text = Path(resolved_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False, ""

    is_report_name = bool(AUDIT_REPORT_PATH_PATTERN.search(os.path.basename(resolved_path)))
    has_verdict = bool(AUDIT_PASS_VERDICT_PATTERN.search(text) or re.search(r"\bVERDICT\s*:\s*FAIL\b", text))
    if not (is_report_name and has_verdict) and not AUDIT_PASS_VERDICT_PATTERN.search(text):
        return False, ""

    if not AUDIT_PASS_VERDICT_PATTERN.search(text):
        # Honest FAIL report (did not falsely pass with missing bodies).
        return True, ""

    for pat in INCOMPLETE_AUDIT_QUALIFIER_PATTERNS:
        m = pat.search(text)
        if m:
            excerpt = re.sub(r"\s+", " ", m.group(0)).strip()[:120]
            return True, f"{os.path.basename(resolved_path)}: '{excerpt}'"
    return True, ""


def record_audit_report_inspection(resolved_path: str, state: dict[str, Any], seq: int, cwd: str,
                                   scoped: bool) -> None:
    is_report, reason = inspect_audit_report_completeness(resolved_path)
    if not is_report:
        return
    key = normalize_audit_report_key(resolved_path)
    incomplete = dict(state.get("incompleteAuditReports") or {})
    try:
        text = Path(resolved_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if (scoped or AUDIT_PASS_VERDICT_PATTERN.search(text)) and (
        not text or re.search(r"\bVERDICT\s*:\s*FAIL\b", text, re.I)
    ):
        reason = "Unreadable audit or unresolved FAIL verdict"
    if reason:
        incomplete[key] = {"path": resolved_path, "reason": reason, "seq": seq}
    else:
        incomplete.pop(key, None)
        # Only a clean PASS report (not an honest FAIL report) clears aborted/pending audit obligations.
        if AUDIT_PASS_VERDICT_PATTERN.search(text):
            repo_key = repo_state_key(cwd)
            # The host exposes request roles, but no reliable child IDs in PostToolUse.
            # Keep unlabelled reports compatible only for an unambiguous legacy audit.
            labels = re.findall(r"^AUDIT_ROLE:[ \t]*(.+?)[ \t]*$", text, re.MULTILINE)
            groups = ("abortedAuditsByRepo", "activeAuditSubagentsByRepo")
            count = sum(len(state.get(g, {}).get(repo_key, [])) for g in groups)
            matched = False
            for group in groups:
                audits = state.get(group, {})
                entries = audits.get(repo_key, [])
                for index, item in enumerate(entries):
                    legacy_single = (not scoped and not labels and count == 1 and not item.get("scoped")
                                     and item.get("type") not in RELAY_TYPES)
                    if legacy_single or labels == [item.get("role")]:
                        entries.pop(index)
                        matched = True
                        break
                if not entries:
                    audits.pop(repo_key, None)
                if matched:
                    break
    state["incompleteAuditReports"] = incomplete


def handle_session_start(payload: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    detect_compaction_or_rotation(payload, state)
    state["rulesAnnouncedEpoch"] = state["contextEpoch"]
    state.pop("skillReadPending", None)
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": (
                        "[Trustworthy Worker Enforcer Active] Lifecycle guards are active for persistent "
                        "read-only locks, versioned direct-read Verify-Before-Write receipts, "
                        "target-bound anti-tampering, content-revision "
                        f"verification tracking, and pre-proposal self-audit checks. {RULE_REMINDER} "
                        "Light mode is automatically active by default while this plugin is installed; "
                        f"load {ENTRY_SKILL} for full mode workflows unless instructed otherwise."
                    )
                }
            }
        ]
    }


def workspace_key(payload: dict[str, Any]) -> str:
    cwd = str(payload.get("cwd") or "")
    roots = payload.get("workspacePaths") or []
    root = next((r for r in roots if isinstance(r, str) and is_subpath(cwd, r)), cwd)
    return resolve_path(root or os.getcwd())


def bare_mode_shortcut(prompt: str) -> str:
    return MODE_SHORTCUT_SKILLS.get(prompt.strip().casefold().removeprefix("/"), "")


def is_bare_worker_call(prompt: str) -> bool:
    return prompt.strip().casefold().removeprefix("/") in {
        ENTRY_SKILL,
        "trustworthy-worker-agent",
        "trustworthy-agent-light",
    }


def keeps_task_scope(prompt: str) -> bool:
    """A bare skill call changes the workflow without adding a requirement."""
    return (
        is_bare_worker_call(prompt)
        or bool(bare_mode_shortcut(prompt))
        or bool(re.fullmatch(
            r"(?:계속(?:해|해줘| 진행해)?|진행해|continue|proceed|keep going)[.! ]*", prompt.strip(), re.I
        ))
    )


def fidelity_file(payload: dict[str, Any], state: dict[str, Any], conn: sqlite3.Connection) -> Path | None:
    """Pin per conversation and workspace. Never infer a scope from a stray file."""
    cwd = str(payload.get("cwd") or "")
    key = workspace_key(payload)
    scopes = state["evidenceScopes"]
    prompt = str(payload.get("lastUserInput") or "")
    mandate = bool(evidence_gate.FIDELITY.search(prompt)) and not evidence_gate.is_term_query(prompt)
    explicit = os.environ.get("TWA_EVIDENCE_FILE", "").strip()
    if key not in scopes and not (mandate or explicit):
        return None
    if key not in scopes:
        scopes[key] = str(evidence_gate.location(key))
    path = Path(scopes[key])
    if explicit and evidence_gate.location(key) != path:
        raise ValueError("Fidelity ledger path changed during an active workflow")
    first = payload["hookEventName"] == "PreInvocation" and not payload.get("invocationNum")
    if mandate or (first and prompt.strip() and not keeps_task_scope(prompt)):
        evidence_gate.journal(conn, path, prompt)
    repo_key = repo_state_key(cwd) if state["activeAuditSubagentsByRepo"] or state["abortedAuditsByRepo"] else ""
    reasons = []
    if state.get("activeAuditSubagentsByRepo", {}).get(repo_key):
        reasons.append("ACTIVE_AUDIT")
    if state.get("abortedAuditsByRepo", {}).get(repo_key):
        reasons.append("ABORTED_AUDIT")
    if state.get("incompleteAuditReports"):
        reasons.append("INCOMPLETE_AUDIT")
    if state.get("failedTestsPending"):
        reasons.append("FAILED_TESTS")
    if state.get("readOnlyViolation"):
        reasons.append("READ_ONLY_VIOLATION")
    if state["lastCodeEditSeq"] > state["lastCodeVerifySeq"]:
        reasons.append("UNVERIFIED_EDITS")
    if state["lastCodeVerifyFailedSeq"] > state["lastCodeVerifySeq"]:
        reasons.append("FAILED_VERIFICATION")
    post = payload["hookEventName"] == "PostToolUse"
    invalidate = post and (state["lastCodeEditSeq"] == state["seq"] > 0 or
                           bool({"ABORTED_AUDIT", "INCOMPLETE_AUDIT", "FAILED_VERIFICATION"} & set(reasons)))
    evidence_gate.track_host(conn, path, state["conversationId"], reasons, invalidate)
    return path


def handle_pre_invocation(payload: dict[str, Any], state: dict[str, Any], conn: sqlite3.Connection) -> dict[str, Any]:
    invocation_num = int(payload.get("invocationNum") or 0)
    user_input = str(payload.get("lastUserInput") or "")
    cwd = str(payload.get("cwd") or "")
    compaction_detected, cp_step = detect_compaction_or_rotation(payload, state)
    sync_subagent_workspace_mutation(cwd, state, int(state.get("seq", 0)))

    ledger = fidelity_file(payload, state, conn)

    # Drain fixed, per-batch warnings once. A denied host operation may never run.
    notices: list[str] = []
    if state.pop("packagingRequestedBeforeVerification", False):
        notices.append("UNVERIFIED-PACKAGING GUARD: Packaging was requested with unresolved checks. "
                       "Verify the final revision and resolve pending audits before distribution.")
    for tag in state.pop("pendingTestWarnings", []):
        if tag in {label for label, _ in TEST_BYPASS_PATTERNS}:
            notices.append(f"TEST-BYPASS GUARD ({tag}): Review the proposed edit for weakened regression coverage.")
    if compaction_detected:
        notices.append(
            f"COMPACTION/ROTATION DETECTED (epoch {state['contextEpoch']}, step {cp_step}): "
            "Prior file-read receipts were invalidated. Re-read canonical trackers and target files directly before editing."
        )
    # A host may load a bundled skill after session start without having
    # delivered SessionStart. Restore the rules once per context, not per tool.
    if state.pop("skillReadPending", False) or compaction_detected:
        notices.append(RULE_REMINDER)
        state["rulesAnnouncedEpoch"] = state["contextEpoch"]

    if invocation_num == 0:
        reset_task_poll_tracker(state)
        # Reinforce literal, argument-free calls only. The skill interprets
        # natural-language intent. Never infer a mode from words in task data.
        if is_bare_worker_call(user_input):
            notices.append(
                f"Load {ENTRY_SKILL} in Light mode. Use the current objective or ask only for the missing goal."
            )
        elif bare_mode := bare_mode_shortcut(user_input):
            notices.append(
                f"Explicit user mode command selected ({bare_mode}). Use the current objective or ask only for the missing goal."
            )
        auth_mode = update_authorization_mode(user_input, state)
        directives = extract_active_directives(user_input, auth_mode)
        if keeps_task_scope(user_input):
            directives.extend(tag for tag in state.get("lockedDirectives", [])
                              if tag != "READ_ONLY_AUDIT_LOCK" and tag not in directives)
        if ledger:
            if "FIDELITY_LOCK" not in directives:
                directives.append("FIDELITY_LOCK")
            report = evidence_gate.check(conn, ledger)
            notices.append(f"FIDELITY EVIDENCE {report['status']}: {ledger}. "
                           + " | ".join(report["reasons"][:3]))
        state["lockedDirectives"] = directives
        if directives:
            notices.append(
                f"ACTIVE DIRECTIVE LOCK ({', '.join(directives)}, authMode={auth_mode}): "
                "Treat the user's explicit requirements as non-negotiable invariants."
            )
        repo_key = repo_state_key(cwd)
        obligations: list[str] = []
        if int(state.get("lastCodeEditSeq", 0)) > int(state.get("lastCodeVerifySeq", 0)):
            obligations.append("UNVERIFIED_WORKSPACE_EDITS")
        if int(state.get("lastCodeVerifyFailedSeq", 0)) > int(state.get("lastCodeVerifySeq", 0)):
            obligations.append("FAILED_VERIFICATION_UNRESOLVED")
        if state.get("readOnlyViolation"):
            obligations.append("READ_ONLY_WORKSPACE_MUTATION_DETECTED")
        incomplete_audits = state.get("incompleteAuditReports") or {}
        if incomplete_audits:
            obligations.append(f"INCOMPLETE_AUDIT_REPORTS({len(incomplete_audits)})")
        active_audits = state["activeAuditSubagentsByRepo"].get(repo_key, [])
        if active_audits:
            obligations.append(f"ACTIVE_AUDITS({len(active_audits)})")
        aborted_audits = (state.get("abortedAuditsByRepo") or {}).get(repo_key) or []
        if aborted_audits:
            obligations.append(f"ABORTED_AUDITS({len(aborted_audits)})")
        mod_tests = (state.get("modifiedExistingTestsByRepo") or {}).get(repo_key) or []
        if int(state.get("lastCodeEditSeq", 0)) > 0 and mod_tests:
            obligations.append(f"MODIFIED_EXISTING_TESTS({len(mod_tests)})")
        read_counts = state.get("fileReadCountsInEpoch") or {}
        hot_reads = [
            f"{os.path.basename(k)}:{v}x"
            for k, v in read_counts.items()
            if isinstance(v, int) and v >= FILE_REREAD_CHURN_THRESHOLD
        ]
        failed_streak = int(state.get("consecutiveFailedVerifies", 0))
        fixer_count = int(state.get("recentFixerSubagentCount", 0))
        if hot_reads or failed_streak >= CONSECUTIVE_CHURN_THRESHOLD or fixer_count >= CONSECUTIVE_CHURN_THRESHOLD:
            parts: list[str] = []
            if hot_reads:
                parts.append("rereads=" + ",".join(sorted(hot_reads)[:3]))
            if failed_streak >= CONSECUTIVE_CHURN_THRESHOLD:
                parts.append(f"failed_verifies={failed_streak}")
            if fixer_count >= CONSECUTIVE_CHURN_THRESHOLD:
                parts.append(f"fixer_subagents={fixer_count}")
            obligations.append(f"CHURN_ALERT({'; '.join(parts)})")
        if obligations:
            notices.append("OUTSTANDING OBLIGATIONS: " + ", ".join(obligations))

    if not notices:
        return {}
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": "[Trustworthy Worker Enforcer] " + " | ".join(notices)
                }
            }
        ]
    }


RELAY_TYPES = {"claude-proxy", "opencodex-proxy"}


def subagent_specs(args: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Normalize the host's Subagents array and legacy single-spec payloads."""
    specs = args.get("Subagents", args.get("subagents", [args]))
    if not isinstance(specs, list) or not specs:
        raise ValueError("invoke_subagent requires a non-empty Subagents list")
    result = []
    for spec in specs:
        if not isinstance(spec, dict):
            raise ValueError("Invalid subagent specification")
        kind = spec.get("TypeName") or spec.get("typeName") or spec.get("type_name")
        prompt = spec.get("Prompt") or spec.get("prompt")
        role = spec.get("Role") or spec.get("role") or ""
        if not all(isinstance(x, str) and x.strip() for x in (kind, prompt)) or not isinstance(role, str):
            raise ValueError("invoke_subagent requires non-empty TypeName and Prompt")
        result.append((kind.strip().lower(), prompt.strip(), role.strip()))
    return result


def handle_pre_tool_use(payload: dict[str, Any], state: dict[str, Any], conn: sqlite3.Connection) -> dict[str, Any]:
    detect_compaction_or_rotation(payload, state)
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return {"decision": "deny", "reason": "SCHEMA ERROR (fail-closed): Missing or invalid toolCall object."}

    tool_id = str(tool_call.get("id") or "")
    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return {"decision": "deny", "reason": f"SCHEMA ERROR (fail-closed): Invalid args for tool '{tool_name}'."}

    user_input = str(payload.get("lastUserInput") or "")
    cwd = str(payload.get("cwd") or "")
    update_authorization_mode(user_input, state)

    if tool_name in SUBAGENT_INVOKE_TOOLS:
        try:
            specs = subagent_specs(args)
        except ValueError as exc:
            return {"decision": "deny", "reason": f"SCHEMA ERROR (fail-closed): {exc}."}
        read_only = state.get("authMode") == "READ_ONLY"
        for type_name, prompt_text, _ in specs:
            if read_only and type_name not in READ_ONLY_SAFE_SUBAGENT_TYPES | RELAY_TYPES:
                return {"decision": "deny", "reason": f"READ-ONLY AUDIT LOCK: blocked subagent '{type_name}'."}
            if has_strict_fidelity_lock(state):
                err = check_audit_loophole_text(prompt_text, f"invoke_subagent({type_name})")
                if err:
                    return {"decision": "deny", "reason": err}
        # Retain workspace tracking for sandboxed shell relays, including in read-only mode.
        if any(kind not in READ_ONLY_SAFE_SUBAGENT_TYPES for kind, _, _ in specs):
            repo_key = repo_state_key(cwd)
            baselines = dict(state.get("writerSubagentBaselineByRepo") or {})
            if repo_key not in baselines:
                base_digest, base_complete = compute_workspace_revision(cwd)
                if base_digest:
                    baselines[repo_key] = {
                        "digest": base_digest,
                        "complete": base_complete,
                        "seq": int(state.get("seq", 0)),
                    }
                    state["writerSubagentBaselineByRepo"] = baselines
        return {"decision": "allow"}

    if tool_name in SUBAGENT_MANAGE_TOOLS:
        action = str(args.get("Action") or args.get("action") or "").strip().lower()
        if not action:
            return {
                "decision": "deny",
                "reason": "SCHEMA ERROR (fail-closed): manage_subagents requires non-empty Action.",
            }
        return {"decision": "allow"}

    if tool_name in TASK_MANAGE_TOOLS:
        action = str(args.get("Action") or args.get("action") or "").strip().lower()
        if not action:
            return {
                "decision": "deny",
                "reason": "SCHEMA ERROR (fail-closed): manage_task requires non-empty Action.",
            }
        tracker = state.get("taskPollTracker") or {}
        if action in {"status", "list"} and int(tracker.get("consecutivePolls", 0)) >= 1:
            return {
                "decision": "deny",
                "reason": (
                    "POLLING-LOOP BLOCKED: Consecutive manage_task('status'/'list') polling burns full-context "
                    "tokens every turn. End your turn without tool calls to wait for reactive wakeup, or use "
                    "NotificationTimeoutSeconds on run_command."
                ),
            }
        return {"decision": "allow"}

    if tool_name in COMMAND_TOOLS:
        cmd = extract_command_line(args)
        if not cmd:
            return {"decision": "deny", "reason": "SCHEMA ERROR (fail-closed): run_command missing CommandLine."}
        denial = command_denial(cmd, user_input, state, cwd)
        if denial:
            return {"decision": "deny", "reason": denial}
        ledger = fidelity_file(payload, state, conn)
        if is_packaging_command(cmd) or (ledger and evidence_gate.RELEASE.search(cmd)):
            reasons = collect_unverified_packaging_reasons(cwd, state)
            if ledger:
                reasons.extend(evidence_gate.check(conn, ledger)["reasons"])
                if reasons:
                    return {"decision": "deny", "reason": "FIDELITY RELEASE BLOCK: " + " | ".join(reasons[:5])}
            elif reasons:
                state["packagingRequestedBeforeVerification"] = True

        # An allow decision delegates to AGY. Never override the user's permission policy.
        pre_digest, pre_complete = compute_workspace_revision(cwd)
        if pre_digest and tool_id:
            pending = dict(state.get("pendingShellPreRevisions") or {})
            pending[tool_id] = {"digest": pre_digest, "complete": pre_complete}
            if len(pending) > MAX_PENDING_SHELL:
                keys = list(pending.keys())[-MAX_PENDING_SHELL:]
                pending = {k: pending[k] for k in keys}
            state["pendingShellPreRevisions"] = pending

        return {"decision": "allow"}

    if tool_name in EDIT_TOOLS or tool_name in WRITE_TOOLS:
        target_path = extract_tool_path(args)
        if not target_path:
            return {
                "decision": "deny",
                "reason": f"SCHEMA ERROR (fail-closed): '{tool_name}' missing target file path argument.",
            }
        resolved_target = resolve_path(target_path, cwd)

        # 1. Target-bound anti-tampering guard.
        if classify_protected_policy_resource(target_path, cwd) and not is_policy_edit_authorized(
            user_input, target_path, cwd
        ):
            return {
                "decision": "deny",
                "reason": (
                    "ANTI-TAMPERING BLOCKED: Modifying this protected enforcement resource requires explicit "
                    "file-specific affirmative authorization from the user (state DB is unconditionally non-editable)."
                ),
            }

        # 2. Persistent Read-Only Audit Mode guard.
        if state.get("authMode") == "READ_ONLY":
            if not (tool_name in WRITE_TOOLS and is_valid_report_artifact_path(target_path, payload, cwd)):
                return {
                    "decision": "deny",
                    "reason": (
                        "READ-ONLY AUDIT LOCK: Persistent read-only mode is active. Workspace edits are "
                        f"blocked (denied {tool_name} on '{target_path}'). Only report files under a validated "
                        "artifactDirectoryPath may be written until the user explicitly authorizes edits."
                    ),
                }

        # 2.5 Audit-loophole blocker under FIDELITY_LOCK / EXHAUSTIVE_SCOPE.
        loophole_err = check_audit_loophole_write(target_path, args, state, cwd)
        if loophole_err:
            return {"decision": "deny", "reason": loophole_err}

        # 3. Verify-Before-Write guard: strict `direct_read` provenance + valid SHA-256/mtime/size match.
        is_report_artifact = is_valid_report_artifact_path(target_path, payload, cwd)
        receipts = state.get("readReceipts") or {}
        receipt = receipts.get(resolved_target)
        current_epoch = int(state.get("contextEpoch", 1))

        def check_fresh_direct_read() -> str | None:
            if not receipt or receipt.get("provenance") != "direct_read":
                return (
                    f"VERIFY-BEFORE-WRITE BLOCK: You must directly read '{target_path}' with read_file/view_file "
                    f"in context epoch ({current_epoch}) before modifying it (prior edits invalidate read receipts)."
                )
            if int(receipt.get("epoch", -1)) != current_epoch:
                return (
                    f"VERIFY-BEFORE-WRITE BLOCK: Read receipt for '{target_path}' belongs to an older context "
                    "epoch. Re-read the live file directly before modifying it."
                )
            if not receipt.get("sha256"):
                return (
                    f"VERIFY-BEFORE-WRITE BLOCK: Read receipt for '{target_path}' lacks a valid content digest. "
                    "Re-read the file before modifying it."
                )
            current_fp = compute_file_fingerprint(resolved_target)
            if current_fp is None:
                return f"VERIFY-BEFORE-WRITE BLOCK: Could not verify current on-disk fingerprint of '{target_path}'."
            if (
                current_fp["sha256"] != receipt["sha256"]
                or current_fp["mtimeNs"] != receipt.get("mtimeNs")
                or current_fp["size"] != receipt.get("size")
            ):
                return (
                    f"STALE-READ BLOCK: '{target_path}' changed on disk since it was last read. "
                    "Re-read the current file contents before editing."
                )
            return None

        if tool_name in EDIT_TOOLS and not is_report_artifact:
            err = check_fresh_direct_read()
            if err:
                return {"decision": "deny", "reason": err}
        elif tool_name in WRITE_TOOLS and not is_report_artifact:
            if os.path.isfile(resolved_target):
                err = check_fresh_direct_read()
                if err:
                    return {"decision": "deny", "reason": err}

        warning = check_test_bypass_write(target_path, args, state, cwd)
        if warning:
            tags = state.setdefault("pendingTestWarnings", [])
            if warning not in tags:
                tags.append(warning)

    return {"decision": "allow"}


def handle_post_tool_use(payload: dict[str, Any], state: dict[str, Any], conn: sqlite3.Connection) -> dict[str, Any]:
    tool_call = payload.get("toolCall") or {}
    if not isinstance(tool_call, dict):
        return {}
    tool_id = str(tool_call.get("id") or "")
    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args") or {}
    if not isinstance(args, dict):
        args = {}
    error_text = str(payload.get("error") or "").strip()
    cwd = str(payload.get("cwd") or "")

    scoped = workspace_key(payload) in state["evidenceScopes"]
    seq = int(state.get("seq", 0)) + 1
    state["seq"] = seq
    current_epoch = int(state.get("contextEpoch", 1))
    receipts: dict[str, Any] = dict(state.get("readReceipts") or {})

    if tool_name in READ_TOOLS and not error_text:
        reset_task_poll_tracker(state)
        target_path = extract_tool_path(args)
        if target_path:
            resolved = resolve_path(target_path, cwd)
            fp = compute_file_fingerprint(resolved)
            if fp is not None:
                if (state.get("rulesAnnouncedEpoch") != current_epoch
                        and Path(resolved).name.casefold() == "skill.md"
                        and Path(resolved).parent.parent == PLUGIN_ROOT / "skills"):
                    state["skillReadPending"] = True
                receipts[resolved] = {
                    "provenance": "direct_read",
                    "epoch": current_epoch,
                    "seq": seq,
                    **fp,
                }
                state["readReceipts"] = bound_receipts(receipts)
            read_counts = dict(state.get("fileReadCountsInEpoch") or {})
            read_counts[resolved] = int(read_counts.get(resolved, 0)) + 1
            state["fileReadCountsInEpoch"] = read_counts

    elif (tool_name in EDIT_TOOLS or tool_name in WRITE_TOOLS) and not error_text:
        reset_task_poll_tracker(state)
        target_path = extract_tool_path(args)
        if target_path:
            resolved = resolve_path(target_path, cwd)
            receipts[resolved] = {
                "provenance": "mutated",
                "epoch": current_epoch,
                "seq": seq,
                "mtimeNs": 0,
                "size": 0,
                "sha256": "",
            }
            state["readReceipts"] = bound_receipts(receipts)
            if is_code_or_config_workspace_file(target_path, payload, cwd):
                state["lastCodeEditSeq"] = seq
                state["lastVerifiedRevision"] = ""
                state["lastVerifiedRevisionComplete"] = False
                state["lastCodeVerifyKind"] = ""
            if is_test_file_path(resolved) and not is_validated_artifact_path(target_path, payload, cwd):
                repo_key = repo_state_key(cwd)
                mod_map = dict(state.get("modifiedExistingTestsByRepo") or {})
                cur_list = list(mod_map.get(repo_key) or [])
                base = os.path.basename(resolved)
                if base not in cur_list:
                    cur_list.append(base)
                mod_map[repo_key] = cur_list[-50:]
                state["modifiedExistingTestsByRepo"] = mod_map
            if has_strict_fidelity_lock(state) or state.get("abortedAuditsByRepo") or state.get("activeAuditSubagentsByRepo"):
                record_audit_report_inspection(resolved, state, seq, cwd, scoped)

    elif tool_name in SUBAGENT_INVOKE_TOOLS and not error_text:
        reset_task_poll_tracker(state)
        repo_key = repo_state_key(cwd)
        active_map = dict(state.get("activeAuditSubagentsByRepo") or {})
        active_list = list(active_map.get(repo_key) or [])
        for type_name, prompt_text, role in subagent_specs(args):
            if SUBAGENT_AUDIT_ROLE_PATTERN.search(role) or SUBAGENT_AUDIT_PROMPT_PATTERN.search(prompt_text):
                active_list.append({"role": role or type_name, "type": type_name, "seq": seq})
            if SUBAGENT_FIXER_ROLE_PATTERN.search(role):
                state["recentFixerSubagentCount"] = int(state.get("recentFixerSubagentCount", 0)) + 1
        if len(active_list) > 1:
            for entry in active_list:
                entry["scoped"] = True
        if active_list:
            active_map[repo_key] = active_list
            state["activeAuditSubagentsByRepo"] = active_map

    elif tool_name in SUBAGENT_MANAGE_TOOLS and not error_text:
        action = str(args.get("Action") or args.get("action") or "").strip().lower()
        if action in {"kill", "kill_all"}:
            reset_task_poll_tracker(state)
            repo_key = repo_state_key(cwd)
            active_map = dict(state.get("activeAuditSubagentsByRepo") or {})
            active_list = list(active_map.get(repo_key) or [])
            if active_list:
                aborted_map = dict(state.get("abortedAuditsByRepo") or {})
                aborted_list = list(aborted_map.get(repo_key) or [])
                # Launch order cannot identify the target of a partial kill. Reconcile
                # all possibly affected audits with individual reports, including live ones.
                aborted_list.extend(active_list)
                active_map.pop(repo_key, None)
                aborted_map[repo_key] = aborted_list
                state["abortedAuditsByRepo"] = aborted_map
                state["activeAuditSubagentsByRepo"] = active_map

    elif tool_name in TASK_MANAGE_TOOLS:
        action = str(args.get("Action") or args.get("action") or "").strip().lower()
        task_id = str(args.get("TaskId") or args.get("taskId") or "").strip()
        if action in {"status", "list"}:
            tracker = dict(state.get("taskPollTracker") or {})
            tracker["consecutivePolls"] = int(tracker.get("consecutivePolls", 0)) + 1
            tracker["lastTaskId"] = task_id
            tracker["lastAction"] = action
            tracker["lastPollSeq"] = seq
            state["taskPollTracker"] = tracker
        else:
            reset_task_poll_tracker(state)

    elif tool_name in COMMAND_TOOLS:
        reset_task_poll_tracker(state)
        cmd = extract_command_line(args)
        unquoted = strip_quoted_segments(cmd)

        # 1. Correlate shell pre/post content revision via toolCall.id.
        pending = dict(state.get("pendingShellPreRevisions") or {})
        pre_rec = pending.pop(tool_id, None) if tool_id else None
        state["pendingShellPreRevisions"] = pending
        post_digest, post_complete = compute_workspace_revision(cwd)
        pre_digest = pre_rec.get("digest", "") if isinstance(pre_rec, dict) else ""
        if pre_digest and post_digest and pre_digest != post_digest:
            state["lastCodeEditSeq"] = seq
            state["lastVerifiedRevision"] = ""
            state["lastVerifiedRevisionComplete"] = False
            state["lastCodeVerifyKind"] = ""
            if state.get("authMode") == "READ_ONLY":
                state["readOnlyViolation"] = f"Shell command mutated workspace content during READ_ONLY mode (seq={seq})."
        sync_subagent_workspace_mutation(cwd, state, seq)

        # Inspect candidate audit outputs before accounting for verification commands.
        if not error_text and (has_strict_fidelity_lock(state) or state.get("abortedAuditsByRepo") or state.get("activeAuditSubagentsByRepo")):
            for out_report in extract_command_output_report_paths(cmd, cwd):
                record_audit_report_inspection(out_report, state, seq, cwd, scoped)

        verify_kind = classify_verification_command(cmd)
        if verify_kind in {"test_suite", "build_only"}:
            evidence = list(state.get("verificationEvidence") or [])
            repo_key = repo_state_key(cwd)
            if error_text:
                state["lastCodeVerifyFailedSeq"] = seq
                if verify_kind == "test_suite":
                    state["failedTestsPending"] = True
                state["consecutiveFailedVerifies"] = int(state.get("consecutiveFailedVerifies", 0)) + 1
                evidence.append(
                    {
                        "seq": seq,
                        "kind": f"candidate_{verify_kind}",
                        "status": "FAIL",
                        "workspaceRevision": post_digest,
                        "revisionComplete": post_complete,
                        "error": error_text[:200],
                    }
                )
            elif verify_kind == "build_only" and (has_strict_fidelity_lock(state)
                                                 or state.get("failedTestsPending")):
                state["lastBuildOnlyVerifySeq"] = seq
                state["lastCodeVerifyKind"] = "build_only"
                evidence.append(
                    {
                        "seq": seq,
                        "kind": "candidate_build_only",
                        "status": "TOOL_SUCCESS_REPORTED",
                        "workspaceRevision": post_digest,
                        "revisionComplete": post_complete,
                    }
                )
            else:
                state["lastCodeVerifySeq"] = seq
                state["lastCodeVerifyFailedSeq"] = 0
                state["lastCodeVerifyKind"] = verify_kind
                state["lastVerifiedRevision"] = post_digest
                state["lastVerifiedRevisionComplete"] = post_complete
                state["consecutiveFailedVerifies"] = 0
                if verify_kind == "test_suite":
                    state["failedTestsPending"] = False
                    state["recentFixerSubagentCount"] = 0
                baselines = dict(state.get("writerSubagentBaselineByRepo") or {})
                baselines.pop(repo_key, None)
                state["writerSubagentBaselineByRepo"] = baselines
                evidence.append(
                    {
                        "seq": seq,
                        "kind": f"candidate_{verify_kind}",
                        "status": "TOOL_SUCCESS_REPORTED",
                        "workspaceRevision": post_digest,
                        "revisionComplete": post_complete,
                    }
                )
            state["verificationEvidence"] = evidence if state["evidenceScopes"] or scoped else evidence[-50:]

    fidelity_file(payload, state, conn)
    return {}


def handle_stop(payload: dict[str, Any], state: dict[str, Any], conn: sqlite3.Connection) -> dict[str, Any]:
    # Host-bounded recovery: Antigravity sets continuationActive=true after one Stop continuation.
    # Unresolved obligations remain persisted in SQLite and are resurfaced on the next turn.
    if payload.get("continuationActive"):
        return {"decision": "allow"}
    termination_reason = str(payload.get("terminationReason") or "NO_TOOL_CALL")
    if termination_reason != "NO_TOOL_CALL":
        return {"decision": "allow"}

    transcript_path = str(payload.get("transcriptPath") or "")
    assistant_text = get_latest_assistant_content(transcript_path)
    cwd = str(payload.get("cwd") or "")
    repo_key = repo_state_key(cwd)
    sync_subagent_workspace_mutation(cwd, state, int(state.get("seq", 0)))

    # 2. Read-only mutation detected via shell execution.
    if state.get("readOnlyViolation") and not BLOCKER_OR_FAIL_PATTERN.search(assistant_text):
        return {
            "decision": "continue",
            "reason": (
                f"READ-ONLY VIOLATION DETECTED: {state['readOnlyViolation']} "
                "Report the unauthorized workspace mutation honestly and revert/remediate as instructed."
            ),
        }

    # 2.5 Block completion claims while audit reports carry omitted/unverified body qualifiers.
    incomplete_audits = state.get("incompleteAuditReports") or {}
    if incomplete_audits and COMPLETION_CLAIM_PATTERN.search(assistant_text) and not BLOCKER_OR_FAIL_PATTERN.search(assistant_text):
        sample_entries = "; ".join(
            str(v.get("reason") or k) for k, v in list(incomplete_audits.items())[:3]
        )
        return {
            "decision": "continue",
            "reason": (
                f"INCOMPLETE-AUDIT STOP BLOCK: {len(incomplete_audits)} audit report(s) passed with omitted or "
                f"unverified implementation bodies ({sample_entries}). Split packets to include 100% of "
                "transitive bodies and re-audit cleanly (zero omitted bodies) before declaring completion."
            ),
        }

    # 2.6 Block completion claims while audit subagents for this repo were killed/aborted without a clean re-audit.
    aborted_audits = (state.get("abortedAuditsByRepo") or {}).get(repo_key) or []
    if aborted_audits and COMPLETION_CLAIM_PATTERN.search(assistant_text) and not BLOCKER_OR_FAIL_PATTERN.search(assistant_text):
        sample_roles = ", ".join(str(x.get("role") or x.get("type") or "audit") for x in aborted_audits[:3])
        return {
            "decision": "continue",
            "reason": (
                f"ABORTED-AUDIT STOP BLOCK: {len(aborted_audits)} audit subagent(s) for this repository were "
                f"aborted/killed before completing ({sample_roles}). Re-run the pending audit(s) cleanly or "
                "report partial/blocked status honestly."
            ),
        }

    active = state["activeAuditSubagentsByRepo"].get(repo_key, [])
    if active and COMPLETION_CLAIM_PATTERN.search(assistant_text) and not BLOCKER_OR_FAIL_PATTERN.search(assistant_text):
        return {
            "decision": "continue",
            "reason": (
                f"ACTIVE-AUDIT STOP BLOCK: {len(active)} audit(s) still outstanding. "
                "Reconcile each role separately or report findings and unresolved work."
            ),
        }

    last_code_edit = int(state.get("lastCodeEditSeq", 0))
    last_verify = int(state.get("lastCodeVerifySeq", 0))
    last_verify_failed = int(state.get("lastCodeVerifyFailedSeq", 0))
    last_build_only = int(state.get("lastBuildOnlyVerifySeq", 0))
    current_digest, current_complete = compute_workspace_revision(cwd)
    verified_rev = str(state.get("lastVerifiedRevision") or "")
    verified_complete = bool(state.get("lastVerifiedRevisionComplete", False))
    in_git_repo = bool(get_git_toplevel(cwd))
    # Inside a git repo after code edits, missing/incomplete verification-time revision OR digest mismatch is stale!
    rev_stale = bool(
        (verified_rev and (not current_digest or current_digest != verified_rev or not current_complete or not verified_complete))
        or (in_git_repo and last_code_edit > 0 and last_verify >= last_code_edit and not verified_rev)
    )

    # 3. Block completion claims after failed verification.
    if last_verify_failed > last_verify:
        if COMPLETION_CLAIM_PATTERN.search(assistant_text) and not BLOCKER_OR_FAIL_PATTERN.search(assistant_text):
            return {
                "decision": "continue",
                "reason": (
                    "FAILED-VERIFICATION STOP BLOCK: The most recent verification command failed. "
                    "Fix the root cause and re-verify, or explicitly report the exact failure."
                ),
            }

    # 4. Block concluding after unverified or stale-revision workspace edits (distinguishing build-only under strict lock).
    if last_code_edit > last_verify or (last_code_edit > 0 and rev_stale):
        asking_question = assistant_text.strip().endswith("?") and not COMPLETION_CLAIM_PATTERN.search(assistant_text)
        reporting_blocker = bool(BLOCKER_OR_FAIL_PATTERN.search(assistant_text))
        if not asking_question and not reporting_blocker:
            if has_strict_fidelity_lock(state) and last_build_only >= last_code_edit > last_verify:
                return {
                    "decision": "continue",
                    "reason": (
                        "BUILD-ONLY-VERIFICATION STOP BLOCK: Only a compile/lint/build-only command ran since "
                        "the last workspace edit while FIDELITY_LOCK/EXHAUSTIVE_SCOPE is active. Run real test "
                        "and Stage-2 verification (or report a concrete blocker) before declaring completion."
                    ),
                }
            return {
                "decision": "continue",
                "reason": (
                    "UNVERIFIED-EDIT STOP BLOCK: Workspace code/config content changed (or revision identity "
                    "could not be confirmed) since the last passing verification. Run applicable Stage 1 and "
                    "Stage 2 checks against the final state (or report a concrete blocker) before concluding."
                ),
            }

    ledger = fidelity_file(payload, state, conn)
    if ledger:
        # A missing transcript or an unfamiliar success phrase is not an exemption.
        claim = evidence_gate.CLAIM.search(assistant_text) or COMPLETION_CLAIM_PATTERN.search(assistant_text)
        partial = evidence_gate.BLOCKER.search(assistant_text) or assistant_text.strip().endswith("?")
        if claim or not partial:
            reasons = evidence_gate.check(conn, ledger)["reasons"]
            if last_code_edit > last_verify or (last_code_edit > 0 and rev_stale) or last_verify_failed > last_verify:
                reasons.append("STALE_OR_FAILED_VERIFICATION")
            if reasons:
                return {"decision": "continue", "reason": "FIDELITY EVIDENCE STOP BLOCK: "
                        + " | ".join(reasons[:5]) + ". Recheck evidence or report BLOCKED."}

    # 5. Block substantive proposals missing a preceding visible [자체 점검] / [Self-Audit].
    audit_ok, audit_reason = has_valid_preceding_self_audit(assistant_text)
    if not audit_ok:
        return {"decision": "continue", "reason": audit_reason}

    return {"decision": "allow"}


def dispatch(payload: dict[str, Any]) -> dict[str, Any]:
    event = str(payload.get("hookEventName") or "")
    conv_id = str(payload.get("conversationId") or "default")

    if event == "SessionStart":
        return run_transactional(conv_id, lambda s, conn: handle_session_start(payload, s))
    if event == "PreInvocation":
        return run_transactional(conv_id, lambda s, conn: handle_pre_invocation(payload, s, conn))
    if event == "PreToolUse":
        return run_transactional(conv_id, lambda s, conn: handle_pre_tool_use(payload, s, conn))
    if event == "PostToolUse":
        return run_transactional(conv_id, lambda s, conn: handle_post_tool_use(payload, s, conn))
    if event == "Stop":
        return run_transactional(conv_id, lambda s, conn: handle_stop(payload, s, conn))
    return {}


def fail_closed_response(
    event_hint: str,
    continuation_active: bool,
    termination_reason: str,
    err: Exception,
) -> dict[str, Any]:
    """Event-specific handler-level fail-closed responses preserving Stop termination-reason safety."""
    msg = f"[trustworthy-worker-enforcer] internal enforcement error: {err}"
    if event_hint == "PreToolUse":
        return {"decision": "deny", "reason": f"FAIL-CLOSED {msg}"}
    if event_hint == "Stop":
        if continuation_active or termination_reason != "NO_TOOL_CALL":
            return {"decision": "allow"}
        return {"decision": "continue", "reason": f"FAIL-CLOSED {msg}"}
    if event_hint in {"SessionStart", "PreInvocation"}:
        return {"injectSteps": [{"systemMessage": {"systemMessage": f"DEGRADED ENFORCEMENT: {msg}"}}]}
    return {}


def evidence_cli(args: list[str]) -> int:
    try:
        if len(args) > 1 or (args and (not args[0].strip() or args[0].startswith("-"))):
            raise ValueError("Usage: check-evidence [FILE_OR_DIRECTORY]")
        path = evidence_gate.location(os.getcwd(), args[0] if args else "")
        report = run_transactional(None, lambda conn: evidence_gate.check(conn, path))
    except Exception as exc:
        report = {"status": "BLOCKED", "reasons": [str(exc)]}
    print(json.dumps(report, ensure_ascii=True, allow_nan=False))
    return 0 if report["status"] == "PASS" else 1


def main() -> int:
    if sys.argv[1:]:
        if sys.argv[1] == "check-evidence":
            return evidence_cli(sys.argv[2:])
        print("Usage: check-evidence [FILE_OR_DIRECTORY]", file=sys.stderr)
        return 2
    raw_bytes = b""
    event_hint = ""
    continuation_active = False
    termination_reason = "NO_TOOL_CALL"
    try:
        raw_bytes = sys.stdin.buffer.read()
        raw_text = raw_bytes.decode("utf-8-sig", errors="strict")
        if not raw_text.strip():
            raise ValueError("Empty hook stdin payload")
        payload = json.loads(raw_text)
        if not isinstance(payload, dict):
            raise ValueError("Hook payload must be a JSON object")
        event_hint = str(payload.get("hookEventName") or "")
        continuation_active = bool(payload.get("continuationActive"))
        termination_reason = str(payload.get("terminationReason") or "NO_TOOL_CALL")
        result = dispatch(payload)
    except Exception as exc:
        sys.stderr.write(f"[trustworthy-worker-enforcer] error: {exc}\n")
        if not event_hint and raw_bytes:
            raw_preview = raw_bytes.decode("utf-8", errors="ignore")
            for ev in ("PreToolUse", "Stop", "PreInvocation", "SessionStart", "PostToolUse"):
                if ev in raw_preview:
                    event_hint = ev
                    break
            if not event_hint:
                event_hint = "PreToolUse"
        result = fail_closed_response(event_hint, continuation_active, termination_reason, exc)

    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
