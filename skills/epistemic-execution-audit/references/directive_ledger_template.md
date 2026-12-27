# Reusable Audit & Verification Templates

Use this protocol for an explicit exhaustive or fidelity mandate or an
active evidence gate, regardless of mode. Keep the exact user messages,
including additions. Reconcile the scope with an independent enumeration.
Track nested items, shared consumers, inaccessible paths and interrupted
reviews. Use the tables as working aids. The mechanical ledger is separate.

For implementation parity inspect all transitive bodies on both sides,
including helpers and the surrounding runtime. Split oversized packets into
complete units. Missing bodies mean MISSING_BODY or AUDIT_INCOMPLETE.
Preserve the baseline, reproduce failures through authentic inputs and
recheck the full case set on the final candidate. Cover transitions, failures,
restart, timing and persistence where applicable. Keep review findings
exception-first and require the domain verifier's approval before release.

## 1. Directive Ledger

| ID | Verbatim User Directive | Type (`Mandate` / `Prohibition` / `Scope`) | Enforcement / Acceptance Criterion | Status (`LOCKED` / `VERIFIED` / `BLOCKED`) | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| D-1 | `<exact user instruction>` | `Mandate` | `<objective pass condition>` | `LOCKED` | `<command / observation>` |
| D-2 | `<exact user prohibition>` | `Prohibition` | `<zero-violation check>` | `LOCKED` | `<command / observation>` |

---

## 2. Complete Source-to-Target Equivalence Inventory

| Domain / Subsystem | Authoritative Source Ref | Target Implementation Ref | Classification (`VERIFIED_EQUIVALENT` / `STUB_OR_PARTIAL` / `MISMATCHED` / `UNINSPECTED`) | Structural Model Match? (`Yes` / `No`) | Notes / Root Cause |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `<subsystem>` | `<spec / ref path:line>` | `<code path:line>` | `UNINSPECTED` | `TBD` | `<concrete gap>` |

---

## 3. Time-Series User-Flow Verification Matrix

| Flow ID | Authentic Entry Point | Real User Input Sequence | Expected Continuous State Transitions | Observed Evidence (Logs / Frames / Outputs) | Cheat-Free? (`Yes` / `No`) | Verdict (`PASS` / `FAIL`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| F-1 | `<real launch/entry>` | `<real inputs>` | `<t0 -> t1 -> t2 state progression>` | `<artifact / log / output>` | `Yes` | `PENDING` |

---

## 4. Audit-the-Auditor Verification Record

| Auditor / Check Script | Invariant Claimed | Potential Blind Spots Inspected | Negative Proof (Fails on Known Defect?) | Final Trust Verdict |
| :--- | :--- | :--- | :--- | :--- |
| `<script / test>` | `<what it checks>` | `<empty stubs? skipped steps? silent exit 0?>` | `<observed failure on broken case>` | `TRUSTED` / `NEEDS_FIX` |

---

## 5. Cross-Boundary Contract & Production-Path Verification Matrix

| Boundary / Interface | Producer (`file:line`) | Consumer (`file:line`) | Pinned Shared Contract (Units / Sign / Ownership / Order) | Live Non-Mocked Production Test | Default/Upgraded State Tested? | Verdict (`PASS` / `FAIL`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `<boundary name>` | `<producer>` | `<consumer>` | `<exact contract invariant>` | `<test invoking real production wiring>` | `Yes` / `No` / `N/A` | `PENDING` |


### Mechanical ledger for exhaustive work

Use the path pinned by the host (default `trustworthy-evidence.json` in the
workspace). Configure `TWA_EVIDENCE_FILE` before starting if needed. Keep the
same state database for hooks and the CLI. Respect read-only boundaries.
If a required artifact cannot be written or independently reviewed, report
BLOCKED and the missing evidence. Do not impersonate a reviewer.

Store UTF-8 JSON. Use relative paths below its parent. Preserve directive and case IDs. Add a new case when scope grows. Append numbered rounds and keep immutable artifacts in separate folders. Initial blocked example follows.

    {"version":1,"directives":{"D1":"Perform an exhaustive audit."},"cases":{"C1":["D1"]},"rounds":[{"number":1,"revision":{"path":"R1/build","sha256":"replace-with-file-digest"},"results":{"C1":{"status":"UNINSPECTED"}}}]}

Run python -B hooks/enforce_trustworthy_worker.py check-evidence PATH after each change. Read scopeSha256 from the result. File references have exactly path and sha256. A reviewed result has status VERIFIED_EQUIVALENT, worker, evidence and review. The last two are file references to JSON objects.

- Both objects contain case, round and revisionSha256.
- Evidence also contains worker, source, target, command, exitCode (0), entry (PRODUCTION), injected (false), forced (false) and steps. Include at least two ordered steps with input, expected and observed. Each state is a nonempty object. Preserve the independent observations separately.
- Review also contains reviewer, scopeSha256, evidenceSha256, verdict (PASS), findings (empty list) and basis. A reviewer must be independent of every worker on that round.
- Run the domain validator and check the evidence after the final edit and before release. Require PASS and exit code 0. CLI validation covers submitted records only. Never infer results for unobserved cases.
