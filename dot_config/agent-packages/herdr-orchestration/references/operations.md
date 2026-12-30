# Herdr operations

What differs from [the shared operations](../../chief-of-agents/references/operations.md) when a
Chief or worker runs in Herdr. `scripts/herdr_adapter.py` holds these operations.

## hc-herdr-app

- `init` labels the current terminal Chief and records its space. Workers share the task's own tab
  in that space, one terminal per pane; its ID is the collision-resistant `tb-orch-<uuid>`.
  Labels are herdr.space, herdr.tab, orchestration.task, orchestration.role and an ownership
  nonce. Creation uses --bg --name --cwd --parent --outlive-parent, never --rm. Source adoption
  splits horizontally and preserves focus; geometry is automatic. `reconcile` after launch
  captures adopted pane IDs.
- Ownership is the labels on the live terminal (`hc get`).
- `launch --popup` is only for an explicit user request: it omits both herdr labels and uses
  terminal.peek on the returned terminal, giving it no dedicated pane.
- sbx workers run as the `hc run` argv without a template: hc sees `env`, not an agent, so a
  template first message would wait on readiness. Host workers start from the `orch-*` templates.
- hc keep only covers terminal loss by leaving a shell. App adoption may set keep=true.
- herdr-app on Windows driving hc in WSL shows this core as a remote machine, so
  its IDs read `<machine>/...` while hc uses the bare form. The adapter normalizes
  both ways (`app_layout` strips the prefix, `app_ref` adds it). It derives the
  machine from `herdr-app ls`; set `HERDR_APP_MACHINE` when several machines show.
- `close` ends only terminals whose labels match; the app reconciles ended terminals out of their
  panes. Then inspect `herdr-app status` and the UI: `herdr-app ls` omits mod panes, so it alone
  cannot prove a tab is empty, and the adapter never issues tab.close. Close only the recorded task
  tab once all terminal AND mod panes are proven absent or owned; use `herdr-app do tab.close --id
  ID` only after checking `commands` for that installed version's argument name. Only an error-free
  app listing with the original space present and no task tab anywhere permits closed.
- Start the Chief in any terminal tab of the hc space (WSL: a WSL terminal tab).

## herdr-tui adapter

Start the Chief in a new pane of the workspace. The first launch
creates a uniquely labeled task tab in the Chief workspace with `--no-focus`.
The first worker uses its returned root pane; each later worker splits a pane
inside that task tab. Start the requested Codex or Claude kind in each pane and
submit the role request. A new task gets new workers; corrections reuse the
recorded role after owner checks.

TUI ownership evidence consists of the Herdr-returned tab and pane IDs, the
task owner nonce in the ledger, and the expected unique live worker agent name.
For the Chief, save the live agent's terminal ID when Herdr exposes one; older
records can fall back to the agent-session ID or custom name. Herdr 0.9.5's
`agent get` and `agent list` records expose `terminal_id` but omit
`agent_session`, so pane verification plus the saved terminal ID is the stable
identity available to this adapter. Herdr does not expose hc-style
orchestration labels. The SessionStart hook names a verified Chief `chief` in
the Herdr agent panel; worker names include the task and role. `reconcile` checks the recorded
pane, tab and agent name; it never substitutes an idle shell for a worker.
Tab creation intent is saved before creation and recovered by its unique label
after an interrupted response. Do not retry agent start or prompt after an
uncertain result; reconcile and inspect first.

Follow-up requests use `agent prompt`; Herdr cannot prompt a pane running sbx, so those get
`pane send-text` and `send-keys enter`, and their ownership is the pane and tab without the
agent name. Herdr prompt acknowledgement does not prove that the Chief received or read it.

Session hooks restore context only when the current Herdr pane and live agent
match the enrolled Chief/worker ledger entry. TUI hooks do not emit OSC 7501. No popup mode is offered by this adapter. Cleanup first closes
only recorded worker panes after user completion, then inspects every pane in
the task tab; remaining panes keep cleanup-pending. It closes the task tab only
when no panes remain and confirms tab absence. Chief and other tabs are never
closed.
