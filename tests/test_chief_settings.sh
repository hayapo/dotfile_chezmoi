#!/bin/sh
# Tests for the rendered chief-settings.json: sh tests/test_chief_settings.sh
here=$(cd "$(dirname "$0")/.." && pwd)/dot_config/agent-orchestration
pass=0 fail=0

# Substitute the only template action, then check content.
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

echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
