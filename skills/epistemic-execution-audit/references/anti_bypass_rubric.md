# Challenge the evidence

Use the checks that bear on the claim. A counterexample is useful when it
distinguishes a valid solution from one that only fits the reported example.

| Claim | How to challenge it |
| --- | --- |
| The result follows the request | Reread the original and follow-ups. Map each requirement to an observation. Look for omitted obligations and invented restrictions. |
| The fix generalizes | Derive an invariant from the source. Change an irrelevant property and expect the same result. Change a decisive property and expect the corresponding difference. Include an unseen input when feasible. |
| A special case is necessary | Identify which requirement or observed boundary forces the exception. Remove dependencies on incidental wording, identifiers, order, counts or environment details. Preserve genuinely exact requirements. |
| The baseline is trustworthy | Read authoritative material and the live target. Check reachable effects behind declarations, summaries, inherited defaults and aggregate counts. |
| The test can detect this failure | Check how expected results were derived. Try a known bad case safely. Look for empty inputs, swallowed errors, unexecuted assertions or an oracle that simply calls the implementation. |
| The end-to-end path works | Verify authentic entry, real input, transitions and output. Distinguish internal probes, fixture overrides and mocked dependencies from real flows. Check relevant default and upgraded state. |
| The components agree | Pin the shared contract. Trace a value or action through its producer and consumer together, including failures and ordering. |
| A finding blocks acceptance | Show reachable impact within the agreed boundary or a concrete requirement violation. Re-examine disputed findings against that evidence. Record unsupported hypotheses as open questions. |
| Verification still applies | Check revision, input and environment after the last change. Resolve failed, interrupted or missing checks before claiming success. |

If a check fails, revisit the responsible step. Repeating a successful
sample, changing the pass threshold or adding more examples from the same
narrow source cannot resolve contradictory evidence.
