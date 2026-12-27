#!/bin/sh
# PreToolUse hook for the hardened Chief (registered only in chief-settings.json).
# Exit 2 blocks the tool call before allow rules apply; the reason goes to the model.
req="$HOME/.local/state/agent-orchestration/requests"
# yomiyasu reads only files under the cwd, so drafts live in the per-project cwd of the launcher.
drafts="$HOME/.local/state/agent-orchestration/chief/projects${AGENT_ORCH_PROJECT_CWD:-}/drafts"
reason=$(jq -r --arg req "$req" --arg home "$HOME" --arg drafts "$drafts" '
  def allowed: [
    ["agent-orchestration","show"], ["agent-orchestration","status"], ["agent-orchestration","update"],
    ["agent-orchestration","report"], ["agent-orchestration","snapshot"], ["agent-orchestration","phase"],
    ["agent-orchestration","launch"], ["agent-orchestration","reassign"], ["agent-orchestration","assign"],
    ["agent-orchestration","reconcile"], ["agent-orchestration","recover"],
    ["agent-orchestration","init"], ["agent-orchestration","close"], ["agent-orchestration","cancel"],
    ["agent-orchestration","patch-check"], ["agent-orchestration","apply"], ["agent-orchestration","git-status"],
    ["agent-orchestration","commit"], ["agent-orchestration","push"],
    ["herdr","status"], ["herdr","pane","list"], ["herdr","agent","list"], ["herdr","agent","get"],
    ["hc","ls"], ["hc","get"]];
  # The absolute path skips the safe-chain shell function, which must write its CA key and so fails
  # in the sandbox; these scripts install nothing.
  def ys: ["yomiyasu_check.py", "yomiyasu_lint.py"] | map("\($home)/.agents/skills/yomiyasu/scripts/" + .);
  # --words and --state-dir (also as --opt=value or any prefix such as --word, --state) would
  # move the yomiyasu word lists or the records outside the chief directories.
  def banned_opt($w): ($w[2:] | any(.[]; (sub("=.*$"; "")) as $o
      | ($o | length) > 2 and ("--words" | startswith($o)) or ($o | length) > 2 and ("--state-dir" | startswith($o))));
  if .tool_name == "Bash" then
    (.tool_input.command // "") as $c
    | ($c | [splits("[ \t]+")] | map(select(length > 0))) as $w
    | if ($c | test("[;|&$`<>\n\r]")) then "Chief commands may not contain ; | & $ backtick < > or newlines; pass text in files under \($req)"
      elif any(allowed[]; . as $p | $w[0:($p | length)] == $p) then ""
      elif $w[0] == "/usr/bin/python3" and ($w[1] as $s | ys | index($s)) != null then
        if ($c | test("^[ \t]*/usr/bin/python3([ \t]+([A-Za-z0-9_./=:,+@%-]+|--stance=(勧め|決まり|説明)|--stance[ \t]+(勧め|決まり|説明)))+[ \t]*$") | not) then "yomiyasu commands may use only the characters A-Za-z0-9 _ . / = : , + @ % - (no quotes, backslash, braces, globs, ~, ! or non-ASCII) except --stance with 勧め, 決まり or 説明; keep text in files under drafts/ in the cwd"
        elif banned_opt($w) then "yomiyasu --words and --state-dir are not allowed for the Chief (records go to YOMIYASU_STATE_DIR)" else "" end
      else "Command is not on the Chief allowlist (agent-orchestration subcommands, herdr status/pane list/agent list/agent get, hc ls/get, /usr/bin/python3 with exactly \(ys | join(" or ")))"
      end
  elif (.tool_name | IN("Edit", "Write", "MultiEdit", "NotebookEdit")) then
    (.tool_input.file_path // .tool_input.notebook_path // "") as $p
    | if (($p | startswith($req + "/")) or ($p | startswith($drafts + "/")) or ($p | startswith($home + "/.claude/plans/"))) and ($p | test("(^|/)\\.\\.(/|$)") | not) then ""
      else "The Chief may edit only files under \($req)/, \($drafts)/ or \($home)/.claude/plans/"
      end
  else "" end') || { echo "chief hook: cannot parse tool input" >&2; exit 2; }
[ -z "$reason" ] && exit 0
echo "$reason" >&2
exit 2
