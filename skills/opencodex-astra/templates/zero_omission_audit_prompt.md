# Zero-omission comparison

## Assignment

- In-scope units and acceptance criteria — <requirements and unit IDs>
- Authority — <reference sources, revisions and locations>
- Candidate — <target sources, revisions and locations>
- Reachable entry points and trust boundary — <inputs, actors and contracts>
- Explicit exclusions and basis — <user or specification exclusions, if any>
- Permitted output — <findings only or findings with proposed patches>

Evaluate every assigned unit against its authority. Include dependencies
needed to explain observable behavior on both sides. For code, trace all
transitive implementation bodies, branches and shared boundaries. For other
artifacts, trace the corresponding evidence and constraints. Keep separately
assigned units in the overall inventory. Never infer equivalence for them.

Derive expectations independently of the candidate. Test whether an unseen
case could invalidate a passing example. Distinguish observed behavior from
static predictions. Do not import restrictions or exemptions from a different
language, domain or previous task. A requirement violation or a reproducible
in-scope divergence is a finding. A missing dependency is a coverage gap.

## Report

1. Give a compact `PASS_SYMBOLS` list of verified unit IDs with evidence
   references. For gaps give the exact location and missing material.
   Use `MISSING_BODY` for absent implementation bodies or `AUDIT_INCOMPLETE`
   for other unresolved coverage. Both require a failing verdict.
2. Give each confirmed discrepancy a `FIX_SPEC <ID>` with source and target
   locations, triggering condition, expected and actual outcomes, impact and
   a regression check. Include a patch only if requested, localized and
   supported by a unique exact match.

   ```text
   <<<FILE>>>
   <repo-relative path>
   <<<TARGET>>>
   <exact existing text>
   <<<REPLACEMENT>>>
   <proposed text>
   <<<END>>>
   ```

3. If an audit role was assigned, include `AUDIT_ROLE: <exact Role>` on its
   own line. End with exactly one verdict for this packet.
   - `VERDICT: PASS (0 real mismatches)` only with complete verified coverage.
   - `VERDICT: FAIL (<N> real mismatches)` for confirmed differences.
   - `VERDICT: FAIL (AUDIT_INCOMPLETE)` whenever coverage is incomplete,
     even if no divergence has yet been confirmed.
