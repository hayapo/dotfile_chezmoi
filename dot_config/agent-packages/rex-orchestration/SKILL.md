---
name: rex-orchestration
description: What differs for Chief and worker terminals in Rex. Use with chief-of-agents when the session hook reports the app rex, or when a recorded worker runs in Rex.
---

The shared steps are in the chief-of-agents skill and its operations reference. Read
[Rex operations](references/operations.md) before creating or recovering workers in Rex.

Only a session started with `agent-orchestration chief` is Chief in Rex; every other Rex
session stays ordinary. Work through `agent-orchestration`: the Chief never runs `rex` itself.
