```
.__                                             .___      __    _____.__.__                 
|  |__ _____  ___.__._____  ______   ____     __| _/_____/  |__/ ____\__|  |   ____   ______
|  |  \\__  \<   |  |\__  \ \____ \ /  _ \   / __ |/  _ \   __\   __\|  |  | _/ __ \ /  ___/
|   Y  \/ __ \\___  | / __ \|  |_> >  <_> ) / /_/ (  <_> )  |  |  |  |  |  |_\  ___/ \___ \ 
|___|  (____  / ____|(____  /   __/ \____/  \____ |\____/|__|  |__|  |__|____/\___  >____  >
     \/     \/\/          \/|__|                 \/                               \/     \/ 
```

# hayapo's dotfile w/ chezmoi

Global Claude and Codex instructions share one source at
`.chezmoitemplates/agent-instructions/base.md.tmpl`. Chezmoi renders it to
`~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`. Edit the shared source rather
than either generated file. APM owns skills and hooks; its global compile leaves
these hand-authored instruction files intact.
In a verified Herdr session, the shared instructions load the orchestration
skills (and the Herdr skill in herdr-tui). A manually started agent acts as
Chief before task enrollment (in Rex only one started with `agent-orchestration chief`); `agent-orchestration init` still requires a
concrete task before workers can launch. `agent-orchestration chief` starts a
Claude Chief in plan mode, in Herdr or Rex; its first prompt enrolls the task and
launches a Planner. `--work` runs it and its workers on the company API, `--personal` on
your own Claude plan (log in once, see "Hardened Chief" in
`chief-of-agents/references/operations.md`). `agent-orchestration chief --resume` in the other app takes
its open tasks over. The `plan-rename` package names an approved plan file after its first
heading. `~/.apm/apm.yml` is only written when absent: add new packages to an
existing one by hand and run `apm install -g && apm compile -g`.

## Setup

Based on [ganyariya/dotfiles](https://github.com/ganyariya/dotfiles/blob/0c3a723325144cbd92b5573001c33e45b81306e1/README.md).

### mac, linux or WSL

```sh
curl -fsSL https://mise.run | sh && ~/.local/bin/mise exec chezmoi@latest -- chezmoi init --apply hayapo/dotfile_chezmoi
```

This installs mise to `~/.local/bin/mise`, then applies these dotfiles with a
temporary chezmoi. Native Windows is not supported; use WSL.

### Tools and packages

mise installs everything from `~/.config/mise/config.toml`. CLI tools and
languages are in `[tools]`. Packages mise cannot provide as tools (`zsh`,
`tree`, `wget`, and on Linux/WSL `socat` and `xsel`) are Homebrew formulae in
`[bootstrap.packages]`; mise installs them itself, without a Homebrew
installation. On Apple Silicon macOS it also installs the `herdr-app` cask.
The GUI app's Homebrew cask does not support Linux, Windows or Intel Macs.
See the [Herdr app installation guide](https://github.com/herdrdev/herdr-app#install)
for those platforms.

`chezmoi apply` runs `mise bootstrap --only packages,tools` on the first apply
and whenever the mise config changes.

`~/.config/mise/mise.lock` links to `dot_config/mise/.mise.lock` in this repo,
so every machine installs the locked versions and checks their checksums
(`locked = true`). New versions are chosen only once they are 7 days old
(`minimum_release_age`). To update everything, run the following and commit
`dot_config/mise/.mise.lock` and `dot_config/mise/.mise/`:

```sh
mise up                            # tools in [tools]; also updates the lockfile
mise bootstrap packages upgrade    # Homebrew formulae in [bootstrap.packages]
mise self-update                   # mise itself
```

On WSL, `chezmoi apply` also copies the rendered WezTerm configuration to
`%USERPROFILE%\.wezterm.lua`. The Windows profile is discovered at runtime, and
the sync runs on first apply and whenever the rendered managed WezTerm config changes.

If the bootstrap fails, fix the reported issue and reapply. Because the
run-on-change command is recorded only after success, chezmoi retries it on the
next apply. To retry it explicitly, run:

```sh
mise bootstrap --only packages,tools
```

The apt update hook runs only on Debian or Ubuntu systems that provide `apt-get`.

Install Ponytail as a plugin in both Codex and Claude Code with the `/plugin`
commands printed during `chezmoi apply`. APM does not install Ponytail.

For machine-local shell credentials, place Zsh settings in
`~/.config/zsh/secrets.zsh`; the managed Zsh config sources it only when it is
readable. Its matching chezmoi source name is Git-ignored and excluded from
chezmoi management. Keep credentials out of tracked dotfiles. A `private_`
chezmoi source prefix sets restrictive file permissions; it does not encrypt
the file or protect it in version control.
