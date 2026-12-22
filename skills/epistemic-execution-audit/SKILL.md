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

---

## Step 6: Audit-the-Auditor Blind-Spot Check (Principle #4)

Before trusting ANY automated verifier, parity checker, or test suite:
1. Inspect the verifier's own logic for silent pass conditions:
   - Does it count empty/default/no-op methods as "implemented"?
   - Does it check symbol/key counts instead of semantic behavior?
   - Does it catch and swallow exceptions, or exit `0` when a sub-check is skipped or missing?
   - Does it mutate state via test-only cheats instead of real flows?
2. Demonstrate (when feasible) that the verifier **fails** on a known broken/stubbed case and **passes** only on genuinely fixed behavior.

---

## Step 7: Visible Pre-Proposal Self-Audit & Evidence-Based Verdict (Principles #6 & #7)

1. Place a concrete visible `[자체 점검]` / `[Self-Audit]` **BEFORE** presenting any plan, checklist, or architecture proposal, and fix uncovered flaws prior to presentation.
2. After all edits are complete, re-run applicable Stage 1 and Stage 2 verification on the final workspace revision.
3. Produce a **Stage 3 Evidence-Based Report**:
   - Map every item in the Directive Ledger to directly observed verification evidence.
   - Report exact commands run, exit codes, observed outputs, coverage scope, and any remaining risks or unverified boundaries.
   - Never declare completion if any directive remains unverified or partially satisfied.
