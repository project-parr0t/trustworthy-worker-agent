# Zero-Omission Native Parity Audit (Exception-First & Inline-Patch Protocol)

You are performing a strict, adversarial, **zero-omission** 1:1 native parity audit comparing the attached authoritative native ground truth (Ghidra C++ decompilations / ELF constants & jump tables) against the attached Java implementation file(s) ONLY.

> **Split-Packet Scope Note**: Large subsystems are intentionally split into complete per-component packets. Certify ONLY the attached Java file(s) against their corresponding native counterparts in the attached ground truth. Do NOT flag unrelated native functions whose Java implementations belong to sibling packets as missing.

## Trust Boundary (Normal Defined-Behavior Parity Only)
- **IN SCOPE (MUST REPORT AS FAIL)**: Every real behavioral divergence, wrong constant/offset/bitmask/signedness, missing normal-gameplay branch, wrong timing/state transition, broken runtime/bridge routing, dropped gameplay callback, reflection (`java.lang.reflect.*`), or fabricated fallback reachable during normal gameplay (excluding IAP, DRM, ads, and cheat paths).
- **OUT OF SCOPE (DO NOT COUNT AS MISMATCH)**:
  1. C++ undefined behavior / out-of-bounds stack or heap overreads / negative-index `memset` memory corruption.
  2. Invocation-count differences on side-effect-free pure getters (e.g., caching a pure sprite/field getter locally when no intervening mutation can change its return value).
  3. Unreachable synthetic test/host scenarios with no reachable production gameplay call chain.
  4. Legitimate typed host/service interfaces representing external boundaries (unless local logic diverges).

## Output Format (Token-Efficient Exception-First Schema — Zero Omission Preserved)
Inspect **100% of every in-scope native symbol, jump-table slot, constant, and Java branch**, then emit ONLY these concise sections (do NOT write multi-page prose or repeat code blocks for passing methods):

1. **Coverage Ledger (Compact)**:
   - `PASS_SYMBOLS`: Comma-separated list of all verified-equivalent native symbols / Java components (1 compact block, no multi-column prose tables for PASS items).
   - `REFLECTION_CHECK`: `NONE` or exact offending lines.
2. **Confirmed Real Mismatches (Detailed ONLY for FAIL items)**:
   - For each confirmed real mismatch, emit:
     - `FIX_SPEC <ID>` (Severity, Native symbol & address, Java file/method/lines, concrete normal-gameplay divergence).
   - **Inline Patch Rule**: If total confirmed real mismatches is **1 to 3** and localized to the attached Java file(s), append ready-to-apply verbatim search-and-replace blocks directly under each `FIX_SPEC` using EXACTLY:
     ```text
     <<<FILE>>>
     <repo-relative path>
     <<<TARGET>>>
     ...exact verbatim existing lines (unique match, NO line-number prefixes)...
     <<<REPLACEMENT>>>
     ...exact replacement lines...
     <<<END>>>
     ```
     (If `>= 4` complex/cross-file mismatches exist, omit inline blocks and keep concise `FIX_SPEC` descriptions.)
3. **Non-Blocker Notes (Optional, max 5 bullet lines)**: Only if a borderline item was evaluated and excluded under the Trust Boundary.
4. **Final Verdict Line (Exact Format)**:
   `VERDICT: PASS (0 real mismatches)`
   or
   `VERDICT: FAIL (<N> real mismatches)`
