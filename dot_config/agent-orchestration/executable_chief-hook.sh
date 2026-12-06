#!/bin/sh
# PreToolUse hook for the hardened Chief (registered only in chief-settings.json).
# Exit 2 blocks the tool call before allow rules apply; the reason goes to the model.
req="$HOME/.local/state/agent-orchestration/requests"
reason=$(jq -r --arg req "$req" '
  def allowed: [
    ["agent-orchestration","show"], ["agent-orchestration","status"], ["agent-orchestration","update"],
    ["agent-orchestration","report"], ["agent-orchestration","snapshot"], ["agent-orchestration","phase"],
    ["agent-orchestration","launch"], ["agent-orchestration","reassign"], ["agent-orchestration","assign"],
    ["agent-orchestration","reconcile"], ["agent-orchestration","recover"],
    ["agent-orchestration","init"], ["agent-orchestration","close"],
    ["herdr","status"], ["herdr","pane","list"], ["herdr","agent","list"], ["herdr","agent","get"],
    ["hc","ls"], ["hc","get"]];
  if .tool_name == "Bash" then
    (.tool_input.command // "") as $c
    | ($c | [splits("[ \t]+")] | map(select(length > 0))) as $w
    | if ($c | test("[;|&$`<>\n\r]")) then "Chief commands may not contain ; | & $ backtick < > or newlines; pass text in files under \($req)"
      elif any(allowed[]; . as $p | $w[0:($p | length)] == $p) then ""
      else "Command is not on the Chief allowlist (agent-orchestration subcommands, herdr status/pane list/agent list/agent get, hc ls/get)"
      end
  elif (.tool_name | IN("Edit", "Write", "MultiEdit", "NotebookEdit")) then
    (.tool_input.file_path // .tool_input.notebook_path // "") as $p
    | if ($p | startswith($req + "/")) and ($p | test("(^|/)\\.\\.(/|$)") | not) then ""
      else "The Chief may edit only files under \($req)/"
      end
  else "" end') || { echo "chief hook: cannot parse tool input" >&2; exit 2; }
[ -z "$reason" ] && exit 0
echo "$reason" >&2
exit 2
