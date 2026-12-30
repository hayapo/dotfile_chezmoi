# Orchestration operations

The steps below are the same in every terminal app. What an app does differently is in its
adapter skill: herdr-orchestration (hc with herdr-app, and herdr-tui) or rex-orchestration.
Task commands run inside the enrolled local terminal; remote machine orchestration is not
supported. `agent-orchestration --help` lists commands. The code is in this package's scripts/;
only the human CLI wrapper lives in ~/.config/agent-orchestration/bin.

Every command and hook first runs `~/.config/agent-orchestration/current-app.sh`, which prints
the app and address of its terminal (`rex block:...`, `hc-herdr-app t107`, `herdr-tui <pane>`).
When one app runs inside another, the innermost counts; when that cannot be told, it fails.
The ledger records app and address for the Chief (`backend.chief`) and for each worker
(`workers[].backend`), so a request goes to the worker's app and a notification to the Chief's.

0. Start the Chief with `agent-orchestration chief` (see Hardened Chief below);
   `init` refuses in any other session. The Chief starts in plan mode with
   `AGENT_ORCH_CHIEF=1`; its first prompt makes the chief_start UserPromptSubmit
   hook run `init` and launch a Claude `opus` Planner in plan mode. The Planner's
   ExitPlanMode is denied after its plan path is pushed to the Chief as a notification
   (read it with `show`). A Codex
   Chief starts steps 1 and 2 manually. A sandboxed (sbx) Planner has no plan-mode
   hook: it writes the plan to its report directory and pushes `complete`.
1. Explicitly enroll a new task.
   `agent-orchestration init fix-login --cwd /absolute/project --requirements-file REQ --acceptance-file ACC`
   (files under ~/.local/state/agent-orchestration/requests; one acceptance criterion per line).
   `--requirements` and `--acceptance` still work outside the hardened Chief. It records the
   current terminal as Chief and does not launch a worker.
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
   the exact supplied revision. `--terminal` takes the worker's name or its
   terminal address.

`agent-orchestration status [--json | --watch]` shows every open task with its
workers' live states. It only reads: herdr-app's task-board mod and the Rex
`task_board` (both prefix + a) and `task_panel` (prefix + shift+a) actions use it.
In either board, `g` switches between the list and a graph of the Chief and its
workers; herdr-app's side panel has buttons for it instead.

Workers push a brief status at start, meaningful progress checkpoints, blockers, and
completion: on the host with `agent-orchestration notify TASK --worker NAME --state STATE
--message TEXT`, in sbx through their outbox (below). `notify` checks that the caller is the
recorded worker, stores the message in the notification record after removing escape sequences
and control characters (at most 500 characters) and sends the Chief recorded at that moment only
`<task> / <role> / <state> / notification <id>`; read the message with `show`. More than 10
notifications from one worker within 60 seconds are recorded as rate-limited and do not prompt
the Chief. Submission is recorded as unconfirmed: it does not prove that the Chief read it. An
error or timeout stays delivery-uncertain and is never resent automatically. Do not poll as the
normal progress loop; the Chief reacts to these messages and then reads the durable
report/ledger. Push messages do not replace accepted reports.

In-place worker resume is unsupported. A crashed or exited worker becomes lost through
`reconcile`; replace it with a new launch instead of resuming the old session.

## Handover between terminals and apps

Exit the Chief, then run `agent-orchestration chief --resume` for the same project in the other
terminal; it may be in the other app. On the first prompt the chief_start hook finds the open
tasks this session led by its session ID and runs `recover` for them instead of enrolling a new
one. By hand, `recover TASK` in a hardened Chief does the same.

- Running workers stay in their app. The new Chief instructs, reconciles and closes them there;
  workers launched afterwards open in the Chief's app.
- Notifications follow the ledger, so they reach the new Chief. One sent while no Chief was
  running stays delivery-uncertain: review those with `show`.
- The old Chief is refused from then on, because its address no longer matches.
- If the other app is closed, `reconcile` leaves its workers as they are and notes in
  `observed_status` that it is unreachable. Cleanup needs that app and stays cleanup-pending.

## sbx mode

Workers run in sbx unless the user asks for `init --sandbox none` (no isolation: workers
run on the host in the task cwd). The choice is fixed in `backend.sandbox`. `init` and `launch` fail when `agent-sandbox ready` does: sbx is missing or SSH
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
  through the gateway, and all workers share the user's key. Without a gateway in those files claude uses the sandbox login, if there is one.
- Profiles: Planner/Reviewer review, Implementer dev, Tester web (Playwright, about 100 s to create).
- The first instruction is an agent argument (`agent-sandbox run ... -- "Read
  .../assignment.md ..."`), never typed in. herdr-tui types the command into the worker
  pane; elsewhere it is the terminal's program.
- `assign` and `reassign` rewrite assignment.md and send a one-line pointer to it.
- Ownership: the app's own check plus the live sandbox name in `agent-sandbox ls`.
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

`agent-orchestration chief --work` uses the company gateway of ~/.claude/settings.json, `--personal`
the user's own Claude plan; without either it asks. Both share settings, hooks, plans and history, so
`--resume` works with either one, and workers launched afterwards follow the Chief's choice
(`AGENT_ORCH_ACCOUNT`); running workers keep theirs. With `--personal` every worker is claude in sbx;
their MCP servers stay the same. The user logs in twice on each machine, with `/login` and the personal account:
once in the first `--personal` Chief, before the first prompt, and once in a sandbox (`sbx run claude`, or
the first worker's pane). sbx keeps that login on the host and shares it with every sandbox;
`agent-sandbox --gateway` blocks api.anthropic.com, so workers of a `--work` Chief cannot use it.

It runs claude from a neutral directory per project,
~/.local/state/agent-orchestration/chief/projects followed by the absolute path of the launch
directory, so session history (`agent-orchestration chief --resume`) is separate per project.
Each has its own drafts/ (yomiyasu reads only files under the cwd); chief/.yomiyasu/ is shared. It uses `--settings
~/.config/agent-orchestration/chief-settings.json` (with `--personal`, that file plus the account) `--setting-sources user
--strict-mcp-config --tools Bash,Read,Edit,Write,AskUserQuestion,Skill` and exports
`AGENT_ORCH_CHIEF_PROFILE=hardened`. It refuses to start when the settings file
or hook is missing. That
variable is an accident guard for `init`, not a security boundary.
Claude Code submits with Alt+Enter, Option+Enter on macOS (`~/.claude/keybindings.json`). The ledger records
the submit key of each Chief and worker, but `hc send` presses it only in terminals started from
an hc template with `submit: alt+enter`. So in an hc terminal the command opens the Chief from the `orch-claude-chief` template in a new tab and
returns; the Claude worker templates carry the same line. In other hc terminals agent-orchestration
presses the recorded key itself after `hc send`. hc's own notes (a child blocked, failed or
exited) always end with Enter: they wait in the Chief's input until its next message or Alt+Enter.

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
  into or runs in a terminal, including all of `rex`. `init` and `close` ask the user.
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
  (planning or implementing; ownership checked; ID is the worker's name or terminal address).
  Keep `reassign` for revision-bound verification.

If initial first_message.sent is false or launch times out, do not resend or
relaunch blindly. Reconcile, inspect the terminal, and address any trust/permission dialog with the user. A missing
executable/error remains a blockage; Chief must not perform the work instead.
No automatic retries or permission answers are provided.

A lost worker is recorded before its replacement is created. A recovered shell is not the
interactive agent: mark the worker lost before replacement, without treating shell idle as success.

Move to awaiting-user only with artifact and verification evidence. Keep all
workers. Upon explicit user task completion, `close TASK --user-completion 'exact
user instruction'` persists the instruction, checks live ownership and ends
only owned workers. It never removes history or closes Chief or other terminals. A task is closed
only when every app it used confirms that the task's own tab is gone; see the adapter skill.

Closure state is durable: `close` sets cleanup-pending before touching workers.
Errors, a remaining task tab or a partial worker failure cannot produce closed. If unrelated panes
remain, keep the tab and the cleanup-pending record; do not delete them to satisfy the state
machine. After resolving it, repeat close with the same user completion instruction.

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
