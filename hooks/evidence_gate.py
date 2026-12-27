"""Offline fidelity ledger. Call inside the enforcer's immediate SQLite transaction."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any


DEFAULT_FILE = "trustworthy-evidence.json"
# Only explicit fidelity mandates open a ledger. Coverage tags alone do not.
FIDELITY = re.compile(
    r"\b(?:exact|full|semantic|behavioral|functional|pixel[- ]perfect)\s+(?:parity|equivalence|fidelity)\b"
    r"|\bzero[- ]omissions?\b|\bexhaustive\s+(?:audit|verification|review|parity)\b"
    r"|전수\s*(?:검증|감사|조사|점검|비교|대조|검토)|의미론적\s*(?:1\s*:\s*1\s*)?동등"
    r"|(?:원본|원작|기준).{0,36}(?:동일하게|똑같이|동등성|완전\s*일치)"
    r"|(?<!\d)1\s*:\s*1(?!\d).{0,36}(?:parity|equivalen|fidelity|match|동등|복원|동일|대조|검증|이식|일치)",
    re.I,
)
RELEASE = re.compile(
    r"(?:^|[;&|\n])\s*(?:&\s*)?(?:"
    r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:publish|release|deploy|pack)"
    r"|(?:python3?|py)\s+(?:-\w+\s+)*-m\s+(?:build|twine\s+upload)"
    r"|(?:\.?[\\/])?(?:gradle[w]?|mvn[w]?)(?:\.bat)?\s+(?:\S+\s+)*(?:\S*:)?(?:publish\w*|deploy|release)"
    r"|compress-archive|publish-\w+|(?:\.?[\\/])?(?:publish|release|deploy)(?:\.\w+)?"
    r")(?:\s|$)", re.I,
)
CLAIM = re.compile(
    r"\b(?:done|ready|finished|completed|released|approved|verified|success|passed|all green)\b"
    r"|(?<!미)(?:완료|통과|달성|확보|해결|검증됨|배포\s*가능|일치합니다|동등합니다)", re.I,
)
BLOCKER = re.compile(r"\b(?:BLOCKED|INCOMPLETE|UNVERIFIED)\b|차단|미검증|미완료|보류|진행할 수 없", re.I)


def is_term_query(prompt: str) -> bool:
    """Exclude standalone requests about a quoted term, never mixed directives."""
    literal = r"""(?:"[^"\n]+"|'[^'\n]+'|`[^`\n]+`|“[^”\n]+”|‘[^’\n]+’)"""
    return bool(re.fullmatch(
        rf"(?:(?:please\s+)?(?:explain|define|translate|what\s+does)\s+{literal}(?:\s+mean)?"
        rf"|{literal}\s*(?:이|가|은|는|을|를)?\s*(?:무슨\s*뜻|설명|번역)(?:이야|인가요|해\s*줘|해\s*주세요)?)[.!? ]*",
        prompt.strip(), re.I,
    ))


def location(cwd: str, supplied: str = "") -> Path:
    raw = supplied or os.environ.get("TWA_EVIDENCE_FILE", "").strip() or DEFAULT_FILE
    path = Path(cwd) / raw
    if path.is_dir():
        path /= DEFAULT_FILE
    return Path(os.path.normcase(str(path.resolve())))


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def unique_object(pairs: list) -> dict:
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"DUPLICATE_KEY {key}")
        obj[key] = value
    return obj


def read_json(data: bytes) -> dict:
    obj = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object)
    require(isinstance(obj, dict), "INVALID_OBJECT")
    return obj


def fields(obj: Any, names: str, label: str) -> None:
    require(isinstance(obj, dict) and set(obj) == set(names.split()), f"INVALID_FIELDS {label}")


def artifact(root: Path, ref: Any, *, receipt: bool = False) -> dict | None:
    fields(ref, "path sha256", "artifact")
    name, expected = ref["path"], ref["sha256"]
    require(text(name) and not Path(name).anchor and ".." not in Path(name).parts, "INVALID_PATH")
    require(text(expected) and bool(re.fullmatch("[0-9a-f]{64}", expected)), "INVALID_SHA256")
    path = (root / name).resolve()
    require(path.is_relative_to(root) and path.is_file(), f"MISSING_OR_EXTERNAL_FILE {name}")
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        if receipt:
            data = stream.read()
            hasher.update(data)
        else:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(block)
        require(stream.tell() > 0 and hasher.hexdigest() == expected, f"STALE_OR_EMPTY_FILE {name}")
    return read_json(data) if receipt else None


def identity(name: Any) -> str:
    require(text(name), "MISSING_WORKER")
    return unicodedata.normalize("NFKC", name).strip().casefold()


def validate_case(root: Path, case: str, result: dict, number: int, revision: str,
                  scope_hash: str, workers: set[str]) -> None:
    require(result.get("status") == "VERIFIED_EQUIVALENT", f"UNRESOLVED {result.get('status')}")
    fields(result, "status worker evidence review", "result")
    identity(result["worker"])
    proof = artifact(root, result["evidence"], receipt=True)
    review = artifact(root, result["review"], receipt=True)
    common = "case round revisionSha256"
    fields(proof, common + " worker source target command exitCode entry injected forced steps", "evidence")
    fields(review, common + " reviewer scopeSha256 evidenceSha256 verdict findings basis", "review")
    for obj in (proof, review):
        require(obj["case"] == case and type(obj["round"]) is int and obj["round"] == number
                and obj["revisionSha256"] == revision, "STALE_OR_UNRELATED_RECEIPT")
    require(proof["worker"] == result["worker"], "WORKER_MISMATCH")
    require(all(text(proof[key]) for key in ("source", "target", "command")), "MISSING_REFERENCES")
    require(type(proof["exitCode"]) is int and proof["exitCode"] == 0, "FAILED_COMMAND")
    require(proof["entry"] == "PRODUCTION" and proof["injected"] is False and proof["forced"] is False,
            "NON_PRODUCTION_FLOW")
    steps = proof["steps"]
    require(isinstance(steps, list) and len(steps) >= 2, "MISSING_SEQUENCE")
    for index, step in enumerate(steps):
        fields(step, "input expected observed", "step")
        require(text(step["input"]) and isinstance(step["expected"], dict) and bool(step["expected"])
                and canonical(step["expected"]) == canonical(step["observed"]), f"MISMATCH_STEP {index}")
    require(identity(review["reviewer"]) not in workers, "REVIEWER_IS_WORKER")
    require(review["scopeSha256"] == scope_hash and review["evidenceSha256"] == result["evidence"]["sha256"],
            "STALE_REVIEW")
    require(review["verdict"] == "PASS" and review["findings"] == [] and text(review["basis"]),
            "REVIEW_UNRESOLVED")


def journal(conn: sqlite3.Connection, path: Path, prompt: str = "") -> None:
    """Only append. Keep the user's exact mandate and even unsuccessful submitted rounds."""
    conn.execute("""CREATE TABLE IF NOT EXISTS fidelity_journal (
        ledger TEXT NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL, content TEXT NOT NULL,
        PRIMARY KEY (ledger, kind, item))""")
    if prompt:
        conn.execute("INSERT OR IGNORE INTO fidelity_journal VALUES (?, 'prompt', ?, ?)",
                     (str(path), digest(prompt), prompt))


def track_host(conn: sqlite3.Connection, path: Path, conversation: str,
               reasons: list[str], invalidate: bool) -> None:
    """Mirror lifecycle blockers to standalone checks, without clearing other workers."""
    journal(conn, path)
    conn.execute("""CREATE TABLE IF NOT EXISTS fidelity_pending (
        ledger TEXT NOT NULL, conversation TEXT NOT NULL, problems TEXT NOT NULL,
        PRIMARY KEY (ledger, conversation))""")
    conn.execute("""INSERT INTO fidelity_pending VALUES (?, ?, ?)
                    ON CONFLICT (ledger, conversation) DO UPDATE SET problems=excluded.problems""",
                 (str(path), conversation, canonical(reasons)))
    if invalidate:
        conn.execute("""INSERT OR IGNORE INTO fidelity_journal
                        SELECT ledger, 'stale', item, 'new observation required' FROM fidelity_journal
                        WHERE ledger=? AND kind='round' ORDER BY CAST(item AS INTEGER) DESC LIMIT 1""",
                     (str(path),))


def pin(conn: sqlite3.Connection, path: Path, kind: str, items: dict) -> None:
    snapshots = {key: canonical(value) for key, value in items.items()}
    for key, content in conn.execute("SELECT item, content FROM fidelity_journal WHERE ledger=? AND kind=?",
                                     (str(path), kind)):
        require(snapshots.pop(key, None) == content, f"HISTORY_REMOVED_OR_CHANGED {kind} {key}")
    conn.executemany("INSERT INTO fidelity_journal VALUES (?, ?, ?, ?)",
                     ((str(path), kind, key, value) for key, value in snapshots.items()))


def inspect(conn: sqlite3.Connection, path: Path, report: dict) -> None:
    journal(conn, path)
    require(path.is_file(), f"MISSING_LEDGER {path}")
    doc = read_json(path.read_bytes())
    fields(doc, "version directives cases rounds", "ledger")
    require(type(doc["version"]) is int and doc["version"] == 1, "INVALID_VERSION")
    directives, cases, rounds = doc["directives"], doc["cases"], doc["rounds"]
    require(isinstance(directives, dict) and bool(directives)
            and all(text(key) and text(value) for key, value in directives.items()), "MISSING_DIRECTIVES")
    pin(conn, path, "directive", directives)
    require(isinstance(cases, dict) and bool(cases), "MISSING_CASES")
    covered = set()
    for case, ids in cases.items():
        require(text(case) and isinstance(ids, list) and bool(ids) and all(text(key) for key in ids)
                and len(ids) == len(set(ids)) and set(ids) <= directives.keys(), f"INVALID_MAPPING {case}")
        covered.update(ids)
    pin(conn, path, "case", cases)
    report["cases"] = len(cases)
    report["scopeSha256"] = digest({"directives": directives, "cases": cases})
    issues = report["reasons"]
    for key in sorted(directives.keys() - covered):
        issues.append(f"UNMAPPED_DIRECTIVE {key}")
    for key, prompt in conn.execute("SELECT item, content FROM fidelity_journal WHERE ledger=? AND kind='prompt'",
                                    (str(path),)):
        if prompt not in directives.values():
            issues.append(f"MISSING_USER_DIRECTIVE {key}")
    require(isinstance(rounds, list) and bool(rounds), "MISSING_ROUNDS")
    for number, entry in enumerate(rounds, 1):
        fields(entry, "number revision results", "round")
        require(type(entry["number"]) is int and entry["number"] == number, "ROUND_GAP")
        results = entry["results"]
        require(isinstance(results, dict) and results.keys() <= cases.keys(), f"UNKNOWN_CASE round {number}")
        require(all(isinstance(item, dict) and text(item.get("status")) for item in results.values()),
                f"INVALID_RESULT round {number}")
    pin(conn, path, "round", {str(r["number"]): r for r in rounds})
    latest = rounds[-1]
    report["round"] = latest["number"]
    if conn.execute("SELECT 1 FROM fidelity_journal WHERE ledger=? AND kind='stale' AND item=?",
                    (str(path), str(report["round"]))).fetchone():
        issues.append("STALE_ROUND_AFTER_EDIT")
    results = latest["results"]
    workers = {identity(item["worker"]) for item in results.values() if text(item.get("worker"))}
    revision = latest["revision"]
    try:
        artifact(path.parent, revision)
    except (ValueError, OSError, RuntimeError) as exc:
        issues.append(f"REVISION {exc}")
    for case in cases:
        if case not in results:
            issues.append(f"MISSING_CASE {case}")
            continue
        try:
            validate_case(path.parent, case, results[case], latest["number"],
                          revision.get("sha256") if isinstance(revision, dict) else None,
                          report["scopeSha256"], workers)
        except (ValueError, OSError, RuntimeError) as exc:
            issues.append(f"{case} {exc}")


def check(conn: sqlite3.Connection, path: Path) -> dict:
    report = {"status": "BLOCKED", "reasons": []}
    try:
        inspect(conn, path, report)
    except (ValueError, OSError, RuntimeError) as exc:
        report["reasons"].append(str(exc))
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fidelity_pending'").fetchone():
        for row in conn.execute("SELECT problems FROM fidelity_pending WHERE ledger=?", (str(path),)):
            problems = json.loads(row[0])
            require(isinstance(problems, list) and all(text(p) for p in problems), "INVALID_HOST_STATE")
            report["reasons"].extend(problems)
    if not report["reasons"]:
        report["status"] = "PASS"
    return report
