# Shared panel procedures

Apply both plugin rules throughout. Follow the selected mode's procedure.
[Swarm](swarm.md) for cross-audit or [swarm_dogfighting](swarm_dogfighting.md)
for explicit adversarial consensus. The coordinator facilitates and verifies.
Never count the coordinator, a relay, a tool or a simulated persona as a participant.

## Prepare

1. Fix the question, user constraints, evidence sources, deliverable and a
   revision ID identifying exactly one version. A revision can identify a
   proposal, dataset, argument, design or build. For a decision, distinguish
   hard constraints from negotiable preferences. Keep the user's priorities.
2. Map the requested roles and distinct user inputs to at least two real,
   independent agent sessions. Give each a unique ID, substantive perspective,
   assigned input, relevant sources and a distinct risk to test. Derive any
   missing perspectives from the task. Never claim professional credentials.
   Keep the approved roster and original assignments for comparison.
3. Respect plan-only requests, opt-outs, budget, host limits and read-only
   scope. An explicit instruction to run the panel authorizes that workflow
   within existing limits. Obtain any missing required approval before dispatch.
   Never infer permission for external calls, publication or edits. If slots
   are limited, sequence distinct independent sessions when possible. If fewer
   than two participants can actually exchange views, report the blocker.
4. Give each participant its own input and the same relevant requirements
   and evidence, including the rules, with a solo mode, effort, domain skills,
   reporting and stop conditions. Preserve private inputs. Share only authorized
   material and concise claims, evidence and decisions.

## Communication channel

**Use the shared board whenever available**, for both Swarm and
swarm_dogfighting on any host. Reuse the approved board or create one with
host controls after authorization. Confirm participants can read and post.
In native AGY Swarm use the live board and targeted mentions. Post the
roster, briefs, common revision and deadlines. For each round post openings,
challenges, replies, corrections and final decisions on that board. Use
participant IDs, round, revision and reply references. Wait for events.

On a public board, have participants form their independent opening before
reading peer conclusions. Post only readiness until everyone is ready,
then release the openings. Never assume private chat is available or expose
restricted inputs. If private evidence cannot be shared, state the limitation.

**Only if a board is unavailable**, record the reason and use agent messages.
Send briefs and collect independent openings before sharing them. Prefer
direct agent-to-agent exchanges where supported. Otherwise the coordinator
forwards each attributed challenge and reply to the intended peer, preserving
the original meaning. Collect actual responses. A local file, a moderator's
summary or a set of unrelated submissions cannot replace communication.
If no channel can carry a real exchange, report the blocker.

If the board fails mid-round, reconcile delivered posts before switching
to messages. Retain references, announce the change and resume at the first
unanswered item. When access returns, reconcile outstanding exchanges and
continue on the board. Never duplicate a roster or bypass a board-only
constraint. Record the channel used in the report.

## Exchange

Require each participant to challenge at least one other and receive a challenge.
With two, exchange both ways. With more, connect the whole group, for example
in a directed ring with replies. Route material objections to all affected
participants. Require an evidence-based response from the challenged peer and
a resolution from the challenger. Record remaining disagreements explicitly.
Use factual sources, calculations, counterexamples or evaluation against the
brief as appropriate. A vote cannot establish a fact.

Keep attributable evidence of openings, exchanges, replies, revised positions
and the exact candidate per round. Match every record to a real assignment.
After context loss, reconcile the roster and evidence before continuing.
An absent or interrupted participant stays outstanding. Never drop dissenters.
If replacement is authorized, repeat that perspective's work and exchanges.

## Check the final round

Reconcile the record with the approved roster and actual messages. When local
artifacts and Python are available, save UTF-8 JSON in the allowed artifact
location and run the [offline checker](../scripts/panel_record.py) from the
skill directory. Otherwise apply the same checks manually and disclose the
limitation. Never create an artifact in a protected workspace to run this check.

```sh
python -B scripts/panel_record.py "<artifact-directory>/round.json"
```

- Root fields are `mode` (exactly `Swarm` or `swarm_dogfighting`), `revision`
  and `participants` (the full list).
- Record `board_available` as a boolean and `channel` as `board` when
  usable or `messages` otherwise. For messages include `fallback_reason`.
  Record final-round availability, keeping earlier channel history separately.
- Each participant has `id`, `perspective`, `opening`, `revision`, `decision`
  and `reviews` (outgoing challenges). Preserve the actual user input mapping
  in the coordinator's task record. The revision must match the root exactly.
- Every review has `peer` (another ID), `challenge`, `evidence`, `response`
  (that peer's reply) and `resolution` (`open` or `resolved`). Use nonempty
  text fields. Add `challenge_ref` and `response_ref` pointing to actual
  board posts or attributable messages (sender and round if IDs are absent).
  Include every material objection and carry forward open issues.
- Require exit 0 with the mode's expected status. On `BLOCKED`, address the
  cause or report it. The checker only validates the submitted structure.
  Independently verify roster completeness, actual participation, evidence
  and decisions. Never use the result as a test of the underlying deliverable.
