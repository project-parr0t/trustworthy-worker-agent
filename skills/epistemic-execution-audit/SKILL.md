---
name: epistemic-execution-audit
description: Mandatory 7-step cognitive and execution integrity protocol for high-stakes tasks, fidelity/parity implementations, complex debugging, audits, and post-failure recovery. Prevents silent directive downgrading, unverified baselines, guesswork coding, band-aid patching, cheat-based testing, and blind-spot auditing.
---

# Epistemic Execution Audit Protocol

Use this skill whenever executing a complex, high-fidelity, multi-step, or audit-critical task—especially after detecting any gap between claimed status and real runtime behavior.

Read the supporting references before auditing or planning:
- [anti_bypass_rubric.md](references/anti_bypass_rubric.md) — Taxonomy of agent self-deception and verification cheats.
- [directive_ledger_template.md](references/directive_ledger_template.md) — Templates for Directive Lock, Source-to-Target Inventory, and Time-Series Verification.

---

## Step 1: Directive Lock (Principle #0)

1. Extract EVERY explicit requirement, fidelity standard, prohibition, ordering constraint, and scope boundary from the user's messages.
2. Record them verbatim in a **Directive Ledger** (see `references/directive_ledger_template.md`).
3. Mark each directive as `NON-NEGOTIABLE` unless the user explicitly says it is optional.
4. Check for conflicts or technical blockers *before* writing code. If any directive is genuinely impossible, STOP and report immediately—never silently substitute a weaker goal.

---

## Step 2: Baseline Doubt & Source-to-Target Inventory (Principles #1 & #5)

1. Treat all existing code, prior summaries, and "completed" checklists as **UNVERIFIED** until directly confirmed.
2. Enumerate the **complete target scope** (100% of modules, handlers, endpoints, UI views, state transitions, or requirements—never only the recently reported subset).
3. Classify every item strictly into one of four states:
   - `VERIFIED_EQUIVALENT`: Directly compared against authoritative source/spec AND observed working end-to-end.
   - `STUB_OR_PARTIAL`: Exists in code, compiles, or has a default/no-op implementation, but lacks full semantic behavior.
   - `MISMATCHED`: Implemented behavior diverges from authoritative source/spec.
   - `UNINSPECTED`: Not yet directly read and verified.
4. Forbid reporting any module as "complete" while any child item is `STUB_OR_PARTIAL`, `MISMATCHED`, or `UNINSPECTED`.

---

## Step 3: Verify-Before-Write Evidence Gate (Principle #2)

Before editing or writing any implementation file:
1. Directly read the target implementation file(s) in the current context epoch (re-read after any compaction checkpoint or external file change).
2. Directly inspect the authoritative specification, schema, source code, or reference behavior for every formula, state transition, order of execution, layout, or edge case involved.
3. Fill out the **Pre-Write Evidence Check**:
   - *Authoritative source checked*: exact file/line/doc/reference.
   - *Unknowns remaining*: list explicitly; resolve before coding (never invent defaults).

---

## Step 4: Architecture-Before-Patch Decision Gate (Principle #3)

Before implementing fixes, ask:
> *"Does the current runtime/execution model structurally match the authoritative specification, or am I about to layer point patches onto a mismatched model?"*

- If a structural mismatch exists (e.g., synchronous single-pass execution vs. stateful event-driven scheduling, wrong state ownership, hardcoded flow vs. data-driven engine), **diagnose and align the core model first** (requesting user authorization if structural remediation expands beyond the initially authorized scope).
- Reject workarounds that silence symptoms while leaving the broken underlying model intact.

---

## Step 5: Zero-Cheat End-to-End Verification Design (Principle #4)

Design verification from the **real user's perspective**:
1. Start from the authentic entry point (no skipped startup flows, no internal state injection, no direct private-method invocations pretending to be user actions).
2. Exercise real inputs (UI, CLI, API, or event streams) across continuous multi-step flows and capture sequential state transitions or outputs—never rely on one static snapshot.
3. Include representative, boundary, adversarial, and previously failing cases.
4. Explicitly separate isolated unit tests from end-to-end verification in reports. Where runtime E2E does not apply (e.g., documentation-only edits), mark it `NOT_APPLICABLE` with justification.
5. **Production-Path Test Parity (Anti-Test-Detour)**: NEVER add test-only compatibility/bypass switches, unconditionally skip/disable failing tests, or redirect existing regression tests off the live production path when a refactor breaks them. Verify newly wired engines, runtimes, and adapters through authentic non-mocked production wiring.
6. **Target-Environment & Persisted-State Parity**: When producing distributable packages/binaries or changing persisted schemas/caches, verify under the target runtime's default and upgraded user-state paths (including stale previous-version state compatibility or fail-fast schema validation)—never solely with clean dev-fixture overrides.

---

## Step 6: Audit-the-Auditor — Blind-Spot & Scope-Inflation Control (Principles #4 & #5)

Auditors fail in **two opposite directions**: silent-pass blind spots (missing real defects) and threat-model inflation (blocking completion on unreachable synthetic attacks). Guard against both:

### 6A. Silent-Pass Blind-Spot & Transitive-Completeness Check (Automated Verifiers & Audit Packets)
Before trusting ANY automated verifier, parity checker, audit packet builder, or test suite:
1. Inspect the verifier's own logic for silent pass conditions:
   - Does it count empty/default/no-op methods as "implemented"?
   - Does it check symbol/key counts instead of semantic behavior?
   - Does it catch and swallow exceptions, or exit `0` when a sub-check is skipped or missing?
   - Does it mutate state via test-only cheats instead of real flows?
2. **Transitive Body Completeness (No Signature-Only Audits)**:
   - Under fidelity or exhaustive mandates, verify that every audit packet includes **100% of transitive implementation bodies** on BOTH the authoritative reference side and the target implementation side (including internal helpers, callee chains, and surrounding runtime/scheduler layers).
   - If a packet exceeds token/size budgets, **split it into smaller complete packets**—NEVER omit callee bodies or instruct an auditor to ignore/pass missing bodies (`Evidence limitations` / `body absent from packet`).
   - Require every audit packet builder and reviewer to fail (`MISSING_BODY` / `AUDIT_INCOMPLETE`) whenever any required implementation body is absent.
3. Demonstrate (when feasible) that the verifier **fails** on a known broken/stubbed/omitted case and **passes** only on genuinely fixed behavior.
4. **Cross-Boundary Producer↔Consumer Integration Gate**: Whenever an edit touches a shared boundary (coordinate signs, origins, units, state ownership, lifecycle ordering, adapter side effects, return semantics) or splits work across parallel workers, pin the contract upfront and audit **both sides** of every boundary together. Isolated per-file `PASS` verdicts never certify integration parity.

### 6B. Threat-Model Reachability & Conditional Meta-Auditor (Adversarial Reviewers)
For a designated external swarm reviewer use the **swarm-proxy** skill. The coordinator prepares the evidence and checks the response. A transport receipt never closes an audit by itself.
When delegating Stage-2 review to an independent adversarial reviewer (human or LLM):
1. **Declare the Trust Boundary Upfront**: Explicitly specify whether the target component is a **trusted internal single-process module** or an **untrusted external/network/plugin boundary**.
2. **Mandatory Reachability Contract for Blockers**: Every `HIGH` or `CRITICAL` finding MUST cite a concrete, reachable production call chain, user input flow, or authoritative specification divergence within the declared trust boundary. Findings relying solely on hostile internal-object forgery outside that boundary (e.g., adversarial `Throwable`/`Collection` subclass overrides, stolen internal handles, or unreachable synthetic multi-layer reentrancy) MUST be classified as non-blocking `LOW` / `ADVISORY` rather than release blockers.
3. **No Artificial Round Cap — Use Conditional Meta-Auditor Adjudication**:
   - NEVER impose an arbitrary numeric review-round limit that could let genuine late-discovered crashes, data corruption, or specification violations slip through.
   - Instead, whenever an adversarial review returns `VERDICT: FAIL` at **Round >= 2** OR raises disputed/non-production-reachable `HIGH`/`CRITICAL` blockers, invoke an independent **Meta-Auditor (Auditor-of-the-Auditor)** pass in an explicit **Skeptical Scope & Reachability Adjudicator** role.
   - For each alleged `HIGH`/`CRITICAL` blocker, the Meta-Auditor must independently rule:
     - `UPHELD_BLOCKER`: Concrete production reachability within the declared trust boundary AND genuine spec/behavioral/runtime/security impact -> MUST fix.
     - `DOWNGRADED_OUT_OF_SCOPE`: Relies on synthetic threat-model inflation or non-reachable forgery outside the declared trust boundary -> downgrade to non-blocking `LOW`/`ADVISORY` (cannot block acceptance).
   - Running the Meta-Auditor **conditionally** (only on `FAIL` at Round >= 2 or disputed blockers) avoids redundant token cost on clean Round 1 passes while preventing infinite synthetic-fuzzing loops.

### 6C. Zero-Omission Audit Efficiency Hygiene (Preserve 100% Rigor Without Token Waste)
Zero-omission completeness governs **what is inspected**, not verbose prose repetition. Keep 100% of transitive implementation bodies intact while eliminating structural waste across multi-round audit/fix loops:
1. **Exception-First Audit Output**: Require reviewers to inspect 100% of in-scope symbols and branches, but emit a **compact PASS ledger** (e.g., comma-separated `PASS_SYMBOLS`) rather than repeating multi-page PASS tables/code essays on every round. Reserve detailed `FIX_SPEC` diagnostics strictly for confirmed FAIL items.
2. **Inline Surgical Patches for Localized Failures (`1–3` Items)**: When an audit identifies `1–3` localized real mismatches in the attached files, instruct the reviewer to include ready-to-apply search-and-replace blocks directly inside each `FIX_SPEC`, eliminating redundant follow-up patch round-trips. Use dedicated patch calls only for `>= 4` complex or cross-file defects.
3. **Explicit Non-Blocker Trust-Boundary Exclusions**: Declare upfront that undefined-behavior / out-of-bounds memory-corruption replication, invocation-count differences on side-effect-free pure getters, and unreachable synthetic host/mock scenarios are out of scope unless a reachable production call chain is demonstrated. When Round >= 3 still produces `<= 3` disputed or newly introduced blockers, invoke the Meta-Auditor immediately rather than oscillating through additional full rounds.
4. **Prefix-Cache Stability & Effort Tiering**: Place immutable reference specifications/ground truth at the very front of the prompt with a stable prefix-derived cache key (never randomized timestamps or output paths), run consecutive rounds of the same packet back-to-back within cache TTL, avoid per-line numbering prefixes on large mutable files (which shift every line after edits), and tier reasoning effort to task complexity (full depth on Round 1 zero-omission audits and complex fixes; moderate effort on narrow re-checks and Meta-Auditor passes).
5. **Pre-Sliced Complete Context Packets for Search-Limited Auditors**: Never dispatch a read-only auditor that lacks shell/search tools to blindly paginate through large source or data files with chunked file reads. Instead, have the coordinator run read-only extraction once to assemble a compact packet containing **100% of required transitive implementation bodies** plus exact file/line maps, preserving zero-omission completeness while eliminating hundreds of exploratory read turns.
6. **Right-Sized Worker Scope & Shared-Contract Reuse**: Avoid bundling many unrelated files or large defect backlogs into a single long-running worker where context saturation compounds every turn (`max-context × turns`) and magnifies interruption/restart loss. Partition work into cohesive, independently completable units, and extract shared interfaces/contracts from monolithic files once in the coordinator brief rather than letting parallel workers redundantly scan the same huge file.
7. **Delegation Phase Tiering**: Assign high reasoning effort to architecture design, Round 1 zero-omission baseline audits, and complex new implementations; assign moderate/standard effort when applying already-specified `FIX_SPEC` patches (exact file, line, and authoritative basis known), localized `1–3`-item fixes, Round 2+ re-audits, and conditional Meta-Auditor adjudication.
8. **Unified Post-Batch Verification (No Concurrent Build/Test Contention)**: When running parallel write subagents over strictly disjoint files, forbid individual workers from concurrently invoking shared workspace build or test runners (which cause lock contention and cross-module failure noise). Run one unified coordinator-level build/test pass after the parallel edit batch completes.
9. **Zero Polling Loops & Single-Pass Batching**: Never poll background tasks repeatedly with `manage_task("status"/"list")`; end the turn to wait for reactive wakeup (or set `NotificationTimeoutSeconds` on `run_command`). Batch independent reads and multi-region edits (`Edits=[...]`) instead of issuing solo turn-by-turn fragments over monolithic files.
10. **Contract-First Checkpoints & Subagent Accountability**: Do not stack multiple unverified refactor waves or spawn cascading fixer subagents when integration breaks; pause, diagnose the broken shared contract, and verify behavioral integration after each cohesive milestone. Treat any killed/aborted audit subagent as an unresolved blocker—never package or claim completion until re-audited cleanly.

---

## Step 7: Visible Pre-Proposal Self-Audit & Evidence-Based Verdict (Principles #6 & #7)

1. Place a concrete visible `[자체 점검]` / `[Self-Audit]` **BEFORE** presenting any plan, checklist, or architecture proposal, and fix uncovered flaws prior to presentation.
2. After all edits are complete, re-run applicable Stage 1 and Stage 2 verification on the final workspace revision.
3. Produce a **Stage 3 Evidence-Based Report**:
   - Map every item in the Directive Ledger to directly observed verification evidence.
   - Report exact commands run, exit codes, observed outputs, coverage scope, and any remaining risks or unverified boundaries.
   - Never declare completion if any directive remains unverified or partially satisfied.


## Exhaustive and fidelity tasks

Keep every user directive verbatim, including follow-ups. Map each to concrete cases before work. Reconcile the inventory against an independent enumeration and account for nested objects, inaccessible paths and shared consumers. Carry interrupted workers, discrepancies and earlier cases forward. Give each worker the full protocol and a disjoint write scope. An interrupted reviewer remains outstanding until the work is inspected and independently repeated.

Record expected and observed transitions over production input, intermediate states, user-visible output, failure paths, timing, restart and persistence as applicable. Include hit regions and clipping, visual composition, identity, orientation, interaction priority and sound routing when relevant. Preserve the baseline, reproduce, repair the shared cause and repeat the full matrix on the same candidate. Repeated identical failures require a change in method or an independent recheck.

Use the persistent trustworthy-evidence.json ledger and the check-evidence command for strict work. Every required case needs a current, distinct review. Treat missing evidence, unverifiable coverage, aborted jobs, injected states, suppressed failures and failed tests as BLOCKED. An inventory, a screenshot, a passing isolated test or an aggregate score cannot discharge a production case. Report remaining blockers accurately even when the host ends continuation. Require the domain verifier's own approval before publishing.
