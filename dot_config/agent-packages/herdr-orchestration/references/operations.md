# Dual-backend orchestration operations

Use the backend-neutral chief-of-agents protocol first. A verified, manually
started Herdr agent acts as Chief before any task is enrolled. Task commands run
inside the enrolled local backend session; remote machine orchestration is not
supported. `agent-orchestration --help` lists commands. Skill scripts live in
this package; only the human CLI wrapper lives in ~/.config/agent-orchestration/bin.

0. Start the Chief with `agent-orchestration chief` (see Hardened Chief below);
   `init` refuses in any other session. The Chief starts in plan mode with
   `AGENT_ORCH_CHIEF=1`; its first prompt makes the chief_start UserPromptSubmit
   hook run `init` and launch a Claude `opus` Planner in plan mode. The Planner's
   ExitPlanMode is denied after its plan path is pushed to the Chief (hc: a
   `hc send` line; herdr-tui: a ledger notification, read with `show`). A Codex
   Chief starts steps 1 and 2 manually. A sandboxed (sbx) Planner has no plan-mode
   hook: it writes the plan to its report directory and pushes `complete`.
1. Explicitly enroll a new task. macOS defaults to hc-herdr-app and WSL defaults
   to herdr-tui. Pass `--backend hc-herdr-app` or `--backend herdr-tui` to select
   explicitly. Ordinary Linux has no default and requires an explicit choice.
   `agent-orchestration init fix-login --cwd /absolute/project --requirements-file REQ --acceptance-file ACC`
   (files under ~/.local/state/agent-orchestration/requests; one acceptance criterion per line).
   `--requirements` and `--acceptance` still work outside the hardened Chief.
   The hc adapter labels the current terminal Chief and records its space. TUI
   records the current pane and creates a task tab in the same workspace without
   changing focus. Resume the harness so SessionStart restores the role, or
   explicitly read both skills now. It does not launch a worker.
2. Save a request file specifying scope, deliverables, acceptance and restrictions.
   `agent-orchestration launch fix-login planner --request ~/.local/state/agent-orchestration/requests/fix-login-planner.md`.
   A Planner is always Claude `opus` in plan mode (`--harness` is ignored for it).
   Implementer is Codex; Reviewer and Tester are Claude `sonnet`, whatever the Chief runs on.
   `--harness` overrides that only for an unvalidated harness. Worker names are `<role>-<task>-<hex6>`. Record machine-local
   validation evidence only after all live checks in validation.md pass. No role
   starts preemptively. To abandon a task at any phase, `cancel TASK
   --user-instruction 'exact user instruction'` runs the same cleanup as close
   without Reviewer/Tester evidence and records `outcome: cancelled`.
3. Use `update TASK --file FILE` for a JSON patch containing title, branch, requirements,
   plan_version, acceptance, progress, artifacts, verification or unresolved.
   `phase TASK implementing` follows a recorded Planner plan/version.
   Launch Implementer. Keep its writes exclusive in this cwd. Then `patch-check` and
   `apply` its patch (see Project changes and Git).
4. Stop editing, move to verifying, then run `snapshot TASK`. It returns a
   `sha256:...` revision derived from the selected cwd content and scope policy.
   In a Git worktree the default is tracked files (even if ignored) plus untracked
   nonignored files, selected using `git ls-files` with cwd set to the task cwd.
   Ignored untracked code, dependencies, build output and caches are NOT guaranteed.
   Use `snapshot TASK --include ignored-code --include other/path` to add exact
   relative files or recursive directories; no globs, absolute paths or traversal.
   Additional paths persist on subsequent snapshots unless a new --include list
   replaces them. The ledger's snapshot_scope records mode, additional_paths,
   exclusions and symlink policy; changing scope requires fresh reports.
   Git selection excludes empty directories; missing tracked paths are represented.
   An explicitly selected directory includes all descendants except .git, including
   ignored content. Git-listed directories (e.g. submodules) are likewise recursive.
   In a non-Git directory all entries except .git are included, including empty
   directories and generated output; keep changing test output outside that tree.
   File types, permissions and content are hashed. Symlinks hash only their link
   strings, never their targets: target content is outside the guarantee unless
   separately selected at a real path within cwd. External targets cannot be added.
   Special files and unreadable paths fail closed. Reads stream through no-follow
   descriptors, opening parent directories through dirfd and checking fd identity
   and metadata before/after reading. Detected replacement races fail closed.
   Runtime state must remain outside cwd. Two scans must agree. Pass the returned
   revision to Reviewer and Tester with --revision; launches rehash the same scope.
   Both roles' `report TASK --terminal ID --file REPORT.json` must include the
   exact revision and nonempty verification evidence. The adapter rehashes on
   result acceptance and before awaiting-user/cleanup; metadata updates alone
   cannot substitute for accepted Reviewer AND Tester reports.
5. Failed verification returns to implementing, invalidating old evidence. Reuse
   the Implementer through the enrolled backend. After editing stops, return to verifying and
   `snapshot TASK`; old verification reports are cleared. Reuse Reviewer/Tester
   with `reassign TASK --terminal ID --request FILE --revision SHA256_ID` so content
   is checked before/after sending. A timeout keeps delivery uncertain; inspect
   the live worker and notification record before retry. Do not manually rewrite revision metadata.
   Hash checks detect changes at these checkpoints, not transient edits restored
   between checks. Keep editing stopped throughout verification; this is not an
   immutable checkout or a filesystem write lock. Worker evidence must describe
   the exact supplied revision. Use returned terminal IDs for all operations.

`agent-orchestration status [--json | --watch]` shows every open task with its
workers' live states. It only reads: herdr-app's task-board mod and the Rex
`task_board` (both prefix + a) and `task_panel` (prefix + shift+a) actions use it.
In either board, `g` switches between the list and a graph of the Chief and its
workers; herdr-app's side panel has buttons for it instead.

Workers push a brief status to the recorded Chief with `hc send` on hc-herdr-app
or `agent-orchestration notify TASK --worker PANE --state STATE --message TEXT`
on herdr-tui at
start, meaningful progress checkpoints, blockers, and completion. Include the
task and role, summary, and report/artifact path. Do not use `hc wait` as the
normal progress loop; the Chief reacts to these messages and then reads the
durable report/ledger. Reads and waits remain available for launch/recovery and
uncertain message delivery. Push messages do not replace accepted reports.
6. On hc-herdr-app, reconcile after launch to capture adopted pane IDs; adopted workers share the
   task's separate tab in Chief's existing space (one terminal per pane). IDs
   for new tabs are collision-resistant `tb-orch-<uuid>`. Labels are
   herdr.space, herdr.tab, orchestration.task, orchestration.role and an ownership
   nonce. Creation uses --bg --name --cwd --parent --outlive-parent, never --rm.
   Source adoption splits horizontally and preserves focus; geometry is automatic.
7. hc-only `--popup` is only for an explicit user request: omit both herdr labels and use
   terminal.peek on the returned terminal, giving it no dedicated pane.
8. hc-herdr-app workers in none mode push with `hc send` directly, one line in the form
   `<task> / <role> / <state>: <one short line>`. The adapter cannot filter or
   rate-limit this channel; sbx mode (below) routes pushes through the relay instead.
9. In-place worker resume is unsupported on hc-herdr-app. Worker templates start
   `sh -c claude` (or codex) with no session argument, and hc keep only covers
   terminal loss by leaving a shell. A crashed or exited worker becomes lost through
   `reconcile`; replace it with a new launch instead of resuming the old session.
10. herdr-app on Windows driving hc in WSL shows this core as a remote machine, so
   its IDs read `<machine>/...` while hc uses the bare form. The adapter normalizes
   both ways (`app_layout` strips the prefix, `app_ref` adds it). It derives the
   machine from `herdr-app ls`; set `HERDR_APP_MACHINE` when several machines show.

## sbx mode

Workers run in sbx unless the user asks for `init --sandbox none` (no isolation: workers
run on the host in the task cwd). The choice is fixed in `backend.sandbox`; ledgers without the
field are none. `init` and `launch` fail when `agent-sandbox ready` does: sbx is missing or SSH
agent forwarding is on. There is no fallback to the host.

- The project itself is never mounted. Each worker gets
  ~/.local/state/agent-orchestration/w/<task>/<worker>/ as its only writable mount, with
  `assignment.md` (role contract, task, revision, push rule, request), `outbox/`, `report/`
  and `src/`, a copy of the project (`isolation.py`). The sandbox is `orch-<worker name>` and
  is recorded in the worker entry.
- The copy holds tracked and untracked nonignored files. Left out: `.git` (history and
  remotes), files with secret names (`.env*` except examples, keys, credential files), files
  containing a private key or registry token, symlinks and submodules. The ledger lists them
  as `left_out`. A secret under another name or inside source code is not detected.
- `src/` has a fresh repository. For Reviewer and Tester its tag `base` is the project's
  HEAD, so `git diff base` is the change; for Planner and Implementer it is the current content.
  `reassign` sends a new copy in `src-<id>/`. Copies are deleted at cleanup; reports stay.
- `agent-sandbox run --isolated` turns off the shared skills store and unlisted MCP servers, denies
  direct GitHub access and allows only what the agent kit needs plus `worker_network` in
  ~/.config/agent-orchestration/config.json (`all` and one list per role). The global sbx
  policy must be deny by default. Each worker gets 4 CPUs and 6 GB.
- MCP servers: `worker_mcp` in the same config.json names them per role; Reviewer and Tester have none from
  the host. They bypass the sandbox's network rules, so keep the lists short and read-only. A server that is
  not registered on this machine is skipped with a warning in the worker's terminal. The Tester's chrome-devtools MCP runs
  inside its VM.
- Models: a worker uses the LLM gateway and model names from the host's ~/.claude/settings.json or
  ~/.codex/config.toml (`model_access`), and nothing else from those files. `agent-sandbox --gateway`
  stores LITELLM_API_KEY (environment, else `envchain litellm`) in sbx for that sandbox and gateway
  host only; the VM holds a placeholder. A worker can still spend the key's budget
  through the gateway, and all workers share the user's key. Without a gateway in those files the agent starts logged out.
- Profiles: Planner/Reviewer review, Implementer dev, Tester web (Playwright, about 100 s to create).
- The first instruction is an agent argument (`agent-sandbox run ... -- "Read
  .../assignment.md ..."`), never typed in. herdr-tui types the command into the worker
  pane with `pane run`; hc-herdr-app runs it as the `hc run` argv without a template
  (hc sees `env`, not an agent, so a template first message would wait on readiness).
- `assign` and `reassign` rewrite assignment.md and send a one-line pointer to it:
  `hc send` on hc-herdr-app, `pane send-text` + `send-keys enter` on herdr-tui
  (Herdr cannot `agent prompt` a pane running sbx).
- Ownership: hc keeps the labels. herdr-tui uses the recorded pane/tab plus the live
  sandbox name in `agent-sandbox ls`.
- Workers push by writing `{"state": "start|progress|blocked|complete", "message":
  "..."}` to `outbox/NAME.tmp` and renaming it to `NAME.json`. One relay (`relay.pid`,
  log `relay.log` in the state dir) is started by init, launch and reconcile; it exits
  when no sbx task is open. The worker directory is writable from inside sbx, so the
  host reaches it only through directory fds opened with O_DIRECTORY|O_NOFOLLOW from
  `w/` down: a symlinked `w/<task>`, worker dir, `outbox/` or `report/` is refused.
  The relay lists `outbox/*.json` through that fd in write (mtime) order, reads only
  regular files (no symlink, at most 4096 bytes), rejects unknown states and
  malformed JSON, and unlinks each processed name through the same fd. Empty
  directories named `*.json` are removed; others are skipped. It takes the sender from
  the directory and sends the Chief only `<task> / <role> / <state> / notification <id>`
  with the M1 cleaning and rate limit. Rejections go to relay.log; a repeating problem
  (bad outbox, directory, corrupt ledger) is logged once per relay process, and one bad
  task or worker never stops delivery for the others.
- assignment.md is written to a fresh `O_CREAT|O_EXCL|O_NOFOLLOW` temp file in the
  worker dir and renamed into place, so a planted symlink is replaced, never followed.
- `report --file` also accepts a file in the reporting worker's own `report/`, and
  `update --file` one in `report/` of any worker of this task (no symlinks, regular
  file, 256 KiB). Other inputs (`--request`, requirements, acceptance) come only from
  the requests directory.
- `reconcile` marks a worker lost when its sandbox is missing from `agent-sandbox ls`
  and restarts the relay. A worker launched less than 5 minutes ago is spared while
  sbx creates its VM; a later reconcile decides. `launch` refuses a sandbox name that
  already exists (sbx would reuse it).
- Limits: the relay holds the ledger lock while it sends to the Chief (up to 45 s per
  send), so a hung backend delays other `agent-orchestration` commands; releasing the
  lock would need a reload-and-merge of the ledger. Ownership checks before
  `assign`/`reassign` prove the terminal/pane and sandbox, not that the agent still
  runs there: if it exited, the fixed one-line pointer lands in the host shell (it
  carries no request text).
- `close` ends terminals/panes as before, then removes only the sandboxes recorded in
  the ledger; absent ones count as removed, so close can repeat. List leftovers with
  `agent-sandbox ls | grep '^orch-'` and remove them with `agent-sandbox rm NAME`.
- Inside sbx, host paths appear under `/wsl.localhost/<distro>/` on WSL; the adapter
  writes those paths into assignment.md. Host symlinks are unreadable inside sbx on
  WSL, and the sandbox cannot create symlinks, hard links or FIFOs on the mount.

## Project changes and Git

Only the Chief changes the project, with commands that run in the ledger's cwd, so its own
directory does not matter. They work for sbx tasks only and run without the project's git
hooks, because a hook could run code a worker wrote; the Tester runs those checks in its VM.

1. The Implementer runs `make-patch.sh`, which writes `report/changes.patch`.
2. `patch-check TASK` saves that patch under patches/<task>/ and prints its sha256, files,
   `review_closely` (CI, hooks, editor and agent settings, scripts, package and lock files) and
   `has_your_uncommitted_changes` (files the user had already changed). It refuses paths outside
   the cwd, `.git`, secret names, symlinks, submodules, renames, and patches that do not apply.
   Show the user the patch path and both lists before asking for step 3.
3. `apply TASK --sha256 SHA` (asks the user) applies exactly the saved patch, uncommitted, in
   phase implementing. A later patch from the same Implementer contains only what is new.
4. After verification, `commit TASK --message-file FILE [--branch NAME]` (asks the user)
   commits only the files from applied patches, and only while the content still has the revision
   Reviewer and Tester accepted. It refuses main and master; `--branch` creates a branch.
5. `push TASK [--remote origin]` (asks the user) pushes the recorded commit's branch, never
   with force. `git-status TASK` shows the branch, changed files and commits without asking.

## Tester evidence

The Tester runs the project's checks and, for UI changes, E2E tests in Chromium inside its VM.
`report/e2e-report.md` lists commands with exit codes and scenarios with screenshots (PNG files
beside it). Add its path to the worker's `artifacts` with `report`, and tell the user the
full path: herdr-app's Plans page shows the text, an editor's Markdown preview also the images.

## Hardened Chief

`agent-orchestration chief` runs claude from a neutral directory per project,
~/.local/state/agent-orchestration/chief/projects followed by the absolute path of the launch
directory, so session history (`agent-orchestration chief --resume`) is separate per project.
Each has its own drafts/ (yomiyasu reads only files under the cwd); chief/.yomiyasu/ is shared. It uses `--settings
~/.config/agent-orchestration/chief-settings.json --setting-sources user
--strict-mcp-config --tools Bash,Read,Edit,Write,AskUserQuestion,Skill` and exports
`AGENT_ORCH_CHIEF_PROFILE=hardened`. It refuses to start when the settings file
or hook is missing. That
variable is an accident guard for `init`, not a security boundary.
On macOS Claude Code submits with Option+Enter (`~/.claude/keybindings.json`), and `hc send`
presses that key only in terminals started from an hc template with `submit: alt+enter`. So in an
hc terminal the command opens the Chief from the `orch-claude-chief` template in a new tab and
returns; the Claude worker templates carry the same line. hc's own notes (a child blocked, failed or
exited) always end with Enter: they wait in the Chief's input until its next message or Option+Enter.

- The PreToolUse hook (chief-hook.sh) blocks Bash commands containing
  `; | & $` backtick `< >` or newlines, and any command whose leading words are
  not an `agent-orchestration` subcommand (not `chief`), `herdr status`,
  `herdr pane list`, `herdr agent list`, `herdr agent get`, `hc ls` or `hc get`.
  It also allows `/usr/bin/python3` (the absolute path skips the safe-chain shell function, which fails in the sandbox) with exactly `$HOME/.agents/skills/yomiyasu/scripts/yomiyasu_check.py`
  or `yomiyasu_lint.py`, and only when every character after `/usr/bin/python3` is in `A-Za-z0-9_./=:,+@%-` or space/tab (no quotes, backslash, braces, globs, `~`, `!`, non-ASCII, except `--stance=<勧め|決まり|説明>` or `--stance <value>` with those exact three values, so option names cannot be disguised and text must live in files; no other python, and no `--words` / `--state-dir` option, including `=value` forms and prefixes such as `--word` or `--state`, no `--stdin` input: heredocs and redirection stay banned).
  Edit/Write are allowed only under ~/.local/state/agent-orchestration/requests/,
  drafts/ in that per-project directory (the launcher creates it) and
  ~/.claude/plans/ (the Chief copies the Planner's plan into its own plan file). The settings file is
  a chezmoi template (`chief-settings.json.tmpl`, deployed as `chief-settings.json`) so the yomiyasu
  rules carry the real home directory; `YOMIYASU_STATE_DIR` points at chief/.yomiyasu, which is
  sandbox-writable together with the cwd.
  The hook is registered fail-closed (`|| exit 2`): a missing or failing hook blocks.
- `--tools` is the tool allowlist. Settings deny rules are a second layer: WebFetch,
  WebSearch, Agent, MCP tools, NotebookEdit, other agent/scheduling tools, reads of
  credential files and `.env*`, raw terminal reads and every command that types
  into or runs in a terminal. `init` and `close` ask the user.
- Reads of ~/.claude/plans/** and ~/.local/state/agent-orchestration/** need no
  prompt. Reads in a task cwd still prompt: the cwd holds worker-written content,
  and the user decides which of it the Chief opens.
- The hook and the file-path rule are the real controls. Every permitted Bash
  command is in `excludedCommands`, so it runs outside the sandbox (it needs the
  herdr/hc sockets and the ledger directory). The sandbox (no network, writes only
  to the requests directory) only catches commands that reach Bash some other way.
- orchestrate.py reads every input file (`--requirements-file`, `--acceptance-file`,
  `--file`, `--request`) only if it resolves to a regular file inside the requests
  directory, at most 256 KiB, for every session, hardened or not.
- Write requirements, acceptance, requests, patches and reports to files in the
  requests directory and pass the paths. Send a correction or new assignment to a live
  worker with `agent-orchestration assign TASK --terminal ID --request FILE`
  (planning or implementing; ownership checked; hc terminal ID or TUI pane ID).
  Keep `reassign` for revision-bound verification.
- herdr-app: open a WSL terminal tab in the hc space (macOS: any terminal of
  that space) and run `agent-orchestration chief` there; a key binding comes later.
  herdr-tui: run it in a new pane of the workspace.

## herdr-tui adapter

The same ledger phase transitions, content-derived snapshot, Reviewer/Tester
revision acceptance, artifact checks and explicit cleanup gate apply. Init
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

Workers use the `notify` command with start, progress, blocked and complete
states. The Chief is prompted with only `<task> / <role> / <state> / notification <id>`;
task and role come from the ledger. The worker message is stored in the
notification record after removing escape sequences and control characters,
capped at 500 characters; read it with `show`. More than 10 notifications from one
worker within 60 seconds are recorded as rate-limited and do not prompt the Chief. The command checks the caller pane against the task ledger and live
agent, persists a unique notification record before prompting the current
ledger Chief, and records submission as unconfirmed. A prompt error/timeout
remains delivery-uncertain. Herdr prompt acknowledgement does not prove the
Chief received or read it. No automatic resend occurs. After Chief recovery,
the ledger destination changes to the replacement Chief; existing notification
records stay available for review and are not silently replayed.

Session hooks restore context only when the current Herdr pane and live agent
match the enrolled Chief/worker ledger entry. TUI hooks do not emit the hc-only
OSC protocol. No popup mode is offered by this adapter. Cleanup first closes
only recorded worker panes after user completion, then inspects every pane in
the task tab; remaining panes keep cleanup-pending. It closes the task tab only
when no panes remain and confirms tab absence. Chief and other tabs are never
closed.

If initial first_message.sent is false or launch times out, do not resend or
relaunch blindly. Reconcile by task label/name/ownership nonce, inspect get/read
and events, and address any trust/permission dialog with the user. A missing
executable/error remains a blockage; Chief must not perform the work instead.
No automatic retries or permission answers are provided.

`recover TASK` explicitly enrolls a replacement Chief in the same space and
rediscovers workers using `hc ls --label orchestration.task=TASK`. It does not
reparent them or promise transfer of old-parent notifications. Poll and verify
message delivery to the new Chief; workers should reread the ledger Chief ID.
A lost worker is recorded before its replacement is created. App adoption may
set keep=true: a recovered shell is not the interactive agent; inspect get/read
and mark the worker lost before replacement, without treating shell idle as success.

Move to awaiting-user only with artifact and verification evidence. Keep all
workers. Upon explicit user task completion, `close TASK --user-completion 'exact
user instruction'` persists the instruction, checks live ownership and ends
only owned workers. It never removes history or closes Chief. The app reconciles
ended terminals out of their panes. Then inspect `herdr-app status` and the UI:
`herdr-app ls` omits mod panes, so it alone cannot prove a tab is empty. Close
only the recorded task tab once all terminal AND mod panes are proven absent or
owned; use `herdr-app do tab.close --id ID` only after checking `commands` for
that installed version's argument name. Record completion/remaining cleanup in
unresolved. Do not close a tab with unrelated panes. There is no cross-app transfer.

Closure state is durable: `close` sets cleanup-pending before touching workers.
App errors, missing original space, remaining task tab (even terminals=[]), or
partial worker failure cannot produce closed. The CLI's current schema cannot
prove mod ownership, so this adapter never issues tab.close automatically. After
UI inspection and safe manual closure, repeat close with the same user completion
instruction. Only an error-free app listing with the original space present and
no task tab anywhere permits closed. If unrelated panes remain, keep the tab and
the cleanup-pending record; do not delete them to satisfy the state machine.

A stale snapshot on a cleanup retry refuses all further cleanup. Every close checks
accepted Reviewer/Tester evidence before worker actions and again before closed.
To recover, run `phase TASK implementing` (also allowed from cleanup-pending),
finish corrections, then `phase TASK verifying` and `snapshot TASK`. This clears
old acceptance and user completion. Reuse surviving workers after ownership checks;
launch replacements for closed/lost workers. Snapshot preserves closed/lost status
so replacement Reviewer/Tester launches remain possible. Obtain fresh reports and
ledger verification, enter awaiting-user, then close with explicit user completion.
The old task tab remains subject to the same ownership/manual UI checks; recovery
never closes unrelated panes and an unconfirmed tab still leaves cleanup pending.
