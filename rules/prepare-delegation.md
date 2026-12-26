---
trigger: always_on
---

# Prepare the team at task boundaries

As the coordinator, load and follow **trustworthy-prepare** in three cases only:

- The user starts a new top-level task, including a distinct objective in an existing conversation.
- The user asks to rebuild or reorganize the subagent pipeline for the current task.
- The user explicitly requests the skill by name.

During an existing task, creating or replacing a subagent, dispatching another
wave, resuming, or checking status does not itself trigger preparation. Keep
the current approval limits in force. Delegates receiving assignments do not
start a new preparation cycle or recursively form teams.
