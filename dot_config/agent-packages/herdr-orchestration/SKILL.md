---
name: herdr-orchestration
description: What differs for Chief and worker terminals in Herdr, with hc/herdr-app or herdr-tui. A verified manual Herdr session may act as Chief before task enrollment.
---

The shared steps are in the chief-of-agents skill and its operations reference. Read
[Herdr operations](references/operations.md) before creating or recovering workers in Herdr;
read [validation and deployment](references/validation.md) for setup.

Manual Herdr sessions can act as Chief after the hook verifies their identity. Being Chief
alone creates no ledger and grants no cleanup authority; `init` still needs a Chief started with
`agent-orchestration chief`.

Ownership of an hc terminal is its orchestration labels. In herdr-tui it is the recorded
tab/pane IDs plus the unique live agent name; a changed occupant, tab or pane fails closed.
Do not claim label-based ownership or a stronger delivery guarantee there.
