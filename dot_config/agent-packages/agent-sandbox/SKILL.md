---
name: agent-sandbox
description: Run code-executing agents in Docker Sandboxes (sbx) when sbx is available. Use `agent-sandbox run claude|codex` from the host; Herdr and hc do not work inside a sandbox.
---

- `agent-sandbox available` exits 0 when sbx is installed and its daemon answers.
- `agent-sandbox run <claude|codex> [--ro] [--mount HOST[:TARGET][:ro]] [--name N] [--profile dev|review|web] [--dry-run] [-- AGENT_ARGS]`
  starts the agent on the current directory with the agent-base kit (sandbox instructions, ponytail, `AGENT_SANDBOX=sbx`) and the host skills except the orchestration ones. `--dry-run` prints the `sbx run` command.
- `agent-sandbox ready` also checks that SSH agent forwarding is off; `run` refuses to start otherwise.
- `run --isolated --name N [--allow-network HOST]...` creates the sandbox without the shared skills store or direct GitHub access, allows the listed hosts for it, then starts the agent. ponytail comes from a pinned copy the host fetches to `~/.local/share/agent-sandbox`.
- `--gateway URL` (with `--isolated`) allows that host and has sbx add `LITELLM_API_KEY` to requests to it; the sandbox sees only a placeholder.
- Claude without `--gateway` uses the user's own Claude plan: after one `/login` inside any sandbox, sbx keeps the login on the host and shares it with all sandboxes. `--gateway` blocks `api.anthropic.com`, so company sandboxes cannot use it.
- MCP: `run --mcp NAME` (repeatable) gives the sandbox a registered server; without it there is none, and the agent cannot attach one itself. `agent-sandbox mcp` lists the personal servers (`mcp_servers` in `~/.config/agent-orchestration/config.json`), `agent-sandbox mcp NAME` registers one: the user runs it, because it may ask for a token or open a browser login. sbx keeps the login; the sandbox never sees it. Use remote servers only: a `--command` server runs on the host with the user's rights.
- Profile `web` also has `playwright cli` and the chrome-devtools MCP, both running inside the sandbox.
- Inside a sandbox (`AGENT_SANDBOX=sbx`), do not call `herdr`, `hc` or `agent-orchestration`; they are not reachable.
- `agent-sandbox ls` prints sandbox names; `agent-sandbox rm NAME...` removes them. Orchestration workers are named `orch-<worker name>`, e.g. `orch-sbx-orches-tester-28766f` (the task part is cut to 10 characters).
- Trust: for claude, `run` passes the directory claude starts in as `--kit-arg trustDir=<dir>` and `-e AGENT_SANDBOX_TRUST_DIR_E=<dir>`; the kit marks only that directory trusted in the sandbox's own `~/.claude.json`, so the folder-trust dialog does not block unattended workers. `<dir>` is the `-w/--workdir` value (absolute, or relative to the workspace) or else the current directory, in the form claude keys it by (`/wsl.localhost/...` with one leading slash on WSL). Off WSL, when the logical path (`$PWD`) differs from the real one (`pwd -P`, e.g. a symlinked checkout), the real path is trusted too (`trustDirReal` / `AGENT_SANDBOX_TRUST_DIR_REAL_E`). `/`, values with `..`, `--mount` paths and the host `~/.claude.json` are never trusted or touched.
- Diagnostics: the install step appends one line per value to `/home/agent/.cache/agent-sandbox-trust.log` (mode 0600), e.g. `2026-12-06T12:41:34Z AGENT_SANDBOX_TRUST_DIR src=kit key=/path`. `src` is `kit` (kit-arg env), `e` (the `-e` variable), `proc1-kit` / `proc1-e` (read from PID 1's environment), or `none`. Read it with `sbx exec <name> -- cat /home/agent/.cache/agent-sandbox-trust.log`.
- Remove throwaway sandboxes with `sbx rm`.
