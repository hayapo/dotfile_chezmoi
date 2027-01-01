#!/bin/sh
# Tests for the trust step of the agent-base kit: sh tests/test_agent_sandbox_kit.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)/dot_config/agent-sandbox
T=$(mktemp -d) && T=$(cd "$T" && pwd -P) || exit 1
trap 'rm -rf "$T"' EXIT
pass=0 fail=0
ok() { pass=$((pass + 1)); }
bad() { fail=$((fail + 1)); printf 'FAIL: %s\n' "$*"; }
jqdir=$(dirname "$(mise which jq 2>/dev/null || command -v jq)")
BASEPATH="/usr/bin:/bin:$jqdir"

spec="$here/kits/agent-base/spec.yaml.tmpl"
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

echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
