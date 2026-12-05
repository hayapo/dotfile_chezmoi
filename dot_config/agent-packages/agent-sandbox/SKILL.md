---
name: agent-sandbox
description: Run code-executing agents in Docker Sandboxes (sbx) when sbx is available. Use `agent-sandbox run claude|codex` from the host; Herdr and hc do not work inside a sandbox.
---

- `agent-sandbox available` exits 0 when sbx is installed and its daemon answers.
- `agent-sandbox run <claude|codex> [--ro] [--mount HOST[:TARGET][:ro]] [--name N] [--profile dev|review|web] [--dry-run] [-- AGENT_ARGS]`
  starts the agent on the current directory with the agent-base kit (sandbox instructions, ponytail, `AGENT_SANDBOX=sbx`) and the host skills except the orchestration ones. `--dry-run` prints the `sbx run` command.
- Inside a sandbox (`AGENT_SANDBOX=sbx`), do not call `herdr`, `hc` or `agent-orchestration`; they are not reachable.
- Remove throwaway sandboxes with `sbx rm`.
