#!/bin/sh
# Tests for agent-sandbox: dry-run argv per OS, role/profile flags, available/setup without sbx.
set -u
here=$(cd "$(dirname "$0")" && pwd)
AS="$here/executable_agent-sandbox"
[ -f "$AS" ] || AS="$here/agent-sandbox"
T=$(mktemp -d) && T=$(cd "$T" && pwd -P) || exit 1
trap 'rm -rf "$T"' EXIT
fail=0
pass=0

ok() { pass=$((pass + 1)); }
bad() { fail=$((fail + 1)); printf 'FAIL: %s\n' "$*"; }
has() { case $out in *"$1"*) ok ;; *) bad "$name: missing [$1] in: $out" ;; esac; }
hasnt() { case $out in *"$1"*) bad "$name: unexpected [$1] in: $out" ;; *) ok ;; esac; }

# Fixtures: skills, kit source, fake sbx for both layouts. Fake sbx logs argv and the env it sees.
mkdir -p "$T/skills" "$T/kit" "$T/ws dir" "$T/unix/bin" "$T/win/Users/u/AppData/Local/DockerSandboxes/bin"
for s in yomiyasu modern-web-guidance herdr herdr-orchestration rex rex-orchestration chief-of-agents find-skills agent-sandbox; do
  mkdir -p "$T/skills/$s"
done
echo 'schemaVersion: "3"' > "$T/kit/spec.yaml"
for k in web-tools web-browser; do mkdir -p "$T/$k"; cp "$T/kit/spec.yaml" "$T/$k/"; done
fake='#!/bin/sh
[ "${1:-}" = ls ] && exit "${FAKE_LS_RC:-0}"
[ "${1:-}" = settings ] && { echo "${FAKE_SSH:-false}"; exit 0; }
printf "%s\n" "SBX_KIT_BUILDER=${SBX_KIT_BUILDER:-}" "WSLENV=${WSLENV:-}" "$@" > "$FAKE_LOG"'
printf '%s\n' "$fake" > "$T/unix/bin/sbx"
printf '%s\n' "$fake" > "$T/win/Users/u/AppData/Local/DockerSandboxes/bin/sbx.exe"
chmod +x "$T/unix/bin/sbx" "$T/win/Users/u/AppData/Local/DockerSandboxes/bin/sbx.exe"
sed -n 's/^PONYTAIL_REV=//p' "$AS" | while read -r rev; do mkdir -p "$T/cache/ponytail-$rev"; done  # never fetch
export AGENT_SANDBOX_CACHE_DIR="$T/cache" AGENT_SANDBOX_KIT_DIR="$T/kit" AGENT_SANDBOX_SKILLS_DIR="$T/skills" FAKE_LOG="$T/log"
WINBIN="$T/win/Users/u/AppData/Local/DockerSandboxes/bin"
# Ubuntu には OS 標準の jq がないので、jq の実体があるディレクトリだけを足す
jqdir=$(dirname "$(mise which jq 2>/dev/null || command -v jq)")
BASEPATH="/usr/bin:/bin:$jqdir"

run_as() { # OS PATHDIR ARGS...
  o=$1 p=$2; shift 2
  out=$(cd "$T/ws dir" && AGENT_SANDBOX_OS=$o PATH="$p:$BASEPATH" sh "$AS" "$@" 2>&1)
  rc=$?
}

CLAUDE_DIGEST=docker.io/sbx/claude@sha256:
CODEX_DIGEST=docker.io/sbx/codex@sha256:

if command -v wslpath >/dev/null 2>&1; then
  name="wsl claude"
  run_as wsl "$WINBIN" run claude --dry-run
  wsltrust=$(wslpath -w "$T/ws dir" | tr '\\' / | sed 's#^/##')
  has "sbx.exe 'run' '--kit-arg' 'trustDir=$wsltrust' '-e' 'AGENT_SANDBOX_TRUST_DIR_E=$wsltrust' '--static-mcp' 'none' '--kit' '"
  has "AppData\\Local\\agent-sandbox\\kits\\agent-base' '$CLAUDE_DIGEST"
  has "$(wslpath -w "$T/ws dir")' "
  has "$(wslpath -w "$T/skills/yomiyasu"):/home/agent/host/.claude/skills/yomiyasu:ro'"
  has "/home/agent/host/.claude/skills/modern-web-guidance:ro'"
  for s in herdr herdr-orchestration rex rex-orchestration chief-of-agents find-skills agent-sandbox; do hasnt "skills/$s:ro"; done
  has "'--' '--add-dir' '/home/agent/host' '--settings' '{\"enabledPlugins\":{\"ponytail@ponytail\":true}}'"
  [ ! -e "$T/win/Users/u/AppData/Local/agent-sandbox" ] && ok || bad "$name: dry-run copied the kit"

  name="wsl codex"
  run_as wsl "$WINBIN" run codex --dry-run
  has "'$CODEX_DIGEST"
  has ":/home/agent/.codex/skills/yomiyasu:ro'"
  hasnt "--add-dir"
  hasnt "ponytail@ponytail"

  name="wsl reviewer --ro --mount --name"
  run_as wsl "$WINBIN" run claude --dry-run --ro --profile review --name rev-1 --mount "$T/kit:/data:ro" -- "hello world"
  has "'--name' 'rev-1' '--kit-arg' 'trustDir=$wsltrust'"
  has "$(wslpath -w "$T/ws dir"):ro' "
  has "'$(wslpath -w "$T/kit"):/data:ro'"
  has "'hello world'"

  name="wsl relative --mount"
  run_as wsl "$WINBIN" run codex --dry-run --mount ../kit:/data
  has "'$(wslpath -w "$T/kit"):/data'"
  hasnt "playwright"

  name="wsl run copies kit and builds in sandbox"
  run_as wsl "$WINBIN" run codex -d
  log=$(cat "$T/log")
  cmp -s "$T/kit/spec.yaml" "$T/win/Users/u/AppData/Local/agent-sandbox/kits/agent-base/spec.yaml" && ok || bad "$name: kit not copied"
  out=$log
  has "SBX_KIT_BUILDER=sandbox"
  has "WSLENV=SBX_KIT_BUILDER"
  has "-d"
  grep -qx -- -- "$T/log" && bad "$name: agent args with --detach" || ok

  name="wsl setup copies kit"
  rm -rf "$T/win/Users/u/AppData/Local/agent-sandbox"
  run_as wsl "$WINBIN" setup
  [ "$rc" = 0 ] && [ -f "$T/win/Users/u/AppData/Local/agent-sandbox/kits/agent-base/spec.yaml" ] && ok || bad "$name: rc=$rc"
else
  echo "skip: WSL cases need wslpath"
fi

name="unix claude"
run_as unix "$T/unix/bin" run claude --dry-run
has "sbx 'run' '--kit-arg' 'trustDir=$T/ws dir' '-e' 'AGENT_SANDBOX_TRUST_DIR_E=$T/ws dir' '--static-mcp' 'none' '--kit' '$T/kit' '$CLAUDE_DIGEST"
has "'$T/ws dir' '$T/skills/modern-web-guidance:/home/agent/host/.claude/skills/modern-web-guidance:ro'"
hasnt "\\"
hasnt "skills/herdr:ro"

name="unix tester web profile"
run_as unix "$T/unix/bin" run codex --dry-run --profile web
has "'--kit' 'docker.io/sbx/playwright@sha256:"
has "'--kit' '$T/web-tools' '--kit' '$T/web-browser' '--kit-arg' 'web-browser.baseImage=$CODEX_DIGEST"
has "'$T/ws dir' "
hasnt "'$T/ws dir:ro'"

name="unix implementer dev profile"
run_as unix "$T/unix/bin" run codex --dry-run --profile dev
hasnt "playwright"

name="relative --mount resolves to absolute"
run_as unix "$T/unix/bin" run claude --dry-run --mount ../kit:/data:ro --mount ../kit/spec.yaml:/s.yaml
has "'$T/kit:/data:ro'"
has "'$T/kit/spec.yaml:/s.yaml'"

name="isolated run creates, allows, then attaches"
run_as unix "$T/unix/bin" run claude --dry-run --isolated --name w1 --allow-network a.example --allow-network b.example -w /x/y -- hello
out=$(printf '%s\n' "$out" | sed 's/ *$//')
has "sbx 'create' '--name' 'w1' '--skills' 'off' '--deny-network' 'github.com'"
has "'--static-mcp' 'none'"
has "/home/agent/host/ponytail:ro'
sbx 'policy' 'allow' 'network' '--sandbox' 'w1' 'a.example,b.example'
sbx 'run' '--name' 'w1' '-w' '/x/y' '--' "
has "'hello'"

name="isolated run without --dry-run calls sbx in that order"
cp "$T/unix/bin/sbx" "$T/sbx.keep"
printf '%s\n' '#!/bin/sh' '[ "$1" = settings ] && { echo false; exit; }' 'echo "$1 $2 $3" >> "$FAKE_LOG"' > "$T/unix/bin/sbx"
rm -f "$FAKE_LOG"
run_as unix "$T/unix/bin" run claude --isolated --name w1 --allow-network a.example -- hello
out=$(sed 's/ *$//' "$FAKE_LOG")
[ "$out" = "ls
create --name w1
policy allow network
run --name w1" ] && ok || bad "$name: $out"
mv "$T/sbx.keep" "$T/unix/bin/sbx"

name="isolated web run falls back to the runtime install when the browser kit fails to build"
cp "$T/unix/bin/sbx" "$T/sbx.keep"
printf '%s\n' '#!/bin/sh' '[ "$1" = settings ] && { echo false; exit; }' 'echo "$1 $2 $3" >> "$FAKE_LOG"' \
  'case "$1 $*" in "create "*web-browser*) exit 1 ;; esac' > "$T/unix/bin/sbx"
rm -f "$FAKE_LOG"
run_as unix "$T/unix/bin" run claude --isolated --name w1 --profile web -- hello
log=$(sed 's/ *$//' "$FAKE_LOG")
[ "$rc" = 0 ] && [ "$log" = "ls
create --name w1
create --name w1
run --name w1" ] && ok || bad "$name: rc=$rc $log"
has "Chromium"

name="isolated run without the browser kit does not retry a failed create"
printf '%s\n' '#!/bin/sh' '[ "$1" = settings ] && { echo false; exit; }' 'echo "$1 $2 $3" >> "$FAKE_LOG"' \
  '[ "$1" = create ] && exit 1; exit 0' > "$T/unix/bin/sbx"
rm -f "$FAKE_LOG"
run_as unix "$T/unix/bin" run claude --isolated --name w1 --profile dev -- hello
log=$(sed 's/ *$//' "$FAKE_LOG")
[ "$rc" != 0 ] && [ "$log" = "ls
create --name w1" ] && ok || bad "$name: rc=$rc $log"
mv "$T/sbx.keep" "$T/unix/bin/sbx"

name="MCP servers: only the named and registered ones"
run_as unix "$T/unix/bin" run claude --dry-run
has "'--static-mcp' 'none'"
run_as unix "$T/unix/bin" run claude --dry-run --mcp docs --mcp repo
has "'--static-mcp' 'docs,repo'"
cp "$T/unix/bin/sbx" "$T/sbx.keep"
printf '%s\n' '#!/bin/sh' 'case "$1 $2 $3" in "settings get ssh"*) echo false; exit ;; "settings get mcp"*) echo "$FAKE_LOCAL"; exit ;;' \
  '"mcp ls -q") echo docs; exit ;; esac' 'for a in "$@"; do printf "[%s]" "$a"; done >> "$FAKE_LOG"; echo >> "$FAKE_LOG"' > "$T/unix/bin/sbx"
rm -f "$FAKE_LOG"
run_as unix "$T/unix/bin" run claude --isolated --name w1 --mcp docs --mcp repo -d
grep -q '\[--static-mcp\]\[docs\]' "$FAKE_LOG" && ok || bad "$name: $(cat "$FAKE_LOG")"
has "repo is not registered"

name="mcp registers a listed server, its secret first"
export AGENT_SANDBOX_CONFIG="$T/mcp.json" FAKE_LOCAL=true
echo '{"mcp_servers":{"repo":{"url":"https://r.example/mcp","headers":["Authorization: Bearer ${token}","X-Read: true"]},"open":{"url":"https://o.example","login":false}}}' > "$T/mcp.json"
rm -f "$FAKE_LOG"; run_as unix "$T/unix/bin" mcp repo; run_as unix "$T/unix/bin" mcp open
[ "$(grep -v '^\[ls\]' "$FAKE_LOG")" = '[secret][set][mcp:repo:token]
[mcp][add][repo][--url][https://r.example/mcp][--header][Authorization: Bearer ${token}][--header][X-Read: true]
[mcp][add][open][--url][https://o.example][--skip-auth]' ] && ok || bad "$name: $(cat "$FAKE_LOG")"
run_as unix "$T/unix/bin" mcp other
[ "$rc" = 2 ] && ok || bad "$name: unlisted rc=$rc"
FAKE_LOCAL=false run_as unix "$T/unix/bin" mcp open
[ "$rc" = 2 ] && ok || bad "$name: hosted login rc=$rc"
unset AGENT_SANDBOX_CONFIG FAKE_LOCAL
mv "$T/sbx.keep" "$T/unix/bin/sbx"

name="gateway key reaches sbx on stdin only"
cp "$T/unix/bin/sbx" "$T/sbx.keep"
printf '%s\n' '#!/bin/sh' '[ "$1" = settings ] && { echo false; exit; }' 'echo "$*" >> "$FAKE_LOG"' \
  '[ "$1" != secret ] || cat > "$FAKE_LOG.key"' > "$T/unix/bin/sbx"
rm -f "$FAKE_LOG"
export LITELLM_API_KEY=real-canary
run_as unix "$T/unix/bin" run claude --isolated --name w1 --gateway https://gw.example/v1 -- hello
unset LITELLM_API_KEY
[ "$(cat "$FAKE_LOG.key")" = real-canary ] && ! grep -q real-canary "$FAKE_LOG" && ok || bad "$name: key"
ph=$(sed -n 's/.*--placeholder \(sk-sbx-[0-9a-f]*\) .*/\1/p' "$FAKE_LOG")
[ ${#ph} = 39 ] && grep -q "^create .*--deny-network api.anthropic.com" "$FAKE_LOG" && grep -q "^create .*ANTHROPIC_AUTH_TOKEN=$ph" "$FAKE_LOG" &&
  grep -q "^secret set-custom --sandbox w1 --host gw.example " "$FAKE_LOG" &&
  grep -q "^policy allow network --sandbox w1 gw.example" "$FAKE_LOG" && ok || bad "$name: $(cat "$FAKE_LOG")"
mv "$T/sbx.keep" "$T/unix/bin/sbx"
for u in http://gw.example https://u@gw.example https://gw.example:8443; do
  run_as unix "$T/unix/bin" run claude --dry-run --isolated --name w1 --gateway "$u"
  [ "$rc" = 2 ] && ok || bad "$name: $u rc=$rc"
done

name="isolated detached run only creates"
run_as unix "$T/unix/bin" run claude --dry-run --isolated --name w1 -d
hasnt "'-d'"
hasnt "sbx 'run'"

name="isolated needs a name; hosts need isolated"
run_as unix "$T/unix/bin" run claude --dry-run --isolated
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"
run_as unix "$T/unix/bin" run claude --dry-run --allow-network a.example
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"

name="SSH agent forwarding stops a run"
rm -f "$FAKE_LOG"
export FAKE_SSH=true
run_as unix "$T/unix/bin" run claude -d
[ "$rc" = 2 ] && [ ! -e "$FAKE_LOG" ] && ok || bad "$name: rc=$rc"
has "SSH agent forwarding is on"
unset FAKE_SSH
run_as unix "$T/unix/bin" ready
[ "$rc" = 0 ] && ok || bad "$name: ready rc=$rc"

name="missing --mount path"
run_as unix "$T/unix/bin" run claude --dry-run --mount "$T/nope:/data"
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"
has "host path does not exist: $T/nope"
hasnt "sbx 'run'"

name="positional before -- is rejected"
run_as unix "$T/unix/bin" run claude --dry-run extra/path
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"
has "unexpected argument: extra/path"

name="sbx option values pass through"
run_as unix "$T/unix/bin" run codex --dry-run -e K=V --memory 8g -- --model x
has "'-e' 'K=V' '--memory' '8g' '--static-mcp' 'none' '--kit'"
has "'--' '--model' 'x'"

# Trust: claude gets --kit-arg trustDir=<cwd in claude's key form>; codex gets none.
name="unix claude trust"
run_as unix "$T/unix/bin" run claude --dry-run
has "'--kit-arg' 'trustDir=$T/ws dir' '-e' 'AGENT_SANDBOX_TRUST_DIR_E=$T/ws dir' '--static-mcp' 'none' '--kit'"
hasnt "trustDirReal"
name="unix claude -w absolute"
run_as unix "$T/unix/bin" run claude --dry-run -w /x/y
has "'-w' '/x/y'"
has "'--kit-arg' 'trustDir=/x/y'"
name="unix claude --workdir relative"
run_as unix "$T/unix/bin" run claude --dry-run --workdir sub/dir
has "'trustDir=$T/ws dir/sub/dir'"
name="unix -w . is the workspace"
run_as unix "$T/unix/bin" run claude --dry-run -w .
has "'trustDir=$T/ws dir'"
name="unix -w a/./b drops dot segments"
run_as unix "$T/unix/bin" run claude --dry-run -w ./a/./b/
has "'trustDir=$T/ws dir/a/b'"
name="unix symlinked cwd trusts the real path"
ln -s "$T/ws dir" "$T/link"
out=$(cd "$T/link" && AGENT_SANDBOX_OS=unix PATH="$T/unix/bin:$BASEPATH" sh "$AS" run claude --dry-run 2>&1)
has "'trustDir=$T/link' '-e' 'AGENT_SANDBOX_TRUST_DIR_E=$T/link'"
has "'--kit-arg' 'trustDirReal=$(cd "$T/ws dir" && pwd -P)' '-e' 'AGENT_SANDBOX_TRUST_DIR_REAL_E=$(cd "$T/ws dir" && pwd -P)'"
name="unix symlinked absolute -w trusts logical and real"
mkdir -p "$T/ws dir/sub"
run_as unix "$T/unix/bin" run claude --dry-run -w "$T/link/sub"
has "'trustDir=$T/link/sub'"
has "'trustDirReal=$(cd "$T/ws dir/sub" && pwd -P)'"
name="unix symlinked relative -w trusts logical and real"
out=$(cd "$T/link" && AGENT_SANDBOX_OS=unix PATH="$T/unix/bin:$BASEPATH" sh "$AS" run claude --dry-run -w sub 2>&1)
has "'trustDir=$T/link/sub'"
has "'trustDirReal=$(cd "$T/ws dir" && pwd -P)/sub'"
name="unix no symlink: no real arg"
run_as unix "$T/unix/bin" run claude --dry-run
hasnt "trustDirReal"
name="unix absolute -w with .. trusts nothing"
run_as unix "$T/unix/bin" run claude --dry-run -w "$T/ws dir/../x"
hasnt "trustDir"
name="unix claude -w relative with .. is not trusted"
run_as unix "$T/unix/bin" run claude --dry-run -w ../x
hasnt "trustDir"
name="unix claude -w / is not trusted"
run_as unix "$T/unix/bin" run claude --dry-run -w /
hasnt "trustDir"
name="unix codex has no trust arg"
run_as unix "$T/unix/bin" run codex --dry-run
hasnt "trustDir"
name="unix mount path is never trusted"
run_as unix "$T/unix/bin" run claude --dry-run --mount ../kit:/data
has "'trustDir=$T/ws dir'"
hasnt "trustDir=$T/kit"
mkdir -p "$T/ws'q"
name="unix quote in cwd survives"
out=$(cd "$T/ws'q" && AGENT_SANDBOX_OS=unix PATH="$T/unix/bin:$BASEPATH" sh "$AS" run claude --dry-run 2>&1)
has "trustDir=$T/ws'\\''q'"

# WSL form with a fake wslpath (\\wsl.localhost\... -> /wsl.localhost/...).
mkdir -p "$T/fakewsl"
printf '%s\n' '#!/bin/sh' '[ "$1" = -w ] && shift' 'printf "%s\n" "\\\\wsl.localhost\\Ubuntu$(printf %s "$1" | tr / "\\\\")"' > "$T/fakewsl/wslpath"
chmod +x "$T/fakewsl/wslpath"
name="wsl claude trust single slash"
run_as wsl "$T/fakewsl:$WINBIN" run claude --dry-run
has "'trustDir=/wsl.localhost/Ubuntu$T/ws dir'"
name="wsl -w passes exactly"
run_as wsl "$T/fakewsl:$WINBIN" run claude --dry-run -w /wsl.localhost/x/y
has "'trustDir=/wsl.localhost/x/y'"
name="wsl relative -w joins the workspace"
run_as wsl "$T/fakewsl:$WINBIN" run claude --dry-run -w sub
has "'trustDir=/wsl.localhost/Ubuntu$T/ws dir/sub'"
name="wsl -w . is the workspace"
run_as wsl "$T/fakewsl:$WINBIN" run claude --dry-run -w .
has "'trustDir=/wsl.localhost/Ubuntu$T/ws dir'"
name="wsl codex has no trust arg"
run_as wsl "$T/fakewsl:$WINBIN" run codex --dry-run
hasnt "trustDir"

# Kit install snippet: extract the command from the rendered spec and run it against a fake HOME.
spec="$here/../kits/agent-base/spec.yaml.tmpl"
if [ -f "$spec" ]; then
  mkdir -p "$T/ins/bin"
  printf '#!/bin/sh\nexit 0\n' > "$T/ins/bin/claude"; chmod +x "$T/ins/bin/claude"
  # Only the trust step is run (the rest writes under /home/agent); its path is redirected to $HOME,
  # and the PID 1 environ fallback to a per-case fake file, so a real sandbox's PID 1 cannot leak in.
  unset AGENT_SANDBOX_TRUST_DIR AGENT_SANDBOX_TRUST_DIR_E AGENT_SANDBOX_TRUST_DIR_REAL AGENT_SANDBOX_TRUST_DIR_REAL_E
  sed -n '/# Trust only the directories/,/# end trust/p' "$spec" > "$T/ins/raw.sh"
  sed "s/^              //; s#/home/agent#\$HOME#g; s#/proc/1/environ#$T/ins/environ#g" "$T/ins/raw.sh" > "$T/ins/install.sh"
  grep -q '/proc/1/environ' "$T/ins/raw.sh" && grep -q 'projects\[\$p\]' "$T/ins/install.sh" && ! grep -q '/home/agent\|/proc/1' "$T/ins/install.sh" && ok || bad "trust snippet extraction"
  clean() { [ -z "$(ls -A "$H" | grep -vxE '\.claude\.json|\.claude|\.cache')" ]; }
  mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
  ins() { # TRUST...: run install with env TRUST in a fresh fake HOME; HOME stays in $H
    H="$T/ins/home"; rm -rf "$H"; mkdir -p "$H"
    [ -n "${PRE:-}" ] && printf '%s' "$PRE" > "$H/.claude.json"
    : > "$T/ins/environ"
    (HOME=$H PATH="$T/ins/bin:$BASEPATH" AGENT_SANDBOX_TRUST_DIR="$1" sh -e "$T/ins/install.sh" >/dev/null 2>&1); irc=$?
  }
  runins() { # VAR=VALUE...: run the snippet in $H with the given env; PROC1 is the fake PID 1 environ (%b, \0-separated)
    printf '%b' "${PROC1:-}" > "$T/ins/environ"
    (cd "$T" && env HOME="$H" PATH="$T/ins/bin:$BASEPATH" "$@" sh -e "$T/ins/install.sh" >/dev/null 2>&1); irc=$?
  }
  realsum=$(sha256sum "$HOME/.claude.json" 2>/dev/null)
  name="install adds trust key"
  PRE='{"hasCompletedOnboarding":true,"projects":{"//wsl.localhost/a":{"hasTrustDialogAccepted":true,"k":1}}}' ins /wsl.localhost/b/c
  jq -e '.projects["/wsl.localhost/b/c"].hasTrustDialogAccepted == true and .hasCompletedOnboarding == true and .projects["//wsl.localhost/a"].k == 1' "$H/.claude.json" >/dev/null && ok || bad "$name: $(cat "$H/.claude.json" 2>&1)"
  jq -e '.projects | has("/") | not' "$H/.claude.json" >/dev/null && ok || bad "$name: / created"
  [ "$(mode "$H/.claude.json")" = 600 ] && ok || bad "$name: mode $(mode "$H/.claude.json")"
  [ "$irc" = 0 ] && ok || bad "$name: rc=$irc"
  name="install is idempotent"
  before=$(sha256sum "$H/.claude.json")
  (HOME=$H PATH="$T/ins/bin:$BASEPATH" AGENT_SANDBOX_TRUST_DIR=/wsl.localhost/b/c sh -e "$T/ins/install.sh" >/dev/null 2>&1)
  [ "$before" = "$(sha256sum "$H/.claude.json")" ] && ok || bad "$name: changed"
  clean && ok || bad "$name: stray files: $(ls -A "$H")"
  name="install creates missing file"
  PRE= ins /x/y
  jq -e '.projects["/x/y"].hasTrustDialogAccepted == true' "$H/.claude.json" >/dev/null && ok || bad "$name"
  name="install leaves corrupt JSON untouched"
  PRE='{not json' ins /x/y
  [ "$irc" = 0 ] && [ "$(cat "$H/.claude.json")" = '{not json' ] && ok || bad "$name: rc=$irc"
  clean && ok || bad "$name: stray files: $(ls -A "$H")"
  for v in "" / relative/path; do
    name="install ignores [$v]"
    PRE='{"projects":{}}' ins "$v"
    [ "$irc" = 0 ] && [ "$(cat "$H/.claude.json")" = '{"projects":{}}' ] && ok || bad "$name: $(cat "$H/.claude.json")"
  done
  name="install trusts both logical and real, logs the source"
  H="$T/ins/home"; rm -rf "$H"; mkdir -p "$H"
  runins AGENT_SANDBOX_TRUST_DIR=/a/link AGENT_SANDBOX_TRUST_DIR_REAL=/a/real
  jq -e '.projects["/a/link"].hasTrustDialogAccepted and .projects["/a/real"].hasTrustDialogAccepted and (.projects | length == 2)' "$H/.claude.json" >/dev/null && ok || bad "$name: $(cat "$H/.claude.json")"
  grep -q 'AGENT_SANDBOX_TRUST_DIR src=kit key=/a/link$' "$H/.cache/agent-sandbox-trust.log" && grep -q 'AGENT_SANDBOX_TRUST_DIR_REAL src=kit key=/a/real$' "$H/.cache/agent-sandbox-trust.log" && ok || bad "$name: log: $(cat "$H/.cache/agent-sandbox-trust.log")"
  [ "$(mode "$H/.cache/agent-sandbox-trust.log")" = 600 ] && ok || bad "$name: log mode"
  name="install falls back to the -e variables and logs src=e"
  H="$T/ins/home"; rm -rf "$H"; mkdir -p "$H"
  runins AGENT_SANDBOX_TRUST_DIR_E=/e/one AGENT_SANDBOX_TRUST_DIR_REAL_E=/e/two
  jq -e '.projects["/e/one"].hasTrustDialogAccepted and .projects["/e/two"].hasTrustDialogAccepted' "$H/.claude.json" >/dev/null && ok || bad "$name: $(cat "$H/.claude.json")"
  grep -q 'src=e key=/e/one$' "$H/.cache/agent-sandbox-trust.log" && ok || bad "$name: log"
  name="install falls back to PID 1 environ and logs src=proc1-kit/proc1-e"
  H="$T/ins/home"; rm -rf "$H"; mkdir -p "$H"
  PROC1='AGENT_SANDBOX_TRUST_DIR=/p/one\0AGENT_SANDBOX_TRUST_DIR_REAL_E=/p/two\0' runins
  unset PROC1 # a POSIX sh keeps an assignment made before a function call
  jq -e '.projects | keys == ["/p/one", "/p/two"]' "$H/.claude.json" >/dev/null && ok || bad "$name: $(cat "$H/.claude.json")"
  grep -q 'AGENT_SANDBOX_TRUST_DIR src=proc1-kit key=/p/one$' "$H/.cache/agent-sandbox-trust.log" && grep -q 'AGENT_SANDBOX_TRUST_DIR_REAL src=proc1-e key=/p/two$' "$H/.cache/agent-sandbox-trust.log" && ok || bad "$name: log: $(cat "$H/.cache/agent-sandbox-trust.log")"
  name="install: kit value wins over -e value"
  H="$T/ins/home"; rm -rf "$H"; mkdir -p "$H"
  runins AGENT_SANDBOX_TRUST_DIR=/k/one AGENT_SANDBOX_TRUST_DIR_E=/e/one
  jq -e '.projects | keys == ["/k/one"]' "$H/.claude.json" >/dev/null && ok || bad "$name: $(cat "$H/.claude.json")"
  name="install ignores .. values and logs nothing trusted"
  H="$T/ins/home"; rm -rf "$H"; mkdir -p "$H"
  runins AGENT_SANDBOX_TRUST_DIR=/a/../b
  [ ! -e "$H/.claude.json" ] || jq -e '.projects | length == 0' "$H/.claude.json" >/dev/null && ok || bad "$name: $(cat "$H/.claude.json")"
  [ "$realsum" = "$(sha256sum "$HOME/.claude.json" 2>/dev/null)" ] && ok || bad "real ~/.claude.json changed"
else
  bad "kit spec template missing: $spec"
fi

name="bad profile"
run_as unix "$T/unix/bin" run claude --dry-run --profile root
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"

name="bad agent"
run_as unix "$T/unix/bin" run bash --dry-run
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"

name="missing option value"
run_as unix "$T/unix/bin" run claude --name
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"

name="available with sbx"
run_as unix "$T/unix/bin" available
[ "$rc" = 0 ] && ok || bad "$name: rc=$rc"

name="available when sbx ls fails"
export FAKE_LS_RC=1
run_as unix "$T/unix/bin" available
unset FAKE_LS_RC
[ "$rc" = 1 ] && ok || bad "$name: rc=$rc"

name="ls with sbx"
run_as unix "$T/unix/bin" ls
[ "$rc" = 0 ] && ok || bad "$name: rc=$rc out=$out"

name="ls without sbx fails"
run_as unix "$T/none" ls
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"

name="rm passes names with --force"
rm -f "$FAKE_LOG"
run_as unix "$T/unix/bin" rm orch-a orch-b
out=$(cat "$FAKE_LOG" 2>/dev/null)
has "rm
--force
orch-a
orch-b"

name="rm without names"
run_as unix "$T/unix/bin" rm
[ "$rc" = 2 ] && ok || bad "$name: rc=$rc"

for o in unix wsl; do
  name="available without sbx ($o)"
  run_as $o "$T/none" available
  [ "$rc" = 1 ] && ok || bad "$name: rc=$rc"
  name="setup without sbx is a no-op ($o)"
  rm -rf "$T/win/Users/u/AppData/Local/agent-sandbox"
  run_as $o "$T/none" setup
  [ "$rc" = 0 ] && [ -z "$out" ] && [ ! -e "$T/win/Users/u/AppData/Local/agent-sandbox" ] && ok || bad "$name: rc=$rc out=$out"
done

echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
