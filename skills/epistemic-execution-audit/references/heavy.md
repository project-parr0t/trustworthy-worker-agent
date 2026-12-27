# Heavy — seven mandatory steps in one session

Use one agent in the current session. Never spawn subagents, consult another
model, invoke a proxy or start team preparation. Perform the challenge pass
yourself. It cannot satisfy a requirement for independent approval. If such
approval is required, use valid existing evidence or leave that gate blocked.

Complete all seven steps in order. On failure return to the earliest affected
step and repeat downstream checks. Keep one compact record of requirements,
coverage, evidence and open issues. Reconcile it with live inputs on resume.
Record why a particular check does not apply. Never count it as a pass.

## 1. Lock the directives

Capture the user's requirements, prohibitions, order and scope verbatim,
including follow-ups. Map each to observable acceptance criteria. Establish
the authoritative sources, constraints, permitted actions and trust boundary.
Resolve contradictions before dependent work. Continue independent work.

## 2. Establish the baseline and inventory

Enumerate the entire requested scope from the source. Reconcile it against
a second enumeration from the target, consumers or expected deliverables.
For a recommendation, enumerate alternatives, affected parties and competing
criteria. For a draft, cover each factual claim and audience requirement.
For an implementation, trace actual behavior. Treat prior reports, counts and
signatures as leads. For equivalence work distinguish VERIFIED_EQUIVALENT, STUB_OR_PARTIAL,
MISMATCHED and UNINSPECTED. Keep missing or inaccessible items visible.

## 3. Verify the evidence before acting

Read current targets and relevant source material directly. Trace each
consequential value, constraint and behavior to a source or observation.
Record necessary unknowns and resolve them before relying on them. Refresh
reads after any change or context reset. For read-only work preserve the
originals throughout.

## 4. Challenge the approach and execute

Separate the invariant from properties unique to the example. Predict a case
where the proposed solution would fail. Trace recurring defects to the common
decision, data flow or interface. Pin each affected contract and its consumers.
Choose a solution that fits the authorized scope, define checks before changing
anything and carry out the requested work. For an audit, produce findings only
unless remediation was requested.

## 5. Verify real outcomes

For executable work, run technical checks, exercise authentic inputs and inspect
actual outputs on the candidate. Include ordinary, boundary, previously failing
and independently chosen cases. Check transitions across steps for stateful
flows, both sides of shared contracts, and fresh and upgraded state when
persistence matters. For non-runtime work compare the deliverable directly
against source facts, requested form and intended use. Challenge a recommendation
by varying a consequential assumption. Check calculations with an independent
method. For subjective criteria, identify the trade-off and evidence behind
the judgment. Label isolated tests accurately. Never weaken a failing check
to manufacture success.

## 6. Audit the verification

Use the [review rubric](anti_bypass_rubric.md). Reconstruct the expected
result separately from the implementation. Challenge the strongest success
claim with a negative control or counterexample. Check for skipped cases,
empty defaults, stale inputs, swallowed errors and tests that merely repeat
the candidate's logic. Confirm material findings against reachable behavior
or explicit requirements. Keep unresolved uncertainty visible. Perform this
review locally even after repeated failures.

## 7. Revalidate and give a verdict

Recheck the final revision and map each directive to observed results.
Preserve failed attempts, commands, exit codes where available and the
coverage boundary. Report exceptions first, summarize supported successes
and name remaining gaps. Before a substantive proposal include a concrete
[Self-Audit] or [자체 점검]. Never certify partial scope or describe a
self-check as independent review.
