```
.__                                             .___      __    _____.__.__                 
|  |__ _____  ___.__._____  ______   ____     __| _/_____/  |__/ ____\__|  |   ____   ______
|  |  \\__  \<   |  |\__  \ \____ \ /  _ \   / __ |/  _ \   __\   __\|  |  | _/ __ \ /  ___/
|   Y  \/ __ \\___  | / __ \|  |_> >  <_> ) / /_/ (  <_> )  |  |  |  |  |  |_\  ___/ \___ \ 
|___|  (____  / ____|(____  /   __/ \____/  \____ |\____/|__|  |__|  |__|____/\___  >____  >
     \/     \/\/          \/|__|                 \/                               \/     \/ 
```

# hayapo's dotfile w/ chezmoi

Claude と Codex のグローバルな指示は、`.chezmoitemplates/agent-instructions/base.md.tmpl`
を共通の元にしている。chezmoi がこれを `~/.claude/CLAUDE.md` と `~/.codex/AGENTS.md` に描画する。
生成されたファイルではなく、共通の元を編集する。skill と hook は APM が管理し、APM のグローバルな
compile は、手で書いたこれらの指示のファイルを書き換えない。

検証済みの Herdr のセッションでは、共通の指示が orchestration の skill（herdr-tui では Herdr の
skill も）を読み込む。手で起動したエージェントは、タスクを登録する前は Chief として振る舞う
（Rex では `agent-orchestration chief` で起動したものだけ）。worker を起動するには、
`agent-orchestration init` で具体的なタスクを登録する必要がある。`agent-orchestration chief` は、
Herdr か Rex で Claude の Chief を plan mode で起動し、最初のプロンプトでタスクを登録して Planner を
起動する。`--work` を付けると Chief と worker を会社の API で、`--personal` を付けると自分の Claude の
プランで動かす（一度ログインが必要。`chief-of-agents/references/operations.md` の「Hardened Chief」を
参照）。もう一方のアプリで `agent-orchestration chief --resume` を実行すると、開いているタスクを
引き継ぐ。`plan-rename` パッケージは、承認されたプランのファイルに、その最初の見出しの名前を付ける。
orchestration の skill、スクリプト、herdr-app の task-board mod は
[my-agent-kit](https://github.com/hayapo/my-agent-kit) にある。mise がそのリリースを入れ、chezmoi が
`~/.config/agent-packages` などを mise のインストール先への symlink として置く。版は
`.chezmoidata/my-agent-kit.toml` で固定する。上げるときは版を書き換え、`chezmoi apply ~/.config/mise/config.toml`
と `mise lock --global` のあとに `chezmoi apply` する。版を完全に指定しているので、7日のルールはかからない。
`~/.apm/apm.yml` はないときにだけ書き出す。既存のファイルに新しいパッケージを足すときは、手で追記して
`apm install -g && apm compile -g` を実行する。

## セットアップ

[ganyariya/dotfiles](https://github.com/ganyariya/dotfiles/blob/0c3a723325144cbd92b5573001c33e45b81306e1/README.md) をもとにしている。

### mac、linux、WSL

```sh
curl -fsSL https://mise.run | sh && ~/.local/bin/mise exec chezmoi@latest -- chezmoi init --apply hayapo/dotfile_chezmoi
```

mise を `~/.local/bin/mise` に入れ、一時的に取得した chezmoi でこの dotfiles を適用する。
ネイティブの Windows には対応していないので、WSL を使う。

### ツールとパッケージ

mise が `~/.config/mise/config.toml` の内容をすべて入れる。CLI ツールと言語は `[tools]` に書く。
registry にない CLI（`tree`、`wget`、Linux と WSL では `socat` と `xsel`）は、conda-forge のものを `[tools]` に
書く。それでも入らないパッケージ（`zsh` など）は、Homebrew の formula として `[bootstrap.packages]` に書く。
これは Homebrew 本体がなくても mise が自分で入れる。macOS では Mac 固有の formula と cask（aerospace など）も入れ、Apple Silicon の macOS では `herdr-app` の cask も入れる。この GUI アプリの Homebrew の cask は
Linux、Windows、Intel の Mac に対応していない。これらの環境では
[Herdr app のインストール手順](https://github.com/herdrdev/herdr-app#install) を参照する。

`chezmoi apply` は、最初の適用時と mise の設定が変わったときに `mise bootstrap --only packages,tools` を
実行する。

`~/.config/mise/mise.lock` は、この repo の `dot_config/mise/.mise.lock` を指す。そのため、どのマシンでも
ロックした版を入れ、チェックサムを検証する（`locked = true`）。新しい版は、公開から7日経ってから選ばれる
（`minimum_release_age`）。まとめて更新するときは次のコマンドを実行し、`dot_config/mise/.mise.lock` と
`dot_config/mise/.mise/` をコミットする。

```sh
mise up                            # [tools] のツールを更新する。ロックファイルも更新される
mise bootstrap packages upgrade    # [bootstrap.packages] の Homebrew の formula を更新する
mise self-update                   # mise 本体を更新する
```

WSL では、`chezmoi apply` が描画した WezTerm の設定を `%USERPROFILE%\.wezterm.lua` にもコピーする。
Windows のユーザーのフォルダは実行時に探す。コピーは、最初の適用時と、管理している WezTerm の設定の
描画結果が変わったときに行う。

bootstrap が失敗したときは、表示された問題を直してから適用し直す。run-on-change のコマンドは成功した
ときにだけ記録されるので、chezmoi は次の適用でもう一度実行する。明示的にやり直すときは次を実行する。

```sh
mise bootstrap --only packages,tools
```

apt の update の hook は、`apt-get` がある Debian と Ubuntu でだけ動く。

Ponytail は、`chezmoi apply` の途中で表示される `/plugin` のコマンドで、Codex と Claude Code の両方に
plugin として入れる。APM は Ponytail を入れない。

マシン固有のシェルの認証情報は、Zsh の設定として `~/.config/zsh/secrets.zsh` に置く。管理している Zsh の
設定は、このファイルが読めるときだけ読み込む。対応する chezmoi の source の名前は Git で無視していて、
chezmoi の管理からも外している。認証情報は追跡しているファイルに書かない。chezmoi の source の
`private_` という接頭辞はファイルの権限を絞るだけで、暗号化もバージョン管理からの保護もしない。

mise によるツール管理の仕組みは [docs/mise-architecture.md](docs/mise-architecture.md) にある。
