#!/bin/sh
# Tests for agent-sandbox: dry-run argv per OS, role/profile flags, available/setup without sbx.
set -u
here=$(cd "$(dirname "$0")" && pwd)
AS="$here/executable_agent-sandbox"
[ -f "$AS" ] || AS="$here/agent-sandbox"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
pass=0

ok() { pass=$((pass + 1)); }
bad() { fail=$((fail + 1)); printf 'FAIL: %s\n' "$*"; }
has() { case $out in *"$1"*) ok ;; *) bad "$name: missing [$1] in: $out" ;; esac; }
hasnt() { case $out in *"$1"*) bad "$name: unexpected [$1] in: $out" ;; *) ok ;; esac; }

# Fixtures: skills, kit source, fake sbx for both layouts. Fake sbx logs argv and the env it sees.
mkdir -p "$T/skills" "$T/kit" "$T/ws dir" "$T/unix/bin" "$T/win/Users/u/AppData/Local/DockerSandboxes/bin"
for s in yomiyasu modern-web-guidance herdr herdr-orchestration chief-of-agents find-skills agent-sandbox; do
  mkdir -p "$T/skills/$s"
done
echo 'schemaVersion: "3"' > "$T/kit/spec.yaml"
fake='#!/bin/sh
[ "${1:-}" = ls ] && exit "${FAKE_LS_RC:-0}"
printf "%s\n" "SBX_KIT_BUILDER=${SBX_KIT_BUILDER:-}" "WSLENV=${WSLENV:-}" "$@" > "$FAKE_LOG"'
printf '%s\n' "$fake" > "$T/unix/bin/sbx"
printf '%s\n' "$fake" > "$T/win/Users/u/AppData/Local/DockerSandboxes/bin/sbx.exe"
chmod +x "$T/unix/bin/sbx" "$T/win/Users/u/AppData/Local/DockerSandboxes/bin/sbx.exe"
export AGENT_SANDBOX_KIT_DIR="$T/kit" AGENT_SANDBOX_SKILLS_DIR="$T/skills" FAKE_LOG="$T/log"
WINBIN="$T/win/Users/u/AppData/Local/DockerSandboxes/bin"
BASEPATH=/usr/bin:/bin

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
  has "sbx.exe 'run' '--kit' '"
  has "AppData\\Local\\agent-sandbox\\kits\\agent-base' '$CLAUDE_DIGEST"
  has "$(wslpath -w "$T/ws dir")' "
  has "$(wslpath -w "$T/skills/yomiyasu"):/home/agent/host/.claude/skills/yomiyasu:ro'"
  has "/home/agent/host/.claude/skills/modern-web-guidance:ro'"
  for s in herdr herdr-orchestration chief-of-agents find-skills agent-sandbox; do hasnt "skills/$s:ro"; done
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
  has "'--name' 'rev-1' '--kit'"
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
has "sbx 'run' '--kit' '$T/kit' '$CLAUDE_DIGEST"
has "'$T/ws dir' '$T/skills/modern-web-guidance:/home/agent/host/.claude/skills/modern-web-guidance:ro'"
hasnt "\\"
hasnt "skills/herdr:ro"

name="unix tester web profile"
run_as unix "$T/unix/bin" run codex --dry-run --profile web
has "'--kit' 'docker.io/sbx/playwright@sha256:"
has "'$T/ws dir' "
hasnt "'$T/ws dir:ro'"

name="unix implementer dev profile"
run_as unix "$T/unix/bin" run codex --dry-run --profile dev
hasnt "playwright"

name="relative --mount resolves to absolute"
run_as unix "$T/unix/bin" run claude --dry-run --mount ../kit:/data:ro --mount ../kit/spec.yaml:/s.yaml
has "'$T/kit:/data:ro'"
has "'$T/kit/spec.yaml:/s.yaml'"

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
has "'-e' 'K=V' '--memory' '8g' '--kit'"
has "'--' '--model' 'x'"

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
