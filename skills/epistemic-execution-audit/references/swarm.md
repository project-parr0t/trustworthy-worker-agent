# Swarm — expert cross-audit

Use [panel procedures](panel.md). Use the shared board for coordination
and mutual verification. When unavailable, exchange agent messages directly
or via the coordinator. Never authorize an external provider implicitly.

1. **Assign at least two independent auditors.** Give them different
   professional perspectives appropriate to the subject and the user's
   risks. Define what each can independently verify and where their
   responsibilities intersect. Keep reviewers separate from the authors.
2. **Collect independent assessments.** Each reviews the same revision
   without seeing peer conclusions. Require a finding or explicit assessment,
   supporting evidence, uncertainty and what could falsify the conclusion.
3. **Cross-check.** Exchange assessments. Each auditor tests a peer's strongest
   material claim against the underlying sources or a contrasting case.
   Challenge clean assessments too. Ask the original author to answer the
   challenge, revise or defend the finding, and give a final position.
4. **Reconcile.** Reproduce contested facts when possible. Separate confirmed
   issues, refuted objections and unresolved disagreements. Show the strongest
   evidence for each material conclusion. If the candidate changes, renew
   affected checks and obtain fresh positions on the same revision.
5. **Report.** Use `clear`, `finding` or `uncertain` for each decision.
   `COMPLETE` means the cross-review happened. It permits disagreement and
   does not certify the subject. Report the lenses, significant corrections,
   residual uncertainty and any blockers. Never force unanimity or switch
   to debate without user direction.

## Tracked audits

On hosts with audit hooks, give each invocation a unique Role containing
the separate word `Auditor`. Keep the exact label per session. For an
independently verified clean audit, submit a separate tracked report in
the authorized artifact directory with `AUDIT_ROLE: <exact Role>` and
`VERDICT: PASS` on separate lines. Preserve actual failures and gaps.
Report them honestly and leave unresolved gates open. Never convert a
finding to a pass just because the panel finished.
