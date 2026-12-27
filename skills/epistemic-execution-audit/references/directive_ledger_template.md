# Reusable Audit & Verification Templates

## 1. Directive Ledger (Principle #0 & #5)

| ID | Verbatim User Directive | Type (`Mandate` / `Prohibition` / `Scope`) | Enforcement / Acceptance Criterion | Status (`LOCKED` / `VERIFIED` / `BLOCKED`) | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| D-1 | `<exact user instruction>` | `Mandate` | `<objective pass condition>` | `LOCKED` | `<command / observation>` |
| D-2 | `<exact user prohibition>` | `Prohibition` | `<zero-violation check>` | `LOCKED` | `<command / observation>` |

---

## 2. Complete Source-to-Target Equivalence Inventory (Principle #1 & #2)

| Domain / Subsystem | Authoritative Source Ref | Target Implementation Ref | Classification (`VERIFIED_EQUIVALENT` / `STUB_OR_PARTIAL` / `MISMATCHED` / `UNINSPECTED`) | Structural Model Match? (`Yes` / `No`) | Notes / Root Cause |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `<subsystem>` | `<spec / ref path:line>` | `<code path:line>` | `UNINSPECTED` | `TBD` | `<concrete gap>` |

---

## 3. Time-Series User-Flow Verification Matrix (Principle #4)

| Flow ID | Authentic Entry Point | Real User Input Sequence | Expected Continuous State Transitions | Observed Evidence (Logs / Frames / Outputs) | Cheat-Free? (`Yes` / `No`) | Verdict (`PASS` / `FAIL`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| F-1 | `<real launch/entry>` | `<real inputs>` | `<t0 -> t1 -> t2 state progression>` | `<artifact / log / output>` | `Yes` | `PENDING` |

---

## 4. Audit-the-Auditor Verification Record (Principle #4)

| Auditor / Check Script | Invariant Claimed | Potential Blind Spots Inspected | Negative Proof (Fails on Known Defect?) | Final Trust Verdict |
| :--- | :--- | :--- | :--- | :--- |
| `<script / test>` | `<what it checks>` | `<empty stubs? skipped steps? silent exit 0?>` | `<observed failure on broken case>` | `TRUSTED` / `NEEDS_FIX` |

---

## 5. Cross-Boundary Contract & Production-Path Verification Matrix (Principle #3 & #4)

| Boundary / Interface | Producer (`file:line`) | Consumer (`file:line`) | Pinned Shared Contract (Units / Sign / Ownership / Order) | Live Non-Mocked Production Test | Default/Upgraded State Tested? | Verdict (`PASS` / `FAIL`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `<boundary name>` | `<producer>` | `<consumer>` | `<exact contract invariant>` | `<test invoking real production wiring>` | `Yes` / `No` / `N/A` | `PENDING` |


### Mechanical ledger for exhaustive work

Store UTF-8 JSON in trustworthy-evidence.json. Use relative paths below its parent. Preserve directive and case IDs. Add a new case when scope grows. Append numbered rounds and keep immutable artifacts in separate folders. Initial blocked example follows.

    {"version":1,"directives":{"D1":"Perform an exhaustive audit."},"cases":{"C1":["D1"]},"rounds":[{"number":1,"revision":{"path":"R1/build","sha256":"replace-with-file-digest"},"results":{"C1":{"status":"UNINSPECTED"}}}]}

Run python -B hooks/enforce_trustworthy_worker.py check-evidence PATH after each change. Read scopeSha256 from the result. File references have exactly path and sha256. A reviewed result has status VERIFIED_EQUIVALENT, worker, evidence and review. The last two are file references to JSON objects.

- Both objects contain case, round and revisionSha256.
- Evidence also contains worker, source, target, command, exitCode (0), entry (PRODUCTION), injected (false), forced (false) and steps. Include at least two ordered steps with input, expected and observed. Each state is a nonempty object. Preserve the independent observations separately.
- Review also contains reviewer, scopeSha256, evidenceSha256, verdict (PASS), findings (empty list) and basis. A reviewer must be independent of every worker on that round.
- Run the domain validator and check the evidence after the final edit and before release. CLI validation covers submitted records only. Never infer results for unobserved cases.
