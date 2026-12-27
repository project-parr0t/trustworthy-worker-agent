---
trigger: always_on
description: Load epistemic-execution-audit for new tasks or direct calls. Default to Light.
---

# Task routing

Load **epistemic-execution-audit** at the start of each new user task, even a
small one, and on direct invocation of the skill or Trustworthy Worker Agent.
Default to **Light** without a mode instruction. A bare call with no active
objective needs only the objective. Do not propose a team by default.

Only explicit team planning, delegation, pipeline rebuilds or a direct
**trustworthy-prepare** request select **Orchestrated**. Respect a solo
constraint. A resume, status check or member replacement continues the
existing assignment without new preparation. Workers use the assigned mode
or Light and never form teams. Designated relay agents only transport packets.
