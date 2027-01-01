# mise によるツール管理のアーキテクチャ

## 経緯

言語はもともと mise で管理していたが、CLI ツールは Brewfile と `brew bundle` で入れていた。
mise 本体も brew 経由で入っていて Brewfile に載っておらず、新しいPCでは mise が入らなかった。
2027年1月に、ツールと Homebrew の formula の管理を mise にまとめ、新しいPCを1行でセットアップできるようにした。
dotfiles の配置は chezmoi のままにしている（理由は「chezmoi と mise の分担」を参照）。

## 全体の構成

```mermaid
flowchart LR
  repo[("この repo<br>chezmoi の source")]
  chezmoi["chezmoi"]
  config["~/.config/mise/config.toml"]
  lock["~/.config/mise/mise.lock<br>symlink"]
  script["run_onchange_after_01_mise-bootstrap"]
  mise["mise bootstrap"]
  tools["~/.local/share/mise/installs<br>ツールと言語"]
  brew["/home/linuxbrew/.linuxbrew<br>Homebrew の formula"]

  repo --> chezmoi
  chezmoi -- 描画して配置 --> config
  chezmoi -- symlink を配置 --> lock
  lock -. 指す .-> repo
  chezmoi -- 設定が変わったら実行 --> script
  script --> mise
  mise -- "[tools]" --> tools
  mise -- "[bootstrap.packages]" --> brew
  mise -- 版とチェックサムを読む・書く --> lock
```

| 層 | 担当 | 置き場所 |
|---|---|---|
| dotfiles の配置、テンプレート、OS ごとの分岐 | chezmoi | この repo |
| CLI ツールと言語 | mise の `[tools]` | `~/.local/share/mise/installs` |
| mise のツールにないパッケージ | mise の `[bootstrap.packages]`（Homebrew の formula） | Homebrew の prefix |
| ツールの版とチェックサム | mise のロックファイル | repo の `dot_config/mise/.mise.lock` |
| mise 本体 | mise.run のインストーラ、以後は `mise self-update` | `~/.local/bin/mise` |

Brewfile、`brew bundle`、Homebrew 本体は使わない。

### chezmoi と mise の分担

mise には dotfiles を配置する `mise dotfiles`（`mise dot`）もあるが、dotfiles は chezmoi のままにしている。
移すには次の作業が要り、機能も欠ける。得られるのは変更履歴の同期くらいで、この repo は Git で管理しているので効果は小さい。

- Go テンプレートの `.tmpl` 約40ファイルを、Tera に書き直す必要がある。
- WSL を見分ける条件がない。今は `.chezmoi.kernel.osrelease` に `microsoft` を含むかで分けている。
- `promptBoolOnce`（`is_work_mac`）にあたる、真偽値を一度だけ聞くプロンプトがない。
- `run_onchange_` スクリプト（Windows への設定コピー、apm、herdr-app など）に一対一で対応する仕組みがない。

mise の設定そのもの（`config.toml`）も chezmoi のテンプレートとして管理し、rustup のパスをマシンごとに埋める。

## 関係するファイル

| repo のファイル | 配置先・働き |
|---|---|
| `dot_config/mise/config.toml.tmpl` | `~/.config/mise/config.toml`。`[tools]`、`[bootstrap.packages]`、`[settings]` |
| `dot_config/mise/symlink_mise.lock.tmpl` | `~/.config/mise/mise.lock` を、repo の `.mise.lock` を指す symlink として置く |
| `dot_config/mise/.mise.lock` | ロックファイルの本体。名前が `.` で始まるので chezmoi は配置しない |
| `dot_config/mise/.mise/locks/...` | apm（pipx）の Python の依存を記録した uv のロック |
| `scripts/run_onchange_after_01_mise-bootstrap.sh.tmpl` | mise の設定が変わるたびに `mise bootstrap --only packages,tools --yes` を実行する |
| `scripts/run_onchange_after_01_setup-apm.sh.tmpl` | mise で入れた apm で、APM のパッケージを配置する |
| `dot_zshenv.tmpl` | PATH に mise の shims、`~/.local/bin`、Homebrew の prefix を並べる |
| `dot_zshrc.tmpl` | 対話シェルで `mise activate zsh` を実行する |
| `.chezmoitemplates/brew-prefix.tmpl` | OS ごとの Homebrew の prefix |

## セットアップと適用の流れ

### 新しいPC

```sh
curl -fsSL https://mise.run | sh && ~/.local/bin/mise exec chezmoi@latest -- chezmoi init --apply hayapo/dotfile_chezmoi
```

```mermaid
sequenceDiagram
  participant sh as シェル
  participant mise as mise
  participant cz as chezmoi
  participant bs as bootstrap のスクリプト
  sh->>sh: mise.run が ~/.local/bin/mise を入れる
  sh->>mise: mise exec chezmoi@latest
  mise->>cz: chezmoi を一時的に取得して実行
  cz->>cz: repo を取得し、dotfiles と mise の設定、ロックの symlink を配置
  cz->>bs: after スクリプトを名前順に実行
  bs->>mise: mise bootstrap --only packages,tools --yes
  mise->>mise: formula を入れ、ロックの版でツールを入れてチェックサムを検証
  cz->>cz: 続く after スクリプト（apm の設定など）
```

- chezmoi は、ファイルを配置してから after スクリプトを名前順に走らせる。`01_mise-bootstrap` は `01_setup-apm` より前に走るので、apm の設定のときには apm が入っている。
- この1行では PATH に `~/.local/bin` も mise の shims もない。そのため bootstrap のスクリプトは `command -v mise` で見つからなければ `$HOME/.local/bin/mise` を使い、apm の設定のスクリプトは PATH に shims を足してから apm を呼ぶ。
- 前提として要るのは curl。chezmoi は、git がなければ内蔵の git で repo を取得する。

### 2回目以降の `chezmoi apply`

bootstrap のスクリプトは、先頭のコメントに `config.toml.tmpl` を描画した結果の sha256 を書いている。
chezmoi はスクリプトの中身が変わったときだけ `run_onchange_` を実行するので、mise の設定が変わったときだけ bootstrap が走る。
失敗したときは成功が記録されないので、次の `chezmoi apply` でもう一度走る。

## `[tools]`：mise のツール

ツールは registry の名前で書き、既定の backend（主に aqua と core）で入れる。
registry にないものや既定の backend で入らないものだけ、backend を明示する。

| 区分 | 指定 | 補足 |
|---|---|---|
| 言語 | `node = "26"`、`pnpm = "12"`、`python = "3.15"` | |
| rust | `version = "stable"`、components に `rust-analyzer` を含める、targets は `x86_64-unknown-none` だけ | ホストの target は rustup が必ず入れるので書かない。rustup は mise が `~/.local/share/mise/rustup` に置く |
| apm | `"pipx:apm-cli" = "0.35.1"` | 下の「apm」を参照 |
| leaf | `"github:RivoLink/leaf" = { version = "latest", bin = "leaf" }` | registry にないので GitHub のリリースから入れる |
| my-agent-kit | `"github:hayapo/my-agent-kit" = { version = "latest", asset_pattern = "my-agent-kit.tar.gz", minimum_release_age = "0s" }` | orchestration の skill とスクリプト。自分のリリースなので7日のルールを外す。chezmoi はロックファイルの版からインストール先を決め、symlink を張る（`.chezmoitemplates/my-agent-kit-dir`） |
| uv | `latest` | pipx backend が使う |
| conda-forge のパッケージ | `"conda:tree"`、`"conda:wget"`、`"conda:socat"`（Linux）、`"conda:xsel"`（Linux）、`"conda:pdf2svg"`（macOS） | registry にも GitHub のバイナリにもない CLI を、conda backend でビルド済みのものから入れる。下の「conda backend」を参照 |
| そのほかの CLI | `latest` | act, actionlint, awscli, bat, biome, bitwarden（`bw`）, bun, carapace, chezmoi, claude-code, cloudflared, codex, deno, direnv, flyctl, fzf, gh, ghq, herdr, hk, jq, lazygit, lsd, lua-language-server, neovim, pinact, ripgrep, shellcheck, sheldon, starship, terraform, tmux, tree-sitter, yarn, zig |

`latest` と書いても、実際に入る版はロックファイルで決まる。

特定の OS にだけ入れるツールは、`{ version = "latest", os = ["macos"] }` のように mise の `os` オプションで絞る。
chezmoi のテンプレートで OS ごとに `[tools]` を変えてはいけない。ロックファイルは全マシンで共有しているので、各マシンの `mise lock` が、自分の設定にないツールの記録を消し合う。
`os` で絞ったツールは、どのマシンで `mise lock` しても、対象の OS のプラットフォームの記録が作られる。対象外の OS では入らない。

### apm

apm の GitHub リリースのバイナリは glibc 2.38 を要求し、Ubuntu 22.04（glibc 2.35）では起動しない。
そのため PyPI の `apm-cli` を、mise の pipx backend で入れている（uv を使う）。
版は、以前のインストールスクリプトが固定していた 0.35.1。
apm の Python の依存（約80パッケージ）は、uv のロックファイルに版と sha256 で記録される。
`.mise.lock` の `pipx:apm-cli` の項目が、`path` と `digest` でこのロックを参照している。

### conda backend

mise のツールにもならず、GitHub にもバイナリがない CLI は、まず conda backend（conda-forge）を探す。
Homebrew の formula と違って `[tools]` に入るので、ロックファイルのチェックサム（依存パッケージごとの sha256）と7日のルールの対象になる。
conda-forge にもないものだけを、次の `[bootstrap.packages]` で Homebrew の formula として入れる。

## `[bootstrap.packages]`：Homebrew の formula

```toml
[bootstrap.packages]
"brew:zsh" = "latest"
"brew-cask:herdr-app" = { os = "macos/arm64" }
"brew:felixkratz/formulae/borders" = { os = "macos" }
"brew:envchain" = { os = "macos" }
# …（Mac 固有の formula と cask が続く）
"brew-cask:nikitabobko/tap/aerospace" = { os = "macos" }
"brew-cask:zed" = { os = "macos" }
```

- mise は `brew` コマンドを使わない。formula を自分で取得して Homebrew の prefix の Cellar に置き、`<prefix>/bin` にリンクする。prefix は Linux が `/home/linuxbrew/.linuxbrew`、Apple Silicon の macOS が `/opt/homebrew`。
- Homebrew が使うのと同じ配置なので、Homebrew 本体が入ったマシンでも、同じ formula を導入済みとして扱う。
- zsh は conda-forge にもあるが、mise のツールは版の入ったパス（`installs/conda-zsh/<版>/...`）に入るので、更新のたびにログインシェル（`chsh`、`/etc/shells`）と WezTerm の `default_prog` がずれる。そのため、パスの変わらない Homebrew の formula（`/home/linuxbrew/.linuxbrew/bin/zsh`）にしている。Linux でも apt にしないのは、OS をまたいで同じ書き方にするため。
- `os` で OS と CPU を絞れる。Mac 固有の formula（borders、envchain、netcat、pinentry-mac、qemu。どれも conda-forge にも GitHub のバイナリにもない）と cask（aerospace、alt-tab、cmux、handy、keycastr、multipass、sbx、wireshark-app、zed）は `os = "macos"`、herdr-app の cask は Apple Silicon の macOS（`macos/arm64`）だけに入れる。
- tap の formula と cask は `<tap>/<名前>` で書く（`felixkratz/formulae/borders`、`nikitabobko/tap/aerospace`、`docker/tap/sbx`）。tap が標準の場所（`github.com/<名前>/homebrew-<tap>`）にあれば、`[bootstrap.brew.taps]` は要らない。

## PATH と実行ファイルの解決

`dot_zshenv.tmpl` は、すべての zsh で次の順に PATH を並べる。

1. `~/.local/share/mise/shims`
2. `~/.local/bin`（mise 本体、herdr-core など）
3. pnpm のグローバル
4. Homebrew の prefix の `bin` と `sbin`
5. もとの PATH

対話シェルでは、`dot_zshrc.tmpl` の `mise activate zsh` が、さらに前に各ツールのインストール先（`~/.local/share/mise/installs/<ツール>/<版>/...`）を足す。

| 起動のしかた | 使われるもの |
|---|---|
| 対話シェル | `mise activate` が足したインストール先。ディレクトリを移るたびに、そのプロジェクトの `mise.toml` に合わせて入れ替わる |
| 非対話のシェル、スクリプト、サービス（herdr-core など） | shims。shims は mise 本体を呼び、その場の設定から版を決めて実行する |
| Homebrew の formula（zsh など） | Homebrew の prefix の `bin` |

`mise activate zsh` と `starship init zsh` は、起動したときの実行ファイルの絶対パスをシェルに埋め込む。
そのため、ツールの版が変わって古い版が消えると、開いたままのシェルは古いパスを呼んでエラーになる。シェルを起動し直せば直る。

## ロックファイル

### 置き場所と symlink

```
~/.config/mise/mise.lock  ->  <chezmoi の source>/dot_config/mise/.mise.lock
                                <chezmoi の source>/dot_config/mise/.mise/locks/...（uv のロック）
```

- `symlink_mise.lock.tmpl` の中身は `{{ .chezmoi.sourceDir }}/dot_config/mise/.mise.lock` の1行。source の場所はマシンによって変わりうるので、テンプレートにしている。
- mise は symlink を保ったまま、symlink 先を書き換える。そのため `mise up` などの更新は直接 repo に入り、`git diff` で版とチェックサムの変化を見てコミットできる。
- uv のロックは、symlink 先（repo 側）からの相対パスで作られる。新しいPCでも symlink 経由で同じ場所から読まれる。
- 普通のファイルとして管理すると、更新のたびに `chezmoi re-add` が要り、忘れて `chezmoi apply` すると古いロックで上書きされる。ロックを管理しないと、マシンごとに、最初に入れたときの版とチェックサムを信じることになる。

### 設定

```toml
[settings]
lockfile = true
locked = true
locked_scopes = ["global"]
minimum_release_age = "7d"
```

| 設定 | 働き |
|---|---|
| `lockfile = true` | ロックファイルを作って使う |
| `locked = true` | ロックファイルにない URL からは入れない。チェックサムが合わなければ失敗する |
| `locked_scopes = ["global"]` | `locked` を、この dotfiles が管理するグローバルの設定にだけ効かせる |
| `minimum_release_age = "7d"` | 公開から7日経っていない版は選ばない |

- ロックファイルには、各ツールについて、Linux（x64、arm64、musl）、macOS（arm64、x64）、Windows（x64）のプラットフォームごとに URL と sha256 が記録される。別のOSのマシンでも、同じロックファイルで検証できる。GitHub のリリースは、artifact attestation で検証したことも記録される（`provenance = "github-attestations"`）。
- `locked_scopes` の既定値は `["global", "project", "system"]` で、プロジェクトの `mise.toml` にも `locked` が効く。その場合、ロックと合わないプロジェクトでツールを解決できず、警告が出た。プロジェクトの `mise.lock` は、mise がこれまでどおり自動で作って更新する。
- `locked = true` のため、ロックにないツールは `mise exec tool@version` でも一時的に入れられない。
- ロックには、ツールのオプション（rust の components や targets など）も記録される。設定のオプションがロックと一致しないと「ロックにない」と判定される。ロックは全マシンで共有するので、オプションにマシンごとに変わる値を書かない。以前は rust の targets にホストの target をテンプレートで埋めていて、Mac で rust が入らなかった。
- `mise lock --global --bump` は、ロック済みの版が公開から7日経っていなくても、その版を下げない。
- `[bootstrap.packages]` の formula はロックファイルに入らない。7日のルールが効くかも確かめていない。ロックと7日のルールの対象は `[tools]` だけと考える。

## 運用

### まとめて更新する

```sh
mise up                            # [tools] のツールを更新する。ロックファイルも更新される
mise bootstrap packages upgrade    # [bootstrap.packages] の formula を更新する
mise self-update                   # mise 本体を更新する
```

そのあと `dot_config/mise/.mise.lock` と `dot_config/mise/.mise/` の変更をコミットする。
範囲を指定したもの（`node = "26"` など）や版を固定したもの（apm）は、範囲の外には上がらない。範囲ごと上げるときは `mise up --bump`。
古い版は `mise prune` で消せる。

### ツールを足す

1. `dot_config/mise/config.toml.tmpl` の `[tools]` に足す。`mise use -g` は配置された `~/.config/mise/config.toml` を書き換えてテンプレートとずれるので、使わない。
2. `chezmoi apply ~/.config/mise/config.toml` で、設定だけを配置する。
3. `mise lock --global` で、ロックファイルに記録する。
4. `chezmoi apply` で bootstrap のスクリプトを走らせて入れる（`mise install` でもよい）。
5. 設定とロックファイルをコミットする。

### Homebrew の formula を足す・消す

- 足すときは、`config.toml.tmpl` の `[bootstrap.packages]` に `"brew:<名前>" = "latest"` を書いて `chezmoi apply` する。`mise bootstrap packages use` は配置された設定を書き換えるので使わない。
- 宣言していない formula は、`mise bootstrap packages prune` で消せる。宣言した formula の依存は残る。`--dry-run` で先に確かめる。

## 未確認のこと

- 新しいPCでの1行セットアップは、mise の導入から chezmoi の取得までしか試していない。
- macOS には当てていない。Homebrew 本体がないときに herdr-app の cask が入るかは確かめていない。
