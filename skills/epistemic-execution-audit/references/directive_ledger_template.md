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
