#!/bin/sh
# Tests for current-app.sh: sh test_current_app.sh
here=$(cd "$(dirname "$0")" && pwd)
bin=$(mktemp -d "${TMPDIR:-/tmp}/current-app.XXXXXX") || exit 1
trap 'rm -rf "$bin"' EXIT
# A process tree given as "pid ppid command" lines; any unknown pid (the script itself) is a child of 100.
cat > "$bin/ps" <<'P'
#!/bin/sh
pid=$4
line=$(printf '%s\n' "$TREE" | grep "^$pid ") || line="$pid 100 sh"
set -- "$2" $line
[ "$1" = ppid= ] && echo "$3" || { shift 3; echo "$*"; }
P
chmod +x "$bin/ps"
pass=0 fail=0
check() { # WANT ENV...
  want=$1; shift
  got=$(env -i PATH="$bin:$PATH" "$@" sh "$here/executable_current-app.sh" 2>/dev/null) || got=refused
  if [ "$got" = "$want" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); echo "FAIL want '$want' got '$got': $*"; fi
}
rex='REX_BLOCK=block:1' hc='HC_TERMINAL_ID=t7' tui='HERDR_ENV=1'
check 'rex block:1' "$rex"
check 'hc-herdr-app t7' "$hc"
check 'herdr-tui p3' "$tui" HERDR_PANE_ID=p3
check refused A=1
check refused HERDR_PANE_ID=p3
check refused HC_TERMINAL_ID=wsl/t7
# Nested apps: the nearest server decides.
check 'rex block:1' "$rex" "$hc" 'TREE=100 90 /A/Rex Server.app/Contents/MacOS/rex
90 1 /usr/local/bin/herdr-core'
check 'hc-herdr-app t7' "$rex" "$hc" 'TREE=100 90 /usr/local/bin/herdr-core
90 1 /A/Rex Server.app/Contents/MacOS/rex'
check 'herdr-tui p3' "$rex" "$tui" HERDR_PANE_ID=p3 'TREE=100 90 /bin/herdr
90 1 /A/rex'
check refused "$rex" "$hc" 'TREE=100 1 /bin/zsh'
# The nearest server's own variable is missing, so the others are inherited ones.
check refused "$rex" "$hc" 'TREE=100 1 /bin/herdr'
# Codex's shared daemon.
check refused "$rex" CODEX_THREAD_ID=x
check refused "$hc" CODEX_THREAD_ID=x
check 'hc-herdr-app t7' "$hc" CODEX_THREAD_ID=x AGENT_ORCH_CODEX_LOCAL=1
check 'hc-herdr-app t7' "$hc" CODEX_THREAD_ID=x CLAUDECODE=1
echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
