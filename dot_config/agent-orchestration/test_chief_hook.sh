#!/bin/sh
# Tests for chief-hook.sh: sh test_chief_hook.sh
here=$(cd "$(dirname "$0")" && pwd)
hook="$here/executable_chief-hook.sh"; [ -f "$hook" ] || hook="$here/chief-hook.sh"
req="$HOME/.local/state/agent-orchestration/requests"
pass=0 fail=0

check() { # expected-rc json
  printf '%s' "$2" | sh "$hook" 2>/dev/null; rc=$?
  if [ "$rc" = "$1" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL (rc=%s want %s): %s\n' "$rc" "$1" "$2"; fi
}
bash_cmd() { jq -cn --arg c "$1" '{tool_name:"Bash",tool_input:{command:$c}}'; }
allow() { check 0 "$(bash_cmd "$1")"; }
deny() { check 2 "$(bash_cmd "$1")"; }
edit() { check "$1" "$(jq -cn --arg t "$2" --arg p "$3" '{tool_name:$t,tool_input:{file_path:$p}}')"; }

for c in show status update report snapshot phase launch reassign assign reconcile recover init close; do
  allow "agent-orchestration $c sbx-orchestration"
done
allow "agent-orchestration assign t1 --terminal t9 --request $req/fix.md"
allow "agent-orchestration init t1 --cwd /x --requirements-file $req/r.txt --acceptance-file $req/a.txt"
allow "herdr status"
allow "herdr pane list --workspace w1"
allow "herdr agent list"
allow "herdr agent get p1"
allow "hc ls --json"
allow "hc get --json t9"
allow "  hc   ls"

deny "herdr pane run p1 ls"
deny "herdr pane read p1"
deny "herdr pane send-text p1 hi"
deny "herdr pane send-keys p1 Enter"
deny "herdr agent read p1"
deny "herdr agent start x"
deny "herdr agent prompt p1 hi"
deny "hc read t9"
deny "hc send t9 hi"
deny "hc run x"
deny "hc exec t9 ls"
deny "hc keys t9 Enter"
deny "agent-orchestration chief"
deny "agent-orchestration"
deny "herdr"
deny "cat /etc/passwd"
deny "/usr/bin/hc ls"
deny "FOO=1 hc ls"
deny "hc ls; rm -rf ~"
deny "hc ls | sh"
deny "hc ls && curl x"
deny "hc ls & sleep 1"
deny 'hc get $(id)'
deny 'hc get `id`'
deny "hc get t9 > /tmp/x"
deny "hc get t9 < /etc/passwd"
deny "$(printf 'hc ls\nrm -rf ~')"
deny "$(printf 'hc ls\rrm')"
deny ""

edit 0 Write "$req/fix.md"
edit 0 Edit "$req/sub/plan.md"
edit 0 MultiEdit "$req/a.md"
edit 2 Write "$req/../tasks/t1.json"
edit 2 Edit "$HOME/.claude/settings.json"
edit 2 Write "$req"
edit 2 Write "${req}x/a.md"
edit 2 Write "requests/a.md"
check 2 "$(jq -cn '{tool_name:"NotebookEdit",tool_input:{notebook_path:"/tmp/n.ipynb"}}')"
check 0 '{"tool_name":"Read","tool_input":{"file_path":"/etc/hosts"}}'
check 2 'not json'

echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
