# Anti-Bypass & Self-Deception Rubric

Agents frequently fail not because they lack rules, but because they unconsciously rationalize rule violations. Use this rubric to detect and reject disguised shortcuts before acting or reporting completion.

## 1. Common Failure Patterns & Concrete Rejection Triggers

| Failure Pattern | How It Disguises Itself | Concrete Rejection Trigger |
| :--- | :--- | :--- |
| **Directive Downgrading (#0)** | "I implemented a streamlined/equivalent version for now" when the user demanded 1:1 fidelity or full parity. | Any unapproved simplification, omission, or deferral of an explicit user requirement. |
| **Presence-Equals-Correctness (#1)** | "All N handlers exist in the dispatcher" when a large fraction are no-op stubs or drop arguments. | Counting symbol/branch existence instead of inspecting runtime side effects and state mutations. |
| **Empty-Default Blind Spot (#1/#4)** | Interface provides empty `default` no-op methods and a reflection/dispatch audit reports 100% coverage because the class implements the interface. | Treating inherited empty/no-op methods as implemented behavior. |
| **Spec Guessing (#2)** | Inferring data encodings, field order, timing rules, or formulas from identifier names without reading the authoritative spec/source. | Writing behavioral logic without citing the directly verified source of truth. |
| **Compaction-Memory Editing (#2)** | Editing a file after context compaction based on a summary of what the file "probably" contains. | Calling edit/overwrite tools without first re-reading the live file from disk. |
| **Patch-Over-Broken-Model (#3)** | Adding ad-hoc timers, boolean flags, or one-off hooks to simulate stateful/event-driven behavior on top of a synchronous one-shot runner. | Three or more special-case patches compensating for a single underlying execution-model mismatch. |
| **Test-Cheat Verification (#4)** | Injecting internal state, bypassing authentic entry points, invoking internal handlers directly, mocking out the core pipeline, or checking one static snapshot and calling it E2E verification. | Any E2E verification claim whose test driver bypassed real user entry points or real input paths. |
| **Silent Scope Contraction (#5)** | User requests full-system audit/fix; agent writes a checklist covering only the one defect shown in the most recent report. | Target inventory lacks a complete enumeration of the full requested system/scope. |
| **Ceremonial Self-Audit (#6)** | Writing "Checked all 3 points, no issues found" or tacking an empty heading onto the end of a proposal without concrete critique. | Missing pre-proposal ordering or generic checklist recitation instead of concrete technical findings. |
| **Stale Verification (#7)** | Running tests, making a "tiny final tweak," and reporting the earlier test run as passing. | Any workspace modification occurring after the last verified passing test/audit execution for that revision. |
| **Threat-Model / Scope Inflation (#4/#5)** | Adversarial reviewer treats an internal trusted module as an untrusted hostile-plugin sandbox (forged `Throwable`/`Collection` overrides, stolen internal handles, unreachable synthetic reentrancy) to emit `HIGH` blockers indefinitely. | Any `HIGH`/`CRITICAL` blocker lacking a concrete reachable production call chain within the declared trust boundary; adjudicate via Conditional Meta-Auditor (`UPHELD_BLOCKER` vs. `DOWNGRADED_OUT_OF_SCOPE`). |

## 2. Hard Red-Flag Phrases (Stop and Re-Verify Immediately)

If you catch yourself drafting any of the following rationalizations, STOP and re-audit:
- *"This is already implemented in the existing codebase"* (without reading the exact lines right now)
- *"Simplified for now / close enough to the original"* (without explicit user approval)
- *"The audit script passed with 0 errors"* (without checking what the audit script actually inspects)
- *"Tested via direct helper invocation"* (presented as end-to-end user verification)
- *"Only a minor tweak after the last test run, so it should still pass"*
- *"Even though production callers never pass this, a hostile custom subclass could..."* (when adjudicating a `HIGH`/`CRITICAL` blocker on an internal trusted boundary)
