#!/bin/sh
# Tests for chief-hook.sh: sh test_chief_hook.sh
here=$(cd "$(dirname "$0")" && pwd)
hook="$here/executable_chief-hook.sh"; [ -f "$hook" ] || hook="$here/chief-hook.sh"
req="$HOME/.local/state/agent-orchestration/requests"
pass=0 fail=0
# Ubuntu には OS 標準の jq がないので、jq の実体があるディレクトリだけを足す
jqdir=$(dirname "$(mise which jq 2>/dev/null || command -v jq)")

check() { # expected-rc json
  printf '%s' "$2" | sh "$hook" 2>/dev/null; rc=$?
  if [ "$rc" = "$1" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL (rc=%s want %s): %s\n' "$rc" "$1" "$2"; fi
}
bash_cmd() { jq -cn --arg c "$1" '{tool_name:"Bash",tool_input:{command:$c}}'; }
allow() { check 0 "$(bash_cmd "$1")"; }
deny() { check 2 "$(bash_cmd "$1")"; }
edit() { check "$1" "$(jq -cn --arg t "$2" --arg p "$3" '{tool_name:$t,tool_input:{file_path:$p}}')"; }

for c in show status update report snapshot phase launch reassign assign reconcile recover init close patch-check apply git-status commit push; do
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

deny "git status"
deny "git push"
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
deny "rex block ls"
deny "rex send-key enter"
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
edit 0 Write "$HOME/.claude/plans/a.md"
edit 0 Edit "$HOME/.claude/plans/a.md"
edit 2 Write "$HOME/.claude/plans/../settings.json"
edit 2 Write "$HOME/.claude/plans"
edit 2 Write "$HOME/.claude/plansx/a.md"

# yomiyasu scripts and chief drafts, for the real HOME and a fake one.
yomiyasu_cases() {
  ys="$HOME/.agents/skills/yomiyasu/scripts"; ch="$HOME/.local/state/agent-orchestration/chief/projects/work/a"
  export AGENT_ORCH_PROJECT_CWD=/work/a
  allow "/usr/bin/python3 $ys/yomiyasu_check.py run --source drafts/a.md --final drafts/b.md"
  allow "/usr/bin/python3 $ys/yomiyasu_check.py verify --final drafts/b.md"
  allow "/usr/bin/python3 $ys/yomiyasu_lint.py drafts/b.md"
  deny "python3 $ys/yomiyasu_lint.py drafts/b.md"
  deny "/usr/bin/python3 $HOME/.agents/skills/other/scripts/yomiyasu_check.py run"
  deny "/usr/bin/python3 $ys/yomiyasu_diff.py x"
  deny "/usr/bin/python3 $ys/../x.py"
  deny "/usr/bin/python3 /home/other/.agents/skills/yomiyasu/scripts/yomiyasu_check.py run"
  deny "/usr/bin/python3 .agents/skills/yomiyasu/scripts/yomiyasu_check.py run"
  deny "/usr/bin/python3 yomiyasu_check.py run"
  deny "/usr/bin/python3"
  deny "/usr/bin/python3 -c 1"
  deny "python $ys/yomiyasu_check.py run"
  deny "sh $ys/yomiyasu_check.py run"
  deny "/usr/bin/python3 $ys/yomiyasu_check.py run; id"
  deny "/usr/bin/python3 $ys/yomiyasu_check.py run | sh"
  deny "/usr/bin/python3 $ys/yomiyasu_check.py run > f"
  deny "/usr/bin/python3 $ys/yomiyasu_check.py run \$(id)"
  deny "$(printf '/usr/bin/python3 %s/yomiyasu_check.py run\nid' "$ys")"
  deny "/usr/bin/python3 $ys/yomiyasu_check.py run <<EOF"
  allow "/usr/bin/python3 $ys/yomiyasu_check.py run --final drafts/b.md --source drafts/a.md --json"
  allow "/usr/bin/python3 $ys/yomiyasu_check.py run --final drafts/words.md --stance x"
  for o in --words --word --wor --state-dir --state --sta; do
    deny "/usr/bin/python3 $ys/yomiyasu_check.py run --final drafts/b.md $o /tmp/x"
    deny "/usr/bin/python3 $ys/yomiyasu_check.py run --final drafts/b.md $o=/tmp/x"
    deny "/usr/bin/python3 $ys/yomiyasu_lint.py drafts/b.md $o /tmp/x"
  done
  deny "/usr/bin/python3 $ys/yomiyasu_check.py verify --final drafts/b.md --state-dir=/tmp/x"
  c="/usr/bin/python3 $ys/yomiyasu_check.py run --final drafts/b.md"
  deny "$c --wo'rds' x"
  deny "$c --w\\ords x"
  deny "$c --state-d\"ir\" x"
  deny "$c --{words,x} y"
  deny "$c --word* y"
  deny "$c --wor?s y"
  deny "$c --[w]ords y"
  deny "$c --state-dir=~/x"
  deny "$c ~/x"
  deny "$c !x"
  deny "$c --stance 立場"
  deny "$c --stance=立場"
  deny "$c --stance=報告"
  deny "$c --stance=勧め2"
  deny "$c --stance=勧め勧め"
  deny "$c --stance=勧め額"
  deny "$c --stance 勧め額"
  deny "$c --stance='勧め'"
  deny "$c --stance=\"勧め\""
  deny "$c --stance '勧め'"
  deny "$c --stance=勧\め"
  deny "$c 勧め"
  deny "$c --reader 専門家"
  deny "$c --doc-type 手順書"
  for sv in 勧め 決まり 説明; do
    allow "$c --stance=$sv"
    allow "$c --stance $sv --json"
    allow "$c --source drafts/a.md --stance=$sv --doc-type manual --reader general"
  done
  deny "$c --stance=勧め --words x"
  deny "$c --stance 勧め --state-dir=/x"
  deny "$c 'a b'"
  deny "$c --source drafts/a.md#x y"
  allow "$c --source drafts/a.md --material drafts/m.md --stance=neutral --doc-type report --reader team --fact-gaps --json --no-record --fail-on warn --timeout 30 --run-id r-1_2.3"
  allow "  $c  --json  "
  edit 0 Write "$ch/drafts/x.md"
  edit 0 Edit "$ch/drafts/sub/x.md"
  edit 2 Write "$ch/x.md"
  edit 2 Write "$ch/drafts/../x"
  edit 2 Write "$ch/.yomiyasu/x"
  edit 2 Write "$ch/draftsx/a"
  edit 2 Write "$ch/drafts"
  edit 2 Write "${ch%a}b/drafts/x.md"
}
yomiyasu_cases
real_home=$HOME
fh=$(mktemp -d); HOME=$fh; req="$HOME/.local/state/agent-orchestration/requests"
yomiyasu_cases
HOME=$real_home; req="$HOME/.local/state/agent-orchestration/requests"; rm -rf "$fh"

# Rendered chief-settings: substitute the only template action, then check content.
tpl="$here/chief-settings.json.tmpl"
if [ -f "$tpl" ]; then
  rendered=$(mktemp)
  sed 's#{{ \.chezmoi\.homeDir }}#/home/test#g' "$tpl" > "$rendered"
  t() { if "$@" >/dev/null 2>&1; then pass=$((pass + 1)); else fail=$((fail + 1)); echo "FAIL settings: $*"; fi; }
  t jq -e . "$rendered"
  t sh -c '! grep -qF "{{" "$1"' sh "$rendered"
  t jq -e '[.permissions.allow[] | select(test("python"))] == ["Bash(/usr/bin/python3 /home/test/.agents/skills/yomiyasu/scripts/yomiyasu_check.py *)", "Bash(/usr/bin/python3 /home/test/.agents/skills/yomiyasu/scripts/yomiyasu_lint.py *)"]' "$rendered"
  t jq -e '.env.YOMIYASU_STATE_DIR == "~/.local/state/agent-orchestration/chief/.yomiyasu"' "$rendered"
  t jq -e '.sandbox.filesystem.allowWrite == ["~/.local/state/agent-orchestration/requests", "~/.local/state/agent-orchestration/chief/.yomiyasu"]' "$rendered"
  t jq -e '.permissions.allow | index("Edit(~/.local/state/agent-orchestration/chief/projects/**/drafts/**)") != null' "$rendered"
  t jq -e '[.permissions.ask[] | select(test(" (apply|commit|push)( |\\)|$)"))] | length == 6' "$rendered"
  t jq -e '[.permissions.allow[] | select(test("agent-orchestration (apply|commit|push|init|close|cancel)"))] == []' "$rendered"
  # Inside the sandbox a command cannot reach the terminal app or sbx.
  t jq -e '[.permissions | (.allow + .ask)[] | select(startswith("Bash(agent-orchestration ")) | .[5:-1]] - .sandbox.excludedCommands == []' "$rendered"
  rm -f "$rendered"
else
  fail=$((fail + 1)); echo "FAIL: chief-settings.json.tmpl missing"
fi

# Smoke: yomiyasu writes its state only under YOMIYASU_STATE_DIR (skipped without the skill).
sk="${YOMIYASU_SKILL_DIR:-$HOME/.agents/skills/yomiyasu}/scripts/yomiyasu_check.py"
if [ -f "$sk" ] && [ -x /usr/bin/python3 ]; then
  sm=$(mktemp -d); mkdir "$sm/drafts"; printf '# t\n\nこれは確認用の文章です。\n' > "$sm/drafts/a.md"; cp "$sm/drafts/a.md" "$sm/drafts/b.md"
  (cd "$sm" && YOMIYASU_STATE_DIR="$sm/.yomiyasu" /usr/bin/python3 "$sk" run --source drafts/a.md --final drafts/b.md >/dev/null 2>&1)
  if [ -d "$sm/.yomiyasu" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); echo "FAIL smoke: no state under YOMIYASU_STATE_DIR"; fi
  rm -rf "$sm"
else
  echo "skip: yomiyasu smoke (skill not installed)"
fi

# Launcher: a neutral cwd per project, shared writable dirs; tests are not deployed.
launcher="$here/bin/executable_agent-orchestration"
chk() { if "$@" >/dev/null 2>&1; then pass=$((pass + 1)); else fail=$((fail + 1)); echo "FAIL: $*"; fi; }
tmp=$(mktemp -d) || exit 1
lh=$(cd "$tmp" && pwd -P); lc="$lh/.local/state/agent-orchestration/chief"
mkdir -p "$lh/bin" "$lh/.config/agent-orchestration" "$lh/work/a b" "$lh/work/c"
touch "$lh/.config/agent-orchestration/chief-settings.json" "$lh/.config/agent-orchestration/chief-hook.sh"
cp "$here/executable_current-app.sh" "$lh/.config/agent-orchestration/current-app.sh"
unset REX_BLOCK HC_TERMINAL_ID HERDR_ENV  # of the terminal the tests run in
printf '#!/bin/sh\npwd -P\necho "$AGENT_ORCH_PROJECT_CWD"\n' > "$lh/bin/claude"; chmod +x "$lh/bin/claude"
for p in "$lh/work/a b" "$lh/work/c"; do
  got=$(cd "$p" && HOME="$lh" PATH="$lh/bin:/usr/bin:/bin:$jqdir" sh "$launcher" chief --work)
  chk test "$got" = "$lc/projects$p
$p"
  chk test -d "$lc/projects$p/drafts"
done
chk test -d "$lc/.yomiyasu"
# In an hc terminal the launcher reopens itself from the template, which gets the arguments back.
mkdir -p "$lh/.config/herdr-core/templates"; touch "$lh/.config/herdr-core/templates/orch-claude-chief.md"
printf '#!/bin/sh\ncat > "$HOME/request"\necho %s\n' "'{\"result\":{\"address\":\"t2\"}}'" > "$lh/bin/hc"
printf '#!/bin/sh\n[ "$1" = ls ] && echo %s\nexit 0\n' "'{\"spaces\":[{\"id\":\"sp1\",\"tabs\":[{\"terminals\":[{\"terminal\":\"t1\"}]}]}]}'" > "$lh/bin/herdr-app"
printf '#!/bin/sh\nfor a in "$@"; do last2=$last; last=$a; done\nprintf "%%s|%%s" "$last2" "$last"\n' > "$lh/bin/claude"
printf '#!/bin/sh\necho 6.8.0-generic\n' > "$lh/bin/uname"
chmod +x "$lh/bin/hc" "$lh/bin/herdr-app" "$lh/bin/uname"
chief() { (cd "$lh/work/a b" && env HOME="$lh" PATH="$lh/bin:/usr/bin:/bin:$jqdir" "$@"); }
chk test "$(chief HC_TERMINAL_ID=t1 sh "$launcher" chief --resume "it's a b" --work)" = t2
chk jq -e --arg cwd "$lh/work/a b" '.method == "terminal.run" and (.params | .argv == ["orch-claude-chief"] and .cwd == $cwd
  and .labels["herdr.space"] == "sp1")' "$lh/request"
args=$(jq -r .params.env.AGENT_ORCH_CHIEF_ARGS "$lh/request")
chk test "$(chief HC_TERMINAL_ID=t2 AGENT_ORCH_CHIEF_ARGS="$args" sh "$launcher" chief)" = "--resume|it's a b"
chk test "$(chief sh "$launcher" chief --work --resume "it's a b")" = "--resume|it's a b"
if chief HC_TERMINAL_ID=t9 sh "$launcher" chief --work >/dev/null 2>&1; then fail=$((fail + 1)); echo "FAIL: started without a pane"; else pass=$((pass + 1)); fi
# On WSL the app lists this core as a machine; hc takes the bare space, the app the prefixed tab.
printf '#!/bin/sh\necho 5.15-microsoft-standard-WSL2\n' > "$lh/bin/uname"; chmod +x "$lh/bin/uname"
printf '#!/bin/sh\n[ "$1" = ls ] || echo "$3" > "$HOME/selected"\n[ "$1" = ls ] && echo %s\nexit 0\n' "'{\"spaces\":[{\"id\":\"spWIN\",\"machine\":null,\"tabs\":[{\"terminals\":[{\"terminal\":\"t1\"}]}]},{\"id\":\"wsl/sp2\",\"machine\":\"wsl\",\"tabs\":[{\"terminals\":[{\"terminal\":\"wsl/t1\"}]}]}]}'" > "$lh/bin/herdr-app"
chk test "$(chief HC_TERMINAL_ID=t1 sh "$launcher" chief --work)" = t2
chk jq -e '.params.labels["herdr.space"] == "sp2" and (.params.labels["herdr.tab"] | startswith("tb-chief-"))' "$lh/request"
chk test "$(jq -r .id "$lh/selected")" = "wsl/$(jq -r '.params.labels["herdr.tab"]' "$lh/request")"
# Who pays: the choice, what each account may see, and no start without a choice.
cat > "$lh/bin/claude" <<'E'
#!/bin/sh
while [ "$1" != --settings ]; do shift; done
echo "$AGENT_ORCH_ACCOUNT|${LITELLM_API_KEY:-}"
case $2 in {*) printf '%s' "$2" ;; *) cat "$2" ;; esac > "$HOME/settings"
E
printf '#!/bin/sh\nexport LITELLM_API_KEY=company\nshift; exec "$@"\n' > "$lh/bin/envchain"
chmod +x "$lh/bin/envchain"
echo '{"env":{"KEEP":"1"},"sandbox":{"enabled":true}}' > "$lh/.config/agent-orchestration/chief-settings.json"
chk test "$(chief sh "$launcher" chief --work)" = "work|company"
chk jq -e '. == {env: {KEEP: "1"}, sandbox: {enabled: true}}' "$lh/settings"
chk test "$(chief sh "$launcher" chief --personal)" = "personal|"
chk jq -e '.apiKeyHelper == "" and .env.ANTHROPIC_BASE_URL == "https://api.anthropic.com" and .env.KEEP == "1" and .sandbox.enabled' "$lh/settings"
chk test "$(printf 'x\n2\n' | chief sh "$launcher" chief 2>/dev/null)" = "personal|"
chk test "$(echo 1 | chief sh "$launcher" chief 2>/dev/null)" = "work|company"
nostart() { if "$@" >/dev/null 2>&1 </dev/null; then fail=$((fail + 1)); echo "FAIL: started: $*"; else pass=$((pass + 1)); fi; }
nostart chief sh "$launcher" chief
rm -rf "$tmp"
ign="$here/../../.chezmoiignore"
if [ -f "$ign" ]; then chk grep -qx '\*\*/test_\*\.sh' "$ign"; chk grep -qx '\*\*/test_\*\.py' "$ign"; fi

echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
