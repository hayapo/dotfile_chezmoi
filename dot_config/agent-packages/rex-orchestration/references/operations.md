# Rex operations

What differs from [the shared operations](../../chief-of-agents/references/operations.md) when a
Chief or worker runs in Rex. `scripts/rex_adapter.py` holds these operations. It was written
against Rex 1.0.1 (API revision 31), which has no agent-messaging method.

- Tab: a Chief's first worker opens a new tab, and all its later workers, of any task, split that
  tab. Each split divides the largest pane, so four workers form a 2x2 grid. Focus does not move.
  If the user moved the only worker beside the Chief, the next one opens a new tab.
- Start: the command with the first instruction is the pane's program; nothing is typed in. The
  pane's label is the worker name, which also finds it again when the reply was lost.
- Ownership: the block ID, the label and the process ID of the program the pane was started with.
  If one differs, nothing is typed into or closed. The agent must therefore be the pane's own
  process: `agent-sandbox` and `codex-local` end in `exec`.
- Sending: `block.event` with a paste, then `rex send-key` with the recipient's submit key. Rex does
  not wait for a half-typed draft: text already in the Chief's input is submitted with the
  notification.
- Cleanup: closes the recorded panes. Rex closes a tab with its last pane; a pane the user added
  keeps the tab open.
- `rex` is on PATH only inside Rex, so elsewhere the adapter calls the installed server's copy. It
  never starts a server.
- Restarting the Rex server ends the workers' programs. `reconcile` marks them lost; launch
  replacements. Close a restored pane by hand if cleanup says it runs something else.
- Host workers (`--sandbox none`) call `notify` themselves, so their own sandbox must allow the Rex
  socket: ~/Library/Application Support/rex/server.sock in `sandbox.network.allowUnixSockets` of
  Claude Code's settings.

## Live validation

`launch` in Rex needs a `claude-rex` or `codex-rex` record in
~/.local/state/agent-orchestration/validation.json, in the shape described in herdr-orchestration's
validation reference. `versions` holds `rex` and the harness. Required checks: resume, compact,
ordinary_session_noop, focus, cleanup, notification_recovery and handover (Herdr to Rex and back
with a worker left in each app). Set `enabled` only after all of them passed with real agents.
